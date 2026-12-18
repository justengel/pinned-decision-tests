"""Capture brainstorm bullets as status=proposal records.

Never invents a person as decided_by. Dedupes existing ids. Flags
contradictions with active decisions (same id different rule, or a
proposal that restates a rejected option as the chosen rule).
"""

from __future__ import annotations

import datetime as _dt
import re
from pathlib import Path

from .graph import DIR, Graph, Node, Rejected
from . import records

_BULLET = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+(.*\S)\s*$")
_ID_RULE = re.compile(
    r"^(?:\[(?P<bid>[A-Za-z0-9._-]+)\]|(?P<id>[A-Za-z0-9._-]+))\s*[:—-]\s*(?P<rule>.+)$"
)
_DECIDED = re.compile(r"(?i)\bdecided_by\s*[:=]\s*(\S+)")
_REJECTED = re.compile(r"(?i)\brejected\s*[:=]\s*(.+)$")


def _today() -> str:
    return _dt.date.today().isoformat()


def _slug(text: str) -> str:
    s = re.sub(r"[^A-Za-z0-9]+", "-", text.strip().lower()).strip("-")
    return (s[:48] or "proposal").strip("-")


def parse_notes(text: str) -> list[dict]:
    """Parse bullets into {id, rule, decided_by, rejected, raw}."""
    items = []
    for line in text.splitlines():
        m = _BULLET.match(line)
        if not m:
            continue
        raw = m.group(1).strip()
        decided_by = ""
        dm = _DECIDED.search(raw)
        if dm:
            decided_by = dm.group(1).strip().rstrip(".,;")
            raw = (raw[:dm.start()] + raw[dm.end():]).strip(" ;,")
        rejected = ""
        rm = _REJECTED.search(raw)
        if rm:
            rejected = rm.group(1).strip()
            raw = raw[:rm.start()].strip(" ;,")
        nid, rule = "", raw
        im = _ID_RULE.match(raw)
        if im:
            nid = (im.group("bid") or im.group("id") or "").strip()
            rule = im.group("rule").strip()
        if not nid:
            nid = _slug(rule)
        items.append({
            "id": nid, "rule": rule, "decided_by": decided_by,
            "rejected": rejected, "raw": m.group(1).strip(),
        })
    return items


def _contradictions(g: Graph, item: dict) -> list[str]:
    notes = []
    nid, rule = item["id"], item["rule"]
    existing = g.nodes.get(nid)
    if existing and existing.kind in ("decision", "constraint"):
        if " ".join(existing.rule.split()) != " ".join(rule.split()) and not existing.retired:
            notes.append(
                f"{nid}: captured rule differs from the existing record "
                f"({existing.rule!r} vs {rule!r})"
            )
    needle = " ".join(rule.split()).lower()
    for n in g.nodes.values():
        if n.kind != "decision" or n.retired or n.id == nid:
            continue
        if " ".join(n.rule.split()).lower() == needle:
            notes.append(f"{nid}: same rule already recorded as {n.id}")
        for rej in n.rejected:
            val = rej.value.strip().lower()
            if val and (val == needle or val in needle.split()):
                notes.append(
                    f"{nid}: captured text matches rejected option {rej.value!r} of {n.id}"
                )
    return notes


def capture(
    g: Graph,
    notes_path: Path,
    *,
    feature: str = "decisions",
    source: str = "",
    decided_by: str = "",
) -> tuple[list[str], list[str]]:
    """Append proposal records. Returns (written ids, contradiction notes).

    ``decided_by`` is used only when the caller passed it or the bullet
    named it. A person is never inferred as the decider.
    """
    text = notes_path.read_text(encoding="utf-8")
    items = parse_notes(text)
    written: list[str] = []
    flags: list[str] = []
    dest = g.dir / f"{feature}.toml"
    g.dir.mkdir(parents=True, exist_ok=True)
    existing_text = dest.read_text(encoding="utf-8") if dest.exists() else ""
    chunks = [existing_text.rstrip()] if existing_text.strip() else [
        "# Captured proposals. status = proposal until a person decides.\n"
    ]
    src = source or notes_path.name
    date = _today()
    for item in items:
        flags += _contradictions(g, item)
        if item["id"] in g.nodes:
            flags.append(f"{item['id']}: already recorded; skipped")
            continue
        who = item["decided_by"] or decided_by
        # Never auto-mark a person: only keep decided_by when it was given.
        node = Node(
            id=item["id"], kind="decision", path=dest,
            rule=item["rule"],
            why=f"Captured from {src} on {date}.",
            status="proposal",
            decided_by=who,
            rejected=[Rejected(item["rejected"], why="noted at capture")] if item["rejected"] else [],
        )
        # Decisions normally need a rejected row; proposals may omit it.
        if not node.rejected:
            node.kind = "decision"
        chunks.append(records.dump_node(node).rstrip())
        g.nodes[node.id] = node
        g.file_order.setdefault(dest, []).append(node.id)
        written.append(node.id)
    dest.write_text("\n\n".join(c for c in chunks if c) + "\n", encoding="utf-8", newline="\n")
    return written, flags
