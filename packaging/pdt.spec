# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for a single-file pdt binary.

Build from the repo root:

    python scripts/build_binary.py

Share files (AGENTS.md, skills/, templates/) are not stored under pdt/ in git;
the wheel copies them at package-build time. This spec bundles the same
repo-root copies into pdt/share inside the frozen extract directory so
pdt.share.share_dir() can find them via sys._MEIPASS.
"""

from __future__ import annotations

import os
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

ROOT = Path(SPECPATH).resolve().parent
ENTRY = ROOT / "packaging" / "pdt_entry.py"
NAME = os.environ.get("PDT_BINARY_NAME", "pdt")

datas = [
    (str(ROOT / "AGENTS.md"), "pdt/share"),
    (str(ROOT / "skills" / "pinned-decisions"), "pdt/share/skills/pinned-decisions"),
    (str(ROOT / "templates"), "pdt/share/templates"),
]

a = Analysis(
    [str(ENTRY)],
    pathex=[str(ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=collect_submodules("pdt"),
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name=NAME,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
