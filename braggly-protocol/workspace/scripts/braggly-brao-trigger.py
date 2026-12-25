#!/usr/bin/env python3
"""Trigger promptu ``brao`` dla OpenCode (Braggly BRA-001).

Wywoływany wyłącznie przez lokalny plugin ``braggly-dispatch`` po wpisaniu w
OpenCode dokładnego promptu ``brao``. Skrypt pobiera jedyną aktywną dyspozycję
wykonawcy ``brao`` z GitHub Issues, przejmuje ją (lub wznawia własny claim) i
zwraca gotowy prompt z handoffem. Nie wykonuje żadnej pracy przy starcie TUI.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
DISPATCH_CLI = ROOT / "scripts" / "braggly-dispatch.py"
EXECUTOR = "brao"
ALIAS = "brao"


class TriggerError(Exception):
    """Błąd pobrania/walidacji dyspozycji dla promptu ``brao``."""


def _load_dispatch_module():
    spec = importlib.util.spec_from_file_location("braggly_dispatch_trigger", DISPATCH_CLI)
    if spec is None or spec.loader is None:
        raise TriggerError(f"Nie można załadować CLI protokołu: {DISPATCH_CLI}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _is_dispatch_exception(exc: BaseException, name: str) -> bool:
    return any(cls.__name__ == name for cls in type(exc).__mro__)


def _protocol_for(root: Path):
    module = _load_dispatch_module()
    config_path = root / "config" / "braggly-protocol.json"
    config = module.load_config(config_path if config_path.is_file() else module.DEFAULT_CONFIG)
    return module, module.BragglyProtocol(root=root, config=config)


def prepare_handoff(root: Path, message: str, protocol: Any | None = None) -> dict[str, Any]:
    """Pobierz i przejmij dyspozycję dla dokładnego promptu ``brao``."""
    root = Path(root).resolve()
    if message != ALIAS:
        return {"matched": False}
    if protocol is None:
        _module, protocol = _protocol_for(root)
    try:
        handoff = protocol.pull(executor=EXECUTOR)
    except Exception as exc:  # noqa: BLE001 - mapujemy tylko błędy protokołu
        if _is_dispatch_exception(exc, "NoActiveDispatchError"):
            raise TriggerError(
                "Brak aktywnej dyspozycji (status:approved lub status:in-progress) "
                "dla wykonawcy brao; prompt zatrzymany."
            ) from exc
        if _is_dispatch_exception(exc, "ConflictError") or _is_dispatch_exception(exc, "ProtocolError"):
            raise TriggerError(str(exc)) from exc
        raise

    prompt = handoff.get("prompt")
    if (
        not isinstance(prompt, str)
        or not prompt
        or handoff.get("executor") != EXECUTOR
        or handoff.get("state") != "in-progress"
        or not isinstance(handoff.get("dispatch_id"), str)
        or not isinstance(handoff.get("claim_id"), str)
        or handoff.get("host") != getattr(protocol, "hostname", handoff.get("host"))
    ):
        raise TriggerError("CLI nie potwierdziło spójnego handoffu dla brao.")
    return {
        "matched": True,
        "dispatch_id": handoff["dispatch_id"],
        "claim_id": handoff["claim_id"],
        "issue": handoff.get("issue"),
        "issue_url": handoff.get("issue_url"),
        "resumed": bool((handoff.get("claim") or {}).get("resumed", handoff.get("resumed"))),
        "prompt": prompt,
    }


def handle_message(
    message: str,
    root: Path,
    *,
    protocol: Any | None = None,
) -> dict[str, Any]:
    """Obsłuż prompt: tylko dokładne ``brao`` jest triggerem, resztę ignoruj."""
    if not isinstance(message, str) or message != ALIAS:
        return {"matched": False}
    return prepare_handoff(Path(root), message, protocol=protocol)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Pobiera i przejmuje dyspozycję Braggly przed promptem brao."
    )
    parser.add_argument("--root", required=True)
    parser.add_argument("--message", required=True)
    parser.add_argument("--session-id", default=None, help="identyfikator sesji OpenCode (diagnostyka)")
    args = parser.parse_args(argv)
    try:
        result = handle_message(args.message, Path(args.root))
    except TriggerError as exc:
        print(f"BRAO BLOCKED: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
