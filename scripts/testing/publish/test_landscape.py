"""Tests for landscape pages: which drawings get one, and how each export makes it.

The rule is the governance template's, and is pinned here with the template's
own numbers. The Word side is tested on document.xml text, and once through
pandoc where pandoc is installed. The PDF side is tested on PDFs pypdf writes,
so no browser is needed; `scripts/tools/pagedjs_wide_pages.js` is what puts the
marks into a real one, and a real build is what proves that end to end.
"""

import re
import shutil
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path

from docs_studio_publish import landscape
from docs_studio_publish.landscape import (
    LANDSCAPE_PAGE,
    PORTRAIT_PAGE,
    fit_document_xml,
    fit_landscape_sections,
    goes_landscape,
    section_break_openxml,
    svg_size,
)

REPO_ROOT = Path(__file__).resolve().parents[3]


class WhichDrawingsGoLandscapeTest(unittest.TestCase):
    def test_a_very_horizontal_drawing_goes_landscape(self):
        # PAT-023's architecture diagram.
        self.assertTrue(goes_landscape(3061, 494))

    def test_a_drawing_that_fits_the_column_stays_portrait(self):
        self.assertFalse(goes_landscape(614, 86))
        self.assertFalse(goes_landscape(1100, 400))

    def test_a_drawing_shrunk_under_half_but_no_larger_on_landscape_stays(self):
        # Too tall for either page: landscape would print it smaller still.
        self.assertFalse(goes_landscape(900, 2400))

    def test_the_thresholds_are_the_templates(self):
        # Just under half size in the column, and landscape prints it larger.
        self.assertTrue(goes_landscape(643 / 0.49, 300))
        self.assertFalse(goes_landscape(643 / 0.51, 300))

    def test_a_drawing_with_no_size_stays_portrait(self):
        self.assertFalse(goes_landscape(0, 0))

    def test_the_areas_are_the_pdf_pages_at_96_px_to_the_inch(self):
        px = lambda mm: mm / 25.4 * 96  # noqa: E731
        self.assertAlmostEqual(landscape.PORTRAIT_AREA_PX[0], px(170), delta=1)
        self.assertAlmostEqual(landscape.LANDSCAPE_AREA_PX[0], px(257), delta=1)
        self.assertAlmostEqual(landscape.LANDSCAPE_AREA_PX[1], px(156), delta=1)


class SvgSizeTest(unittest.TestCase):
    def test_the_viewbox_is_read_first(self):
        svg = '<svg id="d1" width="100%" viewBox="0 0 3061.5 494" style="max-width: 3061px;">'
        self.assertEqual(svg_size(svg + "</svg>"), (3061.5, 494.0))

    def test_width_and_height_are_the_fallback(self):
        self.assertEqual(svg_size('<svg width="614px" height="86"></svg>'), (614.0, 86.0))

    def test_nothing_measurable_is_none(self):
        self.assertIsNone(svg_size('<svg width="100%"></svg>'))
        self.assertIsNone(svg_size("not an svg"))


class SectionBreakXmlTest(unittest.TestCase):
    def test_the_landscape_section_is_a4_turned_with_the_pdf_margins(self):
        xml = section_break_openxml(LANDSCAPE_PAGE)
        self.assertIn('<w:pgSz w:w="16838" w:h="11906" w:orient="landscape"/>', xml)
        self.assertIn('w:top="1587" w:right="1134" w:bottom="1474" w:left="1134"', xml)
        self.assertIn('w:header="680" w:footer="680"', xml)

    def test_the_portrait_section_is_the_reference_documents_page(self):
        xml = section_break_openxml(PORTRAIT_PAGE)
        self.assertIn('<w:pgSz w:w="11906" w:h="16838"/>', xml)
        self.assertIn('w:top="1701" w:right="1134" w:bottom="1587" w:left="1134"', xml)

    def test_a_break_names_no_header_so_it_inherits_one(self):
        self.assertNotIn("headerReference", section_break_openxml(LANDSCAPE_PAGE))

    def test_the_break_paragraph_takes_no_room(self):
        self.assertIn('w:lineRule="exact"', section_break_openxml(LANDSCAPE_PAGE))

    def test_the_landscape_text_area_is_257_by_156_mm(self):
        mm = lambda twips: twips / 1440 * 25.4  # noqa: E731
        self.assertAlmostEqual(mm(LANDSCAPE_PAGE.text_width), 257, delta=0.1)
        self.assertAlmostEqual(mm(LANDSCAPE_PAGE.text_height), 156, delta=0.1)


def drawing(cx: int, cy: int) -> str:
    return (
        "<w:drawing><wp:inline>"
        f'<wp:extent cx="{cx}" cy="{cy}" />'
        '<a:graphic><a:graphicData><pic:pic><pic:spPr><a:xfrm><a:off x="0" y="0" />'
        f'<a:ext cx="{cx}" cy="{cy}" /></a:xfrm></pic:spPr></pic:pic></a:graphicData></a:graphic>'
        "</wp:inline></w:drawing>"
    )


BODY_SECTPR = (
    '<w:sectPr w:rsidR="00FC693F">\n'
    '      <w:headerReference r:id="rId9" w:type="default" />\n'
    '      <w:footerReference r:id="rId10" w:type="default" />\n'
    '      <w:pgSz w:h="16838" w:w="11906" />\n'
    '      <w:pgMar w:bottom="1587" w:footer="680" w:gutter="0" w:header="680" w:left="1134"'
    ' w:right="1134" w:top="1701" />\n'
    "      <w:cols w:space=\"720\" />\n"
    "    </w:sectPr>"
)


def document(*parts: str) -> str:
    return (
        '<?xml version="1.0"?><w:document><w:body>'
        + "".join(parts)
        + BODY_SECTPR
        + "\n  </w:body>\n</w:document>"
    )


def paragraph(text: str) -> str:
    return f"<w:p><w:r><w:t>{text}</w:t></w:r></w:p>"


WIDE = (5760720, 929694)  # what pandoc wrote for PAT-023: 6.3in, capped at the column


class FitDocumentXmlTest(unittest.TestCase):
    def setUp(self):
        self.source = document(
            paragraph("Before"),
            section_break_openxml(PORTRAIT_PAGE),
            f"<w:p>{drawing(*WIDE)}</w:p>",
            paragraph("Caption"),
            section_break_openxml(LANDSCAPE_PAGE),
            paragraph("After"),
        )
        self.xml, self.fit = fit_document_xml(self.source)
        self.sections = re.findall(r"<w:sectPr\b.*?</w:sectPr>", self.xml, re.DOTALL)

    def test_a_document_without_breaks_is_unchanged(self):
        plain = document(paragraph("Text"), f"<w:p>{drawing(*WIDE)}</w:p>")
        xml, fit = fit_document_xml(plain)
        self.assertEqual(xml, plain)
        self.assertEqual(fit.breaks, 0)

    def test_three_sections_portrait_landscape_portrait(self):
        self.assertEqual(len(self.sections), 3)
        self.assertNotIn("landscape", self.sections[0])
        self.assertIn('w:orient="landscape"', self.sections[1])
        self.assertNotIn("landscape", self.sections[2])
        self.assertEqual((self.fit.breaks, self.fit.landscape_sections), (2, 1))

    def test_the_header_and_footer_move_to_the_first_section(self):
        first, middle, last = self.sections
        self.assertIn('r:id="rId9"', first)
        self.assertIn('r:id="rId10"', first)
        # Later sections name none, so they inherit the first's: Word's "Link to Previous".
        self.assertNotIn("Reference", middle)
        self.assertNotIn("Reference", last)

    def test_the_references_come_first_in_the_section_properties(self):
        first = self.sections[0]
        self.assertLess(first.index("headerReference"), first.index("w:type"))
        self.assertLess(first.index("w:type"), first.index("w:pgSz"))

    def test_the_last_section_stays_portrait_and_keeps_its_own_properties(self):
        last = self.sections[2]
        self.assertIn('<w:pgSz w:h="16838" w:w="11906" />', last)
        self.assertIn("<w:cols", last)

    def test_the_drawing_is_fitted_to_the_landscape_text_area(self):
        extent = re.search(r'<wp:extent cx="(\d+)" cy="(\d+)"', self.xml)
        cx, cy = int(extent.group(1)), int(extent.group(2))
        self.assertEqual(cx, LANDSCAPE_PAGE.text_width * landscape.EMU_PER_TWIP)
        self.assertAlmostEqual(cx / cy, WIDE[0] / WIDE[1], places=3)
        inner = re.search(r'<a:ext cx="(\d+)" cy="(\d+)"', self.xml)
        self.assertEqual((int(inner.group(1)), int(inner.group(2))), (cx, cy))
        self.assertEqual(self.fit.drawings_fitted, 1)

    def test_a_tall_drawing_is_fitted_to_the_height_left_for_it(self):
        source = self.source.replace(drawing(*WIDE), drawing(4000000, 4000000))
        xml, _ = fit_document_xml(source)
        cy = int(re.search(r'<wp:extent cx="\d+" cy="(\d+)"', xml).group(1))
        room = (LANDSCAPE_PAGE.text_height - landscape.LANDSCAPE_CAPTION_RESERVE) * 635
        self.assertEqual(cy, room)

    def test_drawings_outside_the_landscape_section_are_left_alone(self):
        source = self.source.replace(paragraph("After"), f"<w:p>{drawing(100, 50)}</w:p>")
        xml, _ = fit_document_xml(source)
        self.assertIn('<wp:extent cx="100" cy="50"', xml)

    def test_the_sections_take_the_reference_documents_paper(self):
        letter = self.source.replace('w:h="16838" w:w="11906"', 'w:h="15840" w:w="12240"')
        xml, _ = fit_document_xml(letter)
        first, middle, _last = re.findall(r"<w:sectPr\b.*?</w:sectPr>", xml, re.DOTALL)
        self.assertIn('<w:pgSz w:w="12240" w:h="15840"/>', first)
        self.assertIn('<w:pgSz w:w="15840" w:h="12240" w:orient="landscape"/>', middle)


@unittest.skipUnless(shutil.which("pandoc"), "pandoc is not installed")
class PandocWritesTheSectionsTest(unittest.TestCase):
    """The raw OpenXML reaches the DOCX, and the fitted file still opens as a zip."""

    def test_a_wide_drawing_gets_its_landscape_section(self):
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("Pillow is not installed")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            image = root / "wide.png"
            Image.new("RGB", (3061, 494), "white").save(image)
            source = root / "doc.md"
            source.write_text(
                "\n".join(
                    [
                        "# Doc",
                        "",
                        "Before.",
                        "",
                        "```{=openxml}",
                        section_break_openxml(PORTRAIT_PAGE),
                        "```",
                        "",
                        f"![A wide drawing]({image.as_posix()}){{ width=10.12in }}",
                        "",
                        "```{=openxml}",
                        section_break_openxml(LANDSCAPE_PAGE),
                        "```",
                        "",
                        "After.",
                        "",
                    ]
                ),
                encoding="utf-8",
            )
            out = root / "doc.docx"
            reference = REPO_ROOT / "docs/single_source/export_templates/reference.docx"
            subprocess.run(
                ["pandoc", str(source), "-o", str(out), f"--reference-doc={reference}"],
                check=True,
                capture_output=True,
            )
            fit = fit_landscape_sections(out)
            self.assertEqual((fit.breaks, fit.landscape_sections, fit.drawings_fitted), (2, 1, 1))
            with zipfile.ZipFile(out) as archive:
                self.assertIsNone(archive.testzip())
                xml = archive.read("word/document.xml").decode("utf-8")
            sections = re.findall(r"<w:sectPr\b.*?</w:sectPr>", xml, re.DOTALL)
            self.assertEqual(len(sections), 3)
            self.assertIn('w:orient="landscape"', sections[1])
            self.assertIn("<w:t xml:space=\"preserve\">A wide drawing</w:t>", xml)
            # The landscape page is the reference document's paper turned; the
            # toolchain's default reference document is US Letter.
            page = landscape.page_of(sections[1])
            cx = int(re.search(r'<wp:extent cx="(\d+)"', xml).group(1))
            self.assertEqual(cx, page.text_width * landscape.EMU_PER_TWIP)
            self.assertGreater(cx / 914400, 9)


def write_pdf(path: Path, pages, marks):
    """A PDF with blank pages of the given (width, height) and named destinations."""
    from pypdf import PdfWriter
    from pypdf.generic import ArrayObject, DictionaryObject, NameObject, NullObject

    writer = PdfWriter()
    for width, height in pages:
        writer.add_blank_page(width=width, height=height)
    dests = DictionaryObject()
    for name, index in marks.items():
        dests[NameObject(f"/{name}")] = ArrayObject(
            [writer.pages[index].indirect_reference, NameObject("/XYZ"), NullObject(), NullObject(), NullObject()]
        )
    dests[NameObject("/toc-entry")] = ArrayObject(
        [writer.pages[0].indirect_reference, NameObject("/Fit")]
    )
    writer._root_object[NameObject("/Dests")] = writer._add_object(dests)
    with path.open("wb") as stream:
        writer.write(stream)


A4 = (595.0, 842.0)


class RotateWidePagesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.pdf = Path(self.tmp.name) / "doc.pdf"

    def tearDown(self):
        self.tmp.cleanup()

    def reader(self):
        from pypdf import PdfReader

        return PdfReader(str(self.pdf))

    def test_exactly_the_marked_pages_are_turned(self):
        write_pdf(self.pdf, [A4, A4, A4, A4], {"docs-studio-wide-page-3": 2})
        self.assertEqual(landscape.rotate_wide_pages(self.pdf), [2])
        self.assertEqual([page.rotation for page in self.reader().pages], [0, 0, 90, 0])

    def test_the_marks_are_removed_and_other_destinations_kept(self):
        write_pdf(self.pdf, [A4, A4], {"docs-studio-wide-page-2": 1})
        landscape.rotate_wide_pages(self.pdf)
        names = set(self.reader().named_destinations)
        self.assertNotIn("/docs-studio-wide-page-2", names)
        self.assertIn("/toc-entry", names)

    def test_a_pdf_with_no_marks_is_not_rewritten(self):
        write_pdf(self.pdf, [A4, A4], {})
        before = self.pdf.read_bytes()
        self.assertEqual(landscape.rotate_wide_pages(self.pdf), [])
        self.assertEqual(self.pdf.read_bytes(), before)

    def test_a_page_already_printed_landscape_is_not_turned(self):
        write_pdf(self.pdf, [A4, (842.0, 595.0)], {"docs-studio-wide-page-2": 1})
        self.assertEqual(landscape.rotate_wide_pages(self.pdf), [])
        self.assertEqual([page.rotation for page in self.reader().pages], [0, 0])

    def test_the_script_that_writes_the_marks_is_shipped(self):
        script = landscape.WIDE_PAGE_SCRIPT.read_text(encoding="utf-8")
        self.assertIn("pagedjs_wide_page", script)
        self.assertIn("docs-studio-wide-page-", script)
        self.assertTrue(landscape.WIDE_PAGE_DESTINATION.match("/docs-studio-wide-page-12"))


if __name__ == "__main__":
    unittest.main()
