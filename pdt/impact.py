"""List docs and tests that still reference a decision/constraint id or key terms.

Used by ``pdt impact <id>`` and as a note from ``pdt check`` when a record
changed vs HEAD (or a given ref).
"""

from __future__ import annotations

import re
from pathlib import Path

from .graph import DIR, Graph
from .runner import changed_since, git, project_files


_SKIP_DIRS = {".git", "__pycache__", "node_modules", "target", ".venv", "dist"}
_TEXT_SUFFIXES = {
    ".md", ".txt", ".toml", ".py", ".rs", ".cs", ".js", ".ts",
    ".tsx", ".jsx", ".go", ".java", ".rb", ".yml", ".yaml", ".json", ".sh",
}


def _terms_for(g: Graph, node_id: str) -> list[str]:
    n = g.nodes[node_id]
    terms = [node_id]
    # Key words from the id (hyphen/underscore split), keep tokens length >= 4
    for part in re.split(r"[-_./]+", node_id):
        if len(part) >= 4 and part.lower() not in terms:
            terms.append(part)
    return terms


def find_references(g: Graph, node_id: str, *, exclude_self: bool = True) -> list[str]:
    """Return project-relative paths that mention the id or key terms."""
    if node_id not in g.nodes:
        return []
    terms = _terms_for(g, node_id)
    # Prefer whole-id matches; also scan for distinctive tokens
    id_pat = re.compile(re.escape(node_id))
    token_pats = [
        re.compile(r"\b" + re.escape(t) + r"\b", re.IGNORECASE)
        for t in terms if t != node_id and len(t) >= 5
    ]
    self_path = g.nodes[node_id].path.resolve()
    hits: list[str] = []
    for rel in project_files(g.root):
        path = g.root / rel
        if path.suffix.lower() not in _TEXT_SUFFIXES and path.name != "Makefile":
            continue
        if any(part in _SKIP_DIRS for part in Path(rel).parts):
            continue
        if exclude_self and path.resolve() == self_path:
            continue
        # Skip other feature files' pure id tables? Still list them if they depend.
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if id_pat.search(text) or any(p.search(text) for p in token_pats):
            hits.append(rel.replace("\\", "/"))
    return sorted(hits)


def impact_note(g: Graph, base: str | None = None) -> list[str]:
    """Notes for pdt check when decisions/constraints changed vs base/HEAD."""
    ref = base
    if not ref:
        # Default to HEAD when inside a git repo
        head = git(["rev-parse", "--verify", "HEAD"], g.root)
        if head.returncode != 0:
            return []
        ref = "HEAD"
    changed = changed_since(g, ref)
    # Also include constraints whose feature file changed
    d = git(["diff", "--name-only", "--relative", ref, "--", DIR], g.root)
    u = git(["ls-files", "-o", "--exclude-standard", "--", DIR], g.root)
    changed_files = {Path(line).name for line in (d.stdout + u.stdout).splitlines() if line}
    for n in g.of_kind("constraint"):
        if n.path.name in changed_files and n.id not in changed:
            # Compare dump if possible
            from .graph import parse_feature_bytes
            from . import records
            shown = git(["show", f"{ref}:{_repo_rel(g, n.path)}"], g.root)
            if shown.returncode != 0:
                changed.append(n.id)
            else:
                old = parse_feature_bytes(shown.stdout.encode("utf-8"), n.path).get(n.id)
                if old is None or records.dump_node(old) != records.dump_node(n):
                    changed.append(n.id)

    lines: list[str] = []
    for nid in changed:
        refs = find_references(g, nid)
        if refs:
            preview = ", ".join(refs[:8])
            more = f" (+{len(refs) - 8} more)" if len(refs) > 8 else ""
            lines.append(f"impact {nid}: still referenced in {preview}{more}")
        else:
            lines.append(f"impact {nid}: no other docs/tests reference this id")
    return lines


def _repo_rel(g: Graph, path: Path) -> str:
    prefix = git(["rev-parse", "--show-prefix"], g.root).stdout.strip()
    rel = path.relative_to(g.root).as_posix()
    return f"{prefix}{rel}" if prefix else rel
