"""The records a governance repository holds, read from its documents.

Four kinds, each kept as one document per record and each opening with its
own fields in its own way: a principle and a standard with YAML frontmatter,
a pattern with a `Pattern metadata` list of `- **Field**: value` lines, an
enterprise document with `**Field**: value` lines under its title. The
document is the record; nothing here is read from a second copy of it.

A document's file name starts with its id (`APP-01_...`, `PAT-013_...`),
and the reader holds the two to each other: a file whose name and fields
disagree on what it is is a problem, said with the file's path.
"""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterable, Iterator, List, Optional, Tuple

from .config import Config
from .yamlish import YamlError, as_list, frontmatter

KINDS = ("principle", "standard", "pattern", "document")
#: The plural, as the index and the model name their lists.
PLURAL = {"principle": "principles", "standard": "standards", "pattern": "patterns", "document": "documents"}

#: An id: a prefix and a number (`SEC-03`, `PAT-001`), or a prefix and a
#: token (`POL-INFOSEC`, `CTL-REGE-ACK`) as the policy and control registers
#: name theirs. Capitals, digits and hyphens only, so an id is always safe as
#: a file and page name.
ID_PATTERN = r"[A-Z]{2,6}-(?:\d{2,3}|[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)*)"
ID_IN_NAME = re.compile(r"^(%s)_" % ID_PATTERN)
#: What an id is. A record's id names its page and its file in a package,
#: so nothing else may become one: `principle_id: ../../README` once made a
#: build write over the repository's own README.
ID_RE = re.compile(r"^%s$" % ID_PATTERN)
#: `TBD` is the documents' word for "none recorded yet", not an id.
NOT_AN_ID = {"TBD", "N/A", "NONE", "None", ""}


#: The frontmatter field that marks a standard as a key control, newest
#: first. The method called it fast_path_gate until "fast path" was retired
#: in favour of key controls; a document that still says so reads the same.
KEY_CONTROL_FIELDS = ("is_key_control", "fast_path_gate")


@dataclass
class Record:
    kind: str
    id: str
    title: str
    #: The file, relative to the repository's root, with forward slashes.
    path: str
    source: Path
    status: str = ""
    version: str = ""
    owner: str = ""
    domain: str = ""
    #: The record's own fields as the document gives them, keys in snake case.
    meta: Dict[str, object] = field(default_factory=dict)
    #: The document's text after its frontmatter.
    body: str = ""
    #: A principle's statement, a pattern's summary, a document's purpose.
    statement: str = ""
    #: A standard's statements, one a line, without their requirement ids.
    statements: List[str] = field(default_factory=list)
    #: A standard's statements as requirements: id, key, obligation, text.
    requirements: List[Dict[str, str]] = field(default_factory=list)
    derived_from: List[str] = field(default_factory=list)
    references: List[str] = field(default_factory=list)
    #: The standards a pattern satisfies.
    satisfies: List[str] = field(default_factory=list)
    #: An enterprise document's kind: policy, procedure, guideline...
    document_kind: str = ""

    def field_text(self, key: str) -> str:
        value = self.meta.get(key)
        if isinstance(value, list):
            return ", ".join(str(v) for v in value)
        return str(value) if value is not None else ""

    def key_control(self) -> bool:
        """Whether a standard is a key control: `is_key_control`, or the
        `fast_path_gate` the method used before "fast path" was retired."""
        for key in KEY_CONTROL_FIELDS:
            if self.meta.get(key) not in (None, ""):
                return self.field_text(key).strip().lower() == "true"
        return False


@dataclass
class Corpus:
    config: Config
    records: Dict[str, List[Record]] = field(default_factory=lambda: {k: [] for k in KINDS})
    #: What could not be read, or read two ways, each naming its file.
    problems: List[str] = field(default_factory=list)

    def all(self) -> Iterator[Record]:
        for kind in KINDS:
            yield from self.records[kind]

    def of(self, kind: str) -> List[Record]:
        return self.records[kind]

    def get(self, record_id: str) -> Optional[Record]:
        return self.by_id().get(record_id)

    def by_id(self) -> Dict[str, Record]:
        out: Dict[str, Record] = {}
        for record in self.all():
            out.setdefault(record.id, record)
        return out

    def ids(self, kind: str) -> List[str]:
        return [r.id for r in self.records[kind]]


def snake(label: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", label.strip().lower()).strip("_")


def ids_in(value: object) -> List[str]:
    return [x for x in as_list(value) if x not in NOT_AN_ID]


def section(body: str, heading: str) -> str:
    """The text under the first heading whose words start with `heading`,
    up to the next heading of the same or a higher level."""
    lines = body.split("\n")
    for i, line in enumerate(lines):
        m = re.match(r"^(#{1,6})\s+(.*?)\s*$", line)
        if not m:
            continue
        words = re.sub(r"^[\d.)\s]+", "", m.group(2)).strip().lower()
        if not words.startswith(heading.lower()):
            continue
        level = len(m.group(1))
        out = []
        for nxt in lines[i + 1:]:
            m2 = re.match(r"^(#{1,6})\s", nxt)
            if m2 and len(m2.group(1)) <= level:
                break
            out.append(nxt)
        return "\n".join(out).strip()
    return ""


def first_paragraph(text: str) -> str:
    for para in re.split(r"\n\s*\n", text.strip()):
        para = para.strip()
        if para and not para.startswith(("#", "|", ">", "```")):
            return re.sub(r"\s+", " ", para)
    return ""


def bullets(text: str) -> List[str]:
    out = []
    for line in text.split("\n"):
        m = re.match(r"^\s*(?:[-*]|\d+[.)])\s+(.*\S)\s*$", line)
        if m:
            out.append(m.group(1))
    return out


#: A statement with its requirement id and obligation: `R01 (must): text`.
#: The key is never renumbered, so a GRC tool's history stays on it.
REQUIREMENT_RE = re.compile(r"^(R\d{2,3})\s*\((must|should|may)\)\s*:\s*(.+)$", re.I)


def requirements(standard_id: str, items: List[str]) -> List[Dict[str, str]]:
    """Each statement as a requirement. One written without an id keeps its
    text, with an empty id, key and obligation."""
    out = []
    for item in items:
        m = REQUIREMENT_RE.match(item)
        if m:
            key = m.group(1).upper()
            out.append({"id": "%s-%s" % (standard_id, key), "key": key,
                        "obligation": m.group(2).lower(), "text": m.group(3).strip()})
        else:
            out.append({"id": "", "key": "", "obligation": "", "text": item})
    return out


def _files(folder: Optional[Path]) -> List[Path]:
    if folder is None or not folder.is_dir():
        return []
    return sorted(p for p in folder.rglob("*.md") if ID_IN_NAME.match(p.name))


def _title_line(body: str) -> str:
    for line in body.split("\n"):
        if line.startswith("# "):
            return line[2:].strip()
    return ""


def _strip_id(title: str, record_id: str) -> str:
    """A heading's words without the id and the `(v1)` it often carries."""
    title = re.sub(r"^%s\s*[—–:-]\s*" % re.escape(record_id), "", title.strip())
    return re.sub(r"\s*\(v\d+(?:\.\d+)*\)\s*$", "", title)


def own_id(found: object, path: Path, corpus: Corpus) -> str:
    """The record's id: what its document says, held to its file name.

    A document that names another id is a problem said with its path; one
    whose id is not an id at all (`../x`, `APP 01`) is read as its file
    name's, so the id that reaches a path is always one."""
    file_id = ID_IN_NAME.match(path.name).group(1)
    said = str(found or "").strip()
    if not said:
        return file_id
    if not ID_RE.match(said):
        corpus.problems.append("%s says its id is %r, which is not an id; read as %s" % (
            corpus.config.rel(path), said, file_id))
        return file_id
    if said != file_id:
        corpus.problems.append("%s says it is %s" % (corpus.config.rel(path), said))
    return said


def _read(path: Path, corpus: Corpus) -> Tuple[dict, str]:
    text = path.read_text(encoding="utf-8")
    try:
        meta, body, _ = frontmatter(text)
    except YamlError as exc:
        corpus.problems.append("%s: its frontmatter does not read: %s" % (corpus.config.rel(path), exc))
        return {}, text.replace("\r\n", "\n")
    return {snake(str(k)): v for k, v in meta.items()}, body


def read_principles(corpus: Corpus) -> None:
    for path in _files(corpus.config.path("principles")):
        meta, body = _read(path, corpus)
        rid = own_id(meta.get("principle_id"), path, corpus)
        statement = first_paragraph(section(body, "principle statement"))
        corpus.records["principle"].append(Record(
            kind="principle", id=rid, path=corpus.config.rel(path), source=path, meta=meta, body=body,
            title=str(meta.get("title") or _strip_id(_title_line(body), rid)),
            status=str(meta.get("status") or ""), version=str(meta.get("version") or ""),
            owner=str(meta.get("owner") or ""), domain=str(meta.get("domain") or ""), statement=statement))


def read_standards(corpus: Corpus) -> None:
    for path in _files(corpus.config.path("standards")):
        meta, body = _read(path, corpus)
        if not str(meta.get("standard_id") or "").strip():
            corpus.problems.append("%s says it is nothing: its frontmatter has no standard_id" % corpus.config.rel(path))
        rid = own_id(meta.get("standard_id"), path, corpus)
        reqs = requirements(rid, bullets(section(body, "standard statement")))
        statements = [r["text"] for r in reqs]
        keys = [r["key"] for r in reqs]
        if any(keys) and not all(keys):
            corpus.problems.append("standard %s gives requirement ids to %d of its %d statements"
                                   % (rid, len([k for k in keys if k]), len(keys)))
        repeated = sorted({k for k in keys if k and keys.count(k) > 1})
        if repeated:
            corpus.problems.append("standard %s uses requirement id %s more than once" % (rid, ", ".join(repeated)))
        corpus.records["standard"].append(Record(
            kind="standard", id=rid, path=corpus.config.rel(path), source=path, meta=meta, body=body,
            title=str(meta.get("title") or ""), status=str(meta.get("status") or ""),
            version=str(meta.get("version") or ""), owner=str(meta.get("owner") or ""),
            domain=str(meta.get("domain") or ""), statements=statements, requirements=reqs,
            statement=re.sub(r"`", "", statements[0]) if statements else "",
            derived_from=ids_in(meta.get("derived_principles")), references=ids_in(meta.get("reference_ids"))))


def _pattern_field(text: str, label: str) -> str:
    m = re.search(r"^\s*-\s+\*\*%s\*\*:\s+(.+?)\s*$" % re.escape(label), text, flags=re.M)
    return m.group(1).strip() if m else ""


def _pattern_summary(text: str) -> str:
    """The paragraph under the title: the second paragraph, or the second
    line of the first when no blank line separates them."""
    paras = [x.strip() for x in re.split(r"\n\s*\n+", text) if x.strip()]
    if len(paras) > 1 and not paras[0].count("\n"):
        return re.sub(r"\s+", " ", paras[1])
    if paras:
        head = paras[0].split("\n", 1)
        if len(head) == 2:
            return re.sub(r"\s+", " ", head[1])
        if len(paras) > 1:
            return re.sub(r"\s+", " ", paras[1])
    return ""


def _id_block(text: str, label: str) -> List[str]:
    m = re.search(r"\*\*%s\*\*(.*?)(\n\*\*|\n---|\n## |\Z)" % re.escape(label), text, flags=re.S)
    out: List[str] = []
    for found in re.findall(r"`([A-Z]{2,6}-\d{2,3})`", m.group(1) if m else ""):
        if found not in out:
            out.append(found)
    return out


def _reference_block(text: str) -> List[str]:
    m = re.search(r"\*\*Where derived \(references\)\*\*(.*?)(\n\*\*|\n---|\n## |\Z)", text, flags=re.S)
    return bullets(m.group(1)) if m else []


def read_patterns(corpus: Corpus) -> None:
    for path in _files(corpus.config.path("patterns")):
        if not path.name.startswith("PAT-"):
            continue
        meta, body = _read(path, corpus)
        text = body
        fields = {snake(k): v.strip().strip("`").strip()
                  for k, v in re.findall(r"^\s*-\s+\*\*([^*]+)\*\*:\s+(.+?)\s*$", section(text, "pattern metadata"),
                                         flags=re.M)}
        meta = dict(fields, **meta)
        m = re.search(r"^\s*-\s+\*\*Pattern ID\*\*:\s+`([^`]+)`\s*$", text, flags=re.M)
        rid = own_id(m.group(1) if m else "", path, corpus)
        name = _pattern_field(text, "Name") or _strip_id(_title_line(text), rid)
        corpus.records["pattern"].append(Record(
            kind="pattern", id=rid, path=corpus.config.rel(path), source=path, meta=meta, body=body, title=name,
            status=str(meta.get("status") or ""), version=str(meta.get("version") or ""),
            owner=str(meta.get("owner_group") or meta.get("owner") or ""),
            domain=_pattern_field(text, "Primary domain"), statement=_pattern_summary(text),
            satisfies=_id_block(text, "Satisfies standards (IDs)"),
            derived_from=_id_block(text, "Derived from principles (IDs)"), references=_reference_block(text)))


def read_documents(corpus: Corpus) -> None:
    folder = corpus.config.path("documents")
    if folder is None or not folder.is_dir():
        return
    for sub in sorted(p for p in folder.iterdir() if p.is_dir()):
        for path in sorted(sub.glob("*.md")):
            m = ID_IN_NAME.match(path.name)
            if not m:
                continue
            meta, body = _read(path, corpus)
            inline = {snake(k): v.strip() for k, v in
                      re.findall(r"^\*\*([^*]+)\*\*:\s*(.+?)\s*$", body.split("\n## ", 1)[0], flags=re.M)}
            meta = dict(inline, **meta)
            rid = m.group(1)
            title = _title_line(body)
            corpus.records["document"].append(Record(
                kind="document", id=rid, path=corpus.config.rel(path), source=path, meta=meta, body=body,
                title=re.sub(r"^%s\s+[—-]\s+" % ID_PATTERN, "", title) if title else path.stem,
                status=str(meta.get("status") or ""), version=str(meta.get("version") or ""),
                owner=str(meta.get("owner") or ""),
                statement=first_paragraph(section(body, "purpose")),
                document_kind=corpus.config.document_kinds.get(sub.name, sub.name)))


def read_corpus(config: Config) -> Corpus:
    corpus = Corpus(config=config)
    read_principles(corpus)
    read_standards(corpus)
    read_patterns(corpus)
    read_documents(corpus)
    seen: Dict[str, str] = {}
    for record in corpus.all():
        if record.id in seen:
            corpus.problems.append("%s is %s and so is %s" % (record.id, seen[record.id], record.path))
        else:
            seen[record.id] = record.path
    return corpus


def read_register(config: Config, key: str) -> Optional[List[Dict[str, str]]]:
    """A register's rows (`policy_register`, `control_register`), or None when
    the repository keeps none. One row a record, columns by name."""
    path = config.path(key)
    if path is None or not path.is_file():
        return None
    with path.open(newline="", encoding="utf-8-sig") as handle:
        return [{k: (v or "").strip() for k, v in row.items() if k}
                for row in csv.DictReader(line for line in handle if line.strip())]


def read_catalog(config: Config) -> Optional[List[Dict[str, str]]]:
    """The standards as one table, where the repository keeps one."""
    path = config.path("catalog")
    if path is None or not path.is_file():
        return None
    with path.open(newline="", encoding="utf-8-sig") as handle:
        return [row for row in csv.DictReader(line for line in handle if line.strip())]


def iter_ids(records: Iterable[Record]) -> List[str]:
    return [r.id for r in records]
