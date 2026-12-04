"""Write dist/pdt.pyz, the runner as one file.

Run it with Python: `python dist/pdt.pyz check`. The archive still needs
Python and git on the machine. It is not a native executable. A native build
would be one file per operating system, and this repository has no host that
publishes those.
"""

from __future__ import annotations

import shutil
import sys
import tempfile
import zipapp
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / "dist" / "pdt.pyz"


def _copy_pkg(src: Path, dest: Path) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    for path in src.rglob("*"):
        if path.name == "__pycache__" or "__pycache__" in path.parts:
            continue
        rel = path.relative_to(src)
        target = dest / rel
        if path.is_dir():
            target.mkdir(parents=True, exist_ok=True)
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, target)


def build(dest: Path = DEST) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        app = Path(tmp) / "app"
        _copy_pkg(ROOT / "pdt", app / "pdt")
        (app / "__main__.py").write_text(
            "import sys\nfrom pdt.cli import main\nsys.exit(main())\n",
            encoding="utf-8",
            newline="\n",
        )
        zipapp.create_archive(app, dest, compressed=True)


def main() -> int:
    build()
    print(DEST)
    return 0


if __name__ == "__main__":
    sys.exit(main())
