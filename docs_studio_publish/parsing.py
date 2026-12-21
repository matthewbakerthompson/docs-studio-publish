"""Reading authored sources into model entities: the one parse of the corpus.

This is the only place that turns authored markdown into the dicts that
`model.v1.json` carries. It exists because nine stale copies of the catalog, at
four different versions, were traced to there being no contract: four separate
parsers each read the corpus their own way and each produced its own shape.
`model.v1.json` fixed the shape. This module fixes the reading, so that the
build and anything else that ever needs to know what a file means -- an
authoring surface, a pre-commit check, a single-file lint -- cannot arrive at
different answers about the same standard.

Two properties are deliberate and are what makes the module useful outside the
build script it came from.

* **The root is a parameter, never a module global.** The build resolves every
  path against one repository root for the length of one process; a tool that
  answers a question about one file does not. Passing the root explicitly also
  means a test can point the parse at a fixture tree without monkeypatching
  anything.
* **A single file is the unit, and the batch is the single file applied over a
  glob.** `parse_standard_file` is what the build's per-file work always was;
  `parse_individual_standards` is that function called over `root.glob(...)`.
  Written this way the two cannot disagree, which matters because the whole
  point of the module is that a caller holding one file gets exactly the entity
  the build would have produced for it.

Nothing here validates, normalizes lifecycle status, or resolves traceability.
`docs_studio_publish.lifecycle` translates `status`, `docs_studio_publish.model`
checks the shape, and the build indexes the relationships. This module reports
what the author wrote.
"""

from __future__ import annotations

import csv
import re
from pathlib import Path
from typing import Any, Dict, List, Tuple

# -- frontmatter ---------------------------------------------------------

#: The UTF-8 byte-order mark as text. Records are read as `utf-8-sig`, which
#: drops it; text that still carries it (a writer that puts it back) is read
#: past it.
BOM = "\ufeff"


def _parse_frontmatter(text: str) -> Tuple[Dict[str, Any], str]:
    """Extract YAML frontmatter and return (metadata_dict, body_text).

    Uses a minimal parser to avoid hard dependency on PyYAML at import time,
    but will prefer PyYAML if available for full YAML support.

    A leading byte-order mark (U+FEFF, which Windows PowerShell 5.1's
    `Set-Content -Encoding utf8` writes) is how the file was encoded, not what
    it says, and is dropped: kept, it hid the frontmatter, and the record fell
    out of everything that reads it here.
    """
    text = text[1:] if text.startswith(BOM) else text
    stripped = text.lstrip()
    if not stripped.startswith("---"):
        return {}, text

    end_match = re.search(r"\n---\s*\n", stripped[3:])
    if not end_match:
        return {}, text

    fm_block = stripped[3: 3 + end_match.start()]
    body = stripped[3 + end_match.end():]

    try:
        import yaml
        meta = yaml.safe_load(fm_block)
        if not isinstance(meta, dict):
            meta = {}
    except ImportError:
        meta = _mini_yaml_parse(fm_block)

    return meta, body


def _mini_yaml_parse(block: str) -> Dict[str, Any]:
    """Minimal key: value parser for simple YAML frontmatter."""
    result: Dict[str, Any] = {}
    for line in block.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if ":" not in line:
            continue
        key, _, value = line.partition(":")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if value.lower() in ("true", "yes"):
            result[key] = True
        elif value.lower() in ("false", "no"):
            result[key] = False
        elif re.match(r"^-?\d+$", value):
            result[key] = int(value)
        else:
            result[key] = value
    return result


# -- section extraction --------------------------------------------------

_SECTION_NUMBER_PREFIX = r"(?:\d+(?:\.\d+)*\.?[ \t]+)?"
_BULLET_PREFIX_RE = re.compile(r"^[ \t]*(?:[-*+]|\d+[.)])[ \t]+")


def _collapse_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def short(s: str, n: int = 220) -> str:
    s = re.sub(r"\s+", " ", (s or "").strip())
    if len(s) <= n:
        return s
    return s[: n - 1].rstrip() + "…"


def _section_body(body: str, heading: str) -> str:
    """Return the raw markdown body of a `##` section, located by heading name.

    Authored content is inconsistent about section numbering (`## 1. X` versus
    `## X`) and about pluralization (`Standard Statement` versus `Standard
    Statements`). Both are tolerated: requiring the exact singular numbered form
    silently resolved the statement of every standard to an empty string.
    """
    pattern = re.compile(
        rf"^##[ \t]+{_SECTION_NUMBER_PREFIX}{re.escape(heading)}s?[ \t]*\r?$"
        r"\n(.*?)(?=^##[ \t]|\Z)",
        re.MULTILINE | re.DOTALL,
    )
    match = pattern.search(body)
    return match.group(1) if match else ""


def _extract_section(body: str, heading: str) -> str:
    """Extract a section as single-line prose, with list markers removed."""
    section = _section_body(body, heading)
    if not section:
        return ""
    lines = [_BULLET_PREFIX_RE.sub("", raw).strip() for raw in section.splitlines()]
    return _collapse_ws(" ".join(line for line in lines if line))


#: An authored requirement: `R01 (must): text`. The key is never renumbered --
#: a GRC tool keys a requirement's test history on it -- and the obligation is
#: stated rather than guessed from the wording.
_REQUIREMENT_RE = re.compile(r"^(R\d{2,3})\s*\((must|should|may)\)\s*:\s*(.+)$", re.I)


def parse_requirements(standard_id: str, items: List[str]) -> List[Dict[str, str]]:
    """Each statement as a requirement: its id, key, obligation and text.

    A statement written without the `R01 (must):` prefix keeps its text and has
    an empty id, key and obligation; the quality gate says so.
    """
    out: List[Dict[str, str]] = []
    for item in items:
        m = _REQUIREMENT_RE.match(item)
        if m:
            key = m.group(1).upper()
            out.append({"id": f"{standard_id}-{key}", "key": key,
                        "obligation": m.group(2).lower(), "text": m.group(3).strip()})
        else:
            out.append({"id": "", "key": "", "obligation": "", "text": item})
    return out


def _extract_section_items(body: str, heading: str) -> List[str]:
    """Extract a section's authored list items, preserving them individually.

    Downstream control catalogs (AuditBoard, Collibra) map one requirement to
    one row, so the individual statements matter more than the joined prose.
    """
    items = [
        _collapse_ws(_BULLET_PREFIX_RE.sub("", raw))
        for raw in _section_body(body, heading).splitlines()
        if _BULLET_PREFIX_RE.match(raw)
    ]
    return [item for item in items if item]


def _to_list(val: Any) -> List[str]:
    if isinstance(val, list):
        return [str(v).strip() for v in val if str(v).strip()]
    if isinstance(val, str) and val:
        return [v.strip() for v in val.replace(",", ";").split(";") if v.strip()]
    return []


def _source_path(path: Path, root: Path) -> str:
    return str(path.relative_to(root)).replace("\\", "/")


# -- principles ----------------------------------------------------------


def parse_principle_file(path: Path, *, root: Path) -> Dict[str, str] | None:
    """Parse one principle markdown file, or None if it declares no id.

    The id comes from `principle_id` in the frontmatter and falls back to the
    filename prefix; a file offering neither is not a principle and is skipped
    rather than admitted with an empty id.
    """
    text = path.read_text(encoding="utf-8-sig")
    meta, body = _parse_frontmatter(text)
    pid = meta.get("principle_id", "")
    if not pid:
        m = re.match(r"^([A-Z]{2,5}-\d{2})", path.stem)
        if not m:
            return None
        pid = m.group(1)
    return {
        "id": pid,
        "domain": meta.get("domain", ""),
        "title": meta.get("title", ""),
        # Principle front-matter has always carried a status; the build used
        # to drop it, so a principle's declared lifecycle state never
        # reached the model or any reader. Carried through now so all three
        # collections speak the same vocabulary.
        "status": meta.get("status", ""),
        "statement": _extract_section(body, "Principle Statement"),
        "source_path": _source_path(path, root),
    }


def parse_individual_principles(glob_pattern: str, *, root: Path) -> List[Dict[str, str]]:
    """Discover individual principle markdown files and parse their YAML frontmatter."""
    principles: List[Dict[str, str]] = []
    for path in sorted(root.glob(glob_pattern)):
        if not path.is_file():
            continue
        principle = parse_principle_file(path, root=root)
        if principle is not None:
            principles.append(principle)
    return principles


def parse_principles_md(path: Path) -> List[Dict[str, str]]:
    """Parse the consolidated principles markdown, the pre-per-file layout.

    Retained as the build's fallback for a tree that has not been split into
    individual principle files. It carries no `source_path`, because there is
    no file per principle to point at.
    """
    text = path.read_text(encoding="utf-8-sig")
    lines = text.splitlines()
    out: List[Dict[str, str]] = []
    current_domain = ""
    i = 0
    while i < len(lines):
        line = lines[i].rstrip()

        domain_match = re.match(r"^##\s+Principle Domain\s+\d+\s+—\s+(.+?)\s*$", line)
        if domain_match:
            current_domain = domain_match.group(1).strip()
            i += 1
            continue

        principle_match = re.match(r"^\s*-\s+\*\*([A-Z]{2,5}-\d{2})\s+—\s+(.+?)\*\*\s*$", line)
        if principle_match:
            pid = principle_match.group(1).strip()
            title = principle_match.group(2).strip()
            statement = ""
            j = i + 1
            while j < len(lines):
                nxt = lines[j].rstrip()
                if nxt.startswith("## ") or nxt.startswith("- **") or nxt.startswith("---"):
                    break
                if re.match(r"^\s{2,}\S+", nxt):
                    statement = nxt.strip()
                    break
                j += 1
            out.append({"id": pid, "domain": current_domain, "title": title, "statement": statement})
        i += 1
    return out


# -- patterns ------------------------------------------------------------


_NOT_PROSE = ("#", "---", "- ", "* ", "|", ">", "```", "<!--")


def _pattern_summary(text: str) -> str:
    """The first paragraph of prose under the title.

    Not "the second paragraph": a pattern that puts its summary on the line
    straight after the title has the title and the summary in one paragraph,
    and its second paragraph is the `---` rule beneath them -- which is how five
    patterns came to be summarised as three hyphens in every catalog.
    """
    body = re.sub(r"\A\s*#[^\n]*\n", "", text, count=1)
    for para in re.split(r"\n\s*\n+", body):
        para = para.strip()
        if para and not para.startswith(_NOT_PROSE):
            return re.sub(r"\s+", " ", para).strip()
    return ""


def parse_pattern_file(path: Path, *, root: Path) -> Dict[str, Any]:
    """Parse one pattern markdown file.

    Patterns carry their metadata as a bold definition list rather than
    frontmatter, so everything is read by pattern-matching the body.
    """
    t = path.read_text(encoding="utf-8-sig")

    def m1(rx: str) -> str:
        m = re.search(rx, t, flags=re.M)
        # A value written as code (`v1.0`) is the value, not its markup.
        return m.group(1).strip().strip("`").strip() if m else ""

    pid = m1(r"^\s*-\s+\*\*Pattern ID\*\*:\s+`([^`]+)`\s*$") or path.stem.split("_")[0]
    name = m1(r"^\s*-\s+\*\*Name\*\*:\s+(.+?)\s*$") or path.stem
    primary_domain = m1(r"^\s*-\s+\*\*Primary domain\*\*:\s+(.+?)\s*$")
    togaf_domain = m1(r"^\s*-\s+\*\*TOGAF domain\*\*:\s+(.+?)\s*$")
    status = m1(r"^\s*-\s+\*\*Status\*\*:\s+(.+?)\s*$")
    version = m1(r"^\s*-\s+\*\*Version\*\*:\s+(.+?)\s*$")
    last_reviewed = m1(r"^\s*-\s+\*\*Last reviewed\*\*:\s+(.+?)\s*$")

    summary = _pattern_summary(t)

    satisfies: List[str] = []
    block_match = re.search(
        r"\*\*Satisfies standards \(IDs\)\*\*(.*?)(\n\*\*Derived from principles|\n---|\n## )",
        t,
        flags=re.S,
    )
    block = block_match.group(1) if block_match else ""
    for line in block.splitlines():
        for sid in re.findall(r"`([A-Z]{2,6}-\d{2})`", line):
            if sid not in satisfies:
                satisfies.append(sid)

    principles: List[str] = []
    p_block_match = re.search(
        r"\*\*Derived from principles \(IDs\)\*\*(.*?)(\n\*\*Governance references|\n---|\n## )",
        t,
        flags=re.S,
    )
    p_block = p_block_match.group(1) if p_block_match else ""
    for line in p_block.splitlines():
        for pid_match in re.findall(r"`([A-Z]{2,5}-\d{2})`", line):
            if pid_match not in principles:
                principles.append(pid_match)

    return {
        "id": pid,
        "name": name,
        "primary_domain": primary_domain,
        "togaf_domain": togaf_domain,
        "status": status,
        "version": version,
        "last_reviewed": last_reviewed,
        "summary": summary,
        "satisfies_standard_ids": satisfies,
        "derived_principle_ids": principles,
        "source_path": _source_path(path, root),
    }


def parse_patterns(patterns_glob: str, *, root: Path) -> List[Dict[str, Any]]:
    """Discover pattern markdown files and parse each one.

    The glob is a path whose last segment is the filename pattern -- for
    example `docs/standards/patterns/PAT-*.md` -- so the directory is globbed
    rather than the whole tree.
    """
    pattern_path = root / patterns_glob
    parent = pattern_path.parent
    name_glob = pattern_path.name
    return [
        parse_pattern_file(path, root=root)
        for path in sorted(parent.glob(name_glob))
    ]


# -- standards -----------------------------------------------------------


def parse_standard_file(path: Path, *, root: Path) -> Dict[str, Any] | None:
    """Parse one standard markdown file, or None if it declares no standard id.

    Frontmatter carries every field the adoption decision turns on; the body
    contributes only the `## Standard Statement` section, joined as prose and
    kept as individual items.
    """
    text = path.read_text(encoding="utf-8-sig")
    meta, body = _parse_frontmatter(text)
    sid = meta.get("standard_id", "")
    if not sid:
        return None

    statement = _extract_section(body, "Standard Statement")
    requirements = parse_requirements(str(sid), _extract_section_items(body, "Standard Statement"))
    statement_items = [r["text"] for r in requirements]
    if statement_items:
        # The joined statement is the requirements' text, without their ids.
        statement = " ".join(statement_items)

    return {
        "id": sid,
        "title": meta.get("title", ""),
        "domain": meta.get("domain", ""),
        "togaf_domain": meta.get("togaf_domain", ""),
        "phase": meta.get("phase", ""),
        "is_key_control": bool(meta.get("is_key_control", False)),
        "severity": meta.get("severity", ""),
        "status": meta.get("status", ""),
        "version": meta.get("version", ""),
        "owner_group": meta.get("owner", ""),
        "statement": statement,
        "statement_short": short(statement, 220),
        "statement_items": statement_items,
        "requirements": requirements,
        "derived_principle_ids": _to_list(meta.get("derived_principles")),
        "reference_ids": _to_list(meta.get("reference_ids")),
        # The policies the standard implements, by their ids in the policy register.
        "policy_ids": _to_list(meta.get("policy_ids")),
        "required_fields": _to_list(meta.get("required_fields")),
        "evidence_types": _to_list(meta.get("evidence_types")),
        "verification_summary": meta.get("verification_summary", ""),
        "source_path": _source_path(path, root),
        "has_individual_file": True,
    }


def parse_individual_standards(glob_pattern: str, *, root: Path) -> List[Dict[str, Any]]:
    """Discover individual standard markdown files and parse their YAML frontmatter.

    Returns a list of standard dicts compatible with the model format.
    """
    standards: List[Dict[str, Any]] = []
    for path in sorted(root.glob(glob_pattern)):
        if not path.is_file():
            continue
        standard = parse_standard_file(path, root=root)
        if standard is not None:
            standards.append(standard)
    return standards


def parse_standards_csv(csv_path: Path, *, root: Path) -> List[Dict[str, Any]]:
    """Parse standards from the enterprise CSV catalog (legacy path).

    Every entity gets the CSV itself as its `source_path`, because on this path
    there is no per-standard file to open.
    """
    with csv_path.open("r", encoding="utf-8", newline="") as f:
        rows = [r for r in csv.DictReader((ln for ln in f if ln.strip()))]

    source_path = _source_path(csv_path, root)
    standards: List[Dict[str, Any]] = []
    for r in rows:
        standards.append({
            "id": r.get("standard_id", ""),
            "title": r.get("title", ""),
            "domain": r.get("domain", ""),
            "togaf_domain": r.get("togaf_domain", ""),
            "phase": r.get("phase", ""),
            "is_key_control": (r.get("is_key_control", "") or "").lower() == "true",
            "severity": r.get("default_severity", ""),
            "status": r.get("status", ""),
            "version": r.get("version", ""),
            "owner_group": r.get("owner_group", ""),
            "statement": r.get("statement", ""),
            "statement_short": short(r.get("statement", ""), 220),
            "derived_principle_ids": [x.strip() for x in (r.get("derived_principle_ids", "") or "").split(";") if x.strip()],
            "reference_ids": [x.strip() for x in (r.get("where_derived_reference_ids", "") or "").split(";") if x.strip()],
            "required_fields": [x.strip() for x in (r.get("required_fields", "") or "").split(";") if x.strip()],
            "evidence_types": [x.strip() for x in (r.get("evidence_types", "") or "").split(";") if x.strip()],
            "verification_summary": r.get("verification_summary", ""),
            "source_path": source_path,
        })
    return standards
