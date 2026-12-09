"""Tests for export-route classification and downgrade reporting.

The build may render a document with pandoc or with the plain Python exporters,
and a governance publish must not confuse the two. These tests pin the seam that
decides which happened -- deliberately without invoking pandoc or a PDF engine,
so they hold on a machine that has neither.
"""

import importlib.util
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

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


BUILD = build_module()


class ClassifyExportResultTests(unittest.TestCase):
    def test_pandoc_result_reports_route_without_engine(self):
        info = BUILD.classify_export_result("ok:docx:pandoc")
        self.assertEqual(info["status"], "ok")
        self.assertEqual(info["route"], "pandoc")
        self.assertIsNone(info["engine"])

    def test_pandoc_pdf_result_carries_the_engine_name(self):
        info = BUILD.classify_export_result("ok:pdf:pandoc:pagedjs-cli")
        self.assertEqual(info["route"], "pandoc")
        self.assertEqual(info["engine"], "pagedjs-cli")

    def test_fallback_is_not_reported_as_a_pandoc_route(self):
        info = BUILD.classify_export_result("ok:pdf:fallback")
        self.assertEqual(info["status"], "ok")
        self.assertEqual(info["route"], "fallback")
        self.assertIsNone(info["engine"])

    def test_skip_and_error_results_keep_their_detail(self):
        for result, status in (
            ("skip:pdf:no-engine:pagedjs-cli|weasyprint|prince", "skip"),
            ("error:pdf:pandoc:pagedjs-cli:boom", "error"),
            ("skip:no-pandoc", "skip"),
        ):
            with self.subTest(result=result):
                info = BUILD.classify_export_result(result)
                self.assertEqual(info["status"], status)
                self.assertEqual(info["route"], status)
                self.assertEqual(info["detail"], result)


class SummarizeExportRoutesTests(unittest.TestCase):
    def test_all_pandoc_exports_are_not_degraded(self):
        routes = BUILD.summarize_export_routes(
            {
                "a.md->docx": "ok:docx:pandoc",
                "a.md->pdf": "ok:pdf:pandoc:pagedjs-cli",
                "b.md->docx": "ok:docx:pandoc",
                "b.md->pdf": "ok:pdf:pandoc:pagedjs-cli",
            },
            pandoc_requested=True,
        )
        self.assertFalse(routes["degraded"])
        self.assertEqual(routes["degraded_formats"], [])
        self.assertEqual(routes["by_format"]["pdf"]["engine"], "pagedjs-cli")
        self.assertEqual(routes["by_format"]["pdf"]["documents"], 2)

    def test_pdf_fallback_is_flagged_while_docx_stays_clean(self):
        routes = BUILD.summarize_export_routes(
            {
                "a.md->docx": "ok:docx:pandoc",
                "a.md->pdf": "ok:pdf:fallback",
                "b.md->docx": "ok:docx:pandoc",
                "b.md->pdf": "ok:pdf:fallback",
            },
            pandoc_requested=True,
        )
        self.assertTrue(routes["degraded"])
        self.assertEqual(routes["degraded_formats"], ["pdf"])
        self.assertEqual(routes["by_format"]["pdf"]["route"], "fallback")
        self.assertEqual(routes["by_format"]["docx"]["route"], "pandoc")

    def test_partial_downgrade_reads_as_mixed_and_degraded(self):
        routes = BUILD.summarize_export_routes(
            {
                "a.md->pdf": "ok:pdf:pandoc:pagedjs-cli",
                "b.md->pdf": "ok:pdf:fallback",
            },
            pandoc_requested=True,
        )
        self.assertTrue(routes["degraded"])
        self.assertEqual(routes["by_format"]["pdf"]["route"], "mixed")
        self.assertEqual(routes["by_format"]["pdf"]["routes"], {"pandoc": 1, "fallback": 1})

    def test_fallback_is_not_a_downgrade_when_pandoc_was_never_requested(self):
        log = {"a.md->docx": "ok:docx:fallback", "a.md->pdf": "ok:pdf:fallback"}
        routes = BUILD.summarize_export_routes(log, pandoc_requested=False)
        self.assertFalse(routes["degraded"])
        self.assertEqual(routes["degraded_formats"], [])

    def test_non_export_log_entries_are_ignored(self):
        routes = BUILD.summarize_export_routes(
            {
                "pandoc": "skip:not-requested (fallback exporters used)",
                "a.md->pdf": "ok:pdf:pandoc:pagedjs-cli",
            },
            pandoc_requested=True,
        )
        self.assertEqual(sorted(routes["by_format"]), ["pdf"])
        self.assertFalse(routes["degraded"])

    def test_missing_engine_detail_is_retained_for_the_report(self):
        routes = BUILD.summarize_export_routes(
            {"a.md->pdf": "skip:pdf:no-engine:pagedjs-cli|weasyprint|prince"},
            pandoc_requested=True,
        )
        self.assertTrue(routes["degraded"])
        self.assertEqual(
            routes["by_format"]["pdf"]["downgraded_detail"],
            "skip:pdf:no-engine:pagedjs-cli|weasyprint|prince",
        )


class RenderExportRouteReportTests(unittest.TestCase):
    def test_clean_build_reports_routes_and_no_warning(self):
        routes = BUILD.summarize_export_routes(
            {"a.md->pdf": "ok:pdf:pandoc:pagedjs-cli"}, pandoc_requested=True
        )
        lines = BUILD.render_export_route_report(routes, strict=False)
        self.assertEqual(len(lines), 1)
        self.assertIn("pdf=pandoc:pagedjs-cli", lines[0])
        self.assertNotIn("WARNING", "\n".join(lines))

    def test_downgrade_warns_names_the_format_and_offers_the_install(self):
        routes = BUILD.summarize_export_routes(
            {"a.md->pdf": "ok:pdf:fallback"}, pandoc_requested=True
        )
        report = "\n".join(BUILD.render_export_route_report(routes, strict=False))
        self.assertIn("WARNING", report)
        self.assertIn("pdf", report)
        self.assertIn(BUILD.PDF_ENGINE_INSTALL_HINT, report)
        self.assertIn("--strict-exports", report)

    def test_strict_mode_says_the_build_will_fail(self):
        routes = BUILD.summarize_export_routes(
            {"a.md->pdf": "ok:pdf:fallback"}, pandoc_requested=True
        )
        report = "\n".join(BUILD.render_export_route_report(routes, strict=True))
        self.assertIn("Build will FAIL", report)

    def test_docx_downgrade_does_not_advertise_the_pdf_engine(self):
        routes = BUILD.summarize_export_routes(
            {"a.md->docx": "ok:docx:fallback"}, pandoc_requested=True
        )
        report = "\n".join(BUILD.render_export_route_report(routes, strict=False))
        self.assertIn("WARNING", report)
        self.assertNotIn(BUILD.PDF_ENGINE_INSTALL_HINT, report)


class ResolvePdfEngineTests(unittest.TestCase):
    def test_explicit_preference_is_reported_even_when_unresolvable(self):
        name, path = BUILD.resolve_pdf_engine("definitely-not-installed-engine")
        self.assertEqual(name, "definitely-not-installed-engine")
        self.assertIsNone(path)

    def test_environment_override_is_honoured(self):
        import os

        previous = os.environ.get(BUILD.PDF_ENGINE_ENV_VAR)
        os.environ[BUILD.PDF_ENGINE_ENV_VAR] = "engine-from-environment"
        try:
            name, path = BUILD.resolve_pdf_engine()
            self.assertEqual(name, "engine-from-environment")
            self.assertIsNone(path)
        finally:
            if previous is None:
                os.environ.pop(BUILD.PDF_ENGINE_ENV_VAR, None)
            else:
                os.environ[BUILD.PDF_ENGINE_ENV_VAR] = previous

    def test_pagedjs_cli_is_preferred_over_the_gtk_and_licensed_engines(self):
        self.assertEqual(BUILD.HTML_PDF_ENGINES[0], "pagedjs-cli")
        self.assertNotIn("wkhtmltopdf", BUILD.HTML_PDF_ENGINES)


# The shim npm's `cmd-shim` writes for every Node CLI bin on Windows. Reproduced
# rather than referenced so the test holds on an agent with nothing installed.
NPM_BIN_SHIM = """@ECHO off
GOTO start
:find_dp0
SET dp0=%~dp0
EXIT /b
:start
SETLOCAL
CALL :find_dp0

IF EXIST "%dp0%\\node.exe" (
  SET "_prog=%dp0%\\node.exe"
) ELSE (
  SET "_prog=node"
  SET PATHEXT=%PATHEXT:;.JS;=;%
)

endLocal & goto #_undefined_# 2>NUL || title %COMSPEC% & "%_prog%"  "%dp0%\\node_modules\\pagedjs-cli\\src\\cli.js" %*
"""

# npm's own launcher, which is hand-written: it reaches its entry point through a
# variable, and the first script it names is not the one it runs.
NPM_OWN_LAUNCHER = """:: Created by npm, please don't edit manually.
@ECHO OFF
SETLOCAL
SET "NODE_EXE=%~dp0\\node.exe"
SET "NPM_PREFIX_JS=%~dp0\\node_modules\\npm\\bin\\npm-prefix.js"
SET "NPM_CLI_JS=%~dp0\\node_modules\\npm\\bin\\npm-cli.js"
"%NODE_EXE%" "%NPM_CLI_JS%" %*
"""

NODE_FILENAME = "node.exe" if sys.platform == "win32" else "node"


def write_npm_shim(root: Path, name: str = "pagedjs-cli", *, entry: bool = True) -> Path:
    """Lay out an npm-installed CLI: the shim, a node beside it, and the script."""
    shim = root / f"{name}.cmd"
    shim.write_text(NPM_BIN_SHIM, encoding="utf-8")
    (root / NODE_FILENAME).write_text("", encoding="utf-8")
    if entry:
        script = root / "node_modules" / name / "src" / "cli.js"
        script.parent.mkdir(parents=True, exist_ok=True)
        script.write_text("// entry point\n", encoding="utf-8")
    return shim


class ResolveLaunchArgvTests(unittest.TestCase):
    """A `.cmd` in an argv means a `cmd.exe` in the process tree."""

    def test_npm_shim_is_unwrapped_to_the_node_script_it_wraps(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            argv = BUILD.resolve_launch_argv(str(write_npm_shim(root)))
            self.assertEqual(len(argv), 2)
            self.assertEqual(Path(argv[0]).name, NODE_FILENAME)
            self.assertTrue(argv[1].endswith("cli.js"), argv[1])
            self.assertTrue(Path(argv[1]).is_file())
            self.assertFalse(any(a.lower().endswith((".cmd", ".bat")) for a in argv))

    def test_a_hand_written_shim_is_left_alone_rather_than_guessed_at(self):
        with tempfile.TemporaryDirectory() as tmp:
            shim = Path(tmp) / "npm.cmd"
            shim.write_text(NPM_OWN_LAUNCHER, encoding="utf-8")
            self.assertEqual(BUILD.resolve_launch_argv(str(shim)), [str(shim)])

    def test_a_real_executable_is_returned_unchanged(self):
        self.assertEqual(
            BUILD.resolve_launch_argv("C:/tools/prince.exe"), ["C:/tools/prince.exe"]
        )
        self.assertEqual(BUILD.resolve_launch_argv("/usr/bin/weasyprint"), ["/usr/bin/weasyprint"])

    def test_a_shim_whose_script_is_absent_is_left_alone(self):
        with tempfile.TemporaryDirectory() as tmp:
            shim = write_npm_shim(Path(tmp), entry=False)
            self.assertEqual(BUILD.resolve_launch_argv(str(shim)), [str(shim)])

    def test_a_missing_shim_does_not_raise(self):
        self.assertEqual(
            BUILD.resolve_launch_argv("C:/nowhere/absent.cmd"), ["C:/nowhere/absent.cmd"]
        )


class RecordedRun:
    """Stand-in for `run_hidden` that records argv instead of spawning anything."""

    def __init__(self, fail_on: str | None = None, timeout_on: str | None = None):
        self.calls: list[list[str]] = []
        self.fail_on = fail_on
        self.timeout_on = timeout_on

    def __call__(self, command, **kwargs):
        self.calls.append([str(part) for part in command])
        joined = " ".join(self.calls[-1])
        marker = "pandoc" if "pandoc" in joined else "engine"
        if self.timeout_on == marker:
            raise subprocess.TimeoutExpired(command, kwargs.get("timeout", 0))
        if self.fail_on == marker:
            raise subprocess.CalledProcessError(1, command, output="", stderr="engine exploded")
        return subprocess.CompletedProcess(command, 0, "", "")


class PdfRenderedInTwoStepsTests(unittest.TestCase):
    """The engine runs here, not inside pandoc, and no interpreter runs at all."""

    def render(self, runner, *, entry: bool = True):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            shim = write_npm_shim(root, entry=entry)
            with mock.patch.object(BUILD, "run_hidden", runner):
                return BUILD.render_pdf_via_engine(
                    "pandoc.exe",
                    root / "psp_catalog.v1.md",
                    root / "psp_catalog.v1.pdf",
                    "pagedjs-cli",
                    str(shim),
                    metadata={"title": "Catalog"},
                )

    def test_pandoc_renders_html_and_this_process_runs_the_engine(self):
        runner = RecordedRun()
        result = self.render(runner)
        self.assertEqual(result, "ok:pdf:pandoc:pagedjs-cli")
        self.assertEqual(len(runner.calls), 2)

        html_stage, engine_stage = runner.calls
        self.assertTrue(html_stage[0].endswith("pandoc.exe"))
        self.assertTrue(html_stage[3].endswith(".html"), html_stage)
        self.assertTrue(engine_stage[-1].endswith(".pdf"), engine_stage)
        self.assertEqual(engine_stage[-2], "-o")
        self.assertTrue(engine_stage[-3].endswith(".html"), engine_stage)

    def test_pagedjs_cli_is_handed_the_wide_page_script_before_its_input(self):
        """The script marks landscape pages; the build turns them upright afterwards."""
        runner = RecordedRun()
        self.render(runner)
        engine_stage = runner.calls[1]
        at = engine_stage.index("--additional-script")
        self.assertEqual(Path(engine_stage[at + 1]).name, "pagedjs_wide_pages.js")
        self.assertTrue(Path(engine_stage[at + 1]).is_file())
        self.assertLess(at, len(engine_stage) - 3)

    def test_other_engines_are_called_as_pandoc_would_call_them(self):
        self.assertEqual(BUILD.pdf_engine_options("prince"), [])
        self.assertEqual(BUILD.pdf_engine_options("weasyprint"), [])

    def test_pandoc_is_no_longer_asked_to_spawn_the_engine(self):
        runner = RecordedRun()
        self.render(runner)
        self.assertNotIn(
            "--pdf-engine", " ".join(arg for call in runner.calls for arg in call)
        )

    def test_no_command_interpreter_is_in_either_argv(self):
        runner = RecordedRun()
        self.render(runner)
        for call in runner.calls:
            for arg in call:
                self.assertFalse(
                    arg.lower().endswith((".cmd", ".bat")),
                    f"a batch shim in argv starts cmd.exe: {arg}",
                )
        self.assertEqual(Path(runner.calls[1][0]).name, NODE_FILENAME)

    def test_an_unrecognised_shim_still_renders(self):
        runner = RecordedRun()
        self.assertEqual(self.render(runner, entry=False), "ok:pdf:pandoc:pagedjs-cli")
        self.assertTrue(runner.calls[1][0].endswith(".cmd"))

    def test_the_html_the_engine_paginates_is_the_html_export(self):
        runner = RecordedRun()
        self.render(runner)
        html_stage = runner.calls[0]
        shared = BUILD.branded_html_command(
            "pandoc.exe", Path("psp_catalog.v1.md"), Path("out.html")
        )
        for flag in shared[4:]:
            self.assertIn(flag, html_stage)
        self.assertIn("--embed-resources", html_stage)
        self.assertIn("--metadata", html_stage)
        self.assertIn("title=Catalog", html_stage)

    def test_a_failing_engine_names_the_stage_that_failed(self):
        result = self.render(RecordedRun(fail_on="engine"))
        self.assertTrue(result.startswith("error:pdf:pandoc:pagedjs-cli:engine:"), result)
        self.assertEqual(BUILD.classify_export_result(result)["status"], "error")

    def test_a_failing_html_stage_names_the_stage_that_failed(self):
        result = self.render(RecordedRun(fail_on="pandoc"))
        self.assertTrue(result.startswith("error:pdf:pandoc:pagedjs-cli:html:"), result)

    def test_a_timeout_names_the_stage_that_hung(self):
        self.assertEqual(self.render(RecordedRun(timeout_on="engine")), "error:pdf:timeout:engine")
        self.assertEqual(self.render(RecordedRun(timeout_on="pandoc")), "error:pdf:timeout:html")

    def test_an_absent_engine_still_reports_a_named_cause(self):
        with mock.patch.object(BUILD.shutil, "which", return_value="pandoc.exe"), mock.patch.object(
            BUILD, "resolve_pdf_engine", return_value=("pagedjs-cli", None)
        ), tempfile.TemporaryDirectory() as tmp:
            result = BUILD.branded_pandoc_export(
                Path(tmp) / "doc.md", Path(tmp) / "out" / "doc.pdf", "pdf"
            )
        self.assertEqual(result, "skip:pdf:no-engine:pagedjs-cli")
        self.assertEqual(BUILD.classify_export_result(result)["status"], "skip")


if __name__ == "__main__":
    unittest.main()
