"""Load and evaluate [[decision.example]] rows."""

from __future__ import annotations

import json
import re
from dataclasses import asdict
from pathlib import Path

from .graph import Example, find_root, load

_CMP = re.compile(r"^(>=|<=|!=|>|<)\s*(.+)$")


def load_examples(root: Path, decision_id: str) -> list[Example]:
    g = load(root)
    n = g.nodes.get(decision_id)
    if n is None or n.kind != "decision":
        return []
    return list(n.examples)


def examples_json(root: Path, decision_id: str) -> str:
    return json.dumps([asdict(e) for e in load_examples(root, decision_id)])


def compare(actual, expect_value) -> tuple[bool, str]:
    """Compare one expect value to an actual. Supports >, >=, <, <=, != prefixes."""
    if isinstance(expect_value, str):
        m = _CMP.match(expect_value.strip())
        if m:
            op, rhs = m.group(1), m.group(2)
            try:
                rhs_n: object = json.loads(rhs)
            except json.JSONDecodeError:
                rhs_n = rhs
            try:
                ok = {
                    ">": actual > rhs_n,
                    ">=": actual >= rhs_n,
                    "<": actual < rhs_n,
                    "<=": actual <= rhs_n,
                    "!=": actual != rhs_n,
                }[op]
            except TypeError as e:
                return False, f"cannot compare {actual!r} {op} {rhs_n!r}: {e}"
            return ok, "" if ok else f"expected {actual!r} {op} {rhs_n!r}"
    if actual == expect_value:
        return True, ""
    return False, f"expected {expect_value!r}, got {actual!r}"


def assert_expect(actual: dict, expect: dict) -> None:
    """Raise AssertionError if actual does not satisfy expect."""
    for key, want in expect.items():
        if key not in actual:
            raise AssertionError(f"missing key {key!r} in actual {actual!r}")
        ok, msg = compare(actual[key], want)
        if not ok:
            raise AssertionError(f"{key}: {msg}")


def resolve_root(start: Path | None = None) -> Path:
    root = find_root(start or Path.cwd())
    if root is None:
        raise FileNotFoundError("No decisions/ folder found")
    return root
