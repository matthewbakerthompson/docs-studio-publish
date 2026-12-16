from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Tuple

from .approval import (
    AUTHORITY_CONFIGURED_LIST,
    DEFAULT_GOVERNANCE_PREFIXES,
    GroupAuthorization,
    approval_evidence_path,
    approval_history_path,
    build_approval_request,
    check_approval_gate,
    detect_governance_changes,
    detect_publication_changes,
    load_approval_evidence,
    next_revision_context,
    record_approval_decision,
    write_approval_evidence,
)
from .errors import ApprovalAuthorizationError, PublishError
from .fingerprint import (
    DEFAULT_PRESENTATION_PATHS,
    PublicationFingerprint,
    compute_publication_fingerprint,
    load_publication_fingerprint,
    write_publication_fingerprint,
)
from .governance_repo import EXPORT_TEMPLATE_FILES, TOOLCHAIN_ROOT, find_governance_root, load_manifest
from .manifest import load_package_manifest
from .model import load_model


def _read_paths_file(path: Path) -> List[str]:
    if not path.exists():
        raise FileNotFoundError(f"Changed paths file not found: {path}")
    # utf-8-sig: Windows PowerShell writes this file and starts it with a
    # byte-order mark. Read as plain UTF-8 the mark sticks to the first path, which
    # then matches no governed folder, and a pull request that changes only that
    # file looks as if it needs no approval.
    text = path.read_text(encoding="utf-8-sig")
    return [line.strip() for line in text.splitlines() if line.strip()]


def _optional_fingerprint(path: Path | None) -> PublicationFingerprint | None:
    """Load a fingerprint, treating an absent file as an unavailable baseline.

    The caller decides what that means. Detection fails safe by requiring
    approval, so a missing baseline never silently permits a publish.
    """
    if path is None or not path.exists():
        return None
    return load_publication_fingerprint(path)


def _emit(payload: Dict[str, Any], *, as_json: bool) -> int:
    if as_json:
        print(json.dumps(payload, indent=2))
    else:
        for key, value in payload.items():
            print(f"{key}={value}")
    return 0


def _presentation_inputs(args: argparse.Namespace) -> Dict[str, Any]:
    """Where the render inputs are, for a fingerprint.

    Without --governance-root, everything is under --repo-root, as before.
    With it, the toolchain's pins (the export toolchain declaration and the
    diagram renderer's lockfile) are read from the toolchain's checkout, and
    the branded templates from the governance repository when it names its
    own -- in which case the toolchain's default templates are not inputs.
    """
    if getattr(args, "governance_root", None) is None:
        return {"repo_root": args.repo_root.resolve()}
    manifest = load_manifest(find_governance_root(args.governance_root))
    toolchain_root = (args.repo_root or TOOLCHAIN_ROOT).resolve()
    templates_rel = manifest.rel("export_templates")
    governance_paths: Tuple[str, ...] = ()
    paths: Tuple[str, ...] = DEFAULT_PRESENTATION_PATHS
    if templates_rel:
        governance_paths = tuple(f"{templates_rel}/{name}" for _, name in EXPORT_TEMPLATE_FILES)
        defaults = {f"docs/single_source/export_templates/{name}" for _, name in EXPORT_TEMPLATE_FILES}
        paths = tuple(p for p in DEFAULT_PRESENTATION_PATHS if p not in defaults)
    return {
        "repo_root": toolchain_root,
        "presentation_paths": paths,
        "governance_root": manifest.root,
        "governance_presentation_paths": governance_paths,
    }


def _governed_prefixes(args: argparse.Namespace) -> Tuple[str, ...]:
    root = getattr(args, "governance_root", None)
    if root is None:
        return DEFAULT_GOVERNANCE_PREFIXES
    return load_manifest(find_governance_root(root)).governed_prefixes()


def _cmd_fingerprint(args: argparse.Namespace) -> int:
    fingerprint = compute_publication_fingerprint(
        model=load_model(args.model),
        package_dir=args.package_dir.resolve() if args.package_dir else None,
        **_presentation_inputs(args),
    )
    if args.output:
        write_publication_fingerprint(fingerprint, args.output)
    return _emit(fingerprint.to_dict(), as_json=args.json)


def _cmd_detect(args: argparse.Namespace) -> int:
    changed_paths = _read_paths_file(args.paths_file)

    # Path-only detection remains the fallback so the command still works before
    # a fingerprint exists, but it cannot see a change that rewrites content
    # without touching a governed path.
    prefixes = _governed_prefixes(args)
    if args.head_fingerprint is None:
        detection = detect_governance_changes(changed_paths, prefixes=prefixes)
        payload = detection.to_dict()
    else:
        payload = detect_publication_changes(
            head=load_publication_fingerprint(args.head_fingerprint),
            baseline=_optional_fingerprint(args.baseline_fingerprint),
            changed_paths=changed_paths,
            prefixes=prefixes,
        ).to_dict()

    if args.output:
        write_approval_evidence(payload, args.output)
    return _emit(payload, as_json=args.json)


def _revision_inputs(args: argparse.Namespace, pull_request_id: int) -> Dict[str, Any]:
    if args.history_dir is None:
        return {
            "revision": args.revision,
            "supersedes_approval_id": args.supersedes_approval_id or "",
            "prior_rejection_comments": "",
        }

    history_path = approval_history_path(base_dir=args.history_dir.resolve(), pull_request_id=pull_request_id)
    context = next_revision_context(history_path, pull_request_id=pull_request_id)
    if args.revision != 1:
        context["revision"] = args.revision
    if args.supersedes_approval_id:
        context["supersedes_approval_id"] = args.supersedes_approval_id
    return context


def _break_glass_input(path: Path | None) -> Dict[str, Any] | None:
    """Read an authored break-glass block from a file.

    A file rather than command-line flags on purpose. A waiver has to carry a
    written justification, a ticket, an independent authorizer, and an expiry;
    that is a reviewable document, not something to assemble inline in a pipeline
    step where it would end up in shell history and in a build log.
    """
    if path is None:
        return None
    if not path.exists():
        raise FileNotFoundError(f"Break-glass declaration not found: {path}")
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("A break-glass declaration must be a JSON object.")
    return payload


def _cmd_build_request(args: argparse.Namespace) -> int:
    changed_paths = _read_paths_file(args.paths_file)

    head_fingerprint = _optional_fingerprint(args.head_fingerprint)
    prefixes = _governed_prefixes(args)
    if head_fingerprint is None:
        detection = detect_governance_changes(changed_paths, prefixes=prefixes)
        reasons: List[str] = []
        fingerprint_payload: Dict[str, Any] = {}
    else:
        publication = detect_publication_changes(
            head=head_fingerprint,
            baseline=_optional_fingerprint(args.baseline_fingerprint),
            changed_paths=changed_paths,
            prefixes=prefixes,
        )
        detection = publication
        reasons = list(publication.reasons)
        fingerprint_payload = publication.head_fingerprint

    if not detection.approval_required:
        payload = {
            "approval_required": False,
            "reason": "no_publication_changes",
            "governed_paths": [],
        }
        return _emit(payload, as_json=args.json)

    package_dir = args.package_dir.resolve()
    manifest = load_package_manifest(package_dir)
    revision_inputs = _revision_inputs(args, args.pull_request_id)
    request = build_approval_request(
        organization=args.organization,
        project=args.project,
        repository_id=args.repository_id,
        pull_request_id=args.pull_request_id,
        pull_request_url=args.pull_request_url,
        source_branch=args.source_branch,
        commit_sha=args.commit_sha,
        bundle_hash_sha256=manifest["bundle_hash_sha256"],
        governed_paths=detection.governed_paths,
        approval_reasons=reasons,
        publication_fingerprint=fingerprint_payload,
        dry_run_evidence_path=str(args.dry_run_evidence) if args.dry_run_evidence else "",
        package_dir=str(package_dir),
        requested_by=args.requested_by or "",
        approver_group=args.approver_group or "",
        callback_token=args.callback_token or "",
        revision=revision_inputs["revision"],
        supersedes_approval_id=revision_inputs["supersedes_approval_id"],
        prior_rejection_comments=revision_inputs["prior_rejection_comments"],
        break_glass=_break_glass_input(args.break_glass_file),
    )

    evidence_output_path = None
    if args.history_dir is not None:
        evidence_output_path = approval_evidence_path(
            base_dir=args.history_dir.resolve(),
            pull_request_id=args.pull_request_id,
            commit_sha=args.commit_sha,
        )
        write_approval_evidence(request, evidence_output_path)

    payload = {
        "approval_required": True,
        "request": request,
        "evidence_path": str(evidence_output_path) if evidence_output_path is not None else "",
    }
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return _emit(payload, as_json=args.json)


def _group_authorization(args: argparse.Namespace) -> GroupAuthorization | None:
    """Build the authorization the verifier is asserting, or none at all.

    Members without a group is a misconfiguration, not a lenient default: the
    operator clearly intended to authorize against something, and guessing which
    group would put an unverified claim into the evidence.
    """
    members = list(args.approver_group_member or ())
    group = (args.approver_group or "").strip()
    if not group:
        if members:
            raise ApprovalAuthorizationError(
                "--approver-group-member was supplied without --approver-group, so there is "
                "no group for the membership to authorize against.",
                details={"member_count": len(members)},
            )
        return None
    return GroupAuthorization.from_members(
        group=group, members=members, resolved_by=args.approver_group_resolved_by
    )


def _cmd_check_gate(args: argparse.Namespace) -> int:
    result = check_approval_gate(
        args.evidence.resolve(),
        commit_sha=args.commit_sha,
        bundle_hash_sha256=args.bundle_hash_sha256,
        publication_fingerprint_sha256=args.publication_fingerprint_sha256,
        authorization=_group_authorization(args),
        allow_break_glass=args.allow_break_glass,
    )
    payload = result.to_dict()
    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        print(f"ok={payload['ok']}")
        print(f"reason={payload['reason']}")
        for name, outcome in (payload.get("checks") or {}).items():
            print(f"check.{name}={json.dumps(outcome) if not isinstance(outcome, str) else outcome}")
    return 0 if result.ok else 1


def _cmd_evidence_path(args: argparse.Namespace) -> int:
    path = approval_evidence_path(
        base_dir=args.history_dir.resolve(),
        pull_request_id=args.pull_request_id,
        commit_sha=args.commit_sha,
    )
    payload = {
        "evidence_path": str(path),
        "filename": path.name,
    }
    return _emit(payload, as_json=args.json)


def _cmd_record_decision(args: argparse.Namespace) -> int:
    decision = load_approval_evidence(args.evidence.resolve())
    evidence_path = args.evidence.resolve()
    history_dir = args.history_dir.resolve() if args.history_dir is not None else None
    payload = record_approval_decision(decision, evidence_path=evidence_path, history_dir=history_dir)
    return _emit(payload, as_json=args.json)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Docs Studio governance approval helpers")
    subparsers = parser.add_subparsers(dest="command", required=True)

    fingerprint = subparsers.add_parser(
        "fingerprint",
        help="Compute the reproducible publication fingerprint for a built model",
    )
    fingerprint.add_argument("--model", type=Path, required=True)
    fingerprint.add_argument(
        "--repo-root",
        type=Path,
        default=None,
        help=(
            "Checkout holding the render inputs. Default: the working directory, or, "
            "with --governance-root, this toolchain's checkout (its pins and default templates)."
        ),
    )
    fingerprint.add_argument(
        "--governance-root",
        type=Path,
        default=None,
        help="Governance repository whose branded export templates are render inputs.",
    )
    fingerprint.add_argument(
        "--package-dir",
        type=Path,
        help="Built package. Adds rendered-output coverage to the fingerprint.",
    )
    fingerprint.add_argument("--output", type=Path)
    fingerprint.add_argument("--json", action="store_true", help="Emit structured JSON")
    fingerprint.set_defaults(func=_cmd_fingerprint)

    detect = subparsers.add_parser(
        "detect",
        help="Detect whether a build changes published output or governed paths",
    )
    detect.add_argument("--paths-file", type=Path, required=True)
    detect.add_argument(
        "--governance-root",
        type=Path,
        default=None,
        help="Governance repository whose governance.yaml says which folders are governed.",
    )
    detect.add_argument(
        "--head-fingerprint",
        type=Path,
        help="Fingerprint of this build. Enables output-driven detection.",
    )
    detect.add_argument(
        "--baseline-fingerprint",
        type=Path,
        help="Fingerprint of the target branch. A missing file requires approval.",
    )
    detect.add_argument("--output", type=Path)
    detect.add_argument("--json", action="store_true", help="Emit structured JSON")
    detect.set_defaults(func=_cmd_detect)

    build_request = subparsers.add_parser("build-request", help="Build a Teams approval request payload")
    build_request.add_argument("--paths-file", type=Path, required=True)
    build_request.add_argument(
        "--governance-root",
        type=Path,
        default=None,
        help="Governance repository whose governance.yaml says which folders are governed.",
    )
    build_request.add_argument("--head-fingerprint", type=Path)
    build_request.add_argument("--baseline-fingerprint", type=Path)
    build_request.add_argument("--package-dir", type=Path, required=True)
    build_request.add_argument("--organization", required=True)
    build_request.add_argument("--project", required=True)
    build_request.add_argument("--repository-id", required=True)
    build_request.add_argument("--pull-request-id", type=int, required=True)
    build_request.add_argument("--pull-request-url", required=True)
    build_request.add_argument("--source-branch", required=True)
    build_request.add_argument("--commit-sha", required=True)
    build_request.add_argument("--dry-run-evidence", type=Path)
    build_request.add_argument("--requested-by", default="")
    build_request.add_argument("--approver-group", default="")
    build_request.add_argument("--callback-token", default="")
    build_request.add_argument("--history-dir", type=Path, help="Directory for per-PR approval evidence and history")
    build_request.add_argument(
        "--break-glass-file",
        type=Path,
        help=(
            "JSON declaration of a break-glass waiver of the author-versus-approver "
            "check: invoked, justification, ticket, authorized_by, expires_at."
        ),
    )
    build_request.add_argument("--revision", type=int, default=1)
    build_request.add_argument("--supersedes-approval-id", default="")
    build_request.add_argument("--output", type=Path)
    build_request.add_argument("--json", action="store_true", help="Emit structured JSON")
    build_request.set_defaults(func=_cmd_build_request)

    check_gate = subparsers.add_parser("check-gate", help="Validate approval evidence against commit and package hash")
    check_gate.add_argument("--evidence", type=Path, required=True)
    check_gate.add_argument("--commit-sha", required=True)
    check_gate.add_argument("--bundle-hash-sha256", required=True)
    check_gate.add_argument(
        "--publication-fingerprint-sha256",
        help="Verify the approval was granted for this exact publication fingerprint.",
    )
    check_gate.add_argument(
        "--approver-group",
        default="",
        help=(
            "Group that holds approval authority. Supplying it turns on group "
            "authorization: the evidence must name this group and the approver must "
            "resolve to one of the --approver-group-member values."
        ),
    )
    check_gate.add_argument(
        "--approver-group-member",
        action="append",
        default=[],
        help=(
            "One resolved member of the authorizing group; repeatable. Supply UPNs or "
            "object IDs. Omitting them while naming a group fails the gate rather than "
            "passing, because an unresolved group is an unverified authorization."
        ),
    )
    check_gate.add_argument(
        "--approver-group-resolved-by",
        default=AUTHORITY_CONFIGURED_LIST,
        help="Which layer attested to the membership; recorded in the gate result.",
    )
    check_gate.add_argument(
        "--allow-break-glass",
        action="store_true",
        help=(
            "Permit a break-glass waiver of the author-versus-approver check. The "
            "evidence must also declare a complete, unexpired, independently "
            "authorized break_glass block; this flag alone waives nothing."
        ),
    )
    check_gate.add_argument("--json", action="store_true", help="Emit structured JSON")
    check_gate.set_defaults(func=_cmd_check_gate)

    evidence_path_cmd = subparsers.add_parser("evidence-path", help="Resolve the evidence file path for a PR commit")
    evidence_path_cmd.add_argument("--history-dir", type=Path, required=True)
    evidence_path_cmd.add_argument("--pull-request-id", type=int, required=True)
    evidence_path_cmd.add_argument("--commit-sha", required=True)
    evidence_path_cmd.add_argument("--json", action="store_true", help="Emit structured JSON")
    evidence_path_cmd.set_defaults(func=_cmd_evidence_path)

    record_decision = subparsers.add_parser(
        "record-decision",
        help="Persist a terminal approval decision and append it to PR approval history",
    )
    record_decision.add_argument("--evidence", type=Path, required=True)
    record_decision.add_argument("--history-dir", type=Path)
    record_decision.add_argument("--json", action="store_true", help="Emit structured JSON")
    record_decision.set_defaults(func=_cmd_record_decision)

    return parser


def main(argv: List[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except PublishError as exc:
        # Carries a stable code, so a pipeline can distinguish "the gate refused"
        # (exit 1) from "the gate was handed unusable authorization inputs" (exit 2).
        payload = {"ok": False, **exc.to_dict()}
        if getattr(args, "json", False):
            print(json.dumps(payload, indent=2), file=sys.stderr)
        else:
            print(f"{exc.code}: {exc.message}", file=sys.stderr)
        return 2
    except (FileNotFoundError, ValueError) as exc:
        payload = {"ok": False, "error": exc.__class__.__name__, "message": str(exc)}
        if getattr(args, "json", False):
            print(json.dumps(payload, indent=2), file=sys.stderr)
        else:
            print(str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
