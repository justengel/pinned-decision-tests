#!/usr/bin/env python
"""On agent stop, send the agent back if a recorded decision's check fails.

Cursor cannot cancel a finished turn. A follow-up message is how this hook
keeps the agent from stopping while pdt check is red. Guessed decisions are
allowed: confirming them is a person's action (agents may only relay with --via).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

SKIP = {".git", "target", "__pycache__", "node_modules", ".venv"}
PDT_ROOT = Path(__file__).resolve().parents[2]


def emit(obj: dict) -> None:
    sys.stdout.write(json.dumps(obj) + "\n")


def decision_roots(start: Path) -> list[Path]:
    roots = []
    for dirpath, dirnames, _names in os.walk(start):
        dirnames[:] = [d for d in dirnames if d not in SKIP and not d.startswith(".")]
        if "decisions" not in dirnames:
            continue
        decisions = Path(dirpath) / "decisions"
        if any(decisions.glob("*.toml")):
            roots.append(Path(dirpath))
        dirnames.remove("decisions")
    return roots


def check(project: Path) -> tuple[int, str]:
    env = os.environ.copy()
    env["PYTHONPATH"] = os.pathsep.join(
        p for p in (str(PDT_ROOT), env.get("PYTHONPATH", "")) if p
    )
    try:
        p = subprocess.run(
            [sys.executable, "-m", "pdt", "--root", str(project), "check"],
            cwd=str(PDT_ROOT),
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=150,
        )
    except subprocess.TimeoutExpired:
        return 1, "pdt check timed out after 150s"
    out = ((p.stdout or "") + (p.stderr or "")).strip()
    return p.returncode, out[-4000:]


def main() -> None:
    raw = sys.stdin.read()
    try:
        payload = json.loads(raw) if raw.strip() else {}
    except json.JSONDecodeError:
        payload = {}
    if payload.get("status") in ("aborted", "error"):
        emit({})
        return
    failures = []
    start = Path.cwd()
    for project in decision_roots(start):
        code, out = check(project)
        if code != 0:
            try:
                label = str(project.relative_to(start)) or "."
            except ValueError:
                label = str(project)
            failures.append(f"{label}\n{out}")
    if not failures:
        emit({})
        return
    emit({
        "followup_message": (
            "pdt check failed. Do not finish yet.\n\n"
            + "\n\n".join(failures)
            + "\n\nIf a decision is unpinned, the check still passes with the rejected "
            "alternative. Fix the check so it tells the two forks apart. Record the "
            "alternative with `pdt alt`. Do not write a patch by hand. Do not run "
            "`pdt confirm` or `pdt flip`."
        )
    })


if __name__ == "__main__":
    main()
