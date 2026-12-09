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

It also checks that every table cell of the HTML export the build writes beside
each PDF (`<name>.export.html`, the same HTML the PDF engine prints) is in the
PDF's text. paged.js can drop a table row, or a line of one, at a page break,
and nothing else here notices: the brand, the contents and the footer survive.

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
import sys
import unicodedata
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Dict, List, Sequence

# Chosen so a missing stylesheet, a missing table of contents and a missing
# running footer each fail a distinct check rather than all showing up as
# "smaller file". Every document must carry all three.
DEFAULT_MARKERS = ("ArchPort", "Table of Contents", "CONFIDENTIAL")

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


def table_cells(html: str) -> List[str]:
    """The text of every non-empty table cell in an HTML document."""
    collector = _CellCollector()
    collector.feed(html)
    collector.close()
    cells = (normalise("".join(pieces)) for pieces in collector.cells)
    return [cell for cell in cells if cell]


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


def check_table_cells(cells: Sequence[str], pages: Sequence[str]) -> Dict[str, Any]:
    """Which table cells are not in the PDF's text, and which a page break split.

    A cell is present when its text is on one page. A row that runs over a page
    break leaves each cell's first lines on one page and the rest on the next,
    with the running footer and header between them; such a cell is present if
    its opening is on one page and the rest of it on the next, with nothing lost
    between, and it is listed as split. Anything else is missing: a row that is
    not there, or a cell that lost a line.
    """
    page_keys = [text_key(page) for page in pages]
    missing: List[str] = []
    split: List[str] = []
    for cell in cells:
        key = text_key(cell)
        if not key or any(key in page for page in page_keys):
            continue
        for before, after in zip(page_keys, page_keys[1:]):
            head = _longest(key, before, prefix=True)
            tail = _longest(key, after, prefix=False)
            if head + tail >= len(key) and min(head, tail) >= _MIN_SPLIT_PART:
                split.append(cell)
                break
        else:
            missing.append(cell)
    return {"cells": len(cells), "missing": missing, "split": split}


def inspect(path: Path, markers: tuple[str, ...]) -> Dict[str, Any]:
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    pages = [page.extract_text() or "" for page in reader.pages]
    html = html_export_for(path)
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
        # of its own: the PDF's tables cannot be checked.
        "table_cells": (
            dict(
                html=html.name,
                **check_table_cells(table_cells(html.read_text(encoding="utf-8")), pages),
            )
            if html.is_file()
            else None
        ),
    }


def main(argv: List[str] | None = None) -> int:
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
    records = [inspect(path, markers) for path in pdfs]
    corpus_missing = [
        marker
        for marker in args.corpus_markers
        if not any(record["markers"].get(marker) for record in records)
    ]

    print(f"{'document':44s} {'KB':>8s} {'pages':>6s}  furniture  {'cells':>9s}  markers")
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
        if cells is None:
            cell_state = "NO HTML"
        else:
            cell_state = f"{cells['cells'] - len(cells['missing'])}/{cells['cells']}"
        print(
            f"{record['name']:44s} {record['kb']:>8.1f} {record['pages']:>6d}  "
            f"{'yes' if record['page_furniture'] else 'NO ':>9s}  {cell_state:>9s}  {marker_state}"
        )
        if cells is None:
            print(f"    no {html_export_for(Path(record['name'])).name} beside it: its table cells are unchecked")
        else:
            for cell in cells["missing"]:
                print(f"    table cell missing from the PDF: {cell[:100]!r}")
            for cell in cells["split"]:
                print(f"    table cell split over a page break: {cell[:100]!r}")
        if (
            missing
            or not record["page_furniture"]
            or record["diagram_source"]
            or cells is None
            or cells["missing"]
        ):
            exit_code = 1

    if corpus_missing:
        print(f"no document contains {', '.join(corpus_missing)}")
        exit_code = 1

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
