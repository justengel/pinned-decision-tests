"""Confirmations: who accepted which version of a decision.

Each confirmation stores a meaning fingerprint (normalized rule, why, rejected)
plus a content hash (covers, patches, depends) for cover/dep staleness.

If meaning changes later, the decision reverts to guessed with
"confirmation reset since last edit." Cover-only changes stay STALE.

Legacy entries without ``fp: true`` are treated as confirmed against the
*current* meaning the first time they are read (lazy rehash): the ledger
file is rewritten once with fingerprints so later edits still detect drift.
"""

from __future__ import annotations

import datetime as _dt
import json
from dataclasses import dataclass

from .graph import LEDGER, PENDING, Graph


@dataclass
class Confirmation:
    id: str
    hash: str               # meaning fingerprint
    by: str
    at: str
    note: str = ""
    via: str = ""           # optional agent that relayed the person's yes
    content: str = ""       # full content_hash at confirm time (covers/deps)
    fp: bool = True         # True when hash is a meaning fingerprint


@dataclass
class PendingFlip:
    """Person rejected an agent proposal; flip later — no immediate code change."""
    id: str
    by: str
    at: str
    note: str = ""
    status: str = "pending"  # pending | done | canceled


def _now() -> str:
    return _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def read(g: Graph, *, rewrite: bool = True) -> dict[str, Confirmation]:
    """Latest confirmation per decision. Lazy-rehashes legacy rows once.

    ``rewrite=False`` is for read-only commands (``pdt brief``): never write
    the ledger, even when a legacy row would otherwise be rebound.
    """
    out: dict[str, Confirmation] = {}
    p = g.dir / LEDGER
    if not p.exists():
        return out
    raw_lines = p.read_text(encoding="utf-8").splitlines()
    entries: list[dict] = []
    changed = False
    for line in raw_lines:
        if not line.strip():
            continue
        d = json.loads(line)
        nid = d["id"]
        if rewrite and not d.get("fp") and nid in g.nodes and g.nodes[nid].kind in ("decision", "constraint"):
            # Legacy: bind to current meaning + content so old ledgers keep working.
            d = {
                "id": nid,
                "hash": g.meaning_fingerprint(nid),
                "content": g.content_hash(nid),
                "by": d.get("by", ""),
                "at": d.get("at", _now()),
                "note": d.get("note", ""),
                "via": d.get("via", ""),
                "fp": True,
            }
            changed = True
        elif rewrite and d.get("fp") and not d.get("content") and nid in g.nodes:
            d = {**d, "content": g.content_hash(nid)}
            changed = True
        elif not d.get("fp") and nid in g.nodes and g.nodes[nid].kind in ("decision", "constraint"):
            # Read-only: still present the rebound meaning without writing.
            d = {
                **d,
                "hash": g.meaning_fingerprint(nid),
                "content": d.get("content") or g.content_hash(nid),
                "fp": True,
            }
        entries.append(d)
        out[nid] = Confirmation(
            nid, d["hash"], d.get("by", ""), d.get("at", ""),
            d.get("note", ""), d.get("via", ""), d.get("content", ""),
            fp=bool(d.get("fp", True)),
        )
    if rewrite and changed:
        with p.open("w", encoding="utf-8") as f:
            for d in entries:
                f.write(json.dumps({
                    "id": d["id"], "hash": d["hash"], "content": d.get("content", ""),
                    "by": d.get("by", ""), "at": d.get("at", ""),
                    "note": d.get("note", ""), "via": d.get("via", ""), "fp": True,
                }) + "\n")
    return out


def _write_line(g: Graph, c: Confirmation) -> None:
    payload = {
        "id": c.id, "hash": c.hash, "content": c.content,
        "by": c.by, "at": c.at, "note": c.note, "via": c.via, "fp": True,
    }
    with (g.dir / LEDGER).open("a", encoding="utf-8") as f:
        f.write(json.dumps(payload) + "\n")


def append(g: Graph, node_id: str, by: str, note: str = "", via: str = "") -> Confirmation:
    c = Confirmation(
        node_id, g.meaning_fingerprint(node_id), by, _now(), note, via,
        content=g.content_hash(node_id), fp=True,
    )
    _write_line(g, c)
    return c


def read_pending(g: Graph) -> dict[str, PendingFlip]:
    """Latest pending-flip row per decision id (status pending wins over done)."""
    out: dict[str, PendingFlip] = {}
    p = g.dir / PENDING
    if not p.exists():
        return out
    for line in p.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        d = json.loads(line)
        out[d["id"]] = PendingFlip(
            d["id"], d.get("by", ""), d.get("at", ""),
            d.get("note", ""), d.get("status", "pending"),
        )
    return out


def append_pending(g: Graph, node_id: str, by: str, note: str = "") -> PendingFlip:
    pf = PendingFlip(node_id, by, _now(), note, status="pending")
    payload = {
        "id": pf.id, "by": pf.by, "at": pf.at,
        "note": pf.note, "status": pf.status,
    }
    with (g.dir / PENDING).open("a", encoding="utf-8") as f:
        f.write(json.dumps(payload) + "\n")
    return pf
