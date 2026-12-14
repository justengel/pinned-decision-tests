"""Review helpers: filters, interactive prompts, HTML export, author migrate."""

from __future__ import annotations

import html
import sys
from pathlib import Path

from . import ledger, records
from .graph import Graph, Node, is_agent_author
from .runner import DecisionResult, Report

UNCONFIRMED = frozenset({"guessed", "agent-proposed", "stale"})


def review_status(rep: Report, nid: str) -> str:
    r = rep.decisions.get(nid)
    return r.review if r else "guessed"


def matches_filters(
    n: Node,
    status: str,
    *,
    unconfirmed: bool = False,
    by: str = "",
    agent_only: bool = False,
) -> bool:
    if unconfirmed and status not in UNCONFIRMED:
        return False
    if agent_only and not (status == "agent-proposed" or is_agent_author(n.decided_by)):
        return False
    if by:
        needle = by.strip().lower()
        hay = (n.decided_by or "").lower()
        if needle not in hay:
            return False
    return True


def filter_decision_ids(
    g: Graph,
    rep: Report,
    ids: list[str],
    *,
    unconfirmed: bool = False,
    by: str = "",
    agent_only: bool = False,
) -> list[str]:
    out = []
    for nid in ids:
        n = g.nodes.get(nid)
        if n is None or n.kind != "decision":
            continue
        if matches_filters(
            n, review_status(rep, nid),
            unconfirmed=unconfirmed, by=by, agent_only=agent_only,
        ):
            out.append(nid)
    return out


def open_decision_ids(g: Graph, rep: Report | None = None) -> list[str]:
    """Ids that still need a person (guessed / agent-proposed / meaning-reset)."""
    confirmed = ledger.read(g)
    out = []
    for n in g.of_kind("decision"):
        if rep is not None:
            st = review_status(rep, n.id)
            if st in ("guessed", "agent-proposed"):
                out.append(n.id)
            continue
        c = confirmed.get(n.id)
        if c is None or c.hash != g.meaning_fingerprint(n.id):
            out.append(n.id)
    return out


def migrate_authors(g: Graph, *, write: bool = True) -> list[str]:
    """Rewrite feature files that still carry 'Decided by:' in why.

    Load already lifts decided_by into memory; this persists cleaned why + decided_by.
    """
    touched: list[str] = []
    dirty_paths: set[Path] = set()
    for n in g.of_kind("decision"):
        if n.why_migrated:
            touched.append(n.id)
            dirty_paths.add(n.path)
    if write:
        for path in dirty_paths:
            ordered = [g.nodes[i] for i in g.file_order[path] if i in g.nodes]
            records.write_feature(path, ordered)
            for n in ordered:
                if n.kind == "decision":
                    n.why_migrated = False
    return touched


def _say(text: str = "") -> None:
    """Write interactive UI text safely on Windows cp1252 consoles."""
    sys.stdout.buffer.write((text + "\n").encode("utf-8", "replace"))
    sys.stdout.flush()


def _prompt(line: str) -> str:
    sys.stdout.buffer.write(line.encode("utf-8", "replace"))
    sys.stdout.flush()
    return sys.stdin.readline()


def interactive(
    g: Graph,
    rep: Report,
    ids: list[str],
    *,
    by: str,
) -> tuple[int, list[str]]:
    """Confirm / reject (pending flip) / defer each id. Returns (exit, log lines)."""
    lines: list[str] = []
    if not by:
        return 2, ["--interactive needs --by <person> (who is reviewing)."]
    if not ids:
        return 0, ["No decisions match the filters."]
    pending = ledger.read_pending(g)
    for nid in ids:
        n = g.nodes[nid]
        r = rep.decisions[nid]
        _out_block = [
            f"\n=== {nid}  [{r.review}] ===",
            f"  rule:     {n.rule}",
        ]
        if n.decided_by:
            _out_block.append(f"  decided_by: {n.decided_by}")
        if n.why:
            _out_block.append(f"  why:      {n.why}")
        rej = "; ".join(
            f"{a.value}" + (f" ({a.why})" if a.why else "") for a in n.rejected
        ) or "-"
        _out_block.append(f"  rejected: {rej}")
        if pending.get(nid) and pending[nid].status == "pending":
            _out_block.append(
                f"  pending flip: by {pending[nid].by}: {pending[nid].note or '(no note)'}"
            )
        for row in _out_block:
            _say(row)
        while True:
            ans = _prompt("[c]onfirm / [r]eject / [d]efer / [q]uit: ").strip().lower()
            if not ans:
                continue
            if ans in ("q", "quit"):
                lines.append("quit")
                return 0, lines
            if ans in ("d", "defer", "s", "skip"):
                lines.append(f"deferred {nid}")
                break
            if ans in ("c", "confirm", "y", "yes"):
                ledger.append(g, nid, by, note="review --interactive")
                lines.append(f"confirmed {nid} by {by}")
                _say(f"  -> confirmed {nid}")
                break
            if ans in ("r", "reject", "n", "no"):
                note = _prompt("  reject note (why flip later): ").strip()
                if not note:
                    _say("  note required for reject; try again.")
                    continue
                ledger.append_pending(g, nid, by, note=note)
                lines.append(f"pending flip {nid} by {by}: {note}")
                _say(f"  -> recorded pending flip for {nid} (no code change)")
                break
            _say("  type c, r, d, or q")
    return 0, lines


def _esc(s: str) -> str:
    return html.escape(s or "", quote=True)


def _patch_text(g: Graph, name: str) -> str:
    if not name:
        return ""
    p = g.dir / name
    if not p.is_file():
        return f"(missing patch file: {name})"
    return p.read_text(encoding="utf-8", errors="replace")


def render_html(
    g: Graph,
    rep: Report,
    ids: list[str],
    *,
    title: str = "pdt review",
) -> str:
    """Self-contained HTML: decision, author, why, rejected + patches side by side."""
    pending = ledger.read_pending(g)
    cards = []
    for nid in ids:
        n = g.nodes[nid]
        r = rep.decisions[nid]
        status = r.review
        badge = {
            "confirmed": "#2d6a4f",
            "guessed": "#bc6c25",
            "agent-proposed": "#0077b6",
            "stale": "#9b2226",
        }.get(status, "#333")
        rej_blocks = []
        for a in n.rejected:
            patch = _patch_text(g, a.patch)
            who = f'<div class="meta">rejected by {_esc(a.decided_by)}</div>' if a.decided_by else ""
            rej_blocks.append(
                f'<div class="rej">'
                f'<div class="rej-head"><strong>{_esc(a.value)}</strong>'
                f'{(" — " + _esc(a.why)) if a.why else ""}</div>'
                f"{who}"
                f'<pre class="patch">{_esc(patch) if patch else "(no patch)"}</pre>'
                f"</div>"
            )
        pend = pending.get(nid)
        pend_html = ""
        if pend and pend.status == "pending":
            pend_html = (
                f'<div class="pending">Pending flip by {_esc(pend.by)}: '
                f'{_esc(pend.note)}</div>'
            )
        cards.append(
            f'<article class="card" data-status="{_esc(status)}" '
            f'data-author="{_esc(n.decided_by)}">'
            f'<header><h2>{_esc(nid)}</h2>'
            f'<span class="badge" style="background:{badge}">{_esc(status)}</span>'
            f'</header>'
            f'<p class="rule">{_esc(n.rule)}</p>'
            f'<div class="meta">decided_by: {_esc(n.decided_by) or "(none)"}</div>'
            f'<div class="why"><strong>why</strong> {_esc(n.why) or "—"}</div>'
            f"{pend_html}"
            f'<div class="rej-grid">{"".join(rej_blocks) or "<p>No rejected options.</p>"}</div>'
            f"</article>"
        )
    body = "\n".join(cards) or "<p>No decisions match.</p>"
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>{_esc(title)}</title>
<style>
:root {{
  --bg: #f6f4ef; --ink: #1b1b1b; --muted: #5c5c5c; --card: #fff;
  --line: #ddd6c8; --mono: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  --sans: "Source Sans 3", "Segoe UI", system-ui, sans-serif;
}}
* {{ box-sizing: border-box; }}
body {{
  margin: 0; padding: 1.5rem; background: linear-gradient(160deg, #efeae0, #f7f5f1 40%, #e8eef2);
  color: var(--ink); font: 16px/1.45 var(--sans);
}}
h1 {{ font-size: 1.6rem; margin: 0 0 .25rem; }}
.sub {{ color: var(--muted); margin-bottom: 1.25rem; }}
.filters {{ margin-bottom: 1rem; display: flex; gap: .75rem; flex-wrap: wrap; }}
.filters label {{ font-size: .9rem; color: var(--muted); }}
.card {{
  background: var(--card); border: 1px solid var(--line); border-radius: 6px;
  padding: 1rem 1.1rem; margin-bottom: 1rem;
}}
.card header {{ display: flex; align-items: center; gap: .75rem; margin-bottom: .35rem; }}
.card h2 {{ font-size: 1.1rem; margin: 0; font-family: var(--mono); }}
.badge {{ color: #fff; font-size: .75rem; padding: .15rem .5rem; border-radius: 4px; }}
.rule {{ font-size: 1.05rem; margin: .4rem 0; }}
.meta, .why {{ color: var(--muted); font-size: .92rem; margin: .25rem 0; }}
.pending {{ background: #fff3cd; border: 1px solid #e6d089; padding: .4rem .6rem; margin: .5rem 0; }}
.rej-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: .75rem; margin-top: .75rem; }}
.rej {{ border: 1px solid var(--line); border-radius: 4px; padding: .5rem; background: #faf9f6; }}
.rej-head {{ margin-bottom: .35rem; }}
pre.patch {{
  margin: 0; padding: .5rem; overflow: auto; max-height: 22rem;
  background: #1e1e1e; color: #e8e8e8; font: 12px/1.35 var(--mono); border-radius: 3px;
  white-space: pre-wrap;
}}
.card[hidden] {{ display: none; }}
</style>
</head>
<body>
<h1>{_esc(title)}</h1>
<p class="sub">{len(ids)} decision(s) · filter with the controls (client-side)</p>
<div class="filters">
  <label><input type="checkbox" id="f-agent"/> agent / agent-proposed only</label>
  <label><input type="checkbox" id="f-unconfirmed"/> unconfirmed only</label>
  <label>by <input type="search" id="f-by" placeholder="author substring"/></label>
</div>
<main id="cards">
{body}
</main>
<script>
(function () {{
  const cards = [...document.querySelectorAll(".card")];
  const agent = document.getElementById("f-agent");
  const unc = document.getElementById("f-unconfirmed");
  const by = document.getElementById("f-by");
  const unconfirmed = new Set(["guessed", "agent-proposed", "stale"]);
  function refresh() {{
    const q = (by.value || "").trim().toLowerCase();
    for (const c of cards) {{
      const st = c.dataset.status || "";
      const author = (c.dataset.author || "").toLowerCase();
      let show = true;
      if (agent.checked && !(st === "agent-proposed" || author.startsWith("agent:") || author.includes(" agent")))
        show = false;
      if (unc.checked && !unconfirmed.has(st)) show = false;
      if (q && !author.includes(q)) show = false;
      c.hidden = !show;
    }}
  }}
  agent.addEventListener("change", refresh);
  unc.addEventListener("change", refresh);
  by.addEventListener("input", refresh);
}})();
</script>
</body>
</html>
"""
