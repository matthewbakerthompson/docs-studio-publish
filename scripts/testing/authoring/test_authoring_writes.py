"""Tests for the write path: the three verdicts, and the invariant behind them.

Driven against the real corpus rather than fixtures, because the acceptance
criteria are statements about this corpus -- `APP-01` has one blocker of its
own (a placeholder owner), and no standard can be adopted until the repository names its organization
and its board signs off -- and a fixture that agreed with those numbers would be
a second copy of them that could drift.

**Every test that writes restores the bytes it found.** The original content is
captured before the save and put back through `addCleanup`, which runs on a
failure and on an error as well as on a pass, so a red suite does not leave a
governance file edited. `scripts/verify.py` runs the tests before it builds, so
residue here would reach the build.
"""

import dataclasses
import hashlib
import json
import sys
import unittest
from pathlib import Path

from docs_studio_publish import record_governance
from docs_studio_publish.authoring.corpus import load_config, load_corpus_model
from docs_studio_publish.authoring.frontmatter import apply_changes, keys_in_order
from docs_studio_publish.authoring.writes import (
    VERDICT_GATED,
    VERDICT_REFUSED,
    VERDICT_SAVED,
    save_document,
)
from docs_studio_publish.lifecycle import GovernancePolicy
from docs_studio_publish.parsing import parse_standard_file
from docs_studio_publish.quality import (
    SEVERITY_ERROR,
    adoption_summary,
    entity_adoption_gaps,
)

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from governance_corpus import corpus_root, missing_root, require_corpus  # noqa: E402

# The governance repository's content, on a private copy (governance_corpus).
REPO_ROOT = corpus_root() or missing_root()


def setUpModule():
    require_corpus()
APP_01 = "standards/application/APP-01_application_ownership_must_be_defined.v1.md"

# A realistic owner and a real evidence type, taken from what the
# corpus already uses so the fix under test is the fix an author would make.
REAL_OWNER = "Enterprise Architecture Council"
REAL_EVIDENCE = "Config"

#: What adoption needs that the form's fields cannot give it: the repository
#: naming its organization, the board's sign-off, and the effective and next
#: review dates its version control record shows (the record already places
#: every governance block its doctype requires). terrane-governance holds it
#: to the same.
REPOSITORY_BLOCKERS = {
    "adopted_organization_unnamed",
    "adopted_signoff_missing",
    "adopted_review_dates_missing",
}


class _Corpus:
    """The config, policy and model, loaded once for the whole module.

    One load rather than one per test: parsing the corpus is the expensive part
    and the write path takes the model as an argument precisely so a caller
    checking many entities pays for it once.
    """

    config = None
    policy = None
    model = None

    @classmethod
    def load(cls):
        if cls.model is None:
            cls.config = load_config(REPO_ROOT)
            cls.policy = GovernancePolicy.from_mapping(cls.config.get("governance"))
            cls.model, *_ = load_corpus_model(REPO_ROOT, config=cls.config)
        return cls


class WriteTestCase(unittest.TestCase):
    """Shared machinery: save against the real tree, and always put it back."""

    @classmethod
    def setUpClass(cls):
        _Corpus.load()

    def protect(self, rel_path: str) -> bytes:
        """Capture a file's bytes and register their restoration."""
        path = REPO_ROOT / rel_path
        original = path.read_bytes()
        self.addCleanup(path.write_bytes, original)
        return original

    def save(self, rel_path: str, changes, *, sha: str | None = None, **kwargs):
        raw = (REPO_ROOT / rel_path).read_bytes()
        return save_document(
            REPO_ROOT,
            rel_path,
            changes,
            expected_sha256=sha if sha is not None else hashlib.sha256(raw).hexdigest(),
            config=_Corpus.config,
            policy=kwargs.pop("policy", _Corpus.policy),
            model=_Corpus.model,
            **kwargs,
        )

    def gaps(self, rel_path: str, policy=None):
        """The blockers a fresh parse of this file reports, from the gate's own function."""
        entity = parse_standard_file(REPO_ROOT / rel_path, root=REPO_ROOT)
        record_governance.for_root(REPO_ROOT).attach(entity, "standards")
        rows = entity_adoption_gaps({"standards": [entity]}, policy or _Corpus.policy)
        return [reason["code"] for row in rows for reason in row["reasons"]]


class AdoptionJourneyTest(WriteTestCase):
    """The four acceptance criteria that are one story: blocked, fixed, adopted.

    Ordered by name, deliberately, because each step is a separate assertion
    about a state the previous step produced and reading them in order is how
    the journey reads in the interface.
    """

    def setUp(self):
        self.original = self.protect(APP_01)

    def test_1_adopting_a_blocked_standard_is_gated_and_names_the_blockers(self):
        outcome = self.save(APP_01, {"status": _Corpus.policy.adopted_status})

        self.assertEqual(outcome.verdict, VERDICT_GATED)
        self.assertEqual(outcome.code, "adoption_refused")
        codes = {row["code"] for row in outcome.blockers}
        self.assertEqual(
            codes, {"adopted_placeholder_owner"} | REPOSITORY_BLOCKERS
        )
        # Named, not merely counted: the refusal is the author's work list.
        self.assertIn("EA", " ".join(row["message"] for row in outcome.blockers))
        # And nothing was written.
        self.assertEqual((REPO_ROOT / APP_01).read_bytes(), self.original)

    def test_2_fixing_its_own_two_blockers_saves_with_warnings(self):
        outcome = self.save(
            APP_01, {"owner": REAL_OWNER, "evidence_types": [REAL_EVIDENCE]}
        )

        self.assertEqual(outcome.verdict, VERDICT_SAVED)
        self.assertEqual(sorted(outcome.changed_keys), ["evidence_types", "owner"])
        # Saved *with* whatever is left: an unfinished draft is never an obstacle,
        # and what remains comes back as work rather than as a refusal.
        self.assertNotIn(
            SEVERITY_ERROR, {finding["severity"] for finding in outcome.findings}
        )
        # Its own blockers are gone when the file is read back off disk; what is
        # left is the repository's to give, not the standard's.
        self.assertEqual(set(self.gaps(APP_01)), REPOSITORY_BLOCKERS)

    def test_3_adopting_it_once_the_repository_and_board_have_done_their_part(self):
        self.save(APP_01, {"owner": REAL_OWNER, "evidence_types": [REAL_EVIDENCE]})
        # The organization is named (as governance.yaml would name it) ...
        named = dataclasses.replace(_Corpus.policy, organization="Example Organization")
        # ... the standard places the governance blocks its doctype requires ...
        governance = record_governance.for_root(REPO_ROOT)
        blocks = governance.required.get("ea_standard", [])
        path = REPO_ROOT / APP_01
        text = path.read_text(encoding="utf-8").rstrip("\n") + "\n\n" + "\n\n".join(
            "{{chunk:%s}}" % c for c in blocks) + "\n"
        # ... with the values those blocks show: its version control record ...
        text = text.replace("\nversion: v1.0\n", "\nversion: v1.0\nchange_type: major\n"
                            'supersedes_version: "N/A"\neffective_date: "2027-01-04"\n'
                            'next_review_date: "2028-01-04"\n', 1)
        path.write_text(text, encoding="utf-8")
        # ... and the board's sign-off is on file.
        self.record_signoff("APP-01")

        outcome = self.save(APP_01, {"status": _Corpus.policy.adopted_status}, policy=named)

        self.assertEqual(outcome.verdict, VERDICT_SAVED, outcome.detail)
        self.assertEqual(outcome.blockers, [])
        entity = parse_standard_file(REPO_ROOT / APP_01, root=REPO_ROOT)
        self.assertEqual(entity["status"], _Corpus.policy.adopted_status)

    def record_signoff(self, record_id: str) -> None:
        """The board's sign-off on the record's present text, recorded the way
        a board's secretary records it (`signoff record`), so it binds to the
        text's approval digest."""
        import datetime as dt
        import shutil

        from docs_studio_publish.governance.board import signoff_report

        folder = REPO_ROOT / "register" / "signoffs"
        before = set(folder.glob("*.json")) if folder.exists() else set()
        # Cleanups run last-registered first: the new files go, then any
        # folder this test created.
        for created in [d for d in (folder.parent, folder) if not d.exists()]:
            self.addCleanup(shutil.rmtree, created, True)
        report = signoff_report(REPO_ROOT, "record", record_id, decision="approved",
                                board="Architecture Review Board", by="Chair", decided=dt.date.today().isoformat(),
                                reference="ARB-TEST", evidence="https://example.invalid/minutes")
        self.assertEqual(report["exit_code"], 0, report["report"])
        for new in set(folder.glob("*.json")) - before:
            self.addCleanup(new.unlink, True)

    def test_4_the_edit_rewrites_only_the_keys_that_changed(self):
        """A one-field change is a one-line diff, which is what makes it reviewable."""
        before = self.original.decode("utf-8")
        self.save(APP_01, {"owner": REAL_OWNER})
        after = (REPO_ROOT / APP_01).read_text(encoding="utf-8")

        differing = [
            (old, new)
            for old, new in zip(before.splitlines(), after.splitlines())
            if old != new
        ]
        self.assertEqual(len(differing), 1)
        self.assertTrue(differing[0][1].startswith("owner:"))
        self.assertEqual(len(before.splitlines()), len(after.splitlines()))
        # Key order, quoting and the body are all carried through untouched.
        self.assertEqual(keys_in_order(before), keys_in_order(after))
        self.assertIn('title: "Application ownership must be defined"', after)


class ReadyToAdoptTest(WriteTestCase):
    """What the corpus lists as ready is what the gate lets through."""

    def test_nothing_is_ready_while_the_repository_is_unnamed_and_unsigned(self):
        """No standard is ready today, and each one says why in the repository's
        terms: the organization is not named and no board has signed it off.
        The readiness list is the gate's own answer (`adoption_summary`), so a
        standard listed as ready while these held would be a gate that lies."""
        summary = adoption_summary(_Corpus.model, _Corpus.policy)
        self.assertEqual(summary["ready_to_adopt"], [])
        for row in summary["blockers"]:
            with self.subTest(standard=row["entity_id"]):
                codes = {reason["code"] for reason in row["reasons"]}
                self.assertIn("adopted_organization_unnamed", codes)
                self.assertIn("adopted_signoff_missing", codes)


class RefusalTest(WriteTestCase):
    """Writes that would corrupt the file or break the build, and the file after."""

    def setUp(self):
        self.original = self.protect(APP_01)

    def unchanged(self):
        self.assertEqual((REPO_ROOT / APP_01).read_bytes(), self.original)

    def test_malformed_yaml_is_refused_and_the_file_is_left_alone(self):
        """The acceptance case, run against a file that really is broken.

        The write path locates a key by character offset inside a parsed block,
        so a block that does not parse has no offset to locate and the save is
        refused rather than guessed at. The broken bytes are put on disk here
        deliberately -- and restored by `protect` -- because the assertion is
        about what happens to the file, which a pure-function test cannot make.
        """
        broken = self.original.replace(b"owner: EA", b'owner: "unterminated')
        (REPO_ROOT / APP_01).write_bytes(broken)

        outcome = self.save(APP_01, {"owner": REAL_OWNER})
        self.assertEqual(outcome.verdict, VERDICT_REFUSED)
        self.assertEqual(outcome.code, "frontmatter_unparsable")
        self.assertIn("Nothing was written", outcome.detail)
        self.assertEqual((REPO_ROOT / APP_01).read_bytes(), broken)

    def test_a_value_full_of_yaml_metacharacters_survives_the_round_trip(self):
        """Nothing is emitted that does not read back as what was sent.

        Quoting is chosen so the line parses back to the value it came from, and
        the value is compared against the parse rather than trusted, so a title
        holding a colon and a quote is written correctly instead of refused.
        """
        awkward = 'Ownership: "defined", per {policy} #1 - always'
        outcome = self.save(APP_01, {"title": awkward})
        self.assertEqual(outcome.verdict, VERDICT_SAVED, outcome.detail)

        entity = parse_standard_file(REPO_ROOT / APP_01, root=REPO_ROOT)
        self.assertEqual(entity["title"], awkward)

    def test_a_dangling_principle_reference_is_refused(self):
        """An error-tier finding is a refusal, not a warning."""
        outcome = self.save(APP_01, {"derived_principles": ["NOPE-99"]})
        self.assertEqual(outcome.verdict, VERDICT_REFUSED)
        self.assertEqual(outcome.code, "dangling_reference")
        self.unchanged()

    def test_a_stale_digest_is_refused_so_another_edit_is_not_lost(self):
        outcome = self.save(APP_01, {"owner": REAL_OWNER}, sha="0" * 64)
        self.assertEqual(outcome.verdict, VERDICT_REFUSED)
        self.assertEqual(outcome.code, "stale")
        self.assertEqual(outcome.status, 409)
        self.unchanged()

    def test_a_missing_digest_is_refused(self):
        outcome = self.save(APP_01, {"owner": REAL_OWNER}, sha="")
        self.assertEqual(outcome.code, "expected_sha256_required")
        self.unchanged()

    def test_the_id_key_is_not_a_field_and_cannot_be_set(self):
        outcome = self.save(APP_01, {"standard_id": "APP-99"})
        self.assertEqual(outcome.verdict, VERDICT_REFUSED)
        self.assertEqual(outcome.code, "unknown_field")
        self.unchanged()

    def test_a_read_only_run_refuses_every_save(self):
        outcome = self.save(
            APP_01, {"owner": REAL_OWNER}, writable=False, write_refusal="on main"
        )
        self.assertEqual(outcome.verdict, VERDICT_REFUSED)
        self.assertEqual(outcome.status, 403)
        self.assertIn("on main", outcome.detail)
        self.unchanged()


class ScopeTest(WriteTestCase):
    """What the write path will not open at all."""

    def test_paths_outside_the_write_roots_are_refused(self):
        for relative in (
            "README.md",
            "chunks/ea_titles.v1.md",
            "standards/../README.md",
            "/etc/passwd",
            "C:/Windows/win.ini",
        ):
            with self.subTest(path=relative):
                outcome = save_document(
                    REPO_ROOT,
                    relative,
                    {"owner": REAL_OWNER},
                    expected_sha256="0" * 64,
                    config=_Corpus.config,
                    policy=_Corpus.policy,
                    model=_Corpus.model,
                )
                self.assertEqual(outcome.verdict, VERDICT_REFUSED)
                self.assertIn(outcome.code, ("out_of_scope", "not_found"))

    def test_a_pattern_has_no_form_and_so_no_save(self):
        pattern = next(
            (
                str(entity["source_path"]).replace("\\", "/")
                for entity in _Corpus.model.get("patterns", [])
                if entity.get("source_path")
            ),
            "",
        )
        self.assertTrue(pattern, "the corpus carries no patterns")
        outcome = self.save(pattern, {"owner": REAL_OWNER})
        self.assertEqual(outcome.verdict, VERDICT_REFUSED)
        self.assertIn(outcome.code, ("not_editable", "not_an_entity", "unknown_field"))


class InvariantTest(WriteTestCase):
    """The property the three verdicts exist to produce.

    *The editor can write warnings and can never write errors.* Asserted over a
    sample of the corpus with `dry_run`, which runs every check and skips the
    `os.replace`, so the whole sweep touches no file. A sample rather than all
    251 standards because each candidate is judged by running
    `evaluate_model_quality` over the corpus, and the invariant is a property of
    the code path rather than of any particular file.
    """

    def test_no_saved_verdict_ever_carries_an_error(self):
        adopted = _Corpus.policy.adopted_status
        standards = [
            entity
            for entity in _Corpus.model.get("standards", [])
            if entity.get("source_path")
        ]
        sample = standards[:: max(1, len(standards) // 8)][:8]
        self.assertGreaterEqual(len(sample), 4)

        verdicts = set()
        for entity in sample:
            relative = str(entity["source_path"]).replace("\\", "/")
            with self.subTest(standard=entity.get("id")):
                outcome = self.save(relative, {"status": adopted}, dry_run=True)
                verdicts.add(outcome.verdict)
                if outcome.verdict != VERDICT_SAVED:
                    continue
                self.assertNotIn(
                    SEVERITY_ERROR,
                    {finding["severity"] for finding in outcome.findings},
                    f"{entity.get('id')} saved carrying an error",
                )
        # The sweep has to have exercised both sides, or it proves nothing.
        self.assertIn(VERDICT_GATED, verdicts)

    def test_a_dry_run_writes_nothing(self):
        original = (REPO_ROOT / APP_01).read_bytes()
        outcome = self.save(APP_01, {"owner": REAL_OWNER}, dry_run=True)
        self.assertEqual(outcome.verdict, VERDICT_SAVED)
        self.assertEqual((REPO_ROOT / APP_01).read_bytes(), original)

    def test_writing_every_field_back_unchanged_is_byte_identical(self):
        """A form that posts every field it rendered still produces no diff."""
        text = (REPO_ROOT / APP_01).read_text(encoding="utf-8")
        result = apply_changes(
            text,
            {
                "owner": "EA",
                "severity": "HIGH",
                "evidence_types": ["ReferenceId"],
                "is_key_control": True,
                "derived_principles": ["BSA-04"],
            },
        )
        self.assertTrue(result.ok)
        self.assertEqual(result.touched, [])
        self.assertEqual(result.text, text)


if __name__ == "__main__":
    unittest.main()
