from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List

from .approval import (
    build_approval_request,
    check_approval_gate,
    detect_governance_changes,
    write_approval_evidence,
)
from .manifest import MANIFEST_NAME, load_package_manifest


def _read_paths_file(path: Path) -> List[str]:
    if not path.exists():
        raise FileNotFoundError(f"Changed paths file not found: {path}")
    return [line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _emit(payload: Dict[str, Any], *, as_json: bool) -> int:
    if as_json:
        print(json.dumps(payload, indent=2))
    else:
        for key, value in payload.items():
            print(f"{key}={value}")
    return 0


def _cmd_detect(args: argparse.Namespace) -> int:
    changed_paths = _read_paths_file(args.paths_file)
    detection = detect_governance_changes(changed_paths)
    payload = detection.to_dict()
    if args.output:
        write_approval_evidence(payload, args.output)
    return _emit(payload, as_json=args.json)


def _cmd_build_request(args: argparse.Namespace) -> int:
    changed_paths = _read_paths_file(args.paths_file)
    detection = detect_governance_changes(changed_paths)
    if not detection.approval_required:
        payload = {
            "approval_required": False,
            "reason": "no_governance_changes",
            "governed_paths": [],
        }
        return _emit(payload, as_json=args.json)

    package_dir = args.package_dir.resolve()
    manifest = load_package_manifest(package_dir)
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
        dry_run_evidence_path=str(args.dry_run_evidence) if args.dry_run_evidence else "",
        package_dir=str(package_dir),
        requested_by=args.requested_by or "",
        approver_group=args.approver_group or "",
        callback_token=args.callback_token or "",
    )
    if args.output:
        write_approval_evidence(request, args.output)
    payload = {"approval_required": True, "request": request}
    return _emit(payload, as_json=args.json)


def _cmd_check_gate(args: argparse.Namespace) -> int:
    result = check_approval_gate(
        args.evidence.resolve(),
        commit_sha=args.commit_sha,
        bundle_hash_sha256=args.bundle_hash_sha256,
    )
    payload = result.to_dict()
    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        print(f"ok={payload['ok']}")
        print(f"reason={payload['reason']}")
    return 0 if result.ok else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Docs Studio governance approval helpers")
    subparsers = parser.add_subparsers(dest="command", required=True)

    detect = subparsers.add_parser("detect", help="Detect governed content changes")
    detect.add_argument("--paths-file", type=Path, required=True)
    detect.add_argument("--output", type=Path)
    detect.add_argument("--json", action="store_true", help="Emit structured JSON")
    detect.set_defaults(func=_cmd_detect)

    build_request = subparsers.add_parser("build-request", help="Build a Teams approval request payload")
    build_request.add_argument("--paths-file", type=Path, required=True)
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
    build_request.add_argument("--output", type=Path)
    build_request.add_argument("--json", action="store_true", help="Emit structured JSON")
    build_request.set_defaults(func=_cmd_build_request)

    check_gate = subparsers.add_parser("check-gate", help="Validate approval evidence against commit and package hash")
    check_gate.add_argument("--evidence", type=Path, required=True)
    check_gate.add_argument("--commit-sha", required=True)
    check_gate.add_argument("--bundle-hash-sha256", required=True)
    check_gate.add_argument("--json", action="store_true", help="Emit structured JSON")
    check_gate.set_defaults(func=_cmd_check_gate)

    return parser


def main(argv: List[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (FileNotFoundError, ValueError) as exc:
        payload = {"ok": False, "error": exc.__class__.__name__, "message": str(exc)}
        if args.json:
            print(json.dumps(payload, indent=2), file=sys.stderr)
        else:
            print(str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
