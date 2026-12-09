"""Landscape pages for drawings too wide for the portrait column.

Some architecture diagrams are very horizontal: PAT-023's is 3061 px wide and
under 500 px tall. Fitted to the portrait text column it prints at a fifth of
its drawn size, with labels too small to read. The remedy is the one an author
uses in Word by hand: put the drawing on a landscape page of its own, between
the portrait pages around it. This module does that for both exports.

**Which drawings.** The rule is the governance template's own (its figure script
in `branding/export_template.html`), so a drawing that gets a landscape page in
the PDF gets one in the DOCX too. At 96 px to the inch the portrait column is
170 mm (643 px) wide and a landscape page's text area 257 x 156 mm (971 x
590 px). A drawing goes landscape when the portrait column would print it under
half size *and* a landscape page prints it at least a quarter larger. Each scale
is the one that fits the drawing to the area, never above 1. The size compared is
the SVG's, because that is what the template measures, and because the PNG's
pixel size is the SVG's times a scale the raster route chose for its own reasons.

**Word.** The DOCX route wraps the image and its caption in two section breaks,
written as raw OpenXML into the markdown pandoc reads: one paragraph whose
`w:sectPr` ends the portrait section before the drawing, and one after the
caption whose `w:sectPr` makes the drawing's section landscape. Pandoc cannot do
the rest, so `fit_landscape_sections` finishes the job on the written DOCX:

* Pandoc caps every image at the portrait column of the reference document, so
  the drawing is enlarged to the landscape text area afterwards.
* The running header and footer belong to the reference document's section
  properties, which pandoc writes once, at the end of the body. A section with no
  `w:headerReference` inherits the previous section's -- but the first section has
  no previous one, and would print without them. The references move to the first
  section, which is what Word itself writes when an author inserts a section break
  ("Link to Previous"): every later section, the landscape one included, carries
  the same header and the same "Page X of Y".
* The portrait sections take the reference document's page size and margins, so
  the document's own pages decide what portrait means; the landscape section
  takes the same paper turned, with the margins of the PDF's landscape page.

**PDF.** `export.css` puts such a figure on the paged.js named page `wide` (A4
landscape). The pinned pagedjs-cli 0.4.3 / Chromium 116 prints every sheet at
the width of the first, so the template turns that page onto the portrait sheet,
its top at the binding edge. `rotate_wide_pages` then sets `/Rotate 90` on
exactly those pages, so a viewer shows them upright. Which pages they are is
known only inside the paginated document; `scripts/tools/pagedjs_wide_pages.js`
writes it into the PDF as named destinations, and this module reads them back and
removes them. A page that is already landscape-shaped is left alone: if a later
renderer prints mixed sheet sizes, there is nothing to turn.
"""

from __future__ import annotations

import os
import re
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]

# -- Which drawings go landscape ---------------------------------------------------

#: The portrait text column, at 96 px to the inch (170 mm, and the column's height).
PORTRAIT_AREA_PX: Tuple[float, float] = (643.0, 860.0)
#: A landscape page's text area, at 96 px to the inch (257 x 156 mm).
LANDSCAPE_AREA_PX: Tuple[float, float] = (971.0, 590.0)
#: Under this scale in the portrait column, labels print under about 7.5 pt.
PORTRAIT_SCALE_LIMIT = 0.5
#: How much larger a landscape page must print the drawing to be worth a page.
LANDSCAPE_GAIN = 1.25


def fit_scale(size: Tuple[float, float], area: Tuple[float, float]) -> float:
    """The scale that fits a drawing to an area, never above its drawn size."""
    width, height = size
    return min(area[0] / width, area[1] / height, 1.0)


def goes_landscape(width: float, height: float) -> bool:
    """Whether a drawing of this size belongs on a landscape page of its own."""
    if width <= 0 or height <= 0:
        return False
    portrait = fit_scale((width, height), PORTRAIT_AREA_PX)
    landscape = fit_scale((width, height), LANDSCAPE_AREA_PX)
    return portrait < PORTRAIT_SCALE_LIMIT and landscape >= portrait * LANDSCAPE_GAIN


_SVG_OPEN = re.compile(r"<svg\b[^>]*>", re.DOTALL)
_VIEWBOX = re.compile(r'\bviewBox\s*=\s*["\']\s*([^"\']+?)\s*["\']')
_LENGTH = r'\b{name}\s*=\s*["\']\s*([0-9.]+)\s*(?:px)?\s*["\']'


def svg_size(text: str) -> Optional[Tuple[float, float]]:
    """The drawn size of an SVG in px: its viewBox, else its width and height.

    The order is the template's (`svg.viewBox.baseVal`, then the attributes), so
    both exports measure one drawing alike.
    """
    opening = _SVG_OPEN.search(text)
    if not opening:
        return None
    tag = opening.group(0)
    viewbox = _VIEWBOX.search(tag)
    if viewbox:
        parts = re.split(r"[\s,]+", viewbox.group(1))
        try:
            width, height = float(parts[2]), float(parts[3])
        except (IndexError, ValueError):
            width = height = 0.0
        if width > 0 and height > 0:
            return width, height
    sizes: List[float] = []
    for name in ("width", "height"):
        match = re.search(_LENGTH.format(name=name), tag)
        if not match:
            return None
        sizes.append(float(match.group(1)))
    if sizes[0] > 0 and sizes[1] > 0:
        return sizes[0], sizes[1]
    return None


# -- Word section breaks ---------------------------------------------------------

TWIPS_PER_INCH = 1440
EMU_PER_TWIP = 635


@dataclass(frozen=True)
class WordPage:
    """One section's page, in twips: paper size, orientation and margins."""

    width: int
    height: int
    top: int
    right: int
    bottom: int
    left: int
    header: int = 680
    footer: int = 680
    landscape: bool = False

    @property
    def text_width(self) -> int:
        return self.width - self.left - self.right

    @property
    def text_height(self) -> int:
        return self.height - self.top - self.bottom

    def page_xml(self) -> str:
        orient = ' w:orient="landscape"' if self.landscape else ""
        return (
            f'<w:pgSz w:w="{self.width}" w:h="{self.height}"{orient}/>'
            f'<w:pgMar w:top="{self.top}" w:right="{self.right}" w:bottom="{self.bottom}"'
            f' w:left="{self.left}" w:header="{self.header}" w:footer="{self.footer}" w:gutter="0"/>'
        )


#: The reference document's page: A4, with the Clause Book's margins
#: (30/20/28 mm, header and footer 12 mm). Written into the markdown so the DOCX
#: is right even unprocessed; `fit_landscape_sections` then takes the page size
#: and margins from the reference document pandoc actually used.
PORTRAIT_PAGE = WordPage(width=11906, height=16838, top=1701, right=1134, bottom=1587, left=1134)

#: A4 turned, with the margins of the PDF's landscape page (`@page wide`:
#: 28/20/26 mm), so a drawing gets the same text area, 257 x 156 mm, in both.
LANDSCAPE_PAGE = WordPage(
    width=16838, height=11906, top=1587, right=1134, bottom=1474, left=1134, landscape=True
)

#: Height kept free under a landscape drawing for its caption and the paragraph
#: that ends the section: two caption lines at 8.5 pt with their spacing, the
#: figure paragraph's spacing, and a little to spare. 18 mm.
LANDSCAPE_CAPTION_RESERVE = 1020

# The paragraph holding a section break prints nothing, so it is made a point
# high: an empty paragraph at body size would push a drawing that fills its page
# onto a second one.
_BREAK_PARAGRAPH = (
    "<w:p><w:pPr>"
    '<w:spacing w:before="0" w:after="0" w:line="20" w:lineRule="exact"/>'
    '<w:rPr><w:sz w:val="2"/><w:szCs w:val="2"/></w:rPr>'
    '<w:sectPr><w:type w:val="nextPage"/>{page}</w:sectPr>'
    "</w:pPr></w:p>"
)


def section_break_openxml(page: WordPage) -> str:
    """One paragraph ending a section laid out on `page`, as raw OpenXML."""
    return _BREAK_PARAGRAPH.format(page=page.page_xml())


def landscape_image_size_in(size: Tuple[float, float]) -> Tuple[float, float]:
    """A drawing's size on a landscape page, in inches, fitted to the text area."""
    width, height = size
    max_width = LANDSCAPE_PAGE.text_width / TWIPS_PER_INCH
    max_height = (LANDSCAPE_PAGE.text_height - LANDSCAPE_CAPTION_RESERVE) / TWIPS_PER_INCH
    scale = min(max_width / width, max_height / height)
    return width * scale, height * scale


# The section properties pandoc writes at the end of the body, copied from the
# reference document. Every other w:sectPr in a pandoc document is a raw block's.
_BODY_SECTPR = re.compile(
    r"(?P<sect><w:sectPr\b[^>]*>(?:(?!<w:sectPr\b).)*?</w:sectPr>)\s*</w:body>", re.DOTALL
)
_SECTPR = re.compile(r"<w:sectPr\b[^>]*>.*?</w:sectPr>", re.DOTALL)
_SECTPR_OPEN = re.compile(r"<w:sectPr\b[^>]*>")
_REFERENCE = re.compile(r"<w:(?:header|footer)Reference\b[^>]*/>")
_TITLE_PAGE = re.compile(r"<w:titlePg\b[^>]*/>")
_PGSZ = re.compile(r"<w:pgSz\b[^>]*/>")
_PGMAR = re.compile(r"<w:pgMar\b[^>]*/>")
_ATTR = r'\bw:{name}="(-?\d+)"'
_DRAWING = re.compile(r"<w:drawing>.*?</w:drawing>", re.DOTALL)
_EXTENT = re.compile(r'(<wp:extent\b[^>]*?\bcx=")(\d+)("[^>]*?\bcy=")(\d+)(")')
_XFRM_EXT = re.compile(r'(<a:ext\b[^>]*?\bcx=")(\d+)("[^>]*?\bcy=")(\d+)(")')


def _attr(tag: str, name: str) -> Optional[int]:
    match = re.search(_ATTR.format(name=name), tag)
    return int(match.group(1)) if match else None


def page_of(sect_pr: str) -> Optional[WordPage]:
    """The page a w:sectPr describes, or None when it states no paper size."""
    size = _PGSZ.search(sect_pr)
    margins = _PGMAR.search(sect_pr)
    if not size or not margins:
        return None
    values: Dict[str, Optional[int]] = {
        "width": _attr(size.group(0), "w"),
        "height": _attr(size.group(0), "h"),
        "top": _attr(margins.group(0), "top"),
        "right": _attr(margins.group(0), "right"),
        "bottom": _attr(margins.group(0), "bottom"),
        "left": _attr(margins.group(0), "left"),
        "header": _attr(margins.group(0), "header"),
        "footer": _attr(margins.group(0), "footer"),
    }
    if any(values[key] is None for key in ("width", "height", "top", "right", "bottom", "left")):
        return None
    return WordPage(
        width=values["width"],  # type: ignore[arg-type]
        height=values["height"],  # type: ignore[arg-type]
        top=values["top"],  # type: ignore[arg-type]
        right=values["right"],  # type: ignore[arg-type]
        bottom=values["bottom"],  # type: ignore[arg-type]
        left=values["left"],  # type: ignore[arg-type]
        header=values["header"] if values["header"] is not None else 680,
        footer=values["footer"] if values["footer"] is not None else 680,
        landscape='w:orient="landscape"' in size.group(0),
    )


def turned(portrait: WordPage) -> WordPage:
    """The landscape page for a document whose portrait page is `portrait`.

    The same paper, turned, with the PDF's landscape margins.
    """
    return WordPage(
        width=max(portrait.width, portrait.height),
        height=min(portrait.width, portrait.height),
        top=LANDSCAPE_PAGE.top,
        right=LANDSCAPE_PAGE.right,
        bottom=LANDSCAPE_PAGE.bottom,
        left=LANDSCAPE_PAGE.left,
        header=LANDSCAPE_PAGE.header,
        footer=LANDSCAPE_PAGE.footer,
        landscape=True,
    )


def _with_page(sect_pr: str, page: WordPage) -> str:
    """A w:sectPr with its paper size and margins replaced by `page`'s."""
    without = _PGMAR.sub("", _PGSZ.sub("", sect_pr, count=1), count=1)
    # pgSz and pgMar follow the header and footer references and w:type, and
    # precede everything else a section may state (ECMA-376 CT_SectPr).
    anchor = re.search(r"<w:type\b[^>]*/>", without) or _SECTPR_OPEN.match(without)
    assert anchor is not None
    return without[: anchor.end()] + page.page_xml() + without[anchor.end():]


def _fit_drawing(drawing: str, max_cx: int, max_cy: int) -> str:
    extent = _EXTENT.search(drawing)
    if not extent:
        return drawing
    cx, cy = int(extent.group(2)), int(extent.group(4))
    if cx <= 0 or cy <= 0:
        return drawing
    scale = min(max_cx / cx, max_cy / cy)
    new_cx, new_cy = int(cx * scale), int(cy * scale)

    def resize(match: re.Match) -> str:
        return f"{match.group(1)}{new_cx}{match.group(3)}{new_cy}{match.group(5)}"

    return _XFRM_EXT.sub(resize, _EXTENT.sub(resize, drawing, count=1), count=1)


@dataclass
class SectionFit:
    """What `fit_document_xml` changed, for the build log and the tests."""

    breaks: int = 0
    landscape_sections: int = 0
    drawings_fitted: int = 0
    references_moved: int = 0


def fit_document_xml(xml: str) -> Tuple[str, SectionFit]:
    """Finish the section breaks the markdown asked for, in word/document.xml.

    Returns the document unchanged when it has none, which is every document
    without a wide drawing.
    """
    fit = SectionFit()
    body = _BODY_SECTPR.search(xml)
    if not body:
        return xml, fit
    body_sect = body.group("sect")
    breaks = [match for match in _SECTPR.finditer(xml, 0, body.start("sect"))]
    if not breaks:
        return xml, fit
    fit.breaks = len(breaks)

    portrait = page_of(body_sect)
    landscape = turned(portrait) if portrait else None
    references = _REFERENCE.findall(body_sect)
    title_page = _TITLE_PAGE.findall(body_sect)
    fit.references_moved = len(references)

    out: List[str] = []
    cursor = 0
    for index, match in enumerate(breaks):
        sect = match.group(0)
        is_landscape = 'w:orient="landscape"' in sect
        page = landscape if is_landscape else portrait
        if page is not None:
            sect = _with_page(sect, page)
        if index == 0 and (references or title_page):
            opening = _SECTPR_OPEN.match(sect)
            assert opening is not None
            sect = sect[: opening.end()] + "".join(references) + sect[opening.end():]
            if title_page:
                sect = sect.replace("</w:sectPr>", "".join(title_page) + "</w:sectPr>")
        # Everything from the previous break to this one is this break's section.
        content = xml[cursor:match.start()]
        if is_landscape:
            fit.landscape_sections += 1
            area = page or LANDSCAPE_PAGE
            max_cx = area.text_width * EMU_PER_TWIP
            max_cy = (area.text_height - LANDSCAPE_CAPTION_RESERVE) * EMU_PER_TWIP
            content, count = _DRAWING.subn(
                lambda m: _fit_drawing(m.group(0), max_cx, max_cy), content
            )
            fit.drawings_fitted += count
        out.append(content)
        out.append(sect)
        cursor = match.end()

    tail = xml[cursor:]
    body_offset = body.start("sect") - cursor
    new_body = _TITLE_PAGE.sub("", _REFERENCE.sub("", body_sect))
    tail = tail[:body_offset] + new_body + tail[body_offset + len(body_sect):]
    out.append(tail)
    return "".join(out), fit


def fit_landscape_sections(docx: Path) -> SectionFit:
    """Apply `fit_document_xml` to a written DOCX, in place.

    The file is rewritten entry by entry, in its own order and compression, and
    only when something changed; a DOCX without section breaks is not touched.
    """
    with zipfile.ZipFile(docx) as archive:
        entries = [(info, archive.read(info.filename)) for info in archive.infolist()]
    document = next((data for info, data in entries if info.filename == "word/document.xml"), None)
    if document is None:
        return SectionFit()
    xml, fit = fit_document_xml(document.decode("utf-8"))
    if not fit.breaks:
        return fit
    handle, temp_name = tempfile.mkstemp(prefix=docx.stem, suffix=".docx", dir=str(docx.parent))
    os.close(handle)
    temp = Path(temp_name)
    try:
        with zipfile.ZipFile(temp, "w") as archive:
            for info, data in entries:
                if info.filename == "word/document.xml":
                    data = xml.encode("utf-8")
                archive.writestr(info, data)
        os.replace(temp, docx)
    finally:
        if temp.exists():
            temp.unlink()
    return fit


# -- PDF landscape pages ---------------------------------------------------------

#: The pagedjs-cli additional script that marks the `wide` pages in the PDF.
WIDE_PAGE_SCRIPT = REPO_ROOT / "scripts/tools/pagedjs_wide_pages.js"

#: The named destinations that script writes, one per wide page.
WIDE_PAGE_DESTINATION = re.compile(r"^/?docs-studio-wide-page-\d+$")


class LandscapeUnavailable(RuntimeError):
    """pypdf is not installed, so the wide pages stay turned on their sheets."""


def rotate_wide_pages(pdf: Path) -> List[int]:
    """Set /Rotate 90 on the pages marked wide, remove the marks, and say which.

    Returns the zero-based indices of the pages turned. A PDF with no marks is
    not rewritten. A marked page that is already landscape-shaped is not turned,
    because nothing printed it sideways.
    """
    try:
        from pypdf import PdfReader, PdfWriter
    except ImportError as exc:  # pragma: no cover - exercised where pypdf is absent
        raise LandscapeUnavailable(str(exc)) from exc

    reader = PdfReader(str(pdf))
    marks: Dict[str, int] = {}
    for name, destination in reader.named_destinations.items():
        if WIDE_PAGE_DESTINATION.match(str(name)):
            marks[str(name)] = reader.get_destination_page_number(destination)
    if not marks:
        return []

    writer = PdfWriter(clone_from=reader)
    turned_pages: List[int] = []
    for index in sorted(set(marks.values())):
        if index < 0 or index >= len(writer.pages):
            continue
        page = writer.pages[index]
        box = page.mediabox
        if float(box.height) <= float(box.width):
            continue
        page.rotation = 90
        turned_pages.append(index)

    _remove_destinations(writer, marks)

    handle, temp_name = tempfile.mkstemp(prefix=pdf.stem, suffix=".pdf", dir=str(pdf.parent))
    os.close(handle)
    temp = Path(temp_name)
    try:
        with temp.open("wb") as stream:
            writer.write(stream)
        os.replace(temp, pdf)
    finally:
        if temp.exists():
            temp.unlink()
    return turned_pages


def _remove_destinations(writer, names: Sequence[str]) -> None:
    """Take the marks back out, from the catalog's /Dests or its /Names tree.

    Chromium writes them to the catalog's /Dests dictionary. The /Names tree is
    handled too, so a renderer that writes named destinations there does not
    leave the marks behind.
    """
    from pypdf.generic import ArrayObject, NameObject

    root = writer._root_object
    wanted = {str(name).lstrip("/") for name in names}
    dests = root.get("/Dests")
    if dests is not None:
        dests = dests.get_object()
        for key in list(dests.keys()):
            if str(key).lstrip("/") in wanted:
                del dests[key]
    names_tree = root.get("/Names")
    tree = names_tree.get_object().get("/Dests") if names_tree is not None else None
    pending = [tree.get_object()] if tree is not None else []
    while pending:
        node = pending.pop()
        pending.extend(kid.get_object() for kid in node.get("/Kids", []) or [])
        flat = node.get("/Names")
        if flat is None:
            continue
        pairs = list(flat.get_object())
        kept: List = []
        for at in range(0, len(pairs) - 1, 2):
            if str(pairs[at]) not in wanted:
                kept.extend(pairs[at : at + 2])
        if len(kept) != len(pairs):
            node[NameObject("/Names")] = ArrayObject(kept)
