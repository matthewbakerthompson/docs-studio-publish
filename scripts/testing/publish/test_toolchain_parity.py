"""The two toolchains read the same governance the same way.

docs-studio-publish publishes the governance repository and terrane-governance
checks and indexes it, and terrane reads that index. If the two ever read a
document differently -- a different status, a different requirement id, a
different list of what a pattern satisfies -- an architect would see one
answer in terrane and an auditor another in the GRC tool, both from the same
commit. These tests read the real governance repository with both and require
the answers to agree.

terrane-governance is found as `TERRANE_GOVERNANCE_ROOT`, else a sibling
checkout; the governance repository as the corpus tests find it. With either
missing the tests skip and say why.
"""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

from docs_studio_publish.config import read_config_file
from docs_studio_publish.governance_repo import apply_manifest, load_manifest
from docs_studio_publish.lifecycle import CANONICAL_STATUSES, GovernancePolicy, resolve_entity_status
from docs_studio_publish.parsing import parse_individual_principles, parse_individual_standards, parse_patterns

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from governance_corpus import TOOLCHAIN_ROOT, source_root  # noqa: E402

TG_ENV = "TERRANE_GOVERNANCE_ROOT"


def _terrane_governance():
    given = os.environ.get(TG_ENV)
    for candidate in ([Path(given)] if given else []) + [TOOLCHAIN_ROOT.parent / "terrane-governance"]:
        if (candidate / "terrane_governance" / "__init__.py").is_file():
            if str(candidate) not in sys.path:
                sys.path.insert(0, str(candidate))
            import terrane_governance.content as content  # noqa: E402
            import terrane_governance.config as config  # noqa: E402
            import terrane_governance.lifecycle as lifecycle  # noqa: E402
            return content, config, lifecycle
    return None


TG = _terrane_governance()
ROOT = source_root()


@unittest.skipIf(TG is None, f"terrane-governance not found ({TG_ENV} or a sibling checkout)")
class LifecycleVocabularyParityTest(unittest.TestCase):
    WORDS = ("", "Draft", "WIP", "work in progress", "Proposed", "In review", "Under review", "review",
             "Candidate", "Active", "Approved", "Adopted", "Deferred", "On hold", "Not adopted",
             "Deprecated", "Sunset", "Retired", "Superseded", "Withdrawn", "Nonsense")

    def test_the_vocabularies_are_the_same_six_words(self):
        _, _, lifecycle = TG
        self.assertEqual(set(lifecycle.VOCABULARY), set(CANONICAL_STATUSES))

    def test_every_authored_word_reads_as_the_same_status(self):
        _, _, lifecycle = TG
        policy = GovernancePolicy()
        for word in self.WORDS:
            with self.subTest(word=word):
                self.assertEqual(policy.resolve(word).status, lifecycle.resolve(word).governed)

    def test_the_same_statuses_are_in_force(self):
        _, _, lifecycle = TG
        from docs_studio_publish.lifecycle import is_in_force

        for word in CANONICAL_STATUSES:
            with self.subTest(word=word):
                self.assertEqual(is_in_force({"status": word}), lifecycle.resolve(word).in_force)


@unittest.skipIf(TG is None, f"terrane-governance not found ({TG_ENV} or a sibling checkout)")
@unittest.skipIf(ROOT is None, "no governance repository to read")
class GovernanceRepositoryParityTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        content, config, lifecycle = TG
        cls.tg_config = config.load_config(ROOT)
        cls.tg = content.read_corpus(cls.tg_config)
        cls.tg_resolve = staticmethod(lifecycle.resolve)

        manifest = load_manifest(ROOT)
        cfg = apply_manifest(read_config_file(manifest.publish_config), manifest)
        src = cfg["source_of_truth"]
        cls.policy = GovernancePolicy.from_mapping(cfg.get("governance"))
        cls.principles = {p["id"]: p for p in parse_individual_principles(src["principles_individual_glob"], root=ROOT)}
        cls.standards = {s["id"]: s for s in parse_individual_standards(src["standards_individual_glob"], root=ROOT)}
        cls.patterns = {p["id"]: p for p in parse_patterns(src["patterns_glob"], root=ROOT)}

    def tg_of(self, kind):
        return {r.id: r for r in self.tg.of(kind)}

    def test_both_find_the_same_records(self):
        for kind, ours in (("principle", self.principles), ("standard", self.standards), ("pattern", self.patterns)):
            with self.subTest(kind=kind):
                self.assertEqual(sorted(ours), sorted(self.tg_of(kind)))

    def test_every_record_has_the_same_governed_status(self):
        for kind, ours in (("principle", self.principles), ("standard", self.standards), ("pattern", self.patterns)):
            theirs = self.tg_of(kind)
            for rid, entity in ours.items():
                with self.subTest(record=rid):
                    mine = resolve_entity_status({"status": entity.get("status")}, self.policy).status
                    self.assertEqual(mine, self.tg_resolve(theirs[rid].status, self.tg_config.lifecycle).governed)

    def test_every_standard_has_the_same_requirements(self):
        theirs = self.tg_of("standard")
        for sid, standard in self.standards.items():
            with self.subTest(standard=sid):
                mine = [(r["id"], r["obligation"], r["text"].replace("`", "")) for r in standard["requirements"]]
                tg = [(r["id"], r["obligation"], r["text"].replace("`", "")) for r in theirs[sid].requirements]
                self.assertEqual(mine, tg)

    def test_every_standard_derives_from_the_same_principles(self):
        theirs = self.tg_of("standard")
        for sid, standard in self.standards.items():
            with self.subTest(standard=sid):
                self.assertEqual(sorted(standard["derived_principle_ids"]), sorted(theirs[sid].derived_from))

    def test_every_pattern_satisfies_the_same_standards(self):
        theirs = self.tg_of("pattern")
        for pid, pattern in self.patterns.items():
            with self.subTest(pattern=pid):
                self.assertEqual(sorted(pattern["satisfies_standard_ids"]), sorted(theirs[pid].satisfies))
                self.assertEqual(sorted(pattern["derived_principle_ids"]), sorted(theirs[pid].derived_from))


#: The same refusal, in each toolchain's words.
ADOPTION_REASONS = {
    "adopted.placeholder": "adopted_organization_unnamed",
    "doctype.required_chunk": "adopted_missing_required_chunks",
    "signoff.missing": "adopted_signoff_missing",
    "signoff.stale": "adopted_signoff_missing",
    "single_source.unresolved_variable": "adopted_unresolved_variables",
    "adopted.review_dates": "adopted_review_dates_missing",
}


@unittest.skipIf(TG is None, f"terrane-governance not found ({TG_ENV} or a sibling checkout)")
@unittest.skipIf(ROOT is None, "no governance repository to read")
class AdoptionVerdictParityTest(unittest.TestCase):
    """An owner adopts one standard and deprecates another on a copy of the
    repository: both toolchains must refuse the same records for the same
    reasons, since either one's verdict alone decides what becomes a control."""

    CHANGES = {"SEC-03": "Adopted", "SEC-04": "Deprecated"}

    @classmethod
    def setUpClass(cls):
        import re
        import shutil
        import subprocess
        import tempfile

        cls.tmp = tempfile.TemporaryDirectory()
        root = Path(cls.tmp.name) / "repo"
        shutil.copytree(ROOT, root, ignore=shutil.ignore_patterns(".git", "artifacts", "__pycache__"))
        for path in (root / "standards").rglob("*.md"):
            sid = path.name.split("_", 1)[0]
            if sid in cls.CHANGES:
                text = path.read_text(encoding="utf-8")
                path.write_text(re.sub(r"(?m)^status: .*$", f"status: {cls.CHANGES[sid]}", text, count=1),
                                encoding="utf-8")

        tg_root = Path(sys.modules["terrane_governance"].__file__).resolve().parents[1]
        run = subprocess.run([sys.executable, "-m", "terrane_governance", "check", "--root", str(root)],
                             cwd=str(tg_root), capture_output=True, text=True, encoding="utf-8")
        cls.tg = set()
        for line in run.stdout.splitlines() + run.stderr.splitlines():
            m = re.match(r"^error: ([A-Z]{2,6}-\d{2,3}): .*\[([a-z_.]+)\]$", line.strip())
            if m and m.group(2) in ADOPTION_REASONS:
                cls.tg.add((m.group(1), ADOPTION_REASONS[m.group(2)]))

        from docs_studio_publish.lifecycle import apply_status
        from docs_studio_publish.quality import evaluate_model_quality
        from docs_studio_publish.record_governance import RecordGovernance

        manifest = load_manifest(root)
        cfg = apply_manifest(read_config_file(manifest.publish_config), manifest)
        policy = GovernancePolicy.from_mapping(cfg.get("governance"))
        standards = parse_individual_standards(cfg["source_of_truth"]["standards_individual_glob"], root=root)
        for entity in standards:
            apply_status(entity, policy)
        RecordGovernance(manifest).attach_all({"standards": standards})
        report = evaluate_model_quality({"principles": [], "standards": standards, "patterns": []}, policy)
        cls.dsp = {(f.entity_id, f.code) for f in report.errors if f.code in ADOPTION_REASONS.values()}

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_both_refuse_the_same_records_for_the_same_reasons(self):
        self.assertTrue(self.dsp, "the simulated adoption should be refused")
        self.assertEqual(self.dsp, self.tg)

    def test_a_deprecated_standard_is_held_to_the_bar_in_both(self):
        self.assertIn(("SEC-04", "adopted_signoff_missing"), self.dsp)
        self.assertIn(("SEC-04", "adopted_signoff_missing"), self.tg)


@unittest.skipIf(TG is None, f"terrane-governance not found ({TG_ENV} or a sibling checkout)")
@unittest.skipIf(ROOT is None, "no governance repository to read")
class AdoptionAcceptedParityTest(unittest.TestCase):
    """The whole path, on a copy: the organization is named, AI-07 places its
    governance blocks and fills its version control record, and the board signs
    it off with terrane-governance's own command, adopting it. Both toolchains
    must then accept it, and both must refuse it again once its text changes."""

    @classmethod
    def setUpClass(cls):
        import json
        import re
        import shutil
        import subprocess
        import tempfile

        cls.tmp = tempfile.TemporaryDirectory()
        root = cls.root = Path(cls.tmp.name) / "repo"
        shutil.copytree(ROOT, root, ignore=shutil.ignore_patterns(".git", "artifacts", "__pycache__", "register"))
        manifest_path = root / "governance.yaml"
        manifest_path.write_text(manifest_path.read_text(encoding="utf-8").replace("<YOUR_ORG>", "Example Financial"),
                                 encoding="utf-8")
        blocks = next(d["required_chunk_ids"] for d in json.loads(
            (root / "schemas/doctype_registry.v1.json").read_text(encoding="utf-8"))["doctypes"] if d["id"] == "ea_standard")
        cls.doc = next((root / "standards").rglob("AI-07_*.md"))
        text = cls.doc.read_text(encoding="utf-8")
        missing = [c for c in blocks if "{{chunk:%s}}" % c not in text]
        if missing:
            text = text.rstrip() + "\n\n" + "\n\n".join("{{chunk:%s}}" % c for c in missing) + "\n"
        text = text.replace("\nversion: v0.1\n", '\nversion: v1.0\nchange_type: major\nsupersedes_version: "v0.1"\n'
                            'effective_date: "2027-01-04"\nnext_review_date: "2028-01-04"\n', 1)
        text = text.replace("\nowner: InfoSec\n", "\nowner: Information Security\n", 1)
        cls.doc.write_text(text, encoding="utf-8")
        cls.tg_root = Path(sys.modules["terrane_governance"].__file__).resolve().parents[1]
        cls.tg_cli(["signoff", "record", "AI-07", "--root", str(root), "--decision", "approved",
                    "--board", "ARB-TEST", "--by", "Chair", "--decided", __import__("datetime").date.today().isoformat(),
                    "--reference", "ARB-TEST item 1", "--evidence", "https://example.invalid/minutes", "--adopt"])
        cls.tg_cli(["index", "--root", str(root)])

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    @classmethod
    def tg_cli(cls, args):
        import subprocess

        return subprocess.run([sys.executable, "-m", "terrane_governance", *args], cwd=str(cls.tg_root),
                              capture_output=True, text=True, encoding="utf-8")

    def tg_errors(self):
        import re

        run = self.tg_cli(["check", "--root", str(self.root)])
        return {m.group(1) for m in (re.match(r"^error: ([A-Z]{2,6}-\d{2,3}): ", line)
                                     for line in run.stdout.splitlines() + run.stderr.splitlines()) if m}

    def dsp_errors(self):
        from docs_studio_publish.lifecycle import apply_status
        from docs_studio_publish.quality import evaluate_model_quality
        from docs_studio_publish.record_governance import RecordGovernance

        manifest = load_manifest(self.root)
        cfg = apply_manifest(read_config_file(manifest.publish_config), manifest)
        policy = GovernancePolicy.from_mapping(cfg.get("governance"))
        standards = parse_individual_standards(cfg["source_of_truth"]["standards_individual_glob"], root=self.root)
        for entity in standards:
            apply_status(entity, policy)
        RecordGovernance(manifest).attach_all({"standards": standards})
        report = evaluate_model_quality({"principles": [], "standards": standards, "patterns": []}, policy)
        # Adoption findings only: this model holds the standards alone, so their
        # links to principles do not resolve here.
        return {f.entity_id for f in report.errors if f.code.startswith("adopted_")}

    def test_1_both_accept_the_adopted_standard(self):
        self.assertIn("status: Adopted", self.doc.read_text(encoding="utf-8"))
        self.assertNotIn("AI-07", self.tg_errors())
        self.assertNotIn("AI-07", self.dsp_errors())

    def test_2_an_edit_after_approval_is_refused_by_both(self):
        """The sign-off binds to the text it approved, and both toolchains now
        compute the same digest, so both refuse the edited record."""
        original = self.doc.read_text(encoding="utf-8")
        self.addCleanup(self.doc.write_text, original, encoding="utf-8")
        self.doc.write_text(original.replace("validated before it is used", "checked before it is used"),
                            encoding="utf-8")
        self.assertIn("AI-07", self.tg_errors())
        self.assertIn("AI-07", self.dsp_errors())


@unittest.skipIf(TG is None, f"terrane-governance not found ({TG_ENV} or a sibling checkout)")
@unittest.skipIf(ROOT is None, "no governance repository to read")
class MovedCodeParityTest(unittest.TestCase):
    """The index writer and the sign-off digest moved into this toolchain
    (decision 0003); while terrane-governance still exists they must agree
    with it exactly."""

    def test_the_index_is_byte_identical(self):
        content, config, _ = TG
        import terrane_governance.index as tg_index
        from docs_studio_publish.governance import config as dsp_config, content as dsp_content
        from docs_studio_publish.governance import index as dsp_index

        theirs = tg_index.render_index(tg_index.build_index(content.read_corpus(config.load_config(ROOT)))[0])
        ours = dsp_index.render_index(dsp_index.build_index(dsp_content.read_corpus(dsp_config.load_config(ROOT)))[0])
        self.assertEqual(ours, theirs)

    def test_every_legacy_approval_digest_is_identical(self):
        """terrane-governance wrote `governance-signoff/1` files, and those
        stand on the legacy digest (`signoffs.legacy_digest`), so that is the
        digest that must still agree with it exactly. The current fingerprint
        masks derived text and leaves organization settings as names, so it
        differs from terrane-governance's by design."""
        import datetime as dt

        from terrane_governance.build import run

        from docs_studio_publish.governance.config import load_config
        from docs_studio_publish.governance.content import read_corpus
        from docs_studio_publish.governance.signoffs import legacy_digest
        from docs_studio_publish.governance.singlesource import Resolver, relation_values

        config = load_config(ROOT)
        corpus = read_corpus(config)
        before = Resolver(config, dt.date.today().isoformat(), relation_values(corpus),
                          neutral=True, settings_as_names=False)
        ours = {r.id: legacy_digest(r, before.resolve(r).text) for r in corpus.all()}
        self.assertEqual(ours, run(ROOT).digests)


if __name__ == "__main__":
    unittest.main()
