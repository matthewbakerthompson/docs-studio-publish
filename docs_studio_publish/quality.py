"""Content quality gate for the canonical governance model.

Structural validity is not enough to publish. A standard with no statement text
is still schema-valid, but pushing it to a risk or catalog system creates an
empty control that looks authoritative. This module fails the build instead.

Two tiers, by lifecycle status
------------------------------
Most checks apply to everything, because a duplicate id or a dangling reference
is broken regardless of whether anyone adopted it. A second tier applies only to
content whose status is Adopted, and those findings are errors.

The asymmetry is the point. An adopted standard is a control the organization has
asserted, and a control with no owner, no evidence type or no test procedure is
one an auditor will ask about and nobody can answer. A draft with the same gaps
is just a draft. Holding drafts to control standards would mean the ~130
inherited entities all had to be finished before any single one could be
adopted, which is the opposite of an incremental adoption path.

Two rules keep the strict tier from blocking incremental adoption:

* Every adopted-only check is about the entity itself. Nothing an entity needs
  in order to be adopted depends on another entity being ready, so standards can
  be adopted one at a time in any order.
* `no_supporting_pattern` stays a warning even when adopted. An approved pattern
  is a route to compliance, not a property of the control. Requiring one
  would make adoption wait on pattern authoring that has not happened yet.

The gate also reports the adoption position -- counts by status, and for every
standard the reasons it is not yet fit to adopt -- so the content decision can
be made from the quality report rather than by reading 130 files.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Any, Dict, List, Mapping, Sequence, Tuple

from .errors import ModelQualityError
from .lifecycle import (
    STATUS_DEPRECATED,
    DEFAULT_POLICY,
    PLACEHOLDER_SCANNED_FIELDS,
    SOURCE_ALIASED,
    SOURCE_DEFAULTED,
    SOURCE_UNRECOGNIZED,
    GovernancePolicy,
    resolve_entity_status,
    status_breakdown,
)
from .model import ENTITY_COLLECTIONS

SEVERITY_ERROR = "error"
SEVERITY_WARNING = "warning"

# Left behind when the template engine cannot resolve a chunk or include.
_UNRESOLVED_MARKER_RE = re.compile(r"\{\{\s*(?:chunk|include|var)\s*:[^}]*\}\}")

_TEXT_FIELDS_BY_COLLECTION: Dict[str, Sequence[str]] = {
    "principles": ("title", "statement"),
    "standards": ("title", "statement", "statement_short", "verification_summary"),
    "patterns": ("name", "summary"),
}

_STATEMENT_FIELD_BY_COLLECTION: Dict[str, str] = {
    "principles": "statement",
    "standards": "statement",
    "patterns": "summary",
}

_LABEL_FIELD_BY_COLLECTION: Dict[str, str] = {
    "principles": "title",
    "standards": "title",
    "patterns": "name",
}


@dataclass(frozen=True)
class QualityFinding:
    severity: str
    code: str
    collection: str
    entity_id: str
    message: str

    def to_dict(self) -> Dict[str, Any]:
        return {
            "severity": self.severity,
            "code": self.code,
            "collection": self.collection,
            "entity_id": self.entity_id,
            "message": self.message,
        }


@dataclass
class QualityReport:
    findings: List[QualityFinding] = field(default_factory=list)
    adoption: Dict[str, Any] = field(default_factory=dict)

    @property
    def errors(self) -> List[QualityFinding]:
        return [f for f in self.findings if f.severity == SEVERITY_ERROR]

    @property
    def warnings(self) -> List[QualityFinding]:
        return [f for f in self.findings if f.severity == SEVERITY_WARNING]

    @property
    def ok(self) -> bool:
        return not self.errors

    def codes(self) -> Dict[str, int]:
        return dict(Counter(f.code for f in self.findings))

    def to_dict(self) -> Dict[str, Any]:
        return {
            "ok": self.ok,
            "error_count": len(self.errors),
            "warning_count": len(self.warnings),
            "codes": self.codes(),
            "adoption": self.adoption,
            "findings": [f.to_dict() for f in self.findings],
        }

    def raise_for_errors(self) -> None:
        if self.ok:
            return
        errors = self.errors
        raise ModelQualityError(
            f"Canonical model failed the content quality gate with {len(errors)} error(s).",
            details={
                "error_count": len(errors),
                "warning_count": len(self.warnings),
                "codes": self.codes(),
                "errors": [f.to_dict() for f in errors[:50]],
            },
        )


def _text(entity: Mapping[str, Any], key: str) -> str:
    value = entity.get(key, "")
    return value.strip() if isinstance(value, str) else ""


def _id_list(entity: Mapping[str, Any], key: str) -> List[str]:
    value = entity.get(key, [])
    if isinstance(value, str):
        return [part.strip() for part in value.replace(",", " ").split() if part.strip()]
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    return []


def evaluate_model_quality(
    model: Dict[str, Any], policy: GovernancePolicy | None = None
) -> QualityReport:
    """Assess whether a structurally valid model is fit to publish."""
    active_policy = policy or DEFAULT_POLICY
    report = QualityReport()
    known_ids = {
        collection: {
            _text(entity, "id")
            for entity in model.get(collection, [])
            if isinstance(entity, dict) and _text(entity, "id")
        }
        for collection in ENTITY_COLLECTIONS
    }

    _check_identity(model, report)
    _check_required_text(model, report)
    _check_unresolved_markers(model, report)
    _check_references(model, report, known_ids)
    _check_declared_counts(model, report)
    _check_control_readiness(model, report, active_policy)
    _check_requirements(model, report)
    _check_policy_anchors(model, report)
    _check_status_declarations(model, report, active_policy)
    _check_adopted_content(model, report, active_policy)
    _check_status_signoffs(model, report, active_policy)
    _check_signoff_register(model, report)
    report.adoption = adoption_summary(model, active_policy)
    return report


def _check_signoff_register(model: Dict[str, Any], report: QualityReport) -> None:
    """A sign-off file or a baseline that does not read is an error: it
    approves nothing and exempts nothing, and a register nobody can read is
    not evidence of anything (`record_governance.REGISTER_PROBLEMS`)."""
    for message in model.get("signoff_register_problems") or []:
        report.findings.append(
            QualityFinding(
                SEVERITY_ERROR,
                "signoff_register_invalid",
                "signoffs",
                "signoffs",
                f"The sign-off register does not read: {message}. It approves and exempts nothing until it is fixed.",
            )
        )


def _check_identity(model: Dict[str, Any], report: QualityReport) -> None:
    for collection in ENTITY_COLLECTIONS:
        seen = Counter()
        for index, entity in enumerate(model.get(collection, [])):
            if not isinstance(entity, dict):
                continue
            entity_id = _text(entity, "id")
            if not entity_id:
                report.findings.append(
                    QualityFinding(
                        SEVERITY_ERROR,
                        "missing_id",
                        collection,
                        f"index:{index}",
                        f"{collection}[{index}] has no id and cannot be published.",
                    )
                )
                continue
            seen[entity_id] += 1
        for entity_id, count in seen.items():
            if count > 1:
                report.findings.append(
                    QualityFinding(
                        SEVERITY_ERROR,
                        "duplicate_id",
                        collection,
                        entity_id,
                        f"{entity_id} is declared {count} times; ids must be unique.",
                    )
                )


def _check_required_text(model: Dict[str, Any], report: QualityReport) -> None:
    for collection in ENTITY_COLLECTIONS:
        statement_field = _STATEMENT_FIELD_BY_COLLECTION[collection]
        label_field = _LABEL_FIELD_BY_COLLECTION[collection]
        for entity in model.get(collection, []):
            if not isinstance(entity, dict):
                continue
            entity_id = _text(entity, "id") or "<no id>"
            if not _text(entity, label_field):
                report.findings.append(
                    QualityFinding(
                        SEVERITY_ERROR,
                        "missing_title",
                        collection,
                        entity_id,
                        f"{entity_id} has no {label_field}.",
                    )
                )
            if not _text(entity, statement_field):
                report.findings.append(
                    QualityFinding(
                        SEVERITY_ERROR,
                        "missing_statement",
                        collection,
                        entity_id,
                        f"{entity_id} has an empty {statement_field}; "
                        "downstream targets would publish an empty requirement.",
                    )
                )


def _check_unresolved_markers(model: Dict[str, Any], report: QualityReport) -> None:
    for collection in ENTITY_COLLECTIONS:
        for entity in model.get(collection, []):
            if not isinstance(entity, dict):
                continue
            entity_id = _text(entity, "id") or "<no id>"
            for key in _TEXT_FIELDS_BY_COLLECTION[collection]:
                match = _UNRESOLVED_MARKER_RE.search(_text(entity, key))
                if match:
                    report.findings.append(
                        QualityFinding(
                            SEVERITY_ERROR,
                            "unresolved_template_marker",
                            collection,
                            entity_id,
                            f"{entity_id}.{key} contains an unresolved marker "
                            f"{match.group(0)!r}.",
                        )
                    )


def _check_references(
    model: Dict[str, Any],
    report: QualityReport,
    known_ids: Dict[str, set],
) -> None:
    edges = (
        ("standards", "derived_principle_ids", "principles"),
        ("standards", "supported_by_pattern_ids", "patterns"),
        ("patterns", "satisfies_standard_ids", "standards"),
        ("patterns", "derived_principle_ids", "principles"),
    )
    for collection, field_name, target_collection in edges:
        valid = known_ids.get(target_collection, set())
        for entity in model.get(collection, []):
            if not isinstance(entity, dict):
                continue
            entity_id = _text(entity, "id") or "<no id>"
            dangling = [ref for ref in _id_list(entity, field_name) if ref not in valid]
            if dangling:
                report.findings.append(
                    QualityFinding(
                        SEVERITY_ERROR,
                        "dangling_reference",
                        collection,
                        entity_id,
                        f"{entity_id}.{field_name} references unknown "
                        f"{target_collection}: {', '.join(sorted(dangling))}.",
                    )
                )


def _check_declared_counts(model: Dict[str, Any], report: QualityReport) -> None:
    declared = model.get("counts")
    if not isinstance(declared, dict):
        return
    for collection in ENTITY_COLLECTIONS:
        if collection not in declared:
            continue
        actual = len(model.get(collection, []))
        if declared[collection] != actual:
            report.findings.append(
                QualityFinding(
                    SEVERITY_ERROR,
                    "count_mismatch",
                    collection,
                    collection,
                    f"counts.{collection} declares {declared[collection]} "
                    f"but the collection holds {actual}.",
                )
            )


def _check_control_readiness(
    model: Dict[str, Any], report: QualityReport, policy: GovernancePolicy
) -> None:
    """Warn on gaps that weaken a downstream control record but should not block.

    Adopted content is held to these same gaps as errors in
    `_check_adopted_content`, so the warning here covers everything that is not
    yet asserted. Reported for non-adopted content too, because the warnings are
    the work list for getting something adopted.
    """
    for entity in model.get("standards", []):
        if not isinstance(entity, dict):
            continue
        entity_id = _text(entity, "id") or "<no id>"
        adopted = resolve_entity_status(entity, policy).status == policy.adopted_status

        evidence = [e for e in _id_list(entity, "evidence_types") if e.lower() != "none"]
        if not evidence and not adopted:
            report.findings.append(
                QualityFinding(
                    SEVERITY_WARNING,
                    "no_evidence_type",
                    "standards",
                    entity_id,
                    f"{entity_id} declares no evidence type, so a control record "
                    "would have nothing to collect against.",
                )
            )

        # Warning at every status, including Adopted: an approved pattern is a
        # route to compliance, not a property of the control, so demanding
        # one would block adoption on work that belongs to a different backlog.
        if not _id_list(entity, "supported_by_pattern_ids"):
            report.findings.append(
                QualityFinding(
                    SEVERITY_WARNING,
                    "no_supporting_pattern",
                    "standards",
                    entity_id,
                    f"{entity_id} has no approved pattern, so teams have no "
                    "approved route to compliance.",
                )
            )


def _check_status_declarations(
    model: Dict[str, Any], report: QualityReport, policy: GovernancePolicy
) -> None:
    """Report what the lifecycle vocabulary had to do to each authored value.

    Unstated and unrecognized values are per-entity warnings, because the fix is
    per-entity. Aliasing is reported once per collection: the ~100 inherited
    `Active` values all translate the same way, and 100 identical warnings would
    bury the findings that name a specific file.
    """
    for collection in ENTITY_COLLECTIONS:
        aliased: List[str] = []
        for entity in model.get(collection, []):
            if not isinstance(entity, dict):
                continue
            entity_id = _text(entity, "id") or "<no id>"
            resolution = resolve_entity_status(entity, policy)

            if resolution.source == SOURCE_DEFAULTED:
                report.findings.append(
                    QualityFinding(
                        SEVERITY_WARNING,
                        "status_not_declared",
                        collection,
                        entity_id,
                        f"{entity_id} declares no status, so it defaulted to "
                        f"{resolution.status} and will not publish as an asserted "
                        "control. Declare a status explicitly.",
                    )
                )
            elif resolution.source == SOURCE_UNRECOGNIZED:
                report.findings.append(
                    QualityFinding(
                        SEVERITY_WARNING,
                        "unknown_status",
                        collection,
                        entity_id,
                        f"{entity_id} has unrecognized status "
                        f"{resolution.declared!r}, so it was treated as "
                        f"{resolution.status}. Allowed: "
                        f"{', '.join(policy.statuses)}.",
                    )
                )
            elif resolution.source == SOURCE_ALIASED:
                aliased.append(f"{entity_id} ({resolution.declared})")

        if aliased:
            report.findings.append(
                QualityFinding(
                    SEVERITY_WARNING,
                    "status_translated",
                    collection,
                    collection,
                    f"{len(aliased)} {collection} declare a status that is not part "
                    f"of the governed vocabulary and was translated, so none of them "
                    f"is treated as adopted. First few: "
                    f"{', '.join(aliased[:5])}"
                    f"{' …' if len(aliased) > 5 else ''}.",
                )
            )


def _missing_kinds(signoff: Mapping[str, Any], needed: Sequence[str]) -> List[str]:
    """The kinds of sign-off a record still lacks on its present text."""
    if "kinds" in signoff:
        covered = {str(k) for k in signoff.get("kinds") or []}
    else:
        covered = {"board"} if signoff.get("state") == "approved" else set()
    return [k for k in needed if k not in covered]


def _signoff_gap(signoff: Mapping[str, Any], needed: Sequence[str], missing: Sequence[str]) -> str:
    """Which of the needed kinds the present text has and which it lacks, and
    what the latest sign-off says where that explains the gap. A sign-off
    names its kind: the latest decision may be an editor's, not the board's."""
    covered = [k for k in needed if k not in missing]
    sid, kind = signoff.get("id"), signoff.get("kind") or "board"
    why = {
        "incomplete": f"the latest sign-off on this text ({sid}, {kind}) is not in force: "
        + "; ".join(signoff.get("issues") or []),
        "declined": f"the latest decision on this text ({sid}, {kind}) was {signoff.get('decision')}",
        "stale": f"what was approved ({sid}) is an earlier text; record sign-offs on this text, or put it back",
        "revoked": f"the approval of this text ({sid}) was revoked",
    }.get(str(signoff.get("state") or ""), "")
    return (f"covered: {', '.join(covered) or 'none'}; missing: {', '.join(missing)}"
            + (f". {why[0].upper()}{why[1:]}" if why else "") + ".")


def _adoption_defects(
    entity: Mapping[str, Any], collection: str, policy: GovernancePolicy
) -> List[Tuple[str, str]]:
    """Every reason this entity is not fit to be Adopted, as (code, message).

    Used twice, which is why it is a function rather than inline checks: as
    errors when the entity *is* adopted, and as advisory blockers for everything
    else so the adoption summary can say what the remaining work is.
    """
    entity_id = _text(entity, "id") or "<no id>"
    defects: List[Tuple[str, str]] = []

    if policy.placeholders_block_adoption:
        for key in PLACEHOLDER_SCANNED_FIELDS:
            hits = policy.placeholder_hits(entity.get(key))
            if hits:
                defects.append(
                    (
                        "adopted_placeholder_text",
                        f"{entity_id}.{key} still carries placeholder text from the "
                        f"source method ({', '.join(repr(h) for h in hits)}). Adopted "
                        "content is read as an organization's assertion, so it must not "
                        "contain another organization's placeholders.",
                    )
                )

    if collection != "standards":
        return defects

    owner = _text(entity, "owner_group")
    if not owner:
        defects.append(
            (
                "adopted_missing_owner",
                f"{entity_id} has no owner_group, so the control it becomes would "
                "have no accountable owner to evidence it.",
            )
        )
    elif policy.placeholders_block_adoption and policy.is_placeholder_owner(owner):
        defects.append(
            (
                "adopted_placeholder_owner",
                f"{entity_id} is owned by {owner!r}, which is a placeholder carried "
                "over from the source method rather than an organization's group. Name a "
                "real owner, or remove the value from "
                "governance.placeholders.owner_groups if it is now a real group.",
            )
        )

    if not [e for e in _id_list(entity, "evidence_types") if e.lower() != "none"]:
        defects.append(
            (
                "adopted_no_evidence_type",
                f"{entity_id} declares no evidence type, so the control it becomes "
                "would be untestable: there is nothing for anyone to produce.",
            )
        )

    if not _text(entity, "verification_summary"):
        defects.append(
            (
                "adopted_missing_verification",
                f"{entity_id} has no verification_summary, which is the control's "
                "test procedure.",
            )
        )

    if policy.organization_unnamed:
        defects.append(
            (
                "adopted_organization_unnamed",
                f"The governance repository still names its organization {policy.organization}, "
                "so nothing can be asserted as the organization's own yet. Name it in "
                "governance.yaml (organization, and the variables that say it).",
            )
        )

    status = resolve_entity_status(entity, policy).status
    # An in-force record answers for its own status (held to the adopted
    # status's kinds where the rules do not name it); any other, for the bar
    # it would meet to be Adopted.
    in_force = status in (policy.adopted_status, STATUS_DEPRECATED)
    needed = policy.needed_kinds(status if in_force else policy.adopted_status)
    if needed:
        signoff = entity.get("signoff") if isinstance(entity.get("signoff"), Mapping) else {}
        missing = _missing_kinds(signoff, needed)
        if missing:
            defects.append(
                (
                    "adopted_signoff_missing",
                    f"{entity_id} needs {', '.join(needed)} sign-off(s) on its present text to be in force "
                    f"(governance.yaml approval.require); {_signoff_gap(signoff, needed, missing)}",
                )
            )

    missing_chunks = [str(c) for c in entity.get("missing_required_chunks") or []]
    if missing_chunks:
        defects.append(
            (
                "adopted_missing_required_chunks",
                f"{entity_id} does not place {len(missing_chunks)} governance block(s) its doctype "
                f"requires: {', '.join(missing_chunks)}.",
            )
        )

    undated = [str(v) for v in entity.get("review_dates_missing") or []]
    if undated:
        defects.append(
            (
                "adopted_review_dates_missing",
                f"{entity_id} states no {' or '.join(u.replace('_', ' ') for u in undated)} as a date "
                "(YYYY-MM-DD); its review cadence starts there.",
            )
        )

    unresolved = [str(v) for v in entity.get("unresolved_variables") or []]
    if unresolved:
        defects.append(
            (
                "adopted_unresolved_variables",
                f"{entity_id}'s published text would show {len(unresolved)} value(s) nothing gives it: "
                + ", ".join("{{%s}}" % v for v in unresolved)
                + ". Set them in its fields (an in-force record shows its effective and next review dates).",
            )
        )

    requirements = [r for r in entity.get("requirements") or [] if isinstance(r, dict)]
    if requirements and not all(r.get("key") for r in requirements):
        defects.append(
            (
                "adopted_requirement_ids_missing",
                f"{entity_id}'s statements have no authored requirement ids, so a GRC tool "
                "would key them by position and a later edit would re-key their history. "
                "Write each as `R01 (must): ...`.",
            )
        )

    if not _text(entity, "severity"):
        defects.append(
            (
                "adopted_missing_severity",
                f"{entity_id} has no severity, so the control it becomes would carry "
                "no risk rating.",
            )
        )

    return defects


def _check_policy_anchors(model: Dict[str, Any], report: QualityReport) -> None:
    """A policy a standard names must be in the policy register the model
    carries, so the GRC chain from policy to control never dangles."""
    register = model.get("policy_register")
    if not isinstance(register, list):
        return
    known = {str(r.get("policy_id") or "") for r in register if isinstance(r, Mapping)}
    for entity in model.get("standards", []):
        if not isinstance(entity, dict):
            continue
        for pid in entity.get("policy_ids") or []:
            if str(pid) not in known:
                report.findings.append(QualityFinding(
                    SEVERITY_ERROR, "unknown_policy", "standards", _text(entity, "id") or "<no id>",
                    f"{_text(entity, 'id')} implements {pid}, which is not in the policy register."))


def _check_requirements(model: Dict[str, Any], report: QualityReport) -> None:
    """Requirement ids are what a GRC tool keys test history on, so they must
    be unique within a standard, and a standard must not half-number them."""
    for entity in model.get("standards", []):
        if not isinstance(entity, dict):
            continue
        entity_id = _text(entity, "id") or "<no id>"
        requirements = [r for r in entity.get("requirements") or [] if isinstance(r, dict)]
        keys = [str(r.get("key") or "") for r in requirements]
        authored = [k for k in keys if k]
        if authored and len(authored) != len(keys):
            report.findings.append(QualityFinding(
                SEVERITY_ERROR, "requirement_id_partial", "standards", entity_id,
                f"{entity_id} gives ids to {len(authored)} of its {len(keys)} statements; "
                "every statement needs one, written as `R01 (must): ...`."))
        duplicates = sorted({k for k in authored if authored.count(k) > 1})
        if duplicates:
            report.findings.append(QualityFinding(
                SEVERITY_ERROR, "requirement_id_duplicate", "standards", entity_id,
                f"{entity_id} uses requirement id(s) {', '.join(duplicates)} more than once. "
                "A requirement id is never reused, so a GRC tool's history stays attached."))


def _check_adopted_content(
    model: Dict[str, Any], report: QualityReport, policy: GovernancePolicy
) -> None:
    """Turn adoption defects into errors, but only for adopted content."""
    for collection in ENTITY_COLLECTIONS:
        for entity in model.get(collection, []):
            if not isinstance(entity, dict):
                continue
            # In force, not only Adopted: a Deprecated standard is still an
            # asserted control and is held to the same bar until Retired.
            if resolve_entity_status(entity, policy).status not in (policy.adopted_status, STATUS_DEPRECATED):
                continue
            entity_id = _text(entity, "id") or "<no id>"
            for code, message in _adoption_defects(entity, collection, policy):
                report.findings.append(
                    QualityFinding(SEVERITY_ERROR, code, collection, entity_id, message)
                )


def _check_status_signoffs(
    model: Dict[str, Any], report: QualityReport, policy: GovernancePolicy
) -> None:
    """A status other than the in-force ones can need sign-offs too (the
    mapping form of `approval.require`): its records show them on their
    present text."""
    for collection in ENTITY_COLLECTIONS:
        for entity in model.get(collection, []):
            if not isinstance(entity, dict):
                continue
            status = resolve_entity_status(entity, policy).status
            if status in (policy.adopted_status, STATUS_DEPRECATED):
                continue  # held to the adoption bar above
            needed = policy.needed_kinds(status)
            signoff = entity.get("signoff") if isinstance(entity.get("signoff"), Mapping) else {}
            missing = _missing_kinds(signoff, needed) if needed else []
            if missing:
                entity_id = _text(entity, "id") or "<no id>"
                report.findings.append(
                    QualityFinding(
                        SEVERITY_ERROR,
                        "signoff_missing",
                        collection,
                        entity_id,
                        f"{entity_id} is {status}, and {status} records need {', '.join(needed)} "
                        "sign-off(s) on their present text (governance.yaml approval.require); "
                        + _signoff_gap(signoff, needed, missing),
                    )
                )


def adoption_summary(
    model: Mapping[str, Any], policy: GovernancePolicy | None = None
) -> Dict[str, Any]:
    """The adoption position, at a glance and per entity.

    Answers the two questions the content decision needs: how many entities are
    in each status, and for each standard either "nothing stands in the way of
    adopting this" or the list of reasons that do. The blocker list is computed
    for every standard regardless of its current status, so it is a work list
    rather than a report on damage already done.
    """
    active_policy = policy or DEFAULT_POLICY

    collections: Dict[str, Any] = {}
    for collection in ENTITY_COLLECTIONS:
        entities = [e for e in model.get(collection, []) if isinstance(e, Mapping)]
        collections[collection] = status_breakdown(entities, active_policy)

    blockers: List[Dict[str, Any]] = []
    ready: List[str] = []
    adopted: List[str] = []
    for entity in model.get("standards", []):
        if not isinstance(entity, Mapping):
            continue
        entity_id = _text(entity, "id") or "<no id>"
        status = resolve_entity_status(entity, active_policy).status
        defects = _adoption_defects(entity, "standards", active_policy)
        if status == active_policy.adopted_status:
            adopted.append(entity_id)
        if defects:
            blockers.append(
                {
                    "collection": "standards",
                    "entity_id": entity_id,
                    "status": status,
                    "reasons": [{"code": code, "message": message} for code, message in defects],
                }
            )
        elif status != active_policy.adopted_status:
            ready.append(entity_id)

    blocker_codes = Counter(
        reason["code"] for entry in blockers for reason in entry["reasons"]
    )

    return {
        "policy": active_policy.to_dict(),
        "collections": collections,
        "adopted_standards": sorted(adopted),
        "adopted_standard_count": len(adopted),
        # Every standard that would pass the adopted-only checks today. This is
        # the list the content owner can mark Adopted with no other work.
        "ready_to_adopt": sorted(ready),
        "ready_to_adopt_count": len(ready),
        "blocked_standard_count": len(blockers),
        "blocker_codes": dict(sorted(blocker_codes.items())),
        "blockers": sorted(blockers, key=lambda entry: entry["entity_id"]),
    }


def entity_adoption_gaps(
    model: Mapping[str, Any], policy: GovernancePolicy | None = None
) -> List[Dict[str, Any]]:
    """Every entity joined to the reasons it is not yet fit to be Adopted.

    `adoption_summary` answers "how much work is left" and lists only the
    standards that carry blockers. This answers the other question a content
    owner asks -- "what is wrong with this one, and which file do I open" --
    so it covers every entity in every collection, including the clean ones,
    and carries the `source_path` the model already records for each.

    The source path is read from the model rather than reconstructed from the
    filename, because the model is where it is authoritative: an entity whose
    filename prefix does not match its id would otherwise be mislabelled.
    """
    active_policy = policy or DEFAULT_POLICY
    rows: List[Dict[str, Any]] = []
    for collection in ENTITY_COLLECTIONS:
        label_field = _LABEL_FIELD_BY_COLLECTION[collection]
        for entity in model.get(collection, []):
            if not isinstance(entity, Mapping):
                continue
            defects = _adoption_defects(entity, collection, active_policy)
            rows.append(
                {
                    "collection": collection,
                    "entity_id": _text(entity, "id") or "<no id>",
                    "title": _text(entity, label_field),
                    "status": resolve_entity_status(entity, active_policy).status,
                    "owner_group": _text(entity, "owner_group"),
                    "source_path": _text(entity, "source_path"),
                    "reasons": [
                        {"code": code, "message": message} for code, message in defects
                    ],
                }
            )
    return rows


def render_entity_adoption_gaps(rows: Sequence[Mapping[str, Any]]) -> List[str]:
    """The per-entity gaps as lines, for someone reading a terminal.

    Returned rather than printed for the same reason `render_adoption_report`
    is: the wording is then testable without capturing stdout. An empty input
    renders nothing at all, so a caller can pass the rows unconditionally.
    """
    if not rows:
        return []

    lines = [
        "",
        "Gaps for a control record -- what each entity still needs before it "
        "can be Adopted.",
    ]
    for collection in ENTITY_COLLECTIONS:
        in_collection = [row for row in rows if row.get("collection") == collection]
        if not in_collection:
            continue
        blocked = sum(1 for row in in_collection if row.get("reasons"))
        lines.append("")
        lines.append(
            f"{collection} -- {len(in_collection)} total, {blocked} with gaps"
        )
        for row in in_collection:
            lines.append(
                f"  {row.get('entity_id', '')}  [{row.get('status', '')}]  "
                f"{row.get('title', '')}".rstrip()
            )
            source = row.get("source_path")
            lines.append(
                f"      {source}" if source else "      (no source_path in the model)"
            )
            owner = row.get("owner_group")
            if owner:
                lines.append(f"      owner: {owner}")
            reasons = row.get("reasons") or []
            if not reasons:
                lines.append("      - no gaps for a control record")
            for reason in reasons:
                lines.append(f"      - {reason.get('code')}: {reason.get('message')}")
    return lines


def render_adoption_report(adoption: Mapping[str, Any]) -> List[str]:
    """The adoption position as lines for the build log.

    Returned rather than printed so the wording is testable without capturing
    stdout, matching how the build's export-route report is written.
    """
    if not adoption:
        return ["Adoption: not evaluated."]

    policy = adoption.get("policy") or {}
    adopted_status = policy.get("adopted_status", "Adopted")
    lines = [
        f"Adoption position (only {adopted_status} content is published as a control):"
    ]
    for collection, breakdown in (adoption.get("collections") or {}).items():
        by_status = breakdown.get("by_status") or {}
        described = ", ".join(f"{status}={count}" for status, count in by_status.items())
        lines.append(f"  {collection:11s} {breakdown.get('total', 0):>4d} total  {described}")
        sources = breakdown.get("by_source") or {}
        if sources.get(SOURCE_ALIASED) or sources.get(SOURCE_DEFAULTED):
            lines.append(
                f"              {sources.get(SOURCE_ALIASED, 0)} translated from an "
                f"inherited value, {sources.get(SOURCE_DEFAULTED, 0)} defaulted "
                "(no status declared)"
            )

    lines.append(
        f"  {adoption.get('adopted_standard_count', 0)} standard(s) adopted and exported "
        f"as controls; {adoption.get('ready_to_adopt_count', 0)} could be adopted today; "
        f"{adoption.get('blocked_standard_count', 0)} carry blockers."
    )
    codes = adoption.get("blocker_codes") or {}
    if codes:
        lines.append(
            "  Blockers: " + ", ".join(f"{code}={count}" for code, count in codes.items())
        )
        lines.append(
            "  Per-entity reasons are in quality_report.v1.json under adoption.blockers."
        )
    return lines
