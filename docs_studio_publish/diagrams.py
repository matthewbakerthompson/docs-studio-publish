"""Turn authored mermaid fences into diagrams a reader of an export can see.

A ```mermaid fence renders in Azure Repos, in a markdown preview, and anywhere
else that ships mermaid's JavaScript. Pandoc and pagedjs-cli ship none of it, so a
fence reaching either of them arrives in the published document as a code block of
diagram source -- a reader of the DOCX or the PDF is handed the instructions for
drawing the picture instead of the picture. This module renders the picture.

Two output formats, chosen per route rather than globally, because the routes are
not alike:

* **SVG for the PDF and HTML exports.** The PDF is `export.css` applied to
  pandoc's HTML by a Chromium-backed paged-media engine, so a vector is native
  there and renders at the reader's resolution instead of at whatever DPI the
  build happened to pick. It is also *text*, which matters for everything below: a
  diagram that changed can be diffed, and a diagram that did not can be shown not
  to have.
* **PNG for the DOCX.** Word's SVG support depends on the reader's Office build
  and pandoc's docx writer has no reliable path to it, so a raster at a print
  resolution is the honest answer for that route.

What does *not* change is the published markdown. The `.md` files in the package
keep their fences, which is both truthful -- the fence is the source -- and
load-bearing for the approval gate. `render_sha256` covers the package's markdown,
so an author editing a diagram moves the digest through the text they actually
edited. Nothing here has to arrange that; not rewriting the markdown is what
arranges it.

Determinism, and why the rendered bytes stay out of the gate
-----------------------------------------------------------
Measured on this repository's own 25 diagrams by
scripts/tools/probe_diagram_determinism.py, which renders each one twice in one
browser, again from a fresh `node` process, and again with only the configured font
family changed. Three runs of that probe agree:

* **SVG is byte-stable: 25/25 in one process, 25/25 across processes**, every run,
  and stable before normalising as well as after. That holds only because the root
  element's id is fixed. mermaid derives the id of every marker, gradient and clip
  path from it and defaults it to `my-svg`, so `svgId` is set from the source
  digest -- which also stops two diagrams inlined into one HTML document from
  colliding.
* **PNG is not byte-stable at all: 19/25 to 23/25 across runs, and the diagrams
  that differ are not the same ones twice.** Same source, same process, same
  browser, same page: Chromium's rasteriser does not promise the identical bytes,
  and it does not deliver them. The SVG stability rules out layout jitter as the
  cause -- the geometry is identical -- so what varies is rasterisation alone.
* **Neither format is portable. 0/25 SVGs survive a font change.** mermaid
  measures every text label in the browser and writes the resulting geometry into
  the file, so the numbers in it are a function of the fonts that browser can see.
  This Windows laptop and the Linux agent do not have the same ones.

So: PNG bytes would flap on one machine, and SVG bytes would flap between the two
machines that build this repository. Either would fire the gate on every build of
content nobody touched, which is the failure it cannot survive -- an approval that
is always required is an approval nobody reads.

The rendered bytes are therefore in no digest. What the gate covers is the diagram
*source*, which is what an author controls, through the markdown that carries it.
`docs_studio_publish.fingerprint` neutralises the inlined SVG in the one published
text file it reaches -- the HTML export -- using the markers this module writes
around it, keeping the source digest visible in the covered text so that editing a
diagram still moves `render_sha256` and re-rendering an unedited one does not.

The renderer's identity is a different question and gets the opposite answer. It
changes how approved content looks without changing a word, exactly as
`pagedjs-cli` and `pandoc` do, so it is governed. See ADR 0006.
"""

from __future__ import annotations

import bisect
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Sequence, Tuple

from . import landscape
from .errors import PublishError
from .process import run_hidden

REPO_ROOT = Path(__file__).resolve().parents[1]

RENDERER_SCRIPT = REPO_ROOT / "scripts/tools/render_diagrams.mjs"
MERMAID_CONFIG = REPO_ROOT / "scripts/tools/mermaid_render_config.json"
MERMAID_CLASS_CONFIG = REPO_ROOT / "scripts/tools/mermaid_render_config.class.json"
PUPPETEER_CONFIG = REPO_ROOT / "scripts/tools/mermaid_puppeteer_config.json"

MERMAID_PACKAGE_JSON = "node_modules/@mermaid-js/mermaid-cli/package.json"
MERMAID_ROOT_ENV_VAR = "DOCS_STUDIO_MERMAID_ROOT"
MERMAID_INSTALL_HINT = "npm ci  (at the repository root; see package.json)"

# Which format each export route embeds, read by the build script so the two
# cannot disagree about what was rendered for what.
ROUTE_FORMATS: Dict[str, str] = {"pdf": "svg", "html": "svg", "docx": "png"}

# The raster width for the DOCX route. 1600px shown at DOCX_IMAGE_WIDTH_IN is
# ~250dpi, which prints cleanly and keeps a twelve-diagram document to a sane
# size. The repository's own documentation images use 2200px because they are read
# on screen at full width rather than placed in a text column.
PNG_TARGET_WIDTH = 1600
PNG_MAX_HEIGHT = 4200
PNG_MIN_SCALE = 1.0
PNG_MAX_SCALE = 4.0

# Just inside the 6.5in content width of the reference DOCX, so a diagram never
# forces Word to reflow the column it sits in.
DOCX_IMAGE_WIDTH_IN = 6.3

# Bumped when a change here alters the bytes a given source renders to for a
# reason the mermaid config and the renderer version do not capture. It is part of
# the on-disk asset key, so a bump re-renders instead of serving files the current
# code would not have produced.
RENDER_CONTRACT_VERSION = "1"

# The markers `fingerprint.render_fingerprint` matches to lift the rendered SVG
# back out of the covered text. HTML comments rather than attributes, because
# pandoc passes a raw HTML block through verbatim -- comments included -- and
# because a comment cannot be mistaken for something a reader is meant to see.
DIAGRAM_BEGIN = "<!--diagram source_sha256={digest}-->"
DIAGRAM_END = "<!--/diagram-->"

# What the fingerprint stores in place of the rendered bytes. The source digest
# stays, so the covered text still moves when an author edits the diagram and
# still does not move when the same diagram is rendered again by a different
# browser on a different machine.
DIAGRAM_NEUTRALIZED = "<!--diagram source_sha256={digest} rendered-bytes-excluded-->"

_DIAGRAM_SPAN = re.compile(
    re.escape(DIAGRAM_BEGIN).replace(r"\{digest\}", r"(?P<digest>[0-9a-f]{64})")
    + r".*?"
    + re.escape(DIAGRAM_END),
    re.DOTALL,
)

_FENCE_OPEN = re.compile(r"^[ \t]*(?P<ticks>`{3,})[ \t]*(?P<info>.*?)[ \t]*$")
_FENCE_CLOSE = re.compile(r"^[ \t]*(?P<ticks>`{3,})[ \t]*$")
_HEADING = re.compile(r"^#{1,6}[ \t]+(?P<text>.+?)[ \t]*#*$")
_NON_SLUG = re.compile(r"[^a-z0-9]+")

# What varies between two renders of one source, and is therefore removed before
# the bytes are stored or compared. Deliberately short: everything else mermaid
# writes is either the diagram's geometry or derived from `svgId`, and scrubbing
# more would hide a real difference. Neither entry was observed on this
# repository's diagrams; both are kept so a mermaid bump that starts emitting one
# does not reach the published bytes unnoticed.
_SVG_VOLATILE: Tuple[Tuple[re.Pattern, str], ...] = (
    # A generated id not derived from svgId, which mermaid has emitted for
    # accessibility nodes in some versions.
    (re.compile(r'\bid="(?:chart-title|chart-desc)-[0-9a-f-]{8,}"'), 'id="generated"'),
    # An ISO timestamp. No diagram type here writes one; gantt has in the past.
    (re.compile(r"\b\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z\b"), "<TIMESTAMP>"),
)


class DiagramRenderUnavailable(PublishError):
    """The renderer cannot be run at all, as opposed to a diagram failing.

    Separate from a render failure because the remedies differ: a missing Node
    installation is fixed by installing Node, and a diagram mermaid rejects is
    fixed by editing the diagram.
    """

    code = "diagram_render_unavailable"


class DiagramRenderFailed(PublishError):
    """The renderer ran and could not draw one or more diagrams."""

    code = "diagram_render_failed"


def slugify(text: str) -> str:
    return _NON_SLUG.sub("_", text.lower()).strip("_") or "diagram"


@dataclass(frozen=True)
class DiagramBlock:
    """One mermaid fence in one document, and everything derived from it."""

    document: str
    number: int
    source: str
    heading: str
    first_line: int
    last_line: int
    source_sha256: str
    # False when the fence ran to the end of the file. Recorded rather than raised
    # because the caller that wants to complain about it -- scripts/verify.py -- is
    # not the caller that wants to render whatever it can.
    closed: bool = True
    # The diagram's own title: the bold line an author writes above the fence,
    # "**Mermaid (Request sequence)**", without the word Mermaid. Empty when there
    # is none. `title_line` is that line's index, or -1.
    title: str = ""
    title_line: int = -1

    @property
    def is_class_diagram(self) -> bool:
        first = next((line.strip() for line in self.source.splitlines() if line.strip()), "")
        return first.startswith("classDiagram")

    @property
    def config(self) -> Path:
        return MERMAID_CLASS_CONFIG if self.is_class_diagram else MERMAID_CONFIG

    @property
    def name(self) -> str:
        """A stable, legible identity for logs and for the build record."""
        return f"{Path(self.document).stem}_{self.number:02d}_{slugify(self.heading)}"

    @property
    def alt_text(self) -> str:
        return f"Diagram: {self.heading}" if self.heading != "diagram" else "Diagram"

    @property
    def caption(self) -> str:
        """What a reader is told the figure shows: its title, else the alt text."""
        return self.title or self.alt_text

    @property
    def svg_id(self) -> str:
        """The root svg element id, so every id derived from it is a function of the source.

        Prefixed with a letter because an id beginning with a digit is not a valid
        CSS selector, and mermaid writes `#<id>` selectors into the style block it
        embeds in the file.
        """
        return f"d{self.source_sha256[:16]}"

    def asset_key(self, fmt: str, *, renderer_version: str) -> str:
        """The identity of the rendered file: everything that decides its bytes.

        The source digest alone would be wrong. A mermaid config edit, a renderer
        bump, or a change to this module's own arithmetic each change the bytes
        without changing a character of the diagram, and a cache keyed on the
        source would then serve a file the current toolchain would not produce.

        Kept separate from `source_sha256`, which is the governed value: what the
        approval gate tracks is what an author wrote, not which renderer drew it.
        Conflating the two is what would make the gate flap.
        """
        digest = hashlib.sha256()
        for part in (
            RENDER_CONTRACT_VERSION,
            fmt,
            renderer_version,
            self.source,
            self.svg_id,
            str(PNG_TARGET_WIDTH),
            str(PNG_MAX_HEIGHT),
        ):
            digest.update(part.encode("utf-8"))
            digest.update(b"\x00")
        for path in (self.config, PUPPETEER_CONFIG, RENDERER_SCRIPT):
            digest.update(path.read_bytes() if path.is_file() else b"")
        return digest.hexdigest()

    def asset_name(self, fmt: str, *, renderer_version: str) -> str:
        key = self.asset_key(fmt, renderer_version=renderer_version)[:16]
        return f"{self.name}.{key}.{fmt}"


def find_diagrams(text: str, *, document: str = "") -> List[DiagramBlock]:
    """Every mermaid fence in one markdown document, in reading order.

    Every fence is scanned, not only the mermaid ones, and that is the point. A
    document that *documents* how to write a diagram wraps its example in a wider
    fence, and the mermaid fence inside it is prose about a diagram rather than a
    diagram. Matching `\u0060\u0060\u0060mermaid` wherever it appears would render
    that example, or fail on it and refuse a strict build over a code sample.

    So this consumes each fence to its own closing marker -- at least as many
    backticks, and nothing after them, which is what CommonMark requires -- and
    collects only the ones whose info string is exactly `mermaid`. Headings inside a
    fence are skipped by the same mechanism, so a `# comment` in a diagram cannot
    rename the diagram after it.
    """
    blocks: List[DiagramBlock] = []
    lines = text.splitlines()
    heading = "diagram"
    index = 0
    # The first line a title may be read from: nothing inside an earlier fence,
    # and nothing above the heading the diagram sits under.
    prose_start = 0
    while index < len(lines):
        heading_match = _HEADING.match(lines[index])
        if heading_match:
            heading = slugify(heading_match.group("text"))
            index += 1
            prose_start = index
            continue
        opening = _FENCE_OPEN.match(lines[index])
        if not opening:
            index += 1
            continue
        ticks = opening.group("ticks")
        info = opening.group("info")
        first_line = index
        index += 1
        body: List[str] = []
        closed = False
        while index < len(lines):
            closing = _FENCE_CLOSE.match(lines[index])
            if closing and len(closing.group("ticks")) >= len(ticks):
                closed = True
                break
            body.append(lines[index])
            index += 1
        if info == "mermaid":
            source = "\n".join(body)
            title, title_line = _title_above(lines, first_line, prose_start)
            blocks.append(
                DiagramBlock(
                    document=document,
                    number=len(blocks) + 1,
                    source=source,
                    heading=heading,
                    first_line=first_line,
                    last_line=min(index, len(lines) - 1),
                    source_sha256=hashlib.sha256(source.encode("utf-8")).hexdigest(),
                    closed=closed,
                    title=title,
                    title_line=title_line,
                )
            )
        index += 1
        prose_start = index
    return blocks


_TITLE_LINE = re.compile(r"^[ \t]*\*\*(?P<text>[^*\s](?:[^*]*[^*\s])?)\*\*[ \t]*$")
_MERMAID_TITLE = re.compile(r"^mermaid\s*\((?P<inner>.*)\)\s*$", re.IGNORECASE | re.DOTALL)


def _title_above(lines: Sequence[str], fence: int, prose_start: int) -> Tuple[str, int]:
    """The bold paragraph just above a fence, as the diagram's title.

    The governance template reads the same paragraph for the PDF's figure caption
    -- a paragraph that is one bold run and nothing else, with "Mermaid (...)"
    reduced to what is inside the brackets -- so the DOCX caption says what the
    PDF's does. Only a one-line paragraph counts: a bold line that ends a longer
    paragraph is prose, not a title.
    """
    at = fence - 1
    while at >= prose_start and not lines[at].strip():
        at -= 1
    if at < prose_start:
        return "", -1
    match = _TITLE_LINE.match(lines[at])
    if not match or (at > prose_start and lines[at - 1].strip()):
        return "", -1
    text = match.group("text").strip()
    wrapped = _MERMAID_TITLE.match(text)
    if wrapped:
        text = wrapped.group("inner").strip()
    return (text, at) if text else ("", -1)


def normalize_svg(text: str) -> str:
    """Remove the parts of an SVG that differ between two renders of one source.

    Applied before the file is written, so what lands on disk is what a later
    build would write again. See `_SVG_VOLATILE` for what goes and why the list is
    as short as it is.

    Line endings are normalised too. The serialiser emits `\\n`, but a file
    round-tripped through a tool that rewrites newlines would otherwise compare
    unequal to a freshly rendered one for a reason that is not about the diagram.
    """
    for pattern, replacement in _SVG_VOLATILE:
        text = pattern.sub(replacement, text)
    return text.replace("\r\n", "\n").replace("\r", "\n")


def neutralize_rendered_diagrams(text: str) -> Tuple[str, int]:
    """Replace each embedded diagram with its source digest, returning the count.

    Called by `docs_studio_publish.fingerprint` on every published text file, for
    the same reason the build's `generated_at` is replaced there: the bytes vary
    for a reason no author caused, and a digest that follows them reports a change
    that did not happen. Unlike the timestamp, what replaces them is not a constant
    -- it is the digest of the diagram source -- so an edited diagram still moves
    the covered text by exactly as much as the edit.

    Lives here rather than in the fingerprint because the markers are written a few
    dozen lines above. Two definitions of one marker is one definition too many.
    """
    return _DIAGRAM_SPAN.subn(
        lambda match: DIAGRAM_NEUTRALIZED.format(digest=match.group("digest")), text
    )


def find_install(repo_root: Path, env: Mapping[str, str] | None = None) -> Path:
    """The mermaid-cli installation to render with, or raise naming what to install.

    Parameterised on the root and the environment so a caller with a different
    idea of either -- the documentation renderer, or a test -- does not have to
    reach into module state to say so.
    """
    environment = os.environ if env is None else env
    candidates: List[Path] = []
    declared = environment.get(MERMAID_ROOT_ENV_VAR)
    if declared:
        candidates.append(Path(declared))
    # The repository's own `npm ci` install outranks an ad-hoc one. That is the
    # point of pinning: the version package-lock.json resolved should be the
    # version that renders, not whatever a laptop happens to have in TEMP.
    candidates.append(repo_root)
    temp = environment.get("TEMP") or environment.get("TMPDIR") or tempfile.gettempdir()
    candidates.append(Path(temp) / "mermaid_check")

    for root in candidates:
        if (root / MERMAID_PACKAGE_JSON).is_file():
            return root
    raise DiagramRenderUnavailable(
        "mermaid-cli is not installed anywhere this build looks "
        f"({', '.join(str(c) for c in candidates)}). Install it with: "
        f"{MERMAID_INSTALL_HINT}, or set {MERMAID_ROOT_ENV_VAR}.",
        details={"searched": [str(c) for c in candidates], "hint": MERMAID_INSTALL_HINT},
    )


def installed_version(repo_root: Path, env: Mapping[str, str] | None = None) -> str:
    """The mermaid-cli version that would render, or "" if it cannot be read.

    Empty is a real answer rather than a failure: callers use it to decide whether
    output on disk is stale, and that has to work on a machine with no Node.
    """
    try:
        root = find_install(repo_root, env)
    except DiagramRenderUnavailable:
        return ""
    try:
        manifest = json.loads((root / MERMAID_PACKAGE_JSON).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return ""
    return str(manifest.get("version") or "")


def launch_options() -> Dict[str, Any]:
    """Browser options: Chromium's own headless mode, plus the authored viewport.

    Deliberately not mermaid-cli's default of `headless: "shell"`. The shell binary
    allocates a pseudoconsole on every launch, and on Windows 11 a new console
    allocation opens a Windows Terminal window; the regular binary in headless mode
    allocates none, and rasterises identically.
    """
    options: Dict[str, Any] = {"headless": True}
    if PUPPETEER_CONFIG.is_file():
        options.update(json.loads(PUPPETEER_CONFIG.read_text(encoding="utf-8")))
    return options


def find_node() -> str:
    node = shutil.which("node")
    if not node:
        raise DiagramRenderUnavailable(
            "node is not on PATH, and rendering a diagram into an export needs it. "
            f"{MERMAID_INSTALL_HINT}",
            details={"missing": "node", "hint": MERMAID_INSTALL_HINT},
        )
    return node


def render_spec(jobs: Sequence[Mapping[str, Any]], *, install_root: Path) -> Dict[str, Any]:
    """The renderer's input document, in one place so every caller sends the same one.

    The determinism probe has to render with exactly the settings a build renders
    with, or it measures something else.
    """
    return {
        "installRoot": str(install_root),
        "launch": launch_options(),
        "backgroundColor": "white",
        "concurrency": 4,
        "targetWidth": PNG_TARGET_WIDTH,
        "minScale": PNG_MIN_SCALE,
        "maxScale": PNG_MAX_SCALE,
        "maxHeight": PNG_MAX_HEIGHT,
        "jobs": list(jobs),
    }


def run_renderer(
    spec: Mapping[str, Any],
    *,
    node: str | None = None,
    repo_root: Path | None = None,
    timeout: int = 900,
) -> Dict[str, Any]:
    """Run the node renderer once over a whole spec and return its record.

    One process, one browser, however many diagrams. Launched through `run_hidden`
    so no console window appears, and handed the spec through a file because a
    mermaid diagram is multi-line text with quotes in it and a command line is the
    wrong place for that.
    """
    root = repo_root or REPO_ROOT
    executable = node or find_node()
    with tempfile.TemporaryDirectory(prefix="docs-studio-export-diagrams-") as tmp:
        spec_path = Path(tmp) / "render_spec.json"
        spec_path.write_text(json.dumps(spec), encoding="utf-8")
        try:
            completed = run_hidden(
                [executable, str(RENDERER_SCRIPT), str(spec_path)],
                capture_output=True,
                text=True,
                timeout=timeout,
                cwd=str(root),
            )
        except subprocess.TimeoutExpired as exc:
            raise DiagramRenderUnavailable(
                f"The diagram renderer timed out after {timeout}s.",
                details={"timeout_seconds": timeout},
            ) from exc
        except OSError as exc:
            raise DiagramRenderUnavailable(
                f"Could not start the diagram renderer: {exc}",
                details={"node": executable},
            ) from exc

    try:
        return json.loads(completed.stdout or "")
    except json.JSONDecodeError as exc:
        raise DiagramRenderUnavailable(
            "The diagram renderer produced no parseable record. "
            f"stderr: {(completed.stderr or '').strip()[-600:]}",
            details={"returncode": completed.returncode},
        ) from exc


@dataclass
class RenderedAsset:
    """One rendered file, and the two digests that describe it."""

    block: DiagramBlock
    fmt: str
    path: Path
    source_sha256: str
    bytes_sha256: str
    cached: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.block.name,
            "document": self.block.document,
            "number": self.block.number,
            "format": self.fmt,
            "asset": self.path.name,
            "source_sha256": self.source_sha256,
            "bytes_sha256": self.bytes_sha256,
            "cached": self.cached,
        }


@dataclass
class DiagramRenderReport:
    """What one render pass did, in the shape the build record needs."""

    assets: Dict[Tuple[str, int, str], RenderedAsset] = field(default_factory=dict)
    renderer_version: str = ""
    rendered: int = 0
    reused: int = 0
    node_processes: int = 0
    browser_launches: int = 0
    seconds: float = 0.0
    failures: List[Dict[str, str]] = field(default_factory=list)

    def asset(self, block: DiagramBlock, fmt: str) -> RenderedAsset | None:
        return self.assets.get((block.document, block.number, fmt))

    @property
    def ok(self) -> bool:
        return not self.failures

    def to_dict(self) -> Dict[str, Any]:
        return {
            "renderer_version": self.renderer_version,
            # Diagrams that have an asset, which is not the same number as the
            # diagrams that exist: when the renderer is missing this is 0 and the
            # caller still has 25 fences to report. Named apart from the caller's
            # count so that merging the two records cannot silently hide one.
            "diagrams_with_assets": len({(key[0], key[1]) for key in self.assets}),
            "assets_rendered": self.rendered,
            "assets_reused": self.reused,
            "node_processes": self.node_processes,
            "browser_launches": self.browser_launches,
            "seconds": round(self.seconds, 1),
            "failures": self.failures,
            "inventory": sorted(
                (asset.to_dict() for asset in self.assets.values()),
                key=lambda entry: (entry["document"], entry["number"], entry["format"]),
            ),
        }


def render_diagrams(
    blocks: Sequence[DiagramBlock],
    *,
    out_dir: Path,
    formats: Iterable[str],
    repo_root: Path | None = None,
    timeout: int = 900,
) -> DiagramRenderReport:
    """Render every (block, format) pair not already on disk, in one process.

    One `node`, one browser, every diagram -- the arrangement
    `scripts/tools/render_mermaid.py` arrived at, for the same reason: each launch
    of mermaid-cli's own command line costs a Chromium start and, on Windows,
    flashes a terminal window no creation flag of ours suppresses. Rendering a
    twenty-five-diagram corpus one diagram at a time is fifty of each.

    Assets are content-addressed on everything that decides their bytes, so a
    second build renders nothing and the report says how many it reused. That is
    what keeps diagrams off the critical path of an ordinary build.
    """
    root = repo_root or REPO_ROOT
    report = DiagramRenderReport()
    wanted = sorted({fmt for fmt in formats if fmt in {"svg", "png"}})
    if not blocks or not wanted:
        return report

    install_root = find_install(root)
    report.renderer_version = installed_version(root)
    node = find_node()
    out_dir.mkdir(parents=True, exist_ok=True)

    jobs: List[Dict[str, Any]] = []
    pending: Dict[str, Tuple[DiagramBlock, str, Path]] = {}
    for block in blocks:
        for fmt in wanted:
            target = out_dir / block.asset_name(fmt, renderer_version=report.renderer_version)
            key = (block.document, block.number, fmt)
            if target.is_file():
                report.assets[key] = RenderedAsset(
                    block=block,
                    fmt=fmt,
                    path=target,
                    source_sha256=block.source_sha256,
                    bytes_sha256=_sha256_file(target),
                    cached=True,
                )
                report.reused += 1
                continue
            job_name = f"{block.name}.{fmt}"
            pending[job_name] = (block, fmt, target)
            jobs.append(
                {
                    "name": job_name,
                    "source": block.source,
                    "config": str(block.config),
                    "output": str(target),
                    "format": fmt,
                    "svgId": block.svg_id,
                }
            )

    if not jobs:
        return report

    started = time.time()
    payload = run_renderer(
        render_spec(jobs, install_root=install_root),
        node=node,
        repo_root=root,
        timeout=timeout,
    )
    report.node_processes = 1
    report.seconds = time.time() - started
    report.browser_launches = int(payload.get("browserLaunches") or 0)

    for record in payload.get("results") or []:
        block, fmt, target = pending[str(record["name"])]
        if not record.get("ok"):
            report.failures.append(
                {
                    "name": block.name,
                    "document": block.document,
                    "format": fmt,
                    "error": str(record.get("error") or "unknown"),
                }
            )
            continue
        if fmt == "svg":
            # Normalised after the renderer wrote it, so the file on disk is the
            # one a later build compares against rather than a raw serialisation.
            target.write_text(
                normalize_svg(target.read_text(encoding="utf-8")),
                encoding="utf-8",
                newline="\n",
            )
        report.assets[(block.document, block.number, fmt)] = RenderedAsset(
            block=block,
            fmt=fmt,
            path=target,
            source_sha256=block.source_sha256,
            bytes_sha256=_sha256_file(target),
        )
        report.rendered += 1
    return report


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _svg_body(text: str) -> str:
    """The SVG element alone, with any XML prolog the serialiser added removed."""
    start = text.find("<svg")
    return text[start:] if start > 0 else text


def _escape_attr(value: str) -> str:
    return (
        value.replace("&", "&amp;")
        .replace('"', "&quot;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def rewrite_markdown(
    text: str,
    blocks: Sequence[DiagramBlock],
    report: DiagramRenderReport,
    *,
    fmt: str,
) -> Tuple[str, List[DiagramBlock]]:
    """Replace each fence with the rendered diagram, returning what was left behind.

    The second element is the blocks that could not be replaced, which is what a
    caller needs in order to refuse a strict build: degrading quietly to a code
    block is the failure this module exists to remove, so the decision belongs to
    the caller and the information has to reach it.

    The document is rebuilt in one pass over its original lines, so no
    replacement moves the line numbers of another.

    The raster route also takes the diagram's title line: in a DOCX the title is
    the figure's caption, under the picture, as the governance template makes it
    in the PDF. It reads the SVG, where one was rendered, for the drawing's size,
    which decides whether the figure gets a landscape section of its own. Such a
    figure moves to the end of its section, before the next heading of level 1 to
    3, as the governance template moves it on paper: the section's heading keeps
    its text on the portrait page before the landscape one, instead of ending a
    page by itself. Wide figures that end one section share one landscape
    section, as they share a landscape page in the PDF.
    """
    lines = text.splitlines()
    unresolved: List[DiagramBlock] = []
    placed: List[_Placement] = []
    section_ends = _section_ends(lines)
    for block in sorted(blocks, key=lambda item: item.first_line):
        asset = report.asset(block, fmt)
        if asset is None or not asset.path.is_file():
            unresolved.append(block)
            continue
        if fmt == "svg":
            placed.append(_Placement(block, asset, block.first_line))
            continue
        size = drawn_size(report, block)
        wide = size is not None and landscape.goes_landscape(*size)
        after = bisect.bisect_right(section_ends, block.last_line)
        placed.append(
            _Placement(
                block,
                asset,
                block.title_line if block.title_line >= 0 else block.first_line,
                size=size,
                wide=wide,
                destination=section_ends[after] if after < len(section_ends) else len(lines),
            )
        )

    starting = {item.first: item for item in placed}
    moved: Dict[int, List[_Placement]] = {}
    for item in placed:
        if item.wide:
            moved.setdefault(item.destination, []).append(item)

    out: List[str] = []

    def place_moved(at: int) -> None:
        group = moved.get(at, [])
        for index, item in enumerate(group):
            out.extend(
                _image_replacement(
                    item.block,
                    item.asset,
                    item.size,
                    opens_section=index == 0,
                    closes_section=index == len(group) - 1,
                )
            )

    index = 0
    while index < len(lines):
        place_moved(index)
        item = starting.get(index)
        if item is None:
            out.append(lines[index])
            index += 1
            continue
        if fmt == "svg":
            out.extend(_svg_replacement(item.block, item.asset))
        elif not item.wide:
            out.extend(_image_replacement(item.block, item.asset, item.size))
        index = item.block.last_line + 1
    place_moved(len(lines))
    return "\n".join(out) + "\n", unresolved


_TOP_HEADING = re.compile(r"^#{1,3}[ \t]+\S")


def _section_ends(lines: Sequence[str]) -> List[int]:
    """The lines a wide figure moves before: every heading of level 1 to 3.

    The governance template ends a figure's section at the next H1 to H3 when it
    moves the figure on paper. A heading inside a code fence is not one.
    """
    ends: List[int] = []
    index = 0
    while index < len(lines):
        opening = _FENCE_OPEN.match(lines[index])
        if opening:
            ticks = opening.group("ticks")
            index += 1
            while index < len(lines):
                closing = _FENCE_CLOSE.match(lines[index])
                if closing and len(closing.group("ticks")) >= len(ticks):
                    break
                index += 1
        elif _TOP_HEADING.match(lines[index]):
            ends.append(index)
        index += 1
    return ends


@dataclass
class _Placement:
    """One fence about to be replaced: from which line, and how."""

    block: DiagramBlock
    asset: RenderedAsset
    first: int
    size: Tuple[float, float] | None = None
    wide: bool = False
    # Where a wide figure goes: the line it is placed before.
    destination: int = -1


def drawn_size(report: DiagramRenderReport, block: DiagramBlock) -> Tuple[float, float] | None:
    """The diagram's drawn size in px, from its SVG; None when there is no SVG to read."""
    svg = report.asset(block, "svg")
    if svg is None or not svg.path.is_file():
        return None
    return landscape.svg_size(svg.path.read_text(encoding="utf-8"))


def _raw_block(fmt: str, body: str) -> List[str]:
    """A pandoc raw block: passed to the writer for `fmt` untouched, dropped by the others.

    The fence is longer than any run of backticks in the body, so nothing inside
    can close it.
    """
    longest = max((len(run) for run in re.findall(r"`+", body)), default=0)
    fence = "`" * max(3, longest + 1)
    return ["", f"{fence}{{={fmt}}}", body, fence, ""]


def _svg_replacement(block: DiagramBlock, asset: RenderedAsset) -> List[str]:
    """The SVG inlined as a raw HTML block, wrapped in the fingerprint's markers.

    Inlined rather than linked because the HTML export is built with pandoc's
    `--embed-resources` so it can stand alone in a document library, and the PDF is
    paginated from that HTML in a separate process where a relative path need not
    resolve. Inlining removes both problems and the fetch that goes with them.

    A fenced raw block (`{=html}`), not an HTML block in the markdown. Pandoc reads
    the text between the tags of an HTML block as markdown, and an SVG is not
    markdown: a sequence diagram's own `<style>` has `@keyframes`, which pandoc
    read as a citation, and `[id$=...]` selectors, which it read as TeX math.
    The stray markup closed the SVG early, so every sequence diagram lost its
    arrows and messages. Pandoc also re-indented the labels mermaid wraps, putting
    line breaks inside them. A raw block reaches the HTML byte for byte, comments
    included, so the fingerprint's markers still find it.
    """
    body = "\n".join(
        [
            DIAGRAM_BEGIN.format(digest=block.source_sha256),
            f'<figure class="mermaid-diagram" role="img"'
            f' aria-label="{_escape_attr(block.alt_text)}"'
            f' data-diagram-sha256="{block.source_sha256}">',
            _svg_body(asset.path.read_text(encoding="utf-8")).rstrip("\n"),
            "</figure>",
            DIAGRAM_END,
        ]
    )
    return _raw_block("html", body)


def _caption_markdown(text: str) -> str:
    """A title as a pandoc image description: on one line, its brackets escaped.

    The title is the author's markdown, so its own escapes and code spans stay
    as written; an unescaped bracket would end the description early.
    """
    return re.sub(r"(?<!\\)([\[\]])", r"\\\1", " ".join(text.split()))


def _image_replacement(
    block: DiagramBlock,
    asset: RenderedAsset,
    size: Tuple[float, float] | None = None,
    *,
    opens_section: bool = True,
    closes_section: bool = True,
) -> List[str]:
    """A pandoc image reference, captioned with the diagram's title.

    Sized to the DOCX text column, so it cannot overflow it. A drawing the
    template would give a landscape page (`landscape.goes_landscape`) gets a
    landscape section of its own instead: a section break before the image, and
    one after its caption that makes the section landscape. The image is sized to
    the landscape text area, which pandoc caps at the portrait column;
    `landscape.fit_landscape_sections` enlarges it in the written DOCX. A wide
    figure that continues the landscape section of the one before it opens no
    section, and one the next figure continues closes none.

    An absolute POSIX-style path, because pandoc resolves a relative image path
    against its working directory rather than against the input file, and the input
    here is a rewritten copy in a temporary directory.
    """
    path = asset.path.resolve().as_posix()
    caption = _caption_markdown(block.caption)
    if size is None or not landscape.goes_landscape(*size):
        return ["", f"![{caption}]({path}){{ width={DOCX_IMAGE_WIDTH_IN}in }}", ""]
    width_in, _ = landscape.landscape_image_size_in(size)
    replacement = ["", f"![{caption}]({path}){{ width={width_in:.2f}in }}", ""]
    if opens_section:
        portrait_break = landscape.section_break_openxml(landscape.PORTRAIT_PAGE)
        replacement[:0] = _raw_block("openxml", portrait_break)
    if closes_section:
        replacement += _raw_block(
            "openxml", landscape.section_break_openxml(landscape.LANDSCAPE_PAGE)
        )
    return replacement
