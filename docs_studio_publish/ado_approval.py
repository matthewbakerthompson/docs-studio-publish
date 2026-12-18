"""Turning an Azure DevOps Environment approval into governance evidence, and
spending it once, in a later build.

## Why the authority moved into Azure DevOps

The previous design had a Power Automate cloud flow write a decision JSON file
into the build agent's workspace, and the gate believed the file. Two things were
wrong with that and only one of them was the plumbing. A cloud service cannot
reach a Microsoft-hosted agent's filesystem, so the loop could never close; but
even if it could, the control would have been "trust a file", and the callback
token that was supposed to protect it was sent *to* the flow and never checked on
the way back.

An Azure DevOps Environment approval check moves the attestation to the party
that can actually make it. ADO decides who is allowed to act on the check, refuses
everyone else, and records what happened against the run. The deployment job's
steps do not execute at all until an authorized human has approved, so "was this
approved by someone entitled to approve it" is answered before any code here runs.

## What an Environment check does not give you

It attests *that a human in the configured set approved this run*. It does not
attest *what they approved*. Nothing in the ADO approval record mentions the
content, so an approval is only as good as the binding a pipeline puts around it.

That binding is the publication fingerprint, and preserving it is the whole point
of this module:

  * the pending request built on the pull request carries
    `package.publication_fingerprint`;
  * `build_environment_decision` copies it through untouched into the decision;
  * `evaluate_promotion` refuses to promote unless the fingerprint recomputed by
    the *promoting* build equals the one on the evidence.

The bundle hash cannot do this job. DOCX and PDF exports embed timestamps, so a
rebuild of identical content produces different bytes; see
`docs_studio_publish/fingerprint.py`. The fingerprint is reproducible, which is
exactly why it is the value allowed to travel between builds.

## How an approval crosses from the pull request build to the main build

The decision is made on the pull request, where the reviewer can see the diff. The
publish happens on `main`, in a different run, from a different commit. Three
values carry the binding across, and each answers a different question:

  * **publication fingerprint** -- "is `main` about to publish the same content?"
    Recomputed by the promoting build and compared. This is the content binding.
  * **pull request id** -- "is this the approval for the change that merged?"
    `main` resolves its own merge commit back to a pull request through the ADO
    pull request query API and requires the evidence to name that pull request.
  * **source commit** -- "was it the *final* head of that pull request?" The
    evidence records `System.PullRequest.SourceCommitId`; the promoting build
    requires it to equal the pull request's `lastMergeSourceCommit`, so an
    approval granted for revision 1 cannot be spent on a revision 2 that merged.

Those three compare values *inside* the evidence, and the evidence is a file that
a pull request's run wrote. Whoever can change the pipeline file on a pull
request can make its run write any file, so the bindings show that the evidence
is about the right content and say nothing about whether it is genuine. Two
things the promoting build asks Azure DevOps for itself settle that, both in
`ado_deployments.py`:

  * whether this publish needs an approval at all, decided by comparing it with
    the commit that was last published;
  * when it does, which run was approved, under which approval id and by whom.

The commit SHA recorded on the evidence is deliberately *not* required to appear
in `main`'s history. A pull request build runs against `refs/pull/N/merge`, an
ephemeral commit, and a squash or rebase completion produces a commit that never
existed on the branch. An ancestry check would therefore fail for legitimate
merges while adding nothing the pull request id does not already prove.

## Failing closed

Every path that cannot answer its question raises or returns `ok=False`:

  * no `Checkpoint.Approval` record for the stage -- the Environment has no
    approval check, so nothing gated the run;
  * an approval whose overall status is not `approved`;
  * an approval with no `actualApprover` -- without an approver identity there is
    no author-versus-approver comparison, and a duties check that evaporates
    quietly is worse than one that was never claimed;
  * a merge commit that resolves to no pull request -- which is what a direct
    push to `main` looks like from here.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Mapping, Sequence, Tuple

from .approval import (
    APPROVAL_EVIDENCE_VERSION,
    APPROVAL_STATUS_APPROVED,
    AUTHORITY_AZURE_DEVOPS_ENVIRONMENT,
    GATE_SELF_APPROVAL,
    build_approval_decision,
    validate_approval_evidence,
)
from .errors import PublishError
from .platform import HOST_AZURE_REPOS, HOST_GITHUB, HOSTS
from .evidence import utc_now_iso
from .identity import MATCH_SAME, compare_identities

# Record types in the build timeline. A stage that is gated by an Environment
# approval carries Stage -> Checkpoint -> Checkpoint.Approval, and the id of the
# last one is the approval id the approvals API is keyed by.
TIMELINE_STAGE = "Stage"
TIMELINE_CHECKPOINT = "Checkpoint"
TIMELINE_CHECKPOINT_APPROVAL = "Checkpoint.Approval"

APPROVAL_STATE_APPROVED = "approved"

# Status written on the evidence a pull request build produces when its own
# detection found nothing to approve. It is still published, and `main` still
# has to prove it is publishing that exact fingerprint: an attestation that no
# approval was needed is only meaningful for the content it was made about.
ATTESTATION_STATUS_NOT_REQUIRED = "not_required"

# `source` on a confirmed approval: read from the REST API by the build that is
# about to publish, never taken from evidence.
CONFIRMED_WITH_AZURE_DEVOPS = "azure_devops_api"

PROMOTION_APPROVED = "promotion_approved"
PROMOTION_NOT_REQUIRED = "promotion_no_approval_required"
PROMOTION_EVIDENCE_UNUSABLE = "promotion_evidence_unusable"
PROMOTION_PULL_REQUEST_MISMATCH = "promotion_pull_request_mismatch"
PROMOTION_SOURCE_COMMIT_MISSING = "promotion_source_commit_missing"
PROMOTION_SOURCE_COMMIT_MISMATCH = "promotion_source_commit_mismatch"
PROMOTION_FINGERPRINT_MISSING = "promotion_attested_fingerprint_missing"
PROMOTION_FINGERPRINT_MISMATCH = "promotion_attested_fingerprint_mismatch"
PROMOTION_APPROVAL_REQUIRED = "promotion_approval_required"
PROMOTION_APPROVAL_UNCONFIRMED = "promotion_approval_unconfirmed"
PROMOTION_APPROVAL_MISMATCH = "promotion_approval_mismatch"

_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_COMMIT = re.compile(r"^[0-9a-f]{7,64}$")

# Shared by both hosts so a direct push reads the same on Azure Repos and GitHub.
NO_COMPLETED_PULL_REQUEST = (
    "No completed pull request produced this commit. Governance content reaches "
    "production through an approved pull request; a commit pushed straight to the "
    "branch has no approval to consume, so this build cannot publish."
)
AMBIGUOUS_PULL_REQUEST = (
    "More than one pull request claims this commit, so the approval to consume is "
    "ambiguous."
)


class EnvironmentApprovalError(PublishError):
    """An Azure DevOps approval record could not be read, or does not authorize.

    Raised rather than returned because every caller of these functions is a
    pipeline step whose only correct response is to stop. Declared here rather
    than in `errors.py` so this module can be added without touching a file the
    approval gate also owns.
    """

    code = "azure_devops_approval_error"


def _text(value: Any) -> str:
    return str(value).strip() if value is not None else ""


def _require_sha256(value: Any, field_name: str) -> str:
    cleaned = _text(value).lower()
    if not _SHA256.fullmatch(cleaned):
        raise EnvironmentApprovalError(
            f"{field_name} must be a 64-character SHA-256 hex digest.",
            details={"field": field_name},
        )
    return cleaned


def timeline_records(timeline: Mapping[str, Any]) -> List[Mapping[str, Any]]:
    if not isinstance(timeline, Mapping):
        raise EnvironmentApprovalError("A build timeline must be a JSON object.")
    records = timeline.get("records")
    if not isinstance(records, list):
        raise EnvironmentApprovalError(
            "The build timeline has no records array, so nothing can be read from it.",
            details={"keys": sorted(str(key) for key in timeline)},
        )
    return [record for record in records if isinstance(record, Mapping)]


def find_stage_approval_id(
    timeline: Mapping[str, Any],
    *,
    stage_identifier: str,
) -> str:
    """Locate the approval that gated one stage of this run.

    Walks Stage -> Checkpoint -> Checkpoint.Approval rather than picking the only
    approval in the timeline, because a pipeline that later gains a second gated
    stage would otherwise start reading the wrong one silently. Zero matches and
    more than one match both raise: the first means nothing gated the stage, the
    second means this code cannot tell which decision it is about to spend.
    """
    wanted = _text(stage_identifier).casefold()
    if not wanted:
        raise EnvironmentApprovalError("A stage identifier is required.")

    records = timeline_records(timeline)
    stage_ids = {
        _text(record.get("id")).casefold()
        for record in records
        if _text(record.get("type")) == TIMELINE_STAGE
        and _text(record.get("identifier")).casefold() == wanted
    }
    stage_ids.discard("")
    if not stage_ids:
        raise EnvironmentApprovalError(
            f"The build timeline has no stage named {stage_identifier!r}.",
            details={
                "stages": sorted(
                    _text(record.get("identifier"))
                    for record in records
                    if _text(record.get("type")) == TIMELINE_STAGE
                )
            },
        )

    checkpoint_ids = {
        _text(record.get("id")).casefold()
        for record in records
        if _text(record.get("type")) == TIMELINE_CHECKPOINT
        and _text(record.get("parentId")).casefold() in stage_ids
    }
    checkpoint_ids.discard("")

    approvals = sorted(
        {
            _text(record.get("id"))
            for record in records
            if _text(record.get("type")) == TIMELINE_CHECKPOINT_APPROVAL
            and _text(record.get("parentId")).casefold() in checkpoint_ids
        }
        - {""}
    )
    if not approvals:
        raise EnvironmentApprovalError(
            f"Stage {stage_identifier!r} ran without an approval check. The environment "
            "it deploys to has no Approvals check configured, so no human gated this run.",
            details={"stage": stage_identifier},
        )
    if len(approvals) > 1:
        raise EnvironmentApprovalError(
            f"Stage {stage_identifier!r} has more than one approval, so the decision "
            "being recorded is ambiguous.",
            details={"stage": stage_identifier, "approval_ids": approvals},
        )
    return approvals[0]


@dataclass(frozen=True)
class ApproverIdentity:
    """One identity Azure DevOps reported as having acted on an approval."""

    unique_name: str = ""
    display_name: str = ""
    object_id: str = ""

    @property
    def principal(self) -> str:
        """The form to record as `approver`, best comparable form first.

        `uniqueName` is the UPN, which is what the pipeline also records for the
        author, so the duties comparison in `docs_studio_publish/identity.py` gets
        two values of the same form and can decide `same` or `different`. Falling
        back to the object id is deliberate but weak: an object id against a UPN
        is `unresolved`, which the gate rejects. That is the correct outcome --
        the remedy is consistent identity forms, not a looser comparison.
        """
        return self.unique_name or self.object_id or self.display_name

    def to_dict(self) -> Dict[str, str]:
        return {
            "unique_name": self.unique_name,
            "display_name": self.display_name,
            "object_id": self.object_id,
        }


@dataclass(frozen=True)
class EnvironmentApproval:
    """What Azure DevOps recorded about one approval of one run."""

    approval_id: str
    status: str
    approvers: Tuple[ApproverIdentity, ...]
    decided_at: str = ""
    comment: str = ""
    minimum_required_approvers: int = 0

    @property
    def approver(self) -> ApproverIdentity:
        return self.approvers[0]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "approval_id": self.approval_id,
            "status": self.status,
            "decided_at": self.decided_at,
            "comment": self.comment,
            "minimum_required_approvers": self.minimum_required_approvers,
            "approvers": [approver.to_dict() for approver in self.approvers],
        }


def _identity(source: Any) -> ApproverIdentity | None:
    if not isinstance(source, Mapping):
        return None
    identity = ApproverIdentity(
        unique_name=_text(source.get("uniqueName")),
        display_name=_text(source.get("displayName")),
        object_id=_text(source.get("id")),
    )
    return identity if identity.principal else None


def _approval_payloads(payload: Mapping[str, Any]) -> List[Mapping[str, Any]]:
    """Accept either the single-approval response or the list response.

    `Approvals - Get` returns the object; `Approvals - Query` wraps it in
    `value`. Both are reasonable things for a pipeline step to have fetched, and
    guessing wrong is a confusing failure rather than a safe one.
    """
    if not isinstance(payload, Mapping):
        raise EnvironmentApprovalError("An approvals response must be a JSON object.")
    listed = payload.get("value")
    if isinstance(listed, list):
        return [item for item in listed if isinstance(item, Mapping)]
    return [payload]


def parse_environment_approval(
    payload: Mapping[str, Any],
    *,
    approval_id: str,
) -> EnvironmentApproval:
    """Read the approval Azure DevOps recorded, or refuse to proceed.

    `$expand=steps` is required on the request: without it the response carries a
    status and no `actualApprover`, which would leave the duties check with
    nothing to compare. That case raises here rather than recording an approval
    with an empty approver.
    """
    wanted = _text(approval_id).casefold()
    if not wanted:
        raise EnvironmentApprovalError("An approval id is required.")

    candidates = _approval_payloads(payload)
    matched = [item for item in candidates if _text(item.get("id")).casefold() == wanted]
    if not matched:
        raise EnvironmentApprovalError(
            "The approvals response does not contain the approval this run was gated by.",
            details={
                "approval_id": approval_id,
                "returned": sorted(_text(item.get("id")) for item in candidates),
            },
        )
    approval = matched[0]

    status = _text(approval.get("status")).lower()
    if status != APPROVAL_STATE_APPROVED:
        raise EnvironmentApprovalError(
            f"The Azure DevOps approval is {status or 'missing a status'}, not approved.",
            details={"approval_id": approval_id, "status": status},
        )

    steps = approval.get("steps")
    if not isinstance(steps, list):
        raise EnvironmentApprovalError(
            "The approvals response carries no steps. Request it with $expand=steps: "
            "without the steps there is no approver identity, and without an approver "
            "identity the author-versus-approver check cannot run.",
            details={"approval_id": approval_id},
        )

    approvers: List[ApproverIdentity] = []
    decided: List[str] = []
    comments: List[str] = []
    for step in steps:
        if not isinstance(step, Mapping):
            continue
        if _text(step.get("status")).lower() != APPROVAL_STATE_APPROVED:
            # With "at least N approvers", ADO returns a step per assigned
            # approver and leaves `actualApprover` null on the ones who did not
            # act. Only the steps that were actually actioned name a principal.
            continue
        identity = _identity(step.get("actualApprover"))
        if identity is None:
            continue
        approvers.append(identity)
        decided.append(_text(step.get("lastModifiedOn")))
        comment = _text(step.get("comment"))
        if comment:
            comments.append(comment)

    if not approvers:
        raise EnvironmentApprovalError(
            "The Azure DevOps approval names no actual approver, so there is no identity "
            "to check the author against. Refusing to record an approval whose approver "
            "is unknown.",
            details={"approval_id": approval_id, "step_count": len(steps)},
        )

    decided_at = max((value for value in decided if value), default="") or _text(
        approval.get("lastModifiedOn")
    )
    try:
        minimum = int(approval.get("minRequiredApprovers") or 0)
    except (TypeError, ValueError):
        minimum = 0

    return EnvironmentApproval(
        approval_id=_text(approval.get("id")),
        status=status,
        approvers=tuple(approvers),
        decided_at=decided_at,
        comment=" | ".join(comments),
        minimum_required_approvers=minimum,
    )


def unwrap_approval_request(payload: Mapping[str, Any]) -> Dict[str, Any]:
    """Accept either the `build-request` wrapper or a bare pending request."""
    if not isinstance(payload, Mapping):
        raise EnvironmentApprovalError("An approval request must be a JSON object.")
    inner = payload.get("request")
    request = inner if isinstance(inner, Mapping) else payload
    if not isinstance(request.get("azure_devops"), Mapping):
        raise EnvironmentApprovalError(
            "The approval request has no azure_devops section, so it is not a pending "
            "governance approval request.",
            details={"keys": sorted(str(key) for key in request)},
        )
    return dict(request)


def build_environment_decision(
    request: Mapping[str, Any],
    *,
    approval: EnvironmentApproval,
    environment: str,
    run_id: str = "",
    run_url: str = "",
    source_commit_sha: str = "",
) -> Dict[str, Any]:
    """Amend the pending request into a decision, without touching what it binds.

    The fingerprint block is carried through by construction: this builds on the
    pending request rather than assembling a fresh object, so `package`,
    `governance_changes` and `revision_chain` arrive at the gate exactly as the
    build that computed them wrote them. A flow that rebuilt the object was the
    single most common way the old design produced evidence the gate rejected.

    `build_approval_decision` raises `SeparationOfDutiesError` when the approver
    and the requester resolve to one principal, so a self-approval fails here, on
    the pull request, rather than days later on `main`.
    """
    pending = unwrap_approval_request(request)
    decision = build_approval_decision(
        pending,
        status=APPROVAL_STATUS_APPROVED,
        approver=approval.approver.principal,
        approval_id=approval.approval_id,
        decided_at=approval.decided_at or utc_now_iso(),
        comments=approval.comment,
    )

    azure_devops = dict(decision.get("azure_devops") or {})
    if source_commit_sha:
        azure_devops["source_commit_sha"] = _text(source_commit_sha).lower()
    decision["azure_devops"] = azure_devops

    # Who attested, and to what. An auditor can re-fetch this approval id from
    # Azure DevOps and see the same approver, which is the property the old
    # file-on-disk evidence never had.
    decision["azure_devops_approval"] = {
        "authority": AUTHORITY_AZURE_DEVOPS_ENVIRONMENT,
        "environment": _text(environment),
        "run_id": _text(run_id),
        "run_url": _text(run_url),
        **approval.to_dict(),
    }

    evidence = dict(decision.get("evidence") or {})
    evidence["approval_authority"] = AUTHORITY_AZURE_DEVOPS_ENVIRONMENT
    # Retained and empty on purpose: Power Automate now sends a Teams card and
    # decides nothing, so a populated run id here would misdescribe the control.
    evidence.setdefault("power_automate_run_id", "")
    decision["evidence"] = evidence

    # The callback token is gone, not blanked-and-kept: nothing calls back any
    # more, and leaving the field would imply a shared secret still protects
    # something.
    decision.pop("callback", None)
    return decision


def build_not_required_attestation(
    *,
    publication_fingerprint: Mapping[str, Any],
    pull_request_id: int,
    commit_sha: str,
    source_commit_sha: str,
    reasons: Sequence[str] = (),
    run_id: str = "",
    run_url: str = "",
) -> Dict[str, Any]:
    """Record that a pull request build needed no approval, and for what content.

    Published so the `main` build has something to check rather than a gap it has
    to interpret. An absent artifact and "this content needed no approval" look
    identical to a downstream stage otherwise, and the safe reading of a gap is a
    refusal -- which would block every unchanged republish.
    """
    fingerprint = dict(publication_fingerprint or {})
    _require_sha256(fingerprint.get("combined_sha256"), "combined_sha256")
    return {
        "version": APPROVAL_EVIDENCE_VERSION,
        "status": ATTESTATION_STATUS_NOT_REQUIRED,
        "attested_at": utc_now_iso(),
        "governance_changes": {
            "approval_required": False,
            "reasons": [_text(reason) for reason in reasons if _text(reason)],
        },
        "azure_devops": {
            "pull_request_id": int(pull_request_id),
            "commit_sha": _text(commit_sha),
            "source_commit_sha": _text(source_commit_sha).lower(),
            "run_id": _text(run_id),
            "run_url": _text(run_url),
        },
        "package": {"publication_fingerprint": fingerprint},
    }


def _branch_name(ref: Any) -> str:
    """A branch name without any `refs/heads/` prefix, for comparing the two spellings."""
    name = _text(ref)
    return name[len("refs/heads/"):] if name.startswith("refs/heads/") else name


def pull_request_for_merge_commit(
    payload: Mapping[str, Any],
    *,
    merge_commit: str,
    target_branch: str,
) -> Tuple[int, str]:
    """Resolve a commit on `main` back to the pull request that produced it.

    Only a pull request completed into `target_branch` (its `targetRefName`, with
    any `refs/heads/` prefix ignored) counts, exactly as on GitHub. Otherwise a
    commit completed into `release` and later pushed to `main` would resolve to
    that pull request's approval. An entry with no `targetRefName` is skipped.

    This is what makes a direct push to `main` fail closed. A commit that no pull
    request completed resolves to nothing here, and the promoting stage stops
    before it has downloaded any evidence at all.

    Returns the pull request id and its `lastMergeSourceCommit`, which is the head
    of the pull request at completion -- the revision the approval must have been
    granted against.
    """
    wanted = _text(merge_commit).casefold()
    if not _COMMIT.fullmatch(wanted):
        raise EnvironmentApprovalError(
            "A merge commit SHA is required to resolve the approving pull request.",
            details={"merge_commit": _text(merge_commit)},
        )
    branch = _branch_name(target_branch)
    if not branch:
        raise EnvironmentApprovalError(
            "A target branch is required to resolve the approving pull request.",
        )
    if not isinstance(payload, Mapping):
        raise EnvironmentApprovalError("A pull request query response must be a JSON object.")

    results = payload.get("results")
    if not isinstance(results, list):
        raise EnvironmentApprovalError(
            "The pull request query response has no results array.",
            details={"keys": sorted(str(key) for key in payload)},
        )

    found: Dict[int, str] = {}
    for result in results:
        if not isinstance(result, Mapping):
            continue
        for key, entries in result.items():
            if _text(key).casefold() != wanted or not isinstance(entries, list):
                continue
            for entry in entries:
                if not isinstance(entry, Mapping):
                    continue
                if _branch_name(entry.get("targetRefName")) != branch:
                    continue
                try:
                    identifier = int(entry.get("pullRequestId"))
                except (TypeError, ValueError):
                    continue
                merge_source = entry.get("lastMergeSourceCommit")
                head = (
                    _text(merge_source.get("commitId")).lower()
                    if isinstance(merge_source, Mapping)
                    else ""
                )
                # Both queries in the one request can answer for the same commit.
                # A later entry contributes only the head commit an earlier one
                # lacked; two different ids are an ambiguity, handled below.
                if identifier not in found or (head and not found[identifier]):
                    found[identifier] = head

    if not found:
        raise EnvironmentApprovalError(
            NO_COMPLETED_PULL_REQUEST,
            details={"merge_commit": _text(merge_commit)},
        )
    if len(found) > 1:
        raise EnvironmentApprovalError(
            AMBIGUOUS_PULL_REQUEST,
            details={"merge_commit": _text(merge_commit), "pull_requests": sorted(found)},
        )

    identifier, head = next(iter(found.items()))
    return identifier, head


def github_pull_request_for_merge_commit(
    payload: Any, *, merge_commit: str, target_branch: str
) -> Tuple[int, str]:
    """GitHub's answer to `pull_request_for_merge_commit`, under the same control.

    `payload` is the JSON list returned by
    `GET /repos/{owner}/{repo}/commits/{sha}/pulls`. That endpoint lists every
    pull request that merely *contains* the commit, open ones and ones aimed at
    other branches included, so it cannot be trusted as given. An entry counts
    only when all three hold:

      * it was merged (`merged_at` is set);
      * it was merged into `target_branch` (a `refs/heads/` prefix is ignored);
      * its `merge_commit_sha` is the commit being resolved, so a commit that is
        merely part of some pull request's history is not mistaken for the merge.

    No such entry fails closed with the same message as Azure Repos; two
    different pull requests are an ambiguity. Returns the pull request number and
    the head SHA at merge, the revision the approval must have been granted for.
    """
    wanted = _text(merge_commit).casefold()
    if not _COMMIT.fullmatch(wanted):
        raise EnvironmentApprovalError(
            "A merge commit SHA is required to resolve the approving pull request.",
            details={"merge_commit": _text(merge_commit)},
        )
    if not isinstance(payload, list):
        raise EnvironmentApprovalError(
            "A GitHub pull request lookup response must be a JSON list.",
        )
    branch = _branch_name(target_branch)
    if not branch:
        raise EnvironmentApprovalError(
            "A target branch is required to resolve the approving pull request.",
        )

    found: Dict[int, str] = {}
    for entry in payload:
        if not isinstance(entry, Mapping) or not entry.get("merged_at"):
            continue
        base = entry.get("base")
        if not isinstance(base, Mapping) or _branch_name(base.get("ref")) != branch:
            continue
        if _text(entry.get("merge_commit_sha")).casefold() != wanted:
            continue
        number = entry.get("number")
        if isinstance(number, bool) or not isinstance(number, int):
            continue
        head = entry.get("head")
        found[number] = _text(head.get("sha")).lower() if isinstance(head, Mapping) else ""

    if not found:
        raise EnvironmentApprovalError(
            NO_COMPLETED_PULL_REQUEST,
            details={"merge_commit": _text(merge_commit)},
        )
    if len(found) > 1:
        raise EnvironmentApprovalError(
            AMBIGUOUS_PULL_REQUEST,
            details={"merge_commit": _text(merge_commit), "pull_requests": sorted(found)},
        )

    number, head = next(iter(found.items()))
    return number, head


def resolve_pull_request(
    host: str, payload: Any, *, merge_commit: str, target_branch: str
) -> Tuple[int, str]:
    """Resolve a commit to its approving pull request on the named host.

    Azure DevOps stays the approval authority on both hosts; only the lookup
    differs. Both lookups bind the pull request to `target_branch`, so the same
    commit gets the same decision on either host. An unknown host fails closed rather than falling back to one.
    """
    if host == HOST_AZURE_REPOS:
        return pull_request_for_merge_commit(
            payload, merge_commit=merge_commit, target_branch=target_branch
        )
    if host == HOST_GITHUB:
        return github_pull_request_for_merge_commit(
            payload, merge_commit=merge_commit, target_branch=target_branch
        )
    raise EnvironmentApprovalError(
        "Unknown repository host for pull request resolution.",
        details={"host": _text(host), "hosts": list(HOSTS)},
    )


@dataclass(frozen=True)
class PromotionDecision:
    """Whether a build may publish the approval it found, and what it checked."""

    ok: bool
    reason: str
    checks: Dict[str, Any] = field(default_factory=dict)
    evidence: Dict[str, Any] | None = None

    def to_dict(self) -> Dict[str, Any]:
        payload: Dict[str, Any] = {"ok": self.ok, "reason": self.reason}
        if self.checks:
            payload["checks"] = dict(self.checks)
        if self.evidence is not None:
            payload["evidence"] = self.evidence
        return payload


def _check_confirmed(
    evidence: Mapping[str, Any],
    confirmed: Mapping[str, Any] | None,
    *,
    pull_request_id: int,
) -> Tuple[str, Dict[str, Any]]:
    """Compare what the evidence claims with what Azure DevOps answered.

    Returns a refusal reason, empty when everything agrees, and the checks to
    record either way.
    """
    approval = confirmed.get("approval") if isinstance(confirmed, Mapping) else None
    approvers = approval.get("approvers") if isinstance(approval, Mapping) else None
    if (
        not approvers
        or confirmed.get("source") != CONFIRMED_WITH_AZURE_DEVOPS
        or _text(approval.get("status")).lower() != APPROVAL_STATE_APPROVED
    ):
        return PROMOTION_APPROVAL_UNCONFIRMED, {
            "confirmed_with": "nothing: this build read no approval back from Azure DevOps"
        }

    recorded = evidence.get("azure_devops_approval")
    recorded = recorded if isinstance(recorded, Mapping) else {}
    approver = _text(evidence.get("approver"))
    claimed_and_confirmed = {
        "pull_request_id": (pull_request_id, confirmed.get("pull_request_id")),
        "run_id": (recorded.get("run_id"), confirmed.get("run_id")),
        "environment": (recorded.get("environment"), confirmed.get("environment")),
        "approval_id": (evidence.get("approval_id"), approval.get("approval_id")),
    }
    mismatched = {
        name: {"evidence": _text(claimed), "azure_devops": _text(actual)}
        for name, (claimed, actual) in claimed_and_confirmed.items()
        if not _text(actual) or _text(claimed).casefold() != _text(actual).casefold()
    }
    principals = [ApproverIdentity(**identity).principal for identity in approvers]
    if approver.casefold() not in {principal.casefold() for principal in principals}:
        mismatched["approver"] = {"evidence": approver, "azure_devops": ", ".join(principals)}
    if mismatched:
        return PROMOTION_APPROVAL_MISMATCH, {"mismatched": mismatched}

    # The evidence names its own author in `requested_by`, already compared with
    # the approver above. Azure DevOps's record of who the run was for is a
    # second answer to the same question, from a source the run cannot edit.
    if compare_identities(confirmed.get("requested_for"), approver).verdict == MATCH_SAME:
        return GATE_SELF_APPROVAL, {
            "separation_of_duties": "the approver is the person the approved run was for"
        }
    return "", {"confirmed_with": CONFIRMED_WITH_AZURE_DEVOPS}


def evaluate_promotion(
    evidence: Mapping[str, Any],
    *,
    combined_sha256: str,
    pull_request_id: int,
    last_merge_source_commit: str,
    approval_required: bool,
    confirmed_approval: Mapping[str, Any] | None = None,
) -> PromotionDecision:
    """Decide whether this build may publish under an approval granted elsewhere.

    `approval_required` and `confirmed_approval` are what this build established
    with Azure DevOps, and they are why a forged evidence file gets nowhere.
    `approval_required` has no default, so a caller that has not worked it out
    cannot get the permissive answer by leaving it out. `confirmed_approval`
    comes from `ado_deployments.confirm_approval`.

    Three bindings are enforced here and all three have to hold:

      1. the evidence names the pull request that produced this commit;
      2. it was granted against that pull request's final head commit;
      3. the fingerprint the *caller* recomputed from its own build equals the one
         the approval was granted for.

    The third is the content binding and it is the reason this function exists.
    `combined_sha256` must come from a fingerprint this build computed, never from
    the evidence -- reading it out of the evidence would compare the approval to
    itself and the gate would pass for any content at all.

    The commit and bundle hash handed to `validate_approval_evidence` are read
    back off the evidence, which makes those two of its checks tautological in
    this context. That is deliberate and stated rather than hidden: neither value
    can travel between builds, because a pull request build runs against an
    ephemeral merge ref and a rebuild of identical content produces different
    package bytes. Their intra-build meaning is unaffected -- the pull request
    build enforces both against its own build before the evidence is published.
    """
    if not isinstance(evidence, Mapping):
        return PromotionDecision(ok=False, reason=PROMOTION_EVIDENCE_UNUSABLE)

    expected_fingerprint = _require_sha256(combined_sha256, "combined_sha256")
    azure_devops = evidence.get("azure_devops")
    package = evidence.get("package")
    if not isinstance(azure_devops, Mapping) or not isinstance(package, Mapping):
        return PromotionDecision(
            ok=False,
            reason=PROMOTION_EVIDENCE_UNUSABLE,
            checks={"shape": "azure_devops and package sections are required"},
            evidence=dict(evidence),
        )

    checks: Dict[str, Any] = {}

    try:
        attested_pull_request = int(azure_devops.get("pull_request_id"))
    except (TypeError, ValueError):
        attested_pull_request = 0
    if attested_pull_request != int(pull_request_id):
        return PromotionDecision(
            ok=False,
            reason=PROMOTION_PULL_REQUEST_MISMATCH,
            checks={
                "pull_request": {
                    "attested": attested_pull_request,
                    "merged": int(pull_request_id),
                }
            },
            evidence=dict(evidence),
        )
    checks["pull_request"] = {"bound_to": int(pull_request_id)}

    attested_source = _text(azure_devops.get("source_commit_sha")).lower()
    expected_source = _text(last_merge_source_commit).lower()
    if not attested_source:
        return PromotionDecision(
            ok=False,
            reason=PROMOTION_SOURCE_COMMIT_MISSING,
            checks={"source_commit": "evidence records no source_commit_sha"},
            evidence=dict(evidence),
        )
    if not expected_source or attested_source != expected_source:
        # An approval granted for revision 1 of a pull request cannot be spent on
        # the revision 2 that actually merged.
        return PromotionDecision(
            ok=False,
            reason=PROMOTION_SOURCE_COMMIT_MISMATCH,
            checks={
                "source_commit": {"attested": attested_source, "merged": expected_source}
            },
            evidence=dict(evidence),
        )
    checks["source_commit"] = {"bound_to": expected_source}

    status = _text(evidence.get("status")).lower()
    if status == ATTESTATION_STATUS_NOT_REQUIRED:
        if approval_required:
            return PromotionDecision(
                ok=False,
                reason=PROMOTION_APPROVAL_REQUIRED,
                checks={
                    **checks,
                    "human_approval": "required: this build differs from what was last published",
                },
                evidence=dict(evidence),
            )
        fingerprint = package.get("publication_fingerprint")
        attested = (
            _text(fingerprint.get("combined_sha256")).lower()
            if isinstance(fingerprint, Mapping)
            else ""
        )
        if not attested:
            return PromotionDecision(
                ok=False,
                reason=PROMOTION_FINGERPRINT_MISSING,
                checks=checks,
                evidence=dict(evidence),
            )
        if attested != expected_fingerprint:
            return PromotionDecision(
                ok=False,
                reason=PROMOTION_FINGERPRINT_MISMATCH,
                checks={**checks, "publication_fingerprint": {"attested": attested}},
                evidence=dict(evidence),
            )
        checks["publication_fingerprint"] = {"bound_to": expected_fingerprint}
        checks["human_approval"] = "not_required_for_this_fingerprint"
        return PromotionDecision(
            ok=True,
            reason=PROMOTION_NOT_REQUIRED,
            checks=checks,
            evidence=dict(evidence),
        )

    gate = validate_approval_evidence(
        dict(evidence),
        commit_sha=_text(azure_devops.get("commit_sha")),
        bundle_hash_sha256=_text(package.get("bundle_hash_sha256")),
        publication_fingerprint_sha256=expected_fingerprint,
    )
    checks.update(gate.checks)
    if not gate.ok:
        return PromotionDecision(
            ok=False, reason=gate.reason, checks=checks, evidence=dict(evidence)
        )

    reason, confirmation = _check_confirmed(
        evidence, confirmed_approval, pull_request_id=int(pull_request_id)
    )
    checks.update(confirmation)
    if reason:
        return PromotionDecision(ok=False, reason=reason, checks=checks, evidence=dict(evidence))

    checks["publication_fingerprint"] = {"bound_to": expected_fingerprint}
    approval = evidence.get("azure_devops_approval")
    if isinstance(approval, Mapping):
        checks["approval_authority"] = _text(approval.get("authority"))
        checks["approval_id"] = _text(approval.get("approval_id"))
    return PromotionDecision(
        ok=True, reason=PROMOTION_APPROVED, checks=checks, evidence=dict(evidence)
    )


def load_json_document(path: Path) -> Any:
    """Read a JSON file of any shape; GitHub's pull request lookup returns a list.

    `utf-8-sig` because Windows PowerShell, which the agents run, starts the
    files it saves API responses to with a byte-order mark. `json` refuses one.
    """
    if not path.exists():
        raise EnvironmentApprovalError(
            f"Required file not found: {path}", details={"path": str(path)}
        )
    return json.loads(path.read_text(encoding="utf-8-sig"))


def load_json(path: Path) -> Dict[str, Any]:
    payload = load_json_document(path)
    if not isinstance(payload, dict):
        raise EnvironmentApprovalError(
            f"{path} must contain a JSON object.", details={"path": str(path)}
        )
    return payload


def write_json(payload: Mapping[str, Any], path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return path
