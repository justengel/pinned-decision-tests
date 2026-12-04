"""Validate the portable skill, share bundle, and AGENTS/template sync.

Exit 0 when:
- skills/pinned-decisions/SKILL.md has valid frontmatter; name matches folder
- relative links from the skill (and one-level references) resolve
- AGENTS.md == templates/AGENTS.md == pdt/share/AGENTS.md
- skills/ tree matches pdt/share/skills/
- templates/pre-commit matches share
- no engine-vendor string under skills/, templates/, pdt/ (except docs examples)
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL_DIR = ROOT / "skills" / "pinned-decisions"
SKILL = SKILL_DIR / "SKILL.md"
NEEDLE = "go" + "dot"


def fail(msg: str) -> None:
    print(f"FAIL: {msg}", file=sys.stderr)
    sys.exit(1)


def parse_frontmatter(text: str) -> dict[str, str]:
    if not text.startswith("---\n"):
        fail("SKILL.md must start with YAML frontmatter ---")
    end = text.find("\n---\n", 4)
    if end < 0:
        fail("SKILL.md frontmatter not closed")
    block = text[4:end]
    data: dict[str, str] = {}
    key = None
    acc: list[str] = []
    for line in block.splitlines():
        if line.startswith("  ") and key:
            acc.append(line.strip())
            data[key] = " ".join(acc).strip()
            continue
        if ":" in line and not line.startswith(" "):
            if key:
                data[key] = " ".join(acc).strip()
            k, _, v = line.partition(":")
            key = k.strip()
            acc = [v.strip().lstrip(">").strip()]
            if acc == ["-"]:
                acc = []
            data[key] = " ".join(acc).strip()
        elif key and line.strip().startswith("-"):
            # folded description continuation via YAML >-
            pass
    if key:
        data[key] = " ".join(x for x in acc if x).strip()
    # Re-parse simply for name/description (handle >- blocks)
    raw = {}
    m = re.search(r"^name:\s*(.+)$", block, re.M)
    if not m:
        fail("frontmatter missing name")
    raw["name"] = m.group(1).strip().strip("\"'")
    m = re.search(r"^description:\s*>-\s*\n((?:  .*\n?)+)", block, re.M)
    if m:
        raw["description"] = " ".join(l.strip() for l in m.group(1).splitlines())
    else:
        m = re.search(r"^description:\s*(.+)$", block, re.M)
        if not m:
            fail("frontmatter missing description")
        raw["description"] = m.group(1).strip().strip("\"'")
    return raw


def check_links(base: Path, text: str, label: str, *, within: Path) -> None:
    """Resolve relative links; portable skills must not depend on paths outside ``within``."""
    within = within.resolve()
    for m in re.finditer(r"\[[^\]]*\]\(([^)]+)\)", text):
        href = m.group(1)
        if href.startswith(("http://", "https://", "mailto:")):
            continue
        href = href.split("#", 1)[0]
        if not href:
            continue
        target = (base.parent / href).resolve()
        if not str(target).startswith(str(within) + os.sep) and target != within:
            # Allow mentioning repo-root files in prose without a relative link.
            fail(f"{label}: link leaves the skill package ({href} -> {target})")
        if not target.exists():
            fail(f"{label}: broken link {href} -> {target}")


def same_text(a: Path, b: Path) -> None:
    if a.read_text(encoding="utf-8") != b.read_text(encoding="utf-8"):
        fail(f"{a.relative_to(ROOT)} != {b.relative_to(ROOT)}")


def same_tree(a: Path, b: Path) -> None:
    if not a.is_dir() or not b.is_dir():
        fail(f"expected directories {a} and {b}")
    a_files = {p.relative_to(a).as_posix() for p in a.rglob("*") if p.is_file()}
    b_files = {p.relative_to(b).as_posix() for p in b.rglob("*") if p.is_file()}
    if a_files != b_files:
        fail(f"file set mismatch {a.relative_to(ROOT)} vs {b.relative_to(ROOT)}: "
             f"only_a={sorted(a_files - b_files)} only_b={sorted(b_files - a_files)}")
    for rel in sorted(a_files):
        if (a / rel).read_bytes() != (b / rel).read_bytes():
            fail(f"content mismatch {rel} under skills vs pdt/share/skills")


def no_vendor(paths: list[Path]) -> None:
    hits = []
    for base in paths:
        if not base.exists():
            continue
        for path in base.rglob("*"):
            if not path.is_file() or "__pycache__" in path.parts:
                continue
            if path.suffix not in {".py", ".md", ".toml", ".txt", ".sh"} and path.name not in (
                "pdt-check", "pre-commit-pdt-check",
            ):
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            if NEEDLE in text.lower():
                hits.append(str(path.relative_to(ROOT)))
    if hits:
        fail(f"engine-vendor string in: {hits}")


def main() -> int:
    if not SKILL.is_file():
        fail(f"missing {SKILL}")
    text = SKILL.read_text(encoding="utf-8")
    meta = parse_frontmatter(text)
    if meta["name"] != SKILL_DIR.name:
        fail(f"name {meta['name']!r} must match folder {SKILL_DIR.name!r}")
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", meta["name"]):
        fail(f"invalid skill name {meta['name']!r}")
    if not (1 <= len(meta["description"]) <= 1024):
        fail("description length out of range")
    body = text.split("\n---\n", 2)[-1]
    if body.count("\n") > 500:
        fail("SKILL.md body exceeds ~500 lines")
    check_links(SKILL, text, "SKILL.md", within=SKILL_DIR)
    for ref in (SKILL_DIR / "references").glob("*.md"):
        check_links(ref, ref.read_text(encoding="utf-8"), ref.name, within=SKILL_DIR)

    same_text(ROOT / "AGENTS.md", ROOT / "templates" / "AGENTS.md")
    same_text(ROOT / "AGENTS.md", ROOT / "pdt" / "share" / "AGENTS.md")
    same_tree(ROOT / "skills" / "pinned-decisions", ROOT / "pdt" / "share" / "skills" / "pinned-decisions")
    same_text(
        ROOT / "templates" / "pre-commit-pdt-check",
        ROOT / "pdt" / "share" / "templates" / "pre-commit-pdt-check",
    )

    no_vendor([
        ROOT / "skills", ROOT / "templates", ROOT / "pdt",
        ROOT / "scripts", ROOT / "contrib" / "cursor-hooks",
    ])
    print("OK skill + share + agents sync")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
