from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Sequence, Tuple

from .evidence import utc_now_iso


APPROVAL_EVIDENCE_VERSION = "1"
APPROVAL_STATUS_PENDING = "pending"
APPROVAL_STATUS_APPROVED = "approved"
APPROVAL_STATUS_REJECTED = "rejected"
TERMINAL_APPROVAL_STATUSES = frozenset({APPROVAL_STATUS_APPROVED, APPROVAL_STATUS_REJECTED})
APPROVAL_HISTORY_FILENAME = "approval_history.json"

DEFAULT_GOVERNANCE_PREFIXES: Tuple[str, ...] = (
    "docs/EAFoundations/Principles/",
    "docs/EAFoundations/Standards/",
    "docs/EAFoundations/Patterns/",
    "DocsStudio/EAFoundations/Principles/",
    "DocsStudio/EAFoundations/Standards/",
    "DocsStudio/EAFoundations/Patterns/",
)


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
class ApprovalGateResult:
    ok: bool
    reason: str
    evidence: Dict[str, Any] | None = None

    def to_dict(self) -> Dict[str, Any]:
        payload: Dict[str, Any] = {"ok": self.ok, "reason": self.reason}
        if self.evidence is not None:
            payload["evidence"] = self.evidence
        return payload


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
    governed_paths: Sequence[str],
    dry_run_evidence_path: str | None = None,
    package_dir: str | None = None,
    requested_by: str | None = None,
    approver_group: str | None = None,
    callback_token: str | None = None,
    revision: int = 1,
    supersedes_approval_id: str = "",
    prior_rejection_comments: str = "",
) -> Dict[str, Any]:
    commit = _require_non_empty(commit_sha, "commit_sha")
    bundle_hash = _require_sha256(bundle_hash_sha256, "bundle_hash_sha256")
    governed = sorted({normalize_repo_path(path) for path in governed_paths})
    if not governed:
        raise ValueError("governed_paths must include at least one governed content path.")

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
        },
        "governance_changes": {
            "approval_required": True,
            "changed_paths": governed,
        },
        "evidence": {
            "dry_run_path": dry_run_evidence_path or "",
        },
        "callback": {
            "token": callback_token or "",
        },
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

    decision = dict(request)
    decision["status"] = normalized_status
    decision["approval_id"] = _require_non_empty(approval_id, "approval_id")
    decision["decided_at"] = decided_at or utc_now_iso()
    decision["approver"] = _require_non_empty(approver, "approver")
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
) -> ApprovalGateResult:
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

    approval_id = str(evidence.get("approval_id", "")).strip()
    approver = str(evidence.get("approver", "")).strip()
    if not approval_id or not approver:
        return ApprovalGateResult(ok=False, reason="approval_metadata_missing", evidence=evidence)

    return ApprovalGateResult(ok=True, reason="approved", evidence=evidence)


def check_approval_gate(
    evidence_path: Path,
    *,
    commit_sha: str,
    bundle_hash_sha256: str,
) -> ApprovalGateResult:
    evidence = load_approval_evidence(evidence_path)
    return validate_approval_evidence(
        evidence,
        commit_sha=commit_sha,
        bundle_hash_sha256=bundle_hash_sha256,
    )


def write_approval_evidence(evidence: Dict[str, Any], output_path: Path) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(evidence, indent=2), encoding="utf-8")
    return output_path
