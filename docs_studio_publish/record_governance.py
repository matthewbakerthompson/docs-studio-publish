"""What adoption needs to know about a record that only its repository can say.

Two facts, attached to each parsed record so the quality gate can hold an
in-force record to them without reading the repository itself:

- **Its board sign-off** (`signoff`): the latest decision on file in the
  sign-off register terrane-governance writes (`paths.signoffs`, one JSON file
  per sign-off), and whether it approves. An approving decision counts when the
  chair approved it, it has not expired, its conditions are met and it is not
  revoked. Whether it is on the record's *present* text -- its approval digest
  -- is terrane-governance's check; this one does not recompute the digest.
- **The governance blocks it leaves out** (`missing_required_chunks`): the
  chunks the doctype registry requires of its kind that it does not place,
  itself or through a fragment it includes.

terrane-governance refuses an Adopted record on both, so the build, the
authoring surface and terrane-governance cannot disagree about what is fit to
be a control. Attached by the build and by the authoring surface alike.
"""

from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Set

from .governance_repo import GovernanceManifest

APPROVING = ("approved", "approved_with_conditions")
_CHUNK_RE = re.compile(r"\{\{chunk:([^}]+)\}\}")
_INCLUDE_RE = re.compile(r"\{\{include:([^}]+)\}\}")
#: Which doctype in the registry each kind of record is.
DOCTYPE_OF = {"principles": "principle", "standards": "ea_standard", "patterns": "pattern"}


def signoffs_by_record(manifest: GovernanceManifest, *, today: Optional[dt.date] = None) -> Dict[str, Dict[str, Any]]:
    folder = manifest.path("signoffs")
    if folder is None or not folder.is_dir():
        return {}
    on = (today or dt.date.today()).isoformat()
    latest: Dict[str, Dict[str, Any]] = {}
    keys: Dict[str, tuple] = {}
    for path in sorted(folder.glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(data, dict):
            continue
        record = str(data.get("record") or "").strip()
        if not record or data.get("revoked"):
            continue
        key = (str(data.get("decided") or ""), str(data.get("id") or ""))
        if record in keys and key <= keys[record]:
            continue
        decision = str(data.get("decision") or "")
        issues: List[str] = []
        if decision in APPROVING:
            if data.get("chair_approved") is not True:
                issues.append("the chair has not approved it")
            expires = str(data.get("expires") or "")
            if expires and expires < on:
                issues.append(f"it expired on {expires}")
            if decision == "approved_with_conditions" and data.get("conditions") and not data.get("conditions_met"):
                issues.append("its conditions are not met")
        state = ("approved" if not issues else "incomplete") if decision in APPROVING else "declined"
        keys[record] = key
        latest[record] = {"id": str(data.get("id") or ""), "decision": decision,
                          "decided": str(data.get("decided") or ""), "board": str(data.get("board") or ""),
                          "state": state, "issues": issues}
    return latest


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


class RecordGovernance:
    """Read the register and the registry once; attach to as many records as asked."""

    def __init__(self, manifest: GovernanceManifest):
        self.manifest = manifest
        self.signoffs = signoffs_by_record(manifest)
        self.required = required_chunks(manifest)

    def attach(self, entity: Dict[str, Any], collection: str, path: Optional[Path] = None) -> None:
        entity["signoff"] = dict(self.signoffs.get(str(entity.get("id") or ""), {}))
        needed = self.required.get(DOCTYPE_OF.get(collection, ""), [])
        source = path if path is not None else self.manifest.root / str(entity.get("source_path") or "")
        placed = placed_chunks(self.manifest, source) if needed else set()
        entity["missing_required_chunks"] = [c for c in needed if c not in placed]

    def attach_all(self, collections: Mapping[str, List[Dict[str, Any]]]) -> None:
        for collection, entities in collections.items():
            for entity in entities:
                self.attach(entity, collection)


def for_root(root: Path) -> Optional[RecordGovernance]:
    """The record governance of the repository at `root`, or None outside one."""
    from .governance_repo import MANIFEST_NAME, load_manifest

    if not (Path(root) / MANIFEST_NAME).is_file():
        return None
    return RecordGovernance(load_manifest(root))
