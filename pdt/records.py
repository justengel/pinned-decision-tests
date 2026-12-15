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
    "check", "test", "covers", "depends", "assumes",
)
ASSUMPTION_KEYS = ("id", "text", "check")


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

    header = "[[constraint]]" if node.kind == "constraint" else "[[decision]]"
    example_header = "[[constraint.example]]" if node.kind == "constraint" else "[[decision.example]]"
    lines = [header]
    for key in RULE_KEYS:
        v = getattr(node, key)
        if key == "id" or v:
            lines.append(f"{key} = {_val(v)}")
    if node.kind == "decision" and node.samples:
        lines.append("examples = [" + ", ".join(_dump_sample(s) for s in node.samples) + "]")
    for rej in node.rejected:
        lines += ["", "[[decision.rejected]]", f"value = {_val(rej.value)}"]
        if rej.why:
            lines.append(f"why = {_val(rej.why)}")
        if rej.patch:
            lines.append(f"patch = {_val(rej.patch)}")
        if rej.decided_by:
            lines.append(f"decided_by = {_val(rej.decided_by)}")
    for ex in node.examples:
        lines += ["", example_header]
        if ex.given:
            lines.append(f"given = {_val(ex.given)}")
        if ex.expect:
            lines.append(f"expect = {_val(ex.expect)}")
        if ex.error:
            lines.append(f"error = {_val(ex.error)}")
    return "\n".join(lines) + "\n"


def dump_feature(nodes: list[Node]) -> str:
    by_kind: dict[str, list[Node]] = {"assumption": [], "constraint": [], "decision": []}
    for n in nodes:
        by_kind.setdefault(n.kind, []).append(n)
    parts = []
    for kind in ("assumption", "constraint", "decision"):
        for n in by_kind.get(kind, []):
            parts.append(dump_node(n).rstrip("\n"))
    return "\n\n".join(parts) + "\n"


def write(g: Graph, node: Node) -> None:
    siblings = g.siblings(node)
    if node.id not in {n.id for n in siblings}:
        siblings = [*siblings, node]
        g.file_order.setdefault(node.path, []).append(node.id)
        g.nodes[node.id] = node
    g.nodes[node.id] = node
    ordered = [g.nodes[i] for i in g.file_order[node.path] if i in g.nodes]
    node.path.write_text(dump_feature(ordered), encoding="utf-8", newline="\n")


def write_feature(path: Path, nodes: list[Node]) -> None:
    path.write_text(dump_feature(nodes), encoding="utf-8", newline="\n")
