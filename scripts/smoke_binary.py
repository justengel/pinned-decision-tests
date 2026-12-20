"""Smoke-test a standalone pdt binary in an isolated temporary directory.

    python scripts/smoke_binary.py dist/pdt-linux-x64
    python scripts/smoke_binary.py dist/pdt-windows-x64.exe

Covers --help, init --with-agents --with-skill (and the pre-commit template),
summary, and check. The working directory is a fresh temp folder with no
repository checkout nearby.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def run(binary: Path, args: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    cmd = [str(binary), *args]
    print("+", " ".join(cmd), f"(cwd={cwd})", flush=True)
    return subprocess.run(
        cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace",
    )


def expect_ok(proc: subprocess.CompletedProcess[str], label: str) -> str:
    out = (proc.stdout or "") + (proc.stderr or "")
    if proc.returncode != 0:
        raise SystemExit(f"{label} failed ({proc.returncode}):\n{out}")
    return out


def smoke(binary: Path) -> None:
    binary = binary.resolve()
    if not binary.is_file():
        raise SystemExit(f"binary not found: {binary}")

    with tempfile.TemporaryDirectory(prefix="pdt-smoke-") as tmp:
        work = Path(tmp)
        local = work / binary.name
        shutil.copy2(binary, local)
        if os.name != "nt":
            local.chmod(local.stat().st_mode | 0o111)

        help_out = expect_ok(run(local, ["--help"], work), "pdt --help")
        if "pdt" not in help_out.lower() and "pinned decision" not in help_out.lower():
            raise SystemExit(f"pdt --help output looked unexpected:\n{help_out}")
        for needle in ("init", "summary", "check"):
            if needle not in help_out:
                raise SystemExit(f"pdt --help missing {needle!r}:\n{help_out}")

        project = work / "project"
        project.mkdir()
        init_out = expect_ok(
            run(local, ["init", "--with-agents", "--with-skill", "--with-pre-commit"], project),
            "pdt init --with-agents --with-skill",
        )
        if "missing source" in init_out:
            raise SystemExit(f"init could not find bundled share files:\n{init_out}")

        expected = [
            project / "decisions" / "config.toml",
            project / "decisions" / "decisions.toml",
            project / "AGENTS.md",
            project / ".agents" / "skills" / "pinned-decisions" / "SKILL.md",
            project / ".agents" / "skills" / "pinned-decisions" / "references" / "format.md",
            project / "pre-commit-pdt-check",
        ]
        missing = [str(p.relative_to(project)) for p in expected if not p.is_file()]
        if missing:
            raise SystemExit(f"init did not create: {', '.join(missing)}\n{init_out}")

        agents = (project / "AGENTS.md").read_text(encoding="utf-8")
        source_agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
        if agents != source_agents:
            raise SystemExit("init AGENTS.md does not match the bundled repo copy")
        skill = (project / ".agents" / "skills" / "pinned-decisions" / "SKILL.md").read_text(
            encoding="utf-8"
        )
        if "pinned-decisions" not in skill:
            raise SystemExit("init skill copy is missing the skill name")

        summary_out = expect_ok(run(local, ["summary"], project), "pdt summary")
        if "example-boundary" not in summary_out:
            raise SystemExit(f"pdt summary did not list the init scaffold:\n{summary_out}")

        check_out = expect_ok(run(local, ["check"], project), "pdt check")
        if "OK" not in check_out and "example-boundary" not in check_out:
            raise SystemExit(f"pdt check output looked unexpected:\n{check_out}")

    print("OK smoke", binary.name)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path, help="path to the standalone pdt binary")
    args = parser.parse_args(argv)
    smoke(args.binary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
