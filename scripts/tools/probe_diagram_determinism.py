"""Measure whether a rendered diagram is byte-reproducible, and report what it is not.

Rendered diagram bytes are about to reach the published DOCX and PDF. If those
bytes entered the approval fingerprint and were not reproducible, the governance
gate would fire on every build of content nobody changed -- and an approval that is
always required is an approval reviewers learn to click through. That is a worse
outcome than mermaid source in a PDF, so the question has to be answered with
measurements rather than with an expectation.

This script answers it in three passes over the repository's real diagrams:

    A  render every diagram twice inside one `node` process and one browser
    B  render every diagram again from a second, fresh `node` process and browser
    C  render every diagram again with only the configured font family changed

A tests whether the renderer is deterministic. B tests whether determinism
survives a process boundary, which is the case a person re-running a build hits. C
is a proxy for the case CI hits: mermaid measures each text label in the browser
and writes the resulting geometry into the file, so if changing the font moves the
bytes then the bytes are a function of the fonts installed on the machine -- and
this Windows laptop and the Linux agent do not have the same ones. C cannot be
concluded from A and B, which is exactly why it is here.

Usage (PowerShell):
    python .\\scripts\\tools\\probe_diagram_determinism.py
    python .\\scripts\\tools\\probe_diagram_determinism.py --limit 4 --json out.json

One process, one report. Each pass is a single `node` invocation over every job,
so the whole probe costs three browser launches regardless of how many diagrams it
measures.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from governance_checkout import build_config, locate, missing_message  # noqa: E402

#: The governance repository whose content this measures (governance_checkout).
GOVERNANCE_ROOT = locate()
if GOVERNANCE_ROOT is None:
    raise SystemExit(missing_message())

from docs_studio_publish.diagrams import (  # noqa: E402
    DiagramBlock,
    DiagramRenderUnavailable,
    find_diagrams,
    find_install,
    installed_version,
    normalize_svg,
    render_spec,
    run_renderer,
)

# The diagram corpus this change exists for: the pattern documents, which carry
# every fence that reaches a published export.
DEFAULT_SOURCE_GLOB = build_config(GOVERNANCE_ROOT)["source_of_truth"]["patterns_glob"]

FORMATS = ("svg", "png")

# The font swap for pass C. Chosen to be a family that exists on this machine and
# has visibly different metrics from the configured one, because a family that
# resolves to the same fallback would prove nothing.
ALTERNATE_FONT = "Times New Roman, Georgia, serif"


def collect_blocks(limit: int | None) -> List[DiagramBlock]:
    blocks: List[DiagramBlock] = []
    for path in sorted(GOVERNANCE_ROOT.glob(DEFAULT_SOURCE_GLOB)):
        relative = path.relative_to(GOVERNANCE_ROOT).as_posix()
        blocks.extend(find_diagrams(path.read_text(encoding="utf-8"), document=relative))
    return blocks[:limit] if limit else blocks


def alternate_config(block: DiagramBlock, directory: Path) -> Path:
    """A copy of the diagram's mermaid config with only the font family replaced."""
    payload = json.loads(block.config.read_text(encoding="utf-8"))
    payload.setdefault("themeVariables", {})["fontFamily"] = ALTERNATE_FONT
    target = directory / f"{block.config.stem}.alt.json"
    target.write_text(json.dumps(payload), encoding="utf-8")
    return target


def visible_escape(path: Path) -> str | None:
    """The line-break escape a reader would see as text, if any.

    A label line break can be authored as `\\n` or as `<br/>`, and mermaid honours
    each in some diagram types and not others -- `\\n` becomes a break in a
    flowchart label but stays two literal characters in a sequence note. Either way
    the failure is silent: the diagram renders, and the escape ships to the reader
    as visible text. Now that these images reach a governed PDF, that is worth
    catching while the bytes are already in hand.
    """
    text = path.read_text(encoding="utf-8")
    if "\\n" in text:
        return "backslash-n"
    if "&lt;br" in text or "&amp;lt;br" in text:
        return "br-tag"
    return None


def digest(path: Path, fmt: str) -> Tuple[str, str]:
    """The raw digest and the normalised digest of one rendered file.

    Both, because they answer different questions: the raw digest says whether the
    renderer wrote the same bytes, and the normalised one says whether what this
    build would store is the same. A difference between them names the normaliser
    as the thing doing the work.
    """
    raw = path.read_bytes()
    raw_digest = hashlib.sha256(raw).hexdigest()
    if fmt != "svg":
        return raw_digest, raw_digest
    normalized = normalize_svg(raw.decode("utf-8")).encode("utf-8")
    return raw_digest, hashlib.sha256(normalized).hexdigest()


def job(block: DiagramBlock, fmt: str, out_dir: Path, tag: str, config: Path) -> Dict[str, Any]:
    return {
        "name": f"{block.name}.{fmt}.{tag}",
        "source": block.source,
        "config": str(config),
        "output": str(out_dir / f"{block.name}.{fmt}.{tag}.{fmt}"),
        "format": fmt,
        "svgId": block.svg_id,
    }


def run_pass(
    jobs: Sequence[Dict[str, Any]], *, install_root: Path, label: str
) -> Dict[str, Any]:
    print(f"[probe] pass {label}: {len(jobs)} render(s) in one node process...", flush=True)
    payload = run_renderer(render_spec(jobs, install_root=install_root), repo_root=REPO_ROOT)
    failed = [r for r in payload.get("results") or [] if not r.get("ok")]
    if failed:
        for record in failed:
            print(f"[probe]   FAILED {record['name']}: {record.get('error')}", file=sys.stderr)
    return payload


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=None, help="Measure only the first N diagrams")
    parser.add_argument("--json", type=Path, default=None, help="Write the record here")
    parser.add_argument(
        "--keep",
        type=Path,
        default=None,
        help="Keep the rendered files in this directory instead of a temporary one",
    )
    args = parser.parse_args(argv)

    blocks = collect_blocks(args.limit)
    if not blocks:
        print(f"no mermaid fences found under {DEFAULT_SOURCE_GLOB}", file=sys.stderr)
        return 1

    try:
        install_root = find_install(REPO_ROOT)
    except DiagramRenderUnavailable as exc:
        print(exc.message, file=sys.stderr)
        return 4
    version = installed_version(REPO_ROOT)
    print(
        f"[probe] {len(blocks)} diagram(s) from "
        f"{len({b.document for b in blocks})} document(s); "
        f"mermaid-cli {version or 'unknown'} from {install_root}"
    )

    with tempfile.TemporaryDirectory(prefix="docs-studio-determinism-") as tmp:
        work = args.keep or Path(tmp)
        work.mkdir(parents=True, exist_ok=True)
        configs = Path(tmp) / "configs"
        configs.mkdir(parents=True, exist_ok=True)

        # Pass A: two renders of every job, in one process and one browser.
        first_and_second: List[Dict[str, Any]] = []
        for block in blocks:
            for fmt in FORMATS:
                first_and_second.append(job(block, fmt, work, "a1", block.config))
                first_and_second.append(job(block, fmt, work, "a2", block.config))
        run_pass(first_and_second, install_root=install_root, label="A (same process)")

        # Pass B: a fresh process, a fresh browser, one render of every job.
        run_pass(
            [job(b, f, work, "b", b.config) for b in blocks for f in FORMATS],
            install_root=install_root,
            label="B (fresh process)",
        )

        # Pass C: same process boundary as B, one input changed -- the font.
        alt_configs = {block.name: alternate_config(block, configs) for block in blocks}
        run_pass(
            [job(b, "svg", work, "c", alt_configs[b.name]) for b in blocks],
            install_root=install_root,
            label="C (different font)",
        )

        rows: List[Dict[str, Any]] = []
        for block in blocks:
            for fmt in FORMATS:
                paths = {
                    tag: work / f"{block.name}.{fmt}.{tag}.{fmt}" for tag in ("a1", "a2", "b")
                }
                if fmt == "svg":
                    paths["c"] = work / f"{block.name}.svg.c.svg"
                if not all(path.is_file() for path in paths.values()):
                    rows.append({"name": block.name, "format": fmt, "measured": False})
                    continue
                digests = {tag: digest(path, fmt) for tag, path in paths.items()}
                row = {
                    "name": block.name,
                    "document": block.document,
                    "format": fmt,
                    "measured": True,
                    "bytes": paths["a1"].stat().st_size,
                    "same_process_raw": digests["a1"][0] == digests["a2"][0],
                    "same_process_stored": digests["a1"][1] == digests["a2"][1],
                    "fresh_process_raw": digests["a1"][0] == digests["b"][0],
                    "fresh_process_stored": digests["a1"][1] == digests["b"][1],
                    "sha256": digests["a1"][1],
                }
                if fmt == "svg":
                    row["survives_font_change"] = digests["a1"][1] == digests["c"][1]
                    row["visible_escape"] = visible_escape(paths["a1"])
                rows.append(row)

    measured = [row for row in rows if row["measured"]]
    print()
    print("=" * 92)
    print(f"{'diagram':44s} {'fmt':4s} {'bytes':>8s}  same-proc  fresh-proc  font-swap")
    for row in measured:
        font = row.get("survives_font_change")
        print(
            f"{row['name'][:44]:44s} {row['format']:4s} {row['bytes']:>8d}  "
            f"{'yes' if row['same_process_stored'] else 'NO':>9s}  "
            f"{'yes' if row['fresh_process_stored'] else 'NO':>10s}  "
            f"{('yes' if font else 'no') if font is not None else '-':>9s}"
        )
    print("-" * 92)

    def tally(key: str, subset: Sequence[Dict[str, Any]]) -> str:
        stable = sum(1 for row in subset if row.get(key))
        return f"{stable}/{len(subset)}"

    svg = [row for row in measured if row["format"] == "svg"]
    png = [row for row in measured if row["format"] == "png"]
    summary = {
        "diagrams": len({row["name"] for row in measured}),
        "mermaid_cli": version,
        "svg_stable_same_process": tally("same_process_stored", svg),
        "svg_stable_fresh_process": tally("fresh_process_stored", svg),
        "svg_survives_font_change": tally("survives_font_change", svg),
        "png_stable_same_process": tally("same_process_stored", png),
        "png_stable_fresh_process": tally("fresh_process_stored", png),
        "svg_with_visible_escape": tally("visible_escape", svg),
    }
    for key, value in summary.items():
        print(f"{key:32s} {value}")
    print("=" * 92)

    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(
            json.dumps({"summary": summary, "diagrams": rows}, indent=2), encoding="utf-8"
        )

    unstable = [
        row
        for row in measured
        if not row["same_process_stored"] or not row["fresh_process_stored"]
    ]
    return 1 if unstable else 0


if __name__ == "__main__":
    raise SystemExit(main())
