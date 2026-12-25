#!/usr/bin/env python3
"""Start aliasu wykonawcy Braggly BRA-001 dla ``brao`` (OpenCode, VM).

Używany wyłącznie przez alias powłoki ``brao`` (OpenCode). Wykonawca ``bra``
(Codex / codex-ds na Macu) nie jest uruchamiany przez ten wrapper: użytkownik
sam otwiera sesję tmux ``bra``, ręcznie uruchamia ``codex`` albo ``codex-ds``
i wpisuje w agencie ``bra``; wtedy AGENTS.md wskazuje wyzwalacz
``scripts/braggly-bra-trigger.py``, który pobiera dyspozycję i zwraca handoff.

Dla ``brao`` skrypt sprawdza środowisko i instrukcje, pobiera jedyną aktywną
dyspozycję z GitHub Issues (przejmuje lub wznawia własny claim), a następnie
uruchamia OpenCode z gotowym promptem. Gdy aktywnej dyspozycji nie ma, uruchamia
OpenCode bez zadania. Błąd protokołu zatrzymuje uruchomienie zadania
(fail closed). Nie modyfikuje kodu, nie pushuje i nie zamyka Issue.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
from pathlib import Path
from typing import Any, TextIO

ROOT = Path(__file__).resolve().parent.parent
DISPATCH_CLI = ROOT / "scripts" / "braggly-dispatch.py"


def _load_dispatch_module():
    spec = importlib.util.spec_from_file_location("braggly_dispatch_start", DISPATCH_CLI)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Nie można załadować CLI protokołu: {DISPATCH_CLI}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def build_agent_command(executor: str, root: Path, prompt: str | None) -> list[str]:
    """Zbuduj polecenie agenta dla wrappera startowego (tylko ``brao``).

    Wykonawca ``bra`` (Codex / codex-ds) nie jest uruchamiany przez wrapper:
    użytkownik samodzielnie wybiera i uruchamia agenta, a dyspozycję pobiera
    wyzwalacz ``scripts/braggly-bra-trigger.py`` po wpisaniu ``bra``.
    """
    del root  # wrapper brao nie wymaga ścieżki w poleceniu agenta
    if executor == "brao":
        command = [os.environ.get("BRAGGLY_OPENCODE_BIN", "opencode"), "--standalone"]
        if prompt:
            command += ["--prompt", prompt]
        return command
    if executor == "bra":
        raise ValueError(
            "Wykonawca bra nie jest uruchamiany przez wrapper startowy; "
            "użyj scripts/braggly-bra-trigger.py w uruchomionym agencie."
        )
    raise ValueError(f"Nieznany wykonawca: {executor!r}")


def run_startup(
    executor: str | None = None,
    *,
    root: Path | str | None = None,
    protocol: Any | None = None,
    dry_run: bool = True,
    execute: bool = False,
    out: TextIO | None = None,
    err: TextIO | None = None,
) -> dict[str, Any]:
    """Wykonaj preflight i pobranie dyspozycji; opcjonalnie uruchom agenta."""
    out = out or sys.stdout
    err = err or sys.stderr
    root_path = Path(root).resolve() if root is not None else ROOT
    module = None
    if protocol is None:
        module = _load_dispatch_module()
        config_path = root_path / "config" / "braggly-protocol.json"
        config = module.load_config(config_path if config_path.is_file() else module.DEFAULT_CONFIG)
        protocol = module.BragglyProtocol(root=root_path, config=config)

    try:
        executor_id = protocol._resolve_executor(executor)  # noqa: SLF001
    except Exception as exc:  # noqa: BLE001
        message = f"Nie można ustalić wykonawcy: {exc}"
        print(f"BRAGGLY BLOCKED: {message}", file=err)
        return {"ok": False, "mode": "blocked", "exit_code": 1, "message": message}

    if executor_id == "bra":
        message = (
            "Wykonawca bra nie używa wrappera startowego. Otwórz sesję tmux bra, "
            "uruchom samodzielnie codex albo codex-ds i wpisz w agencie bra "
            "(wyzwalacz scripts/braggly-bra-trigger.py)."
        )
        print(f"Braggly: {message}", file=out)
        return {
            "ok": False,
            "mode": "manual",
            "exit_code": 1,
            "executor": executor_id,
            "message": message,
            "preflight": None,
        }

    try:
        preflight = protocol.preflight(executor_id)
    except Exception as exc:  # noqa: BLE001
        message = str(exc)
        print(f"BRAGGLY BLOCKED: {message}", file=err)
        return {
            "ok": False,
            "mode": "blocked",
            "exit_code": 1,
            "executor": executor_id,
            "message": message,
        }

    no_active = lambda exc: _is_dispatch_exception(exc, "NoActiveDispatchError")  # noqa: E731
    conflict = lambda exc: _is_dispatch_exception(exc, "ConflictError")  # noqa: E731

    try:
        handoff = protocol.pull(executor=executor_id)
    except Exception as exc:  # noqa: BLE001 - mapujemy tylko błędy protokołu
        if no_active(exc):
            message = str(exc)
            command = build_agent_command(executor_id, root_path, None)
            result = {
                "ok": True,
                "mode": "idle",
                "executor": executor_id,
                "host": protocol.hostname,
                "message": message,
                "prompt": None,
                "command": command,
                "preflight": preflight,
            }
            print(f"Braggly: {message} Otwieram agenta bez dyspozycji.", file=out)
            if execute and not dry_run:
                return _exec_agent(command, root_path, executor_id, out, err, result)
            return result
        exit_code = 2 if conflict(exc) else 1
        message = str(exc)
        print(f"BRAGGLY BLOCKED: {message}", file=err)
        return {
            "ok": False,
            "mode": "blocked",
            "exit_code": exit_code,
            "executor": executor_id,
            "host": protocol.hostname,
            "message": message,
            "preflight": preflight,
        }

    prompt = handoff.get("prompt")
    if not isinstance(prompt, str) or not prompt.strip():
        message = "Handoff nie zawiera promptu dyspozycji."
        print(f"BRAGGLY BLOCKED: {message}", file=err)
        return {
            "ok": False,
            "mode": "blocked",
            "exit_code": 1,
            "executor": executor_id,
            "message": message,
            "preflight": preflight,
        }
    command = build_agent_command(executor_id, root_path, prompt)
    result = {
        "ok": True,
        "mode": "dispatch",
        "executor": executor_id,
        "host": handoff.get("host", protocol.hostname),
        "dispatch_id": handoff.get("dispatch_id"),
        "claim_id": handoff.get("claim_id"),
        "issue": handoff.get("issue"),
        "issue_url": handoff.get("issue_url"),
        "resumed": bool((handoff.get("claim") or {}).get("resumed", handoff.get("resumed"))),
        "prompt": prompt,
        "command": command,
        "preflight": preflight,
    }
    print(
        f"Braggly: pobrano dyspozycję {result['dispatch_id']} (Issue #{result['issue']}, "
        f"{'wznowiony claim' if result['resumed'] else 'nowy claim'}). Uruchamiam {executor_id}.",
        file=out,
    )
    if execute and not dry_run:
        return _exec_agent(command, root_path, executor_id, out, err, result)
    return result


def _is_dispatch_exception(exc: BaseException, name: str) -> bool:
    return any(cls.__name__ == name for cls in type(exc).__mro__)


def _exec_agent(
    command: list[str],
    root: Path,
    executor: str,
    out: TextIO,
    err: TextIO,
    result: dict[str, Any],
) -> dict[str, Any]:
    try:
        os.chdir(root)
        env = os.environ.copy()
        env["BRAGGLY_EXECUTOR"] = executor
        sys.stdout.flush()
        sys.stderr.flush()
        os.execvpe(command[0], command, env)
    except OSError as exc:
        message = f"Nie można uruchomić agenta {command[0]!r}: {exc}"
        print(f"BRAGGLY BLOCKED: {message}", file=err)
        blocked = dict(result)
        blocked.update({"ok": False, "mode": "blocked", "exit_code": 1, "message": message})
        return blocked
    return result  # pragma: no cover - exec nie wraca


def _hold_shell(message: str, err: TextIO) -> None:
    print(f"BRAGGLY BLOCKED: {message}", file=err)
    print("Sesja pozostaje otwarta w powłoce; usuń przyczynę i uruchom alias ponownie.", file=err)
    shell = os.environ.get("SHELL", "/bin/bash")
    try:
        sys.stdout.flush()
        sys.stderr.flush()
        os.execvp(shell, [shell, "-i"])
    except OSError:
        return


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Start aliasu Braggly brao (OpenCode): preflight, pull dyspozycji i "
            "uruchomienie OpenCode. Dla bra (Codex/codex-ds) użyj wyzwalacza "
            "scripts/braggly-bra-trigger.py w uruchomionym agencie."
        )
    )
    parser.add_argument("--executor", choices=["bra", "brao"], default=None)
    parser.add_argument("--root", default=None)
    parser.add_argument("--dry-run", action="store_true", help="nie uruchamiaj agenta")
    parser.add_argument(
        "--hold-on-error",
        action="store_true",
        help="przy błędzie pozostaw interaktywną powłokę (dla aliasu w tmux)",
    )
    args = parser.parse_args(argv)
    result = run_startup(
        args.executor,
        root=args.root,
        dry_run=args.dry_run,
        execute=not args.dry_run,
    )
    if args.dry_run:
        printable = dict(result)
        print(json.dumps(printable, ensure_ascii=False, indent=2))
    if not result.get("ok", False):
        if args.hold_on_error and not args.dry_run:
            _hold_shell(str(result.get("message", "błąd protokołu")), sys.stderr)
        return int(result.get("exit_code", 1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
