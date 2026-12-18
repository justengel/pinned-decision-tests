"""0.7.0: opt-in patches, mutate, flexible notes, file-scoped brief, decisions.toml."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tests.test_pdt import PAGE_HOLDS_10, Project, q  # noqa: E402


class Pdt070Test(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.p = Project(Path(self._tmp.name))

    def tearDown(self):
        self._tmp.cleanup()

    def test_check_passes_without_a_patch(self):
        self.p.decision("list-shows-ten", check=PAGE_HOLDS_10)
        self.p.commit()
        code, out = self.p.pdt("check")
        self.assertEqual(code, 0, out)
        self.assertIn("passes", out)
        self.assertNotIn("rejected.no-patch", out)
        self.assertNotIn("no patch for", out)

    def test_named_patch_file_still_required_when_declared(self):
        self.p.write(
            "decisions/listing.toml",
            "[[decision]]\n"
            'id = "list-shows-ten"\n'
            'rule = "A list page shows 10 tasks."\n'
            f"check = {q(PAGE_HOLDS_10)}\n"
            'covers = ["tasks.py"]\n\n'
            "[[decision.rejected]]\n"
            'value = "25"\n'
            'why = "too long"\n'
            'patch = "missing.25.patch"\n',
        )
        self.p.commit()
        code, out = self.p.pdt("check")
        self.assertEqual(code, 1, out)
        self.assertIn("rejected.no-patch", out)

    def test_mutate_pins_when_the_rejected_string_fails_the_check(self):
        self.p.write(
            "decisions/listing.toml",
            "[[decision]]\n"
            'id = "list-shows-ten"\n'
            'rule = "A list page shows 10 tasks."\n'
            f"check = {q(PAGE_HOLDS_10)}\n"
            'covers = ["tasks.py"]\n\n'
            "[[decision.rejected]]\n"
            'value = "25"\n'
            'why = "too long for a short screen"\n'
            'mutate = { file = "tasks.py", replace = "PAGE = 10", with = "PAGE = 25" }\n',
        )
        self.p.commit()
        code, out = self.p.pdt("check")
        self.assertEqual(code, 0, out)
        self.assertIn("pinned (25 fails)", out)

    def test_mutate_that_does_not_match_uniquely_fails(self):
        self.p.write(
            "decisions/listing.toml",
            "[[decision]]\n"
            'id = "list-shows-ten"\n'
            'rule = "A list page shows 10 tasks."\n'
            f"check = {q(PAGE_HOLDS_10)}\n"
            'covers = ["tasks.py"]\n\n'
            "[[decision.rejected]]\n"
            'value = "25"\n'
            'why = "too long"\n'
            'mutate = { file = "tasks.py", replace = "PAGE = 99", with = "PAGE = 25" }\n',
        )
        self.p.commit()
        code, out = self.p.pdt("check")
        self.assertEqual(code, 1, out)
        self.assertIn("mutate", out.lower())

    def test_legacy_patch_still_pins(self):
        self.p.decision("list-shows-ten", check=PAGE_HOLDS_10)
        self.p.commit()
        self.p.edit("PAGE = 10", "PAGE = 25")
        code, out = self.p.pdt("alt", "list-shows-ten", "25")
        self.assertEqual(code, 0, out)
        self.p.commit("alt")
        code, out = self.p.pdt("check")
        self.assertEqual(code, 0, out)
        self.assertIn("pinned (25 fails)", out)

    def test_flexible_notes_do_not_fail_gate(self):
        self.p.decision("list-shows-ten", check=PAGE_HOLDS_10)
        rec = self.p.root / "decisions/listing.toml"
        rec.write_text(
            rec.read_text(encoding="utf-8")
            + "\n[[flexible]]\n"
            'id = "prefer-short-helpers"\n'
            'rule = "Prefer short helper names when the API stays the same."\n'
            'covers = ["tasks.py"]\n',
            encoding="utf-8",
        )
        self.p.commit()
        self.assertEqual(self.p.pdt("confirm", "list-shows-ten", "--by", "alice")[0], 0)
        code, out = self.p.pdt("check", "--gate")
        self.assertEqual(code, 0, out)
        self.assertIn("FLEXIBLE", out)
        self.assertIn("prefer-short-helpers", out)
        brief = self.p.pdt("brief")
        self.assertEqual(brief[0], 0)
        self.assertIn("Flexible notes", brief[1])
        self.assertIn("prefer-short-helpers", brief[1])

    def test_binding_flexible_decision_skips_gate_confirm(self):
        self.p.write(
            "decisions/listing.toml",
            "[[decision]]\n"
            'id = "note-page-size"\n'
            'rule = "A list page currently shows 10 tasks."\n'
            'binding = "flexible"\n'
            'covers = ["tasks.py"]\n\n'
            "[[decision.rejected]]\n"
            'value = "25"\n'
            'why = "might revisit later"\n',
        )
        self.p.commit()
        code, out = self.p.pdt("check", "--gate")
        self.assertEqual(code, 0, out)
        self.assertIn("FLEXIBLE", out)

    def test_file_scoped_brief_returns_covering_decided_rules(self):
        self.p.write("other.py", "VALUE = 1\n")
        self.p.write(
            "decisions/listing.toml",
            "[[decision]]\n"
            'id = "list-shows-ten"\n'
            'rule = "A list page shows 10 tasks."\n'
            'covers = ["tasks.py"]\n\n'
            "[[decision.rejected]]\nvalue = \"25\"\nwhy = \"long\"\n\n"
            "[[decision]]\n"
            'id = "other-limit"\n'
            'rule = "Other files use VALUE 1."\n'
            'covers = ["other.py"]\n\n'
            "[[decision.rejected]]\nvalue = \"2\"\nwhy = \"other\"\n\n"
            "[[flexible]]\n"
            'id = "style-note"\n'
            'rule = "Keep helpers short."\n'
            'covers = ["tasks.py"]\n',
        )
        self.p.commit()
        code, out = self.p.pdt("brief", "tasks.py")
        self.assertEqual(code, 0, out)
        self.assertIn("list-shows-ten", out)
        self.assertIn("Decided (load-bearing)", out)
        self.assertNotIn("other-limit", out)
        self.assertIn("style-note", out)
        code, out = self.p.pdt("brief", "--files", "other.py")
        self.assertEqual(code, 0, out)
        self.assertIn("other-limit", out)
        self.assertNotIn("list-shows-ten", out)

    def test_init_and_capture_default_to_decisions_toml(self):
        dest = Path(self._tmp.name) / "fresh"
        dest.mkdir()
        from pdt.cli import main
        self.assertEqual(main(["--root", str(dest), "init"]), 0)
        self.assertTrue((dest / "decisions" / "decisions.toml").is_file())
        notes = dest / "notes.md"
        notes.write_text("- spoken-limit: Keep the spoken limit at 3.\n", encoding="utf-8")
        code, out = self.p.pdt("capture", str(notes))
        # capture needs an existing decisions/ in self.p
        self.assertIn(code, (0, 1), out)
        captured = (self.p.root / "decisions/decisions.toml").read_text(encoding="utf-8")
        self.assertIn("spoken-limit", captured)

    def test_multi_file_records_still_load(self):
        self.p.decision("list-shows-ten", check=PAGE_HOLDS_10)
        self.p.write(
            "decisions/security.toml",
            "[[constraint]]\n"
            'id = "no-plaintext-secrets"\n'
            'rule = "Secrets are not stored in source."\n',
        )
        self.p.commit()
        from pdt.graph import load
        g = load(self.p.root)
        self.assertIn("list-shows-ten", g.nodes)
        self.assertIn("no-plaintext-secrets", g.nodes)

    def test_root_decisions_toml_is_loaded(self):
        dest = Path(self._tmp.name) / "rootfile"
        dest.mkdir()
        import subprocess
        subprocess.run(["git", "init", "-q"], cwd=dest, check=True)
        (dest / "decisions.toml").write_text(
            "[[constraint]]\n"
            'id = "root-rule"\n'
            'rule = "Root decisions.toml is a valid record file."\n',
            encoding="utf-8",
        )
        from pdt.cli import main
        import io, contextlib
        buf = io.BytesIO()
        wrapper = io.TextIOWrapper(buf, encoding="utf-8")
        with contextlib.redirect_stdout(wrapper):
            code = main(["--root", str(dest), "check"])
        wrapper.flush()
        out = buf.getvalue().decode("utf-8")
        self.assertEqual(code, 0, out)
        self.assertIn("root-rule", out)


if __name__ == "__main__":
    unittest.main()
