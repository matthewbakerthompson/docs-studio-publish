"""Governance approval: what changes need approving, and whether an approval counts.

## Which layer holds authorization authority

Two questions look similar and are not. "Is the approver a different person from
the author?" is answerable from the evidence alone, so it is answered here, in
code, unconditionally. "Is the approver a member of the group entitled to
approve?" is a question about a directory, and this process holds no credential
that can ask it.

Pretending otherwise is the trap. A Microsoft Graph group lookup built into this
module would need an application credential, would fail on a network blip, and the
tempting thing to do with a lookup that failed is to let the build through --
which turns an authorization control into a coin flip weighted by connectivity.

So authority is layered:

  * **Always in code, never optional:** the author-versus-approver check. It needs
    no credential, cannot be disabled by a caller, and cannot be satisfied by
    leaving a field out.
  * **At whichever layer holds authority:** group membership. An Azure DevOps
    Environment approval check has ADO itself attest that the approving user is in
    the group, and that attestation is stronger than anything this code could
    reproduce. A `GroupAuthorization` lets whichever layer *did* resolve the
    membership hand the answer in, and records which layer that was. When nobody
    hands one in, the gate result says `approver_group: not_verified_in_code`
    rather than implying a check it did not make.

A `GroupAuthorization` that cannot resolve its members rejects. There is no path
through this module where an authorization check fails and the publish proceeds.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Sequence, Tuple

from .errors import ApprovalAuthorizationError, SeparationOfDutiesError
from .evidence import utc_now_iso
from .fingerprint import PublicationFingerprint
from .identity import (
    MATCH_DIFFERENT,
    MATCH_SAME,
    MATCH_UNRESOLVED,
    normalize_group_name,
    resolve_membership,
    same_principal,
)


APPROVAL_EVIDENCE_VERSION = "1"
APPROVAL_STATUS_PENDING = "pending"
APPROVAL_STATUS_APPROVED = "approved"
APPROVAL_STATUS_REJECTED = "rejected"
TERMINAL_APPROVAL_STATUSES = frozenset({APPROVAL_STATUS_APPROVED, APPROVAL_STATUS_REJECTED})
APPROVAL_HISTORY_FILENAME = "approval_history.json"

# Used when no governance repository manifest is given. The first four are the
# layout a governance repository keeps (principles/, standards/...); the rest
# are where the same content sat before it had a repository of its own. With
# --governance-root the prefixes come from governance.yaml instead
# (GovernanceManifest.governed_prefixes), which also covers chunks, fragments,
# templates and branding.
DEFAULT_GOVERNANCE_PREFIXES: Tuple[str, ...] = (
    "principles/",
    "standards/",
    "patterns/",
    "documents/",
    "docs/EAFoundations/Principles/",
    "docs/EAFoundations/Standards/",
    "docs/EAFoundations/Patterns/",
    "DocsStudio/EAFoundations/Principles/",
    "DocsStudio/EAFoundations/Standards/",
    "DocsStudio/EAFoundations/Patterns/",
)

# Why an approval was demanded. Recorded on the request so a reviewer can see
# whether they are approving changed requirements, a changed document look, or
# an edit to a governed file.
REASON_CONTENT_CHANGED = "published_content_changed"
REASON_RENDER_CHANGED = "rendered_output_changed"
REASON_PRESENTATION_CHANGED = "presentation_changed"
REASON_GOVERNED_PATHS_CHANGED = "governed_paths_changed"
REASON_BASELINE_UNAVAILABLE = "baseline_unavailable"

# Gate rejection reasons for authorization and segregation of duties. These are
# the reasons an auditor reads, so each one names a single failed control rather
# than a generic "metadata missing".
GATE_APPROVED = "approved"
GATE_APPROVED_BREAK_GLASS = "approved_break_glass"
GATE_APPROVER_MISSING = "approver_missing"
GATE_REQUESTED_BY_MISSING = "requested_by_missing"
GATE_SELF_APPROVAL = "self_approval_rejected"
GATE_IDENTITY_UNRESOLVED = "approver_identity_unresolved"
GATE_GROUP_UNDECLARED = "approver_group_undeclared"
GATE_GROUP_MISMATCH = "approver_group_mismatch"
GATE_GROUP_UNRESOLVED = "approver_group_unresolved"
GATE_APPROVER_NOT_AUTHORIZED = "approver_not_authorized"
GATE_BREAK_GLASS_NOT_PERMITTED = "break_glass_not_permitted"
GATE_BREAK_GLASS_INCOMPLETE = "break_glass_incomplete"
GATE_BREAK_GLASS_EXPIRED = "break_glass_expired"
GATE_BREAK_GLASS_AUTHORIZER_NOT_INDEPENDENT = "break_glass_authorizer_not_independent"

# A break-glass justification has to be an explanation, not a keystroke. The
# length is arbitrary; requiring one at all is not.
BREAK_GLASS_MIN_JUSTIFICATION = 40

# Where the authority to say "this person may approve" actually came from. Group
# membership is not resolvable offline, so the gate records who attested to it
# instead of pretending it verified the directory itself.
AUTHORITY_CONFIGURED_LIST = "configured_list"
AUTHORITY_AZURE_DEVOPS_ENVIRONMENT = "azure_devops_environment"
AUTHORITY_MICROSOFT_GRAPH = "microsoft_graph"


@dataclass(frozen=True)
class GovernanceDetection:
    approval_required: bool
    changed_paths: Tuple[str, ...]
    governed_paths: Tuple[str, ...]
    governance_prefixes: Tuple[str, ...]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "approval_required": self.approval_required,
            "changed_paths": list(self.changed_paths),
            "governed_paths": list(self.governed_paths),
            "governance_prefixes": list(self.governance_prefixes),
        }


@dataclass(frozen=True)
class PublicationChangeDetection:
    """Whether a build changes what gets published, and why.

    This is deliberately never weaker than path detection alone: a governed path
    change still requires approval even when the fingerprints match.
    """

    approval_required: bool
    reasons: Tuple[str, ...]
    content_changed: bool
    render_changed: bool
    presentation_changed: bool
    baseline_available: bool
    changed_paths: Tuple[str, ...]
    governed_paths: Tuple[str, ...]
    head_fingerprint: Dict[str, Any]
    baseline_fingerprint: Dict[str, Any] | None = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "approval_required": self.approval_required,
            "reasons": list(self.reasons),
            "content_changed": self.content_changed,
            "render_changed": self.render_changed,
            "presentation_changed": self.presentation_changed,
            "baseline_available": self.baseline_available,
            "changed_paths": list(self.changed_paths),
            "governed_paths": list(self.governed_paths),
            "head_fingerprint": self.head_fingerprint,
            "baseline_fingerprint": self.baseline_fingerprint,
        }


def detect_publication_changes(
    *,
    head: PublicationFingerprint,
    baseline: PublicationFingerprint | None,
    changed_paths: Iterable[str] = (),
    prefixes: Sequence[str] = DEFAULT_GOVERNANCE_PREFIXES,
) -> PublicationChangeDetection:
    """Decide whether a build needs governance approval.

    A missing baseline is treated as requiring approval. Failing open would let
    the first build after any pipeline or branch change publish unreviewed.
    """
    path_detection = detect_governance_changes(changed_paths, prefixes=prefixes)

    reasons: List[str] = []
    content_changed = False
    render_changed = False
    presentation_changed = False

    if baseline is None:
        reasons.append(REASON_BASELINE_UNAVAILABLE)
    else:
        content_changed = head.content_sha256 != baseline.content_sha256
        render_changed = head.render_sha256 != baseline.render_sha256
        presentation_changed = head.presentation_sha256 != baseline.presentation_sha256
        if content_changed:
            reasons.append(REASON_CONTENT_CHANGED)
        if render_changed:
            reasons.append(REASON_RENDER_CHANGED)
        if presentation_changed:
            reasons.append(REASON_PRESENTATION_CHANGED)

    if path_detection.approval_required:
        reasons.append(REASON_GOVERNED_PATHS_CHANGED)

    return PublicationChangeDetection(
        approval_required=bool(reasons),
        reasons=tuple(reasons),
        content_changed=content_changed,
        render_changed=render_changed,
        presentation_changed=presentation_changed,
        baseline_available=baseline is not None,
        changed_paths=path_detection.changed_paths,
        governed_paths=path_detection.governed_paths,
        head_fingerprint=head.to_dict(),
        baseline_fingerprint=baseline.to_dict() if baseline is not None else None,
    )


@dataclass(frozen=True)
class ApprovalGateResult:
    ok: bool
    reason: str
    evidence: Dict[str, Any] | None = None
    # What each control actually did, including when it did nothing. A passing
    # gate whose `checks` say group membership was not verified in code is a
    # different artifact from one that says it was, and an auditor needs to be
    # able to tell them apart without reading the pipeline.
    checks: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        payload: Dict[str, Any] = {"ok": self.ok, "reason": self.reason}
        if self.checks:
            payload["checks"] = dict(self.checks)
        if self.evidence is not None:
            payload["evidence"] = self.evidence
        return payload


@dataclass(frozen=True)
class GroupAuthorization:
    """A member list the *verifier* supplied, plus who vouched for it.

    Constructing one is an assertion that group authorization matters for this
    check. That is why an empty member list is accepted here and rejected by the
    gate: a resolver that could not reach Microsoft Graph returns nothing, and
    the failure has to surface as a refused publish recorded in evidence, not as
    a check that quietly evaporated. Failing open on an authorization decision is
    worse than having no authorization decision, because the evidence then claims
    something that never happened.

    `members` never comes from the approval evidence. Evidence is written by
    whoever holds the callback token, so anything read out of it is exactly the
    input this control exists to distrust.
    """

    group: str
    members: Tuple[str, ...]
    resolved_by: str

    def __post_init__(self) -> None:
        if not str(self.group).strip():
            raise ApprovalAuthorizationError(
                "Group authorization requires the name of the group that holds authority.",
                details={"resolved_by": str(self.resolved_by)},
            )
        if not str(self.resolved_by).strip():
            raise ApprovalAuthorizationError(
                "Group authorization must record which layer resolved the membership.",
                details={"group": str(self.group)},
            )

    @classmethod
    def from_members(
        cls,
        *,
        group: str,
        members: Iterable[str],
        resolved_by: str = AUTHORITY_CONFIGURED_LIST,
    ) -> "GroupAuthorization":
        cleaned = tuple(
            str(member).strip() for member in members if str(member).strip()
        )
        return cls(group=str(group).strip(), members=cleaned, resolved_by=str(resolved_by).strip())

    def to_dict(self) -> Dict[str, Any]:
        return {
            "group": self.group,
            "resolved_by": self.resolved_by,
            "member_count": len(self.members),
        }


@dataclass(frozen=True)
class BreakGlassEvaluation:
    """The outcome of reading a break-glass block, if one was declared at all."""

    declared: bool
    ok: bool
    reason: str = ""
    detail: Dict[str, Any] = field(default_factory=dict)


def normalize_repo_path(path: str) -> str:
    normalized = path.strip().replace("\\", "/")
    while normalized.startswith("./"):
        normalized = normalized[2:]
    return normalized.lstrip("/")


def is_governance_path(path: str, prefixes: Sequence[str] = DEFAULT_GOVERNANCE_PREFIXES) -> bool:
    normalized = normalize_repo_path(path)
    if not normalized:
        return False
    for prefix in prefixes:
        normalized_prefix = normalize_repo_path(prefix)
        if not normalized_prefix.endswith("/"):
            normalized_prefix = f"{normalized_prefix}/"
        if normalized == normalized_prefix.rstrip("/") or normalized.startswith(normalized_prefix):
            return True
    return False


def detect_governance_changes(
    changed_paths: Iterable[str],
    *,
    prefixes: Sequence[str] = DEFAULT_GOVERNANCE_PREFIXES,
) -> GovernanceDetection:
    normalized_changed = tuple(sorted({normalize_repo_path(path) for path in changed_paths if path.strip()}))
    governed = tuple(path for path in normalized_changed if is_governance_path(path, prefixes))
    return GovernanceDetection(
        approval_required=bool(governed),
        changed_paths=normalized_changed,
        governed_paths=governed,
        governance_prefixes=tuple(normalize_repo_path(prefix) for prefix in prefixes),
    )


def _require_non_empty(value: str, field_name: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValueError(f"{field_name} is required.")
    return cleaned


def _require_sha256(value: str, field_name: str) -> str:
    cleaned = _require_non_empty(value, field_name).lower()
    if not re.fullmatch(r"[0-9a-f]{64}", cleaned):
        raise ValueError(f"{field_name} must be a 64-character SHA-256 hex digest.")
    return cleaned


def _parse_utc_instant(value: str) -> datetime | None:
    """Parse an ISO-8601 instant, rejecting anything without an offset.

    A naive timestamp is refused rather than assumed to be UTC. An expiry is the
    only thing standing between a break-glass block and unlimited reuse, so
    guessing its time zone would quietly extend or shorten it by hours.
    """
    text = str(value).strip()
    if not text:
        return None
    if text[-1] in {"Z", "z"}:
        text = f"{text[:-1]}+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(timezone.utc)


def evaluate_break_glass(
    evidence: Mapping[str, Any],
    *,
    requested_by: str,
    approver: str,
    permitted: bool,
    now: datetime | None = None,
) -> BreakGlassEvaluation:
    """Read the break-glass block, if the evidence declares one.

    Two independent keys have to turn for a waiver to apply, and neither can be
    turned by leaving something out:

      1. The evidence must contain `break_glass.invoked` set to the boolean
         `true`. A missing block, a missing field, a `false`, or the string
         `"true"` all mean no waiver was requested.
      2. The verifier must pass `permitted=True`. The default is `False`, so a
         caller that has never heard of break-glass cannot enable it, and an
         evidence file that declares one against a caller that did not opt in
         *fails the gate* rather than being ignored.

    On top of that, a waiver has to name an independent second human, cite a
    ticket, explain itself, and expire. `authorized_by` must be resolvably
    *different* from both the requester and the approver -- an unresolvable
    comparison there fails, so the waiver cannot be self-authorized by writing
    the same person in a different identity form.
    """
    block = evidence.get("break_glass")
    if not isinstance(block, dict) or block.get("invoked") is not True:
        return BreakGlassEvaluation(declared=False, ok=False)

    if not permitted:
        return BreakGlassEvaluation(
            declared=True, ok=False, reason=GATE_BREAK_GLASS_NOT_PERMITTED
        )

    justification = str(block.get("justification", "") or "").strip()
    ticket = str(block.get("ticket", "") or "").strip()
    authorized_by = str(block.get("authorized_by", "") or "").strip()
    expires_at = str(block.get("expires_at", "") or "").strip()

    missing: List[str] = []
    if len(justification) < BREAK_GLASS_MIN_JUSTIFICATION:
        missing.append(f"justification (minimum {BREAK_GLASS_MIN_JUSTIFICATION} characters)")
    if not ticket:
        missing.append("ticket")
    if not authorized_by:
        missing.append("authorized_by")
    if not expires_at:
        missing.append("expires_at")
    if missing:
        return BreakGlassEvaluation(
            declared=True,
            ok=False,
            reason=GATE_BREAK_GLASS_INCOMPLETE,
            detail={"missing": missing},
        )

    for field_name, other in (("requested_by", requested_by), ("approver", approver)):
        match = same_principal(authorized_by, other)
        if match.verdict != MATCH_DIFFERENT:
            return BreakGlassEvaluation(
                declared=True,
                ok=False,
                reason=GATE_BREAK_GLASS_AUTHORIZER_NOT_INDEPENDENT,
                detail={"compared_with": field_name, "match": match.to_dict()},
            )

    expiry = _parse_utc_instant(expires_at)
    if expiry is None:
        return BreakGlassEvaluation(
            declared=True,
            ok=False,
            reason=GATE_BREAK_GLASS_INCOMPLETE,
            detail={"invalid": "expires_at must be an ISO-8601 instant with a UTC offset"},
        )
    reference = now or datetime.now(timezone.utc)
    if expiry <= reference:
        return BreakGlassEvaluation(
            declared=True,
            ok=False,
            reason=GATE_BREAK_GLASS_EXPIRED,
            detail={"expires_at": expires_at, "evaluated_at": reference.isoformat()},
        )

    return BreakGlassEvaluation(
        declared=True,
        ok=True,
        detail={
            "ticket": ticket,
            "authorized_by": authorized_by,
            "expires_at": expires_at,
        },
    )


def approval_evidence_filename(*, pull_request_id: int, commit_sha: str) -> str:
    commit = _require_non_empty(commit_sha, "commit_sha")
    return f"pr-{pull_request_id}-{commit}.json"


def approval_evidence_path(
    *,
    base_dir: Path,
    pull_request_id: int,
    commit_sha: str,
) -> Path:
    return base_dir / approval_evidence_filename(pull_request_id=pull_request_id, commit_sha=commit_sha)


def approval_history_path(*, base_dir: Path, pull_request_id: int) -> Path:
    return base_dir / f"pr-{pull_request_id}" / APPROVAL_HISTORY_FILENAME


def load_approval_history(path: Path) -> Dict[str, Any]:
    if not path.exists():
        return {"version": APPROVAL_EVIDENCE_VERSION, "records": []}
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("Approval history must be a JSON object.")
    records = payload.get("records")
    if records is None:
        payload["records"] = []
    elif not isinstance(records, list):
        raise ValueError("Approval history records must be a JSON array.")
    return payload


def next_revision_context(
    history_path: Path,
    *,
    pull_request_id: int,
) -> Dict[str, Any]:
    history = load_approval_history(history_path)
    records = [record for record in history.get("records", []) if isinstance(record, dict)]
    prior_records = [
        record
        for record in records
        if int(record.get("pull_request_id", pull_request_id)) == pull_request_id
    ]
    if not prior_records:
        return {"revision": 1, "supersedes_approval_id": "", "prior_rejection_comments": ""}

    latest = prior_records[-1]
    revision = int(latest.get("revision", len(prior_records))) + 1
    supersedes = str(latest.get("approval_id", "")).strip()
    prior_comments = ""
    if str(latest.get("status", "")).strip().lower() == APPROVAL_STATUS_REJECTED:
        prior_comments = str(latest.get("comments", "")).strip()
    return {
        "revision": revision,
        "supersedes_approval_id": supersedes,
        "prior_rejection_comments": prior_comments,
    }


def append_approval_history_record(
    history_path: Path,
    *,
    pull_request_id: int,
    record: Dict[str, Any],
) -> Path:
    history_path.parent.mkdir(parents=True, exist_ok=True)
    history = load_approval_history(history_path)
    history["version"] = APPROVAL_EVIDENCE_VERSION
    history["pull_request_id"] = pull_request_id
    records = list(history.get("records", []))
    records.append(record)
    history["records"] = records
    history_path.write_text(json.dumps(history, indent=2), encoding="utf-8")
    return history_path


def _break_glass_block(source: Mapping[str, Any] | None) -> Dict[str, Any]:
    """Normalize an authored break-glass block, defaulting to declined.

    `invoked` is coerced to a real boolean here so a request cannot carry the
    string `"true"`, which the gate treats as not invoked and which would
    otherwise read to a human as an active waiver.
    """
    declined = {
        "invoked": False,
        "justification": "",
        "ticket": "",
        "authorized_by": "",
        "expires_at": "",
    }
    if not isinstance(source, Mapping):
        return declined
    block = dict(declined)
    for key in declined:
        if key in source:
            block[key] = source[key]
    block["invoked"] = source.get("invoked") is True
    return block


def build_approval_request(
    *,
    organization: str,
    project: str,
    repository_id: str,
    pull_request_id: int,
    pull_request_url: str,
    source_branch: str,
    commit_sha: str,
    bundle_hash_sha256: str,
    governed_paths: Sequence[str] = (),
    approval_reasons: Sequence[str] = (),
    publication_fingerprint: Mapping[str, Any] | None = None,
    dry_run_evidence_path: str | None = None,
    package_dir: str | None = None,
    requested_by: str | None = None,
    approver_group: str | None = None,
    callback_token: str | None = None,
    revision: int = 1,
    supersedes_approval_id: str = "",
    prior_rejection_comments: str = "",
    break_glass: Mapping[str, Any] | None = None,
) -> Dict[str, Any]:
    commit = _require_non_empty(commit_sha, "commit_sha")
    bundle_hash = _require_sha256(bundle_hash_sha256, "bundle_hash_sha256")
    governed = sorted({normalize_repo_path(path) for path in governed_paths})
    reasons = [str(reason).strip() for reason in approval_reasons if str(reason).strip()]

    # A build-script or shared-chunk change rewrites published text without
    # touching a governed path, so a reason alone is sufficient grounds. One of
    # the two must be present or there is nothing to approve.
    if not governed and not reasons:
        raise ValueError(
            "An approval request needs at least one governed path or approval reason."
        )
    if not reasons:
        reasons = [REASON_GOVERNED_PATHS_CHANGED]

    return {
        "version": APPROVAL_EVIDENCE_VERSION,
        "requested_at": utc_now_iso(),
        "status": APPROVAL_STATUS_PENDING,
        "requested_by": requested_by or "",
        "approver_group": approver_group or "",
        "azure_devops": {
            "organization": _require_non_empty(organization, "organization"),
            "project": _require_non_empty(project, "project"),
            "repository_id": _require_non_empty(repository_id, "repository_id"),
            "pull_request_id": pull_request_id,
            "pull_request_url": _require_non_empty(pull_request_url, "pull_request_url"),
            "source_branch": _require_non_empty(source_branch, "source_branch"),
            "commit_sha": commit,
        },
        "package": {
            "bundle_hash_sha256": bundle_hash,
            "package_dir": package_dir or "",
            # Bundle hashes are not reproducible across builds because the DOCX
            # and PDF exports embed timestamps. The fingerprint is, so it is
            # what makes an approval comparable to a later build.
            "publication_fingerprint": dict(publication_fingerprint or {}),
        },
        "governance_changes": {
            "approval_required": True,
            "changed_paths": governed,
            "reasons": reasons,
        },
        "evidence": {
            "dry_run_path": dry_run_evidence_path or "",
        },
        "callback": {
            "token": callback_token or "",
        },
        # Always emitted, and always emitted as an explicit `false`. An absent
        # block and a declined one then look the same to a reader, and Power
        # Automate is shown the field it must never invent.
        "break_glass": _break_glass_block(break_glass),
        "revision_chain": {
            "revision": max(int(revision), 1),
            "supersedes_approval_id": supersedes_approval_id or "",
            "prior_rejection_comments": prior_rejection_comments or "",
        },
    }


def build_approval_decision(
    request: Dict[str, Any],
    *,
    status: str,
    approver: str,
    approval_id: str,
    decided_at: str | None = None,
    comments: str = "",
    power_automate_run_id: str = "",
) -> Dict[str, Any]:
    normalized_status = status.strip().lower()
    if normalized_status not in {APPROVAL_STATUS_APPROVED, APPROVAL_STATUS_REJECTED}:
        raise ValueError("status must be approved or rejected.")

    cleaned_approver = _require_non_empty(approver, "approver")

    # Defence in depth, not the control. Real approval evidence is written as JSON
    # by Power Automate and never passes through here, which is why the gate does
    # the enforcing. What this catches is a caller in this repository wiring an
    # approval to its own requester.
    #
    # Only a *decided* same-principal match raises. A missing `requested_by` or an
    # undecidable comparison is left to the gate, which has to reject it with a
    # specific reason rather than raise from inside a payload builder. A rejection
    # by the author is not blocked either: refusing your own change is not a
    # duties violation.
    if normalized_status == APPROVAL_STATUS_APPROVED:
        requester = request.get("requested_by", "") if isinstance(request, dict) else ""
        match = same_principal(requester, cleaned_approver)
        if match.verdict == MATCH_SAME:
            raise SeparationOfDutiesError(
                "An approval cannot be recorded by the principal who requested it.",
                details={
                    "requested_by": str(requester),
                    "approver": cleaned_approver,
                    "match": match.to_dict(),
                },
            )

    decision = dict(request)
    decision["status"] = normalized_status
    decision["approval_id"] = _require_non_empty(approval_id, "approval_id")
    decision["decided_at"] = decided_at or utc_now_iso()
    decision["approver"] = cleaned_approver
    decision["comments"] = comments
    decision.setdefault("evidence", {})
    decision["evidence"]["power_automate_run_id"] = power_automate_run_id
    decision.setdefault("revision_chain", {})
    if isinstance(decision["revision_chain"], dict):
        decision["revision_chain"]["comments_advisory_on_approve"] = normalized_status == APPROVAL_STATUS_APPROVED
    return decision


def build_history_record(decision: Dict[str, Any], *, evidence_path: str = "") -> Dict[str, Any]:
    ado = decision.get("azure_devops")
    package = decision.get("package")
    revision_chain = decision.get("revision_chain")
    if not isinstance(ado, dict) or not isinstance(package, dict):
        raise ValueError("Decision must include azure_devops and package sections.")
    if not isinstance(revision_chain, dict):
        revision_chain = {}

    return {
        "revision": int(revision_chain.get("revision", 1)),
        "approval_id": str(decision.get("approval_id", "")).strip(),
        "status": str(decision.get("status", "")).strip().lower(),
        "approver": str(decision.get("approver", "")).strip(),
        "comments": str(decision.get("comments", "")).strip(),
        "decided_at": str(decision.get("decided_at", "")).strip(),
        "pull_request_id": int(ado.get("pull_request_id", 0)),
        "commit_sha": str(ado.get("commit_sha", "")).strip(),
        "bundle_hash_sha256": str(package.get("bundle_hash_sha256", "")).strip().lower(),
        "supersedes_approval_id": str(revision_chain.get("supersedes_approval_id", "")).strip(),
        "evidence_path": evidence_path,
    }


def record_approval_decision(
    decision: Dict[str, Any],
    *,
    evidence_path: Path,
    history_dir: Path | None = None,
) -> Dict[str, Any]:
    status = str(decision.get("status", "")).strip().lower()
    if status not in TERMINAL_APPROVAL_STATUSES:
        raise ValueError("Decision status must be approved or rejected.")

    write_approval_evidence(decision, evidence_path)
    result: Dict[str, Any] = {
        "ok": True,
        "evidence_path": str(evidence_path),
        "status": status,
    }

    ado = decision.get("azure_devops")
    if history_dir is not None and isinstance(ado, dict):
        pull_request_id = int(ado.get("pull_request_id", 0))
        history_path = approval_history_path(base_dir=history_dir, pull_request_id=pull_request_id)
        record = build_history_record(decision, evidence_path=str(evidence_path))
        append_approval_history_record(history_path, pull_request_id=pull_request_id, record=record)
        result["history_path"] = str(history_path)
        result["revision"] = record["revision"]

    return result


def load_approval_evidence(path: Path) -> Dict[str, Any]:
    if not path.exists():
        raise FileNotFoundError(f"Approval evidence not found: {path}")
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("Approval evidence must be a JSON object.")
    return payload


def validate_approval_evidence(
    evidence: Dict[str, Any],
    *,
    commit_sha: str,
    bundle_hash_sha256: str,
    publication_fingerprint_sha256: str | None = None,
    authorization: GroupAuthorization | None = None,
    allow_break_glass: bool = False,
    now: datetime | None = None,
) -> ApprovalGateResult:
    """Decide whether this evidence permits publishing this exact build.

    Four things are bound here and none of them can be satisfied by omission:

      * *Artifact* -- status, commit, bundle hash, publication fingerprint. These
        answer "was this build approved".
      * *Duties* -- the approver is not the requester. Always enforced. There is
        no parameter that turns it off, because a control with an off switch is a
        control an auditor has to prove nobody used.
      * *Authorization* -- the approver is in the group that holds authority.
        Enforced when the caller supplies a `GroupAuthorization`, and recorded as
        `not_verified_in_code` when it does not, so a pass never implies more than
        it checked. See the module note on where authority actually lives.
      * *Exception* -- a break-glass waiver of the duties check, requiring both an
        explicit block in the evidence and an explicit opt-in from this caller.

    A missing `requested_by`, a missing `approver`, or a comparison that cannot be
    decided all reject. Non-empty is not sufficient and never was.
    """
    expected_commit = _require_non_empty(commit_sha, "commit_sha")
    expected_bundle = _require_sha256(bundle_hash_sha256, "bundle_hash_sha256")

    status = str(evidence.get("status", "")).strip().lower()
    if status != APPROVAL_STATUS_APPROVED:
        return ApprovalGateResult(
            ok=False,
            reason=f"approval_status_{status or 'missing'}",
            evidence=evidence,
        )

    ado = evidence.get("azure_devops")
    package = evidence.get("package")
    if not isinstance(ado, dict) or not isinstance(package, dict):
        return ApprovalGateResult(ok=False, reason="approval_evidence_invalid_shape", evidence=evidence)

    actual_commit = str(ado.get("commit_sha", "")).strip()
    actual_bundle = str(package.get("bundle_hash_sha256", "")).strip().lower()

    if actual_commit != expected_commit:
        return ApprovalGateResult(ok=False, reason="commit_sha_mismatch", evidence=evidence)
    if actual_bundle != expected_bundle:
        return ApprovalGateResult(ok=False, reason="bundle_hash_mismatch", evidence=evidence)

    # Checked only when the caller supplies one, so a rebuild in a later stage
    # can confirm it is publishing the content that was actually approved.
    if publication_fingerprint_sha256 is not None:
        expected_fingerprint = _require_sha256(
            publication_fingerprint_sha256, "publication_fingerprint_sha256"
        )
        approved = package.get("publication_fingerprint")
        if not isinstance(approved, dict) or not approved.get("combined_sha256"):
            return ApprovalGateResult(
                ok=False, reason="publication_fingerprint_missing", evidence=evidence
            )
        if str(approved["combined_sha256"]).strip().lower() != expected_fingerprint:
            return ApprovalGateResult(
                ok=False, reason="publication_fingerprint_mismatch", evidence=evidence
            )

    approval_id = str(evidence.get("approval_id", "")).strip()
    if not approval_id:
        return ApprovalGateResult(ok=False, reason="approval_metadata_missing", evidence=evidence)

    checks: Dict[str, Any] = {}

    approver = str(evidence.get("approver", "") or "").strip()
    requested_by = str(evidence.get("requested_by", "") or "").strip()
    if not approver:
        return ApprovalGateResult(
            ok=False,
            reason=GATE_APPROVER_MISSING,
            evidence=evidence,
            checks={"separation_of_duties": "approver_absent"},
        )
    if not requested_by:
        # The author of a change is not optional information. Without it the
        # duties check has nothing to compare against, and passing anyway is
        # exactly the "non-empty is sufficient" bug this replaces.
        return ApprovalGateResult(
            ok=False,
            reason=GATE_REQUESTED_BY_MISSING,
            evidence=evidence,
            checks={"separation_of_duties": "requester_absent"},
        )

    waiver = evaluate_break_glass(
        evidence,
        requested_by=requested_by,
        approver=approver,
        permitted=allow_break_glass,
        now=now,
    )
    if waiver.declared and not waiver.ok:
        # A declared-but-invalid waiver fails the gate even if the duties check
        # would have passed on its own. Someone asked for an exception; leaving a
        # broken request for one lying in the evidence unremarked is how it gets
        # copied into the next one.
        return ApprovalGateResult(
            ok=False,
            reason=waiver.reason,
            evidence=evidence,
            checks={"break_glass": waiver.detail or "invalid"},
        )

    duties = same_principal(requested_by, approver)
    if duties.verdict == MATCH_UNRESOLVED:
        # Not waivable. The remedy is to record both fields in the same identity
        # form, not to grant an exception to a comparison nobody made.
        return ApprovalGateResult(
            ok=False,
            reason=GATE_IDENTITY_UNRESOLVED,
            evidence=evidence,
            checks={"separation_of_duties": duties.to_dict()},
        )
    if duties.verdict == MATCH_SAME:
        if not waiver.ok:
            return ApprovalGateResult(
                ok=False,
                reason=GATE_SELF_APPROVAL,
                evidence=evidence,
                checks={"separation_of_duties": duties.to_dict()},
            )
        checks["separation_of_duties"] = {"waived_by_break_glass": True, **duties.to_dict()}
        checks["break_glass"] = waiver.detail
    else:
        checks["separation_of_duties"] = {"enforced": True, **duties.to_dict()}
        if waiver.ok:
            checks["break_glass"] = {"declared_but_unused": True, **waiver.detail}

    if authorization is None:
        # Said plainly, because the alternative reading of a silent pass is that
        # the group was checked. See the module note: for an ADO Environment
        # approval, the authority is ADO's own membership attestation and this
        # gate has no way to re-derive it.
        checks["approver_group"] = "not_verified_in_code"
    else:
        declared_group = normalize_group_name(evidence.get("approver_group"))
        expected_group = normalize_group_name(authorization.group)
        if not declared_group:
            return ApprovalGateResult(
                ok=False,
                reason=GATE_GROUP_UNDECLARED,
                evidence=evidence,
                checks={"approver_group": authorization.to_dict()},
            )
        if declared_group != expected_group:
            # The approval was solicited from one group and authority belongs to
            # another. Whatever happened in Teams, it was not this control.
            return ApprovalGateResult(
                ok=False,
                reason=GATE_GROUP_MISMATCH,
                evidence=evidence,
                checks={
                    "approver_group": {
                        "declared": str(evidence.get("approver_group", "")),
                        **authorization.to_dict(),
                    }
                },
            )
        if not authorization.members:
            return ApprovalGateResult(
                ok=False,
                reason=GATE_GROUP_UNRESOLVED,
                evidence=evidence,
                checks={"approver_group": authorization.to_dict()},
            )
        membership = resolve_membership(approver, authorization.members)
        if not membership.authorized:
            return ApprovalGateResult(
                ok=False,
                reason=GATE_APPROVER_NOT_AUTHORIZED,
                evidence=evidence,
                checks={
                    "approver_group": {**authorization.to_dict(), **membership.to_dict()}
                },
            )
        checks["approver_group"] = {**authorization.to_dict(), **membership.to_dict()}

    reason = GATE_APPROVED_BREAK_GLASS if duties.verdict == MATCH_SAME else GATE_APPROVED
    return ApprovalGateResult(ok=True, reason=reason, evidence=evidence, checks=checks)


def check_approval_gate(
    evidence_path: Path,
    *,
    commit_sha: str,
    bundle_hash_sha256: str,
    publication_fingerprint_sha256: str | None = None,
    authorization: GroupAuthorization | None = None,
    allow_break_glass: bool = False,
    now: datetime | None = None,
) -> ApprovalGateResult:
    """Load evidence from disk and run the gate.

    Deliberately a thin pass-through. The duties and authorization checks live in
    `validate_approval_evidence` and are not duplicated here: a second copy is a
    second thing to keep in step, and the copy that drifts is the one an attacker
    reaches. Anything that wants the control gets it by calling the one function
    that has it.
    """
    evidence = load_approval_evidence(evidence_path)
    return validate_approval_evidence(
        evidence,
        commit_sha=commit_sha,
        bundle_hash_sha256=bundle_hash_sha256,
        publication_fingerprint_sha256=publication_fingerprint_sha256,
        authorization=authorization,
        allow_break_glass=allow_break_glass,
        now=now,
    )


def write_approval_evidence(evidence: Dict[str, Any], output_path: Path) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(evidence, indent=2), encoding="utf-8")
    return output_path
