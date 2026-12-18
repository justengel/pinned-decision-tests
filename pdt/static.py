"""Read-only anti-drift checks that need no test runner.

Forbid patterns, cross-file asserts, uncovered watched files, and optional
doc linkage. All of these are plain file reads / text search.
"""

from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path

from .graph import DIR, Assertion, Forbid, Graph, Node
from .runner import git, project_files
from .runners import _glob_match

_HEADING = re.compile(r"^(#{1,6})\s+(.*)$")
_SKIP_PREFIXES = (f"{DIR}/", ".git/")


def _read_text(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def _json_get(data, dotted: str):
    cur = data
    if not dotted:
        return cur
    for part in dotted.split("."):
        if isinstance(cur, list):
            cur = cur[int(part)]
        elif isinstance(cur, dict):
            cur = cur[part]
        else:
            raise KeyError(dotted)
    return cur


def _toml_get(data, dotted: str):
    return _json_get(data, dotted)


def resolve_side(root: Path, side: dict):
    """Resolve a left/right assertion side to a comparable value.

    Supported keys: ``value``; ``file`` + optional ``json`` / ``toml`` / ``key``
    dotted path; ``file`` + ``contains`` (returns the file text for a contains check).
    """
    if not side:
        raise ValueError("empty assertion side")
    if "value" in side and not side.get("file"):
        return side["value"], "value"
    rel = str(side.get("file") or side.get("path") or "")
    if not rel:
        if "value" in side:
            return side["value"], "value"
        raise ValueError("assertion side needs file or value")
    path = root / rel
    if not path.is_file():
        raise FileNotFoundError(rel)
    text = path.read_text(encoding="utf-8-sig")
    if side.get("contains") is True or (side.get("contains") and "json" not in side and "toml" not in side and "key" not in side):
        return text, "text"
    dotted = str(side.get("json") or side.get("toml") or side.get("key") or "")
    suffix = path.suffix.lower()
    if side.get("json") or (dotted and suffix == ".json"):
        data = json.loads(text)
        return _json_get(data, dotted), "value"
    if side.get("toml") or side.get("key") or (dotted and suffix == ".toml"):
        data = tomllib.loads(text)
        return _toml_get(data, dotted), "value"
    if dotted:
        # Try JSON then TOML for unknown suffix.
        try:
            return _json_get(json.loads(text), dotted), "value"
        except (json.JSONDecodeError, KeyError, ValueError, TypeError):
            return _toml_get(tomllib.loads(text), dotted), "value"
    return text, "text"


def _norm(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return str(v)
    if v is None:
        return ""
    return " ".join(str(v).split())


def check_asserts(g: Graph) -> list[str]:
    fails: list[str] = []
    for a in g.asserts:
        try:
            left_v, left_kind = resolve_side(g.root, a.left)
            right_v, right_kind = resolve_side(g.root, a.right)
        except FileNotFoundError as e:
            fails.append(f"{a.id}: assert file missing: {e}")
            continue
        except (KeyError, ValueError, TypeError, json.JSONDecodeError, tomllib.TOMLDecodeError) as e:
            fails.append(f"{a.id}: assert could not resolve a value ({e})")
            continue
        contains = a.right.get("contains") if isinstance(a.right, dict) else None
        left_contains = a.left.get("contains") if isinstance(a.left, dict) else None
        if contains not in (None, False) or right_kind == "text" and a.right.get("contains") is not False:
            needle = left_v if contains is True or contains in (None, "") else contains
            hay = right_v if right_kind == "text" else str(right_v)
            if str(needle) not in str(hay):
                fails.append(f"{a.id}: {needle!r} not found in {a.right.get('file') or 'right-hand side'}")
            continue
        if left_contains not in (None, False) or left_kind == "text" and a.left.get("contains") is not False:
            needle = right_v if left_contains is True or left_contains in (None, "") else left_contains
            hay = left_v if left_kind == "text" else str(left_v)
            if str(needle) not in str(hay):
                fails.append(f"{a.id}: {needle!r} not found in {a.left.get('file') or 'left-hand side'}")
            continue
        if _norm(left_v) != _norm(right_v):
            fails.append(f"{a.id}: {left_v!r} != {right_v!r}")
    return fails


def _files_for_globs(root: Path, patterns: list[str]) -> list[str]:
    files = project_files(root)
    if not patterns:
        return files
    out = []
    for rel in files:
        if any(_glob_match(p, rel) or rel == p.replace("\\", "/") for p in patterns):
            out.append(rel)
    return out


def _forbid_hits(g: Graph, owner: str, rules: list[Forbid], default_paths: list[str]) -> list[str]:
    fails = []
    for rule in rules:
        if not rule.pattern:
            continue
        paths = rule.paths or default_paths
        for rel in _files_for_globs(g.root, paths):
            if rel.startswith(_SKIP_PREFIXES) or rel.split("/", 1)[0] == DIR:
                continue
            text = _read_text(g.root / rel)
            if text is None:
                continue
            if rule.pattern in text:
                fails.append(f"{owner}: forbid {rule.pattern!r} found in {rel}")
    return fails


def check_forbid(g: Graph, only: list[str] | None = None) -> list[str]:
    fails: list[str] = []
    for n in g.nodes.values():
        if n.kind not in ("decision", "constraint") or n.retired or getattr(n, "flexible", False):
            continue
        if only and n.id not in only:
            continue
        fails += _forbid_hits(g, n.id, n.forbid, n.covers)
        for rej in n.rejected:
            fails += _forbid_hits(g, f"{n.id}/{rej.value}", rej.forbid, n.covers)
    return fails


def _changed_files(g: Graph, base: str | None) -> list[str] | None:
    """Changed + untracked files vs base. None means 'consider every watched file'."""
    if not base:
        return None
    d = git(["diff", "--name-only", "--relative", base], g.root)
    u = git(["ls-files", "-o", "--exclude-standard"], g.root)
    names = []
    for line in (d.stdout + "\n" + u.stdout).splitlines():
        rel = line.strip().replace("\\", "/")
        if rel:
            names.append(rel)
    return names


def _is_covered(g: Graph, rel: str) -> bool:
    for n in g.nodes.values():
        if n.kind not in ("decision", "constraint", "flexible") or n.retired:
            continue
        for c in n.covers:
            c = c.replace("\\", "/")
            if c == rel or _glob_match(c, rel):
                return True
    return False


def check_uncovered(g: Graph, globs: list[str], base: str | None) -> list[str]:
    if not globs:
        return []
    watched = [
        rel for rel in project_files(g.root)
        if any(_glob_match(p, rel) or rel == p for p in globs)
        and not rel.startswith(_SKIP_PREFIXES)
        and rel.split("/", 1)[0] != DIR
    ]
    changed = _changed_files(g, base)
    if changed is not None:
        changed_set = set(changed)
        watched = [rel for rel in watched if rel in changed_set]
    fails = []
    for rel in watched:
        if not _is_covered(g, rel):
            fails.append(f"uncovered: {rel} matches watch list but no decision/constraint covers it")
    return fails


def _slug(text: str) -> str:
    s = re.sub(r"[^\w\s-]", "", text.strip().lower())
    return re.sub(r"[-\s]+", "-", s).strip("-")


def _headings(text: str) -> set[str]:
    found = set()
    for line in text.splitlines():
        m = _HEADING.match(line)
        if m:
            found.add(_slug(m.group(2)))
            found.add(m.group(2).strip().lower())
    return found


def check_docs(g: Graph) -> list[str]:
    fails: list[str] = []
    for n in g.nodes.values():
        if n.kind not in ("decision", "constraint"):
            continue
        for spec in n.docs:
            rel, _, frag = spec.partition("#")
            path = g.root / rel
            if not path.is_file():
                fails.append(f"{n.id}: docs {spec!r} — file missing")
                continue
            if not frag:
                continue
            text = _read_text(path) or ""
            heads = _headings(text)
            if _slug(frag) not in heads and frag.lower() not in heads:
                fails.append(f"{n.id}: docs {spec!r} — section not found")
    retired = [n for n in g.nodes.values() if n.retired]
    if not retired:
        return fails
    md_files = [
        rel for rel in project_files(g.root)
        if rel.endswith(".md") and not rel.startswith(_SKIP_PREFIXES)
    ]
    for rel in md_files:
        text = _read_text(g.root / rel) or ""
        for n in retired:
            if n.id in text:
                fails.append(f"{n.id}: retired id still mentioned in {rel}")
            # Distinctive multi-word rule snippet
            snippet = " ".join((n.rule or "").split())
            if len(snippet) >= 24 and snippet in text:
                fails.append(f"{n.id}: retired rule text still mentioned in {rel}")
    return fails


def collect_static(
    g: Graph,
    *,
    docs: bool = False,
    uncovered: list[str] | None = None,
    gate: bool = False,
    base: str | None = None,
    only: list[str] | None = None,
) -> tuple[list[str], list[str]]:
    fails: list[str] = []
    notes: list[str] = []
    fails += check_forbid(g, only=only)
    if not only:
        fails += check_asserts(g)
    globs = list(uncovered or [])
    for w in g.watch:
        if w not in globs:
            globs.append(w)
    # Uncovered + covers.missing are merge-gate concerns (request: fail the gate).
    if gate and globs and not only:
        fails += check_uncovered(g, globs, base)
    if docs:
        fails += check_docs(g)
    return fails, notes
