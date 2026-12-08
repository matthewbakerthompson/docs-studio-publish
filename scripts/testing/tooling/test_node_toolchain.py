"""Tests for the Node build toolchain declaration.

The repository pins Node tooling in package.json, and the PDF engine is pinned
somewhere else on purpose. The tests that matter here are the ones that stop those
two places from becoming two answers to the same question, so most of this file is
about what package.json must *not* say.

Both files are now governed render inputs -- the diagrams mermaid-cli draws reach
the published DOCX and PDF, so a bump restyles approved documents. That the digest
follows them is asserted in scripts/testing/approval/test_render_reproducibility.py,
where the rest of the fingerprint reasoning lives. What stays here is the shape of
the manifest itself.

Nothing here launches npm or a browser: these assertions have to hold on an agent
with no Node installed at all.
"""

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[3]
PACKAGE_JSON = REPO_ROOT / "package.json"
PACKAGE_LOCK = REPO_ROOT / "package-lock.json"
TOOLCHAIN_DECLARATION = (
    REPO_ROOT / "docs/single_source/export_templates/export_toolchain.v1.json"
)

MERMAID_PACKAGE = "@mermaid-js/mermaid-cli"


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def render_module():
    """Import the diagram renderer, which lives outside the installed package."""
    for extra in (str(REPO_ROOT / "scripts"), str(REPO_ROOT)):
        if extra not in sys.path:
            sys.path.insert(0, extra)
    module_name = "_render_mermaid_under_test"
    if module_name in sys.modules:
        return sys.modules[module_name]
    spec = importlib.util.spec_from_file_location(
        module_name, REPO_ROOT / "scripts/tools/render_mermaid.py"
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


RENDER = render_module()


class PackageManifestTests(unittest.TestCase):
    def test_the_manifest_is_present_and_private(self):
        manifest = read_json(PACKAGE_JSON)
        self.assertTrue(
            manifest.get("private"),
            "package.json must be private; nothing here is meant to be published to npm",
        )

    def test_the_diagram_renderer_is_pinned_to_an_exact_version(self):
        declared = read_json(PACKAGE_JSON)["devDependencies"]
        for package in (MERMAID_PACKAGE, "puppeteer"):
            with self.subTest(package=package):
                version = declared[package]
                self.assertRegex(
                    version,
                    r"^\d+\.\d+\.\d+",
                    f"{package} must be pinned exactly, not to a range: a caret here lets the "
                    "renderer move without anything in the repository recording that it did",
                )

    def test_puppeteer_is_declared_rather_than_left_to_the_peer_range(self):
        # mermaid-cli declares puppeteer as a peer with a range spanning major
        # versions, and the puppeteer version selects the Chrome build that
        # rasterises every diagram. Leaving it to the range would leave the
        # browser floating behind a pinned CLI, which looks pinned and is not.
        self.assertIn("puppeteer", read_json(PACKAGE_JSON)["devDependencies"])


class OnePlaceForThePdfEngineTests(unittest.TestCase):
    """The invariant: exactly one file names the PDF engine's version."""

    def declared_engines(self) -> dict:
        return read_json(TOOLCHAIN_DECLARATION)["engines"]

    def declared_package_names(self) -> set:
        return {
            str(engine[key])
            for engine in self.declared_engines().values()
            for key in ("name", "package_id")
            if engine.get(key)
        }

    def test_the_governed_declaration_still_owns_the_pdf_engine(self):
        engines = self.declared_engines()
        self.assertIn("pdf", engines)
        self.assertTrue(engines["pdf"].get("version"))

    def test_package_json_does_not_declare_the_pdf_engine(self):
        manifest = read_json(PACKAGE_JSON)
        names = {
            name
            for section in ("dependencies", "devDependencies", "optionalDependencies")
            for name in manifest.get(section, {})
        }
        for package in sorted(self.declared_package_names()):
            with self.subTest(package=package):
                self.assertNotIn(
                    package,
                    names,
                    f"{package} is pinned in the governance-approved toolchain declaration. "
                    "Declaring it in package.json too creates a second version that can "
                    "disagree with the first, which is what the declaration exists to prevent.",
                )

    def test_package_json_holds_no_copy_of_a_governed_version(self):
        # Belt and braces for the test above: catches the version arriving under
        # some other key, an alias, or a script line.
        text = PACKAGE_JSON.read_text(encoding="utf-8")
        for engine in self.declared_engines().values():
            version = str(engine.get("version", ""))
            if not version:
                continue
            with self.subTest(version=version):
                self.assertNotIn(version, text)

    def test_the_lockfile_holds_no_copy_of_a_governed_version_as_a_direct_dependency(self):
        if not PACKAGE_LOCK.is_file():
            self.skipTest("package-lock.json has not been generated")
        root = read_json(PACKAGE_LOCK)["packages"][""]
        names = {
            name
            for section in ("dependencies", "devDependencies", "optionalDependencies")
            for name in root.get(section, {})
        }
        for package in sorted(self.declared_package_names()):
            self.assertNotIn(package, names)


class LockfileTests(unittest.TestCase):
    def test_the_lockfile_is_committed_and_agrees_with_the_manifest(self):
        if not PACKAGE_LOCK.is_file():
            self.skipTest("package-lock.json has not been generated")
        lock = read_json(PACKAGE_LOCK)
        self.assertGreaterEqual(
            lock.get("lockfileVersion", 0),
            2,
            "lockfileVersion 1 records no integrity hash for the whole tree",
        )
        declared = read_json(PACKAGE_JSON)["devDependencies"]
        root = lock["packages"][""]["devDependencies"]
        self.assertEqual(declared, root, "package-lock.json is stale; re-run npm install")

    def test_every_resolved_package_carries_an_integrity_hash(self):
        if not PACKAGE_LOCK.is_file():
            self.skipTest("package-lock.json has not been generated")
        missing = [
            path
            for path, entry in read_json(PACKAGE_LOCK)["packages"].items()
            if path and entry.get("resolved") and not entry.get("integrity")
        ]
        self.assertEqual(missing, [], "npm resolved these without a hash to verify them against")


class RendererVersionStampTests(unittest.TestCase):
    """A renderer bump has to invalidate the images it rendered."""

    def stamp(self, tmp: Path, **overrides) -> Path:
        out_dir = tmp / "diagrams"
        out_dir.mkdir(parents=True, exist_ok=True)
        record = {"fingerprint": "abc", "images": [], "target_width": RENDER.TARGET_WIDTH}
        record.update(overrides)
        (out_dir / RENDER.STAMP_NAME).write_text(json.dumps(record), encoding="utf-8")
        return out_dir

    def check(self, out_dir: Path, installed: str):
        with mock.patch.object(RENDER, "fingerprint", return_value="abc"), mock.patch.object(
            RENDER, "installed_renderer_version", return_value=installed
        ):
            return RENDER.is_up_to_date([], out_dir)

    def test_a_changed_renderer_makes_the_images_stale(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = self.stamp(Path(tmp), renderer_version="11.16.0")
            fresh, reason = self.check(out_dir, "12.0.0")
        self.assertFalse(fresh)
        self.assertIn("11.16.0", reason)
        self.assertIn("12.0.0", reason)

    def test_the_same_renderer_leaves_the_images_alone(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = self.stamp(Path(tmp), renderer_version="11.16.0")
            fresh, _ = self.check(out_dir, "11.16.0")
        self.assertTrue(fresh)

    def test_a_machine_without_node_does_not_re_render_everything(self):
        # The version is unknowable here. Treating unknown as changed would fail
        # this phase on precisely the machines that cannot render anyway.
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = self.stamp(Path(tmp), renderer_version="11.16.0")
            fresh, _ = self.check(out_dir, "")
        self.assertTrue(fresh)

    def test_a_stamp_written_before_this_check_existed_is_accepted(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = self.stamp(Path(tmp))
            fresh, _ = self.check(out_dir, "11.16.0")
        self.assertTrue(fresh)

    def test_the_version_lookup_never_raises_when_nothing_is_installed(self):
        with mock.patch.object(
            RENDER, "find_mermaid_install", side_effect=RENDER.DiagramRenderError("nope")
        ):
            self.assertEqual(RENDER.installed_renderer_version(), "")

    def test_the_repository_install_outranks_an_ad_hoc_one(self):
        # `npm ci` at the repository root is the supported install, so the tree
        # package-lock.json pinned must win over a stray one in TEMP.
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            ad_hoc = Path(tmp) / "mermaid_check"
            for root in (repo, ad_hoc):
                target = root / "node_modules/@mermaid-js/mermaid-cli"
                target.mkdir(parents=True)
                (target / "package.json").write_text("{}", encoding="utf-8")
            environment = dict(RENDER.os.environ)
            environment.pop(RENDER.MERMAID_ROOT_ENV_VAR, None)
            environment["TEMP"] = tmp
            with mock.patch.object(RENDER, "REPO_ROOT", repo), mock.patch.dict(
                RENDER.os.environ, environment, clear=True
            ):
                self.assertEqual(RENDER.find_mermaid_install(), repo)


class AutomaticPdfEngineChoiceTests(unittest.TestCase):
    """An engine chosen automatically has to work when it resolves."""

    def build(self):
        for extra in (str(REPO_ROOT / "scripts"), str(REPO_ROOT)):
            if extra not in sys.path:
                sys.path.insert(0, extra)
        module_name = "_build_for_engine_choice_test"
        if module_name in sys.modules:
            return sys.modules[module_name]
        spec = importlib.util.spec_from_file_location(
            module_name, REPO_ROOT / "scripts/build_single_source_doc_system.py"
        )
        module = importlib.util.module_from_spec(spec)
        sys.modules[module_name] = module
        spec.loader.exec_module(module)
        return module

    def test_no_opt_in_engine_is_ever_chosen_automatically(self):
        build = self.build()
        for engine in build.OPT_IN_PDF_ENGINES:
            with self.subTest(engine=engine):
                self.assertNotIn(
                    engine,
                    build.HTML_PDF_ENGINES,
                    f"{engine} resolves on PATH without being usable, so an automatic search "
                    "that finds it reports a native-library error instead of a missing engine",
                )
                self.assertNotIn(engine, build.pdf_engine_search_order())

    def test_an_opt_in_engine_is_still_reachable_by_asking_for_it(self):
        build = self.build()
        for engine in build.OPT_IN_PDF_ENGINES:
            with self.subTest(engine=engine):
                name, _ = build.resolve_pdf_engine(engine)
                self.assertEqual(name, engine)


if __name__ == "__main__":
    unittest.main()
