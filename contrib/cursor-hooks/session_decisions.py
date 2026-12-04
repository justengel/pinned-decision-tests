#!/usr/bin/env python
"""At session start, put the decision records in the agent's context.

This does not run pin proofs. Confirmed versus guessed comes from the ledger.
pdt check is what says a pin still holds.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

SKIP = {".git", "target", "__pycache__", "node_modules", ".venv"}
PDT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PDT_ROOT))

from pdt.graph import load  # noqa: E402
from pdt.ledger import read as read_ledger  # noqa: E402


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


def review(g, nid: str, confirmed) -> str:
    c = confirmed.get(nid)
    if c is None:
        return "guessed"
    if c.hash != g.meaning_fingerprint(nid):
        return "guessed"  # confirmation reset since last edit
    if c.content and c.content != g.content_hash(nid):
        return "stale"
    return "confirmed"


def summary(start: Path) -> str:
    blocks = []
    for project in decision_roots(start):
        g = load(project)
        confirmed = read_ledger(g)
        lines = []
        for n in g.of_kind("decision"):
            rejected = ", ".join(a.value for a in n.rejected) or "nothing"
            why = f" {n.why}" if n.why else ""
            lines.append(
                f"- {n.id} [{review(g, n.id, confirmed)}] {n.rule} "
                f"Rejected {rejected}.{why}"
            )
        for n in g.of_kind("constraint"):
            why = f" {n.why}" if n.why else ""
            lines.append(f"- {n.id} [constraint] {n.rule}.{why}")
        if not lines:
            continue
        try:
            rel = project.relative_to(start)
            label = "." if rel == Path(".") else rel.as_posix()
        except ValueError:
            label = project.as_posix()
        if g.problems:
            lines.append(f"- {len(g.problems)} record error(s); read pdt check")
        blocks.append(label + "\n" + "\n".join(lines))
    if not blocks:
        return ""
    head = (
        "Pinned decisions in this workspace. A confirmed decision is how the product "
        "works. A guessed one has not been accepted. This list does not run the pin "
        "proofs; run pdt check before changing one."
    )
    return (head + "\n\n" + "\n\n".join(blocks))[:6000]


def main() -> None:
    raw = sys.stdin.read()
    try:
        json.loads(raw) if raw.strip() else {}
    except json.JSONDecodeError:
        pass
    text = summary(Path.cwd())
    emit({"additional_context": text} if text else {})


if __name__ == "__main__":
    main()
