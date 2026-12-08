"""Time the document build, and say where the time went.

Publishing the pattern documents and rendering their diagrams made the build do
substantially more work: twelve more documents, three exports each, and 25 diagrams
to draw. "Substantially more" is not a number, and a change that costs build time
should be able to say how much.

This runs the build several times in one process and reports a table. Each run is a
`--config` variant written to a temporary file, so nothing in the repository is
edited to measure it, and the runs differ only in the thing being measured:

    before  the export set as it was -- catalog and styled templates only
    after   with the pattern documents published, diagram cache cleared first
    warm    the same, with the diagram cache left in place

`before` is a real measurement of the previous shape rather than a remembered one,
which matters because the machine this runs on is not idle and a number from
yesterday is not comparable with a number from today.

Usage (PowerShell):
    python .\\scripts\\tools\\time_export_build.py
    python .\\scripts\\tools\\time_export_build.py --only warm
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Sequence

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

from docs_studio_publish.process import run_hidden  # noqa: E402

BUILD_SCRIPT = REPO_ROOT / "scripts/build_single_source_doc_system.py"
CONFIG_PATH = __import__("docs_studio_publish.governance_repo", fromlist=["load_manifest"]).load_manifest(
    GOVERNANCE_ROOT
).publish_config
BUILD_SUMMARY = GOVERNANCE_ROOT / "artifacts/doc_system/build_summary.v1.json"
DIAGRAM_CACHE = GOVERNANCE_ROOT / "artifacts/doc_system/diagrams"

RUNS = ("before", "after", "warm")


def variant_config(directory: Path, collections: List[str]) -> Path:
    """The real config with only `include_source_documents` replaced."""
    payload = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    payload.setdefault("export_profiles", {})["include_source_documents"] = collections
    target = directory / f"config_{'-'.join(collections) or 'none'}.json"
    target.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return target


def run_build(config: Path, *, timeout: int = 1800) -> Dict[str, Any]:
    started = time.time()
    completed = run_hidden(
        [sys.executable, str(BUILD_SCRIPT), "--with-pandoc", "--config", str(config),
         "--governance-root", str(GOVERNANCE_ROOT)],
        cwd=str(GOVERNANCE_ROOT),
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    seconds = time.time() - started
    summary: Dict[str, Any] = {}
    if BUILD_SUMMARY.is_file():
        try:
            summary = json.loads(BUILD_SUMMARY.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            summary = {}
    diagrams = summary.get("diagrams") or {}
    exports = summary.get("exports") or {}
    return {
        "seconds": round(seconds, 1),
        "exit_code": completed.returncode,
        "documents": len({key.split("->")[0] for key in exports if "->" in key}),
        "exports": sum(1 for key in exports if "->" in key),
        "diagrams": diagrams.get("diagrams", 0),
        "rendered": diagrams.get("assets_rendered", 0),
        "reused": diagrams.get("assets_reused", 0),
        "diagram_seconds": diagrams.get("seconds", 0.0),
        "routes": summary.get("export_routes", {}).get("by_format", {}),
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--only", action="append", choices=RUNS, help="Run only these; repeatable")
    parser.add_argument("--json", type=Path, default=None)
    args = parser.parse_args(argv)
    wanted = [name for name in RUNS if not args.only or name in set(args.only)]

    results: Dict[str, Dict[str, Any]] = {}
    with tempfile.TemporaryDirectory(prefix="docs-studio-timing-") as tmp:
        directory = Path(tmp)
        without = variant_config(directory, [])
        with_patterns = variant_config(directory, ["patterns"])

        for name in wanted:
            if name == "after" and DIAGRAM_CACHE.is_dir():
                # A cold cache is the number a fresh clone and every CI agent pays.
                shutil.rmtree(DIAGRAM_CACHE)
            config = without if name == "before" else with_patterns
            print(f"[timing] {name}: building...", flush=True)
            results[name] = run_build(config)
            print(f"[timing] {name}: {results[name]['seconds']}s", flush=True)

    print()
    print("=" * 78)
    print(f"{'run':8s} {'seconds':>8s} {'docs':>5s} {'exports':>8s} {'diagrams':>9s} {'rendered':>9s} {'reused':>7s}")
    for name in wanted:
        row = results[name]
        print(
            f"{name:8s} {row['seconds']:>8.1f} {row['documents']:>5d} {row['exports']:>8d} "
            f"{row['diagrams']:>9d} {row['rendered']:>9d} {row['reused']:>7d}"
        )
    print("-" * 78)
    if "before" in results and "after" in results:
        delta = results["after"]["seconds"] - results["before"]["seconds"]
        print(f"cold cache costs {delta:+.1f}s over the previous export set")
    if "before" in results and "warm" in results:
        delta = results["warm"]["seconds"] - results["before"]["seconds"]
        print(f"warm cache costs {delta:+.1f}s over the previous export set")
    for name in wanted:
        if results[name]["exit_code"] != 0:
            print(f"{name}: build exited {results[name]['exit_code']}")
    print("=" * 78)

    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(results, indent=2), encoding="utf-8")
    return 0 if all(row["exit_code"] == 0 for row in results.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
