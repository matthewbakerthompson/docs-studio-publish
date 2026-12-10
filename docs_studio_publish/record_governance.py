"""What adoption needs to know about a record that only its repository can say.

Two facts, attached to each parsed record so the quality gate can hold an
in-force record to them without reading the repository itself:

- **Its board sign-off** (`signoff`): where the record stands with the board,
  read from the sign-off register (`paths.signoffs`, one JSON file per
  sign-off) by `governance.signoffs`: an approval counts only while the
  record's approval digest -- its fields and resolved text, less what the
  decision moves -- is the one the board signed, the chair approved it, it has
  not expired, its conditions are met and it is not revoked. An edit after
  approval leaves it `stale`.
- **The governance blocks it leaves out** (`missing_required_chunks`): the
  chunks the doctype registry requires of its kind that it does not place,
  itself or through a fragment it includes.
- **The values its text cannot resolve** (`unresolved_variables`): the
  `{{variables}}` in its body, the fragments it includes and the chunks it
  places that nothing gives a value to, resolved the way the single-source
  resolver (`governance.singlesource`) resolves them (the manifest's variables, the record's own fields, the
  board's sign-off, and the defaults an unapproved record shows). An in-force
  standard's version control record, for one, needs its effective and next
  review dates.

Attached by the build and by the authoring surface alike, so the two cannot
disagree about what is fit to be a control.
"""

from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Set

from .governance_repo import GovernanceManifest

APPROVING = ("approved", "approved_with_conditions")
VAR_RE = re.compile(r"\{\{\s*([A-Za-z_][\w.]*(?:\(\+\d+\))?)\s*\}\}")
_FIELD_RE = re.compile(r"^[ \t]*(?:[-*][ \t]+)?\*\*([^*\r\n]+)\*\*:[ \t]*(.*?)[ \t]*$", re.M)
#: What an unapproved record's approval record shows, as terrane-governance
#: fills it; a board's sign-off replaces these.
NOT_YET = {"approval_date": "Not approved yet", "approved_by": "Not approved yet",
           "approval_reference": "None yet", "approval_evidence_link": "None yet",
           "circulated_to_groups": "Not circulated yet", "review_window": "Not set",
           # A record's version control record before it is in force; one in
           # force must state real dates (quality: adopted_review_dates_missing).
           "change_type": "Not set", "supersedes_version": "None",
           "effective_date": "Not yet effective", "next_review_date": "Not set"}
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
#: Worked out from the records, never typed: always has a value.
_RELATIONS = ("related_principles", "related_standards", "related_patterns")
_DECISION_WORDS = {"approved": "Approved", "approved_with_conditions": "Approved with conditions",
                   "rejected": "Rejected", "deferred": "Deferred"}
_CHUNK_RE = re.compile(r"\{\{chunk:([^}]+)\}\}")
_INCLUDE_RE = re.compile(r"\{\{include:([^}]+)\}\}")
#: Which doctype in the registry each kind of record is.
DOCTYPE_OF = {"principles": "principle", "standards": "ea_standard", "patterns": "pattern"}


#: The model's key for what in the sign-off register does not read: a sign-off
#: file or the baseline, each message naming its file. The quality gate
#: reports each as `signoff_register_invalid`.
REGISTER_PROBLEMS = "signoff_register_problems"


def _board(manifest: GovernanceManifest, today: Optional[dt.date] = None):
    """The board's view of the repository, or None where it keeps no sign-offs
    and no baseline."""
    folder = manifest.path("signoffs")
    from .governance.config import load_config

    baseline = load_config(manifest.root).path("baseline")
    if (folder is None or not folder.is_dir() or not any(folder.glob("*.json"))) and not (
            baseline is not None and baseline.is_file()):
        return None
    from .governance.board import prepare

    return prepare(manifest.root, (today or dt.date.today()).isoformat())


def register_problems(board) -> List[str]:
    """What in the sign-off register does not read, each naming its file: a
    sign-off file, or the baseline. Never an exemption: what does not read
    approves nothing and covers nothing."""
    if board is None:
        return []
    return [message for _, message in board.signoffs.problems] + list(board.baseline.problems)


def _standings(board) -> Dict[str, Dict[str, Any]]:
    if board is None:
        return {}
    words = {"approved": "approved", "incomplete": "incomplete", "stale": "stale", "decided": "declined",
             "revoked": "revoked", "baseline": "baseline"}
    out: Dict[str, Dict[str, Any]] = {}
    for rid, st in board.standings.items():
        if st.state == "none":
            continue
        if st.signoff is None:    # approved before this register: there is no sign-off to name
            out[rid] = {"id": "", "decision": "", "decided": "", "board": "", "kind": "",
                        "state": words.get(st.state, st.state), "issues": [], "kinds": sorted(st.baseline_kinds),
                        "baseline": st.baseline, "values": {}}
            continue
        s = st.signoff
        out[rid] = {"id": s.id, "decision": s.decision, "decided": s.decided, "board": s.board, "kind": s.kind,
                    "state": words.get(st.state, st.state), "issues": list(st.issues),
                    "kinds": sorted(set(st.kinds) | set(st.baseline_kinds)), "baseline": st.baseline,
                    # The approval record's values, as the decision fills them.
                    "values": s.values() if st.state == "approved" else {}}
    return out


def signoffs_by_record(manifest: GovernanceManifest, *, today: Optional[dt.date] = None) -> Dict[str, Dict[str, Any]]:
    """Where each record stands with the board, on its present text.

    Read with the sign-off register's own rules (`governance.signoffs`): a
    sign-off approves a record only while the record's approval digest (its
    fields and its resolved text, less what the decision itself moves) is the
    one the board signed, the chair approved it, it has not expired and its
    conditions are met. A record edited after its approval is `stale`.
    """
    return _standings(_board(manifest, today))


def required_chunks(manifest: GovernanceManifest) -> Dict[str, List[str]]:
    path = manifest.path("doctype_registry")
    if path is None or not path.is_file():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    return {str(d.get("id")): [str(c) for c in d.get("required_chunk_ids") or []]
            for d in data.get("doctypes") or [] if isinstance(d, dict)}


def placed_chunks(manifest: GovernanceManifest, path: Path) -> Set[str]:
    if not path.is_file():
        return set()
    text = path.read_text(encoding="utf-8")
    placed = set(_CHUNK_RE.findall(text))
    fragments = manifest.path("fragments")
    for name in _INCLUDE_RE.findall(text):
        fragment = fragments / name.strip() if fragments is not None else None
        if fragment is not None and fragment.is_file():
            placed |= set(_CHUNK_RE.findall(fragment.read_text(encoding="utf-8")))
    return {c.strip() for c in placed}


def _snake(label: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", label.strip().lower()).strip("_")


def _lookup(data: Mapping[str, Any], dotted: str) -> Any:
    current: Any = data
    for part in dotted.split("."):
        if not isinstance(current, Mapping) or part not in current:
            return None
        current = current[part]
    return current


class RecordGovernance:
    """Read the register and the registry once; attach to as many records as asked."""

    def __init__(self, manifest: GovernanceManifest):
        self.manifest = manifest
        board = _board(manifest)
        self.signoffs = _standings(board)
        #: What in the sign-off register does not read, each naming its file.
        self.problems = register_problems(board)
        self.required = required_chunks(manifest)
        self.chunk_paths = self._chunk_paths()

    def _chunk_paths(self) -> Dict[str, Path]:
        registry = self.manifest.path("chunk_registry")
        root = self.manifest.path("chunks")
        if registry is None or root is None or not registry.is_file():
            return {}
        data = json.loads(registry.read_text(encoding="utf-8"))
        return {str(c.get("id")): root / str(c.get("path")) for c in data.get("chunks") or []
                if isinstance(c, dict) and c.get("id") and c.get("path")}

    def _text(self, path: Path) -> str:
        """The record's body with what it includes and places, one level deep each."""
        from .parsing import _parse_frontmatter

        raw = path.read_text(encoding="utf-8")
        _, body = _parse_frontmatter(raw)
        parts = [body]
        fragments = self.manifest.path("fragments")
        for name in _INCLUDE_RE.findall(body):
            fragment = fragments / name.strip() if fragments is not None else None
            if fragment is not None and fragment.is_file():
                parts.append(fragment.read_text(encoding="utf-8"))
        for chunk_id in _CHUNK_RE.findall("\n".join(parts)):
            chunk = self.chunk_paths.get(chunk_id.strip())
            if chunk is not None and chunk.is_file():
                parts.append(_parse_frontmatter(chunk.read_text(encoding="utf-8"))[1])
        return "\n".join(parts)

    def undated(self, path: Path) -> List[str]:
        """The review dates the record does not state as dates (YYYY-MM-DD)."""
        from .parsing import _parse_frontmatter

        if not path.is_file():
            return []
        meta, body = _parse_frontmatter(path.read_text(encoding="utf-8"))
        if not meta:
            meta = {_snake(label): value for label, value in _FIELD_RE.findall(body)}
        return [k for k in ("effective_date", "next_review_date") if not _DATE.match(str(meta.get(k) or "").strip())]

    def unresolved(self, entity: Mapping[str, Any], path: Path) -> List[str]:
        """The variables in the record's text that nothing gives a value to."""
        from .parsing import _parse_frontmatter

        if not path.is_file():
            return []
        raw = path.read_text(encoding="utf-8")
        meta, body = _parse_frontmatter(raw)
        if not meta:
            meta = {_snake(label): value for label, value in _FIELD_RE.findall(body)}
        values: Dict[str, Any] = dict(self.manifest.variables or {})
        values["organization"] = self.manifest.organization
        values["document"] = {"id": entity.get("id"), "title": entity.get("title") or entity.get("name"),
                              "status": entity.get("status")}
        for key in ("id", "title", "owner", "version", "status"):
            if entity.get(key):
                values[key] = entity.get(key)
        values.update(NOT_YET)
        values["approval_status"] = entity.get("status") or "Draft"
        values.update({key: "worked out" for key in _RELATIONS})
        values.update({str(k): v for k, v in meta.items() if v not in ("", None)})
        values.update((self.signoffs.get(str(entity.get("id") or ""), {}) or {}).get("values") or {})
        missing: List[str] = []
        for key in VAR_RE.findall(self._text(path)):
            if key == "today" or re.match(r"^review_date\(\+\d+\)$", key):
                continue
            value = _lookup(values, key)
            if isinstance(value, list):
                continue
            if (value is None or isinstance(value, Mapping) or str(value) == "") and key not in missing:
                missing.append(key)
        return missing

    def attach(self, entity: Dict[str, Any], collection: str, path: Optional[Path] = None) -> None:
        signoff = dict(self.signoffs.get(str(entity.get("id") or ""), {}))
        signoff.pop("values", None)
        entity["signoff"] = signoff
        needed = self.required.get(DOCTYPE_OF.get(collection, ""), [])
        source = path if path is not None else self.manifest.root / str(entity.get("source_path") or "")
        placed = placed_chunks(self.manifest, source) if needed else set()
        entity["missing_required_chunks"] = [c for c in needed if c not in placed]
        entity["unresolved_variables"] = self.unresolved(entity, source)
        entity["review_dates_missing"] = self.undated(source)

    def attach_all(self, collections: Dict[str, Any]) -> None:
        """Attach to every record in `collections`, and set what in the register
        does not read under `REGISTER_PROBLEMS`, where the quality gate reads it."""
        for collection, entities in list(collections.items()):
            if collection == REGISTER_PROBLEMS:
                continue
            for entity in entities:
                self.attach(entity, collection)
        if self.problems:
            collections[REGISTER_PROBLEMS] = list(self.problems)
        else:
            collections.pop(REGISTER_PROBLEMS, None)


def for_root(root: Path) -> Optional[RecordGovernance]:
    """The record governance of the repository at `root`, or None outside one."""
    from .governance_repo import MANIFEST_NAME, load_manifest

    if not (Path(root) / MANIFEST_NAME).is_file():
        return None
    return RecordGovernance(load_manifest(root))
