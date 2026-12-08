"""Tests for the one-invocation diagram renderer and verification cycle.

Two things are pinned here. The first is that the diagram renderer stays one
process: the reason it exists is that rendering ten diagrams used to cost twenty
`node` launches and twenty visible terminal windows, and a change that quietly
reintroduces a launch per diagram would undo that without failing anything else.
The second is that the verification report cannot mislead -- a phase that was
skipped has to say so, and the exit code has to name the cause.

Nothing here launches a browser or builds a document; the seams are mocked, so
these hold on a machine with neither node nor pandoc installed.
"""

import argparse
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[3]


def load(module_name: str, relative_path: str):
    """Import a script that lives outside the installed package."""
    for extra in (
        str(REPO_ROOT),
        str(REPO_ROOT / "scripts"),
        str(REPO_ROOT / "scripts/tools"),
    ):
        if extra not in sys.path:
            sys.path.insert(0, extra)
    if module_name in sys.modules:
        return sys.modules[module_name]
    spec = importlib.util.spec_from_file_location(module_name, REPO_ROOT / relative_path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


RENDER = load("_render_mermaid_under_test", "scripts/tools/render_mermaid.py")
VERIFY = load("_verify_under_test", "scripts/verify.py")
PDFCHECK = load("_check_pdf_quality_under_test", "scripts/tools/check_pdf_quality.py")

ARCHITECTURE_SAMPLE = """# Title

## 2. System Context

```mermaid
flowchart TD
  A[One] --> B[Two]
```

## 3. The Canonical Model

```mermaid
classDiagram
  class Model
```
"""


def namespace(**overrides) -> argparse.Namespace:
    defaults = dict(
        skip_build=False,
        skip_diagrams=False,
        skip_tests=False,
        skip=None,
        only=None,
        force_diagrams=False,
        strict_exports=False,
        build_timeout=900,
        fail_fast=False,
        verbose=False,
    )
    defaults.update(overrides)
    return argparse.Namespace(**defaults)


class DiagramNamingTests(unittest.TestCase):
    """The output filenames are referenced by documents, so they are contract."""

    def collect(self, out_dir: Path, source_text: str = ARCHITECTURE_SAMPLE):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "architecture.md"
            source.write_text(source_text, encoding="utf-8")
            return RENDER.collect_diagrams(((source, "diagram"),), out_dir)

    def test_output_names_are_the_documented_ones(self):
        diagrams = self.collect(Path("out"))
        self.assertEqual(
            [d.output.name for d in diagrams],
            ["diagram_01_2_system_context.png", "diagram_02_3_the_canonical_model.png"],
        )

    def test_class_diagrams_get_the_smaller_font_config(self):
        diagrams = self.collect(Path("out"))
        self.assertEqual(diagrams[0].config, RENDER.CONFIG)
        self.assertEqual(diagrams[1].config, RENDER.CLASS_CONFIG)
        self.assertTrue(diagrams[1].is_class_diagram)

    def test_a_source_that_is_not_there_is_named(self):
        with self.assertRaises(RENDER.DiagramRenderError) as raised:
            RENDER.collect_diagrams(((Path("docs/absent.md"), "diagram"),), Path("out"))
        self.assertIn("absent.md", str(raised.exception))


class DiagramFreshnessTests(unittest.TestCase):
    """Skipping work is only acceptable if it cannot skip needed work."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = Path(self.tmp.name) / "diagrams"
        source = Path(self.tmp.name) / "architecture.md"
        source.write_text(ARCHITECTURE_SAMPLE, encoding="utf-8")
        self.source = source
        self.diagrams = RENDER.collect_diagrams(((source, "diagram"),), self.out)
        self.addCleanup(self.tmp.cleanup)

    def mark_rendered(self, diagrams=None):
        diagrams = diagrams or self.diagrams
        self.out.mkdir(parents=True, exist_ok=True)
        for diagram in diagrams:
            diagram.output.write_bytes(b"png")
        (self.out / RENDER.STAMP_NAME).write_text(
            json.dumps({"fingerprint": RENDER.fingerprint(diagrams)}), encoding="utf-8"
        )

    def test_missing_images_are_not_up_to_date(self):
        up_to_date, reason = RENDER.is_up_to_date(self.diagrams, self.out)
        self.assertFalse(up_to_date)
        self.assertIn("missing", reason)

    def test_images_without_a_stamp_are_not_up_to_date(self):
        self.out.mkdir(parents=True, exist_ok=True)
        for diagram in self.diagrams:
            diagram.output.write_bytes(b"png")
        up_to_date, reason = RENDER.is_up_to_date(self.diagrams, self.out)
        self.assertFalse(up_to_date)
        self.assertIn("stamp", reason)

    def test_an_edited_diagram_is_not_up_to_date(self):
        self.mark_rendered()
        self.source.write_text(
            ARCHITECTURE_SAMPLE.replace("A[One]", "A[Something else]"), encoding="utf-8"
        )
        edited = RENDER.collect_diagrams(((self.source, "diagram"),), self.out)
        up_to_date, reason = RENDER.is_up_to_date(edited, self.out)
        self.assertFalse(up_to_date)
        self.assertIn("changed", reason)

    def test_unchanged_sources_with_images_are_up_to_date(self):
        self.mark_rendered()
        up_to_date, reason = RENDER.is_up_to_date(self.diagrams, self.out)
        self.assertTrue(up_to_date)
        self.assertIn("match", reason)


class OneProcessPerRenderTests(unittest.TestCase):
    """The whole point: many diagrams, one process, one browser."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = Path(self.tmp.name) / "diagrams"
        source = Path(self.tmp.name) / "architecture.md"
        source.write_text(ARCHITECTURE_SAMPLE, encoding="utf-8")
        self.diagrams = RENDER.collect_diagrams(((source, "diagram"),), self.out)
        self.addCleanup(self.tmp.cleanup)

    def render(self, payload=None, returncode=0):
        payload = payload or {
            "ok": True,
            "browserLaunches": 1,
            "renders": 4,
            "results": [
                {
                    "name": diagram.name,
                    "output": str(diagram.output),
                    "ok": True,
                    "natural": [1100, 800],
                    "scale": 2.0,
                    "final": [2200, 1600],
                }
                for diagram in self.diagrams
            ],
        }
        completed = mock.Mock(returncode=returncode, stdout=json.dumps(payload), stderr="")
        with mock.patch.object(
            RENDER, "find_mermaid_install", return_value=Path("C:/install")
        ), mock.patch.object(
            RENDER, "find_executable", return_value="C:/node/node.exe"
        ), mock.patch.object(
            RENDER, "run_hidden", return_value=completed
        ) as run:
            report = RENDER.render_diagrams(self.diagrams, out_dir=self.out)
        return report, run

    def test_every_diagram_is_rendered_by_a_single_node_process(self):
        report, run = self.render()
        self.assertEqual(run.call_count, 1)
        self.assertEqual(report.node_processes, 1)
        self.assertEqual(report.browser_launches, 1)
        self.assertTrue(report.ok)

    def test_the_diagrams_are_handed_over_in_one_spec_not_on_the_command_line(self):
        _report, run = self.render()
        command = run.call_args.args[0]
        self.assertEqual(command[1], str(RENDER.RENDERER))
        self.assertEqual(len(command), 3)
        for diagram in self.diagrams:
            self.assertNotIn(diagram.source, command)

    def test_a_successful_render_records_a_stamp_so_the_next_run_can_skip(self):
        self.render()
        stamp = json.loads((self.out / RENDER.STAMP_NAME).read_text(encoding="utf-8"))
        self.assertEqual(stamp["fingerprint"], RENDER.fingerprint(self.diagrams))
        self.assertEqual(stamp["target_width"], RENDER.TARGET_WIDTH)

    def test_a_failed_render_records_no_stamp(self):
        report, _run = self.render(
            payload={"ok": False, "results": [{"name": "x", "ok": False, "error": "boom"}]},
            returncode=1,
        )
        self.assertFalse(report.ok)
        self.assertFalse((self.out / RENDER.STAMP_NAME).exists())
        self.assertIn("boom", "\n".join(report.lines()))

    def test_the_browser_is_not_the_console_allocating_headless_shell(self):
        """mermaid-cli defaults to `headless: "shell"`, which opens a terminal."""
        options = RENDER.launch_options()
        self.assertIs(options["headless"], True)
        self.assertNotEqual(options["headless"], "shell")

    def test_a_missing_install_says_what_to_install(self):
        with mock.patch.dict("os.environ", {"DOCS_STUDIO_MERMAID_ROOT": "C:/nowhere"}, clear=False), \
             mock.patch.object(Path, "is_file", return_value=False):
            with self.assertRaises(RENDER.DiagramRenderError) as raised:
                RENDER.find_mermaid_install()
        message = str(raised.exception)
        self.assertIn("mermaid-cli", message)
        self.assertIn("npm", message)
        # Against the constant rather than a literal command, so that changing
        # the recommended install does not silently stop the error from carrying
        # one. It used to read "npm install"; the repository now declares its
        # Node tooling in package.json, and `npm ci` is what honours the lock.
        self.assertIn(RENDER.MERMAID_INSTALL_HINT, message)


class MermaidParseCheckTests(unittest.TestCase):
    def blocks(self, text: str):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "doc.md"
            path.write_text(text, encoding="utf-8")
            return VERIFY.mermaid_blocks(path)

    def test_well_formed_blocks_have_no_problems(self):
        blocks, problems = self.blocks(ARCHITECTURE_SAMPLE)
        self.assertEqual(len(blocks), 2)
        self.assertEqual(problems, [])

    def test_an_unclosed_fence_is_reported(self):
        _blocks, problems = self.blocks("```mermaid\nflowchart TD\n  A --> B\n")
        self.assertIn("fence never closed", problems[0])

    def test_an_unknown_diagram_type_is_reported(self):
        _blocks, problems = self.blocks("```mermaid\nflowcart TD\n  A --> B\n```\n")
        self.assertIn("unknown diagram type", problems[0])

    def test_a_tab_is_reported_because_mermaid_rejects_it(self):
        _blocks, problems = self.blocks("```mermaid\nflowchart TD\n\tA --> B\n```\n")
        self.assertIn("tab", problems[0])

    def test_an_empty_block_is_reported(self):
        _blocks, problems = self.blocks("```mermaid\n\n```\n")
        self.assertIn("empty diagram", problems[0])


class LinkCheckTests(unittest.TestCase):
    def run_phase(self, files, composed=()):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            written = []
            for name, text in files.items():
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text, encoding="utf-8")
                if name.endswith(".md"):
                    written.append(path)
            with mock.patch.object(VERIFY, "markdown_files", return_value=written), \
                 mock.patch.object(
                     VERIFY, "composed_roots", return_value=[root / c for c in composed]
                 ):
                return VERIFY.phase_links(namespace())

    def test_a_link_to_nothing_fails(self):
        result = self.run_phase({"a.md": "See [the plan](plan.md)."})
        self.assertEqual(result.status, VERIFY.STATUS_FAILED)
        self.assertIn("plan.md", result.details[0])

    def test_a_link_that_resolves_passes(self):
        result = self.run_phase({"a.md": "See [b](b.md).", "b.md": "# B"})
        self.assertEqual(result.status, VERIFY.STATUS_OK)

    def test_an_external_url_is_not_fetched(self):
        result = self.run_phase({"a.md": "See [docs](https://example.invalid/x)."})
        self.assertEqual(result.status, VERIFY.STATUS_OK)
        self.assertIn("0 internal link(s)", result.summary)

    def test_a_link_inside_a_fenced_block_is_a_code_sample_not_a_link(self):
        result = self.run_phase({"a.md": "```\n[x](missing.md)\n```\n"})
        self.assertEqual(result.status, VERIFY.STATUS_OK)

    def test_composable_fragments_are_excluded_and_the_report_says_so(self):
        result = self.run_phase(
            {"a.md": "# A", "fragments/f.md": "[cat](../catalog.csv)"},
            composed=("fragments",),
        )
        self.assertEqual(result.status, VERIFY.STATUS_OK)
        self.assertIn("1 composable fragment(s) excluded", result.summary)

    def test_an_unresolved_anchor_is_reported_without_failing(self):
        result = self.run_phase({"a.md": "See [b](b.md#nowhere).", "b.md": "# B"})
        self.assertEqual(result.status, VERIFY.STATUS_OK)
        self.assertIn("anchor(s) unresolved", result.summary)

    def test_a_resolvable_anchor_is_not_reported(self):
        result = self.run_phase(
            {"a.md": "See [b](b.md#the-heading).", "b.md": "# The Heading"}
        )
        self.assertNotIn("unresolved", result.summary)


class ExitCodeTests(unittest.TestCase):
    """The codes have to be distinct enough for a pipeline to branch on."""

    def result(self, name, status, exit_code=None):
        return VERIFY.PhaseResult(name=name, status=status, exit_code=exit_code)

    def test_everything_passing_is_zero(self):
        results = [self.result("tests", VERIFY.STATUS_OK)]
        self.assertEqual(VERIFY.exit_code_for(results), VERIFY.EXIT_OK)

    def test_a_failing_phase_is_one(self):
        results = [self.result("tests", VERIFY.STATUS_FAILED)]
        self.assertEqual(VERIFY.exit_code_for(results), VERIFY.EXIT_FAILED)

    def test_the_quality_gate_keeps_its_own_code(self):
        results = [self.result("build", VERIFY.STATUS_FAILED, exit_code=2)]
        self.assertEqual(VERIFY.exit_code_for(results), VERIFY.EXIT_QUALITY_GATE)

    def test_a_downgraded_export_keeps_its_own_code(self):
        results = [self.result("build", VERIFY.STATUS_FAILED, exit_code=3)]
        self.assertEqual(VERIFY.exit_code_for(results), VERIFY.EXIT_STRICT_EXPORTS)

    def test_the_build_code_wins_over_a_generic_failure(self):
        results = [
            self.result("links", VERIFY.STATUS_FAILED),
            self.result("build", VERIFY.STATUS_FAILED, exit_code=3),
        ]
        self.assertEqual(VERIFY.exit_code_for(results), VERIFY.EXIT_STRICT_EXPORTS)

    def test_a_phase_that_could_not_run_is_distinct_from_one_that_failed(self):
        results = [self.result("diagrams", VERIFY.STATUS_UNAVAILABLE)]
        self.assertEqual(VERIFY.exit_code_for(results), VERIFY.EXIT_UNAVAILABLE)

    def test_a_pinned_engine_refusal_is_reported_as_itself(self):
        """The build's most specific refusal used to arrive as a generic failure.

        The build exits 4 when the PDF was not rendered by the pinned engine --
        the one thing governance approved the published appearance against. It was
        not in the map, so it fell through to exit 1 and the reader was sent
        looking for a broken phase instead of a wrong renderer.
        """
        results = [self.result("build", VERIFY.STATUS_FAILED, exit_code=4)]
        self.assertEqual(VERIFY.exit_code_for(results), VERIFY.EXIT_TOOLCHAIN_DRIFT)

    def test_the_build_code_four_is_not_read_as_a_phase_that_could_not_run(self):
        """The collision that forced a mapping rather than a shared number."""
        self.assertEqual(VERIFY.BUILD_EXIT_CODES[4], VERIFY.EXIT_TOOLCHAIN_DRIFT)
        self.assertNotEqual(VERIFY.EXIT_TOOLCHAIN_DRIFT, VERIFY.EXIT_UNAVAILABLE)

    def test_every_build_exit_code_this_script_maps_also_explains_itself(self):
        """A code with no sentence beside it is a code somebody has to look up."""
        self.assertEqual(
            sorted(VERIFY.BUILD_EXIT_CODES), sorted(VERIFY.BUILD_EXIT_SUMMARIES)
        )
        for code, sentence in sorted(VERIFY.BUILD_EXIT_SUMMARIES.items()):
            with self.subTest(build_exit_code=code):
                self.assertTrue(sentence.strip())

    def test_the_documented_exit_codes_are_the_ones_the_script_uses(self):
        """The docstring is what a reader and the shell-usage rule quote."""
        for code in (
            VERIFY.EXIT_OK,
            VERIFY.EXIT_FAILED,
            VERIFY.EXIT_QUALITY_GATE,
            VERIFY.EXIT_STRICT_EXPORTS,
            VERIFY.EXIT_UNAVAILABLE,
            VERIFY.EXIT_TOOLCHAIN_DRIFT,
        ):
            with self.subTest(exit_code=code):
                self.assertRegex(VERIFY.__doc__, rf"\n\s+{code}\s+\S")

    def test_a_skip_is_not_a_failure(self):
        results = [self.result("diagrams", VERIFY.STATUS_SKIPPED)]
        self.assertEqual(VERIFY.exit_code_for(results), VERIFY.EXIT_OK)


class PhaseSelectionTests(unittest.TestCase):
    def test_the_default_is_the_whole_cycle(self):
        self.assertEqual(VERIFY.selected_phases(namespace()), list(VERIFY.PHASE_NAMES))

    def test_skipping_the_build_also_skips_the_check_that_reads_its_output(self):
        phases = VERIFY.selected_phases(namespace(skip_build=True))
        self.assertNotIn("build", phases)
        self.assertNotIn("pdf", phases)
        self.assertIn("tests", phases)

    def test_only_runs_just_what_was_named(self):
        self.assertEqual(VERIFY.selected_phases(namespace(only=["tests"])), ["tests"])

    def test_skip_is_repeatable(self):
        phases = VERIFY.selected_phases(namespace(skip=["tests", "links"]))
        self.assertNotIn("tests", phases)
        self.assertNotIn("links", phases)


class ReportTests(unittest.TestCase):
    """A report that hides what it left out is worse than no report."""

    def test_a_phase_excluded_by_a_flag_is_named_as_not_run(self):
        results = [VERIFY.PhaseResult(name="tests", status=VERIFY.STATUS_OK, summary="ok")]
        report = "\n".join(
            VERIFY.render_report(results, requested=["tests"], seconds=1.0)
        )
        self.assertIn("not run", report)
        self.assertIn("build", report)
        self.assertIn("VERIFIED (partial)", report)
        self.assertIn("were not verified", report)

    def test_a_skipped_phase_reports_partial_rather_than_verified(self):
        results = [
            VERIFY.PhaseResult(name=name, status=VERIFY.STATUS_OK, summary="ok")
            for name in VERIFY.PHASE_NAMES
            if name != "diagrams"
        ]
        results.insert(
            3,
            VERIFY.PhaseResult(
                name="diagrams", status=VERIFY.STATUS_SKIPPED, summary="nothing changed"
            ),
        )
        report = "\n".join(
            VERIFY.render_report(results, requested=VERIFY.PHASE_NAMES, seconds=1.0)
        )
        self.assertIn("VERIFIED (partial)", report)
        self.assertIn("nothing changed", report)

    def test_a_full_pass_is_reported_without_qualification(self):
        results = [
            VERIFY.PhaseResult(name=name, status=VERIFY.STATUS_OK, summary="ok")
            for name in VERIFY.PHASE_NAMES
        ]
        report = "\n".join(
            VERIFY.render_report(results, requested=VERIFY.PHASE_NAMES, seconds=1.0)
        )
        self.assertIn("VERIFIED.", report)
        self.assertNotIn("partial", report)

    def test_failure_detail_is_inline_so_no_follow_up_probe_is_needed(self):
        results = [
            VERIFY.PhaseResult(
                name="tests",
                status=VERIFY.STATUS_FAILED,
                summary="1 failed",
                details=["assert 1 == 2 in test_thing"],
            )
        ]
        report = "\n".join(
            VERIFY.render_report(results, requested=VERIFY.PHASE_NAMES, seconds=1.0)
        )
        self.assertIn("assert 1 == 2 in test_thing", report)
        self.assertIn("NOT VERIFIED", report)

    def test_passing_evidence_is_shown_only_when_asked_for(self):
        results = [
            VERIFY.PhaseResult(
                name="pdf",
                status=VERIFY.STATUS_OK,
                summary="4 PDFs",
                details=["psp_catalog.v1.pdf 47 pages"],
            )
        ]
        quiet = "\n".join(VERIFY.render_report(results, requested=["pdf"], seconds=1.0))
        loud = "\n".join(
            VERIFY.render_report(results, requested=["pdf"], seconds=1.0, verbose=True)
        )
        self.assertNotIn("47 pages", quiet)
        self.assertIn("47 pages", loud)


class PdfMarkerTests(unittest.TestCase):
    """Branding presence must survive a change of PDF text extractor.

    These exist because upgrading pypdf 6.9 -> 6.16 broke the CONFIDENTIAL check
    on three of four documents without a single byte of any document changing:
    the new extractor reads the letter-spaced footer back as `CO N F I D E N T I
    A L`. Nothing was wrong with the PDFs, and nothing should have failed. There
    was no test over this matching at all, which is why the regression could only
    be found by rendering documents and looking.
    """

    def test_a_plain_marker_is_found(self):
        self.assertTrue(PDFCHECK.contains_marker("<YOUR_ORG> | Enterprise", "<YOUR_ORG>"))

    def test_a_letter_spaced_marker_is_found(self):
        extracted = "3 of 3 CO N F I D E N T I A L\n5. Verification and Evidence"
        self.assertTrue(PDFCHECK.contains_marker(extracted, "CONFIDENTIAL"))

    def test_a_marker_broken_over_a_line_is_found(self):
        self.assertTrue(PDFCHECK.contains_marker("Table of\nContents", "Table of Contents"))

    def test_a_marker_that_is_genuinely_absent_still_fails(self):
        extracted = "3 of 3\n5. Verification and Evidence\nInternal use only"
        self.assertFalse(PDFCHECK.contains_marker(extracted, "CONFIDENTIAL"))

    def test_a_partial_marker_is_not_accepted(self):
        self.assertFalse(PDFCHECK.contains_marker("CONFIDENT I A", "CONFIDENTIAL"))

    def test_the_classification_footer_is_still_a_required_marker(self):
        # Guards the fix above from turning into the other fix: making the
        # matcher whitespace-insensitive is not the same as dropping the check.
        self.assertIn("CONFIDENTIAL", PDFCHECK.DEFAULT_MARKERS)
        self.assertIn(PDFCHECK.DEFAULT_BRAND_MARKER, PDFCHECK.DEFAULT_MARKERS)
        self.assertIn("Table of Contents", PDFCHECK.DEFAULT_MARKERS)


if __name__ == "__main__":
    unittest.main()
