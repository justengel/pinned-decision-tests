"""Optional helpers for level-3 tests (pytest example injection).

Test invocation itself is config-driven via ``pdt.runners`` — there are no
built-in language runners here.
"""

from __future__ import annotations

from pathlib import Path

from pdt.runners import test_file
from .base import ExampleResult, PluginResult

__all__ = [
    "ExampleResult",
    "PluginResult",
    "invoke_test",
    "test_file",
]


def invoke_test(root: Path, test_ref: str, decision_id: str, timeout: int,
                runners=None, extra_requires=None, skip: str = "") -> PluginResult:
    """Preflight requirements, then run the matched config runner command.

    PLANNED = file not in the tree.
    BLOCKED = no matching runner, or a requirement missing.
    SKIPPED = skip condition matched.
    """
    from pdt.runners import preflight, run_test

    status = preflight(root, test_ref, runners or [], extra_requires, skip)
    if status.status == "planned":
        return PluginResult(False, [], status.reason, planned=True)
    if status.status == "blocked":
        return PluginResult(False, [], f"blocked: {status.reason}", blocked=True)
    if status.status == "skipped":
        return PluginResult(True, [], f"skipped: {status.reason}", skipped=True)

    ok, output = run_test(root, test_ref, decision_id, timeout, status)
    return PluginResult(ok, [], output)
