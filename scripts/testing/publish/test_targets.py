import csv
import io
import json
import re
import tempfile
import unittest
from pathlib import Path

import yaml

from docs_studio_publish.config import (
    configured_target_names,
    load_target_config,
)
from docs_studio_publish.errors import PublishConfigError, PublishTargetError
from docs_studio_publish.targets import (
    DEFAULT_TARGET,
    MODE_DRY_RUN,
    MODE_PUBLISH,
    PublishContext,
    available_target_names,
    describe_targets,
    get_target,
)
from docs_studio_publish.targets.auditboard import AuditBoardTarget, _obligation
from docs_studio_publish.targets.backstage import BackstageTarget
from docs_studio_publish.targets.site import StaticSiteTarget

from .test_model_and_quality import ADOPTED_OWNER, adopted_model, sample_model

BACKSTAGE_NAME_RE = re.compile(r"^[a-zA-Z0-9]([a-zA-Z0-9._-]*[a-zA-Z0-9])?$")


def write_model(directory: Path, model=None) -> Path:
    path = directory / "model.v1.json"
    path.write_text(json.dumps(model or sample_model()), encoding="utf-8")
    return path


class RegistryTest(unittest.TestCase):
    def test_expected_targets_are_registered(self):
        self.assertEqual(
            available_target_names(),
            ["auditboard", "backstage", "oscal", "sharepoint", "sharepoint_site", "site"],
        )

    def test_default_target_is_sharepoint(self):
        self.assertEqual(DEFAULT_TARGET, "sharepoint")

    def test_unknown_target_raises_with_available_list(self):
        with self.assertRaises(PublishTargetError) as raised:
            get_target("collibra")
        self.assertEqual(raised.exception.details["target"], "collibra")
        self.assertIn("backstage", raised.exception.details["available_targets"])

    def test_describe_targets_reports_requirements(self):
        described = {entry["name"]: entry for entry in describe_targets()}
        self.assertTrue(described["sharepoint"]["requires_network"])
        self.assertTrue(described["sharepoint"]["requires_package"])
        self.assertFalse(described["backstage"]["requires_network"])
        self.assertTrue(described["backstage"]["requires_model"])
        self.assertTrue(described["auditboard"]["requires_output_dir"])

    def test_validate_rejects_missing_required_inputs(self):
        target = get_target("backstage")
        with self.assertRaises(ValueError):
            target.validate(PublishContext())


class TargetConfigTest(unittest.TestCase):
    def _config(self, payload):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "config.json"
        path.write_text(json.dumps(payload), encoding="utf-8")
        return path

    def test_loads_named_target_section(self):
        path = self._config(
            {"publishing": {"auditboard": {"control_id_prefix": "EA-"}}}
        )
        self.assertEqual(
            load_target_config(path, "auditboard"), {"control_id_prefix": "EA-"}
        )

    def test_missing_section_returns_empty_mapping(self):
        path = self._config({"publishing": {"sharepoint": {}}})
        self.assertEqual(load_target_config(path, "backstage"), {})

    def test_invalid_section_type_raises(self):
        path = self._config({"publishing": {"backstage": ["nope"]}})
        with self.assertRaises(PublishConfigError) as raised:
            load_target_config(path, "backstage")
        self.assertIn(
            "publishing.backstage", raised.exception.details["invalid_sections"]
        )

    def test_configured_target_names(self):
        path = self._config(
            {"publishing": {"sharepoint": {}, "site": {}, "auditboard": {}}}
        )
        self.assertEqual(
            configured_target_names(path), ["auditboard", "sharepoint", "site"]
        )

    def test_missing_config_file_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(PublishConfigError):
                load_target_config(Path(tmp) / "absent.json", "site")


class GeneratedTargetContractTest(unittest.TestCase):
    """Behaviour every generated (non-network) target must share."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.model_path = write_model(self.root)

    def _context(self, config=None):
        return PublishContext(
            target_config=config or {},
            model_path=self.model_path,
            output_dir=self.root / "out",
        )

    def test_plan_writes_nothing(self):
        for target in (StaticSiteTarget(), BackstageTarget(), AuditBoardTarget()):
            with self.subTest(target=target.name):
                result = target.plan(self._context())
                self.assertTrue(result["ok"])
                self.assertEqual(result["mode"], MODE_DRY_RUN)
                self.assertTrue(result["dry_run"])
                self.assertGreater(result["action_count"], 0)
                self.assertFalse((self.root / "out").exists())

    def test_publish_writes_planned_files(self):
        for target in (StaticSiteTarget(), BackstageTarget(), AuditBoardTarget()):
            with self.subTest(target=target.name):
                out = self.root / f"out-{target.name}"
                context = PublishContext(
                    target_config={}, model_path=self.model_path, output_dir=out
                )
                planned = {a["name"] for a in target.plan(context)["actions"]}
                result = target.publish(context)
                self.assertTrue(result["ok"])
                self.assertEqual(result["mode"], MODE_PUBLISH)
                self.assertEqual(result["target_name"], target.name)
                written = {
                    p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file()
                }
                self.assertEqual(planned, written)

    def test_output_is_byte_stable_across_runs(self):
        """Approvals bind to content hashes, so repeat renders must be identical."""
        for target in (StaticSiteTarget(), BackstageTarget(), AuditBoardTarget()):
            with self.subTest(target=target.name):
                first = self.root / f"a-{target.name}"
                second = self.root / f"b-{target.name}"
                for out in (first, second):
                    target.publish(
                        PublishContext(
                            target_config={},
                            model_path=self.model_path,
                            output_dir=out,
                        )
                    )
                for path in sorted(first.rglob("*")):
                    if path.is_file():
                        twin = second / path.relative_to(first)
                        self.assertEqual(
                            path.read_bytes(), twin.read_bytes(), f"{path.name} differs"
                        )

    def test_no_crlf_in_generated_text_except_csv(self):
        for target in (StaticSiteTarget(), BackstageTarget(), AuditBoardTarget()):
            with self.subTest(target=target.name):
                out = self.root / f"nl-{target.name}"
                target.publish(
                    PublishContext(
                        target_config={}, model_path=self.model_path, output_dir=out
                    )
                )
                for path in out.rglob("*"):
                    if not path.is_file() or path.suffix == ".csv":
                        continue
                    self.assertNotIn(
                        b"\r\n", path.read_bytes(), f"{path.name} has CRLF"
                    )


class StaticSiteTargetTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.out = self.root / "site"
        StaticSiteTarget().publish(
            PublishContext(
                target_config={"site_title": "Test Governance"},
                model_path=write_model(self.root),
                output_dir=self.out,
            )
        )

    def read(self, name):
        return (self.out / name).read_text(encoding="utf-8")

    def test_emits_page_per_entity_plus_indexes(self):
        for name in (
            "index.html",
            "principles.html",
            "standards.html",
            "patterns.html",
            "standard-app-01.html",
            "principle-bsa-01.html",
            "pattern-pat-001.html",
            "domain-application-architecture.html",
            "assets/site.css",
            "assets/search.js",
            "assets/search-index.json",
        ):
            with self.subTest(page=name):
                self.assertTrue((self.out / name).exists(), name)

    def test_all_internal_links_resolve(self):
        broken = []
        for page in self.out.glob("*.html"):
            text = page.read_text(encoding="utf-8")
            for href in re.findall(r'(?:href|src)="([^"#?]+)"', text):
                if href.startswith(("http://", "https://", "mailto:")):
                    continue
                if not (self.out / href).exists():
                    broken.append(f"{page.name} -> {href}")
        self.assertEqual(broken, [])

    def test_standard_page_renders_requirements_and_traceability(self):
        page = self.read("standard-app-01.html")
        self.assertIn("Owner must be populated.", page)
        self.assertIn("Ownership must stay current.", page)
        self.assertIn('href="principle-bsa-01.html"', page)
        self.assertIn('href="pattern-pat-001.html"', page)
        self.assertIn("TOGAF10-EA-GOV", page)
        self.assertIn("Presence check on systems.owner_org_id", page)
        self.assertIn("Key control", page)

    def test_navigation_present_on_every_page_without_scripting(self):
        for page in self.out.glob("*.html"):
            text = page.read_text(encoding="utf-8")
            with self.subTest(page=page.name):
                self.assertIn('href="standards.html"', text)
                self.assertIn('href="principles.html"', text)

    def test_search_widget_starts_hidden_so_blocked_script_leaves_no_dead_ui(self):
        self.assertIn('id="search" hidden', self.read("index.html"))

    def test_search_index_covers_every_entity(self):
        entries = json.loads(self.read("assets/search-index.json"))
        self.assertEqual(len(entries), 3)
        self.assertEqual(
            {e["kind"] for e in entries}, {"Principle", "Standard", "Pattern"}
        )
        for entry in entries:
            self.assertTrue((self.out / entry["href"]).exists())
            self.assertTrue(entry["text"])

    def test_configured_title_is_used(self):
        self.assertIn("Test Governance", self.read("index.html"))

    def test_content_is_html_escaped(self):
        model = sample_model()
        model["standards"][0]["title"] = 'Ampersand & <script>alert("x")</script>'
        source = self.root / "escaped-source"
        source.mkdir()
        out = self.root / "escaped"
        StaticSiteTarget().publish(
            PublishContext(
                target_config={},
                model_path=write_model(source, model),
                output_dir=out,
            )
        )
        page = (out / "standard-app-01.html").read_text(encoding="utf-8")
        self.assertNotIn("<script>alert", page)
        self.assertIn("&lt;script&gt;", page)
        self.assertIn("&amp;", page)


class BackstageTargetTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.out = self.root / "backstage"
        BackstageTarget().publish(
            PublishContext(
                target_config={"docs_base_url": "https://example.test/docs"},
                model_path=write_model(self.root),
                output_dir=self.out,
            )
        )
        self.entities = []
        for path in sorted(self.out.rglob("*.yaml")):
            with path.open(encoding="utf-8") as handle:
                for doc in yaml.safe_load_all(handle):
                    if isinstance(doc, dict) and "kind" in doc:
                        self.entities.append(doc)

    def by_kind(self, kind):
        return [e for e in self.entities if e["kind"] == kind]

    def by_name(self, name):
        for entity in self.entities:
            if entity.get("metadata", {}).get("name") == name:
                return entity
        raise AssertionError(f"entity {name} not emitted")

    def test_all_yaml_parses(self):
        self.assertTrue(self.entities)

    def test_governance_entities_are_resources_not_components(self):
        self.assertEqual(self.by_kind("Component"), [])
        types = {e["spec"]["type"] for e in self.by_kind("Resource")}
        self.assertIn("architecture-standard", types)
        self.assertIn("architecture-principle", types)
        self.assertIn("architecture-pattern", types)

    def test_entity_names_are_valid_backstage_names(self):
        for entity in self.entities:
            name = entity["metadata"]["name"]
            with self.subTest(name=name):
                self.assertTrue(BACKSTAGE_NAME_RE.match(name), name)
                self.assertLessEqual(len(name), 63)

    def test_annotation_values_are_strings(self):
        for entity in self.entities:
            for key, value in (entity["metadata"].get("annotations") or {}).items():
                with self.subTest(entity=entity["metadata"]["name"], key=key):
                    self.assertIsInstance(value, str)

    def test_standard_traces_to_principle_via_depends_on(self):
        standard = self.by_name("standard-app-01")
        self.assertIn("resource:default/principle-bsa-01", standard["spec"]["dependsOn"])

    def test_pattern_traces_to_standard_via_depends_on(self):
        pattern = self.by_name("pattern-pat-001")
        self.assertIn("resource:default/standard-app-01", pattern["spec"]["dependsOn"])

    def test_owner_group_entity_is_emitted_for_every_owner(self):
        groups = {e["metadata"]["name"] for e in self.by_kind("Group")}
        owners = {
            e["spec"]["owner"].split("/")[-1]
            for e in self.by_kind("Resource")
        }
        self.assertTrue(owners.issubset(groups), f"{owners} not in {groups}")

    def test_depends_on_refs_all_resolve(self):
        emitted = {
            f"resource:default/{e['metadata']['name']}" for e in self.by_kind("Resource")
        }
        for entity in self.entities:
            for ref in (entity.get("spec") or {}).get("dependsOn", []) or []:
                with self.subTest(ref=ref):
                    self.assertIn(ref, emitted)

    def test_location_targets_all_exist(self):
        location = self.by_kind("Location")[0]
        for target in location["spec"]["targets"]:
            with self.subTest(target=target):
                self.assertTrue((self.out / target).exists(), target)

    def test_techdocs_site_is_complete_per_pattern(self):
        self.assertTrue((self.out / "techdocs/pattern-pat-001/mkdocs.yml").exists())
        index = (self.out / "techdocs/pattern-pat-001/docs/index.md").read_text(
            encoding="utf-8"
        )
        self.assertIn("PAT-001", index)
        self.assertIn("APP-01", index)
        self.assertIn("Application ownership must be defined", index)

    def test_docs_base_url_replaces_placeholder_links(self):
        standard = self.by_name("standard-app-01")
        links = standard["metadata"]["links"]
        self.assertTrue(links[0]["url"].startswith("https://example.test/docs"))
        self.assertNotIn("localhost", json.dumps(self.entities))

    def test_severity_and_status_exposed_as_labels(self):
        labels = self.by_name("standard-app-01")["metadata"]["labels"]
        self.assertEqual(labels["severity"], "HIGH")
        self.assertEqual(labels["key-control"], "true")

    def test_status_is_normalized_and_adoption_is_a_separate_label(self):
        """`Active` must not reach the catalog, and `adopted` must be filterable."""
        labels = self.by_name("standard-app-01")["metadata"]["labels"]
        self.assertEqual(labels["status"], "Proposed")
        self.assertEqual(labels["adopted"], "false")

    def _publish_model(self, folder_name, model):
        source = self.root / f"{folder_name}-source"
        source.mkdir()
        out = self.root / folder_name
        BackstageTarget().publish(
            PublishContext(
                target_config={},
                model_path=write_model(source, model),
                output_dir=out,
            )
        )
        return out

    def _docs(self, out, relative_name):
        return [
            doc
            for doc in yaml.safe_load_all(
                (out / relative_name).read_text(encoding="utf-8")
            )
            if isinstance(doc, dict)
        ]

    def test_adopted_standard_is_labelled_adopted(self):
        out = self._publish_model("backstage-adopted", adopted_model())
        labels = self._docs(out, "entities/standards.yaml")[0]["metadata"]["labels"]
        self.assertEqual(labels["status"], "Adopted")
        self.assertEqual(labels["adopted"], "true")

    def test_retired_entities_are_not_catalogued(self):
        model = adopted_model()
        model["standards"][0]["status"] = "Retired"
        out = self._publish_model("backstage-retired", model)
        self.assertEqual(self._docs(out, "entities/standards.yaml"), [])
        readme = (out / "README.md").read_text(encoding="utf-8")
        self.assertIn("1 retired entity(ies) were not emitted", readme)

    def test_withholding_a_retired_entity_leaves_no_dangling_reference(self):
        """Dropping an entity must not leave another pointing at it."""
        model = adopted_model()
        model["standards"][0]["status"] = "Retired"
        out = self._publish_model("backstage-retired-refs", model)
        emitted = {
            f"resource:default/{doc['metadata']['name']}"
            for name in (
                "entities/principles.yaml",
                "entities/standards.yaml",
                "entities/patterns.yaml",
            )
            for doc in self._docs(out, name)
        }
        for name in ("entities/patterns.yaml", "entities/principles.yaml"):
            for doc in self._docs(out, name):
                for ref in (doc.get("spec") or {}).get("dependsOn", []) or []:
                    with self.subTest(entity=doc["metadata"]["name"], ref=ref):
                        self.assertIn(ref, emitted)


class AuditBoardTargetTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.out = self.root / "auditboard"
        self.result = AuditBoardTarget().publish(
            PublishContext(
                target_config={
                    "control_id_prefix": "EA-",
                    "owner_map": {ADOPTED_OWNER: "Card Services Technology"},
                },
                model_path=write_model(self.root, adopted_model()),
                output_dir=self.out,
            )
        )

    def rows(self, name):
        text = (self.out / name).read_text(encoding="utf-8")
        return list(csv.DictReader(io.StringIO(text)))

    def test_expected_artifacts_written(self):
        for name in (
            "controls.csv",
            "control_requirements.csv",
            "framework_crosswalk.csv",
            "withdrawn_controls.csv",
            "excluded_standards.csv",
            "controls.json",
            "README.md",
        ):
            with self.subTest(name=name):
                self.assertTrue((self.out / name).exists())

    def test_control_maps_governance_fields(self):
        control = self.rows("controls.csv")[0]
        self.assertEqual(control["control_id"], "EA-APP-01")
        self.assertEqual(control["control_title"], "Application ownership must be defined")
        self.assertIn("Owner must be populated", control["control_description"])
        self.assertEqual(control["control_owner"], "Card Services Technology")
        self.assertEqual(control["risk_rating"], "High")
        self.assertEqual(control["is_key_control"], "true")
        self.assertEqual(
            control["test_procedure"], "Presence check on systems.owner_org_id"
        )
        self.assertIn("TOGAF10-EA-GOV", control["framework_references"])
        self.assertEqual(control["requirement_count"], "2")

    def test_csv_has_no_blank_rows(self):
        for name in ("controls.csv", "control_requirements.csv", "framework_crosswalk.csv"):
            with self.subTest(name=name):
                text = (self.out / name).read_text(encoding="utf-8")
                lines = [line for line in text.split("\r\n") if line == ""]
                self.assertLessEqual(len(lines), 1, "only a single trailing newline")

    def test_each_authored_requirement_becomes_a_row(self):
        requirements = self.rows("control_requirements.csv")
        self.assertEqual(len(requirements), 2)
        self.assertEqual(requirements[0]["requirement_id"], "EA-APP-01-R01")
        self.assertEqual(requirements[1]["requirement_id"], "EA-APP-01-R02")
        self.assertEqual(requirements[0]["obligation"], "Mandatory")

    def test_crosswalk_row_per_framework_reference(self):
        crosswalk = self.rows("framework_crosswalk.csv")
        self.assertEqual(len(crosswalk), 2)
        self.assertEqual(
            {row["framework"] for row in crosswalk}, {"TOGAF", "NISTCSF"}
        )

    def test_json_payload_is_versioned(self):
        payload = json.loads((self.out / "controls.json").read_text(encoding="utf-8"))
        self.assertEqual(payload["control_count"], 1)
        self.assertEqual(payload["requirement_count"], 2)
        self.assertTrue(payload["model_schema_version"])

    def _publish(self, folder_name: str, model, config=None):
        source = self.root / f"{folder_name}-source"
        source.mkdir()
        out = self.root / folder_name
        result = AuditBoardTarget().publish(
            PublishContext(
                target_config=config or {},
                model_path=write_model(source, model),
                output_dir=out,
            )
        )
        return result, out

    def _rows_in(self, out: Path, name: str):
        return list(csv.DictReader(io.StringIO((out / name).read_text(encoding="utf-8"))))

    def test_inherited_active_status_is_not_a_control(self):
        """The exposure the whole change exists to close.

        `sample_model` carries the source method's `Active`, which used to be the
        exact value the export filtered *for*.
        """
        result, out = self._publish("inherited", sample_model())
        self.assertEqual(result["summary"]["controls"], 0)
        self.assertEqual(result["summary"]["excluded_not_adopted"], 1)
        self.assertEqual(self._rows_in(out, "controls.csv"), [])

    def test_draft_standards_are_excluded(self):
        model = sample_model()
        model["standards"][0]["status"] = "Draft"
        result, out = self._publish("draft", model)
        self.assertEqual(result["summary"]["controls"], 0)
        self.assertEqual(self._rows_in(out, "controls.csv"), [])

    def test_excluded_standards_are_named_with_a_reason(self):
        _, out = self._publish("excluded-listed", sample_model())
        rows = self._rows_in(out, "excluded_standards.csv")
        self.assertEqual([row["standard_id"] for row in rows], ["APP-01"])
        self.assertEqual(rows[0]["lifecycle_status"], "Proposed")
        self.assertEqual(rows[0]["status_declared"], "Active")
        self.assertIn("not Adopted", rows[0]["excluded_because"])

    def test_include_inactive_cannot_widen_the_control_table(self):
        """No configuration may add a row to `controls.csv`."""
        model = sample_model()
        model["standards"][0]["status"] = "Draft"
        result, out = self._publish(
            "include-inactive", model, config={"include_inactive": True}
        )
        self.assertEqual(result["summary"]["controls"], 0)
        self.assertEqual(self._rows_in(out, "controls.csv"), [])
        self.assertEqual(result["summary"]["ignored_config_keys"], ["include_inactive"])

    def test_retired_standards_are_withdrawn_not_silently_dropped(self):
        model = adopted_model()
        model["standards"][0]["status"] = "Retired"
        result, out = self._publish("retired", model)
        self.assertEqual(result["summary"]["controls"], 0)
        self.assertEqual(result["summary"]["withdrawn"], 1)
        rows = self._rows_in(out, "withdrawn_controls.csv")
        self.assertEqual(rows[0]["control_id"], "APP-01")
        self.assertEqual(rows[0]["action"], "deactivate")
        self.assertEqual(rows[0]["lifecycle_status"], "Retired")

    def test_non_retired_exclusions_produce_no_withdrawal(self):
        """A standard never adopted has no control record to close."""
        result, out = self._publish("no-withdrawal", sample_model())
        self.assertEqual(result["summary"]["withdrawn"], 0)
        self.assertEqual(self._rows_in(out, "withdrawn_controls.csv"), [])

    def test_readme_states_the_adopted_only_rule(self):
        readme = (self.out / "README.md").read_text(encoding="utf-8")
        self.assertIn("only standards in force", readme)
        self.assertIn("Adopted", readme)

    def test_adopted_status_is_configurable(self):
        """A tenant that keeps `Active` as its adopted word still gets controls."""
        result, out = self._publish(
            "custom-vocabulary",
            sample_model(),
            config={
                "governance": {
                    "lifecycle": {
                        "adopted_status": "Active",
                        "statuses": ["Active", "Draft", "Retired"],
                        "replace_status_aliases": True,
                    }
                }
            },
        )
        self.assertEqual(result["summary"]["controls"], 1)
        self.assertEqual(result["summary"]["adopted_status"], "Active")
        self.assertEqual(self._rows_in(out, "controls.csv")[0]["control_id"], "APP-01")

    def test_summary_counts_reported(self):
        summary = self.result["summary"]
        self.assertEqual(summary["controls"], 1)
        self.assertEqual(summary["requirements"], 2)
        self.assertEqual(summary["key_controls"], 1)
        self.assertEqual(summary["mandatory_requirements"], 2)
        self.assertEqual(summary["excluded_not_adopted"], 0)
        self.assertEqual(summary["adopted_status"], "Adopted")


class ObligationClassificationTest(unittest.TestCase):
    def test_modal_verbs_drive_obligation(self):
        cases = {
            "Owner must be populated.": "Mandatory",
            "Systems shall be inventoried.": "Mandatory",
            "Ownership is required for all apps.": "Mandatory",
            "Teams should document dependencies.": "Recommended",
            "This is recommended for new work.": "Recommended",
            "Teams may adopt the pattern.": "Optional",
            "Adoption is optional.": "Optional",
            "Ownership exists.": "Unclassified",
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(_obligation(text), expected)

    def test_mandatory_wins_over_recommended(self):
        self.assertEqual(
            _obligation("Owners must be defined and should be reviewed."), "Mandatory"
        )



class DeprecatedControlTest(unittest.TestCase):
    """A deprecated standard still binds, so it stays a control, labelled."""

    def test_a_deprecated_standard_is_exported_as_a_control(self):
        model = adopted_model()
        model["standards"][0]["status"] = "Deprecated"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            result = AuditBoardTarget().publish(PublishContext(
                target_config={"control_id_prefix": "EA-"},
                model_path=write_model(root, model), output_dir=root / "out"))
            controls = list(csv.DictReader(io.StringIO((root / "out/controls.csv").read_text(encoding="utf-8"))))
            withdrawn = (root / "out/withdrawn_controls.csv").read_text(encoding="utf-8")
        self.assertEqual(result["summary"]["controls"], 1)
        self.assertEqual(controls[0]["status"], "Deprecated")
        self.assertNotIn("EA-APP-01", withdrawn)


class AuditBoardAuthoredRequirementTest(unittest.TestCase):
    """The export carries the authored requirement key and obligation."""

    def test_authored_keys_and_obligations_are_exported(self):
        model = adopted_model()
        model["standards"][0]["requirements"] = [
            {"id": "APP-01-R01", "key": "R01", "obligation": "should", "text": "Owner should be populated."},
            # R02 was withdrawn; R03 keeps its key, not position two.
            {"id": "APP-01-R03", "key": "R03", "obligation": "must", "text": "Ownership must stay current."},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            AuditBoardTarget().publish(PublishContext(
                target_config={"control_id_prefix": "EA-", "owner_map": {ADOPTED_OWNER: "Card Services"}},
                model_path=write_model(root, model), output_dir=root / "out"))
            rows = list(csv.DictReader(io.StringIO(
                (root / "out/control_requirements.csv").read_text(encoding="utf-8"))))
        self.assertEqual([r["requirement_id"] for r in rows], ["EA-APP-01-R01", "EA-APP-01-R03"])
        self.assertEqual([r["obligation"] for r in rows], ["Recommended", "Mandatory"])


if __name__ == "__main__":
    unittest.main()


class BackstageContractTest(unittest.TestCase):
    """What a Backstage instance the organization runs needs from the catalog.

    One annotation prefix on a domain the organization controls, entities that
    point at the file they are authored in, owners that are the organization's
    own groups, links to pages that exist, and nothing the catalog itself owns.
    """

    CONFIG = {
        "annotation_prefix": "governance.example.com",
        "source_url_template": "https://git.example.com/governance/blob/main/{path}",
        "edit_url_template": "https://git.example.com/governance/edit/main/{path}",
        "docs_url_template": "https://example.sharepoint.com/sites/ea/SitePages/gov-{kind}-{id_lower}.aspx",
        "generate_groups": False,
        "owner_map": {"EA": "group:default/enterprise-architecture"},
    }

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def publish(self, config):
        out = self.root / "out"
        BackstageTarget().publish(
            PublishContext(target_config=config, model_path=write_model(self.root), output_dir=out)
        )
        entities = []
        for path in sorted(out.rglob("*.yaml")):
            entities += [d for d in yaml.safe_load_all(path.read_text(encoding="utf-8")) if isinstance(d, dict)]
        return out, entities

    def named(self, entities, name):
        return next(e for e in entities if e.get("metadata", {}).get("name") == name)

    def test_one_configured_annotation_prefix(self):
        _, entities = self.publish(self.CONFIG)
        for entity in entities:
            for key in (entity["metadata"].get("annotations") or {}):
                with self.subTest(entity=entity["metadata"]["name"], key=key):
                    self.assertTrue(
                        key.startswith(("governance.example.com/", "backstage.io/")), key
                    )

    def test_entities_point_at_their_authored_file(self):
        _, entities = self.publish(self.CONFIG)
        standard = self.named(entities, "standard-app-01")
        annotations = standard["metadata"]["annotations"]
        source = annotations["governance.example.com/source-path"]
        self.assertEqual(annotations["backstage.io/view-url"],
                         f"https://git.example.com/governance/blob/main/{source}")
        self.assertEqual(annotations["backstage.io/edit-url"],
                         f"https://git.example.com/governance/edit/main/{source}")

    def test_nothing_the_catalog_owns_is_written(self):
        out, entities = self.publish(self.CONFIG)
        for entity in entities:
            with self.subTest(entity=entity["metadata"]["name"]):
                self.assertNotIn("backstage.io/managed-by-location",
                                 entity["metadata"].get("annotations") or {})
        location = next(e for e in entities if e["kind"] == "Location")
        self.assertNotIn("type", location["spec"], "targets must inherit the registering location's type")

    def test_owners_are_the_organizations_groups_and_none_are_generated(self):
        out, entities = self.publish(self.CONFIG)
        self.assertFalse(any(e["kind"] == "Group" for e in entities))
        self.assertFalse((out / "entities/groups.yaml").exists())
        location = next(e for e in entities if e["kind"] == "Location")
        self.assertNotIn("./entities/groups.yaml", location["spec"]["targets"])
        standard = self.named(entities, "standard-app-01")
        self.assertEqual(standard["spec"]["owner"], "group:default/enterprise-architecture")

    def test_links_name_a_page_that_exists(self):
        _, entities = self.publish(self.CONFIG)
        link = self.named(entities, "standard-app-01")["metadata"]["links"][0]["url"]
        self.assertEqual(link, "https://example.sharepoint.com/sites/ea/SitePages/gov-standard-app-01.aspx")
        _, entities = self.publish({"docs_base_url": "https://docs.example.com/governance"})
        link = self.named(entities, "pattern-pat-001")["metadata"]["links"][0]["url"]
        self.assertEqual(link, "https://docs.example.com/governance/pattern-pat-001.html",
                         "a bare docs_base_url means the site target's page names")

    def test_defaults_still_produce_a_catalog_that_resolves(self):
        out, entities = self.publish({})
        groups = {e["metadata"]["name"] for e in entities if e["kind"] == "Group"}
        self.assertTrue(groups)
        for entity in entities:
            if entity["kind"] == "Resource":
                with self.subTest(entity=entity["metadata"]["name"]):
                    self.assertIn(entity["spec"]["owner"].split("/")[-1], groups)

    def publish_with_links(self, config, links):
        out = self.root / "out"
        BackstageTarget().publish(
            PublishContext(target_config=config, links=links, model_path=write_model(self.root), output_dir=out)
        )
        entities = []
        for path in sorted(out.rglob("*.yaml")):
            entities += [d for d in yaml.safe_load_all(path.read_text(encoding="utf-8")) if isinstance(d, dict)]
        return self.named(entities, "standard-app-01")["metadata"]["annotations"]

    def test_backstage_uses_the_shared_source_and_edit_links_when_its_own_are_empty(self):
        annotations = self.publish_with_links(
            {"annotation_prefix": "governance.example.com", "source_url_template": ""},
            {
                "source_url_template": "https://git.example.test/gov?path=/{path}",
                "edit_url_template": "https://git.example.test/gov/edit?path=/{path}",
            },
        )
        source = annotations["governance.example.com/source-path"]
        self.assertEqual(annotations["backstage.io/view-url"], f"https://git.example.test/gov?path=/{source}")
        self.assertEqual(annotations["backstage.io/edit-url"], f"https://git.example.test/gov/edit?path=/{source}")

    def test_backstage_keeps_its_own_link_when_both_are_set(self):
        annotations = self.publish_with_links(
            {
                "annotation_prefix": "governance.example.com",
                "source_url_template": "https://own.example.test/{path}",
            },
            {"source_url_template": "https://git.example.test/gov?path=/{path}"},
        )
        self.assertTrue(annotations["backstage.io/view-url"].startswith("https://own.example.test/"))
