from __future__ import annotations

import argparse
import json
import sys
from dataclasses import replace
from pathlib import Path
from typing import Any, Dict, Sequence

from .builder import build_publish_package
from .config import PublishConfig, load_publish_config
from .errors import PublishError
from .evidence import build_evidence, write_evidence
from .manifest import validate_package
from .sharepoint import dry_run_publish_package, publish_package


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    try:
        result = args.handler(args)
    except PublishError as exc:
        print(json.dumps({"ok": False, "error": exc.to_dict()}), file=sys.stderr)
        return 1

    _print_result(result, json_output=args.json)
    if "exit_code" in result:
        return int(result["exit_code"])
    return 0 if result.get("ok", False) else 1


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Build, validate, dry-run, and publish Docs Studio packages.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    build = subparsers.add_parser("build", help="Build the Docs Studio publish package.")
    build.add_argument("--config", required=True, type=Path)
    build.add_argument("--timeout", default=300, type=int)
    build.add_argument("--json", action="store_true")
    build.set_defaults(handler=_handle_build)

    validate = subparsers.add_parser("validate", help="Validate a Docs Studio publish package.")
    validate.add_argument("--package-dir", required=True, type=Path)
    validate.add_argument("--evidence", type=Path)
    validate.add_argument("--json", action="store_true")
    validate.set_defaults(handler=_handle_validate)

    dry_run = subparsers.add_parser("dry-run", help="Validate and preview a SharePoint publish.")
    dry_run.add_argument("--config", required=True, type=Path)
    dry_run.add_argument("--package-dir", required=True, type=Path)
    dry_run.add_argument("--remote-folder", default="", help="Override the config remote folder.")
    dry_run.add_argument("--evidence", type=Path)
    dry_run.add_argument("--json", action="store_true")
    dry_run.set_defaults(handler=_handle_dry_run)

    publish = subparsers.add_parser("publish", help="Publish a package to SharePoint.")
    publish.add_argument("--config", required=True, type=Path)
    publish.add_argument("--package-dir", required=True, type=Path)
    publish.add_argument("--remote-folder", default="", help="Override the config remote folder.")
    publish.add_argument("--evidence", type=Path)
    publish.add_argument("--json", action="store_true")
    publish.set_defaults(handler=_handle_publish)

    return parser


def _handle_build(args: argparse.Namespace) -> Dict[str, Any]:
    return build_publish_package(
        repo_root=Path.cwd(),
        config_path=Path(args.config),
        timeout=args.timeout,
    ).to_dict()


def _handle_validate(args: argparse.Namespace) -> Dict[str, Any]:
    package = validate_package(args.package_dir)
    files = package.files
    errors: list[Dict[str, Any]] = []
    result = {
        "ok": True,
        "dry_run": False,
        "file_count": len(files),
        "package": package.to_dict(),
        "target": {},
        "files": files,
        "errors": errors,
    }
    if args.evidence is not None:
        write_evidence(
            build_evidence(
                mode="validate",
                status="ok",
                package=result["package"],
                target=result["target"],
                files=files,
                errors=errors,
            ),
            args.evidence,
        )
    return result


def _handle_dry_run(args: argparse.Namespace) -> Dict[str, Any]:
    config = _load_config_with_overrides(args)
    evidence_path = args.evidence or args.package_dir / "publish_evidence" / "dry_run.json"
    return dry_run_publish_package(
        package_dir=args.package_dir,
        config=config,
        evidence_path=evidence_path,
    )


def _handle_publish(args: argparse.Namespace) -> Dict[str, Any]:
    config = _load_config_with_overrides(args)
    evidence_path = args.evidence or args.package_dir / "publish_evidence" / "publish.json"
    return publish_package(
        package_dir=args.package_dir,
        config=config,
        http_client=_requests_client(),
        evidence_path=evidence_path,
    )


def _load_config_with_overrides(args: argparse.Namespace) -> PublishConfig:
    config = load_publish_config(args.config)
    if args.remote_folder:
        return replace(config, remote_folder=args.remote_folder)
    return config


def _requests_client() -> Any:
    try:
        import requests
    except ImportError as exc:
        raise PublishError(
            "The optional 'requests' dependency is required for live publish.",
            details={"dependency": "requests"},
        ) from exc

    return requests.Session()


def _print_result(result: Dict[str, Any], *, json_output: bool) -> None:
    if json_output:
        print(json.dumps(result, indent=2))
        return

    if "exit_code" in result:
        stdout = result.get("stdout") or ""
        stderr = result.get("stderr") or ""
        if stdout:
            print(stdout, end="")
        if stderr:
            print(stderr, end="", file=sys.stderr)
        if not stdout and not stderr:
            print("Build completed.")
        return

    action = "Dry run" if result.get("dry_run") else "Operation"
    if result.get("package") and not result.get("target"):
        action = "Validation"
    status = "ok" if result.get("ok") else "failed"
    print(f"{action} {status}: {result.get('file_count', 0)} file(s).")


if __name__ == "__main__":
    raise SystemExit(main())
