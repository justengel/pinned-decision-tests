"""Review helpers: filters, interactive prompts, HTML export, author migrate."""

from __future__ import annotations

import html
import json
import sys
from pathlib import Path

from . import ledger, records
from .graph import Graph, Node, Sample, is_agent_author
from .runner import Report

UNCONFIRMED = frozenset({"guessed", "agent-proposed", "stale"})

# HTML / confirm grouping: high first, then medium, low, then unset/other.
IMPACT_ORDER = ("high", "medium", "low", "")
IMPACT_LABELS = {
    "high": "High impact",
    "medium": "Medium impact",
    "low": "Low impact",
    "": "Unset impact",
}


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
    confirmed = ledger.read(g, rewrite=False)
    out = []
    for n in g.of_kind("decision"):
        if n.retired or n.flexible:
            continue
        if rep is not None:
            st = review_status(rep, n.id)
            if st in ("guessed", "agent-proposed"):
                out.append(n.id)
            continue
        c = confirmed.get(n.id)
        if c is None or c.hash != g.meaning_fingerprint(n.id):
            out.append(n.id)
    return out


def impact_sort_key(n: Node) -> tuple[int, str, str]:
    """Sort key: high → medium → low → unset/other, then id."""
    imp = (n.impact or "").strip().lower()
    try:
        rank = IMPACT_ORDER.index(imp)
    except ValueError:
        rank = len(IMPACT_ORDER)
    return (rank, imp, n.id)


def sort_for_review(g: Graph, rep: Report, ids: list[str]) -> list[str]:
    """Impact high→low, then review urgency (stale / agent-proposed / guessed)."""
    status_order = {"stale": 0, "agent-proposed": 1, "guessed": 2, "confirmed": 3}

    def key(nid: str) -> tuple:
        n = g.nodes[nid]
        return (*impact_sort_key(n), status_order.get(review_status(rep, nid), 9))

    return sorted(ids, key=key)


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
            asserts = [a for a in getattr(g, "asserts", []) if a.path == path]
            records.write_feature(path, ordered, asserts)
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
            f"\n=== {nid}  [{r.review}]  impact={n.impact or 'unset'} ===",
            f"  rule:     {n.rule}",
        ]
        if n.explain:
            _out_block.append(f"  explain:  {n.explain}")
        if n.decided_by:
            _out_block.append(f"  decided_by: {n.decided_by}")
        if n.impact:
            _out_block.append(f"  impact:    {n.impact}")
        if n.tags:
            _out_block.append(f"  tags:      {', '.join(n.tags)}")
        if n.why:
            _out_block.append(f"  why:      {n.why}")
        rej = "; ".join(
            f"{a.value}" + (f" ({a.why})" if a.why else "") for a in n.rejected
        ) or "-"
        _out_block.append(f"  rejected: {rej}")
        for s in n.samples:
            _out_block.append(f"  example:  {_sample_line(s)}")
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


def _sample_line(s: Sample) -> str:
    if s.text:
        return s.text + (f" [{s.lang}]" if s.lang else "")
    bits = []
    if s.chosen:
        bits.append(f"chosen: {s.chosen}")
    if s.alt:
        bits.append(f"alt: {s.alt}")
    if s.before:
        bits.append(f"before: {s.before}")
    if s.after:
        bits.append(f"after: {s.after}")
    body = " | ".join(bits) if bits else "(empty)"
    return body + (f" [{s.lang}]" if s.lang else "")


def _sample_html(s: Sample) -> str:
    lang = f'<span class="lang">{_esc(s.lang)}</span>' if s.lang else ""
    if s.text and not (s.before or s.after or s.chosen or s.alt):
        return f'<div class="sample">{lang}<pre class="snip">{_esc(s.text)}</pre></div>'
    parts = []
    if s.text:
        parts.append(f'<p class="sample-text">{_esc(s.text)}</p>')
    if s.chosen or s.alt:
        parts.append(
            '<div class="pair">'
            f'<div><div class="lbl">Chosen</div><pre class="snip">{_esc(s.chosen)}</pre></div>'
            f'<div><div class="lbl">Alternative</div><pre class="snip">{_esc(s.alt)}</pre></div>'
            "</div>"
        )
    if s.before or s.after:
        parts.append(
            '<div class="pair">'
            f'<div><div class="lbl">Before</div><pre class="snip">{_esc(s.before)}</pre></div>'
            f'<div><div class="lbl">After</div><pre class="snip">{_esc(s.after)}</pre></div>'
            "</div>"
        )
    return f'<div class="sample">{lang}{"".join(parts)}</div>'


def _esc(s: str) -> str:
    return html.escape(s or "", quote=True)



def _patch_text(g: Graph, name: str) -> str:
    if not name:
        return ""
    p = g.dir / name
    if not p.is_file():
        return f"(missing patch file: {name})"
    return p.read_text(encoding="utf-8", errors="replace")


def _impact_bucket(n: Node) -> str:
    imp = (n.impact or "").strip().lower()
    return imp if imp in IMPACT_ORDER else (imp or "")


def render_html(
    g: Graph,
    rep: Report,
    ids: list[str],
    *,
    title: str = "pdt review",
) -> str:
    """Self-contained phone-readable HTML: impact groups, tags, explain/examples, confirm-all."""
    pending = ledger.read_pending(g)
    # Preserve caller order within each impact bucket.
    buckets: dict[str, list[str]] = {}
    for nid in ids:
        n = g.nodes[nid]
        buckets.setdefault(_impact_bucket(n), []).append(nid)

    ordered_keys: list[str] = []
    for key in IMPACT_ORDER:
        if key in buckets:
            ordered_keys.append(key)
    for key in sorted(k for k in buckets if k not in IMPACT_ORDER):
        ordered_keys.append(key)

    sections = []
    for key in ordered_keys:
        group_ids = buckets[key]
        label = IMPACT_LABELS.get(key, f"Impact: {key}" if key else "Unset impact")
        confirmable = [
            nid for nid in group_ids
            if review_status(rep, nid) in UNCONFIRMED
        ]
        confirm_btn = ""
        # Offer bulk confirm for low-impact (and empty custom "low" only).
        if key == "low" and confirmable:
            ids_json = _esc(json.dumps(confirmable))
            confirm_btn = (
                f'<div class="group-actions">'
                f'<button type="button" class="confirm-group" data-ids="{ids_json}" '
                f'data-impact="low">Confirm all low-impact in this group</button>'
                f'<span class="hint">Copies a <code>pdt confirm … --by</code> command '
                f"(does not write the ledger from the browser).</span>"
                f"</div>"
            )
        cards = []
        for nid in group_ids:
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
                who = (
                    f'<div class="meta">rejected by {_esc(a.decided_by)}</div>'
                    if a.decided_by else ""
                )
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
            tags_attr = ",".join(t.lower() for t in n.tags)
            tags_html = ""
            if n.tags:
                chips = "".join(
                    f'<span class="tag">{_esc(t)}</span>' for t in n.tags
                )
                tags_html = f'<div class="tags">{chips}</div>'
            impact_disp = n.impact or "unset"
            explain_html = (
                f'<p class="explain">{_esc(n.explain)}</p>' if n.explain.strip() else ""
            )
            samples_html = ""
            if n.samples:
                samples_html = (
                    '<section class="examples"><h3>Examples</h3>'
                    + "".join(_sample_html(s) for s in n.samples)
                    + "</section>"
                )
            elif n.examples:
                rows = []
                for ex in n.examples:
                    bits = []
                    if ex.given:
                        bits.append(f"given {_esc(str(ex.given))}")
                    if ex.expect:
                        bits.append(f"expect {_esc(str(ex.expect))}")
                    if ex.error:
                        bits.append(f"error {_esc(ex.error)}")
                    rows.append(
                        f'<div class="sample"><pre class="snip">{" · ".join(bits)}</pre></div>'
                    )
                samples_html = (
                    '<section class="examples"><h3>Examples</h3>'
                    + "".join(rows) + "</section>"
                )
            cards.append(
                f'<article class="card" data-status="{_esc(status)}" '
                f'data-author="{_esc(n.decided_by)}" '
                f'data-impact="{_esc(key)}" '
                f'data-tags="{_esc(tags_attr)}">'
                f'<header><h2>{_esc(nid)}</h2>'
                f'<span class="badge" style="background:{badge}">{_esc(status)}</span>'
                f'<span class="impact-pill">{_esc(impact_disp)}</span>'
                f'</header>'
                f"{explain_html}"
                f'<p class="rule">{_esc(n.rule)}</p>'
                f'<div class="meta">decided_by: {_esc(n.decided_by) or "(none)"}</div>'
                f"{tags_html}"
                f'<div class="why"><strong>why</strong> {_esc(n.why) or "—"}</div>'
                f"{samples_html}"
                f"{pend_html}"
                f'<div class="rej-list"><h3>Rejected</h3>'
                f'{"".join(rej_blocks) or "<p>No rejected options.</p>"}</div>'
                f"</article>"
            )
        sections.append(
            f'<section class="impact-group" data-impact-group="{_esc(key)}">'
            f'<div class="group-head"><h2>{_esc(label)}</h2>'
            f'<span class="count">{len(group_ids)} decision(s)</span></div>'
            f"{confirm_btn}"
            f'{"".join(cards)}'
            f"</section>"
        )

    body = "\n".join(sections) or "<p>No decisions match.</p>"
    all_tags = sorted({t for nid in ids for t in g.nodes[nid].tags})
    tag_opts = "".join(
        f'<option value="{_esc(t)}">{_esc(t)}</option>' for t in all_tags
    )
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>{_esc(title)}</title>
<style>
:root {{
  --bg: #f6f4ef; --ink: #1b1b1b; --muted: #5c5c5c; --card: #fff;
  --line: #ddd6c8; --accent: #0b6e4f;
  --mono: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  --sans: "Source Sans 3", "Segoe UI", system-ui, sans-serif;
  --tap: 2.75rem;
}}
* {{ box-sizing: border-box; }}
html {{ -webkit-text-size-adjust: 100%; }}
body {{
  margin: 0 auto; padding: 1rem; max-width: 40rem;
  background: linear-gradient(160deg, #efeae0, #f7f5f1 40%, #e8eef2);
  color: var(--ink); font: 17px/1.5 var(--sans);
  overflow-x: hidden;
}}
h1 {{ font-size: 1.45rem; margin: 0 0 .25rem; line-height: 1.25; }}
.sub {{ color: var(--muted); margin-bottom: 1rem; font-size: .95rem; }}
.filters {{
  margin-bottom: 1rem; display: flex; flex-direction: column; gap: .5rem;
}}
.filters label {{
  display: flex; align-items: center; gap: .65rem; flex-wrap: wrap;
  min-height: var(--tap); padding: .35rem .6rem;
  background: var(--card); border: 1px solid var(--line); border-radius: 8px;
  font-size: 1rem; color: var(--ink);
}}
.filters input[type="checkbox"] {{ width: 1.25rem; height: 1.25rem; flex-shrink: 0; }}
.filters input[type="search"], .filters input[type="text"], .filters select {{
  flex: 1; min-width: 0; min-height: 2.25rem; font-size: 1rem;
  padding: .4rem .55rem; border: 1px solid var(--line); border-radius: 6px;
}}
.toolbar {{
  display: flex; flex-direction: column; gap: .5rem;
  margin-bottom: 1rem; padding: .75rem; background: var(--card);
  border: 1px solid var(--line); border-radius: 10px;
}}
.toolbar label {{ display: flex; flex-wrap: wrap; gap: .5rem; align-items: center; min-height: var(--tap); }}
.toolbar code, .cmd-box code {{ font-family: var(--mono); font-size: .85rem; }}
.cmd-box {{
  width: 100%; margin-top: .25rem; padding: .65rem .7rem; background: #1e1e1e; color: #e8e8e8;
  border-radius: 8px; font-family: var(--mono); font-size: .85rem;
  overflow-wrap: anywhere; word-break: break-word; display: none;
}}
.cmd-box.visible {{ display: block; }}
.impact-group {{ margin-bottom: 1.5rem; }}
.group-head {{ display: flex; flex-wrap: wrap; align-items: baseline; gap: .5rem; margin-bottom: .5rem; }}
.group-head h2 {{ font-size: 1.15rem; margin: 0; }}
.group-head .count {{ color: var(--muted); font-size: .9rem; }}
.group-actions {{
  display: flex; flex-direction: column; gap: .45rem;
  margin-bottom: .75rem;
}}
.group-actions .hint {{ color: var(--muted); font-size: .85rem; }}
button.confirm-group, button#copy-cmd {{
  font: inherit; cursor: pointer; min-height: var(--tap);
  padding: .55rem .85rem; border: 1px solid #0077b6; background: #0077b6;
  color: #fff; border-radius: 8px; width: 100%;
}}
button.confirm-group:hover, button#copy-cmd:hover {{ filter: brightness(1.08); }}
.card {{
  background: var(--card); border: 1px solid var(--line); border-radius: 10px;
  padding: 1rem; margin-bottom: 1rem; overflow: hidden;
}}
.card header {{ display: flex; flex-wrap: wrap; align-items: center; gap: .5rem; margin-bottom: .5rem; }}
.card h2 {{
  font-size: 1.05rem; margin: 0; font-family: var(--mono);
  word-break: break-word; flex: 1 1 100%;
}}
.badge {{ color: #fff; font-size: .8rem; padding: .35rem .65rem; border-radius: 6px; }}
.impact-pill {{
  font-size: .8rem; padding: .35rem .65rem; border-radius: 6px;
  background: #495057; color: #fff;
}}
.tags {{ margin: .35rem 0; display: flex; flex-wrap: wrap; gap: .35rem; }}
.tag {{
  font-size: .8rem; padding: .25rem .5rem; border-radius: 6px;
  background: #edf2f7; color: #2d3748; border: 1px solid #cbd5e0;
}}
.explain {{
  font-size: 1.12rem; line-height: 1.45; margin: .5rem 0 .75rem;
  padding: .65rem .75rem; background: #eef6f1; border-left: 4px solid var(--accent);
  border-radius: 0 8px 8px 0; word-wrap: break-word;
}}
.rule {{ font-size: 1.05rem; margin: .4rem 0; word-wrap: break-word; }}
.meta, .why {{ color: var(--muted); font-size: .95rem; margin: .3rem 0; word-wrap: break-word; }}
.pending {{
  background: #fff3cd; border: 1px solid #e6d089; padding: .65rem .75rem;
  margin: .6rem 0; border-radius: 8px; word-wrap: break-word;
}}
.examples, .rej-list {{ margin-top: .85rem; }}
.examples h3, .rej-list h3 {{
  font-size: .85rem; text-transform: uppercase; letter-spacing: .04em;
  color: var(--muted); margin: 0 0 .45rem;
}}
.sample {{ margin-bottom: .65rem; }}
.sample .lang {{
  display: inline-block; font-size: .75rem; color: var(--muted);
  margin-bottom: .25rem; font-family: var(--mono);
}}
.pair {{ display: flex; flex-direction: column; gap: .5rem; }}
.lbl {{ font-size: .75rem; color: var(--muted); margin-bottom: .2rem; }}
pre.snip, pre.patch {{
  margin: 0; padding: .65rem .7rem; max-width: 100%;
  overflow-x: hidden; overflow-wrap: anywhere; word-break: break-word;
  white-space: pre-wrap; border-radius: 8px;
  font: 13px/1.4 var(--mono);
}}
pre.snip {{ background: #f0eeea; color: var(--ink); border: 1px solid var(--line); }}
pre.patch {{ background: #1e1e1e; color: #e8e8e8; max-height: 16rem; overflow-y: auto; }}
.rej {{
  border: 1px solid var(--line); border-radius: 8px; padding: .65rem;
  background: #faf9f6; margin-bottom: .55rem;
}}
.rej-head {{ margin-bottom: .35rem; word-wrap: break-word; }}
.card[hidden], .impact-group[hidden] {{ display: none; }}
@media (min-width: 640px) {{
  .pair {{ flex-direction: row; }}
  .pair > div {{ flex: 1; min-width: 0; }}
  .filters {{ flex-direction: row; flex-wrap: wrap; align-items: stretch; }}
  .filters label {{ flex: 1 1 auto; }}
  .group-actions {{ flex-direction: row; align-items: center; }}
  button.confirm-group, button#copy-cmd {{ width: auto; }}
}}
</style>
</head>
<body>
<h1>{_esc(title)}</h1>
<p class="sub">{len(ids)} decision(s) · grouped by impact · phone layout · filter below</p>
<div class="toolbar">
  <label>Reviewer <input type="text" id="f-by-person" placeholder="your name (for confirm cmd)"/></label>
  <button type="button" id="copy-cmd" hidden>Copy last confirm command</button>
  <div id="cmd-box" class="cmd-box" aria-live="polite"></div>
</div>
<div class="filters">
  <label><input type="checkbox" id="f-agent"/> agent / agent-proposed only</label>
  <label><input type="checkbox" id="f-unconfirmed"/> unconfirmed only</label>
  <label>by <input type="search" id="f-by" placeholder="author substring"/></label>
  <label>impact
    <select id="f-impact">
      <option value="">all</option>
      <option value="high">high</option>
      <option value="medium">medium</option>
      <option value="low">low</option>
      <option value="unset">unset</option>
    </select>
  </label>
  <label>tag
    <select id="f-tag">
      <option value="">all</option>
      {tag_opts}
    </select>
  </label>
</div>
<main id="cards">
{body}
</main>
<script>
(function () {{
  const cards = [...document.querySelectorAll(".card")];
  const groups = [...document.querySelectorAll(".impact-group")];
  const agent = document.getElementById("f-agent");
  const unc = document.getElementById("f-unconfirmed");
  const by = document.getElementById("f-by");
  const impact = document.getElementById("f-impact");
  const tag = document.getElementById("f-tag");
  const person = document.getElementById("f-by-person");
  const cmdBox = document.getElementById("cmd-box");
  const copyBtn = document.getElementById("copy-cmd");
  const unconfirmed = new Set(["guessed", "agent-proposed", "stale"]);
  let lastCmd = "";

  function refresh() {{
    const q = (by.value || "").trim().toLowerCase();
    const imp = (impact.value || "").trim().toLowerCase();
    const tg = (tag.value || "").trim().toLowerCase();
    for (const c of cards) {{
      const st = c.dataset.status || "";
      const author = (c.dataset.author || "").toLowerCase();
      const cImp = (c.dataset.impact || "").toLowerCase();
      const tags = (c.dataset.tags || "").toLowerCase().split(",").filter(Boolean);
      let show = true;
      if (agent.checked && !(st === "agent-proposed" || author.startsWith("agent:") || author.includes(" agent")))
        show = false;
      if (unc.checked && !unconfirmed.has(st)) show = false;
      if (q && !author.includes(q)) show = false;
      if (imp === "unset") {{
        if (cImp) show = false;
      }} else if (imp && cImp !== imp) {{
        show = false;
      }}
      if (tg && !tags.includes(tg)) show = false;
      c.hidden = !show;
    }}
    for (const g of groups) {{
      const visible = [...g.querySelectorAll(".card")].some(c => !c.hidden);
      g.hidden = !visible;
    }}
  }}

  function shellQuote(s) {{
    if (/^[A-Za-z0-9_.:@%+=/, -]+$/.test(s)) return s;
    return "'" + String(s).replace(/'/g, "'\\\\''") + "'";
  }}

  function showCmd(cmd) {{
    lastCmd = cmd;
    cmdBox.textContent = cmd;
    cmdBox.classList.add("visible");
    copyBtn.hidden = false;
  }}

  async function copyText(text) {{
    try {{
      await navigator.clipboard.writeText(text);
      return true;
    }} catch (_) {{
      return false;
    }}
  }}

  document.querySelectorAll(".confirm-group").forEach(btn => {{
    btn.addEventListener("click", async () => {{
      const who = (person.value || "").trim();
      if (!who) {{
        person.focus();
        showCmd("# set Reviewer above, then click again");
        return;
      }}
      let ids = [];
      try {{ ids = JSON.parse(btn.getAttribute("data-ids") || "[]"); }} catch (_) {{ ids = []; }}
      if (!ids.length) {{
        showCmd("# no unconfirmed ids in this group");
        return;
      }}
      const impactKey = btn.getAttribute("data-impact") || "low";
      const cmd = "pdt confirm --impact " + shellQuote(impactKey)
        + " --by " + shellQuote(who)
        + "  # " + ids.length + " id(s): " + ids.join(", ");
      showCmd(cmd);
      const ok = await copyText(cmd);
      btn.textContent = ok
        ? "Copied confirm command (" + ids.length + ")"
        : "Command ready (copy failed — select below)";
    }});
  }});

  copyBtn.addEventListener("click", async () => {{
    if (!lastCmd) return;
    const ok = await copyText(lastCmd);
    copyBtn.textContent = ok ? "Copied" : "Select the command below";
  }});

  agent.addEventListener("change", refresh);
  unc.addEventListener("change", refresh);
  by.addEventListener("input", refresh);
  impact.addEventListener("change", refresh);
  tag.addEventListener("change", refresh);
}})();
</script>
</body>
</html>
"""
