"""Pipeline-facing commands for Azure DevOps Environment approvals.

Split from `approval_cli` for the same reason `ado_approval` is split from
`approval`: these commands are about one CI system's approval mechanism, while
the gate they feed is about governance and knows nothing about Azure DevOps.

Every command takes files rather than URLs. The HTTP calls live in the PowerShell
steps that already hold the job's access token, so everything decided here is a
pure function of JSON on disk and can be tested without a network or a pipeline.

Exit codes follow `approval_cli`:

    0  the command succeeded, or the gate passed
    1  the gate refused
    2  the inputs were unusable
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List

from .ado_approval import (
    build_environment_decision,
    build_not_required_attestation,
    evaluate_promotion,
    find_stage_approval_id,
    load_json,
    load_json_document,
    parse_environment_approval,
    resolve_pull_request,
    unwrap_approval_request,
    write_json,
)
from .approval import record_approval_decision
from .errors import PublishError
from .platform import HOST_AZURE_REPOS, HOST_GITHUB, HOSTS
from .fingerprint import load_publication_fingerprint


def _emit(payload: Dict[str, Any], *, as_json: bool) -> int:
    if as_json:
        print(json.dumps(payload, indent=2))
    else:
        for key, value in payload.items():
            print(f"{key}={value if isinstance(value, (str, int, float)) else json.dumps(value)}")
    return 0


def _cmd_approval_id(args: argparse.Namespace) -> int:
    approval_id = find_stage_approval_id(
        load_json(args.timeline), stage_identifier=args.stage
    )
    return _emit({"approval_id": approval_id, "stage": args.stage}, as_json=args.json)


def _cmd_record_approval(args: argparse.Namespace) -> int:
    approval_id = args.approval_id or find_stage_approval_id(
        load_json(args.timeline), stage_identifier=args.stage
    )
    approval = parse_environment_approval(
        load_json(args.approvals), approval_id=approval_id
    )
    decision = build_environment_decision(
        load_json(args.request),
        approval=approval,
        environment=args.environment,
        run_id=args.run_id,
        run_url=args.run_url,
        source_commit_sha=args.source_commit,
    )
    write_json(decision, args.output)

    payload: Dict[str, Any] = {
        "ok": True,
        "status": decision["status"],
        "approval_id": approval.approval_id,
        "approver": decision["approver"],
        "approver_count": len(approval.approvers),
        "output": str(args.output),
    }
    if args.history_dir is not None:
        recorded = record_approval_decision(
            decision,
            evidence_path=args.output.resolve(),
            history_dir=args.history_dir.resolve(),
        )
        payload["history_path"] = recorded.get("history_path", "")
        payload["revision"] = recorded.get("revision", 1)
    return _emit(payload, as_json=args.json)


def _cmd_attest_no_approval(args: argparse.Namespace) -> int:
    fingerprint = load_publication_fingerprint(args.head_fingerprint)
    attestation = build_not_required_attestation(
        publication_fingerprint=fingerprint.to_dict(),
        pull_request_id=args.pull_request_id,
        commit_sha=args.commit_sha,
        source_commit_sha=args.source_commit,
        reasons=args.reason,
        run_id=args.run_id,
        run_url=args.run_url,
    )
    write_json(attestation, args.output)
    return _emit(
        {
            "ok": True,
            "status": attestation["status"],
            "combined_sha256": fingerprint.combined_sha256,
            "output": str(args.output),
        },
        as_json=args.json,
    )


def _cmd_resolve_pull_request(args: argparse.Namespace) -> int:
    if args.provider == HOST_GITHUB and not args.target_branch.strip():
        raise ValueError("resolve-pull-request on github needs --target-branch.")
    pull_request_id, source_commit = resolve_pull_request(
        args.provider,
        load_json_document(args.query),
        merge_commit=args.merge_commit,
        target_branch=args.target_branch,
    )
    return _emit(
        {
            "pull_request_id": pull_request_id,
            "last_merge_source_commit": source_commit,
        },
        as_json=args.json,
    )


def _cmd_evaluate_promotion(args: argparse.Namespace) -> int:
    fingerprint = load_publication_fingerprint(args.head_fingerprint)
    decision = evaluate_promotion(
        load_json(args.evidence),
        combined_sha256=fingerprint.combined_sha256,
        pull_request_id=args.pull_request_id,
        last_merge_source_commit=args.last_merge_source_commit,
    )
    payload = decision.to_dict()
    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        print(f"ok={payload['ok']}")
        print(f"reason={payload['reason']}")
        for name, outcome in (payload.get("checks") or {}).items():
            rendered = outcome if isinstance(outcome, str) else json.dumps(outcome)
            print(f"check.{name}={rendered}")
    return 0 if decision.ok else 1


def _cmd_show_request(args: argparse.Namespace) -> int:
    """Print the fields a pipeline step needs from a pending approval request."""
    request = unwrap_approval_request(load_json(args.request))
    package = request.get("package") or {}
    fingerprint = package.get("publication_fingerprint") or {}
    azure_devops = request.get("azure_devops") or {}
    return _emit(
        {
            "bundle_hash_sha256": str(package.get("bundle_hash_sha256", "")),
            "combined_sha256": str(fingerprint.get("combined_sha256", "")),
            "commit_sha": str(azure_devops.get("commit_sha", "")),
            "pull_request_id": azure_devops.get("pull_request_id", 0),
            "requested_by": str(request.get("requested_by", "")),
        },
        as_json=args.json,
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Consume an Azure DevOps Environment approval as governance evidence"
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    approval_id = subparsers.add_parser(
        "approval-id",
        help="Find the approval that gated one stage, from a build timeline",
    )
    approval_id.add_argument("--timeline", type=Path, required=True)
    approval_id.add_argument("--stage", required=True)
    approval_id.add_argument("--json", action="store_true", help="Emit structured JSON")
    approval_id.set_defaults(func=_cmd_approval_id)

    record = subparsers.add_parser(
        "record-approval",
        help="Amend a pending request into a decision using the Azure DevOps approval",
    )
    record.add_argument("--timeline", type=Path)
    record.add_argument("--approvals", type=Path, required=True)
    record.add_argument("--approval-id", default="")
    record.add_argument("--stage", default="")
    record.add_argument("--request", type=Path, required=True)
    record.add_argument("--environment", required=True)
    record.add_argument("--run-id", default="")
    record.add_argument("--run-url", default="")
    record.add_argument(
        "--source-commit",
        default="",
        help="System.PullRequest.SourceCommitId, bound so a later revision cannot reuse this approval.",
    )
    record.add_argument("--history-dir", type=Path)
    record.add_argument("--output", type=Path, required=True)
    record.add_argument("--json", action="store_true", help="Emit structured JSON")
    record.set_defaults(func=_cmd_record_approval)

    attest = subparsers.add_parser(
        "attest-no-approval",
        help="Record that a build needed no approval, and for which fingerprint",
    )
    attest.add_argument("--head-fingerprint", type=Path, required=True)
    attest.add_argument("--pull-request-id", type=int, required=True)
    attest.add_argument("--commit-sha", required=True)
    attest.add_argument("--source-commit", required=True)
    attest.add_argument("--reason", action="append", default=[])
    attest.add_argument("--run-id", default="")
    attest.add_argument("--run-url", default="")
    attest.add_argument("--output", type=Path, required=True)
    attest.add_argument("--json", action="store_true", help="Emit structured JSON")
    attest.set_defaults(func=_cmd_attest_no_approval)

    resolve = subparsers.add_parser(
        "resolve-pull-request",
        help="Resolve a commit back to the pull request that produced it",
    )
    resolve.add_argument("--query", type=Path, required=True)
    resolve.add_argument("--merge-commit", required=True)
    resolve.add_argument(
        "--provider",
        choices=HOSTS,
        default=HOST_AZURE_REPOS,
        help="Which host produced --query (default: azure_repos)",
    )
    resolve.add_argument(
        "--target-branch",
        default="",
        help="Branch the pull request merged into; required for github",
    )
    resolve.add_argument("--json", action="store_true", help="Emit structured JSON")
    resolve.set_defaults(func=_cmd_resolve_pull_request)

    promote = subparsers.add_parser(
        "evaluate-promotion",
        help="Decide whether this build may publish under an approval granted on a pull request",
    )
    promote.add_argument("--evidence", type=Path, required=True)
    promote.add_argument(
        "--head-fingerprint",
        type=Path,
        required=True,
        help=(
            "Fingerprint recomputed by THIS build. Never pass a fingerprint read out of "
            "the evidence: the point of the check is to compare the approval against "
            "content it did not describe."
        ),
    )
    promote.add_argument("--pull-request-id", type=int, required=True)
    promote.add_argument("--last-merge-source-commit", required=True)
    promote.add_argument("--json", action="store_true", help="Emit structured JSON")
    promote.set_defaults(func=_cmd_evaluate_promotion)

    show = subparsers.add_parser(
        "show-request", help="Print the bindings recorded on a pending approval request"
    )
    show.add_argument("--request", type=Path, required=True)
    show.add_argument("--json", action="store_true", help="Emit structured JSON")
    show.set_defaults(func=_cmd_show_request)

    return parser


def main(argv: List[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if getattr(args, "func", None) is _cmd_record_approval:
        if not args.approval_id and not (args.timeline and args.stage):
            parser.error("record-approval needs --approval-id, or --timeline with --stage.")
    try:
        return args.func(args)
    except PublishError as exc:
        # Covers EnvironmentApprovalError and SeparationOfDutiesError alike: both
        # carry a stable code, and both mean stop rather than retry.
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
