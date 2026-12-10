"""Report what a rendered PDF actually contains, so a render change can be judged.

File size is a weak signal and page count on its own is weaker: a PDF that lost
`export.css` still has pages and still weighs something. What matters is whether
the branded page furniture and the document body are present, so this extracts
text with pypdf and reports the page count, the markers that prove the stylesheet
ran, and a digest of the normalised text.

The digest is the point. PDF bytes jitter between runs -- Chromium writes
timestamps and object ids that differ -- so comparing files is useless, while
comparing extracted text tells you whether two renders say the same words on the
same number of pages. Run this before and after a render change and compare.

It also checks that every table cell and every code-block line of the HTML
export the build writes beside each PDF (`<name>.export.html`, the same HTML the
PDF engine prints) is in the PDF's text, each code line on a line of its own and
nothing printed more often than the HTML has it, and that no page is blank.
Table cells the printed page hides on purpose are not looked for, and repeats are
counted against the text the printed page shows: the page is opened in a browser
as the PDF engine opens it, its scripts run, and it is asked
(`printed_cells.mjs`). paged.js can drop a table row, or a line of one, at a page
break; a code block
taller than a page lost its lower part and left a blank page before it; a block
carried onto the next page lost its line breaks; a block it could not place was
printed twice. Nothing else here notices: the brand, the contents and the footer
survive all of them.

Usage:
    python scripts/tools/check_pdf_quality.py artifacts/doc_system/documents
    python scripts/tools/check_pdf_quality.py <dir> --json out.json
    python scripts/tools/check_pdf_quality.py <dir> --compare baseline.json
"""

from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import re
import subprocess
import sys
import tempfile
import unicodedata
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Dict, List, Mapping, NamedTuple, Sequence

TOOLCHAIN_ROOT = Path(__file__).resolve().parents[2]
PRINTED_CELLS_SCRIPT = Path(__file__).resolve().with_name("printed_cells.mjs")

# Run as a script, this file finds the toolchain package (node, the browser
# install, run_hidden) only if the repository root is importable.
if str(TOOLCHAIN_ROOT) not in sys.path:
    sys.path.insert(0, str(TOOLCHAIN_ROOT))

# Chosen so a missing stylesheet, a missing table of contents and a missing
# running footer each fail a distinct check rather than all showing up as
# "smaller file". Every document must carry all three. The brand is the
# placeholder the default templates print on the cover and in the footer; a
# governance repository that brands its exports names its organization instead.
DEFAULT_BRAND_MARKER = "<YOUR_ORG>"
DEFAULT_MARKERS = (DEFAULT_BRAND_MARKER, "Table of Contents", "CONFIDENTIAL")

# Content that proves the catalog body survived. Required of the set rather than
# of each document, because a template does not contain a principle id and
# demanding one of it would make the check cry wolf on a healthy render.
DEFAULT_CORPUS_MARKERS = ("APP-01",)

# Text that must appear in *no* document, because its presence means a diagram
# arrived as instructions rather than as a picture. A rendered diagram contributes
# its labels to the extracted text; an unrendered one contributes the mermaid
# keywords below, which no prose in this corpus uses. This is the end-to-end check
# on the whole diagram route: it reads the published PDF and asks what a reader
# would see, which no digest and no build log can answer.
DEFAULT_FORBIDDEN_MARKERS = (
    "flowchart LR",
    "flowchart TB",
    "flowchart TD",
    "sequenceDiagram",
    "classDiagram",
)

_WHITESPACE = re.compile(r"\s+")


def normalise(text: str) -> str:
    return _WHITESPACE.sub(" ", text).strip()


def squeeze(text: str) -> str:
    return _WHITESPACE.sub("", text)


def contains_marker(text: str, marker: str) -> bool:
    """Whether the marker is present, ignoring where the extractor put spaces.

    Extraction reconstructs characters from glyph positions, so whether two
    glyphs come back as `AB` or `A B` is a property of the extractor's spacing
    heuristic rather than of the document. pypdf 6.16 changed that heuristic and
    the `letter-spacing: 0.1em` on the CONFIDENTIAL footer in export.css crossed
    its threshold: a footer that extracted as `CONFIDENTIAL` under 6.9 began
    extracting as `CO N F I D E N T I A L`. Same bytes, same printed page,
    different string.

    Matching on the whitespace-free form is the invariant `words_sha256` already
    applies to comparison, applied here to presence. A document that genuinely
    lost its classification footer still fails, which is what this is for.
    """
    return squeeze(marker) in squeeze(text)


def describe_text_difference(before: str, after: str, *, limit: int = 6) -> List[str]:
    """Name what actually differs, so a digest mismatch is judged, not guessed."""
    matcher = difflib.SequenceMatcher(None, before.split(" "), after.split(" "))
    lines: List[str] = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            continue
        if len(lines) >= limit:
            lines.append("... further differences suppressed")
            break
        was = " ".join(before.split(" ")[i1:i2])[:90]
        now = " ".join(after.split(" ")[j1:j2])[:90]
        lines.append(f"{tag:8s} was {was!r} now {now!r}")
    return lines


def html_export_for(pdf: Path) -> Path:
    """The HTML export the build writes beside a PDF, from the same markdown."""
    return pdf.with_name(pdf.stem + ".export.html")


class _CellCollector(HTMLParser):
    """Collects the text of every <td> and <th>, in the order the cells open.

    Text belongs to the innermost open cell, so a cell holding a nested table
    keeps only its own words and the nested cells are checked on their own.
    """

    _SKIPPED = {"script", "style", "template"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.cells: List[List[str]] = []
        self._open: List[int] = []
        self._skipping = 0

    def handle_starttag(self, tag: str, attrs: Any) -> None:
        if tag in self._SKIPPED:
            self._skipping += 1
        elif tag in ("td", "th"):
            self.cells.append([])
            self._open.append(len(self.cells) - 1)
        elif tag == "br" and self._open:
            self.cells[self._open[-1]].append(" ")

    def handle_endtag(self, tag: str) -> None:
        if tag in self._SKIPPED:
            self._skipping = max(0, self._skipping - 1)
        elif tag in ("td", "th") and self._open:
            self._open.pop()

    def handle_data(self, data: str) -> None:
        if self._open and not self._skipping:
            self.cells[self._open[-1]].append(data)


def _all_cells(html: str) -> List[str]:
    """The text of every table cell in an HTML document, empty ones too."""
    collector = _CellCollector()
    collector.feed(html)
    collector.close()
    return [normalise("".join(pieces)) for pieces in collector.cells]


def table_cells(html: str, printed: Sequence[bool] | None = None) -> List[str]:
    """The text of every non-empty table cell in an HTML document.

    With `printed`, one flag per cell (`Printed.cells`), only the cells the
    printed page shows; without it, all of them.
    """
    cells = _all_cells(html)
    shown = printed if printed is not None else [True] * len(cells)
    return [cell for cell, show in zip(cells, shown) if cell and show]


def hidden_cells(html: str, printed: Sequence[bool] | None) -> List[str] | None:
    """The non-empty table cells the printed page hides; None when that is unknown."""
    if printed is None:
        return None
    return [cell for cell, show in zip(_all_cells(html), printed) if cell and not show]


def align_printed(html: str, browser_cells: Sequence[Mapping[str, Any]] | None) -> List[bool] | None:
    """One flag per table cell of the HTML: whether the printed page shows it.

    The browser reports the cells of the page after its scripts ran. They are
    trusted only if they are the HTML's own cells in the same order; a script
    that added, removed or rewrote cells leaves nothing to line the answer up
    with, and every cell is then looked for.
    """
    if browser_cells is None:
        return None
    cells = _all_cells(html)
    if len(cells) != len(browser_cells):
        return None
    for cell, seen in zip(cells, browser_cells):
        if text_key(cell) not in text_key(str(seen.get("text") or "")):
            return None
    return [bool(seen.get("shown", True)) for seen in browser_cells]


def find_browser() -> tuple[str, Path] | None:
    """node, and the installation whose puppeteer opens the pages, if both are here.

    The installation is the one the diagram renderer uses (`npm ci` at the
    repository root): package.json declares puppeteer there.
    """
    try:
        from docs_studio_publish.diagrams import DiagramRenderUnavailable, find_install
        from docs_studio_publish.toolchain import find_executable
    except ImportError:
        return None
    node = find_executable("node")
    try:
        root = find_install(TOOLCHAIN_ROOT)
    except DiagramRenderUnavailable:
        return None
    if not node or not (root / "node_modules/puppeteer/package.json").is_file():
        return None
    return node, root


def _ask_browser(htmls: Sequence[Path], *, timeout: int = 600) -> List[Any] | None:
    """What `printed_cells.mjs` reports for each file, or None without a browser.

    One entry per file, `{"cells": [...], "text": "..."}`, either of which may be
    None for a file the browser could not open.
    """
    found = find_browser()
    if found is None:
        return None
    node, root = found
    from docs_studio_publish.process import run_hidden

    spec = {"installRoot": str(root), "files": [str(html) for html in htmls]}
    with tempfile.TemporaryDirectory(prefix="docs-studio-printed-cells-") as tmp:
        spec_path = Path(tmp) / "printed_cells.json"
        spec_path.write_text(json.dumps(spec), encoding="utf-8")
        try:
            completed = run_hidden(
                [node, str(PRINTED_CELLS_SCRIPT), str(spec_path)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=timeout,
                cwd=str(root),
            )
        except (OSError, subprocess.TimeoutExpired):
            return None
    try:
        files = json.loads(completed.stdout or "")["files"]
    except (json.JSONDecodeError, KeyError, TypeError):
        return None
    if not isinstance(files, list) or len(files) != len(htmls):
        return None
    return [entry if isinstance(entry, dict) else {} for entry in files]


class Printed(NamedTuple):
    """An HTML export's page as printed: which table cells it shows, and its text.

    Either is None when unknown, and the check then goes by the file instead:
    every cell looked for, repeats counted against the file's text.
    """

    cells: List[bool] | None
    text: str | None


def read_printed(htmls: Sequence[Path]) -> Dict[Path, Printed | None]:
    """Each HTML export's page as the PDF engine opens it: print media, scripts run.

    A template may hide table cells on paper on purpose, or copy text when the
    page opens, and only the page can say so. None for an export means there was
    no browser to ask.
    """
    result: Dict[Path, Printed | None] = {html: None for html in htmls}
    present = [html for html in htmls if html.is_file()]
    answers = _ask_browser(present) if present else None
    if answers is None:
        return result
    for html, answer in zip(present, answers):
        text = answer.get("text")
        result[html] = Printed(
            cells=align_printed(html.read_text(encoding="utf-8"), answer.get("cells")),
            text=text if isinstance(text, str) else None,
        )
    return result


class _CodeCollector(HTMLParser):
    """Collects the text of every <pre>, one block per outermost <pre>."""

    _SKIPPED = {"script", "style", "template"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.blocks: List[List[str]] = []
        self._depth = 0
        self._skipping = 0

    def handle_starttag(self, tag: str, attrs: Any) -> None:
        if tag in self._SKIPPED:
            self._skipping += 1
        elif tag == "pre":
            if not self._depth:
                self.blocks.append([])
            self._depth += 1

    def handle_endtag(self, tag: str) -> None:
        if tag in self._SKIPPED:
            self._skipping = max(0, self._skipping - 1)
        elif tag == "pre" and self._depth:
            self._depth -= 1

    def handle_data(self, data: str) -> None:
        if self._depth and not self._skipping:
            self.blocks[-1].append(data)


class _TextCollector(HTMLParser):
    """Collects the text a browser shows: none of the head, scripts or styles."""

    _SKIPPED = {"head", "script", "style", "template"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.pieces: List[str] = []
        self._skipping = 0

    def handle_starttag(self, tag: str, attrs: Any) -> None:
        if tag in self._SKIPPED:
            self._skipping += 1

    def handle_endtag(self, tag: str) -> None:
        if tag in self._SKIPPED:
            self._skipping = max(0, self._skipping - 1)

    def handle_data(self, data: str) -> None:
        if not self._skipping:
            self.pieces.append(data)


def visible_text(html: str) -> str:
    """The text of an HTML document's body, as a browser would show it."""
    collector = _TextCollector()
    collector.feed(html)
    collector.close()
    return " ".join(collector.pieces)


def code_lines(html: str) -> List[str]:
    """The non-blank lines of every code block (<pre>) in an HTML document."""
    collector = _CodeCollector()
    collector.feed(html)
    collector.close()
    lines = (normalise(line) for block in collector.blocks for line in "".join(block).splitlines())
    return [line for line in lines if line]


# Characters that print nothing, so they are never in the extracted text.
_INVISIBLE = dict.fromkeys(map(ord, "­​‌‍⁠﻿"))
# export.css prints a link's address after it (`a[href^="http"]::after`), which
# puts text in the PDF that the HTML cell does not have.
_PRINTED_LINK_TARGET = re.compile(r"\(https?://[^()]*\)")
# Neither half of a cell split over a page break is shorter than this; below it,
# two fragments found on adjacent pages are as likely to be chance as a split.
_MIN_SPLIT_PART = 4


def text_key(text: str) -> str:
    """Text reduced to what survives printing and extraction unchanged.

    No whitespace (see `contains_marker`); no case, because the stylesheet sets
    table headers in capitals; compatibility forms folded, because a PDF may
    extract a ligature as one character; printed link addresses dropped.
    """
    text = unicodedata.normalize("NFKC", text).translate(_INVISIBLE)
    return _PRINTED_LINK_TARGET.sub("", squeeze(text)).casefold()


def _longest(key: str, text: str, *, prefix: bool) -> int:
    """The length of the longest prefix (or suffix) of key found in text.

    Being found is monotone in the length -- a shorter prefix of a found prefix
    is found too -- so a binary search gives the answer.
    """
    low, high = 0, len(key)
    while low < high:
        mid = (low + high + 1) // 2
        part = key[:mid] if prefix else key[len(key) - mid:]
        if part in text:
            low = mid
        else:
            high = mid - 1
    return low


def _find_texts(texts: Sequence[str], pages: Sequence[str]) -> tuple[List[str], List[str]]:
    """Which texts are not in the pages, and which a page break split.

    A text is present when it is on one page. Text that runs over a page break
    leaves its first lines on one page and the rest on the next, with the
    running footer and header between them; it is present if its opening is on
    one page and the rest of it on the next, with nothing lost between, and it
    is listed as split. Anything else is missing.
    """
    page_keys = [text_key(page) for page in pages]
    missing: List[str] = []
    split: List[str] = []
    for text in texts:
        key = text_key(text)
        if not key or any(key in page for page in page_keys):
            continue
        for before, after in zip(page_keys, page_keys[1:]):
            head = _longest(key, before, prefix=True)
            tail = _longest(key, after, prefix=False)
            if head + tail >= len(key) and min(head, tail) >= _MIN_SPLIT_PART:
                split.append(text)
                break
        else:
            missing.append(text)
    return missing, split


def check_table_cells(cells: Sequence[str], pages: Sequence[str]) -> Dict[str, Any]:
    """Which table cells are not in the PDF's text, and which a page break split.

    Missing is a row that is not there, or a cell that lost a line. Split is a
    row that runs over a page break with nothing lost.
    """
    missing, split = _find_texts(cells, pages)
    return {"cells": len(cells), "missing": missing, "split": split}


def _line_keys(page: str) -> tuple[str, frozenset[int]]:
    """A page's text as one key, with the offsets at which its lines start."""
    key = ""
    starts = set()
    for line in page.splitlines():
        starts.add(len(key))
        key += text_key(line)
    return key, frozenset(starts)


def _begins_a_line(key: str, pages: Sequence[tuple[str, frozenset[int]]]) -> bool:
    for text, starts in pages:
        at = text.find(key)
        while at != -1:
            if at in starts:
                return True
            at = text.find(key, at + 1)
    return False


def check_code_lines(lines: Sequence[str], pages: Sequence[str]) -> Dict[str, Any]:
    """Which lines of the code blocks are not in the PDF's text, or not on their own.

    A code block may run over any number of pages, so its lines are looked for
    one at a time; a long line wrapped and split over a page break is present.
    A line that is there but begins no line of the PDF ran on from the line
    before it: joined.
    """
    missing, split = _find_texts(lines, pages)
    pages_by_line = [_line_keys(page) for page in pages]
    absent = set(missing) | set(split)
    joined = [
        line
        for line in lines
        if line not in absent and text_key(line) and not _begins_a_line(text_key(line), pages_by_line)
    ]
    return {"lines": len(lines), "missing": missing, "split": split, "joined": joined}


# Shorter text is too likely to turn up again inside other words to count.
_MIN_REPEAT_KEY = 20


def repeated_texts(
    texts: Sequence[str], pages: Sequence[str], html: str, printed_text: str | None = None
) -> List[str]:
    """The texts the PDF prints more often than the page it was printed from holds them.

    The page is `printed_text`, what the browser shows once the template's
    scripts ran, when there is one; otherwise the HTML export's own text. A
    script may copy text the file holds once, and then the page rightly shows it
    twice; paged.js printing a block twice is not in the page at all.
    """
    printed = text_key("\n".join(pages))
    source = text_key(printed_text if printed_text is not None else visible_text(html))
    seen = set()
    repeated: List[str] = []
    for text in texts:
        key = text_key(text)
        if len(key) < _MIN_REPEAT_KEY or key in seen:
            continue
        seen.add(key)
        if printed.count(key) > source.count(key):
            repeated.append(text)
    return repeated


_DIGITS = re.compile(r"\d+")


def blank_pages(pages: Sequence[str], pictures: Sequence[bool] | None = None) -> List[int]:
    """The pages, numbered from 1, that print nothing but the running header and footer.

    The running header and footer are the lines on more than half of the pages,
    page numbers aside. A page with a picture on it is not blank, whatever its
    text.
    """
    shapes = [
        {_DIGITS.sub("#", squeeze(line)) for line in page.splitlines() if line.strip()}
        for page in pages
    ]
    seen = Counter(shape for page in shapes for shape in page)
    furniture = {shape for shape, count in seen.items() if count > len(pages) / 2}
    pictures = list(pictures) if pictures is not None else [False] * len(pages)
    return [
        number
        for number, (page, picture) in enumerate(zip(shapes, pictures), 1)
        if not picture and not page - furniture
    ]


def has_pictures(page: Any) -> bool:
    """Whether a pypdf page draws an image or another external object."""
    resources = page.get("/Resources")
    if resources is None:
        return False
    xobjects = resources.get_object().get("/XObject")
    return bool(xobjects is not None and xobjects.get_object())


def inspect(path: Path, markers: tuple[str, ...], printed: Printed | None = None) -> Dict[str, Any]:
    """What one PDF contains; `printed` is its HTML export's page from `read_printed`."""
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    pages = [page.extract_text() or "" for page in reader.pages]
    html = html_export_for(path)
    source = html.read_text(encoding="utf-8") if html.is_file() else None
    shown = printed.cells if printed is not None else None
    printed_text = printed.text if printed is not None else None
    text = normalise("\n".join(pages))
    # Extraction turns glyph positions back into characters, so where a line
    # broke can move a space without any word changing. The second digest
    # ignores whitespace entirely, which is the invariant that actually says
    # "these two PDFs say the same thing".
    squeezed = squeeze(text)
    return {
        "name": path.name,
        "bytes": path.stat().st_size,
        "kb": round(path.stat().st_size / 1024, 1),
        "pages": len(pages),
        "text": text,
        "text_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
        "words_sha256": hashlib.sha256(squeezed.encode("utf-8")).hexdigest(),
        "text_length": len(text),
        "markers": {marker: contains_marker(text, marker) for marker in markers},
        # Named rather than counted, so a failure says which diagram type leaked.
        "diagram_source": [
            marker for marker in DEFAULT_FORBIDDEN_MARKERS if contains_marker(text, marker)
        ],
        # Proves the running-header/footer margin boxes in export.css paginated:
        # "N of M" is generated by counter(page)/counter(pages), which only a
        # paged-media engine produces.
        "page_furniture": bool(re.search(r"\b\d+ of \d+\b", text)),
        # None when there is no HTML export to compare with, which is a failure
        # of its own: the PDF's tables and code blocks cannot be checked.
        "table_cells": (
            dict(
                html=html.name,
                hidden=hidden_cells(source, shown),
                **check_table_cells(table_cells(source, shown), pages),
            )
            if source is not None
            else None
        ),
        "code_lines": (
            dict(html=html.name, **check_code_lines(code_lines(source), pages))
            if source is not None
            else None
        ),
        "repeated": (
            repeated_texts(table_cells(source) + code_lines(source), pages, source, printed_text)
            if source is not None
            else None
        ),
        "blank_pages": blank_pages(pages, [has_pictures(page) for page in reader.pages]),
    }


def main(argv: List[str] | None = None) -> int:
    # The report quotes document text. Escape what the console cannot encode
    # (a redirected Windows console is cp1252, which has no arrow) rather than
    # stop halfway through the report.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="backslashreplace")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--markers", nargs="*", default=list(DEFAULT_MARKERS))
    parser.add_argument(
        "--corpus-markers",
        nargs="*",
        default=list(DEFAULT_CORPUS_MARKERS),
        help="Text that must appear in at least one of the PDFs, not in all of them",
    )
    parser.add_argument("--json", type=Path, default=None)
    parser.add_argument("--compare", type=Path, default=None, help="A --json record to diff against")
    args = parser.parse_args(argv)

    pdfs = sorted(args.directory.glob("*.pdf"))
    if not pdfs:
        print(f"no PDFs in {args.directory}", file=sys.stderr)
        return 1

    markers = tuple(args.markers) + tuple(args.corpus_markers)
    printed = read_printed([html_export_for(path) for path in pdfs])
    records = [inspect(path, markers, printed[html_export_for(path)]) for path in pdfs]
    corpus_missing = [
        marker
        for marker in args.corpus_markers
        if not any(record["markers"].get(marker) for record in records)
    ]

    print(f"{'document':44s} {'KB':>8s} {'pages':>6s}  furniture  {'cells':>9s}  {'code':>9s}  markers")
    exit_code = 0
    for record in records:
        missing = [m for m in args.markers if not record["markers"].get(m)]
        also = [m for m in args.corpus_markers if record["markers"].get(m)]
        marker_state = "all" if not missing else "MISSING " + ", ".join(missing)
        if also:
            marker_state += " + " + ", ".join(also)
        if record["diagram_source"]:
            marker_state += " + DIAGRAM SOURCE: " + ", ".join(record["diagram_source"])
        cells = record["table_cells"]
        code = record["code_lines"]
        if cells is None or code is None:
            cell_state = code_state = "NO HTML"
        else:
            cell_state = f"{cells['cells'] - len(cells['missing'])}/{cells['cells']}"
            code_state = f"{code['lines'] - len(code['missing'])}/{code['lines']}"
        print(
            f"{record['name']:44s} {record['kb']:>8.1f} {record['pages']:>6d}  "
            f"{'yes' if record['page_furniture'] else 'NO ':>9s}  {cell_state:>9s}  {code_state:>9s}  "
            f"{marker_state}"
        )
        if cells is None or code is None:
            print(
                f"    no {html_export_for(Path(record['name'])).name} beside it: "
                "its table cells and code blocks are unchecked"
            )
        else:
            for cell in cells["missing"]:
                print(f"    table cell missing from the PDF: {cell[:100]!r}")
            for cell in cells["split"]:
                print(f"    table cell split over a page break: {cell[:100]!r}")
            if cells["hidden"]:
                shown = ", ".join(repr(cell[:40]) for cell in cells["hidden"][:6])
                print(f"    {len(cells['hidden'])} table cell(s) hidden on paper, not looked for: {shown}")
            for line in code["missing"]:
                print(f"    code line missing from the PDF: {line[:100]!r}")
            for line in code["joined"]:
                print(f"    code line run together with the one before it: {line[:100]!r}")
            for text in record["repeated"]:
                print(f"    printed more often than the HTML export has it: {text[:100]!r}")
        for number in record["blank_pages"]:
            print(f"    page {number} is blank: it prints only the running header and footer")
        if (
            missing
            or not record["page_furniture"]
            or record["diagram_source"]
            or cells is None
            or code is None
            or cells["missing"]
            or code["missing"]
            or code["joined"]
            or record["repeated"]
            or record["blank_pages"]
        ):
            exit_code = 1

    if corpus_missing:
        print(f"no document contains {', '.join(corpus_missing)}")
        exit_code = 1

    if any(page is None for page in printed.values()):
        print(
            "no browser to open the pages with (node, and `npm ci` at the repository root): "
            "every table cell was looked for, and repeats counted against the HTML files"
        )

    if args.compare and args.compare.exists():
        previous = {r["name"]: r for r in json.loads(args.compare.read_text(encoding="utf-8"))}
        print("\ncomparison against", args.compare)
        for record in records:
            before = previous.get(record["name"])
            if not before:
                print(f"  {record['name']:44s} NEW (absent from baseline)")
                continue
            same_text = before["text_sha256"] == record["text_sha256"]
            same_words = before.get("words_sha256") == record["words_sha256"]
            same_pages = before["pages"] == record["pages"]
            delta = record["bytes"] - before["bytes"]
            if same_text:
                verdict = "identical text"
            elif same_words:
                verdict = "identical words, whitespace only"
            else:
                verdict = "WORDS CHANGED"
                exit_code = 1
            if not same_pages:
                verdict += f" / PAGES {before['pages']}->{record['pages']}"
                exit_code = 1
            print(
                f"  {record['name']:44s} {verdict}; pages {record['pages']}, "
                f"bytes {delta:+d} ({before['kb']:.1f} -> {record['kb']:.1f} KB)"
            )
            if not same_text and before.get("text"):
                for line in describe_text_difference(before["text"], record["text"]):
                    print(f"      {line}")

    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(records, indent=2), encoding="utf-8")
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
