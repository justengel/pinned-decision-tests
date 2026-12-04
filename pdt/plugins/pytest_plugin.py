"""pytest hooks: parametrize a test with [[decision.example]] rows.

Projects load this via their runner command, for example:

  command = "{bin} {ref} -p pdt.plugins.pytest_plugin -q --tb=line"
  bin = "pytest"

pdt sets PDT_ROOT / PDT_DECISION before invoking the command.
"""

from __future__ import annotations

import json
import os
from pathlib import Path


def pytest_configure(config):
    config.addinivalue_line("markers", "pdt_decision: test driven by a pinned decision's examples")


def pytest_generate_tests(metafunc):
    if "pdt_example" not in metafunc.fixturenames:
        return
    root = Path(os.environ.get("PDT_ROOT") or metafunc.config.rootpath)
    decision = os.environ.get("PDT_DECISION", "")
    if not decision:
        metafunc.parametrize("pdt_example", [None], ids=["no-decision"])
        return
    from pdt.examples import load_examples
    examples = load_examples(root, decision)
    if not examples:
        metafunc.parametrize("pdt_example", [None], ids=["no-examples"])
        return
    metafunc.parametrize(
        "pdt_example",
        examples,
        ids=[f"ex{i}" for i in range(len(examples))],
    )


def pytest_sessionfinish(session, exitstatus):
    results = getattr(session.config, "_pdt_example_results", None)
    if results is not None:
        print("PDT_EXAMPLE_RESULTS:" + json.dumps(results))


try:
    import pytest
except ImportError:
    pytest = None  # type: ignore

if pytest is not None:

    @pytest.fixture
    def pdt_example(request):
        ex = request.param
        if ex is None:
            pytest.skip("no PDT_DECISION examples")
        return ex

    @pytest.hookimpl(hookwrapper=True)
    def pytest_runtest_makereport(item, call):
        outcome = yield
        report = outcome.get_result()
        if report.when != "call" or "pdt_example" not in item.fixturenames:
            return
        config = item.config
        if not hasattr(config, "_pdt_example_results"):
            config._pdt_example_results = []
        idx = 0
        if item.callspec and item.callspec.id.startswith("ex"):
            try:
                idx = int(item.callspec.id[2:])
            except ValueError:
                idx = len(config._pdt_example_results)
        config._pdt_example_results.append({
            "index": idx,
            "ok": report.passed,
            "detail": str(report.longrepr) if report.failed else "",
        })
