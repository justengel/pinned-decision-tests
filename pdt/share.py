"""Locate bundled scaffold files (AGENTS.md, skill, pre-commit)."""

from __future__ import annotations

import sys
from pathlib import Path


def _share_candidates() -> list[Path]:
    """Search order: frozen extract dir, installed package data, source checkout."""
    found: list[Path] = []
    # PyInstaller onefile/onedir extracts (or unpacks) data under sys._MEIPASS.
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        base = Path(meipass)
        found.append(base / "pdt" / "share")
        found.append(base / "share")
    here = Path(__file__).resolve().parent
    found.append(here / "share")
    # Editable / source checkout: the wheel force-includes share at build time;
    # the git tree keeps one copy at the repo root next to pdt/.
    found.append(here.parent)
    return found


def share_dir() -> Path:
    """Directory that holds AGENTS.md, skills/, and templates/ for init copies."""
    for path in _share_candidates():
        if (path / "AGENTS.md").is_file():
            return path
    raise FileNotFoundError(
        "pdt share files not found (AGENTS.md). Reinstall from the git checkout "
        "or use a release binary that bundles pdt/share."
    )
