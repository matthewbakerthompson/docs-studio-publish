from __future__ import annotations

import argparse
import json
import sys
from dataclasses import replace
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple

from .builder import build_publish_package
from .config import PublishConfig, load_publish_config
from .errors import PublishError
from .evidence import build_evidence, write_evidence
from .manifest import validate_package
from .model import load_model
from .lifecycle import GovernancePolicy
from .quality import (
    entity_adoption_gaps,
    evaluate_model_quality,
    render_entity_adoption_gaps,
)
from .sharepoint import dry_run_publish_package, publish_package
from .tenant_check import (
    DEFAULT_MAX_EXISTING_PAGES,
    STATUS_FAILED,
    STATUS_PASSED,
    VerifyOptions,
    verify_tenant,
)
from .targets import (
    DEFAULT_TARGET,
    MODE_DRY_RUN,
    MODE_PUBLISH,
    PublishContext,
    available_target_names,
    describe_targets,
    get_target,
)
from .targets.sharepoint_site import SharePointSiteConfig
from .targeting import TargetOverride, resolve_target_section

# A credential inside its expiry warning window is not a failed publish, so the
# default stays 0 and the warning is a banner. `--fail-on-credential-warning`
# turns it into this code, which is what a scheduled check should run with: a
# warning printed into a build that goes green reaches nobody.
EXIT_CREDENTIAL_WARNING = 5
# A check that could not read the credential at all. Same meaning as
# scripts/verify.py's exit 4: nothing failed, but nothing was verified either.
EXIT_CREDENTIAL_UNKNOWN = 4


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

    dry_run = subparsers.add_parser(
        "dry-run", help="Preview a publish without writing to the target."
    )
    _add_target_arguments(dry_run)
    dry_run.set_defaults(handler=_handle_dry_run)

    publish = subparsers.add_parser("publish", help="Publish to a target.")
    _add_target_arguments(publish)
    publish.set_defaults(handler=_handle_publish)

    targets = subparsers.add_parser("targets", help="List the available publish targets.")
    targets.add_argument("--json", action="store_true")
    targets.set_defaults(handler=_handle_targets)

    quality = subparsers.add_parser(
        "quality", help="Run the content quality gate against a canonical model."
    )
    quality.add_argument("--model", required=True, type=Path)
    quality.add_argument("--report", type=Path, help="Write the full report as JSON.")
    quality.add_argument(
        "--config",
        type=Path,
        default=None,
        help=(
            "Build config whose `governance` section supplies the lifecycle "
            "vocabulary and placeholder lists. Without it the built-in defaults "
            "apply: safe, but not necessarily this organization's wording."
        ),
    )
    quality.add_argument(
        "--warnings-as-errors",
        action="store_true",
        help="Fail when the model has warnings as well as errors.",
    )
    # Named for what it reports rather than `--report`, which already takes a
    # path on this subcommand and writes the full JSON report to it.
    quality.add_argument(
        "--adoption-report",
        action="store_true",
        help=(
            "Also list, per entity, what blocks it from being Adopted and the "
            "authored file that carries the gap. Reporting only: it does not "
            "change the gate's verdict or its exit code."
        ),
    )
    quality.add_argument("--json", action="store_true")
    quality.set_defaults(handler=_handle_quality)

    _add_check_credential_parser(subparsers)
    _add_verify_tenant_parser(subparsers)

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
    return _run_target(args, mode=MODE_DRY_RUN)


def _handle_publish(args: argparse.Namespace) -> Dict[str, Any]:
    return _run_target(args, mode=MODE_PUBLISH)


def _run_target(args: argparse.Namespace, *, mode: str) -> Dict[str, Any]:
    target = get_target(args.target)

    document = read_config_file(args.config)
    section, resolution = resolve_target_section(
        load_target_config(args.config, args.target),
        TargetOverride.from_args(args),
        target_name=args.target,
        supports_override=target.supports_target_override,
    )
    _announce_target(resolution, args=args, mode=mode)

    http_client = _transport_for(target, mode=mode)
    context = PublishContext(
        target_config=section,
        model_path=args.model,
        package_dir=args.package_dir,
        output_dir=args.output_dir,
        evidence_path=_resolve_evidence_path(args, mode=mode),
        overrides={"remote_folder": args.remote_folder},
        governance=document.get("governance") or {},
        http_client=http_client,
    )

    try:
        target.validate(context)
    except ValueError as exc:
        raise PublishError(
            str(exc),
            details={"target": target.name, "mode": mode},
        ) from exc

    result = target.plan(context) if mode == MODE_DRY_RUN else target.publish(context)
    result["target_environment"] = resolution.to_dict()
    _report_credential_warnings(result, args=args)
    return result


def _announce_target(resolution: Any, *, args: argparse.Namespace, mode: str) -> None:
    """Say where this run is going, before it goes there.

    In human mode the banner is the first thing on stdout. In `--json` mode
    stdout has to stay parseable, so the environment travels in the payload --
    and a redirected run additionally shouts on stderr, with an Azure DevOps
    warning annotation so it is visible in the build summary rather than only in
    a log nobody opens.
    """
    lines = resolution.banner_lines(mode=mode)
    if not args.json:
        for line in lines:
            print(line)
    if resolution.is_override:
        for line in lines:
            print(line, file=sys.stderr)
        _pipeline_warning(
            f"Publish target was redirected on the command line to "
            f"{resolution.effective_site_url}. This run is recorded as "
            f"non_production and is not the production publish of record."
        )


def _report_credential_warnings(
    result: Dict[str, Any], *, args: argparse.Namespace
) -> None:
    """Surface an expiring credential, and optionally make it an exit code.

    The warning is honest about what it is. A line in a green build's log is not
    monitoring, which is why `--fail-on-credential-warning` exists and why the
    runbook recommends a scheduled `check-credential` run rather than relying on
    anyone reading this.
    """
    warnings = result.get("warnings") or []
    actionable = [w for w in warnings if w.get("state") in EXPIRY_ACTIONABLE]
    for warning in actionable:
        message = warning.get("message") or warning.get("reason") or "Credential warning."
        print(f"WARNING: {message}", file=sys.stderr)
        _pipeline_warning(message)
    if actionable and getattr(args, "fail_on_credential_warning", False):
        result["exit_code"] = EXIT_CREDENTIAL_WARNING


def _pipeline_warning(message: str) -> None:
    """Raise the message to an Azure DevOps build warning when running in one.

    Outside a pipeline this is a no-op rather than noise. Inside one it is the
    difference between a line in a 3000-line log and an entry in the run summary.
    """
    import os

    if os.environ.get("TF_BUILD"):
        print(f"##vso[task.logissue type=warning]{message}")


def _transport_for(target: Any, *, mode: str) -> Any | None:
    """Decide whether this invocation gets a live HTTP client.

    A publish to a network target must have one. A dry run gets one only when the
    target needs to read the destination to plan, and then only if `requests` is
    installed: dry-run is the reviewable, side-effect-free verb and must not stop
    working because an optional dependency is absent. Such a target degrades to
    an unresolved plan instead.
    """
    if not target.requires_network:
        return None
    if mode == MODE_PUBLISH:
        return _requests_client()
    if not getattr(target, "plan_reads_target", False):
        return None
    try:
        return _requests_client()
    except PublishError:
        return None


def _resolve_evidence_path(args: argparse.Namespace, *, mode: str) -> Path | None:
    if args.evidence is not None:
        return args.evidence
    filename = "dry_run.json" if mode == MODE_DRY_RUN else "publish.json"
    if args.package_dir is not None:
        return args.package_dir / "publish_evidence" / filename
    if args.output_dir is not None:
        return args.output_dir / "publish_evidence" / filename
    return None


def _handle_targets(args: argparse.Namespace) -> Dict[str, Any]:
    return {"ok": True, "targets": describe_targets()}


def _governance_policy(config_path: Path | None) -> GovernancePolicy:
    """Load the governance policy, falling back to the safe defaults.

    Tolerant of an unreadable config for the same reason `from_mapping` is: the
    fallback is stricter than any configuration would be, so failing here would
    only tempt someone to bypass the gate to get a report out.
    """
    if config_path is None:
        return GovernancePolicy()
    try:
        raw = json.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return GovernancePolicy()
    return GovernancePolicy.from_mapping(
        raw.get("governance") if isinstance(raw, dict) else None
    )


def _handle_quality(args: argparse.Namespace) -> Dict[str, Any]:
    model = load_model(args.model)
    policy = _governance_policy(args.config)
    report = evaluate_model_quality(model, policy)
    payload = report.to_dict()
    if args.report is not None:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    failed = bool(report.errors) or (args.warnings_as_errors and bool(report.warnings))
    result = {
        "ok": not failed,
        "model": str(args.model),
        "schema_version": model.get("schema_version", ""),
        "counts": model.get("counts", {}),
        **payload,
        "exit_code": 0 if not failed else 2,
    }
    if args.adoption_report:
        result["adoption_gaps"] = entity_adoption_gaps(model, policy)
    return result


def _handle_verify_tenant(args: argparse.Namespace) -> Dict[str, Any]:
    result = verify_tenant(
        target_config=load_target_config(args.config, args.target),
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

    if "targets" in result:
        for target in result["targets"]:
            needs = [
                label
                for label, key in (
                    ("package", "requires_package"),
                    ("model", "requires_model"),
                    ("output-dir", "requires_output_dir"),
                    ("network", "requires_network"),
                )
                if target.get(key)
            ]
            suffix = f" [requires: {', '.join(needs)}]" if needs else ""
            print(f"{target['name']}: {target['description']}{suffix}")
        return

    if "assumptions" in result:
        _print_verification(result)
        return

    if "expiry" in result:
        expiry = result["expiry"]
        print(
            f"Credential for publishing.{result['target_name']} "
            f"({result['environment']}, {result.get('site_url') or 'no site configured'})"
        )
        print(f"  type:  {result['credential'].get('credential_type', 'unknown')}")
        print(f"  state: {expiry.get('state', 'unknown')}")
        if expiry.get("not_valid_after"):
            print(
                f"  expires: {expiry['not_valid_after']} "
                f"({expiry.get('days_remaining')} day(s), warning window "
                f"{expiry.get('warning_days')} day(s))"
            )
        for key in ("message", "reason"):
            if expiry.get(key):
                print(f"  {expiry[key]}")
        return

    if "error_count" in result:
        status = "passed" if result.get("ok") else "FAILED"
        print(
            f"Quality gate {status}: {result['error_count']} error(s), "
            f"{result['warning_count']} warning(s)."
        )
        for finding in result.get("findings", []):
            if finding["severity"] == "error":
                print(f"  ERROR {finding['code']}: {finding['message']}")
        for line in render_entity_adoption_gaps(result.get("adoption_gaps") or []):
            print(line)
        return

    if "stdout" in result or "stderr" in result:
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
    unit_count = result.get("file_count", result.get("action_count", 0))
    target_name = result.get("target_name")
    scope = f" -> {target_name}" if target_name else ""
    environment = (result.get("target_environment") or {}).get("environment")
    where = f" [{environment}]" if environment else ""
    print(f"{action} {status}{scope}{where}: {unit_count} file(s).")


if __name__ == "__main__":
    raise SystemExit(main())
