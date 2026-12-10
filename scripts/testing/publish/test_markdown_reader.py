"""Tests for the markdown dialect pandoc reads source documents in.

The governance corpus writes a list directly under a bold label, with no blank
line between them:

    **Use this pattern when**
    - You are creating or changing a system-to-system integration.

Pandoc's default markdown reader requires a blank line before a list, so it read
that as one paragraph and every published DOCX, HTML and PDF showed the label and
its items run together on one line. The build now names its reader explicitly,
with `lists_without_preceding_blankline`, in the one place every export of source
markdown takes its argv from.

The same corpus ends some lines in two spaces, markdown's hard line break. Under
the old reader those breaks were what put each run-together item on a line of
its own; once the items became a list, each break sat at the very end of a list
item, and Word shows a break there as an empty line inside the item. CommonMark
ignores a hard break at the end of a block for exactly that reason, and the build
now drops it with a Lua filter that every export runs. A break between two lines
of one paragraph is the author's and stays.

The argv tests need nothing installed. The rendering tests run the pinned pandoc
for real and read the export back, because the property that matters is what a
reader of the document sees, and only pandoc can say how pandoc read it.
"""

import importlib.util
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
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

from docs_studio_publish.process import run_hidden  # noqa: E402

PANDOC = shutil.which("pandoc")
READER_FLAG = "--from=markdown+lists_without_preceding_blankline"

# Shaped like PAT-001: a bold label, then its list on the very next line. The
# ordered list and the trailing paragraph are there so a reader that swallowed
# one list into the label could not pass by finding the other.
LABELLED_LISTS = """# Labelled lists

**Use this pattern when**
- You are creating or changing a system-to-system integration.
- You can represent the integration as an API-style interface.

**Steps**
1. Register the API.
2. Publish the contract.

A closing paragraph that wraps onto a second line which mentions a range like
2020 - 2026 mid-line, and must stay one paragraph.
"""


# Shaped like PAT-007's `**Key decisions**`: the label and every item end in two
# spaces. The last paragraph keeps a hard break between its two lines, which is
# the one place a hard break means something.
TRAILING_BREAKS = (
    "# Trailing breaks\n"
    "\n"
    "**Key decisions**  \n"
    "- Keep the gateway stateless.  \n"
    "- Version the contract.  \n"
    "\n"
    "A paragraph that ends in a hard break.  \n"
    "\n"
    "First line of an address  \n"
    "Second line of an address\n"
)

TRAILING_BREAK_FILTER_NAME = "drop_trailing_line_breaks.lua"


class RecordedRun:
    """Stand-in for `run_hidden` that records argv instead of spawning anything."""

    def __init__(self):
        self.calls: list[list[str]] = []

    def __call__(self, command, **kwargs):
        self.calls.append([str(part) for part in command])
        return subprocess.CompletedProcess(command, 0, "", "")


class ReaderNamedInEveryExportTests(unittest.TestCase):
    """Every export of source markdown tells pandoc which reader to use."""

    def export_argv(self, fmt: str) -> list[str]:
        runner = RecordedRun()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with mock.patch.object(BUILD, "run_hidden", runner), mock.patch.object(
                BUILD.shutil, "which", return_value="pandoc.exe"
            ):
                result = BUILD.branded_pandoc_export(
                    root / "doc.md", root / f"doc.{fmt}", fmt
                )
        self.assertEqual(result, f"ok:{fmt}:pandoc")
        self.assertEqual(len(runner.calls), 1)
        return runner.calls[0]

    def test_docx_export_names_the_reader(self):
        self.assertIn(READER_FLAG, self.export_argv("docx"))

    def test_html_export_names_the_reader(self):
        self.assertIn(READER_FLAG, self.export_argv("html"))

    def test_branded_html_shared_with_the_pdf_names_the_reader(self):
        argv = BUILD.branded_html_command("pandoc.exe", Path("doc.md"), Path("doc.html"))
        self.assertIn(READER_FLAG, argv)

    def test_reader_is_named_once(self):
        # A second --from later in argv would silently win over the first.
        for argv in (
            self.export_argv("docx"),
            self.export_argv("html"),
            BUILD.branded_html_command("pandoc.exe", Path("doc.md"), Path("doc.html")),
        ):
            readers = [arg for arg in argv if arg.startswith(("--from", "-f", "--read", "-r"))]
            self.assertEqual(readers, [READER_FLAG], argv)

    def test_every_export_runs_the_trailing_break_filter(self):
        for argv in (
            self.export_argv("docx"),
            self.export_argv("html"),
            BUILD.branded_html_command("pandoc.exe", Path("doc.md"), Path("doc.html")),
        ):
            filters = [arg for arg in argv if arg.startswith("--lua-filter=")]
            self.assertEqual(len(filters), 1, argv)
            named = Path(filters[0].split("=", 1)[1])
            self.assertEqual(named.name, TRAILING_BREAK_FILTER_NAME, argv)
            self.assertTrue(named.is_file(), named)

    def test_input_and_output_keep_their_positions(self):
        # Other tests and tools read argv[1] and argv[3] as the input and output.
        argv = self.export_argv("docx")
        self.assertTrue(argv[1].endswith("doc.md"), argv)
        self.assertEqual(argv[2], "-o")
        self.assertTrue(argv[3].endswith("doc.docx"), argv)


def _text(inlines) -> str:
    """Flatten a pandoc AST fragment to its visible text."""
    if isinstance(inlines, dict):
        kind = inlines.get("t")
        if kind == "Str":
            return inlines["c"]
        if kind in ("Space", "SoftBreak", "LineBreak"):
            return " "
        return _text(inlines.get("c", []))
    if isinstance(inlines, list):
        return "".join(_text(item) for item in inlines)
    return ""


def _blocks(node):
    """Every block in a pandoc AST, depth first."""
    if isinstance(node, dict) and "t" in node:
        yield node
        yield from _blocks(node.get("c", []))
    elif isinstance(node, list):
        for item in node:
            yield from _blocks(item)


@unittest.skipIf(PANDOC is None, "pandoc is not installed")
class LabelledListRendersAsAListTests(unittest.TestCase):
    """A list directly under a bold label reaches the reader as a list."""

    def read_back(self, fmt: str) -> list:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "labelled_lists.md"
            source.write_text(LABELLED_LISTS, encoding="utf-8")
            out = root / f"labelled_lists.{fmt}"
            result = BUILD.branded_pandoc_export(source, out, fmt)
            self.assertEqual(result, f"ok:{fmt}:pandoc")
            read = run_hidden(
                [PANDOC, str(out), "-f", fmt, "-t", "json"],
                check=True,
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=120,
            )
        return json.loads(read.stdout)["blocks"]

    def assert_lists_survive(self, blocks: list) -> None:
        # Membership rather than equality: the branded exports carry a table of
        # contents, which pandoc reads back as a list of its own.
        bullets = [
            [_text(item) for item in b["c"]] for b in _blocks(blocks) if b["t"] == "BulletList"
        ]
        self.assertIn(
            [
                "You are creating or changing a system-to-system integration.",
                "You can represent the integration as an API-style interface.",
            ],
            bullets,
        )

        ordered = [
            [_text(item) for item in b["c"][1]]
            for b in _blocks(blocks)
            if b["t"] == "OrderedList"
        ]
        self.assertIn(["Register the API.", "Publish the contract."], ordered)

        paragraphs = [_text(b["c"]) for b in _blocks(blocks) if b["t"] == "Para"]
        self.assertIn("Use this pattern when", paragraphs)
        self.assertIn("Steps", paragraphs)
        for text in paragraphs:
            self.assertNotIn("Use this pattern when -", text)
            self.assertNotIn("Steps 1.", text)
        closing = [text for text in paragraphs if text.startswith("A closing paragraph")]
        self.assertEqual(len(closing), 1, paragraphs)
        self.assertTrue(closing[0].endswith("must stay one paragraph."), closing)

    def test_docx(self):
        self.assert_lists_survive(self.read_back("docx"))

    def test_html_shared_with_the_pdf(self):
        self.assert_lists_survive(self.read_back("html"))


@unittest.skipIf(PANDOC is None, "pandoc is not installed")
class TrailingLineBreakTests(unittest.TestCase):
    """A hard break at the end of a block is dropped; one inside a block is kept."""

    def export(self, fmt: str, root: Path) -> Path:
        source = root / "trailing_breaks.md"
        source.write_text(TRAILING_BREAKS, encoding="utf-8")
        out = root / f"trailing_breaks.{fmt}"
        self.assertEqual(BUILD.branded_pandoc_export(source, out, fmt), f"ok:{fmt}:pandoc")
        return out

    def test_docx_has_no_paragraph_ending_in_a_break(self):
        with tempfile.TemporaryDirectory() as tmp:
            with zipfile.ZipFile(self.export("docx", Path(tmp))) as docx:
                xml = docx.read("word/document.xml").decode("utf-8")
        # What Word draws as an empty line: a break that is the last run of a
        # paragraph. List items are paragraphs in WordprocessingML.
        trailing = re.findall(r"<w:br\s*/>\s*</w:r>\s*</w:p>", xml)
        self.assertEqual(trailing, [])
        # The address keeps its break, so the filter did not drop them all.
        self.assertEqual(len(re.findall(r"<w:br\s*/>", xml)), 1, xml)

    def test_html_shared_with_the_pdf_has_no_block_ending_in_a_break(self):
        with tempfile.TemporaryDirectory() as tmp:
            html = self.export("html", Path(tmp)).read_text(encoding="utf-8")
        body = html.split("<body", 1)[1]
        self.assertEqual(re.findall(r"<br\s*/?>\s*</(?:p|li)>", body), [])
        self.assertRegex(body, r"First line of an address<br\s*/?>\s*Second line")

    def test_items_and_text_are_unchanged(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = self.export("docx", Path(tmp))
            read = run_hidden(
                [PANDOC, str(out), "-f", "docx", "-t", "json"],
                check=True,
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=120,
            )
        blocks = json.loads(read.stdout)["blocks"]
        bullets = [
            [_text(item) for item in b["c"]] for b in _blocks(blocks) if b["t"] == "BulletList"
        ]
        self.assertIn(["Keep the gateway stateless.", "Version the contract."], bullets)
        paragraphs = [_text(b["c"]) for b in _blocks(blocks) if b["t"] == "Para"]
        self.assertIn("Key decisions", paragraphs)
        self.assertIn("A paragraph that ends in a hard break.", paragraphs)
        self.assertIn("First line of an address Second line of an address", paragraphs)


if __name__ == "__main__":
    unittest.main()
