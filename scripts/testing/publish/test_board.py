"""The index writer and the sign-off register, moved here from terrane-governance.

Run against a private copy of the real governance repository: the index this
toolchain writes is the committed one, and a board's sign-off, recorded with
this toolchain's `signoff` command, approves a record only on the text it
approved.
"""

import datetime as dt
import json
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

from docs_studio_publish.governance.board import index_report, prepare, signoff_report
from docs_studio_publish.governance_repo import load_manifest
from docs_studio_publish.record_governance import RecordGovernance

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from governance_corpus import make_adoptable, source_root  # noqa: E402

ROOT = source_root()
TODAY = dt.date.today().isoformat()


@unittest.skipIf(ROOT is None, "no governance repository to read")
class IndexWriterTest(unittest.TestCase):
    def test_the_committed_index_is_the_one_this_toolchain_writes(self):
        report = index_report(ROOT, check=True)
        self.assertEqual(report["exit_code"], 0, report["report"])
        self.assertIn("is current", report["report"][-1])

    def test_writing_it_again_changes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "repo"
            shutil.copytree(ROOT, root, ignore=shutil.ignore_patterns(".git", "artifacts", "__pycache__"))
            before = (root / "index/governance.v1.json").read_bytes()
            self.assertEqual(index_report(root, check=False)["exit_code"], 0)
            self.assertEqual((root / "index/governance.v1.json").read_bytes(), before)


@unittest.skipIf(ROOT is None, "no governance repository to read")
class SignoffRegisterTest(unittest.TestCase):
    RECORD = "AI-07"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "repo"
        shutil.copytree(ROOT, self.root, ignore=shutil.ignore_patterns(".git", "artifacts", "__pycache__", "register"))
        self.doc = next((self.root / "standards").rglob(f"{self.RECORD}_*.md"))

    def record(self, **options):
        args = dict(decision="approved", board="ARB-TEST", by="Chair", decided=TODAY,
                    reference="ARB-TEST item 1", evidence="https://example.invalid/minutes")
        args.update(options)
        report = signoff_report(self.root, "record", self.RECORD, **args)
        self.assertEqual(report["exit_code"], 0, report["report"])
        return report

    def state(self):
        entity = {"id": self.RECORD, "source_path": str(self.doc.relative_to(self.root)).replace("\\", "/")}
        RecordGovernance(load_manifest(self.root)).attach(entity, "standards")
        return entity["signoff"]

    def test_an_approval_on_the_present_text_approves(self):
        self.record()
        self.assertEqual(self.state()["state"], "approved")

    def test_an_edit_after_approval_makes_it_stale(self):
        self.record()
        text = self.doc.read_text(encoding="utf-8")
        self.doc.write_text(text.replace("validated before it is used", "checked before it is used"), encoding="utf-8")
        self.assertEqual(self.state()["state"], "stale")

    def test_a_change_to_what_the_decision_moves_keeps_it(self):
        """Its status and review dates are what a decision moves, so adopting it
        on the board's word does not void the approval that adopted it."""
        make_adoptable(self.root, self.doc)
        self.record(adopt=True)
        self.assertIn("status: Adopted", self.doc.read_text(encoding="utf-8"))
        self.assertEqual(self.state()["state"], "approved")

    def test_without_the_chair_it_is_incomplete(self):
        self.record(no_chair=True)
        self.assertEqual(self.state()["state"], "incomplete")

    def test_an_expired_approval_is_incomplete(self):
        self.record(decided="2020-01-01", expires="2020-06-01")
        state = self.state()
        self.assertEqual(state["state"], "incomplete")
        self.assertIn("expired", " ".join(state["issues"]))

    def test_a_revoked_approval_does_not_approve(self):
        recorded = self.record()
        signoff_id = re.search(r"recorded (\S+):", recorded["report"][0]).group(1)
        report = signoff_report(self.root, "revoke", signoff_id, by="Chair", reason="withdrawn")
        self.assertEqual(report["exit_code"], 0, report["report"])
        self.assertNotEqual(self.state().get("state"), "approved")

    def test_the_latest_decision_on_the_text_wins(self):
        self.record()
        self.record(decision="rejected", board="ARB-TEST-2", reference="ARB-TEST item 2")
        self.assertEqual(self.state()["state"], "declined")

    def test_a_record_with_errors_is_not_signed(self):
        text = self.doc.read_text(encoding="utf-8")
        self.doc.write_text(re.sub(r"(?m)^- R02 \(must\):", "- R01 (must):", text, count=1), encoding="utf-8")
        report = signoff_report(self.root, "record", self.RECORD, decision="approved", board="ARB", by="Chair",
                                decided=TODAY, reference="r", evidence="e")
        self.assertNotEqual(report["exit_code"], 0)
        self.assertIn("a board signs off a document that checks", " ".join(report["report"]))

    def test_the_signoff_file_is_the_registers_format(self):
        self.record()
        files = list((self.root / "register/signoffs").glob("*.json"))
        self.assertEqual(len(files), 1)
        data = json.loads(files[0].read_text(encoding="utf-8"))
        self.assertEqual(data["format"], "governance-signoff/2")
        self.assertEqual(data["kind"], "board")
        board = prepare(self.root)
        self.assertEqual(data["approval_sha256"], board.digests[self.RECORD])
        self.assertEqual(data["requirements_sha256"], board.requirements[self.RECORD])


if __name__ == "__main__":
    unittest.main()
