"""The tool-neutral control catalog: OSCAL, keyed by authored requirement ids.

What is guarded is what a GRC tool relies on when it imports the catalog: only
adopted standards are controls, a retired one is withdrawn rather than missing,
requirement ids are the authored ones, ids and uuids have OSCAL's shape, links
resolve to the back matter, and building twice gives the same catalog.
"""

import copy
import json
import re
import tempfile
import unittest
from pathlib import Path

from docs_studio_publish.targets import PublishContext, available_target_names
from docs_studio_publish.targets.auditboard import AuditBoardTarget
from docs_studio_publish.targets.oscal import DEFAULT_NAMESPACE, OSCAL_VERSION, OscalCatalogTarget

from .test_model_and_quality import ADOPTED_OWNER, adopted_model, sample_model

#: OSCAL's token and uuid (v4 or v5) shapes.
TOKEN = re.compile(r"^[_A-Za-z][-A-Za-z0-9_.]*$")
UUID = re.compile(r"^[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[45][0-9A-Fa-f]{3}-[89ABab][0-9A-Fa-f]{3}-[0-9A-Fa-f]{12}$")

CONFIG = {"control_id_prefix": "EA-", "owner_map": {ADOPTED_OWNER: "Card Services"}}


def model_with_requirements():
    model = adopted_model()
    model["standards"][0]["requirements"] = [
        {"id": "APP-01-R01", "key": "R01", "obligation": "must", "text": "Owner must be populated."},
        {"id": "APP-01-R03", "key": "R03", "obligation": "should", "text": "Ownership should stay current."},
    ]
    model["references"] = [
        {"reference_id": "TOGAF10-EA-GOV", "framework": "TOGAF", "document_title": "TOGAF Standard",
         "version": "10", "section_or_control": "Architecture Compliance",
         "summary": "Describes compliance reviews.", "canonical_url": "https://example.org/togaf"},
    ]
    return model


class OscalCatalogTest(unittest.TestCase):
    def publish(self, model, config=None):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "model.json"
            source.write_text(json.dumps(model), encoding="utf-8")
            result = OscalCatalogTarget().publish(PublishContext(
                target_config=config if config is not None else CONFIG,
                model_path=source, output_dir=root / "out"))
            catalog = json.loads((root / "out/catalog.oscal.json").read_text(encoding="utf-8"))["catalog"]
            readme = (root / "out/README.md").read_text(encoding="utf-8")
        return result, catalog, readme

    @staticmethod
    def controls(catalog):
        return [c for g in catalog.get("groups", []) for c in g["controls"]]

    def test_the_target_is_registered(self):
        self.assertIn("oscal", available_target_names())

    def test_metadata_is_oscal(self):
        _, catalog, _ = self.publish(model_with_requirements())
        self.assertRegex(catalog["uuid"], UUID)
        for key in ("title", "last-modified", "version", "oscal-version"):
            self.assertTrue(catalog["metadata"][key], key)
        self.assertEqual(catalog["metadata"]["oscal-version"], OSCAL_VERSION)

    def test_a_standard_not_adopted_is_not_a_control(self):
        result, catalog, _ = self.publish(sample_model())
        self.assertEqual(self.controls(catalog), [])
        self.assertEqual(result["summary"]["excluded_not_adopted"], 1)

    def test_authored_requirement_ids_and_obligations_are_the_items(self):
        _, catalog, _ = self.publish(model_with_requirements())
        control = self.controls(catalog)[0]
        self.assertEqual(control["id"], "app-01")
        self.assertIn({"name": "label", "value": "EA-APP-01"}, control["props"])
        items = control["parts"][0]["parts"]
        labels = [next(p["value"] for p in i["props"] if p["name"] == "label") for i in items]
        self.assertEqual(labels, ["EA-APP-01-R01", "EA-APP-01-R03"])
        obligations = [next(p["value"] for p in i["props"] if p["name"] == "obligation") for i in items]
        self.assertEqual(obligations, ["must", "should"])

    def test_the_two_exports_name_controls_and_requirements_alike(self):
        model = model_with_requirements()
        _, catalog, _ = self.publish(model)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "model.json").write_text(json.dumps(model), encoding="utf-8")
            AuditBoardTarget().publish(PublishContext(target_config=CONFIG, model_path=root / "model.json",
                                                      output_dir=root / "ab"))
            ab = json.loads((root / "ab/controls.json").read_text(encoding="utf-8"))
            ab_requirements = (root / "ab/control_requirements.csv").read_text(encoding="utf-8")
        control = self.controls(catalog)[0]
        label = next(p["value"] for p in control["props"] if p["name"] == "label")
        self.assertEqual(label, ab["controls"][0]["control_id"])
        for item in control["parts"][0]["parts"]:
            self.assertIn(next(p["value"] for p in item["props"] if p["name"] == "label"), ab_requirements)

    def test_a_retired_standard_is_withdrawn_not_missing(self):
        model = model_with_requirements()
        model["standards"][0]["status"] = "Retired"
        _, catalog, _ = self.publish(model)
        control = self.controls(catalog)[0]
        self.assertIn({"name": "status", "value": "withdrawn"}, control["props"])
        self.assertNotIn("parts", control)

    def test_references_link_to_described_back_matter(self):
        model = model_with_requirements()
        _, catalog, _ = self.publish(model)
        resources = {r["uuid"]: r for r in catalog["back-matter"]["resources"]}
        links = self.controls(catalog)[0]["links"]
        self.assertEqual(len(links), 2)
        for link in links:
            self.assertTrue(link["href"].startswith("#"))
            self.assertIn(link["href"][1:], resources)
        described = next(r for r in resources.values() if r["title"].startswith("TOGAF"))
        self.assertEqual(described["description"], "Describes compliance reviews.")
        self.assertEqual(described["rlinks"], [{"href": "https://example.org/togaf"}])
        unresolved = next(r for r in resources.values() if r["title"] == "NISTCSF2-ID.AM")
        self.assertIn({"name": "resolved", "value": "false", "ns": DEFAULT_NAMESPACE}, unresolved["props"])

    def test_ids_and_uuids_have_oscal_shapes(self):
        _, catalog, _ = self.publish(model_with_requirements())

        def walk(node):
            if isinstance(node, dict):
                if "id" in node:
                    self.assertRegex(node["id"], TOKEN)
                if "uuid" in node:
                    self.assertRegex(node["uuid"], UUID)
                for prop in node.get("props", []):
                    self.assertRegex(prop["name"], TOKEN)
                    self.assertTrue(prop["value"] and prop["value"] == prop["value"].strip())
                for value in node.values():
                    walk(value)
            elif isinstance(node, list):
                for value in node:
                    walk(value)

        walk(catalog)

    def test_the_same_model_gives_the_same_catalog(self):
        model = model_with_requirements()
        _, first, _ = self.publish(copy.deepcopy(model))
        _, second, _ = self.publish(copy.deepcopy(model))
        self.assertEqual(first, second)

    def test_properties_carry_the_configured_namespace(self):
        _, catalog, _ = self.publish(model_with_requirements(),
                                     dict(CONFIG, prop_namespace="https://governance.example.org/ns"))
        namespaced = [p for p in self.controls(catalog)[0]["props"] if p["name"] == "severity"]
        self.assertEqual(namespaced[0]["ns"], "https://governance.example.org/ns")

    def test_the_readme_says_what_is_not_in_the_catalog(self):
        _, _, readme = self.publish(sample_model())
        self.assertIn("1 standard(s) are not controls", readme)


if __name__ == "__main__":
    unittest.main()
