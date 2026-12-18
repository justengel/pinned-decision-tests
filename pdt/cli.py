"""pdt: pinned decision tests.

  pdt check [--gate] [--base REF] [--only ID ...] [--no-pins]
            [--docs] [--uncovered GLOB ...]
  pdt summary
  pdt brief [FILE ...] [--files FILE ...] [--unconfirmed] [--by AUTHOR] [--agent-only]
  pdt impact ID
  pdt review [--base REF] [--unconfirmed] [--by AUTHOR] [--agent-only]
             [--interactive] [--html OUT]
  pdt walk [--unconfirmed] [--agent-only] [--by AUTHOR] [--json]
           [--impact LEVEL] [--min-impact LEVEL] [--skip-low] [--skip ID ...]
  pdt next  (same filters; one decision at a time)
  pdt migrate [--dry-run]
  pdt alt ID VALUE --why "..."
  pdt alt ID VALUE --refresh
  pdt flip ID VALUE --rule "..." --why "..." --by NAME
  pdt confirm ID|--all --by NAME [--via AGENT] [--note "..."]
  pdt reject ID --by NAME --note "..."
  pdt capture NOTES [--feature NAME] [--source TEXT] [--decided-by WHO]
  pdt render [PATH ...]
  pdt diff --against REF
  pdt init
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

from . import ledger, records, review as reviewmod, walk as walkmod
from .graph import CONFIG, DEFAULT_RECORDS, DIR, Graph, Rejected, cover_matches, find_root, has_records, load
from .runner import Report, apply, git, review_only, run

MARK = {
    "pass": "✓", "fail": "✗", "unchecked": "·",
    "planned": "○", "blocked": "▣", "skipped": "–",
    "retired": "–",
}


def _out(text: str = "") -> None:
    sys.stdout.buffer.write((text + "\n").encode("utf-8", "replace"))
    sys.stdout.flush()


def _slug(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "-", value).strip("-") or "alt"


def _graph(args) -> Graph:
    root = Path(args.root).resolve() if args.root else find_root(Path.cwd())
    if root is None or not has_records(root):
        _out(f"No {DIR}/ folder or {DEFAULT_RECORDS} found here or above. Run: pdt init")
        sys.exit(2)
    return load(root)


def _problems(g: Graph) -> bool:
    for p in g.problems:
        _out(f"ERROR {p.code}  {p.node}\n  {p.message}\n  Fix: {p.fix}")
    return bool(g.problems)


def _render_rule(g: Graph, rid: str, r, kind_label: str = "") -> list[str]:
    n = g.nodes[rid]
    rejected = ", ".join(repr(a.value) for a in n.rejected) or "—"
    if r.check == "retired":
        state = "RETIRED"
    elif r.flexible:
        state = "FLEXIBLE"
    elif r.check == "unchecked":
        state = "WORDS ONLY"
    elif r.check == "planned":
        state = "PLANNED"
    elif r.check == "blocked":
        state = "BLOCKED"
    elif r.check == "skipped":
        state = "SKIPPED"
    elif r.check == "fail":
        state = "CHECK FAILS"
    elif not r.pins:
        state = "passes"
    else:
        parts = []
        for alt, s in r.pins.items():
            stale = "STALE MUTATE" if r.pin_kind.get(alt) == "mutate" else "STALE PATCH"
            parts.append({"pinned": f"{alt} fails", "unpinned": f"UNPINNED: {alt} still passes",
                          "no-apply": f"{stale}: {alt}", "no-patch": f"no patch for {alt}"}[s])
        state = ("pinned (" if r.pinned else "") + "; ".join(parts) + (")" if r.pinned else "")
    mark = MARK.get(r.check, "!")
    if r.check == "pass" and not r.pinned and r.pins:
        mark = "!"
    prefix = f"{kind_label} " if kind_label else ""
    rule = n.rule or n.text or rid
    if r.flexible and not kind_label:
        prefix = "flexible "
    lines = [f"{mark} {prefix}{rid:<22} {rule}  {state}"]
    if n.kind == "decision":
        lines.append(f"  {'':<22} rejected: {rejected}")
        if r.review == "confirmed":
            review = f"confirmed {r.review_note}"
        elif r.review == "agent-proposed" and r.review_note:
            review = f"AGENT-PROPOSED: {r.review_note}"
        elif r.review == "agent-proposed":
            review = "AGENT-PROPOSED: needs a person"
        elif r.review == "guessed" and r.review_note:
            review = f"GUESSED: {r.review_note}"
        elif r.review == "guessed":
            review = "GUESSED: needs a person"
        elif r.review == "stale":
            review = f"STALE: {r.review_note}"
        else:
            review = ""
        if n.decided_by and r.review not in ("confirmed",):
            # Author line when not already embedded in the review note above.
            if r.review == "guessed" and not r.review_note:
                review = (review + f" (decided_by {n.decided_by})").strip()
        if review:
            lines.append(f"  {'':<22} {review}")
    if r.check in ("fail", "planned", "blocked", "skipped") and r.check_output:
        lines += ["    " + l for l in r.check_output.splitlines()]
    for alt, s in r.pins.items():
        if s == "no-apply":
            lines += ["    " + l for l in r.pin_output.get(alt, "").splitlines()]
    return lines


def render(g: Graph, rep: Report) -> list[str]:
    lines = []
    for w in rep.warnings:
        lines.append(w)
    for rid, r in rep.decisions.items():
        lines += _render_rule(g, rid, r)
    for rid, r in rep.constraints.items():
        label = "flexible" if g.nodes[rid].kind == "flexible" or r.flexible else "constraint"
        lines += _render_rule(g, rid, r, kind_label=label)
    for aid, a in rep.assumptions.items():
        mark = {"holds": "✓", "broken": "✗", "unchecked": "·"}[a.status]
        lines.append(f"{mark} {aid:<22} assumption {a.status}")
        if a.status == "broken":
            lines += ["    " + l for l in a.output.splitlines()]
    if rep.changed:
        lines.append(f"changed in this PR: {len(rep.changed)} decision(s), budget {rep.budget}: {', '.join(rep.changed)}")
    for note in rep.impact_notes:
        lines.append(note)
    for note in getattr(rep, "extra_notes", []) or []:
        lines.append(note)
    return lines


def cmd_check(args) -> int:
    g = _graph(args)
    bad = _problems(g)
    uncovered = list(getattr(args, "uncovered", None) or [])
    rep = run(
        g, only=args.only, base=args.base, pins=not args.no_pins,
        docs=bool(getattr(args, "docs", False)),
        uncovered=uncovered,
        gate=bool(args.gate),
    )
    for line in render(g, rep):
        _out(line)
    fails = rep.failures(gate=args.gate)
    # covers.missing is already a record problem (fails normal check). Keep it
    # visible on --gate even if someone only scans the failure list.
    if args.gate:
        for p in g.problems:
            if p.code == "covers.missing":
                msg = f"{p.node}: covers.missing — {p.message}"
                if msg not in fails:
                    fails.append(msg)
    _out()
    if bad or fails:
        _out(f"FAIL  {len(g.problems)} record error(s), {len(fails)} failure(s)")
        for f in fails:
            _out(f"  - {f}")
        return 1
    _out("OK" + ("  (gate)" if args.gate else ""))
    return 0


def cmd_summary(args) -> int:
    """Compact one-page list of active decisions/constraints + rejected options."""
    g = _graph(args)
    if g.problems:
        _problems(g)
    decisions = g.of_kind("decision")
    constraints = g.of_kind("constraint")
    assumptions = g.of_kind("assumption")
    flexible = [n for n in (*g.of_kind("flexible"), *decisions, *constraints) if n.flexible and not n.retired]
    decisions = [n for n in decisions if not n.flexible]
    constraints = [n for n in constraints if not n.flexible]
    if not decisions and not constraints and not assumptions and not flexible:
        _out("No decisions or constraints recorded.")
        return 0
    if decisions:
        _out("## Decisions")
        for n in decisions:
            rej = "; ".join(
                f"{a.value}" + (f" ({a.why})" if a.why else "") for a in n.rejected
            ) or "—"
            tag = " [retired]" if n.retired else (f" [{n.status}]" if n.status else "")
            line = f"- {n.id}{tag}: {n.rule}"
            if n.why:
                line += f" — {n.why}"
            _out(line)
            _out(f"  rejected: {rej}")
        _out()
    if constraints:
        _out("## Constraints")
        for n in constraints:
            tag = " [retired]" if n.retired else ""
            line = f"- {n.id}{tag}: {n.rule}"
            if n.why:
                line += f" — {n.why}"
            _out(line)
        _out()
    if assumptions:
        _out("## Assumptions")
        for n in assumptions:
            _out(f"- {n.id}: {n.text}")
        _out()
    if flexible:
        _out("## Flexible notes")
        for n in flexible:
            line = f"- {n.id}: {n.rule or n.text}"
            if n.why:
                line += f" — {n.why}"
            _out(line)
        _out()
    return 0


def _norm_file_arg(root: Path, raw: str) -> str:
    text = raw.replace("\\", "/").lstrip("./")
    path = Path(raw)
    if path.is_absolute():
        try:
            return path.resolve().relative_to(root.resolve()).as_posix()
        except ValueError:
            return text
    return text


def _covers_any(n, files: list[str]) -> bool:
    if not files:
        return True
    if not n.covers:
        return False
    return any(cover_matches(c, f) for f in files for c in n.covers)


def _emit_brief_node(g: Graph, n, review: str, confirmed) -> None:
    picked = n.rule or n.text
    rejected = "; ".join(
        f"{a.value}" + (f" ({a.why})" if a.why else "") for a in n.rejected
    ) or "—"
    impact = f"  impact={n.impact}" if n.impact else ""
    bind = "  flexible" if n.flexible else "  decided"
    kind = f"  {n.kind}" if n.kind != "decision" else ""
    _out(f"{n.id}  [{review}]{kind}{bind}{impact}")
    _out(f"  picked:   {picked}")
    if n.explain:
        _out(f"  explain:  {n.explain}")
    if n.decided_by:
        _out(f"  decided_by: {n.decided_by}")
    if n.why:
        _out(f"  why:      {n.why}")
    if n.kind == "decision":
        _out(f"  rejected: {rejected}")
    if n.covers:
        _out(f"  covers:   {', '.join(n.covers)}")
    for s in n.samples:
        _out(f"  example:  {reviewmod._sample_line(s)}")
    c = confirmed.get(n.id)
    if c is not None and c.hash != g.meaning_fingerprint(n.id):
        _out("  note:     confirmation reset since last edit")
    _out()


def cmd_brief(args) -> int:
    """Open decisions, or covering rules for files about to be edited.

    Read-only: never runs checks, tests, or pin proofs, and never rewrites the ledger.
    File-scoped brief lists load-bearing decided items that cover those paths first.
    """
    g = _graph(args)
    if g.problems:
        _problems(g)
    rep = review_only(g)
    files = [
        _norm_file_arg(g.root, f)
        for f in list(getattr(args, "files", None) or []) + list(getattr(args, "file_flags", None) or [])
        if f
    ]
    confirmed = ledger.read(g, rewrite=False)
    by = getattr(args, "by", "") or ""
    agent_only = bool(getattr(args, "agent_only", False))
    unconfirmed = bool(getattr(args, "unconfirmed", False))

    if files:
        covering_decided = []
        covering_flex = []
        for n in g.nodes.values():
            if n.retired or n.kind not in ("decision", "constraint", "flexible"):
                continue
            if not _covers_any(n, files):
                continue
            if n.flexible or n.kind == "flexible":
                covering_flex.append(n.id)
            else:
                covering_decided.append(n.id)
        covering_decided = reviewmod.sort_for_review(g, rep, [
            i for i in covering_decided if g.nodes[i].kind == "decision"
        ]) + [i for i in covering_decided if g.nodes[i].kind == "constraint"]
        # Constraints are not in review.decisions; print them with review n/a.
        if not covering_decided and not covering_flex:
            _out("No decided rules cover: " + ", ".join(files))
            return 0
        _out("Decided (load-bearing) rules covering: " + ", ".join(files) + "\n"
             "Do not contradict these without asking.\n")
        for nid in covering_decided:
            n = g.nodes[nid]
            if n.kind == "decision":
                review = rep.decisions[nid].review
            else:
                review = rep.constraints.get(nid).review if nid in rep.constraints else "n/a"
            _emit_brief_node(g, n, review, confirmed)
        if covering_flex:
            _out("Flexible notes (non-blocking):\n")
            for nid in covering_flex:
                n = g.nodes[nid]
                review = "n/a"
                _emit_brief_node(g, n, review, confirmed)
        return 0

    open_ids = reviewmod.open_decision_ids(g, rep)
    open_ids = reviewmod.filter_decision_ids(
        g, rep, open_ids,
        unconfirmed=unconfirmed,
        by=by,
        agent_only=agent_only,
    )
    open_ids = reviewmod.sort_for_review(g, rep, open_ids)
    flex_ids = [
        n.id for n in (*g.of_kind("flexible"), *g.of_kind("decision"), *g.of_kind("constraint"))
        if n.flexible and not n.retired
    ]
    # Dedup while preserving order
    seen: set[str] = set()
    flex_unique = []
    for i in flex_ids:
        if i not in seen:
            seen.add(i)
            flex_unique.append(i)

    if not open_ids and not flex_unique:
        _out("No open (guessed / agent-proposed) decisions.")
        return 0
    if open_ids:
        _out("Open decided items — confirm with: pdt confirm <id> --by <you>\n"
             "Or review: pdt review --interactive --by <you>\n")
        for nid in open_ids:
            n = g.nodes[nid]
            r = rep.decisions[nid]
            _emit_brief_node(g, n, r.review, confirmed)
    else:
        _out("No open (guessed / agent-proposed) decisions.")
    if flex_unique and not (by or agent_only or unconfirmed):
        _out("Flexible notes (non-blocking; they do not fail --gate):\n")
        for nid in flex_unique:
            n = g.nodes[nid]
            _emit_brief_node(g, n, "n/a", confirmed)
    return 0


def cmd_impact(args) -> int:
    g = _graph(args)
    nid = args.id
    if nid not in g.nodes:
        _out(f"No decision or constraint named {nid}.")
        return 2
    from .impact import find_references
    refs = find_references(g, nid)
    n = g.nodes[nid]
    _out(f"Impact of {nid} ({n.kind}): {n.rule or n.text}")
    if not refs:
        _out("No other docs or tests reference this id or its key terms.")
        return 0
    _out(f"{len(refs)} reference(s):")
    for rel in refs:
        _out(f"  - {rel}")
    return 0


def cmd_review(args) -> int:
    g = _graph(args)
    rep = run(g, base=args.base)
    ids = rep.changed if args.base else list(rep.decisions)
    # --by is the reviewing person when --interactive; otherwise it filters by author.
    author_filter = "" if args.interactive else (args.by or "")
    ids = reviewmod.filter_decision_ids(
        g, rep, ids,
        unconfirmed=bool(args.unconfirmed),
        by=author_filter,
        agent_only=bool(args.agent_only),
    )
    ids = reviewmod.sort_for_review(g, rep, ids)

    if args.html:
        out_path = Path(args.html)
        html = reviewmod.render_html(
            g, rep, ids,
            title="pdt review" + (" (PR changes)" if args.base else ""),
        )
        out_path.write_text(html, encoding="utf-8", newline="\n")
        _out(f"wrote {out_path.resolve()} ({len(ids)} decision(s))")
        return 0

    if args.interactive:
        code, log = reviewmod.interactive(g, rep, ids, by=args.by or "")
        for line in log:
            _out(line)
        return code

    _out(f"## Decisions{' changed in this PR' if args.base else ''}\n")
    if not ids:
        _out("No decisions" + (" changed." if args.base else " match."))
    pending = ledger.read_pending(g)
    for i in ids:
        n, r = g.nodes[i], rep.decisions[i]
        impact = f" · impact {n.impact}" if n.impact else ""
        _out(f"### {i}: {r.review}{impact}")
        if n.explain:
            _out(f"_{n.explain}_\n")
        _out(f"**{n.rule}**" + (f" {n.why}" if n.why else ""))
        if n.decided_by:
            _out(f"- Decided by: **{n.decided_by}**")
        if n.impact:
            _out(f"- Impact: **{n.impact}**")
        if n.tags:
            _out(f"- Tags: {', '.join(n.tags)}")
        for a in n.rejected:
            pin = r.pins.get(a.value, "unchecked")
            why = f": {a.why}" if a.why else ""
            who = f" _(by {a.decided_by})_" if a.decided_by else ""
            _out(f"- Rejected **{a.value}**{why} _({pin})_{who}")
        for s in n.samples:
            _out(f"- Example: `{reviewmod._sample_line(s)}`")
        if n.examples:
            _out(f"- {len(n.examples)} executable example(s)")
        if n.assumes:
            _out(f"- Assumes: {', '.join(g.nodes[a].text for a in n.assumes if a in g.nodes)}")
        if n.depends:
            _out(f"- Rests on: {', '.join(n.depends)}")
        pf = pending.get(i)
        if pf and pf.status == "pending":
            _out(f"- Pending flip by {pf.by}: {pf.note or '(no note)'}")
        if r.review != "confirmed":
            _out(f"\nConfirm: `pdt confirm {i} --by <you>`. "
                 f"Reject note: `pdt reject {i} --by <you> --note \"…\"`. "
                 f"Flip: `pdt flip {i} <value> --rule \"...\" --why \"...\" --by <you>`.")
        _out()
    if rep.constraints and not args.base and not (args.unconfirmed or args.agent_only or args.by):
        _out("## Constraints\n")
        for i, r in rep.constraints.items():
            n = g.nodes[i]
            _out(f"- **{i}**: {n.rule}" + (f" ({r.check})" if r.check != "unchecked" else ""))
        _out()
    return 0


def _add_walk_filters(p: argparse.ArgumentParser) -> None:
    p.add_argument("--unconfirmed", action="store_true",
                   help="only guessed / agent-proposed / stale (default for walk/next)")
    p.add_argument("--all", action="store_true",
                   help="include confirmed decisions too")
    p.add_argument("--by", default="", help="filter by decided_by / author substring")
    p.add_argument("--agent-only", action="store_true",
                   help="only agent authors / agent-proposed status")
    p.add_argument("--impact", default="", metavar="LEVEL",
                   help="only this impact: high | medium | low")
    p.add_argument("--min-impact", default="", metavar="LEVEL",
                   help="omit lower than this (e.g. medium keeps high+medium)")
    p.add_argument("--skip-low", action="store_true",
                   help="omit impact=low (same as --min-impact medium)")
    p.add_argument("--skip", nargs="*", default=[], metavar="ID",
                   help="decision ids to defer / skip this pass")
    p.add_argument("--json", action="store_true", help="machine-readable JSON")


def cmd_walk(args) -> int:
    """Ordered review queue for agents (high impact first)."""
    g = _graph(args)
    # Walkthrough only needs review status; never run tests here.
    rep = review_only(g)
    # Default: unconfirmed queue. --all reviews every decision.
    unconfirmed = not bool(getattr(args, "all", False))
    if getattr(args, "unconfirmed", False):
        unconfirmed = True
    ids = walkmod.walk_queue(
        g, rep,
        unconfirmed=unconfirmed,
        by=args.by or "",
        agent_only=bool(args.agent_only),
        impact=args.impact or "",
        min_impact=args.min_impact or "",
        skip_low=bool(args.skip_low),
        skip=list(args.skip or []),
    )
    payload = walkmod.queue_payload(g, rep, ids, one=False)
    if args.json:
        sys.stdout.buffer.write(walkmod.to_json(payload).encode("utf-8"))
        return 0
    for line in walkmod.render_text_card(payload):
        _out(line)
    return 0


def cmd_next(args) -> int:
    """Hand the agent one decision (high impact first)."""
    g = _graph(args)
    # Walkthrough only needs review status; never run tests here.
    rep = review_only(g)
    unconfirmed = not bool(getattr(args, "all", False))
    if getattr(args, "unconfirmed", False):
        unconfirmed = True
    ids = walkmod.walk_queue(
        g, rep,
        unconfirmed=unconfirmed,
        by=args.by or "",
        agent_only=bool(args.agent_only),
        impact=args.impact or "",
        min_impact=args.min_impact or "",
        skip_low=bool(args.skip_low),
        skip=list(args.skip or []),
    )
    payload = walkmod.queue_payload(g, rep, ids, one=True)
    if args.json:
        sys.stdout.buffer.write(walkmod.to_json(payload).encode("utf-8"))
        return 0
    for line in walkmod.render_text_card(payload):
        _out(line)
    return 0


def cmd_reject(args) -> int:
    """Record a pending flip note (no code change) — machine-friendly reject."""
    g = _graph(args)
    nid = args.id
    n = g.nodes.get(nid)
    if n is None or n.kind != "decision":
        _out(f"No decision named {nid}.")
        return 2
    note = (args.note or "").strip()
    if not note:
        _out("--note is required (why flip later).")
        return 2
    ledger.append_pending(g, nid, args.by, note=note)
    _out(f"pending flip {nid} by {args.by}: {note}")
    return 0


def cmd_migrate(args) -> int:
    """Persist decided_by lifted from leading 'Decided by:' in why."""
    g = _graph(args)
    touched = reviewmod.migrate_authors(g, write=not args.dry_run)
    if not touched:
        _out("No decisions needed author migration.")
        return 0
    verb = "would rewrite" if args.dry_run else "rewrote"
    _out(f"{verb} {len(touched)} decision(s): {', '.join(touched)}")
    return 0


def cmd_confirm(args) -> int:
    g = _graph(args)
    if _problems(g):
        return 1
    via = getattr(args, "via", None) or ""
    note = args.note or ""
    impact = (getattr(args, "impact", None) or "").strip().lower()
    raw_ids = getattr(args, "id", None)
    if isinstance(raw_ids, str):
        raw_ids = [raw_ids] if raw_ids else []
    elif not raw_ids:
        raw_ids = []

    if getattr(args, "all", False):
        ids = [
            n.id for n in (*g.of_kind("decision"), *g.of_kind("constraint"))
            if not n.retired and not n.flexible
        ]
    elif impact:
        from .graph import normalize_impact
        want = normalize_impact(impact)
        ids = [
            n.id for n in g.of_kind("decision")
            if (n.impact or "").strip().lower() == want
        ]
    elif raw_ids:
        ids = list(raw_ids)
    else:
        _out("Pass a decision id (or several), --impact <level>, or --all.")
        return 2

    if not ids:
        if impact:
            _out(f"No decisions with impact={impact!r}.")
        else:
            _out("No decisions to confirm.")
        return 0

    for nid in ids:
        n = g.nodes.get(nid)
        if n is None or n.kind not in ("decision", "constraint"):
            _out(f"No decision or constraint named {nid}.")
            return 2
        if n.retired:
            _out(f"{nid} is retired; nothing to confirm.")
            return 2
        if n.flexible:
            _out(f"{nid} is flexible (non-blocking); nothing to confirm.")
            return 2
        c = ledger.append(g, n.id, args.by, note, via=via)
        extra = f" via {c.via}" if c.via else ""
        _out(f"confirmed {n.id} by {c.by}{extra}: {n.rule!r}")
    return 0


def _diff(root: Path, extra: list[str] | None = None) -> str:
    p = git(["diff", "--relative", *(extra or []), "--", ".", f":(exclude){DIR}"], root)
    return p.stdout


def _patch_files(root: Path, patch: Path) -> list[str]:
    out = git(["apply", "--numstat", str(patch)], root).stdout
    return [l.split("\t")[-1] for l in out.splitlines() if "\t" in l]


def _restore(root: Path, tree: str, files: list[str]) -> None:
    """Put the index back to ``tree`` and the patch's files back to that index."""
    git(["read-tree", tree], root)
    for f in files:
        tracked = git(["ls-files", "--error-unmatch", "--", f], root).returncode == 0
        if tracked:
            git(["checkout", "--", f], root)
        elif (root / f).is_file():
            (root / f).unlink()


def _refresh_alt(g: Graph, n, rej: Rejected) -> int:
    """Re-cut a stale rejected-option patch against the current code (git 3-way merge)."""
    patch = g.dir / rej.patch
    if not patch.is_file():
        _out(f"{DIR}/{rej.patch} is missing. Edit the code to {rej.value!r}, then run: "
             f"pdt alt {n.id} {rej.value}")
        return 2
    if _diff(g.root).strip():
        _out("The working tree has unstaged changes outside decisions/. "
             "Stage or commit them first, so the refresh can put the code back exactly.")
        return 2
    tree = git(["write-tree"], g.root)
    if tree.returncode != 0:
        _out(f"git write-tree failed (unmerged files?):\n{tree.stderr}")
        return 1
    tree_id = tree.stdout.strip()
    files = _patch_files(g.root, patch)
    merged = apply(g.root, patch, "--3way")
    fresh = git(["diff", "--relative", tree_id, "--", ".", f":(exclude){DIR}"], g.root).stdout
    _restore(g.root, tree_id, files)
    if _diff(g.root).strip():
        _out("Refresh could not restore the working tree. Check `git status`.")
        return 1
    if merged.returncode != 0 or not fresh.strip() or "<<<<<<<" in fresh:
        _out(f"Could not refresh {DIR}/{rej.patch} automatically: the code it changes was rewritten.\n"
             f"{merged.stderr.strip()}\n"
             f"Edit the code to {rej.value!r} by hand, then run: pdt alt {n.id} {rej.value}\n"
             "That re-records the patch and puts the chosen code back.")
        return 1
    patch.write_text(fresh, encoding="utf-8", newline="\n")
    _out(f"refreshed {n.id}: {DIR}/{rej.patch} now applies to the current code; code unchanged. "
         "Run pdt check to confirm it still pins.")
    return 0


def cmd_alt(args) -> int:
    g = _graph(args)
    n = g.nodes.get(args.id)
    if n is None or n.kind != "decision":
        _out(f"No decision named {args.id}.")
        return 2
    if args.refresh:
        rej = next((a for a in n.rejected if a.value == args.value and a.patch), None)
        if rej is None:
            _out(f"{n.id} has no rejected option {args.value!r} with a patch to refresh.")
            return 2
        return _refresh_alt(g, n, rej)
    diff = _diff(g.root)
    if not diff.strip():
        _out("The working tree has no unstaged change outside decisions/.\n"
             "Stage or commit the chosen version, edit the code to the rejected option, then run this again.")
        return 2
    name = f"{n.id}.{_slug(args.value)}.patch"
    existing = next((a for a in n.rejected if a.value == args.value), None)
    if existing and existing.patch:
        name = existing.patch
    patch = g.dir / name
    patch.write_text(diff, encoding="utf-8", newline="\n")
    undo = apply(g.root, patch, "-R")
    if undo.returncode != 0 or _diff(g.root).strip():
        _out(f"Saved {name}, but could not restore the chosen version. The working tree still differs:\n{undo.stderr}")
        return 1
    if existing is None:
        if not args.why:
            patch.unlink()
            _out("A new rejected option needs --why: why a sensible person might pick it, and why it lost.")
            return 2
        n.rejected.append(Rejected(args.value, args.why, name))
    else:
        existing.patch = name
        existing.why = args.why or existing.why
    records.write(g, n)
    _out(f"recorded {n.id}: rejected {args.value!r} as {DIR}/{name}; code restored")
    return 0


def cmd_flip(args) -> int:
    g = _graph(args)
    if _problems(g):
        return 1
    n = g.nodes.get(args.id)
    rej = next((a for a in (n.rejected if n else []) if a.value == args.value), None)
    if n is None or rej is None or not rej.patch:
        _out(f"{args.id} has no recorded rejected option {args.value!r} with a patch.")
        return 2
    patch = g.dir / rej.patch
    files = [l.split("\t")[-1] for l in git(["apply", "--numstat", str(patch)], g.root).stdout.splitlines()]
    if set(_diff(g.root, ["--name-only"]).split()) & set(files):
        _out(f"Unstaged edits touch {', '.join(files)}. Stage or commit them first.")
        return 2
    applied = apply(g.root, patch)
    if applied.returncode != 0 or not _diff(g.root).strip():
        _out(f"The patch for {args.value!r} no longer applies:\n{applied.stderr}")
        return 1
    back = git(["diff", "--relative", "-R", "--", *files], g.root).stdout
    old_rule = n.rule
    old_slug = _slug(old_rule)[:40]
    new_name = f"{n.id}.was-{old_slug}.patch"
    (g.dir / new_name).write_text(back, encoding="utf-8", newline="\n")
    patch.unlink()
    n.rejected = [
        Rejected(old_rule, f"was the rule until flipped: {n.why}", new_name) if a is rej else a
        for a in n.rejected
    ]
    n.rule, n.why = args.rule, args.why
    records.write(g, n)
    g = load(g.root)
    ledger.append(g, n.id, args.by, f"flipped from {old_rule!r}")
    _out(f"flipped {n.id}: now {args.rule!r}. The code changed; run pdt check, then commit.")
    return 0


_CONFIG_TEMPLATE = """\
# Most pull requests add zero or one decision.
# Prefer [[constraint]] for plain facts / hard boundaries.
# Use [[decision]] only for real forks with [[decision.rejected]].
# Level-3 tests need an explicit [runner.*] (no built-in language defaults):
# [runner.pytest]
# match = "tests/**/*.py"
# command = "{bin} -m pytest {ref} -p pdt.plugins.pytest_plugin -q --tb=line"
# bin = "python3"
# bin_env = "PYTHON_BIN"
# See docs/design.md or skills/pinned-decisions/references/runners.md.
budget = 5
timeout = 300
# Optional: pdt check --gate fails when a changed/new file matching these
# globs is not listed in any active decision/constraint covers.
# watch = ["src/**", "lib/**"]
"""

_EXAMPLE_FEATURE = """\
# Project decisions. Prefer one file (this one) or 3–5 area files
# such as security.toml / ui.toml / architecture.toml.
# Prefer [[constraint]] for plain facts. Use [[flexible]] for non-blocking notes.
# Replace or delete the example once you add real records.

[[constraint]]
id = "example-boundary"
rule = "Replace this constraint with a real project boundary."
why = "Scaffold from pdt init — not a product rule."
"""


def _write_file(path: Path, text: str, *, force: bool) -> str:
    if path.exists() and not force:
        return f"skip {path} (exists; pass --force to overwrite)"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")
    return f"write {path}"


def _copy_tree(src: Path, dest: Path, *, force: bool) -> list[str]:
    notes = []
    if not src.exists():
        return [f"missing source {src}"]
    for path in src.rglob("*"):
        if path.is_dir():
            continue
        rel = path.relative_to(src)
        target = dest / rel
        if target.exists() and not force:
            notes.append(f"skip {target} (exists; pass --force to overwrite)")
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(path.read_bytes())
        if path.name in ("pre-commit-pdt-check", "pdt-check", "pre-commit"):
            target.chmod(target.stat().st_mode | 0o111)
        notes.append(f"write {target}")
    return notes


def cmd_capture(args) -> int:
    """Append status=proposal records from a notes file of bullets."""
    from .capture import capture

    g = _graph(args)
    notes = Path(args.notes)
    if not notes.is_file():
        _out(f"No notes file at {notes}.")
        return 2
    written, flags = capture(
        g, notes,
        feature=args.feature or "decisions",
        source=args.source or "",
        decided_by=args.decided_by or "",
    )
    if written:
        _out(f"captured {len(written)} proposal(s): {', '.join(written)}")
    else:
        _out("No new proposals captured.")
    for flag in flags:
        _out(f"note: {flag}")
    return 1 if flags else 0


def cmd_render(args) -> int:
    """Rewrite <!-- pdt:begin id=... --> blocks in Markdown from active records."""
    from .docs import render_docs

    g = _graph(args)
    paths = list(args.paths or [])
    notes = render_docs(g, paths or None)
    if not notes:
        _out("No Markdown files with pdt:begin blocks.")
        return 0
    for line in notes:
        _out(line)
    return 0


def cmd_diff(args) -> int:
    """List added / reworded / retired / conflicting decisions vs another branch."""
    from .docs import diff_against

    g = _graph(args)
    ref = args.against
    if not ref:
        _out("Pass --against <branch-or-ref>.")
        return 2
    lines = diff_against(g, ref)
    if not lines:
        _out(f"No decision differences vs {ref}.")
        return 0
    _out(f"Decisions vs {ref}:")
    for line in lines:
        _out(line)
    return 0


def cmd_init(args) -> int:
    from .share import share_dir

    root = Path(args.root or ".").resolve()
    force = bool(args.force)
    d = root / DIR
    d.mkdir(exist_ok=True)
    notes = [
        _write_file(d / CONFIG, _CONFIG_TEMPLATE, force=force),
        _write_file(d / DEFAULT_RECORDS, _EXAMPLE_FEATURE, force=force),
    ]
    share = share_dir()
    if args.with_agents:
        src = share / "AGENTS.md"
        notes.append(_write_file(root / "AGENTS.md", src.read_text(encoding="utf-8"), force=force))
    if args.with_skill:
        notes += _copy_tree(share / "skills" / "pinned-decisions",
                            root / args.skill_dir / "pinned-decisions", force=force)
    if args.with_pre_commit:
        src = share / "templates" / "pre-commit-pdt-check"
        hook = root / ".git" / "hooks" / "pre-commit"
        if (root / ".git").is_dir():
            notes.append(_write_file(hook, src.read_text(encoding="utf-8"), force=force))
            if hook.exists():
                hook.chmod(hook.stat().st_mode | 0o111)
        else:
            dest = root / "pre-commit-pdt-check"
            notes.append(_write_file(dest, src.read_text(encoding="utf-8"), force=force))
            notes.append("note: no .git/ here; wrote pre-commit-pdt-check in the project root")
    for line in notes:
        _out(line)
    _out(f"ready: {d}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="pdt", description="Pinned decision tests.")
    ap.add_argument("--root", help="project root (the folder that holds decisions/)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    c = sub.add_parser("check", help="run checks, pin proofs, and assumptions")
    c.add_argument("--gate", action="store_true",
                   help="fail on planned/blocked, guessed/stale decisions, and budget")
    c.add_argument("--base", help="git ref the pull request starts from")
    c.add_argument("--only", nargs="*", help="only these decisions/constraints")
    c.add_argument("--no-pins", action="store_true")
    c.add_argument("--docs", action="store_true",
                   help="also flag missing linked doc sections and retired ids left in Markdown")
    c.add_argument("--uncovered", action="append", default=[], metavar="GLOB",
                   help="with --gate, fail when a watched file has no covering decision "
                        "(repeatable; also reads watch = [...] from decisions/config.toml)")
    c.set_defaults(fn=cmd_check)

    s = sub.add_parser("summary", help="compact one-page list of decisions and constraints")
    s.set_defaults(fn=cmd_summary)

    b = sub.add_parser("brief", help="open decisions, or covering rules for files about to be edited")
    b.add_argument("files", nargs="*", help="project paths; list only decisions covering these files")
    b.add_argument("--files", dest="file_flags", nargs="*", default=[], metavar="FILE",
                   help="same as positional FILE arguments")
    b.add_argument("--unconfirmed", action="store_true",
                   help="only unconfirmed (guessed / agent-proposed / stale); default for brief")
    b.add_argument("--by", default="", help="filter by decided_by / author substring")
    b.add_argument("--agent-only", action="store_true",
                   help="only agent authors / agent-proposed status")
    b.set_defaults(fn=cmd_brief)

    imp = sub.add_parser("impact", help="list docs/tests that still reference an id")
    imp.add_argument("id")
    imp.set_defaults(fn=cmd_impact)

    r = sub.add_parser("review", help="review decisions (markdown, interactive, or HTML)")
    r.add_argument("--base")
    r.add_argument("--unconfirmed", action="store_true",
                   help="only guessed / agent-proposed / stale")
    r.add_argument("--by", default="",
                   help="author filter (decided_by substring); with --interactive, "
                        "the person reviewing (required)")
    r.add_argument("--agent-only", action="store_true",
                   help="only agent authors / agent-proposed status")
    r.add_argument("--interactive", action="store_true",
                   help="confirm / reject (pending flip note, no code change) / defer; "
                        "needs --by <person>")
    r.add_argument("--html", metavar="OUT",
                   help="write a self-contained HTML review to OUT")
    r.set_defaults(fn=cmd_review)

    mig = sub.add_parser(
        "migrate",
        help="lift leading 'Decided by:' from why into decided_by and rewrite feature files",
    )
    mig.add_argument("--dry-run", action="store_true", help="list what would be rewritten")
    mig.set_defaults(fn=cmd_migrate)

    a = sub.add_parser("alt", help="record the working-tree edit as a rejected option, then restore")
    a.add_argument("id"); a.add_argument("value"); a.add_argument("--why", default="")
    a.add_argument("--refresh", action="store_true",
                   help="re-cut a stale patch against the current code (3-way merge); code is left unchanged")
    a.set_defaults(fn=cmd_alt)

    f = sub.add_parser("flip", help="switch the code to a rejected option (a person's action)")
    f.add_argument("id"); f.add_argument("value")
    f.add_argument("--rule", required=True, help="new one-sentence rule that is now true")
    f.add_argument("--why", required=True); f.add_argument("--by", required=True)
    f.set_defaults(fn=cmd_flip)

    k = sub.add_parser("confirm", help="accept a decision as it stands (a person's action)")
    k.add_argument("id", nargs="*", default=[], help="decision id(s) (omit with --all / --impact)")
    k.add_argument("--all", action="store_true", help="confirm every decision")
    k.add_argument(
        "--impact", default="",
        help="confirm every decision with this impact (high/medium/low); used by HTML review confirm-all",
    )
    k.add_argument("--by", required=True)
    k.add_argument("--via", default="", help="agent that relayed the person's yes")
    k.add_argument("--note")
    k.set_defaults(fn=cmd_confirm)

    rej = sub.add_parser(
        "reject",
        help="record a pending flip note without changing code (person-owned)",
    )
    rej.add_argument("id", help="decision id")
    rej.add_argument("--by", required=True, help="person recording the reject")
    rej.add_argument("--note", required=True, help="why flip later")
    rej.set_defaults(fn=cmd_reject)

    w = sub.add_parser(
        "walk",
        help="agent walkthrough queue: unconfirmed decisions, high impact first",
    )
    _add_walk_filters(w)
    w.set_defaults(fn=cmd_walk)

    nxt = sub.add_parser(
        "next",
        help="one walkthrough decision at a time (same filters as walk)",
    )
    _add_walk_filters(nxt)
    nxt.set_defaults(fn=cmd_next)

    i = sub.add_parser("init", help="create decisions/ (+ optional AGENTS.md / skill / pre-commit)")
    i.add_argument("--force", action="store_true", help="overwrite existing scaffold files")
    i.add_argument("--with-agents", action="store_true", help="copy AGENTS.md into the project root")
    i.add_argument("--with-skill", action="store_true",
                   help="copy the portable Agent Skill into --skill-dir")
    i.add_argument("--skill-dir", default=".agents/skills",
                   help="skills folder in the project (default .agents/skills; "
                        "Claude Code reads .claude/skills)")
    i.add_argument("--with-pre-commit", action="store_true",
                   help="install templates/pre-commit-pdt-check as .git/hooks/pre-commit "
                        "(runs pdt check --gate)")
    i.set_defaults(fn=cmd_init)

    cap = sub.add_parser(
        "capture",
        help="append status=proposal records from a notes file of bullets",
    )
    cap.add_argument("notes", help="notes file with bullet decisions / ideas")
    cap.add_argument("--feature", default="decisions",
                     help="record file stem under decisions/ (default: decisions → decisions.toml)")
    cap.add_argument("--source", default="", help="source label stored in why")
    cap.add_argument("--decided-by", default="",
                     help="only when a person or agent was named; never inferred")
    cap.set_defaults(fn=cmd_capture)

    rend = sub.add_parser(
        "render",
        help="regenerate <!-- pdt:begin id=... --> blocks in Markdown",
    )
    rend.add_argument("paths", nargs="*", help="Markdown files (default: scan the project)")
    rend.set_defaults(fn=cmd_render)

    df = sub.add_parser("diff", help="list decision changes vs another branch")
    df.add_argument("--against", required=True, help="branch or git ref to compare")
    df.set_defaults(fn=cmd_diff)

    args = ap.parse_args(argv)
    return args.fn(args)
