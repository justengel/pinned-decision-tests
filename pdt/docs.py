"""Markdown linkage: regenerate pdt blocks and diff decisions across branches."""

from __future__ import annotations

import re
from pathlib import Path

from .graph import DEFAULT_RECORDS, DIR, Graph, Node, load, parse_feature_bytes
from .runner import git, project_files

BEGIN = re.compile(r"<!--\s*pdt:begin\s+id=([^\s]+)\s*-->")
END = re.compile(r"<!--\s*pdt:end\s*-->")


def render_block(n: Node) -> str:
    """Markdown body for one active decision or constraint."""
    kind = "Constraint" if n.kind == "constraint" else "Decision"
    lines = [f"**{kind} `{n.id}`.** {n.rule}"]
    if n.why:
        lines.append("")
        lines.append(n.why)
    if n.kind == "decision" and n.rejected:
        lines.append("")
        lines.append("Rejected:")
        for a in n.rejected:
            why = f" — {a.why}" if a.why else ""
            lines.append(f"- `{a.value}`{why}")
    if n.status:
        lines.append("")
        lines.append(f"Status: `{n.status}`")
    return "\n".join(lines).strip() + "\n"


def render_file(text: str, g: Graph) -> tuple[str, list[str]]:
    """Replace ``<!-- pdt:begin id=... --> ... <!-- pdt:end -->`` blocks."""
    notes: list[str] = []
    out: list[str] = []
    pos = 0
    while True:
        m = BEGIN.search(text, pos)
        if not m:
            out.append(text[pos:])
            break
        out.append(text[pos:m.end()])
        nid = m.group(1).strip().strip("\"'")
        end = END.search(text, m.end())
        if not end:
            notes.append(f"unclosed pdt block for {nid}")
            out.append(text[m.end():])
            break
        node = g.nodes.get(nid)
        out.append("\n")
        if node is None:
            body = f"_Unknown id `{nid}`._\n"
            notes.append(f"render: no record named {nid}")
        elif node.retired:
            body = f"_Retired `{nid}`._ {node.rule}\n"
            notes.append(f"render: {nid} is retired")
        elif node.kind not in ("decision", "constraint"):
            body = f"_`{nid}` is not a decision or constraint._\n"
        else:
            body = render_block(node)
        out.append(body)
        out.append(text[end.start():end.end()])
        pos = end.end()
    return "".join(out), notes


def render_docs(g: Graph, paths: list[str] | None = None) -> list[str]:
    notes: list[str] = []
    targets = paths or [
        rel for rel in project_files(g.root)
        if rel.endswith(".md") and not rel.startswith(f"{DIR}/")
    ]
    for rel in targets:
        path = g.root / rel
        if not path.is_file():
            notes.append(f"skip {rel} (missing)")
            continue
        old = path.read_text(encoding="utf-8")
        if "pdt:begin" not in old:
            continue
        new, file_notes = render_file(old, g)
        notes += [f"{rel}: {n}" for n in file_notes]
        if new != old:
            path.write_text(new, encoding="utf-8", newline="\n")
            notes.append(f"wrote {rel}")
        else:
            notes.append(f"unchanged {rel}")
    return notes


def _nodes_at(g: Graph, ref: str) -> dict[str, Node]:
    """Load decision/constraint nodes from feature files at a git ref."""
    listed = git(["ls-tree", "-r", "--name-only", ref, "--", DIR, DEFAULT_RECORDS], g.root)
    out: dict[str, Node] = {}
    if listed.returncode != 0:
        return out
    prefix = git(["rev-parse", "--show-prefix"], g.root).stdout.strip()
    for line in listed.stdout.splitlines():
        rel = line.strip()
        if not rel.endswith(".toml") or rel.endswith(f"{DIR}/config.toml") or rel.endswith("/config.toml"):
            continue
        spec = rel if not prefix else (rel if rel.startswith(prefix) else f"{prefix}{rel}")
        # ls-tree paths are repo-root relative; git show wants that.
        shown = git(["show", f"{ref}:{rel}"], g.root)
        if shown.returncode != 0:
            shown = git(["show", f"{ref}:{spec}"], g.root)
        if shown.returncode != 0:
            continue
        path = g.root / (rel[len(prefix):] if prefix and rel.startswith(prefix) else rel)
        out.update(parse_feature_bytes(shown.stdout.encode("utf-8"), path))
    return out


def diff_against(g: Graph, ref: str) -> list[str]:
    """Added / reworded / retired / conflicting decisions vs another branch."""
    old = _nodes_at(g, ref)
    lines: list[str] = []
    current_ids = {n.id for n in g.nodes.values() if n.kind in ("decision", "constraint")}
    old_ids = {i for i, n in old.items() if n.kind in ("decision", "constraint")}
    for nid in sorted(current_ids - old_ids):
        n = g.nodes[nid]
        kind = "retired" if n.retired else "added"
        lines.append(f"{kind}: {nid} — {n.rule}")
    for nid in sorted(old_ids - current_ids):
        n = old[nid]
        lines.append(f"removed: {nid} — {n.rule} (prefer status = retired over deleting)")
    for nid in sorted(current_ids & old_ids):
        now, prev = g.nodes[nid], old[nid]
        if now.kind not in ("decision", "constraint"):
            continue
        if now.retired and not prev.retired:
            lines.append(f"retired: {nid} — {now.rule}")
            continue
        if (now.rule.strip() != prev.rule.strip()
                or now.why.strip() != prev.why.strip()
                or [a.value for a in now.rejected] != [a.value for a in prev.rejected]):
            # Same id, different meaning on the two sides.
            if now.rule.strip() != prev.rule.strip():
                lines.append(f"reworded: {nid}")
                lines.append(f"  {ref}: {prev.rule}")
                lines.append(f"  HEAD:  {now.rule}")
            else:
                lines.append(f"changed: {nid} — {now.rule}")
        elif now.rule.strip() != prev.rule.strip():
            lines.append(f"reworded: {nid}")
        # Conflict: both sides reworded vs merge-base is nicer, but branch tip
        # comparison already flags differing rules as reworded/conflicting.
        if now.rule.strip() != prev.rule.strip() and now.why.strip() != prev.why.strip():
            lines.append(f"conflicting: {nid} differs in rule and why vs {ref}")
    return lines
