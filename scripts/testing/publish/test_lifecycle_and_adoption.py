"""Tests for the governance lifecycle: what is adopted, and what that permits.

The property under test throughout is that content copied from another
organization cannot become a control the organization has asserted. Several of these
tests would have passed before the change for the wrong reason -- the old
AuditBoard filter looked for exactly the value the inherited content carries --
so they are written against the inherited value specifically rather than against
an invented one.
"""

import copy
import csv
import io
import json
import tempfile
import unittest
from pathlib import Path

from docs_studio_publish.lifecycle import (
    CANONICAL_STATUSES,
    DEFAULT_STATUS,
    SOURCE_ALIASED,
    SOURCE_DECLARED,
    SOURCE_DEFAULTED,
    SOURCE_UNRECOGNIZED,
    STATUS_ADOPTED,
    STATUS_DEFERRED,
    STATUS_DEPRECATED,
    STATUS_DRAFT,
    STATUS_PROPOSED,
    STATUS_RETIRED,
    GovernancePolicy,
    apply_status,
    is_adopted,
    is_in_force,
    is_retired,
    status_breakdown,
    status_of,
)
from docs_studio_publish.model import MODEL_SCHEMA_VERSION
from docs_studio_publish.quality import (
    SEVERITY_ERROR,
    SEVERITY_WARNING,
    adoption_summary,
    entity_adoption_gaps,
    evaluate_model_quality,
    render_adoption_report,
    render_entity_adoption_gaps,
)
from docs_studio_publish.targets import PublishContext
from docs_studio_publish.targets.auditboard import AuditBoardTarget
from docs_studio_publish.targets.site import StaticSiteTarget
from docs_studio_publish.targets.sharepoint_site import (
    SharePointSiteConfig,
    render_site_pages,
)

from .test_model_and_quality import ADOPTED_OWNER, adopted_model, sample_model

REPO_ROOT = Path(__file__).resolve().parents[3]


class StatusResolutionTest(unittest.TestCase):
    def setUp(self):
        self.policy = GovernancePolicy()

    def test_canonical_values_pass_through(self):
        for status in CANONICAL_STATUSES:
            with self.subTest(status=status):
                resolved = self.policy.resolve(status)
                self.assertEqual(resolved.status, status)
                self.assertEqual(resolved.source, SOURCE_DECLARED)

    def test_resolution_is_case_insensitive(self):
        self.assertEqual(self.policy.resolve("adopted").status, STATUS_ADOPTED)
        self.assertEqual(self.policy.resolve("  DEFERRED ").status, STATUS_DEFERRED)

    def test_inherited_active_becomes_proposed_not_adopted(self):
        """The single most important mapping in the module."""
        resolved = self.policy.resolve("Active")
        self.assertEqual(resolved.status, STATUS_PROPOSED)
        self.assertEqual(resolved.declared, "Active")
        self.assertEqual(resolved.source, SOURCE_ALIASED)

    def test_inherited_pattern_approved_becomes_proposed(self):
        self.assertEqual(self.policy.resolve("Approved").status, STATUS_PROPOSED)

    def test_deprecated_is_in_force_not_retired(self):
        """Deprecated used to resolve to Retired, which would have withdrawn a
        control that still binds; terrane-governance means the same by it."""
        self.assertEqual(self.policy.resolve("Deprecated").status, STATUS_DEPRECATED)
        self.assertTrue(is_in_force({"status": "Deprecated"}))
        self.assertFalse(is_adopted({"status": "Deprecated"}))
        self.assertFalse(is_in_force({"status": "Retired"}))
        self.assertFalse(is_in_force({"status": "Proposed"}))

    def test_unstated_defaults_to_draft(self):
        for raw in ("", "   ", None):
            with self.subTest(raw=raw):
                resolved = self.policy.resolve(raw)
                self.assertEqual(resolved.status, STATUS_DRAFT)
                self.assertEqual(resolved.declared, "")
                self.assertEqual(resolved.source, SOURCE_DEFAULTED)

    def test_default_is_never_the_adopted_status(self):
        self.assertNotEqual(DEFAULT_STATUS, STATUS_ADOPTED)

    def test_unrecognized_value_falls_back_rather_than_being_kept(self):
        """A typo must not produce a status outside the vocabulary."""
        resolved = self.policy.resolve("Adpoted")
        self.assertEqual(resolved.status, STATUS_DRAFT)
        self.assertEqual(resolved.declared, "Adpoted")
        self.assertEqual(resolved.source, SOURCE_UNRECOGNIZED)
        self.assertFalse(self.policy.is_adopted_status("Adpoted"))

    def test_non_string_values_do_not_raise(self):
        for raw in (7, True, [], {}):
            with self.subTest(raw=raw):
                self.assertIn(self.policy.resolve(raw).status, CANONICAL_STATUSES)


class PolicyConfigurationTest(unittest.TestCase):
    def test_absent_section_yields_the_safe_defaults(self):
        for config in (None, {}, {"lifecycle": None}, "not a mapping"):
            with self.subTest(config=config):
                policy = GovernancePolicy.from_mapping(config)
                self.assertEqual(policy.adopted_status, STATUS_ADOPTED)
                self.assertEqual(policy.default_status, STATUS_DRAFT)
                self.assertEqual(policy.resolve("Active").status, STATUS_PROPOSED)

    def test_adopted_status_can_be_renamed(self):
        policy = GovernancePolicy.from_mapping(
            {
                "lifecycle": {
                    "statuses": ["Active", "Draft", "Retired"],
                    "adopted_status": "Active",
                    "replace_status_aliases": True,
                }
            }
        )
        self.assertTrue(policy.is_adopted_status("Active"))
        self.assertFalse(policy.is_adopted_status("Draft"))

    def test_custom_aliases_extend_the_defaults(self):
        policy = GovernancePolicy.from_mapping(
            {"lifecycle": {"status_aliases": {"Ratified": "Adopted"}}}
        )
        self.assertTrue(policy.is_adopted_status("Ratified"))
        self.assertEqual(policy.resolve("Active").status, STATUS_PROPOSED)

    def test_replacing_aliases_drops_the_inherited_mappings(self):
        policy = GovernancePolicy.from_mapping(
            {"lifecycle": {"replace_status_aliases": True}}
        )
        self.assertEqual(policy.resolve("Active").source, SOURCE_UNRECOGNIZED)

    def test_a_default_of_adopted_is_refused(self):
        """Otherwise every unstated entity becomes an asserted control."""
        policy = GovernancePolicy.from_mapping(
            {"lifecycle": {"default_status": "Adopted"}}
        )
        self.assertNotEqual(policy.default_status, policy.adopted_status)
        self.assertFalse(policy.is_adopted_status(""))

    def test_an_unparseable_placeholder_pattern_is_dropped_not_fatal(self):
        policy = GovernancePolicy.from_mapping(
            {"placeholders": {"text_patterns": ["[unclosed", r"\bNOPE\b"]}}
        )
        self.assertEqual(policy.placeholder_hits("this is NOPE"), ["NOPE"])


class EntityStatusTest(unittest.TestCase):
    def test_apply_status_records_the_authored_value(self):
        entity = {"id": "APP-01", "status": "Active"}
        resolution = apply_status(entity)
        self.assertEqual(entity["status"], STATUS_PROPOSED)
        self.assertEqual(entity["status_declared"], "Active")
        self.assertEqual(resolution.source, SOURCE_ALIASED)

    def test_apply_status_is_idempotent(self):
        entity = {"id": "APP-01", "status": "Active"}
        apply_status(entity)
        first = copy.deepcopy(entity)
        apply_status(entity)
        self.assertEqual(entity, first)

    def test_apply_status_defaults_and_records_the_absence(self):
        entity = {"id": "APP-01"}
        apply_status(entity)
        self.assertEqual(entity["status"], STATUS_DRAFT)
        self.assertEqual(entity["status_declared"], "")
        self.assertFalse(is_adopted(entity))

    def test_a_normalized_default_survives_a_second_pass(self):
        """`status_declared` empty means "author said nothing", not "re-derive"."""
        entity = {"id": "APP-01", "status": STATUS_DRAFT, "status_declared": ""}
        self.assertEqual(status_of(entity), STATUS_DRAFT)

    def test_an_old_model_carrying_active_is_not_adopted(self):
        """A model built before the vocabulary existed must still be safe."""
        entity = {"id": "APP-01", "status": "Active"}
        self.assertFalse(is_adopted(entity))
        self.assertEqual(status_of(entity), STATUS_PROPOSED)

    def test_is_retired_detects_both_the_word_and_its_alias(self):
        self.assertTrue(is_retired({"status": "Retired"}))
        self.assertTrue(is_retired({"status": "Withdrawn"}))
        self.assertFalse(is_retired({"status": "Deprecated"}))
        self.assertFalse(is_retired({"status": "Adopted"}))

    def test_breakdown_counts_by_status_and_by_source(self):
        breakdown = status_breakdown(
            [
                {"status": "Adopted"},
                {"status": "Active"},
                {"status": "Active"},
                {},
                {"status": "Nonsense"},
            ]
        )
        self.assertEqual(breakdown["total"], 5)
        self.assertEqual(breakdown["by_status"][STATUS_ADOPTED], 1)
        self.assertEqual(breakdown["by_status"][STATUS_PROPOSED], 2)
        self.assertEqual(breakdown["by_status"][STATUS_DRAFT], 2)
        self.assertEqual(breakdown["by_source"][SOURCE_ALIASED], 2)
        self.assertEqual(breakdown["by_source"][SOURCE_DEFAULTED], 1)
        self.assertEqual(breakdown["by_source"][SOURCE_UNRECOGNIZED], 1)


class PlaceholderDetectionTest(unittest.TestCase):
    def setUp(self):
        self.policy = GovernancePolicy()

    def test_inherited_owner_values_are_placeholders(self):
        for owner in ("EA", "Enterprise Architecture", "enterprise architecture", "TBD"):
            with self.subTest(owner=owner):
                self.assertTrue(self.policy.is_placeholder_owner(owner))

    def test_a_real_owner_is_not_a_placeholder(self):
        for owner in (ADOPTED_OWNER, "Information Security", "Data Governance Office"):
            with self.subTest(owner=owner):
                self.assertFalse(self.policy.is_placeholder_owner(owner))

    def test_blank_owner_is_not_reported_as_a_placeholder(self):
        """Absence is a different finding, and gets its own code."""
        self.assertFalse(self.policy.is_placeholder_owner(""))
        self.assertFalse(self.policy.is_placeholder_owner(None))

    def test_source_method_product_name_is_detected_in_text(self):
        self.assertEqual(
            self.policy.placeholder_hits("Published through ArchPort Docs Studio."),
            ["ArchPort"],
        )

    def test_template_markers_are_detected(self):
        hits = self.policy.placeholder_hits("[Insert purpose] and TBD later")
        self.assertIn("TBD", hits)
        self.assertIn("[Insert purpose]", hits)

    def test_ordinary_governance_prose_is_not_flagged(self):
        """A gate that cries wolf gets switched off."""
        for text in (
            "Application ownership must be defined in the system catalog.",
            "Owners should review access on a quarterly cadence.",
            "The architecture review board approves waivers.",
        ):
            with self.subTest(text=text):
                self.assertEqual(self.policy.placeholder_hits(text), [])

    def test_owner_list_is_configurable(self):
        """The organization adopting the name takes it off the list."""
        policy = GovernancePolicy.from_mapping(
            {"placeholders": {"owner_groups": ["TBD"]}}
        )
        self.assertFalse(policy.is_placeholder_owner("Enterprise Architecture"))
        self.assertTrue(policy.is_placeholder_owner("TBD"))


class QualityGateStatusTest(unittest.TestCase):
    def codes(self, report, severity):
        return [
            f.code
            for f in report.findings
            if f.severity == severity
        ]

    def test_inherited_model_still_passes_the_gate(self):
        """The migration path: 130 inherited entities must not fail the build."""
        report = evaluate_model_quality(sample_model())
        self.assertTrue(report.ok, [f.message for f in report.errors])

    def test_unstated_status_is_a_warning_not_an_error(self):
        model = sample_model()
        del model["standards"][0]["status"]
        report = evaluate_model_quality(model)
        self.assertTrue(report.ok)
        self.assertIn("status_not_declared", self.codes(report, SEVERITY_WARNING))

    def test_translated_status_is_reported_once_per_collection(self):
        model = sample_model()
        model["standards"].append(copy.deepcopy(model["standards"][0]))
        model["standards"][1]["id"] = "APP-02"
        model["counts"]["standards"] = 2
        report = evaluate_model_quality(model)
        translated = [
            f
            for f in report.warnings
            if f.code == "status_translated" and f.collection == "standards"
        ]
        self.assertEqual(len(translated), 1)
        self.assertIn("2 standards", translated[0].message)

    def test_unknown_status_is_a_warning_on_any_collection(self):
        model = sample_model()
        model["patterns"][0]["status"] = "Perhaps"
        report = evaluate_model_quality(model)
        self.assertTrue(report.ok)
        unknown = [f for f in report.warnings if f.code == "unknown_status"]
        self.assertEqual([f.collection for f in unknown], ["patterns"])


class AdoptedOnlyRulesTest(unittest.TestCase):
    def error_codes(self, model, policy=None):
        return [f.code for f in evaluate_model_quality(model, policy).errors]

    def test_a_well_formed_adopted_standard_passes(self):
        report = evaluate_model_quality(adopted_model())
        self.assertTrue(report.ok, [f.message for f in report.errors])

    def test_adopted_standard_with_a_placeholder_owner_is_an_error(self):
        model = adopted_model()
        model["standards"][0]["owner_group"] = "Enterprise Architecture"
        self.assertIn("adopted_placeholder_owner", self.error_codes(model))

    def test_the_same_placeholder_owner_on_a_draft_is_not_an_error(self):
        model = adopted_model()
        model["standards"][0]["status"] = "Draft"
        model["standards"][0]["owner_group"] = "Enterprise Architecture"
        self.assertNotIn("adopted_placeholder_owner", self.error_codes(model))

    def test_adopted_standard_with_no_owner_is_an_error(self):
        model = adopted_model()
        model["standards"][0]["owner_group"] = ""
        self.assertIn("adopted_missing_owner", self.error_codes(model))

    def test_adopted_standard_with_no_evidence_type_is_an_error(self):
        model = adopted_model()
        model["standards"][0]["evidence_types"] = ["None"]
        self.assertIn("adopted_no_evidence_type", self.error_codes(model))

    def test_the_same_gap_on_a_proposed_standard_is_only_a_warning(self):
        model = sample_model()
        model["standards"][0]["evidence_types"] = ["None"]
        report = evaluate_model_quality(model)
        self.assertTrue(report.ok)
        self.assertIn("no_evidence_type", [f.code for f in report.warnings])

    def test_adopted_standard_with_no_verification_is_an_error(self):
        model = adopted_model()
        model["standards"][0]["verification_summary"] = "  "
        self.assertIn("adopted_missing_verification", self.error_codes(model))

    def test_adopted_standard_with_no_severity_is_an_error(self):
        model = adopted_model()
        model["standards"][0]["severity"] = ""
        self.assertIn("adopted_missing_severity", self.error_codes(model))

    def test_adopted_standard_carrying_placeholder_text_is_an_error(self):
        model = adopted_model()
        model["standards"][0]["statement"] = "Owners must register in ArchPort."
        errors = [
            f
            for f in evaluate_model_quality(model).errors
            if f.code == "adopted_placeholder_text"
        ]
        self.assertTrue(errors)
        self.assertIn("ArchPort", errors[0].message)

    def test_adopted_pattern_carrying_placeholder_text_is_an_error(self):
        model = adopted_model()
        model["patterns"][0]["status"] = "Adopted"
        model["patterns"][0]["summary"] = "Use the TBD gateway."
        self.assertIn("adopted_placeholder_text", self.error_codes(model))

    def test_placeholder_checks_can_be_switched_off(self):
        model = adopted_model()
        model["standards"][0]["owner_group"] = "Enterprise Architecture"
        policy = GovernancePolicy.from_mapping(
            {"placeholders": {"block_adoption": False}}
        )
        self.assertNotIn("adopted_placeholder_owner", self.error_codes(model, policy))

    def test_a_missing_pattern_never_blocks_adoption(self):
        """The lever that keeps incremental adoption possible."""
        model = adopted_model()
        model["standards"][0]["supported_by_pattern_ids"] = []
        report = evaluate_model_quality(model)
        self.assertTrue(report.ok, [f.message for f in report.errors])
        self.assertIn("no_supporting_pattern", [f.code for f in report.warnings])

    def test_adoption_does_not_depend_on_any_other_entity(self):
        """One standard can be adopted while everything around it is a draft."""
        model = adopted_model()
        model["principles"][0]["status"] = "Draft"
        model["patterns"][0]["status"] = "Draft"
        report = evaluate_model_quality(model)
        self.assertTrue(report.ok, [f.message for f in report.errors])
        self.assertEqual(report.adoption["adopted_standard_count"], 1)

    def test_error_findings_carry_the_entity_id(self):
        model = adopted_model()
        model["standards"][0]["owner_group"] = ""
        error = next(
            f
            for f in evaluate_model_quality(model).errors
            if f.code == "adopted_missing_owner"
        )
        self.assertEqual(error.entity_id, "APP-01")
        self.assertEqual(error.collection, "standards")
        self.assertEqual(error.severity, SEVERITY_ERROR)


class AdoptionSummaryTest(unittest.TestCase):
    def test_counts_every_collection_by_status(self):
        summary = adoption_summary(sample_model())
        self.assertEqual(
            summary["collections"]["standards"]["by_status"][STATUS_PROPOSED], 1
        )
        self.assertEqual(
            summary["collections"]["patterns"]["by_status"][STATUS_PROPOSED], 1
        )
        self.assertEqual(
            summary["collections"]["principles"]["by_status"][STATUS_DRAFT], 1
        )

    def test_ready_to_adopt_lists_what_could_be_adopted_today(self):
        model = sample_model()
        model["standards"][0]["owner_group"] = ADOPTED_OWNER
        summary = adoption_summary(model)
        self.assertEqual(summary["ready_to_adopt"], ["APP-01"])
        self.assertEqual(summary["blocked_standard_count"], 0)

    def test_blockers_name_the_entity_and_the_reasons(self):
        model = sample_model()
        model["standards"][0]["evidence_types"] = ["None"]
        summary = adoption_summary(model)
        self.assertEqual(summary["ready_to_adopt"], [])
        blocker = summary["blockers"][0]
        self.assertEqual(blocker["entity_id"], "APP-01")
        self.assertEqual(blocker["status"], STATUS_PROPOSED)
        codes = {reason["code"] for reason in blocker["reasons"]}
        self.assertIn("adopted_no_evidence_type", codes)
        self.assertIn("adopted_placeholder_owner", codes)

    def test_blocker_codes_are_tallied(self):
        summary = adoption_summary(sample_model())
        self.assertEqual(summary["blocker_codes"]["adopted_placeholder_owner"], 1)

    def test_summary_reaches_the_quality_report_payload(self):
        payload = evaluate_model_quality(sample_model()).to_dict()
        self.assertIn("adoption", payload)
        self.assertEqual(payload["adoption"]["adopted_standard_count"], 0)
        self.assertEqual(payload["adoption"]["policy"]["adopted_status"], STATUS_ADOPTED)

    def test_rendered_report_states_the_position_including_zero(self):
        lines = "\n".join(render_adoption_report(adoption_summary(sample_model())))
        self.assertIn("Adoption position", lines)
        self.assertIn("0 standard(s) adopted", lines)
        self.assertIn("Proposed=1", lines)
        self.assertIn("adopted_placeholder_owner=1", lines)

    def test_rendered_report_survives_an_empty_summary(self):
        self.assertEqual(render_adoption_report({}), ["Adoption: not evaluated."])


class EntityAdoptionGapsTest(unittest.TestCase):
    """The per-entity join that replaced the demo server's gaps table.

    The demo server derived an entity's source file by splitting the filename on
    `_`, which mislabels any entity whose filename prefix is not its id. The
    model carries `source_path`, so these tests are written against a source
    path that deliberately does not match the id.
    """

    def test_every_entity_appears_including_the_ones_with_no_gaps(self):
        model = sample_model()
        model["standards"][0]["owner_group"] = ADOPTED_OWNER
        rows = {row["entity_id"]: row for row in entity_adoption_gaps(model)}
        self.assertEqual(set(rows), {"BSA-01", "APP-01", "PAT-001"})
        self.assertEqual(rows["APP-01"]["reasons"], [])
        self.assertEqual(rows["APP-01"]["collection"], "standards")
        self.assertEqual(rows["APP-01"]["status"], STATUS_PROPOSED)

    def test_reasons_are_the_same_defects_the_summary_reports(self):
        model = sample_model()
        model["standards"][0]["evidence_types"] = ["None"]
        row = next(
            r for r in entity_adoption_gaps(model) if r["entity_id"] == "APP-01"
        )
        codes = {reason["code"] for reason in row["reasons"]}
        blocker = adoption_summary(model)["blockers"][0]
        self.assertEqual(codes, {reason["code"] for reason in blocker["reasons"]})

    def test_source_comes_from_the_model_not_the_filename(self):
        model = sample_model()
        model["standards"][0]["source_path"] = "DocsStudio/standards/renamed-file.md"
        row = next(
            r for r in entity_adoption_gaps(model) if r["entity_id"] == "APP-01"
        )
        self.assertEqual(row["source_path"], "DocsStudio/standards/renamed-file.md")

    def test_rendered_gaps_name_the_entity_its_file_and_its_reasons(self):
        lines = "\n".join(render_entity_adoption_gaps(entity_adoption_gaps(sample_model())))
        self.assertIn("Gaps for a control record", lines)
        self.assertIn("APP-01", lines)
        self.assertIn("DocsStudio/standards/APP-01.md", lines)
        self.assertIn("adopted_placeholder_owner", lines)
        self.assertIn("no gaps for a control record", lines)

    def test_rendering_nothing_produces_nothing(self):
        """So the CLI can render unconditionally without changing default output."""
        self.assertEqual(render_entity_adoption_gaps([]), [])


class SchemaContractTest(unittest.TestCase):
    def test_schema_version_is_a_major_bump(self):
        self.assertTrue(MODEL_SCHEMA_VERSION.startswith("4."), MODEL_SCHEMA_VERSION)

    def test_published_schema_declares_the_vocabulary(self):
        schema = json.loads(
            (
                REPO_ROOT / "docs" / "single_source" / "schemas" / "model.v1.schema.json"
            ).read_text(encoding="utf-8")
        )
        self.assertEqual(
            schema["$defs"]["lifecycleStatus"]["enum"], list(CANONICAL_STATUSES)
        )
        for collection in ("principle", "standard", "pattern"):
            with self.subTest(collection=collection):
                properties = schema["$defs"][collection]["properties"]
                self.assertEqual(
                    properties["status"]["$ref"], "#/$defs/lifecycleStatus"
                )
                self.assertEqual(
                    properties["status_declared"]["$ref"], "#/$defs/statusDeclared"
                )

    def test_inherited_values_are_absent_from_the_vocabulary(self):
        """`Active` must not be spellable as adopted by accident."""
        self.assertNotIn("Active", CANONICAL_STATUSES)
        self.assertNotIn("Approved", CANONICAL_STATUSES)


class StatusReachesTargetsTest(unittest.TestCase):
    """Status has to survive the model and change what each target emits."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def _model_path(self, folder, model):
        source = self.root / folder
        source.mkdir(parents=True, exist_ok=True)
        path = source / "model.v1.json"
        path.write_text(json.dumps(model), encoding="utf-8")
        return path

    def _site(self, folder, model):
        out = self.root / f"{folder}-out"
        StaticSiteTarget().publish(
            PublishContext(
                target_config={},
                model_path=self._model_path(folder, model),
                output_dir=out,
            )
        )
        return out

    def test_site_marks_a_non_adopted_standard_for_the_reader(self):
        page = (self._site("site-proposed", sample_model()) / "standard-app-01.html").read_text(
            encoding="utf-8"
        )
        self.assertIn("Proposed", page)
        self.assertIn("is not in force", page)
        self.assertIn('class="notice"', page)

    def test_site_does_not_mark_an_adopted_standard(self):
        page = (self._site("site-adopted", adopted_model()) / "standard-app-01.html").read_text(
            encoding="utf-8"
        )
        self.assertIn("badge-adopted", page)
        self.assertNotIn("is not in force", page)

    def test_site_landing_states_the_adoption_position(self):
        landing = (self._site("site-landing", sample_model()) / "index.html").read_text(
            encoding="utf-8"
        )
        self.assertIn("0 of 1 standards are adopted", landing)

    def test_site_publishes_deferred_content_because_it_is_the_review_surface(self):
        model = sample_model()
        model["standards"][0]["status"] = STATUS_DEFERRED
        out = self._site("site-deferred", model)
        self.assertTrue((out / "standard-app-01.html").exists())
        page = (out / "standard-app-01.html").read_text(encoding="utf-8")
        self.assertIn("deliberately not adopted", page)

    def test_site_search_index_carries_status(self):
        entries = json.loads(
            (self._site("site-search", sample_model()) / "assets/search-index.json").read_text(
                encoding="utf-8"
            )
        )
        standard = next(e for e in entries if e["kind"] == "Standard")
        self.assertEqual(standard["status"], STATUS_PROPOSED)

    def _pages(self, model, overrides=None):
        config = SharePointSiteConfig.from_mapping(
            {"site_url": "https://example.sharepoint.com/sites/gov", **(overrides or {})}
        )
        return render_site_pages(model, config)

    def test_sharepoint_site_publishes_a_proposed_standard_with_a_notice(self):
        pages, summary = self._pages(sample_model())
        page = next(p for p in pages if p.name.endswith("standard-app-01.aspx"))
        self.assertIn("Not adopted", page.inner_html)
        self.assertIn("Proposed", page.inner_html)
        self.assertEqual(summary["adopted_standards"], 0)
        self.assertEqual(summary["withheld_entities"], 0)

    def test_sharepoint_site_withholds_deferred_content(self):
        model = sample_model()
        model["standards"][0]["status"] = STATUS_DEFERRED
        pages, summary = self._pages(model)
        self.assertEqual(summary["standards"], 0)
        self.assertEqual(summary["withheld_entities"], 1)
        self.assertFalse([p for p in pages if p.name.endswith("standard-app-01.aspx")])

    def test_sharepoint_site_withholds_retired_content(self):
        model = adopted_model()
        model["standards"][0]["status"] = STATUS_RETIRED
        _, summary = self._pages(model)
        self.assertEqual(summary["standards"], 0)
        self.assertEqual(summary["withheld_entities"], 1)

    def test_sharepoint_site_withholding_is_configurable(self):
        model = sample_model()
        model["standards"][0]["status"] = STATUS_DEFERRED
        _, summary = self._pages(model, {"withheld_statuses": []})
        self.assertEqual(summary["standards"], 1)
        self.assertEqual(summary["withheld_entities"], 0)

    def test_sharepoint_site_rejects_an_unknown_withheld_status(self):
        from docs_studio_publish.errors import PublishConfigError

        with self.assertRaises(PublishConfigError) as raised:
            SharePointSiteConfig.from_mapping({"withheld_statuses": ["Nonsense"]})
        self.assertIn("withheld_statuses", raised.exception.details["invalid_fields"])

    def test_sharepoint_site_marks_an_adopted_standard_without_a_notice(self):
        pages, summary = self._pages(adopted_model())
        page = next(p for p in pages if p.name.endswith("standard-app-01.aspx"))
        self.assertNotIn("Not adopted", page.inner_html)
        self.assertEqual(summary["adopted_standards"], 1)

    def test_auditboard_exports_only_the_adopted_standard(self):
        model = adopted_model()
        model["standards"].append(copy.deepcopy(model["standards"][0]))
        model["standards"][1]["id"] = "APP-02"
        model["standards"][1]["status"] = "Active"
        model["counts"]["standards"] = 2
        out = self.root / "ab-mixed-out"
        result = AuditBoardTarget().publish(
            PublishContext(
                target_config={},
                model_path=self._model_path("ab-mixed", model),
                output_dir=out,
            )
        )
        rows = list(
            csv.DictReader(
                io.StringIO((out / "controls.csv").read_text(encoding="utf-8"))
            )
        )
        self.assertEqual([row["control_id"] for row in rows], ["APP-01"])
        self.assertEqual(result["summary"]["excluded_not_adopted"], 1)
        self.assertEqual({row["status"] for row in rows}, {STATUS_ADOPTED})

    def test_auditboard_requirements_and_crosswalk_follow_the_control_filter(self):
        """A row must not survive in a child file after its control is dropped."""
        out = self.root / "ab-inherited-out"
        AuditBoardTarget().publish(
            PublishContext(
                target_config={},
                model_path=self._model_path("ab-inherited", sample_model()),
                output_dir=out,
            )
        )
        for name in ("control_requirements.csv", "framework_crosswalk.csv"):
            with self.subTest(name=name):
                rows = list(
                    csv.DictReader(
                        io.StringIO((out / name).read_text(encoding="utf-8"))
                    )
                )
                self.assertEqual(rows, [])


if __name__ == "__main__":
    unittest.main()
