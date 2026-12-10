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
import contextlib
import importlib.util
import io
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

# The real question to the browser, kept for the tests that ask it.
REAL_ASK_BROWSER = PDFCHECK._ask_browser
_NO_BROWSER: list = []


def setUpModule():
    # No test here opens a browser unless it says so. Without one the PDF check
    # looks for every table cell, which is what the tests written before it
    # expect; verify.py imports the check under its own name, so patch both.
    import check_pdf_quality

    for module in (PDFCHECK, check_pdf_quality):
        patcher = mock.patch.object(module, "_ask_browser", return_value=None)
        patcher.start()
        _NO_BROWSER.append(patcher)


def tearDownModule():
    while _NO_BROWSER:
        _NO_BROWSER.pop().stop()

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


EVIDENCE_TABLE = """<html><body>
<p>Prose before the table names Claim too.</p>
<table>
<colgroup><col style="width: 50%" /><col style="width: 50%" /></colgroup>
<thead><tr><th>Artifact</th><th>What it must show</th></tr></thead>
<tbody>
<tr><td>Claim</td><td>Section 8 completed: tier and owners,
health endpoints, SLOs and the error budget policy.</td></tr>
<tr><td>Grant</td><td>Signed grant bound to the claim&rsquo;s hash</td></tr>
<tr><td>Runbook</td><td>Rollback; dependencies, rate limits, known sharp edges and the first
15 minutes</td></tr>
</tbody>
</table>
<script>var notACell = "<td>script</td>";</script>
</body></html>"""

# What pypdf extracts from a healthy render of EVIDENCE_TABLE: the header row in
# capitals (export.css sets `text-transform: uppercase` on it), each cell's text
# wrapped onto lines of its own, and the running header and footer around it.
EVIDENCE_PAGE = (
    "<YOUR_ORG> | Enterprise Architecture\n"
    "Prose before the table names Claim too.\n"
    "ARTIFACT WHAT IT MUST SHOW\n"
    "Claim Section 8 completed: tier and\nowners, health endpoints, SLOs and\n"
    "the error budget policy.\n"
    "Grant Signed grant bound to the\nclaim’s hash\n"
    "Runbook Rollback; dependencies, rate\nlimits, known sharp edges and the\n"
    "first 15 minutes\n"
    "2 of 3 CO N F I D E N T I A L"
)


class TableCellExtractionTests(unittest.TestCase):
    """The cells are read from the HTML export, the PDF's own source text."""

    def test_every_header_and_body_cell_is_read_in_document_order(self):
        self.assertEqual(
            PDFCHECK.table_cells(EVIDENCE_TABLE),
            [
                "Artifact",
                "What it must show",
                "Claim",
                "Section 8 completed: tier and owners, health endpoints, SLOs and the error budget policy.",
                "Grant",
                "Signed grant bound to the claim’s hash",
                "Runbook",
                "Rollback; dependencies, rate limits, known sharp edges and the first 15 minutes",
            ],
        )

    def test_markup_inside_a_cell_is_part_of_its_text(self):
        html = "<table><tr><td><code>.architecture/grants/&lt;grant-id&gt;.yaml</code> (<em>signed</em>)</td></tr></table>"
        self.assertEqual(PDFCHECK.table_cells(html), [".architecture/grants/<grant-id>.yaml (signed)"])

    def test_an_empty_cell_is_not_a_cell_to_look_for(self):
        self.assertEqual(PDFCHECK.table_cells("<table><tr><td> </td><td>x</td></tr></table>"), ["x"])

    def test_a_nested_table_cell_is_read_on_its_own(self):
        html = "<table><tr><td>outer <table><tr><td>inner</td></tr></table> tail</td></tr></table>"
        self.assertEqual(PDFCHECK.table_cells(html), ["outer tail", "inner"])

    def test_the_html_export_beside_a_pdf_is_the_one_the_build_writes(self):
        self.assertEqual(
            PDFCHECK.html_export_for(Path("docs/PAT-008_operational_resilience.v1.pdf")),
            Path("docs/PAT-008_operational_resilience.v1.export.html"),
        )


class TableCellPresenceTests(unittest.TestCase):
    """paged.js 0.4.3 drops table rows and lines at page breaks, silently.

    Every other check passes on such a PDF: the brand, the contents, the footer
    and the page count are all there. Only comparing the cells of the HTML the
    PDF was printed from with the PDF's text shows that a row is gone.
    """

    def check(self, pages, html=EVIDENCE_TABLE):
        return PDFCHECK.check_table_cells(PDFCHECK.table_cells(html), pages)

    def test_a_healthy_render_has_every_cell(self):
        result = self.check(["cover", EVIDENCE_PAGE])
        self.assertEqual(result["cells"], 8)
        self.assertEqual(result["missing"], [])
        self.assertEqual(result["split"], [])

    def test_a_dropped_row_is_named(self):
        page = EVIDENCE_PAGE.replace("Grant Signed grant bound to the\nclaim’s hash\n", "")
        result = self.check([page])
        self.assertEqual(result["missing"], ["Grant", "Signed grant bound to the claim’s hash"])

    def test_a_dropped_row_is_found_even_when_its_first_cell_appears_elsewhere(self):
        # "Claim" is also in the prose, so the row's name alone proves nothing;
        # the description cell is what goes missing with it.
        page = EVIDENCE_PAGE.replace(
            "Claim Section 8 completed: tier and\nowners, health endpoints, SLOs and\n"
            "the error budget policy.\n",
            "",
        )
        result = self.check([page])
        self.assertEqual(
            result["missing"],
            ["Section 8 completed: tier and owners, health endpoints, SLOs and the error budget policy."],
        )

    def test_a_cell_that_lost_one_line_is_named(self):
        page = EVIDENCE_PAGE.replace("first 15 minutes\n", "")
        result = self.check([page])
        self.assertEqual(
            result["missing"],
            ["Rollback; dependencies, rate limits, known sharp edges and the first 15 minutes"],
        )

    def test_a_row_split_over_a_page_break_is_present_and_reported_as_split(self):
        first, second = EVIDENCE_PAGE.split("known sharp edges and the\n")
        result = self.check([first + "known sharp edges and the\n3 of 4 CONFIDENTIAL", "<YOUR_ORG>\n" + second])
        self.assertEqual(result["missing"], [])
        self.assertEqual(
            result["split"],
            ["Rollback; dependencies, rate limits, known sharp edges and the first 15 minutes"],
        )

    def test_a_split_row_that_lost_the_line_at_the_break_is_missing(self):
        first, second = EVIDENCE_PAGE.split("limits, known sharp edges and the\n")
        result = self.check([first, second])
        self.assertEqual(
            result["missing"],
            ["Rollback; dependencies, rate limits, known sharp edges and the first 15 minutes"],
        )

    def test_the_halves_of_a_split_cell_must_be_on_consecutive_pages(self):
        first, second = EVIDENCE_PAGE.split("known sharp edges and the\n")
        result = self.check([first, "a page between", second])
        self.assertIn(
            "Rollback; dependencies, rate limits, known sharp edges and the first 15 minutes",
            result["missing"],
        )

    def test_a_link_target_printed_after_the_link_does_not_hide_the_cell(self):
        # export.css prints `a[href^="http"]::after { content: " (" attr(href) ")" }`.
        html = '<table><tr><td>See <a href="https://example.com/guide">the guide</a> for the steps</td></tr></table>'
        page = "See the guide (https://example.com/\nguide) for the steps"
        self.assertEqual(self.check([page], html=html)["missing"], [])

    def test_a_ligature_in_the_pdf_matches_its_letters_in_the_html(self):
        html = "<table><tr><td>Office workflow</td></tr></table>"
        self.assertEqual(self.check(["Oﬃce workflow"], html=html)["missing"], [])


def write_pdf(path: Path, pages: list) -> None:
    """A real PDF with one string per page, as pypdf will read it back."""
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    pdf = canvas.Canvas(str(path), pagesize=A4)
    for text in pages:
        y = 800
        for line in text.splitlines():
            pdf.drawString(50, y, line)
            y -= 14
        pdf.showPage()
    pdf.save()


class TableCellPhaseTests(unittest.TestCase):
    """verify.py's PDF phase fails on a lost cell and says which one."""

    def run_phase(self, page_text: str, with_html: bool = True):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        documents = Path(tmp.name)
        pdf = documents / "PAT-008_operational_resilience.v1.pdf"
        write_pdf(pdf, ["cover\nTable of Contents\nAPP-01", page_text])
        if with_html:
            PDFCHECK.html_export_for(pdf).write_text(EVIDENCE_TABLE, encoding="utf-8")
        with mock.patch.object(VERIFY, "GOVERNANCE_ROOT", documents), \
             mock.patch.object(VERIFY, "documents_dir", return_value=documents), \
             mock.patch.object(VERIFY, "brand_markers_for", return_value=PDFCHECK.DEFAULT_MARKERS):
            return VERIFY.phase_pdf(namespace())

    def test_a_pdf_with_every_cell_passes_and_says_the_cells_were_checked(self):
        result = self.run_phase(EVIDENCE_PAGE)
        self.assertEqual(result.status, VERIFY.STATUS_OK, result.details)
        self.assertIn("8 table cell(s)", result.summary)

    def test_a_pdf_that_lost_a_row_fails_and_names_the_document_and_the_cell(self):
        result = self.run_phase(
            EVIDENCE_PAGE.replace("Grant Signed grant bound to the\nclaim’s hash\n", "")
        )
        self.assertEqual(result.status, VERIFY.STATUS_FAILED)
        problems = [d for d in result.details if "table cell missing" in d]
        self.assertEqual(len(problems), 2, problems)
        for problem in problems:
            self.assertIn("PAT-008_operational_resilience.v1.pdf", problem)
        self.assertIn("'Grant'", problems[0])
        self.assertIn("Signed grant bound to the claim", problems[1])

    def test_a_pdf_without_its_html_export_fails_because_its_cells_cannot_be_checked(self):
        result = self.run_phase(EVIDENCE_PAGE, with_html=False)
        self.assertEqual(result.status, VERIFY.STATUS_FAILED)
        self.assertTrue(
            any("PAT-008_operational_resilience.v1.export.html" in d for d in result.details),
            result.details,
        )

    def test_the_standalone_check_fails_on_a_lost_cell_too(self):
        with tempfile.TemporaryDirectory() as tmp:
            documents = Path(tmp)
            pdf = documents / "PAT-008_operational_resilience.v1.pdf"
            page = EVIDENCE_PAGE.replace("Grant Signed grant bound to the\nclaim’s hash\n", "")
            write_pdf(pdf, ["cover\nTable of Contents\nAPP-01", page])
            PDFCHECK.html_export_for(pdf).write_text(EVIDENCE_TABLE, encoding="utf-8")
            printed = io.StringIO()
            with contextlib.redirect_stdout(printed):
                code = PDFCHECK.main([str(documents)])
        self.assertEqual(code, 1)
        self.assertIn("Signed grant bound to the claim", printed.getvalue())


# A highlighted YAML block and a plain one, as pandoc writes them into the HTML
# export.
CODE_EXPORT = """<html><body>
<p>Machine-readable checks</p>
<div class="sourceCode" id="cb1"><pre class="sourceCode yaml"><code class="sourceCode yaml"><span id="cb1-1"><a href="#cb1-1" aria-hidden="true" tabindex="-1"></a><span class="fu">checks</span><span class="kw">:</span></span>
<span id="cb1-2"><a href="#cb1-2" aria-hidden="true" tabindex="-1"></a><span class="at">  </span><span class="kw">-</span><span class="at"> </span><span class="fu">id</span><span class="kw">:</span><span class="at"> PAT-006.C03</span></span>
<span id="cb1-3"><a href="#cb1-3" aria-hidden="true" tabindex="-1"></a><span class="at">    </span><span class="fu">title</span><span class="kw">:</span><span class="at"> Regulated data has a DPA and data return and deletion terms</span></span>
<span id="cb1-4"><a href="#cb1-4" aria-hidden="true" tabindex="-1"></a><span class="at">  </span><span class="kw">-</span><span class="at"> </span><span class="fu">id</span><span class="kw">:</span><span class="at"> PAT-006.C04</span></span>
<span id="cb1-5"><a href="#cb1-5" aria-hidden="true" tabindex="-1"></a><span class="at">    </span><span class="fu">title</span><span class="kw">:</span><span class="at"> Security terms are attested as executed</span></span></code></pre></div>
<pre><code>VENDOR RISK ASSESSMENT CHECKLIST

Vendor Name:       ____________________</code></pre>
</body></html>"""

# What pypdf extracts from a page holding CODE_EXPORT: the running header and
# footer first, indentation gone, a long line wrapped.
CODE_PAGE = (
    "<YOUR_ORG> | Enterprise Architecture\n"
    "9 of 16 CONFIDENTIAL\n"
    "Machine-readable checks\n"
    "checks:\n"
    "-id: PAT-006.C03\n"
    "title: Regulated data has a DPA and data return\n"
    "and deletion terms\n"
    "-id: PAT-006.C04\n"
    "title: Security terms are attested as executed\n"
    "VENDOR RISK ASSESSMENT CHECKLIST\n"
    "Vendor Name:       ____________________\n"
)


class CodeLineExtractionTests(unittest.TestCase):
    """The code lines are read from the HTML export, like the table cells."""

    def test_every_non_blank_line_of_every_code_block_is_read_in_order(self):
        self.assertEqual(
            PDFCHECK.code_lines(CODE_EXPORT),
            [
                "checks:",
                "- id: PAT-006.C03",
                "title: Regulated data has a DPA and data return and deletion terms",
                "- id: PAT-006.C04",
                "title: Security terms are attested as executed",
                "VENDOR RISK ASSESSMENT CHECKLIST",
                "Vendor Name: ____________________",
            ],
        )

    def test_a_code_line_is_read_as_the_characters_it_prints(self):
        html = "<pre><code>path: .architecture/grants/&lt;grant-id&gt;.yaml</code></pre>"
        self.assertEqual(PDFCHECK.code_lines(html), ["path: .architecture/grants/<grant-id>.yaml"])

    def test_text_outside_code_blocks_is_not_a_code_line(self):
        self.assertEqual(PDFCHECK.code_lines("<p>prose</p><code>inline</code>"), [])


class CodeLinePresenceTests(unittest.TestCase):
    """A code block taller than a page lost its lower part from the PDF.

    Chromium does not split a box that scrolls (`overflow-x: auto` on `pre`)
    across pages, so paged.js left a blank page and then put the whole block on
    the next one, cut off at its bottom edge.
    """

    def check(self, pages):
        return PDFCHECK.check_code_lines(PDFCHECK.code_lines(CODE_EXPORT), pages)

    def test_a_healthy_render_has_every_line(self):
        result = self.check(["cover", CODE_PAGE])
        self.assertEqual(result["lines"], 7)
        self.assertEqual(result["missing"], [])

    def test_the_lines_cut_off_at_the_bottom_of_the_page_are_named(self):
        page = CODE_PAGE.split("-id: PAT-006.C04\n")[0]
        result = self.check([page])
        self.assertEqual(
            result["missing"],
            [
                "- id: PAT-006.C04",
                "title: Security terms are attested as executed",
                "VENDOR RISK ASSESSMENT CHECKLIST",
                "Vendor Name: ____________________",
            ],
        )

    def test_a_block_that_runs_over_a_page_break_is_all_there(self):
        first, second = CODE_PAGE.split("-id: PAT-006.C04\n")
        pages = [first, "<YOUR_ORG> | Enterprise Architecture\n10 of 16 CONFIDENTIAL\n-id: PAT-006.C04\n" + second]
        result = self.check(pages)
        self.assertEqual(result["missing"], [])
        self.assertEqual(result["joined"], [])

    def test_a_wrapped_line_split_over_a_page_break_is_there(self):
        first, second = CODE_PAGE.split("and deletion terms\n")
        pages = [first, "<YOUR_ORG> | Enterprise Architecture\n10 of 16 CONFIDENTIAL\nand deletion terms\n" + second]
        result = self.check(pages)
        self.assertEqual(result["missing"], [])
        self.assertEqual(result["joined"], [])

    def test_a_healthy_render_runs_no_lines_together(self):
        self.assertEqual(self.check(["cover", CODE_PAGE])["joined"], [])

    def test_lines_that_lost_their_line_breaks_on_the_next_page_are_named(self):
        # paged.js carried a highlighted block onto the next page without the
        # newlines between its lines, which then ran on as one paragraph.
        first = CODE_PAGE.split("title: Regulated")[0]
        second = (
            "<YOUR_ORG> | Enterprise Architecture\n10 of 16 CONFIDENTIAL\n"
            "title: Regulated data has a DPA and data return and deletion terms -id:\n"
            "PAT-006.C04 title: Security terms are attested as executed\n"
            "VENDOR RISK ASSESSMENT CHECKLIST\n"
            "Vendor Name:       ____________________\n"
        )
        result = self.check([first, second])
        self.assertEqual(result["missing"], [])
        self.assertEqual(result["joined"], ["- id: PAT-006.C04", "title: Security terms are attested as executed"])


class RepeatedTextTests(unittest.TestCase):
    """paged.js printed a code block twice when it could not place it.

    A heading that keeps with what follows it (`break-after: avoid`) and a code
    block that must not break, together a little taller than the page: paged.js
    found no way to make progress, kept both on the page and then laid the block
    out again on the next one.
    """

    def test_a_code_block_printed_twice_is_named(self):
        pages = [CODE_PAGE, CODE_PAGE.replace("9 of 16", "10 of 16")]
        self.assertEqual(
            PDFCHECK.repeated_texts(PDFCHECK.code_lines(CODE_EXPORT), pages, CODE_EXPORT),
            [
                "title: Regulated data has a DPA and data return and deletion terms",
                "title: Security terms are attested as executed",
                "VENDOR RISK ASSESSMENT CHECKLIST",
                "Vendor Name: ____________________",
            ],
        )

    def test_a_render_that_prints_everything_once_repeats_nothing(self):
        self.assertEqual(
            PDFCHECK.repeated_texts(PDFCHECK.code_lines(CODE_EXPORT), [CODE_PAGE], CODE_EXPORT), []
        )

    def test_text_the_html_export_also_has_twice_is_not_repeated(self):
        html = (
            "<p>Signed grant bound to the claim’s hash is required.</p>"
            "<table><tr><td>Signed grant bound to the claim’s hash</td></tr></table>"
        )
        page = "Signed grant bound to the claim’s hash is required.\nSigned grant bound to the claim’s hash"
        self.assertEqual(PDFCHECK.repeated_texts(PDFCHECK.table_cells(html), [page], html), [])

    def test_text_in_the_head_or_a_script_does_not_count_as_printed_once(self):
        html = (
            "<html><head><title>Signed grant bound to the claim’s hash</title></head><body>"
            "<script>var s = 'Signed grant bound to the claim’s hash';</script>"
            "<table><tr><td>Signed grant bound to the claim’s hash</td></tr></table></body></html>"
        )
        page = "Signed grant bound to the claim’s hash\nSigned grant bound to the claim’s hash"
        self.assertEqual(
            PDFCHECK.repeated_texts(PDFCHECK.table_cells(html), [page], html),
            ["Signed grant bound to the claim’s hash"],
        )

    def test_text_the_pages_own_script_shows_twice_is_not_repeated(self):
        # The governance design copies a document's owner group onto its cover
        # when the page opens: the printed page holds it twice, the file once.
        html = "<table><tr><td>EA / InfoSec / Procurement</td></tr></table>"
        page = "Owner group EA / InfoSec / Procurement\nEA / InfoSec / Procurement"
        printed = "Owner group EA / InfoSec / Procurement EA / InfoSec / Procurement"
        cells = PDFCHECK.table_cells(html)
        self.assertEqual(PDFCHECK.repeated_texts(cells, [page], html, printed), [])
        self.assertEqual(PDFCHECK.repeated_texts(cells, [page], html), ["EA / InfoSec / Procurement"])

    def test_a_block_paged_js_prints_twice_is_repeated_against_the_printed_page_too(self):
        pages = [CODE_PAGE, CODE_PAGE.replace("9 of 16", "10 of 16")]
        printed = PDFCHECK.visible_text(CODE_EXPORT)
        self.assertEqual(
            len(PDFCHECK.repeated_texts(PDFCHECK.code_lines(CODE_EXPORT), pages, CODE_EXPORT, printed)), 4
        )


def furnished(number: int, body: str = "") -> str:
    """A page as pypdf extracts it: running header and footer, then the body."""
    return f"<YOUR_ORG> | Enterprise Architecture\n{number} of 5 CONFIDENTIAL\n{body}"


class BlankPageTests(unittest.TestCase):
    """paged.js left a page with only its running header and footer on it."""

    def test_a_page_with_only_the_running_header_and_footer_is_blank(self):
        pages = [
            "Table of Contents\nPAT-006 Vendor Onboarding",
            furnished(2, "1) Problem / context"),
            furnished(3, "Machine-readable checks"),
            furnished(4),
            furnished(5, "verification:\nchecks:"),
        ]
        self.assertEqual(PDFCHECK.blank_pages(pages), [4])

    def test_a_document_with_text_on_every_page_has_no_blank_page(self):
        pages = ["Table of Contents"] + [
            furnished(n, body) for n, body in zip(range(2, 6), ("Problem", "Context", "Decision", "Checks"))
        ]
        self.assertEqual(PDFCHECK.blank_pages(pages), [])

    def test_the_extractor_spacing_out_the_footer_does_not_make_it_text(self):
        pages = [
            "Table of Contents",
            furnished(2, "Problem"),
            furnished(3, "Context"),
            "<YOUR_ORG> | Enterprise Architecture\n4 of 5 CO N F I D E N T I A L\n",
            furnished(5, "Checks"),
        ]
        self.assertEqual(PDFCHECK.blank_pages(pages), [4])

    def test_a_page_holding_a_picture_is_not_blank(self):
        pages = ["Table of Contents", furnished(2, "a"), furnished(3, "b"), furnished(4), furnished(5, "c")]
        pictures = [False, False, False, True, False]
        self.assertEqual(PDFCHECK.blank_pages(pages, pictures), [])


class CodeAndBlankPagePhaseTests(unittest.TestCase):
    """verify.py's PDF phase fails on a lost code line and on a blank page."""

    def run_phase(self, pages: list):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        documents = Path(tmp.name)
        pdf = documents / "PAT-006_vendor_onboarding_risk_assessment.v1.pdf"
        write_pdf(pdf, pages)
        PDFCHECK.html_export_for(pdf).write_text(CODE_EXPORT, encoding="utf-8")
        with mock.patch.object(VERIFY, "GOVERNANCE_ROOT", documents), \
             mock.patch.object(VERIFY, "documents_dir", return_value=documents), \
             mock.patch.object(VERIFY, "brand_markers_for", return_value=PDFCHECK.DEFAULT_MARKERS):
            return VERIFY.phase_pdf(namespace())

    COVER = "cover\nTable of Contents\nAPP-01"

    def test_a_pdf_with_every_code_line_and_no_blank_page_passes(self):
        result = self.run_phase([self.COVER, CODE_PAGE])
        self.assertEqual(result.status, VERIFY.STATUS_OK, result.details)
        self.assertIn("7 code line(s)", result.summary)
        self.assertIn("no blank page", result.summary)

    def test_a_pdf_that_lost_the_bottom_of_a_code_block_fails_and_names_the_lines(self):
        result = self.run_phase([self.COVER, CODE_PAGE.split("-id: PAT-006.C04\n")[0]])
        self.assertEqual(result.status, VERIFY.STATUS_FAILED)
        problems = [d for d in result.details if "code line missing" in d]
        self.assertEqual(len(problems), 4, problems)
        self.assertIn("PAT-006_vendor_onboarding_risk_assessment.v1.pdf", problems[0])
        self.assertIn("PAT-006.C04", problems[0])

    def test_a_pdf_with_a_blank_page_fails_and_names_the_page(self):
        header = "<YOUR_ORG> | Enterprise Architecture\n"
        result = self.run_phase(
            [self.COVER, header + "2 of 4 CONFIDENTIAL\nMachine-readable checks", header + "3 of 4 CONFIDENTIAL",
             CODE_PAGE.replace("9 of 16", "4 of 4")]
        )
        self.assertEqual(result.status, VERIFY.STATUS_FAILED)
        problems = [d for d in result.details if "is blank" in d]
        self.assertEqual(len(problems), 1, result.details)
        self.assertIn("PAT-006_vendor_onboarding_risk_assessment.v1.pdf", problems[0])
        self.assertIn("page 3", problems[0])

    def test_a_pdf_whose_code_lines_ran_together_fails_and_names_them(self):
        first = CODE_PAGE.split("-id: PAT-006.C04\n")[0]
        result = self.run_phase([self.COVER, first.replace("and deletion terms\n", "and deletion terms -id: PAT-006.C04\n")
                                 + "title: Security terms are attested as executed\n"
                                 + "VENDOR RISK ASSESSMENT CHECKLIST\nVendor Name: ____________________\n"])
        self.assertEqual(result.status, VERIFY.STATUS_FAILED)
        problems = [d for d in result.details if "run together" in d]
        self.assertEqual(len(problems), 1, result.details)
        self.assertIn("PAT-006.C04", problems[0])

    def test_a_pdf_that_printed_a_code_block_twice_fails_and_names_its_lines(self):
        between = "<YOUR_ORG> | Enterprise Architecture\n10 of 16 CONFIDENTIAL\n8) Operational considerations"
        result = self.run_phase([self.COVER, CODE_PAGE, between, CODE_PAGE.replace("9 of 16", "11 of 16")])
        self.assertEqual(result.status, VERIFY.STATUS_FAILED)
        problems = [d for d in result.details if "more often" in d]
        self.assertEqual(len(problems), 4, result.details)
        self.assertIn("VENDOR RISK ASSESSMENT CHECKLIST", problems[2])

    def test_the_standalone_check_fails_on_a_lost_code_line_too(self):
        with tempfile.TemporaryDirectory() as tmp:
            documents = Path(tmp)
            pdf = documents / "PAT-006_vendor_onboarding_risk_assessment.v1.pdf"
            write_pdf(pdf, [self.COVER, CODE_PAGE.split("-id: PAT-006.C04\n")[0]])
            PDFCHECK.html_export_for(pdf).write_text(CODE_EXPORT, encoding="utf-8")
            printed = io.StringIO()
            with contextlib.redirect_stdout(printed):
                code = PDFCHECK.main([str(documents)])
        self.assertEqual(code, 1)
        self.assertIn("PAT-006.C04", printed.getvalue())


class ReportEncodingTests(unittest.TestCase):
    """A lost line quoted in the report must not crash the report.

    On Windows, output redirected to a file or a pipe is encoded as cp1252, which
    has no arrow; quoting a lost code line with an arrow in it raised
    UnicodeEncodeError halfway through the report.
    """

    ARROW_EXPORT = "<pre><code>reconcile: inventory → register\nowner: platform team</code></pre>"
    ARROW_PAGES = ["cover\nTable of Contents\nAPP-01", "<YOUR_ORG>\n2 of 2 CONFIDENTIAL\nowner: platform team"]

    def documents(self) -> Path:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        documents = Path(tmp.name)
        pdf = documents / "PAT-006_vendor_onboarding_risk_assessment.v1.pdf"
        write_pdf(pdf, self.ARROW_PAGES)
        PDFCHECK.html_export_for(pdf).write_text(self.ARROW_EXPORT, encoding="utf-8")
        return documents

    @staticmethod
    def cp1252_stdout() -> io.TextIOWrapper:
        return io.TextIOWrapper(io.BytesIO(), encoding="cp1252")

    def test_the_standalone_check_reports_a_line_its_console_cannot_encode(self):
        out = self.cp1252_stdout()
        with contextlib.redirect_stdout(out):
            code = PDFCHECK.main([str(self.documents())])
        out.flush()
        self.assertEqual(code, 1)
        self.assertIn(b"reconcile: inventory", out.buffer.getvalue())

    def test_verify_reports_a_line_its_console_cannot_encode(self):
        documents = self.documents()
        out = self.cp1252_stdout()
        with mock.patch.object(VERIFY, "locate", return_value=documents), \
             mock.patch.object(VERIFY, "documents_dir", return_value=documents), \
             mock.patch.object(VERIFY, "brand_markers_for", return_value=("<YOUR_ORG>",)), \
             contextlib.redirect_stdout(out):
            code = VERIFY.main(["--only", "pdf"])
        out.flush()
        self.assertNotEqual(code, VERIFY.EXIT_OK)
        self.assertIn(b"reconcile: inventory", out.buffer.getvalue())


# A record table whose template hides its "Field | Value" header row on paper, as
# the governance repository's design does: a class added when the page opens,
# and a print rule that hides the header of a table with that class.
RECORD_EXPORT = """<html><head><style>
@media print { table.record thead { display: none; } }
</style></head><body>
<table><thead><tr><th>Field</th><th>Value</th></tr></thead>
<tbody>
<tr><td>Vendor name</td><td>Acme Payments Ltd</td></tr>
<tr><td>Risk tier</td><td>Critical</td></tr>
</tbody></table>
<script>
document.querySelectorAll('table').forEach(function (t) {
  var heads = Array.prototype.map.call(t.querySelectorAll('thead th'), function (th) { return th.textContent; });
  if (heads.join('|') === 'Field|Value') { t.classList.add('record'); }
});
</script>
</body></html>"""

# What the browser reports for RECORD_EXPORT on paper: the header row hidden.
RECORD_PRINTED = [
    {"shown": False, "text": "Field"},
    {"shown": False, "text": "Value"},
    {"shown": True, "text": "Vendor name"},
    {"shown": True, "text": "Acme Payments Ltd"},
    {"shown": True, "text": "Risk tier"},
    {"shown": True, "text": "Critical"},
]

# The page pypdf extracts from it: no header row.
RECORD_PAGE = (
    "<YOUR_ORG> | Enterprise Architecture\n"
    "Vendor name Acme Payments Ltd\n"
    "Risk tier Critical\n"
    "2 of 2 CONFIDENTIAL"
)


class HiddenTableCellTests(unittest.TestCase):
    """A template may hide table cells on paper on purpose; those are not lost.

    The check asks the page, opened as the PDF engine opens it, which cells it
    shows, so the template decides: the default templates hide none, and every
    cell is looked for.
    """

    def check(self, printed, page=RECORD_PAGE):
        return PDFCHECK.check_table_cells(PDFCHECK.table_cells(RECORD_EXPORT, printed), [page])

    def test_cells_the_printed_page_hides_are_not_looked_for(self):
        printed = PDFCHECK.align_printed(RECORD_EXPORT, RECORD_PRINTED)
        self.assertEqual(printed, [False, False, True, True, True, True])
        self.assertEqual(self.check(printed)["missing"], [])
        self.assertEqual(PDFCHECK.hidden_cells(RECORD_EXPORT, printed), ["Field", "Value"])

    def test_a_header_the_page_prints_is_still_looked_for(self):
        result = self.check([True] * 6)
        self.assertEqual(result["missing"], ["Field", "Value"])

    def test_without_an_answer_from_the_browser_every_cell_is_looked_for(self):
        self.assertEqual(self.check(None)["missing"], ["Field", "Value"])
        self.assertIsNone(PDFCHECK.hidden_cells(RECORD_EXPORT, None))

    def test_every_body_cell_of_a_record_table_is_still_looked_for(self):
        page = RECORD_PAGE.replace("Risk tier Critical\n", "")
        result = self.check([False, False, True, True, True, True], page)
        self.assertEqual(result["missing"], ["Risk tier", "Critical"])

    def test_an_answer_that_does_not_line_up_with_the_html_is_not_trusted(self):
        self.assertIsNone(PDFCHECK.align_printed(RECORD_EXPORT, RECORD_PRINTED[:-1]))
        moved = [dict(cell) for cell in RECORD_PRINTED]
        moved[0], moved[2] = moved[2], moved[0]
        self.assertIsNone(PDFCHECK.align_printed(RECORD_EXPORT, moved))


@unittest.skipUnless(PDFCHECK.find_browser(), "needs node and the repository's puppeteer (npm ci)")
class PrintedCellsBrowserTests(unittest.TestCase):
    """The browser is asked about the page as it prints: print media, scripts run."""

    def printed(self, html: str):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "record.export.html"
        path.write_text(html, encoding="utf-8")
        with mock.patch.object(PDFCHECK, "_ask_browser", REAL_ASK_BROWSER):
            return PDFCHECK.read_printed([path])[path]

    def test_a_header_row_hidden_on_paper_is_reported_hidden(self):
        self.assertEqual(self.printed(RECORD_EXPORT).cells, [False, False, True, True, True, True])

    def test_a_header_row_hidden_only_on_screen_is_printed(self):
        html = RECORD_EXPORT.replace("@media print", "@media screen")
        self.assertEqual(self.printed(html).cells, [True] * 6)

    def test_the_standalone_check_asks_the_browser_too(self):
        # Run as a script, from elsewhere, the way a person runs it.
        import subprocess

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        documents = Path(tmp.name)
        pdf = documents / "PAT-006_vendor_onboarding_risk_assessment.v1.pdf"
        write_pdf(pdf, ["cover\nTable of Contents\nAPP-01", RECORD_PAGE])
        PDFCHECK.html_export_for(pdf).write_text(RECORD_EXPORT, encoding="utf-8")
        completed = subprocess.run(
            [sys.executable, str(REPO_ROOT / "scripts/tools/check_pdf_quality.py"), str(documents),
             "--markers", "<YOUR_ORG>", "--corpus-markers"],
            capture_output=True, text=True, cwd=tmp.name, timeout=300,
        )
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        self.assertIn("2 table cell(s) hidden on paper", completed.stdout)

    def test_the_page_text_is_what_the_printed_page_shows_after_its_scripts(self):
        html = RECORD_EXPORT.replace(
            "</script>",
            "document.body.insertAdjacentHTML('afterbegin', '<p>Vendor: Acme Payments Ltd</p>');</script>",
        )
        text = self.printed(html).text
        self.assertEqual(text.count("Acme Payments Ltd"), 2)
        self.assertNotIn("Field", text)
        self.assertNotIn("insertAdjacentHTML", text)


class HiddenTableCellPhaseTests(unittest.TestCase):
    """verify.py's PDF phase skips a hidden header, and still fails on a lost one."""

    def run_phase(self, browser_cells):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        documents = Path(tmp.name)
        pdf = documents / "PAT-006_vendor_onboarding_risk_assessment.v1.pdf"
        write_pdf(pdf, ["cover\nTable of Contents\nAPP-01", RECORD_PAGE])
        PDFCHECK.html_export_for(pdf).write_text(RECORD_EXPORT, encoding="utf-8")
        with mock.patch.object(VERIFY, "GOVERNANCE_ROOT", documents), \
             mock.patch.object(VERIFY, "documents_dir", return_value=documents), \
             mock.patch.object(VERIFY, "brand_markers_for", return_value=PDFCHECK.DEFAULT_MARKERS), \
             mock.patch(
                 "check_pdf_quality._ask_browser",
                 return_value=[{"cells": browser_cells, "text": PDFCHECK.visible_text(RECORD_EXPORT)}],
             ):
            return VERIFY.phase_pdf(namespace())

    def test_a_record_table_whose_template_hides_its_header_passes(self):
        result = self.run_phase(RECORD_PRINTED)
        self.assertEqual(result.status, VERIFY.STATUS_OK, result.details)
        self.assertIn("4 table cell(s)", result.summary)
        self.assertIn("2 hidden on paper", result.summary)

    def test_a_record_table_whose_printed_header_went_missing_fails(self):
        result = self.run_phase([dict(cell, shown=True) for cell in RECORD_PRINTED])
        self.assertEqual(result.status, VERIFY.STATUS_FAILED)
        problems = [d for d in result.details if "table cell missing" in d]
        self.assertEqual(len(problems), 2, result.details)
        self.assertIn("'Field'", problems[0])
        self.assertIn("'Value'", problems[1])


if __name__ == "__main__":
    unittest.main()
