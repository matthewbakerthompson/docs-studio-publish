"""Tests for turning mermaid fences into diagrams a reader of an export can see.

Nothing here launches a browser. Rendering is measured by
`scripts/tools/probe_diagram_determinism.py`, which needs one and takes a minute;
what these tests pin is everything around it -- which fences are found, what a
rendered asset is named, what replaces a fence per route, and what the build does
when the renderer is missing. All of that has to hold on an agent with no Node.

The one property worth stating up front, because several tests below exist only to
protect it: a fence must be replaced by a picture or the export must be recorded as
degraded. A branded document that prints `flowchart LR` at a reader while the build
log says `docx=pandoc` is the failure this whole route exists to remove.
"""

import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from docs_studio_publish.diagrams import (
    DIAGRAM_BEGIN,
    DIAGRAM_END,
    DOCX_IMAGE_WIDTH_IN,
    ROUTE_FORMATS,
    DiagramRenderReport,
    DiagramRenderUnavailable,
    RenderedAsset,
    find_diagrams,
    find_install,
    installed_version,
    normalize_svg,
    rewrite_markdown,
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
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


BUILD = build_module()

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from governance_corpus import corpus_root  # noqa: E402

# The governance repository, on a private copy; None when there is none.
GOVERNANCE_ROOT = corpus_root()


def governance_config():
    """The governance repository's publish config, with its manifest's paths."""
    from docs_studio_publish.governance_repo import apply_manifest, load_manifest

    manifest = load_manifest(GOVERNANCE_ROOT)
    return apply_manifest(json.loads(manifest.publish_config.read_text(encoding="utf-8")), manifest)


DOCUMENT = """\
# Pattern

## 4) Architecture (high-level design)

Prose before.

```mermaid
flowchart LR
  A[Client] --> B[Gateway]
```

Prose between.

```mermaid
sequenceDiagram
  A->>B: request
```

## 5) Operations

````markdown
An example of how to write one:

```mermaid
flowchart LR
  X --> Y
```
````
"""


class FindDiagramsTest(unittest.TestCase):
    def setUp(self):
        self.blocks = find_diagrams(DOCUMENT, document="PAT-001.md")

    def test_every_real_fence_is_found_in_reading_order(self):
        self.assertEqual(len(self.blocks), 2)
        self.assertTrue(self.blocks[0].source.startswith("flowchart LR"))
        self.assertTrue(self.blocks[1].source.startswith("sequenceDiagram"))

    def test_a_fence_inside_a_four_backtick_example_is_content_not_a_diagram(self):
        """A non-greedy regex over the whole file gets this wrong; line scanning does not."""
        self.assertNotIn("X --> Y", "\n".join(block.source for block in self.blocks))

    def test_the_heading_above_a_fence_names_it(self):
        self.assertIn("architecture", self.blocks[0].name)
        self.assertEqual(self.blocks[0].number, 1)
        self.assertEqual(self.blocks[1].number, 2)

    def test_the_source_digest_is_of_the_source_alone(self):
        again = find_diagrams(DOCUMENT.replace("Prose before.", "Prose amended."))
        self.assertEqual(self.blocks[0].source_sha256, again[0].source_sha256)

    def test_editing_a_diagram_moves_its_digest(self):
        edited = find_diagrams(DOCUMENT.replace("B[Gateway]", "B[API gateway]"))
        self.assertNotEqual(self.blocks[0].source_sha256, edited[0].source_sha256)
        self.assertEqual(self.blocks[1].source_sha256, edited[1].source_sha256)

    def test_the_svg_id_is_a_usable_css_selector_derived_from_the_source(self):
        # mermaid writes `#<id>` selectors into the style block it embeds, and an
        # id beginning with a digit is not a valid selector.
        for block in self.blocks:
            with self.subTest(block=block.number):
                self.assertRegex(block.svg_id, r"^[A-Za-z][0-9a-f]{16}$")
                self.assertIn(block.svg_id[1:], block.source_sha256)

    def test_two_diagrams_never_share_an_svg_id(self):
        self.assertNotEqual(self.blocks[0].svg_id, self.blocks[1].svg_id)

    def test_a_document_with_no_fences_yields_nothing(self):
        self.assertEqual(find_diagrams("# Title\n\nJust prose.\n"), [])

    def test_a_class_diagram_gets_the_class_diagram_config(self):
        blocks = find_diagrams("```mermaid\nclassDiagram\n  A <|-- B\n```\n")
        self.assertTrue(blocks[0].is_class_diagram)
        self.assertNotEqual(blocks[0].config, self.blocks[0].config)


TITLED = """\
## 4) Architecture

**Mermaid (Software supply chain — approved sources)**

```mermaid
flowchart LR
  A --> B
```

Some prose that ends in bold.
**Not a title**

```mermaid
sequenceDiagram
  A->>B: request
```

**Request flow**
```mermaid
flowchart TB
  C --> D
```

## 5) Next

```mermaid
flowchart LR
  E --> F
```
"""


class DiagramTitleTest(unittest.TestCase):
    """The bold line above a fence is the diagram's title, as the template reads it."""

    def setUp(self):
        self.blocks = find_diagrams(TITLED, document="PAT-023.md")

    def test_the_word_mermaid_and_its_brackets_are_dropped(self):
        self.assertEqual(self.blocks[0].title, "Software supply chain — approved sources")
        self.assertEqual(self.blocks[0].caption, self.blocks[0].title)

    def test_the_title_line_is_recorded(self):
        lines = TITLED.splitlines()
        self.assertTrue(lines[self.blocks[0].title_line].startswith("**Mermaid ("))

    def test_a_bold_line_ending_a_paragraph_is_not_a_title(self):
        self.assertEqual(self.blocks[1].title, "")
        self.assertEqual(self.blocks[1].title_line, -1)

    def test_a_bold_paragraph_without_mermaid_is_taken_whole(self):
        self.assertEqual(self.blocks[2].title, "Request flow")

    def test_nothing_above_the_heading_is_read(self):
        self.assertEqual(self.blocks[3].title, "")

    def test_an_untitled_diagram_is_captioned_with_its_alt_text(self):
        self.assertEqual(self.blocks[3].caption, self.blocks[3].alt_text)

    def test_the_title_is_not_part_of_the_source_digest(self):
        again = find_diagrams(TITLED.replace("approved sources)**", "other words)**"))
        self.assertEqual(self.blocks[0].source_sha256, again[0].source_sha256)


class AssetIdentityTest(unittest.TestCase):
    """A cached file must not be served when the thing that made it changed."""

    def setUp(self):
        self.block = find_diagrams(DOCUMENT)[0]

    def test_the_key_changes_with_the_format(self):
        self.assertNotEqual(
            self.block.asset_key("svg", renderer_version="11.16.0"),
            self.block.asset_key("png", renderer_version="11.16.0"),
        )

    def test_the_key_changes_with_the_renderer_version(self):
        """A bump has to re-render, not reuse what the old renderer drew."""
        self.assertNotEqual(
            self.block.asset_key("svg", renderer_version="11.16.0"),
            self.block.asset_key("svg", renderer_version="12.0.0"),
        )

    def test_the_key_is_stable_for_the_same_inputs(self):
        self.assertEqual(
            self.block.asset_key("svg", renderer_version="11.16.0"),
            self.block.asset_key("svg", renderer_version="11.16.0"),
        )

    def test_the_source_digest_is_not_the_asset_key(self):
        """One is what governance tracks, the other is what the cache tracks.

        Conflating them is what would put the renderer's identity inside the
        approval gate and make it fire on a version bump nobody can see.
        """
        self.assertNotEqual(
            self.block.source_sha256, self.block.asset_key("svg", renderer_version="11.16.0")
        )

    def test_the_asset_name_carries_both_the_diagram_and_the_key(self):
        name = self.block.asset_name("png", renderer_version="11.16.0")
        self.assertTrue(name.endswith(".png"))
        self.assertIn(self.block.name, name)


class NormalizeSvgTest(unittest.TestCase):
    def test_a_generated_accessibility_id_is_replaced(self):
        before = '<svg><title id="chart-title-9f3ac1de2b">x</title></svg>'
        self.assertNotIn("9f3ac1de2b", normalize_svg(before))

    def test_a_timestamp_is_replaced(self):
        self.assertIn("<TIMESTAMP>", normalize_svg("<svg>2026-08-31T12:00:00Z</svg>"))

    def test_line_endings_are_normalised(self):
        self.assertEqual(normalize_svg("<svg>\r\na\r</svg>"), "<svg>\na\n</svg>")

    def test_geometry_is_left_alone(self):
        """Scrubbing coordinates would delete the drawing and hide real changes."""
        svg = '<svg width="614" height="86"><text x="41.7">Client</text></svg>'
        self.assertEqual(normalize_svg(svg), svg)


def report_with(block, fmt: str, path: Path) -> DiagramRenderReport:
    report = DiagramRenderReport(renderer_version="11.16.0")
    report.assets[(block.document, block.number, fmt)] = RenderedAsset(
        block=block,
        fmt=fmt,
        path=path,
        source_sha256=block.source_sha256,
        bytes_sha256="0" * 64,
    )
    return report


class RewriteMarkdownTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.blocks = find_diagrams(DOCUMENT, document="PAT-001.md")

    def tearDown(self):
        self.tmp.cleanup()

    def svg_asset(self, block, *, size=(10, 10)) -> Path:
        path = self.root / f"{block.name}.svg"
        path.write_text(
            f'<?xml version="1.0"?>\n<svg id="{block.svg_id}" width="{size[0]}"'
            f' height="{size[1]}" viewBox="0 0 {size[0]} {size[1]}"/>',
            encoding="utf-8",
        )
        return path

    def png_asset(self, block) -> Path:
        path = self.root / f"{block.name}.png"
        path.write_bytes(b"\x89PNG\r\n\x1a\n")
        return path

    def test_the_svg_route_inlines_the_vector_inside_the_fingerprint_markers(self):
        block = self.blocks[0]
        report = report_with(block, "svg", self.svg_asset(block))
        text, missing = rewrite_markdown(DOCUMENT, [block], report, fmt="svg")
        self.assertEqual(missing, [])
        self.assertIn(DIAGRAM_BEGIN.format(digest=block.source_sha256), text)
        self.assertIn(DIAGRAM_END, text)
        self.assertIn("<svg", text)
        self.assertNotIn("A[Client] --> B[Gateway]", text)

    def test_the_xml_prolog_is_dropped_so_pandoc_sees_an_html_block(self):
        block = self.blocks[0]
        text, _ = rewrite_markdown(
            DOCUMENT, [block], report_with(block, "svg", self.svg_asset(block)), fmt="svg"
        )
        self.assertNotIn("<?xml", text)

    def test_the_svg_is_a_fenced_raw_html_block_surrounded_by_blank_lines(self):
        """An HTML block would be read as markdown inside; a raw block is not read at all."""
        block = self.blocks[0]
        text, _ = rewrite_markdown(
            DOCUMENT, [block], report_with(block, "svg", self.svg_asset(block)), fmt="svg"
        )
        lines = text.splitlines()
        opening = next(i for i, line in enumerate(lines) if line.startswith("<!--diagram"))
        self.assertEqual(lines[opening - 1], "```{=html}")
        self.assertEqual(lines[opening - 2], "")
        closing = next(i for i, line in enumerate(lines) if line == DIAGRAM_END)
        self.assertEqual(lines[closing + 1], "```")
        self.assertEqual(lines[closing + 2], "")

    @unittest.skipUnless(shutil.which("pandoc"), "pandoc is not installed")
    def test_a_sequence_diagrams_stylesheet_reaches_the_html_untouched(self):
        """`@keyframes` was read as a citation and `[id$=...]` as TeX math, closing the SVG."""
        block = self.blocks[1]
        style = (
            "<style>#x{font-size:16px;}@keyframes dash{to{stroke-dashoffset:0;}}"
            '[id$="-arrowhead"] path{fill:#333;} $a$ [@cite]</style>'
        )
        path = self.root / "sequence.svg"
        path.write_text(
            f'<svg id="{block.svg_id}" viewBox="0 0 10 10">{style}'
            '<line x1="0" y1="0" x2="10" y2="10"/><text>request</text></svg>',
            encoding="utf-8",
        )
        text, _ = rewrite_markdown(DOCUMENT, [block], report_with(block, "svg", path), fmt="svg")
        source = self.root / "doc.md"
        source.write_text(text, encoding="utf-8")
        result = subprocess.run(
            ["pandoc", str(source), "-t", "html"], check=True, capture_output=True, text=True
        )
        self.assertIn(style, result.stdout)
        self.assertIn("<text>request</text></svg>\n</figure>", result.stdout)
        self.assertNotIn("Could not convert TeX math", result.stderr)

    def test_the_png_route_writes_a_sized_pandoc_image(self):
        block = self.blocks[0]
        report = report_with(block, "png", self.png_asset(block))
        text, missing = rewrite_markdown(DOCUMENT, [block], report, fmt="png")
        self.assertEqual(missing, [])
        self.assertIn(f"{{ width={DOCX_IMAGE_WIDTH_IN}in }}", text)
        self.assertIn("![Diagram:", text)
        self.assertNotIn("A[Client] --> B[Gateway]", text)

    def png_and_svg_report(self, block, size):
        report = report_with(block, "png", self.png_asset(block))
        report.assets[(block.document, block.number, "svg")] = RenderedAsset(
            block=block,
            fmt="svg",
            path=self.svg_asset(block, size=size),
            source_sha256=block.source_sha256,
            bytes_sha256="0" * 64,
        )
        return report

    def test_the_docx_caption_is_the_diagrams_title_and_the_title_line_goes(self):
        block = find_diagrams(TITLED, document="PAT-023.md")[0]
        report = report_with(block, "png", self.png_asset(block))
        text, _ = rewrite_markdown(TITLED, [block], report, fmt="png")
        self.assertIn("![Software supply chain — approved sources](", text)
        self.assertNotIn("**Mermaid (", text)
        self.assertNotIn("Diagram:", text)
        # The heading the diagram sits under stays where it was.
        self.assertTrue(text.startswith("## 4) Architecture\n"))

    def test_titled_wide_diagrams_back_to_back_share_one_landscape_section(self):
        """The title lines become captions, so nothing is left between the two drawings."""
        text, _ = self.wide_pair("**Mermaid (One)**\n\n", "**Mermaid (Two)**\n\n")
        self.assertEqual(text.count('w:orient="landscape"'), 1)
        self.assertLess(text.index("![One]("), text.index("![Two]("))
        self.assertNotIn("**Mermaid", text)

    def test_brackets_in_a_title_cannot_end_the_caption(self):
        document = "**Mermaid (Tiers [A] and [B])**\n\n```mermaid\nflowchart LR\n  A --> B\n```\n"
        block = find_diagrams(document)[0]
        text, _ = rewrite_markdown(
            document, [block], report_with(block, "png", self.png_asset(block)), fmt="png"
        )
        self.assertIn("![Tiers \\[A\\] and \\[B\\]](", text)

    def test_a_very_wide_diagram_gets_a_landscape_section_in_the_docx(self):
        block = self.blocks[0]
        report = self.png_and_svg_report(block, (3061, 494))
        text, missing = rewrite_markdown(DOCUMENT, [block], report, fmt="png")
        self.assertEqual(missing, [])
        lines = text.splitlines()
        image = next(i for i, line in enumerate(lines) if line.startswith("!["))
        before = "\n".join(lines[:image])
        after = "\n".join(lines[image:])
        self.assertIn("```{=openxml}", before)
        self.assertIn('<w:pgSz w:w="11906" w:h="16838"/>', before)
        self.assertIn("```{=openxml}", after)
        self.assertIn('w:orient="landscape"', after)
        self.assertIn("{ width=10.12in }", lines[image])

    def rewrite_docx(self, document: str, sizes=None):
        """Rewrite a document for the DOCX, each diagram drawn at the size given (wide by default)."""
        blocks = find_diagrams(document, document="PAT-003.md")
        sizes = sizes or [(1700, 500)] * len(blocks)
        report = DiagramRenderReport(renderer_version="11.16.0")
        for block, size in zip(blocks, sizes):
            for fmt, path in (
                ("png", self.png_asset(block)),
                ("svg", self.svg_asset(block, size=size)),
            ):
                report.assets[(block.document, block.number, fmt)] = RenderedAsset(
                    block=block,
                    fmt=fmt,
                    path=path,
                    source_sha256=block.source_sha256,
                    bytes_sha256="0" * 64,
                )
        text, missing = rewrite_markdown(document, blocks, report, fmt="png")
        self.assertEqual(missing, [])
        return text, blocks

    def wide_pair(self, first: str, second: str, between: str = "\n"):
        """Two wide diagrams under one heading, rewritten for the DOCX."""
        return self.rewrite_docx(
            f"## 4) Architecture\n\n{first}```mermaid\nflowchart LR\n  A --> B\n```\n"
            f"{between}{second}```mermaid\nflowchart LR\n  C --> D\n```\n\nAfter.\n"
        )

    @staticmethod
    def order(text: str, *markers: str):
        return [text.index(marker) for marker in markers]

    def test_wide_diagrams_back_to_back_share_one_landscape_section(self):
        """Two sections would leave an empty portrait page between the two drawings."""
        text, blocks = self.wide_pair("", "")
        self.assertEqual(text.count("```{=openxml}"), 2)
        self.assertEqual(text.count('w:orient="landscape"'), 1)
        first, second = (text.index(f"{block.name}.png") for block in blocks)
        self.assertLess(first, second)
        self.assertLess(second, text.index('w:orient="landscape"'))

    def test_a_wide_diagram_moves_to_the_end_of_its_section(self):
        """As the template does on paper: the heading keeps its text on the portrait page."""
        text, blocks = self.rewrite_docx(
            "## 4) Architecture\n\nBefore.\n\n```mermaid\nflowchart LR\n  A --> B\n```\n\n"
            "The components.\n\n#### 4.1 Detail\n\nMore detail.\n\n## 5) Next\n\nText.\n"
        )
        positions = self.order(
            text,
            "## 4) Architecture",
            "Before.",
            "The components.",
            "#### 4.1 Detail",
            "More detail.",
            "<w:sectPr>",
            f"{blocks[0].name}.png",
            'w:orient="landscape"',
            "## 5) Next",
        )
        self.assertEqual(positions, sorted(positions))

    def test_wide_diagrams_in_one_section_move_together_into_one_landscape_section(self):
        text, blocks = self.wide_pair("", "", between="\nThe second view shows the delivery.\n\n")
        self.assertEqual(text.count('w:orient="landscape"'), 1)
        self.assertEqual(text.count("```{=openxml}"), 2)
        positions = self.order(
            text, "The second view", "After.", f"{blocks[0].name}.png", f"{blocks[1].name}.png"
        )
        self.assertEqual(positions, sorted(positions))

    def test_wide_diagrams_in_different_sections_get_a_section_each(self):
        text, blocks = self.rewrite_docx(
            "## 4) One\n\n```mermaid\nflowchart LR\n  A --> B\n```\n\nText one.\n\n"
            "## 5) Two\n\n```mermaid\nflowchart LR\n  C --> D\n```\n\nText two.\n"
        )
        self.assertEqual(text.count('w:orient="landscape"'), 2)
        positions = self.order(
            text, "Text one.", f"{blocks[0].name}.png", "## 5) Two", "Text two.", f"{blocks[1].name}.png"
        )
        self.assertEqual(positions, sorted(positions))

    def test_a_narrow_diagram_beside_a_wide_one_stays_where_it_was(self):
        text, blocks = self.rewrite_docx(
            "## 4) Architecture\n\n```mermaid\nflowchart LR\n  A --> B\n```\n\nMiddle.\n\n"
            "```mermaid\nflowchart TB\n  C --> D\n```\n\nEnd.\n\n## 5) Next\n",
            sizes=[(1700, 500), (600, 300)],
        )
        positions = self.order(
            text, "Middle.", f"{blocks[1].name}.png", "End.", f"{blocks[0].name}.png", "## 5) Next"
        )
        self.assertEqual(positions, sorted(positions))

    def test_a_heading_inside_a_fence_does_not_end_the_section(self):
        text, blocks = self.rewrite_docx(
            "## 4) Architecture\n\n```mermaid\nflowchart LR\n  A --> B\n```\n\n"
            "```text\n## not a heading\n```\n\n## 5) Next\n"
        )
        positions = self.order(text, "## not a heading", f"{blocks[0].name}.png", "## 5) Next")
        self.assertEqual(positions, sorted(positions))

    def test_a_wide_diagram_in_the_last_section_ends_the_document(self):
        text, blocks = self.wide_pair("", "", between="\nProse.\n\n")
        self.assertTrue(text.rstrip().endswith("```"))
        self.assertLess(text.index("After."), text.index(f"{blocks[0].name}.png"))

    def test_a_diagram_that_fits_the_column_stays_portrait(self):
        block = self.blocks[0]
        text, _ = rewrite_markdown(
            DOCUMENT, [block], self.png_and_svg_report(block, (614, 86)), fmt="png"
        )
        self.assertNotIn("openxml", text)
        self.assertIn(f"{{ width={DOCX_IMAGE_WIDTH_IN}in }}", text)

    def test_without_an_svg_to_measure_a_diagram_stays_portrait(self):
        block = self.blocks[0]
        text, _ = rewrite_markdown(
            DOCUMENT, [block], report_with(block, "png", self.png_asset(block)), fmt="png"
        )
        self.assertNotIn("openxml", text)

    def test_the_image_path_is_absolute_because_pandoc_resolves_from_its_cwd(self):
        block = self.blocks[0]
        asset = self.png_asset(block)
        text, _ = rewrite_markdown(
            DOCUMENT, [block], report_with(block, "png", asset), fmt="png"
        )
        self.assertIn(asset.resolve().as_posix(), text)

    def test_replacing_two_diagrams_does_not_shift_the_second_one(self):
        report = DiagramRenderReport(renderer_version="11.16.0")
        for block in self.blocks:
            report.assets[(block.document, block.number, "svg")] = RenderedAsset(
                block=block,
                fmt="svg",
                path=self.svg_asset(block),
                source_sha256=block.source_sha256,
                bytes_sha256="0" * 64,
            )
        text, missing = rewrite_markdown(DOCUMENT, self.blocks, report, fmt="svg")
        self.assertEqual(missing, [])
        self.assertNotIn("flowchart LR\n  A[Client]", text)
        self.assertNotIn("A->>B: request", text)
        # The example fence, which is content rather than a diagram, survives.
        self.assertIn("X --> Y", text)

    def test_an_unrendered_diagram_is_reported_rather_than_silently_left(self):
        block = self.blocks[0]
        text, missing = rewrite_markdown(
            DOCUMENT, self.blocks, report_with(block, "svg", self.svg_asset(block)), fmt="svg"
        )
        self.assertEqual([item.number for item in missing], [2])
        self.assertIn("A->>B: request", text)

    def test_an_asset_the_report_names_but_disk_does_not_have_is_unresolved(self):
        block = self.blocks[0]
        report = report_with(block, "svg", self.root / "absent.svg")
        _, missing = rewrite_markdown(DOCUMENT, [block], report, fmt="svg")
        self.assertEqual(len(missing), 1)


class RoutesChooseFormatsDeliberatelyTest(unittest.TestCase):
    def test_the_vector_routes_and_the_raster_route_are_the_expected_ones(self):
        self.assertEqual(ROUTE_FORMATS["pdf"], "svg")
        self.assertEqual(ROUTE_FORMATS["html"], "svg")
        self.assertEqual(ROUTE_FORMATS["docx"], "png")

    def test_the_pdf_and_html_routes_share_one_render(self):
        """Rendering the same vector twice for two routes would be waste."""
        self.assertEqual(ROUTE_FORMATS["pdf"], ROUTE_FORMATS["html"])


class RendererDiscoveryTest(unittest.TestCase):
    def test_a_missing_install_names_where_it_looked_and_what_to_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(DiagramRenderUnavailable) as raised:
                find_install(Path(tmp), {"TEMP": tmp})
        self.assertIn("npm ci", raised.exception.message)
        self.assertIn("searched", raised.exception.details)

    def test_the_version_lookup_returns_empty_rather_than_raising(self):
        """Callers use it to decide staleness, on machines that cannot render."""
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(installed_version(Path(tmp), {"TEMP": tmp}), "")

    def test_the_declared_root_outranks_everything_else(self):
        with tempfile.TemporaryDirectory() as tmp:
            declared = Path(tmp) / "declared"
            (declared / "node_modules/@mermaid-js/mermaid-cli").mkdir(parents=True)
            (declared / "node_modules/@mermaid-js/mermaid-cli/package.json").write_text(
                '{"version": "9.9.9"}', encoding="utf-8"
            )
            environment = {"DOCS_STUDIO_MERMAID_ROOT": str(declared), "TEMP": tmp}
            self.assertEqual(find_install(Path(tmp), environment), declared)
            self.assertEqual(installed_version(Path(tmp), environment), "9.9.9")


class StrictBuildRefusesUnrenderedDiagramsTest(unittest.TestCase):
    """The requirement: refuse, do not degrade quietly."""

    def test_a_clean_export_keeps_its_route(self):
        self.assertEqual(
            BUILD.apply_diagram_route("ok:docx:pandoc", "docx", unrendered=False),
            "ok:docx:pandoc",
        )

    def test_an_unrendered_export_is_renamed_to_a_degraded_route(self):
        result = BUILD.apply_diagram_route("ok:docx:pandoc", "docx", unrendered=True)
        self.assertEqual(BUILD.classify_export_result(result)["route"], "diagrams-unrendered")

    def test_an_already_failed_export_keeps_its_original_cause(self):
        """Renaming it would hide the real reason behind a second symptom."""
        self.assertEqual(
            BUILD.apply_diagram_route("skip:pdf:no-engine:pagedjs-cli", "pdf", unrendered=True),
            "skip:pdf:no-engine:pagedjs-cli",
        )

    def test_the_route_reads_as_degraded_and_would_fail_a_strict_build(self):
        routes = BUILD.summarize_export_routes(
            {
                "PAT-001.md->docx": "ok:docx:diagrams-unrendered",
                "PAT-001.md->pdf": "ok:pdf:pandoc:pagedjs-cli",
            },
            pandoc_requested=True,
        )
        self.assertTrue(routes["degraded"])
        self.assertEqual(routes["degraded_formats"], ["docx"])

    def test_the_report_says_what_a_reader_would_see_and_how_to_fix_it(self):
        routes = BUILD.summarize_export_routes(
            {"PAT-001.md->pdf": "ok:pdf:diagrams-unrendered"}, pandoc_requested=True
        )
        report = "\n".join(BUILD.render_export_route_report(routes, strict=True))
        self.assertIn("mermaid source", report)
        self.assertIn(BUILD.DIAGRAM_INSTALL_HINT, report)
        self.assertIn("Build will FAIL", report)

    def test_a_diagram_downgrade_does_not_blame_the_python_exporters(self):
        """Two different downgrades; naming the wrong one sends people to the wrong fix."""
        routes = BUILD.summarize_export_routes(
            {"PAT-001.md->pdf": "ok:pdf:diagrams-unrendered"}, pandoc_requested=True
        )
        report = "\n".join(BUILD.render_export_route_report(routes, strict=False))
        self.assertNotIn("plain unstyled text", report)

    def test_a_fallback_downgrade_still_names_the_python_exporters(self):
        routes = BUILD.summarize_export_routes(
            {"a.md->pdf": "ok:pdf:fallback"}, pandoc_requested=True
        )
        report = "\n".join(BUILD.render_export_route_report(routes, strict=False))
        self.assertIn("plain unstyled text", report)
        self.assertNotIn("mermaid source", report)


class PublishedSourceDocumentsTest(unittest.TestCase):
    """Which authored documents are published, read from the one declared glob."""

    def config(self, collections):
        return {
            "source_of_truth": {"patterns_glob": "patterns/PAT-*.md"},
            "export_profiles": {"include_source_documents": collections},
        }

    @unittest.skipIf(GOVERNANCE_ROOT is None, "no governance repository; see scripts/testing/governance_corpus.py")
    def test_the_patterns_are_published_by_the_real_configuration(self):
        cfg = governance_config()
        self.assertIn("patterns", cfg["export_profiles"]["include_source_documents"])
        with mock.patch.object(BUILD, "ROOT", GOVERNANCE_ROOT):
            found = BUILD.collect_source_documents(cfg)
        every_pattern = sorted((GOVERNANCE_ROOT / "patterns").glob("PAT-*.md"))
        self.assertTrue(every_pattern)
        self.assertEqual(sorted(found), every_pattern)

    def test_nothing_is_published_when_nothing_is_requested(self):
        self.assertEqual(BUILD.collect_source_documents(self.config([])), [])

    def test_an_unknown_collection_is_reported_rather_than_guessed_at(self):
        with mock.patch.object(BUILD.sys, "stderr"):
            self.assertEqual(BUILD.collect_source_documents(self.config(["nonsense"])), [])

    @unittest.skipIf(GOVERNANCE_ROOT is None, "no governance repository; see scripts/testing/governance_corpus.py")
    def test_the_published_copy_is_a_copy_and_the_source_is_untouched(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(BUILD, "ROOT", GOVERNANCE_ROOT):
            ctx = BUILD.BuildContext(
                config={},
                out_root=Path(tmp),
                model_path=Path(tmp) / "model.json",
                html_path=Path(tmp) / "index.html",
                docs_dir=Path(tmp) / "documents",
                sharepoint_dir=Path(tmp) / "package",
            )
            cfg = governance_config()
            published = BUILD.publish_source_documents(ctx, cfg)
            self.assertEqual(len(published), len(list((GOVERNANCE_ROOT / "patterns").glob("PAT-*.md"))))
            for copy in published:
                with self.subTest(document=copy.name):
                    original = GOVERNANCE_ROOT / "patterns" / copy.name
                    source_text = original.read_text(encoding="utf-8")
                    published_text = copy.read_text(encoding="utf-8")
                    # The governance blocks are resolved, not printed as directives ...
                    self.assertNotIn("{{chunk:", published_text)
                    # ... while every diagram is carried exactly as authored.
                    self.assertEqual([d.source_sha256 for d in find_diagrams(published_text)],
                                     [d.source_sha256 for d in find_diagrams(source_text)])
                    self.assertTrue(find_diagrams(published_text))
                    # And the source is untouched.
                    self.assertIn("{{chunk:cross.governance.approval_record.v1}}", source_text)


class DiagramStageReportingTest(unittest.TestCase):
    def test_a_stage_that_did_nothing_reports_nothing(self):
        self.assertEqual(BUILD.render_diagram_report(BUILD.DiagramStage()), [])

    def test_an_unavailable_renderer_is_named_in_the_log(self):
        stage = BUILD.DiagramStage(
            documents_with_diagrams=12, diagram_count=25, unavailable="node is not on PATH"
        )
        report = "\n".join(BUILD.render_diagram_report(stage))
        self.assertIn("NOT RENDERED", report)
        self.assertIn("node is not on PATH", report)
        self.assertTrue(stage.degraded)

    def test_a_failed_diagram_is_named_with_its_error(self):
        stage = BUILD.DiagramStage(documents_with_diagrams=1, diagram_count=1)
        stage.report.failures.append(
            {"name": "PAT-011_01", "document": "PAT-011.md", "format": "svg", "error": "Parse error"}
        )
        report = "\n".join(BUILD.render_diagram_report(stage))
        self.assertIn("PAT-011_01", report)
        self.assertIn("Parse error", report)
        self.assertTrue(stage.degraded)

    def test_a_clean_stage_is_not_degraded_and_reports_its_counts(self):
        stage = BUILD.DiagramStage(documents_with_diagrams=12, diagram_count=25)
        stage.report.rendered = 50
        stage.report.renderer_version = "11.16.0"
        report = "\n".join(BUILD.render_diagram_report(stage))
        self.assertFalse(stage.degraded)
        self.assertIn("25 in 12 document(s)", report)
        self.assertIn("11.16.0", report)

    def test_the_build_record_carries_the_source_digests_and_no_rendered_bytes_claim(self):
        stage = BUILD.DiagramStage(documents_with_diagrams=1, diagram_count=1)
        payload = stage.to_dict()
        for key in ("documents_with_diagrams", "diagrams", "renderer_version", "inventory"):
            with self.subTest(key=key):
                self.assertIn(key, payload)

    def test_the_record_reports_the_diagrams_that_exist_and_the_ones_with_assets_apart(self):
        """A missing renderer must not report zero diagrams; there are still 25 of them."""
        stage = BUILD.DiagramStage(documents_with_diagrams=12, diagram_count=25)
        stage.unavailable = "node is not on PATH"
        payload = stage.to_dict()
        self.assertEqual(payload["diagrams"], 25)
        self.assertEqual(payload["diagrams_with_assets"], 0)


class PrepareDiagramsTest(unittest.TestCase):
    """The stage's own behaviour, with the renderer stubbed out."""

    def stage(self, root: Path, renderer):
        document = root / "PAT-001.md"
        document.write_text(DOCUMENT, encoding="utf-8")
        with mock.patch.object(BUILD, "render_diagrams", renderer):
            return document, BUILD.prepare_diagrams(
                [document],
                formats=("docx", "pdf", "html"),
                asset_dir=root / "assets",
                work_dir=root / "work",
            )

    def test_a_missing_renderer_marks_every_route_unrendered(self):
        def unavailable(*args, **kwargs):
            raise DiagramRenderUnavailable("no node here")

        with tempfile.TemporaryDirectory() as tmp:
            document, stage = self.stage(Path(tmp), unavailable)
            self.assertEqual(stage.unavailable, "no node here")
            self.assertEqual(sorted(stage.formats_missing(document)), ["docx", "html", "pdf"])
            self.assertEqual(stage.sources, {})
            self.assertTrue(stage.degraded)

    def test_one_render_pass_serves_all_three_routes(self):
        calls = []

        def renderer(blocks, *, out_dir, formats, repo_root=None, timeout=900):
            calls.append(sorted(formats))
            report = DiagramRenderReport(renderer_version="11.16.0")
            for block in blocks:
                for fmt in formats:
                    path = out_dir / f"{block.name}.{fmt}"
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text("<svg/>" if fmt == "svg" else "png", encoding="utf-8")
                    report.assets[(block.document, block.number, fmt)] = RenderedAsset(
                        block=block,
                        fmt=fmt,
                        path=path,
                        source_sha256=block.source_sha256,
                        bytes_sha256="0" * 64,
                    )
            return report

        with tempfile.TemporaryDirectory() as tmp:
            document, stage = self.stage(Path(tmp), renderer)
            # One call, and only the two asset formats the three routes need.
            self.assertEqual(calls, [["png", "svg"]])
            self.assertEqual(sorted(stage.sources[document]), ["docx", "html", "pdf"])
            self.assertEqual(stage.diagram_count, 2)
            self.assertEqual(stage.formats_missing(document), [])
            self.assertFalse(stage.degraded)

    def test_each_route_gets_its_own_rewritten_file(self):
        def renderer(blocks, *, out_dir, formats, repo_root=None, timeout=900):
            report = DiagramRenderReport(renderer_version="11.16.0")
            for block in blocks:
                for fmt in formats:
                    path = out_dir / f"{block.name}.{fmt}"
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text("<svg/>" if fmt == "svg" else "png", encoding="utf-8")
                    report.assets[(block.document, block.number, fmt)] = RenderedAsset(
                        block=block,
                        fmt=fmt,
                        path=path,
                        source_sha256=block.source_sha256,
                        bytes_sha256="0" * 64,
                    )
            return report

        with tempfile.TemporaryDirectory() as tmp:
            document, stage = self.stage(Path(tmp), renderer)
            docx_source = stage.sources[document]["docx"].read_text(encoding="utf-8")
            pdf_source = stage.sources[document]["pdf"].read_text(encoding="utf-8")
            self.assertIn("![Diagram:", docx_source)
            self.assertIn("<!--diagram", pdf_source)
            self.assertNotEqual(docx_source, pdf_source)
            # And the authored document is not one of them.
            self.assertIn("flowchart LR", document.read_text(encoding="utf-8"))

    def test_a_docx_only_build_still_renders_the_svg_it_measures(self):
        calls = []

        def renderer(blocks, *, out_dir, formats, repo_root=None, timeout=900):
            calls.append(sorted(formats))
            return DiagramRenderReport(renderer_version="11.16.0")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            document = root / "PAT-001.md"
            document.write_text(DOCUMENT, encoding="utf-8")
            with mock.patch.object(BUILD, "render_diagrams", renderer):
                BUILD.prepare_diagrams(
                    [document], formats=("docx",), asset_dir=root / "a", work_dir=root / "w"
                )
        self.assertEqual(calls, [["png", "svg"]])


if __name__ == "__main__":
    unittest.main()
