"""Extract fenced mermaid blocks from a markdown file into individual .mmd files.

Usage:
    python scripts/tools/extract_mermaid.py <markdown-file> <output-dir> [--prefix NAME]

Each block becomes ``<prefix><n>.mmd`` numbered from 1 in document order. Block
titles are read from the nearest preceding markdown heading so the emitted file
names stay recognisable when they are rendered to images.
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path

FENCE = re.compile(r"^```mermaid\s*$")
FENCE_END = re.compile(r"^```\s*$")
HEADING = re.compile(r"^#{1,6}\s+(.*?)\s*$")


def slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")
    return slug or "diagram"


def extract(markdown_path: Path) -> list[tuple[str, str]]:
    """Return ``(heading_slug, mermaid_source)`` pairs in document order."""
    blocks: list[tuple[str, str]] = []
    heading = "diagram"
    lines = markdown_path.read_text(encoding="utf-8").splitlines()
    index = 0
    while index < len(lines):
        line = lines[index]
        match = HEADING.match(line)
        if match:
            heading = slugify(match.group(1))
            index += 1
            continue
        if FENCE.match(line):
            index += 1
            body: list[str] = []
            while index < len(lines) and not FENCE_END.match(lines[index]):
                body.append(lines[index])
                index += 1
            blocks.append((heading, "\n".join(body)))
        index += 1
    return blocks


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("markdown", type=Path)
    parser.add_argument("output_dir", type=Path)
    parser.add_argument("--prefix", default="diagram")
    args = parser.parse_args()

    args.output_dir.mkdir(parents=True, exist_ok=True)
    blocks = extract(args.markdown)
    for number, (heading, source) in enumerate(blocks, start=1):
        name = f"{args.prefix}_{number:02d}_{heading}.mmd"
        target = args.output_dir / name
        target.write_text(source + "\n", encoding="utf-8", newline="\n")
        print(f"{number:2d}  {name}  ({len(source.splitlines())} lines)")
    print(f"extracted {len(blocks)} blocks from {args.markdown}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
