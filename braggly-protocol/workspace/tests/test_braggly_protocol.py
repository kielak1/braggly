#!/usr/bin/env python3
"""Testy jednostkowe protokołu Braggly (BRA-001).

Wszystkie testy działają offline: korzystają z tymczasowych repozytoriów Git,
fałszywego API GitHub Issues oraz tymczasowych plików RC. Nie wykonują żadnych
operacji na zdalnych Issues, nie uruchamiają Codexa ani OpenCode i nie wysyłają
promptów do modeli.
"""

from __future__ import annotations

import contextlib
import copy
import importlib.util
import io
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
DISPATCH_PATH = ROOT / "scripts" / "braggly-dispatch.py"
SYNC_PATH = ROOT / "scripts" / "braggly-sync.py"
TRIGGER_PATH = ROOT / "scripts" / "braggly-brao-trigger.py"
BRA_TRIGGER_PATH = ROOT / "scripts" / "braggly-bra-trigger.py"
START_PATH = ROOT / "scripts" / "braggly-start.py"
INSTALL_BRAO = ROOT / "scripts" / "braggly-install-brao-alias.sh"
INSTALL_BRA = ROOT / "scripts" / "braggly-install-bra.sh"
CONFIG = json.loads((ROOT / "config" / "braggly-protocol.json").read_text(encoding="utf-8"))


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Nie można załadować modułu {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


dispatch = _load_module("braggly_dispatch_tests", DISPATCH_PATH)
syncmod = _load_module("braggly_sync_tests", SYNC_PATH)
trigger = _load_module("braggly_brao_trigger_tests", TRIGGER_PATH)
bra_trigger = _load_module("braggly_bra_trigger_tests", BRA_TRIGGER_PATH)
startup = _load_module("braggly_start_tests", START_PATH)
protocol_installer = _load_module(
    "braggly_protocol_install_tests", ROOT / "scripts" / "braggly-protocol-install.py"
)

ProtocolError = dispatch.ProtocolError
ConflictError = dispatch.ConflictError
IssueClosedError = dispatch.IssueClosedError
NoActiveDispatchError = dispatch.NoActiveDispatchError
AmbiguousDispatchError = dispatch.AmbiguousDispatchError
GitHubAPIError = dispatch.GitHubAPIError

GIT_ENV = {
    **os.environ,
    "GIT_AUTHOR_NAME": "Braggly Test",
    "GIT_AUTHOR_EMAIL": "braggly-test@example.invalid",
    "GIT_COMMITTER_NAME": "Braggly Test",
    "GIT_COMMITTER_EMAIL": "braggly-test@example.invalid",
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_TERMINAL_PROMPT": "0",
}


def git(path: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(path), *args],
        capture_output=True,
        text=True,
        env=GIT_ENV,
        check=False,
    )
    if result.returncode != 0:
        raise AssertionError(f"git {' '.join(args)} failed: {result.stderr}")
    return result.stdout.strip()


def init_repo(path: Path, repo: str, branch: str | None = None) -> str:
    branch = branch or ("main" if repo.endswith("-frontend") else "prod")
    path.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["git", "init", "-q", "-b", branch, str(path)],
        check=True,
        env=GIT_ENV,
        capture_output=True,
        text=True,
    )
    git(path, "config", "user.name", "Braggly Test")
    git(path, "config", "user.email", "braggly-test@example.invalid")
    (path / "README.md").write_text("# test\n", encoding="utf-8")
    git(path, "add", "README.md")
    git(path, "commit", "-q", "-m", "initial")
    git(path, "remote", "add", "origin", f"https://github.com/{repo}.git")
    return git(path, "rev-parse", "HEAD")


def commit_file(path: Path, name: str, content: str, message: str) -> str:
    target = path / name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    git(path, "add", name)
    git(path, "commit", "-q", "-m", message)
    return git(path, "rev-parse", "HEAD")


def commit_files(path: Path, files: dict[str, str], message: str) -> str:
    for name, content in files.items():
        target = path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        git(path, "add", name)
    git(path, "commit", "-q", "-m", message)
    return git(path, "rev-parse", "HEAD")


def source_commit(
    path: Path,
    parent: str | None,
    files: dict[str, str],
    message: str,
) -> str:
    """Utwórz commit w historii źródłowej bez dotykania drzewa roboczego."""
    with tempfile.TemporaryDirectory() as tmp:
        env = {**GIT_ENV, "GIT_INDEX_FILE": str(Path(tmp) / "index")}
        read_tree_args = ["read-tree", parent] if parent else ["read-tree", "--empty"]
        subprocess.run(
            ["git", "-C", str(path), *read_tree_args],
            check=True,
            env=env,
            capture_output=True,
            text=True,
        )
        for name, content in files.items():
            blob = subprocess.run(
                ["git", "-C", str(path), "hash-object", "-w", "--stdin"],
                input=content,
                check=True,
                env=env,
                capture_output=True,
                text=True,
            ).stdout.strip()
            subprocess.run(
                [
                    "git", "-C", str(path), "update-index", "--add", "--cacheinfo",
                    f"100644,{blob},{name}",
                ],
                check=True,
                env=env,
                capture_output=True,
                text=True,
            )
        tree = subprocess.run(
            ["git", "-C", str(path), "write-tree"],
            check=True,
            env=env,
            capture_output=True,
            text=True,
        ).stdout.strip()
        commit_args = ["git", "-C", str(path), "commit-tree", tree]
        if parent:
            commit_args += ["-p", parent]
        commit_args += ["-m", message]
        return subprocess.run(
            commit_args,
            check=True,
            env=env,
            capture_output=True,
            text=True,
        ).stdout.strip()


def make_workspace(tmpdir: str) -> Path:
    root = Path(tmpdir)
    init_repo(root / "backend", "kielak1/braggly")
    init_repo(root / "frontend", "kielak1/braggly-frontend")
    shutil.copy2(ROOT / "AGENTS.md", root / "AGENTS.md")
    shutil.copy2(ROOT / "AGENTS.opencode.md", root / "AGENTS.opencode.md")
    (root / "config").mkdir()
    shutil.copy2(ROOT / "config" / "braggly-protocol.json", root / "config" / "braggly-protocol.json")
    (root / "reports").mkdir()
    return root


def make_dispatch(**overrides):
    data = {
        "schema": "braggly-dispatch-v1",
        "dispatch_id": "BRA-TEST-001",
        "executor": "brao",
        "owner_approved": True,
        "repos": ["backend", "frontend"],
        "scope": "Zakres testowy: dodaj plik testowy i zweryfikuj DEV.",
        "acceptance": "Testy przechodzą; DEV zwraca oczekiwany wynik.",
        "permissions": "Edycja backend/ i frontend/; bez push i bez zmian PROD.",
    }
    data.update(overrides)
    return data


def make_issue_body(data: dict, prefix: str = "Zadanie testowe") -> str:
    return f"{prefix}\n\n```braggly-dispatch\n{json.dumps(data, ensure_ascii=False, indent=2)}\n```\n"


PROTOCOL_LABELS = {
    "executor:bra": ("1D76DB", "Dyspozycja Braggly dla Codexa (Mac Studio, alias bra)"),
    "executor:brao": ("5319E7", "Dyspozycja Braggly dla OpenCode (VM lai-agent, alias brao)"),
    "status:approved": ("0E8A16", "Zatwierdzona przez właściciela; gotowa do przejęcia"),
    "status:in-progress": ("FBCA04", "Przejęta przez wskazanego wykonawcę"),
    "status:review": ("0075CA", "Raport opublikowany; oczekuje odbioru właściciela"),
    "status:blocked": ("B60205", "Zablokowana; wymaga decyzji właściciela"),
}


class FakeAPI:
    """In-memory GitHub Issues API dla testów offline."""

    def __init__(self, *, seed_labels: bool = True):
        self.labels: dict[str, dict] = {}
        if seed_labels:
            for name, (color, description) in PROTOCOL_LABELS.items():
                self.labels[name] = {
                    "name": name,
                    "color": color,
                    "description": description,
                }
        self.issues: dict[int, dict] = {}
        self.comments: dict[int, list[dict]] = {}
        self.next_comment_id = 1000
        self.calls: list[str] = []
        self.post_fail_after_store = 0
        self.label_update_failures = 0
        self.race_create: dict[str, dict | None] = {}
        self.create_without_insert_422: set[str] = set()

    # -- helpers for tests -------------------------------------------------
    def add_issue(
        self,
        number: int,
        *,
        executor: str = "brao",
        status: str = "approved",
        data: dict | None = None,
        labels: list[str] | None = None,
        state: str = "open",
        title: str = "Test",
        pull_request: bool = False,
    ) -> dict:
        payload = make_dispatch(executor=executor, **(data or {}))
        if labels is None:
            labels = [f"executor:{executor}", f"status:{status}"]
        issue = {
            "number": number,
            "title": title,
            "body": make_issue_body(payload),
            "state": state,
            "labels": [self._label_obj(name) for name in labels],
            "html_url": f"https://github.com/kielak1/braggly/issues/{number}",
        }
        if pull_request:
            issue["pull_request"] = {"url": "https://api.github.com/repos/kielak1/braggly/pulls/1"}
        self.issues[number] = issue
        self.comments.setdefault(number, [])
        return issue

    def _label_obj(self, name: str) -> dict:
        if name not in self.labels:
            raise KeyError(f"Nieznana etykieta w teście: {name}")
        return copy.deepcopy(self.labels[name])

    def issue_labels(self, number: int) -> list[str]:
        return [item["name"] for item in self.issues[number]["labels"]]

    # -- GitHub API --------------------------------------------------------
    def get_issue(self, number: int) -> dict:
        self.calls.append(f"get_issue:{number}")
        if number not in self.issues:
            raise GitHubAPIError("HTTP 404: Not Found", status=404)
        return copy.deepcopy(self.issues[number])

    def list_issue_comments(self, issue: int) -> list[dict]:
        self.calls.append(f"list_issue_comments:{issue}")
        return copy.deepcopy(self.comments.get(issue, []))

    def post_issue_comment(self, issue: int, body: str) -> dict:
        self.calls.append(f"post_issue_comment:{issue}")
        self.next_comment_id += 1
        comment = {
            "id": self.next_comment_id,
            "body": body,
            "html_url": (
                f"https://github.com/kielak1/braggly/issues/{issue}"
                f"#issuecomment-{self.next_comment_id}"
            ),
        }
        self.comments.setdefault(issue, []).append(comment)
        if self.post_fail_after_store > 0:
            self.post_fail_after_store -= 1
            raise GitHubAPIError("HTTP 502: symulowany błąd po zapisie komentarza", status=502)
        return {
            "id": comment["id"],
            "url": comment["html_url"],
            "body": comment["body"],
        }

    def update_issue_labels(self, issue: int, labels: list[str]) -> dict:
        self.calls.append(f"update_issue_labels:{issue}:{','.join(labels)}")
        if self.label_update_failures > 0:
            self.label_update_failures -= 1
            raise GitHubAPIError("HTTP 500: symulowany błąd aktualizacji etykiet", status=500)
        if issue not in self.issues:
            raise GitHubAPIError("HTTP 404: Not Found", status=404)
        objects = []
        for name in labels:
            if name not in self.labels:
                raise GitHubAPIError(f"HTTP 422: unknown label {name}", status=422)
            objects.append(self._label_obj(name))
        self.issues[issue]["labels"] = objects
        return copy.deepcopy(self.issues[issue])

    def list_issues(
        self,
        *,
        state: str = "open",
        labels: list[str] | None = None,
    ) -> list[dict]:
        self.calls.append(f"list_issues:{state}:{','.join(labels or [])}")
        wanted = set(labels or [])
        result = []
        for number in sorted(self.issues):
            issue = self.issues[number]
            if state != "all" and issue["state"] != state:
                continue
            names = {item["name"] for item in issue["labels"]}
            if wanted and not wanted.issubset(names):
                continue
            result.append(copy.deepcopy(issue))
        return result

    def list_labels(self) -> list[dict]:
        self.calls.append("list_labels")
        return [copy.deepcopy(self.labels[name]) for name in sorted(self.labels)]

    def create_label(self, name: str, color: str, description: str) -> dict:
        self.calls.append(f"create_label:{name}")
        if name in self.race_create:
            existing = self.race_create.pop(name)
            if existing is not None:
                self.labels[name] = copy.deepcopy(existing)
            raise GitHubAPIError("HTTP 422: Validation Failed (race)", status=422)
        if name in self.create_without_insert_422:
            self.create_without_insert_422.remove(name)
            raise GitHubAPIError("HTTP 422: Validation Failed", status=422)
        if name in self.labels:
            raise GitHubAPIError("HTTP 422: already_exists", status=422)
        label = {"name": name, "color": color, "description": description}
        self.labels[name] = label
        return copy.deepcopy(label)

    def update_label(self, name: str, color: str, description: str) -> dict:
        self.calls.append(f"update_label:{name}")
        if name not in self.labels:
            raise GitHubAPIError("HTTP 404: Not Found", status=404)
        self.labels[name].update({"color": color, "description": description})
        return copy.deepcopy(self.labels[name])


def make_protocol(
    root: Path,
    api: FakeAPI,
    *,
    executor_platform: str = "Linux",
    hostname: str = "lima-lai-agent",
) -> dispatch.BragglyProtocol:
    return dispatch.BragglyProtocol(
        root=root,
        config=copy.deepcopy(CONFIG),
        api=api,
        platform_name=executor_platform,
        hostname=hostname,
    )


class ProtocolTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = make_workspace(self._tmp.name)
        self.api = FakeAPI()
        self.protocol = make_protocol(self.root, self.api)


class ParsingAndConfigTests(ProtocolTestCase):
    def test_parse_dispatch_valid(self) -> None:
        data = make_dispatch()
        parsed = dispatch.parse_dispatch_body(make_issue_body(data))
        self.assertEqual(parsed, data)
        for value in (True, False):
            data = make_dispatch(prod_approved=value)
            parsed = dispatch.parse_dispatch_body(make_issue_body(data))
            self.assertEqual(parsed["prod_approved"], value)

    def test_parse_dispatch_rejects_invalid_variants(self) -> None:
        good = make_dispatch()
        cases = {
            "brak bloku": "zwykły tekst bez bloku",
            "dwa bloki": make_issue_body(good) + "\n" + make_issue_body(good),
            "owner false": make_issue_body(make_dispatch(owner_approved=False)),
            "owner 1": make_issue_body(make_dispatch(owner_approved=1)),
            "zły executor": make_issue_body(make_dispatch(executor="other")),
            "zły dispatch_id": make_issue_body(make_dispatch(dispatch_id="BRA-")),
            "puste repos": make_issue_body(make_dispatch(repos=[])),
            "obce repo": make_issue_body(make_dispatch(repos=["mobile"])),
            "duplikat repo": make_issue_body(make_dispatch(repos=["backend", "backend"])),
            "pusty scope": make_issue_body(make_dispatch(scope="  ")),
            "NUL w scope": make_issue_body(make_dispatch(scope="abc\x00def")),
            "zły base_branch": make_issue_body(make_dispatch(base_branch="bad branch")),
            "brak acceptance": make_issue_body(make_dispatch(acceptance=None)),
            "prod_approved tekst": make_issue_body(make_dispatch(prod_approved="true")),
            "prod_approved liczba": make_issue_body(make_dispatch(prod_approved=1)),
        }
        for label, body in cases.items():
            with self.subTest(label=label):
                with self.assertRaises(ProtocolError):
                    dispatch.parse_dispatch_body(body)
        missing = make_dispatch()
        del missing["permissions"]
        with self.assertRaises(ProtocolError):
            dispatch.parse_dispatch_body(make_issue_body(missing))
        duplicate_keys = (
            '```braggly-dispatch\n{"schema":"braggly-dispatch-v1","scope":"a","scope":"b"}\n```\n'
        )
        with self.assertRaises(ProtocolError) as ctx:
            dispatch.parse_dispatch_body(duplicate_keys)
        self.assertIn("Duplikat", str(ctx.exception))

    def test_parse_markers(self) -> None:
        claim = dispatch.build_claim_comment(
            dispatch_id="BRA-TEST-001",
            issue=1,
            executor="brao",
            alias="brao",
            host="lima-lai-agent",
            claim_id="BRAO-CLAIM-abcdef123456",
            claimed_at="2026-12-25T00:00:00Z",
            dispatch_digest="a" * 64,
            backend_head="b" * 40,
            frontend_head="c" * 40,
        )
        markers = dispatch.parse_claim_markers(claim)
        self.assertEqual(len(markers), 1)
        self.assertEqual(markers[0]["claim_id"], "BRAO-CLAIM-abcdef123456")
        self.assertEqual(markers[0]["executor"], "brao")
        self.assertEqual(dispatch.parse_claim_markers("brak"), [])
        self.assertEqual(dispatch.parse_claim_markers(None), [])
        report_marker = "<!-- braggly-report dispatch_id=BRA-X executor=brao issue=1 claim_id=C state=reported -->"
        reports = dispatch.parse_report_markers(report_marker)
        self.assertEqual(reports[0]["state"], "reported")

    def test_config_validation(self) -> None:
        loaded = dispatch.load_config()
        self.assertEqual(loaded["github_repo"], "kielak1/braggly")
        self.assertEqual(loaded["executors"]["bra"]["workspace"], "~/projekty/braggly")
        self.assertEqual(
            loaded["executors"]["brao"]["workspace"], "~/projekty-opencode/braggly"
        )
        sync_cfg = loaded["sync"]
        self.assertEqual(sync_cfg["schema"], "braggly-sync-config-v1")
        self.assertEqual(
            sync_cfg["accepted_sources"], {"backend": "prod", "frontend": "main"}
        )
        self.assertEqual(sync_cfg["protocol"]["branch"], "lai-control")
        self.assertIn("next.config.mjs", sync_cfg["protected_paths"]["frontend"])
        self.assertIn("src/styles/globals.css", sync_cfg["protected_paths"]["frontend"])
        self.assertIn(".env.local", sync_cfg["protected_paths"]["frontend"])
        self.assertIn("dev-secrets", sync_cfg["protected_workspace_paths"])
        self.assertTrue(sync_cfg["prod"]["owner_approval_required"])
        self.assertTrue(sync_cfg["prod"]["apply_forbidden"])
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            bad = copy.deepcopy(CONFIG)
            bad["schema"] = "wrong"
            path.write_text(json.dumps(bad), encoding="utf-8")
            with self.assertRaises(ProtocolError):
                dispatch.load_config(path)
            path.write_text("{nie-json", encoding="utf-8")
            with self.assertRaises(ProtocolError):
                dispatch.load_config(path)
            bad = copy.deepcopy(CONFIG)
            bad["executors"]["bra"]["workspace"] = "../zla\nsciezka"
            path.write_text(json.dumps(bad), encoding="utf-8")
            with self.assertRaises(ProtocolError):
                dispatch.load_config(path)
            bad_sync_cases = {
                "brak sync": lambda c: c.pop("sync"),
                "zle zrodlo": lambda c: c["sync"]["accepted_sources"].__setitem__("backend", "dev"),
                "brak globals": lambda c: c["sync"]["protected_paths"]["frontend"].remove("src/styles/globals.css"),
                "brak dev-secrets": lambda c: c["sync"]["protected_workspace_paths"].remove("dev-secrets"),
                "zly protocol": lambda c: c["sync"]["protocol"].__setitem__("branch", "main"),
                "prod bez zakazu apply": lambda c: c["sync"]["prod"].__setitem__("apply_forbidden", False),
                "zla sciezka companion": lambda c: c["sync"]["protocol"]["companion_paths"].append("../zla"),
            }
            for label, mutate in bad_sync_cases.items():
                with self.subTest(label=label):
                    bad = copy.deepcopy(CONFIG)
                    mutate(bad)
                    path.write_text(json.dumps(bad), encoding="utf-8")
                    with self.assertRaises(ProtocolError):
                        dispatch.load_config(path)
                    with self.assertRaises(syncmod.SyncError):
                        syncmod.validate_sync_config(bad)

    def test_validate_instruction_files(self) -> None:
        dispatch.validate_instruction_files(self.root, CONFIG, "brao")
        self.assertIn(
            "alias bra='tmux new-session -A -s bra -c \"$HOME/projekty/braggly\"'",
            (ROOT / "AGENTS.md").read_text(encoding="utf-8"),
        )
        codex_text = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
        (self.root / "AGENTS.md").write_text(
            codex_text.replace("braggly-bra-trigger.py", "inny-skrypt.py"),
            encoding="utf-8",
        )
        with self.assertRaises(ProtocolError):
            dispatch.validate_instruction_files(self.root, CONFIG, "bra")
        (self.root / "AGENTS.md").write_text("# Braggly bez Codexa\n", encoding="utf-8")
        with self.assertRaises(ProtocolError):
            dispatch.validate_instruction_files(self.root, CONFIG, "brao")
        (self.root / "AGENTS.opencode.md").write_text("# bez markera\n", encoding="utf-8")
        with self.assertRaises(ProtocolError):
            dispatch.validate_instruction_files(self.root, CONFIG, "brao")
        opencode_text = (ROOT / "AGENTS.opencode.md").read_text(encoding="utf-8")
        (self.root / "AGENTS.opencode.md").write_text(
            opencode_text.replace("braggly-sync.py", "inny-sync.py"), encoding="utf-8"
        )
        with self.assertRaises(ProtocolError):
            dispatch.validate_instruction_files(self.root, CONFIG, "brao")

    def test_deterministic_claim_id(self) -> None:
        first = dispatch.deterministic_claim_id("BRA-TEST-001", "brao", "lima-lai-agent")
        second = dispatch.deterministic_claim_id("BRA-TEST-001", "brao", "lima-lai-agent")
        third = dispatch.deterministic_claim_id("BRA-TEST-001", "brao", "lai-agent")
        self.assertEqual(first, second)
        self.assertNotEqual(first, third)
        self.assertTrue(first.startswith("BRAO-CLAIM-"))
        with self.assertRaises(ProtocolError):
            dispatch.deterministic_claim_id("ZŁY", "brao", "host")

    def test_normalized_repository(self) -> None:
        self.assertEqual(
            dispatch._normalized_repository("https://github.com/kielak1/braggly.git"),
            "kielak1/braggly",
        )
        self.assertEqual(
            dispatch._normalized_repository("git@github.com:kielak1/braggly-frontend.git"),
            "kielak1/braggly-frontend",
        )
        self.assertEqual(
            dispatch._normalized_repository("ssh://git@github.com/kielak1/braggly.git"),
            "kielak1/braggly",
        )
        self.assertIsNone(dispatch._normalized_repository("https://gitlab.com/a/b.git"))


class IssueValidationTests(ProtocolTestCase):
    def test_validate_and_find_active(self) -> None:
        self.api.add_issue(1, status="approved")
        result = self.protocol.validate(1)
        self.assertTrue(result["ok"])
        self.assertEqual(result["executor"], "brao")
        self.assertEqual(result["state"], "approved")
        active = self.protocol.find_active("brao")
        self.assertEqual(active["issue"], 1)
        self.assertEqual(active["dispatch_id"], "BRA-TEST-001")

    def test_find_active_none_and_ambiguous(self) -> None:
        with self.assertRaises(NoActiveDispatchError):
            self.protocol.find_active("brao")
        self.api.add_issue(1, status="review")
        with self.assertRaises(NoActiveDispatchError):
            self.protocol.find_active("brao")
        self.api.add_issue(2, status="approved")
        self.api.add_issue(3, status="in-progress", data={"dispatch_id": "BRA-TEST-003"})
        with self.assertRaises(AmbiguousDispatchError):
            self.protocol.find_active("brao")

    def test_find_active_ignores_pr_and_other_executor(self) -> None:
        self.api.add_issue(1, executor="bra", labels=["executor:bra", "status:approved"])
        self.api.add_issue(
            2,
            executor="brao",
            status="approved",
            pull_request=True,
        )
        with self.assertRaises(NoActiveDispatchError):
            self.protocol.find_active("brao")
        self.assertNotIn("list_issue_comments:2", self.api.calls)

    def test_issue_contract_errors(self) -> None:
        self.api.add_issue(1, labels=["status:approved"])
        with self.assertRaises(ProtocolError):
            self.protocol.validate(1)

        self.api.add_issue(2, labels=["executor:brao", "executor:bra", "status:approved"])
        with self.assertRaises(ProtocolError):
            self.protocol.validate(2)

        self.api.add_issue(3, executor="brao", labels=["executor:bra", "status:approved"])
        with self.assertRaises(ProtocolError):
            self.protocol.validate(3)

        self.api.add_issue(4, labels=["executor:brao", "status:approved", "status:review"])
        with self.assertRaises(ProtocolError):
            self.protocol.validate(4)

        self.api.add_issue(
            5,
            data={"base_branch": "feature/inna"},
        )
        with self.assertRaises(ProtocolError):
            self.protocol.validate(5)

        self.api.add_issue(6, data={"base_branch": "lai/development"}, pull_request=True)
        with self.assertRaises(ProtocolError):
            self.protocol.validate(6)

    def test_closed_issue_is_not_claimed_or_modified(self) -> None:
        self.api.add_issue(1, state="closed")
        result = self.protocol.validate(1)
        self.assertTrue(result["closed"])
        self.assertEqual(result["state"], "approved")
        with self.assertRaises(IssueClosedError):
            self.protocol.claim(1, executor="brao")
        with self.assertRaises(NoActiveDispatchError):
            self.protocol.find_active("brao")
        self.assertEqual(self.api.comments[1], [])

    def test_bra_dispatch_and_platform(self) -> None:
        api = FakeAPI()
        self.api = api
        api.add_issue(1, executor="bra", data={"base_branch": None}, labels=["executor:bra", "status:approved"])
        protocol = make_protocol(self.root, api, executor_platform="Darwin", hostname="mac-studio.local")
        result = protocol.pull(executor="bra")
        self.assertEqual(result["executor"], "bra")
        self.assertEqual(result["host"], "mac-studio.local")
        self.assertEqual(result["base_branch"], None)
        self.assertIn("alias `bra`", result["prompt"])
        self.assertIn("wyzwalacza `bra`", result["prompt"])
        self.assertIn("codex-ds", result["prompt"])
        self.assertIn("AGENTS.md", result["prompt"])
        self.assertNotIn("Właściciel uruchomił alias `bra`", result["prompt"])
        # Wykonawca Linux nie może przejąć dyspozycji bra bez jawnego wykonawcy na właściwej platformie.
        linux = make_protocol(self.root, api)
        with self.assertRaises(ProtocolError):
            linux.claim(1, executor="bra", claim_id="BRA-CLAIM-other1")
        # Zła platforma dla brao jest odrzucana.
        with self.assertRaises(ProtocolError):
            make_protocol(self.root, api, executor_platform="Darwin", hostname="mac")._check_env("brao")
        with self.assertRaises(ProtocolError):
            make_protocol(self.root, api, hostname="obcy-host")._check_env("brao")


class ClaimAndHandoffTests(ProtocolTestCase):
    def test_pull_claim_resume_conflict_and_handoff(self) -> None:
        self.api.add_issue(1, status="approved")
        result = self.protocol.pull(executor="brao")
        self.assertEqual(result["state"], "in-progress")
        self.assertFalse(result["resumed"])
        self.assertEqual(result["executor"], "brao")
        self.assertEqual(result["host"], "lima-lai-agent")
        self.assertTrue(result["claim_id"].startswith("BRAO-CLAIM-"))
        self.assertEqual(result["claim"]["state"], "in-progress")
        self.assertIn("Zakres testowy", result["prompt"])
        self.assertIn("```json", result["prompt"])
        self.assertEqual(set(self.api.issue_labels(1)), {"executor:brao", "status:in-progress"})
        self.assertEqual(self.api.issues[1]["state"], "open")
        self.assertEqual(len(self.api.comments[1]), 1)
        markers = dispatch.parse_claim_markers(self.api.comments[1][0]["body"])
        self.assertEqual(len(markers), 1)
        claim_id = result["claim_id"]
        self.assertEqual(markers[0]["claim_id"], claim_id)
        self.assertEqual(markers[0]["host"], "lima-lai-agent")
        self.assertEqual(markers[0]["executor"], "brao")
        self.assertEqual(
            markers[0]["dispatch_digest"],
            dispatch.canonical_dispatch_digest(make_dispatch()),
        )
        heads = markers[0]
        self.assertEqual(
            heads["backend_head"],
            git(self.root / "backend", "rev-parse", "HEAD"),
        )
        self.assertEqual(
            heads["frontend_head"],
            git(self.root / "frontend", "rev-parse", "HEAD"),
        )

        resumed = self.protocol.pull(executor="brao")
        self.assertTrue(resumed["resumed"])
        self.assertEqual(resumed["claim_id"], claim_id)
        self.assertEqual(len(self.api.comments[1]), 1)

        status = self.protocol.status(1)
        self.assertEqual(status["claim_id"], claim_id)
        self.assertEqual(status["status"], "in-progress")
        self.assertFalse(status["closed"])
        self.assertTrue(status["claim_digest_matches"])

        with self.assertRaises(ConflictError):
            self.protocol.claim(1, executor="brao", claim_id="BRAO-CLAIM-other999")
        self.assertEqual(len(self.api.comments[1]), 1)

        # Inny host (dozwolony w konfiguracji brao) nie może wznowić cudzego claimu.
        other_host = make_protocol(self.root, self.api, hostname="lai-agent")
        with self.assertRaises(ConflictError):
            other_host.pull(executor="brao")
        self.assertEqual(len(self.api.comments[1]), 1)
        self.assertEqual(self.api.issue_labels(1), ["executor:brao", "status:in-progress"])

        handoff = self.protocol.handoff(
            1,
            dispatch_id="BRA-TEST-001",
            claim_id=claim_id,
            executor="brao",
        )
        self.assertEqual(handoff["scope"], make_dispatch()["scope"])
        with self.assertRaises(ConflictError):
            self.protocol.handoff(
                1,
                dispatch_id="BRA-TEST-001",
                claim_id=claim_id,
                executor="brao",
                host="lai-agent",
            )
        with self.assertRaises(ConflictError):
            self.protocol.handoff(
                1,
                dispatch_id="BRA-TEST-001",
                claim_id="BRAO-CLAIM-missing",
                executor="brao",
            )

    def test_claim_post_failure_recovery_without_duplicate(self) -> None:
        self.api.add_issue(1, status="approved")
        self.api.post_fail_after_store = 1
        with self.assertRaises(ProtocolError):
            self.protocol.pull(executor="brao")
        self.assertEqual(len(self.api.comments[1]), 1)
        self.assertEqual(self.api.issue_labels(1), ["executor:brao", "status:approved"])

        result = self.protocol.pull(executor="brao")
        self.assertTrue(result["resumed"])
        self.assertTrue(result["claim"].get("label_retry"))
        self.assertEqual(len(self.api.comments[1]), 1)
        self.assertEqual(self.api.issue_labels(1), ["executor:brao", "status:in-progress"])

    def test_claim_label_failure_recovery_without_duplicate(self) -> None:
        self.api.add_issue(1, status="approved")
        self.api.label_update_failures = 1
        with self.assertRaises(ProtocolError):
            self.protocol.pull(executor="brao")
        self.assertEqual(len(self.api.comments[1]), 1)
        self.assertEqual(self.api.issue_labels(1), ["executor:brao", "status:approved"])

        result = self.protocol.pull(executor="brao")
        self.assertTrue(result["resumed"])
        self.assertTrue(result["claim"].get("label_retry"))
        self.assertEqual(len(self.api.comments[1]), 1)
        self.assertEqual(self.api.issue_labels(1), ["executor:brao", "status:in-progress"])

    def test_claim_conflict_foreign_marker_on_approved_issue(self) -> None:
        self.api.add_issue(1, status="approved")
        other = dispatch.build_claim_comment(
            dispatch_id="BRA-TEST-001",
            issue=1,
            executor="brao",
            alias="brao",
            host="lai-agent",
            claim_id="BRAO-CLAIM-foreign0001",
            claimed_at="2026-12-25T00:00:00Z",
            dispatch_digest=dispatch.canonical_dispatch_digest(make_dispatch()),
            backend_head=git(self.root / "backend", "rev-parse", "HEAD"),
            frontend_head=git(self.root / "frontend", "rev-parse", "HEAD"),
        )
        self.api.comments[1].append(
            {"id": 5, "body": other, "html_url": "https://github.com/kielak1/braggly/issues/1#issuecomment-5"}
        )
        with self.assertRaises(ConflictError):
            self.protocol.pull(executor="brao")
        self.assertEqual(len(self.api.comments[1]), 1)
        self.assertEqual(self.api.issue_labels(1), ["executor:brao", "status:approved"])

    def test_claim_terminal_statuses(self) -> None:
        for status in ("review", "blocked"):
            number = 10 if status == "review" else 11
            self.api.add_issue(number, status=status)
            with self.assertRaises((ProtocolError, ConflictError)):
                self.protocol.claim(number, executor="brao")
        self.assertEqual(self.api.comments[10], [])
        self.assertEqual(self.api.comments[11], [])

    def test_digest_change_after_claim_blocks_handoff_and_report(self) -> None:
        self.api.add_issue(1, status="approved")
        claim = self.protocol.pull(executor="brao")
        changed = make_dispatch(scope="Zmieniony zakres po przejęciu!")
        self.api.issues[1]["body"] = make_issue_body(changed)
        with self.assertRaises(ConflictError):
            self.protocol.handoff(
                1,
                dispatch_id="BRA-TEST-001",
                claim_id=claim["claim_id"],
                executor="brao",
            )
        with self.assertRaises(ConflictError):
            self.protocol.report(
                1,
                state="reported",
                claim_id=claim["claim_id"],
                executor="brao",
                results="testy OK",
                dev_check="health 200",
            )
        self.assertEqual(len(self.api.comments[1]), 1)

    def test_host_validation(self) -> None:
        for bad in ("", "bad host", "host\nnewline", "host<!--x-->", "a" * 260):
            with self.subTest(host=bad):
                with self.assertRaises(ProtocolError):
                    self.protocol._host_value("brao", bad)
        self.assertEqual(self.protocol._host_value("brao", "lai-agent"), "lai-agent")
        self.assertEqual(self.protocol._host_value("brao", "lima-lai-agent"), "lima-lai-agent")
        with self.assertRaises(ProtocolError):
            self.protocol._host_value("brao", "other-host")

    def test_status_patch_preserves_extra_labels_and_replaces_status(self) -> None:
        self.api.labels["priorytet:wysoki"] = {
            "name": "priorytet:wysoki",
            "color": "FFFFFF",
            "description": "etykieta spoza protokołu",
        }
        self.api.add_issue(1, status="approved", labels=["executor:brao", "status:approved", "priorytet:wysoki"])
        self.protocol.pull(executor="brao")
        labels = self.api.issue_labels(1)
        self.assertIn("executor:brao", labels)
        self.assertIn("status:in-progress", labels)
        self.assertIn("priorytet:wysoki", labels)
        self.assertNotIn("status:approved", labels)

    def test_list_and_status_without_claims(self) -> None:
        self.api.add_issue(1, status="approved")
        self.api.add_issue(2, status="review", data={"dispatch_id": "BRA-TEST-002"})
        listed = self.protocol.list_issues("brao")
        self.assertEqual([item["issue"] for item in listed], [1, 2])
        status = self.protocol.status(1)
        self.assertIsNone(status["claim_id"])
        self.assertIsNone(status["report_url"])


class ReportTests(ProtocolTestCase):
    def _claim(self, number: int = 1):
        self.api.add_issue(number, status="approved")
        return self.protocol.pull(executor="brao")

    def test_report_reported_flow_idempotence_and_dev_verification(self) -> None:
        claim = self._claim()
        base_backend = git(self.root / "backend", "rev-parse", "HEAD")
        new_sha = commit_file(
            self.root / "backend",
            "src/feature.txt",
            "nowa funkcja\n",
            "feat: testowa zmiana backendu",
        )
        # Nieśledzony plik DEV (np. .env.local) nie może ujawnić treści w raporcie.
        (self.root / "frontend" / ".env.local").write_text(
            "PRIVATE_PLACEHOLDER_CONTENT=do_not_leak\n", encoding="utf-8"
        )
        (self.root / "frontend" / "README.md").write_text("# frontend zmieniony\n", encoding="utf-8")

        result = self.protocol.report(
            1,
            state="reported",
            claim_id=claim["claim_id"],
            executor="brao",
            results="pytest -q: 42 passed\nlint: OK",
            dev_check="HTTP 200 z https://braggly-lai.kielak.com; backend health 200",
            note="Uwaga testowa",
            commit_backend=new_sha,
        )
        self.assertEqual(result["state"], "reported")
        self.assertEqual(result["status"], "review")
        self.assertEqual(result["status_label"], "status:review")
        self.assertFalse(result["issue_closed"])
        self.assertFalse(result["reused"])
        self.assertEqual(self.api.issue_labels(1), ["executor:brao", "status:review"])
        self.assertEqual(self.api.issues[1]["state"], "open")
        self.assertEqual(len(self.api.comments[1]), 2)

        report_comment = self.api.comments[1][1]
        markers = dispatch.parse_report_markers(report_comment["body"])
        self.assertEqual(len(markers), 1)
        self.assertEqual(markers[0]["state"], "reported")
        self.assertEqual(markers[0]["claim_id"], claim["claim_id"])
        self.assertEqual(
            markers[0]["dispatch_digest"],
            dispatch.canonical_dispatch_digest(make_dispatch()),
        )

        local_path = Path(result["report_path"])
        self.assertTrue(local_path.is_file())
        self.assertEqual(local_path.parent, self.root / "reports")
        self.assertTrue(local_path.name.endswith("-BRA-TEST-001-issue-1.md"))
        text = local_path.read_text(encoding="utf-8")
        self.assertEqual(text, report_comment["body"])
        self.assertIn("pytest -q: 42 passed", text)
        self.assertIn("HTTP 200 z https://braggly-lai.kielak.com", text)
        self.assertIn(new_sha, text)
        self.assertIn("src/feature.txt", text)
        self.assertIn(".env.local", text)
        self.assertNotIn("PRIVATE_PLACEHOLDER_CONTENT", text)
        self.assertIn(base_backend, text)
        self.assertIn("Zakres z aktualnej dyspozycji", text)
        self.assertIn("Kryteria odbioru z aktualnej dyspozycji", text)
        self.assertIn("Adresy DEV przypisane wykonawcy", text)

        # Drugi raport tego samego stanu jest idempotentny (reused, bez nowego komentarza).
        reused = self.protocol.report(
            1,
            state="reported",
            claim_id=claim["claim_id"],
            executor="brao",
            results="inne wyniki nie powinny nadpisać",
            dev_check="inne dev",
        )
        self.assertTrue(reused["reused"])
        self.assertEqual(reused["report_path"], result["report_path"])
        self.assertEqual(len(self.api.comments[1]), 2)
        self.assertEqual(reused["status"], "review")

        status = self.protocol.status(1)
        self.assertEqual(status["report_state"], "reported")
        self.assertEqual(status["claim_id"], claim["claim_id"])
        self.assertFalse(status["closed"])

        with self.assertRaises(ConflictError):
            self.protocol.report(
                1,
                state="blocked",
                claim_id=claim["claim_id"],
                executor="brao",
                note="próba zmiany stanu po raporcie",
            )

    def test_report_blocked_flow(self) -> None:
        claim = self._claim()
        result = self.protocol.report(
            1,
            state="blocked",
            claim_id=claim["claim_id"],
            executor="brao",
            note="Brak dostępu do wymaganej usługi; wymagana decyzja właściciela.",
        )
        self.assertEqual(result["state"], "blocked")
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(self.api.issue_labels(1), ["executor:brao", "status:blocked"])
        self.assertEqual(self.api.issues[1]["state"], "open")
        self.assertEqual(len(self.api.comments[1]), 2)
        text = Path(result["report_path"]).read_text(encoding="utf-8")
        self.assertIn("Brak dostępu do wymaganej usługi", text)
        self.assertIn("state=blocked", text)
        self.assertTrue(result["report_path"].endswith("-BRA-TEST-001-issue-1.md"))
        reused = self.protocol.report(
            1,
            state="blocked",
            claim_id=claim["claim_id"],
            executor="brao",
            note="ponowna próba",
        )
        self.assertTrue(reused["reused"])
        self.assertEqual(len(self.api.comments[1]), 2)

    def test_report_validation_errors(self) -> None:
        claim = self._claim()
        with self.assertRaises(ProtocolError):
            self.protocol.report(
                1, state="reported", claim_id=claim["claim_id"], executor="brao",
                results="", dev_check="OK",
            )
        with self.assertRaises(ProtocolError):
            self.protocol.report(
                1, state="reported", claim_id=claim["claim_id"], executor="brao",
                results="OK", dev_check="",
            )
        with self.assertRaises(ProtocolError):
            self.protocol.report(
                1, state="blocked", claim_id=claim["claim_id"], executor="brao", note=" ",
            )
        with self.assertRaises(ProtocolError):
            self.protocol.report(
                1, state="reported", claim_id="BRAO-CLAIM-obcy", executor="brao",
                results="OK", dev_check="health 200",
            )
        with self.assertRaises(ProtocolError):
            self.protocol.report(
                1, state="reported", claim_id="", executor="brao",
                results="OK", dev_check="health 200",
            )
        self.assertEqual(len(self.api.comments[1]), 1)
        self.assertEqual(self.api.issue_labels(1), ["executor:brao", "status:in-progress"])

    def test_report_commit_sha_validation(self) -> None:
        claim = self._claim()
        with self.assertRaises(ProtocolError):
            self.protocol.report(
                1, state="reported", claim_id=claim["claim_id"], executor="brao",
                results="OK", dev_check="health 200", commit_backend="abc123",
            )
        with self.assertRaises(ProtocolError):
            self.protocol.report(
                1, state="reported", claim_id=claim["claim_id"], executor="brao",
                results="OK", dev_check="health 200", commit_backend="f" * 40,
            )
        self.assertEqual(len(self.api.comments[1]), 1)
        self.assertEqual(self.api.issue_labels(1), ["executor:brao", "status:in-progress"])

    def test_report_post_failure_recovery_without_duplicate(self) -> None:
        claim = self._claim()
        self.api.post_fail_after_store = 1
        result = self.protocol.report(
            1,
            state="reported",
            claim_id=claim["claim_id"],
            executor="brao",
            results="testy OK",
            dev_check="health 200",
        )
        self.assertTrue(result["reused"])
        self.assertEqual(result["status"], "review")
        self.assertEqual(len(self.api.comments[1]), 2)
        self.assertTrue(Path(result["report_path"]).is_file())

    def test_report_blocked_when_issue_closed_after_claim(self) -> None:
        claim = self._claim()
        self.api.issues[1]["state"] = "closed"
        with self.assertRaises(IssueClosedError):
            self.protocol.report(
                1,
                state="reported",
                claim_id=claim["claim_id"],
                executor="brao",
                results="testy OK",
                dev_check="health 200",
            )
        self.assertEqual(len(self.api.comments[1]), 1)
        self.assertEqual(self.api.issue_labels(1), ["executor:brao", "status:in-progress"])

    def test_report_foreign_host_rejected(self) -> None:
        claim = self._claim()
        other = make_protocol(self.root, self.api, hostname="lai-agent")
        with self.assertRaises(ConflictError):
            other.report(
                1,
                state="reported",
                claim_id=claim["claim_id"],
                executor="brao",
                results="testy OK",
                dev_check="health 200",
            )
        self.assertEqual(len(self.api.comments[1]), 1)

    def test_report_reapproval_after_blocked(self) -> None:
        claim = self._claim()
        self.protocol.report(
            1, state="blocked", claim_id=claim["claim_id"], executor="brao",
            note="blokada testowa",
        )
        # Właściciel ręcznie przywraca status approved; ten sam claim wznawia pracę.
        self.api.issues[1]["labels"] = [
            self.api._label_obj("executor:brao"),
            self.api._label_obj("status:approved"),
        ]
        resumed = self.protocol.claim(1, executor="brao", claim_id=claim["claim_id"])
        self.assertTrue(resumed["resumed"])
        self.assertEqual(self.api.issue_labels(1), ["executor:brao", "status:in-progress"])
        self.assertEqual(len(self.api.comments[1]), 2)


class SetupLabelsTests(ProtocolTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.api = FakeAPI(seed_labels=False)
        self.protocol = make_protocol(self.root, self.api)

    def test_create_update_and_idempotence(self) -> None:
        first = self.protocol.setup_labels()
        self.assertEqual(len(first), 6)
        self.assertTrue(all(item["action"] == "created" for item in first))
        self.assertEqual(set(self.api.labels), set(PROTOCOL_LABELS))
        second = self.protocol.setup_labels()
        self.assertTrue(all(item["action"] == "unchanged" for item in second))
        self.api.labels["status:review"]["color"] = "000000"
        self.api.labels["status:review"]["description"] = "stary opis"
        third = self.protocol.setup_labels()
        actions = {item["name"]: item["action"] for item in third}
        self.assertEqual(actions["status:review"], "updated")
        self.assertEqual(self.api.labels["status:review"]["color"], "0075CA")

    def test_422_race_label_created_concurrently(self) -> None:
        self.api.race_create["executor:bra"] = {
            "name": "executor:bra",
            "color": "1D76DB",
            "description": PROTOCOL_LABELS["executor:bra"][1],
        }
        results = self.protocol.setup_labels()
        actions = {item["name"]: item["action"] for item in results}
        self.assertEqual(actions["executor:bra"], "unchanged")
        self.assertEqual(actions["executor:brao"], "created")

    def test_422_race_label_created_with_different_color(self) -> None:
        self.api.race_create["executor:bra"] = {
            "name": "executor:bra",
            "color": "FFFFFF",
            "description": "inny opis",
        }
        results = self.protocol.setup_labels()
        actions = {item["name"]: item["action"] for item in results}
        self.assertEqual(actions["executor:bra"], "updated")
        self.assertEqual(self.api.labels["executor:bra"]["color"], "1D76DB")

    def test_422_without_label_propagates(self) -> None:
        self.api.create_without_insert_422.add("executor:bra")
        with self.assertRaises(GitHubAPIError) as ctx:
            self.protocol.setup_labels()
        self.assertEqual(ctx.exception.status, 422)


class RepoAndDoctorTests(ProtocolTestCase):
    def test_preflight_and_dirty_snapshot(self) -> None:
        preflight = self.protocol.preflight("brao")
        self.assertEqual(preflight["executor"], "brao")
        self.assertEqual(preflight["repos"]["backend"]["branch"], "prod")
        self.assertFalse(preflight["repos"]["backend"]["dirty"])
        self.assertFalse(preflight["repos"]["frontend"]["dirty"])
        self.assertEqual(self.api.calls, [])

        (self.root / "frontend" / "README.md").write_text("zmieniony\n", encoding="utf-8")
        (self.root / "frontend" / ".env.local").write_text("tajne=1\n", encoding="utf-8")
        snapshot = dispatch.snapshot_repos(self.root, CONFIG)
        frontend = snapshot["frontend"]
        self.assertTrue(frontend["dirty"])
        self.assertIn("README.md", frontend["modified_files"])
        self.assertIn(".env.local", frontend["untracked_files"])
        self.assertIn(".env.local", frontend["changed_files"])
        self.assertEqual(frontend["origin"], "https://github.com/kielak1/braggly-frontend.git")
        self.assertTrue(frontend["origin_ok"])

    def test_repo_validation_errors(self) -> None:
        # Zła gałąź
        git(self.root / "backend", "checkout", "-q", "-b", "inna-galaz")
        with self.assertRaises(ProtocolError):
            dispatch.repo_snapshot(
                self.root,
                "backend",
                CONFIG["repos"]["backend"],
                expected_branch="prod",
            )
        git(self.root / "backend", "checkout", "-q", "prod")
        # Zły origin
        git(self.root / "backend", "remote", "set-url", "origin", "https://github.com/obcy/repo.git")
        with self.assertRaises(ProtocolError):
            dispatch.repo_snapshot(
                self.root,
                "backend",
                CONFIG["repos"]["backend"],
                expected_branch="prod",
            )
        # Brak katalogu repo
        empty = Path(self._tmp.name) / "empty"
        empty.mkdir()
        with self.assertRaises(ProtocolError):
            dispatch.repo_snapshot(
                empty,
                "backend",
                CONFIG["repos"]["backend"],
            )

    def test_validate_commit_sha_and_changes_since(self) -> None:
        base = git(self.root / "backend", "rev-parse", "HEAD")
        new_sha = commit_file(self.root / "backend", "plik.txt", "treść\n", "feat: plik")
        self.assertEqual(
            dispatch.validate_commit_sha(self.root, CONFIG, "backend", new_sha.upper()),
            new_sha,
        )
        self.assertIsNone(dispatch.validate_commit_sha(self.root, CONFIG, "backend", None))
        with self.assertRaises(ProtocolError):
            dispatch.validate_commit_sha(self.root, CONFIG, "backend", "abc")
        with self.assertRaises(ProtocolError):
            dispatch.validate_commit_sha(self.root, CONFIG, "backend", "0" * 40)
        changes = dispatch.repo_changes_since(self.root / "backend", base, new_sha)
        self.assertTrue(changes["available"])
        self.assertEqual([item["sha"] for item in changes["commits"]], [new_sha])
        self.assertEqual(changes["commits"][0]["subject"], "feat: plik")
        self.assertTrue(any("plik.txt" in item for item in changes["files"]))
        same = dispatch.repo_changes_since(self.root / "backend", new_sha, new_sha)
        self.assertEqual(same["commits"], [])
        unavailable = dispatch.repo_changes_since(self.root / "backend", "f" * 40, new_sha)
        self.assertFalse(unavailable["available"])

    def test_doctor_offline_cli(self) -> None:
        out = io.StringIO()
        with mock.patch.object(dispatch.platform_module, "system", return_value="Linux"), mock.patch.object(dispatch.socket, "gethostname", return_value="lai-agent"), contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = dispatch.main(
                ["--root", str(self.root), "doctor", "--executor", "brao", "--offline"]
            )
        self.assertEqual(code, 0)
        payload = json.loads(out.getvalue())
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["executor"], "brao")
        self.assertTrue(all(item["ok"] for item in payload["checks"]))

    def test_doctor_reports_missing_instructions(self) -> None:
        (self.root / "AGENTS.opencode.md").unlink()
        result = self.protocol.doctor("brao", check_github=False)
        self.assertFalse(result["ok"])
        failed = [item["name"] for item in result["checks"] if not item["ok"]]
        self.assertEqual(failed, ["instructions"])

    def test_repos_cli(self) -> None:
        out = io.StringIO()
        with mock.patch.object(dispatch.platform_module, "system", return_value="Linux"), mock.patch.object(dispatch.socket, "gethostname", return_value="lai-agent"), contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = dispatch.main(
                ["--root", str(self.root), "repos", "--executor", "brao"]
            )
        self.assertEqual(code, 0)
        payload = json.loads(out.getvalue())
        self.assertEqual(set(payload), {"backend", "frontend"})
        self.assertEqual(payload["backend"]["branch"], "prod")


class TriggerAndStartupTests(unittest.TestCase):
    def _handoff(self, **overrides):
        data = {
            "executor": "brao",
            "state": "in-progress",
            "dispatch_id": "BRA-TEST-001",
            "claim_id": "BRAO-CLAIM-abc123",
            "issue": 1,
            "issue_url": "https://github.com/kielak1/braggly/issues/1",
            "host": "lima-lai-agent",
            "prompt": "PROMPT Z DYSPOZYCJI",
            "claim": {"resumed": False},
        }
        data.update(overrides)
        return data

    def test_trigger_only_exact_alias_and_maps_result(self) -> None:
        calls = []

        class FakeProtocol:
            hostname = "lima-lai-agent"

            def pull(self, *, executor=None):
                calls.append(executor)
                return self_result

        self_result = self._handoff()
        for message in ("brao extra", "BRAO", " brao", "", "brao\n"):
            result = trigger.handle_message(message, Path("/tmp"), protocol=FakeProtocol())
            self.assertFalse(result["matched"])
        self.assertEqual(calls, [])
        result = trigger.handle_message("brao", ROOT, protocol=FakeProtocol())
        self.assertTrue(result["matched"])
        self.assertEqual(calls, ["brao"])
        self.assertEqual(result["prompt"], "PROMPT Z DYSPOZYCJI")
        self.assertEqual(result["dispatch_id"], "BRA-TEST-001")
        self.assertEqual(result["claim_id"], "BRAO-CLAIM-abc123")
        self.assertFalse(result["resumed"])
        resumed = self._handoff(claim={"resumed": True})
        self_result = resumed
        result = trigger.handle_message("brao", ROOT, protocol=FakeProtocol())
        self.assertTrue(result["resumed"])

    def test_trigger_maps_no_active_conflict_and_bad_handoff(self) -> None:
        class NoActiveDispatchError(Exception):
            pass

        class ConflictError(Exception):
            pass

        class FailingProtocol:
            hostname = "lima-lai-agent"

            def __init__(self, exc):
                self.exc = exc

            def pull(self, *, executor=None):
                raise self.exc

        with self.assertRaises(trigger.TriggerError):
            trigger.handle_message(
                "brao", ROOT, protocol=FailingProtocol(NoActiveDispatchError("brak"))
            )
        with self.assertRaises(trigger.TriggerError):
            trigger.handle_message(
                "brao", ROOT, protocol=FailingProtocol(ConflictError("konflikt"))
            )
        with self.assertRaises(RuntimeError):
            trigger.handle_message(
                "brao", ROOT, protocol=FailingProtocol(RuntimeError("inny"))
            )
        # Brak promptu / zły host w handoffie
        class GoodProtocol:
            hostname = "lima-lai-agent"

            def __init__(self, handoff):
                self.handoff = handoff

            def pull(self, *, executor=None):
                return self.handoff

        with self.assertRaises(trigger.TriggerError):
            trigger.handle_message("brao", ROOT, protocol=GoodProtocol(self._handoff(prompt="")))
        with self.assertRaises(trigger.TriggerError):
            trigger.handle_message(
                "brao", ROOT, protocol=GoodProtocol(self._handoff(host="lai-agent"))
            )
        with self.assertRaises(trigger.TriggerError):
            trigger.handle_message(
                "brao", ROOT, protocol=GoodProtocol(self._handoff(state="approved"))
            )

    def test_trigger_cli_non_alias_is_offline(self) -> None:
        out = io.StringIO()
        err = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = trigger.main(["--root", str(ROOT), "--message", "zwykły prompt"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out.getvalue()), {"matched": False})

    def _bra_handoff(self, **overrides):
        data = self._handoff(
            executor="bra",
            host="mac-studio.local",
            claim_id="BRA-CLAIM-abc123",
            prompt="PROMPT BRA Z DYSPOZYCJI",
        )
        data.update(overrides)
        return data

    def test_bra_trigger_only_exact_alias_and_maps_result(self) -> None:
        calls = []

        class FakeProtocol:
            hostname = "mac-studio.local"

            def pull(self, *, executor=None):
                calls.append(executor)
                return self_result

        self_result = self._bra_handoff()
        for message in ("bra extra", "BRA", " bra", "", "bra\n"):
            result = bra_trigger.handle_message(message, Path("/tmp"), protocol=FakeProtocol())
            self.assertFalse(result["matched"])
        self.assertEqual(calls, [])
        result = bra_trigger.handle_message("bra", ROOT, protocol=FakeProtocol())
        self.assertTrue(result["matched"])
        self.assertEqual(result["executor"], "bra")
        self.assertEqual(calls, ["bra"])
        self.assertEqual(result["prompt"], "PROMPT BRA Z DYSPOZYCJI")
        self.assertEqual(result["dispatch_id"], "BRA-TEST-001")
        self.assertEqual(result["claim_id"], "BRA-CLAIM-abc123")
        self.assertFalse(result["resumed"])
        self_result = self._bra_handoff(claim={"resumed": True})
        result = bra_trigger.handle_message("bra", ROOT, protocol=FakeProtocol())
        self.assertTrue(result["resumed"])

    def test_bra_trigger_maps_no_active_conflict_and_bad_handoff(self) -> None:
        class NoActiveDispatchError(Exception):
            pass

        class ConflictError(Exception):
            pass

        class FailingProtocol:
            hostname = "mac-studio.local"

            def __init__(self, exc):
                self.exc = exc

            def pull(self, *, executor=None):
                raise self.exc

        with self.assertRaises(bra_trigger.TriggerError):
            bra_trigger.handle_message(
                "bra", ROOT, protocol=FailingProtocol(NoActiveDispatchError("brak"))
            )
        with self.assertRaises(bra_trigger.TriggerError):
            bra_trigger.handle_message(
                "bra", ROOT, protocol=FailingProtocol(ConflictError("konflikt"))
            )
        with self.assertRaises(RuntimeError):
            bra_trigger.handle_message(
                "bra", ROOT, protocol=FailingProtocol(RuntimeError("inny"))
            )

        class GoodProtocol:
            hostname = "mac-studio.local"

            def __init__(self, handoff):
                self.handoff = handoff

            def pull(self, *, executor=None):
                return self.handoff

        for bad in (
            self._bra_handoff(prompt=""),
            self._bra_handoff(host="inny-host"),
            self._bra_handoff(state="approved"),
            self._bra_handoff(executor="brao"),
        ):
            with self.assertRaises(bra_trigger.TriggerError):
                bra_trigger.handle_message("bra", ROOT, protocol=GoodProtocol(bad))

    def test_bra_trigger_cli_non_alias_is_offline(self) -> None:
        out = io.StringIO()
        err = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = bra_trigger.main(["--root", str(ROOT), "--message", "zwykły prompt"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out.getvalue()), {"matched": False})

    def test_startup_dispatch_idle_conflict_and_preflight(self) -> None:
        class NoActiveDispatchError(Exception):
            pass

        class ConflictError(Exception):
            pass

        class FakeProtocol:
            hostname = "lima-lai-agent"

            def __init__(self, *, handoff=None, pull_error=None, preflight_error=None):
                self.handoff = handoff
                self.pull_error = pull_error
                self.preflight_error = preflight_error
                self.pull_calls = []
                self.preflight_calls = []

            def _resolve_executor(self, executor):
                return executor or "brao"

            def preflight(self, executor):
                self.preflight_calls.append(executor)
                if self.preflight_error:
                    raise self.preflight_error
                return {"executor": executor, "repos": {}}

            def pull(self, *, executor=None):
                self.pull_calls.append(executor)
                if self.pull_error:
                    raise self.pull_error
                return self.handoff

        handoff = self._handoff()
        fake = FakeProtocol(handoff=handoff)
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.dict(
            os.environ, {"BRAGGLY_OPENCODE_BIN": "/opt/opencode", "BRAGGLY_CODEX_BIN": "/opt/codex"}
        ):
            result = startup.run_startup(
                "brao", root=ROOT, protocol=fake, execute=False, out=out, err=err
            )
            self.assertTrue(result["ok"])
            self.assertEqual(result["mode"], "dispatch")
            self.assertEqual(
                result["command"],
                ["/opt/opencode", "--standalone", "--prompt", "PROMPT Z DYSPOZYCJI"],
            )
            self.assertEqual(result["claim_id"], "BRAO-CLAIM-abc123")
            self.assertIn("pobrano dyspozycję", out.getvalue())
            self.assertEqual(err.getvalue(), "")
            self.assertEqual(fake.preflight_calls, ["brao"])
            self.assertEqual(fake.pull_calls, ["brao"])

            idle = startup.run_startup(
                "brao",
                root=ROOT,
                protocol=FakeProtocol(pull_error=NoActiveDispatchError("brak aktywnej")),
                execute=False,
                out=io.StringIO(),
                err=io.StringIO(),
            )
            self.assertTrue(idle["ok"])
            self.assertEqual(idle["mode"], "idle")
            self.assertIsNone(idle["prompt"])
            self.assertEqual(idle["command"], ["/opt/opencode", "--standalone"])

            bra_out = io.StringIO()
            bra_protocol = FakeProtocol(handoff=self._bra_handoff())
            bra = startup.run_startup(
                "bra",
                root=ROOT,
                protocol=bra_protocol,
                execute=False,
                out=bra_out,
                err=io.StringIO(),
            )
            self.assertFalse(bra["ok"])
            self.assertEqual(bra["mode"], "manual")
            self.assertNotIn("command", bra)
            self.assertIn("braggly-bra-trigger.py", bra["message"])
            self.assertIn("codex", bra_out.getvalue())
            self.assertEqual(bra_protocol.preflight_calls, [])
            self.assertEqual(bra_protocol.pull_calls, [])

            conflict = startup.run_startup(
                "brao",
                root=ROOT,
                protocol=FakeProtocol(pull_error=ConflictError("konflikt claimu")),
                execute=False,
                out=io.StringIO(),
                err=io.StringIO(),
            )
            self.assertFalse(conflict["ok"])
            self.assertEqual(conflict["mode"], "blocked")
            self.assertEqual(conflict["exit_code"], 2)

            preflight_fail = startup.run_startup(
                "brao",
                root=ROOT,
                protocol=FakeProtocol(preflight_error=RuntimeError("preflight padł")),
                execute=False,
                out=io.StringIO(),
                err=io.StringIO(),
            )
            self.assertFalse(preflight_fail["ok"])
            self.assertEqual(preflight_fail["mode"], "blocked")

            missing_prompt = startup.run_startup(
                "brao",
                root=ROOT,
                protocol=FakeProtocol(handoff=self._handoff(prompt="  ")),
                execute=False,
                out=io.StringIO(),
                err=io.StringIO(),
            )
            self.assertFalse(missing_prompt["ok"])
            self.assertEqual(missing_prompt["mode"], "blocked")

    def test_build_agent_command(self) -> None:
        with mock.patch.dict(
            os.environ, {"BRAGGLY_CODEX_BIN": "/opt/codex"}, clear=True
        ):
            self.assertEqual(
                startup.build_agent_command("brao", ROOT, "P"),
                ["opencode", "--standalone", "--prompt", "P"],
            )
            with self.assertRaises(ValueError):
                startup.build_agent_command("bra", ROOT, None)
            with self.assertRaises(ValueError):
                startup.build_agent_command("bra", ROOT, "P")
            with self.assertRaises(ValueError):
                startup.build_agent_command("other", ROOT, None)


class InstallerTests(unittest.TestCase):
    def run_script(self, script: Path, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["sh", str(script), *args],
            capture_output=True,
            text=True,
            check=False,
        )

    def test_brao_dry_run_and_install_idempotent(self) -> None:
        dry = self.run_script(INSTALL_BRAO, "--root", str(ROOT), "--dry-run")
        self.assertEqual(dry.returncode, 0, dry.stderr)
        self.assertIn("# >>> Braggly OpenCode alias brao (BRA-001) >>>", dry.stdout)
        self.assertIn("brao()", dry.stdout)
        self.assertIn("tmux new-session -d -s brao", dry.stdout)
        self.assertIn("--executor brao", dry.stdout)
        self.assertIn("--hold-on-error", dry.stdout)
        self.assertIn("OPENCODE_CONFIG", dry.stdout)
        self.assertNotIn("sk-", dry.stdout)

        with tempfile.TemporaryDirectory() as tmp:
            rc = Path(tmp) / "bashrc"
            original = "export FOO=1\nalias lai='echo lai'\n"
            rc.write_text(original, encoding="utf-8")
            first = self.run_script(INSTALL_BRAO, "--root", str(ROOT), "--rc", str(rc))
            self.assertEqual(first.returncode, 0, first.stderr)
            content = rc.read_text(encoding="utf-8")
            self.assertIn("export FOO=1", content)
            self.assertIn("alias lai='echo lai'", content)
            self.assertEqual(content.count("# >>> Braggly OpenCode alias brao (BRA-001) >>>"), 1)
            self.assertEqual(content.count("# <<< Braggly OpenCode alias brao (BRA-001) <<<"), 1)
            backups = sorted(Path(tmp).glob("bashrc.bak.*"))
            self.assertEqual(len(backups), 1)
            self.assertEqual(backups[0].read_text(encoding="utf-8"), original)
            syntax = subprocess.run(["bash", "-n", str(rc)], capture_output=True, text=True)
            self.assertEqual(syntax.returncode, 0, syntax.stderr)

            second = self.run_script(INSTALL_BRAO, "--root", str(ROOT), "--rc", str(rc))
            self.assertEqual(second.returncode, 0, second.stderr)
            self.assertIn("już aktualny", second.stdout)
            self.assertEqual(rc.read_text(encoding="utf-8"), content)
            self.assertEqual(len(list(Path(tmp).glob("bashrc.bak.*"))), 1)

    def test_brao_installer_rejects_incomplete_marker_and_bad_root(self) -> None:
        bad_root = self.run_script(INSTALL_BRAO, "--root", "/nie/istnieje", "--dry-run")
        self.assertNotEqual(bad_root.returncode, 0)
        with tempfile.TemporaryDirectory() as tmp:
            rc = Path(tmp) / "rc"
            rc.write_text("# >>> Braggly OpenCode alias brao (BRA-001) >>>\nbez końca\n", encoding="utf-8")
            before = rc.read_text(encoding="utf-8")
            result = self.run_script(INSTALL_BRAO, "--root", str(ROOT), "--rc", str(rc))
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("niekompletny", result.stderr)
            self.assertEqual(rc.read_text(encoding="utf-8"), before)

    def test_generated_brao_function_uses_tmux_safely(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            rc = tmp_path / "rc"
            result = self.run_script(INSTALL_BRAO, "--root", str(ROOT), "--rc", str(rc))
            self.assertEqual(result.returncode, 0, result.stderr)
            fake_bin = tmp_path / "bin"
            fake_bin.mkdir()
            log = tmp_path / "tmux.log"
            tmux = fake_bin / "tmux"
            tmux.write_text(
                "#!/bin/sh\n"
                "printf '%s\\n' \"$*\" >> \"$FAKE_TMUX_LOG\"\n"
                "if [ \"$1\" = \"has-session\" ]; then\n"
                "  [ \"${FAKE_SESSION_EXISTS:-0}\" = \"1\" ] && exit 0 || exit 1\n"
                "fi\n"
                "exit 0\n",
                encoding="utf-8",
            )
            tmux.chmod(tmux.stat().st_mode | stat.S_IXUSR)

            inside_env = {
                **os.environ,
                "PATH": f"{fake_bin}:{os.environ['PATH']}",
                "TMUX": "/tmp/fake,1,1",
                "FAKE_TMUX_LOG": str(log),
                "FAKE_SESSION_EXISTS": "0",
            }
            script = f'source "{rc}"; brao'
            proc = subprocess.run(
                ["bash", "-c", script], capture_output=True, text=True, env=inside_env
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            lines = log.read_text(encoding="utf-8").splitlines()
            self.assertEqual(lines[0], "has-session -t brao")
            self.assertTrue(any(line.startswith("new-session -d -s brao -c ") for line in lines))
            self.assertIn("switch-client -t brao", lines)

            log.write_text("", encoding="utf-8")
            inside_env["FAKE_SESSION_EXISTS"] = "1"
            proc = subprocess.run(
                ["bash", "-c", script], capture_output=True, text=True, env=inside_env
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            lines = log.read_text(encoding="utf-8").splitlines()
            self.assertEqual(lines, ["has-session -t brao", "switch-client -t brao"])

            log.write_text("", encoding="utf-8")
            outside_env = {**inside_env, "FAKE_SESSION_EXISTS": "0"}
            outside_env.pop("TMUX", None)
            proc = subprocess.run(
                ["bash", "-c", script], capture_output=True, text=True, env=outside_env
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            lines = log.read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), 1)
            self.assertTrue(lines[0].startswith("new-session -A -s brao -c "))

    def test_bra_check_script_keeps_user_alias_and_rc_untouched(self) -> None:
        existing_alias = (
            "alias bra='tmux new-session -A -s bra -c \"$HOME/projekty/braggly\"'\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            zshrc = tmp_path / ".zshrc"
            bashrc = tmp_path / ".bashrc"
            zshrc.write_text("# istniejący wpis\n" + existing_alias, encoding="utf-8")
            bashrc.write_text("export FOO=1\n", encoding="utf-8")
            env = {
                **os.environ,
                "HOME": str(tmp_path),
                "ZDOTDIR": "",
            }
            before_zsh = zshrc.read_bytes()
            before_bash = bashrc.read_bytes()
            dry = subprocess.run(
                ["sh", str(INSTALL_BRA), "--root", str(ROOT), "--dry-run"],
                capture_output=True,
                text=True,
                env=env,
                check=False,
            )
            self.assertEqual(dry.returncode, 0, dry.stderr)
            self.assertIn("alias bra='tmux new-session -A -s bra", dry.stdout)
            self.assertIn("~/projekty/braggly", dry.stdout)
            self.assertIn("codex-ds", dry.stdout)
            self.assertIn("niezmieniony", dry.stdout.lower())
            self.assertNotIn("# >>> Braggly Codex alias", dry.stdout)
            self.assertNotIn("bra()", dry.stdout)
            check = subprocess.run(
                ["sh", str(INSTALL_BRA), "--root", str(ROOT)],
                capture_output=True,
                text=True,
                env=env,
                check=False,
            )
            self.assertEqual(check.returncode, 0, check.stderr)
            self.assertEqual(zshrc.read_bytes(), before_zsh)
            self.assertEqual(bashrc.read_bytes(), before_bash)
            self.assertEqual(list(tmp_path.glob(".*.bak.*")), [])
            self.assertEqual(
                sorted(p.name for p in tmp_path.iterdir()), [".bashrc", ".zshrc"]
            )

    def test_bra_check_script_validates_files_and_root(self) -> None:
        bad_root = self.run_script(INSTALL_BRA, "--root", "/nie/istnieje", "--dry-run")
        self.assertNotEqual(bad_root.returncode, 0)
        self.assertIn("workspace", bad_root.stderr)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "scripts").mkdir()
            shutil.copy2(
                ROOT / "scripts" / "braggly-dispatch.py",
                root / "scripts" / "braggly-dispatch.py",
            )
            result = self.run_script(INSTALL_BRA, "--root", str(root), "--dry-run")
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("braggly-bra-trigger.py", result.stderr)
            self.assertEqual(
                sorted(p.relative_to(root).as_posix() for p in root.rglob("*")),
                ["scripts", "scripts/braggly-dispatch.py"],
            )


class SyncTests(unittest.TestCase):
    SECRET_WORKSPACE = "TOP_SECRET_DEV_SECRETS_VALUE_123"
    SECRET_ENV_LOCAL = "TOP_SECRET_ENV_LOCAL_VALUE_456"
    SECRET_ENV_DEV = "TOP_SECRET_ENV_DEV_VALUE_789"

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.config = copy.deepcopy(CONFIG)
        self.secrets_file = self.root / "dev-secrets" / "backend-dev.env"
        self.secrets_file.parent.mkdir(parents=True)
        self.secrets_file.write_text(
            f"API_KEY={self.SECRET_WORKSPACE}\n", encoding="utf-8"
        )

        # Backend: bazowy commit aplikacji + lokalny commit wyłącznie protokołu
        # (katalog braggly-protocol/ oraz ścieżka towarzysząca .github/ISSUE_TEMPLATE/).
        self.backend = self.root / "backend"
        init_repo(self.backend, "kielak1/braggly")
        base_backend = commit_files(
            self.backend, {"app.txt": "base app\n"}, "backend base"
        )
        self.backend_base = base_backend
        git(self.backend, "update-ref", "refs/remotes/origin/prod", base_backend)
        (self.backend / "README.md").write_text("stash backend\n", encoding="utf-8")
        git(
            self.backend,
            "stash",
            "push",
            "-m",
            "pre-prod-sync-backend",
            "--",
            "README.md",
        )
        protocol_backend = commit_files(
            self.backend,
            {
                "braggly-protocol/README.md": "# protocol local v1\n",
                ".github/ISSUE_TEMPLATE/braggly-dispatch-test.md": "template v1\n",
            },
            "protocol local v1",
        )
        self.backend_protocol = protocol_backend
        git(self.backend, "update-ref", "refs/remotes/origin/lai-control", protocol_backend)

        # Frontend: chroniony next.config.mjs, src/styles/globals.css, .env.local,
        # śledzone pliki .env.* (sekretne) oraz stash.
        self.frontend = self.root / "frontend"
        init_repo(self.frontend, "kielak1/braggly-frontend")
        base_frontend = commit_files(
            self.frontend,
            {
                "next.config.mjs": "// base config\n",
                "src/styles/globals.css": "body { color: black; }\n",
                ".env.development": f"DEV_KEY={self.SECRET_ENV_DEV}\n",
                ".env.production": "PROD_PLACEHOLDER=base\n",
                "app.txt": "frontend base\n",
            },
            "frontend base",
        )
        self.frontend_base = base_frontend
        git(self.frontend, "update-ref", "refs/remotes/origin/main", base_frontend)
        (self.frontend / "README.md").write_text("stash frontend\n", encoding="utf-8")
        git(
            self.frontend,
            "stash",
            "push",
            "-m",
            "pre-prod-sync-frontend",
            "--",
            "README.md",
        )
        (self.frontend / ".env.local").write_text(
            f"LOCAL_KEY={self.SECRET_ENV_LOCAL}\n", encoding="utf-8"
        )
        self.frontend_protected = {
            "next.config.mjs": "// base config\n// allowedDevOrigins local\n",
            "src/styles/globals.css": "body { color: black; }\n/* local dev */\n",
            ".env.local": f"LOCAL_KEY={self.SECRET_ENV_LOCAL}\n",
        }
        (self.frontend / "next.config.mjs").write_text(
            self.frontend_protected["next.config.mjs"], encoding="utf-8"
        )
        (self.frontend / "src/styles/globals.css").write_text(
            self.frontend_protected["src/styles/globals.css"], encoding="utf-8"
        )
        self.backend_stashes = self.stash_ids(self.backend)
        self.frontend_stashes = self.stash_ids(self.frontend)
        self.assertEqual(len(self.backend_stashes), 1)
        self.assertEqual(len(self.frontend_stashes), 1)

    @staticmethod
    def stash_ids(repo: Path) -> list[str]:
        raw = git(repo, "stash", "list", "--format=%H")
        return [line.strip() for line in raw.splitlines() if line.strip()]

    def advance_source(
        self, repo: Path, ref: str, parent: str | None, files: dict[str, str], message: str
    ) -> str:
        sha = source_commit(repo, parent, files, message)
        git(repo, "update-ref", ref, sha)
        return sha

    def head(self, repo: Path) -> str:
        return git(repo, "rev-parse", "HEAD")

    def status(self, repo: Path) -> str:
        return git(repo, "status", "--porcelain=v1", "--untracked-files=all")

    def assert_preserved(self) -> None:
        for rel, content in self.frontend_protected.items():
            self.assertEqual(
                (self.frontend / rel).read_text(encoding="utf-8"), content, rel
            )
        self.assertEqual(self.stash_ids(self.backend), self.backend_stashes)
        self.assertEqual(self.stash_ids(self.frontend), self.frontend_stashes)
        self.assertEqual(
            self.secrets_file.read_text(encoding="utf-8"),
            f"API_KEY={self.SECRET_WORKSPACE}\n",
        )

    def assert_no_secrets(self, payload: object) -> None:
        text = json.dumps(payload, ensure_ascii=False)
        for secret in (
            self.SECRET_WORKSPACE,
            self.SECRET_ENV_LOCAL,
            self.SECRET_ENV_DEV,
        ):
            self.assertNotIn(secret, text)

    def codes(self, result: dict) -> set[str]:
        return {str(item.get("code")) for item in result.get("reasons", [])}

    # ------------------------------------------------------------------
    # Obaj wykonawcy, konfiguracja, ochrona danych i raportowanie URL/SHA
    # ------------------------------------------------------------------
    def test_plan_for_both_executors_and_protected_state(self) -> None:
        self.assertEqual(
            syncmod.resolve_executor(
                self.config, None, platform_name="Darwin", hostname="mac-studio"
            ),
            "bra",
        )
        self.assertEqual(
            syncmod.resolve_executor(
                self.config,
                None,
                platform_name="Linux",
                hostname="lima-lai-agent",
            ),
            "brao",
        )
        with self.assertRaises(syncmod.SyncError):
            syncmod.resolve_executor(
                self.config, None, platform_name="Linux", hostname="inny-host"
            )

        results = {}
        for executor in ("bra", "brao"):
            result = syncmod.sync_workspace(
                self.root, self.config, executor=executor, apply=False
            )
            results[executor] = result
            self.assertTrue(result["ok"], result["reasons"])
            self.assertFalse(result["blocked"])
            self.assertEqual(result["executor"], executor)
            self.assertEqual(result["accepted_sources"], {"backend": "prod", "frontend": "main"})
            self.assertIn("backend: up-to-date", result["summary"])
            self.assertIn("frontend: up-to-date", result["summary"])
            self.assert_no_secrets(result)

            backend = result["repos"]["backend"]
            self.assertEqual(backend["relation"], "up-to-date")
            self.assertEqual(backend["action"], "none")
            self.assertEqual(len(backend["local_protocol_commits"]), 1)
            self.assertEqual(
                backend["local_protocol_commits"][0]["sha"], self.backend_protocol
            )
            self.assertEqual(backend["unknown_local_commits"], [])
            self.assertTrue(backend["protocol"]["preserved"])
            self.assertFalse(backend["protocol"]["update_available"])

            frontend = result["repos"]["frontend"]
            self.assertEqual(frontend["relation"], "up-to-date")
            self.assertEqual(frontend["unknown_local_commits"], [])
            self.assertEqual(
                set(frontend["dirty"]["protected_modified"]),
                {"next.config.mjs", "src/styles/globals.css"},
            )
            self.assertIn(".env.local", frontend["dirty"]["protected_untracked"])
            self.assertEqual(frontend["dirty"]["unknown_modified"], [])
            self.assertEqual(frontend["dirty"]["unknown_untracked"], [])
            self.assertTrue(frontend["protected"]["preserved"])
            self.assertEqual(frontend["stashes"]["count"], 1)
            self.assertTrue(frontend["stashes"]["preserved"])
            self.assertEqual(
                set(frontend["protected"]["paths"]),
                {"next.config.mjs", "src/styles/globals.css", ".env.local"},
            )
            self.assertTrue(all(item["preserved"] for item in result["workspace_protected"].values()))
            self.assertTrue(result["workspace_protected"]["dev-secrets"]["present"])
            self.assertTrue(result["workspace_protected"]["dev-secrets"]["preserved"])

        self.assertEqual(
            results["brao"]["dev"]["frontend_url"], "https://braggly-lai.kielak.com"
        )
        self.assertEqual(
            results["brao"]["dev"]["backend_url"],
            "https://bragglybackend-lai.kielak.com",
        )
        self.assertEqual(
            results["bra"]["dev"]["frontend_url"], "https://bragglydev.kielak.com"
        )
        self.assertEqual(
            results["bra"]["dev"]["backend_url"],
            "https://bragglybackenddev.kielak.com",
        )
        self.assertTrue(results["bra"]["dev"]["isolated_per_executor"])
        self.assertEqual(
            results["brao"]["dev"]["reported"]["backend"]["local_head"],
            self.backend_protocol,
        )
        self.assertEqual(
            results["brao"]["dev"]["reported"]["frontend"]["source_head"],
            self.frontend_base,
        )
        self.assert_preserved()
        self.assertEqual(self.head(self.backend), self.backend_protocol)
        self.assertEqual(self.head(self.frontend), self.frontend_base)

        health = {}
        for executor in ("bra", "brao"):
            result = syncmod.sync_workspace(
                self.root,
                self.config,
                executor=executor,
                check_dev=True,
                dev_status=lambda url, timeout: 403 if "backend" in url else 200,
            )
            health[executor] = result
            self.assertTrue(result["dev"]["health"]["frontend"]["ok"])
            self.assertTrue(result["dev"]["health"]["backend"]["ok"])
            self.assertEqual(result["dev"]["health"]["frontend"]["status"], 200)
            self.assertEqual(result["dev"]["health"]["backend"]["status"], 403)
        self.assertIn(
            "https://braggly-lai.kielak.com", health["brao"]["dev"]["frontend_url"]
        )

    # ------------------------------------------------------------------
    # Apply: merge zachowujący protokół + fast-forward z ochroną DEV
    # ------------------------------------------------------------------
    def test_apply_merge_and_fast_forward_preserves_everything(self) -> None:
        source_backend = self.advance_source(
            self.backend,
            "refs/remotes/origin/prod",
            self.backend_base,
            {"app.txt": "backend v2\n", "new-backend.txt": "new app file\n"},
            "backend v2",
        )
        source_frontend = self.advance_source(
            self.frontend,
            "refs/remotes/origin/main",
            self.frontend_base,
            {"app.txt": "frontend v2\n", "new-frontend.txt": "new ui file\n"},
            "frontend v2",
        )

        plan = syncmod.sync_workspace(self.root, self.config, executor="brao")
        self.assertFalse(plan["blocked"], plan["reasons"])
        self.assertEqual(plan["repos"]["backend"]["relation"], "protocol-only-merge")
        self.assertEqual(plan["repos"]["backend"]["action"], "merge")
        self.assertEqual(plan["repos"]["frontend"]["relation"], "fast-forward")
        self.assertEqual(plan["repos"]["frontend"]["action"], "fast-forward")
        self.assertFalse((self.backend / "new-backend.txt").exists())
        self.assertFalse((self.frontend / "new-frontend.txt").exists())
        self.assertEqual(self.head(self.backend), self.backend_protocol)
        self.assertEqual(self.head(self.frontend), self.frontend_base)

        applied = syncmod.sync_workspace(
            self.root, self.config, executor="brao", apply=True
        )
        self.assertTrue(applied["ok"], applied["reasons"])
        self.assertFalse(applied["blocked"])
        self.assertTrue(applied["repos"]["backend"]["applied"])
        self.assertTrue(applied["repos"]["backend"]["changed"])
        self.assertNotEqual(self.head(self.backend), self.backend_protocol)
        self.assertEqual((self.backend / "app.txt").read_text(encoding="utf-8"), "backend v2\n")
        self.assertEqual((self.backend / "new-backend.txt").read_text(encoding="utf-8"), "new app file\n")
        self.assertEqual(
            (self.backend / "braggly-protocol" / "README.md").read_text(encoding="utf-8"),
            "# protocol local v1\n",
        )
        self.assertEqual(
            (self.backend / ".github" / "ISSUE_TEMPLATE" / "braggly-dispatch-test.md").read_text(
                encoding="utf-8"
            ),
            "template v1\n",
        )
        git(self.backend, "merge-base", "--is-ancestor", self.backend_protocol, "HEAD")
        git(self.backend, "merge-base", "--is-ancestor", source_backend, "HEAD")
        self.assertEqual(self.status(self.backend), "")

        self.assertTrue(applied["repos"]["frontend"]["applied"])
        self.assertTrue(applied["repos"]["frontend"]["changed"])
        self.assertEqual(self.head(self.frontend), source_frontend)
        self.assertEqual((self.frontend / "app.txt").read_text(encoding="utf-8"), "frontend v2\n")
        self.assertEqual((self.frontend / "new-frontend.txt").read_text(encoding="utf-8"), "new ui file\n")
        self.assertEqual(git(self.frontend, "diff", "--cached", "--name-only"), "")
        self.assert_preserved()
        self.assert_no_secrets(applied)
        self.assertTrue(applied["repos"]["backend"]["protocol"]["preserved"])
        self.assertTrue(applied["repos"]["frontend"]["protected"]["preserved"])
        self.assertTrue(applied["repos"]["frontend"]["stashes"]["preserved"])
        self.assertEqual(
            applied["dev"]["reported"]["backend"]["local_head"],
            self.head(self.backend),
        )
        self.assertEqual(
            applied["dev"]["reported"]["frontend"]["source_head"], source_frontend
        )

        summary = syncmod.report_summary(applied)
        self.assertIn("executor=brao", summary)
        self.assertIn("frontend=https://braggly-lai.kielak.com", summary)
        self.assertNotIn(self.SECRET_ENV_LOCAL, summary)
        self.assertIn(source_frontend, summary)
        self.assertIn(self.head(self.backend), summary)

        # Ponowny plan po synchronizacji: brak fałszywego unknown_local_commits
        # dla commita merge utworzonego przez mechanizm.
        replan = syncmod.sync_workspace(self.root, self.config, executor="brao")
        self.assertFalse(replan["blocked"], replan["reasons"])
        self.assertEqual(replan["repos"]["backend"]["relation"], "up-to-date")
        self.assertEqual(replan["repos"]["frontend"]["relation"], "up-to-date")
        self.assertEqual(replan["repos"]["backend"]["unknown_local_commits"], [])
        self.assertEqual(replan["repos"]["frontend"]["unknown_local_commits"], [])
        self.assert_no_secrets(replan)

        # Kolejny wykonawca (bra) na tej samej kopii też widzi up-to-date i własne DEV.
        plan_bra = syncmod.sync_workspace(self.root, self.config, executor="bra")
        self.assertFalse(plan_bra["blocked"], plan_bra["reasons"])
        self.assertEqual(plan_bra["dev"]["frontend_url"], "https://bragglydev.kielak.com")

    # ------------------------------------------------------------------
    # Blokady: lokalne zmiany, pliki nieśledzone, staged, mieszane commity
    # ------------------------------------------------------------------
    def test_block_unknown_local_changes_and_untracked_files(self) -> None:
        (self.frontend / "README.md").write_text("lokalny nieznany kod\n", encoding="utf-8")
        (self.frontend / "notes.txt").write_text("nieznany plik\n", encoding="utf-8")
        before = (
            self.head(self.frontend),
            self.status(self.frontend),
            (self.frontend / "README.md").read_text(encoding="utf-8"),
        )
        result = syncmod.sync_workspace(
            self.root, self.config, executor="brao", apply=True
        )
        self.assertTrue(result["blocked"])
        self.assertFalse(result["ok"])
        self.assertTrue({"unknown_local_changes", "unknown_local_files"} <= self.codes(result))
        self.assertFalse(result["repos"]["frontend"]["applied"])
        self.assertEqual(
            before,
            (
                self.head(self.frontend),
                self.status(self.frontend),
                (self.frontend / "README.md").read_text(encoding="utf-8"),
            ),
        )
        self.assertTrue((self.frontend / "notes.txt").exists())
        self.assert_preserved()

    def test_block_staged_changes(self) -> None:
        (self.frontend / "README.md").write_text("staged lokalnie\n", encoding="utf-8")
        git(self.frontend, "add", "README.md")
        staged_before = (self.head(self.frontend), self.status(self.frontend))
        result = syncmod.sync_workspace(
            self.root, self.config, executor="brao", apply=True
        )
        self.assertTrue(result["blocked"])
        self.assertIn("staged_changes", self.codes(result))
        self.assertEqual(staged_before, (self.head(self.frontend), self.status(self.frontend)))
        self.assert_preserved()

    def test_block_modified_tracked_secret(self) -> None:
        (self.frontend / ".env.development").write_text(
            f"DEV_KEY={self.SECRET_ENV_DEV}\nLOCAL_OVERRIDE=1\n", encoding="utf-8"
        )
        before = (self.head(self.frontend), self.status(self.frontend))
        result = syncmod.sync_workspace(
            self.root, self.config, executor="bra", apply=True
        )
        self.assertTrue(result["blocked"])
        self.assertIn("secret_local_changes", self.codes(result))
        self.assertFalse(result["ok"])
        self.assertEqual(before, (self.head(self.frontend), self.status(self.frontend)))
        self.assert_no_secrets(result)
        self.assert_preserved()

    def test_block_unknown_local_and_mixed_commits(self) -> None:
        local_commit = commit_file(
            self.frontend, "local-app.txt", "local app\n", "local unknown app"
        )
        source_sha = self.advance_source(
            self.frontend,
            "refs/remotes/origin/main",
            self.frontend_base,
            {"app.txt": "source v2\n"},
            "source v2",
        )
        before = (self.head(self.frontend), self.status(self.frontend))
        result = syncmod.sync_workspace(
            self.root, self.config, executor="brao", apply=True
        )
        self.assertTrue(result["blocked"])
        self.assertIn("unknown_local_commits", self.codes(result))
        frontend = result["repos"]["frontend"]
        self.assertEqual(frontend["relation"], "diverged-unknown-local")
        self.assertEqual(frontend["action"], "blocked")
        self.assertEqual(frontend["unknown_local_commits"][0]["sha"], local_commit)
        self.assertNotEqual(source_sha, self.head(self.frontend))
        self.assertEqual(before, (self.head(self.frontend), self.status(self.frontend)))
        self.assertTrue((self.frontend / "local-app.txt").exists())
        self.assertEqual(
            (self.frontend / "local-app.txt").read_text(encoding="utf-8"), "local app\n"
        )
        self.assert_preserved()

    def test_block_mixed_backend_commit(self) -> None:
        mixed = commit_files(
            self.backend,
            {
                "braggly-protocol/extra.md": "protocol extra\n",
                "backend-local-app.txt": "local app code\n",
            },
            "mixed protocol and app",
        )
        result = syncmod.sync_workspace(
            self.root, self.config, executor="brao", apply=True
        )
        self.assertTrue(result["blocked"])
        self.assertTrue(
            {"unknown_local_commits", "mixed_local_commit"} <= self.codes(result)
        )
        self.assertEqual(self.head(self.backend), mixed)
        self.assert_preserved()

    # ------------------------------------------------------------------
    # Rozbieżne historie, konflikty, zmiany źródła w plikach chronionych
    # ------------------------------------------------------------------
    def test_block_no_merge_base_and_no_mutation(self) -> None:
        orphan = source_commit(
            self.backend, None, {"app.txt": "orphan app\n"}, "orphan source"
        )
        git(self.backend, "update-ref", "refs/remotes/origin/prod", orphan)
        before = (self.head(self.backend), self.status(self.backend))
        result = syncmod.sync_workspace(
            self.root, self.config, executor="brao", apply=True
        )
        self.assertTrue(result["blocked"])
        self.assertIn("no_merge_base", self.codes(result))
        backend = result["repos"]["backend"]
        self.assertEqual(backend["relation"], "no-merge-base")
        self.assertFalse(backend["applied"])
        self.assertEqual(before, (self.head(self.backend), self.status(self.backend)))
        self.assertEqual(
            (self.backend / "braggly-protocol" / "README.md").read_text(encoding="utf-8"),
            "# protocol local v1\n",
        )
        self.assert_preserved()

    def test_block_merge_conflict_without_mutation(self) -> None:
        source_sha = self.advance_source(
            self.backend,
            "refs/remotes/origin/prod",
            self.backend_base,
            {"braggly-protocol/README.md": "# protocol source v2\n"},
            "source changes protocol conflicting with local protocol",
        )
        before = (self.head(self.backend), self.status(self.backend))
        result = syncmod.sync_workspace(
            self.root, self.config, executor="brao", apply=True
        )
        self.assertTrue(result["blocked"])
        codes = self.codes(result)
        self.assertIn("source_mixes_protocol", codes)
        self.assertIn("merge_conflict", codes)
        backend = result["repos"]["backend"]
        self.assertIn("braggly-protocol/README.md", backend["conflicts"])
        self.assertFalse(backend["applied"])
        self.assertEqual(before, (self.head(self.backend), self.status(self.backend)))
        self.assertEqual(
            (self.backend / "braggly-protocol" / "README.md").read_text(encoding="utf-8"),
            "# protocol local v1\n",
        )
        self.assertNotEqual(self.head(self.backend), source_sha)
        self.assert_preserved()

        # Dodatkowo bezpośredni test detekcji konfliktu na izolowanym repo.
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            init_repo(repo, "kielak1/braggly")
            base = self.head(repo)
            left = source_commit(repo, base, {"conflict.txt": "lewa\n"}, "left")
            right = source_commit(repo, base, {"conflict.txt": "prawa\n"}, "right")
            self.assertEqual(self.head(repo), base)
            detected = syncmod._detect_merge_conflicts(repo, left, right)
            self.assertTrue(detected["checked"])
            self.assertEqual(detected["conflicts"], ["conflict.txt"])
            self.assertEqual(self.head(repo), base)
            self.assertFalse((repo / "conflict.txt").exists())

    def test_block_source_changing_protected_path_or_secrets(self) -> None:
        self.advance_source(
            self.frontend,
            "refs/remotes/origin/main",
            self.frontend_base,
            {"src/styles/globals.css": "body { color: red; }\n"},
            "source wants to overwrite protected globals.css",
        )
        before = (self.head(self.frontend), self.status(self.frontend))
        result = syncmod.sync_workspace(
            self.root, self.config, executor="brao", apply=True
        )
        self.assertTrue(result["blocked"])
        self.assertIn("protected_source_change", self.codes(result))
        self.assertEqual(before, (self.head(self.frontend), self.status(self.frontend)))
        self.assertEqual(
            (self.frontend / "src/styles/globals.css").read_text(encoding="utf-8"),
            self.frontend_protected["src/styles/globals.css"],
        )
        self.assert_preserved()

    def test_block_source_changing_tracked_secret(self) -> None:
        self.advance_source(
            self.frontend,
            "refs/remotes/origin/main",
            self.frontend_base,
            {".env.development": "DEV_KEY=source-overwrite\n"},
            "source wants to overwrite tracked env",
        )
        result = syncmod.sync_workspace(
            self.root, self.config, executor="brao", apply=True
        )
        self.assertTrue(result["blocked"])
        self.assertIn("source_changes_secrets", self.codes(result))
        self.assert_no_secrets(result)
        self.assert_preserved()

    # ------------------------------------------------------------------
    # Aktualizacja protokołu i rozdzielenie od kodu aplikacji
    # ------------------------------------------------------------------
    def test_protocol_update_hint_and_source_protocol_block(self) -> None:
        new_protocol = source_commit(
            self.backend,
            self.backend_protocol,
            {"braggly-protocol/README.md": "# protocol remote v2\n"},
            "protocol remote update",
        )
        git(self.backend, "update-ref", "refs/remotes/origin/lai-control", new_protocol)
        source_app = self.advance_source(
            self.backend,
            "refs/remotes/origin/prod",
            self.backend_base,
            {"app.txt": "backend v2\n"},
            "backend app v2",
        )
        result = syncmod.sync_workspace(self.root, self.config, executor="brao")
        self.assertFalse(result["blocked"], result["reasons"])
        backend = result["repos"]["backend"]
        self.assertTrue(backend["protocol"]["update_available"])
        self.assertIn(
            "braggly-protocol-install.py", backend["protocol"]["update_hint"]
        )
        self.assertEqual(backend["action"], "merge")

        applied = syncmod.sync_workspace(
            self.root, self.config, executor="brao", apply=True
        )
        self.assertTrue(applied["ok"], applied["reasons"])
        self.assertEqual(
            (self.backend / "braggly-protocol" / "README.md").read_text(encoding="utf-8"),
            "# protocol local v1\n",
        )
        self.assertEqual(
            (self.backend / "app.txt").read_text(encoding="utf-8"), "backend v2\n"
        )
        self.assertTrue(applied["repos"]["backend"]["protocol"]["preserved"])
        self.assertTrue(applied["repos"]["backend"]["protocol"]["update_available"])
        git(self.backend, "merge-base", "--is-ancestor", source_app, "HEAD")

    def test_source_modifying_companion_protocol_path_is_blocked(self) -> None:
        source_sha = self.advance_source(
            self.backend,
            "refs/remotes/origin/prod",
            self.backend_base,
            {".github/ISSUE_TEMPLATE/braggly-dispatch-test.md": "source template change\n"},
            "source mixes template path",
        )
        before = (self.head(self.backend), self.status(self.backend))
        result = syncmod.sync_workspace(
            self.root, self.config, executor="brao", apply=True
        )
        self.assertTrue(result["blocked"])
        self.assertIn("source_mixes_protocol", self.codes(result))
        self.assertFalse(result["repos"]["backend"]["applied"])
        self.assertEqual(before, (self.head(self.backend), self.status(self.backend)))
        self.assertEqual(
            (self.backend / ".github" / "ISSUE_TEMPLATE" / "braggly-dispatch-test.md").read_text(
                encoding="utf-8"
            ),
            "template v1\n",
        )
        self.assertNotEqual(self.head(self.backend), source_sha)
        self.assert_preserved()

    # ------------------------------------------------------------------
    # PROD: osobna zgoda właściciela, brak apply
    # ------------------------------------------------------------------
    def test_prod_requires_separate_owner_consent_and_never_applies(self) -> None:
        before_heads = (self.head(self.backend), self.head(self.frontend))
        no_consent = syncmod.sync_workspace(
            self.root,
            self.config,
            executor="brao",
            mode="prod",
            apply=True,
            dispatch_prod_approved=True,
        )
        self.assertTrue(no_consent["blocked"])
        self.assertIn("PROD_CONSENT_REQUIRED", self.codes(no_consent))
        self.assertFalse(no_consent["prod"]["owner_consent_present"])
        self.assertFalse(no_consent["prod"]["applied"])
        self.assertEqual(before_heads, (self.head(self.backend), self.head(self.frontend)))

        invalid = syncmod.sync_workspace(
            self.root,
            self.config,
            executor="brao",
            mode="prod",
            owner_consent_prod="nie-bra",
        )
        self.assertTrue(invalid["blocked"])
        self.assertIn("PROD_CONSENT_REQUIRED", self.codes(invalid))

        consent_plan = syncmod.sync_workspace(
            self.root,
            self.config,
            executor="brao",
            mode="prod",
            owner_consent_prod="BRA-TEST-PROD",
            apply=False,
        )
        self.assertFalse(consent_plan["blocked"], consent_plan["reasons"])
        self.assertTrue(consent_plan["prod"]["owner_consent_present"])
        self.assertTrue(consent_plan["prod"]["prod_ready"])
        self.assertFalse(consent_plan["prod"]["applied"])
        self.assertIn("prod: plan-only", consent_plan["summary"])
        self.assertEqual(before_heads, (self.head(self.backend), self.head(self.frontend)))

        consent_apply = syncmod.sync_workspace(
            self.root,
            self.config,
            executor="brao",
            mode="prod",
            owner_consent_prod="BRA-TEST-PROD",
            apply=True,
        )
        self.assertTrue(consent_apply["blocked"])
        self.assertIn("PROD_APPLY_FORBIDDEN", self.codes(consent_apply))
        self.assertFalse(consent_apply["prod"]["prod_ready"])
        self.assertFalse(consent_apply["prod"]["applied"])
        self.assertEqual(before_heads, (self.head(self.backend), self.head(self.frontend)))
        self.assert_preserved()

    # ------------------------------------------------------------------
    # CLI i kody wyjścia
    # ------------------------------------------------------------------
    def test_cli_exit_codes_and_offline_no_mutation(self) -> None:
        config_dir = self.root / "config"
        config_dir.mkdir()
        config_path = config_dir / "braggly-protocol.json"
        config_path.write_text(json.dumps(self.config), encoding="utf-8")

        out = io.StringIO()
        err = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = syncmod.main(
                [
                    "--root", str(self.root),
                    "--config", str(config_path),
                    "--executor", "brao",
                ]
            )
        self.assertEqual(code, 0, err.getvalue())
        payload = json.loads(out.getvalue())
        self.assertFalse(payload["blocked"])
        self.assert_no_secrets(payload)

        (self.frontend / "README.md").write_text("lokalna zmiana\n", encoding="utf-8")
        out = io.StringIO()
        err = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = syncmod.main(
                [
                    "--root", str(self.root),
                    "--config", str(config_path),
                    "--executor", "brao",
                    "--apply",
                ]
            )
        self.assertEqual(code, 2)
        payload = json.loads(out.getvalue())
        self.assertTrue(payload["blocked"])
        self.assertIn("unknown_local_changes", self.codes(payload))

        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            code = syncmod.main(
                [
                    "--root", str(self.root),
                    "--config", str(self.root / "brak-config.json"),
                    "--executor", "brao",
                ]
            )
        self.assertEqual(code, 1)
        self.assertIn("ERROR:", err.getvalue())

    def test_branch_guards_per_executor(self) -> None:
        git(self.frontend, "checkout", "-q", "-b", "inna-galaz")
        result = syncmod.sync_workspace(self.root, self.config, executor="brao")
        self.assertTrue(result["blocked"])
        self.assertIn("wrong_local_branch", self.codes(result))
        result = syncmod.sync_workspace(self.root, self.config, executor="bra")
        self.assertTrue(result["blocked"])
        self.assertIn("wrong_local_branch", self.codes(result))
        git(self.frontend, "checkout", "-q", "main")
        for executor in ("bra", "brao"):
            result = syncmod.sync_workspace(self.root, self.config, executor=executor)
            self.assertTrue(result["ok"], result["reasons"])


PROTOCOL_INSTALLER = ROOT / "scripts" / "braggly-protocol-install.py"
PROTOCOL_SOURCE_FILES = (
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
    "reports/2026-12-25-braggly-codex-trigger-fix.md",
    "tests/test_braggly_protocol.py",
)


class ProtocolInstallerTests(unittest.TestCase):
    def make_source(self, base: Path) -> Path:
        source = base / "repo"
        workspace = source / "braggly-protocol" / "workspace"
        for rel in PROTOCOL_SOURCE_FILES:
            target = workspace / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / rel, target)
        (source / "braggly-protocol" / "install.py").parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(PROTOCOL_INSTALLER, source / "braggly-protocol" / "install.py")
        return source

    def run_installer(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(PROTOCOL_INSTALLER), *args],
            capture_output=True,
            text=True,
            check=False,
        )

    def test_install_update_dry_run_and_protect_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            source = self.make_source(base)
            root = base / "workspace"
            root.mkdir()
            protected = {
                "frontend/next.config.mjs": "// lokalna konfiguracja DEV\n",
                "frontend/.env.local": "PRIVATE_LOCAL_ONLY=one\n",
                "backend/.env": "PRIVATE_BACKEND_ONLY=two\n",
                "dev-secrets/example.txt": "PRIVATE_SECRET_FILE=three\n",
            }
            for rel, content in protected.items():
                target = root / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(content, encoding="utf-8")

            first = self.run_installer(
                "--root", str(root), "--source-dir", str(source), "--ref", "lai-control"
            )
            self.assertEqual(first.returncode, 0, first.stderr)
            self.assertIn("CREATE AGENTS.md", first.stdout)
            self.assertIn("CREATE .opencode/opencode.jsonc", first.stdout)
            self.assertIn("CREATE scripts/braggly-protocol-install.py", first.stdout)
            for rel in PROTOCOL_SOURCE_FILES:
                self.assertTrue((root / rel).is_file(), rel)
                self.assertEqual((root / rel).read_bytes(), (ROOT / rel).read_bytes())
            self.assertTrue(os.access(root / "scripts" / "braggly-dispatch.py", os.X_OK))
            self.assertTrue(os.access(root / "scripts" / "braggly-sync.py", os.X_OK))
            self.assertTrue(os.access(root / "scripts" / "braggly-bra-trigger.py", os.X_OK))
            self.assertTrue(os.access(root / "scripts" / "braggly-install-bra.sh", os.X_OK))
            for rel, content in protected.items():
                self.assertEqual((root / rel).read_text(encoding="utf-8"), content)

            opencode = (root / ".opencode" / "opencode.jsonc").read_text(encoding="utf-8")
            plugin_path = str((root / ".opencode" / "plugins" / "braggly-dispatch").resolve())
            self.assertIn(plugin_path, opencode)
            self.assertIn('"$schema": "https://opencode.ai/config.json"', opencode)
            # Plik generowany dla konkretnego workspace nie jest kopiowany z repo.
            self.assertFalse((source / "braggly-protocol" / "workspace" / ".opencode" / "opencode.jsonc").exists())

            metadata = json.loads(
                (root / ".braggly" / "protocol-version.json").read_text(encoding="utf-8")
            )
            self.assertEqual(metadata["schema"], "braggly-protocol-install-v1")
            self.assertEqual(metadata["source_repo"], "kielak1/braggly")
            self.assertEqual(metadata["source_ref"], "lai-control")
            self.assertTrue(metadata["source"].startswith("local:"))
            self.assertIsNone(metadata["commit_sha"])
            self.assertIn("AGENTS.md", metadata["managed_files"])
            self.assertIn(".opencode/opencode.jsonc", metadata["managed_files"])
            self.assertIn("scripts/braggly-protocol-install.py", metadata["managed_files"])

            # Ponowne uruchomienie: idempotentne, bez nowych kopii zapasowych.
            second = self.run_installer("--root", str(root), "--source-dir", str(source))
            self.assertEqual(second.returncode, 0, second.stderr)
            self.assertIn("utworzono=0 zaktualizowano=0", second.stdout)
            self.assertIn("kopie_zapasowe=0", second.stdout)
            backups_root = root / ".braggly" / "backups"
            self.assertFalse(backups_root.exists() and any(backups_root.rglob("*")))

            # Aktualizacja lokalnego pliku: kopia zapasowa starej wersji + podmiana.
            installed_doc = root / "docs" / "operations.md"
            old_content = "STARA LOKALNA WERSJA\n"
            installed_doc.write_text(old_content, encoding="utf-8")
            third = self.run_installer("--root", str(root), "--source-dir", str(source))
            self.assertEqual(third.returncode, 0, third.stderr)
            self.assertIn("UPDATE docs/operations.md", third.stdout)
            self.assertEqual(installed_doc.read_bytes(), (ROOT / "docs" / "operations.md").read_bytes())
            backups = list((root / ".braggly" / "backups").rglob("operations.md"))
            self.assertEqual(len(backups), 1)
            self.assertEqual(backups[0].read_text(encoding="utf-8"), old_content)

            # Źródło z nowszą wersją + dry-run: brak zapisu, potem aktualizacja.
            source_doc = source / "braggly-protocol" / "workspace" / "docs" / "operations.md"
            source_doc.write_text(
                source_doc.read_text(encoding="utf-8") + "\nMARKER AKTUALIZACJI Z GITHUBA\n",
                encoding="utf-8",
            )
            dry = self.run_installer(
                "--root", str(root), "--source-dir", str(source), "--dry-run"
            )
            self.assertEqual(dry.returncode, 0, dry.stderr)
            self.assertIn("WOULD_UPDATE docs/operations.md", dry.stdout)
            self.assertIn("DRY-RUN", dry.stdout)
            self.assertEqual(installed_doc.read_bytes(), (ROOT / "docs" / "operations.md").read_bytes())

            final = self.run_installer("--root", str(root), "--source-dir", str(source))
            self.assertEqual(final.returncode, 0, final.stderr)
            self.assertIn("UPDATE docs/operations.md", final.stdout)
            self.assertIn("MARKER AKTUALIZACJI Z GITHUBA", installed_doc.read_text(encoding="utf-8"))
            for rel, content in protected.items():
                self.assertEqual((root / rel).read_text(encoding="utf-8"), content)

    def test_installer_rejects_secret_like_or_forbidden_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            source = self.make_source(base)
            root = base / "workspace"
            root.mkdir()
            workspace = source / "braggly-protocol" / "workspace"
            (workspace / ".env").write_text("SECRET_SHOULD_NOT_BE_PUBLISHED=1\n", encoding="utf-8")
            result = self.run_installer("--root", str(root), "--source-dir", str(source))
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("sekretów", result.stderr)
            self.assertFalse((root / "AGENTS.md").exists())

            (workspace / ".env").unlink()
            (workspace / "frontend").mkdir()
            (workspace / "frontend" / "next.config.mjs").write_text("// x\n", encoding="utf-8")
            result = self.run_installer("--root", str(root), "--source-dir", str(source))
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse((root / "AGENTS.md").exists())

    def test_installer_requires_all_required_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            source = self.make_source(base)
            root = base / "workspace"
            root.mkdir()
            (source / "braggly-protocol" / "workspace" / "docs" / "INSTALL-FROM-GITHUB.md").unlink()
            result = self.run_installer("--root", str(root), "--source-dir", str(source))
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("Brak wymaganych plików", result.stderr)
            self.assertFalse((root / "AGENTS.md").exists())

    def test_github_fetch_uses_tree_endpoint_and_resolved_commit_sha(self) -> None:
        commit_sha = "a" * 40
        entries = [
            {
                "path": f"braggly-protocol/workspace/{rel}",
                "type": "blob",
                "sha": f"{i + 1:040x}",
            }
            for i, rel in enumerate(sorted(protocol_installer.REQUIRED_FILES))
        ]
        entries.extend(
            [
                {"path": "braggly-protocol/install.py", "type": "blob", "sha": "b" * 40},
                {"path": "braggly-protocol/workspace", "type": "tree", "sha": "c" * 40},
                {"path": "backend/src/Main.java", "type": "blob", "sha": "d" * 40},
                {"path": ".github/ISSUE_TEMPLATE/braggly-dispatch-bra.md", "type": "blob", "sha": "e" * 40},
            ]
        )
        calls: list[str] = []

        def fake_github_json(url: str) -> dict:
            calls.append(url)
            if url == "https://api.github.com/repos/kielak1/braggly/commits/lai-control":
                return {"sha": commit_sha}
            if url == (
                f"https://api.github.com/repos/kielak1/braggly/git/trees/{commit_sha}?recursive=1"
            ):
                return {"sha": "f" * 40, "truncated": False, "tree": entries}
            raise AssertionError(f"Nieoczekiwany URL API: {url}")

        def fake_http_get(url: str, *, accept: str | None = None) -> bytes:
            calls.append(url)
            prefix = (
                f"https://raw.githubusercontent.com/kielak1/braggly/{commit_sha}/"
            )
            if url == prefix + "braggly-protocol/install.py":
                return b"#!/usr/bin/env python3\n"
            if url.startswith(prefix + "braggly-protocol/workspace/"):
                rel = url[len(prefix + "braggly-protocol/workspace/") :]
                return (ROOT / rel).read_bytes()
            raise AssertionError(f"Nieoczekiwany URL pliku: {url}")

        with mock.patch.object(protocol_installer, "_github_json", side_effect=fake_github_json), mock.patch.object(
            protocol_installer, "_http_get", side_effect=fake_http_get
        ):
            files, installer_bytes, resolved_sha = protocol_installer._fetch_from_github(
                "kielak1/braggly", "lai-control"
            )

        self.assertEqual(resolved_sha, commit_sha)
        self.assertEqual(installer_bytes, b"#!/usr/bin/env python3\n")
        self.assertEqual(set(files), set(protocol_installer.REQUIRED_FILES))
        self.assertTrue(protocol_installer.default_root("darwin").endswith("/projekty/braggly"))
        self.assertTrue(
            protocol_installer.default_root("linux").endswith("/projekty-opencode/braggly")
        )
        self.assertEqual(
            calls[0], "https://api.github.com/repos/kielak1/braggly/commits/lai-control"
        )
        self.assertEqual(
            calls[1],
            f"https://api.github.com/repos/kielak1/braggly/git/trees/{commit_sha}?recursive=1",
        )
        self.assertTrue(
            all(
                url.startswith(
                    f"https://raw.githubusercontent.com/kielak1/braggly/{commit_sha}/braggly-protocol/"
                )
                for url in calls[2:]
            )
        )


if __name__ == "__main__":
    unittest.main()
