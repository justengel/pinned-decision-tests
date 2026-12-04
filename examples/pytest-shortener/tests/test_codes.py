"""Level-3 decision test: examples come from decisions/codes.toml via the pdt pytest plugin."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import shortener
from pdt.examples import assert_expect


def test_short_codes_are_seven(pdt_example):
    given = pdt_example.given
    if pdt_example.error:
        try:
            shortener.code_for(given["url"])
            raise AssertionError(f"expected error containing {pdt_example.error!r}")
        except ValueError as e:
            assert pdt_example.error in str(e)
        return
    code = shortener.code_for(given["url"])
    assert_expect({"length": len(code)}, pdt_example.expect)
