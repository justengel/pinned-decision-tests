"""Checks that have to pass before a change to this repository is merged.

Runs the unit tests, then `pdt check` on the todo-list, pytest-shortener, and
design-only examples. Those decisions are guessed until a person confirms
them, so this does not pass `--gate`. A product repository, after someone has
confirmed, uses
`pdt check --gate --base origin/main`.

GitHub Actions runs this script (.github/workflows/ci.yml).
"""

from __future__ import annotations

import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class Step:
    argv: tuple[str, ...]
    cwd: Path
    env: dict[str, str] | None = None


def steps(root: Path = ROOT) -> list[Step]:
    py = sys.executable
    env = os.environ.copy()
    env["PYTHONPATH"] = os.pathsep.join(p for p in (str(root), env.get("PYTHONPATH", "")) if p)
    return [
        Step((py, "-m", "unittest", "tests.test_pdt", "tests.test_pdt_060", "tests.test_pdt_070"), root),
        Step((py, "scripts/validate_skill.py"), root),
        Step((py, "-m", "pdt", "check"), root / "examples" / "todo-list", env),
        Step((py, "-m", "pdt", "check"), root / "examples" / "pytest-shortener", env),
        Step((py, "-m", "pdt", "check"), root / "examples" / "design-only", env),
    ]


def main() -> int:
    for step in steps():
        print("+", " ".join(step.argv), flush=True)
        result = subprocess.run(step.argv, cwd=step.cwd, env=step.env)
        if result.returncode != 0:
            return result.returncode
    return 0


if __name__ == "__main__":
    sys.exit(main())
