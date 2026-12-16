"""Tests for the publication register and the durability of the evidence.

Three properties are being locked down here, and the first one is the reason the
other two are allowed to exist at all.

**The register must never become an input to the gate.** The approval gate
recomputes the publication fingerprint from scratch and compares it to what was
approved, deliberately never reading the fingerprint out of the evidence. A
register is a much more attractive thing to substitute for that recomputation
than an evidence file is -- it is durable, it is trusted, and it looks
authoritative. So the tests below assert the dependency direction in the source
itself, not merely in intent, and assert that the pipeline computes the
fingerprint it records from the artifact the publishing build produced.

**A record must describe what was published, not what was built.** A dry run, a
redirected publish, a half-uploaded bundle and a refused promotion all produce a
build that got most of the way. None of them is a publication, and each is tested
separately because each one is a different way for a register to acquire a row
that an auditor would later rely on.

**The register must be readable and checkable without this code.** That is what
the CSV, JSONL, HTML and README outputs are for, and the tests treat them as the
deliverable rather than as a convenience: the population is parsed back with the
standard-library CSV reader, and the chain is re-verified with hashlib alone.

The pipeline half cannot be executed here. What can be checked is that the YAML
parses, that the steps are in an order that makes the fail-closed choice possible,
and that the names the register steps depend on agree with what the pipeline
declares -- exactly the mistakes a rename introduces silently.
"""

import contextlib
import csv
import hashlib
import io
import json
import re
import tempfile
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

import yaml

from docs_studio_publish.ado_approval import (
    ApproverIdentity,
    EnvironmentApproval,
    build_environment_decision,
)
from docs_studio_publish.approval import REASON_CONTENT_CHANGED, build_approval_request
from docs_studio_publish.fingerprint import (
    PublicationFingerprint,
    write_publication_fingerprint,
)
from docs_studio_publish.lifecycle import GovernancePolicy
from docs_studio_publish.register import (
    CHAIN_GENESIS,
    CHAIN_LINKED,
    CHAIN_UNLINKED,
    RECORD_STATUS_FAILED,
    RECORD_STATUS_PUBLISHED,
    PublicationRegisterError,
    RegisterStore,
    adopted_population,
    adoption_position,
    build_attempt_record,
    build_publication_record,
    chain_position,
    compute_record_digest,
    control_text_digest,
    missing_runs,
    parse_as_of,
    parse_instant,
    population_as_of,
    publish_completion_problems,
    render_index_csv,
    render_index_html,
    render_population_csv,
    render_readme,
    summarize_publish_evidence,
    verify_register,
)
from docs_studio_publish.register_cli import (
    ARCHIVE_DISABLED,
    ARCHIVE_NOT_CONFIGURED,
    ARCHIVE_READY,
    describe_archive,
)
from docs_studio_publish.register_cli import main as register_main
from docs_studio_publish.targets import PublishContext, get_target

from .test_environment_approval import confirmed_approval

REPO_ROOT = Path(__file__).resolve().parents[3]

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from governance_corpus import corpus_root  # noqa: E402

# The governance repository, on a private copy; None when there is none.
GOVERNANCE_ROOT = corpus_root()


def governance_config():
    """The governance repository's publish config, with its manifest's paths."""
    from docs_studio_publish.governance_repo import apply_manifest, load_manifest

    manifest = load_manifest(GOVERNANCE_ROOT)
    return apply_manifest(json.loads(manifest.publish_config.read_text(encoding="utf-8")), manifest)

PIPELINE_PATH = REPO_ROOT / "azure-pipelines/governance-approval.yml"
RECORD_TEMPLATE_PATH = REPO_ROOT / "azure-pipelines/templates/record-publication.yml"
RETAIN_TEMPLATE_PATH = REPO_ROOT / "azure-pipelines/templates/retain-run.yml"

APPROVED_FINGERPRINT = "a" * 64
OTHER_FINGERPRINT = "b" * 64
BUNDLE_HASH = "c" * 64
MERGE_COMMIT = "a1b2c3d4" * 5
PR_HEAD_COMMIT = "f0e1d2c3" * 5


def fingerprint(combined=APPROVED_FINGERPRINT):
    return PublicationFingerprint(
        content_sha256="1" * 64,
        presentation_sha256="2" * 64,
        combined_sha256=combined,
        render_sha256="3" * 64,
        render_file_count=12,
        schema_version="2.0.0",
    )


def approved_evidence(*, combined=APPROVED_FINGERPRINT, requested_by="dev.user@example.com"):
    """A real approval decision, built the way the pipeline builds one.

    Assembled through `build_approval_request` and `build_environment_decision`
    rather than hand-written, so a change to the evidence shape breaks these
    tests instead of leaving them passing against a shape nothing produces.
    """
    request = build_approval_request(
        organization="https://dev.azure.com/example",
        project="Architecture",
        repository_id="repo-id",
        pull_request_id=42,
        pull_request_url="https://dev.azure.com/example/Architecture/_git/docs/pullrequest/42",
        source_branch="refs/heads/feature/standards-update",
        commit_sha=MERGE_COMMIT,
        bundle_hash_sha256=BUNDLE_HASH,
        approval_reasons=[REASON_CONTENT_CHANGED],
        publication_fingerprint={"combined_sha256": combined},
        requested_by=requested_by,
        approver_group="Enterprise Architecture Leadership",
    )
    return build_environment_decision(
        {"approval_required": True, "request": request, "evidence_path": ""},
        approval=EnvironmentApproval(
            approval_id="approval-1",
            status="approved",
            approvers=(
                ApproverIdentity(
                    unique_name="lead.architect@example.com", display_name="Lead Architect"
                ),
            ),
            decided_at="2026-06-15T09:30:00Z",
            comment="Reviewed the standard text.",
            minimum_required_approvers=1,
        ),
        environment="docs-studio-governance-approval",
        run_id="4711",
        run_url="https://dev.azure.com/example/Architecture/_build/results?buildId=4711",
        source_commit_sha=PR_HEAD_COMMIT,
    )


def publish_evidence(**overrides):
    evidence = {
        "generated_at": "2026-06-30T18:00:00Z",
        "mode": "publish",
        "status": "ok",
        "package": {"bundle_hash_sha256": BUNDLE_HASH, "file_count": 9},
        "target": {
            "site_url": "https://example.sharepoint.com/sites/architecture",
            "document_library": "Enterprise Architecture",
            "remote_folder": "governance",
            "environment": "production",
            "overridden_fields": [],
        },
        "files": [{"ok": True, "name": "psp_catalog.v1.pdf"}],
        "errors": [],
    }
    for key, value in overrides.items():
        if key == "target":
            evidence["target"] = {**evidence["target"], **value}
        else:
            evidence[key] = value
    return evidence


def standard(identifier, *, status="Adopted", statement="Systems must be tagged.", **extra):
    payload = {
        "id": identifier,
        "title": f"Standard {identifier}",
        "domain": "Platform",
        "severity": "HIGH",
        "status": status,
        "owner_group": "Cloud Platform Engineering",
        "statement": statement,
        "verification_summary": "Reviewed quarterly against the tagging report.",
        "version": "1.0",
    }
    payload.update(extra)
    return payload


def model(*standards):
    return {
        "schema_version": "2.0.0",
        "generated_at": "2026-06-30T17:59:00Z",
        "principles": [],
        "standards": list(standards) or [standard("PLAT-09")],
        "patterns": [],
        "traceability": {},
    }


def record(*, published_at="2026-06-30T18:00:00Z", position=None, run_id="5100", **overrides):
    return build_publication_record(
        fingerprint=overrides.pop("fingerprint", fingerprint()),
        approval_evidence=overrides.pop("approval_evidence", approved_evidence()),
        publish_evidence=overrides.pop("publish_evidence", [publish_evidence()]),
        model=overrides.pop("model", model()),
        commit_sha=MERGE_COMMIT,
        branch="refs/heads/main",
        repository="docs-studio-publish",
        run_id=run_id,
        run_url="https://dev.azure.com/example/Architecture/_build/results?buildId=5100",
        position=position,
        published_at=published_at,
        **overrides,
    )


class RegisterIsNotAControlInputTest(unittest.TestCase):
    """The gate must not be able to read the register. Asserted in the source.

    A comment saying "this is never an input" is worth nothing the day somebody
    adds a convenient import. These two modules are the gate; if either one grows
    a dependency on the register, a durable, trusted-looking file becomes
    substitutable for a recomputation, and the fingerprint guarantee is gone.
    """

    def test_the_approval_modules_do_not_import_the_register(self):
        imports = re.compile(r"^\s*(?:from|import)\s+.*\bregister\b", re.MULTILINE)
        for module in ("approval.py", "ado_approval.py", "approval_cli.py", "ado_approval_cli.py"):
            with self.subTest(module=module):
                source = (REPO_ROOT / "docs_studio_publish" / module).read_text(encoding="utf-8")
                self.assertIsNone(imports.search(source))

    def test_the_dependency_runs_one_way(self):
        """The register CLI may re-run the gate's decision; the record builder may not.

        `register_cli` importing `evaluate_promotion` is the second enforcement
        of the same rule. `register.py` staying clear of both approval modules is
        what keeps that enforcement from becoming circular.
        """
        cli = (REPO_ROOT / "docs_studio_publish/register_cli.py").read_text(encoding="utf-8")
        self.assertIn("from .ado_approval import evaluate_promotion", cli)

        core = (REPO_ROOT / "docs_studio_publish/register.py").read_text(encoding="utf-8")
        gate_imports = re.compile(r"^\s*from\s+\.(ado_)?approval", re.MULTILINE)
        self.assertIsNone(gate_imports.search(core))

    def test_the_record_is_built_from_a_recomputed_fingerprint_not_the_evidence(self):
        """A record whose fingerprint came from the approval would prove nothing.

        The evidence here was approved for one fingerprint and the build
        recomputed another. The record must carry what the build computed, so a
        later comparison against the approval can still fail.
        """
        built = record(fingerprint=fingerprint(OTHER_FINGERPRINT))
        self.assertEqual(built["publication"]["combined_sha256"], OTHER_FINGERPRINT)
        approved = approved_evidence()["package"]["publication_fingerprint"]["combined_sha256"]
        self.assertEqual(approved, APPROVED_FINGERPRINT)
        self.assertNotEqual(built["publication"]["combined_sha256"], approved)


class PublishCompletionTest(unittest.TestCase):
    """Only a completed production publish is a publication.

    Each case is a different way for a run to look successful from a distance,
    and each would put a row in the register that an auditor would rely on.
    """

    def _problems(self, **overrides):
        return publish_completion_problems([summarize_publish_evidence(publish_evidence(**overrides))])

    def test_a_completed_production_publish_has_no_problems(self):
        self.assertEqual(self._problems(), [])

    def test_no_evidence_at_all_is_not_a_publication(self):
        problems = publish_completion_problems([])
        self.assertEqual(len(problems), 1)
        self.assertIn("nothing was published", problems[0])

    def test_a_dry_run_is_not_a_publication(self):
        self.assertTrue(any("not a live publish" in problem for problem in self._problems(mode="dry-run")))

    def test_a_failed_publish_is_not_a_publication(self):
        self.assertTrue(any("publish status is" in problem for problem in self._problems(status="failed")))

    def test_a_partial_upload_is_not_a_publication(self):
        """The case this whole check exists for: most files landed, one did not."""
        problems = self._problems(
            files=[{"ok": True, "name": "a.pdf"}, {"ok": False, "name": "b.pdf"}]
        )
        self.assertTrue(any("bundle is partial" in problem for problem in problems))

    def test_an_error_with_every_file_uploaded_is_still_partial(self):
        problems = self._problems(errors=[{"code": "throttled"}])
        self.assertTrue(any("bundle is partial" in problem for problem in problems))

    def test_a_non_production_destination_is_not_the_publication_of_record(self):
        problems = self._problems(target={"environment": "non_production"})
        self.assertTrue(any("not 'production'" in problem for problem in problems))

    def test_a_command_line_redirect_is_not_the_publication_of_record(self):
        """Environment stays production while the site is redirected; both are checked."""
        problems = self._problems(target={"overridden_fields": ["site_url"]})
        self.assertTrue(any("redirected on the command line" in problem for problem in problems))

    def test_building_a_record_from_an_incomplete_publish_is_refused(self):
        with self.assertRaises(PublicationRegisterError) as raised:
            record(publish_evidence=[publish_evidence(mode="dry-run")])
        self.assertIn("not a publication", str(raised.exception))
        self.assertTrue(raised.exception.details["problems"])

    def test_a_second_target_failing_refuses_the_whole_record(self):
        with self.assertRaises(PublicationRegisterError):
            record(publish_evidence=[publish_evidence(), publish_evidence(status="failed")])


class AdoptionPositionTest(unittest.TestCase):
    """"Which standards were we asserting as controls in June" is the question."""

    def test_only_adopted_standards_are_in_the_population(self):
        population = adopted_population(
            model(
                standard("PLAT-09"),
                standard("PLAT-10", status="Proposed"),
                standard("PLAT-11", status="Retired"),
                standard("PLAT-12", status="Draft"),
            )
        )
        self.assertEqual([row["standard_id"] for row in population], ["PLAT-09"])

    def test_an_inherited_active_status_is_not_an_adoption(self):
        """`Active` is another organization's assertion, and aliases to Proposed."""
        policy = GovernancePolicy.from_mapping(
            {"lifecycle": {"status_aliases": {"Active": "Proposed"}}}
        )
        population = adopted_population(model(standard("PLAT-09", status="Active")), policy)
        self.assertEqual(population, [])

    def test_the_vocabulary_travels_with_the_counts(self):
        """A count of 12 adopted standards is unreadable without knowing "adopted"."""
        position = adoption_position(model(standard("PLAT-09")))
        self.assertEqual(position["adopted_status"], "Adopted")
        self.assertEqual(position["policy"]["adopted_status"], "Adopted")
        self.assertIn("Retired", position["policy"]["statuses"])

    def test_the_breakdown_covers_every_collection_not_only_standards(self):
        position = adoption_position(model(standard("PLAT-09"), standard("PLAT-10", status="Draft")))
        self.assertEqual(position["collections"]["standards"]["total"], 2)
        self.assertEqual(position["collections"]["standards"]["by_status"]["Adopted"], 1)
        self.assertEqual(position["collections"]["principles"]["total"], 0)

    def test_the_control_text_digest_moves_when_the_control_text_moves(self):
        """The digest is what lets one control's text be proven as of one date."""
        before = control_text_digest(standard("PLAT-09"))
        after = control_text_digest(standard("PLAT-09", statement="Systems must be tagged daily."))
        self.assertNotEqual(before, after)

    def test_the_control_text_digest_ignores_fields_that_are_not_the_control(self):
        self.assertEqual(
            control_text_digest(standard("PLAT-09")),
            control_text_digest(standard("PLAT-09", source_path="somewhere/else.md")),
        )


class ChainAndTamperEvidenceTest(unittest.TestCase):
    """Editing or removing a record has to be visible, and has to say where."""

    def test_the_first_record_opens_the_chain(self):
        position = chain_position([])
        self.assertEqual(position.state, CHAIN_GENESIS)
        self.assertEqual(position.sequence, 1)
        self.assertEqual(position.previous_record_sha256, "")

    def test_the_next_record_links_back_to_the_one_before_it(self):
        first = record()
        position = chain_position([first])
        self.assertEqual(position.state, CHAIN_LINKED)
        self.assertEqual(position.sequence, 2)
        self.assertEqual(position.previous_record_sha256, first["record_sha256"])

    def test_a_clean_chain_verifies(self):
        first = record()
        second = record(position=chain_position([first]), published_at="2026-07-31T18:00:00Z")
        report = verify_register([first, second])
        self.assertTrue(report["ok"], report["problems"])
        self.assertEqual(report["head_sequence"], 2)

    def test_editing_a_record_breaks_its_own_digest(self):
        first = record()
        first["approval"]["approver"] = "someone.else@example.com"
        report = verify_register([first])
        self.assertFalse(report["ok"])
        self.assertTrue(any("record_sha256 does not match" in p for p in report["problems"]))

    def test_editing_an_interior_record_breaks_every_link_after_it(self):
        first = record()
        second = record(position=chain_position([first]), published_at="2026-07-31T18:00:00Z")
        first["population"] = []
        report = verify_register([first, second])
        self.assertFalse(report["ok"])
        self.assertTrue(any("record 00002" in p and "links back" in p for p in report["problems"]))

    def test_removing_a_record_shows_up_as_a_gap(self):
        first = record()
        second = record(position=chain_position([first]), published_at="2026-07-31T18:00:00Z")
        third = record(position=chain_position([first, second]), published_at="2026-08-31T18:00:00Z")
        report = verify_register([first, third])
        self.assertFalse(report["ok"])
        self.assertTrue(any("a record was removed" in p for p in report["problems"]))

    def test_a_population_that_disagrees_with_its_digest_is_caught(self):
        built = record()
        built["population"].append(
            {"standard_id": "PLAT-99", "title": "Invented", "control_text_sha256": "0" * 64}
        )
        report = verify_register([built])
        self.assertFalse(report["ok"])
        self.assertTrue(
            any("does not match its recorded digest" in p for p in report["problems"])
        )

    def test_a_record_digest_can_be_recomputed_with_hashlib_alone(self):
        """An auditor checking this has a hash tool, not this repository."""
        built = record()
        body = {key: value for key, value in built.items() if key != "record_sha256"}
        canonical = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        self.assertEqual(
            hashlib.sha256(canonical.encode("utf-8")).hexdigest(), built["record_sha256"]
        )
        self.assertEqual(compute_record_digest(built), built["record_sha256"])

    def test_attempts_are_not_chained_and_do_not_count_as_records(self):
        attempt = build_attempt_record(reason="publish_incomplete", problems=["upload failed"])
        report = verify_register([record(), attempt])
        self.assertTrue(report["ok"], report["problems"])
        self.assertEqual(report["record_count"], 1)
        self.assertEqual(report["attempt_count"], 1)
        self.assertEqual(attempt["status"], RECORD_STATUS_FAILED)


def ran(run_id, *, published=True):
    return {"run_id": str(run_id), "published": published}


class MissingRunsTest(unittest.TestCase):
    """Azure DevOps lists what deployed. The register has to mention each run.

    A chain cannot show that its own beginning or end is gone: what is left
    verifies.
    """

    def _after(self, records, *missing):
        return record(
            position=chain_position(records, missing), run_id="5200",
            published_at="2026-07-30T18:00:00Z",
        )

    def _missing(self, entries, *history):
        return [run["run_id"] for run in missing_runs(entries, history, run_id="5300")]

    def test_a_publish_the_register_lacks_is_found(self):
        self.assertEqual(self._missing([record()], ran(5098), ran(5100)), ["5098"])

    def test_a_failed_deployment_is_explained_by_an_attempt(self):
        attempt = build_attempt_record(reason="promotion_refused", run_id="5098")
        self.assertEqual(self._missing([attempt], ran(5098, published=False)), [])
        self.assertEqual(self._missing([], ran(5098, published=False)), ["5098"])

    def test_a_publish_is_not_explained_by_an_attempt(self):
        """Its first attempt was refused, and the record of its second was lost."""
        attempt = build_attempt_record(reason="promotion_refused", run_id="5098")
        self.assertEqual(self._missing([attempt], ran(5098)), ["5098"])

    def test_the_run_being_recorded_is_not_missing(self):
        self.assertEqual(self._missing([], ran(5300, published=False)), [])

    def test_a_run_is_named_as_missing_once(self):
        """Otherwise every publish after it reports the same thing."""
        restarted = self._after([], ran(5098), ran(5099, published=False))
        self.assertEqual(
            self._missing([restarted], ran(5098), ran(5099, published=False), ran(5200)), []
        )

    def test_an_empty_register_is_no_genesis_when_something_was_published(self):
        position = chain_position([], [ran(5100)])
        self.assertEqual((position.sequence, position.state), (1, CHAIN_UNLINKED))
        self.assertEqual(position.to_dict()["missing_runs"], [ran(5100)])

    def test_a_failed_deployment_does_not_make_a_first_publish_a_restart(self):
        self.assertEqual(chain_position([], [ran(5100, published=False)]).state, CHAIN_GENESIS)

    def test_a_register_that_lacks_nothing_is_linked_as_before(self):
        position = chain_position([record(position=chain_position([]))])
        self.assertEqual(position.state, CHAIN_LINKED)
        self.assertNotIn("missing_runs", position.to_dict())

    def test_a_chain_that_restarted_verifies_and_says_so(self):
        restarted = self._after([], ran(5100))
        report = verify_register([restarted])
        self.assertTrue(report["ok"], report)
        self.assertEqual(len(report["gaps"]), 1)
        self.assertIn("5100", report["gaps"][0])
        self.assertEqual(verify_register([record(position=chain_position([]))])["gaps"], [])

    def test_removing_the_run_ids_breaks_the_record(self):
        restarted = self._after([], ran(5100))
        restarted["chain"] = {"state": CHAIN_GENESIS, "previous_record_sha256": ""}
        self.assertFalse(verify_register([restarted])["ok"])

    def test_an_auditor_without_this_code_is_told(self):
        restarted = self._after([], ran(5098))
        complete = record(position=chain_position([]))
        for render in (lambda item: render_index_html([item]), lambda item: render_readme([item])):
            self.assertIn("run 5098", render(restarted))
            self.assertNotIn("Runs with no record", render(complete))


class ArrivedWholeTest(unittest.TestCase):
    """A register is continued from a copy, and a copy can be incomplete."""

    def setUp(self):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.copy, self.store = Path(holder.name) / "copy", RegisterStore(Path(holder.name) / "next")
        earlier = RegisterStore(self.copy)
        earlier.append(record(position=earlier.next_position()))
        earlier.append_attempt(build_attempt_record(reason="promotion_refused", run_id="5101"))

    def _refused(self):
        with self.assertRaises(PublicationRegisterError):
            self.store.continue_from(self.copy)
        self.assertEqual(self.store.files(), [])

    def test_a_whole_register_is_continued(self):
        self.store.continue_from(self.copy)
        self.assertEqual((len(self.store.records()), len(self.store.attempts())), (1, 1))
        names = {path.relative_to(self.store.root) for path in self.store.files()}
        self.assertEqual(names, {p.relative_to(self.copy) for p in self.copy.rglob("*") if p.is_file()})

    def test_a_file_that_did_not_arrive_is_noticed(self):
        for folder in ("records", "population", "attempts"):
            with self.subTest(folder):
                path = next((self.copy / folder).iterdir())
                held = path.read_bytes()
                path.unlink()
                self._refused()
                path.write_bytes(held)

    def test_a_file_that_arrived_in_part_is_noticed(self):
        path = next((self.copy / "attempts").iterdir())
        path.write_bytes(path.read_bytes()[:100])
        self._refused()

    def test_a_list_of_files_that_is_missing_or_cut_short_is_noticed(self):
        manifest = self.copy / "manifest.json"
        manifest.write_bytes(manifest.read_bytes()[:40])
        self._refused()
        manifest.unlink()
        self._refused()

    def test_a_record_whose_writing_was_interrupted_is_left_behind(self):
        """It was never listed. The run it belonged to is named as missing instead."""
        (self.copy / "records/00002-2026-07-30-aaaaaaaaaaaa.json").write_text("{", encoding="utf-8")
        self.store.continue_from(self.copy)
        self.assertEqual(len(self.store.records()), 1)

    def test_a_listed_name_cannot_leave_the_folder(self):
        (self.copy / "manifest.json").write_text(
            json.dumps({"files": {"records/../../x.json": "0" * 64}}), encoding="utf-8"
        )
        self._refused()


class PopulationLookupTest(unittest.TestCase):
    """The auditor's question is a date, and the answer must not depend on a reader."""

    def _records(self):
        june = record(published_at="2026-06-15T09:00:00Z")
        july = record(position=chain_position([june]), published_at="2026-07-20T09:00:00Z")
        return [june, july]

    def test_the_publication_in_force_on_a_date_is_the_last_one_before_it(self):
        found = population_as_of(self._records(), parse_as_of("2026-06-30"))
        self.assertEqual(found["published_at"], "2026-06-15T09:00:00Z")

    def test_a_bare_date_means_the_close_of_that_day(self):
        """Reading 30 June as midnight would exclude everything published that day."""
        records = [record(published_at="2026-06-30T18:00:00Z")]
        self.assertIsNotNone(population_as_of(records, parse_as_of("2026-06-30")))
        self.assertEqual(
            parse_as_of("2026-06-30"),
            datetime(2026, 6, 30, 23, 59, 59, tzinfo=timezone.utc),
        )

    def test_nothing_published_yet_is_an_answer_not_a_fallback(self):
        found = population_as_of(self._records(), parse_as_of("2026-01-01"))
        self.assertIsNone(found)

    def test_a_later_publication_is_never_substituted(self):
        found = population_as_of(self._records(), parse_as_of("2026-07-19"))
        self.assertEqual(found["published_at"], "2026-06-15T09:00:00Z")

    def test_a_timestamp_without_an_offset_is_refused(self):
        """"As of 30 June" must not change meaning with the reader's time zone."""
        self.assertIsNone(parse_instant("2026-06-30T18:00:00"))
        with self.assertRaises(PublicationRegisterError):
            parse_as_of("30 June 2026")

    def test_an_attempt_is_never_returned_as_a_population(self):
        attempt = build_attempt_record(reason="promotion_refused", attempted_at="2026-06-20T09:00:00Z")
        found = population_as_of(self._records() + [attempt], parse_as_of("2026-06-25"))
        self.assertEqual(found["status"], RECORD_STATUS_PUBLISHED)


class ReadableWithoutThisCodeTest(unittest.TestCase):
    """Evidence nobody can read without the repository is not retained evidence."""

    def test_the_population_opens_as_a_spreadsheet(self):
        built = record(model=model(standard("PLAT-09"), standard("PLAT-10", status="Draft")))
        rows = list(csv.DictReader(io.StringIO(render_population_csv(built))))
        self.assertEqual([row["standard_id"] for row in rows], ["PLAT-09"])
        self.assertEqual(rows[0]["owner_group"], "Cloud Platform Engineering")
        self.assertEqual(rows[0]["lifecycle_status"], "Adopted")
        self.assertEqual(len(rows[0]["control_text_sha256"]), 64)

    def test_the_index_names_the_file_holding_each_population(self):
        built = record()
        rows = list(csv.DictReader(io.StringIO(render_index_csv([built]))))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["approver"], "lead.architect@example.com")
        self.assertEqual(rows[0]["pull_request_id"], "42")
        self.assertTrue(rows[0]["population_file"].endswith(".adopted_standards.csv"))

    def test_the_html_index_is_self_contained(self):
        """It has to render from a document library, and in five years."""
        page = render_index_html([record()])
        self.assertNotIn("<script", page)
        self.assertNotIn("http://", page.replace("https://", ""))
        self.assertIn("lead.architect@example.com", page)

    def test_an_incomplete_publish_is_explained_beside_the_gap(self):
        page = render_index_html(
            [record()],
            attempts=[build_attempt_record(reason="publish_incomplete", run_id="5101")],
        )
        self.assertIn("did not complete", page)
        self.assertIn("publish_incomplete", page)

    def test_html_escaping_survives_a_hostile_approver_name(self):
        evidence = approved_evidence()
        evidence["approver"] = "<script>alert(1)</script>"
        page = render_index_html([record(approval_evidence=evidence)])
        self.assertNotIn("<script>alert", page)
        self.assertIn("&lt;script&gt;", page)


class RegisterStoreTest(unittest.TestCase):
    """A directory of files, appended to and never rewritten."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.store = RegisterStore(Path(self._tmp.name) / "register")

    def test_appending_writes_the_record_the_population_and_the_indexes(self):
        written = self.store.append(record(position=self.store.next_position()))
        self.assertTrue(Path(written["record_path"]).exists())
        self.assertTrue(Path(written["population_path"]).exists())
        for name in ("index.csv", "index.jsonl", "index.html", "README.md"):
            with self.subTest(name=name):
                self.assertTrue((self.store.root / name).exists())

    def test_the_readme_explains_how_to_check_the_register(self):
        self.store.append(record(position=self.store.next_position()))
        readme = (self.store.root / "README.md").read_text(encoding="utf-8")
        self.assertIn("record_sha256", readme)
        self.assertIn("pipelines/approvals", readme)
        self.assertIn("No software from this repository", readme)

    def test_a_second_append_chains_onto_the_first(self):
        first = record(position=self.store.next_position())
        self.store.append(first)
        second = record(position=self.store.next_position(), published_at="2026-07-31T18:00:00Z")
        self.store.append(second)
        self.assertEqual(second["chain"]["previous_record_sha256"], first["record_sha256"])
        self.assertTrue(verify_register(self.store.records())["ok"])

    def test_a_record_is_never_rewritten_in_place(self):
        built = record(position=self.store.next_position())
        self.store.append(built)
        with self.assertRaises(PublicationRegisterError) as raised:
            self.store.append(built)
        self.assertIn("append-only", str(raised.exception))

    def test_a_sequence_cannot_be_occupied_twice(self):
        self.store.append(record(position=self.store.next_position()))
        with self.assertRaises(PublicationRegisterError):
            self.store.append(record(published_at="2026-07-31T18:00:00Z"))

    def test_attempts_live_apart_from_records(self):
        self.store.append_attempt(build_attempt_record(reason="promotion_refused"))
        self.assertEqual(self.store.records(), [])
        self.assertEqual(len(self.store.attempts()), 1)

    def test_files_lists_everything_a_copy_would_need(self):
        self.store.append(record(position=self.store.next_position()))
        names = {path.relative_to(self.store.root).as_posix() for path in self.store.files()}
        self.assertIn("index.csv", names)
        self.assertTrue(any(name.startswith("records/") for name in names))
        self.assertTrue(any(name.startswith("population/") for name in names))


class EvidenceArchiveConfigurationTest(unittest.TestCase):
    """Three states, because each one calls for a different response."""

    def test_an_absent_section_names_what_is_missing(self):
        described = describe_archive({})
        self.assertEqual(described["state"], ARCHIVE_NOT_CONFIGURED)
        self.assertIn("publishing.evidence_archive", described["missing"])

    def test_a_deliberately_disabled_archive_is_distinguishable_from_an_absent_one(self):
        """An auditor may ask why it is off; "never set up" is a different answer."""
        described = describe_archive({"enabled": False})
        self.assertEqual(described["state"], ARCHIVE_DISABLED)

    def test_an_incomplete_section_names_the_fields_still_needed(self):
        described = describe_archive({"tenant_id": "t", "client_id": "c"})
        self.assertEqual(described["state"], ARCHIVE_NOT_CONFIGURED)
        self.assertIn("site_url", described["missing"])
        self.assertIn("document_library", described["missing"])

    def test_a_complete_section_is_ready_but_not_claimed_reachable(self):
        described = describe_archive(
            {
                "tenant_id": "t",
                "client_id": "c",
                "site_url": "https://example.sharepoint.com/sites/records",
                "document_library": "Governance Evidence",
                "retention_label": "EA Governance Evidence - 7 Years",
                "retention_years": 7,
            }
        )
        self.assertEqual(described["state"], ARCHIVE_READY)
        self.assertIn("only proven by --probe", described["detail"])
        self.assertEqual(described["retention_years"], 7)

    @unittest.skipIf(GOVERNANCE_ROOT is None, "no governance repository; see scripts/testing/governance_corpus.py")
    def test_the_shipped_configuration_declares_the_archive_without_pretending_it_is_live(self):
        """The section exists so the pipeline can report it; the site is a setup step.

        The shipped configuration is the governance repository's publish config,
        which is where a deployment's settings now live."""
        config = governance_config()
        section = config["publishing"]["evidence_archive"]
        self.assertEqual(describe_archive(section)["state"], ARCHIVE_NOT_CONFIGURED)
        self.assertTrue(section["retention_label"])
        self.assertIn("Purview", section["retention_notes"])


class RegisterCliTest(unittest.TestCase):
    """The pipeline's view: what the commands write, and what they exit with."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.register_dir = self.root / "register"

        self.fingerprint_file = self.root / "publication_fingerprint.head.json"
        write_publication_fingerprint(fingerprint(), self.fingerprint_file)

        self.approval_file = self.root / "governance_approval.v1.json"
        self.approval_file.write_text(json.dumps(approved_evidence()), encoding="utf-8")
        self.confirmed_file = self.root / "confirmed_approval.v1.json"
        self.confirmed_file.write_text(json.dumps(confirmed_approval()), encoding="utf-8")

        self.model_file = self.root / "model.v1.json"
        self.model_file.write_text(
            json.dumps(model(standard("PLAT-09"), standard("PLAT-10", status="Proposed"))),
            encoding="utf-8",
        )

        self.evidence_file = self.root / "publish.json"
        self.evidence_file.write_text(json.dumps(publish_evidence()), encoding="utf-8")

    def _record(self, *extra, history=()):
        path = self.root / "production_runs.json"
        path.write_text(json.dumps({"runs": list(history)}), encoding="utf-8")
        return register_main(
            [
                "record",
                "--register-dir",
                str(self.register_dir),
                "--head-fingerprint",
                str(self.fingerprint_file),
                "--approval-evidence",
                str(self.approval_file),
                "--model",
                str(self.model_file),
                "--publish-evidence",
                str(self.evidence_file),
                "--pull-request-id",
                "42",
                "--last-merge-source-commit",
                PR_HEAD_COMMIT,
                "--approval-required",
                "true",
                "--confirmed-approval",
                str(self.confirmed_file),
                "--commit-sha",
                MERGE_COMMIT,
                "--run-id",
                "5100",
                "--deployment-history",
                str(path),
                "--json",
                *extra,
            ]
        )

    def test_a_publish_that_restarts_the_chain_is_recorded_and_says_so(self):
        """The content is out, so the record is written. The pipeline reads the rest."""
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(self._record(history=[
                {"run_id": 5098, "published": True}, {"run_id": 5097, "published": False},
            ]), 0)
        printed = json.loads(out.getvalue())
        self.assertEqual(printed["chain_state"], CHAIN_UNLINKED)
        self.assertEqual(printed["missing_runs"], [ran(5097, published=False), ran(5098)])
        written = RegisterStore(self.register_dir).records()[0]
        self.assertEqual(written["chain"]["missing_runs"], printed["missing_runs"])

    def test_seeding_with_nothing_to_continue_leaves_a_register_that_can_be(self):
        self.assertEqual(register_main(["seed", "--register-dir", str(self.register_dir)]), 0)
        following = self.root / "following"
        self.assertEqual(register_main(
            ["seed", "--register-dir", str(following), "--from", str(self.register_dir)]
        ), 0)
        self.assertEqual(register_main(
            ["seed", "--register-dir", str(following), "--from", str(self.root / "nowhere")]
        ), 2)

    def test_a_history_that_is_not_one_stops_the_command(self):
        """Read as "nothing was published", it would open a second chain."""
        for text in ("{}", '{"runs": {}}', '{"runs": [{"run_id": 5098}]}', '{"runs": [5098]}'):
            with self.subTest(text):
                path = self.root / "bad.json"
                path.write_text(text, encoding="utf-8")
                self.assertEqual(self._record("--deployment-history", str(path)), 2)
                self.assertEqual(RegisterStore(self.register_dir).records(), [])

    def test_leaving_the_history_out_is_an_error(self):
        with self.assertRaises(SystemExit):
            register_main(["record", "--register-dir", str(self.register_dir)])

    def test_an_approval_azure_devops_did_not_confirm_is_not_recorded(self):
        """The register re-runs the gate, so it has to refuse what the gate refuses."""
        self.confirmed_file.write_text(
            json.dumps(confirmed_approval(approval_id="approval-9")), encoding="utf-8"
        )
        self.assertEqual(self._record(), 1)
        self.assertEqual(RegisterStore(self.register_dir).records(), [])

    def test_a_publish_refused_before_any_evidence_was_fetched_is_still_explained(self):
        """Azure DevOps confirmed no approval, so there was no file to download."""
        self.approval_file.unlink()
        self.confirmed_file.unlink()
        self.assertEqual(self._record(), 1)
        store = RegisterStore(self.register_dir)
        self.assertEqual(store.records(), [])
        attempts = [
            json.loads(path.read_text(encoding="utf-8"))
            for path in (self.register_dir / "attempts").glob("*.json")
        ]
        self.assertEqual(len(attempts), 1)
        self.assertIn("no approval evidence", json.dumps(attempts[0]))

    def test_a_good_publish_is_recorded_and_verifies(self):
        self.assertEqual(self._record(), 0)
        store = RegisterStore(self.register_dir)
        self.assertEqual(len(store.records()), 1)
        self.assertEqual(store.records()[0]["adoption"]["adopted_standard_count"], 1)
        self.assertEqual(
            register_main(["verify", "--register-dir", str(self.register_dir), "--json"]), 0
        )

    def test_a_refused_promotion_writes_an_attempt_and_exits_non_zero(self):
        """The gate said no. There is no publication, and the gap is explained."""
        self.assertEqual(self._record("--pull-request-id", "99"), 1)
        store = RegisterStore(self.register_dir)
        self.assertEqual(store.records(), [])
        attempts = store.attempts()
        self.assertEqual(len(attempts), 1)
        self.assertEqual(attempts[0]["reason"], "promotion_refused")

    def test_a_fingerprint_the_approval_does_not_cover_is_refused(self):
        """The same binding the gate enforces, re-derived after the fact."""
        write_publication_fingerprint(fingerprint(OTHER_FINGERPRINT), self.fingerprint_file)
        self.assertEqual(self._record(), 1)
        self.assertEqual(RegisterStore(self.register_dir).attempts()[0]["reason"], "promotion_refused")

    def test_an_incomplete_publish_writes_an_attempt_naming_the_reason(self):
        self.evidence_file.write_text(json.dumps(publish_evidence(status="failed")), encoding="utf-8")
        self.assertEqual(self._record(), 1)
        attempt = RegisterStore(self.register_dir).attempts()[0]
        self.assertEqual(attempt["reason"], "publish_incomplete")
        self.assertTrue(attempt["problems"])

    def test_a_missing_evidence_file_is_a_fact_about_the_publish_not_an_argument_error(self):
        self.evidence_file.unlink()
        self.assertEqual(self._record(), 1)
        self.assertEqual(RegisterStore(self.register_dir).attempts()[0]["reason"], "publish_incomplete")

    def test_a_tampered_register_fails_verification_from_the_command_line(self):
        self._record()
        store = RegisterStore(self.register_dir)
        path = next(store.records_dir.glob("*.json"))
        payload = json.loads(path.read_text(encoding="utf-8"))
        payload["adoption"]["adopted_standard_count"] = 99
        path.write_text(json.dumps(payload), encoding="utf-8")
        self.assertEqual(
            register_main(["verify", "--register-dir", str(self.register_dir), "--json"]), 1
        )

    def test_the_population_command_answers_a_date(self):
        self._record()
        output = self.root / "population.csv"
        self.assertEqual(
            register_main(
                [
                    "population",
                    "--register-dir",
                    str(self.register_dir),
                    "--as-of",
                    "2099-01-01",
                    "--output",
                    str(output),
                    "--json",
                ]
            ),
            0,
        )
        rows = list(csv.DictReader(io.StringIO(output.read_text(encoding="utf-8"))))
        self.assertEqual([row["standard_id"] for row in rows], ["PLAT-09"])

    def test_a_date_before_any_publication_reports_that_rather_than_the_nearest(self):
        self._record()
        self.assertEqual(
            register_main(
                [
                    "population",
                    "--register-dir",
                    str(self.register_dir),
                    "--as-of",
                    "2020-01-01",
                    "--json",
                ]
            ),
            1,
        )

    def test_preflight_reports_an_unconfigured_archive_and_passes_by_default(self):
        config = self.root / "config.json"
        config.write_text(json.dumps({"publishing": {}}), encoding="utf-8")
        self.assertEqual(register_main(["preflight", "--config", str(config), "--json"]), 0)

    def test_preflight_refuses_when_the_archive_is_required(self):
        """The fail-closed switch, and the only place it can be honoured."""
        config = self.root / "config.json"
        config.write_text(json.dumps({"publishing": {}}), encoding="utf-8")
        self.assertEqual(
            register_main(["preflight", "--config", str(config), "--require", "--json"]), 1
        )

    def test_archiving_without_a_configured_archive_reports_and_passes(self):
        self._record()
        config = self.root / "config.json"
        config.write_text(json.dumps({"publishing": {}}), encoding="utf-8")
        self.assertEqual(
            register_main(
                ["archive", "--register-dir", str(self.register_dir), "--config", str(config), "--json"]
            ),
            0,
        )

    def test_archiving_fails_when_it_is_required_and_not_configured(self):
        self._record()
        config = self.root / "config.json"
        config.write_text(json.dumps({"publishing": {}}), encoding="utf-8")
        self.assertEqual(
            register_main(
                [
                    "archive",
                    "--register-dir",
                    str(self.register_dir),
                    "--config",
                    str(config),
                    "--require",
                    "--json",
                ]
            ),
            1,
        )


class RegisterPolicyMatchesTheControlExportTest(unittest.TestCase):
    """The register and the AuditBoard export must resolve one policy, not two.

    `TargetBase.governance_policy_config` honours a `publishing.<target>.governance`
    block in preference to the top-level one, and documents that as supported.
    `register_cli._governance_policy` used to read the top-level `governance` key
    and nothing else. The two agreed only because the shipped config declares
    `governance` in one place -- so the first person to use the documented override
    on `auditboard` would have had the register attest a population the export
    never asserted, silently, in the one document an auditor treats as
    authoritative.

    The override used here is the one the lifecycle module names as likely:
    the organization deciding that `Active` is its word for adopted. Under the default
    policy `Active` aliases to `Proposed` and is not a control; under the override
    it is.
    """

    ADOPTED = "PLAT-09"
    ACTIVE = "PLAT-10"
    AUDITBOARD_OVERRIDE = {"lifecycle": {"status_aliases": {"Active": "Adopted"}}}

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.register_dir = self.root / "register"

        self.fingerprint_file = self.root / "publication_fingerprint.head.json"
        write_publication_fingerprint(fingerprint(), self.fingerprint_file)

        self.approval_file = self.root / "governance_approval.v1.json"
        self.approval_file.write_text(json.dumps(approved_evidence()), encoding="utf-8")
        self.confirmed_file = self.root / "confirmed_approval.v1.json"
        self.confirmed_file.write_text(json.dumps(confirmed_approval()), encoding="utf-8")

        self.model_file = self.root / "model.v1.json"
        self.model_file.write_text(
            json.dumps(model(standard(self.ADOPTED), standard(self.ACTIVE, status="Active"))),
            encoding="utf-8",
        )

        self.evidence_file = self.root / "publish.json"
        self.evidence_file.write_text(json.dumps(publish_evidence()), encoding="utf-8")

    def _config(self, *, auditboard_governance=None) -> Path:
        section = {"control_id_prefix": ""}
        if auditboard_governance is not None:
            section["governance"] = auditboard_governance
        path = self.root / "doc_system_config.v1.json"
        path.write_text(
            json.dumps(
                {
                    "governance": {"lifecycle": {"adopted_status": "Adopted"}},
                    "publishing": {"auditboard": section},
                }
            ),
            encoding="utf-8",
        )
        return path

    def _recorded(self, config_path: Path) -> dict:
        history = self.root / "production_runs.json"
        history.write_text('{"runs": []}', encoding="utf-8")
        code = register_main(
            [
                "record",
                "--register-dir", str(self.register_dir),
                "--head-fingerprint", str(self.fingerprint_file),
                "--approval-evidence", str(self.approval_file),
                "--model", str(self.model_file),
                "--config", str(config_path),
                "--publish-evidence", str(self.evidence_file),
                "--pull-request-id", "42",
                "--last-merge-source-commit", PR_HEAD_COMMIT,
                "--approval-required", "true",
                "--confirmed-approval", str(self.confirmed_file),
                "--commit-sha", MERGE_COMMIT,
                "--run-id", "5100",
                "--deployment-history", str(history),
                "--json",
            ]
        )
        self.assertEqual(code, 0)
        return RegisterStore(self.register_dir).records()[0]

    def _exported_control_ids(self, config_path: Path) -> list:
        """What `auditboard` actually asserts, produced by the target itself."""
        document = json.loads(config_path.read_text(encoding="utf-8"))
        output_dir = self.root / "auditboard_export"
        get_target("auditboard").publish(
            PublishContext(
                target_config=document["publishing"]["auditboard"],
                model_path=self.model_file,
                output_dir=output_dir,
                governance=document["governance"],
            )
        )
        rows = list(
            csv.DictReader(
                io.StringIO((output_dir / "controls.csv").read_text(encoding="utf-8"))
            )
        )
        return [row["control_id"] for row in rows]

    def test_a_per_target_auditboard_override_reaches_the_register(self):
        """The case that was silently wrong: the override widens the population."""
        record = self._recorded(self._config(auditboard_governance=self.AUDITBOARD_OVERRIDE))
        self.assertEqual(
            [row["standard_id"] for row in record["population"]],
            [self.ADOPTED, self.ACTIVE],
        )
        self.assertEqual(record["adoption"]["adopted_standard_count"], 2)

    def test_the_register_and_the_control_export_cannot_disagree(self):
        """Asserted against the target's own output, not against a second reading."""
        config_path = self._config(auditboard_governance=self.AUDITBOARD_OVERRIDE)
        record = self._recorded(config_path)
        self.assertEqual(
            [row["standard_id"] for row in record["population"]],
            self._exported_control_ids(config_path),
        )

    def test_the_top_level_section_still_governs_when_no_target_overrides_it(self):
        """The common case, and the one the shipped configuration is."""
        config_path = self._config()
        record = self._recorded(config_path)
        self.assertEqual([row["standard_id"] for row in record["population"]], [self.ADOPTED])
        self.assertEqual(
            [row["standard_id"] for row in record["population"]],
            self._exported_control_ids(config_path),
        )

    def test_the_recorded_vocabulary_is_the_one_the_population_was_taken_under(self):
        """A count is unreadable without the word that produced it."""
        record = self._recorded(self._config(auditboard_governance=self.AUDITBOARD_OVERRIDE))
        self.assertEqual(record["adoption"]["adopted_status"], "Adopted")
        self.assertEqual(record["adoption"]["policy"]["status_aliases"]["active"], "Adopted")


class PipelineWiringTest(unittest.TestCase):
    """The names and the ordering the register depends on, asserted against the YAML.

    None of this executes the pipeline. It checks the mistakes a rename or a
    reordering introduces silently -- particularly the ordering, since where the
    archive check sits relative to the upload is the whole fail-closed argument.
    """

    @classmethod
    def setUpClass(cls):
        cls.pipeline = yaml.safe_load(PIPELINE_PATH.read_text(encoding="utf-8"))
        cls.stages = {stage["stage"]: stage for stage in cls.pipeline["stages"]}

    def _deploy_steps(self, stage_name):
        job = self.stages[stage_name]["jobs"][0]
        return job["strategy"]["runOnce"]["deploy"]["steps"]

    def _display_names(self, steps):
        return [step.get("displayName", step.get("template", "")) for step in steps]

    def test_both_templates_exist_and_parse(self):
        for path in (RECORD_TEMPLATE_PATH, RETAIN_TEMPLATE_PATH):
            with self.subTest(template=path.name):
                self.assertTrue(path.exists())
                self.assertIn("steps", yaml.safe_load(path.read_text(encoding="utf-8")))

    def test_the_pull_request_run_is_leased_so_its_evidence_survives_the_merge(self):
        steps = self.stages["Validate"]["jobs"][0]["steps"]
        templates = [step.get("template") for step in steps if "template" in step]
        self.assertIn("templates/retain-run.yml", templates)

    def test_the_lease_is_taken_after_the_evidence_is_published(self):
        """A lease on a run whose artifacts are not yet published protects nothing."""
        steps = self.stages["Validate"]["jobs"][0]["steps"]
        lease = max(
            index for index, step in enumerate(steps) if step.get("template") == "templates/retain-run.yml"
        )
        approval_artifact = next(
            index
            for index, step in enumerate(steps)
            if step.get("inputs", {}).get("artifact") == "approval-evidence"
        )
        self.assertGreater(lease, approval_artifact)

    def test_the_archive_is_checked_before_anything_is_uploaded(self):
        """After the upload there is nothing left to withhold."""
        names = self._display_names(self._deploy_steps("Publish"))
        self.assertLess(
            names.index("Check the evidence archive before publishing"),
            names.index("Publish document bundle to SharePoint"),
        )

    def test_the_record_is_written_after_the_publish_it_describes(self):
        steps = self._deploy_steps("Publish")
        names = self._display_names(steps)
        self.assertLess(
            names.index("Publish document bundle to SharePoint"),
            names.index("templates/record-publication.yml"),
        )

    def test_the_record_is_written_after_the_gate_so_it_cannot_inform_it(self):
        names = self._display_names(self._deploy_steps("Publish"))
        self.assertLess(
            names.index("Enforce the approval this build is publishing under"),
            names.index("templates/record-publication.yml"),
        )

    def test_the_recorded_fingerprint_is_the_one_this_build_recomputed(self):
        """Never the copy inside the approval evidence, which would prove nothing."""
        step = next(
            step
            for step in self._deploy_steps("Publish")
            if step.get("template") == "templates/record-publication.yml"
        )
        self.assertIn("publication-fingerprint", step["parameters"]["fingerprintFile"])
        self.assertNotIn("governance_approval", step["parameters"]["fingerprintFile"])

    def test_the_recorded_model_comes_from_the_bundle_that_was_published(self):
        """Not rebuilt in Publish, which would describe a build nobody approved."""
        step = next(
            step
            for step in self._deploy_steps("Publish")
            if step.get("template") == "templates/record-publication.yml"
        )
        self.assertEqual(step["parameters"]["modelPath"], "$(publishedModelPath)")
        self.assertIn("sharepoint-package", self.pipeline["variables"]["publishedModelPath"])

    def test_the_register_steps_run_even_when_the_publish_failed(self):
        """A publish that failed halfway is the case the register has to explain."""
        template = yaml.safe_load(RECORD_TEMPLATE_PATH.read_text(encoding="utf-8"))
        conditions = {
            step.get("displayName"): step.get("condition") for step in template["steps"]
        }
        for name in (
            "Find the register as it stood before this publish",
            "Seed the register from the previous publish",
        ):
            self.assertEqual(conditions[name], "always()")
        # Not `succeeded()`: only a register that could not be continued stops them.
        for name in (
            "Record this publication in the register",
            "Verify the register chain",
            "Publish the publication register",
            "Copy the register to the durable evidence archive",
        ):
            self.assertEqual(
                conditions[name], "and(always(), eq(variables['registerSeeded'], 'true'))"
            )

    def test_the_register_artifact_is_published_before_the_archive_is_attempted(self):
        """A failed upload must still leave the record somewhere."""
        template = yaml.safe_load(RECORD_TEMPLATE_PATH.read_text(encoding="utf-8"))
        names = [step.get("displayName", "") for step in template["steps"]]
        self.assertLess(
            names.index("Publish the publication register"),
            names.index("Copy the register to the durable evidence archive"),
        )

    def test_the_prior_register_comes_from_the_run_that_holds_it(self):
        """Not from the newest run of main, which need not have published at all.

        And a download that fails is a failure: carrying on without the register
        would open a second chain.
        """
        template = yaml.safe_load(RECORD_TEMPLATE_PATH.read_text(encoding="utf-8"))
        downloads = [
            step for step in template["steps"] if step.get("task", "").startswith("DownloadPipelineArtifact")
        ]
        self.assertEqual(len(downloads), 1, "two registers cannot be merged into one chain")
        inputs = downloads[0]["inputs"]
        self.assertEqual(inputs["buildVersionToDownload"], "specific")
        self.assertEqual(inputs["pipelineId"], "$(priorRegisterRun)")
        self.assertEqual(inputs["artifactName"], "$(priorRegisterArtifact)")
        self.assertNotIn("continueOnError", downloads[0])

    def test_the_approval_download_is_not_taken_from_whichever_run_is_latest(self):
        """The contrast above must not have leaked into the evidence download.

        The register may come from a run that failed. The approval may come only
        from the run Azure DevOps confirmed.
        """
        download = next(
            step
            for step in self._deploy_steps("Publish")
            if step.get("inputs", {}).get("artifactName") == "governance-approval"
        )
        self.assertEqual(download["inputs"]["buildVersionToDownload"], "specific")
        self.assertNotIn("continueOnError", download)

    def test_the_retention_defaults_are_declared_once_in_the_pipeline(self):
        variables = self.pipeline["variables"]
        self.assertIn("evidenceLeaseDays", variables)
        self.assertIn("requireEvidenceArchive", variables)
        self.assertEqual(variables["requireEvidenceArchive"], "false")


if __name__ == "__main__":
    unittest.main()
