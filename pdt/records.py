"""Write decision records back as TOML.

Feature files hold many nodes. `pdt flip` and `pdt alt` rewrite one decision
inside its feature file by regenerating that file from every sibling node.
"""

from __future__ import annotations

import json
from pathlib import Path

from .graph import Graph, Node, Sample

RULE_KEYS = (
    "id", "rule", "why", "explain", "decided_by", "impact", "tags",
    "status", "binding", "supersedes", "docs", "check", "test", "covers", "depends", "assumes",
)
ASSUMPTION_KEYS = ("id", "text", "check")
FLEXIBLE_KEYS = ("id", "rule", "why", "covers", "docs", "status")


def _val(v) -> str:
    if isinstance(v, list):
        return "[" + ", ".join(_val(x) for x in v) + "]"
    if isinstance(v, dict):
        if not v:
            return "{}"
        inner = ", ".join(f"{k} = {_val(val)}" for k, val in v.items())
        return "{ " + inner + " }"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int) and not isinstance(v, bool):
        return str(v)
    if isinstance(v, float):
        return str(v)
    return json.dumps(v, ensure_ascii=False)


def _dump_sample(s: Sample) -> str:
    """Inline TOML table for one review snippet."""
    parts = []
    if s.text:
        parts.append(f"text = {_val(s.text)}")
    if s.before:
        parts.append(f"before = {_val(s.before)}")
    if s.after:
        parts.append(f"after = {_val(s.after)}")
    if s.chosen:
        parts.append(f"chosen = {_val(s.chosen)}")
    if s.alt:
        parts.append(f"alt = {_val(s.alt)}")
    if s.lang:
        parts.append(f"lang = {_val(s.lang)}")
    return "{ " + ", ".join(parts) + " }"


def dump_node(node: Node) -> str:
    if node.kind == "assumption":
        lines = ["[[assumption]]"]
        for key in ASSUMPTION_KEYS:
            v = getattr(node, key)
            if key == "id" or v:
                lines.append(f"{key} = {_val(v)}")
        return "\n".join(lines) + "\n"

    if node.kind == "flexible":
        lines = ["[[flexible]]"]
        for key in FLEXIBLE_KEYS:
            v = getattr(node, key)
            if key == "rule" and not v:
                v = node.text
            if key == "id" or v:
                lines.append(f"{key} = {_val(v)}")
        return "\n".join(lines) + "\n"

    header = "[[constraint]]" if node.kind == "constraint" else "[[decision]]"
    example_header = "[[constraint.example]]" if node.kind == "constraint" else "[[decision.example]]"
    lines = [header]
    for key in RULE_KEYS:
        v = getattr(node, key)
        if key == "binding" and (not v or v == "decided"):
            continue
        if key == "id" or v:
            lines.append(f"{key} = {_val(v)}")
    if node.kind == "decision" and node.samples:
        lines.append("examples = [" + ", ".join(_dump_sample(s) for s in node.samples) + "]")
    if node.forbid:
        lines.append("forbid = [" + ", ".join(_dump_forbid(f) for f in node.forbid) + "]")
    # status/docs also apply to constraints; RULE_KEYS already dumps them when set
    for rej in node.rejected:
        lines += ["", "[[decision.rejected]]", f"value = {_val(rej.value)}"]
        if rej.why:
            lines.append(f"why = {_val(rej.why)}")
        if rej.patch:
            lines.append(f"patch = {_val(rej.patch)}")
        if rej.mutate:
            lines.append("mutate = " + _dump_mutate(rej.mutate))
        if rej.decided_by:
            lines.append(f"decided_by = {_val(rej.decided_by)}")
        if rej.forbid:
            lines.append("forbid = [" + ", ".join(_dump_forbid(f) for f in rej.forbid) + "]")
    for ex in node.examples:
        lines += ["", example_header]
        if ex.given:
            lines.append(f"given = {_val(ex.given)}")
        if ex.expect:
            lines.append(f"expect = {_val(ex.expect)}")
        if ex.error:
            lines.append(f"error = {_val(ex.error)}")
    return "\n".join(lines) + "\n"


def _dump_forbid(f) -> str:
    parts = [f"pattern = {_val(f.pattern)}"]
    if f.paths:
        parts.append(f"paths = {_val(f.paths)}")
    return "{ " + ", ".join(parts) + " }"


def _dump_one_mutate(m) -> str:
    return (
        "{ file = " + _val(m.file)
        + ", replace = " + _val(m.replace)
        + ", with = " + _val(m.with_)
        + " }"
    )


def _dump_mutate(items) -> str:
    if len(items) == 1:
        return _dump_one_mutate(items[0])
    return "[" + ", ".join(_dump_one_mutate(m) for m in items) + "]"


def dump_assert(a) -> str:
    lines = ["[[assert]]", f"id = {_val(a.id)}"]
    if a.why:
        lines.append(f"why = {_val(a.why)}")
    if a.left:
        lines.append(f"left = {_val(a.left)}")
    if a.right:
        lines.append(f"right = {_val(a.right)}")
    return "\n".join(lines) + "\n"


def dump_feature(nodes: list[Node], asserts: list | None = None) -> str:
    by_kind: dict[str, list[Node]] = {
        "assumption": [], "constraint": [], "decision": [], "flexible": [],
    }
    for n in nodes:
        by_kind.setdefault(n.kind, []).append(n)
    parts = []
    for kind in ("assumption", "constraint", "decision", "flexible"):
        for n in by_kind.get(kind, []):
            parts.append(dump_node(n).rstrip("\n"))
    for a in asserts or []:
        parts.append(dump_assert(a).rstrip("\n"))
    return "\n\n".join(parts) + "\n"


def write(g: Graph, node: Node) -> None:
    siblings = g.siblings(node)
    if node.id not in {n.id for n in siblings}:
        siblings = [*siblings, node]
        g.file_order.setdefault(node.path, []).append(node.id)
        g.nodes[node.id] = node
    g.nodes[node.id] = node
    ordered = [g.nodes[i] for i in g.file_order[node.path] if i in g.nodes]
    asserts = [a for a in getattr(g, "asserts", []) if a.path == node.path]
    node.path.write_text(dump_feature(ordered, asserts), encoding="utf-8", newline="\n")


def write_feature(path: Path, nodes: list[Node], asserts: list | None = None) -> None:
    path.write_text(dump_feature(nodes, asserts), encoding="utf-8", newline="\n")
