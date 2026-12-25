#!/usr/bin/env python3
"""Instalator i aktualizator protokołu Braggly BRA-001 z GitHuba.

Pobiera katalog `braggly-protocol/workspace/` z repozytorium GitHub
(`kielak1/braggly`, domyślnie gałąź `lai-control`) i instaluje wyłącznie pliki
protokołu w katalogu workspace Braggly. Nie modyfikuje kodu aplikacji,
repozytoriów backend/frontend ani plików sekretów/konfiguracji DEV.

Skrypt jest samowystarczalny (tylko biblioteka standardowa Pythona) i działa
zarówno na VM Linux, jak i na macOS. Domyślny workspace zależy od systemu:
macOS — ``~/projekty/braggly`` (Codex / codex-ds), VM Linux —
``~/projekty-opencode/braggly`` (OpenCode). Skrypt nie modyfikuje aliasów
powłoki, plików RC ani konfiguracji dostawców modeli.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_REPO = "kielak1/braggly"
DEFAULT_REF = "lai-control"


def default_root(platform_name: str | None = None) -> str:
    """Domyślny workspace Braggly: Mac ``~/projekty/braggly``, VM ``~/projekty-opencode/braggly``."""
    system = platform_name or sys.platform
    dirname = "projekty" if system == "darwin" else "projekty-opencode"
    return str(Path.home() / dirname / "braggly")


DEFAULT_ROOT = default_root()
PROTOCOL_DIR_NAME = "braggly-protocol"
WORKSPACE_PREFIX = f"{PROTOCOL_DIR_NAME}/workspace/"
INSTALLER_REPO_PATH = f"{PROTOCOL_DIR_NAME}/install.py"
MAX_FILE_BYTES = 2_000_000
HTTP_TIMEOUT = 30

ALLOWED_ROOT_FILES = {"AGENTS.md", "AGENTS.opencode.md"}
GENERATED_FILES = {".opencode/opencode.jsonc"}
ALLOWED_PREFIXES = (
    "config/",
    "scripts/",
    "docs/",
    "tests/",
    "reports/",
    ".opencode/plugins/",
)
FORBIDDEN_PARTS = {
    ".env",
    ".env.local",
    ".env.development",
    ".env.production",
    "dev-secrets",
    "next.config.mjs",
}
REQUIRED_FILES = {
    "AGENTS.md",
    "AGENTS.opencode.md",
    "config/braggly-protocol.json",
    "scripts/braggly-dispatch.py",
    "scripts/braggly-sync.py",
    "scripts/braggly-start.py",
    "scripts/braggly-bra-trigger.py",
    "scripts/braggly-brao-trigger.py",
    "scripts/braggly-install-brao-alias.sh",
    "scripts/braggly-install-bra.sh",
    ".opencode/plugins/braggly-dispatch/index.ts",
    "docs/BRA-001-protocol.md",
    "docs/issue-template.md",
    "docs/operations.md",
    "docs/mac-codex-install.md",
    "docs/INSTALL-FROM-GITHUB.md",
    "tests/test_braggly_protocol.py",
}


class InstallerError(RuntimeError):
    """Błąd instalacji/aktualizacji protokołu."""


def _now_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _validate_relpath(relpath: str) -> str:
    if not relpath or relpath.startswith("/") or "\\" in relpath:
        raise InstallerError(f"Niedozwolona ścieżka w protokole: {relpath!r}")
    parts = relpath.split("/")
    if any(part in ("", ".", "..") for part in parts):
        raise InstallerError(f"Niedozwolona ścieżka w protokole: {relpath!r}")
    for part in parts:
        if part in FORBIDDEN_PARTS or part.startswith(".env"):
            raise InstallerError(
                f"Protokół nie może zawierać pliku sekretów/konfiguracji DEV: {relpath!r}"
            )
    if relpath in ALLOWED_ROOT_FILES:
        return relpath
    if relpath.startswith(ALLOWED_PREFIXES):
        if relpath.startswith(".opencode/") and not relpath.startswith(".opencode/plugins/"):
            raise InstallerError(f"Niedozwolona ścieżka .opencode w protokole: {relpath!r}")
        return relpath
    raise InstallerError(f"Niedozwolona ścieżka w protokole: {relpath!r}")


def _http_get(url: str, *, accept: str | None = None) -> bytes:
    headers = {"User-Agent": "braggly-protocol-install/1"}
    if accept:
        headers["Accept"] = accept
    request = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=HTTP_TIMEOUT) as response:
            data = response.read(MAX_FILE_BYTES + 1)
    except urllib.error.HTTPError as exc:
        raise InstallerError(f"GitHub zwrócił HTTP {exc.code} dla {url}") from exc
    except urllib.error.URLError as exc:
        raise InstallerError(f"Błąd sieci przy pobieraniu {url}: {exc.reason}") from exc
    if len(data) > MAX_FILE_BYTES:
        raise InstallerError(f"Plik z GitHuba przekracza limit rozmiaru: {url}")
    return data


def _github_json(url: str) -> dict:
    raw = _http_get(url, accept="application/vnd.github+json")
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise InstallerError(f"Niepoprawna odpowiedź JSON z GitHuba dla {url}") from exc
    if not isinstance(payload, dict):
        raise InstallerError(f"Nieoczekiwana odpowiedź GitHub API dla {url}")
    return payload


def _fetch_from_github(repo: str, ref: str) -> tuple[dict[str, bytes], bytes, str]:
    """Zwraca (pliki workspace rel->bytes, install.py bytes, commit_sha)."""
    repo_quoted = urllib.parse.quote(repo, safe="/")
    ref_quoted = urllib.parse.quote(ref, safe="")
    commit = _github_json(f"https://api.github.com/repos/{repo_quoted}/commits/{ref_quoted}")
    commit_sha = commit.get("sha")
    if not isinstance(commit_sha, str) or len(commit_sha) != 40:
        raise InstallerError(f"GitHub nie zwrócił SHA commita dla ref={ref!r}")
    tree = _github_json(
        f"https://api.github.com/repos/{repo_quoted}/git/trees/{commit_sha}?recursive=1"
    )
    if tree.get("truncated"):
        raise InstallerError("Drzewo GitHuba jest ucięte; nie mogę bezpiecznie pobrać protokołu.")
    entries = tree.get("tree")
    if not isinstance(entries, list):
        raise InstallerError("GitHub nie zwrócił listy plików drzewa.")

    paths: list[tuple[str, str]] = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        entry_path = entry.get("path")
        if not isinstance(entry_path, str) or entry.get("type") != "blob":
            continue
        if entry_path == INSTALLER_REPO_PATH or entry_path.startswith(WORKSPACE_PREFIX):
            paths.append((entry_path, entry.get("sha") if isinstance(entry.get("sha"), str) else ""))

    files: dict[str, bytes] = {}
    installer_bytes: bytes | None = None
    for full_path, _blob_sha in sorted(paths):
        encoded_path = urllib.parse.quote(full_path, safe="/")
        raw_url = f"https://raw.githubusercontent.com/{repo_quoted}/{commit_sha}/{encoded_path}"
        data = _http_get(raw_url)
        if full_path == INSTALLER_REPO_PATH:
            installer_bytes = data
            continue
        rel = full_path[len(WORKSPACE_PREFIX):]
        rel = _validate_relpath(rel)
        if rel in files:
            raise InstallerError(f"Duplikat pliku w protokole: {rel}")
        files[rel] = data
    if installer_bytes is None:
        raise InstallerError(f"Brak pliku {INSTALLER_REPO_PATH} w repozytorium {repo}@{ref}")
    _validate_required(files)
    return files, installer_bytes, commit_sha


def _resolve_local_source(source_dir: Path) -> tuple[Path, str | None]:
    source_dir = source_dir.expanduser().resolve()
    if (source_dir / PROTOCOL_DIR_NAME / "workspace").is_dir():
        protocol_dir = source_dir / PROTOCOL_DIR_NAME
        repo_root: Path | None = source_dir
    elif (source_dir / "workspace").is_dir():
        protocol_dir = source_dir
        repo_root = source_dir.parent
    else:
        raise InstallerError(
            f"Katalog źródłowy nie zawiera {PROTOCOL_DIR_NAME}/workspace: {source_dir}"
        )
    return protocol_dir, _local_commit_sha(repo_root)


def _local_commit_sha(repo_root: Path | None) -> str | None:
    if repo_root is None or not (repo_root / ".git").exists():
        return None
    try:
        result = subprocess.run(
            ["git", "-C", str(repo_root), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=False,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    value = result.stdout.strip()
    if result.returncode == 0 and len(value) == 40:
        return value
    return None


def _fetch_from_source_dir(source_dir: Path) -> tuple[dict[str, bytes], bytes, str | None]:
    protocol_dir, commit_sha = _resolve_local_source(source_dir)
    workspace = protocol_dir / "workspace"
    files: dict[str, bytes] = {}
    for path in sorted(workspace.rglob("*")):
        if path.is_symlink():
            raise InstallerError(f"Symlink w źródle protokołu nie jest dozwolony: {path}")
        if not path.is_file():
            continue
        rel = path.relative_to(workspace).as_posix()
        rel = _validate_relpath(rel)
        files[rel] = path.read_bytes()
    installer_path = protocol_dir / "install.py"
    if not installer_path.is_file():
        raise InstallerError(f"Brak pliku {installer_path}")
    _validate_required(files)
    return files, installer_path.read_bytes(), commit_sha


def _validate_required(files: dict[str, bytes]) -> None:
    missing = sorted(REQUIRED_FILES - set(files))
    if missing:
        raise InstallerError("Brak wymaganych plików protokołu: " + ", ".join(missing))
    config_raw = files["config/braggly-protocol.json"]
    try:
        config = json.loads(config_raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise InstallerError("Niepoprawny JSON w config/braggly-protocol.json") from exc
    if not isinstance(config, dict) or config.get("schema") != "braggly-protocol-config-v1":
        raise InstallerError("Niepoprawny schemat config/braggly-protocol.json")
    sync = config.get("sync")
    if not isinstance(sync, dict) or sync.get("schema") != "braggly-sync-config-v1":
        raise InstallerError("Brak poprawnej sekcji sync w config/braggly-protocol.json")


def _opencode_config_bytes(root: Path) -> bytes:
    plugin_dir = str((root / ".opencode" / "plugins" / "braggly-dispatch").resolve())
    payload = {
        "$schema": "https://opencode.ai/config.json",
        "plugins": [plugin_dir],
    }
    text = (
        "// Managed by Braggly BRA-001 (workspace plugin promptu brao; ścieżka absolutna).\n"
        + json.dumps(payload, ensure_ascii=False, indent=2)
        + "\n"
    )
    return text.encode("utf-8")


def _mode_for(relpath: str) -> int:
    if relpath.startswith("scripts/") and (relpath.endswith(".py") or relpath.endswith(".sh")):
        return 0o755
    return 0o644


def _atomic_write(path: Path, data: bytes, mode: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, tmp_name = tempfile.mkstemp(
        prefix=f".{path.name}.tmp-", dir=str(path.parent)
    )
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp_name, mode)
        os.replace(tmp_name, path)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def install_protocol(
    *,
    root: Path,
    repo: str = DEFAULT_REPO,
    ref: str = DEFAULT_REF,
    source_dir: Path | None = None,
    dry_run: bool = False,
) -> dict:
    root = root.expanduser().resolve()
    if not root.is_dir():
        raise InstallerError(f"Katalog workspace nie istnieje: {root}")

    if source_dir is not None:
        files, installer_bytes, commit_sha = _fetch_from_source_dir(source_dir)
        source_kind = f"local:{source_dir.expanduser().resolve()}"
    else:
        files, installer_bytes, commit_sha = _fetch_from_github(repo, ref)
        source_kind = f"github:{repo}@{ref}"

    plan: dict[str, bytes] = dict(files)
    plan[".opencode/opencode.jsonc"] = _opencode_config_bytes(root)
    plan["scripts/braggly-protocol-install.py"] = installer_bytes
    for rel in plan:
        if rel in GENERATED_FILES:
            continue
        _validate_relpath(rel)

    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    backup_dir = root / ".braggly" / "backups" / f"protocol-{timestamp}"
    actions: list[tuple[str, str]] = []
    backups: list[str] = []
    created = updated = unchanged = 0
    managed_hashes: dict[str, str] = {}

    for rel in sorted(plan):
        data = plan[rel]
        target = root / rel
        managed_hashes[rel] = _sha256(data)
        if target.is_file() and target.read_bytes() == data:
            actions.append(("UNCHANGED", rel))
            unchanged += 1
            continue
        if dry_run:
            action = "WOULD_UPDATE" if target.exists() else "WOULD_CREATE"
            actions.append((action, rel))
            continue
        if target.exists():
            if not target.is_file():
                raise InstallerError(f"Cel nie jest plikiem: {target}")
            backup = backup_dir / rel
            backup.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(target, backup)
            backups.append(str(backup))
            action = "UPDATE"
            updated += 1
        else:
            action = "CREATE"
            created += 1
        _atomic_write(target, data, _mode_for(rel))
        actions.append((action, rel))

    metadata_path = root / ".braggly" / "protocol-version.json"
    metadata = {
        "schema": "braggly-protocol-install-v1",
        "source_repo": repo,
        "source_ref": ref,
        "source": source_kind,
        "commit_sha": commit_sha,
        "installed_at": _now_utc(),
        "managed_files": managed_hashes,
    }
    if not dry_run:
        metadata_data = (json.dumps(metadata, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        _atomic_write(metadata_path, metadata_data, 0o644)

    return {
        "ok": True,
        "dry_run": dry_run,
        "root": str(root),
        "source": source_kind,
        "commit_sha": commit_sha,
        "created": created,
        "updated": updated,
        "unchanged": unchanged,
        "backups": backups,
        "backup_dir": str(backup_dir),
        "metadata_path": str(metadata_path),
        "actions": [{"action": action, "path": rel} for action, rel in actions],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="braggly-protocol-install.py",
        description=(
            "Instaluje/aktualizuje protokół Braggly BRA-001 z GitHuba "
            "(kielak1/braggly, domyślnie gałąź lai-control) w katalogu workspace."
        ),
    )
    parser.add_argument(
        "--root",
        default=os.environ.get("BRAGGLY_ROOT", DEFAULT_ROOT),
        help=(
            "katalog workspace Braggly (domyślnie na macOS ~/projekty/braggly, "
            "na VM Linux ~/projekty-opencode/braggly; można też ustawić BRAGGLY_ROOT)"
        ),
    )
    parser.add_argument("--repo", default=DEFAULT_REPO, help=f"repozytorium GitHub (domyślnie {DEFAULT_REPO})")
    parser.add_argument(
        "--ref",
        default=os.environ.get("BRAGGLY_PROTOCOL_REF", DEFAULT_REF),
        help=f"gałąź/tag/SHA protokołu w GitHubie (domyślnie {DEFAULT_REF})",
    )
    parser.add_argument(
        "--source-dir",
        help="opcjonalnie: lokalny checkout repozytorium/katalog braggly-protocol (offline/testy)",
    )
    parser.add_argument("--dry-run", action="store_true", help="pokaż plan bez zapisu plików")
    args = parser.parse_args(argv)

    try:
        result = install_protocol(
            root=Path(args.root),
            repo=args.repo,
            ref=args.ref,
            source_dir=Path(args.source_dir) if args.source_dir else None,
            dry_run=args.dry_run,
        )
    except InstallerError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    for item in result["actions"]:
        print(f"{item['action']} {item['path']}")
    if result["dry_run"]:
        print(
            f"DRY-RUN: source={result['source']} commit={result['commit_sha'] or 'local'} "
            f"root={result['root']} (bez zapisu)"
        )
    else:
        print(
            "Podsumowanie: "
            f"utworzono={result['created']} zaktualizowano={result['updated']} "
            f"bez_zmian={result['unchanged']} kopie_zapasowe={len(result['backups'])}"
        )
        print(
            f"Źródło: {result['source']} commit={result['commit_sha'] or 'local'} "
            f"root={result['root']}"
        )
        if result["backups"]:
            print(f"Kopie zapasowe zmienionych plików: {result['backup_dir']}")
        print(f"Metadane wersji: {result['metadata_path']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
