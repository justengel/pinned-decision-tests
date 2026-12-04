"""Locate bundled scaffold files (AGENTS.md, skill, pre-commit)."""

from __future__ import annotations

from pathlib import Path


def share_dir() -> Path:
    """Directory that holds AGENTS.md, skills/, and templates/ for init copies."""
    bundled = Path(__file__).resolve().parent / "share"
    if (bundled / "AGENTS.md").is_file():
        return bundled
    # Editable / incomplete install: fall back to repo root next to pdt/.
    root = Path(__file__).resolve().parents[1]
    if (root / "AGENTS.md").is_file():
        return root
    raise FileNotFoundError(
        "pdt share files not found (AGENTS.md). Reinstall from the git checkout."
    )
