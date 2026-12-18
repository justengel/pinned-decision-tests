"""0.6.0: uncovered gate, lifecycle, forbid, asserts, docs, capture."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tests.test_pdt import PAGE_HOLDS_10, Project, py  # noqa: E402


class Pdt060Test(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.p = Project(Path(self._tmp.name))

    def tearDown(self):
        self._tmp.cleanup()

    def _pin_page(self) -> None:
        self.p.decision("list-shows-ten", check=PAGE_HOLDS_10)
        self.p.commit()
        self.p.edit("PAGE = 10", "PAGE = 25")
        code, out = self.p.pdt("alt", "list-shows-ten", "25")
        self.assertEqual(code, 0, out)
        self.p.commit("alt")

    def test_covers_missing_fails_check(self):
        self.p.write(
            "decisions/listing.toml",
            "[[decision]]\n"
            'id = "list-shows-ten"\n'
            'rule = "A list page shows 10 tasks."\n'
            'covers = ["gone.py"]\n\n'
            "[[decision.rejected]]\n"
            'value = "25"\n'
            'why = "too long"\n',
        )
        self.p.commit()
        code, out = self.p.pdt("check")
        self.assertEqual(code, 1, out)
        self.assertIn("covers.missing", out)

    def test_uncovered_watch_fails_gate(self):
        self._pin_page()
        self.p.write(
            "decisions/config.toml",
            'budget = 5\ntimeout = 60\nwatch = ["*.py"]\n',
        )
        self.p.write("extra.py", "VALUE = 1\n")
        self.p.commit("extra")
        self.assertEqual(self.p.pdt("confirm", "list-shows-ten", "--by", "alice")[0], 0)
        code, out = self.p.pdt("check", "--gate")
        self.assertEqual(code, 1, out)
        self.assertIn("uncovered: extra.py", out)
        # Covering the new file clears the gate.
        rec = self.p.root / "decisions/listing.toml"
        rec.write_text(
            rec.read_text().replace('covers = ["tasks.py"]', 'covers = ["tasks.py", "extra.py"]'),
            encoding="utf-8",
        )
        # Meaning unchanged; confirmation still matches. covers changed → stale on gate.
        code, out = self.p.pdt("check", "--gate", "--uncovered", "*.py")
        self.assertNotIn("uncovered: extra.py", out)

    def test_proposal_needs_no_patch_or_rejected(self):
        self.p.write(
            "decisions/talk.toml",
            "[[decision]]\n"
            'id = "spoken-page-size"\n'
            'rule = "Keep the spoken page size at 10."\n'
            'status = "proposal"\n',
        )
        self.p.commit()
        code, out = self.p.pdt("check")
        self.assertEqual(code, 0, out)
        self.assertIn("spoken-page-size", out)
        self.assertIn("proposal-incomplete", out)

    def test_retired_tombstone_skips_gate_and_keeps_rule(self):
        self._pin_page()
        rec = self.p.root / "decisions/listing.toml"
        rec.write_text(
            rec.read_text() + "\nstatus = \"retired\"\n",
            encoding="utf-8",
        )
        # status after rejected tables may attach to the last table; write cleanly.
        self.p.write(
            "decisions/listing.toml",
            "[[assumption]]\nid = \"screen-rows\"\ntext = \"Output is read on a short screen.\"\n\n"
            "[[decision]]\n"
            'id = "list-shows-ten"\n'
            'rule = "A list page shows 10 tasks."\n'
            'why = "fits a short screen"\n'
            'status = "retired"\n'
            'covers = ["tasks.py"]\n\n'
            "[[decision.rejected]]\n"
            'value = "25"\n'
            'why = "too long for a short screen"\n'
            'patch = "list-shows-ten.25.patch"\n',
        )
        code, out = self.p.pdt("check", "--gate")
        self.assertEqual(code, 0, out)
        self.assertIn("RETIRED", out)
        summary = self.p.pdt("summary")
        self.assertEqual(summary[0], 0)
        self.assertIn("[retired]", summary[1])
        self.assertIn("A list page shows 10 tasks.", summary[1])

    def test_supersedes_requires_retired_target(self):
        self.p.write(
            "decisions/listing.toml",
            "[[decision]]\n"
            'id = "old-page"\n'
            'rule = "A list page shows 10 tasks."\n'
            'covers = ["tasks.py"]\n\n'
            "[[decision.rejected]]\nvalue = \"25\"\nwhy = \"long\"\n\n"
            "[[decision]]\n"
            'id = "new-page"\n'
            'rule = "A list page shows 8 tasks."\n'
            'supersedes = ["old-page"]\n'
            'covers = ["tasks.py"]\n\n'
            "[[decision.rejected]]\nvalue = \"10\"\nwhy = \"old\"\n",
        )
        code, out = self.p.pdt("check")
        self.assertEqual(code, 1, out)
        self.assertIn("supersedes.active", out)

    def test_ledger_orphan_and_dedupe(self):
        self._pin_page()
        self.assertEqual(self.p.pdt("confirm", "list-shows-ten", "--by", "alice")[0], 0)
        ledger = self.p.root / "decisions/confirmed.jsonl"
        row = ledger.read_text(encoding="utf-8").strip()
        ledger.write_text(row + "\n" + row + "\n" + json.dumps({
            "id": "deleted-decision", "hash": "abc", "content": "",
            "by": "alice", "at": "2020-01-01T00:00:00Z", "fp": True,
        }) + "\n", encoding="utf-8")
        code, out = self.p.pdt("check")
        self.assertEqual(code, 1, out)
        self.assertIn("deleted-decision", out)
        self.assertIn("id is gone", out)
        lines = [ln for ln in ledger.read_text(encoding="utf-8").splitlines() if ln.strip()]
        ids = [json.loads(ln)["id"] for ln in lines]
        self.assertEqual(ids.count("list-shows-ten"), 1)

    def test_constraint_reword_needs_reconfirm(self):
        self.p.write(
            "decisions/rules.toml",
            "[[constraint]]\n"
            'id = "prices-are-cents"\n'
            'rule = "Prices are integer cents."\n'
            'why = "no floats"\n',
        )
        self.p.commit()
        self.assertEqual(self.p.pdt("confirm", "prices-are-cents", "--by", "alice")[0], 0)
        code, out = self.p.pdt("check")
        self.assertEqual(code, 0, out)
        rec = self.p.root / "decisions/rules.toml"
        rec.write_text(rec.read_text().replace("integer cents", "decimal dollars"), encoding="utf-8")
        code, out = self.p.pdt("check")
        self.assertEqual(code, 1, out)
        self.assertIn("fingerprint no longer matches", out)

    def test_forbid_plain_text(self):
        self.p.write(
            "decisions/listing.toml",
            "[[decision]]\n"
            'id = "list-shows-ten"\n'
            'rule = "A list page shows 10 tasks."\n'
            'covers = ["tasks.py"]\n'
            'forbid = [{ pattern = "PAGE = 25", paths = ["tasks.py"] }]\n\n'
            "[[decision.rejected]]\n"
            'value = "25"\n'
            'why = "too long"\n',
        )
        self.p.commit()
        code, out = self.p.pdt("check")
        self.assertEqual(code, 0, out)
        self.p.edit("PAGE = 10", "PAGE = 25")
        code, out = self.p.pdt("check")
        self.assertEqual(code, 1, out)
        self.assertIn("forbid", out)
        self.assertIn("PAGE = 25", out)

    def test_assert_json_equals_and_doc_contains(self):
        self.p.write("config.json", '{"page": {"size": 10}}\n')
        self.p.write("DESIGN.md", "# Listing\n\nA page shows 10 tasks.\n")
        self.p.write(
            "decisions/listing.toml",
            "[[assert]]\n"
            'id = "page-size-matches"\n'
            'left = { file = "config.json", json = "page.size" }\n'
            "right = { value = 10 }\n\n"
            "[[assert]]\n"
            'id = "page-size-in-doc"\n'
            'left = { value = "10 tasks" }\n'
            'right = { file = "DESIGN.md", contains = true }\n',
        )
        self.p.commit()
        code, out = self.p.pdt("check")
        self.assertEqual(code, 0, out)
        self.p.write("config.json", '{"page": {"size": 25}}\n')
        code, out = self.p.pdt("check")
        self.assertEqual(code, 1, out)
        self.assertIn("page-size-matches", out)

    def test_docs_link_and_retired_mention(self):
        self.p.write("DESIGN.md", "# Listing\n\nSee list-shows-ten.\n")
        self.p.write(
            "decisions/listing.toml",
            "[[decision]]\n"
            'id = "list-shows-ten"\n'
            'rule = "A list page shows 10 tasks."\n'
            'status = "retired"\n'
            'docs = ["DESIGN.md#Listing"]\n'
            'covers = ["tasks.py"]\n\n'
            "[[decision.rejected]]\nvalue = \"25\"\nwhy = \"long\"\n",
        )
        self.p.commit()
        code, out = self.p.pdt("check", "--docs")
        self.assertEqual(code, 1, out)
        self.assertIn("retired id still mentioned", out)
        self.p.write("DESIGN.md", "# Other\n\nNothing here.\n")
        code, out = self.p.pdt("check", "--docs")
        self.assertEqual(code, 1, out)
        self.assertIn("section not found", out)

    def test_render_rewrites_marked_blocks(self):
        self.p.write(
            "decisions/listing.toml",
            "[[decision]]\n"
            'id = "list-shows-ten"\n'
            'rule = "A list page shows 10 tasks."\n'
            'covers = ["tasks.py"]\n\n'
            "[[decision.rejected]]\nvalue = \"25\"\nwhy = \"long\"\n",
        )
        self.p.write(
            "DESIGN.md",
            "# Listing\n\n<!-- pdt:begin id=list-shows-ten -->\nold\n<!-- pdt:end -->\n",
        )
        self.p.commit()
        code, out = self.p.pdt("render", "DESIGN.md")
        self.assertEqual(code, 0, out)
        body = (self.p.root / "DESIGN.md").read_text(encoding="utf-8")
        self.assertIn("A list page shows 10 tasks.", body)
        self.assertNotIn("\nold\n", body)
        self.assertIn("<!-- pdt:begin id=list-shows-ten -->", body)

    def test_diff_against_branch(self):
        self.p.write(
            "decisions/listing.toml",
            "[[decision]]\n"
            'id = "list-shows-ten"\n'
            'rule = "A list page shows 10 tasks."\n'
            'covers = ["tasks.py"]\n\n'
            "[[decision.rejected]]\nvalue = \"25\"\nwhy = \"long\"\n",
        )
        self.p.commit("base")
        self.p.git("branch", "base-branch")
        rec = self.p.root / "decisions/listing.toml"
        rec.write_text(rec.read_text().replace("10 tasks", "8 tasks"), encoding="utf-8")
        code, out = self.p.pdt("diff", "--against", "base-branch")
        self.assertEqual(code, 0, out)
        self.assertIn("reworded: list-shows-ten", out)

    def test_capture_proposals_dedupe_and_contradict(self):
        self.p.write(
            "decisions/listing.toml",
            "[[decision]]\n"
            'id = "list-shows-ten"\n'
            'rule = "A list page shows 10 tasks."\n'
            'covers = ["tasks.py"]\n\n'
            "[[decision.rejected]]\nvalue = \"25\"\nwhy = \"long\"\n",
        )
        notes = self.p.root / "notes.md"
        notes.write_text(
            "- list-shows-ten: A list page shows 8 tasks.\n"
            "- spoken-limit: Keep the spoken limit at 3.\n"
            "- prefer-25: Use 25 because it is wider. rejected: 10\n",
            encoding="utf-8",
        )
        self.p.commit()
        code, out = self.p.pdt("capture", str(notes), "--source", "standup")
        self.assertEqual(code, 1, out)  # contradictions / dupes
        self.assertIn("already recorded", out)
        captured = (self.p.root / "decisions/decisions.toml").read_text(encoding="utf-8")
        self.assertIn('status = "proposal"', captured)
        self.assertIn("spoken-limit", captured)
        self.assertNotIn("decided_by", captured)
        self.assertIn("Captured from standup", captured)

    def test_pre_commit_template_runs_gate(self):
        text = (ROOT / "templates" / "pre-commit-pdt-check").read_text(encoding="utf-8")
        self.assertIn("pdt check --gate", text)


if __name__ == "__main__":
    unittest.main()
