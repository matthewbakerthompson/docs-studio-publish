"""Tests for reading a governance repository through its governance.yaml.

The toolchain publishes content it does not hold. Everything it knows about
where that content is comes from the manifest, so these tests build small
repositories in a temporary folder rather than reading the real one: what is
under test is the reading, not the corpus.
"""

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from docs_studio_publish import builder
from docs_studio_publish.approval import detect_governance_changes
from docs_studio_publish.fingerprint import presentation_fingerprint
from docs_studio_publish.governance_repo import (
    ENV_VAR,
    MANIFEST_NAME,
    GovernanceRepoError,
    apply_manifest,
    find_governance_root,
    load_manifest,
)

REPO_ROOT = Path(__file__).resolve().parents[3]

MANIFEST = """\
name: Test governance
organization: Example Co
paths:
  principles: principles
  standards: standards
  patterns: patterns
  documents: documents
  catalog: ""
  chunks: chunks
  chunk_registry: chunks/registry.json
  fragments: fragments
  templates: templates
  export_templates: branding
  publish_config: config/publish.config.json
  pipelines: pipelines
variables:
  org:
    name: Example Co
"""


def make_repo(root: Path, manifest: str = MANIFEST, *, branding: bool = True) -> Path:
    (root / MANIFEST_NAME).write_text(manifest, encoding="utf-8")
    for folder in ("principles/business", "standards/application", "patterns", "chunks", "fragments"):
        (root / folder).mkdir(parents=True, exist_ok=True)
    (root / "config").mkdir(exist_ok=True)
    (root / "config" / "publish.config.json").write_text(
        json.dumps({"outputs": {"root": "artifacts/doc_system"}}), encoding="utf-8"
    )
    if branding:
        (root / "branding").mkdir(exist_ok=True)
        for name in ("reference.docx", "export.css", "export_template.html"):
            (root / "branding" / name).write_bytes(b"brand " + name.encode())
    return root


class FindRootTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = make_repo(Path(self.tmp.name))

    def tearDown(self):
        self.tmp.cleanup()

    def test_found_by_walking_up_from_a_folder_inside_it(self):
        start = self.root / "standards" / "application"
        self.assertEqual(find_governance_root(start=start, environ={}), self.root.resolve())

    def test_found_from_the_config_file_itself(self):
        start = self.root / "config" / "publish.config.json"
        self.assertEqual(find_governance_root(start=start, environ={}), self.root.resolve())

    def test_explicit_beats_the_environment_and_the_walk(self):
        with tempfile.TemporaryDirectory() as other:
            other_root = make_repo(Path(other))
            found = find_governance_root(
                other_root, start=self.root, environ={ENV_VAR: str(self.root)}
            )
            self.assertEqual(found, other_root.resolve())

    def test_the_environment_beats_the_walk(self):
        with tempfile.TemporaryDirectory() as elsewhere:
            found = find_governance_root(start=Path(elsewhere), environ={ENV_VAR: str(self.root)})
        self.assertEqual(found, self.root.resolve())

    def test_a_named_folder_without_a_manifest_is_an_error_not_a_fallthrough(self):
        with tempfile.TemporaryDirectory() as empty:
            with self.assertRaises(GovernanceRepoError):
                find_governance_root(empty, environ={})
            with self.assertRaises(GovernanceRepoError):
                find_governance_root(start=self.root, environ={ENV_VAR: empty})

    def test_nothing_to_find_is_none(self):
        with tempfile.TemporaryDirectory() as empty:
            self.assertIsNone(find_governance_root(start=Path(empty), environ={}))


class ManifestTest(unittest.TestCase):
    def test_paths_and_variables_are_read(self):
        with tempfile.TemporaryDirectory() as tmp:
            manifest = load_manifest(make_repo(Path(tmp)))
        self.assertEqual(manifest.name, "Test governance")
        self.assertEqual(manifest.rel("standards"), "standards")
        self.assertIsNone(manifest.rel("catalog"), "an empty path is unset, not the root")
        self.assertEqual(manifest.variables["org"]["name"], "Example Co")
        self.assertEqual(manifest.publish_config.name, "publish.config.json")

    def test_governed_prefixes_cover_content_shared_text_and_branding(self):
        with tempfile.TemporaryDirectory() as tmp:
            prefixes = load_manifest(make_repo(Path(tmp))).governed_prefixes()
        for expected in ("principles/", "standards/", "patterns/", "documents/",
                         "chunks/", "fragments/", "templates/", "branding/", "pipelines/"):
            self.assertIn(expected, prefixes)
        self.assertNotIn("config/", prefixes)

    def test_a_manifest_that_is_not_a_mapping_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / MANIFEST_NAME).write_text("- just\n- a list\n", encoding="utf-8")
            with self.assertRaises(GovernanceRepoError):
                load_manifest(root)
            (root / MANIFEST_NAME).write_text("paths: [not, a, mapping]\n", encoding="utf-8")
            with self.assertRaises(GovernanceRepoError):
                load_manifest(root)


class ApplyManifestTest(unittest.TestCase):
    def test_the_build_config_gains_the_manifest_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = apply_manifest({"outputs": {}}, load_manifest(make_repo(Path(tmp))))
        self.assertEqual(cfg["source_of_truth"]["standards_individual_glob"], "standards/*/*.md")
        self.assertEqual(cfg["source_of_truth"]["principles_individual_glob"], "principles/*/*.md")
        self.assertEqual(cfg["source_of_truth"]["patterns_glob"], "patterns/PAT-*.md")
        self.assertEqual(cfg["template_engine"]["chunks_root"], "chunks")
        self.assertEqual(cfg["template_engine"]["chunk_registry_path"], "chunks/registry.json")
        self.assertEqual(cfg["template_engine"]["global_variables"]["org"]["name"], "Example Co")
        self.assertEqual(cfg["export_profiles"]["templates"]["export_css"], "branding/export.css")

    def test_a_value_the_publish_config_sets_is_kept(self):
        with tempfile.TemporaryDirectory() as tmp:
            manifest = load_manifest(make_repo(Path(tmp)))
            cfg = apply_manifest({"source_of_truth": {"patterns_glob": "elsewhere/PAT-*.md"}}, manifest)
        self.assertEqual(cfg["source_of_truth"]["patterns_glob"], "elsewhere/PAT-*.md")

    def test_a_template_that_is_not_there_is_not_named(self):
        with tempfile.TemporaryDirectory() as tmp:
            manifest = load_manifest(make_repo(Path(tmp), branding=False))
            cfg = apply_manifest({}, manifest)
        self.assertEqual(cfg.get("export_profiles", {}).get("templates", {}), {})

    def test_the_input_config_is_not_modified(self):
        original = {"template_engine": {"enabled": True}}
        with tempfile.TemporaryDirectory() as tmp:
            apply_manifest(original, load_manifest(make_repo(Path(tmp))))
        self.assertEqual(original, {"template_engine": {"enabled": True}})


class GovernedPathsTest(unittest.TestCase):
    def test_the_default_prefixes_cover_the_plain_layout(self):
        detection = detect_governance_changes(["standards/security/SEC-03.md"])
        self.assertTrue(detection.approval_required)

    def test_manifest_prefixes_cover_shared_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            prefixes = load_manifest(make_repo(Path(tmp))).governed_prefixes()
        detection = detect_governance_changes(["chunks/cross/footer.v1.md"], prefixes=prefixes)
        self.assertTrue(detection.approval_required)
        detection = detect_governance_changes(["README.md"], prefixes=prefixes)
        self.assertFalse(detection.approval_required)


class PresentationFingerprintTest(unittest.TestCase):
    def test_without_a_governance_root_the_digest_is_unchanged(self):
        old, inputs = presentation_fingerprint(REPO_ROOT)
        same, same_inputs = presentation_fingerprint(REPO_ROOT, governance_root=None, governance_paths=("x",))
        self.assertEqual(old, same)
        self.assertEqual(inputs, same_inputs)

    def test_the_governance_templates_are_inputs_and_labelled_as_such(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_repo(Path(tmp))
            paths = ("branding/export.css",)
            before, inputs = presentation_fingerprint(REPO_ROOT, (), governance_root=root, governance_paths=paths)
            self.assertEqual(inputs, ("governance:branding/export.css",))
            (root / "branding" / "export.css").write_bytes(b"rebranded")
            after, _ = presentation_fingerprint(REPO_ROOT, (), governance_root=root, governance_paths=paths)
        self.assertNotEqual(before, after, "changing the branding must change the fingerprint")


class BuilderTest(unittest.TestCase):
    def test_the_toolchain_script_runs_inside_the_governance_repository(self):
        completed = mock.Mock(returncode=0, stdout="", stderr="")
        with mock.patch.object(builder, "run_hidden", return_value=completed) as run:
            builder.build_publish_package(
                repo_root=Path("C:/work"),
                config_path=Path("C:/gov/config/publish.config.json"),
                toolchain_root=Path("C:/tools/docs-studio-publish"),
                governance_root=Path("C:/gov"),
                with_pandoc=False,
            )
        argv = run.call_args.args[0]
        self.assertEqual(Path(argv[1]), Path("C:/tools/docs-studio-publish/scripts/build_single_source_doc_system.py"))
        self.assertEqual(argv[argv.index("--governance-root") + 1], str(Path("C:/gov")))
        self.assertEqual(run.call_args.kwargs["cwd"], str(Path("C:/gov")))


def _build_module():
    scripts_dir = REPO_ROOT / "scripts"
    for extra in (str(scripts_dir), str(REPO_ROOT)):
        if extra not in sys.path:
            sys.path.insert(0, extra)
    spec = importlib.util.spec_from_file_location(
        "_build_for_governance_repo_test", scripts_dir / "build_single_source_doc_system.py"
    )
    module = importlib.util.module_from_spec(spec)
    # Registered before it runs: its dataclasses look their module up by name.
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class BuildConfigTest(unittest.TestCase):
    def test_the_build_reads_the_governance_repository_it_finds(self):
        build = _build_module()
        with tempfile.TemporaryDirectory() as tmp:
            root = make_repo(Path(tmp))
            with mock.patch.dict("os.environ", {}, clear=False):
                cfg = build.resolve_build_config(None, str(root))
            try:
                self.assertEqual(build.ROOT, root.resolve())
                self.assertEqual(cfg["source_of_truth"]["patterns_glob"], "patterns/PAT-*.md")
                lines = build.configure_export_templates(cfg)
                self.assertEqual(build.EXPORT_CSS, root.resolve() / "branding" / "export.css")
                self.assertTrue(any("governance repository" in line for line in lines))
            finally:
                build.ROOT = build.TOOL_ROOT

    def test_no_governance_repository_and_no_config_is_an_error(self):
        build = _build_module()
        with tempfile.TemporaryDirectory() as empty, mock.patch.object(
            build, "find_governance_root", return_value=None
        ):
            with self.assertRaises(GovernanceRepoError):
                build.resolve_build_config(None, None)
            self.assertEqual(build.ROOT, build.TOOL_ROOT)
            del empty


class LifecycleMapTest(unittest.TestCase):
    """governance.yaml's lifecycle.map is the one home of what a status reads as."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = make_repo(Path(self.tmp.name), MANIFEST + "lifecycle:\n  map:\n    Active: Adopted\n")
        config = self.root / "config" / "publish.config.json"
        config.write_text(json.dumps({"governance": {"lifecycle": {"status_aliases": {
            "Active": "Proposed", "Pending": "Proposed"}}}}), encoding="utf-8")
        self.config = config

    def test_the_manifest_map_is_read(self):
        self.assertEqual(load_manifest(self.root).lifecycle_map, {"Active": "Adopted"})

    def test_a_config_in_the_repository_takes_its_map_over_its_own(self):
        from docs_studio_publish.config import read_config_file
        from docs_studio_publish.lifecycle import GovernancePolicy

        aliases = read_config_file(self.config)["governance"]["lifecycle"]["status_aliases"]
        self.assertEqual(aliases["Active"], "Adopted", "the manifest overrules a restated entry")
        self.assertEqual(aliases["Pending"], "Proposed", "an entry only the config has is kept")
        policy = GovernancePolicy.from_mapping(read_config_file(self.config)["governance"])
        self.assertEqual(policy.resolve("Active").status, "Adopted")

    def test_a_config_outside_any_repository_is_read_as_written(self):
        from docs_studio_publish.config import read_config_file

        with tempfile.TemporaryDirectory() as other:
            path = Path(other) / "publish.config.json"
            path.write_text(self.config.read_text(encoding="utf-8"), encoding="utf-8")
            aliases = read_config_file(path)["governance"]["lifecycle"]["status_aliases"]
        self.assertEqual(aliases["Active"], "Proposed")


if __name__ == "__main__":
    unittest.main()
