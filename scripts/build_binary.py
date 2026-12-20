"""Build a single-file standalone pdt binary with PyInstaller.

The runtime package stays stdlib-only. PyInstaller is a build-time tool:

    python -m pip install pyinstaller==6.22.3
    python scripts/build_binary.py
    python scripts/build_binary.py --name pdt-linux-x64
    python scripts/build_binary.py --name pdt-windows-x64.exe

Output lands in dist/. Default names: pdt-linux-x64 on Linux,
pdt-windows-x64.exe on Windows.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = ROOT / "packaging" / "pdt.spec"
DIST = ROOT / "dist"
SHARE_SOURCES = (
    ROOT / "AGENTS.md",
    ROOT / "skills" / "pinned-decisions" / "SKILL.md",
    ROOT / "templates" / "pre-commit-pdt-check",
)


def default_name() -> str:
    if sys.platform == "win32":
        return "pdt-windows-x64.exe"
    return "pdt-linux-x64"


def _require_share_sources() -> None:
    missing = [str(p.relative_to(ROOT)) for p in SHARE_SOURCES if not p.is_file()]
    if missing:
        raise SystemExit(f"missing share sources for the frozen binary: {', '.join(missing)}")


def build(name: str | None = None) -> Path:
    _require_share_sources()
    asset = name or default_name()
    stem = asset[:-4] if asset.lower().endswith(".exe") else asset
    env = os.environ.copy()
    env["PDT_BINARY_NAME"] = stem
    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm", "--clean",
        "--distpath", str(DIST),
        "--workpath", str(ROOT / "build" / "pyinstaller"),
        str(SPEC),
    ]
    print("+", " ".join(cmd), flush=True)
    subprocess.run(cmd, cwd=ROOT, env=env, check=True)
    built = DIST / (stem + (".exe" if sys.platform == "win32" else ""))
    dest = DIST / asset
    if built.resolve() != dest.resolve():
        if dest.exists():
            dest.unlink()
        shutil.move(str(built), str(dest))
    if sys.platform != "win32":
        dest.chmod(dest.stat().st_mode | 0o111)
    if not dest.is_file():
        raise SystemExit(f"PyInstaller did not produce {dest}")
    print(dest)
    return dest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--name",
        help="output filename under dist/ (default: pdt-linux-x64 or pdt-windows-x64.exe)",
    )
    args = parser.parse_args(argv)
    build(args.name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
