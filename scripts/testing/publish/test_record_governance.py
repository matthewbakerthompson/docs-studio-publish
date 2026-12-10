"""An in-force record needs a named organization, its governance blocks and a
board sign-off: the same bar terrane-governance holds it to."""

import dataclasses
import json
import tempfile
import unittest
from pathlib import Path

from docs_studio_publish.governance_repo import apply_manifest, load_manifest
from docs_studio_publish.lifecycle import GovernancePolicy
from docs_studio_publish.quality import evaluate_model_quality
from docs_studio_publish.record_governance import RecordGovernance

from .test_model_and_quality import adopted_model

MANIFEST = """\
name: Test
organization: "<YOUR_ORG>"
paths:
  standards: standards
  fragments: fragments
  doctype_registry: schemas/doctypes.json
  signoffs: register/signoffs
approval:
  require: [Adopted, Deprecated]
"""


class RecordGovernanceTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = self.root = Path(self.tmp.name)
        (root / "governance.yaml").write_text(MANIFEST, encoding="utf-8")
        (root / "schemas").mkdir()
        (root / "schemas/doctypes.json").write_text(json.dumps({"doctypes": [
            {"id": "ea_standard", "required_chunk_ids": ["cross.a.v1", "cross.b.v1"]}]}), encoding="utf-8")
        (root / "fragments").mkdir()
        (root / "fragments/footer.md").write_text("{{chunk:cross.b.v1}}\n", encoding="utf-8")
        (root / "standards").mkdir()
        self.doc = root / "standards/APP-01_x.v1.md"
        self.doc.write_text("---\nstandard_id: APP-01\n---\n{{chunk:cross.a.v1}}\n", encoding="utf-8")
        (root / "register/signoffs").mkdir(parents=True)
        self.manifest = load_manifest(root)

    def signoff(self, **fields):
        data = {"id": "APP-01-2026-12-01-aaaaaa", "record": "APP-01", "decision": "approved",
                "chair_approved": True, "decided": "2026-12-01", "board": "ARB"}
        data.update(fields)
        (self.root / f"register/signoffs/{data['id']}.json").write_text(json.dumps(data), encoding="utf-8")

    def attached(self):
        entity = {"id": "APP-01", "source_path": "standards/APP-01_x.v1.md"}
        RecordGovernance(self.manifest).attach(entity, "standards")
        return entity

    def test_blocks_placed_directly_or_through_a_fragment_count(self):
        self.assertEqual(self.attached()["missing_required_chunks"], ["cross.b.v1"])
        self.doc.write_text(self.doc.read_text(encoding="utf-8") + "{{include:footer.md}}\n", encoding="utf-8")
        self.assertEqual(self.attached()["missing_required_chunks"], [])

    def test_a_hand_written_signoff_with_no_digest_does_not_approve(self):
        """A file in the register is not a decision unless it binds to the
        record's text; one written by hand without the digest approves nothing."""
        self.signoff()
        self.assertNotEqual(self.attached()["signoff"].get("state"), "approved")

    def register_errors(self):
        model = {"standards": [{"id": "APP-01", "source_path": "standards/APP-01_x.v1.md", "status": "Draft"}]}
        RecordGovernance(self.manifest).attach_all(model)
        return [f for f in evaluate_model_quality(model, GovernancePolicy()).errors
                if f.code == "signoff_register_invalid"]

    def test_a_malformed_baseline_is_a_gate_error_naming_the_file(self):   # Ruling R10
        self.assertEqual(self.register_errors(), [])
        (self.root / "register/baseline.v1.json").write_text("{not json", encoding="utf-8")
        errors = self.register_errors()
        self.assertEqual(len(errors), 1)
        self.assertIn("register/baseline.v1.json", errors[0].message)

    def test_a_signoff_file_that_does_not_read_is_a_gate_error_naming_the_file(self):   # Ruling R10
        (self.root / "register/signoffs/APP-01-2026-12-01-bbbbbb.json").write_text("{not json", encoding="utf-8")
        errors = self.register_errors()
        self.assertEqual(len(errors), 1)
        self.assertIn("register/signoffs/APP-01-2026-12-01-bbbbbb.json", errors[0].message)

    def test_the_manifest_rule_and_organization_reach_the_policy(self):
        policy = GovernancePolicy.from_mapping(apply_manifest({}, self.manifest)["governance"])
        self.assertTrue(policy.organization_unnamed)
        self.assertTrue(policy.requires_signoff("Adopted"))
        self.assertTrue(policy.requires_signoff("Deprecated"))
        self.assertFalse(policy.requires_signoff("Proposed"))

    def test_the_mapping_form_reaches_the_policy_and_the_config(self):
        from docs_studio_publish.governance.config import load_config
        (self.root / "governance.yaml").write_text(MANIFEST.replace(
            "  require: [Adopted, Deprecated]\n",
            "  require:\n    Proposed: [editorial, adoption_review]\n"
            "    Adopted: [editorial, adoption_review, board]\n"), encoding="utf-8")
        manifest = load_manifest(self.root)
        policy = GovernancePolicy.from_mapping(apply_manifest({}, manifest)["governance"])
        self.assertEqual(policy.required_kinds("Proposed"), ("editorial", "adoption_review"))
        self.assertTrue(policy.requires_signoff("Proposed"))
        self.assertEqual(load_config(self.root).approval.kinds_for("Adopted")[-1], "board")


class AdoptionBarTest(unittest.TestCase):
    POLICY = GovernancePolicy(signoff_required=("Adopted", "Deprecated"), organization="Example Organization")

    @staticmethod
    def codes(model, policy):
        return {f.code for f in evaluate_model_quality(model, policy).errors}

    def test_an_adopted_standard_with_everything_passes(self):
        model = adopted_model()
        model["standards"][0].update(signoff={"state": "approved"}, missing_required_chunks=[])
        self.assertFalse({"adopted_signoff_missing", "adopted_missing_required_chunks",
                          "adopted_organization_unnamed"} & self.codes(model, self.POLICY))

    def test_each_missing_piece_is_its_own_error(self):
        model = adopted_model()
        model["standards"][0].update(signoff={}, missing_required_chunks=["cross.a.v1"])
        unnamed = dataclasses.replace(self.POLICY, organization="<YOUR_ORG>")
        self.assertTrue({"adopted_signoff_missing", "adopted_missing_required_chunks",
                         "adopted_organization_unnamed"} <= self.codes(model, unnamed))

    KINDED = GovernancePolicy(signoff_kinds={"Proposed": ("editorial", "adoption_review"),
                                             "Adopted": ("editorial", "adoption_review", "board")},
                              organization="Example Organization")

    def test_a_proposed_record_needs_its_kinds(self):
        model = adopted_model()
        model["standards"][0].update(status="Proposed", signoff={"state": "approved", "kinds": ["editorial"]})
        self.assertIn("signoff_missing", self.codes(model, self.KINDED))

    def test_a_proposed_record_with_its_kinds_passes(self):
        model = adopted_model()
        model["standards"][0].update(status="Proposed",
                                     signoff={"state": "approved", "kinds": ["editorial", "adoption_review"]})
        flagged = {f.entity_id for f in evaluate_model_quality(model, self.KINDED).errors
                   if f.code == "signoff_missing"}
        self.assertNotIn(model["standards"][0]["id"], flagged)  # the sample's other records carry none

    def test_an_adopted_record_names_the_kinds_it_lacks(self):
        model = adopted_model()
        model["standards"][0].update(signoff={"state": "approved", "kinds": ["board"]}, missing_required_chunks=[])
        errors = [f for f in evaluate_model_quality(model, self.KINDED).errors if f.code == "adopted_signoff_missing"]
        self.assertTrue(errors and "editorial" in errors[0].message and "adoption_review" in errors[0].message)
        self.assertIn("governance.yaml approval.require", errors[0].message)

    def adoption_message(self, signoff, policy):
        model = adopted_model()
        model["standards"][0].update(signoff=signoff, missing_required_chunks=[])
        return next(f.message for f in evaluate_model_quality(model, policy).errors
                    if f.code == "adopted_signoff_missing")

    def test_the_reason_names_the_kinds_covered_and_missing(self):   # Ruling R11, B1
        message = self.adoption_message({"state": "approved", "kinds": ["board"]}, self.KINDED)
        self.assertIn("covered: board", message)
        self.assertIn("missing: editorial, adoption_review", message)
        self.assertNotIn("no board sign-off", message)
        baseline = self.adoption_message({"state": "baseline", "baseline": True, "kinds": ["editorial"]}, self.KINDED)
        self.assertIn("covered: editorial", baseline)
        self.assertIn("missing: adoption_review, board", baseline)

    def test_a_declined_reason_names_the_kind_that_decided(self):   # Ruling R11, B1
        message = self.adoption_message({"state": "declined", "id": "S-1", "decision": "rejected", "kind": "editorial",
                                         "kinds": ["board"]}, self.KINDED)
        self.assertNotIn("the board's", message)
        self.assertIn("editorial", message)
        self.assertIn("rejected", message)
        self.assertIn("covered: board", message)

    def test_the_list_form_holds_a_deprecated_record_to_the_adopted_rule(self):
        model = adopted_model()
        model["standards"][0].update(status="Deprecated", signoff={}, missing_required_chunks=[])
        listed = GovernancePolicy(signoff_required=("Adopted",), organization="Example Organization")
        self.assertIn("adopted_signoff_missing", self.codes(model, listed))

    def test_every_kind_present_passes(self):
        model = adopted_model()
        model["standards"][0].update(signoff={"state": "approved", "kinds": ["adoption_review", "board", "editorial"]},
                                     missing_required_chunks=[])
        self.assertNotIn("adopted_signoff_missing", self.codes(model, self.KINDED))

    def test_a_baseline_record_is_covered_for_the_kinds_its_entry_carries(self):
        model = adopted_model()
        model["standards"][0].update(signoff={"baseline": True, "kinds": ["adoption_review", "board", "editorial"]},
                                     missing_required_chunks=[])
        self.assertNotIn("adopted_signoff_missing", self.codes(model, self.KINDED))

    def test_a_baseline_flag_alone_covers_no_kind(self):
        model = adopted_model()
        model["standards"][0].update(signoff={"baseline": True, "kinds": []}, missing_required_chunks=[])
        self.assertIn("adopted_signoff_missing", self.codes(model, self.KINDED))

    def test_without_a_signoff_rule_none_is_needed(self):
        model = adopted_model()
        model["standards"][0].update(signoff={}, missing_required_chunks=[])
        relaxed = dataclasses.replace(self.POLICY, signoff_required=())
        self.assertNotIn("adopted_signoff_missing", self.codes(model, relaxed))


class PolicyAnchorTest(unittest.TestCase):
    """A standard names the policy it implements, and the exports carry it."""

    def test_an_unknown_policy_is_an_error(self):
        model = adopted_model()
        model["policy_register"] = [{"policy_id": "POL-ARCH-GOV"}]
        model["standards"][0]["policy_ids"] = ["POL-NOPE"]
        self.assertIn("unknown_policy", {f.code for f in evaluate_model_quality(model).errors})
        model["standards"][0]["policy_ids"] = ["POL-ARCH-GOV"]
        self.assertNotIn("unknown_policy", {f.code for f in evaluate_model_quality(model).errors})

    def test_both_exports_name_the_policy(self):
        import csv
        import io

        from docs_studio_publish.targets import PublishContext
        from docs_studio_publish.targets.auditboard import AuditBoardTarget
        from docs_studio_publish.targets.oscal import OscalCatalogTarget

        model = adopted_model()
        model["standards"][0]["policy_ids"] = ["POL-ARCH-GOV"]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "model.json").write_text(json.dumps(model), encoding="utf-8")
            for target, out in ((AuditBoardTarget(), "ab"), (OscalCatalogTarget(), "oscal")):
                target.publish(PublishContext(target_config={}, model_path=root / "model.json", output_dir=root / out))
            row = next(csv.DictReader(io.StringIO((root / "ab/controls.csv").read_text(encoding="utf-8"))))
            catalog = json.loads((root / "oscal/catalog.oscal.json").read_text(encoding="utf-8"))["catalog"]
        self.assertEqual(row["policies"], "POL-ARCH-GOV")
        props = catalog["groups"][0]["controls"][0]["props"]
        self.assertIn("POL-ARCH-GOV", [p["value"] for p in props if p["name"] == "policy"])


if __name__ == "__main__":
    unittest.main()
