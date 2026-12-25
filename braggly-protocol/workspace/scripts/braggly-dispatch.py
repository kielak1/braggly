#!/usr/bin/env python3
"""Protokół Braggly (BRA-001) — dyspozycje i raporty przez GitHub Issues.

Centrum dyspozycji i raportów: Issues w ``kielak1/braggly``.
Wykonawcy: ``bra`` (Codex na Mac Studio) i ``brao`` (OpenCode w VM ``lai-agent``).

Stan dyspozycji jest przechowywany w etykietach Issue:
  status:approved -> status:in-progress -> status:review | status:blocked

Treść dyspozycji (blok JSON ```braggly-dispatch``` w Issue) jest własnością
właściciela i nie jest modyfikowana przez wykonawcę. Wykonawca dopisuje
komentarze z ukrytymi markerami idempotencji i zmienia wyłącznie etykiety
statusu. Issue nigdy nie jest zamykane przez protokół ani wykonawcę.

Uwaga o atomowości: GitHub Issues API nie oferuje transakcyjnego CAS dla
etykiet i komentarzy. Protokół używa lokalnej blokady plikowej (flock),
deterministycznego ``claim_id``, markera komentarza, zapisu digestu dyspozycji
oraz odczytu weryfikującego po zapisie. Etykieta ``executor:*`` przypisuje
Issue do jednego wykonawcy, a lokalna blokada serializuje równoległe sesje na
tym samym hoście. Konflikt między hostami jest wykrywany przy weryfikacji
i wymaga decyzji właściciela; protokół nigdy nie nadpisuje cudzego przejęcia.
"""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import hashlib
import importlib.util
import json
import os
import platform as platform_module
import re
import socket
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator
from urllib.parse import quote

SCHEMA = "braggly-dispatch-v1"
PROJECT = "BRA"
DEFAULT_CONFIG = Path(__file__).resolve().parent.parent / "config" / "braggly-protocol.json"
ROOT = Path(__file__).resolve().parent.parent

OPENCODE_INSTRUCTION_MARKER = "<!-- braggly-opencode-dispatch-contract:v1 -->"
CODEX_INSTRUCTION_MARKER = "<!-- braggly-codex-dispatch-contract:v1 -->"
OPENCODE_SECTION = "## 3. Protokół komunikacyjny Braggly (BRA-001)"

REQUIRED_FIELDS = (
    "schema",
    "dispatch_id",
    "executor",
    "owner_approved",
    "repos",
    "scope",
    "acceptance",
    "permissions",
)
DISPATCH_ID_RE = re.compile(r"^BRA-[A-Za-z0-9][A-Za-z0-9._-]*$")
CLAIM_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{1,}$")
HEX40_RE = re.compile(r"^[0-9a-f]{40}$")
HOSTNAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
REPO_NAME_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
ATTR_RE = re.compile(r"([a-z_]+)=([^\s]+)")
CLAIM_MARKER_RE = re.compile(r"<!--\s*braggly-claim\s+(.*?)\s*-->", re.DOTALL)
REPORT_MARKER_RE = re.compile(r"<!--\s*braggly-report\s+(.*?)\s*-->", re.DOTALL)
DISPATCH_BLOCK_RE = re.compile(
    r"(?m)^```braggly-dispatch[ \t]*\r?\n(.*?)\r?\n```[ \t]*(?=\r?$)",
    re.DOTALL | re.MULTILINE,
)
HTTP_STATUS_RE = re.compile(r"HTTP(?:/[\d.]+)?\s+(\d{3})", re.IGNORECASE)


class ProtocolError(Exception):
    """Błąd protokołu Braggly."""


class ConflictError(ProtocolError):
    """Konflikt stanu/claimu — brak zgody na automatyczne nadpisanie."""


class IssueClosedError(ProtocolError):
    """Issue jest zamknięte — decyzję o zamknięciu podjął właściciel."""


class NoActiveDispatchError(ProtocolError):
    """Brak aktywnej dyspozycji dla wykonawcy."""


class AmbiguousDispatchError(ProtocolError):
    """Więcej niż jedna aktywna dyspozycja dla wykonawcy."""


class GitHubAPIError(ProtocolError):
    """Błąd wywołania GitHub API; opcjonalnie ze statusem HTTP."""

    def __init__(self, message: str, *, status: int | None = None):
        super().__init__(message)
        self.status = status


# ---------------------------------------------------------------------------
# Czas i narzędzia pomocnicze
# ---------------------------------------------------------------------------

def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def utc_date() -> str:
    return datetime.now(timezone.utc).date().isoformat()


def sha256_hex(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def canonical_dispatch_digest(data: dict[str, Any]) -> str:
    canonical = json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return sha256_hex(canonical)


def deterministic_claim_id(dispatch_id: str, executor: str, session_key: str) -> str:
    """Wyznacz deterministyczny claim_id dla dyspozycji, wykonawcy i sesji/hosta."""
    if not isinstance(dispatch_id, str) or not DISPATCH_ID_RE.fullmatch(dispatch_id):
        raise ProtocolError("Nieprawidłowy dispatch_id do wyliczenia claim_id.")
    if not isinstance(executor, str) or not executor.strip():
        raise ProtocolError("Pusty wykonawca do wyliczenia claim_id.")
    if not isinstance(session_key, str) or not session_key.strip():
        raise ProtocolError("Pusty klucz sesji/hosta do wyliczenia claim_id.")
    digest = hashlib.sha256(
        f"{dispatch_id}\0{executor}\0{session_key}".encode("utf-8")
    ).hexdigest()[:24]
    return f"{executor.upper()}-CLAIM-{digest}"


def _reject_duplicate_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ProtocolError(f"Duplikat klucza w JSON: {key!r}.")
        result[key] = value
    return result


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


def load_config(path: Path | str = DEFAULT_CONFIG) -> dict[str, Any]:
    config_path = Path(path)
    try:
        data = json.loads(config_path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ProtocolError(f"Nie można odczytać konfiguracji {config_path}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise ProtocolError(f"Konfiguracja {config_path} nie jest poprawnym JSON: {exc}") from exc
    if not isinstance(data, dict) or data.get("schema") != "braggly-protocol-config-v1":
        raise ProtocolError("Nieprawidłowy schemat konfiguracji Braggly.")
    if data.get("issue_schema") != SCHEMA:
        raise ProtocolError(f"Konfiguracja musi używać issue_schema={SCHEMA!r}.")
    executors = data.get("executors")
    repos = data.get("repos")
    status_labels = data.get("status_labels")
    if not isinstance(executors, dict) or not executors:
        raise ProtocolError("Konfiguracja musi zawierać niepusty obiekt executors.")
    if not isinstance(repos, dict) or not repos:
        raise ProtocolError("Konfiguracja musi zawierać niepusty obiekt repos.")
    if not isinstance(status_labels, dict):
        raise ProtocolError("Konfiguracja musi zawierać obiekt status_labels.")
    if not isinstance(data.get("github_repo"), str) or not REPO_NAME_RE.fullmatch(
        data["github_repo"]
    ):
        raise ProtocolError("Pole github_repo musi mieć format GitHub owner/repository.")
    for status in ("approved", "in-progress", "review", "blocked"):
        if not isinstance(status_labels.get(status), str) or not status_labels[status]:
            raise ProtocolError(f"Brak etykiety statusu dla {status!r}.")
    labels_seen: set[str] = set()
    for executor_id, cfg in executors.items():
        if not isinstance(cfg, dict):
            raise ProtocolError(f"Konfiguracja wykonawcy {executor_id!r} nie jest obiektem.")
        for field in ("alias", "kind", "platform", "label"):
            if not isinstance(cfg.get(field), str) or not cfg[field].strip():
                raise ProtocolError(f"Wykonawca {executor_id!r} wymaga pola {field!r}.")
        if cfg["kind"] not in ("codex", "opencode"):
            raise ProtocolError(f"Nieznany rodzaj wykonawcy {executor_id!r}: {cfg['kind']!r}.")
        if cfg["platform"] not in ("Darwin", "Linux"):
            raise ProtocolError(f"Nieznana platforma wykonawcy {executor_id!r}: {cfg['platform']!r}.")
        hosts = cfg.get("hosts", [])
        if not isinstance(hosts, list) or any(
            not isinstance(h, str) or not HOSTNAME_RE.fullmatch(h) for h in hosts
        ):
            raise ProtocolError(f"Pole hosts wykonawcy {executor_id!r} jest nieprawidłowe.")
        if cfg["label"] in labels_seen:
            raise ProtocolError(f"Zdublowana etykieta wykonawcy: {cfg['label']!r}.")
        labels_seen.add(cfg["label"])
        branch = cfg.get("branch")
        if branch is not None and not _valid_branch_name(branch):
            raise ProtocolError(f"Nieprawidłowa gałąź wykonawcy {executor_id!r}: {branch!r}.")
        workspace = cfg.get("workspace")
        if workspace is not None and (
            not isinstance(workspace, str)
            or not workspace.strip()
            or any(ch in workspace for ch in "\r\n\x00")
        ):
            raise ProtocolError(f"Pole workspace wykonawcy {executor_id!r} jest nieprawidłowe.")
        dev = cfg.get("dev", {})
        if not isinstance(dev, dict):
            raise ProtocolError(f"Pole dev wykonawcy {executor_id!r} musi być obiektem.")
    status_values = [str(v) for v in status_labels.values()]
    if len(set(status_values)) != len(status_values):
        raise ProtocolError("Etykiety statusów muszą być unikalne.")
    for repo_key, repo_cfg in repos.items():
        if not isinstance(repo_cfg, dict):
            raise ProtocolError(f"Konfiguracja repozytorium {repo_key!r} nie jest obiektem.")
        if not isinstance(repo_cfg.get("repo"), str) or not REPO_NAME_RE.fullmatch(repo_cfg["repo"]):
            raise ProtocolError(f"Pole repo repozytorium {repo_key!r} jest nieprawidłowe.")
        repo_path = repo_cfg.get("path")
        if (
            not isinstance(repo_path, str)
            or not repo_path
            or repo_path.startswith("/")
            or repo_path.startswith("\\")
            or ".." in Path(repo_path).parts
        ):
            raise ProtocolError(f"Pole path repozytorium {repo_key!r} musi być bezpieczną ścieżką względną.")
    _validate_sync_config(data)
    return data


def _validate_sync_config(config: dict[str, Any]) -> None:
    """Waliduj sekcję sync wspólnie z mechanizmem scripts/braggly-sync.py."""
    sync_path = Path(__file__).resolve().parent / "braggly-sync.py"
    spec = importlib.util.spec_from_file_location("braggly_sync_dispatch_validation", sync_path)
    if spec is None or spec.loader is None:
        raise ProtocolError(f"Nie można załadować walidatora synchronizacji: {sync_path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    try:
        spec.loader.exec_module(module)
        module.validate_sync_config(config)
    except ProtocolError:
        raise
    except Exception as exc:  # noqa: BLE001 - mapuj błąd walidatora na ProtocolError
        raise ProtocolError(f"Nieprawidłowa konfiguracja synchronizacji: {exc}") from exc


def _workspace_root(root: Path | str | None = None) -> Path:
    if root is None:
        return ROOT
    return Path(root).resolve()


def resolve_executor(
    explicit: str | None,
    config: dict[str, Any],
    *,
    platform_name: str | None = None,
    hostname: str | None = None,
) -> str:
    if explicit:
        if explicit not in config["executors"]:
            raise ProtocolError(
                f"Nieznany wykonawca {explicit!r}; dozwoleni: {sorted(config['executors'])}."
            )
        return explicit
    plat = platform_name or platform_module.system()
    host = (hostname or socket.gethostname()).strip().lower()
    matches: list[str] = []
    for executor_id, cfg in config["executors"].items():
        if cfg.get("platform") != plat:
            continue
        hosts = [str(h).lower() for h in (cfg.get("hosts") or [])]
        if hosts and host not in hosts:
            continue
        matches.append(executor_id)
    if len(matches) == 1:
        return matches[0]
    raise ProtocolError(
        "Nie można jednoznacznie ustalić lokalnego wykonawcy "
        f"(platforma={plat!r}, host={host!r}); podaj --executor."
    )


def validate_executor_environment(
    executor: str,
    config: dict[str, Any],
    *,
    platform_name: str | None = None,
    hostname: str | None = None,
) -> None:
    if executor not in config["executors"]:
        raise ProtocolError(f"Nieznany wykonawca {executor!r}.")
    cfg = config["executors"][executor]
    plat = platform_name or platform_module.system()
    host = (hostname or socket.gethostname()).strip()
    if cfg.get("platform") != plat:
        raise ProtocolError(
            f"Wykonawca {executor} wymaga platformy {cfg.get('platform')!r}, "
            f"a bieżąca to {plat!r}."
        )
    hosts = [str(h).lower() for h in (cfg.get("hosts") or [])]
    if hosts and host.lower() not in hosts:
        raise ProtocolError(
            f"Host {host!r} nie jest dopuszczony dla wykonawcy {executor} "
            f"(dozwolone: {', '.join(hosts)})."
        )


def validate_instruction_files(root: Path, config: dict[str, Any], executor: str | None = None) -> None:
    """Sprawdź obecność i rozdzielenie instrukcji obu wykonawców."""
    del config, executor  # walidacja jest wspólna dla obu protokołów
    opencode_file = root / "AGENTS.opencode.md"
    codex_file = root / "AGENTS.md"
    try:
        opencode_text = opencode_file.read_text(encoding="utf-8")
    except OSError as exc:
        raise ProtocolError(f"Nie można odczytać AGENTS.opencode.md: {exc}") from exc
    try:
        codex_text = codex_file.read_text(encoding="utf-8")
    except OSError as exc:
        raise ProtocolError(f"Nie można odczytać AGENTS.md: {exc}") from exc

    required_opencode = (
        OPENCODE_INSTRUCTION_MARKER,
        OPENCODE_SECTION,
        "brao",
        "braggly-dispatch.py",
        "braggly-sync.py",
        "braggly-start.py",
        "braggly-brao-trigger.py",
        "kielak1/braggly",
        "lai/development",
    )
    missing_opencode = [item for item in required_opencode if item not in opencode_text]
    if missing_opencode:
        raise ProtocolError(
            "AGENTS.opencode.md jest niekompletny lub nie rozdziela protokołów "
            f"(brak: {', '.join(missing_opencode)})."
        )
    first_line = codex_text.splitlines()[0] if codex_text.splitlines() else ""
    required_codex = (
        CODEX_INSTRUCTION_MARKER,
        "braggly-dispatch.py",
        "braggly-sync.py",
        "braggly-bra-trigger.py",
        "kielak1/braggly",
        "~/projekty/braggly",
        "codex-ds",
        "alias bra='tmux new-session -A -s bra",
    )
    missing_codex = [item for item in required_codex if item not in codex_text]
    if missing_codex or "Codex" not in first_line or "Braggly" not in first_line:
        raise ProtocolError(
            "AGENTS.md nie potwierdza instrukcji Codexa dla Braggly "
            f"(brak: {', '.join(missing_codex) or 'nagłówek Codex/Braggly'})."
        )


# ---------------------------------------------------------------------------
# Parsowanie dyspozycji z Issue
# ---------------------------------------------------------------------------

def parse_dispatch_body(body: Any, *, allowed_executors: set[str] | None = None) -> dict[str, Any]:
    if not isinstance(body, str) or not body.strip():
        raise ProtocolError("Issue nie ma treści z blokiem ```braggly-dispatch.")
    matches = DISPATCH_BLOCK_RE.findall(body)
    if not matches:
        raise ProtocolError("Brak bloku ```braggly-dispatch z JSON w treści Issue.")
    if len(matches) > 1:
        raise ProtocolError("W treści Issue jest więcej niż jeden blok ```braggly-dispatch.")
    raw = matches[0].strip()
    try:
        data = json.loads(raw, object_pairs_hook=_reject_duplicate_pairs)
    except ProtocolError:
        raise
    except json.JSONDecodeError as exc:
        raise ProtocolError(f"Blok ```braggly-dispatch nie jest poprawnym JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise ProtocolError("Dyspozycja w bloku ```braggly-dispatch musi być obiektem JSON.")

    missing = [field for field in REQUIRED_FIELDS if field not in data]
    if missing:
        raise ProtocolError("Brak wymaganych pól dyspozycji: " + ", ".join(missing) + ".")
    errors: list[str] = []
    if data.get("schema") != SCHEMA:
        errors.append(f"Pole 'schema' musi być równe {SCHEMA!r}.")
    dispatch_id = data.get("dispatch_id")
    if not isinstance(dispatch_id, str) or not DISPATCH_ID_RE.fullmatch(dispatch_id):
        errors.append("Pole 'dispatch_id' musi mieć postać BRA-... (dozwolone litery, cyfry, . _ -).")
    executor = data.get("executor")
    allowed = allowed_executors or {"bra", "brao"}
    if not isinstance(executor, str) or executor not in allowed:
        errors.append("Pole 'executor' musi wskazywać skonfigurowanego wykonawcę.")
    if data.get("owner_approved") is not True:
        errors.append("Pole 'owner_approved' musi być booleanem true (zatwierdzenie właściciela).")
    repos = data.get("repos")
    if not isinstance(repos, list) or not repos:
        errors.append("Pole 'repos' musi być niepustą listą: backend i/lub frontend.")
    else:
        seen: set[str] = set()
        for item in repos:
            if not isinstance(item, str) or item not in ("backend", "frontend"):
                errors.append(f"Nieprawidłowy wpis w 'repos': {item!r} (dozwolone: backend, frontend).")
            elif item in seen:
                errors.append(f"Duplikat wpisu w 'repos': {item!r}.")
            else:
                seen.add(item)
    for field in ("scope", "acceptance", "permissions"):
        value = data.get(field)
        if not isinstance(value, str) or not value.strip():
            errors.append(f"Pole '{field}' musi być niepustym tekstem.")
        elif "\x00" in value:
            errors.append(f"Pole '{field}' zawiera niedozwolony znak NUL.")
    if "base_branch" in data and data["base_branch"] is not None:
        if not _valid_branch_name(data["base_branch"]):
            errors.append("Pole 'base_branch', jeśli podane, musi być poprawną nazwą gałęzi.")
    if "prod_approved" in data and not isinstance(data["prod_approved"], bool):
        errors.append("Pole 'prod_approved', jeśli podane, musi być booleanem (osobna zgoda na PROD).")
    if errors:
        raise ProtocolError("; ".join(errors))
    return data


def _parse_marker(attrs_text: str) -> dict[str, str]:
    attrs: dict[str, str] = {}
    for key, value in ATTR_RE.findall(attrs_text):
        attrs[key] = value
    return attrs


def parse_claim_markers(body: Any) -> list[dict[str, str]]:
    if not isinstance(body, str):
        return []
    markers: list[dict[str, str]] = []
    for match in CLAIM_MARKER_RE.finditer(body):
        attrs = _parse_marker(match.group(1))
        if attrs:
            markers.append(attrs)
    return markers


def parse_report_markers(body: Any) -> list[dict[str, str]]:
    if not isinstance(body, str):
        return []
    markers: list[dict[str, str]] = []
    for match in REPORT_MARKER_RE.finditer(body):
        attrs = _parse_marker(match.group(1))
        if attrs:
            markers.append(attrs)
    return markers


@dataclass
class IssueContext:
    issue: dict[str, Any]
    number: int
    title: str
    url: str
    body: str
    state: str
    labels: list[str]
    dispatch: dict[str, Any]
    dispatch_digest: str
    executor: str
    executor_label: str
    status: str
    status_label: str
    comments: list[dict[str, Any]]

    @property
    def dispatch_id(self) -> str:
        return str(self.dispatch["dispatch_id"])

    @property
    def closed(self) -> bool:
        return self.state != "open"


def _issue_url(issue: dict[str, Any], number: int, repo: str) -> str:
    url = issue.get("html_url")
    if isinstance(url, str) and url.strip():
        return url
    return f"https://github.com/{repo}/issues/{number}"


def build_issue_context(
    issue: dict[str, Any],
    number: int,
    config: dict[str, Any],
    *,
    comments: list[dict[str, Any]] | None = None,
    require_open: bool = True,
) -> IssueContext:
    if not isinstance(issue, dict):
        raise ProtocolError("Nieprawidłowa odpowiedź API dla Issue.")
    if issue.get("pull_request"):
        raise ProtocolError(f"#{number} jest Pull Requestem, a nie Issue dyspozycji.")
    if type(number) is not int or number <= 0:
        raise ProtocolError("Nieprawidłowy numer Issue.")
    state = str(issue.get("state") or "")
    if state not in ("open", "closed"):
        raise ProtocolError(f"Nieznany stan Issue #{number}: {state!r}.")
    if require_open and state != "open":
        raise IssueClosedError(
            f"Issue #{number} jest zamknięte; zamknięcie oznacza decyzję właściciela. "
            "Protokół nie modyfikuje zamkniętych Issues."
        )
    labels_raw = issue.get("labels")
    if not isinstance(labels_raw, list):
        raise ProtocolError(f"API nie zwróciło etykiet Issue #{number}.")
    labels: list[str] = []
    for item in labels_raw:
        name = item.get("name") if isinstance(item, dict) else item
        if isinstance(name, str) and name.strip():
            labels.append(name.strip())
    dispatch = parse_dispatch_body(
        issue.get("body"), allowed_executors=set(config["executors"])
    )
    expected_executor = str(dispatch["executor"])

    executor_label_to_id = {
        str(cfg["label"]): executor_id
        for executor_id, cfg in config["executors"].items()
    }
    present_executor_labels = [label for label in labels if label in executor_label_to_id]
    if len(present_executor_labels) != 1:
        raise ProtocolError(
            f"Issue #{number} musi mieć dokładnie jedną etykietę wykonawcy "
            f"({', '.join(sorted(executor_label_to_id))}); "
            f"obecne: {present_executor_labels or 'brak'}."
        )
    executor = executor_label_to_id[present_executor_labels[0]]
    if executor != expected_executor:
        raise ProtocolError(
            f"Niespójność wykonawcy Issue #{number}: treść wskazuje {expected_executor!r}, "
            f"etykieta wskazuje {executor!r}."
        )

    status_label_to_name = {
        str(label): name for name, label in config["status_labels"].items()
    }
    present_status_labels = [label for label in labels if label in status_label_to_name]
    if len(present_status_labels) != 1:
        raise ProtocolError(
            f"Issue #{number} musi mieć dokładnie jedną etykietę statusu "
            f"({', '.join(sorted(status_label_to_name))}); "
            f"obecne: {present_status_labels or 'brak'}."
        )
    status_label = present_status_labels[0]
    status = status_label_to_name[status_label]

    dispatch_branch = dispatch.get("base_branch")
    config_branch = config["executors"][executor].get("branch")
    if dispatch_branch is not None and config_branch and dispatch_branch != config_branch:
        raise ProtocolError(
            f"Dyspozycja Issue #{number} wskazuje base_branch={dispatch_branch!r}, "
            f"a skonfigurowana gałąź wykonawcy {executor!r} to {config_branch!r}."
        )

    title = issue.get("title")
    title = title.strip() if isinstance(title, str) and title.strip() else f"Issue #{number}"
    return IssueContext(
        issue=issue,
        number=number,
        title=title,
        url=_issue_url(issue, number, str(config["github_repo"])),
        body=str(issue.get("body") or ""),
        state=state,
        labels=labels,
        dispatch=dispatch,
        dispatch_digest=canonical_dispatch_digest(dispatch),
        executor=executor,
        executor_label=present_executor_labels[0],
        status=status,
        status_label=status_label,
        comments=list(comments or []),
    )


def _labels_from_issue(issue: dict[str, Any]) -> list[str]:
    labels: list[str] = []
    for item in issue.get("labels") or []:
        name = item.get("name") if isinstance(item, dict) else item
        if isinstance(name, str) and name.strip():
            labels.append(name.strip())
    return labels


# ---------------------------------------------------------------------------
# Klient GitHub API przez gh
# ---------------------------------------------------------------------------

def _extract_http_status(stdout: str, stderr: str) -> int | None:
    for text in (stderr, stdout):
        match = HTTP_STATUS_RE.search(text or "")
        if match:
            return int(match.group(1))
    return None


class GitHubAPI:
    """Minimalny klient GitHub Issues przez ``gh api``."""

    def __init__(self, repo: str, *, runner: Any = None):
        self.repo = repo
        self._runner = runner or subprocess.run

    def _run(
        self,
        method: str,
        url: str,
        payload: dict[str, Any] | None = None,
    ) -> Any:
        command = ["gh", "api", "-X", method, url]
        input_text: str | None = None
        if payload is not None:
            command += ["--input", "-"]
            input_text = json.dumps(payload, ensure_ascii=False)
        try:
            result = self._runner(
                command,
                input=input_text,
                capture_output=True,
                text=True,
                check=False,
            )
        except OSError as exc:
            raise ProtocolError(f"Nie można uruchomić gh: {exc}") from exc
        if result.returncode != 0:
            status = _extract_http_status(result.stdout, result.stderr)
            detail = (result.stderr or result.stdout or "brak szczegółów").strip()
            if len(detail) > 1500:
                detail = detail[:1500] + "…"
            prefix = f"Wywołanie GitHub API ({method} {url}) nie powiodło"
            if status is not None:
                raise GitHubAPIError(f"{prefix}: HTTP {status}: {detail}", status=status)
            raise GitHubAPIError(f"{prefix}: {detail}")
        stdout = result.stdout.strip()
        if not stdout:
            return {}
        try:
            return json.loads(stdout)
        except json.JSONDecodeError as exc:
            raise ProtocolError(f"Nieprawidłowa odpowiedź JSON API GitHub: {exc}") from exc

    def get_issue(self, number: int) -> dict[str, Any]:
        payload = self._run("GET", f"repos/{self.repo}/issues/{number}")
        if not isinstance(payload, dict):
            raise ProtocolError(f"API nie zwróciło obiektu Issue #{number}.")
        return payload

    def _paginate(self, path: str, label: str) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        page = 1
        while True:
            separator = "&" if "?" in path else "?"
            payload = self._run("GET", f"{path}{separator}per_page=100&page={page}")
            if not isinstance(payload, list):
                raise ProtocolError(f"API nie zwróciło listy {label}.")
            batch = [item for item in payload if isinstance(item, dict)]
            items.extend(batch)
            if len(payload) < 100:
                break
            page += 1
            if page > 1000:
                raise ProtocolError(f"Zbyt wiele stron {label}.")
        return items

    def list_issues(
        self,
        *,
        state: str = "open",
        labels: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        query = f"state={quote(state)}"
        labels_param = ",".join(labels or [])
        if labels_param:
            query += f"&labels={quote(labels_param, safe='')}"
        return self._paginate(f"repos/{self.repo}/issues?{query}", "Issues")

    def list_issue_comments(self, issue: int) -> list[dict[str, Any]]:
        return self._paginate(f"repos/{self.repo}/issues/{issue}/comments", f"komentarzy Issue #{issue}")

    def post_issue_comment(self, issue: int, body: str) -> dict[str, Any]:
        payload = self._run(
            "POST",
            f"repos/{self.repo}/issues/{issue}/comments",
            {"body": body},
        )
        if not isinstance(payload, dict):
            raise ProtocolError(f"API nie zwróciło komentarza Issue #{issue}.")
        cid = payload.get("id")
        url = payload.get("html_url") or payload.get("url")
        if not url and cid is not None:
            url = f"https://github.com/{self.repo}/issues/{issue}#issuecomment-{cid}"
        if not url:
            raise ProtocolError(f"API nie zwróciło URL/id komentarza Issue #{issue}.")
        return {
            "id": cid,
            "url": str(url),
            "body": str(payload.get("body") or body),
        }

    def update_issue_labels(self, issue: int, labels: list[str]) -> dict[str, Any]:
        payload = self._run(
            "PATCH",
            f"repos/{self.repo}/issues/{issue}",
            {"labels": labels},
        )
        if not isinstance(payload, dict):
            raise ProtocolError(f"API nie zwróciło zaktualizowanego Issue #{issue}.")
        return payload

    def list_labels(self) -> list[dict[str, Any]]:
        return self._paginate(f"repos/{self.repo}/labels", "etykiet")

    def create_label(self, name: str, color: str, description: str) -> dict[str, Any]:
        payload = self._run(
            "POST",
            f"repos/{self.repo}/labels",
            {"name": name, "color": color, "description": description},
        )
        if not isinstance(payload, dict):
            raise ProtocolError(f"API nie zwróciło utworzonej etykiety {name!r}.")
        return payload

    def update_label(self, name: str, color: str, description: str) -> dict[str, Any]:
        payload = self._run(
            "PATCH",
            f"repos/{self.repo}/labels/{quote(name, safe='')}",
            {"new_name": name, "color": color, "description": description},
        )
        if not isinstance(payload, dict):
            raise ProtocolError(f"API nie zwróciło zaktualizowanej etykiety {name!r}.")
        return payload


# ---------------------------------------------------------------------------
# Git / repozytoria
# ---------------------------------------------------------------------------

def _normalized_repository(url: str) -> str | None:
    value = url.strip()
    match = re.fullmatch(r"(?:https?://|ssh://)(?:[^/@]+@)?([^/:]+)[:/]([^#?]+)", value)
    if match:
        host, path = match.groups()
        if host.lower() != "github.com":
            return None
        return path.removesuffix(".git").strip("/").lower()
    match = re.fullmatch(r"(?:[^@]+@)?([^:]+):([^#?]+)", value)
    if match:
        host, path = match.groups()
        if host.lower() != "github.com":
            return None
        return path.removesuffix(".git").strip("/").lower()
    return None


def _run_git(path: Path, args: list[str], *, timeout: int = 60) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            ["git", "-C", str(path), *args],
            capture_output=True,
            text=True,
            check=False,
            timeout=timeout,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise ProtocolError(f"Nie można wykonać git w {path}: {exc}") from exc


def repo_snapshot(
    root: Path,
    repo_key: str,
    repo_cfg: dict[str, Any],
    *,
    expected_branch: str | None = None,
) -> dict[str, Any]:
    path = (root / str(repo_cfg["path"])).resolve()
    if not path.is_dir():
        raise ProtocolError(f"Brak katalogu repozytorium {repo_key}: {path}")
    top = _run_git(path, ["rev-parse", "--show-toplevel"])
    if top.returncode != 0:
        raise ProtocolError(f"Katalog {path} nie jest repozytorium Git.")
    try:
        top_path = Path(top.stdout.strip()).resolve()
    except OSError:
        top_path = None
    if top_path != path:
        raise ProtocolError(
            f"Katalog {path} nie jest głównym katalogiem repozytorium {repo_key} "
            f"(git toplevel={top.stdout.strip()!r})."
        )
    origin_proc = _run_git(path, ["remote", "get-url", "origin"])
    origin_url = origin_proc.stdout.strip() if origin_proc.returncode == 0 else None
    expected_repo = str(repo_cfg["repo"])
    origin_ok = bool(origin_url) and _normalized_repository(origin_url) == expected_repo.lower()
    if not origin_ok:
        raise ProtocolError(
            f"Origin repozytorium {repo_key} nie wskazuje na {expected_repo} "
            f"(jest: {origin_url!r})."
        )
    branch_proc = _run_git(path, ["branch", "--show-current"])
    branch = branch_proc.stdout.strip()
    if expected_branch and branch != expected_branch:
        raise ProtocolError(
            f"Repozytorium {repo_key} jest na gałęzi {branch or '(detached)'!r}, "
            f"a protokół wymaga istniejącej gałęzi {expected_branch!r} (bez tworzenia nowych gałęzi)."
        )
    head_proc = _run_git(path, ["rev-parse", "HEAD"])
    if head_proc.returncode != 0:
        raise ProtocolError(f"Nie można odczytać HEAD repozytorium {repo_key}.")
    head = head_proc.stdout.strip()
    if not HEX40_RE.fullmatch(head):
        raise ProtocolError(f"Nieprawidłowy HEAD repozytorium {repo_key}: {head!r}.")
    subject_proc = _run_git(path, ["log", "-1", "--format=%s"])
    head_subject = subject_proc.stdout.strip() if subject_proc.returncode == 0 else ""
    upstream_proc = _run_git(path, ["rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}"])
    upstream = upstream_proc.stdout.strip() if upstream_proc.returncode == 0 else None
    status_proc = _run_git(path, ["status", "--porcelain=v1", "--untracked-files=all"])
    if status_proc.returncode != 0:
        raise ProtocolError(f"Nie można odczytać git status repozytorium {repo_key}.")
    status_lines = [line.rstrip("\n") for line in status_proc.stdout.splitlines() if line.strip()]
    changed_files: list[str] = []
    modified_files: list[str] = []
    untracked_files: list[str] = []
    for line in status_lines:
        name = line[3:] if len(line) >= 4 else line.strip()
        changed_files.append(name)
        if line.startswith("??"):
            untracked_files.append(name)
        else:
            modified_files.append(name)
    return {
        "key": repo_key,
        "repo": expected_repo,
        "path": str(path),
        "branch": branch or None,
        "detached": not bool(branch),
        "head": head,
        "head_subject": head_subject,
        "upstream": upstream,
        "origin": origin_url,
        "origin_ok": origin_ok,
        "dirty": bool(status_lines),
        "status_lines": status_lines,
        "changed_files": changed_files,
        "modified_files": modified_files,
        "untracked_files": untracked_files,
    }


def snapshot_repos(
    root: Path,
    config: dict[str, Any],
    *,
    repos: list[str] | None = None,
    expected_branch: str | None = None,
) -> dict[str, dict[str, Any]]:
    keys = list(repos) if repos is not None else list(config["repos"].keys())
    result: dict[str, dict[str, Any]] = {}
    for key in keys:
        if key not in config["repos"]:
            raise ProtocolError(f"Nieznane repozytorium w konfiguracji: {key!r}.")
        result[key] = repo_snapshot(
            root, key, config["repos"][key], expected_branch=expected_branch
        )
    return result


def validate_workspace(
    root: Path,
    config: dict[str, Any],
    executor: str,
    *,
    full_snapshot: bool = False,
) -> dict[str, Any] | None:
    cfg = config["executors"][executor]
    expected_branch = cfg.get("branch")
    if full_snapshot:
        return snapshot_repos(root, config, expected_branch=expected_branch)
    for key, repo_cfg in config["repos"].items():
        repo_snapshot(root, key, repo_cfg, expected_branch=expected_branch)
    return None


def validate_commit_sha(
    root: Path,
    config: dict[str, Any],
    repo_key: str,
    sha: str | None,
) -> str | None:
    if not sha:
        return None
    value = sha.strip().lower()
    if not HEX40_RE.fullmatch(value):
        raise ProtocolError(
            f"--commit-{repo_key} musi być pełnym 40-znakowym SHA commitu (otrzymano {sha!r})."
        )
    if repo_key not in config["repos"]:
        raise ProtocolError(f"Nieznane repozytorium dla commit SHA: {repo_key}.")
    path = (root / str(config["repos"][repo_key]["path"])).resolve()
    exists = _run_git(path, ["cat-file", "-e", f"{value}^{{commit}}"])
    if exists.returncode != 0:
        raise ProtocolError(f"Commit {value} nie istnieje w repozytorium {repo_key}.")
    ancestor = _run_git(path, ["merge-base", "--is-ancestor", value, "HEAD"])
    if ancestor.returncode != 0:
        raise ProtocolError(
            f"Commit {value} nie należy do historii bieżącego HEAD repozytorium {repo_key}."
        )
    return value


def repo_changes_since(
    path: Path, base_sha: str | None, current_head: str
) -> dict[str, Any]:
    if not isinstance(base_sha, str) or not HEX40_RE.fullmatch(base_sha):
        return {
            "available": False,
            "reason": "brak SHA początkowego w komentarzu przejęcia",
            "base_sha": base_sha,
            "head": current_head,
            "commits": [],
            "files": [],
            "truncated": False,
        }
    exists = _run_git(path, ["cat-file", "-e", f"{base_sha}^{{commit}}"])
    if exists.returncode != 0:
        return {
            "available": False,
            "reason": "SHA początkowy nie istnieje w lokalnym repozytorium",
            "base_sha": base_sha,
            "head": current_head,
            "commits": [],
            "files": [],
            "truncated": False,
        }
    if base_sha == current_head:
        return {
            "available": True,
            "base_sha": base_sha,
            "head": current_head,
            "commits": [],
            "files": [],
            "truncated": False,
        }
    log_proc = _run_git(path, ["log", "--format=%H%x09%s", f"{base_sha}..{current_head}"])
    commits: list[dict[str, str]] = []
    if log_proc.returncode == 0:
        for line in log_proc.stdout.splitlines():
            if "\t" in line:
                commit_sha, subject = line.split("\t", 1)
                commits.append({"sha": commit_sha, "subject": subject})
            elif line.strip():
                commits.append({"sha": line.strip(), "subject": ""})
    diff_proc = _run_git(path, ["diff", "--name-status", f"{base_sha}..{current_head}"])
    files = [line for line in diff_proc.stdout.splitlines() if line.strip()] if diff_proc.returncode == 0 else []
    truncated = len(commits) > 100 or len(files) > 300
    return {
        "available": True,
        "base_sha": base_sha,
        "head": current_head,
        "commits": commits[:100],
        "files": files[:300],
        "truncated": truncated,
    }


# ---------------------------------------------------------------------------
# Protokół
# ---------------------------------------------------------------------------

class BragglyProtocol:
    def __init__(
        self,
        root: Path | str | None = None,
        config: dict[str, Any] | None = None,
        api: Any | None = None,
        *,
        platform_name: str | None = None,
        hostname: str | None = None,
        config_path: Path | str | None = None,
    ):
        self.root = _workspace_root(root)
        self.config = config if config is not None else load_config(config_path or DEFAULT_CONFIG)
        self.repo = str(self.config["github_repo"])
        self.api = api if api is not None else GitHubAPI(self.repo)
        self.platform_name = platform_name or platform_module.system()
        self.hostname = hostname or socket.gethostname()
        self.reports_dir = self.root / str(self.config.get("reports_dir", "reports"))
        self.state_dir = self.root / str(self.config.get("state_dir", ".braggly"))

    # -- pomocnicze ---------------------------------------------------------
    def _resolve_executor(self, explicit: str | None) -> str:
        return resolve_executor(
            explicit,
            self.config,
            platform_name=self.platform_name,
            hostname=self.hostname,
        )

    def _check_env(self, executor: str) -> None:
        validate_executor_environment(
            executor,
            self.config,
            platform_name=self.platform_name,
            hostname=self.hostname,
        )

    def _host_value(self, executor: str, host: str | None) -> str:
        host_value = (self.hostname if host is None else host).strip()
        if (
            not host_value
            or not HOSTNAME_RE.fullmatch(host_value)
            or any(ch in host_value for ch in "\r\n\x00")
        ):
            raise ProtocolError(
                "Pole host musi być poprawną nazwą hosta "
                "(litery, cyfry, kropka, myślnik, podkreślenie)."
            )
        cfg = self.config["executors"][executor]
        if cfg.get("hosts"):
            validate_executor_environment(
                executor, self.config, platform_name=self.platform_name, hostname=host_value
            )
        return host_value

    @contextlib.contextmanager
    def _issue_lock(self, issue: int) -> Iterator[None]:
        lock_dir = self.state_dir / "locks"
        try:
            lock_dir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise ProtocolError(f"Nie można utworzyć katalogu blokad {lock_dir}: {exc}") from exc
        lock_path = lock_dir / f"issue-{issue}.lock"
        try:
            handle = open(lock_path, "a+", encoding="utf-8")
        except OSError as exc:
            raise ProtocolError(f"Nie można otworzyć blokady {lock_path}: {exc}") from exc
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            yield
        finally:
            try:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
            finally:
                handle.close()

    def _load_context(
        self,
        number: int,
        *,
        require_open: bool = True,
        with_comments: bool = True,
    ) -> IssueContext:
        issue = self.api.get_issue(number)
        comments = self.api.list_issue_comments(number) if with_comments else []
        return build_issue_context(
            issue, number, self.config, comments=comments, require_open=require_open
        )

    def _claim_markers(self, comments: list[dict[str, Any]]) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = []
        for comment in comments:
            body = comment.get("body")
            for attrs in parse_claim_markers(body):
                result.append(
                    {
                        "attrs": attrs,
                        "comment_id": comment.get("id"),
                        "comment_url": comment.get("html_url") or comment.get("url"),
                    }
                )
        return result

    def _claims_for(
        self, ctx: IssueContext, *, executor: str | None = None
    ) -> list[dict[str, Any]]:
        result = []
        for marker in self._claim_markers(ctx.comments):
            attrs = marker["attrs"]
            if attrs.get("dispatch_id") != ctx.dispatch_id:
                continue
            if attrs.get("issue") not in (None, str(ctx.number)):
                continue
            if executor is not None and attrs.get("executor") != executor:
                continue
            result.append(marker)
        return result

    @staticmethod
    def _verify_claim_digest(ctx: IssueContext, marker: dict[str, Any]) -> None:
        marker_digest = marker["attrs"].get("dispatch_digest")
        if marker_digest != ctx.dispatch_digest:
            raise ConflictError(
                f"Treść dyspozycji Issue #{ctx.number} zmieniła się po jej przejęciu "
                "(digest dyspozycji nie zgadza się z komentarzem przejęcia). "
                "Wymagana decyzja właściciela; nie kontynuuję ani nie raportuję automatycznie."
            )

    def _report_comments(
        self, ctx: IssueContext, *, executor: str, claim_id: str
    ) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = []
        for comment in ctx.comments:
            body = comment.get("body")
            for attrs in parse_report_markers(body):
                if (
                    attrs.get("dispatch_id") == ctx.dispatch_id
                    and attrs.get("executor") == executor
                    and attrs.get("issue") == str(ctx.number)
                    and attrs.get("claim_id") == claim_id
                ):
                    result.append(
                        {
                            "attrs": attrs,
                            "comment_id": comment.get("id"),
                            "comment_url": comment.get("html_url") or comment.get("url"),
                            "body": body if isinstance(body, str) else "",
                        }
                    )
        return result

    def _patch_status(
        self,
        number: int,
        target_status: str,
        *,
        expected_executor: str,
        allowed_current: tuple[str, ...],
    ) -> IssueContext:
        fresh = self._load_context(number, require_open=True, with_comments=False)
        if fresh.executor != expected_executor:
            raise ConflictError(
                f"Etykieta wykonawcy Issue #{number} zmieniła się na {fresh.executor!r}; "
                "przerwano bez nadpisywania."
            )
        if fresh.status not in allowed_current:
            raise ConflictError(
                f"Status Issue #{number} zmienił się na {fresh.status!r} "
                f"(oczekiwano jednego z {allowed_current}); przerwano bez nadpisywania."
            )
        target_label = str(self.config["status_labels"][target_status])
        all_status_labels = set(str(v) for v in self.config["status_labels"].values())
        new_labels = [label for label in fresh.labels if label not in all_status_labels]
        new_labels.append(target_label)
        self.api.update_issue_labels(number, new_labels)
        verify = self._load_context(number, require_open=True, with_comments=False)
        if verify.status != target_status or verify.executor != expected_executor:
            raise ConflictError(
                f"Weryfikacja po zmianie etykiet Issue #{number} nie potwierdziła "
                f"statusu {target_status!r} / wykonawcy {expected_executor!r}."
            )
        return verify

    # -- komendy ------------------------------------------------------------
    def status(self, number: int) -> dict[str, Any]:
        ctx = self._load_context(number, require_open=False, with_comments=True)
        claims = self._claims_for(ctx)
        claim = claims[-1] if claims else None
        reports = self._report_comments(ctx, executor=ctx.executor, claim_id=claim["attrs"].get("claim_id", "")) if claim else []
        report = reports[-1] if reports else None
        return {
            "issue": ctx.number,
            "title": ctx.title,
            "url": ctx.url,
            "closed": ctx.closed,
            "state": ctx.state,
            "schema": ctx.dispatch.get("schema"),
            "dispatch_id": ctx.dispatch_id,
            "dispatch_digest": ctx.dispatch_digest,
            "executor": ctx.executor,
            "executor_label": ctx.executor_label,
            "status": ctx.status,
            "status_label": ctx.status_label,
            "owner_approved": ctx.dispatch.get("owner_approved"),
            "repos": ctx.dispatch.get("repos"),
            "base_branch": ctx.dispatch.get("base_branch")
            or self.config["executors"][ctx.executor].get("branch"),
            "labels": ctx.labels,
            "claim_id": claim["attrs"].get("claim_id") if claim else None,
            "claim_host": claim["attrs"].get("host") if claim else None,
            "claim_url": claim.get("comment_url") if claim else None,
            "claim_digest_matches": (
                claim["attrs"].get("dispatch_digest") == ctx.dispatch_digest if claim else None
            ),
            "report_url": report.get("comment_url") if report else None,
            "report_state": report["attrs"].get("state") if report else None,
        }

    def list_issues(self, executor: str | None = None) -> list[dict[str, Any]]:
        executor = self._resolve_executor(executor)
        cfg = self.config["executors"][executor]
        issues = self.api.list_issues(state="open", labels=[str(cfg["label"])])
        result: list[dict[str, Any]] = []
        for issue in issues:
            if issue.get("pull_request"):
                continue
            number = issue.get("number")
            if type(number) is not int:
                continue
            labels = _labels_from_issue(issue)
            status = None
            for name, label in self.config["status_labels"].items():
                if label in labels:
                    status = name
                    break
            result.append(
                {
                    "issue": number,
                    "title": issue.get("title"),
                    "url": issue.get("html_url"),
                    "status": status,
                    "executor": executor,
                    "labels": labels,
                }
            )
        return result

    def find_active(self, executor: str | None = None) -> dict[str, Any]:
        executor = self._resolve_executor(executor)
        self._check_env(executor)
        cfg = self.config["executors"][executor]
        issues = self.api.list_issues(state="open", labels=[str(cfg["label"])])
        active_label_set = {
            str(self.config["status_labels"][name]) for name in self.config["active_statuses"]
        }
        active: list[IssueContext] = []
        for issue in issues:
            if issue.get("pull_request"):
                continue
            number = issue.get("number")
            if type(number) is not int:
                continue
            labels = _labels_from_issue(issue)
            if not any(label in active_label_set for label in labels):
                continue
            ctx = build_issue_context(issue, number, self.config, require_open=True)
            if ctx.executor != executor:
                continue
            active.append(ctx)
        if not active:
            raise NoActiveDispatchError(
                "Brak aktywnej dyspozycji (status:approved lub status:in-progress) "
                f"dla wykonawcy {executor} w {self.repo}."
            )
        if len(active) > 1:
            nums = ", ".join(f"#{ctx.number} ({ctx.dispatch_id}, {ctx.status})" for ctx in active)
            raise AmbiguousDispatchError(
                f"Więcej niż jedna aktywna dyspozycja dla wykonawcy {executor}: {nums}. "
                "Właściciel musi pozostawić jedną aktywną dyspozycję."
            )
        ctx = active[0]
        # Pobierz komentarze wyłącznie dla wybranej aktywnej dyspozycji.
        comments = self.api.list_issue_comments(ctx.number)
        ctx = build_issue_context(
            ctx.issue, ctx.number, self.config, comments=comments, require_open=True
        )
        claims = self._claims_for(ctx, executor=executor)
        claim = claims[-1] if claims else None
        return {
            "issue": ctx.number,
            "title": ctx.title,
            "url": ctx.url,
            "dispatch_id": ctx.dispatch_id,
            "dispatch_digest": ctx.dispatch_digest,
            "executor": ctx.executor,
            "status": ctx.status,
            "executor_label": ctx.executor_label,
            "status_label": ctx.status_label,
            "claim_id": claim["attrs"].get("claim_id") if claim else None,
            "claim_host": claim["attrs"].get("host") if claim else None,
            "claim_digest_matches": (
                claim["attrs"].get("dispatch_digest") == ctx.dispatch_digest if claim else None
            ),
        }

    def validate(self, number: int) -> dict[str, Any]:
        ctx = self._load_context(number, require_open=False, with_comments=False)
        message = (
            f"OK: schema={ctx.dispatch['schema']}, dispatch_id={ctx.dispatch_id}, "
            f"executor={ctx.executor}, state={ctx.status}"
        )
        return {
            "ok": True,
            "message": message,
            "issue": ctx.number,
            "url": ctx.url,
            "dispatch_id": ctx.dispatch_id,
            "dispatch_digest": ctx.dispatch_digest,
            "executor": ctx.executor,
            "state": ctx.status,
            "closed": ctx.closed,
            "base_branch": ctx.dispatch.get("base_branch")
            or self.config["executors"][ctx.executor].get("branch"),
        }

    def claim(
        self,
        number: int,
        *,
        dispatch_id: str | None = None,
        claim_id: str | None = None,
        executor: str | None = None,
        host: str | None = None,
        session_key: str | None = None,
    ) -> dict[str, Any]:
        executor = self._resolve_executor(executor)
        self._check_env(executor)
        cfg = self.config["executors"][executor]
        host_value = self._host_value(executor, host)
        if claim_id is not None and not CLAIM_ID_RE.fullmatch(claim_id):
            raise ProtocolError(f"Nieprawidłowy claim_id: {claim_id!r}.")
        if dispatch_id is not None and not DISPATCH_ID_RE.fullmatch(dispatch_id):
            raise ProtocolError(f"Nieprawidłowy dispatch_id: {dispatch_id!r}.")

        with self._issue_lock(number):
            ctx = self._load_context(number, require_open=True)
            if ctx.executor != executor:
                raise ProtocolError(
                    f"Dyspozycja #{number} należy do wykonawcy {ctx.executor!r}, "
                    f"a próbuje ją przejąć {executor!r}; nie przejmuj cudzych dyspozycji."
                )
            if dispatch_id is not None and ctx.dispatch_id != dispatch_id:
                raise ConflictError(
                    f"Dyspozycja #{number} ma dispatch_id {ctx.dispatch_id!r}, "
                    f"a oczekiwano {dispatch_id!r}; nie przejmuję innej dyspozycji."
                )
            if claim_id is None:
                claim_id = deterministic_claim_id(
                    ctx.dispatch_id, executor, session_key or host_value
                )

            claims = self._claims_for(ctx, executor=executor)
            matching = [
                m for m in claims if m["attrs"].get("claim_id") == claim_id
            ]
            others = [m for m in claims if m["attrs"].get("claim_id") != claim_id]

            if ctx.status in self.config["terminal_statuses"]:
                if matching and not others:
                    raise ProtocolError(
                        f"Dyspozycja #{number} ma już stan końcowy {ctx.status!r}; "
                        "nie wykonuje się ponownego przejęcia."
                    )
                raise ConflictError(
                    f"Dyspozycja #{number} ma już stan końcowy {ctx.status!r}; "
                    "nie można jej przejąć."
                )
            for marker in claims:
                self._verify_claim_digest(ctx, marker)

            repo_state = validate_workspace(self.root, self.config, executor, full_snapshot=True)
            assert repo_state is not None
            backend_head = repo_state["backend"]["head"]
            frontend_head = repo_state["frontend"]["head"]

            if ctx.status == "in-progress":
                if matching and not others:
                    marker = matching[-1]
                    return {
                        "issue": number,
                        "dispatch_id": ctx.dispatch_id,
                        "dispatch_digest": ctx.dispatch_digest,
                        "claim_id": claim_id,
                        "executor": executor,
                        "host": marker["attrs"].get("host", host_value),
                        "state": "in-progress",
                        "resumed": True,
                        "comment_id": marker["comment_id"],
                        "comment_url": marker["comment_url"],
                    }
                if others:
                    raise ConflictError(
                        f"Dyspozycja #{number} jest już przejęta (in-progress) przez inny "
                        "claim_id. Nie nadpisuj aktywnej pracy; właściciel decyduje dalej."
                    )
                raise ConflictError(
                    f"Dyspozycja #{number} ma status in-progress, ale brak komentarza "
                    "przejęcia z bieżącym claim_id; wymagana decyzja właściciela."
                )
            if ctx.status != "approved":
                raise ConflictError(
                    f"Dyspozycja #{number} ma status {ctx.status!r}; przejęcie możliwe "
                    "wyłącznie ze stanu approved."
                )
            if others:
                raise ConflictError(
                    f"W Issue #{number} istnieje już komentarz przejęcia z innym "
                    "claim_id; nie nadpisuję go. Właściciel musi utworzyć nową dyspozycję."
                )
            if matching:
                # Poprzedni POST komentarza się udał, ale aktualizacja etykiet nie.
                self._patch_status(
                    number, "in-progress",
                    expected_executor=executor, allowed_current=("approved", "in-progress"),
                )
                marker = matching[-1]
                return {
                    "issue": number,
                    "dispatch_id": ctx.dispatch_id,
                    "dispatch_digest": ctx.dispatch_digest,
                    "claim_id": claim_id,
                    "executor": executor,
                    "host": marker["attrs"].get("host", host_value),
                    "state": "in-progress",
                    "resumed": True,
                    "label_retry": True,
                    "comment_id": marker["comment_id"],
                    "comment_url": marker["comment_url"],
                }

            claimed_at = utc_now()
            body = build_claim_comment(
                dispatch_id=ctx.dispatch_id,
                issue=number,
                executor=executor,
                alias=str(cfg["alias"]),
                host=host_value,
                claim_id=claim_id,
                claimed_at=claimed_at,
                dispatch_digest=ctx.dispatch_digest,
                backend_head=backend_head,
                frontend_head=frontend_head,
            )
            comment = self.api.post_issue_comment(number, body)
            self._patch_status(
                number, "in-progress",
                expected_executor=executor, allowed_current=("approved", "in-progress"),
            )
            verify = self._load_context(number, require_open=True)
            all_markers = self._claims_for(verify, executor=executor)
            foreign_markers = [
                m for m in all_markers if m["attrs"].get("claim_id") != claim_id
            ]
            if foreign_markers:
                raise ConflictError(
                    f"Po przejęciu Issue #{number} wykryto równoległy komentarz przejęcia "
                    "z innym claim_id; nie kontynuuję automatycznie. Wymagana decyzja właściciela."
                )
            markers = [
                m for m in all_markers
                if m["attrs"].get("claim_id") == claim_id
            ]
            if verify.status != "in-progress" or not markers:
                raise ConflictError(
                    f"Weryfikacja po przejęciu Issue #{number} nie potwierdziła "
                    "statusu in-progress i komentarza przejęcia."
                )
            self._verify_claim_digest(verify, markers[-1])
            return {
                "issue": number,
                "dispatch_id": ctx.dispatch_id,
                "dispatch_digest": ctx.dispatch_digest,
                "claim_id": claim_id,
                "executor": executor,
                "host": host_value,
                "state": "in-progress",
                "resumed": False,
                "backend_head": backend_head,
                "frontend_head": frontend_head,
                "comment_id": comment.get("id"),
                "comment_url": comment.get("url"),
            }

    def handoff(
        self,
        number: int,
        *,
        dispatch_id: str,
        claim_id: str,
        executor: str | None = None,
        host: str | None = None,
        include_repo_state: bool = True,
    ) -> dict[str, Any]:
        executor = self._resolve_executor(executor)
        self._check_env(executor)
        host_value = self._host_value(executor, host)
        if not DISPATCH_ID_RE.fullmatch(dispatch_id or ""):
            raise ProtocolError(f"Nieprawidłowy dispatch_id: {dispatch_id!r}.")
        if not CLAIM_ID_RE.fullmatch(claim_id or ""):
            raise ProtocolError(f"Nieprawidłowy claim_id: {claim_id!r}.")
        ctx = self._load_context(number, require_open=True)
        if ctx.executor != executor:
            raise ProtocolError(
                f"Dyspozycja #{number} należy do wykonawcy {ctx.executor!r}, "
                f"nie do {executor!r}."
            )
        if ctx.dispatch_id != dispatch_id:
            raise ConflictError(
                f"Dyspozycja #{number} ma dispatch_id {ctx.dispatch_id!r}, "
                f"a oczekiwano {dispatch_id!r}."
            )
        if ctx.status != "in-progress":
            raise ConflictError(
                f"Dyspozycja #{number} ma status {ctx.status!r}; handoff wymaga in-progress."
            )
        all_claim_markers = self._claims_for(ctx, executor=executor)
        claim_markers = [
            m for m in all_claim_markers
            if m["attrs"].get("claim_id") == claim_id
        ]
        if not claim_markers:
            raise ConflictError(
                f"Brak potwierdzonego komentarza przejęcia dla Issue #{number}, "
                f"dispatch_id={dispatch_id!r}, claim_id={claim_id!r}."
            )
        if any(m["attrs"].get("claim_id") != claim_id for m in all_claim_markers):
            raise ConflictError(
                f"Issue #{number} ma więcej niż jeden komentarz przejęcia z różnymi "
                "claim_id; handoff zatrzymany do decyzji właściciela."
            )
        marker = claim_markers[-1]
        self._verify_claim_digest(ctx, marker)
        claim_host = marker["attrs"].get("host", "")
        if claim_host and host_value and claim_host != host_value:
            raise ConflictError(
                f"Handoff z hosta {host_value!r} nie zgadza się z hostem przejęcia "
                f"{claim_host!r}."
            )
        cfg = self.config["executors"][executor]
        repo_state = (
            validate_workspace(self.root, self.config, executor, full_snapshot=True)
            if include_repo_state
            else None
        )
        dispatch = ctx.dispatch
        base_branch = dispatch.get("base_branch") or cfg.get("branch")
        result: dict[str, Any] = {
            "schema": dispatch["schema"],
            "project": self.config.get("project", PROJECT),
            "github_repo": self.repo,
            "issue": ctx.number,
            "issue_title": ctx.title,
            "issue_url": ctx.url,
            "dispatch_id": dispatch["dispatch_id"],
            "dispatch_digest": ctx.dispatch_digest,
            "claim_id": claim_id,
            "executor": executor,
            "alias": cfg["alias"],
            "executor_kind": cfg["kind"],
            "host": claim_host or host_value,
            "state": "in-progress",
            "status": ctx.status,
            "status_label": ctx.status_label,
            "repos": list(dispatch["repos"]),
            "base_branch": base_branch,
            "scope": dispatch["scope"],
            "acceptance": dispatch["acceptance"],
            "permissions": dispatch["permissions"],
            "dev": cfg.get("dev", {}),
            "repo_state": repo_state,
            "claim_comment_url": marker["comment_url"],
            "reports_dir": str(self.reports_dir),
        }
        result["prompt"] = render_handoff_prompt(result)
        return result

    def report(
        self,
        number: int,
        *,
        state: str,
        claim_id: str,
        results: str | None = None,
        dev_check: str | None = None,
        note: str | None = None,
        commit_backend: str | None = None,
        commit_frontend: str | None = None,
        executor: str | None = None,
        host: str | None = None,
    ) -> dict[str, Any]:
        if state not in ("reported", "blocked"):
            raise ProtocolError("Stan raportu musi być 'reported' albo 'blocked'.")
        executor = self._resolve_executor(executor)
        self._check_env(executor)
        host_value = self._host_value(executor, host)
        if not CLAIM_ID_RE.fullmatch(claim_id or ""):
            raise ProtocolError("Pole claim_id jest wymagane i musi być poprawnym identyfikatorem.")
        results = results if isinstance(results, str) else ""
        dev_check = dev_check if isinstance(dev_check, str) else ""
        note = note if isinstance(note, str) else ""
        if state == "reported":
            if not results.strip():
                raise ProtocolError("Stan reported wymaga niepustych wyników testów (--results).")
            if not dev_check.strip():
                raise ProtocolError(
                    "Stan reported wymaga opisu weryfikacji DEV (--dev-check). "
                    "Jeśli DEV nie dotyczy zmiany, wpisz jawnie NOT APPLICABLE i powód."
                )
        elif not note.strip():
            raise ProtocolError("Stan blocked wymaga uzasadnienia w --note.")

        cfg = self.config["executors"][executor]
        with self._issue_lock(number):
            ctx = self._load_context(number, require_open=True)
            if ctx.executor != executor:
                raise ProtocolError(
                    f"Dyspozycja #{number} należy do wykonawcy {ctx.executor!r}, "
                    f"nie do {executor!r}."
                )
            all_claim_markers = self._claims_for(ctx, executor=executor)
            claim_markers = [
                m for m in all_claim_markers
                if m["attrs"].get("claim_id") == claim_id
            ]
            if not claim_markers:
                raise ProtocolError(
                    f"Brak zgodności claim_id dla Issue #{number} i wykonawcy {executor!r}. "
                    "Raport może złożyć wyłącznie właściciel aktywnego przejęcia."
                )
            if any(m["attrs"].get("claim_id") != claim_id for m in all_claim_markers):
                raise ConflictError(
                    f"Issue #{number} ma więcej niż jeden komentarz przejęcia z różnymi "
                    "claim_id; raport zatrzymany do decyzji właściciela."
                )
            marker = claim_markers[-1]
            self._verify_claim_digest(ctx, marker)
            claim_host = marker["attrs"].get("host") or host_value
            if host_value != claim_host:
                raise ConflictError(
                    f"Raport z hosta {host_value!r} nie zgadza się z hostem przejęcia "
                    f"{claim_host!r}."
                )
            if ctx.status == "approved":
                raise ProtocolError(
                    f"Dyspozycja #{number} nie została jeszcze przejęta (status approved)."
                )
            if ctx.status not in ("in-progress", "review", "blocked"):
                raise ProtocolError(f"Nieoczekiwany status Issue #{number}: {ctx.status!r}.")
            target_status = "review" if state == "reported" else "blocked"
            existing_reports = self._report_comments(ctx, executor=executor, claim_id=claim_id)
            for report_marker in existing_reports:
                if report_marker["attrs"].get("dispatch_digest") != ctx.dispatch_digest:
                    raise ConflictError(
                        f"Komentarz raportu Issue #{number} ma inny digest dyspozycji; "
                        "wymagana decyzja właściciela."
                    )
            if ctx.status in self.config["terminal_statuses"]:
                if ctx.status != target_status:
                    raise ConflictError(
                        f"Issue #{number} ma już stan końcowy {ctx.status!r}; "
                        f"nie można zapisać raportu ze stanem {state!r}."
                    )
                if not existing_reports:
                    raise ProtocolError(
                        f"Issue #{number} ma status końcowy {ctx.status!r}, ale brak "
                        "opublikowanego raportu z markerem; wymagana decyzja właściciela."
                    )
                existing = existing_reports[-1]
                if existing["attrs"].get("state") != state:
                    raise ConflictError(
                        f"Istniejący raport Issue #{number} ma stan "
                        f"{existing['attrs'].get('state')!r}, a podano {state!r}."
                    )
                local_path = self._write_local_report(existing["body"], ctx.dispatch_id, number)
                return {
                    "issue": number,
                    "dispatch_id": ctx.dispatch_id,
                    "claim_id": claim_id,
                    "executor": executor,
                    "host": claim_host,
                    "state": state,
                    "status": ctx.status,
                    "status_label": ctx.status_label,
                    "reused": True,
                    "report_url": existing.get("comment_url") or "",
                    "comment_id": existing.get("comment_id"),
                    "report_path": str(local_path),
                    "issue_closed": ctx.closed,
                }

            repo_state = validate_workspace(self.root, self.config, executor, full_snapshot=True)
            assert repo_state is not None
            if existing_reports:
                existing = existing_reports[-1]
                if existing["attrs"].get("state") != state:
                    raise ConflictError(
                        f"Istniejący raport Issue #{number} ma stan "
                        f"{existing['attrs'].get('state')!r}, a podano {state!r}."
                    )
                body = existing["body"]
                comment_url = existing.get("comment_url") or ""
                comment_id = existing.get("comment_id")
                reused = True
                local_path = self._write_local_report(body, ctx.dispatch_id, number)
            else:
                commit_backend = validate_commit_sha(
                    self.root, self.config, "backend", commit_backend
                )
                commit_frontend = validate_commit_sha(
                    self.root, self.config, "frontend", commit_frontend
                )
                repo_changes: dict[str, dict[str, Any]] = {}
                for key in ("backend", "frontend"):
                    snap = repo_state[key]
                    marker_key = "backend_head" if key == "backend" else "frontend_head"
                    repo_changes[key] = repo_changes_since(
                        Path(snap["path"]), marker["attrs"].get(marker_key), snap["head"]
                    )
                body = build_report_body(
                    dispatch=ctx.dispatch,
                    issue=number,
                    issue_title=ctx.title,
                    issue_url=ctx.url,
                    executor=executor,
                    alias=str(cfg["alias"]),
                    host=claim_host,
                    claim_id=claim_id,
                    state=state,
                    dispatch_id=ctx.dispatch_id,
                    dispatch_digest=ctx.dispatch_digest,
                    repo_state=repo_state,
                    repo_changes=repo_changes,
                    commit_backend=commit_backend,
                    commit_frontend=commit_frontend,
                    results=results,
                    dev_check=dev_check,
                    note=note,
                    dev_cfg=cfg.get("dev", {}),
                )
                reused = False
                local_path = self._write_local_report(body, ctx.dispatch_id, number)
                try:
                    comment = self.api.post_issue_comment(number, body)
                except ProtocolError as exc:
                    # Jeśli POST się udał, ale odpowiedź zaginęła, znajdź komentarz.
                    fresh = self._load_context(number, require_open=True)
                    found = self._report_comments(fresh, executor=executor, claim_id=claim_id)
                    if not found:
                        raise ProtocolError(
                            f"Nie udało się potwierdzić publikacji raportu Issue #{number}: {exc}. "
                            f"Lokalny raport zapisano w {local_path}; ponów report, aby "
                            "sprawdzić, czy komentarz już istnieje."
                        ) from exc
                    existing = found[-1]
                    body = existing["body"]
                    comment_url = existing.get("comment_url") or ""
                    comment_id = existing.get("comment_id")
                    reused = True
                    local_path = self._write_local_report(body, ctx.dispatch_id, number)
                else:
                    comment_url = str(comment["url"])
                    comment_id = comment.get("id")
                    markers = parse_report_markers(comment.get("body"))
                    if not any(
                        m.get("dispatch_id") == ctx.dispatch_id
                        and m.get("claim_id") == claim_id
                        and m.get("state") == state
                        and m.get("dispatch_digest") == ctx.dispatch_digest
                        for m in markers
                    ):
                        raise ProtocolError(
                            f"Opublikowany komentarz Issue #{number} nie zawiera markera raportu."
                        )

            verify = self._patch_status(
                number, target_status,
                expected_executor=executor, allowed_current=("in-progress",),
            )
            return {
                "issue": number,
                "dispatch_id": ctx.dispatch_id,
                "claim_id": claim_id,
                "executor": executor,
                "host": claim_host,
                "state": state,
                "status": verify.status,
                "status_label": verify.status_label,
                "reused": reused,
                "report_url": comment_url,
                "comment_id": comment_id,
                "report_path": str(local_path),
                "issue_closed": verify.closed,
            }

    def preflight(self, executor: str | None = None) -> dict[str, Any]:
        """Walidacja środowiska, instrukcji i repozytoriów bez kontaktu z GitHub."""
        executor = self._resolve_executor(executor)
        self._check_env(executor)
        validate_instruction_files(self.root, self.config, executor)
        snapshot = validate_workspace(self.root, self.config, executor, full_snapshot=True)
        return {
            "executor": executor,
            "platform": self.platform_name,
            "host": self.hostname,
            "repos": snapshot,
        }

    def pull(
        self,
        *,
        executor: str | None = None,
        claim_id: str | None = None,
        host: str | None = None,
        session_id: str | None = None,
    ) -> dict[str, Any]:
        executor = self._resolve_executor(executor)
        self._check_env(executor)
        validate_instruction_files(self.root, self.config, executor)
        validate_workspace(self.root, self.config, executor)
        active = self.find_active(executor)
        number = int(active["issue"])
        host_value = self._host_value(executor, host)
        if claim_id is None:
            # Domyślnie claim jest deterministyczny względem hosta, aby ponowne
            # uruchomienie aliasu (i promptu z nim związany) wznawiało ten sam
            # claim. Opcjonalny session_id pozwala rozdzielić sesje świadomie.
            key = session_id or host_value
            claim_id = deterministic_claim_id(str(active["dispatch_id"]), executor, key)
        claim_result = self.claim(
            number,
            dispatch_id=str(active["dispatch_id"]),
            claim_id=claim_id,
            executor=executor,
            host=host,
        )
        handoff = self.handoff(
            number,
            dispatch_id=str(active["dispatch_id"]),
            claim_id=claim_id,
            executor=executor,
            host=host,
        )
        handoff["claim"] = claim_result
        handoff["resumed"] = bool(claim_result.get("resumed"))
        return handoff

    def setup_labels(self) -> list[dict[str, Any]]:
        """Utwórz/zaktualizuj etykiety protokołu w repozytorium GitHub."""
        labels: list[tuple[str, str, str]] = [
            ("executor:bra", "1D76DB", "Dyspozycja Braggly dla Codexa (Mac Studio, alias bra)"),
            ("executor:brao", "5319E7", "Dyspozycja Braggly dla OpenCode (VM lai-agent, alias brao)"),
            ("status:approved", "0E8A16", "Zatwierdzona przez właściciela; gotowa do przejęcia"),
            ("status:in-progress", "FBCA04", "Przejęta przez wskazanego wykonawcę"),
            ("status:review", "0075CA", "Raport opublikowany; oczekuje odbioru właściciela"),
            ("status:blocked", "B60205", "Zablokowana; wymaga decyzji właściciela"),
        ]
        existing: dict[str, dict[str, Any]] = {}
        for item in self.api.list_labels():
            name = item.get("name") if isinstance(item, dict) else None
            if isinstance(name, str):
                existing[name] = item
        results: list[dict[str, Any]] = []
        for name, color, description in labels:
            current = existing.get(name)
            if current is None:
                try:
                    self.api.create_label(name, color, description)
                except GitHubAPIError as exc:
                    if exc.status != 422:
                        raise
                    # Wyścig: etykieta została utworzona równolegle. Odczytaj stan.
                    current = next(
                        (
                            item
                            for item in self.api.list_labels()
                            if isinstance(item, dict) and item.get("name") == name
                        ),
                        None,
                    )
                    if current is None:
                        raise
                    if (
                        str(current.get("color", "")).lower() != color.lower()
                        or str(current.get("description") or "") != description
                    ):
                        self.api.update_label(name, color, description)
                        results.append({"name": name, "action": "updated"})
                    else:
                        results.append({"name": name, "action": "unchanged"})
                    continue
                results.append({"name": name, "action": "created"})
            elif (
                str(current.get("color", "")).lower() != color.lower()
                or str(current.get("description") or "") != description
            ):
                self.api.update_label(name, color, description)
                results.append({"name": name, "action": "updated"})
            else:
                results.append({"name": name, "action": "unchanged"})
        return results

    def doctor(
        self, executor: str | None = None, *, check_github: bool = True
    ) -> dict[str, Any]:
        checks: list[dict[str, Any]] = []

        def record(name: str, ok: bool, detail: str) -> None:
            checks.append({"name": name, "ok": ok, "detail": detail})

        try:
            ex = self._resolve_executor(executor)
            record("executor", True, f"wykonawca={ex}")
        except ProtocolError as exc:
            record("executor", False, str(exc))
            return {"ok": False, "checks": checks}
        try:
            self._check_env(ex)
            workspace = self.config["executors"][ex].get("workspace")
            detail = f"platforma={self.platform_name}, host={self.hostname}"
            if workspace:
                detail += f", workspace={workspace}"
            record("environment", True, detail)
        except ProtocolError as exc:
            record("environment", False, str(exc))
        try:
            validate_instruction_files(self.root, self.config, ex)
            record("instructions", True, "AGENTS.md i AGENTS.opencode.md obecne i rozdzielone")
        except ProtocolError as exc:
            record("instructions", False, str(exc))
        try:
            snapshot = validate_workspace(self.root, self.config, ex, full_snapshot=True)
            assert snapshot is not None
            detail = "; ".join(
                f"{key}: branch={snap['branch']}, head={snap['head'][:12]}, dirty={snap['dirty']}"
                for key, snap in snapshot.items()
            )
            record("repositories", True, detail)
        except ProtocolError as exc:
            record("repositories", False, str(exc))
        if check_github:
            try:
                result = subprocess.run(
                    ["gh", "auth", "status"],
                    capture_output=True,
                    text=True,
                    check=False,
                    timeout=30,
                )
                record(
                    "github_auth",
                    result.returncode == 0,
                    (result.stdout or result.stderr).strip().splitlines()[0] if (result.stdout or result.stderr).strip() else "brak odpowiedzi",
                )
            except (OSError, subprocess.SubprocessError) as exc:
                record("github_auth", False, f"gh auth status: {exc}")
        ok = all(check["ok"] for check in checks)
        return {"ok": ok, "executor": ex, "checks": checks}

    def _report_file_for(self, dispatch_id: str, issue: int) -> Path:
        pattern = f"*-{dispatch_id}-issue-{issue}.md"
        try:
            self.reports_dir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise ProtocolError(f"Nie można utworzyć katalogu raportów: {exc}") from exc
        existing = sorted(self.reports_dir.glob(pattern))
        if existing:
            return existing[0]
        return self.reports_dir / f"{utc_date()}-{dispatch_id}-issue-{issue}.md"

    def _write_local_report(self, body: str, dispatch_id: str, issue: int) -> Path:
        path = self._report_file_for(dispatch_id, issue)
        try:
            old_mode = path.stat().st_mode & 0o777 if path.exists() else 0o644
            fd, tmp_name = tempfile.mkstemp(
                prefix=path.name + ".", suffix=".tmp", dir=str(path.parent)
            )
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as handle:
                    handle.write(body)
                    if not body.endswith("\n"):
                        handle.write("\n")
                    handle.flush()
                    os.fsync(handle.fileno())
                os.chmod(tmp_name, old_mode)
                os.replace(tmp_name, path)
            except Exception:
                try:
                    os.unlink(tmp_name)
                except OSError:
                    pass
                raise
        except OSError as exc:
            raise ProtocolError(f"Nie można zapisać lokalnego raportu {path}: {exc}") from exc
        return path


# ---------------------------------------------------------------------------
# Budowa treści komentarzy i raportów
# ---------------------------------------------------------------------------

def build_claim_comment(
    *,
    dispatch_id: str,
    issue: int,
    executor: str,
    alias: str,
    host: str,
    claim_id: str,
    claimed_at: str,
    dispatch_digest: str,
    backend_head: str,
    frontend_head: str,
) -> str:
    visible = "\n".join(
        [
            f"**Przejęcie dyspozycji Braggly** — `{dispatch_id}` (Issue #{issue})",
            "",
            f"- **Wykonawca**: `{executor}` (alias `{alias}`)",
            f"- **Host**: `{host}`",
            f"- **claim_id**: `{claim_id}`",
            f"- **Czas przejęcia (UTC)**: `{claimed_at}`",
            f"- **Status**: `status:in-progress`",
            f"- **Punkt startowy repo**: backend `{backend_head}`, frontend `{frontend_head}`",
            "",
            "Zakres i kryteria odbioru pochodzą wyłącznie z aktualnej treści Issue. "
            "Issue pozostaje otwarte do decyzji właściciela.",
        ]
    )
    marker = (
        f"<!-- braggly-claim dispatch_id={dispatch_id} executor={executor} "
        f"issue={issue} host={host} claim_id={claim_id} "
        f"dispatch_digest={dispatch_digest} backend_head={backend_head} "
        f"frontend_head={frontend_head} -->"
    )
    return f"{visible}\n\n{marker}\n"


def _escape_cell(value: str) -> str:
    return value.replace("|", "\\|").replace("\n", " ")


def _repo_table(
    repo_state: dict[str, dict[str, Any]],
    commit_backend: str | None,
    commit_frontend: str | None,
) -> list[str]:
    lines = [
        "| Repo | Gałąź | HEAD SHA | Upstream | Zmiany w drzewie | Commit raportu |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for key in ("backend", "frontend"):
        if key not in repo_state:
            continue
        snap = repo_state[key]
        changed = (
            ", ".join(f"`{f}`" for f in snap["changed_files"])
            if snap["changed_files"]
            else "brak (clean)"
        )
        if snap["dirty"]:
            changed = f"brudne: {changed}"
        commit = commit_backend if key == "backend" else commit_frontend
        commit_text = f"`{commit}`" if commit else "—"
        branch = snap.get("branch") or "(detached)"
        upstream = snap.get("upstream") or "brak"
        lines.append(
            f"| `{key}` (`{snap['repo']}`) | `{_escape_cell(str(branch))}` | "
            f"`{snap['head']}` | `{_escape_cell(str(upstream))}` | "
            f"{_escape_cell(changed)} | {commit_text} |"
        )
    return lines


def _render_repo_changes(
    repo_state: dict[str, dict[str, Any]],
    repo_changes: dict[str, dict[str, Any]],
) -> list[str]:
    lines: list[str] = []
    for key in ("backend", "frontend"):
        if key not in repo_state:
            continue
        snap = repo_state[key]
        changes = repo_changes.get(key) or {}
        lines += [f"### {key} (`{snap['repo']}`)", ""]
        lines.append(f"- **Aktualny HEAD**: `{snap['head']}` ({snap.get('head_subject', '')})")
        if snap.get("upstream"):
            lines.append(f"- **Upstream**: `{snap['upstream']}`")
        else:
            lines.append("- **Upstream**: brak")
        if not changes.get("available"):
            lines.append(
                "- **Zmiany commitów od przejęcia**: nie można wyznaczyć "
                f"({changes.get('reason') or 'brak danych'})"
            )
        else:
            commits = changes.get("commits") or []
            lines.append(
                f"- **Commity od przejęcia** (`{changes.get('base_sha')}`..`{snap['head']}`): "
                + (f"{len(commits)}" if commits else "brak")
            )
            if commits:
                for commit in commits:
                    lines.append(f"  - `{commit['sha']}` {commit['subject']}")
            files = changes.get("files") or []
            if files:
                lines.append("- **Pliki zmienione w commitach od przejęcia**:")
                for entry in files:
                    lines.append(f"  - `{entry}`")
            else:
                lines.append("- **Pliki zmienione w commitach od przejęcia**: brak")
            if changes.get("truncated"):
                lines.append("- **Uwaga**: lista zmian została skrócona (limit raportu).")
        if snap["changed_files"]:
            lines.append("- **Niezapisane zmiany w drzewie roboczym**:")
            for name in snap["changed_files"]:
                lines.append(f"  - `{name}`")
        else:
            lines.append("- **Niezapisane zmiany w drzewie roboczym**: brak (clean)")
        lines.append("")
    return lines


def build_report_body(
    *,
    dispatch: dict[str, Any],
    issue: int,
    issue_title: str,
    issue_url: str,
    executor: str,
    alias: str,
    host: str,
    claim_id: str,
    state: str,
    dispatch_id: str,
    dispatch_digest: str,
    repo_state: dict[str, dict[str, Any]],
    repo_changes: dict[str, dict[str, Any]],
    commit_backend: str | None,
    commit_frontend: str | None,
    results: str,
    dev_check: str,
    note: str,
    dev_cfg: dict[str, Any],
) -> str:
    title = f"Raport Braggly — {dispatch_id} (Issue #{issue}, {state})"
    lines = [
        f"# {title}",
        "",
        "## Metadane wykonania",
        "",
        f"- **Issue**: #{issue} — {issue_title} ({issue_url})",
        f"- **dispatch_id**: `{dispatch_id}`",
        f"- **dispatch_digest**: `{dispatch_digest}`",
        f"- **claim_id**: `{claim_id}`",
        f"- **Wykonawca**: `{executor}` (alias `{alias}`)",
        f"- **Host**: `{host}`",
        f"- **Stan raportu**: `{state}`",
        f"- **Status Issue po raporcie**: `{'status:review' if state == 'reported' else 'status:blocked'}`",
        f"- **Repozytoria z dyspozycji**: {', '.join(dispatch['repos'])}",
        f"- **Gałąź bazowa**: `{dispatch.get('base_branch') or 'zgodnie z konfiguracją wykonawcy'}`",
        "",
        "## Zakres z aktualnej dyspozycji",
        "",
        str(dispatch["scope"]).strip(),
        "",
        "## Kryteria odbioru z aktualnej dyspozycji",
        "",
        str(dispatch["acceptance"]).strip(),
        "",
        "## Uprawnienia z aktualnej dyspozycji",
        "",
        str(dispatch["permissions"]).strip(),
        "",
        "## Zmiany i SHA repozytoriów",
        "",
        *_repo_table(repo_state, commit_backend, commit_frontend),
        "",
        "Uwaga: raport odnotowuje rzeczywisty stan obu repozytoriów (także pliki "
        "lokalne DEV, np. `.env.local` — bez ich treści). Brak commitu w kolumnie "
        "oznacza brak nowego commitu dla tego repozytorium w ramach tej dyspozycji.",
        "",
        *_render_repo_changes(repo_state, repo_changes),
        "## Wyniki testów",
        "",
    ]
    text_results = results.strip()
    lines.extend(text_results.splitlines() if text_results else ["_Testy NOT RUN._"])
    lines += [
        "",
        "## Weryfikacja DEV",
        "",
    ]
    text_dev = dev_check.strip()
    lines.extend(text_dev.splitlines() if text_dev else ["_Brak weryfikacji DEV._"])
    if dev_cfg:
        lines += [
            "",
            "Adresy DEV przypisane wykonawcy (z konfiguracji protokołu): "
            + ", ".join(f"{name}: {url}" for name, url in sorted(dev_cfg.items())),
        ]
    lines += [
        "",
        "## Uwagi",
        "",
    ]
    text_note = note.strip()
    if text_note:
        lines.extend(f"- {line}" if line.strip() else "" for line in text_note.splitlines())
    else:
        lines.append("_Brak dodatkowych uwag._")
    lines += [
        "",
        "## Zasady odbioru",
        "",
        "- Raport opublikowany przez protokół Braggly (BRA-001); Issue pozostaje otwarte.",
        "- Zamknięcie Issue i oznaczenie odbioru należą wyłącznie do właściciela.",
        "- Publikacja raportu nie oznacza zamknięcia Issue ani odbioru technicznego.",
        "",
    ]
    visible = "\n".join(lines)
    digest = sha256_hex(visible)
    marker = (
        f"<!-- braggly-report dispatch_id={dispatch_id} executor={executor} "
        f"issue={issue} claim_id={claim_id} state={state} "
        f"dispatch_digest={dispatch_digest} digest={digest} -->"
    )
    return f"{visible}\n{marker}\n"


def render_handoff_prompt(handoff: dict[str, Any]) -> str:
    executor = str(handoff.get("executor", ""))
    alias = str(handoff.get("alias", ""))
    public_fields = (
        "schema", "project", "issue", "issue_title", "issue_url", "dispatch_id",
        "dispatch_digest", "claim_id", "executor", "alias", "executor_kind",
        "host", "state", "status", "repos", "base_branch", "scope", "acceptance",
        "permissions", "prod_approved", "dev", "github_repo",
        "reports_dir", "claim_comment_url",
    )
    task = {key: handoff.get(key) for key in public_fields if key in handoff}
    if isinstance(handoff.get("repo_state"), dict):
        task["repo_state_summary"] = {
            key: {
                "repo": snap.get("repo"),
                "branch": snap.get("branch"),
                "head": snap.get("head"),
                "dirty": snap.get("dirty"),
                "changed_files": snap.get("changed_files"),
            }
            for key, snap in handoff["repo_state"].items()
        }
    if executor == "brao":
        intro = (
            "Właściciel uruchomił alias `brao` i zatwierdził poniższą dyspozycję. "
            "Dyspozycja została pobrana i zweryfikowana z GitHub Issues w `kielak1/braggly`, "
            "a następnie przejęta przez protokół Braggly. Realizuj wyłącznie tę dyspozycję.\n\n"
            "Stosuj `AGENTS.opencode.md`; `AGENTS.md` opisuje wyłącznie protokół "
            "Codexa (alias `bra`). Nie przejmuj dyspozycji `executor:bra`, nie "
            "twórz nowych gałęzi, PR, repozytoriów, VM ani środowisk, nie "
            "modyfikuj PROD i nie ujawniaj sekretów. Po zmianie zaktualizuj własne "
            "DEV i zweryfikuj je; raport opublikuj przez `scripts/braggly-dispatch.py report`. "
            "Issue pozostaw otwarte do decyzji właściciela."
        )
    else:
        intro = (
            "Właściciel zatwierdził poniższą dyspozycję i użył wyzwalacza `bra` w "
            "działającym agencie (Codex albo codex-ds — niezależnie od wybranego "
            "dostawcy modelu; alias `bra` służy wyłącznie do wejścia do sesji tmux). "
            "Dyspozycja została pobrana i zweryfikowana z GitHub Issues w `kielak1/braggly`, "
            "a następnie przejęta przez protokół Braggly. Realizuj wyłącznie tę dyspozycję.\n\n"
            "Stosuj `AGENTS.md`; `AGENTS.opencode.md` opisuje wyłącznie protokół "
            "OpenCode (alias `brao`). Nie przejmuj dyspozycji `executor:brao`, nie "
            "twórz nowych gałęzi, PR, repozytoriów, VM ani środowisk, nie "
            "modyfikuj PROD i nie ujawniaj sekretów. Po zmianie zaktualizuj własne "
            "DEV i zweryfikuj je; raport opublikuj przez `scripts/braggly-dispatch.py report`. "
            "Issue pozostaw otwarte do decyzji właściciela."
        )
    return (
        intro
        + f"\n\nAlias: `{alias}`. JSON z bieżącą dyspozycją:\n\n"
        + "```json\n"
        + json.dumps(task, ensure_ascii=False, indent=2)
        + "\n```"
    )


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _read_text_option(value: str | None, file_path: str | None, label: str) -> str:
    if value is not None and file_path is not None:
        raise ProtocolError(f"Podaj albo --{label}, albo --{label}-file, nie oba.")
    if file_path:
        try:
            return Path(file_path).read_text(encoding="utf-8")
        except OSError as exc:
            raise ProtocolError(f"Nie można odczytać pliku {file_path}: {exc}") from exc
    return value or ""


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="braggly-dispatch.py",
        description="Protokół Braggly (BRA-001): dyspozycje i raporty w GitHub Issues.",
    )
    parser.add_argument("--root", default=None, help="katalog główny workspace Braggly")
    parser.add_argument("--config", default=None, help="ścieżka do config/braggly-protocol.json")
    sub = parser.add_subparsers(dest="command", required=True)

    p_status = sub.add_parser("status", help="stan wskazanego Issue lub lista Issues wykonawcy")
    p_status.add_argument("--issue", type=int, default=None)
    p_status.add_argument("--executor", choices=["bra", "brao"], default=None)

    p_list = sub.add_parser("list", help="lista otwartych Issues wykonawcy")
    p_list.add_argument("--executor", choices=["bra", "brao"], default=None)

    p_validate = sub.add_parser("validate", help="walidacja dyspozycji w Issue")
    p_validate.add_argument("--issue", type=int, required=True)
    p_validate.add_argument("--json", action="store_true", help="wypisz wynik jako JSON")

    p_find = sub.add_parser("find-active", help="znajdź jedną aktywną dyspozycję wykonawcy")
    p_find.add_argument("--executor", choices=["bra", "brao"], default=None)

    p_claim = sub.add_parser("claim", help="przejęcie dyspozycji approved -> in-progress")
    p_claim.add_argument("--issue", type=int, required=True)
    p_claim.add_argument("--executor", choices=["bra", "brao"], default=None)
    p_claim.add_argument("--host", default=None)
    p_claim.add_argument("--claim-id", default=None)
    p_claim.add_argument("--dispatch-id", default=None)
    p_claim.add_argument("--session-key", default=None)

    p_handoff = sub.add_parser("handoff", help="zweryfikowany zakres dla aktywnego claimu")
    p_handoff.add_argument("--issue", type=int, required=True)
    p_handoff.add_argument("--executor", choices=["bra", "brao"], default=None)
    p_handoff.add_argument("--host", default=None)
    p_handoff.add_argument("--claim-id", required=True)
    p_handoff.add_argument("--dispatch-id", required=True)

    p_pull = sub.add_parser("pull", help="find-active + claim + handoff (dla aliasu)")
    p_pull.add_argument("--executor", choices=["bra", "brao"], default=None)
    p_pull.add_argument("--host", default=None)
    p_pull.add_argument("--claim-id", default=None)
    p_pull.add_argument("--session-id", default=None)

    p_report = sub.add_parser("report", help="raport w Issue + lokalny raport w reports/")
    p_report.add_argument("--issue", type=int, required=True)
    p_report.add_argument("--state", choices=["reported", "blocked"], required=True)
    p_report.add_argument("--claim-id", required=True)
    p_report.add_argument("--executor", choices=["bra", "brao"], default=None)
    p_report.add_argument("--host", default=None)
    p_report.add_argument("--results", default=None)
    p_report.add_argument("--results-file", default=None)
    p_report.add_argument("--dev-check", default=None)
    p_report.add_argument("--dev-check-file", default=None)
    p_report.add_argument("--note", default=None)
    p_report.add_argument("--note-file", default=None)
    p_report.add_argument("--commit-backend", default=None)
    p_report.add_argument("--commit-frontend", default=None)

    p_repos = sub.add_parser("repos", help="stan obu repozytoriów (branch, SHA, zmiany)")
    p_repos.add_argument("--executor", choices=["bra", "brao"], default=None)

    sub.add_parser("setup-labels", help="utwórz/aktualizuj etykiety protokołu w GitHub")

    p_doctor = sub.add_parser("doctor", help="diagnostyka środowiska i protokołu")
    p_doctor.add_argument("--executor", choices=["bra", "brao"], default=None)
    p_doctor.add_argument("--offline", action="store_true", help="pomiń sprawdzanie gh auth")

    args = parser.parse_args(argv)
    try:
        config_path = Path(args.config) if args.config else DEFAULT_CONFIG
        config = load_config(config_path)
        root = Path(args.root).resolve() if args.root else ROOT
        protocol = BragglyProtocol(root=root, config=config)

        if args.command == "status":
            if args.issue is not None:
                print(json.dumps(protocol.status(args.issue), indent=2, ensure_ascii=False))
            else:
                print(json.dumps(protocol.list_issues(args.executor), indent=2, ensure_ascii=False))
            return 0
        if args.command == "list":
            print(json.dumps(protocol.list_issues(args.executor), indent=2, ensure_ascii=False))
            return 0
        if args.command == "validate":
            result = protocol.validate(args.issue)
            if args.json:
                print(json.dumps(result, indent=2, ensure_ascii=False))
            else:
                print(result["message"])
            return 0
        if args.command == "find-active":
            print(json.dumps(protocol.find_active(args.executor), indent=2, ensure_ascii=False))
            return 0
        if args.command == "claim":
            result = protocol.claim(
                args.issue,
                dispatch_id=args.dispatch_id,
                claim_id=args.claim_id,
                executor=args.executor,
                host=args.host,
                session_key=args.session_key,
            )
            print(json.dumps(result, indent=2, ensure_ascii=False))
            return 0
        if args.command == "handoff":
            result = protocol.handoff(
                args.issue,
                dispatch_id=args.dispatch_id,
                claim_id=args.claim_id,
                executor=args.executor,
                host=args.host,
            )
            print(json.dumps(result, indent=2, ensure_ascii=False))
            return 0
        if args.command == "pull":
            result = protocol.pull(
                executor=args.executor,
                claim_id=args.claim_id,
                host=args.host,
                session_id=args.session_id,
            )
            print(json.dumps(result, indent=2, ensure_ascii=False))
            return 0
        if args.command == "report":
            results = _read_text_option(args.results, args.results_file, "results")
            dev_check = _read_text_option(args.dev_check, args.dev_check_file, "dev-check")
            note = _read_text_option(args.note, args.note_file, "note")
            result = protocol.report(
                args.issue,
                state=args.state,
                claim_id=args.claim_id,
                results=results,
                dev_check=dev_check,
                note=note,
                commit_backend=args.commit_backend,
                commit_frontend=args.commit_frontend,
                executor=args.executor,
                host=args.host,
            )
            print(json.dumps(result, indent=2, ensure_ascii=False))
            return 0
        if args.command == "repos":
            executor = protocol._resolve_executor(args.executor)  # noqa: SLF001
            protocol._check_env(executor)  # noqa: SLF001
            cfg = config["executors"][executor]
            snapshot = snapshot_repos(root, config, expected_branch=cfg.get("branch"))
            print(json.dumps(snapshot, indent=2, ensure_ascii=False))
            return 0
        if args.command == "setup-labels":
            print(json.dumps(protocol.setup_labels(), indent=2, ensure_ascii=False))
            return 0
        if args.command == "doctor":
            result = protocol.doctor(args.executor, check_github=not args.offline)
            print(json.dumps(result, indent=2, ensure_ascii=False))
            return 0 if result["ok"] else 1
    except ConflictError as exc:
        print(f"CONFLICT: {exc}", file=sys.stderr)
        return 2
    except ProtocolError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
