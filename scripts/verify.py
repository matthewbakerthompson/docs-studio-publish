"""Run the repository's whole verification cycle in one process, and report once.

Every agent and every person working here has been running some subset of: the
test suite, a `--with-pandoc` build, a diagram re-render, a mermaid parse check,
an internal-link check, and a PDF content extraction. Six commands, six
terminals, run repeatedly and in different combinations, each one answering a
fraction of the question "is this tree good?".

This answers the whole question in one invocation:

    python scripts/verify.py

It is one process. Nothing is chained, nothing is shelled out that does not have
to be: the mermaid and link checks are pure Python, the test suite runs in-process
through `pytest.main`, the PDF check imports `check_pdf_quality`, and the two
phases that genuinely need another program -- the diagram renderer and the
document build -- go through `run_hidden`, so no console window appears.

Phases can be skipped, and the default is that none are. A skip is always printed
with its reason, because a report that quietly leaves something out is worse than
no report: the reader believes they verified more than they did. The same applies
to the diagram phase, which skips work when no mermaid source has changed and
says so.

Exit codes, chosen to be actionable and to keep the conventions the build already
established:

    0  everything requested passed
    1  a verification phase failed
    2  the model quality gate failed          (build convention)
    3  a branded export downgraded            (build convention, --strict-exports)
    4  a phase could not run at all, nothing else failed
    5  the PDF was not rendered by the pinned engine (build convention, code 4)

The build's toolchain-drift code is 4 and this script's 4 already means "a phase
could not run", so the refusal is reported under its own code rather than
renumbered or flattened into a generic failure. A pinned-engine refusal is the
most specific thing a build can say -- the pins are what governance approved the
published appearance against -- and reading it as "the build failed" sends the
reader looking for the wrong cause.
"""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
import re
import subprocess
import sys
import time
import urllib.parse
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]

for _extra in (str(REPO_ROOT), str(REPO_ROOT / "scripts"), str(REPO_ROOT / "scripts/tools")):
    if _extra not in sys.path:
        sys.path.insert(0, _extra)

from docs_studio_publish.process import run_hidden  # noqa: E402
from governance_checkout import build_config, locate, missing_message  # noqa: E402

BUILD_SCRIPT = REPO_ROOT / "scripts/build_single_source_doc_system.py"

#: The governance repository this run builds and checks, set by main(). The
#: build writes its outputs there, so the PDF phase reads them there too.
GOVERNANCE_ROOT: Path | None = None


def documents_dir() -> Path:
    return (GOVERNANCE_ROOT or REPO_ROOT) / "artifacts/doc_system/documents"

STATUS_OK = "ok"
STATUS_FAILED = "failed"
STATUS_SKIPPED = "skipped"
STATUS_UNAVAILABLE = "unavailable"

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_QUALITY_GATE = 2
EXIT_STRICT_EXPORTS = 3
EXIT_UNAVAILABLE = 4
EXIT_TOOLCHAIN_DRIFT = 5

# What the build script exits with, and what this script exits with for the same
# finding. Two of the three are shared verbatim; the third cannot be, because the
# build's 4 (pinned PDF engine drift) collides with this script's 4 ("a phase
# could not run"). Mapped rather than renumbered on either side: the build's codes
# are a published contract the pipeline branches on, and 4 here already means
# something a caller distinguishes.
BUILD_EXIT_CODES = {
    2: EXIT_QUALITY_GATE,
    3: EXIT_STRICT_EXPORTS,
    4: EXIT_TOOLCHAIN_DRIFT,
}

# Said in the phase summary, so the report names the cause and not only the code.
BUILD_EXIT_SUMMARIES = {
    2: "the model quality gate refused the content",
    3: "a branded export downgraded to a Python exporter",
    4: "the PDF was not rendered by the engine this repository pins",
}

# Diagram types mermaid accepts, used by the parse check so a typo in the first
# line is caught without launching a browser.
MERMAID_DIAGRAM_TYPES = (
    "graph",
    "flowchart",
    "sequenceDiagram",
    "classDiagram",
    "stateDiagram",
    "stateDiagram-v2",
    "erDiagram",
    "journey",
    "gantt",
    "pie",
    "quadrantChart",
    "requirementDiagram",
    "gitGraph",
    "mindmap",
    "timeline",
    "zenuml",
    "sankey-beta",
    "xychart-beta",
    "block-beta",
    "packet-beta",
    "architecture-beta",
    "C4Context",
    "C4Container",
)

MARKDOWN_LINK = re.compile(r"(!?)\[(?P<text>[^\]]*)\]\((?P<target>[^)\s]+)(?:\s+\"[^\"]*\")?\)")
HEADING = re.compile(r"^(#{1,6})\s+(?P<text>.+?)\s*#*$")
FENCE = re.compile(r"^\s*```")


@dataclass
class PhaseResult:
    """One phase's outcome, in the shape the report and the JSON record need."""

    name: str
    status: str
    seconds: float = 0.0
    summary: str = ""
    details: List[str] = field(default_factory=list)
    exit_code: int | None = None

    @property
    def failed(self) -> bool:
        return self.status == STATUS_FAILED

    def to_dict(self) -> Dict[str, Any]:
        return {
            "phase": self.name,
            "status": self.status,
            "seconds": self.seconds,
            "summary": self.summary,
            "details": self.details,
            "exit_code": self.exit_code,
        }


def governance_config() -> Dict[str, Any]:
    """The governance repository's build config, or empty without one."""
    if GOVERNANCE_ROOT is None:
        return {}
    try:
        return build_config(GOVERNANCE_ROOT)
    except (OSError, ValueError):
        return {}


def markdown_files() -> List[Path]:
    """Every markdown file in this repository: its own documentation, which is
    what the link check covers. Governance content is checked in its own
    repository."""
    files = sorted(REPO_ROOT.glob("*.md"))
    files += sorted(p for p in (REPO_ROOT / "docs").rglob("*.md") if p.is_file())
    return files


def published_source_documents() -> List[Path]:
    """Authored documents the build publishes and exports as documents themselves.

    Separate from `markdown_files` because the two are checked for different
    things. These are governance content in the governance repository, and their links are
    written for a document library rather than for a repository browser, so the
    link phase would report breakage that is not there. Their diagrams, though, are
    now rendered into published PDFs -- so the mermaid parse check has to see them,
    and until it did, two of them had never rendered anywhere and nothing said so.

    Read from the build config, so this follows the same declaration the build
    follows instead of a second copy of the glob.
    """
    config = governance_config()
    if not config:
        return []
    source = config.get("source_of_truth") or {}
    profiles = config.get("export_profiles") or {}
    keys = {"patterns": "patterns_glob", "standards": "standards_individual_glob",
            "principles": "principles_individual_glob"}
    files: List[Path] = []
    for collection in profiles.get("include_source_documents") or []:
        pattern = source.get(keys.get(str(collection), ""))
        if pattern:
            files.extend(sorted(GOVERNANCE_ROOT.glob(pattern)))
    return files


def composed_roots() -> List[Path]:
    """Directories holding markdown that is composed into documents elsewhere.

    A template fragment's relative links are written for the document it is
    composed into, so resolving them from where the fragment lives reports
    breakage that does not exist -- and its link targets can be `{{placeholders}}`
    that are not paths at all. Read from the build config rather than hardcoded,
    so moving a root moves the exclusion with it.
    """
    if GOVERNANCE_ROOT is None:
        return []
    engine = governance_config().get("template_engine", {})
    declared = [engine.get("fragments_root"), engine.get("chunks_root")]
    return [GOVERNANCE_ROOT / root for root in declared if root]


def slugify_heading(text: str) -> str:
    """GitHub's anchor slug, closely enough to be useful.

    Inline markdown is stripped, then everything that is not a word character or
    a hyphen goes, and spaces become hyphens. Deliberately approximate -- see the
    link phase for why anchor misses are reported rather than failed.
    """
    text = re.sub(r"`([^`]*)`", r"\1", text)
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"[*_~]", "", text)
    slug = re.sub(r"[^\w\- ]", "", text.lower())
    return slug.strip().replace(" ", "-")


def without_fences(text: str) -> str:
    """The prose only. A mermaid node label or a shell sample is not a link."""
    kept: List[str] = []
    in_fence = False
    for line in text.splitlines():
        if FENCE.match(line):
            in_fence = not in_fence
            kept.append("")
            continue
        kept.append("" if in_fence else line)
    return "\n".join(kept)


def mermaid_blocks(path: Path) -> Tuple[List[str], List[str]]:
    """Return (blocks, problems) for one markdown file.

    The fences are found by `docs_studio_publish.diagrams`, which is what the build
    renders from, so this check and the renderer cannot disagree about which fences
    are diagrams. They used to: this file matched `\u0060\u0060\u0060mermaid`
    anywhere, which includes the example inside a wider fence in a document that
    explains how to write one.

    What stays here is the judgement -- unclosed, empty, unknown type, tabbed --
    because that is checking, not finding, and it is cheap enough to run on every
    markdown file in the repository without launching anything.
    """
    from docs_studio_publish.diagrams import find_diagrams

    blocks: List[str] = []
    problems: List[str] = []
    for block in find_diagrams(path.read_text(encoding="utf-8"), document=path.name):
        blocks.append(block.source)
        where = f"{path.name} block {block.number} (line {block.first_line + 1})"
        if not block.closed:
            problems.append(f"{where}: fence never closed")
        body = block.source.splitlines()
        first = next((line.strip() for line in body if line.strip()), "")
        if not first:
            problems.append(f"{where}: empty diagram")
        elif not first.startswith(MERMAID_DIAGRAM_TYPES) and not first.startswith("%%"):
            problems.append(f"{where}: unknown diagram type {first.split()[0]!r}")
        if any("\t" in line for line in body):
            problems.append(
                f"{where}: contains a tab, which mermaid rejects in indented blocks"
            )
    return blocks, problems


def phase_mermaid(args: argparse.Namespace) -> PhaseResult:
    """Check every mermaid block is well formed, without launching anything.

    Covers the published source documents as well as the repository's own prose,
    because their diagrams reach a governed PDF. A fence mermaid cannot parse is a
    strict build that refuses, and finding that out here costs no browser.
    """
    total = 0
    files = 0
    problems: List[str] = []
    for path in [*markdown_files(), *published_source_documents()]:
        blocks, found = mermaid_blocks(path)
        if blocks:
            files += 1
            total += len(blocks)
        problems.extend(found)
    if problems:
        return PhaseResult(
            name="mermaid",
            status=STATUS_FAILED,
            summary=f"{len(problems)} problem(s) in {total} block(s)",
            details=problems,
        )
    return PhaseResult(
        name="mermaid",
        status=STATUS_OK,
        summary=f"{total} diagram block(s) in {files} file(s) are well formed",
    )


def phase_links(args: argparse.Namespace) -> PhaseResult:
    """Check internal markdown links and image references resolve.

    Missing files fail. Missing anchors are reported but do not fail, because the
    anchor slug is a reimplementation of GitHub's and a false positive here would
    make the whole cycle cry wolf. External URLs are not fetched: this must run
    offline and must not depend on someone else's uptime.
    """
    heading_slugs: Dict[Path, set[str]] = {}
    for path in markdown_files():
        slugs: set[str] = set()
        in_fence = False
        for line in path.read_text(encoding="utf-8").splitlines():
            if FENCE.match(line):
                in_fence = not in_fence
                continue
            if in_fence:
                continue
            match = HEADING.match(line)
            if match:
                slugs.add(slugify_heading(match.group("text")))
        # Keyed by the resolved path because that is what a link target resolves
        # to, and on Windows the two spellings of a path are not equal.
        heading_slugs[path.resolve()] = slugs

    roots = composed_roots()
    authored = [
        path
        for path in markdown_files()
        if not any(root in path.parents for root in roots)
    ]
    composed = len(markdown_files()) - len(authored)

    checked = 0
    missing_files: List[str] = []
    missing_anchors: List[str] = []
    for path in authored:
        for match in MARKDOWN_LINK.finditer(without_fences(path.read_text(encoding="utf-8"))):
            target = match.group("target")
            if target.startswith(("http://", "https://", "mailto:", "tel:", "data:")):
                continue
            checked += 1
            file_part, _, anchor = target.partition("#")
            file_part = urllib.parse.unquote(file_part)
            if file_part:
                resolved = (path.parent / file_part).resolve()
                if not resolved.exists():
                    missing_files.append(f"{path.name} -> {target}")
                    continue
            else:
                resolved = path.resolve()
            if anchor and resolved.suffix.lower() == ".md":
                slugs = heading_slugs.get(resolved, set())
                if anchor.lower() not in slugs:
                    missing_anchors.append(f"{path.name} -> {target}")

    coverage = f"{len(authored)} authored file(s), {composed} composable fragment(s) excluded"
    details = list(missing_files)
    if missing_anchors:
        details.append(f"{len(missing_anchors)} anchor(s) unresolved, reported only:")
        details.extend(f"  {entry}" for entry in missing_anchors[:20])
    details.append(coverage)
    if missing_files:
        return PhaseResult(
            name="links",
            status=STATUS_FAILED,
            summary=f"{len(missing_files)} of {checked} internal link(s) point at nothing",
            details=details,
        )
    return PhaseResult(
        name="links",
        status=STATUS_OK,
        summary=(
            f"{checked} internal link(s) resolve across {coverage}"
            + (f"; {len(missing_anchors)} anchor(s) unresolved" if missing_anchors else "")
        ),
        details=details,
    )


def phase_tests(args: argparse.Namespace) -> PhaseResult:
    """Run the whole suite in this process, so it costs no extra process."""
    try:
        import pytest
    except ImportError:
        return PhaseResult(
            name="tests",
            status=STATUS_UNAVAILABLE,
            summary="pytest is not installed (python -m pip install pytest)",
        )

    buffer = io.StringIO()
    working_directory = os.getcwd()
    try:
        with contextlib.redirect_stdout(buffer), contextlib.redirect_stderr(buffer):
            code = int(pytest.main([str(REPO_ROOT / "scripts/testing"), "-q"]))
    finally:
        # A test that changes directory and does not change back would otherwise
        # break every phase after this one.
        os.chdir(working_directory)

    output = buffer.getvalue()
    summary = next(
        (line.strip() for line in reversed(output.splitlines()) if "passed" in line or "error" in line),
        f"pytest exited {code}",
    )
    summary = re.sub(r"\s*\[\d+%\]\s*$", "", summary).strip("= ")
    if code == 0:
        return PhaseResult(name="tests", status=STATUS_OK, summary=summary, exit_code=code)
    return PhaseResult(
        name="tests",
        status=STATUS_FAILED,
        summary=summary,
        details=output.splitlines()[-60:],
        exit_code=code,
    )


def phase_diagrams(args: argparse.Namespace) -> PhaseResult:
    """Render every diagram, in one node process, unless nothing changed."""
    import render_mermaid

    try:
        report = render_mermaid.render_all(force=args.force_diagrams)
    except render_mermaid.DiagramRenderError as exc:
        return PhaseResult(name="diagrams", status=STATUS_UNAVAILABLE, summary=str(exc))

    if report.skipped:
        return PhaseResult(
            name="diagrams",
            status=STATUS_SKIPPED,
            summary=f"not re-rendered: {report.reason}",
        )

    lines = report.lines()
    if not report.ok:
        return PhaseResult(
            name="diagrams",
            status=STATUS_FAILED,
            seconds=report.seconds,
            summary=report.reason or "render failed",
            details=lines + ([report.stderr] if report.stderr else []),
        )

    # A diagram is on target when it hits the target width, or when the height cap
    # stopped it: those come out narrower by design, and saying so keeps the check
    # from being quietly disabled for them.
    off_target = [
        f"{entry['name']}: {entry['final'][0]}x{entry['final'][1]}"
        for entry in report.diagrams
        if entry["final"][0] != render_mermaid.TARGET_WIDTH
        and entry["final"][1] != render_mermaid.MAX_HEIGHT
    ]
    capped = sum(1 for e in report.diagrams if e["final"][1] == render_mermaid.MAX_HEIGHT)
    if off_target:
        return PhaseResult(
            name="diagrams",
            status=STATUS_FAILED,
            seconds=report.seconds,
            summary=f"{len(off_target)} diagram(s) missed {render_mermaid.TARGET_WIDTH}px",
            details=off_target + lines,
        )
    return PhaseResult(
        name="diagrams",
        status=STATUS_OK,
        seconds=report.seconds,
        summary=(
            f"{len(report.diagrams)} diagram(s) at {render_mermaid.TARGET_WIDTH}px "
            f"({capped} height-capped) from {report.node_processes} node process, "
            f"{report.browser_launches} browser launch"
        ),
        details=lines,
    )


def phase_build(args: argparse.Namespace) -> PhaseResult:
    """Run the document build, which is the one phase that must be a subprocess.

    In-process would save a process and cost the report: the build script owns
    module-level state, writes to `sys.path`, and exits by raising, so a failure
    inside it would take this reporter down with it.
    """
    if GOVERNANCE_ROOT is None:
        return PhaseResult(name="build", status=STATUS_UNAVAILABLE, summary=missing_message())
    command = [sys.executable, str(BUILD_SCRIPT), "--with-pandoc", "--governance-root", str(GOVERNANCE_ROOT)]
    if args.strict_exports:
        command.append("--strict-exports")
    try:
        completed = run_hidden(
            command,
            cwd=str(GOVERNANCE_ROOT),
            capture_output=True,
            text=True,
            timeout=args.build_timeout,
        )
    except subprocess.TimeoutExpired:
        return PhaseResult(
            name="build",
            status=STATUS_FAILED,
            summary=f"build timed out after {args.build_timeout}s",
        )
    except OSError as exc:
        return PhaseResult(name="build", status=STATUS_UNAVAILABLE, summary=str(exc))

    output = (completed.stdout or "") + (completed.stderr or "")
    routes = next(
        (line.split("Export routes:", 1)[1].strip() for line in output.splitlines() if "Export routes:" in line),
        "no export routes reported",
    )
    if completed.returncode == 0:
        return PhaseResult(
            name="build",
            status=STATUS_OK,
            summary=routes,
            exit_code=0,
        )
    interesting = [
        line
        for line in output.splitlines()
        if any(marker in line for marker in ("WARNING", "Refusing", "error", "Error", "FAIL"))
    ]
    cause = BUILD_EXIT_SUMMARIES.get(completed.returncode, "")
    summary = f"build exited {completed.returncode}"
    if cause:
        summary += f": {cause}"
    return PhaseResult(
        name="build",
        status=STATUS_FAILED,
        summary=f"{summary}; routes {routes}",
        details=interesting[-40:] or output.splitlines()[-40:],
        exit_code=completed.returncode,
    )


def brand_markers_for(governance_root: Path | None) -> Tuple[str, ...]:
    """The text every branded PDF must contain.

    The toolchain's default markers, with its own brand replaced by the
    organization the governance repository names in governance.yaml when it
    brands its exports itself (`paths.export_templates`).
    """
    import check_pdf_quality
    from docs_studio_publish.governance_repo import load_manifest

    markers = tuple(check_pdf_quality.DEFAULT_MARKERS)
    if governance_root is None:
        return markers
    manifest = load_manifest(governance_root)
    if not manifest.rel("export_templates") or not manifest.organization:
        return markers
    brand = check_pdf_quality.DEFAULT_BRAND_MARKER
    return tuple(manifest.organization if m == brand else m for m in markers)


def phase_pdf(args: argparse.Namespace) -> PhaseResult:
    """Extract text from every published PDF and check it is a branded document."""
    import check_pdf_quality

    if GOVERNANCE_ROOT is None:
        return PhaseResult(name="pdf", status=STATUS_UNAVAILABLE, summary=missing_message())
    pdfs = sorted(documents_dir().glob("*.pdf"))
    if not pdfs:
        return PhaseResult(
            name="pdf",
            status=STATUS_UNAVAILABLE,
            summary=f"no PDFs in {documents_dir()}; run without --skip-build",
        )
    # The brand a branded PDF must carry is the governance repository's own,
    # not the toolchain's: its templates name its organization.
    brand_markers = brand_markers_for(GOVERNANCE_ROOT)
    markers = brand_markers + check_pdf_quality.DEFAULT_CORPUS_MARKERS
    # A template may hide table cells on paper, or copy text, when the page
    # opens; the page, opened as the PDF engine opens it, says so. Without a
    # browser the check goes by the HTML export alone.
    printed = check_pdf_quality.read_printed(
        [check_pdf_quality.html_export_for(path) for path in pdfs]
    )
    try:
        records = [
            check_pdf_quality.inspect(path, markers, printed[check_pdf_quality.html_export_for(path)])
            for path in pdfs
        ]
    except ImportError as exc:
        return PhaseResult(name="pdf", status=STATUS_UNAVAILABLE, summary=f"pypdf missing: {exc}")

    problems: List[str] = []
    lines: List[str] = []
    cells_checked = 0
    cells_split = 0
    cells_hidden = 0
    code_checked = 0
    for record in records:
        missing = [m for m in brand_markers if not record["markers"].get(m)]
        cells = record["table_cells"]
        code = record["code_lines"]
        lines.append(
            f"{record['name']:44s} {record['kb']:>8.1f} KB {record['pages']:>3d} pages "
            f"furniture={'yes' if record['page_furniture'] else 'NO'}"
            + (
                f" cells={cells['cells'] - len(cells['missing'])}/{cells['cells']}"
                + (f" split={len(cells['split'])}" if cells["split"] else "")
                + (
                    " hidden=unknown"
                    if cells["hidden"] is None
                    else f" hidden={len(cells['hidden'])}" if cells["hidden"] else ""
                )
                + f" code={code['lines'] - len(code['missing'])}/{code['lines']}"
                if cells is not None and code is not None
                else " cells=unchecked code=unchecked"
            )
            + (f" blank={','.join(map(str, record['blank_pages']))}" if record["blank_pages"] else "")
            + (f" diagram-source={','.join(record['diagram_source'])}" if record["diagram_source"] else "")
        )
        if cells is None or code is None:
            # The HTML export is the text the PDF engine was given; without it
            # there is nothing to hold the PDF's tables and code against.
            problems.append(
                f"{record['name']}: no {check_pdf_quality.html_export_for(Path(record['name'])).name} "
                "beside it, so its table cells and code blocks cannot be checked against the PDF"
            )
        else:
            cells_checked += cells["cells"]
            cells_split += len(cells["split"])
            cells_hidden += len(cells["hidden"] or [])
            code_checked += code["lines"]
            # paged.js drops table rows, and lines of rows, at page breaks. The
            # brand, the contents and the footer all survive that, so without
            # this a PDF missing part of a table passes every other check.
            for cell in cells["missing"]:
                problems.append(
                    f"{record['name']}: table cell missing from the PDF: {cell[:100]!r}"
                )
            # A code block taller than a page lost its lower part the same
            # quiet way: cut off at the bottom of the page it was put on.
            for line in code["missing"]:
                problems.append(
                    f"{record['name']}: code line missing from the PDF: {line[:100]!r}"
                )
            # paged.js carries a highlighted block onto the next page without
            # the newlines between its lines, and prints twice a block it could
            # not place. Every word is still there; only these see it.
            for line in code["joined"]:
                problems.append(
                    f"{record['name']}: code line run together with the one before it: {line[:100]!r}"
                )
            for text in record["repeated"] or []:
                problems.append(
                    f"{record['name']}: printed more often than the HTML export has it: {text[:100]!r}"
                )
        for number in record["blank_pages"]:
            problems.append(
                f"{record['name']}: page {number} is blank: it prints only the running header and footer"
            )
        if missing:
            problems.append(f"{record['name']}: missing {', '.join(missing)}")
        if not record["page_furniture"]:
            problems.append(f"{record['name']}: no paged-media running footer")
        if record["diagram_source"]:
            # The reader got the instructions for drawing the picture instead of
            # the picture. Nothing upstream can see this: the build reports a clean
            # pandoc route either way, and the approval digests deliberately do not
            # follow the rendered bytes. This is where it surfaces.
            problems.append(
                f"{record['name']}: mermaid source is printed as text "
                f"({', '.join(record['diagram_source'])}); the diagram did not render"
            )
    for marker in check_pdf_quality.DEFAULT_CORPUS_MARKERS:
        if not any(record["markers"].get(marker) for record in records):
            problems.append(f"no document contains {marker}")

    pages = sum(record["pages"] for record in records)
    if problems:
        return PhaseResult(
            name="pdf",
            status=STATUS_FAILED,
            summary=f"{len(problems)} problem(s) across {len(records)} PDF(s)",
            details=problems + lines,
        )
    split_note = (
        f" ({cells_split} split over a page break)" if cells_split else ""
    ) + (f" ({cells_hidden} hidden on paper, not looked for)" if cells_hidden else "")
    return PhaseResult(
        name="pdf",
        status=STATUS_OK,
        summary=(
            f"{len(records)} PDF(s), {pages} pages, branding and page furniture present, "
            f"all {cells_checked} table cell(s){split_note} and {code_checked} code line(s) "
            "of the HTML exports in the PDFs, each code line on its own, nothing printed twice, "
            "no blank page, no diagram source printed as text"
        ),
        details=lines,
    )


PHASES: Tuple[Tuple[str, Callable[[argparse.Namespace], PhaseResult]], ...] = (
    ("mermaid", phase_mermaid),
    ("links", phase_links),
    ("tests", phase_tests),
    ("diagrams", phase_diagrams),
    ("build", phase_build),
    ("pdf", phase_pdf),
)

PHASE_NAMES = tuple(name for name, _ in PHASES)


def selected_phases(args: argparse.Namespace) -> List[str]:
    if args.only:
        return [name for name in PHASE_NAMES if name in set(args.only)]
    skipped = set()
    if args.skip_build:
        # The PDF check reads what the build wrote, so skipping the build without
        # skipping the check would report on documents from some earlier run.
        skipped.update({"build", "pdf"})
    if args.skip_diagrams:
        skipped.add("diagrams")
    if args.skip_tests:
        skipped.add("tests")
    for name in args.skip or ():
        skipped.add(name)
    return [name for name in PHASE_NAMES if name not in skipped]


def render_report(
    results: Sequence[PhaseResult],
    *,
    requested: Sequence[str],
    seconds: float,
    verbose: bool = False,
) -> List[str]:
    """One report, whose top half is scannable and whose bottom half is actionable."""
    width = 78
    lines = ["", "=" * width, f"Verification cycle: {REPO_ROOT.name}", "=" * width]
    lines.append(f"{'phase':10s} {'status':12s} {'time':>7s}  detail")
    for result in results:
        lines.append(
            f"{result.name:10s} {result.status:12s} {result.seconds:>6.1f}s  {result.summary}"
        )
    not_run = [name for name in PHASE_NAMES if name not in requested]
    for name in not_run:
        lines.append(f"{name:10s} {'not run':12s} {'-':>7s}  excluded by a flag on the command line")
    lines.append("-" * width)

    failed = [r for r in results if r.failed]
    unavailable = [r for r in results if r.status == STATUS_UNAVAILABLE]
    skipped = [r for r in results if r.status == STATUS_SKIPPED]
    ok = [r for r in results if r.status == STATUS_OK]

    detailed = failed + unavailable
    if verbose:
        detailed = [result for result in results if result.details]
    if detailed:
        for result in detailed:
            lines.append("")
            lines.append(f"--- {result.name}: {result.status} -- {result.summary}")
            for detail in result.details:
                lines.append(f"    {detail}")
        lines.append("")
        lines.append("-" * width)

    verdict = "VERIFIED" if not failed and not unavailable else "NOT VERIFIED"
    if not failed and not unavailable and (skipped or not_run):
        verdict = "VERIFIED (partial)"
    lines.append(
        f"{verdict}. {len(ok)} ok, {len(skipped)} skipped, {len(unavailable)} unavailable, "
        f"{len(failed)} failed, {len(not_run)} not run in {seconds:.1f}s"
    )
    if not_run:
        lines.append(
            "Phases excluded on the command line were not verified. Run "
            "`python scripts/verify.py` with no flags for the full cycle."
        )
    lines.append("=" * width)
    return lines


def exit_code_for(results: Sequence[PhaseResult]) -> int:
    """One code, chosen so the most specific cause wins."""
    for result in results:
        if result.name == "build" and result.failed and result.exit_code in BUILD_EXIT_CODES:
            return BUILD_EXIT_CODES[int(result.exit_code)]
    if any(result.failed for result in results):
        return EXIT_FAILED
    if any(result.status == STATUS_UNAVAILABLE for result in results):
        return EXIT_UNAVAILABLE
    return EXIT_OK


def main(argv: Sequence[str] | None = None) -> int:
    # Problems quote document text. Escape what the console cannot encode (a
    # redirected Windows console is cp1252, which has no arrow) rather than
    # lose the report, and the --json record after it, to UnicodeEncodeError.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="backslashreplace")
    parser = argparse.ArgumentParser(
        prog="python scripts/verify.py",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--governance-root",
        type=Path,
        default=None,
        help=(
            "The governance repository to build and check. Default: DOCS_STUDIO_GOVERNANCE_ROOT, "
            "the working directory if it is one, else a sibling checkout named architecture-governance-method"
        ),
    )
    parser.add_argument("--skip-build", action="store_true", help="Skip the document build and the PDF check")
    parser.add_argument("--skip-diagrams", action="store_true", help="Skip diagram rendering entirely")
    parser.add_argument("--skip-tests", action="store_true", help="Skip the test suite")
    parser.add_argument(
        "--skip", action="append", choices=PHASE_NAMES, help="Skip one named phase; repeatable"
    )
    parser.add_argument(
        "--only", action="append", choices=PHASE_NAMES, help="Run only these phases; repeatable"
    )
    parser.add_argument(
        "--force-diagrams",
        action="store_true",
        help="Re-render diagrams even when no mermaid source changed",
    )
    parser.add_argument(
        "--strict-exports",
        action="store_true",
        help="Fail the build when a branded export downgrades (exit 3)",
    )
    parser.add_argument("--build-timeout", type=int, default=900)
    parser.add_argument("--fail-fast", action="store_true", help="Stop at the first failing phase")
    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Print the evidence behind the phases that passed, not only the failures",
    )
    parser.add_argument("--json", type=Path, default=None, help="Write the record here as JSON")
    args = parser.parse_args(argv)

    global GOVERNANCE_ROOT
    GOVERNANCE_ROOT = locate(args.governance_root)
    print(f"Governance repository: {GOVERNANCE_ROOT or missing_message()}")

    requested = selected_phases(args)
    results: List[PhaseResult] = []
    started = time.time()
    for name, run in PHASES:
        if name not in requested:
            continue
        phase_started = time.time()
        try:
            result = run(args)
        except Exception as exc:  # noqa: BLE001 - one bad phase must not lose the report
            result = PhaseResult(
                name=name,
                status=STATUS_FAILED,
                summary=f"{type(exc).__name__}: {exc}",
            )
        if not result.seconds:
            result.seconds = round(time.time() - phase_started, 1)
        results.append(result)
        print(f"[verify] {result.name}: {result.status} -- {result.summary}", flush=True)
        if args.fail_fast and result.failed:
            break

    elapsed = time.time() - started
    for line in render_report(
        results, requested=requested, seconds=elapsed, verbose=args.verbose
    ):
        print(line)

    code = exit_code_for(results)
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(
            json.dumps(
                {
                    "ok": code == EXIT_OK,
                    "exit_code": code,
                    "seconds": round(elapsed, 1),
                    "requested_phases": list(requested),
                    "phases": [result.to_dict() for result in results],
                },
                indent=2,
            ),
            encoding="utf-8",
        )
    return code


if __name__ == "__main__":
    raise SystemExit(main())
