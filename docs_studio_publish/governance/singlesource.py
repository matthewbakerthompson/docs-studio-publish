"""One source, many documents: chunks, includes and variables, resolved.

A sentence every policy carries is written once, as a chunk, and placed
with `{{chunk:cross.governance.approval_record.v1}}`; a fragment of a file
with `{{include:standard_footer.md}}`; a value with `{{org.name}}` or a
document's own field (`{{approval_status}}`); a list with
`{{foreach:reviewers}}...{{_item}}...{{/foreach}}`. Change the chunk and
every document that places it changes on the next build.

What does not resolve is a finding, and the token stays in the text where a
reader will see it. The older engine wrote an HTML comment in its place,
which hid the hole from the reader of the published page and from the gate.
`{{today}}` is the build's date, given to it, so two builds of the same
content on two days are the same bytes; a fenced code block is left alone,
since `{{label}}` there is a Mermaid hexagon, not a variable.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .config import Config
from .content import Record
from .findings import Finding
from .yamlish import YamlError, frontmatter

CHUNK_RE = re.compile(r"\{\{chunk:([^}]+)\}\}")
INCLUDE_RE = re.compile(r"\{\{include:([^}]+)\}\}")
FOREACH_RE = re.compile(r"\{\{foreach:([^}]+)\}\}(.*?)\{\{/foreach\}\}", re.S)
VAR_RE = re.compile(r"\{\{\s*([A-Za-z_][\w.]*(?:\(\+\d+\))?)\s*\}\}")
FENCE_RE = re.compile(r"^(```|~~~)[^\n]*\n.*?^\1[ \t]*$", re.S | re.M)
MAX_DEPTH = 10

#: The doctype a chunk's `allowed_doctypes` names each kind of record by.
DOCTYPE = {"principle": "principle", "standard": "ea_standard", "pattern": "pattern"}


@dataclass
class Resolved:
    record: str
    text: str
    findings: List[Finding] = field(default_factory=list)
    chunks: List[str] = field(default_factory=list)

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.text.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class Chunk:
    id: str
    path: Path
    title: str = ""
    allowed: Tuple[str, ...] = ()


def load_registry(config: Config) -> Tuple[Dict[str, Chunk], List[str]]:
    """The chunk registry by id, and what in it is wrong."""
    path = config.path("chunk_registry")
    chunks_root = config.path("chunks")
    problems: List[str] = []
    out: Dict[str, Chunk] = {}
    if path is None or not path.is_file():
        return out, problems
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        return out, ["%s does not read: %s" % (config.paths["chunk_registry"], exc)]
    items = data.get("chunks") if isinstance(data, dict) else data
    for item in items or []:
        if not isinstance(item, dict):
            continue
        cid = str(item.get("id") or "").strip()
        rel = str(item.get("path") or "").strip().replace("\\", "/")
        if not cid or not rel:
            problems.append("a chunk in the registry has no id or no path: %r" % item)
            continue
        base = chunks_root if chunks_root is not None else path.parent
        out[cid] = Chunk(cid, base / rel, str(item.get("title") or ""), tuple(item.get("allowed_doctypes") or ()))
    return out, problems


NONE_RECORDED = "None recorded yet"
#: What an approval record says before a sign-off fills it: the method's
#: approval chunk is placed in every document, and a draft's should read as
#: a draft's, not as a list of holes. A sign-off (`signoffs.py`) or the
#: document's own fields say otherwise; the gate requires a sign-off before a
#: record counts as Adopted, which is where a missing approval matters.
NOT_YET = {"approval_date": "Not approved yet", "approved_by": "Not approved yet",
           "approval_reference": "None yet", "approval_evidence_link": "None yet",
           "circulated_to_groups": "Not circulated yet", "review_window": "Not set",
           # A record's version control record before it is in force; one in
           # force must state real dates (quality: adopted.review_dates).
           "change_type": "Not set", "supersedes_version": "None",
           "effective_date": "Not yet effective", "next_review_date": "Not set"}


def relation_values(corpus) -> Dict[str, Dict[str, str]]:
    """Each record's related principles, standards and patterns, as the
    traceability chunk places them (`{{related_standards}}`), worked out
    from the records rather than typed into each document: a standard's
    principles are the ones it derives from, its patterns the ones that
    satisfy it, and so on. A document that names its related standards gets
    the principles behind them and the patterns that meet them."""
    standards = {r.id: r for r in corpus.of("standard")}
    patterns = corpus.of("pattern")
    met_by: Dict[str, List[str]] = {}
    for p in patterns:
        for sid in p.satisfies:
            met_by.setdefault(sid, []).append(p.id)
    derived: Dict[str, List[str]] = {}
    for s in standards.values():
        for pid in s.derived_from:
            derived.setdefault(pid, []).append(s.id)

    def text(ids) -> str:
        ids = sorted(dict.fromkeys(ids))
        return ", ".join(ids) if ids else NONE_RECORDED

    out: Dict[str, Dict[str, str]] = {}
    for r in corpus.of("principle"):
        sids = derived.get(r.id, [])
        out[r.id] = {"related_principles": r.id, "related_standards": text(sids),
                     "related_patterns": text(p for s in sids for p in met_by.get(s, []))}
    for r in standards.values():
        out[r.id] = {"related_principles": text(r.derived_from), "related_standards": r.id,
                     "related_patterns": text(met_by.get(r.id, []))}
    for r in patterns:
        out[r.id] = {"related_principles": text(r.derived_from or [p for s in r.satisfies
                                                                    for p in getattr(standards.get(s), "derived_from",
                                                                                     [])]),
                     "related_standards": text(r.satisfies), "related_patterns": r.id}
    for r in corpus.of("document"):
        named = [x.strip() for x in str(r.meta.get("related_standards") or "").replace(";", ",").split(",")
                 if x.strip() in standards]
        out[r.id] = {"related_standards": text(named),
                     "related_principles": text(p for s in named for p in standards[s].derived_from),
                     "related_patterns": text(p for s in named for p in met_by.get(s, []))}
    return out


class Resolver:
    """Resolves records against one repository's chunks and variables, on
    one date."""

    def __init__(self, config: Config, date: str, relations: Optional[Dict[str, Dict[str, str]]] = None,
                 signoffs: Optional[Dict[str, Dict[str, str]]] = None, neutral: bool = False,
                 settings_as_names: bool = True):
        self.relations = relations or {}
        self.signoffs = signoffs or {}
        #: Resolve for a sign-off's digest: what a decision moves, and the
        #: date, left as names, so neither the decision nor the day a build
        #: runs changes what the decision bound to (`signoffs.py`).
        self.neutral = neutral
        #: Under `neutral`, leave the organization's settings as names too.
        #: False only for the digest a `governance-signoff/1` file binds to,
        #: which took them as their values (`signoffs.legacy_digest`).
        self.settings_as_names = settings_as_names
        self.config = config
        self.date = dt.date.fromisoformat(date)
        self.registry, self.registry_problems = load_registry(config)
        self.chunks_root = config.path("chunks")
        self.fragments_root = config.path("fragments")

    def within(self, path: Path) -> bool:
        """Whether a file read into a document sits inside the repository."""
        try:
            path.resolve().relative_to(self.config.root.resolve())
            return True
        except ValueError:
            return False

    def doctype(self, record: Record) -> str:
        return DOCTYPE.get(record.kind) or record.document_kind or record.kind

    def variables(self, record: Record) -> Dict[str, Any]:
        merged: Dict[str, Any] = dict(self.config.variables)
        merged["organization"] = self.config.organization
        merged["document"] = {"id": record.id, "title": record.title, "status": record.status,
                              "version": record.version, "owner": record.owner, "kind": record.kind,
                              "path": record.path}
        # The record's own fields under the names templates and chunks use,
        # then what a draft's approval record says, then what was worked
        # out from the other records.
        merged.update({k: v for k, v in (("id", record.id), ("title", record.title), ("owner", record.owner),
                                         ("version", record.version), ("status", record.status)) if v})
        merged.update(NOT_YET)
        merged["approval_status"] = record.status or "Draft"
        merged.update(self.relations.get(record.id, {}))
        # What the document itself says wins over what was worked out, and
        # a decision the board recorded wins over a field typed by hand.
        merged.update({k: v for k, v in record.meta.items() if v not in ("", None)})
        merged.update(self.signoffs.get(record.id, {}))
        if self.neutral:
            from .signoffs import LIFECYCLE
            merged.update({key: "<%s>" % key for key in LIFECYCLE})
            merged["document"] = dict(merged["document"], status="<status>")
        return merged

    def resolve(self, record: Record, text: Optional[str] = None) -> Resolved:
        out = Resolved(record=record.id, text="")
        body = record.body if text is None else text
        fences: List[str] = []

        def keep(m: re.Match) -> str:
            fences.append(m.group(0))
            return "\x00FENCE%d\x00" % (len(fences) - 1)

        body = FENCE_RE.sub(keep, body)
        body = self._chunks(body, record, out, [], 0)
        body = self._includes(body, record, out, [], 0)
        body = FENCE_RE.sub(keep, body)
        variables = self.variables(record)
        body = self._foreach(body, variables)
        body = self._variables(body, variables, record, out)
        body = re.sub("\x00FENCE(\\d+)\x00", lambda m: fences[int(m.group(1))], body)
        out.text = body
        # A token placed twice is one hole, said once.
        out.findings = list(dict.fromkeys(out.findings))
        return out

    def _chunks(self, text: str, record: Record, out: Resolved, stack: List[str], depth: int) -> str:
        def replace(m: re.Match) -> str:
            cid = m.group(1).strip()
            if depth >= MAX_DEPTH or cid in stack:
                out.findings.append(Finding("single_source.circular", "error", record.id,
                                            "the chunk %s places itself" % cid))
                return m.group(0)
            chunk = self.registry.get(cid)
            path = chunk.path if chunk is not None else (
                self.chunks_root / ("%s.md" % cid) if self.chunks_root is not None else None)
            if path is not None and path.is_file() and not self.within(path):
                out.findings.append(Finding("single_source.outside", "error", record.id,
                                            "the chunk %s is registered outside the repository and is not placed"
                                            % cid))
                return m.group(0)
            if path is None or not path.is_file():
                out.findings.append(Finding("single_source.missing_chunk", "error", record.id,
                                            "the chunk %s is %s" % (cid, "not in the registry" if chunk is None
                                                                     else "registered at %s, which is not there"
                                                                     % self.config.rel(path))))
                return m.group(0)
            if chunk is not None and chunk.allowed and self.doctype(record) not in chunk.allowed:
                out.findings.append(Finding("single_source.chunk_not_allowed", "warning", record.id,
                                            "the chunk %s is not registered for a %s" % (cid, self.doctype(record))))
            if cid not in out.chunks:
                out.chunks.append(cid)
            body = _body_of(path)
            return self._chunks(body.strip("\n"), record, out, stack + [cid], depth + 1)

        return CHUNK_RE.sub(replace, text)

    def _includes(self, text: str, record: Record, out: Resolved, stack: List[str], depth: int) -> str:
        def replace(m: re.Match) -> str:
            rel = m.group(1).strip()
            if depth >= MAX_DEPTH or rel in stack:
                out.findings.append(Finding("single_source.circular", "error", record.id,
                                            "the fragment %s includes itself" % rel))
                return m.group(0)
            candidates = [p for p in ((self.fragments_root / rel) if self.fragments_root else None,
                                      record.source.parent / rel) if p is not None]
            found = next((p for p in candidates if p.is_file()), None)
            if found is not None and not self.within(found):
                # `{{include:C:/Windows/win.ini}}` or `../../secrets.env`
                # would publish whatever the machine building it can read.
                out.findings.append(Finding("single_source.outside", "error", record.id,
                                            "the fragment %s is outside the repository and is not included" % rel))
                return m.group(0)
            if found is None:
                out.findings.append(Finding("single_source.missing_include", "error", record.id,
                                            "the fragment %s is not there" % rel))
                return m.group(0)
            return self._includes(_body_of(found).strip("\n"), record, out, stack + [rel], depth + 1)

        return INCLUDE_RE.sub(replace, text)

    def _foreach(self, text: str, variables: Dict[str, Any]) -> str:
        def replace(m: re.Match) -> str:
            value = _lookup(variables, m.group(1).strip())
            if isinstance(value, str):
                value = [v.strip() for v in value.split(",") if v.strip()]
            if not isinstance(value, list) or not value:
                return "_None_"
            return "".join(m.group(2).replace("{{_item}}", str(item)) for item in value)

        return FOREACH_RE.sub(replace, text)

    def _is_setting(self, key: str, record: Record) -> bool:
        """Whether `{{key}}` names an organization setting (`organization`, or
        a key under `variables:`) the record's own fields do not override."""
        first = key.split(".")[0]
        if first != "organization" and first not in self.config.variables:
            return False
        return record.meta.get(first) in ("", None)

    def _variables(self, text: str, variables: Dict[str, Any], record: Record, out: Resolved) -> str:
        def replace(m: re.Match) -> str:
            key = m.group(1)
            if key == "today":
                return "<today>" if self.neutral else self.date.isoformat()
            review = re.match(r"^review_date\(\+(\d+)\)$", key)
            if review and self.neutral:
                return "<review_date>"
            if review:
                return (self.date + dt.timedelta(days=int(review.group(1)))).isoformat()
            if self.neutral and self.settings_as_names and self._is_setting(key, record):
                return "<%s>" % key
            value = _lookup(variables, key)
            if isinstance(value, list):
                return ", ".join(str(v) for v in value) if value else "_None_"
            if value is None or isinstance(value, dict) or str(value) == "":
                out.findings.append(Finding("single_source.unresolved_variable", "warning", record.id,
                                            "{{%s}} has no value" % key))
                return m.group(0)
            return str(value)

        return VAR_RE.sub(replace, text)


def _body_of(path: Path) -> str:
    text = path.read_text(encoding="utf-8")
    try:
        _, body, _ = frontmatter(text)
    except YamlError:
        body = text.replace("\r\n", "\n")
    return body


def _lookup(data: Dict[str, Any], dotted: str) -> Any:
    current: Any = data
    for part in dotted.split("."):
        if not isinstance(current, dict) or part not in current:
            return None
        current = current[part]
    return current
