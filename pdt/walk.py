"""Agent walkthrough queue: one unconfirmed decision at a time, high impact first."""

from __future__ import annotations

import json
from typing import Any

from . import impact as impactmod
from .graph import IMPACT_RANK, Graph, Node, Sample, normalize_impact
from .runner import Report
from . import review as reviewmod


def _sample_dict(s: Sample) -> dict[str, str]:
    out: dict[str, str] = {}
    if s.text:
        out["text"] = s.text
    if s.before:
        out["before"] = s.before
    if s.after:
        out["after"] = s.after
    if s.chosen:
        out["chosen"] = s.chosen
    if s.alt:
        out["alt"] = s.alt
    if s.lang:
        out["lang"] = s.lang
    return out


def question_for(n: Node) -> str:
    """Plain question an agent can ask a person about this fork."""
    alts = ", ".join(a.value for a in n.rejected) or "the other option"
    return f"Keep this choice — {n.rule} — or switch to {alts}?"


def sort_walk_ids(g: Graph, ids: list[str]) -> list[str]:
    """High impact first, then medium, low, unset; stable by id."""
    def key(nid: str) -> tuple[int, str]:
        n = g.nodes[nid]
        return (IMPACT_RANK.get(n.impact, 3), nid)
    return sorted(ids, key=key)


def filter_impact(
    g: Graph,
    ids: list[str],
    *,
    impact: str = "",
    min_impact: str = "",
    skip_low: bool = False,
) -> list[str]:
    """Keep ids by exact impact and/or minimum impact floor."""
    floor = normalize_impact(min_impact)
    if skip_low and not floor:
        floor = "medium"
    exact = normalize_impact(impact)
    out = []
    for nid in ids:
        n = g.nodes[nid]
        level = n.impact or ""
        if exact and level != exact:
            continue
        if floor:
            # high < medium < low in IMPACT_RANK; lower rank number = higher priority
            if IMPACT_RANK.get(level, 3) > IMPACT_RANK.get(floor, 3):
                continue
        out.append(nid)
    return out


def walk_queue(
    g: Graph,
    rep: Report,
    *,
    unconfirmed: bool = True,
    by: str = "",
    agent_only: bool = False,
    impact: str = "",
    min_impact: str = "",
    skip_low: bool = False,
    skip: list[str] | None = None,
) -> list[str]:
    """Ordered ids for walkthrough (default: open / unconfirmed)."""
    if unconfirmed:
        ids = reviewmod.open_decision_ids(g, rep)
        # Include stale (open_decision_ids is guessed/agent-proposed only).
        for n in g.of_kind("decision"):
            if n.flexible or n.retired:
                continue
            st = reviewmod.review_status(rep, n.id)
            if st == "stale" and n.id not in ids:
                ids.append(n.id)
    else:
        ids = [n.id for n in g.of_kind("decision") if not n.flexible and not n.retired]
    ids = reviewmod.filter_decision_ids(
        g, rep, ids,
        unconfirmed=unconfirmed,
        by=by,
        agent_only=agent_only,
    )
    skip_set = {s.strip() for s in (skip or []) if s and s.strip()}
    if skip_set:
        ids = [i for i in ids if i not in skip_set]
    ids = filter_impact(
        g, ids, impact=impact, min_impact=min_impact, skip_low=skip_low,
    )
    return sort_walk_ids(g, ids)


def decision_payload(
    g: Graph,
    rep: Report,
    nid: str,
    *,
    index: int = 1,
    remaining: int = 1,
    total: int = 1,
) -> dict[str, Any]:
    """Machine-readable card for one walkthrough step."""
    n = g.nodes[nid]
    r = rep.decisions[nid]
    refs = impactmod.find_references(g, nid)
    samples = [_sample_dict(s) for s in n.samples if s.nonempty()]
    exec_ex = []
    for ex in n.examples:
        row: dict[str, Any] = {}
        if ex.given:
            row["given"] = ex.given
        if ex.expect:
            row["expect"] = ex.expect
        if ex.error:
            row["error"] = ex.error
        if row:
            exec_ex.append(row)
    return {
        "id": nid,
        "status": r.review,
        "impact": n.impact or "",
        "question": question_for(n),
        "choice": n.rule,
        "rule": n.rule,
        "why": n.why,
        "explain": n.explain,
        "decided_by": n.decided_by,
        "alternatives": [
            {"value": a.value, "why": a.why, "decided_by": a.decided_by}
            for a in n.rejected
        ],
        "examples": samples,
        "executable_examples": exec_ex,
        "references": refs,
        "covers": list(n.covers),
        "actions": {
            "confirm": f"pdt confirm {nid} --by <person> [--via <agent>]",
            "reject": f"pdt reject {nid} --by <person> --note \"…\"",
            "defer": f"pdt next --skip {nid} …",
            "batch_low": "pdt walk --impact low --json  # then confirm ids the person batches",
        },
        "index": index,
        "remaining": remaining,
        "total": total,
    }


def queue_payload(
    g: Graph,
    rep: Report,
    ids: list[str],
    *,
    one: bool = False,
) -> dict[str, Any]:
    """Full queue, or first item only when ``one`` (for ``pdt next``)."""
    total = len(ids)
    if one:
        if not ids:
            return {"done": True, "remaining": 0, "total": 0, "decision": None}
        nid = ids[0]
        return {
            "done": False,
            "remaining": total,
            "total": total,
            "decision": decision_payload(
                g, rep, nid, index=1, remaining=total, total=total,
            ),
        }
    items = [
        decision_payload(g, rep, nid, index=i, remaining=total - i + 1, total=total)
        for i, nid in enumerate(ids, start=1)
    ]
    return {
        "done": total == 0,
        "remaining": total,
        "total": total,
        "queue": items,
    }


def to_json(data: dict[str, Any]) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"


def render_text_card(payload: dict[str, Any]) -> list[str]:
    """Human-readable walk card (when not --json)."""
    if payload.get("done") and not payload.get("decision") and not payload.get("queue"):
        return ["Walk queue empty — nothing left to review."]
    d = payload.get("decision")
    if d is None and payload.get("queue"):
        lines = [f"Walk queue: {payload['total']} decision(s), high impact first.\n"]
        for item in payload["queue"]:
            lines.append(
                f"{item['index']}. [{item.get('impact') or 'unset'}] "
                f"{item['id']}  ({item['status']})"
            )
            if item.get("explain"):
                lines.append(f"   {item['explain']}")
        lines.append(
            "\nNext one: pdt next --json\n"
            "Confirm: pdt confirm <id> --by <person> [--via <agent>]\n"
            "Reject:  pdt reject <id> --by <person> --note \"…\""
        )
        return lines
    if not d:
        return ["Walk queue empty — nothing left to review."]
    lines = [
        f"=== {d['id']}  [{d['status']}]  impact={d.get('impact') or 'unset'} "
        f"({d['index']}/{d['total']}) ===",
        f"  question: {d['question']}",
        f"  choice:   {d['choice']}",
    ]
    if d.get("explain"):
        lines.append(f"  explain:  {d['explain']}")
    if d.get("why"):
        lines.append(f"  why:      {d['why']}")
    if d.get("decided_by"):
        lines.append(f"  decided_by: {d['decided_by']}")
    for a in d.get("alternatives") or []:
        why = f" ({a['why']})" if a.get("why") else ""
        lines.append(f"  alt:      {a['value']}{why}")
    for ex in d.get("examples") or []:
        if ex.get("text"):
            lines.append(f"  example:  {ex['text']}")
        else:
            bits = []
            if ex.get("chosen"):
                bits.append(f"chosen={ex['chosen']!r}")
            if ex.get("alt"):
                bits.append(f"alt={ex['alt']!r}")
            if ex.get("before"):
                bits.append(f"before={ex['before']!r}")
            if ex.get("after"):
                bits.append(f"after={ex['after']!r}")
            lang = f" [{ex['lang']}]" if ex.get("lang") else ""
            lines.append(f"  example:  {'; '.join(bits)}{lang}")
    refs = d.get("references") or []
    if refs:
        preview = ", ".join(refs[:5])
        more = f" (+{len(refs) - 5})" if len(refs) > 5 else ""
        lines.append(f"  impact refs: {preview}{more}")
    lines += [
        "",
        f"  confirm → {d['actions']['confirm']}",
        f"  reject  → {d['actions']['reject']}",
        f"  defer   → {d['actions']['defer']}",
    ]
    return lines
