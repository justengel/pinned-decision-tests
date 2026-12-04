"""Validate the portable skill (Agent Skills layout).

Exit 0 when:
- skills/pinned-decisions/SKILL.md has valid frontmatter; name matches folder
- relative links from the skill (and one-level references) resolve inside it
- the files the wheel bundles for `pdt init` exist (see pyproject.toml)

There is one copy of each file: the wheel bundles the repo-root files at build
time, so nothing can drift.
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL_DIR = ROOT / "skills" / "pinned-decisions"
SKILL = SKILL_DIR / "SKILL.md"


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

    for rel in ("AGENTS.md", "templates/pre-commit-pdt-check"):
        if not (ROOT / rel).is_file():
            fail(f"missing {rel} (bundled into the wheel for pdt init)")
    print("OK skill")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
