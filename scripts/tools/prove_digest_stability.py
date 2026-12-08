"""Prove that embedding diagrams moved the approval digests on purpose.

`render_sha256` was always going to move when the published documents started
carrying rendered diagrams. The question this script answers is the one that
matters: did it move *once*, because the published text changed, or does it move
every time because the renderer is not reproducible? Those look identical in a
single build log and they are opposite conclusions.

Three builds, one process, each with the diagram cache deleted first so that every
diagram is drawn again by a fresh browser:

    A   a copy of the pattern sources
    B   the same copy, byte-for-byte, built again
    C   the same copy with one diagram's source edited

and the three approval digests computed over each. What must be true:

    A == B   in all three digests.  The inputs were identical and 50 diagrams were
             redrawn between them, so an unstable renderer shows up here as a moved
             `render_sha256` and nowhere else.
    B != C   in `render_sha256`.  An author edited a diagram; the gate must see it.
    B == C   in `presentation_sha256`.  No template, stylesheet or pinned version
             was touched, so the digest that covers those must not move.

All three build from a copy in a scratch directory, with `patterns_glob` pointed at
it, so the edit in C proves the property without modifying a tracked file and A and B
are a genuine identical-input comparison. The digests of the real build are printed
first, unmodified and uncompared, so the numbers in the report can be traced.

Usage (PowerShell):
    python .\\scripts\\tools\\prove_digest_stability.py
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, Sequence, Tuple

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

from docs_studio_publish.fingerprint import compute_publication_fingerprint  # noqa: E402
from docs_studio_publish.model import load_model  # noqa: E402
from docs_studio_publish.process import run_hidden  # noqa: E402

BUILD_SCRIPT = REPO_ROOT / "scripts/build_single_source_doc_system.py"
# The governance repository's publish config, as written: the build applies the
# manifest itself, so a variant of it is still a governance repository's config.
CONFIG_PATH = __import__("docs_studio_publish.governance_repo", fromlist=["load_manifest"]).load_manifest(
    GOVERNANCE_ROOT
).publish_config
# Under the governance repository, because the build resolves globs against it.
SCRATCH = GOVERNANCE_ROOT / "artifacts/digest_proof"

# Read from the config rather than restated, so a renamed output directory breaks the
# build's own path resolution and not this script's copy of it.
_OUTPUTS = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))["outputs"]
OUT_ROOT = GOVERNANCE_ROOT / _OUTPUTS["root"]
MODEL_PATH = OUT_ROOT / _OUTPUTS["model_json"]
PACKAGE_DIR = OUT_ROOT / _OUTPUTS["sharepoint_package_dir"]
DOCUMENTS_DIR = OUT_ROOT / _OUTPUTS["documents_dir"]
DIAGRAM_CACHE = OUT_ROOT / "diagrams"

# The edit standing in for an author changing a diagram: one added node, in the
# first pattern that has a diagram at all. Small on purpose -- the gate has to
# notice a change this size or it is not a gate.
EDIT_ANCHOR = "flowchart"
EDIT_LINE = "    proof_node[Digest proof node]"


def copy_patterns(destination: Path) -> list[Path]:
    source_glob = build_config(GOVERNANCE_ROOT)["source_of_truth"]["patterns_glob"]
    if destination.exists():
        shutil.rmtree(destination)
    destination.mkdir(parents=True)
    copied = []
    for path in sorted(GOVERNANCE_ROOT.glob(source_glob)):
        target = destination / path.name
        shutil.copy2(path, target)
        copied.append(target)
    return copied


def variant_config(
    directory: Path, patterns_glob: str, *, name: str = "config", source_documents: Any = None
) -> Path:
    payload = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    payload.setdefault("source_of_truth", {})["patterns_glob"] = patterns_glob
    if source_documents is not None:
        payload.setdefault("export_profiles", {})["include_source_documents"] = source_documents
    target = directory / f"{name}.json"
    target.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return target


def edit_one_diagram(files: Sequence[Path]) -> Tuple[Path, str]:
    """Add a node to the first flowchart found. Returns (file, its original text)."""
    for path in files:
        original = path.read_text(encoding="utf-8")
        lines = original.splitlines()
        for index, line in enumerate(lines):
            if line.strip().startswith(EDIT_ANCHOR):
                lines.insert(index + 1, EDIT_LINE)
                path.write_text("\n".join(lines) + "\n", encoding="utf-8")
                return path, original
    raise SystemExit("no flowchart found in the pattern sources; nothing to edit")


def build(config: Path, *, cold: bool) -> float:
    if cold and DIAGRAM_CACHE.is_dir():
        shutil.rmtree(DIAGRAM_CACHE)
    # The build never removes an output it no longer produces, so a run that
    # publishes fewer documents than the last one inherits the extra ones and
    # digests them. Comparing two export sets without clearing these first
    # compares one of them against a mixture of both.
    for stale in (PACKAGE_DIR, DOCUMENTS_DIR):
        if stale.is_dir():
            shutil.rmtree(stale)
    started = time.time()
    completed = run_hidden(
        [sys.executable, str(BUILD_SCRIPT), "--with-pandoc", "--config", str(config),
         "--governance-root", str(GOVERNANCE_ROOT)],
        cwd=str(GOVERNANCE_ROOT),
        capture_output=True,
        text=True,
        timeout=1800,
    )
    if completed.returncode != 0:
        sys.stderr.write(completed.stdout or "")
        sys.stderr.write(completed.stderr or "")
        raise SystemExit(f"build failed with exit code {completed.returncode}")
    return time.time() - started


def digests() -> Dict[str, Any]:
    fingerprint = compute_publication_fingerprint(
        model=load_model(MODEL_PATH),
        repo_root=REPO_ROOT,
        package_dir=PACKAGE_DIR,
    )
    return fingerprint.to_dict()


def short(value: str) -> str:
    return value[:16] if value else "(none)"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", type=Path, default=None)
    args = parser.parse_args(argv)

    runs: Dict[str, Dict[str, Any]] = {}

    if MODEL_PATH.is_file() and PACKAGE_DIR.is_dir():
        runs["real"] = {"label": "the build in artifacts/ as it stands", "seconds": 0.0, **digests()}

    with tempfile.TemporaryDirectory(prefix="docs-studio-digest-") as tmp:
        copied = copy_patterns(SCRATCH)
        scratch_glob = f"{SCRATCH.relative_to(GOVERNANCE_ROOT).as_posix()}/PAT-*.md"
        config = variant_config(Path(tmp), scratch_glob)
        before_config = variant_config(Path(tmp), scratch_glob, name="pre", source_documents=[])

        print("[proof] pre: the export set as it was, no documents with diagrams...", flush=True)
        seconds = build(before_config, cold=True)
        runs["pre"] = {
            "label": "export set before this change", "seconds": round(seconds, 1), **digests()
        }

        print("[proof] A: building from a copy of the pattern sources...", flush=True)
        seconds = build(config, cold=True)
        runs["A"] = {"label": "copy of the sources", "seconds": round(seconds, 1), **digests()}

        print("[proof] B: identical inputs, fresh browser, all diagrams redrawn...", flush=True)
        seconds = build(config, cold=True)
        runs["B"] = {"label": "identical inputs, re-rendered", "seconds": round(seconds, 1), **digests()}

        edited, original = edit_one_diagram(copied)
        print(f"[proof] C: one diagram edited in {edited.name}...", flush=True)
        seconds = build(config, cold=True)
        runs["C"] = {
            "label": f"one diagram edited ({edited.name})", "seconds": round(seconds, 1), **digests()
        }

        edited.write_text(original, encoding="utf-8")
        print("[proof] D: the edit reverted...", flush=True)
        seconds = build(config, cold=True)
        runs["D"] = {"label": "the edit reverted", "seconds": round(seconds, 1), **digests()}

    print()
    print("=" * 96)
    print(f"{'run':6s} {'content':18s} {'render':18s} {'presentation':18s} {'files':>6s}  what")
    for key in [k for k in ("real", "pre", "A", "B", "C", "D") if k in runs]:
        row = runs[key]
        print(
            f"{key:6s} {short(row['content_sha256']):18s} {short(row['render_sha256']):18s} "
            f"{short(row['presentation_sha256']):18s} {row['render_file_count']:>6d}  {row['label']}"
        )
    print("-" * 96)

    checks = [
        ("A == B  render_sha256      (renderer is reproducible)",
         runs["A"]["render_sha256"] == runs["B"]["render_sha256"]),
        ("A == B  content_sha256     (model unchanged by re-rendering)",
         runs["A"]["content_sha256"] == runs["B"]["content_sha256"]),
        ("A == B  presentation_sha256",
         runs["A"]["presentation_sha256"] == runs["B"]["presentation_sha256"]),
        ("B != C  render_sha256      (an edited diagram moves the gate)",
         runs["B"]["render_sha256"] != runs["C"]["render_sha256"]),
        ("B == C  presentation_sha256 (no template or pin was touched)",
         runs["B"]["presentation_sha256"] == runs["C"]["presentation_sha256"]),
        ("B == D  render_sha256      (reverting the edit restores the digest)",
         runs["B"]["render_sha256"] == runs["D"]["render_sha256"]),
        ("pre != B render_sha256     (the intended one-off move: documents gained diagrams)",
         runs["pre"]["render_sha256"] != runs["B"]["render_sha256"]),
    ]
    failed = 0
    for description, passed in checks:
        print(f"  {'PASS' if passed else 'FAIL'}  {description}")
        failed += 0 if passed else 1
    print("=" * 96)
    if failed:
        print(f"{failed} property/properties do not hold; the digests are not behaving as designed.")
    else:
        print("Digest movement is caused by authored change alone.")

    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(runs, indent=2), encoding="utf-8")
    if SCRATCH.exists():
        shutil.rmtree(SCRATCH)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
