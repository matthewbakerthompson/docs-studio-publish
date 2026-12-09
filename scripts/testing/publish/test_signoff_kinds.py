"""Sign-off kinds and what a full-text fingerprint binds to, on a private copy
of the real governance repository."""

import datetime as dt
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

from docs_studio_publish.governance.board import signoff_report
from docs_studio_publish.governance.config import load_config
from docs_studio_publish.governance.content import read_corpus
from docs_studio_publish.governance.singlesource import Resolver, relation_values
from docs_studio_publish.governance_repo import load_manifest
from docs_studio_publish.record_governance import RecordGovernance

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from governance_corpus import source_root  # noqa: E402

ROOT = source_root()
TODAY = dt.date.today().isoformat()


@unittest.skipIf(ROOT is None, "no governance repository to read")
class SignoffKindsTest(unittest.TestCase):
    RECORD = "AI-07"
    ARGS = dict(decision="approved", board="ARB-TEST", by="Chair", decided=TODAY,
                reference="ARB-TEST item 1", evidence="https://example.invalid/minutes")

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "repo"
        shutil.copytree(ROOT, self.root, ignore=shutil.ignore_patterns(".git", "artifacts", "__pycache__", "register"))
        self.doc = next((self.root / "standards").rglob(f"{self.RECORD}_*.md"))

    def record(self, **options):
        report = signoff_report(self.root, "record", self.RECORD, **dict(self.ARGS, **options))
        self.assertEqual(report["exit_code"], 0, report["report"])
        return report

    def state(self):
        entity = {"id": self.RECORD, "source_path": str(self.doc.relative_to(self.root)).replace("\\", "/")}
        RecordGovernance(load_manifest(self.root)).attach(entity, "standards")
        return entity["signoff"]

    def edit(self, old, new):
        text = self.doc.read_text(encoding="utf-8")
        self.assertEqual(text.count(old), 1, old)
        self.doc.write_text(text.replace(old, new), encoding="utf-8")

    def resolved_text(self):
        config = load_config(self.root)
        corpus = read_corpus(config)
        return Resolver(config, TODAY, relation_values(corpus)).resolve(corpus.get("AI-07")).text

    def test_a_derived_change_keeps_the_approval(self):
        self.record()
        self.edit("#### 5.2.3 Satisfied by Patterns\n\n", "#### 5.2.3 Satisfied by Patterns\n\n- PAT-999 \u2014 Imaginary\n")
        self.assertEqual(self.state()["state"], "approved")

    def test_filling_in_the_organization_keeps_the_approval(self):
        self.record()
        before = self.resolved_text()
        yaml = self.root / "governance.yaml"
        text = yaml.read_text(encoding="utf-8")
        for old, new in (("organization: <YOUR_ORG>", "organization: Example Org"),
                         ("    governance: Architecture Review Board", "    governance: Example Board"),
                         ("  system:\n    name: <YOUR_ORG>", "  system:\n    name: Example Org")):
            self.assertEqual(text.count(old), 1, old)
            text = text.replace(old, new)
        yaml.write_text(text, encoding="utf-8")
        self.assertNotEqual(before, self.resolved_text())  # the settings really reach the text
        self.assertEqual(self.state()["state"], "approved")

    def test_an_edit_to_authored_text_still_makes_it_stale(self):
        self.record()
        self.edit("validated before it is used", "checked before it is used")
        self.assertEqual(self.state()["state"], "stale")


if __name__ == "__main__":
    unittest.main()
