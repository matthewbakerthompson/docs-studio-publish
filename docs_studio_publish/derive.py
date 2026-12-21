"""Write the governance text that repeats facts held elsewhere, and say when it is stale.

Every governance fact has one home. A pattern says which standards it
satisfies and which principles it advances; a standard says which principles
it derives from and which standards it relates to; every record names itself
in its own title. Wherever those facts are repeated as prose -- a standard's
list of the patterns that satisfy it, its principles with their titles, a
pattern's list of standards with theirs, a domain narrative's standards and
patterns -- the prose is derived. Nobody should type it, because nobody
keeps typed copies in step: before this existed, 85 standards told their
readers no pattern satisfied them while every catalog said one did, and two
patterns labelled their standards with titles from a numbering that no
longer existed.

`derive_repository` rewrites the derived text from the facts. In check mode
it writes nothing and returns what would change, which is what the build's
quality gate uses to refuse drift.

What is derived, and from where:

| Derived text | Home of the fact |
| --- | --- |
| Standard §2.1 principle bullets, §5.2.1 table | the standard's `derived_principles` |
| Standard §2.1 pattern bullets, §5.2.3 | each pattern's "Satisfies standards" list |
| Standard §5.1 framework references | the reference catalog (`paths.references`), by the standard's `reference_ids` |
| Standard §5.2.2 | the standard's `related_standards` |
| Principle §5 Related Standards, §6 Related Patterns | the standards' `derived_principles`, the patterns' "Derived from principles" lists |
| Pattern "Satisfies standards" and "Derived from principles" labels | the records' own titles |
| Domain narrative "Standards In This Domain" | the standards in the domain's folder |
| Domain narrative "Patterns That Commonly Support This Domain" | the patterns' "Satisfies standards" lists |

A standard's `supported_by_patterns` frontmatter key restated the pattern
side and was read by nothing; it is removed.
"""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Mapping, Optional, Sequence, Tuple

from .governance_repo import GovernanceManifest, apply_manifest
from .parsing import (
    _parse_frontmatter,
    parse_individual_principles,
    parse_individual_standards,
    parse_patterns,
)

NO_PATTERN = "No approved pattern linked yet."
PRINCIPLES_LEAD = "This standard exists to operationalize the following architectural principles:"
PATTERNS_LEAD = "Teams can accelerate compliance by adopting approved patterns:"
REFERENCES_LEAD = "External frameworks and standards this requirement is derived from."


@dataclass
class Facts:
    principle_titles: Dict[str, str] = field(default_factory=dict)
    principle_domains: Dict[str, str] = field(default_factory=dict)
    standard_titles: Dict[str, str] = field(default_factory=dict)
    standard_paths: Dict[str, str] = field(default_factory=dict)
    pattern_names: Dict[str, str] = field(default_factory=dict)
    patterns_for_standard: Dict[str, List[str]] = field(default_factory=dict)
    principle_paths: Dict[str, str] = field(default_factory=dict)
    #: reference id -> catalog row, when the repository keeps a reference catalog
    references: Optional[Dict[str, Dict[str, str]]] = None
    standards_for_principle: Dict[str, List[str]] = field(default_factory=dict)
    patterns_for_principle: Dict[str, List[str]] = field(default_factory=dict)


@dataclass
class Change:
    path: str
    kind: str
    sections: List[str]


def load_facts(manifest: GovernanceManifest) -> Facts:
    cfg = apply_manifest({}, manifest)["source_of_truth"]
    root = manifest.root
    facts = Facts()
    for p in parse_individual_principles(cfg["principles_individual_glob"], root=root):
        facts.principle_titles[p["id"]] = p.get("title", "")
        facts.principle_domains[p["id"]] = p.get("domain", "")
        facts.principle_paths[p["id"]] = p.get("source_path", "")
    for s in parse_individual_standards(cfg["standards_individual_glob"], root=root):
        facts.standard_titles[s["id"]] = s.get("title", "")
        facts.standard_paths[s["id"]] = s.get("source_path", "")
        for pid in s.get("derived_principle_ids") or []:
            facts.standards_for_principle.setdefault(pid, []).append(s["id"])
    for pat in parse_patterns(cfg["patterns_glob"], root=root):
        facts.pattern_names[pat["id"]] = pat.get("name", "")
        for sid in pat.get("satisfies_standard_ids") or []:
            facts.patterns_for_standard.setdefault(sid, []).append(pat["id"])
        for pid in pat.get("derived_principle_ids") or []:
            facts.patterns_for_principle.setdefault(pid, []).append(pat["id"])
    catalog = manifest.path("references")
    if catalog is not None and catalog.is_file():
        with catalog.open(newline="", encoding="utf-8-sig") as handle:
            facts.references = {
                (row.get("reference_id") or "").strip(): row
                for row in csv.DictReader(handle)
                if (row.get("reference_id") or "").strip()
            }
    for index in (facts.patterns_for_standard, facts.standards_for_principle, facts.patterns_for_principle):
        for key in index:
            index[key] = sorted(set(index[key]), key=_id_order)
    return facts


def _id_order(rid: str) -> Tuple[str, int]:
    prefix, _, number = rid.partition("-")
    return prefix, int(number) if number.isdigit() else 0


# -- standards -------------------------------------------------------------


def _replace_bullets_after(text: str, lead: str, bullets: Sequence[str]) -> str:
    pattern = re.compile(r"(%s\n\n)((?:[ \t]*-[^\n]*\n)+)" % re.escape(lead))
    m = pattern.search(text)
    if not m:
        return text
    body = "".join(f"- {b}\n" for b in bullets)
    return text[: m.start(2)] + body + text[m.end(2):]


def _replace_section(text: str, heading: str, body: str, until: str) -> str:
    pattern = re.compile(r"(%s\n\n)(.*?)(\n(?:%s))" % (re.escape(heading), until), re.S)
    m = pattern.search(text)
    if not m:
        return text
    return text[: m.start(2)] + body.rstrip("\n") + "\n" + text[m.end(2):]


def _listed(value: object) -> List[str]:
    if isinstance(value, list):
        return [str(v).strip() for v in value if str(v).strip()]
    if isinstance(value, str):
        return [v.strip() for v in re.split(r"[,;\s]+", value) if v.strip()]
    return []


def derive_standard(text: str, facts: Facts) -> Tuple[str, List[str]]:
    meta, _ = _parse_frontmatter(text)
    sid = str(meta.get("standard_id") or "").strip()
    principles = _listed(meta.get("derived_principles"))
    related = _listed(meta.get("related_standards"))
    patterns = facts.patterns_for_standard.get(sid, [])
    out = text
    sections: List[str] = []

    def step(name: str, new: str) -> None:
        nonlocal out
        if new != out:
            sections.append(name)
            out = new

    if facts.references is not None:
        refs = _listed(meta.get("reference_ids"))
        step("5.1 references", _replace_bullets_after(out, REFERENCES_LEAD, [_reference_line(r, facts) for r in refs]))

    step("frontmatter supported_by_patterns",
         re.sub(r"^supported_by_patterns:[^\n]*\n", "", out, count=1, flags=re.M))

    step("2.1 principles", _replace_bullets_after(
        out, PRINCIPLES_LEAD,
        [f"{pid} — {facts.principle_titles.get(pid, '')}".rstrip(" —") for pid in principles]))
    step("2.1 patterns", _replace_bullets_after(
        out, PATTERNS_LEAD,
        [f"{pid} — {facts.pattern_names.get(pid, '')}".rstrip(" —") for pid in patterns] or [NO_PATTERN]))

    table = ["| Principle | Domain | Title |", "|---|---|---|"] + [
        f"| **{pid}** | {facts.principle_domains.get(pid, '')} | {facts.principle_titles.get(pid, '')} |"
        for pid in principles
    ]
    step("5.2.1", _replace_section(out, "#### 5.2.1 Derived from Principles", "\n".join(table) + "\n",
                                   r"#### 5\.2\.2"))
    if related:
        rel = "\n".join(f"- {rid} — {facts.standard_titles.get(rid, '')}".rstrip(" —") for rid in related)
        step("5.2.2", _replace_section(out, "#### 5.2.2 Related Standard", rel + "\n", r"#### 5\.2\.3"))
    pats = "\n".join(f"- {pid} — {facts.pattern_names.get(pid, '')}".rstrip(" —") for pid in patterns) or NO_PATTERN
    step("5.2.3", _replace_section(out, "#### 5.2.3 Satisfied by Patterns", pats + "\n", r"---|#### |## |\Z"))
    return out, sections


def _reference_line(rid: str, facts: Facts) -> str:
    row = (facts.references or {}).get(rid)
    if row is None:
        return f"**{rid}** -- not in the reference catalog"
    framework = (row.get("framework") or "").strip()
    title = (row.get("section_or_control") or "").strip()
    summary = (row.get("summary") or "").strip()
    return f"**{rid}** ({framework}) -- {title} -- {summary}"


def reference_problems(manifest: GovernanceManifest) -> List[str]:
    """Reference ids a standard cites that the reference catalog does not hold."""
    facts = load_facts(manifest)
    if facts.references is None:
        return []
    problems = []
    for sid, rel in sorted(facts.standard_paths.items()):
        meta, _ = _parse_frontmatter((manifest.root / rel).read_text(encoding="utf-8"))
        for rid in _listed(meta.get("reference_ids")):
            if rid not in facts.references:
                problems.append(f"{sid} cites {rid}, which is not in the reference catalog")
    return problems


# -- principles -----------------------------------------------------------------


def derive_principle(text: str, facts: Facts) -> Tuple[str, List[str]]:
    meta, _ = _parse_frontmatter(text)
    pid = str(meta.get("principle_id") or "").strip()
    sections: List[str] = []
    standards = facts.standards_for_principle.get(pid, [])
    patterns = facts.patterns_for_principle.get(pid, [])
    std = "\n".join(f"- {sid} — {facts.standard_titles.get(sid, '')}" for sid in standards) or \
        "No standard derives from this principle yet."
    pat = "\n".join(f"- {p} — {facts.pattern_names.get(p, '')}" for p in patterns) or \
        "No pattern advances this principle yet."
    new = _replace_section(text, "## 5. Related Standards", std + "\n", r"## ")
    if new != text:
        sections.append("5 related standards")
    newer = _replace_section(new, "## 6. Related Patterns", pat + "\n", r"---|## |\Z")
    if newer != new:
        sections.append("6 related patterns")
    return newer, sections


# -- patterns ----------------------------------------------------------------


_LABELLED = re.compile(r"^([ \t]*-[ \t]+`)([A-Z]{2,6}-\d{2,3})(`)(?:[ \t]+[—–-][ \t]+[^\n]*?)?([ \t]*)$", re.M)


def _relabel_block(text: str, start_marker: str, end_markers: Sequence[str], titles: Mapping[str, str]) -> str:
    start = text.find(start_marker)
    if start < 0:
        return text
    end_candidates = [text.find(m, start + len(start_marker)) for m in end_markers]
    end_candidates = [e for e in end_candidates if e > 0]
    end = min(end_candidates) if end_candidates else len(text)
    block = text[start:end]

    def fix(m: re.Match) -> str:
        rid = m.group(2)
        title = titles.get(rid)
        if not title:
            return m.group(0)
        return f"{m.group(1)}{rid}{m.group(3)} — {title}{m.group(4)}"

    return text[:start] + _LABELLED.sub(fix, block) + text[end:]


def derive_pattern(text: str, facts: Facts) -> Tuple[str, List[str]]:
    sections: List[str] = []
    new = _relabel_block(text, "**Satisfies standards (IDs)**", ["**Derived from principles (IDs)**", "\n## ", "\n---"],
                         facts.standard_titles)
    if new != text:
        sections.append("satisfies labels")
    newer = _relabel_block(new, "**Derived from principles (IDs)**", ["\n## ", "\n---", "\n**"],
                           facts.principle_titles)
    if newer != new:
        sections.append("principle labels")
    return newer, sections


# -- masking what derive writes ---------------------------------------------------


#: What a sign-off's fingerprint holds in place of text `derive` writes.
DERIVED = "<derived>"


class _EveryId(Mapping):
    """A titles mapping that answers `<derived>` for every id."""

    def __getitem__(self, key: str) -> str:
        return DERIVED

    def __iter__(self):
        return iter(())

    def __len__(self) -> int:
        return 0


def mask_derived(kind: str, text: str, *, catalog: bool = False, meta: Optional[Mapping] = None) -> str:
    """`text` with everything `derive` writes for a record of `kind` replaced
    by `<derived>`, so a change to a cross-reference does not move a fingerprint.
    A kind `derive` writes nothing into is returned unchanged.

    Masked only where `derive_standard` writes it: a standard's section 5.1
    where the repository keeps a reference catalog (`catalog`), and its
    section 5.2.2 where its own fields (`meta`) name `related_standards`.
    Otherwise those sections are the author's text, and stay in."""
    if kind == "standard":
        out = text
        leads = (PRINCIPLES_LEAD, PATTERNS_LEAD) + ((REFERENCES_LEAD,) if catalog else ())
        for lead in leads:
            out = _replace_bullets_after(out, lead, [DERIVED])
        out = _replace_section(out, "#### 5.2.1 Derived from Principles", DERIVED, r"#### 5\.2\.2")
        if _listed((meta or {}).get("related_standards")):
            out = _replace_section(out, "#### 5.2.2 Related Standard", DERIVED, r"#### 5\.2\.3")
        return _replace_section(out, "#### 5.2.3 Satisfied by Patterns", DERIVED, r"---|#### |## |\Z")
    if kind == "principle":
        out = _replace_section(text, "## 5. Related Standards", DERIVED, r"## ")
        return _replace_section(out, "## 6. Related Patterns", DERIVED, r"---|## |\Z")
    if kind == "pattern":
        out = _relabel_block(text, "**Satisfies standards (IDs)**",
                             ["**Derived from principles (IDs)**", "\n## ", "\n---"], _EveryId())
        return _relabel_block(out, "**Derived from principles (IDs)**", ["\n## ", "\n---", "\n**"], _EveryId())
    return text


# -- domain narratives ---------------------------------------------------------------


def derive_narrative(text: str, domain_standards: Sequence[str], facts: Facts) -> Tuple[str, List[str]]:
    sections: List[str] = []
    std_lines = "\n".join(f"- `{sid}` — {facts.standard_titles.get(sid, '')}" for sid in domain_standards)
    new = _replace_section(text, "## Standards In This Domain", std_lines + "\n", r"## ")
    if new != text:
        sections.append("standards in this domain")

    counts: Dict[str, int] = {}
    for sid in domain_standards:
        for pid in facts.patterns_for_standard.get(sid, []):
            counts[pid] = counts.get(pid, 0) + 1
    ordered = sorted(counts, key=lambda p: (-counts[p], p))
    pat_lines = "\n".join(
        f"- `{pid}` — {facts.pattern_names.get(pid, '')} "
        f"({counts[pid]} of this domain's {len(domain_standards)} standards)"
        for pid in ordered
    ) or "- None yet."
    heading = "## Patterns That Commonly Support This Domain"
    if heading in new:
        newer = _replace_section(new, heading, pat_lines + "\n", r"## ")
    else:
        # A narrative without the section gets it before its review lens, or at the end.
        insert = f"{heading}\n\n{pat_lines}\n\n"
        idx = new.find("## Review Lens")
        newer = new[:idx] + insert + new[idx:] if idx >= 0 else new.rstrip("\n") + "\n\n" + insert
    if newer != new:
        sections.append("patterns supporting this domain")
    return newer, sections


# -- the repository ------------------------------------------------------------


def _read(path: Path) -> Tuple[str, str]:
    """The file's text with `\\n` newlines, and the newline it was written with.
    A byte-order mark stays in the text: the parse reads past it, and a
    rewrite keeps it, as it keeps the line endings."""
    raw = path.read_bytes().decode("utf-8")
    return raw.replace("\r\n", "\n"), ("\r\n" if "\r\n" in raw else "\n")


def derive_repository(manifest: GovernanceManifest, *, write: bool) -> List[Change]:
    """Rewrite (or, with write=False, only find) every stale derived block."""
    facts = load_facts(manifest)
    root = manifest.root
    changes: List[Change] = []

    def apply(path: Path, kind: str, fn) -> None:
        text, newline = _read(path)
        new, sections = fn(text)
        if sections:
            changes.append(Change(path.relative_to(root).as_posix(), kind, sections))
            if write:
                path.write_bytes(new.replace("\n", newline).encode("utf-8"))

    for pid, rel in sorted(facts.principle_paths.items()):
        if rel:
            apply(root / rel, "principle", lambda t: derive_principle(t, facts))
    for sid, rel in sorted(facts.standard_paths.items()):
        apply(root / rel, "standard", lambda t: derive_standard(t, facts))

    patterns_dir = manifest.path("patterns")
    if patterns_dir is not None:
        for path in sorted(patterns_dir.glob("PAT-*.md")):
            apply(path, "pattern", lambda t: derive_pattern(t, facts))

    standards_dir = manifest.path("standards")
    if standards_dir is not None:
        by_folder: Dict[Path, List[str]] = {}
        for sid, rel in facts.standard_paths.items():
            by_folder.setdefault((root / rel).parent, []).append(sid)
        for folder, sids in sorted(by_folder.items()):
            ordered = sorted(sids, key=lambda s: (s.split("-")[0], int(re.sub(r"\D", "", s) or 0)))
            for narrative in sorted(folder.glob("DOMAIN_*.md")):
                apply(narrative, "narrative", lambda t, o=ordered: derive_narrative(t, o, facts))
    return changes


def render_changes(changes: Sequence[Change], *, write: bool) -> List[str]:
    verb = "rewrote" if write else "stale"
    lines = [f"{verb}: {c.path} ({', '.join(c.sections)})" for c in changes]
    lines.append(f"{len(changes)} file(s) {'rewritten' if write else 'with stale derived text'}")
    return lines
