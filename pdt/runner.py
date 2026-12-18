"""Run the graph: checks, test plugins, pin proofs, assumptions, confirmation status."""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from . import ledger
from .graph import DIR, Graph


@dataclass
class Run:
    ok: bool
    output: str
    planned: bool = False
    blocked: bool = False
    skipped: bool = False


@dataclass
class DecisionResult:
    id: str
    check: str = "unchecked"            # pass | fail | unchecked | planned | blocked | skipped
    check_output: str = ""
    pins: dict[str, str] = field(default_factory=dict)  # rejected -> pinned | unpinned | no-apply | no-patch
    pin_output: dict[str, str] = field(default_factory=dict)
    review: str = "guessed"             # confirmed | guessed | agent-proposed | stale | n/a
    review_note: str = ""
    example_fails: list[str] = field(default_factory=list)
    flexible: bool = False
    pin_kind: dict[str, str] = field(default_factory=dict)  # rejected -> patch | mutate

    @property
    def pinned(self) -> bool:
        return bool(self.pins) and all(v == "pinned" for v in self.pins.values())

    @property
    def enforced(self) -> bool:
        return self.check == "pass" and (self.pinned or not self.pins)


@dataclass
class AssumptionResult:
    id: str
    status: str = "unchecked"           # holds | broken | unchecked
    output: str = ""


@dataclass
class Report:
    decisions: dict[str, DecisionResult]
    constraints: dict[str, DecisionResult]
    assumptions: dict[str, AssumptionResult]
    changed: list[str]
    budget: int
    impact_notes: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    extra_fails: list[str] = field(default_factory=list)
    extra_notes: list[str] = field(default_factory=list)

    def failures(self, gate: bool) -> list[str]:
        out = []
        for r in (*self.decisions.values(), *self.constraints.values()):
            if r.check in ("retired",) or r.flexible:
                continue
            if r.check == "fail":
                out.append(f"{r.id}: check fails")
            if gate and r.check == "planned":
                out.append(f"{r.id}: planned, needs a runnable test before gate")
            if gate and r.check == "blocked":
                out.append(f"{r.id}: blocked, requirement missing before gate")
            for alt, state in r.pins.items():
                if state == "unpinned":
                    out.append(f"{r.id}: unpinned, verification still passes with {alt!r}")
                elif state == "no-apply":
                    kind = r.pin_kind.get(alt, "patch")
                    if kind == "mutate":
                        out.append(f"{r.id}: the mutate for {alt!r} no longer applies uniquely")
                    else:
                        out.append(f"{r.id}: the patch for {alt!r} no longer applies; "
                                   f"run: pdt alt {r.id} {_shell_word(alt)} --refresh")
                elif state == "no-patch":
                    out.append(f"{r.id}: patch for {alt!r} is missing")
            for msg in r.example_fails:
                out.append(f"{r.id}: {msg}")
        for r in self.decisions.values():
            if r.check == "retired" or r.flexible:
                continue
            if gate and r.review != "confirmed":
                label = "agent-proposed" if r.review == "agent-proposed" else r.review
                out.append(f"{r.id}: {label}, needs a person to confirm or flip it")
        for r in self.constraints.values():
            if r.flexible:
                continue
            if gate and r.review in ("guessed", "agent-proposed", "stale"):
                out.append(f"{r.id}: {r.review}, needs a person to reconfirm the constraint")
        for a in self.assumptions.values():
            if a.status == "broken":
                out.append(f"{a.id}: assumption broken")
        if gate and len(self.changed) > self.budget:
            out.append(f"budget: {len(self.changed)} decisions changed, the budget is {self.budget}")
        out.extend(self.extra_fails)
        return out


def _shell_word(s: str) -> str:
    return s if s and all(c.isalnum() or c in "-_.:/=+" for c in s) else '"' + s.replace('"', '\\"') + '"'


def sh(cmd: str, cwd: Path, timeout: int) -> Run:
    try:
        p = subprocess.run(cmd, shell=True, cwd=cwd, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=timeout)
    except subprocess.TimeoutExpired:
        return Run(False, f"timed out after {timeout}s")
    return Run(p.returncode == 0, _tail((p.stdout or "") + (p.stderr or "")))


def _tail(text: str, n: int = 12) -> str:
    lines = [l for l in text.strip().splitlines() if l.strip()]
    return "\n".join(lines[-n:])


def git(args: list[str], cwd: Path, input: str | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", input=input)


def apply(root: Path, patch: Path, *extra: str) -> subprocess.CompletedProcess:
    prefix = git(["rev-parse", "--show-prefix"], root).stdout.strip()
    args = ["apply", "--whitespace=nowarn", *extra]
    if prefix:
        args.append(f"--directory={prefix.rstrip('/')}")
    return git([*args, str(patch)], root)


def project_files(root: Path) -> list[str]:
    p = git(["ls-files", "-co", "--exclude-standard", "-z"], root)
    if p.returncode == 0:
        return [f for f in p.stdout.split("\0") if f and (root / f).is_file()]
    skip = {".git", "__pycache__", "node_modules", "target", ".venv"}
    return [str(f.relative_to(root).as_posix()) for f in root.rglob("*")
            if f.is_file() and not skip & set(f.relative_to(root).parts)]


def _bytecode(rel: str) -> bool:
    path = Path(rel)
    return "__pycache__" in path.parts or path.suffix == ".pyc"


def copy_project(root: Path, dest: Path) -> None:
    for rel in project_files(root):
        if _bytecode(rel):
            continue
        target = dest / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(root / rel, target)


def verify(g: Graph, node, cwd: Path | None = None) -> Run:
    """Run level-2 check or level-3 test plugin for a decision/constraint."""
    work = cwd or g.root
    if node.test:
        from .plugins import invoke_test
        r = invoke_test(
            work, node.test, node.id, g.timeout,
            runners=g.runners, extra_requires=node.requires, skip=node.skip,
        )
        if r.planned:
            return Run(False, r.output, planned=True)
        if r.blocked:
            return Run(False, r.output, blocked=True)
        if r.skipped:
            return Run(True, r.output, skipped=True)
        detail = r.output
        if r.examples:
            failed = [e for e in r.examples if not e.ok]
            if failed:
                detail = (detail + "\n" + "; ".join(f"ex{e.index} fail" for e in failed)).strip()
        return Run(r.ok, detail)
    if node.check:
        return sh(node.check, work, g.timeout)
    return Run(True, "")  # words only


def pin_proof(g: Graph, node, patch: Path) -> tuple[str, str]:
    with tempfile.TemporaryDirectory(prefix="pdt-", ignore_cleanup_errors=True) as tmp:
        work = Path(tmp) / "p"
        work.mkdir()
        copy_project(g.root, work)
        applied = git(["apply", "--whitespace=nowarn", str(patch)], work)
        if applied.returncode != 0:
            return "no-apply", _tail(applied.stderr)
        r = verify(g, node, cwd=work)
        return ("unpinned" if r.ok else "pinned"), r.output


def apply_mutate(work: Path, mutates) -> tuple[bool, str]:
    """Apply unique string replacements. Fail if a replace matches 0 or >1 times."""
    for mut in mutates:
        rel = mut.file.replace("\\", "/")
        path = work / rel
        if not path.is_file():
            return False, f"mutate file missing: {rel}"
        text = path.read_text(encoding="utf-8")
        n = text.count(mut.replace)
        if n != 1:
            return False, (
                f"mutate replace matched {n} times in {rel} (need exactly 1): {mut.replace!r}"
            )
        path.write_text(text.replace(mut.replace, mut.with_, 1), encoding="utf-8", newline="\n")
    return True, ""


def mutate_proof(g: Graph, node, mutates) -> tuple[str, str]:
    with tempfile.TemporaryDirectory(prefix="pdt-", ignore_cleanup_errors=True) as tmp:
        work = Path(tmp) / "p"
        work.mkdir()
        copy_project(g.root, work)
        ok, detail = apply_mutate(work, mutates)
        if not ok:
            return "no-apply", detail
        r = verify(g, node, cwd=work)
        return ("unpinned" if r.ok else "pinned"), r.output or detail


def changed_since(g: Graph, base: str) -> list[str]:
    from .graph import parse_feature_bytes
    from . import records

    changed_names: set[str] = set()
    d = git(["diff", "--name-only", "--relative", base, "--", DIR], g.root)
    u = git(["ls-files", "-o", "--exclude-standard", "--", DIR], g.root)
    for line in (d.stdout + u.stdout).splitlines():
        changed_names.add(Path(line).name)

    out: list[str] = []
    for n in g.of_kind("decision"):
        if n.flexible:
            continue
        patch_hit = {a.patch for a in n.rejected if a.patch} & changed_names
        if patch_hit:
            out.append(n.id)
            continue
        if n.path.name not in changed_names:
            continue
        shown = git(["show", f"{base}:{_repo_rel(g, n.path)}"], g.root)
        if shown.returncode != 0:
            out.append(n.id)
            continue
        old_nodes = parse_feature_bytes(shown.stdout.encode("utf-8"), n.path)
        old = old_nodes.get(n.id)
        if old is None or records.dump_node(old) != records.dump_node(n):
            out.append(n.id)
    return out


def _repo_rel(g: Graph, path: Path) -> str:
    prefix = git(["rev-parse", "--show-prefix"], g.root).stdout.strip()
    rel = path.relative_to(g.root).as_posix()
    return f"{prefix}{rel}" if prefix else rel


def apply_review(g: Graph, n, confirmed, res: DecisionResult) -> None:
    """Fill review status from the ledger + meaning fingerprint. No tests."""
    if n.kind not in ("decision", "constraint"):
        res.review = "n/a"
        return
    from .graph import is_agent_author
    c = confirmed.get(n.id)
    if getattr(n, "retired", False) or getattr(n, "flexible", False):
        res.review = "n/a"
        return
    if n.kind == "constraint" and c is None:
        res.review = "n/a"
        return
    if c is None:
        if is_agent_author(n.decided_by) or getattr(n, "status", "") == "agent":
            res.review = "agent-proposed"
            res.review_note = f"by {n.decided_by}" if n.decided_by else ""
        else:
            res.review = "guessed"
            if n.decided_by:
                res.review_note = f"by {n.decided_by}"
    elif c.hash != g.meaning_fingerprint(n.id):
        if is_agent_author(n.decided_by) or getattr(n, "status", "") == "agent":
            res.review = "agent-proposed"
            res.review_note = "confirmation reset since last edit"
        else:
            res.review = "guessed"
            res.review_note = "confirmation reset since last edit"
    elif c.content and c.content != g.content_hash(n.id):
        moved = [d for d in n.depends if d in g.nodes
                 and (d not in confirmed
                      or confirmed[d].hash != g.meaning_fingerprint(d)
                      or (confirmed[d].content and confirmed[d].content != g.content_hash(d)))]
        res.review = "stale"
        res.review_note = (f"rests on {', '.join(moved)}, which changed" if moved
                           else f"record or covered code changed since {c.by} confirmed it")
    else:
        res.review, res.review_note = "confirmed", f"by {c.by} at {c.at}"
        if c.via:
            res.review_note += f" via {c.via}"


def _verify_node(g: Graph, n, confirmed, pins: bool) -> DecisionResult:
    res = DecisionResult(n.id)
    res.flexible = bool(getattr(n, "flexible", False))
    if getattr(n, "retired", False):
        res.check = "retired"
        apply_review(g, n, confirmed, res)
        return res
    if res.flexible:
        res.check = "unchecked"
        apply_review(g, n, confirmed, res)
        return res
    if getattr(n, "proposal", False) and n.level == 1:
        res.check = "unchecked"
        apply_review(g, n, confirmed, res)
        return res
    if n.level == 1:
        res.check = "unchecked"
    else:
        r = verify(g, n)
        if r.planned:
            res.check = "planned"
        elif r.blocked:
            res.check = "blocked"
        elif r.skipped:
            res.check = "skipped"
        else:
            res.check = "pass" if r.ok else "fail"
        res.check_output = r.output
        for rej in n.rejected:
            if rej.mutate:
                res.pin_kind[rej.value] = "mutate"
                if pins and res.check == "pass":
                    res.pins[rej.value], res.pin_output[rej.value] = mutate_proof(g, n, rej.mutate)
                continue
            if not rej.patch:
                # Default: unit test / check / forbid / assert hold the choice.
                # A named patch is opt-in mutation proof, never required.
                continue
            res.pin_kind[rej.value] = "patch"
            patch = g.dir / rej.patch
            if not patch.is_file():
                res.pins[rej.value] = "no-patch"
            elif pins and res.check == "pass":
                res.pins[rej.value], res.pin_output[rej.value] = pin_proof(g, n, patch)
    apply_review(g, n, confirmed, res)
    return res


def run(
    g: Graph,
    only: list[str] | None = None,
    base: str | None = None,
    pins: bool = True,
    *,
    docs: bool = False,
    uncovered: list[str] | None = None,
    gate: bool = False,
) -> Report:
    confirmed = ledger.read(g)
    assumptions: dict[str, AssumptionResult] = {}
    for a in g.of_kind("assumption"):
        res = AssumptionResult(a.id)
        if a.check:
            r = sh(a.check, g.root, g.timeout)
            res.status, res.output = ("holds" if r.ok else "broken"), r.output
        assumptions[a.id] = res

    decisions: dict[str, DecisionResult] = {}
    for n in g.of_kind("decision"):
        if only and n.id not in only:
            continue
        decisions[n.id] = _verify_node(g, n, confirmed, pins)

    constraints: dict[str, DecisionResult] = {}
    for n in g.of_kind("constraint"):
        if only and n.id not in only:
            continue
        constraints[n.id] = _verify_node(g, n, confirmed, pins=False)
    for n in g.of_kind("flexible"):
        if only and n.id not in only:
            continue
        constraints[n.id] = _verify_node(g, n, confirmed, pins=False)

    changed = changed_since(g, base) if base else []
    from .impact import impact_note
    impact_notes = impact_note(g, base)
    if only:
        impact_notes = [
            note for note in impact_notes
            if any(note.startswith(f"impact {nid}:") for nid in only)
        ]

    warnings = [
        f"WARN {w.code}  {w.node}: {w.message} — {w.fix}"
        for w in g.warnings
    ]
    extra_fails = list(ledger.inspect(g, confirmed))
    extra_notes: list[str] = []
    from .static import collect_static
    static_fails, static_notes = collect_static(
        g, docs=docs, uncovered=uncovered, gate=gate, base=base, only=only,
    )
    extra_fails.extend(static_fails)
    extra_notes.extend(static_notes)
    return Report(decisions, constraints, assumptions, changed, g.budget,
                  impact_notes=impact_notes, warnings=warnings,
                  extra_fails=extra_fails, extra_notes=extra_notes)


def review_only(g: Graph) -> Report:
    """Ledger/fingerprint review status with no checks, tests, or pin proofs.

    Used by ``pdt brief`` (and other read-only listings) so a hung or slow
    suite cannot block a person from seeing open decisions.
    """
    confirmed = ledger.read(g, rewrite=False)
    decisions: dict[str, DecisionResult] = {}
    for n in g.of_kind("decision"):
        res = DecisionResult(n.id, check="unchecked")
        apply_review(g, n, confirmed, res)
        decisions[n.id] = res
    constraints: dict[str, DecisionResult] = {}
    for n in (*g.of_kind("constraint"), *g.of_kind("flexible")):
        res = DecisionResult(n.id, check="unchecked")
        res.flexible = bool(getattr(n, "flexible", False))
        apply_review(g, n, confirmed, res)
        constraints[n.id] = res
    for n in g.of_kind("decision"):
        if n.id in decisions:
            decisions[n.id].flexible = bool(n.flexible)
    return Report(decisions, constraints, {}, [], g.budget)
