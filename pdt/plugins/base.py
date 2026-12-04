"""Shared result types for level-3 verification."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class ExampleResult:
    index: int
    ok: bool
    detail: str = ""


@dataclass
class PluginResult:
    ok: bool
    examples: list[ExampleResult] = field(default_factory=list)
    output: str = ""
    planned: bool = False   # test file not written yet
    blocked: bool = False   # requirement missing or no matching runner
    skipped: bool = False   # honest skip (e.g. platform)
