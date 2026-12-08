"""The index: what another repository reads instead of the documents.

Every principle, standard, pattern and enterprise document by id, with its
title, the file that holds it and how it connects, as one JSON file in the
`governance-index/1` format. terrane reads it to check the names an estate
gives (`method_ref: PAT-013`), and nothing on that side parses a document.

The index carries no timestamp, so it changes only when the content does,
and `check` compares bytes: a committed index that the documents no longer
produce is stale, and says so. Records are listed by id within each kind,
which is an order a reader can predict without knowing the folders.
"""

from __future__ import annotations

import json
import re
from typing import Dict, List, Optional, Tuple

from .content import ID_RE, KEY_CONTROL_FIELDS, Corpus, read_catalog, read_register
from .yamlish import as_list

FORMAT = "governance-index/1"
#: Frontmatter field -> catalog column, for the fields the two must agree on.
SAME = {"title": "title", "domain": "domain", "togaf_domain": "togaf_domain", "phase": "phase",
        "severity": "default_severity", "status": "status",
        "version": "version", "owner": "owner_group", "verification_summary": "verification_summary"}
#: The derivation lists, which a catalog often falls behind the documents on;
#: drift there is counted and said, not failed on.
DRIFTED = {"derived_principles": "derived_principle_ids", "reference_ids": "where_derived_reference_ids"}


def shorten(text: str, n: int = 220) -> str:
    text = re.sub(r"\s+", " ", (text or "").strip())
    return text if len(text) <= n else text[:n - 1].rstrip() + "…"


def _listed(value) -> List[str]:
    return [x for x in as_list(value) if x != "TBD"]


def _field(meta: dict, key: str) -> str:
    value = meta.get(key, "")
    if isinstance(value, list):
        return ", ".join(str(v) for v in value)
    return "" if value is None else str(value)


def build_index(corpus: Corpus) -> Tuple[dict, List[str], List[str]]:
    """The index, the problems that make it wrong, and notes worth reading."""
    problems = list(corpus.problems)
    notes: List[str] = []
    principle_ids = set(corpus.ids("principle"))
    pattern_ids = set(corpus.ids("pattern"))

    principles = [{"id": r.id, "title": r.title, "domain": r.domain, "statement": shorten(r.statement), "path": r.path}
                  for r in sorted(corpus.of("principle"), key=lambda r: r.id)]

    catalog_rows = read_catalog(corpus.config)
    catalog = {row.get("standard_id", ""): row for row in catalog_rows} if catalog_rows is not None else None
    catalog_name = corpus.config.paths.get("catalog", "")
    standards: List[dict] = []
    drift = 0
    for r in sorted(corpus.of("standard"), key=lambda r: r.id):
        if catalog is not None:
            row = catalog.get(r.id)
            if row is None:
                problems.append("standard %s has a document and no row in %s" % (r.id, catalog_name))
            else:
                for key, column in SAME.items():
                    if _field(r.meta, key) != (row.get(column) or ""):
                        problems.append("standard %s: the document's %s is %r, the catalog's %r" % (
                            r.id, key, _field(r.meta, key), row.get(column) or ""))
                column = next((c for c in KEY_CONTROL_FIELDS if c in row), None)
                if column is not None and str(r.key_control()).lower() != (row.get(column) or "").strip().lower():
                    problems.append("standard %s: the document's key control is %r, the catalog's %r" % (
                        r.id, str(r.key_control()).lower(), row.get(column) or ""))
                if any(_listed(r.meta.get(key)) != _listed(row.get(column)) for key, column in DRIFTED.items()):
                    drift += 1
        derived = _listed(r.meta.get("derived_principles"))
        for pid in derived:
            if pid not in principle_ids:
                problems.append("standard %s derives from %s, which is not a principle" % (r.id, pid))
        for pid in _listed(r.meta.get("supported_by_patterns")):
            if pid not in pattern_ids:
                problems.append("standard %s is supported by %s, which is not a pattern" % (r.id, pid))
        standards.append({
            "id": r.id, "title": r.title, "domain": r.domain, "togaf_domain": _field(r.meta, "togaf_domain"),
            "phase": _field(r.meta, "phase"), "severity": _field(r.meta, "severity"), "status": r.status,
            "version": r.version, "owner": r.owner, "is_key_control": r.key_control(),
            # The flag's name before "fast path" was retired, kept so the
            # format stays governance-index/1 for readers that use it.
            "fast_path_gate": r.key_control(),
            "derived_from_principles": derived, "references": _listed(r.meta.get("reference_ids")),
            # The policies the standard implements, by their register ids.
            "policies": _listed(r.meta.get("policy_ids")),
            # What a design review cites and a GRC tool keys its tests on.
            "requirements": [{"id": q["id"], "obligation": q["obligation"], "text": q["text"]}
                             for q in r.requirements],
            "satisfied_by_patterns": [], "path": r.path})
    if catalog is not None:
        for sid in sorted(set(catalog) - {s["id"] for s in standards}):
            problems.append("standard %s is in %s with no document" % (sid, catalog_name))
        if drift:
            notes.append("the catalog's derivation lists differ from the documents for %d of %d standards; "
                         "the index follows the documents" % (drift, len(standards)))
    by_id = {s["id"]: s for s in standards}

    # Which patterns satisfy a standard is read off the patterns, whose
    # "Satisfies standards" lists are kept; a standard's own
    # `supported_by_patterns` is mostly `TBD`, and only checked above.
    patterns: List[dict] = []
    for r in sorted(corpus.of("pattern"), key=lambda r: r.id):
        for sid in r.satisfies:
            if sid not in by_id:
                problems.append("pattern %s satisfies %s, which is not a standard" % (r.id, sid))
            else:
                by_id[sid]["satisfied_by_patterns"].append(r.id)
        for pid in r.derived_from:
            if pid not in principle_ids:
                problems.append("pattern %s derives from %s, which is not a principle" % (r.id, pid))
        patterns.append({"id": r.id, "name": r.title, "primary_domain": r.domain,
                         "togaf_domain": _field(r.meta, "togaf_domain"),
                         "last_reviewed": _field(r.meta, "last_reviewed"),
                         "summary": shorten(re.sub(r"\*\*", "", r.statement)),
                         "satisfies_standards": list(r.satisfies), "path": r.path})

    documents = [{"id": r.id, "kind": r.document_kind, "title": r.title, "path": r.path}
                 for r in sorted(corpus.of("document"), key=lambda r: r.id)]

    index = {
        "format": FORMAT,
        "counts": {"principles": len(principles), "standards": len(standards), "patterns": len(patterns),
                   "documents": len(documents)},
        "principles": principles,
        "standards": standards,
        "patterns": patterns,
        "documents": documents,
    }
    # The registers, when the repository keeps them. Added keys, not changed
    # ones, so the format stays governance-index/1 and an index without
    # registers is byte-for-byte what it was.
    policies, controls = _registers(corpus, documents, problems)
    if policies is not None:
        index["counts"]["policies"] = len(policies)
        index["policies"] = policies
    if controls is not None:
        index["counts"]["controls"] = len(controls)
        index["controls"] = controls
    return index, problems, notes


#: Index fields for a register row, in order. Terrane's own names, so a reader
#: there takes a row as it is; `id` is the row's own id, as for every kind.
# `description` and `last_reviewed` were added after the first readers: terrane
# reads the register from here and would otherwise lose a policy's description
# and every review date. Added keys, so the format stays governance-index/1.
POLICY_FIELDS = ("name", "purpose", "description", "regulatory_framework", "owner_org_id", "effective_date",
                 "external_ref", "status", "last_reviewed", "document")
CONTROL_FIELDS = ("name", "description", "control_type", "frequency", "regulatory_framework", "cri_ref",
                  "policy_id", "owner_org_id", "external_ref", "status", "last_reviewed")


def _registers(corpus: Corpus, documents: List[dict], problems: List[str]):
    config = corpus.config
    policy_rows = read_register(config, "policy_register")
    control_rows = read_register(config, "control_register")
    policies = _register_entries(policy_rows, "policy_id", POLICY_FIELDS, "policy", config, problems)
    controls = _register_entries(control_rows, "control_id", CONTROL_FIELDS, "control", config, problems)

    if policies is not None:
        policy_ids = {p["id"] for p in policies}
        for policy in policies:
            path = policy.get("document", "")
            if path and not (config.root / path).is_file():
                problems.append("policy %s names document %s, which is not there" % (policy["id"], path))
        for document in documents:
            if document["kind"] == "policy" and document["id"] not in policy_ids:
                problems.append("policy document %s is not in the policy register" % document["id"])
        if controls is not None:
            for control in controls:
                pid = control.get("policy_id", "")
                if pid and pid not in policy_ids:
                    problems.append("control %s names policy %s, which is not in the policy register"
                                    % (control["id"], pid))
    return policies, controls


def _register_entries(rows, id_column, fields, kind, config, problems):
    if rows is None:
        return None
    entries, seen = [], set()
    for row in rows:
        rid = row.get(id_column, "")
        if not ID_RE.match(rid):
            problems.append("%s register row %r has no usable %s" % (kind, rid, id_column))
            continue
        if rid in seen:
            problems.append("%s %s is in the register twice" % (kind, rid))
            continue
        seen.add(rid)
        entries.append(dict({"id": rid}, **{f: row.get(f, "") for f in fields}))
    return sorted(entries, key=lambda e: e["id"])


def render_index(index: dict) -> str:
    return json.dumps(index, ensure_ascii=False, indent=2) + "\n"


def counts_line(index: dict) -> str:
    return ", ".join("%d %s" % (n, k if n != 1 else k[:-1]) for k, n in index["counts"].items())


def check_index(corpus: Corpus, index: Optional[dict] = None) -> Tuple[bool, str]:
    """Whether the committed index is what the documents make, and a line
    saying which."""
    index = index if index is not None else build_index(corpus)[0]
    path = corpus.config.path("index")
    rel = corpus.config.paths.get("index", "")
    if path is None:
        return True, "this repository keeps no index"
    current = path.read_text(encoding="utf-8") if path.is_file() else ""
    if current != render_index(index):
        return False, "%s is stale; run terrane-governance index" % rel
    return True, "%s is current: %s" % (rel, counts_line(index))


def write_index(corpus: Corpus, index: dict) -> Optional[str]:
    path = corpus.config.path("index")
    if path is None:
        return None
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_index(index), encoding="utf-8", newline="\n")
    return corpus.config.paths["index"]


def index_ids(index: Dict[str, list]) -> Dict[str, str]:
    """Every id in an index, to the kind of record it names."""
    out = {}
    for plural, kind in (("principles", "principle"), ("standards", "standard"), ("patterns", "pattern"),
                         ("documents", "document"), ("policies", "policy"), ("controls", "control")):
        for entry in index.get(plural) or []:
            out[str(entry.get("id"))] = kind
    return out
