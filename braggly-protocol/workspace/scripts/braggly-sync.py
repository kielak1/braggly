#!/usr/bin/env python3
"""Synchronizacja zaakceptowanego kodu aplikacji Braggly przed zadaniem (BRA-001).

Skrypt działa wyłącznie lokalnie na kopiach roboczych ``backend/`` i
``frontend/`` w workspace Braggly:

- źródło zaakceptowanego kodu: backend ``origin/prod``, frontend ``origin/main``
  (mapowanie w ``config/braggly-protocol.json`` -> ``sync.accepted_sources``),
- protokół jest wersjonowany osobno w ``braggly-protocol/`` na gałęzi ``lai-control``
  i nigdy nie jest mieszany z kodem aplikacji,
- lokalne pliki DEV (``frontend/next.config.mjs``, ``frontend/globals.css``,
  ``frontend/.env.local``), katalog ``dev-secrets/`` oraz stashe Git są
  chronione i weryfikowane przed/po operacji (bez wypisywania zawartości),
- przy nieznanym lokalnym kodzie, konflikcie, rozbieżnych historiach bez
  wspólnego przodka, zmianie pliku chronionego przez źródło lub próbie
  operacji na PROD bez osobnej zgody właściciela skrypt blokuje synchronizację
  bez modyfikowania repozytoriów (bez ``reset``, ``stash``, ``clean``,
  ``rebase``, ``checkout`` na inną gałąź, ``push`` i bez wdrożeń),
- skrypt nigdy nie wykonuje operacji zdalnych zapisujących (``push``,
  wdrożenia Railway/Vercel, zmiany PROD); opcjonalny ``--fetch`` wykonuje
  wyłącznie odczytowy ``git fetch`` wskazanej gałęzi źródłowej,
- każdy wykonawca uruchamia synchronizację samodzielnie na swoim hoście i
  raportuje wyłącznie własne DEV (URL + SHA).

Kody wyjścia CLI: 0 — plan/apply bez blokad, 1 — błąd konfiguracji/środowiska,
2 — synchronizacja zablokowana (wymaga decyzji właściciela/wyjaśnienia stanu).
"""

from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import os
import platform as platform_module
import re
import socket
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable

SCHEMA = "braggly-sync-plan-v1"
CONFIG_SCHEMA = "braggly-protocol-config-v1"
SYNC_SCHEMA = "braggly-sync-config-v1"
HEX40_RE = re.compile(r"[0-9a-f]{40}")
DISPATCH_ID_RE = re.compile(r"BRA-[A-Za-z0-9._-]+")


class SyncError(RuntimeError):
    """Błąd konfiguracji lub środowiska (kod wyjścia 1)."""


# ---------------------------------------------------------------------------
# Pomocnicze funkcje Git i konfiguracji
# ---------------------------------------------------------------------------

def _run_git(
    repo_path: Path, args: list[str], *, timeout: int = 120
) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            ["git", "-C", str(repo_path), *args],
            capture_output=True,
            text=True,
            check=False,
            timeout=timeout,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise SyncError(f"Nie można wykonać git w {repo_path}: {exc}") from exc


def _git_text(repo_path: Path, args: list[str]) -> str:
    proc = _run_git(repo_path, args)
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip().splitlines()
        message = detail[-1] if detail else f"kod {proc.returncode}"
        raise SyncError(f"git {' '.join(args)} nie powiodło się w {repo_path}: {message}")
    return proc.stdout.strip()


def _valid_branch_name(value: Any) -> bool:
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        return False
    if value.startswith(("/", "-", ".")) or value.endswith(("/", ".")):
        return False
    if "//" in value or ".." in value or "@{" in value or value == "@":
        return False
    if any(part.startswith(".") or part.endswith(".") for part in value.split("/")):
        return False
    if any(ch.isspace() or ord(ch) < 32 or ch in "~^:?*[\\" for ch in value):
        return False
    if any(part.endswith(".lock") for part in value.split("/")):
        return False
    return True


def _safe_rel_path(value: Any) -> bool:
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        return False
    if value.startswith(("/", "\\")) or "\\" in value or "\x00" in value:
        return False
    parts = value.split("/")
    return all(part not in ("", ".", "..") for part in parts)


def _normalized_repository(url: str) -> str | None:
    value = (url or "").strip()
    match = re.fullmatch(r"https?://github\.com/([^/#?]+/[^/#?]+?)(?:\.git)?/?", value, re.IGNORECASE)
    if match:
        return match.group(1).lower()
    match = re.fullmatch(r"(?:ssh://)?(?:[^@]+@)?github\.com[:/]([^/#?]+/[^/#?]+?)(?:\.git)?/?", value, re.IGNORECASE)
    if match:
        return match.group(1).lower()
    return None


def _load_config(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise SyncError(f"Nie można odczytać konfiguracji {path}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise SyncError(f"Konfiguracja {path} nie jest poprawnym JSON: {exc}") from exc
    if not isinstance(data, dict) or data.get("schema") != CONFIG_SCHEMA:
        raise SyncError("Nieprawidłowy schemat konfiguracji Braggly.")
    validate_sync_config(data)
    return data


def validate_sync_config(config: dict[str, Any]) -> dict[str, Any]:
    """Waliduj sekcję ``sync`` konfiguracji protokołu (wymagana)."""
    repos = config.get("repos")
    if not isinstance(repos, dict) or not repos:
        raise SyncError("Konfiguracja musi zawierać obiekt repos.")
    sync = config.get("sync")
    if not isinstance(sync, dict):
        raise SyncError("Konfiguracja musi zawierać obiekt sync.")
    if sync.get("schema") != SYNC_SCHEMA:
        raise SyncError(f"Sekcja sync musi mieć schema={SYNC_SCHEMA!r}.")
    accepted = sync.get("accepted_sources")
    if not isinstance(accepted, dict) or set(accepted) != set(repos):
        raise SyncError("sync.accepted_sources musi mapować dokładnie skonfigurowane repozytoria.")
    if "backend" in repos and accepted.get("backend") != "prod":
        raise SyncError("sync.accepted_sources.backend musi wskazywać gałąź 'prod'.")
    if "frontend" in repos and accepted.get("frontend") != "main":
        raise SyncError("sync.accepted_sources.frontend musi wskazywać gałąź 'main'.")
    for key, branch in accepted.items():
        if not _valid_branch_name(branch):
            raise SyncError(f"Nieprawidłowa gałąź źródłowa dla {key!r}: {branch!r}.")
    protocol = sync.get("protocol")
    if not isinstance(protocol, dict):
        raise SyncError("sync.protocol musi być obiektem.")
    protocol_repo_key = protocol.get("repo_key")
    if protocol_repo_key not in repos:
        raise SyncError("sync.protocol.repo_key musi wskazywać skonfigurowane repozytorium.")
    if protocol.get("repo") != repos[protocol_repo_key].get("repo"):
        raise SyncError("sync.protocol.repo musi zgadzać się z repozytorium repo_key.")
    if protocol.get("branch") != "lai-control":
        raise SyncError("sync.protocol.branch musi wynosić 'lai-control'.")
    if protocol.get("path") != "braggly-protocol":
        raise SyncError("sync.protocol.path musi wynosić 'braggly-protocol'.")
    companions = protocol.get("companion_paths", [])
    if not isinstance(companions, list) or any(
        not _safe_rel_path(item) for item in companions
    ):
        raise SyncError(
            "sync.protocol.companion_paths musi być listą bezpiecznych ścieżek względnych."
        )
    if protocol.get("path") in companions:
        raise SyncError("sync.protocol.companion_paths nie może powtarzać path.")
    protected_paths = sync.get("protected_paths", {})
    if not isinstance(protected_paths, dict):
        raise SyncError("sync.protected_paths musi być obiektem.")
    for key, paths in protected_paths.items():
        if key not in repos:
            raise SyncError(f"sync.protected_paths zawiera nieznane repo {key!r}.")
        if not isinstance(paths, list) or any(not _safe_rel_path(p) for p in paths):
            raise SyncError(f"sync.protected_paths.{key} musi być listą bezpiecznych ścieżek.")
    if "frontend" in repos:
        frontend_protected = set(protected_paths.get("frontend", []))
        for required in ("next.config.mjs", "src/styles/globals.css", ".env.local"):
            if required not in frontend_protected:
                raise SyncError(
                    f"sync.protected_paths.frontend musi zawierać {required!r}."
                )
    workspace_protected = sync.get("protected_workspace_paths")
    if not isinstance(workspace_protected, list) or any(
        not _safe_rel_path(p) for p in workspace_protected
    ):
        raise SyncError("sync.protected_workspace_paths musi być listą bezpiecznych ścieżek.")
    if "dev-secrets" not in workspace_protected:
        raise SyncError("sync.protected_workspace_paths musi zawierać 'dev-secrets'.")
    patterns = sync.get("secret_patterns")
    if (
        not isinstance(patterns, list)
        or not patterns
        or any(not isinstance(item, str) or not item for item in patterns)
    ):
        raise SyncError("sync.secret_patterns musi być niepustą listą wzorców.")
    for required in (".env", ".env.*", "dev-secrets"):
        if required not in patterns:
            raise SyncError(f"sync.secret_patterns musi zawierać wzorzec {required!r}.")
    prod = sync.get("prod")
    if not isinstance(prod, dict):
        raise SyncError("sync.prod musi być obiektem.")
    if prod.get("owner_approval_required") is not True:
        raise SyncError("sync.prod.owner_approval_required musi być true.")
    if prod.get("dispatch_field") != "prod_approved":
        raise SyncError("sync.prod.dispatch_field musi wynosić 'prod_approved'.")
    if prod.get("apply_forbidden") is not True:
        raise SyncError("sync.prod.apply_forbidden musi być true.")
    reporting = sync.get("reporting", {})
    if not isinstance(reporting, dict):
        raise SyncError("sync.reporting musi być obiektem.")
    for field in ("include_dev_urls", "include_repo_shas", "isolated_dev_per_executor"):
        if field in reporting and reporting[field] is not True:
            raise SyncError(f"sync.reporting.{field} musi być true.")
    return sync


def resolve_executor(
    config: dict[str, Any],
    explicit: str | None,
    *,
    platform_name: str | None = None,
    hostname: str | None = None,
) -> str:
    executors = config.get("executors")
    if not isinstance(executors, dict) or not executors:
        raise SyncError("Konfiguracja nie zawiera wykonawców.")
    if explicit:
        if explicit not in executors:
            raise SyncError(
                f"Nieznany wykonawca {explicit!r}; dozwoleni: {sorted(executors)}."
            )
        return explicit
    plat = platform_name or platform_module.system()
    host = (hostname or socket.gethostname()).strip().lower()
    matches: list[str] = []
    for executor_id, cfg in executors.items():
        if not isinstance(cfg, dict) or cfg.get("platform") != plat:
            continue
        hosts = [str(h).lower() for h in (cfg.get("hosts") or [])]
        if hosts and host not in hosts:
            continue
        matches.append(executor_id)
    if len(matches) == 1:
        return matches[0]
    raise SyncError(
        "Nie można jednoznacznie ustalić wykonawcy "
        f"(platforma={plat!r}, host={host!r}); podaj --executor."
    )


# ---------------------------------------------------------------------------
# Klasyfikacja plików i migawek stanu
# ---------------------------------------------------------------------------

def _is_secret_path(relpath: str, patterns: list[str]) -> bool:
    parts = relpath.split("/")
    for part in parts:
        for pattern in patterns:
            if fnmatch.fnmatchcase(part, pattern):
                return True
    return False


def _is_protected_path(relpath: str, protected_paths: list[str]) -> bool:
    for protected in protected_paths:
        clean = protected.rstrip("/")
        if relpath == clean or relpath.startswith(clean + "/"):
            return True
    return False


def _is_under_path(relpath: str, root_path: str) -> bool:
    clean = root_path.rstrip("/")
    return relpath == clean or relpath.startswith(clean + "/")


def _is_protocol_path(relpath: str, protocol_cfg: dict[str, Any]) -> bool:
    """Czy ścieżka należy do dystrybucji protokołu (katalog + ścieżki towarzyszące)."""
    if _is_under_path(relpath, str(protocol_cfg["path"])):
        return True
    return any(
        _is_under_path(relpath, str(item))
        for item in (protocol_cfg.get("companion_paths") or [])
    )


def _file_digest(path: Path) -> str | None:
    if path.is_symlink():
        return "symlink:" + os.readlink(path)
    if path.is_file():
        digest = hashlib.sha256()
        try:
            with path.open("rb") as handle:
                for chunk in iter(lambda: handle.read(65536), b""):
                    digest.update(chunk)
        except OSError as exc:
            raise SyncError(f"Nie można odczytać pliku chronionego {path.name}: {exc}") from exc
        return "sha256:" + digest.hexdigest()
    if path.is_dir():
        return "dir"
    return None


def _snapshot_protected_files(repo_path: Path, paths: list[str]) -> dict[str, str | None]:
    return {rel: _file_digest(repo_path / rel) for rel in sorted(set(paths))}


def _snapshot_workspace_protected(
    root: Path, paths: list[str]
) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for rel in paths:
        target = root / rel
        if not target.exists() and not target.is_symlink():
            result[rel] = {"present": False, "files": 0, "digest": None}
        elif target.is_file() or target.is_symlink():
            result[rel] = {
                "present": True,
                "files": 1,
                "digest": _file_digest(target),
            }
        elif target.is_dir():
            entries: list[tuple[str, str | None]] = []
            for path in sorted(target.rglob("*")):
                if path.is_file() or path.is_symlink():
                    entries.append((path.relative_to(target).as_posix(), _file_digest(path)))
            digest = hashlib.sha256()
            for relpath, item_digest in entries:
                digest.update(relpath.encode("utf-8"))
                digest.update(b"\0")
                digest.update((item_digest or "").encode("utf-8"))
                digest.update(b"\0")
            result[rel] = {
                "present": True,
                "files": len(entries),
                "digest": "sha256:" + digest.hexdigest(),
            }
        else:
            result[rel] = {"present": True, "files": 0, "digest": "other"}
    return result


def _snapshot_stashes(repo_path: Path) -> list[str]:
    proc = _run_git(repo_path, ["stash", "list", "--format=%H"])
    if proc.returncode != 0:
        raise SyncError(f"Nie można odczytać listy stashy w {repo_path}.")
    return [line.strip() for line in proc.stdout.splitlines() if line.strip()]


def _in_progress_operations(repo_path: Path) -> list[str]:
    proc = _run_git(repo_path, ["rev-parse", "--absolute-git-dir"])
    if proc.returncode != 0:
        return ["git-dir"]
    git_dir = Path(proc.stdout.strip())
    operations: list[str] = []
    for marker in (
        "MERGE_HEAD",
        "CHERRY_PICK_HEAD",
        "REVERT_HEAD",
        "REBASE_HEAD",
        "BISECT_LOG",
    ):
        if (git_dir / marker).exists():
            operations.append(marker)
    for directory in ("rebase-merge", "rebase-apply"):
        if (git_dir / directory).exists():
            operations.append(directory)
    return sorted(set(operations))


def _parse_status(repo_path: Path) -> dict[str, list[str]]:
    proc = _run_git(repo_path, ["status", "--porcelain=v1", "-z", "--untracked-files=all"])
    if proc.returncode != 0:
        raise SyncError(f"Nie można odczytać git status w {repo_path}.")
    records = proc.stdout.split("\0")
    staged: list[str] = []
    modified: list[str] = []
    untracked: list[str] = []
    index = 0
    while index < len(records):
        record = records[index]
        index += 1
        if not record or len(record) < 4:
            continue
        xy = record[:2]
        path = record[3:]
        paths = [path]
        if xy[0] in ("R", "C") or xy[1] in ("R", "C"):
            if index < len(records):
                other = records[index]
                index += 1
                if other:
                    paths.append(other)
        if xy == "??":
            untracked.extend(paths)
        else:
            if xy[0] not in (" ", "?", "!"):
                staged.extend(paths)
            if xy[1] not in (" ", "?", "!"):
                modified.extend(paths)
    return {
        "staged": sorted(set(staged)),
        "modified": sorted(set(modified)),
        "untracked": sorted(set(untracked)),
    }


def _classify_dirty(
    repo_path: Path,
    protected_paths: list[str],
    secret_patterns: list[str],
) -> dict[str, list[str]]:
    status = _parse_status(repo_path)
    protected_modified: list[str] = []
    secret_modified: list[str] = []
    unknown_modified: list[str] = []
    for path in status["modified"]:
        if _is_protected_path(path, protected_paths):
            protected_modified.append(path)
        elif _is_secret_path(path, secret_patterns):
            secret_modified.append(path)
        else:
            unknown_modified.append(path)
    protected_untracked: list[str] = []
    unknown_untracked: list[str] = []
    for path in status["untracked"]:
        if _is_protected_path(path, protected_paths) or _is_secret_path(
            path, secret_patterns
        ):
            protected_untracked.append(path)
        else:
            unknown_untracked.append(path)
    return {
        "staged": status["staged"],
        "protected_modified": sorted(set(protected_modified)),
        "protected_untracked": sorted(set(protected_untracked)),
        "secret_modified": sorted(set(secret_modified)),
        "unknown_modified": sorted(set(unknown_modified)),
        "unknown_untracked": sorted(set(unknown_untracked)),
    }


def _commit_files(repo_path: Path, sha: str) -> list[str]:
    proc = _run_git(
        repo_path, ["diff-tree", "--no-commit-id", "--name-only", "-r", "--root", sha]
    )
    if proc.returncode != 0:
        raise SyncError(f"Nie można odczytać plików commita {sha[:12]} w {repo_path}.")
    return [line.strip() for line in proc.stdout.splitlines() if line.strip()]


def _commit_subject(repo_path: Path, sha: str) -> str:
    proc = _run_git(repo_path, ["log", "-1", "--format=%s", sha])
    return proc.stdout.strip() if proc.returncode == 0 else ""


def _commit_parents(repo_path: Path, sha: str) -> list[str]:
    proc = _run_git(repo_path, ["rev-list", "--parents", "-n", "1", sha])
    if proc.returncode != 0:
        raise SyncError(f"Nie można odczytać rodziców commita {sha[:12]} w {repo_path}.")
    parts = proc.stdout.strip().split()
    return [part for part in parts[1:] if HEX40_RE.fullmatch(part)]


def _is_ancestor(repo_path: Path, ancestor: str, descendant: str) -> bool:
    proc = _run_git(repo_path, ["merge-base", "--is-ancestor", ancestor, descendant])
    return proc.returncode == 0


def _diff_files(repo_path: Path, base: str, target: str) -> list[str]:
    proc = _run_git(
        repo_path, ["diff", "--name-only", "--no-renames", base, target]
    )
    if proc.returncode != 0:
        raise SyncError(
            f"Nie można odczytać różnicy {base[:12]}..{target[:12]} w {repo_path}."
        )
    return [line.strip() for line in proc.stdout.splitlines() if line.strip()]


def _rev_list(repo_path: Path, revision_range: str) -> list[str]:
    proc = _run_git(repo_path, ["rev-list", "--reverse", revision_range])
    if proc.returncode != 0:
        raise SyncError(f"Nie można odczytać historii {revision_range} w {repo_path}.")
    return [line.strip() for line in proc.stdout.splitlines() if line.strip()]


def _rev_parse(repo_path: Path, ref: str) -> str | None:
    proc = _run_git(repo_path, ["rev-parse", "--verify", "--quiet", ref])
    if proc.returncode != 0:
        return None
    value = proc.stdout.strip()
    return value if HEX40_RE.fullmatch(value) else None


def _protocol_paths(protocol_cfg: dict[str, Any]) -> list[str]:
    return [str(protocol_cfg["path"]), *[str(p) for p in (protocol_cfg.get("companion_paths") or [])]]


def _protocol_info(
    repo_path: Path,
    head: str,
    sync_cfg: dict[str, Any],
    repo_key: str,
) -> dict[str, Any]:
    protocol = sync_cfg["protocol"]
    info: dict[str, Any] = {
        "applicable": repo_key == protocol["repo_key"],
        "repo_key": protocol["repo_key"],
        "branch": protocol["branch"],
        "path": protocol["path"],
        "companion_paths": list(protocol.get("companion_paths") or []),
        "local_tree_present": False,
        "local_tree": None,
        "local_trees": {},
        "branch_sha": None,
        "update_available": None,
        "update_hint": None,
        "preserved": True,
    }
    if repo_key != protocol["repo_key"]:
        return info
    trees: dict[str, str | None] = {}
    for rel in _protocol_paths(protocol):
        trees[rel] = _rev_parse(repo_path, f"{head}:{rel}")
    info["local_trees"] = trees
    tree = trees.get(protocol["path"])
    if tree:
        info["local_tree_present"] = True
        info["local_tree"] = tree
    branch_sha = _rev_parse(repo_path, f"refs/remotes/origin/{protocol['branch']}")
    if branch_sha:
        info["branch_sha"] = branch_sha
        remote_tree = _rev_parse(repo_path, f"{branch_sha}:{protocol['path']}")
        if remote_tree:
            metadata = repo_path.parent / ".braggly" / "protocol-version.json"
            try:
                installed = json.loads(metadata.read_text(encoding="utf-8"))
                installed_sha = installed.get("commit_sha") if isinstance(installed, dict) else None
            except (OSError, ValueError):
                installed_sha = None
            if isinstance(installed_sha, str) and HEX40_RE.fullmatch(installed_sha):
                info["installed_sha"] = installed_sha
                info["update_available"] = installed_sha != branch_sha
            else:
                info["update_available"] = (not tree) or (remote_tree != tree)
        else:
            info["update_available"] = None
    if info["update_available"]:
        info["update_hint"] = (
            "python3 scripts/braggly-protocol-install.py --root <workspace> --ref lai-control"
        )
    return info


def _detect_merge_conflicts(repo_path: Path, head: str, source_sha: str) -> dict[str, Any]:
    """Sprawdź konflikty scalenia bez modyfikowania drzewa roboczego."""
    proc = _run_git(
        repo_path,
        ["merge-tree", "--write-tree", "--no-messages", "--name-only", head, source_sha],
    )
    if proc.returncode == 0:
        return {"checked": True, "conflicts": []}
    if proc.returncode == 1:
        lines = [line.strip() for line in proc.stdout.splitlines() if line.strip()]
        conflicts = sorted(set(lines[1:]))
        return {"checked": True, "conflicts": conflicts}
    detail = (proc.stderr or proc.stdout or "").strip().splitlines()
    return {
        "checked": False,
        "conflicts": [],
        "error": detail[-1] if detail else f"kod {proc.returncode}",
    }


# ---------------------------------------------------------------------------
# Planowanie i wykonanie synchronizacji
# ---------------------------------------------------------------------------

def _reason(code: str, detail: str) -> dict[str, str]:
    return {"code": code, "detail": detail}


def _plan_repo(
    root: Path,
    config: dict[str, Any],
    executor: str,
    repo_key: str,
    *,
    fetch: bool = False,
) -> tuple[dict[str, Any], dict[str, Any]]:
    sync_cfg = config["sync"]
    repos_cfg = config["repos"]
    repo_cfg = repos_cfg[repo_key]
    source_branch = sync_cfg["accepted_sources"][repo_key]
    protected_paths = list(sync_cfg.get("protected_paths", {}).get(repo_key, []))
    secret_patterns = list(sync_cfg["secret_patterns"])
    protocol_cfg = sync_cfg["protocol"]
    protocol_applicable = repo_key == protocol_cfg["repo_key"]

    plan: dict[str, Any] = {
        "key": repo_key,
        "repo": repo_cfg["repo"],
        "path": None,
        "local_branch": None,
        "local_head": None,
        "source_branch": source_branch,
        "source_ref": f"origin/{source_branch}",
        "source_head": None,
        "merge_base": None,
        "relation": "blocked",
        "action": "blocked",
        "up_to_date": False,
        "accepted_commits": [],
        "local_protocol_commits": [],
        "unknown_local_commits": [],
        "source_mixes_protocol": False,
        "dirty": {
            "staged": [],
            "protected_modified": [],
            "protected_untracked": [],
            "secret_modified": [],
            "unknown_modified": [],
            "unknown_untracked": [],
        },
        "protected": {
            "paths": protected_paths,
            "preserved": True,
        },
        "stashes": {"count": 0, "preserved": True},
        "protocol": None,
        "conflicts": [],
        "blocked": False,
        "reasons": [],
        "applied": False,
        "changed": False,
        "old_head": None,
        "new_head": None,
    }
    reasons: list[dict[str, str]] = []
    internal: dict[str, Any] = {
        "repo_path": root / str(repo_cfg["path"]),
        "protected_paths": protected_paths,
        "secret_patterns": secret_patterns,
    }
    plan["reasons"] = reasons

    path = (root / str(repo_cfg["path"])).resolve()
    plan["path"] = str(path)
    internal["repo_path"] = path
    if not path.is_dir():
        reasons.append(_reason("missing_repo", f"brak katalogu repozytorium {repo_key}: {path}"))
        plan["blocked"] = True
        return plan, internal

    top_proc = _run_git(path, ["rev-parse", "--show-toplevel"])
    if top_proc.returncode != 0 or Path(top_proc.stdout.strip()).resolve() != path:
        reasons.append(_reason("not_git_toplevel", f"katalog {path} nie jest głównym repozytorium Git"))
        plan["blocked"] = True
        return plan, internal

    origin_proc = _run_git(path, ["remote", "get-url", "origin"])
    origin_url = origin_proc.stdout.strip() if origin_proc.returncode == 0 else None
    expected_repo = str(repo_cfg["repo"])
    origin_matches = bool(origin_url) and _normalized_repository(origin_url) == expected_repo.lower()
    if not origin_matches:
        reasons.append(
            _reason(
                "origin_mismatch",
                f"origin repozytorium {repo_key} nie wskazuje na {expected_repo}",
            )
        )

    local_branch = _git_text(path, ["branch", "--show-current"])
    plan["local_branch"] = local_branch or None
    expected_branch = source_branch
    if not local_branch:
        reasons.append(_reason("detached_head", f"repozytorium {repo_key} nie jest na lokalnej gałęzi"))
    elif expected_branch and local_branch != expected_branch:
        reasons.append(
            _reason(
                "wrong_local_branch",
                f"repozytorium {repo_key} jest na gałęzi {local_branch!r}, oczekiwano {expected_branch!r}",
            )
        )

    head = _rev_parse(path, "HEAD")
    if not head:
        reasons.append(_reason("invalid_head", f"nie można odczytać HEAD repozytorium {repo_key}"))
        plan["blocked"] = True
        return plan, internal
    plan["local_head"] = head
    plan["old_head"] = head
    internal["head"] = head

    operations = _in_progress_operations(path)
    if operations:
        reasons.append(
            _reason(
                "operation_in_progress",
                f"w repozytorium {repo_key} trwa operacja Git: {', '.join(operations)}",
            )
        )

    if fetch:
        fetch_proc = _run_git(path, ["fetch", "--no-tags", "origin", source_branch])
        if fetch_proc.returncode != 0:
            detail = (fetch_proc.stderr or fetch_proc.stdout or "").strip().splitlines()
            reasons.append(
                _reason(
                    "fetch_failed",
                    f"git fetch origin {source_branch} nie powiódł się w {repo_key}: "
                    + (detail[-1][:200] if detail else f"kod {fetch_proc.returncode}"),
                )
            )

    source_sha = _rev_parse(path, f"refs/remotes/origin/{source_branch}")
    if not source_sha:
        reasons.append(
            _reason(
                "source_ref_missing",
                f"brak ref origin/{source_branch} w repozytorium {repo_key} (uruchom z --fetch lub sprawdź remote)",
            )
        )
    else:
        plan["source_head"] = source_sha
        internal["source_sha"] = source_sha

    stashes_before = _snapshot_stashes(path)
    internal["stashes_before"] = stashes_before
    plan["stashes"] = {"count": len(stashes_before), "preserved": True}

    dirty = _classify_dirty(path, protected_paths, secret_patterns)
    plan["dirty"] = dirty
    internal["dirty_before"] = dirty
    for code, key, detail in (
        ("staged_changes", "staged", "w indeksie Git są zmiany (staged); wymagane czyste staged"),
        ("secret_local_changes", "secret_modified", "lokalna modyfikacja pliku sekretów wymaga decyzji właściciela"),
        ("unknown_local_changes", "unknown_modified", "nieznane lokalne zmiany w plikach śledzonych"),
        ("unknown_local_files", "unknown_untracked", "nieznane lokalne pliki nieśledzone"),
    ):
        if dirty[key]:
            reasons.append(_reason(code, f"{detail}: {', '.join(dirty[key])}"))

    protected_watch = sorted(
        set(protected_paths) | set(dirty["protected_modified"]) | set(dirty["protected_untracked"])
    )
    protected_before = _snapshot_protected_files(path, protected_watch)
    internal["protected_watch"] = protected_watch
    internal["protected_before"] = protected_before

    protocol = _protocol_info(path, head, sync_cfg, repo_key)
    plan["protocol"] = protocol
    internal["protocol_before"] = protocol

    if source_sha:
        merge_base_proc = _run_git(path, ["merge-base", head, source_sha])
        merge_base = merge_base_proc.stdout.strip() if merge_base_proc.returncode == 0 else ""
        if not HEX40_RE.fullmatch(merge_base or ""):
            reasons.append(
                _reason(
                    "no_merge_base",
                    f"rozbieżne historie bez wspólnego przodka między HEAD a origin/{source_branch} w {repo_key}",
                )
            )
            plan["relation"] = "no-merge-base"
        else:
            plan["merge_base"] = merge_base
            internal["merge_base"] = merge_base
            source_commits = _rev_list(path, f"{merge_base}..{source_sha}")
            local_commits = _rev_list(path, f"{merge_base}..{head}")

            accepted: list[dict[str, str]] = []
            source_mixes_protocol = False
            source_protocol_files: set[str] = set()
            for sha in source_commits:
                files = _commit_files(path, sha)
                touches_protocol = any(
                    _is_protocol_path(item, protocol_cfg) for item in files
                )
                if touches_protocol:
                    source_mixes_protocol = True
                    source_protocol_files.update(
                        item for item in files if _is_protocol_path(item, protocol_cfg)
                    )
                accepted.append({"sha": sha, "subject": _commit_subject(path, sha)})
            plan["accepted_commits"] = accepted[:50]
            plan["source_mixes_protocol"] = source_mixes_protocol
            if source_mixes_protocol:
                reasons.append(
                    _reason(
                        "source_mixes_protocol",
                        f"gałąź źródłowa origin/{source_branch} zawiera zmiany w ścieżkach protokołu: "
                        + ", ".join(sorted(source_protocol_files)[:10])
                        + " (protokół musi być rozdzielony od kodu aplikacji)",
                    )
                )

            protocol_commits: list[dict[str, str]] = []
            unknown_commits: list[dict[str, Any]] = []
            mixed_local = False
            for sha in local_commits:
                files = _commit_files(path, sha)
                all_protocol = bool(files) and protocol_applicable and all(
                    _is_protocol_path(item, protocol_cfg) for item in files
                )
                sync_merge = False
                parents = _commit_parents(path, sha)
                if protocol_applicable and len(parents) >= 2:
                    for parent in parents:
                        if parent != source_sha and not _is_ancestor(
                            path, parent, source_sha
                        ):
                            continue
                        if parent == sha:
                            continue
                        changed_vs_parent = _diff_files(path, parent, sha)
                        if all(
                            _is_protocol_path(item, protocol_cfg)
                            for item in changed_vs_parent
                        ):
                            sync_merge = True
                            break
                if all_protocol or sync_merge:
                    protocol_commits.append({"sha": sha, "subject": _commit_subject(path, sha)})
                else:
                    if any(_is_protocol_path(item, protocol_cfg) for item in files):
                        mixed_local = True
                    unknown_commits.append(
                        {
                            "sha": sha,
                            "subject": _commit_subject(path, sha),
                            "files": files[:50],
                        }
                    )
            plan["local_protocol_commits"] = protocol_commits[:50]
            plan["unknown_local_commits"] = unknown_commits[:50]
            internal["local_commits"] = local_commits
            internal["source_commits"] = source_commits
            if unknown_commits:
                shas = ", ".join(item["sha"][:12] for item in unknown_commits[:10])
                reasons.append(
                    _reason(
                        "unknown_local_commits",
                        f"lokalne commity poza ścieżką protokołu (nieznany kod): {shas}",
                    )
                )
            if mixed_local:
                reasons.append(
                    _reason(
                        "mixed_local_commit",
                        f"commit w {repo_key} miesza zmiany protokołu i kodu aplikacji",
                    )
                )

            source_changed: set[str] = set()
            diff_proc = _run_git(
                path, ["diff", "--name-only", "--no-renames", merge_base, source_sha]
            )
            if diff_proc.returncode != 0:
                reasons.append(
                    _reason(
                        "source_diff_failed",
                        f"nie można odczytać różnicy origin/{source_branch} względem wspólnego przodka w {repo_key}",
                    )
                )
            else:
                source_changed = {
                    line.strip()
                    for line in diff_proc.stdout.splitlines()
                    if line.strip()
                }
            source_protected = sorted(set(protected_paths) & source_changed)
            if source_protected:
                reasons.append(
                    _reason(
                        "protected_source_change",
                        "źródło modyfikuje chronione ścieżki lokalne: "
                        + ", ".join(source_protected[:20]),
                    )
                )
            source_secret_changes = sorted(
                item
                for item in source_changed
                if _is_secret_path(item, secret_patterns)
            )
            if source_secret_changes:
                reasons.append(
                    _reason(
                        "source_changes_secrets",
                        "źródło modyfikuje pliki sekretów/konfiguracji wrażliwej: "
                        + ", ".join(source_secret_changes[:20]),
                    )
                )
            local_protected_overlap = sorted(
                (set(dirty["protected_modified"]) | set(dirty["protected_untracked"]))
                & source_changed
            )
            if local_protected_overlap:
                reasons.append(
                    _reason(
                        "protected_local_overlap",
                        "źródło modyfikuje chronione lokalne pliki: "
                        + ", ".join(local_protected_overlap),
                    )
                )

            if not local_commits and not source_commits:
                plan["relation"] = "up-to-date"
                plan["action"] = "none"
                plan["up_to_date"] = True
            elif not unknown_commits and not source_commits:
                plan["relation"] = "up-to-date"
                plan["action"] = "none"
                plan["up_to_date"] = True
            elif not local_commits:
                plan["relation"] = "fast-forward"
                plan["action"] = "fast-forward"
            elif not unknown_commits and len(protocol_commits) == len(local_commits):
                plan["relation"] = "protocol-only-merge"
                plan["action"] = "merge"
            else:
                plan["relation"] = "diverged-unknown-local"
                plan["action"] = "blocked"

            if source_changed:
                protocol_source_files = sorted(
                    item for item in source_changed
                    if _is_protocol_path(item, protocol_cfg)
                )
                if protocol_source_files and not source_mixes_protocol:
                    reasons.append(
                        _reason(
                            "source_mixes_protocol",
                            "źródło modyfikuje ścieżki protokołu: "
                            + ", ".join(protocol_source_files[:10]),
                        )
                    )

            if plan["action"] in ("fast-forward", "merge"):
                conflict_result = _detect_merge_conflicts(path, head, source_sha)
                internal["conflict_result"] = conflict_result
                if not conflict_result["checked"]:
                    reasons.append(
                        _reason(
                            "merge_tree_failed",
                            "nie można sprawdzić konfliktów scalenia: "
                            + str(conflict_result.get("error", "nieznany błąd")),
                        )
                    )
                elif conflict_result["conflicts"]:
                    plan["conflicts"] = list(conflict_result["conflicts"])
                    reasons.append(
                        _reason(
                            "merge_conflict",
                            "konflikt scalenia w plikach: "
                            + ", ".join(plan["conflicts"][:20]),
                        )
                    )

    plan["blocked"] = bool(reasons)
    return plan, internal


def _apply_repo(
    plan: dict[str, Any],
    internal: dict[str, Any],
    config: dict[str, Any],
) -> None:
    repo_path: Path = internal["repo_path"]
    source_sha = plan.get("source_head")
    old_head = internal["head"]
    action = plan["action"]
    sync_cfg = config["sync"]
    protocol_cfg = sync_cfg["protocol"]
    protocol_applicable = plan["key"] == protocol_cfg["repo_key"]
    source_branch = plan["source_branch"]

    if action not in ("fast-forward", "merge"):
        plan["applied"] = False
        plan["changed"] = False
        plan["new_head"] = old_head
        _set_preserved_flags(plan, internal, repo_path, config, old_head, source_sha)
        return

    if action == "fast-forward":
        proc = _run_git(repo_path, ["merge", "--ff-only", source_sha])
    else:
        message = (
            f"Sync accepted application code from origin/{source_branch} "
            f"({source_sha[:12]})"
        )
        proc = _run_git(
            repo_path,
            [
                "-c",
                "user.name=Braggly Protocol",
                "-c",
                "user.email=braggly-protocol@local",
                "merge",
                "--no-edit",
                "-m",
                message,
                source_sha,
            ],
        )
    if proc.returncode != 0:
        abort_note = ""
        merge_head = _run_git(repo_path, ["rev-parse", "--verify", "--quiet", "MERGE_HEAD"])
        if merge_head.returncode == 0:
            abort_proc = _run_git(repo_path, ["merge", "--abort"])
            abort_note = " (scalenie przerwane przez git merge --abort)" if abort_proc.returncode == 0 else " (git merge --abort nie powiodło się)"
        detail = (proc.stderr or proc.stdout or "").strip().splitlines()
        message_tail = detail[-1][:200] if detail else f"kod {proc.returncode}"
        plan["reasons"].append(
            _reason("apply_failed", f"operacja Git nie powiodła się w {plan['key']}: {message_tail}{abort_note}")
        )
        plan["blocked"] = True
        plan["applied"] = False
        plan["changed"] = False
        plan["new_head"] = _rev_parse(repo_path, "HEAD") or old_head
        _set_preserved_flags(plan, internal, repo_path, config, old_head, source_sha)
        return

    new_head = _rev_parse(repo_path, "HEAD")
    plan["applied"] = True
    plan["changed"] = bool(new_head and new_head != old_head)
    plan["new_head"] = new_head

    verification_errors: list[str] = []
    if not new_head:
        verification_errors.append("brak nowego HEAD po operacji Git")

    protected_after = _snapshot_protected_files(
        repo_path, internal["protected_watch"]
    )
    protected_ok = protected_after == internal["protected_before"]
    if not protected_ok:
        verification_errors.append("zmienił się chroniony plik lokalny")

    stashes_after = _snapshot_stashes(repo_path)
    stashes_ok = stashes_after == internal["stashes_before"]
    if not stashes_ok:
        verification_errors.append("zmieniła się lista stashy Git")

    dirty_after = _classify_dirty(
        repo_path, internal["protected_paths"], internal["secret_patterns"]
    )
    dirty_before = internal["dirty_before"]
    dirty_ok = (
        not dirty_after["staged"]
        and not dirty_after["secret_modified"]
        and not dirty_after["unknown_modified"]
        and not dirty_after["unknown_untracked"]
        and dirty_after["protected_modified"] == dirty_before["protected_modified"]
        and dirty_after["protected_untracked"] == dirty_before["protected_untracked"]
    )
    if not dirty_ok:
        verification_errors.append("stan drzewa roboczego po synchronizacji jest niezgodny z oczekiwanym")

    protocol_ok = True
    if protocol_applicable:
        before_protocol = internal["protocol_before"]
        before_trees = before_protocol.get("local_trees") or {}
        for rel, before_tree in before_trees.items():
            after_tree = _rev_parse(repo_path, f"{new_head}:{rel}") if new_head else None
            if after_tree != before_tree:
                protocol_ok = False
                verification_errors.append(
                    f"zmieniła się zawartość ścieżki protokołu: {rel}"
                )
        if not before_trees:
            after_tree = _rev_parse(repo_path, f"{new_head}:{protocol_cfg['path']}") if new_head else None
            if before_protocol["local_tree_present"]:
                protocol_ok = after_tree == before_protocol["local_tree"]
            else:
                protocol_ok = after_tree is None
            if not protocol_ok:
                verification_errors.append("zmieniła się zawartość ścieżki protokołu")

    app_diff_ok = True
    if new_head and source_sha:
        diff_proc = _run_git(repo_path, ["diff", "--name-only", "--no-renames", source_sha, new_head])
        if diff_proc.returncode != 0:
            app_diff_ok = False
            verification_errors.append("nie można zweryfikować różnicy względem źródła")
        else:
            diff_files = [line.strip() for line in diff_proc.stdout.splitlines() if line.strip()]
            app_diff = [
                item
                for item in diff_files
                if not (protocol_applicable and _is_protocol_path(item, protocol_cfg))
            ]
            if app_diff:
                app_diff_ok = False
                verification_errors.append(
                    "kod aplikacji po synchronizacji różni się od źródła: "
                    + ", ".join(app_diff[:20])
                )
        ancestor_old = _run_git(repo_path, ["merge-base", "--is-ancestor", old_head, new_head])
        ancestor_source = _run_git(repo_path, ["merge-base", "--is-ancestor", source_sha, new_head])
        if ancestor_old.returncode != 0 or ancestor_source.returncode != 0:
            app_diff_ok = False
            verification_errors.append("nowy HEAD nie zawiera historii lokalnej i źródła")
        if action == "fast-forward" and new_head != source_sha:
            app_diff_ok = False
            verification_errors.append("fast-forward nie wskazał na SHA źródła")

    plan["protected"]["preserved"] = protected_ok
    plan["stashes"]["preserved"] = stashes_ok
    if plan["protocol"] is not None:
        plan["protocol"]["preserved"] = protocol_ok
    if verification_errors:
        plan["reasons"].append(
            _reason(
                "post_verify_failed",
                "; ".join(verification_errors),
            )
        )
        plan["blocked"] = True


def _set_preserved_flags(
    plan: dict[str, Any],
    internal: dict[str, Any],
    repo_path: Path,
    config: dict[str, Any],
    old_head: str,
    source_sha: str | None,
) -> None:
    """Ustaw flagi zachowania danych, gdy nie wykonano mutacji (plan/blokada)."""
    protected_after = _snapshot_protected_files(repo_path, internal["protected_watch"])
    plan["protected"]["preserved"] = protected_after == internal["protected_before"]
    stashes_after = _snapshot_stashes(repo_path)
    plan["stashes"]["preserved"] = stashes_after == internal["stashes_before"]
    if plan["protocol"] is not None and plan["key"] == config["sync"]["protocol"]["repo_key"]:
        protocol_path = config["sync"]["protocol"]["path"]
        before = internal["protocol_before"]
        before_trees = before.get("local_trees") or {}
        if before_trees:
            preserved = True
            for rel, before_tree in before_trees.items():
                tree = _rev_parse(repo_path, f"{old_head}:{rel}") if old_head else None
                if tree != before_tree:
                    preserved = False
                    break
            plan["protocol"]["preserved"] = preserved
        else:
            tree = _rev_parse(repo_path, f"{old_head}:{protocol_path}") if old_head else None
            plan["protocol"]["preserved"] = (tree == before["local_tree"]) if before["local_tree_present"] else (tree is None)
    plan["new_head"] = old_head


def _workspace_output(
    workspace_before: dict[str, dict[str, Any]],
    workspace_after: dict[str, dict[str, Any]],
) -> tuple[dict[str, dict[str, Any]], bool]:
    output: dict[str, dict[str, Any]] = {}
    all_preserved = True
    for rel, before in workspace_before.items():
        after = workspace_after.get(rel, {})
        preserved = after.get("digest") == before.get("digest")
        if not preserved:
            all_preserved = False
        output[rel] = {
            "present": bool(before.get("present")),
            "files": int(before.get("files", 0)),
            "preserved": preserved,
        }
    return output, all_preserved


def check_dev_endpoints(
    dev_cfg: dict[str, Any],
    *,
    timeout: int = 10,
    http_status: Callable[[str, int], int] | None = None,
) -> dict[str, Any]:
    """Odczytowy health-check własnych adresów DEV wykonawcy (bez sekretów)."""
    def default_status(url: str, time_limit: int) -> int:
        request = urllib.request.Request(url, headers={"User-Agent": "braggly-sync/1"})
        try:
            with urllib.request.urlopen(request, timeout=time_limit) as response:
                return int(response.status)
        except urllib.error.HTTPError as exc:
            return int(exc.code)
        except (urllib.error.URLError, OSError):
            return -1

    checker = http_status or default_status
    expected = {"frontend": 200, "backend": 403}
    results: dict[str, Any] = {}
    for key in ("frontend", "backend"):
        url = dev_cfg.get(key)
        if not isinstance(url, str) or not url:
            results[key] = {"url": None, "ok": False, "status": None, "expected": expected[key]}
            continue
        try:
            status = checker(url, timeout)
        except Exception:  # pragma: no cover - obronnie dla nietypowych checkerów
            status = -1
        results[key] = {
            "url": url,
            "status": status,
            "expected": expected[key],
            "ok": status == expected[key],
        }
    return results


def report_summary(result: dict[str, Any]) -> str:
    """Zwięzłe podsumowanie URL/SHA dla raportu Braggly (bez sekretów)."""
    lines = [
        f"sync: executor={result.get('executor')} mode={result.get('mode')} "
        f"blocked={result.get('blocked')} apply={result.get('apply')}",
    ]
    dev = result.get("dev") or {}
    if dev.get("frontend_url") or dev.get("backend_url"):
        lines.append(
            "DEV: frontend={} backend={}".format(
                dev.get("frontend_url") or "-", dev.get("backend_url") or "-"
            )
        )
    for key, info in sorted((result.get("repos") or {}).items()):
        effective_head = info.get("final_head") or (
            info.get("new_head") if info.get("applied") else info.get("local_head")
        )
        lines.append(
            f"{key}: local_branch={info.get('local_branch') or '-'} "
            f"local_head={effective_head or '-'} "
            f"source_ref={info.get('source_ref') or '-'} "
            f"source_head={info.get('source_head') or '-'} "
            f"relation={info.get('relation')} blocked={info.get('blocked')}"
        )
        protocol = info.get("protocol") or {}
        if protocol.get("applicable"):
            lines.append(
                f"{key} protocol: branch={protocol.get('branch')} "
                f"branch_sha={protocol.get('branch_sha') or '-'} "
                f"update_available={protocol.get('update_available')} "
                f"preserved={protocol.get('preserved')}"
            )
    if result.get("reasons"):
        codes = sorted({str(r.get("code")) for r in result["reasons"]})
        lines.append("blockers/reasons: " + ", ".join(codes))
    return "\n".join(lines)


def sync_workspace(
    root: Path | str,
    config: dict[str, Any] | None = None,
    *,
    config_path: Path | str | None = None,
    executor: str | None = None,
    repos: list[str] | None = None,
    apply: bool = False,
    fetch: bool = False,
    mode: str = "local",
    owner_consent_prod: str | None = None,
    dispatch_prod_approved: bool = False,
    platform_name: str | None = None,
    hostname: str | None = None,
    check_dev: bool = False,
    dev_status: Callable[[str, int], int] | None = None,
) -> dict[str, Any]:
    root_path = Path(root).expanduser().resolve()
    if not root_path.is_dir():
        raise SyncError(f"Katalog workspace nie istnieje: {root_path}")
    if config is None:
        path = Path(config_path) if config_path else root_path / "config" / "braggly-protocol.json"
        config = _load_config(path)
    sync_cfg = validate_sync_config(config)
    if mode not in ("local", "prod"):
        raise SyncError("Tryb musi być 'local' albo 'prod'.")
    resolved_executor = resolve_executor(
        config,
        executor,
        platform_name=platform_name,
        hostname=hostname,
    )
    repo_keys = list(repos) if repos is not None else list(config["repos"].keys())
    for key in repo_keys:
        if key not in config["repos"]:
            raise SyncError(f"Nieznane repozytorium: {key!r}.")

    workspace_paths = list(sync_cfg["protected_workspace_paths"])
    workspace_before = _snapshot_workspace_protected(root_path, workspace_paths)

    plans: list[tuple[dict[str, Any], dict[str, Any]]] = []
    for key in repo_keys:
        plan, internal = _plan_repo(
            root_path, config, resolved_executor, key, fetch=fetch
        )
        plans.append((plan, internal))

    global_reasons: list[dict[str, str]] = []
    prod_cfg = sync_cfg["prod"]
    prod_info: dict[str, Any] = {
        "owner_approval_required": bool(prod_cfg["owner_approval_required"]),
        "separate_from_owner_approved": True,
        "dispatch_prod_approved": bool(dispatch_prod_approved),
        "owner_consent_present": False,
        "owner_consent_ref": None,
        "prod_ready": False,
        "applied": False,
        "note": "Synchronizacja lokalna nie modyfikuje PROD ani nie wykonuje wdrożeń.",
    }
    if mode == "prod":
        consent = (owner_consent_prod or "").strip()
        if not consent or not DISPATCH_ID_RE.fullmatch(consent):
            global_reasons.append(
                _reason(
                    "PROD_CONSENT_REQUIRED",
                    "brak osobnej zgody właściciela na PROD (wymagane --owner-consent-prod BRA-...)",
                )
            )
            prod_info["note"] = "Brak osobnej zgody właściciela na PROD — operacja zablokowana."
        else:
            prod_info["owner_consent_present"] = True
            prod_info["owner_consent_ref"] = consent
            prod_info["prod_ready"] = True
            if apply:
                global_reasons.append(
                    _reason(
                        "PROD_APPLY_FORBIDDEN",
                        "wykonawca nie wykonuje wdrożeń ani zmian PROD; mechanizm może jedynie przygotować plan",
                    )
                )
                prod_info["prod_ready"] = False
                prod_info["note"] = "Zgoda właściciela obecna, ale zastosowanie zmian PROD jest zabronione dla wykonawcy."
            else:
                prod_info["note"] = "Plan PROD gotowy do decyzji właściciela; brak jakichkolwiek zmian PROD."
    else:
        prod_info["note"] = (
            "Tryb lokalny: brak operacji na PROD; synchronizacja obejmuje wyłącznie lokalne kopie robocze."
        )
        if dispatch_prod_approved:
            prod_info["note"] += " Dyspozycja zawiera prod_approved=true, ale to nie uruchamia zmian PROD."

    all_repo_blocked = any(plan["blocked"] for plan, _ in plans)
    blocked = all_repo_blocked or bool(global_reasons)

    if apply and not blocked and mode == "local":
        for plan, internal in plans:
            _apply_repo(plan, internal, config)
            if plan["blocked"]:
                blocked = True
                break

    plans_out: dict[str, dict[str, Any]] = {}
    for plan, _internal in plans:
        plans_out[plan["key"]] = plan

    workspace_after = _snapshot_workspace_protected(root_path, workspace_paths)
    workspace_output, workspace_preserved = _workspace_output(workspace_before, workspace_after)
    if not workspace_preserved:
        at_risk = [
            rel for rel, info in workspace_output.items() if not info["preserved"]
        ]
        global_reasons.append(
            _reason(
                "workspace_protected_changed",
                "zmienił się chroniony katalog workspace: " + ", ".join(at_risk),
            )
        )
        blocked = True

    combined_reasons: list[dict[str, str]] = []
    for plan, _internal in plans:
        for reason in plan["reasons"]:
            combined_reasons.append({"repo": plan["key"], **reason})
    combined_reasons.extend(global_reasons)
    global_reasons = combined_reasons

    # Dla planu/blokady new_head odzwierciedla bieżący HEAD (brak mutacji);
    # final_head to efektywny HEAD po ewentualnym apply.
    for plan, _internal in plans:
        if plan.get("new_head") is None:
            plan["new_head"] = plan.get("local_head")
        plan["final_head"] = (
            plan.get("new_head") if plan.get("applied") else plan.get("local_head")
        )

    dev_cfg = config["executors"][resolved_executor].get("dev", {})
    reported: dict[str, Any] = {}
    for key in repo_keys:
        plan = plans_out[key]
        reported[key] = {
            "local_branch": plan.get("local_branch"),
            "local_head": plan.get("final_head"),
            "source_ref": plan.get("source_ref"),
            "source_head": plan.get("source_head"),
        }
    dev_info: dict[str, Any] = {
        "executor": resolved_executor,
        "frontend_url": dev_cfg.get("frontend"),
        "backend_url": dev_cfg.get("backend"),
        "isolated_per_executor": True,
        "reported": reported,
    }
    if check_dev:
        dev_info["health"] = check_dev_endpoints(
            dev_cfg, http_status=dev_status
        )

    summary_parts: list[str] = []
    for key in repo_keys:
        plan = plans_out[key]
        state = "blocked" if plan["blocked"] else ("applied" if plan.get("applied") else plan["relation"])
        summary_parts.append(f"{key}: {state}")
    if mode == "prod":
        summary_parts.append("prod: " + ("blocked" if blocked else "plan-only"))
    result: dict[str, Any] = {
        "schema": SCHEMA,
        "ok": not blocked,
        "mode": mode,
        "executor": resolved_executor,
        "workspace": str(root_path),
        "apply": bool(apply),
        "blocked": blocked,
        "accepted_sources": dict(sync_cfg["accepted_sources"]),
        "reasons": global_reasons,
        "prod": prod_info,
        "dev": dev_info,
        "workspace_protected": workspace_output,
        "repos": plans_out,
        "summary": "; ".join(summary_parts),
    }
    return result


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="braggly-sync.py",
        description=(
            "Bezpieczna lokalna synchronizacja zaakceptowanego kodu Braggly "
            "(backend origin/prod, frontend origin/main) z ochroną plików DEV, "
            "sekretów, stashy i rozdzieleniem protokołu (galaz lai-control)."
        ),
    )
    parser.add_argument(
        "--root",
        default=str(Path(__file__).resolve().parent.parent),
        help="katalog workspace Braggly (domyślnie katalog nadrzędny skryptu)",
    )
    parser.add_argument("--config", default=None, help="ścieżka do config/braggly-protocol.json")
    parser.add_argument("--executor", choices=["bra", "brao"], default=None)
    parser.add_argument(
        "--repo",
        choices=["all", "backend", "frontend"],
        default="all",
        help="które repozytorium synchronizować (domyślnie wszystkie skonfigurowane)",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="wykonaj plan (domyślnie tylko plan; bez --apply nic nie jest zmieniane)",
    )
    parser.add_argument(
        "--fetch",
        action="store_true",
        help="wykonaj odczytowy git fetch gałęzi źródłowej przed planem",
    )
    parser.add_argument("--mode", choices=["local", "prod"], default="local")
    parser.add_argument(
        "--owner-consent-prod",
        default=None,
        metavar="BRA-...",
        help="odwołanie do osobnej zgody właściciela na PROD (wymagane tylko w --mode prod)",
    )
    parser.add_argument(
        "--dispatch-prod-approved",
        action="store_true",
        help="informacja, że dyspozycja ma prod_approved=true (nie zastępuje --owner-consent-prod)",
    )
    parser.add_argument(
        "--check-dev",
        action="store_true",
        help="odczytowy health-check własnych adresów DEV wykonawcy (frontend 200, backend 403)",
    )
    args = parser.parse_args(argv)

    try:
        config_path = Path(args.config) if args.config else None
        root = Path(args.root).expanduser().resolve()
        config = _load_config(config_path or (root / "config" / "braggly-protocol.json"))
        if args.repo == "all":
            repos = None
        else:
            repos = [args.repo]
        result = sync_workspace(
            root,
            config,
            executor=args.executor,
            repos=repos,
            apply=args.apply,
            fetch=args.fetch,
            mode=args.mode,
            owner_consent_prod=args.owner_consent_prod,
            dispatch_prod_approved=args.dispatch_prod_approved,
            check_dev=args.check_dev,
        )
    except SyncError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if result.get("blocked"):
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
