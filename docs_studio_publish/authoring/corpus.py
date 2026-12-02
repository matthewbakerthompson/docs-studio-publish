"""The corpus as this surface shows it: one projection, no second opinions.

Everything the sidebar, the filters and the metadata panel display comes from
here, and every value in it is produced by a function the build or the quality
gate already owns:

* entities come from `model.v1.json` when a build has written one, and from
  `docs_studio_publish.parsing` when it has not -- the same parse either way,
  which is what phase 0 of the plan exists to guarantee;
* `status` and `status_declared` come from `lifecycle.apply_status`, so an
  inherited `Active` reads as `Proposed (declared: Active)` here for exactly the
  reason it does in every publish target;
* the statuses offered as filters come from `GovernancePolicy.statuses`, read
  from the build config, rather than from a list in this file;
* adoption blockers come from `quality.entity_adoption_gaps`, joined on the
  `source_path` the model already carries, and the corpus-wide position comes
  from `quality.adoption_summary`. Neither join is reimplemented here.

**The model artifact is optional, and its absence is reported rather than
hidden.** `artifacts/doc_system/catalog/model.v1.json` is gitignored, so on a
fresh clone there is none. Falling back to parsing the sources keeps the surface
usable on a clone that has never built, and the front end says which of the two
it is looking at -- because a reader who thinks they are seeing the last build's
model when they are seeing the working tree has been misled about the one thing
this surface is for.

**Files the model does not carry are listed as documents, not invented as
entities.** The eight domain narratives under `Standards/` declare no
`standard_id`, and the chunk tree is not modelled at all. They are listed with
their authored title and marked as documents, so the tree is honest about what
the model knows and what it does not.
"""

from __future__ import annotations

import fnmatch
import json
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple

import yaml

from ..errors import ModelValidationError
from ..lifecycle import (
    STATUS_ADOPTED,
    STATUS_DEFERRED,
    STATUS_DEPRECATED,
    STATUS_DRAFT,
    STATUS_PROPOSED,
    STATUS_RETIRED,
    GovernancePolicy,
    apply_status,
)
from ..model import ENTITY_COLLECTIONS, load_model
from ..parsing import (
    _parse_frontmatter,
    parse_individual_principles,
    parse_individual_standards,
    parse_patterns,
)
from ..process import run_hidden
from ..quality import adoption_summary, entity_adoption_gaps
from .fields import spec_to_dict, vocabularies
from .. import record_governance
from ..governance_repo import MANIFEST_NAME, GovernanceRepoError, apply_manifest, load_manifest
from .roots import DEFAULT_ROOT_KEY, READABLE_SUFFIXES, ROOTS, root_groups

DEFAULT_CONFIG_PATH = "docs/single_source/doc_system_config.v1.json"

SOURCE_MODEL = "model"
SOURCE_PARSED = "sources"

# Branches on which the plan's section 7.3 says this must not start. Governance
# content reaches `main` through a pull request with a fingerprint-bound
# approval, and a tool launched from a working tree is a step in front of that
# flow rather than a way around it.
PROTECTED_BRANCH_PATTERNS: Tuple[str, ...] = ("main", "master", "release/*")

# Which visual register a status gets. Keyed off the vocabulary's own constants
# rather than string literals in a stylesheet, and the configured adopted status
# always takes the adopted register -- so an organisation that decides `Active`
# is its word for adopted gets the adopted colour on `Active` without anything
# here changing.
_STATUS_TONES: Dict[str, str] = {
    STATUS_ADOPTED: "adopted",
    STATUS_PROPOSED: "proposed",
    STATUS_DRAFT: "draft",
    STATUS_DEFERRED: "deferred",
    STATUS_DEPRECATED: "deprecated",
    STATUS_RETIRED: "retired",
}

_SEVERITY_TONES: Dict[str, str] = {"HIGH": "high", "MEDIUM": "medium", "LOW": "low"}

_LABEL_FIELD = {"principles": "title", "standards": "title", "patterns": "name"}


@dataclass
class CorpusProjection:
    """One read of the corpus, in the shape the front end consumes."""

    source: str
    source_detail: str
    generated_at: str
    policy: Dict[str, Any] = field(default_factory=dict)
    roots: List[Dict[str, Any]] = field(default_factory=list)
    groups: List[str] = field(default_factory=list)
    entries: List[Dict[str, Any]] = field(default_factory=list)
    adoption: Dict[str, Any] = field(default_factory=dict)
    counts: Dict[str, int] = field(default_factory=dict)
    severities: List[str] = field(default_factory=list)
    status_tones: Dict[str, str] = field(default_factory=dict)
    severity_tones: Dict[str, str] = field(default_factory=dict)
    repository: Dict[str, Any] = field(default_factory=dict)
    default_root: str = DEFAULT_ROOT_KEY
    notes: List[str] = field(default_factory=list)
    form: Dict[str, Any] = field(default_factory=dict)
    vocabularies: Dict[str, List[str]] = field(default_factory=dict)
    placeholder_owners: List[str] = field(default_factory=list)
    writable: bool = False
    write_note: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "source": self.source,
            "source_detail": self.source_detail,
            "generated_at": self.generated_at,
            "policy": self.policy,
            "roots": self.roots,
            "groups": self.groups,
            "entries": self.entries,
            "adoption": self.adoption,
            "counts": self.counts,
            "severities": self.severities,
            "status_tones": self.status_tones,
            "severity_tones": self.severity_tones,
            "repository": self.repository,
            "default_root": self.default_root,
            "notes": self.notes,
            "form": self.form,
            "vocabularies": self.vocabularies,
            "placeholder_owners": self.placeholder_owners,
            "writable": self.writable,
            "write_note": self.write_note,
        }


def load_config(repo_root: Path, config_path: Path | None = None) -> Dict[str, Any]:
    """Read the build config, tolerating a malformed one.

    Tolerant for the same reason `GovernancePolicy.from_mapping` is: falling back
    to the built-in defaults is the safe position, and a surface that refused to
    start over a config typo would send someone looking in the wrong place.
    """
    manifest = _manifest(repo_root)
    default = manifest.publish_config if manifest is not None else (repo_root / DEFAULT_CONFIG_PATH)
    path = config_path or default
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    if not isinstance(raw, dict):
        return {}
    # A governance repository's publish config holds publishing settings only;
    # its content paths and template engine roots come from governance.yaml.
    return apply_manifest(raw, manifest) if manifest is not None else raw


def _manifest(repo_root: Path) -> Any:
    try:
        return load_manifest(repo_root) if (repo_root / MANIFEST_NAME).is_file() else None
    except GovernanceRepoError:
        return None


def model_artifact_path(repo_root: Path, config: Dict[str, Any]) -> Path:
    outputs = config.get("outputs") if isinstance(config, dict) else None
    outputs = outputs if isinstance(outputs, dict) else {}
    root = str(outputs.get("root") or "artifacts/doc_system")
    name = str(outputs.get("model_json") or "catalog/model.v1.json")
    return repo_root / root / name


def load_corpus_model(
    repo_root: Path,
    *,
    config: Dict[str, Any] | None = None,
    model_path: Path | None = None,
) -> Tuple[Dict[str, Any], str, str, List[str]]:
    """The corpus the surface judges against: the build's model, or the sources.

    Public because the write path needs exactly the same corpus the browse view
    is showing. Two answers about what the corpus holds would be two answers
    about whether an id is duplicated.
    """
    resolved_config = config if config is not None else load_config(repo_root)
    return _load_model_or_sources(repo_root, resolved_config, model_path)


def load_projection(
    repo_root: Path,
    *,
    config: Dict[str, Any] | None = None,
    config_path: Path | None = None,
    model_path: Path | None = None,
    include_repository: bool = True,
    writable: bool = False,
    write_note: str = "",
) -> CorpusProjection:
    """Build the whole projection, from the model if there is one."""
    resolved_config = config if config is not None else load_config(repo_root, config_path)
    policy = GovernancePolicy.from_mapping(resolved_config.get("governance"))

    model, source, detail, notes = _load_model_or_sources(
        repo_root, resolved_config, model_path
    )

    gaps_by_path, gaps_by_id = _index_gaps(entity_adoption_gaps(model, policy))
    entities_by_path = _index_entities(model)

    entries = _entries(repo_root, entities_by_path, gaps_by_path, gaps_by_id)
    roots = _roots_with_counts(entries)
    severities = sorted(
        {entry["severity"] for entry in entries if entry["severity"]},
        key=lambda value: list(_SEVERITY_TONES).index(value.upper())
        if value.upper() in _SEVERITY_TONES
        else len(_SEVERITY_TONES),
    )

    return CorpusProjection(
        source=source,
        source_detail=detail,
        generated_at=str(model.get("generated_at", "")),
        policy=policy.to_dict(),
        roots=roots,
        groups=root_groups(),
        entries=entries,
        adoption=adoption_summary(model, policy),
        counts={
            collection: len(model.get(collection, [])) for collection in ENTITY_COLLECTIONS
        },
        severities=severities,
        status_tones={
            status: (
                "adopted" if status == policy.adopted_status else _STATUS_TONES.get(status, "other")
            )
            for status in policy.statuses
        },
        severity_tones=dict(_SEVERITY_TONES),
        repository=repository_state(repo_root) if include_repository else {},
        notes=notes,
        form=spec_to_dict(),
        vocabularies=vocabularies(model, policy.statuses),
        # Sent as the list rather than as the count `GovernancePolicy.to_dict`
        # reports, so the form can say "that owner is a placeholder" while it is
        # being typed instead of after a save. The check that decides is still
        # the policy's, server-side; this is the same list, shown earlier.
        placeholder_owners=list(policy.placeholder_owners),
        # Whether this run writes at all, and the sentence that says why not.
        # Top level rather than folded into `notes`, because the page states it
        # as a mode in the header and not as one more remark in a paragraph.
        writable=writable,
        write_note=write_note,
    )


def _load_model_or_sources(
    repo_root: Path, config: Dict[str, Any], model_path: Path | None
) -> Tuple[Dict[str, Any], str, str, List[str]]:
    path = model_path or model_artifact_path(repo_root, config)
    notes: List[str] = []
    if path.is_file():
        try:
            model = load_model(path)
        except ModelValidationError as exc:
            notes.append(
                f"{_relative(path, repo_root)} did not validate against the model "
                f"contract ({exc}); the sources were parsed instead."
            )
        else:
            return (
                model,
                SOURCE_MODEL,
                f"{_relative(path, repo_root)}, schema {model.get('schema_version', '?')}",
                notes,
            )
    else:
        notes.append(
            f"No build artifact at {_relative(path, repo_root)}. It is gitignored, so "
            "a clone that has not run `python scripts/verify.py` has none."
        )

    return (
        parse_sources(repo_root, config),
        SOURCE_PARSED,
        "parsed from the working tree",
        notes,
    )


def parse_sources(repo_root: Path, config: Dict[str, Any]) -> Dict[str, Any]:
    """Build a model-shaped mapping by parsing the corpus the build parses.

    Only the entity collections and their lifecycle normalisation: no
    traceability, no counts, no fingerprint. Those are the build's work, and a
    reader looking at requirements and blockers needs none of them. What matters
    is that every field here came out of `parsing` and `lifecycle`, so a standard
    reads the same way it will read once the build has run.
    """
    source = config.get("source_of_truth") if isinstance(config, dict) else None
    source = source if isinstance(source, dict) else {}
    globs = {
        "principles": source.get("principles_individual_glob"),
        "standards": source.get("standards_individual_glob"),
        "patterns": source.get("patterns_glob"),
    }

    model: Dict[str, Any] = {"principles": [], "standards": [], "patterns": []}
    if globs["principles"]:
        model["principles"] = parse_individual_principles(globs["principles"], root=repo_root)
    if globs["standards"]:
        model["standards"] = parse_individual_standards(globs["standards"], root=repo_root)
    if globs["patterns"]:
        model["patterns"] = parse_patterns(globs["patterns"], root=repo_root)

    for collection in ENTITY_COLLECTIONS:
        for entity in model[collection]:
            apply_status(entity)
    # What the gate holds an in-force record to and only the repository can
    # say -- its sign-off and the governance blocks it leaves out -- attached
    # here as the build attaches it, so the surface and the build agree.
    governance = record_governance.for_root(repo_root)
    if governance is not None:
        governance.attach_all(model)
    return model


def _index_entities(model: Dict[str, Any]) -> Dict[str, Tuple[str, Dict[str, Any]]]:
    index: Dict[str, Tuple[str, Dict[str, Any]]] = {}
    for collection in ENTITY_COLLECTIONS:
        for entity in model.get(collection, []):
            if not isinstance(entity, dict):
                continue
            path = str(entity.get("source_path") or "").replace("\\", "/")
            if path:
                index.setdefault(path, (collection, entity))
    return index


def _index_gaps(
    rows: Sequence[Dict[str, Any]]
) -> Tuple[Dict[str, List[Dict[str, str]]], Dict[Tuple[str, str], List[Dict[str, str]]]]:
    """Index the gap rows both ways, so a join can miss on neither key."""
    by_path: Dict[str, List[Dict[str, str]]] = {}
    by_id: Dict[Tuple[str, str], List[Dict[str, str]]] = {}
    for row in rows:
        reasons = list(row.get("reasons") or [])
        path = str(row.get("source_path") or "").replace("\\", "/")
        if path:
            by_path[path] = reasons
        by_id[(str(row.get("collection")), str(row.get("entity_id")))] = reasons
    return by_path, by_id


def _entries(
    repo_root: Path,
    entities_by_path: Dict[str, Tuple[str, Dict[str, Any]]],
    gaps_by_path: Dict[str, List[Dict[str, str]]],
    gaps_by_id: Dict[Tuple[str, str], List[Dict[str, str]]],
) -> List[Dict[str, Any]]:
    """One entry per readable file under any root, listed once.

    Once, not once per root: the domain roots are filters over the same files as
    the collection roots, so duplicating the payload would send `APP-01` twice
    and make the two copies able to disagree. The front end selects by path
    prefix instead, which is also what makes a deep link resolvable in any root
    that contains it.
    """
    seen: Dict[str, Dict[str, Any]] = {}
    for root in ROOTS:
        directory = root.directory(repo_root)
        if not directory.is_dir():
            continue
        for path in sorted(directory.rglob("*")):
            if not path.is_file() or path.suffix.lower() not in READABLE_SUFFIXES:
                continue
            relative = _relative(path, repo_root)
            if relative in seen:
                continue
            seen[relative] = _entry(path, relative, entities_by_path, gaps_by_path, gaps_by_id)
    return [seen[key] for key in sorted(seen)]


def _entry(
    path: Path,
    relative: str,
    entities_by_path: Dict[str, Tuple[str, Dict[str, Any]]],
    gaps_by_path: Dict[str, List[Dict[str, str]]],
    gaps_by_id: Dict[Tuple[str, str], List[Dict[str, str]]],
) -> Dict[str, Any]:
    found = entities_by_path.get(relative)
    if found is None:
        return _document_entry(path, relative)

    collection, entity = found
    entity_id = str(entity.get("id") or "")
    reasons = gaps_by_path.get(relative)
    if reasons is None:
        reasons = gaps_by_id.get((collection, entity_id), [])
    return {
        "path": relative,
        "name": path.name,
        "kind": "entity",
        "collection": collection,
        "id": entity_id,
        "title": str(entity.get(_LABEL_FIELD.get(collection, "title")) or ""),
        "severity": str(entity.get("severity") or ""),
        "status": str(entity.get("status") or ""),
        "status_declared": str(entity.get("status_declared") or ""),
        "domain": str(entity.get("domain") or entity.get("primary_domain") or ""),
        "owner_group": str(entity.get("owner_group") or ""),
        "summary": str(entity.get("statement_short") or entity.get("summary") or ""),
        "gaps": reasons,
        "gap_count": len(reasons),
    }


def _document_entry(path: Path, relative: str) -> Dict[str, Any]:
    """A readable file the model does not carry: listed, and labelled as such."""
    title = ""
    identifier = ""
    try:
        meta, _ = _parse_frontmatter(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError):
        # A file whose frontmatter does not parse is still a file someone needs
        # to open and fix, so it is listed under its filename rather than
        # dropped from the tree or turned into a 500.
        meta = {}
    if isinstance(meta, dict):
        title = str(meta.get("title") or "")
        identifier = str(meta.get("chunk_id") or meta.get("id") or "")
    return {
        "path": relative,
        "name": path.name,
        "kind": "document",
        "collection": "",
        "id": identifier,
        "title": title or path.stem.replace("_", " "),
        "severity": "",
        "status": "",
        "status_declared": "",
        "domain": "",
        "owner_group": "",
        "summary": "",
        "gaps": [],
        "gap_count": 0,
    }


def _roots_with_counts(entries: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    roots: List[Dict[str, Any]] = []
    for root in ROOTS:
        prefix = f"{root.path}/"
        matching = [entry for entry in entries if entry["path"].startswith(prefix)]
        roots.append(
            {
                "key": root.key,
                "label": root.label,
                "group": root.group,
                "path": root.path,
                "collection": root.collection,
                "count": len(matching),
                "gap_count": sum(1 for entry in matching if entry["gap_count"]),
            }
        )
    return roots


# -- repository state ----------------------------------------------------


def repository_state(repo_root: Path) -> Dict[str, Any]:
    """The branch and the size of the working-tree change, read and never written.

    Shown in the header because every change this repository publishes travels
    through a commit, a pull request and an approval, and a tool that sits in
    front of that flow should say which working tree the reader is looking at.
    Both invocations are reads, and both go through `run_hidden`, so no console
    window appears.
    """
    branch = _git(repo_root, ("rev-parse", "--abbrev-ref", "HEAD"))
    status = _git(repo_root, ("status", "--porcelain"))
    if branch is None:
        return {
            "git_available": False,
            "branch": "",
            "modified_file_count": 0,
            "protected": False,
            "detail": "git did not answer, so the branch is unknown.",
        }
    modified = [line for line in (status or "").splitlines() if line.strip()]
    return {
        "git_available": True,
        "branch": branch,
        "modified_file_count": len(modified),
        "protected": is_protected_branch(branch),
        "detail": "",
    }


def is_protected_branch(
    branch: str, patterns: Sequence[str] = PROTECTED_BRANCH_PATTERNS
) -> bool:
    name = str(branch or "").strip()
    return any(fnmatch.fnmatch(name, pattern) for pattern in patterns)


def _git(repo_root: Path, arguments: Sequence[str]) -> str | None:
    try:
        completed = run_hidden(
            ["git", *arguments],
            cwd=str(repo_root),
            capture_output=True,
            text=True,
            timeout=30,
        )
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    if completed.returncode != 0:
        return None
    return (completed.stdout or "").strip()


def _relative(path: Path, repo_root: Path) -> str:
    try:
        return str(path.relative_to(repo_root)).replace("\\", "/")
    except ValueError:
        return str(path).replace("\\", "/")
