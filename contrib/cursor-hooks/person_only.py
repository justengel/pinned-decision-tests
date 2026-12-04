#!/usr/bin/env python
"""Refuse person-owned actions the agent must not take alone.

- Never edit decisions/confirmed.jsonl by hand.
- Never run pdt flip.
- pdt confirm without --via is denied (person runs that themselves).
- pdt confirm with --via is allowed only as a relay of a person's explicit yes
  (person is --by; agent identity is --via).
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

WRITE_TOOLS = {"Write", "StrReplace", "Delete", "EditNotebook", "ApplyPatch", "Edit"}
DENY = {
    "permission": "deny",
    "user_message": "Confirming or flipping a decision belongs to you, not the agent alone.",
    "agent_message": (
        "Do not run pdt flip, and do not edit decisions/confirmed.jsonl by hand. "
        "pdt confirm is allowed only after the person said yes, with --by <person> "
        "and --via <agent>. Confirm without --via is for the person."
    ),
}


def emit(obj: dict) -> None:
    sys.stdout.write(json.dumps(obj) + "\n")


def tokens(command: str) -> set[str]:
    found = set()
    for raw in re.findall(r"[A-Za-z0-9_.\\/-]+", command):
        name = raw.replace("\\", "/").split("/")[-1]
        found.add(name)
        if name.lower().endswith(".exe"):
            found.add(name[:-4])
    return found


def _has_flag(command: str, flag: str) -> bool:
    # Match --via / --via=value / --via value (next non-flag token).
    return bool(re.search(rf"(?:^|\s){re.escape(flag)}(?:\s|=|$)", command))


def person_command(command: str) -> bool:
    """True when this Shell command is blocked for an agent."""
    words = tokens(command)
    if "pdt" not in words:
        return False
    if "flip" in words:
        return True
    if "confirm" in words:
        # Relay allowed only with --via (and typically --by).
        return not _has_flag(command, "--via")
    return False


def ledger_path(value: str) -> bool:
    path = Path(value.replace("\\", "/"))
    return path.name == "confirmed.jsonl" and "decisions" in path.parts


def strings(value) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [s for v in value.values() for s in strings(v)]
    if isinstance(value, list):
        return [s for item in value for s in strings(item)]
    return []


def decide(payload: dict) -> dict:
    command = payload.get("command")
    tool_input = payload.get("tool_input")
    if not isinstance(command, str) and isinstance(tool_input, dict):
        command = tool_input.get("command")
    if isinstance(command, str) and person_command(command):
        return DENY
    tool = payload.get("tool_name") or ""
    if tool not in WRITE_TOOLS:
        return {"permission": "allow"}
    blob = strings(tool_input) + strings(payload.get("file_path"))
    if any(ledger_path(s) for s in blob):
        return DENY
    return {"permission": "allow"}


def main() -> None:
    raw = sys.stdin.read()
    try:
        payload = json.loads(raw) if raw.strip() else {}
    except json.JSONDecodeError:
        payload = {}
    if not isinstance(payload, dict):
        payload = {}
    emit(decide(payload))


if __name__ == "__main__":
    main()
