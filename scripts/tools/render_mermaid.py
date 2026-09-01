"""Render every mermaid diagram in the documentation in one process.

This used to be one `node` invocation per render: two per diagram, because a
diagram's output width is its laid-out width times a device scale factor, so the
scale that lands it on 2200px is only knowable after measuring it once. Ten
diagrams cost twenty processes, twenty browser launches, and -- measured with
`scripts/tools/diagnose_console_windows.py` -- twenty Windows Terminal windows
flashing on screen, because mermaid-cli launches `chrome-headless-shell` and that
allocates a pseudoconsole no `CREATE_NO_WINDOW` of ours can suppress.

Now the whole job is one `node` process holding one browser, in
`render_diagrams.mjs`, which calls mermaid-cli's exported `renderMermaid`
directly. This module owns everything that does not have to be JavaScript: which
markdown files to read, what the outputs are called, the scale arithmetic, and
the report.

The browser is launched in Chromium's own headless mode rather than through
`chrome-headless-shell`, which is what removes the terminal windows: the shell
binary allocates a pseudoconsole per launch, the regular binary does not.

Usage:
    python scripts/tools/render_mermaid.py
    python scripts/tools/render_mermaid.py --out artifacts/diagrams --force
    python scripts/tools/render_mermaid.py docs/architecture.md
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, List, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parents[2]

# Importable without installing the package, so a bare checkout can still render.
for _extra in (str(REPO_ROOT), str(Path(__file__).resolve().parent)):
    if _extra not in sys.path:
        sys.path.insert(0, _extra)

from docs_studio_publish.diagrams import (  # noqa: E402
    DiagramRenderUnavailable,
    MERMAID_INSTALL_HINT,
    MERMAID_PACKAGE_JSON,
    MERMAID_ROOT_ENV_VAR,
    find_install,
    launch_options as package_launch_options,
)
from docs_studio_publish.process import run_hidden  # noqa: E402
from docs_studio_publish.toolchain import find_executable  # noqa: E402
from extract_mermaid import extract  # noqa: E402

RENDERER = Path(__file__).resolve().parent / "render_diagrams.mjs"

# The prefix decides the output filenames, and existing documents and build
# summaries reference them, so it is declared per source rather than derived from
# the filename: `docs/architecture.md` has always produced `diagram_NN_*.png`.
DEFAULT_SOURCES: Tuple[Tuple[str, str], ...] = (
    ("docs/architecture.md", "diagram"),
    ("docs/teams_approval_workflow.md", "teams"),
)

DEFAULT_OUT_DIR = "artifacts/diagrams"

CONFIG = REPO_ROOT / "scripts/tools/mermaid_render_config.json"
# classDiagram wraps member text at a fixed width that does not scale with the
# theme font size, so 20px members collide. Class diagrams get a smaller font.
CLASS_CONFIG = REPO_ROOT / "scripts/tools/mermaid_render_config.class.json"
PUPPETEER = REPO_ROOT / "scripts/tools/mermaid_puppeteer_config.json"

TARGET_WIDTH = 2200
MIN_SCALE = 1.0
MAX_SCALE = 4.0
MAX_HEIGHT = 4200

# Recording what was rendered lets a later run skip work that would produce the
# same bytes. Kept beside the images because it describes them.
STAMP_NAME = ".render_stamp.v1.json"

# Where mermaid-cli might be installed, which renderer version is running, and
# what a hidden browser launch looks like are now owned by
# `docs_studio_publish.diagrams`, because the published exports render diagrams
# too and two answers to "which mermaid renders here" is one too many. This
# module keeps the policy that is only about the documentation images: which
# markdown files, what the outputs are called, and the target width.
DiagramRenderError = DiagramRenderUnavailable


@dataclass
class Diagram:
    """One mermaid block: where it came from, and what it renders to."""

    name: str
    source: str
    config: Path
    output: Path

    @property
    def is_class_diagram(self) -> bool:
        return self.config == CLASS_CONFIG


@dataclass
class RenderReport:
    """What a render attempt did, in the shape the report and the tests need."""

    ok: bool
    skipped: bool = False
    reason: str = ""
    diagrams: List[Dict[str, Any]] = field(default_factory=list)
    node_processes: int = 0
    browser_launches: int = 0
    renders: int = 0
    seconds: float = 0.0
    stderr: str = ""

    def lines(self) -> List[str]:
        """The per-diagram table, in the same shape the old script printed."""
        rows: List[str] = []
        for entry in self.diagrams:
            if not entry.get("ok"):
                rows.append(f"{entry['name']:52s} FAILED  {entry.get('error', '')}")
                continue
            if "natural" not in entry:
                # A vector has no output width to hit, so there is no scale
                # arithmetic to report. Only the export routes ask for one.
                rows.append(f"{entry['name']:52s} {entry.get('format', '?')} {entry.get('bytes', 0)} bytes")
                continue
            natural = entry["natural"]
            final = entry["final"]
            ratio = round(natural[0] / natural[1], 2)
            rows.append(
                f"{entry['name']:52s} natural={natural[0]}x{natural[1]} "
                f"ar={ratio:<5} scale={entry['scale']:.2f} -> {final[0]}x{final[1]}"
            )
        return rows


def config_for(source: str) -> Path:
    for line in source.splitlines():
        stripped = line.strip()
        if stripped:
            return CLASS_CONFIG if stripped.startswith("classDiagram") else CONFIG
    return CONFIG


def slug_name(prefix: str, number: int, heading: str) -> str:
    """The output stem, matching what `extract_mermaid.py` has always emitted."""
    return f"{prefix}_{number:02d}_{heading}"


def collect_diagrams(
    sources: Sequence[Tuple[Path, str]], out_dir: Path
) -> List[Diagram]:
    """Read every mermaid block from every source, in document order."""
    diagrams: List[Diagram] = []
    for path, prefix in sources:
        if not path.exists():
            raise DiagramRenderError(f"Diagram source not found: {path}")
        for number, (heading, source) in enumerate(extract(path), start=1):
            name = slug_name(prefix, number, heading)
            diagrams.append(
                Diagram(
                    name=name,
                    source=source,
                    config=config_for(source),
                    output=out_dir / f"{name}.png",
                )
            )
    return diagrams


def find_mermaid_install() -> Path:
    """The installation root to render with, or raise naming what to install.

    Reads `REPO_ROOT` and the environment at call time rather than closing over
    them, so a caller -- or a test -- that relocates either gets the search it
    asked for.
    """
    return find_install(REPO_ROOT, os.environ)


def installed_renderer_version() -> str:
    """The mermaid-cli version that would render, or "" if it cannot be read.

    Empty is a real answer, not a failure: this is called from the up-to-date
    check, which has to work on a machine with no Node at all.
    """
    try:
        root = find_mermaid_install()
    except DiagramRenderError:
        return ""
    try:
        manifest = json.loads((root / MERMAID_PACKAGE_JSON).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return ""
    return str(manifest.get("version") or "")


def launch_options() -> Dict[str, Any]:
    """Browser options: Chromium's own headless mode, plus the authored viewport.

    Deliberately not mermaid-cli's default of `headless: "shell"`. The shell
    binary allocates a pseudoconsole on every launch, and on Windows 11 a new
    console allocation opens a Windows Terminal window; the regular binary in
    headless mode allocates none. Same Blink, same rasteriser, same pixels --
    verified by comparing every rendered diagram against the shell-rendered
    baseline -- and no windows.
    """
    return package_launch_options()


def fingerprint(diagrams: Iterable[Diagram]) -> str:
    """A digest of everything that decides the rendered bytes.

    Covers the diagram sources, the output names, the mermaid configs and the
    render settings, so a change to any of them re-renders and a change to
    neither does not.
    """
    digest = hashlib.sha256()
    for setting in (TARGET_WIDTH, MIN_SCALE, MAX_SCALE, MAX_HEIGHT):
        digest.update(str(setting).encode("utf-8"))
    for path in (CONFIG, CLASS_CONFIG, PUPPETEER, RENDERER):
        digest.update(path.read_bytes() if path.is_file() else b"")
    for diagram in diagrams:
        digest.update(diagram.name.encode("utf-8"))
        digest.update(diagram.source.encode("utf-8"))
        digest.update(str(diagram.config.name).encode("utf-8"))
    return digest.hexdigest()


def read_stamp(out_dir: Path) -> Dict[str, Any]:
    stamp = out_dir / STAMP_NAME
    if not stamp.is_file():
        return {}
    try:
        return json.loads(stamp.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def is_up_to_date(diagrams: Sequence[Diagram], out_dir: Path) -> Tuple[bool, str]:
    """Whether a re-render would produce what is already on disk.

    Reported with a reason either way, because a verification report that says
    "skipped" without saying why has told the reader nothing.
    """
    missing = [d.output.name for d in diagrams if not d.output.is_file()]
    if missing:
        return False, f"{len(missing)} image(s) missing, first {missing[0]}"
    stamp = read_stamp(out_dir)
    if not stamp:
        return False, "no render stamp recorded"
    if stamp.get("fingerprint") != fingerprint(diagrams):
        return False, "mermaid sources or render settings changed"

    # The renderer decides the pixels as surely as the source does, so a
    # mermaid-cli bump has to invalidate the images. It is checked here rather
    # than folded into `fingerprint` for two reasons: the version is not always
    # knowable, and folding an unknowable input into a digest turns "no Node
    # installed" into "everything changed", which would make this phase fail on
    # exactly the machines that cannot fix it.
    #
    # A stamp with no recorded version is therefore treated as current. It was
    # written before this check existed, and re-rendering ten diagrams to
    # backfill one metadata field is the kind of churn that teaches people to
    # pass --skip-diagrams. The field records itself on the next real render.
    recorded = str(stamp.get("renderer_version") or "")
    current = installed_renderer_version()
    if recorded and current and recorded != current:
        return False, f"mermaid-cli changed from {recorded} to {current}"

    return True, f"{len(diagrams)} image(s) already match the sources"


def render_diagrams(
    diagrams: Sequence[Diagram],
    *,
    out_dir: Path,
    concurrency: int = 4,
    timeout: int = 900,
) -> RenderReport:
    """Render every diagram with one node process and one browser."""
    if not diagrams:
        raise DiagramRenderError("No mermaid blocks found in the given sources.")

    install_root = find_mermaid_install()
    node = find_executable("node")
    if not node:
        raise DiagramRenderError(
            "node is not on PATH, and the diagram renderer needs it. "
            f"{MERMAID_INSTALL_HINT}"
        )

    out_dir.mkdir(parents=True, exist_ok=True)
    spec = {
        "installRoot": str(install_root),
        "launch": launch_options(),
        "backgroundColor": "white",
        "concurrency": concurrency,
        "targetWidth": TARGET_WIDTH,
        "minScale": MIN_SCALE,
        "maxScale": MAX_SCALE,
        "maxHeight": MAX_HEIGHT,
        "jobs": [
            {
                "name": d.name,
                "source": d.source,
                "config": str(d.config),
                "output": str(d.output),
            }
            for d in diagrams
        ],
    }

    started = time.time()
    with tempfile.TemporaryDirectory(prefix="docs-studio-diagrams-") as tmp:
        # The spec goes through a file rather than argv because a mermaid diagram
        # is multi-line text with quotes in it, and a command line is the wrong
        # place for that on any platform.
        spec_path = Path(tmp) / "render_spec.json"
        spec_path.write_text(json.dumps(spec), encoding="utf-8")
        try:
            completed = run_hidden(
                [node, str(RENDERER), str(spec_path)],
                capture_output=True,
                text=True,
                timeout=timeout,
                cwd=str(REPO_ROOT),
            )
        except subprocess.TimeoutExpired:
            return RenderReport(
                ok=False,
                reason=f"renderer timed out after {timeout}s",
                node_processes=1,
                seconds=round(time.time() - started, 1),
            )
        except OSError as exc:
            raise DiagramRenderError(f"Could not start the diagram renderer: {exc}")

    stdout = completed.stdout or ""
    try:
        payload = json.loads(stdout)
    except json.JSONDecodeError:
        return RenderReport(
            ok=False,
            reason="renderer produced no parseable record",
            node_processes=1,
            seconds=round(time.time() - started, 1),
            stderr=(completed.stderr or stdout).strip()[-2000:],
        )

    report = RenderReport(
        ok=bool(payload.get("ok")) and completed.returncode == 0,
        diagrams=payload.get("results") or [],
        node_processes=1,
        browser_launches=int(payload.get("browserLaunches") or 0),
        renders=int(payload.get("renders") or 0),
        seconds=round(time.time() - started, 1),
        stderr=(completed.stderr or "").strip()[-2000:],
    )
    if report.ok:
        (out_dir / STAMP_NAME).write_text(
            json.dumps(
                {
                    "fingerprint": fingerprint(diagrams),
                    "renderer_version": installed_renderer_version(),
                    "images": sorted(d.output.name for d in diagrams),
                    "target_width": TARGET_WIDTH,
                },
                indent=2,
            ),
            encoding="utf-8",
        )
    else:
        report.reason = report.reason or "one or more diagrams failed to render"
    return report


def render_all(
    *,
    sources: Sequence[Tuple[Path, str]] | None = None,
    out_dir: Path | None = None,
    force: bool = False,
    concurrency: int = 4,
) -> RenderReport:
    """Collect, decide whether anything changed, and render if it did."""
    resolved_out = out_dir or (REPO_ROOT / DEFAULT_OUT_DIR)
    resolved_sources = sources or tuple(
        (REPO_ROOT / path, prefix) for path, prefix in DEFAULT_SOURCES
    )
    diagrams = collect_diagrams(resolved_sources, resolved_out)

    if not force:
        up_to_date, reason = is_up_to_date(diagrams, resolved_out)
        if up_to_date:
            return RenderReport(ok=True, skipped=True, reason=reason)

    return render_diagrams(diagrams, out_dir=resolved_out, concurrency=concurrency)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "sources",
        nargs="*",
        type=Path,
        help="Markdown files to render. Defaults to the documented set.",
    )
    parser.add_argument("--out", type=Path, default=REPO_ROOT / DEFAULT_OUT_DIR)
    parser.add_argument("--prefix", default=None, help="Output prefix for given sources")
    parser.add_argument(
        "--force", action="store_true", help="Render even when nothing changed"
    )
    parser.add_argument("--concurrency", type=int, default=4)
    args = parser.parse_args(argv)

    sources = None
    if args.sources:
        prefix = args.prefix or "diagram"
        sources = tuple((path, prefix) for path in args.sources)

    try:
        report = render_all(
            sources=sources,
            out_dir=args.out,
            force=args.force,
            concurrency=args.concurrency,
        )
    except DiagramRenderError as exc:
        print(exc, file=sys.stderr)
        return 2

    if report.skipped:
        print(f"diagrams up to date: {report.reason}")
        return 0

    for line in report.lines():
        print(line)
    if report.stderr:
        print(report.stderr, file=sys.stderr)
    print(
        f"rendered {len(report.diagrams)} diagram(s) in {report.seconds}s "
        f"with {report.node_processes} node process and "
        f"{report.browser_launches} browser launch"
    )
    return 0 if report.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
