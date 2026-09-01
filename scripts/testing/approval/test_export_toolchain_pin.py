"""Tests that the pinned export toolchain is governed, and nothing else is.

The published PDF is whatever Chromium made of `export.css`, so the pinned
`pagedjs-cli` version is as much a part of a document's appearance as the
stylesheet: same source markdown, three renderer input sets, three different
PDFs (52967, 34994 and 59950 bytes measured). That version used to live only in
the pipeline definition, where no digest could see it, so bumping it restyled
every published document and published with no governance approval.

The fix has to hold two things at once, and both are tested here:

* changing a declared engine version moves `presentation_sha256`, so approval is
  required;
* editing anything else in the pipeline does not, because a gate that fires for
  a renamed artifact or a longer timeout is a gate reviewers learn to dismiss.

The second half is why the pipeline YAML itself is not on the covered path list,
and why the declaration is kept narrow: any operational setting added to it would
recreate exactly the false positives the gate cannot afford.
"""

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import yaml

from docs_studio_publish.errors import ExportToolchainError
from docs_studio_publish.fingerprint import (
    DEFAULT_PRESENTATION_PATHS,
    compute_publication_fingerprint,
    presentation_fingerprint,
)
from docs_studio_publish.toolchain import (
    ALLOWED_ENGINE_KEYS,
    ALLOWED_TOP_LEVEL_KEYS,
    EXPORT_TOOLCHAIN_PATH,
    REQUIRED_ENGINE_ROLES,
    EnginePin,
    evaluate_export_toolchain,
    load_export_toolchain,
    parse_export_toolchain,
    render_toolchain_report,
    versions_agree,
)

REPO_ROOT = Path(__file__).resolve().parents[3]
PIPELINE_PATH = "azure-pipelines/governance-approval.yml"
SCHEMA_PATH = "docs/single_source/schemas/export_toolchain.v1.schema.json"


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
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


BUILD = build_module()


def declaration_payload(*, pdf_version="0.4.3", document_version="3.9.0.2"):
    return {
        "schema_version": "1.0.0",
        "engines": {
            "document": {
                "name": "pandoc",
                "package_manager": "chocolatey",
                "package_id": "pandoc",
                "version": document_version,
            },
            "pdf": {
                "name": "pagedjs-cli",
                "package_manager": "npm",
                "package_id": "pagedjs-cli",
                "version": pdf_version,
            },
        },
    }


def fake_repo(root: Path, *, declaration: dict | None, with_pipeline: bool = True) -> None:
    """Materialize the files a fingerprint reads, at their real relative paths.

    Written rather than copied so a test can state exactly what differs between
    two roots. `declaration=None` reproduces a target branch that predates the
    file, which is what the pipeline's baseline worktree checks out.
    """
    for relative in DEFAULT_PRESENTATION_PATHS:
        if relative == EXPORT_TOOLCHAIN_PATH:
            continue
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(f"authored input: {relative}".encode("utf-8"))
    if declaration is not None:
        path = root / EXPORT_TOOLCHAIN_PATH
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(declaration, indent=2) + "\n", encoding="utf-8")
    if with_pipeline:
        pipeline = root / PIPELINE_PATH
        pipeline.parent.mkdir(parents=True, exist_ok=True)
        pipeline.write_text(
            (REPO_ROOT / PIPELINE_PATH).read_text(encoding="utf-8"), encoding="utf-8"
        )


def sample_model():
    return {
        "version": "v1",
        "schema_version": "1.1.0",
        "generated_at": "2026-01-01T00:00:00Z",
        "counts": {"principles": 0, "standards": 1, "patterns": 0},
        "standards": [{"id": "APP-01", "title": "Ownership", "statement": "Own it."}],
    }


class RepositoryDeclarationTest(unittest.TestCase):
    """What this repository actually declares, read through the real loader."""

    def test_declaration_pins_both_renderers_at_exact_versions(self):
        toolchain = load_export_toolchain(REPO_ROOT)
        self.assertEqual(toolchain.pdf_engine.name, "pagedjs-cli")
        self.assertEqual(toolchain.pdf_engine.package_manager, "npm")
        self.assertEqual(toolchain.document_engine.name, "pandoc")
        self.assertEqual(toolchain.document_engine.package_manager, "chocolatey")
        for pin in toolchain.engines.values():
            with self.subTest(role=pin.role):
                self.assertRegex(pin.version, r"^\d+(\.\d+)*$")
        self.assertEqual(len(toolchain.declaration_sha256), 64)

    def test_the_declaration_is_a_covered_presentation_input(self):
        self.assertIn(EXPORT_TOOLCHAIN_PATH, DEFAULT_PRESENTATION_PATHS)

    def test_the_pipeline_and_the_schema_are_not_covered(self):
        """The boundary, stated as a test: pins are governed, machinery is not."""
        self.assertNotIn(PIPELINE_PATH, DEFAULT_PRESENTATION_PATHS)
        self.assertNotIn(SCHEMA_PATH, DEFAULT_PRESENTATION_PATHS)

    def test_published_schema_matches_what_the_loader_enforces(self):
        """The schema documents the scope; the loader enforces it. Keep them equal."""
        schema = json.loads((REPO_ROOT / SCHEMA_PATH).read_text(encoding="utf-8"))
        self.assertFalse(schema["additionalProperties"])
        self.assertEqual(set(schema["properties"]), set(ALLOWED_TOP_LEVEL_KEYS))
        engine_schema = schema["$defs"]["enginePin"]
        self.assertFalse(engine_schema["additionalProperties"])
        self.assertEqual(set(engine_schema["properties"]), set(ALLOWED_ENGINE_KEYS))
        self.assertEqual(
            set(schema["properties"]["engines"]["properties"]), set(REQUIRED_ENGINE_ROLES)
        )


class PresentationDigestTracksTheRendererTest(unittest.TestCase):
    """The headline claim, demonstrated in both directions."""

    def _digest(self, root: Path) -> str:
        digest, _ = presentation_fingerprint(root, DEFAULT_PRESENTATION_PATHS)
        return digest

    def test_bumping_the_pdf_engine_version_requires_approval(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fake_repo(root, declaration=declaration_payload())
            before = self._digest(root)

            fake_repo(root, declaration=declaration_payload(pdf_version="0.5.0"))
            self.assertNotEqual(before, self._digest(root))

    def test_bumping_the_document_engine_version_requires_approval(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fake_repo(root, declaration=declaration_payload())
            before = self._digest(root)

            fake_repo(root, declaration=declaration_payload(document_version="3.11.0"))
            self.assertNotEqual(before, self._digest(root))

    def test_the_combined_fingerprint_moves_too(self):
        """Approval is gated on the combined digest, so it has to carry the change."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fake_repo(root, declaration=declaration_payload())
            before = compute_publication_fingerprint(model=sample_model(), repo_root=root)

            fake_repo(root, declaration=declaration_payload(pdf_version="0.5.0"))
            after = compute_publication_fingerprint(model=sample_model(), repo_root=root)

            self.assertNotEqual(before.presentation_sha256, after.presentation_sha256)
            self.assertNotEqual(before.combined_sha256, after.combined_sha256)
            self.assertEqual(before.content_sha256, after.content_sha256)
            self.assertIn(EXPORT_TOOLCHAIN_PATH, after.presentation_inputs)

    def test_an_unrelated_pipeline_edit_does_not_require_approval(self):
        """Retries, timeouts and artifact names change no published document."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fake_repo(root, declaration=declaration_payload())
            before = self._digest(root)

            pipeline = root / PIPELINE_PATH
            edited = pipeline.read_text(encoding="utf-8").replace(
                "timeoutInMinutes: 15", "timeoutInMinutes: 20"
            )
            edited = edited.replace("retryCountOnTaskFailure: 2", "retryCountOnTaskFailure: 3")
            edited += "\n# An unrelated comment added by an operator.\n"
            pipeline.write_text(edited, encoding="utf-8")
            self.assertNotEqual(
                edited, (REPO_ROOT / PIPELINE_PATH).read_text(encoding="utf-8")
            )

            self.assertEqual(before, self._digest(root))

    def test_the_pipeline_holds_no_second_copy_of_a_pin(self):
        """Proof the pin cannot fork: no executable line in the YAML names a version.

        Comment lines are excluded. Prose that explains why 0.4.3 pairs with a
        particular Chrome build is worth keeping and cannot drift into behaviour;
        a value in a variable or an install command can.
        """
        executable_yaml = "\n".join(
            line
            for line in (REPO_ROOT / PIPELINE_PATH).read_text(encoding="utf-8").splitlines()
            if not line.strip().startswith("#")
        )
        for pin in load_export_toolchain(REPO_ROOT).engines.values():
            with self.subTest(role=pin.role):
                self.assertNotIn(
                    pin.version,
                    executable_yaml,
                    f"the {pin.role} engine version is hardcoded in the pipeline and can "
                    "drift from the declaration",
                )


class OlderBaselineBranchTest(unittest.TestCase):
    """The baseline worktree checks out a branch that may predate the file."""

    def test_a_missing_declaration_is_omitted_rather_than_fatal(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fake_repo(root, declaration=None)
            digest, inputs = presentation_fingerprint(root, DEFAULT_PRESENTATION_PATHS)
            self.assertTrue(digest)
            self.assertNotIn(EXPORT_TOOLCHAIN_PATH, inputs)

    def test_an_older_baseline_differs_from_head_so_approval_is_required(self):
        with tempfile.TemporaryDirectory() as old, tempfile.TemporaryDirectory() as new:
            fake_repo(Path(old), declaration=None)
            fake_repo(Path(new), declaration=declaration_payload())
            baseline, _ = presentation_fingerprint(Path(old), DEFAULT_PRESENTATION_PATHS)
            head, _ = presentation_fingerprint(Path(new), DEFAULT_PRESENTATION_PATHS)
            self.assertNotEqual(baseline, head)

    def test_an_empty_checkout_still_fingerprints(self):
        """Nothing about the baseline step may raise; a lost baseline needs approval."""
        with tempfile.TemporaryDirectory() as tmp:
            digest, inputs = presentation_fingerprint(Path(tmp), DEFAULT_PRESENTATION_PATHS)
            self.assertTrue(digest)
            self.assertEqual(inputs, ())

    def test_the_loader_names_the_missing_file_instead_of_guessing(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ExportToolchainError) as raised:
                load_export_toolchain(Path(tmp))
        self.assertEqual(raised.exception.details["reason"], "missing")


class PipelineConsumesTheDeclarationTest(unittest.TestCase):
    def setUp(self):
        self.text = (REPO_ROOT / PIPELINE_PATH).read_text(encoding="utf-8")
        self.pipeline = yaml.safe_load(self.text)

    def test_pipeline_still_parses(self):
        self.assertIn("stages", self.pipeline)
        self.assertIn("variables", self.pipeline)

    def test_no_static_engine_version_variable_remains(self):
        self.assertNotIn("pagedjsCliVersion", self.pipeline["variables"])
        self.assertIn("exportToolchainFile", self.pipeline["variables"])
        self.assertTrue(
            self.pipeline["variables"]["exportToolchainFile"].endswith(EXPORT_TOOLCHAIN_PATH)
        )

    def _steps(self):
        return self.pipeline["stages"][0]["jobs"][0]["steps"]

    def test_a_step_reads_the_declaration_before_anything_is_installed(self):
        steps = self._steps()
        names = [step.get("displayName", "") for step in steps]
        self.assertIn("Read pinned export toolchain", names)
        reader = names.index("Read pinned export toolchain")
        for dependent in ("Install Pandoc", "Cache Chrome for Testing", "Install CSS PDF engine"):
            with self.subTest(step=dependent):
                self.assertLess(reader, names.index(dependent))

    def test_the_reader_publishes_the_pins_as_variables(self):
        script = next(
            step["powershell"]
            for step in self._steps()
            if step.get("displayName") == "Read pinned export toolchain"
        )
        self.assertIn("ConvertFrom-Json", script)
        for variable in ("pdfEngineVersion", "documentEngineVersion", "pdfEngineName"):
            with self.subTest(variable=variable):
                self.assertIn(f"task.setvariable variable={variable}", script)

    def test_the_cache_key_is_still_derived_from_the_pinned_version(self):
        cache = next(
            step
            for step in self._steps()
            if step.get("displayName") == "Cache Chrome for Testing"
        )
        self.assertIn("$(pdfEngineVersion)", cache["inputs"]["key"])

    def test_the_installs_use_the_declared_versions(self):
        scripts = {
            step.get("displayName"): step.get("powershell", "")
            for step in self._steps()
            if "powershell" in step
        }
        self.assertIn("pagedjs-cli@$(pdfEngineVersion)", scripts["Install CSS PDF engine"])
        self.assertIn("--version=$(documentEngineVersion)", scripts["Install Pandoc"])

    def test_the_pdf_engine_version_is_read_back_without_the_broken_flag(self):
        """`pagedjs-cli --version` exits 1 with "unknown option"; npm ls does not."""
        script = next(
            step["powershell"]
            for step in self._steps()
            if step.get("displayName") == "Install CSS PDF engine"
        )
        self.assertNotIn("pagedjs-cli --version", script)
        self.assertIn("npm ls -g pagedjs-cli", script)

    def test_the_diagram_renderer_is_installed_from_the_lockfile(self):
        """ADR 0006 reverses ADR 0004 section 5: this pipeline now needs Node."""
        scripts = {
            step.get("displayName"): step.get("powershell", "")
            for step in self._steps()
            if "powershell" in step
        }
        self.assertIn("Install diagram renderer", scripts)
        script = scripts["Install diagram renderer"]
        self.assertIn("npm ci", script)
        self.assertNotIn("npm install", script)

    def test_the_pipeline_names_no_diagram_renderer_version(self):
        """The version lives in package.json and nowhere else; `npm ci` needs none."""
        manifest = json.loads((REPO_ROOT / "package.json").read_text(encoding="utf-8"))
        executable_yaml = "\n".join(
            line for line in self.text.splitlines() if not line.strip().startswith("#")
        )
        for package, version in manifest["devDependencies"].items():
            with self.subTest(package=package):
                self.assertNotIn(version, executable_yaml)

    def test_the_browser_cache_key_tracks_the_lockfile_as_well_as_the_pin(self):
        """Two puppeteers download into that directory now, not one."""
        cache = next(
            step
            for step in self._steps()
            if step.get("displayName") == "Cache Chrome for Testing"
        )
        self.assertIn("$(pdfEngineVersion)", cache["inputs"]["key"])
        self.assertIn("package-lock.json", cache["inputs"]["key"])

    def test_the_toolchain_gate_checks_the_renderer_before_the_build_runs(self):
        steps = self._steps()
        names = [step.get("displayName", "") for step in steps]
        self.assertLess(names.index("Install diagram renderer"), names.index("Verify export toolchain"))
        self.assertLess(names.index("Verify export toolchain"), names.index("Build docs system package"))
        script = next(
            step["powershell"]
            for step in steps
            if step.get("displayName") == "Verify export toolchain"
        )
        self.assertIn("docs_studio_publish.diagrams", script)

    def test_the_verify_step_checks_the_pins_with_the_shared_code(self):
        script = next(
            step["powershell"]
            for step in self._steps()
            if step.get("displayName") == "Verify export toolchain"
        )
        self.assertIn("docs_studio_publish.toolchain", script)
        self.assertIn("--require-pdf-engine", script)


class DeclarationScopeTest(unittest.TestCase):
    """The file may hold pinned renderers. Anything else is rejected."""

    def test_an_operational_setting_is_rejected(self):
        payload = declaration_payload()
        payload["puppeteer_cache_dir"] = "$(Pipeline.Workspace)/.cache/puppeteer"
        with self.assertRaises(ExportToolchainError) as raised:
            parse_export_toolchain(payload)
        self.assertEqual(raised.exception.details["unknown_keys"], ["puppeteer_cache_dir"])

    def test_an_extra_key_inside_an_engine_is_rejected(self):
        payload = declaration_payload()
        payload["engines"]["pdf"]["install_timeout_minutes"] = 15
        with self.assertRaises(ExportToolchainError):
            parse_export_toolchain(payload)

    def test_a_floating_version_is_rejected(self):
        for version in ("latest", "^0.4.3", "0.4.x", ""):
            with self.subTest(version=version):
                with self.assertRaises(ExportToolchainError):
                    parse_export_toolchain(declaration_payload(pdf_version=version))

    def test_a_missing_role_is_rejected(self):
        payload = declaration_payload()
        del payload["engines"]["document"]
        with self.assertRaises(ExportToolchainError) as raised:
            parse_export_toolchain(payload)
        self.assertEqual(raised.exception.details["missing_roles"], ["document"])

    def test_an_unknown_role_is_rejected(self):
        payload = declaration_payload()
        payload["engines"]["spreadsheet"] = payload["engines"]["pdf"]
        with self.assertRaises(ExportToolchainError):
            parse_export_toolchain(payload)

    def test_an_unsupported_package_manager_is_rejected(self):
        payload = declaration_payload()
        payload["engines"]["pdf"]["package_manager"] = "curl"
        with self.assertRaises(ExportToolchainError):
            parse_export_toolchain(payload)


class VersionAgreementTest(unittest.TestCase):
    def test_a_shorter_reported_version_agrees_with_a_packaging_revision(self):
        self.assertTrue(versions_agree("3.9.0.2", "pandoc 3.9"))

    def test_npm_tree_output_is_read(self):
        self.assertTrue(versions_agree("0.4.3", "`-- pagedjs-cli@0.4.3\n"))

    def test_a_different_version_disagrees(self):
        self.assertFalse(versions_agree("0.4.3", "`-- pagedjs-cli@0.5.0\n"))
        self.assertFalse(versions_agree("3.9.0.2", "pandoc 3.11"))

    def test_a_single_component_number_is_not_treated_as_a_version(self):
        """Otherwise a stray "3" in tool output would satisfy any 3.x pin."""
        self.assertFalse(versions_agree("3.9.0.2", "installed 3 packages"))

    def test_missing_output_is_not_agreement(self):
        self.assertFalse(versions_agree("0.4.3", ""))
        self.assertFalse(versions_agree("", "0.4.3"))


class ToolchainEvaluationTest(unittest.TestCase):
    def _toolchain(self):
        return parse_export_toolchain(declaration_payload())

    def _probe(self, versions):
        def probe(pin: EnginePin):
            value = versions.get(pin.role)
            return value, "stub"

        return probe

    def test_matching_versions_are_reported_as_ok(self):
        evaluation = evaluate_export_toolchain(
            self._toolchain(),
            resolved_pdf_engine="pagedjs-cli",
            probe=self._probe({"pdf": "pagedjs-cli@0.4.3", "document": "pandoc 3.9"}),
        )
        self.assertTrue(evaluation["ok"])
        self.assertEqual(evaluation["drifted"], [])
        self.assertTrue(evaluation["engines"]["pdf"]["agrees_with_declaration"])
        self.assertTrue(evaluation["pdf_engine_matches_declaration"])

    def test_an_unpinned_installed_engine_is_drift(self):
        evaluation = evaluate_export_toolchain(
            self._toolchain(),
            resolved_pdf_engine="pagedjs-cli",
            probe=self._probe({"pdf": "pagedjs-cli@0.5.0", "document": "pandoc 3.9"}),
        )
        self.assertFalse(evaluation["ok"])
        self.assertIn("pdf", evaluation["drifted"])
        report = "\n".join(render_toolchain_report(evaluation))
        self.assertIn("DRIFTED", report)
        self.assertIn("npm install -g pagedjs-cli@0.4.3", report)

    def test_an_unprobeable_engine_is_unverified_not_drift(self):
        evaluation = evaluate_export_toolchain(
            self._toolchain(),
            probe=self._probe({"pdf": None, "document": None}),
        )
        self.assertEqual(evaluation["drifted"], [])
        self.assertEqual(evaluation["unverified"], ["document", "pdf"])
        self.assertIn("unverified", "\n".join(render_toolchain_report(evaluation)))

    def test_rendering_with_an_undeclared_engine_is_drift(self):
        evaluation = evaluate_export_toolchain(
            self._toolchain(),
            resolved_pdf_engine="weasyprint",
            probe=self._probe({"pdf": "pagedjs-cli@0.4.3", "document": "pandoc 3.9"}),
        )
        self.assertIn("pdf-engine-name", evaluation["drifted"])
        self.assertIn("weasyprint", "\n".join(render_toolchain_report(evaluation)))


class BuildScriptUsesTheDeclarationTest(unittest.TestCase):
    def test_the_declared_engine_is_searched_before_path_order(self):
        order = BUILD.pdf_engine_search_order()
        self.assertEqual(order[0], load_export_toolchain(REPO_ROOT).pdf_engine.name)
        self.assertEqual(sorted(order), sorted(BUILD.HTML_PDF_ENGINES))

    def test_the_search_order_survives_an_unusable_declaration(self):
        with mock.patch.object(BUILD, "declared_pdf_engine_name", return_value=None):
            self.assertEqual(BUILD.pdf_engine_search_order(), BUILD.HTML_PDF_ENGINES)

    def test_a_build_without_pandoc_records_the_pins_without_probing(self):
        record, blocking = BUILD.describe_export_toolchain(
            resolved_pdf_engine=None, verify=False
        )
        self.assertEqual(blocking, [])
        self.assertFalse(record["verified"])
        self.assertEqual(record["declaration"]["engines"]["pdf"]["name"], "pagedjs-cli")

    def test_pdf_engine_drift_blocks_a_strict_build(self):
        drifted = {"drifted": ["pdf"], "engines": {}, "ok": False}
        with mock.patch.object(BUILD, "evaluate_export_toolchain", return_value=drifted):
            _, blocking = BUILD.describe_export_toolchain(
                resolved_pdf_engine="pagedjs-cli", verify=True
            )
        self.assertEqual(blocking, ["pdf"])

    def test_a_pandoc_difference_is_reported_but_not_blocking(self):
        """The hosted image ships its own pandoc; an image rotation is not a gate."""
        drifted = {"drifted": ["document"], "engines": {}, "ok": False}
        with mock.patch.object(BUILD, "evaluate_export_toolchain", return_value=drifted):
            record, blocking = BUILD.describe_export_toolchain(
                resolved_pdf_engine="pagedjs-cli", verify=True
            )
        self.assertEqual(blocking, [])
        self.assertEqual(record["drifted"], ["document"])

    def test_an_unusable_declaration_blocks_a_strict_build(self):
        error = ExportToolchainError("nope", details={"reason": "missing"})
        with mock.patch.object(BUILD, "load_export_toolchain", side_effect=error):
            record, blocking = BUILD.describe_export_toolchain(
                resolved_pdf_engine=None, verify=True
            )
        self.assertEqual(blocking, ["declaration"])
        self.assertEqual(record["error"]["code"], "export_toolchain_error")


if __name__ == "__main__":
    unittest.main()
