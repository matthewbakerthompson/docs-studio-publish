import copy
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

from docs_studio_publish.errors import ModelQualityError, ModelValidationError
from docs_studio_publish.model import (
    MODEL_SCHEMA_VERSION,
    load_model,
    model_counts,
    validate_model_schema,
)
from docs_studio_publish.quality import (
    SEVERITY_ERROR,
    SEVERITY_WARNING,
    evaluate_model_quality,
)

REPO_ROOT = Path(__file__).resolve().parents[3]


def build_module():
    """Import the build script, which lives outside the installed package."""
    scripts_dir = REPO_ROOT / "scripts"
    for extra in (str(scripts_dir), str(REPO_ROOT)):
        if extra not in sys.path:
            sys.path.insert(0, extra)
    module_name = "_build_single_source_doc_system_under_test"
    if module_name in sys.modules:
        return sys.modules[module_name]
    spec = importlib.util.spec_from_file_location(
        module_name, scripts_dir / "build_single_source_doc_system.py"
    )
    module = importlib.util.module_from_spec(spec)
    # Registered before execution because @dataclass resolves annotations via
    # sys.modules[cls.__module__].
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def sample_model():
    """The repository's real starting state: inherited, not adopted.

    The standard declares `Active` and the pattern declares `Approved`, which is
    what the copied source method left on every entity, and the principle
    declares nothing at all. All three resolve to a non-adopted status, so this
    fixture is also the guard that inherited content cannot reach a control
    catalog. Use `adopted_model` when a test needs something actually adopted.
    """
    return {
        "version": "v1",
        "schema_version": MODEL_SCHEMA_VERSION,
        "generated_at": "2026-01-01T00:00:00Z",
        "counts": {"principles": 1, "standards": 1, "patterns": 1},
        "principles": [
            {
                "id": "BSA-01",
                "title": "Align to business outcomes",
                "domain": "Business & Strategy Alignment",
                "statement": "Decisions must trace to a clear business purpose.",
                "source_path": "DocsStudio/principles/BSA-01.md",
                "supports_standard_ids": ["APP-01"],
                "supports_pattern_ids": ["PAT-001"],
            }
        ],
        "standards": [
            {
                "id": "APP-01",
                "title": "Application ownership must be defined",
                "domain": "Application Architecture",
                "togaf_domain": "Application Architecture",
                "phase": "Phase 1",
                "is_key_control": True,
                "severity": "HIGH",
                "status": "Active",
                "version": "v1.0",
                "owner_group": "EA",
                "statement": "Owner must be populated. Ownership must stay current.",
                "statement_short": "Owner must be populated.",
                "statement_items": [
                    "Owner must be populated.",
                    "Ownership must stay current.",
                ],
                "derived_principle_ids": ["BSA-01"],
                "supported_by_pattern_ids": ["PAT-001"],
                "reference_ids": ["TOGAF10-EA-GOV", "NISTCSF2-ID.AM"],
                "required_fields": ["systems.owner_org_id"],
                "evidence_types": ["Attestation"],
                "verification_summary": "Presence check on systems.owner_org_id",
                "source_path": "DocsStudio/standards/APP-01.md",
            }
        ],
        "patterns": [
            {
                "id": "PAT-001",
                "name": "Standard API integration",
                "primary_domain": "Integration & Interface",
                "status": "Approved",
                "version": "v1.0",
                "last_reviewed": "2025-12-01",
                "summary": "Use the approved API gateway for system integration.",
                "satisfies_standard_ids": ["APP-01"],
                "derived_principle_ids": ["BSA-01"],
                "source_path": "DocsStudio/patterns/PAT-001.md",
            }
        ],
        "traceability": {
            "principle_to_standards": {"BSA-01": ["APP-01"]},
            "principle_to_patterns": {"BSA-01": ["PAT-001"]},
            "standard_to_patterns": {"APP-01": ["PAT-001"]},
        },
    }


ADOPTED_OWNER = "Card Platform Engineering"


def adopted_model():
    """`sample_model` with its standard adopted and fit to be.

    The owner has to change with the status: `EA` is on the default placeholder
    list, so an adopted standard owned by it is a quality-gate error. That
    coupling is deliberate and this fixture is where it shows.
    """
    model = copy.deepcopy(sample_model())
    standard = model["standards"][0]
    standard["status"] = "Adopted"
    standard["owner_group"] = ADOPTED_OWNER
    return model


class StatementExtractionRegressionTest(unittest.TestCase):
    """Guards the bug that silently blanked the statement of every standard.

    Standards are authored as `## 1. Standard Statements` (plural) while the
    extractor asked for the singular form, so every statement resolved to "".
    """

    @classmethod
    def setUpClass(cls):
        cls.build = build_module()

    def test_extracts_plural_numbered_heading(self):
        body = (
            "## 1. Standard Statements\n"
            "- Owner must be populated.\n"
            "- Ownership must stay current.\n"
            "\n"
            "## 2. Purpose\n"
            "Not part of the statement.\n"
        )
        statement = self.build._extract_section(body, "Standard Statement")
        self.assertEqual(
            statement, "Owner must be populated. Ownership must stay current."
        )
        self.assertNotIn("Not part of the statement", statement)

    def test_extracts_singular_numbered_heading(self):
        body = "## 1. Principle Statement\nDecisions must trace to purpose.\n\n## 2. Rationale\nx\n"
        self.assertEqual(
            self.build._extract_section(body, "Principle Statement"),
            "Decisions must trace to purpose.",
        )

    def test_extracts_unnumbered_heading(self):
        body = "## Standard Statements\n- Alpha must hold.\n\n## Purpose\ny\n"
        self.assertEqual(
            self.build._extract_section(body, "Standard Statement"), "Alpha must hold."
        )

    def test_returns_empty_for_absent_heading(self):
        self.assertEqual(
            self.build._extract_section("## 1. Purpose\nnothing here\n", "Standard Statement"),
            "",
        )

    def test_section_items_preserve_individual_requirements(self):
        body = (
            "## 1. Standard Statements\n"
            "- First requirement.\n"
            "- Second requirement.\n"
            "\n"
            "## 2. Purpose\n"
        )
        self.assertEqual(
            self.build._extract_section_items(body, "Standard Statement"),
            ["First requirement.", "Second requirement."],
        )

    def test_section_items_handles_numbered_lists(self):
        body = "## 1. Standard Statements\n1. Alpha.\n2. Beta.\n\n## 2. Purpose\n"
        self.assertEqual(
            self.build._extract_section_items(body, "Standard Statement"),
            ["Alpha.", "Beta."],
        )

    def test_section_items_empty_when_prose_only(self):
        body = "## 1. Standard Statements\nProse without bullets.\n\n## 2. Purpose\n"
        self.assertEqual(self.build._extract_section_items(body, "Standard Statement"), [])
        self.assertEqual(
            self.build._extract_section(body, "Standard Statement"),
            "Prose without bullets.",
        )


class ModelSchemaTest(unittest.TestCase):
    def test_valid_model_passes(self):
        validate_model_schema(sample_model())

    def test_counts_helper(self):
        self.assertEqual(
            model_counts(sample_model()),
            {"principles": 1, "standards": 1, "patterns": 1},
        )

    def test_rejects_non_object_root(self):
        with self.assertRaises(ModelValidationError):
            validate_model_schema([])

    def test_rejects_missing_collection(self):
        model = sample_model()
        del model["patterns"]
        with self.assertRaises(ModelValidationError) as raised:
            validate_model_schema(model)
        self.assertEqual(raised.exception.details["missing_sections"], ["patterns"])

    def test_rejects_non_array_collection(self):
        model = sample_model()
        model["standards"] = {}
        with self.assertRaises(ModelValidationError) as raised:
            validate_model_schema(model)
        self.assertIn("standards", raised.exception.details["invalid_sections"])

    def test_rejects_entity_missing_required_field(self):
        model = sample_model()
        del model["standards"][0]["verification_summary"]
        with self.assertRaises(ModelValidationError) as raised:
            validate_model_schema(model)
        self.assertIn(
            "standards[0].verification_summary",
            raised.exception.details["missing_fields"],
        )

    def test_load_model_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "model.v1.json"
            path.write_text(json.dumps(sample_model()), encoding="utf-8")
            loaded = load_model(path)
        self.assertEqual(loaded["schema_version"], MODEL_SCHEMA_VERSION)

    def test_load_model_reports_missing_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ModelValidationError):
                load_model(Path(tmp) / "absent.json")

    def test_load_model_reports_invalid_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "model.v1.json"
            path.write_text("{not json", encoding="utf-8")
            with self.assertRaises(ModelValidationError) as raised:
                load_model(path)
        self.assertEqual(raised.exception.details["reason"], "invalid_json")

    def test_published_schema_file_matches_model(self):
        schema_path = (
            REPO_ROOT / "docs" / "single_source" / "schemas" / "model.v1.schema.json"
        )
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        required_standard = set(schema["$defs"]["standard"]["required"])
        self.assertTrue(
            required_standard.issubset(set(sample_model()["standards"][0])),
            "sample model must satisfy the published schema contract",
        )


class QualityGateTest(unittest.TestCase):
    def test_clean_model_has_no_errors(self):
        report = evaluate_model_quality(sample_model())
        self.assertTrue(report.ok)
        self.assertEqual(report.errors, [])

    def test_blank_standard_statement_is_an_error(self):
        model = sample_model()
        model["standards"][0]["statement"] = ""
        report = evaluate_model_quality(model)
        self.assertFalse(report.ok)
        codes = [f.code for f in report.errors]
        self.assertIn("missing_statement", codes)

    def test_blank_principle_statement_is_an_error(self):
        model = sample_model()
        model["principles"][0]["statement"] = "   "
        report = evaluate_model_quality(model)
        self.assertIn("missing_statement", [f.code for f in report.errors])

    def test_blank_pattern_summary_is_an_error(self):
        model = sample_model()
        model["patterns"][0]["summary"] = ""
        report = evaluate_model_quality(model)
        self.assertIn("missing_statement", [f.code for f in report.errors])

    def test_duplicate_id_is_an_error(self):
        model = sample_model()
        model["standards"].append(copy.deepcopy(model["standards"][0]))
        model["counts"]["standards"] = 2
        report = evaluate_model_quality(model)
        self.assertIn("duplicate_id", [f.code for f in report.errors])

    def test_missing_id_is_an_error(self):
        model = sample_model()
        model["standards"][0]["id"] = ""
        report = evaluate_model_quality(model)
        self.assertIn("missing_id", [f.code for f in report.errors])

    def test_dangling_principle_reference_is_an_error(self):
        model = sample_model()
        model["standards"][0]["derived_principle_ids"] = ["NOPE-99"]
        report = evaluate_model_quality(model)
        dangling = [f for f in report.errors if f.code == "dangling_reference"]
        self.assertTrue(dangling)
        self.assertIn("NOPE-99", dangling[0].message)

    def test_dangling_standard_reference_from_pattern_is_an_error(self):
        model = sample_model()
        model["patterns"][0]["satisfies_standard_ids"] = ["GONE-01"]
        report = evaluate_model_quality(model)
        self.assertIn("dangling_reference", [f.code for f in report.errors])

    def test_count_mismatch_is_an_error(self):
        model = sample_model()
        model["counts"]["standards"] = 7
        report = evaluate_model_quality(model)
        self.assertIn("count_mismatch", [f.code for f in report.errors])

    def test_unresolved_template_marker_is_an_error(self):
        model = sample_model()
        model["standards"][0]["title"] = "{{chunk:ea.title.standard.app-01.v1}}"
        report = evaluate_model_quality(model)
        self.assertIn("unresolved_template_marker", [f.code for f in report.errors])

    def test_evidence_type_none_is_only_a_warning(self):
        model = sample_model()
        model["standards"][0]["evidence_types"] = ["None"]
        report = evaluate_model_quality(model)
        self.assertTrue(report.ok)
        self.assertIn("no_evidence_type", [f.code for f in report.warnings])

    def test_missing_supporting_pattern_is_only_a_warning(self):
        model = sample_model()
        model["standards"][0]["supported_by_pattern_ids"] = []
        report = evaluate_model_quality(model)
        self.assertTrue(report.ok)
        self.assertIn("no_supporting_pattern", [f.code for f in report.warnings])

    def test_unknown_status_is_a_warning(self):
        model = sample_model()
        model["standards"][0]["status"] = "Perhaps"
        report = evaluate_model_quality(model)
        self.assertTrue(report.ok)
        self.assertIn("unknown_status", [f.code for f in report.warnings])

    def test_report_dict_shape(self):
        model = sample_model()
        model["standards"][0]["statement"] = ""
        payload = evaluate_model_quality(model).to_dict()
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["error_count"], 1)
        self.assertIn("codes", payload)
        finding = payload["findings"][0]
        self.assertEqual(
            set(finding), {"severity", "code", "collection", "entity_id", "message"}
        )
        self.assertIn(finding["severity"], {SEVERITY_ERROR, SEVERITY_WARNING})

    def test_raise_for_errors_raises_with_details(self):
        model = sample_model()
        model["standards"][0]["statement"] = ""
        report = evaluate_model_quality(model)
        with self.assertRaises(ModelQualityError) as raised:
            report.raise_for_errors()
        self.assertEqual(raised.exception.details["error_count"], 1)

    def test_raise_for_errors_is_silent_when_clean(self):
        evaluate_model_quality(sample_model()).raise_for_errors()


if __name__ == "__main__":
    unittest.main()
