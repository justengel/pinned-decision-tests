"""Load the decision graph from <root>/decisions.toml and <root>/decisions/.

Default record file is decisions/decisions.toml (or a top-level decisions.toml).
Each *.toml (except config.toml) holds many nodes: [[assumption]],
[[constraint]] (alias [[boundary]]), [[decision]], and [[flexible]] (alias [[note]]).
Confirmations, staleness, depends, and the PR budget are per decision id.
Multi-file layouts remain supported.
"""

from __future__ import annotations

import hashlib
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

DIR = "decisions"
CONFIG = "config.toml"
LEDGER = "confirmed.jsonl"
PENDING = "pending-flips.jsonl"
DEFAULT_RECORDS = "decisions.toml"
# Load order; "boundary" is accepted as an alias for constraint when reading.
# "note" is an alias for non-blocking flexible prose.
KINDS = ("assumption", "constraint", "decision", "flexible")
KIND_ALIASES = {"boundary": "constraint", "note": "flexible"}
BINDINGS = ("decided", "flexible")

# Leading workaround text agents used before decided_by existed.
# Author runs to end of line, first sentence period, or spaced em/en dash —
# never a bare hyphen (those appear inside ids like P1-01).
_DECIDED_BY_WHY = re.compile(
    r"(?is)^\s*decided\s+by\s*:\s*(.+?)(?:\.\s+|\s+[\u2014\u2013]\s+|\n+|$)"
)
# "Visual Docs agent" / "Visual Docs agent (judgment call P1-01 …)" → agent:Visual Docs
_AGENT_AUTHOR_FORM = re.compile(
    r"(?is)^(?P<name>.+?)\s+agent(?:\s*\((?P<note>.*)\))?\s*$"
)


LIFECYCLE = ("proposal", "agent", "confirmed", "retired")


@dataclass
class Forbid:
    """Plain-text ban: ``pattern`` must not appear under ``paths`` globs."""
    pattern: str
    paths: list[str] = field(default_factory=list)


@dataclass
class Mutate:
    """Optional language-agnostic rejected-option edit (unique string replace)."""
    file: str
    replace: str
    with_: str = ""  # TOML key: ``with``


@dataclass
class Rejected:
    value: str
    why: str = ""
    patch: str = ""  # file name inside decisions/ (opt-in mutation proof)
    decided_by: str = ""  # optional; alias author when reading
    forbid: list[Forbid] = field(default_factory=list)
    mutate: list[Mutate] = field(default_factory=list)


@dataclass
class Assertion:
    """Cross-file constant check (no runner)."""
    id: str
    path: Path
    left: dict = field(default_factory=dict)
    right: dict = field(default_factory=dict)
    why: str = ""


@dataclass
class Example:
    """Executable pin example ([[decision.example]] with given/expect/error)."""
    given: dict
    expect: dict = field(default_factory=dict)
    error: str = ""


@dataclass
class Sample:
    """Human-facing review snippet from TOML ``examples`` (not an executable pin)."""
    text: str = ""
    before: str = ""
    after: str = ""
    chosen: str = ""
    alt: str = ""
    lang: str = ""

    def nonempty(self) -> bool:
        return bool(
            self.text.strip() or self.before.strip() or self.after.strip()
            or self.chosen.strip() or self.alt.strip()
        )


@dataclass
class Node:
    id: str
    kind: str
    path: Path                  # the feature file that holds this node
    text: str = ""              # assumption wording
    rule: str = ""              # decision/constraint: one sentence of what is true
    why: str = ""
    explain: str = ""           # 1–2 sentence plain-language summary for review
    check: str = ""             # level 2: shell command from project root
    test: str = ""              # level 3: runner-agnostic test target
    covers: list[str] = field(default_factory=list)
    depends: list[str] = field(default_factory=list)
    assumes: list[str] = field(default_factory=list)
    rejected: list[Rejected] = field(default_factory=list)
    examples: list[Example] = field(default_factory=list)  # [[decision.example]]
    samples: list[Sample] = field(default_factory=list)  # TOML examples = […]
    requires: list[str] = field(default_factory=list)  # optional per-test override
    skip: str = ""  # e.g. "platform:windows" → SKIPPED on that host
    decided_by: str = ""  # who chose; alias author when reading
    why_migrated: bool = False  # True when decided_by was lifted from why
    impact: str = ""  # optional: high / medium / low (walk + HTML sort)
    tags: list[str] = field(default_factory=list)  # optional review labels
    status: str = ""  # proposal | agent | confirmed | retired (empty = legacy)
    supersedes: list[str] = field(default_factory=list)
    docs: list[str] = field(default_factory=list)  # e.g. DESIGN.md#section
    forbid: list[Forbid] = field(default_factory=list)
    binding: str = "decided"  # decided | flexible (flexible never fails --gate)

    @property
    def retired(self) -> bool:
        return self.status == "retired"

    @property
    def proposal(self) -> bool:
        return self.status == "proposal"

    @property
    def flexible(self) -> bool:
        """Non-blocking prose / notes. Load-bearing decided items stay binding=decided."""
        return self.kind == "flexible" or self.binding == "flexible"

    @property
    def decided(self) -> bool:
        """Load-bearing decision or constraint (not retired, not flexible)."""
        return (
            self.kind in ("decision", "constraint")
            and not self.retired
            and not self.flexible
        )

    @property
    def level(self) -> int:
        if self.retired or self.proposal:
            return 1 if not (self.test or self.check) else (3 if self.test else 2)
        if self.test:
            return 3
        if self.check:
            return 2
        return 1

    @property
    def alts(self) -> list[Rejected]:
        return self.rejected

    @property
    def is_fork(self) -> bool:
        return self.kind == "decision"

    @property
    def author(self) -> str:
        """Canonical display author (decided_by)."""
        return self.decided_by

    def has_review_example(self) -> bool:
        """True when a human-facing or executable example exists for review."""
        return any(s.nonempty() for s in self.samples) or bool(self.examples)


@dataclass
class Problem:
    code: str
    node: str
    message: str
    fix: str


@dataclass
class Graph:
    root: Path
    nodes: dict[str, Node]
    problems: list[Problem]
    file_order: dict[Path, list[str]] = field(default_factory=dict)
    runners: list = field(default_factory=list)  # list[RunnerSpec]
    warnings: list[Problem] = field(default_factory=list)  # non-fatal
    budget: int = 5
    timeout: int = 300
    watch: list[str] = field(default_factory=list)  # globs for uncovered gate
    asserts: list[Assertion] = field(default_factory=list)

    @property
    def dir(self) -> Path:
        return self.root / DIR

    def of_kind(self, kind: str) -> list[Node]:
        return [n for n in self.nodes.values() if n.kind == kind]

    def siblings(self, node: Node) -> list[Node]:
        return [self.nodes[i] for i in self.file_order.get(node.path, []) if i in self.nodes]

    def dependents(self, node_id: str) -> list[str]:
        out: list[str] = []
        todo = [node_id]
        while todo:
            cur = todo.pop()
            for n in self.nodes.values():
                if cur in n.depends and n.id not in out:
                    out.append(n.id)
                    todo.append(n.id)
        return out

    def record_bytes(self, node: Node) -> bytes:
        from . import records
        return records.dump_node(node).encode("utf-8")

    def meaning_fingerprint(self, node_id: str) -> str:
        """Hash of normalized meaning (rule, why, rejected). Ignores whitespace.

        Constraints hash rule + why (no rejected rows). Decisions keep the
        historical rule/why/rejected fingerprint so existing ledgers still match.
        """
        node = self.nodes[node_id]
        h = hashlib.sha256()
        def norm(s: str) -> bytes:
            return " ".join(s.split()).encode("utf-8")
        h.update(norm(node.rule))
        h.update(b"\0")
        h.update(norm(node.why))
        for rej in node.rejected:
            h.update(b"\0")
            h.update(norm(rej.value))
            h.update(b"\0")
            h.update(norm(rej.why))
        return h.hexdigest()

    def content_hash(self, node_id: str, _seen: frozenset[str] = frozenset()) -> str:
        """Hash of record + patches + covered code + deps (for cover-staleness)."""
        node = self.nodes[node_id]
        h = hashlib.sha256()
        h.update(self.meaning_fingerprint(node_id).encode())
        for rej in node.rejected:
            if rej.patch:
                p = self.dir / rej.patch
                if p.exists():
                    h.update(p.read_bytes())
            for mut in rej.mutate:
                h.update(mut.file.encode())
                h.update(b"\0")
                h.update(mut.replace.encode())
                h.update(b"\0")
                h.update(mut.with_.encode())
        for rel in sorted(node.covers):
            p = self.root / rel
            h.update(rel.encode())
            h.update(p.read_bytes() if p.is_file() else b"<missing>")
        for parent in sorted(node.depends + node.assumes):
            if parent in self.nodes and parent not in _seen:
                h.update(self.content_hash(parent, _seen | {node_id}).encode())
        return h.hexdigest()


def find_root(start: Path) -> Path | None:
    for p in [start, *start.parents]:
        if (p / DIR).is_dir() or (p / DEFAULT_RECORDS).is_file():
            return p
    return None


def has_records(root: Path) -> bool:
    return (root / DIR).is_dir() or (root / DEFAULT_RECORDS).is_file()


def normalize_binding(raw: str) -> str:
    s = (raw or "").strip().lower().replace("_", "-")
    aliases = {
        "": "decided",
        "decided": "decided",
        "load-bearing": "decided",
        "loadbearing": "decided",
        "hard": "decided",
        "flexible": "flexible",
        "note": "flexible",
        "notes": "flexible",
        "non-blocking": "flexible",
        "nonblocking": "flexible",
        "advisory": "flexible",
    }
    return aliases.get(s, s)


def _norm_rel(rel: str) -> str:
    return rel.replace("\\", "/").lstrip("./")


def cover_matches(cover: str, rel: str) -> bool:
    """True when a covers path/glob matches a project-relative file."""
    cover = _norm_rel(cover)
    rel = _norm_rel(rel)
    if not cover or not rel:
        return False
    if cover == rel:
        return True
    from .runners import _glob_match
    if any(ch in cover for ch in "*?[]") and _glob_match(cover, rel):
        return True
    prefix = cover.rstrip("/") + "/"
    return rel.startswith(prefix)


def _str(data: dict, key: str) -> str:
    v = data.get(key, "")
    return v if isinstance(v, str) else str(v) if v is not None and v != "" else ""


def _list(data: dict, key: str) -> list[str]:
    v = data.get(key, [])
    return [str(x) for x in v] if isinstance(v, list) else [str(v)] if v else []


def _table(data: dict, key: str) -> dict:
    v = data.get(key, {})
    return dict(v) if isinstance(v, dict) else {}


def _examples(data: dict) -> list[Example]:
    """Executable ``[[decision.example]]`` rows (array of tables only)."""
    raw = data.get("example", [])
    if not isinstance(raw, list):
        return []
    out = []
    for e in raw:
        if not isinstance(e, dict):
            continue
        out.append(Example(given=_table(e, "given"), expect=_table(e, "expect"), error=_str(e, "error")))
    return out


def _sample_from(item) -> Sample | None:
    if isinstance(item, str):
        s = Sample(text=item.strip())
        return s if s.nonempty() else None
    if not isinstance(item, dict):
        return None
    s = Sample(
        text=_str(item, "text"),
        before=_str(item, "before"),
        after=_str(item, "after"),
        chosen=_str(item, "chosen") or _str(item, "pick") or _str(item, "chose"),
        alt=_str(item, "alt") or _str(item, "rejected") or _str(item, "alternative"),
        lang=_str(item, "lang") or _str(item, "language"),
    )
    return s if s.nonempty() else None


def _samples(data: dict) -> list[Sample]:
    """Human-facing review snippets from TOML ``examples`` (string or array).

    Distinct from ``[[decision.example]]`` (executable given/expect rows).
    A bare string ``example = "…"`` is accepted when no array-of-tables is used
    (TOML cannot mix a string ``example`` with ``[[decision.example]]``).
    """
    raw = data.get("examples", None)
    if raw is None:
        singular = data.get("example", None)
        if isinstance(singular, str):
            raw = singular
        else:
            return []
    if isinstance(raw, str):
        s = _sample_from(raw)
        return [s] if s else []
    if not isinstance(raw, list):
        return []
    out: list[Sample] = []
    for item in raw:
        s = _sample_from(item)
        if s:
            out.append(s)
    return out


def _author_field(data: dict) -> str:
    """Canonical decided_by; accept author as a read alias."""
    return (_str(data, "decided_by") or _str(data, "author")).strip()


def normalize_decided_by(who: str) -> tuple[str, str]:
    """Map legacy author text to canonical decided_by.

    Returns (decided_by, note_to_prepend_to_why).
    ``Visual Docs agent`` / ``Visual Docs agent (…note…)`` → ``agent:Visual Docs``.
    Already-canonical ``agent:…`` values are kept (whitespace trimmed).
    """
    s = (who or "").strip().rstrip(".,;:")
    if not s:
        return "", ""
    if s.lower().startswith("agent:"):
        return "agent:" + s.split(":", 1)[1].strip(), ""
    m = _AGENT_AUTHOR_FORM.match(s)
    if m:
        name = m.group("name").strip()
        note = (m.group("note") or "").strip()
        if name and not name.lower().startswith("agent"):
            extra = f"({note})" if note else ""
            return f"agent:{name}", extra
    return s, ""


def extract_decided_by_from_why(why: str) -> tuple[str, str, bool]:
    """Lift a leading 'Decided by: X' from why into decided_by.

    Author text stops at end of line, the first sentence period, or a spaced
    em/en dash — not at hyphens inside the line (e.g. P1-01). Agent-shaped
    names are normalized to ``agent:NAME``.

    Returns (decided_by, cleaned_why, migrated).
    """
    m = _DECIDED_BY_WHY.match(why or "")
    if not m:
        return "", why or "", False
    who, note = normalize_decided_by(m.group(1))
    rest = why[m.end():].lstrip()
    if note:
        rest = f"{note} {rest}".strip() if rest else note
    return who, rest, True


def is_agent_author(author: str) -> bool:
    """True when decided_by names an agent (agent:…, '… agent', etc.)."""
    s = (author or "").strip()
    if not s:
        return False
    lower = s.lower()
    if lower.startswith("agent:"):
        return True
    if lower.startswith("agent ") or lower.startswith("agent/"):
        return True
    if lower.endswith(" agent") or " agent " in lower:
        return True
    return False


def normalize_impact(raw: str) -> str:
    """Canonical impact label: high / medium / low, or empty if unset/unknown."""
    s = (raw or "").strip().lower()
    if s in ("high", "medium", "low"):
        return s
    if s in ("hi", "h"):
        return "high"
    if s in ("med", "mid", "m"):
        return "medium"
    if s in ("lo", "l"):
        return "low"
    return s  # preserve unknown custom values for display; HTML sorts them last


IMPACT_RANK = {"high": 0, "medium": 1, "low": 2, "": 3}


def _mutate_list(raw) -> list[Mutate]:
    if not raw:
        return []
    if isinstance(raw, dict):
        raw = [raw]
    if not isinstance(raw, list):
        return []
    out: list[Mutate] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        file = _str(item, "file") or _str(item, "path")
        replace = _str(item, "replace") or _str(item, "from")
        with_ = item.get("with", item.get("to", item.get("replacement", "")))
        with_s = with_ if isinstance(with_, str) else ("" if with_ is None else str(with_))
        if file and replace:
            out.append(Mutate(file=file.replace("\\", "/"), replace=replace, with_=with_s))
    return out


def _forbid_list(raw) -> list[Forbid]:
    if not raw:
        return []
    if isinstance(raw, dict):
        raw = [raw]
    if not isinstance(raw, list):
        return []
    out: list[Forbid] = []
    for item in raw:
        if isinstance(item, str):
            if item.strip():
                out.append(Forbid(item.strip(), []))
            continue
        if not isinstance(item, dict):
            continue
        pat = _str(item, "pattern") or _str(item, "text")
        if not pat:
            continue
        out.append(Forbid(pat, _list(item, "paths") or _list(item, "path")))
    return out


def normalize_status(raw: str) -> str:
    s = (raw or "").strip().lower()
    aliases = {
        "proposed": "proposal",
        "draft": "proposal",
        "agent-proposed": "agent",
        "agent_proposed": "agent",
        "retire": "retired",
        "tombstone": "retired",
    }
    s = aliases.get(s, s)
    return s if s in LIFECYCLE else s


def _rejected(data: dict) -> list[Rejected]:
    out = []
    for key in ("rejected", "alt"):
        for a in data.get(key, []):
            if not isinstance(a, dict):
                continue
            out.append(Rejected(
                _str(a, "value"), _str(a, "why"), _str(a, "patch"),
                decided_by=_author_field(a),
                forbid=_forbid_list(a.get("forbid")),
                mutate=_mutate_list(a.get("mutate")),
            ))
        if out:
            break
    return out


def _assert_from(data: dict, path: Path) -> Assertion | Problem:
    nid = _str(data, "id").strip()
    if not nid:
        return Problem("record.missing", path.stem, f"{path.name}: an [[assert]] has no id.",
                       'Add id = "..." to the [[assert]] table.')
    left = _table(data, "left")
    right = _table(data, "right")
    if not left or not right:
        # Compact form: file/json vs value or contains
        if data.get("file") or data.get("json") or data.get("toml") or data.get("key"):
            left = {
                k: data[k] for k in ("file", "json", "toml", "key", "path")
                if k in data
            }
        if "value" in data:
            right = {"value": data["value"]}
        elif data.get("contains") or data.get("in"):
            right = {
                "file": _str(data, "in") or _str(data, "doc") or _str(data, "contains_file"),
                "contains": data.get("contains") if not isinstance(data.get("contains"), bool) else "",
            }
            if not right.get("contains") and "value" not in data:
                right["contains"] = True
    return Assertion(id=nid, path=path, left=left, right=right, why=_str(data, "why"))


def _node_from(kind: str, data: dict, path: Path) -> Node | Problem:
    nid = _str(data, "id").strip()
    if not nid:
        return Problem("record.missing", path.stem, f"{path.name}: a [[{kind}]] has no id.",
                       f'Add id = "..." to the [[{kind}]] table.')
    if kind in ("decision", "constraint", "flexible"):
        req = _list(data, "requires")
        why = _str(data, "why")
        decided_by = _author_field(data)
        migrated = False
        if kind == "decision" and not decided_by:
            lifted, why, migrated = extract_decided_by_from_why(why)
            decided_by = lifted
        impact = normalize_impact(_str(data, "impact")) if kind == "decision" else ""
        tags = _list(data, "tags") if kind == "decision" else []
        rule = _str(data, "rule") or (_str(data, "text") if kind == "flexible" else "")
        binding = "flexible" if kind == "flexible" else normalize_binding(_str(data, "binding"))
        return Node(
            id=nid, kind=kind, path=path,
            rule=rule, why=why,
            text=_str(data, "text") if kind == "flexible" else "",
            explain=_str(data, "explain") if kind == "decision" else "",
            check=_str(data, "check"), test=_str(data, "test"),
            covers=_list(data, "covers"), depends=_list(data, "depends"), assumes=_list(data, "assumes"),
            rejected=_rejected(data) if kind == "decision" else [],
            examples=_examples(data),
            samples=_samples(data) if kind == "decision" else [],
            requires=req,
            skip=_str(data, "skip"),
            decided_by=decided_by,
            why_migrated=migrated,
            impact=impact,
            tags=tags,
            status=normalize_status(_str(data, "status")),
            supersedes=_list(data, "supersedes"),
            docs=_list(data, "docs"),
            forbid=_forbid_list(data.get("forbid")),
            binding=binding,
        )
    return Node(
        id=nid, kind=kind, path=path,
        text=_str(data, "text"), check=_str(data, "check"),
    )


def _legacy_hint(path: Path, data: dict) -> Problem | None:
    if "kind" in data and not any(k in data for k in ("decision", "assumption", "intent", "constraint", "boundary", "flexible", "note")):
        return Problem(
            "record.format", path.stem,
            f"{path.name}: one-node-per-file format.",
            "Move it into a feature file as [[decision]] with id, rule, and [[decision.rejected]]. See docs/design.md.",
        )
    if "intent" in data and not any(k in data for k in ("decision", "assumption", "constraint", "boundary", "flexible", "note")):
        return Problem(
            "record.format", path.stem,
            f"{path.name}: [[intent]] is removed in v2.",
            "Drop intents; put rules in [[decision]] or [[constraint]] tables. See docs/design.md.",
        )
    return None


def _iter_kind_entries(data: dict):
    """Yield (canonical_kind, entry) preserving feature-file kind aliases."""
    for raw in ("assumption", "constraint", "boundary", "decision", "flexible", "note"):
        kind = KIND_ALIASES.get(raw, raw)
        for entry in data.get(raw, []):
            yield kind, entry


def load(root: Path) -> Graph:
    d = root / DIR
    nodes: dict[str, Node] = {}
    problems: list[Problem] = []
    file_order: dict[Path, list[str]] = {}
    budget, timeout = 5, 300
    runners = []
    watch: list[str] = []
    cfg = d / CONFIG
    if cfg.exists():
        from .runners import parse_runners
        data = tomllib.loads(cfg.read_text(encoding="utf-8-sig"))
        budget = int(data.get("budget", budget))
        timeout = int(data.get("timeout", timeout))
        runners = parse_runners(data)
        raw_watch = data.get("watch", data.get("uncovered", []))
        if isinstance(raw_watch, str):
            watch = [raw_watch]
        elif isinstance(raw_watch, list):
            watch = [str(x) for x in raw_watch if str(x).strip()]

    asserts: list[Assertion] = []
    record_paths: list[Path] = []
    root_records = root / DEFAULT_RECORDS
    if root_records.is_file():
        record_paths.append(root_records)
    if d.is_dir():
        for path in sorted(d.glob("*.toml")):
            if path.name == CONFIG:
                continue
            record_paths.append(path)
    for path in record_paths:
        try:
            text = path.read_text(encoding="utf-8-sig")
            data = tomllib.loads(text) if text.strip() else {}
        except tomllib.TOMLDecodeError as e:
            problems.append(Problem("record.syntax", path.stem, f"{path.name}: {e}", "Fix the TOML. Do not guess past it."))
            continue
        if data.get("intent") and not any(data.get(k) for k in ("decision", "assumption", "constraint", "boundary")):
            problems.append(Problem(
                "record.format", path.stem,
                f"{path.name}: [[intent]] is removed in v2.",
                "Drop intents; group by feature file name. See docs/design.md.",
            ))
            continue
        legacy = _legacy_hint(path, data)
        if legacy and "kind" in data:
            problems.append(legacy)
            continue
        order: list[str] = []
        saw_any = False
        for kind, entry in _iter_kind_entries(data):
            saw_any = True
            if not isinstance(entry, dict):
                problems.append(Problem("record.syntax", path.stem,
                                        f"{path.name}: [[{kind}]] entry is not a table.",
                                        f"Use [[{kind}]] followed by key = value lines."))
                continue
            if kind == "decision" and any(k in entry for k in ("question", "chose", "intent")):
                problems.append(Problem(
                    "record.format", _str(entry, "id") or path.stem,
                    f"{path.name}: decision uses v1 fields (question/chose/intent).",
                    "Replace with rule = \"...\"; rename [[decision.alt]] to [[decision.rejected]]. See docs/design.md.",
                ))
                continue
            result = _node_from(kind, entry, path)
            if isinstance(result, Problem):
                problems.append(result)
                continue
            if result.id in nodes:
                problems.append(Problem(
                    "record.duplicate", result.id,
                    f"id {result.id!r} appears in {nodes[result.id].path.name} and {path.name}.",
                    "Give each record a unique id across decisions/.",
                ))
                continue
            nodes[result.id] = result
            order.append(result.id)
        for entry in data.get("assert", []) if isinstance(data.get("assert", []), list) else []:
            if not isinstance(entry, dict):
                problems.append(Problem("record.syntax", path.stem,
                                        f"{path.name}: [[assert]] entry is not a table.",
                                        "Use [[assert]] followed by key = value lines."))
                continue
            parsed = _assert_from(entry, path)
            if isinstance(parsed, Problem):
                problems.append(parsed)
                continue
            if any(a.id == parsed.id for a in asserts) or parsed.id in nodes:
                problems.append(Problem(
                    "record.duplicate", parsed.id,
                    f"id {parsed.id!r} appears more than once.",
                    "Give each record a unique id across decisions/.",
                ))
                continue
            asserts.append(parsed)
            saw_any = True
        if not order and not saw_any:
            problems.append(Problem(
                "record.empty", path.stem,
                f"{path.name}: no [[assumption]], [[constraint]], [[decision]], [[flexible]], or [[assert]] tables.",
                "Add nodes with id fields. Prefer one decisions.toml. See docs/design.md.",
            ))
        file_order[path] = order

    g = Graph(root, nodes, problems, file_order, runners=runners, budget=budget,
              timeout=timeout, watch=watch, asserts=asserts)
    _validate(g)
    return g


def _test_target_present(g: Graph, n: Node) -> bool:
    if not n.test:
        return False
    from .runners import test_file
    rel = test_file(n.test)
    if bool(rel) and (g.root / rel).is_file():
        return True
    for spec in g.runners:
        if spec.project and (g.root / spec.project / rel).is_file():
            return True
    return False


def _verification_runnable(g: Graph, n: Node) -> bool:
    """True when a level-2/3 check can actually run (not planned/blocked/skipped)."""
    if n.check:
        return True
    if not n.test:
        return False
    from .runners import preflight
    st = preflight(g.root, n.test, g.runners, n.requires, n.skip)
    return st.status == "ok"


def _validate(g: Graph) -> None:
    add = lambda code, nid, msg, fix: g.problems.append(Problem(code, nid, msg, fix))
    for n in g.nodes.values():
        if n.kind == "assumption" and not n.text:
            add("record.missing", n.id, "assumption has no text.", "Write the assumption in one sentence.")
        if n.kind == "flexible":
            if not (n.rule or n.text):
                add("record.missing", n.id, "flexible note has no rule or text.",
                    'Add rule = "A non-blocking note."')
            for rel in n.covers:
                if _covers_missing(g, rel):
                    add("covers.missing", n.id, f"covers {rel}, which does not exist.",
                        "Fix the path relative to the project root.")
            continue
        if n.kind not in ("decision", "constraint"):
            continue
        label = n.kind
        if n.binding and n.binding not in BINDINGS:
            add("record.binding", n.id, f"unknown binding {n.binding!r}.",
                "Use binding = decided | flexible.")
        if n.status and n.status not in LIFECYCLE:
            add("record.status", n.id, f"unknown status {n.status!r}.",
                "Use status = proposal | agent | confirmed | retired.")
        if not n.rule:
            add("record.missing", n.id, f"{label} has no rule.", 'Add rule = "One sentence of what is true."')
        if n.check and n.test:
            add("record.conflict", n.id, f"{label} has both check and test.",
                "Use check for bash (level 2) or test for a runner target (level 3), not both.")
        for dep in n.depends:
            parent = g.nodes.get(dep)
            if parent is None or parent.kind not in ("decision", "constraint"):
                add("ref.unknown", n.id, f"depends on {dep!r}, which is not a decision or constraint.",
                    "Name a decision or constraint id, or remove it.")
        for sid in n.supersedes:
            parent = g.nodes.get(sid)
            if parent is None or parent.kind not in ("decision", "constraint"):
                add("ref.unknown", n.id, f"supersedes {sid!r}, which is not a decision or constraint.",
                    "Name an existing id, or remove it from supersedes.")
            elif not parent.retired:
                add("supersedes.active", n.id,
                    f"supersedes {sid!r}, which is still active.",
                    f'Set status = "retired" on {sid} (keep the rule as a tombstone).')
        for a in n.assumes:
            if g.nodes.get(a, Node("", "", Path())).kind != "assumption":
                add("ref.unknown", n.id, f"assumes {a!r}, which is not an assumption.",
                    "Name an assumption id, or remove it.")
        if n.retired:
            continue
        if n.flexible:
            for rel in n.covers:
                if _covers_missing(g, rel):
                    add("covers.missing", n.id, f"covers {rel}, which does not exist.",
                        "Fix the path relative to the project root.")
            continue
        if n.kind == "decision":
            if not n.decided_by.strip() and not n.proposal:
                g.warnings.append(Problem(
                    "decision.no-author", n.id,
                    "decision has no decided_by / author.",
                    'Add decided_by = "agent:…" or decided_by = "<person>" '
                    "(alias: author). Agents: prefer agent:<name>.",
                ))
            if is_agent_author(n.decided_by) or n.status == "agent":
                if not n.explain.strip() and not n.proposal:
                    g.warnings.append(Problem(
                        "decision.no-explain", n.id,
                        "agent-proposed decision has no explain.",
                        'Add explain = "1–2 sentences of what changes for the person."',
                    ))
                if not n.has_review_example() and not n.proposal:
                    g.warnings.append(Problem(
                        "decision.no-example", n.id,
                        "agent-proposed decision has no example.",
                        'Add examples = [{ chosen = "…", alt = "…", lang = "…" }] '
                        "or [[decision.example]] given/expect rows.",
                    ))
            if not n.rejected:
                if n.proposal:
                    g.warnings.append(Problem(
                        "decision.proposal-incomplete", n.id,
                        "proposal names nothing it was chosen over.",
                        "Add [[decision.rejected]] before promoting this proposal.",
                    ))
                else:
                    add("decision.no-alternative", n.id, "decision names nothing it was chosen over.",
                        "Add a [[decision.rejected]] a sensible person could have picked, "
                        "or convert this to [[constraint]] if it is a plain fact / hard boundary.")
            elif all(
                (not rej.why.strip()) and rej.value.lower() in ("none", "n/a", "na", "-", "no alternative")
                for rej in n.rejected
            ):
                g.warnings.append(Problem(
                    "decision.suggest-constraint", n.id,
                    "rejected options look like placeholders, not a real fork.",
                    "Convert to [[constraint]] if this is a hard boundary with no sensible alternative.",
                ))
            for rej in n.rejected:
                if not rej.value:
                    add("record.missing", n.id, "a rejected option has no value.", 'Add value = "..."')
                # Patches and mutate are opt-in pin proofs. Default enforcement is
                # the unit test / check / forbid / assert on the chosen code.
                if rej.patch and not (g.dir / rej.patch).is_file():
                    add("rejected.no-patch", n.id, f"patch {rej.patch} is missing.",
                        "Restore the patch, or drop patch = and keep the rejected option as documentation.")
                for mut in rej.mutate:
                    if not mut.file or not mut.replace:
                        add("rejected.mutate", n.id,
                            f"rejected {rej.value!r} mutate needs file and replace.",
                            'Use mutate = { file = "…", replace = "…", with = "…" }.')
                    elif not (g.root / mut.file).is_file():
                        add("rejected.mutate", n.id,
                            f"mutate file {mut.file} is missing.",
                            "Fix the path relative to the project root.")
        for i, ex in enumerate(n.examples):
            if not ex.given and not ex.error and not ex.expect:
                add("example.empty", n.id, f"example {i} is empty.", "Add given/expect or error.")
        for rel in n.covers:
            if _covers_missing(g, rel):
                add("covers.missing", n.id, f"covers {rel}, which does not exist.",
                    "Fix the path relative to the project root.")
    for cycle in _cycles(g):
        add("depends.cycle", cycle[0], "depends forms a cycle: " + " -> ".join(cycle),
            "A decision cannot rest on itself.")


def _covers_missing(g: Graph, rel: str) -> bool:
    """True when a covers path/glob matches nothing on disk."""
    rel = rel.replace("\\", "/").lstrip("./")
    if any(ch in rel for ch in "*?[]"):
        from .runners import _glob_match
        from .runner import project_files
        return not any(_glob_match(rel, f) for f in project_files(g.root))
    return not (g.root / rel).exists()


def _cycles(g: Graph) -> list[list[str]]:
    out, state = [], {}

    def visit(nid: str, stack: list[str]) -> None:
        state[nid] = 1
        for dep in g.nodes[nid].depends:
            if dep not in g.nodes:
                continue
            if state.get(dep) == 1:
                out.append(stack[stack.index(dep):] + [dep])
            elif dep not in state:
                visit(dep, stack + [dep])
        state[nid] = 2

    for nid in g.nodes:
        if nid not in state:
            visit(nid, [nid])
    return out


def parse_feature_bytes(raw: bytes, path: Path) -> dict[str, Node]:
    try:
        text = raw.decode("utf-8-sig")
        data = tomllib.loads(text) if text.strip() else {}
    except (UnicodeDecodeError, tomllib.TOMLDecodeError):
        return {}
    if _legacy_hint(path, data) and "kind" in data:
        return {}
    out: dict[str, Node] = {}
    for kind, entry in _iter_kind_entries(data):
        if not isinstance(entry, dict):
            continue
        if kind == "decision" and any(k in entry for k in ("question", "chose", "intent")):
            continue
        result = _node_from(kind, entry, path)
        if isinstance(result, Node):
            out[result.id] = result
    return out
