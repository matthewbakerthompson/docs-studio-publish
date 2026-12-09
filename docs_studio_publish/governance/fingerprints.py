"""A record's requirements fingerprint: a second digest over only what the
record requires, found by heading name, so a later check can tell a minor
change (requirements unchanged) from a full one.

A record's full-text fingerprint (`signoffs.approval_digest`) moves with any
edit. This one binds to the fields and the sections its kind requires
(`approval.requirements`), and to nothing else: an owner, an example or an
operational note can change without moving it. Sections are matched by
heading name, not number, so renumbering a document does not move it either.
"""

from __future__ import annotations

import re
from typing import Dict, Optional, Sequence, Tuple

from ..derive import mask_derived
from .approval_rules import RequirementParts
from .content import Record
from .fingerprint import canonical, sha256
from .signoffs import _plain, approval_digest, approval_text

HEADING = re.compile(r"^(#{1,6})[ \t]+\S")
FENCE = re.compile(r"^[ \t]*(```|~~~)")
NUMBER = re.compile(r"^\d+(?:\.\d+)*[.)]?\s+")
TRAILING_NOTE = re.compile(r"\s+\(.*\)$")


def normalize_heading(line: str) -> str:
    """A heading line's name: no `#`s, number, or trailing note; casefolded."""
    name = line.strip().lstrip("#").strip()
    name = NUMBER.sub("", name, count=1)
    name = TRAILING_NOTE.sub("", name)
    return " ".join(name.casefold().split())


def _lines(text: str) -> Tuple[str, ...]:
    return tuple(text.replace("\r\n", "\n").split("\n"))


def _headings(lines: Sequence[str]):
    """(index, level, name) of each heading outside a fenced code block."""
    fenced = False
    for i, line in enumerate(lines):
        if FENCE.match(line):
            fenced = not fenced
            continue
        m = None if fenced else HEADING.match(line)
        if m:
            yield i, len(m.group(1)), normalize_heading(line)


def extract_sections(text: str, names: Sequence[str]) -> Dict[str, str]:
    """Each named section, from its heading through to the next heading of the
    same or a higher level; `""` when the record has no such heading. Keys are
    the normalized names."""
    lines = _lines(text)
    found = list(_headings(lines))
    out: Dict[str, str] = {}
    for name in names:
        key = normalize_heading("# " + name)
        out[key] = ""
        for n, (start, level, heading) in enumerate(found):
            if heading != key:
                continue
            end = next((i for i, lv, _ in found[n + 1:] if lv <= level), len(lines))
            out[key] = "\n".join(lines[start:end])
            break
    return out


def requirements_digest(record: Record, neutral_text: str, parts: Optional[RequirementParts]) -> str:
    """What a record requires, as one digest. A kind with no requirements
    parts has its full-text fingerprint, so every change to it is a full one."""
    if parts is None:
        return approval_digest(record, neutral_text)
    text = approval_text(mask_derived(record.kind, neutral_text.replace("\r\n", "\n")))
    fields = {f: _plain(record.title if f == "title" else record.meta.get(f)) for f in parts.fields}
    return sha256(canonical({"id": record.id, "fields": fields,
                             "sections": extract_sections(text, parts.sections)}))
