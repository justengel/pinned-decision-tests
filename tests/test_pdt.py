"""End-to-end tests: build a tiny git project, write decision records, run pdt."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
HOOK = ROOT / "contrib" / "cursor-hooks" / "unrecorded_decision.py"
SESSION = ROOT / "contrib" / "cursor-hooks" / "session_decisions.py"
PERSON = ROOT / "contrib" / "cursor-hooks" / "person_only.py"

from pdt.cli import main  # noqa: E402
from pdt.examples import assert_expect, compare  # noqa: E402
from pdt.graph import load  # noqa: E402
from pdt.runner import copy_project, run  # noqa: E402
from pdt.runners import interpret_result, match_runner, preflight  # noqa: E402
from pdt.runners import RunnerSpec  # noqa: E402

PY = sys.executable

TASKS = """PAGE = 10
ON_DUP = "keep_higher"


def page(rows):
    return rows[:PAGE]


def merge(old, new):
    if ON_DUP == "keep_higher":
        return new if new > old else old
    return old
"""


def q(s: str) -> str:
    return json.dumps(s)


def py(code: str) -> str:
    return f'"{PY}" -c "{code}"'


class Project:
    def __init__(self, tmp: Path, sub: str = ""):
        self.root = tmp / sub if sub else tmp
        self.root.mkdir(parents=True, exist_ok=True)
        subprocess.run(["git", "init", "-q"], cwd=tmp, check=True)
        self.git("config", "user.email", "t@example.com")
        self.git("config", "user.name", "t")
        self.git("config", "core.autocrlf", "false")
        self.write("tasks.py", TASKS)
        (self.root / "decisions").mkdir(parents=True, exist_ok=True)
        self.write("decisions/config.toml", "budget = 1\ntimeout = 60\n")
        self.write(
            "decisions/listing.toml",
            '[[assumption]]\nid = "screen-rows"\ntext = "Output is read on a short screen."\n',
        )

    def git(self, *args: str) -> str:
        return subprocess.run(["git", *args], cwd=self.root, capture_output=True, text=True, check=True).stdout

    def write(self, rel: str, text: str) -> None:
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8", newline="\n")

    def commit(self, msg: str = "c") -> None:
        self.git("add", "-A")
        self.git("commit", "-q", "-m", msg)

    def decision(
        self,
        name: str,
        check: str = "",
        test: str = "",
        rule: str = "A list page shows 10 tasks.",
        why: str = "fits a short screen",
        rejected: tuple[tuple[str, str], ...] = (("25", "too long for a short screen"),),
        depends: list[str] | None = None,
        feature: str = "listing",
    ) -> None:
        path = self.root / "decisions" / f"{feature}.toml"
        body = [
            "[[decision]]", f"id = {q(name)}", f"rule = {q(rule)}", f"why = {q(why)}",
            'covers = ["tasks.py"]',
        ]
        if check:
            body.append(f"check = {q(check)}")
        if test:
            body.append(f"test = {q(test)}")
        if depends:
            body.append(f"depends = [{', '.join(q(d) for d in depends)}]")
        for value, rej_why in rejected:
            body += ["", "[[decision.rejected]]", f"value = {q(value)}", f"why = {q(rej_why)}"]
        chunk = "\n".join(body) + "\n"
        if path.exists():
            prev = path.read_text(encoding="utf-8").rstrip("\n")
            path.write_text(prev + "\n\n" + chunk, encoding="utf-8", newline="\n")
        else:
            path.write_text(chunk, encoding="utf-8", newline="\n")

    def edit(self, old: str, new: str, rel: str = "tasks.py") -> None:
        p = self.root / rel
        p.write_text(p.read_text(encoding="utf-8").replace(old, new), encoding="utf-8", newline="\n")

    def pdt(self, *args: str) -> tuple[int, str]:
        buf = io.BytesIO()
        wrapper = io.TextIOWrapper(buf, encoding="utf-8")
        with contextlib.redirect_stdout(wrapper):
            code = main(["--root", str(self.root), *args])
        wrapper.flush()
        return code, buf.getvalue().decode("utf-8")


PAGE_HOLDS_10 = py("import tasks; assert len(tasks.page(list(range(30)))) == 10")
PAGE_VACUOUS = py("import tasks; assert len(tasks.page(list(range(5)))) == 5")


def run_hook(cwd: Path, payload: dict, script: Path = HOOK) -> tuple[int, dict, str]:
    p = subprocess.run(
        [PY, str(script)],
        input=json.dumps(payload),
        text=True,
        capture_output=True,
        cwd=cwd,
        encoding="utf-8",
    )
    try:
        body = json.loads(p.stdout) if p.stdout.strip() else {}
    except json.JSONDecodeError:
        body = {"_raw": p.stdout}
    return p.returncode, body, p.stderr


class PdtTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.p = Project(Path(self._tmp.name))

    def tearDown(self):
        self._tmp.cleanup()

    def page_decision(self, check=PAGE_HOLDS_10) -> None:
        self.p.decision("list-shows-ten", check=check)
        self.p.commit()
        self.p.edit("PAGE = 10", "PAGE = 25")
        code, out = self.p.pdt("alt", "list-shows-ten", "25")
        self.assertEqual(code, 0, out)
        self.p.commit("alt")

    def test_alt_records_the_patch_and_restores_the_choice(self):
        self.page_decision()
        self.assertIn("PAGE = 10", (self.p.root / "tasks.py").read_text())
        patch = (self.p.root / "decisions/list-shows-ten.25.patch").read_text()
        self.assertIn("+PAGE = 25", patch)
        feature = (self.p.root / "decisions/listing.toml").read_text()
        self.assertIn('patch = "list-shows-ten.25.patch"', feature)
        self.assertIn('rule = "A list page shows 10 tasks."', feature)

    def test_a_pinned_decision_passes(self):
        self.page_decision()
        code, out = self.p.pdt("check")
        self.assertEqual(code, 0, out)
        self.assertIn("pinned (25 fails)", out)
        self.assertNotIn("intent ", out)

    def test_a_bytecode_cache_is_not_copied_into_the_pin_sandbox(self):
        self.page_decision()
        cache = self.p.root / "__pycache__"
        cache.mkdir()
        (cache / "tasks.cpython-314.pyc").write_bytes(b"stale")
        (self.p.root / "tasks.pyc").write_bytes(b"stale")
        dest = Path(self._tmp.name) / "sandbox"
        dest.mkdir()
        copy_project(self.p.root, dest)
        self.assertEqual(list(dest.rglob("*.pyc")), [])
        self.assertTrue((dest / "tasks.py").is_file())

    def test_a_check_that_passes_on_both_forks_is_unpinned(self):
        self.page_decision(PAGE_VACUOUS)
        code, out = self.p.pdt("check")
        self.assertEqual(code, 1, out)
        self.assertIn("UNPINNED: 25 still passes", out)

    def test_a_failing_check_fails(self):
        self.page_decision()
        self.p.edit("PAGE = 10", "PAGE = 25")
        code, out = self.p.pdt("check")
        self.assertEqual(code, 1, out)
        self.assertIn("list-shows-ten: check fails", out)

    def test_a_patch_that_no_longer_applies_is_reported(self):
        self.page_decision()
        self.p.write("tasks.py", TASKS.replace("PAGE = 10", "PAGE_SIZE = 10").replace("[:PAGE]", "[:PAGE_SIZE]"))
        code, out = self.p.pdt("check")
        self.assertEqual(code, 1, out)
        self.assertIn("no longer applies", out)
        self.assertIn("pdt alt list-shows-ten 25 --refresh", out)

    def test_refresh_recuts_a_stale_patch_when_the_change_merges(self):
        self.page_decision()
        # Edit a context line of the patch (not the PAGE line itself).
        self.p.write("tasks.py", TASKS.replace('ON_DUP = "keep_higher"\n\n', 'ON_DUP = "keep_higher"\n# paging\n', 1))
        self.p.commit("nearby edit")
        code, out = self.p.pdt("check")
        self.assertEqual(code, 1, out)
        self.assertIn("no longer applies", out)
        before = (self.p.root / "tasks.py").read_text()
        code, out = self.p.pdt("alt", "list-shows-ten", "25", "--refresh")
        self.assertEqual(code, 0, out)
        self.assertEqual((self.p.root / "tasks.py").read_text(), before)
        self.assertEqual(self.p.git("status", "--porcelain", "--", "tasks.py"), "")
        self.assertIn("# paging", (self.p.root / "decisions/list-shows-ten.25.patch").read_text())
        code, out = self.p.pdt("check")
        self.assertEqual(code, 0, out)
        self.assertIn("pinned (25 fails)", out)

    def test_refresh_asks_for_a_hand_edit_when_the_code_was_rewritten(self):
        self.page_decision()
        self.p.write("tasks.py", TASKS.replace("PAGE = 10", "PAGE_SIZE = 10").replace("[:PAGE]", "[:PAGE_SIZE]"))
        code, out = self.p.pdt("alt", "list-shows-ten", "25", "--refresh")
        self.assertEqual(code, 2, out)
        self.assertIn("Stage or commit", out)
        self.p.commit("rename")
        before = (self.p.root / "tasks.py").read_text()
        code, out = self.p.pdt("alt", "list-shows-ten", "25", "--refresh")
        self.assertEqual(code, 1, out)
        self.assertIn("by hand", out)
        self.assertEqual((self.p.root / "tasks.py").read_text(), before)
        self.assertEqual(self.p.git("status", "--porcelain", "--", "tasks.py"), "")
        # The documented fallback: edit to the rejected option, run alt again.
        self.p.edit("PAGE_SIZE = 10", "PAGE_SIZE = 25")
        code, out = self.p.pdt("alt", "list-shows-ten", "25")
        self.assertEqual(code, 0, out)
        self.assertIn("PAGE_SIZE = 10", (self.p.root / "tasks.py").read_text())
        self.assertIn("+PAGE_SIZE = 25", (self.p.root / "decisions/list-shows-ten.25.patch").read_text())

    def test_the_gate_needs_a_person_and_a_code_change_makes_it_stale(self):
        self.page_decision()
        code, out = self.p.pdt("check", "--gate")
        self.assertEqual(code, 1, out)
        self.assertIn("guessed, needs a person", out)
        self.assertEqual(self.p.pdt("confirm", "list-shows-ten", "--by", "alice")[0], 0)
        code, out = self.p.pdt("check", "--gate")
        self.assertEqual(code, 0, out)
        self.p.edit("def page(rows):", "def page(rows):  # first screen")
        code, out = self.p.pdt("check", "--gate")
        self.assertEqual(code, 1, out)
        self.assertIn("STALE", out)

    def test_staleness_spreads_to_dependents(self):
        self.page_decision()
        self.p.decision(
            "duplicate-keeps-higher",
            check=py("import tasks; assert tasks.merge(3, 5) == 5"),
            rule="When two tasks share a title, the higher-priority one is kept.",
            why="priority is the signal the user already set",
            rejected=(("keep-first", "simpler"),),
            depends=["list-shows-ten"],
        )
        self.p.commit()
        self.p.edit('ON_DUP = "keep_higher"', 'ON_DUP = "keep_first"')
        self.assertEqual(self.p.pdt("alt", "duplicate-keeps-higher", "keep-first")[0], 0)
        self.p.pdt("confirm", "list-shows-ten", "--by", "alice")
        self.p.pdt("confirm", "duplicate-keeps-higher", "--by", "alice")
        self.assertEqual(self.p.pdt("check", "--gate")[0], 0)
        rec = self.p.root / "decisions/listing.toml"
        text = rec.read_text()
        parts = text.split('id = "list-shows-ten"', 1)
        parts[1] = parts[1].replace("fits a short screen", "fits a taller screen", 1)
        rec.write_text(parts[0] + 'id = "list-shows-ten"' + parts[1], encoding="utf-8")
        code, out = self.p.pdt("check", "--gate")
        self.assertEqual(code, 1, out)
        self.assertIn("duplicate-keeps-higher: stale", out)
        self.assertIn("rests on list-shows-ten", out)

    def test_sibling_change_does_not_stale_a_confirmation(self):
        self.page_decision()
        self.p.decision(
            "estimate-rounds",
            rule="Period rounds half up.",
            why="readable",
            rejected=(("truncate", "simpler"),),
        )
        self.p.commit()
        self.assertEqual(self.p.pdt("confirm", "list-shows-ten", "--by", "alice")[0], 0)
        rec = self.p.root / "decisions/listing.toml"
        text = rec.read_text()
        parts = text.split('id = "estimate-rounds"', 1)
        parts[1] = parts[1].replace("readable", "more readable", 1)
        rec.write_text(parts[0] + 'id = "estimate-rounds"' + parts[1], encoding="utf-8")
        g = load(self.p.root)
        rep = run(g, pins=False)
        self.assertEqual(rep.decisions["list-shows-ten"].review, "confirmed")
        self.assertEqual(rep.decisions["estimate-rounds"].review, "guessed")

    def test_flip_requires_a_new_rule(self):
        self.page_decision()
        code, out = self.p.pdt(
            "flip", "list-shows-ten", "25",
            "--rule", "A list page shows 25 tasks.",
            "--why", "a full window", "--by", "alice",
        )
        self.assertEqual(code, 0, out)
        self.assertIn("PAGE = 25", (self.p.root / "tasks.py").read_text())
        g = load(self.p.root)
        n = g.nodes["list-shows-ten"]
        self.assertEqual(n.rule, "A list page shows 25 tasks.")
        self.assertTrue(any("shows 10" in a.value for a in n.rejected), [a.value for a in n.rejected])
        feature = (self.p.root / "decisions/listing.toml").read_text()
        self.assertIn("[[assumption]]", feature)

    def test_records_are_validated(self):
        self.p.decision("lonely", check=PAGE_HOLDS_10, rejected=())
        self.p.decision("a", check=PAGE_HOLDS_10, depends=["b"])
        self.p.decision("b", check=PAGE_HOLDS_10, depends=["a", "ghost"])
        codes = {p.code for p in load(self.p.root).problems}
        self.assertTrue(
            {"decision.no-alternative", "depends.cycle", "ref.unknown"} <= codes,
            codes,
        )

    def test_legacy_one_node_file_is_rejected(self):
        self.p.write("decisions/old-style.toml", 'kind = "decision"\nquestion = "x"\n')
        codes = {p.code for p in load(self.p.root).problems}
        self.assertIn("record.format", codes)

    def test_the_budget_counts_decisions_not_files(self):
        self.p.commit("base")
        base = self.p.git("rev-parse", "HEAD").strip()
        self.page_decision()
        self.p.decision(
            "duplicate-keeps-higher",
            check=py("import tasks; assert True"),
            rule="Keep the higher priority.",
            why="priority wins",
            rejected=(("keep-first", "simpler"),),
        )
        g = load(self.p.root)
        rep = run(g, base=base, pins=False)
        self.assertEqual(sorted(rep.changed), ["duplicate-keeps-higher", "list-shows-ten"])
        self.assertIn("budget: 2 decisions changed, the budget is 1", rep.failures(gate=True))

        self.p.commit("both")
        base2 = self.p.git("rev-parse", "HEAD").strip()
        rec = self.p.root / "decisions/listing.toml"
        text = rec.read_text()
        parts = text.split('id = "duplicate-keeps-higher"', 1)
        parts[1] = parts[1].replace("priority wins", "priority clearly wins", 1)
        rec.write_text(parts[0] + 'id = "duplicate-keeps-higher"' + parts[1], encoding="utf-8")
        g = load(self.p.root)
        rep = run(g, base=base2, pins=False)
        self.assertEqual(rep.changed, ["duplicate-keeps-higher"])

    def test_a_broken_assumption_fails(self):
        path = self.p.root / "decisions/listing.toml"
        prev = path.read_text(encoding="utf-8").rstrip("\n")
        # replace the assumption with one that has a failing check
        path.write_text(
            "\n".join([
                "[[assumption]]", 'id = "screen-rows"',
                'text = "Output is read on a short screen."',
                f"check = {q(py('raise SystemExit(1)'))}",
            ]) + "\n",
            encoding="utf-8",
            newline="\n",
        )
        self.p.commit()
        code, out = self.p.pdt("check")
        self.assertEqual(code, 1, out)
        self.assertIn("screen-rows: assumption broken", out)

    def test_a_project_in_a_subfolder_of_the_repository(self):
        self.p = Project(Path(self._tmp.name) / "repo", sub="apps/shop")
        self.page_decision()
        self.assertIn("PAGE = 10", (self.p.root / "tasks.py").read_text())
        self.assertIn("pinned (25 fails)", self.p.pdt("check")[1])
        code, out = self.p.pdt(
            "flip", "list-shows-ten", "25",
            "--rule", "A list page shows 25 tasks.",
            "--why", "a full window", "--by", "alice",
        )
        self.assertEqual(code, 0, out)
        self.assertIn("PAGE = 25", (self.p.root / "tasks.py").read_text())

    def test_review_lists_what_needs_a_person(self):
        self.page_decision()
        code, out = self.p.pdt("review")
        self.assertEqual(code, 0, out)
        self.assertIn("### list-shows-ten: guessed", out)
        self.assertIn("Rejected **25**", out)

    def test_words_only_decision_is_unchecked(self):
        self.p.decision("sketch", rule="Retries use exponential backoff.", rejected=(("fixed-delay", "thrashes under load"),))
        self.p.commit()
        code, out = self.p.pdt("check")
        self.assertEqual(code, 0, out)
        self.assertIn("WORDS ONLY", out)

    def test_a_constraint_omits_rejected_a_decision_may_not(self):
        path = self.p.root / "decisions/listing.toml"
        path.write_text(
            path.read_text(encoding="utf-8").rstrip("\n")
            + "\n\n[[constraint]]\nid = \"catalog-reads-are-public\"\n"
            + 'rule = "Catalog read endpoints do not require authentication."\nwhy = "Hard boundary."\n',
            encoding="utf-8",
            newline="\n",
        )
        g = load(self.p.root)
        self.assertEqual(g.nodes["catalog-reads-are-public"].kind, "constraint")
        code, out = self.p.pdt("check", "--only", "catalog-reads-are-public")
        self.assertEqual(code, 0, out)
        self.assertIn("constraint", out)
        self.assertIn("WORDS ONLY", out)
        self.p.decision("lonely-fork", rule="Must name a rejection.", rejected=())
        codes = {p.code for p in load(self.p.root).problems}
        self.assertIn("decision.no-alternative", codes)

    def _write_pytest_runner(self) -> None:
        self.p.write(
            "decisions/config.toml",
            "budget = 5\ntimeout = 60\n\n"
            "[runner.pytest]\n"
            'match = "tests/**/*.py"\n'
            f'command = "{{bin}} -m pytest {{ref}} -q --tb=line"\n'
            f"bin = '{PY}'\n"  # TOML literal string: Windows paths contain backslashes
            'bin_env = "PYTHON_BIN"\n',
        )

    def test_a_missing_test_is_planned_and_a_present_failure_still_fails(self):
        self.p.decision(
            "isbn-required-on-create",
            test="tests/test_catalog.py::test_isbn_required",
            rule="Creating a book requires an ISBN.",
            rejected=(("allow-missing-isbn", "draft rows cannot ship"),),
            feature="api",
        )
        code, out = self.p.pdt("check", "--only", "isbn-required-on-create")
        self.assertEqual(code, 0, out)
        self.assertIn("PLANNED", out)
        self.assertIn("tests/test_catalog.py is not in the tree", out)
        self.assertNotIn("CHECK FAILS", out)
        # Gate must fail planned items once shipping.
        code, out = self.p.pdt("check", "--gate", "--only", "isbn-required-on-create")
        self.assertEqual(code, 1, out)
        self.assertIn("planned, needs a runnable test before gate", out)

        self._write_pytest_runner()
        self.p.write("tests/test_fail.py", "def test_nope():\n    raise AssertionError('nope')\n")
        self.p.decision(
            "this-fails",
            test="tests/test_fail.py::test_nope",
            rule="This test is present and fails.",
            rejected=(("pass-anyway", "hides breakage"),),
            feature="api",
        )
        code, out = self.p.pdt("check", "--only", "this-fails")
        self.assertEqual(code, 1, out)
        self.assertIn("CHECK FAILS", out)
        self.assertIn("this-fails: check fails", out)
        self.assertIn("nope", out)
        self.assertNotIn("not in the tree", out)

    def test_missing_bin_is_blocked_not_planned(self):
        self.p.write(
            "decisions/config.toml",
            "budget = 5\ntimeout = 60\n\n"
            "[runner.tool]\n"
            'match = "tools/**/*.sh"\n'
            'command = "{bin} {file}"\n'
            'bin = "definitely-not-a-real-pdt-binary"\n'
            'bin_env = "PDT_FAKE_TOOL_BIN"\n',
        )
        self.p.write("tools/run.sh", "#!/bin/sh\necho hi\n")
        self.p.decision(
            "tool-run",
            test="tools/run.sh",
            rule="The tool script runs.",
            rejected=(("skip-it", "hides breakage"),),
            feature="tools",
        )
        code, out = self.p.pdt("check", "--only", "tool-run")
        self.assertEqual(code, 0, out)
        self.assertIn("BLOCKED", out)
        self.assertNotIn("PLANNED", out)
        self.assertIn("definitely-not-a-real-pdt-binary not found", out)
        code, out = self.p.pdt("check", "--gate", "--only", "tool-run")
        self.assertEqual(code, 1, out)
        self.assertIn("blocked, requirement missing before gate", out)

    def test_no_matching_runner_is_blocked(self):
        self.p.write("tests/orphan.txt", "x\n")
        self.p.decision(
            "orphan-test",
            test="tests/orphan.txt",
            rule="Needs a configured runner.",
            rejected=(("no-test", "weaker"),),
            feature="orphan",
        )
        code, out = self.p.pdt("check", "--only", "orphan-test")
        self.assertEqual(code, 0, out)
        self.assertIn("BLOCKED", out)
        self.assertIn("no runner matches", out)

    def test_a_named_rejection_without_a_patch_is_enough(self):
        self.p.decision(
            "slug-charset",
            check=PAGE_HOLDS_10,
            rule="Short codes use lowercase hex only.",
            rejected=(("base62", "harder to read aloud"),),
        )
        path = self.p.root / "decisions/cost.toml"
        path.write_text(
            '[[constraint]]\nid = "prices-are-integer-cents"\n'
            'rule = "Catalog prices are stored as integer cents."\n',
            encoding="utf-8",
            newline="\n",
        )
        code, out = self.p.pdt("check")
        self.assertEqual(code, 0, out)
        self.assertNotIn("rejected.no-patch", out)
        self.assertIn("slug-charset", out)
        self.assertNotIn("decision.no-alternative", out)
        self.assertIn("passes", out)

    def test_design_only_fixture_passes_and_gate_fails_planned(self):
        env = dict(**{k: v for k, v in __import__("os").environ.items()})
        env["PYTHONPATH"] = str(ROOT)
        p = subprocess.run(
            [PY, "-m", "pdt", "--root", str(ROOT / "examples" / "design-only"), "check"],
            cwd=ROOT, capture_output=True, text=True, env=env,
        )
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("prices-are-integer-cents", p.stdout)
        self.assertIn("constraint", p.stdout)
        self.assertIn("WORDS ONLY", p.stdout)
        self.assertIn("isbn-required-on-create", p.stdout)
        self.assertIn("PLANNED", p.stdout)
        self.assertNotIn("decision.no-alternative", p.stdout)
        self.assertNotIn("CHECK FAILS", p.stdout)
        gate = subprocess.run(
            [PY, "-m", "pdt", "--root", str(ROOT / "examples" / "design-only"), "check", "--gate"],
            cwd=ROOT, capture_output=True, text=True, env=env,
        )
        self.assertEqual(gate.returncode, 1, gate.stdout + gate.stderr)
        self.assertIn("planned, needs a runnable test before gate", gate.stdout)

    def test_summary_lists_decisions_and_constraints(self):
        env = dict(**{k: v for k, v in __import__("os").environ.items()})
        env["PYTHONPATH"] = str(ROOT)
        p = subprocess.run(
            [PY, "-m", "pdt", "--root", str(ROOT / "examples" / "design-only"), "summary"],
            cwd=ROOT, capture_output=True, text=True, env=env,
        )
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("## Decisions", p.stdout)
        self.assertIn("isbn-required-on-create", p.stdout)
        self.assertIn("allow-missing-isbn", p.stdout)
        self.assertIn("## Constraints", p.stdout)
        self.assertIn("catalog-reads-are-public", p.stdout)
        brief = subprocess.run(
            [PY, "-m", "pdt", "--root", str(ROOT / "examples" / "design-only"), "brief"],
            cwd=ROOT, capture_output=True, text=True, env=env,
        )
        self.assertEqual(brief.returncode, 0, brief.stdout)
        self.assertIn("Open decided items", brief.stdout)
        self.assertIn("isbn-required-on-create", brief.stdout)
        self.assertIn("picked:", brief.stdout)
        self.assertIn("rejected:", brief.stdout)

    def test_comparators_and_assert_expect(self):
        self.assertTrue(compare(3, "> 0")[0])
        self.assertFalse(compare(0, "> 0")[0])
        self.assertTrue(compare(5, "!= 0")[0])
        assert_expect({"seconds": 1}, {"seconds": 1})
        with self.assertRaises(AssertionError):
            assert_expect({"seconds": 0}, {"seconds": "> 0"})

    def test_pytest_plugin_pins_the_shortener_example(self):
        p = subprocess.run(
            [PY, "-m", "pdt", "--root", str(ROOT / "examples" / "pytest-shortener"), "check"],
            cwd=ROOT, capture_output=True, text=True,
            env={**dict(**{k: v for k, v in __import__("os").environ.items()}), "PYTHONPATH": str(ROOT)},
        )
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("pinned (5 fails)", p.stdout)

    def test_interpret_result_uses_exit_and_patterns(self):
        spec = RunnerSpec(name="x", pass_exit=0)
        self.assertTrue(interpret_result(spec, 0, "ok"))
        self.assertFalse(interpret_result(spec, 1, "ok"))
        spec.fail_pattern = r"FAIL"
        self.assertFalse(interpret_result(spec, 0, "line FAIL here"))
        spec.fail_pattern = ""
        spec.pass_pattern = r"PASS"
        self.assertTrue(interpret_result(spec, 0, "PASS all"))
        self.assertFalse(interpret_result(spec, 0, "nothing"))

    def test_source_outside_docs_examples_has_no_engine_vendor_string(self):
        # pdt must stay toolchain-agnostic. Docs/examples may show any engine as config.
        needle = "go" + "dot"
        hits = []
        scan_roots = [
            ROOT / "pdt", ROOT / "scripts", ROOT / "contrib" / "cursor-hooks",
            ROOT / "skills", ROOT / "templates",
        ]
        for base in scan_roots:
            if not base.exists():
                continue
            for path in base.rglob("*"):
                if not path.is_file() or "__pycache__" in path.parts:
                    continue
                if path.suffix not in {".py", ".md", ".toml", ".txt"} and path.name not in (
                    "pdt-check", "pre-commit-pdt-check",
                ):
                    continue
                text = path.read_text(encoding="utf-8", errors="replace")
                if needle in text.lower():
                    hits.append(str(path.relative_to(ROOT)))
        self.assertEqual(hits, [], f"engine-specific string found in: {hits}")

    def test_agents_md_is_the_init_source_and_names_core_commands(self):
        from pdt.share import share_dir
        root = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
        self.assertEqual(root, (share_dir() / "AGENTS.md").read_text(encoding="utf-8"))
        for needle in (
            "[[constraint]]", "[runner.", "PLANNED", "BLOCKED", "SKIPPED",
            "AGENT-PROPOSED", "decided_by", "--gate", "pdt brief", "pdt impact",
            "pdt confirm", "pdt review", "--via",
            "confirmation reset since last edit",
            "pdt walk", "pdt next", "explain",
            "decisions.toml", "flexible", "Regret Test",
        ):
            self.assertIn(needle, root, needle)
        self.assertTrue((ROOT / "templates" / "pre-commit-pdt-check").is_file())
        self.assertTrue((ROOT / "skills" / "pinned-decisions" / "SKILL.md").is_file())

    def test_share_dir_reads_pyinstaller_meipass(self):
        from pdt.share import share_dir

        frozen = Path(self._tmp.name) / "meipass"
        bundled = frozen / "pdt" / "share"
        bundled.mkdir(parents=True)
        (bundled / "AGENTS.md").write_text("frozen-agents\n", encoding="utf-8")
        previous = getattr(sys, "_MEIPASS", None)
        sys._MEIPASS = str(frozen)  # type: ignore[attr-defined]
        try:
            self.assertEqual(share_dir(), bundled)
            self.assertEqual((share_dir() / "AGENTS.md").read_text(encoding="utf-8"), "frozen-agents\n")
        finally:
            if previous is None:
                delattr(sys, "_MEIPASS")
            else:
                sys._MEIPASS = previous  # type: ignore[attr-defined]
        # Editable / source checkout still resolves after the frozen override is gone.
        self.assertEqual(
            (ROOT / "AGENTS.md").read_text(encoding="utf-8"),
            (share_dir() / "AGENTS.md").read_text(encoding="utf-8"),
        )

    def test_init_is_idempotent_and_copies_optional_files(self):
        dest = Path(self._tmp.name) / "fresh"
        dest.mkdir()
        self.assertEqual(main(["--root", str(dest), "init"]), 0)
        self.assertTrue((dest / "decisions" / "config.toml").is_file())
        self.assertTrue((dest / "decisions" / "decisions.toml").is_file())
        self.assertFalse((dest / "decisions" / "example.toml").exists())
        cfg = (dest / "decisions" / "config.toml").read_text(encoding="utf-8")
        self.assertIn("[runner.pytest]", cfg)
        before = cfg
        self.assertEqual(main(["--root", str(dest), "init"]), 0)
        self.assertEqual((dest / "decisions" / "config.toml").read_text(encoding="utf-8"), before)
        self.assertEqual(main(["--root", str(dest), "init", "--with-agents", "--with-skill"]), 0)
        self.assertTrue((dest / "AGENTS.md").is_file())
        self.assertTrue((dest / ".agents" / "skills" / "pinned-decisions" / "SKILL.md").is_file())
        self.assertEqual(main(["--root", str(dest), "init", "--with-skill",
                               "--skill-dir", ".claude/skills"]), 0)
        self.assertTrue((dest / ".claude" / "skills" / "pinned-decisions" / "SKILL.md").is_file())

    def test_large_feature_file_loads_and_rewrites(self):
        path = self.p.root / "decisions/listing.toml"
        chunks = [path.read_text(encoding="utf-8").rstrip("\n")]
        for i in range(40):
            chunks.append("\n".join([
                "[[decision]]", f'id = "d{i}"', f'rule = "Rule {i}."', 'why = "because"',
                'covers = ["tasks.py"]', "", "[[decision.rejected]]", 'value = "b"', 'why = "other"',
            ]))
        path.write_text("\n\n".join(chunks) + "\n", encoding="utf-8", newline="\n")
        g = load(self.p.root)
        self.assertEqual(len([n for n in g.nodes.values() if n.kind == "decision"]), 40)
        g.nodes["d0"].why = "updated"
        from pdt import records
        records.write(g, g.nodes["d0"])
        g2 = load(self.p.root)
        self.assertEqual(g2.nodes["d0"].why, "updated")
        self.assertEqual(g2.nodes["d39"].rule, "Rule 39.")

    def test_stop_hook_is_quiet_when_the_check_passes(self):
        self.page_decision()
        code, body, err = run_hook(self.p.root, {"status": "completed", "loop_count": 0})
        self.assertEqual(code, 0, err)
        self.assertEqual(body, {})

    def test_stop_hook_sends_the_agent_back_when_unpinned(self):
        self.page_decision(PAGE_VACUOUS)
        code, body, err = run_hook(self.p.root, {"status": "completed", "loop_count": 0})
        self.assertEqual(code, 0, err)
        self.assertIn("UNPINNED", body.get("followup_message", ""))

    def test_stop_hook_ignores_an_aborted_turn(self):
        self.page_decision(PAGE_VACUOUS)
        code, body, err = run_hook(self.p.root, {"status": "aborted", "loop_count": 0})
        self.assertEqual(code, 0, err)
        self.assertEqual(body, {})

    def test_repo_ci_checks_pins_and_does_not_require_confirmation(self):
        spec = importlib.util.spec_from_file_location("repo_ci", ROOT / "scripts" / "ci.py")
        mod = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = mod
        spec.loader.exec_module(mod)
        pdt = [step for step in mod.steps(ROOT) if "pdt" in step.argv]
        self.assertEqual(len(pdt), 3)
        self.assertTrue(all(s.argv[-1] == "check" for s in pdt))
        self.assertTrue(all("--gate" not in s.argv for s in pdt))
        self.assertEqual({s.cwd.name for s in pdt}, {"todo-list", "pytest-shortener", "design-only"})

    def test_the_single_file_runner_checks_a_project(self):
        spec = importlib.util.spec_from_file_location("build_pdt", ROOT / "scripts" / "build_pdt.py")
        mod = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = mod
        spec.loader.exec_module(mod)
        archive = Path(self._tmp.name) / "pdt.pyz"
        mod.build(archive)
        self.page_decision()
        p = subprocess.run(
            [PY, str(archive), "--root", str(self.p.root), "check"],
            capture_output=True, text=True, encoding="utf-8",
        )
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("pinned (25 fails)", p.stdout)

    def test_stop_hook_is_quiet_without_decisions(self):
        empty = Path(self._tmp.name) / "empty"
        empty.mkdir()
        code, body, err = run_hook(empty, {"status": "completed", "loop_count": 0})
        self.assertEqual(code, 0, err)
        self.assertEqual(body, {})

    def test_session_hook_lists_a_guessed_decision(self):
        self.page_decision()
        code, body, err = run_hook(self.p.root, {"session_id": "s"}, SESSION)
        self.assertEqual(code, 0, err)
        text = body.get("additional_context", "")
        self.assertIn("list-shows-ten [guessed]", text)
        self.assertIn("A list page shows 10 tasks.", text)

    def test_session_hook_names_a_confirmed_decision(self):
        self.page_decision()
        self.assertEqual(self.p.pdt("confirm", "list-shows-ten", "--by", "alice")[0], 0)
        code, body, err = run_hook(self.p.root, {"session_id": "s"}, SESSION)
        self.assertEqual(code, 0, err)
        self.assertIn("list-shows-ten [confirmed]", body.get("additional_context", ""))

    def test_session_hook_is_quiet_without_decisions(self):
        empty = Path(self._tmp.name) / "plain"
        empty.mkdir()
        code, body, err = run_hook(empty, {"session_id": "s"}, SESSION)
        self.assertEqual(code, 0, err)
        self.assertEqual(body, {})

    def test_person_hook_denies_confirm_without_via_and_flip(self):
        here = Path(self._tmp.name)
        for command in (
            "python -m pdt confirm list-shows-ten --by ada",
            'pdt flip list-shows-ten 25 --rule "x" --why x --by ada',
        ):
            code, body, err = run_hook(here, {"command": command}, PERSON)
            self.assertEqual(code, 0, err)
            self.assertEqual(body.get("permission"), "deny", command)

    def test_person_hook_allows_confirm_with_via(self):
        here = Path(self._tmp.name)
        for command in (
            "python -m pdt confirm list-shows-ten --by ada --via agent-1",
            "pdt confirm --all --by ada --via=agent-1",
        ):
            code, body, err = run_hook(here, {"command": command}, PERSON)
            self.assertEqual(code, 0, err)
            self.assertEqual(body.get("permission"), "allow", command)

    def test_person_hook_allows_check(self):
        code, body, err = run_hook(Path(self._tmp.name), {"command": "python -m pdt check --gate"}, PERSON)
        self.assertEqual(code, 0, err)
        self.assertEqual(body.get("permission"), "allow")

    def test_person_hook_denies_a_ledger_write(self):
        payload = {
            "tool_name": "Write",
            "tool_input": {"path": str(self.p.root / "decisions" / "confirmed.jsonl"), "contents": ""},
        }
        code, body, err = run_hook(self.p.root, payload, PERSON)
        self.assertEqual(code, 0, err)
        self.assertEqual(body.get("permission"), "deny")

    def test_person_hook_allows_reading_the_ledger_and_other_writes(self):
        ledger = {"tool_name": "Read", "tool_input": {"path": str(self.p.root / "decisions" / "confirmed.jsonl")}}
        other = {"tool_name": "Write", "tool_input": {"path": str(self.p.root / "decisions" / "listing.toml")}}
        for payload in (ledger, other):
            code, body, err = run_hook(self.p.root, payload, PERSON)
            self.assertEqual(code, 0, err)
            self.assertEqual(body.get("permission"), "allow")

    def test_confirm_fingerprint_resets_when_meaning_changes(self):
        self.page_decision()
        self.assertEqual(
            self.p.pdt("confirm", "list-shows-ten", "--by", "alice", "--via", "agent-x")[0], 0,
        )
        line = (self.p.root / "decisions/confirmed.jsonl").read_text().strip().splitlines()[-1]
        entry = json.loads(line)
        self.assertTrue(entry.get("fp"))
        self.assertEqual(entry.get("via"), "agent-x")
        self.assertIn("hash", entry)
        self.assertIn("content", entry)
        code, out = self.p.pdt("check", "--gate", "--only", "list-shows-ten")
        self.assertEqual(code, 0, out)
        self.assertIn("via agent-x", out)
        # Whitespace-only change must not reset.
        rec = self.p.root / "decisions/listing.toml"
        text = rec.read_text()
        rec.write_text(text.replace('why = "fits a short screen"', 'why = "fits   a short screen"'), encoding="utf-8")
        g = load(self.p.root)
        rep = run(g, pins=False)
        self.assertEqual(rep.decisions["list-shows-ten"].review, "confirmed")
        # Meaning change resets to guessed.
        rec.write_text(text.replace("fits a short screen", "fits a huge screen"), encoding="utf-8")
        code, out = self.p.pdt("check", "--only", "list-shows-ten")
        self.assertEqual(code, 1, out)
        self.assertIn("confirmation reset since last edit", out)
        self.assertIn("fingerprint no longer matches", out)
        brief = self.p.pdt("brief")
        self.assertEqual(brief[0], 0)
        self.assertIn("list-shows-ten", brief[1])
        self.assertIn("confirmation reset since last edit", brief[1])

    def test_confirm_all_and_legacy_lazy_rehash(self):
        self.page_decision()
        # Legacy ledger row (content_hash, no fp) is rebound on read.
        g = load(self.p.root)
        legacy_hash = "deadbeef"  # ignored; lazy rehash binds current meaning
        (self.p.root / "decisions/confirmed.jsonl").write_text(
            json.dumps({"id": "list-shows-ten", "hash": legacy_hash, "by": "old", "at": "2020-01-01T00:00:00Z"})
            + "\n",
            encoding="utf-8",
        )
        from pdt import ledger as led
        confirmed = led.read(g)
        self.assertEqual(confirmed["list-shows-ten"].hash, g.meaning_fingerprint("list-shows-ten"))
        self.assertTrue(confirmed["list-shows-ten"].fp)
        rewritten = (self.p.root / "decisions/confirmed.jsonl").read_text()
        self.assertIn('"fp": true', rewritten)
        # --all confirms every decision
        self.p.decision(
            "estimate-rounds",
            rule="Period rounds half up.",
            why="readable",
            rejected=(("truncate", "simpler"),),
        )
        code, out = self.p.pdt("confirm", "--all", "--by", "alice")
        self.assertEqual(code, 0, out)
        self.assertIn("list-shows-ten", out)
        self.assertIn("estimate-rounds", out)

    def test_runner_config_project_and_blocked_vs_planned(self):
        self.p.write(
            "decisions/config.toml",
            "budget = 5\ntimeout = 60\n\n"
            "[runner.engine]\n"
            'match = "integration/tests/**/*.txt"\n'
            'project = "integration/"\n'
            'command = "{bin} --path {project} {file}"\n'
            'bin = "definitely-not-a-real-pdt-binary"\n'
            'bin_env = "PDT_FAKE_ENGINE_BIN"\n'
            'need_files = ["addons/helper.txt"]\n',
        )
        self.p.write("integration/addons/helper.txt", "ok\n")
        self.p.write("integration/tests/deep/case.txt", "case\n")
        self.p.decision(
            "path-matched",
            test="integration/tests/deep/case.txt",
            rule="Matched by runner.engine glob.",
            rejected=(("elsewhere", "wrong tree"),),
            feature="api",
        )
        g = load(self.p.root)
        self.assertTrue(g.runners)
        self.assertEqual(g.runners[0].project, "integration/")
        spec = match_runner(g.runners, "integration/tests/deep/case.txt")
        self.assertEqual(spec.name, "engine")
        st = preflight(self.p.root, "integration/tests/deep/case.txt", g.runners)
        self.assertEqual(st.status, "blocked")
        self.assertIn("definitely-not-a-real-pdt-binary not found", st.reason)
        self.assertEqual(st.project, (self.p.root / "integration").resolve())
        code, out = self.p.pdt("check", "--only", "path-matched")
        self.assertEqual(code, 0, out)
        self.assertIn("BLOCKED", out)
        # Missing file stays PLANNED.
        self.p.decision(
            "missing-case",
            test="integration/tests/nope.txt",
            rule="Missing file is planned.",
            rejected=(("present", "not yet"),),
            feature="api",
        )
        code, out = self.p.pdt("check", "--only", "missing-case")
        self.assertEqual(code, 0, out)
        self.assertIn("PLANNED", out)

    def test_skip_condition_reports_skipped_not_blocked(self):
        self._write_pytest_runner()
        self.p.write("tests/test_ok.py", "def test_ok():\n    assert True\n")
        import platform
        host = platform.system().lower()  # skip on whatever host runs the test
        path = self.p.root / "decisions/listing.toml"
        path.write_text(
            path.read_text(encoding="utf-8").rstrip()
            + "\n\n[[decision]]\n"
            'id = "skip-on-linux"\n'
            'rule = "Skipped on this host."\n'
            'why = "platform gate"\n'
            'test = "tests/test_ok.py::test_ok"\n'
            f'skip = "platform:{host}"\n'
            'covers = ["tasks.py"]\n\n'
            "[[decision.rejected]]\n"
            'value = "always-run"\n'
            'why = "would fail without pytest setup"\n',
            encoding="utf-8",
            newline="\n",
        )
        code, out = self.p.pdt("check", "--only", "skip-on-linux")
        self.assertEqual(code, 0, out)
        self.assertIn("SKIPPED", out)
        gate = self.p.pdt("check", "--gate", "--only", "skip-on-linux")
        # Still fails gate for guessed, but not for blocked/planned
        self.assertNotIn("blocked, requirement missing", gate[1])
        self.assertNotIn("planned, needs a runnable test", gate[1])

    def test_impact_lists_references_and_check_notes_changes(self):
        self.page_decision()
        self.p.write(
            "docs/page.md",
            "# Page size\n\nSee decision list-shows-ten for the list layout.\n",
        )
        self.p.write("tests/test_page_docs.py", "# mentions list-shows-ten\n")
        self.p.commit("docs")
        code, out = self.p.pdt("impact", "list-shows-ten")
        self.assertEqual(code, 0, out)
        self.assertIn("docs/page.md", out)
        self.assertIn("tests/test_page_docs.py", out)
        # Change the decision vs HEAD → check prints an impact note.
        rec = self.p.root / "decisions/listing.toml"
        text = rec.read_text()
        rec.write_text(text.replace("fits a short screen", "fits a taller screen"), encoding="utf-8")
        code, out = self.p.pdt("check", "--only", "list-shows-ten", "--no-pins")
        self.assertEqual(code, 0, out)
        self.assertIn("impact list-shows-ten:", out)

    def test_placeholder_rejected_warns_to_use_constraint(self):
        path = self.p.root / "decisions/listing.toml"
        path.write_text(
            path.read_text(encoding="utf-8").rstrip()
            + "\n\n[[decision]]\n"
            'id = "fake-fork"\n'
            'rule = "This is really a boundary."\n\n'
            "[[decision.rejected]]\n"
            'value = "none"\n'
            'why = ""\n',
            encoding="utf-8",
            newline="\n",
        )
        g = load(self.p.root)
        codes = {w.code for w in g.warnings}
        self.assertIn("decision.suggest-constraint", codes)
        code, out = self.p.pdt("check", "--only", "fake-fork", "--no-pins")
        self.assertEqual(code, 0, out)
        self.assertIn("WARN decision.suggest-constraint", out)

    def test_missing_author_warns_but_check_passes(self):
        self.page_decision()
        code, out = self.p.pdt("check", "--no-pins")
        self.assertEqual(code, 0, out)
        self.assertIn("WARN decision.no-author", out)
        self.assertIn("list-shows-ten", out)

    def test_decided_by_and_author_alias_and_agent_proposed(self):
        self.p.write(
            "decisions/agents.toml",
            "[[decision]]\n"
            'id = "from-agent"\n'
            'rule = "Export uses CSV."\n'
            'why = "Matches existing reports."\n'
            'decided_by = "agent:Visual Docs"\n'
            'covers = ["tasks.py"]\n\n'
            "[[decision.rejected]]\n"
            'value = "json"\n'
            'why = "Heavier for spreadsheets."\n'
            'decided_by = "agent:Visual Docs"\n\n'
            "[[decision]]\n"
            'id = "from-human"\n'
            'rule = "Timeouts are 30s."\n'
            'author = "Justin"\n'
            'covers = ["tasks.py"]\n\n'
            "[[decision.rejected]]\n"
            'value = "60s"\n'
            'why = "Too slow to fail."\n',
        )
        self.p.commit()
        g = load(self.p.root)
        self.assertEqual(g.nodes["from-agent"].decided_by, "agent:Visual Docs")
        self.assertEqual(g.nodes["from-human"].decided_by, "Justin")
        self.assertEqual(g.nodes["from-agent"].rejected[0].decided_by, "agent:Visual Docs")
        rep = run(g, pins=False)
        self.assertEqual(rep.decisions["from-agent"].review, "agent-proposed")
        self.assertEqual(rep.decisions["from-human"].review, "guessed")
        code, out = self.p.pdt("check", "--only", "from-agent", "from-human", "--no-pins")
        self.assertEqual(code, 0, out)
        self.assertIn("AGENT-PROPOSED", out)
        self.assertNotIn("WARN decision.no-author  from-agent", out)
        self.assertNotIn("WARN decision.no-author  from-human", out)
        # Gate still needs a person for agent-proposed.
        code, out = self.p.pdt("check", "--gate", "--only", "from-agent", "--no-pins")
        self.assertEqual(code, 1, out)
        self.assertIn("agent-proposed", out)

    def test_migrate_decided_by_from_why_prefix(self):
        self.p.write(
            "decisions/legacy.toml",
            "[[decision]]\n"
            'id = "legacy-agent"\n'
            'rule = "Sidebar is collapsed by default."\n'
            'why = "Decided by: Visual Docs agent. Keeps the canvas wide."\n'
            'covers = ["tasks.py"]\n\n'
            "[[decision.rejected]]\n"
            'value = "expanded"\n'
            'why = "Crowds the editor."\n',
        )
        self.p.commit()
        g = load(self.p.root)
        n = g.nodes["legacy-agent"]
        self.assertEqual(n.decided_by, "agent:Visual Docs")
        self.assertTrue(n.why_migrated)
        self.assertEqual(n.why, "Keeps the canvas wide.")
        rep = run(g, pins=False)
        self.assertEqual(rep.decisions["legacy-agent"].review, "agent-proposed")
        code, out = self.p.pdt("migrate", "--dry-run")
        self.assertEqual(code, 0, out)
        self.assertIn("legacy-agent", out)
        raw = (self.p.root / "decisions/legacy.toml").read_text(encoding="utf-8")
        self.assertIn("Decided by:", raw)  # dry-run did not rewrite
        code, out = self.p.pdt("migrate")
        self.assertEqual(code, 0, out)
        raw = (self.p.root / "decisions/legacy.toml").read_text(encoding="utf-8")
        self.assertIn('decided_by = "agent:Visual Docs"', raw)
        self.assertNotIn("Decided by:", raw)
        self.assertIn("Keeps the canvas wide.", raw)

    def test_migrate_author_keeps_hyphens_inside_line(self):
        from pdt.graph import extract_decided_by_from_why, normalize_decided_by

        who, rest, ok = extract_decided_by_from_why(
            "Decided by: Visual Docs agent (judgment call P1-01 for layout). "
            "Keeps the canvas wide."
        )
        self.assertTrue(ok)
        self.assertEqual(who, "agent:Visual Docs")
        self.assertIn("P1-01", rest)
        self.assertIn("Keeps the canvas wide.", rest)
        # No sentence period: whole line is the author (hyphens must not truncate).
        who, rest, ok = extract_decided_by_from_why(
            "Decided by: Visual Docs agent (judgment call P1-01 for layout)"
        )
        self.assertTrue(ok)
        self.assertEqual(who, "agent:Visual Docs")
        self.assertIn("P1-01", rest)
        self.assertEqual(normalize_decided_by("agent:Visual Docs")[0], "agent:Visual Docs")
        self.p.write(
            "decisions/hyphen.toml",
            "[[decision]]\n"
            'id = "hyphen-author"\n'
            'rule = "Sidebar stays collapsed."\n'
            'why = "Decided by: Visual Docs agent (judgment call P1-01 for layout)"\n'
            'covers = ["tasks.py"]\n\n'
            "[[decision.rejected]]\n"
            'value = "expanded"\n'
            'why = "Crowds the editor."\n',
        )
        self.p.commit()
        code, out = self.p.pdt("migrate")
        self.assertEqual(code, 0, out)
        raw = (self.p.root / "decisions/hyphen.toml").read_text(encoding="utf-8")
        self.assertIn('decided_by = "agent:Visual Docs"', raw)
        self.assertIn("P1-01", raw)
        self.assertNotIn("Decided by:", raw)
        g = load(self.p.root)
        self.assertEqual(g.nodes["hyphen-author"].decided_by, "agent:Visual Docs")
        self.assertIn("P1-01", g.nodes["hyphen-author"].why)

    def test_brief_and_review_filters(self):
        self.p.write(
            "decisions/mix.toml",
            "[[decision]]\n"
            'id = "agent-one"\n'
            'rule = "A."\n'
            'decided_by = "agent:Visual Docs"\n'
            'covers = ["tasks.py"]\n\n'
            "[[decision.rejected]]\n"
            'value = "x"\n'
            'why = "other"\n\n'
            "[[decision]]\n"
            'id = "human-one"\n'
            'rule = "B."\n'
            'decided_by = "Justin"\n'
            'covers = ["tasks.py"]\n\n'
            "[[decision.rejected]]\n"
            'value = "y"\n'
            'why = "other"\n',
        )
        self.p.commit()
        code, out = self.p.pdt("brief", "--agent-only")
        self.assertEqual(code, 0, out)
        self.assertIn("agent-one", out)
        self.assertNotIn("human-one", out)
        self.assertIn("agent-proposed", out)
        code, out = self.p.pdt("brief", "--by", "Justin")
        self.assertEqual(code, 0, out)
        self.assertIn("human-one", out)
        self.assertNotIn("agent-one", out)
        code, out = self.p.pdt("review", "--agent-only", "--unconfirmed")
        self.assertEqual(code, 0, out)
        self.assertIn("### agent-one: agent-proposed", out)
        self.assertNotIn("### human-one:", out)
        code, out = self.p.pdt("review", "--by", "Justin")
        self.assertEqual(code, 0, out)
        self.assertIn("human-one", out)
        self.assertIn("Decided by: **Justin**", out)
        self.assertNotIn("### agent-one:", out)

    def test_review_html_and_interactive_reject(self):
        self.page_decision()
        # Stamp an agent author onto the existing decision.
        path = self.p.root / "decisions/listing.toml"
        text = path.read_text(encoding="utf-8")
        path.write_text(
            text.replace(
                'id = "list-shows-ten"',
                'id = "list-shows-ten"\ndecided_by = "agent:Visual Docs"',
            ),
            encoding="utf-8",
            newline="\n",
        )
        html_path = self.p.root / "out.html"
        code, out = self.p.pdt("review", "--agent-only", "--html", str(html_path))
        self.assertEqual(code, 0, out)
        self.assertTrue(html_path.is_file())
        body = html_path.read_text(encoding="utf-8")
        self.assertIn("list-shows-ten", body)
        self.assertIn("agent:Visual Docs", body)
        self.assertIn("agent-proposed", body)
        self.assertIn("<!DOCTYPE html>", body)
        # Interactive reject → pending flip, no code change.
        from unittest import mock
        import pdt.review as reviewmod
        from pdt.graph import load as load_g
        from pdt.runner import run as run_g
        g = load_g(self.p.root)
        rep = run_g(g, pins=False)
        answers = iter(["r", "prefer twenty-five instead", "q"])
        with mock.patch.object(reviewmod, "_prompt", side_effect=lambda _line: next(answers)):
            code, log = reviewmod.interactive(
                g, rep, ["list-shows-ten"], by="Justin",
            )
        self.assertEqual(code, 0, log)
        self.assertTrue(any(x.startswith("pending flip list-shows-ten") for x in log))
        pending = (self.p.root / "decisions/pending-flips.jsonl").read_text(encoding="utf-8")
        self.assertIn("list-shows-ten", pending)
        self.assertIn("prefer twenty-five instead", pending)
        self.assertIn("PAGE = 10", (self.p.root / "tasks.py").read_text())
        code, out = self.p.pdt("review", "--agent-only")
        self.assertEqual(code, 0, out)
        self.assertIn("Pending flip by Justin", out)

    def test_review_html_groups_by_impact_and_confirm_impact(self):
        self.p.write(
            "decisions/impact.toml",
            "[[decision]]\n"
            'id = "high-one"\n'
            'rule = "High stakes fork."\n'
            'decided_by = "agent:Visual Docs"\n'
            'impact = "high"\n'
            'tags = ["security"]\n'
            'covers = ["tasks.py"]\n\n'
            "[[decision.rejected]]\n"
            'value = "alt-high"\n'
            'why = "other"\n\n'
            "[[decision]]\n"
            'id = "low-one"\n'
            'rule = "Cosmetic fork."\n'
            'decided_by = "agent:Visual Docs"\n'
            'impact = "low"\n'
            'tags = ["layout", "typo"]\n'
            'covers = ["tasks.py"]\n\n'
            "[[decision.rejected]]\n"
            'value = "alt-low"\n'
            'why = "other"\n\n'
            "[[decision]]\n"
            'id = "low-two"\n'
            'rule = "Another cosmetic fork."\n'
            'decided_by = "agent:Visual Docs"\n'
            'impact = "low"\n'
            'covers = ["tasks.py"]\n\n'
            "[[decision.rejected]]\n"
            'value = "alt-low-2"\n'
            'why = "other"\n',
        )
        self.p.commit()
        g = load(self.p.root)
        self.assertEqual(g.nodes["high-one"].impact, "high")
        self.assertEqual(g.nodes["low-one"].tags, ["layout", "typo"])
        html_path = self.p.root / "impact.html"
        code, out = self.p.pdt("review", "--agent-only", "--html", str(html_path))
        self.assertEqual(code, 0, out)
        body = html_path.read_text(encoding="utf-8")
        self.assertIn("High impact", body)
        self.assertIn("Low impact", body)
        self.assertIn("Confirm all low-impact in this group", body)
        self.assertIn('data-impact="low"', body)
        self.assertIn("pdt confirm --impact", body)
        self.assertLess(body.index("High impact"), body.index("Low impact"))
        self.assertIn("security", body)
        self.assertIn('id="f-tag"', body)
        # Markdown review surfaces impact/tags.
        code, out = self.p.pdt("review", "--agent-only")
        self.assertEqual(code, 0, out)
        self.assertIn("Impact: **high**", out)
        self.assertIn("Tags: layout, typo", out)
        # confirm --impact low confirms both low rows; high stays open.
        code, out = self.p.pdt("confirm", "--impact", "low", "--by", "Justin")
        self.assertEqual(code, 0, out)
        self.assertIn("confirmed low-one", out)
        self.assertIn("confirmed low-two", out)
        code, out = self.p.pdt("brief", "--agent-only")
        self.assertEqual(code, 0, out)
        self.assertIn("high-one", out)
        self.assertNotIn("low-one", out)
        self.assertNotIn("low-two", out)
        # Round-trip: rewrite keeps impact/tags.
        from pdt import records
        from pdt.graph import load as load_g
        g2 = load_g(self.p.root)
        records.write_feature(
            g2.nodes["high-one"].path,
            [g2.nodes[i] for i in g2.file_order[g2.nodes["high-one"].path]],
        )
        raw = (self.p.root / "decisions/impact.toml").read_text(encoding="utf-8")
        self.assertIn('impact = "high"', raw)
        self.assertIn("tags = ", raw)

    def test_budget_gate_still_five_by_default(self):
        from pdt.graph import load as load_g
        # Fresh init scaffold keeps budget = 5.
        dest = Path(self._tmp.name) / "budget-root"
        dest.mkdir()
        self.assertEqual(main(["--root", str(dest), "init"]), 0)
        g = load_g(dest)
        self.assertEqual(g.budget, 5)

    def test_explain_examples_impact_load_dump_and_warnings(self):
        self.p.write(
            "decisions/review.toml",
            "[[decision]]\n"
            'id = "with-explain"\n'
            'rule = "Export uses CSV."\n'
            'explain = "Spreadsheets open the file without a converter."\n'
            'impact = "high"\n'
            'decided_by = "agent:Visual Docs"\n'
            'examples = [{ chosen = "fmt = csv", alt = "fmt = json", lang = "py" }]\n'
            'covers = ["tasks.py"]\n\n'
            "[[decision.rejected]]\n"
            'value = "json"\n'
            'why = "Heavier for sheets."\n\n'
            "[[decision]]\n"
            'id = "bare-agent"\n'
            'rule = "Timeouts are 30s."\n'
            'decided_by = "agent:Visual Docs"\n'
            'covers = ["tasks.py"]\n\n'
            "[[decision.rejected]]\n"
            'value = "60s"\n'
            'why = "Slow fail."\n',
        )
        self.p.commit()
        g = load(self.p.root)
        n = g.nodes["with-explain"]
        self.assertEqual(n.explain, "Spreadsheets open the file without a converter.")
        self.assertEqual(n.impact, "high")
        self.assertEqual(len(n.samples), 1)
        self.assertEqual(n.samples[0].chosen, "fmt = csv")
        self.assertEqual(n.samples[0].alt, "fmt = json")
        self.assertEqual(n.samples[0].lang, "py")
        codes = {w.code for w in g.warnings if w.node == "bare-agent"}
        self.assertIn("decision.no-explain", codes)
        self.assertIn("decision.no-example", codes)
        codes_ok = {w.code for w in g.warnings if w.node == "with-explain"}
        self.assertNotIn("decision.no-explain", codes_ok)
        self.assertNotIn("decision.no-example", codes_ok)
        # Round-trip dump keeps explain/examples/impact.
        from pdt import records
        text = records.dump_node(n)
        self.assertIn("explain =", text)
        self.assertIn("impact =", text)
        self.assertIn("examples =", text)
        code, out = self.p.pdt("check", "--only", "bare-agent", "--no-pins")
        self.assertEqual(code, 0, out)
        self.assertIn("WARN decision.no-explain", out)
        self.assertIn("WARN decision.no-example", out)

    def test_walk_next_json_orders_by_impact_and_reject(self):
        self.p.write(
            "decisions/walk.toml",
            "[[decision]]\n"
            'id = "low-one"\n'
            'rule = "Low."\n'
            'explain = "Minor."\n'
            'impact = "low"\n'
            'decided_by = "agent:Visual Docs"\n'
            'examples = ["a vs b"]\n'
            'covers = ["tasks.py"]\n\n'
            "[[decision.rejected]]\n"
            'value = "x"\n'
            'why = "other"\n\n'
            "[[decision]]\n"
            'id = "high-one"\n'
            'rule = "High."\n'
            'explain = "Visible to users."\n'
            'impact = "high"\n'
            'decided_by = "agent:Visual Docs"\n'
            'examples = [{ before = "old", after = "new" }]\n'
            'covers = ["tasks.py"]\n\n'
            "[[decision.rejected]]\n"
            'value = "y"\n'
            'why = "other"\n',
        )
        self.p.commit()
        code, out = self.p.pdt("walk", "--unconfirmed", "--json")
        self.assertEqual(code, 0, out)
        data = json.loads(out)
        self.assertEqual(data["total"], 2)
        self.assertEqual(data["queue"][0]["id"], "high-one")
        self.assertEqual(data["queue"][1]["id"], "low-one")
        self.assertIn("explain", data["queue"][0])
        self.assertTrue(data["queue"][0]["examples"])
        code, out = self.p.pdt("next", "--json", "--skip-low")
        self.assertEqual(code, 0, out)
        one = json.loads(out)
        self.assertFalse(one["done"])
        self.assertEqual(one["decision"]["id"], "high-one")
        self.assertIn("question", one["decision"])
        self.assertIn("alternatives", one["decision"])
        code, out = self.p.pdt("next", "--json", "--skip", "high-one", "low-one")
        self.assertEqual(code, 0, out)
        self.assertTrue(json.loads(out)["done"])
        code, out = self.p.pdt(
            "reject", "high-one", "--by", "Justin", "--note", "prefer the other",
        )
        self.assertEqual(code, 0, out)
        self.assertIn("pending flip high-one", out)
        pending = (self.p.root / "decisions/pending-flips.jsonl").read_text(encoding="utf-8")
        self.assertIn("prefer the other", pending)

    def test_html_review_shows_explain_examples_phone_css(self):
        self.p.write(
            "decisions/phone.toml",
            "[[decision]]\n"
            'id = "phone-one"\n'
            'rule = "Nav is bottom tabs."\n'
            'explain = "Thumbs reach the main nav on a phone."\n'
            'impact = "medium"\n'
            'decided_by = "agent:Visual Docs"\n'
            'examples = [{ chosen = "tabs", alt = "sidebar", lang = "css" }]\n'
            'covers = ["tasks.py"]\n\n'
            "[[decision.rejected]]\n"
            'value = "sidebar"\n'
            'why = "Hard to reach."\n',
        )
        self.p.commit()
        html_path = self.p.root / "phone.html"
        code, out = self.p.pdt("review", "--agent-only", "--html", str(html_path))
        self.assertEqual(code, 0, out)
        body = html_path.read_text(encoding="utf-8")
        self.assertIn("Thumbs reach the main nav", body)
        self.assertIn("class=\"explain\"", body)
        self.assertIn("class=\"examples\"", body)
        self.assertIn("chosen", body.lower())
        self.assertIn("max-width: 40rem", body)
        self.assertIn("overflow-x: hidden", body)
        self.assertIn("--tap:", body)
        self.assertIn("impact-group", body)  # 0.4.1 grouping kept
        self.assertIn("Medium impact", body)
        self.assertNotIn("rej-grid", body)  # old wide grid removed

    def test_brief_is_read_only_and_does_not_run_checks(self):
        import time
        # A check that sleeps would hang the old brief path (run with pins=False).
        slow = py("import time; time.sleep(20)")
        self.p.decision("list-shows-ten", check=slow)
        self.p.commit()
        before = (self.p.root / "decisions").joinpath("confirmed.jsonl")
        t0 = time.monotonic()
        code, out = self.p.pdt("brief")
        elapsed = time.monotonic() - t0
        self.assertEqual(code, 0, out)
        self.assertIn("list-shows-ten", out)
        self.assertIn("picked:", out)
        self.assertLess(elapsed, 3.0, f"brief took {elapsed:.1f}s; it must not run tests")
        self.assertFalse(before.exists())
        # Walk/next likewise only need review status.
        t0 = time.monotonic()
        code, out = self.p.pdt("walk", "--json")
        self.assertEqual(code, 0, out)
        self.assertLess(time.monotonic() - t0, 3.0)
        t0 = time.monotonic()
        code, out = self.p.pdt("next", "--json")
        self.assertEqual(code, 0, out)
        self.assertLess(time.monotonic() - t0, 3.0)


if __name__ == "__main__":
    unittest.main()
