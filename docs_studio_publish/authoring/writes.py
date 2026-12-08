"""The write path, and the three verdicts that make it safe to have one.

ArchPort's `POST /api/docs/file` was twenty lines: an extension allowlist, a path
check, and `write_text`. Its governance guard lived in the browser, so a direct
POST went round it. This module is the replacement, and the reason phase 2 is the
phase that justifies the project.

The design question a write path in a governance repository has to answer is
that a draft which is not yet valid must stay saveable -- or authoring is
impossible, since most of this corpus is in that state -- while a write that
would fail the build must not be accepted. Those describe different writes, so
there are three verdicts rather than two.

**Refused (nothing written).** Not "unfinished" but "corrupt or
build-breaking", and never a legitimate intermediate state: a path outside the
write scope, frontmatter that does not parse, an id that no longer matches the
filename or the model, a duplicate id, a dangling `derived_principles` or
`reference_ids` entry, an unresolved `{{chunk:}}` directive, a status outside the
governed vocabulary, a body over the size cap, or a file whose bytes changed
underneath the author. The candidate is validated before it is moved into place,
so a refusal leaves the file byte-identical.

**Saved with warnings.** Everything that means "not finished yet": no evidence
type, no owner group, no verification summary, no severity, placeholder text, no
supporting pattern. This is most of the findings in this corpus -- `APP-01` saves
today with four -- and the warnings come back as the author's work list at the
moment they can act on it. A gate that refused these would refuse almost every
file in the repository, which is exactly why `quality.py` splits its tiers by
lifecycle status. The editor inherits that asymmetry rather than inventing a
stricter one.

**Gated.** Exactly one act is gated: setting `status` to the adopted status while
`quality._adoption_defects` returns anything. That is the one write which is an
organization's assertion rather than a draft, and it is the one the build turns into
an error. The refusal names every blocker and the response offers the
alternative, so the author's other edits are never lost.

**The invariant, which is a test:** the editor can write content that produces
warnings and cannot write content that produces errors. A build failure caused
by an editor save is impossible by construction, and the editor never holds a
rule stricter than the gate, because it calls the gate.

Two things this module deliberately does not do. It never reimplements a check:
findings come from `evaluate_model_quality` run over the current model with this
one entity substituted, filtered to that entity, and adoption blockers come from
`quality.entity_adoption_gaps`. And it never trusts what was posted: the
candidate text is parsed back through `docs_studio_publish.parsing` -- the same
function the build calls -- and it is that parsed entity, not the request body,
that the gate sees.

Mechanically the write is: render the candidate, put it in a temporary file
beside the target, validate *that file* by parsing it, and only then `os.replace`
it onto the target. The bytes that were validated are the bytes that land, the
replace is atomic, and a refusal removes the temporary file without the target
ever having been opened for writing.
"""

from __future__ import annotations

import copy
import hashlib
import os
import secrets
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Mapping, Tuple

import yaml

from ..lifecycle import (
    SOURCE_ALIASED,
    SOURCE_UNRECOGNIZED,
    GovernancePolicy,
    apply_status,
)
from ..model import ENTITY_COLLECTIONS
from .. import record_governance
from ..parsing import parse_principle_file, parse_standard_file
from ..quality import SEVERITY_ERROR, entity_adoption_gaps, evaluate_model_quality
from . import fields as field_spec
from . import frontmatter
from .roots import relative_to_repo, resolve_write_path

# The largest file this surface will write. Generous against the corpus -- the
# longest standard is a few tens of kilobytes -- and finite, which ArchPort's
# handler was not.
MAX_FILE_BYTES = 512 * 1024

VERDICT_SAVED = "saved"
VERDICT_REFUSED = "refused"
VERDICT_GATED = "gated"

_PARSERS = {
    "standards": parse_standard_file,
    "principles": parse_principle_file,
}


@dataclass
class SaveOutcome:
    """One verdict, in the shape both the HTTP layer and the tests read."""

    verdict: str
    status: int
    code: str = ""
    detail: str = ""
    findings: List[Dict[str, Any]] = field(default_factory=list)
    blockers: List[Dict[str, str]] = field(default_factory=list)
    changed_keys: List[str] = field(default_factory=list)
    unchanged_keys: List[str] = field(default_factory=list)
    sha256: str = ""
    path: str = ""
    entity_id: str = ""
    collection: str = ""
    alternative_status: str = ""
    checked_against: str = ""
    notes: List[str] = field(default_factory=list)

    @property
    def written(self) -> bool:
        return self.verdict == VERDICT_SAVED

    def to_dict(self) -> Dict[str, Any]:
        return {
            "ok": self.written,
            "verdict": self.verdict,
            "error": self.code,
            "detail": self.detail,
            "findings": self.findings,
            "blockers": self.blockers,
            "changed_keys": self.changed_keys,
            "unchanged_keys": self.unchanged_keys,
            "sha256": self.sha256,
            "path": self.path,
            "entity_id": self.entity_id,
            "collection": self.collection,
            "alternative_status": self.alternative_status,
            "checked_against": self.checked_against,
            "notes": self.notes,
        }


def _refuse(code: str, detail: str, *, status: int = 400, **extra: Any) -> SaveOutcome:
    return SaveOutcome(VERDICT_REFUSED, status, code=code, detail=detail, **extra)


def save_document(
    repo_root: Path,
    rel_path: str,
    changes: Mapping[str, Any],
    *,
    expected_sha256: str,
    config: Mapping[str, Any] | None = None,
    policy: GovernancePolicy | None = None,
    model: Mapping[str, Any] | None = None,
    writable: bool = True,
    write_refusal: str = "",
    dry_run: bool = False,
) -> SaveOutcome:
    """Validate a frontmatter change and, if the verdict allows, land it.

    `model` is the corpus this candidate is judged against and is passed in
    rather than loaded here, so a caller checking a hundred entities loads it
    once. `dry_run` runs every check and skips the `os.replace`, which is how the
    invariant test covers the whole corpus without touching the working tree.
    """
    if not writable:
        return _refuse(
            "writes_disabled",
            write_refusal
            or "This run is not permitted to write. It is reading the corpus only.",
            status=403,
        )

    resolved = resolve_write_path(repo_root, rel_path)
    if resolved is None:
        return _refuse(
            "out_of_scope",
            "That path is not a markdown file inside a writable root. The chunk "
            "tree is readable and not writable, and everything else in the "
            "repository is outside this surface entirely.",
            status=403,
            path=str(rel_path or ""),
        )

    relative = relative_to_repo(resolved, repo_root)
    if not resolved.is_file():
        # Creation is a different act with different defaults -- a new document
        # should be born valid -- and a path typo that mints a new tree is the
        # accident this refusal exists to prevent.
        return _refuse(
            "not_found",
            "There is no such file. This surface edits documents that exist; it "
            "does not create them.",
            status=404,
            path=relative,
        )

    raw = resolved.read_bytes()
    if len(raw) > MAX_FILE_BYTES:
        return _refuse(
            "too_large",
            f"This file is larger than the {MAX_FILE_BYTES // 1024} KB this surface "
            "will rewrite.",
            status=413,
            path=relative,
        )

    current_sha = hashlib.sha256(raw).hexdigest()
    if not str(expected_sha256 or "").strip():
        return _refuse(
            "expected_sha256_required",
            "A save must carry the digest of the bytes it was written against.",
            path=relative,
            sha256=current_sha,
        )
    if expected_sha256 != current_sha:
        return _refuse(
            "stale",
            "This file changed on disk after it was opened here -- an editor, a "
            "rebase or another agent. Nothing was written. Reload it and reapply "
            "the change so the other edit is not lost.",
            status=409,
            path=relative,
            sha256=current_sha,
        )

    text = raw.decode("utf-8", errors="replace")
    active_policy = policy or GovernancePolicy.from_mapping((config or {}).get("governance"))
    corpus = model if model is not None else {}

    collection, existing = _identify(resolved, repo_root, corpus)
    if not collection:
        return _refuse(
            "not_an_entity",
            field_spec.WHY_NOT_EDITABLE.get(
                _root_collection(relative), field_spec.WHY_NOT_EDITABLE[""]
            ),
            path=relative,
        )
    specs = field_spec.fields_for(collection)
    if not specs:
        return _refuse(
            "not_editable",
            field_spec.WHY_NOT_EDITABLE.get(collection, field_spec.WHY_NOT_EDITABLE[""]),
            path=relative,
            collection=collection,
        )

    entity_id = str((existing or {}).get("id") or "")
    coerced, unknown = _coerce(collection, changes)
    if unknown:
        return _refuse(
            "unknown_field",
            "This surface writes only the frontmatter keys it offers as fields: "
            f"{', '.join(unknown)} is not one of them.",
            path=relative,
            entity_id=entity_id,
            collection=collection,
        )

    edit = frontmatter.apply_changes(text, coerced)
    if not edit.ok:
        return _refuse(
            edit.error, edit.detail, path=relative, entity_id=entity_id, collection=collection
        )
    if not edit.touched:
        return SaveOutcome(
            VERDICT_SAVED,
            200,
            code="",
            detail="Nothing to write: every field already holds the value that was sent.",
            path=relative,
            entity_id=entity_id,
            collection=collection,
            sha256=current_sha,
            unchanged_keys=edit.unchanged,
            findings=_findings_for(corpus, collection, entity_id, active_policy),
            blockers=_blockers(existing or {}, collection, active_policy),
            checked_against=_checked_against(corpus),
        )

    candidate_bytes = edit.text.encode("utf-8")
    if len(candidate_bytes) > MAX_FILE_BYTES:
        return _refuse(
            "too_large",
            f"The result would be larger than the {MAX_FILE_BYTES // 1024} KB this "
            "surface will write.",
            status=413,
            path=relative,
            entity_id=entity_id,
            collection=collection,
        )

    return _validate_and_place(
        repo_root=repo_root,
        target=resolved,
        relative=relative,
        candidate=candidate_bytes,
        collection=collection,
        existing=existing or {},
        corpus=corpus,
        policy=active_policy,
        edit=edit,
        dry_run=dry_run,
    )


def _validate_and_place(
    *,
    repo_root: Path,
    target: Path,
    relative: str,
    candidate: bytes,
    collection: str,
    existing: Mapping[str, Any],
    corpus: Mapping[str, Any],
    policy: GovernancePolicy,
    edit: frontmatter.EditResult,
    dry_run: bool,
) -> SaveOutcome:
    """Parse the candidate as a file, judge it, and only then move it into place.

    The candidate is written to a temporary file in the target's own directory
    so that the parse the build would perform is performed on real bytes, by
    `docs_studio_publish.parsing`, rather than on the request body. The same file
    is what `os.replace` moves, so nothing is validated that is not then written
    and nothing is written that was not then validated. A refusal removes it and
    the target is never opened.
    """
    entity_id = str(existing.get("id") or "")
    temporary = target.with_name(f"{target.stem}.{secrets.token_hex(6)}.dsp-save{target.suffix}")

    try:
        temporary.write_bytes(candidate)
        parsed, parse_error = _parse(collection, temporary, repo_root)
        if parsed is None:
            return _refuse(
                "not_parsable",
                parse_error
                or (
                    "The result does not parse back into an entity, so the build "
                    "would stop carrying this file. Nothing was written."
                ),
                path=relative,
                entity_id=entity_id,
                collection=collection,
            )

        parsed["source_path"] = relative
        candidate_id = str(parsed.get("id") or "")

        if entity_id and candidate_id != entity_id:
            return _refuse(
                "id_changed",
                f"This would change the entity's id from {entity_id} to "
                f"{candidate_id}. Every reference to it, its filename and its "
                "history are bound to the id, so renaming one is not an edit.",
                path=relative,
                entity_id=entity_id,
                collection=collection,
            )
        if not _id_matches_filename(candidate_id, target):
            return _refuse(
                "id_filename_mismatch",
                f"The id {candidate_id} does not match the filename "
                f"{target.name}, so the file and the model would disagree about "
                "which entity this is.",
                path=relative,
                entity_id=entity_id,
                collection=collection,
            )

        resolution = apply_status(parsed, policy)
        overlay, replaced = _overlay(corpus, collection, parsed, relative)
        findings = _report_for(overlay, collection, candidate_id, policy)
        blockers = _blockers(parsed, collection, policy)
        adopted = resolution.status == policy.adopted_status

        blocker_codes = {row["code"] for row in blockers}
        errors = [
            finding
            for finding in findings
            if finding["severity"] == SEVERITY_ERROR
            and not (adopted and finding["code"] in blocker_codes)
        ]
        if errors:
            return _refuse(
                errors[0]["code"],
                "This would break the build, so nothing was written. "
                + " ".join(finding["message"] for finding in errors),
                findings=findings,
                blockers=blockers,
                path=relative,
                entity_id=candidate_id,
                collection=collection,
                checked_against=_checked_against(corpus),
                notes=_notes(corpus, replaced, resolution),
            )

        if adopted and blockers:
            return SaveOutcome(
                VERDICT_GATED,
                409,
                code="adoption_refused",
                detail=(
                    f"{candidate_id} is not yet fit to be {policy.adopted_status}, so "
                    f"nothing was written. {len(blockers)} thing(s) stand in the way, "
                    "and every one of them is a field on this form."
                ),
                findings=findings,
                blockers=blockers,
                path=relative,
                entity_id=candidate_id,
                collection=collection,
                alternative_status=_alternative(existing, policy),
                checked_against=_checked_against(corpus),
                notes=_notes(corpus, replaced, resolution),
            )

        warnings = [f for f in findings if f["severity"] != SEVERITY_ERROR]
        if dry_run:
            temporary.unlink(missing_ok=True)
        else:
            os.replace(temporary, target)

        return SaveOutcome(
            VERDICT_SAVED,
            200,
            detail=_saved_detail(edit, blockers, adopted, policy),
            findings=warnings,
            blockers=blockers,
            changed_keys=edit.touched,
            unchanged_keys=edit.unchanged,
            sha256=hashlib.sha256(candidate).hexdigest(),
            path=relative,
            entity_id=candidate_id,
            collection=collection,
            checked_against=_checked_against(corpus),
            notes=_notes(corpus, replaced, resolution),
        )
    finally:
        # Reached on a refusal, on an exception, and after a successful replace
        # (where the name no longer exists). A stray `.md` left in a governance
        # directory would be parsed by the next build as a second copy of the
        # standard, so it is removed on every path out of here.
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass


# -- the pieces ----------------------------------------------------------


def _parse(collection: str, path: Path, repo_root: Path) -> Tuple[Dict[str, Any] | None, str]:
    """Parse the candidate with the build's own parser, reporting a broken read."""
    parser = _PARSERS.get(collection)
    if parser is None:
        return None, field_spec.WHY_NOT_EDITABLE.get(collection, "")
    try:
        parsed = parser(path, root=repo_root)
        if parsed is not None:
            # The candidate is judged with what the build attaches to it: its
            # sign-off and the governance blocks it leaves out, read from this
            # file (the candidate), not the one on disk.
            governance = record_governance.for_root(repo_root)
            if governance is not None:
                governance.attach(parsed, collection, path)
    except yaml.YAMLError as exc:
        return None, (
            "The result is not valid YAML, so the build's parser could not read "
            f"it back: {str(exc).strip().splitlines()[0]}. Nothing was written."
        )
    except (OSError, UnicodeDecodeError) as exc:
        return None, f"The candidate could not be read back ({type(exc).__name__}: {exc})."
    if parsed is None:
        key = field_spec.ID_KEY_BY_COLLECTION.get(collection, "id")
        return None, (
            f"The result declares no {key}, so the build would stop carrying this "
            "file as an entity. Nothing was written."
        )
    return parsed, ""


def _identify(
    path: Path, repo_root: Path, corpus: Mapping[str, Any]
) -> Tuple[str, Dict[str, Any] | None]:
    """Which collection this file belongs to, and the entity as it stands now.

    The model is asked first, because `source_path` is where the answer is
    authoritative. A file the model does not carry -- one created since the last
    build -- is parsed, under the collection its root implies.
    """
    relative = relative_to_repo(path, repo_root)
    for collection in ENTITY_COLLECTIONS:
        for entity in corpus.get(collection, []) or []:
            if not isinstance(entity, Mapping):
                continue
            if str(entity.get("source_path") or "").replace("\\", "/") == relative:
                return collection, dict(entity)

    collection = _root_collection(relative)
    parser = _PARSERS.get(collection)
    if parser is None:
        return ("", None) if collection != "patterns" else ("patterns", None)
    try:
        parsed = parser(path, root=repo_root)
    except (yaml.YAMLError, OSError, UnicodeDecodeError):
        parsed = None
    return (collection, parsed) if parsed is not None else ("", None)


def _root_collection(relative: str) -> str:
    from .roots import ROOTS

    for root in ROOTS:
        if relative.startswith(f"{root.path}/"):
            return root.collection
    return ""


def _id_matches_filename(entity_id: str, path: Path) -> bool:
    """Whether the filename still names the entity the frontmatter declares.

    Only enforced where the corpus has a convention to enforce: every authored
    file here is named `<ID>_<slug>.v<n>.md`. A file with no id-shaped prefix is
    left alone rather than refused, because inventing a naming rule at save time
    would refuse files the build reads happily today.
    """
    prefix = path.stem.split("_", 1)[0]
    if "-" not in prefix or not prefix.split("-")[0].isalpha():
        return True
    return prefix.upper() == str(entity_id).strip().upper()


def _coerce(
    collection: str, changes: Mapping[str, Any]
) -> Tuple[Dict[str, Any], List[str]]:
    coerced: Dict[str, Any] = {}
    unknown: List[str] = []
    for key, value in changes.items():
        spec = field_spec.field_by_key(collection, str(key))
        if spec is None:
            unknown.append(str(key))
            continue
        coerced[spec.key] = field_spec.coerce(spec, value)
    return coerced, unknown


def _overlay(
    corpus: Mapping[str, Any], collection: str, parsed: Mapping[str, Any], relative: str
) -> Tuple[Dict[str, Any], bool]:
    """The current model with this one entity substituted, held in memory.

    Substituted on `source_path`, which is the join the model already supports.
    An entity the model does not carry is appended, so a file created since the
    last build is still checked against everything else -- including for a
    duplicate id, which is the check a single-file lint cannot make.
    """
    overlay = {
        key: list(value) if isinstance(value, list) else value
        for key, value in corpus.items()
        # An overlay adds no entity to a collection it is substituting into, but
        # it does when the model has not seen this file yet. `counts` is the
        # build's declaration of what it wrote, so leaving it in would report a
        # mismatch about the artifact rather than about this save.
        if key != "counts"
    }
    for missing in ENTITY_COLLECTIONS:
        overlay.setdefault(missing, [])

    entities = list(overlay.get(collection, []))
    replaced = False
    for index, entity in enumerate(entities):
        if not isinstance(entity, Mapping):
            continue
        if str(entity.get("source_path") or "").replace("\\", "/") == relative:
            entities[index] = copy.deepcopy(dict(parsed))
            replaced = True
            break
    if not replaced:
        entities.append(copy.deepcopy(dict(parsed)))
    overlay[collection] = entities
    return overlay, replaced


def _report_for(
    overlay: Mapping[str, Any], collection: str, entity_id: str, policy: GovernancePolicy
) -> List[Dict[str, Any]]:
    """`evaluate_model_quality` over the overlay, filtered to this entity.

    Filtered rather than reimplemented: the editor and the build must run the
    same function, not two functions that agree today. Findings the gate reports
    per collection rather than per entity -- `status_translated`,
    `count_mismatch` -- are not this entity's and are reported separately, in
    `_notes`, from the same resolution the gate used.
    """
    report = evaluate_model_quality(dict(overlay), policy)
    return [
        finding.to_dict()
        for finding in report.findings
        if finding.collection == collection and finding.entity_id == entity_id
    ]


def _findings_for(
    corpus: Mapping[str, Any], collection: str, entity_id: str, policy: GovernancePolicy
) -> List[Dict[str, Any]]:
    if not corpus or not entity_id:
        return []
    return [
        finding
        for finding in _report_for(corpus, collection, entity_id, policy)
        if finding["severity"] != SEVERITY_ERROR
    ]


def _blockers(
    entity: Mapping[str, Any], collection: str, policy: GovernancePolicy
) -> List[Dict[str, str]]:
    """Everything standing between this entity and the adopted status.

    `quality.entity_adoption_gaps` over a model holding this entity alone, so the
    gate's own function decides, and the editor cannot drift from it. Reported
    whatever the status is, because for anything not yet adopted the same list is
    the work list.
    """
    if not entity:
        return []
    rows = entity_adoption_gaps({collection: [dict(entity)]}, policy)
    return [dict(reason) for row in rows for reason in row.get("reasons", [])]


def _alternative(existing: Mapping[str, Any], policy: GovernancePolicy) -> str:
    """What to offer instead of the adopted status, so no typing is lost.

    The status the file carried before the edit, unless that was already the
    adopted one, in which case the policy's default.
    """
    declared = str(existing.get("status_declared") or existing.get("status") or "").strip()
    resolved = policy.resolve(declared).status if declared else ""
    if declared and resolved != policy.adopted_status:
        return declared
    return policy.default_status


def _checked_against(corpus: Mapping[str, Any]) -> str:
    if not corpus:
        return "this file alone"
    counts = ", ".join(
        f"{len(corpus.get(collection, []) or [])} {collection}"
        for collection in ENTITY_COLLECTIONS
    )
    return f"the whole corpus: {counts}"


def _notes(
    corpus: Mapping[str, Any], replaced: bool, resolution: Any
) -> List[str]:
    """What the checks could and could not see, said rather than left implied."""
    notes: List[str] = []
    if not corpus:
        notes.append(
            "No corpus was loaded, so this was checked against itself alone: a "
            "duplicate id or a reference to another entity could not be seen."
        )
    elif not replaced:
        notes.append(
            "The model does not carry this file yet, so it was added to the corpus "
            "for the check rather than substituted into it. Run a build to pick it up."
        )
    if resolution.source == SOURCE_ALIASED:
        notes.append(
            f"The status {resolution.declared!r} is not part of the governed "
            f"vocabulary and reads as {resolution.status}, so this is not published "
            "as an asserted control."
        )
    elif resolution.source == SOURCE_UNRECOGNIZED:
        notes.append(
            f"The status {resolution.declared!r} is not recognised and reads as "
            f"{resolution.status}."
        )
    return notes


def _saved_detail(
    edit: frontmatter.EditResult,
    blockers: List[Dict[str, str]],
    adopted: bool,
    policy: GovernancePolicy,
) -> str:
    written = ", ".join(edit.touched)
    if adopted:
        return (
            f"Written to the working tree: {written}. This is now "
            f"{policy.adopted_status}, so it publishes as an asserted control once "
            "the change is committed, reviewed and approved."
        )
    if blockers:
        return (
            f"Written to the working tree: {written}. "
            f"{len(blockers)} thing(s) still stand between this and "
            f"{policy.adopted_status}."
        )
    return (
        f"Written to the working tree: {written}. Nothing now stands between this "
        f"and {policy.adopted_status}."
    )
