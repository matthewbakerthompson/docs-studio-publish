from __future__ import annotations

import argparse
import json
import sys
from dataclasses import replace
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple

from .governance_repo import TOOLCHAIN_ROOT, find_governance_root
from .governance.approval_rules import KINDS
from .builder import build_publish_package
from .config import PublishConfig, load_publish_config, load_target_config, read_config_file
from .credentials import (
    EXPIRY_ACTIONABLE,
    EXPIRY_EXPIRED,
    EXPIRY_EXPIRING,
    EXPIRY_UNKNOWN,
)
from .errors import PublishError
from .evidence import build_evidence, write_evidence
from .manifest import validate_package
from .model import load_model
from .lifecycle import GovernancePolicy
from .links import LinkTemplates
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
    build.add_argument(
        "--governance-root",
        type=Path,
        default=None,
        help=(
            "The governance repository to build (a folder with governance.yaml). "
            "Default: DOCS_STUDIO_GOVERNANCE_ROOT, else the one around --config."
        ),
    )
    build.add_argument("--timeout", default=300, type=int)
    build.add_argument(
        "--no-pandoc",
        action="store_true",
        help="Use the Python fallback exporters instead of Pandoc (produces thinner documents).",
    )
    build.add_argument(
        "--strict-exports",
        action="store_true",
        help=(
            "Fail with exit code 3 when a branded export falls back to a Python "
            "exporter, as the governance pipeline does."
        ),
    )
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

    derive = subparsers.add_parser(
        "derive",
        help="Rewrite the governance text derived from facts held elsewhere (or, with --check, list what is stale).",
    )
    derive.add_argument(
        "--governance-root",
        type=Path,
        default=None,
        help="The governance repository. Default: DOCS_STUDIO_GOVERNANCE_ROOT, else the one around the working directory.",
    )
    derive.add_argument(
        "--check",
        action="store_true",
        help="Write nothing; exit 1 when any derived text is stale. What the build's gate runs.",
    )
    derive.add_argument("--json", action="store_true")
    derive.set_defaults(handler=_handle_derive)

    index = subparsers.add_parser(
        "index",
        help="Write the governance index (governance-index/1), or with --check say whether it is current.",
    )
    index.add_argument("--governance-root", type=Path, default=None,
                       help="The governance repository. Default: DOCS_STUDIO_GOVERNANCE_ROOT, else the one around the working directory.")
    index.add_argument("--check", action="store_true", help="Write nothing; exit 1 when the index is stale or a reference dangles.")
    index.add_argument("--json", action="store_true")
    index.set_defaults(handler=_handle_index)

    signoff = subparsers.add_parser(
        "signoff",
        help="Record, revoke or list a board's decisions on records, each bound to the record's present text.",
    )
    signoff.add_argument("action", choices=("record", "revoke", "met", "list", "baseline"),
                         help="record a decision; revoke one; say its conditions are met; list them; "
                              "baseline: write, once, the text every record has now")
    signoff.add_argument("target", nargs="?", default="", help="the record (record, list) or the sign-off (revoke, met)")
    signoff.add_argument("--governance-root", type=Path, default=None)
    signoff.add_argument("--date", default=None, help="the date to read standings on, YYYY-MM-DD; today by default")
    signoff.add_argument("--decision", default="approved",
                         choices=("approved", "approved_with_conditions", "rejected", "deferred"))
    signoff.add_argument("--board", default="", help="the board and its sitting: ARB-2026-03-15")
    signoff.add_argument("--by", default="", help="who decided, comma separated; for revoke and met, who says so")
    signoff.add_argument("--decided", default="", help="the date of the decision, YYYY-MM-DD")
    signoff.add_argument("--reference", default="",
                         help="the decision's reference in the board's minutes; with --adopt, under rules that "
                              "need adoption_review for Adopted, the reference of the submission's "
                              "adoption_review sign-off, which the record's present text must carry")
    signoff.add_argument("--evidence", default="", help="a link to the minutes or the recording")
    signoff.add_argument("--kind", default="board", choices=KINDS,
                         help="what the decision is: editorial, adoption_review, board or minor")
    signoff.add_argument("--amends", default="",
                         help="for a minor sign-off, the approval_sha256 of the approved text it amends")
    signoff.add_argument("--no-chair", action="store_true", help="the chair has not approved it yet")
    signoff.add_argument("--conditions", default="", help="the board's conditions, separated by semicolons")
    signoff.add_argument("--expires", default="", help="the date the approval lapses, YYYY-MM-DD")
    signoff.add_argument("--adopt", action="store_true",
                         help="set the record's status to Adopted with the approval; a board sign-off only, "
                              "refused while the build would refuse the record in force")
    signoff.add_argument("--reason", default="", help="why it is revoked, or how the conditions were met")
    signoff.add_argument("--at", default=None, help="the instant it is recorded; now by default")
    signoff.add_argument("--json", action="store_true")
    signoff.set_defaults(handler=_handle_signoff)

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

    _add_author_parser(subparsers)
    _add_check_credential_parser(subparsers)
    _add_verify_tenant_parser(subparsers)

    return parser


def _add_author_parser(subparsers: Any) -> None:
    """Register `author`, the local authoring surface.

    A subcommand rather than a script so that `_build_parser` stays the one place
    this tool's verbs are declared. **There is no `--host`.** One flag is all
    it takes for an unauthenticated, write-capable file API to be reachable
    from a network. The bind address is `127.0.0.1`, written once
    in `docs_studio_publish/authoring/server.py`, so moving it is a code change
    that gets reviewed rather than an argument someone passes.

    There is no flag that enables writing on a protected branch either, for the
    same reason: `--allow-branch` buys browsing, and a save from `main` is
    refused. See `authoring/server.py:write_permission`.
    """
    author = subparsers.add_parser(
        "author",
        help=(
            "Browse the corpus, its lifecycle statuses and its adoption gaps, and "
            "edit the frontmatter that decides them, in a local surface on loopback."
        ),
    )
    author.add_argument(
        "--port",
        type=int,
        default=0,
        help=(
            "Port to bind on 127.0.0.1. The default asks the operating system for "
            "a free one, since each run prints its own URL and its own token."
        ),
    )
    author.add_argument(
        "--config",
        type=Path,
        default=None,
        help=(
            "Publish config supplying the lifecycle vocabulary (default: the one "
            "the governance repository's governance.yaml names). Content paths and "
            "template engine roots come from governance.yaml."
        ),
    )
    author.add_argument(
        "--model",
        type=Path,
        default=None,
        help=(
            "Canonical model to project. Defaults to the build's output path, and "
            "falls back to parsing the working tree when no build has run."
        ),
    )
    author.add_argument(
        "--allow-branch",
        action="store_true",
        help=(
            "Browse from a protected branch (main, master, release/*). The surface "
            "then refuses every save: governance content reaches those branches "
            "through a pull request with a fingerprint-bound approval, and no flag "
            "here is a way around that."
        ),
    )
    author.add_argument(
        "--check",
        action="store_true",
        help=(
            "Run the startup guards and read the corpus, then exit without binding "
            "a socket. Says what the surface would serve."
        ),
    )
    author.add_argument("--json", action="store_true")
    author.set_defaults(handler=_handle_author)


def _handle_author(args: argparse.Namespace) -> Dict[str, Any]:
    # Imported here rather than at module scope so that a publish run, which is
    # the thing that holds a credential, never imports an HTTP server.
    from .authoring import AuthoringOptions, serve

    return serve(
        AuthoringOptions(
            repo_root=Path.cwd(),
            port=args.port,
            config_path=args.config,
            model_path=args.model,
            allow_branch=args.allow_branch,
            check_only=args.check,
        )
    )


def _add_check_credential_parser(subparsers: Any) -> None:
    """Register `check-credential`.

    Exists so credential expiry can be checked by something other than a
    publish. A warning attached to a publish only appears when someone
    publishes, which is exactly the wrong cadence for a credential that expires
    on a date: the gap between publishes is where the outage is born. This
    command needs no model, no package, and no network, so it can run on a
    schedule and fail the run loudly while there is still time to rotate.
    """
    check = subparsers.add_parser(
        "check-credential",
        help=(
            "Report how much life the configured publishing credential has left. "
            "Run it on a schedule; a warning on a publish only fires when someone "
            "publishes."
        ),
    )
    check.add_argument("--config", required=True, type=Path)
    check.add_argument(
        "--target",
        default="sharepoint_site",
        help="Configuration section to read, as publishing.<target> (default: sharepoint_site).",
    )
    check.add_argument(
        "--warning-days",
        type=int,
        default=0,
        help=(
            "Override the configured certificate.expiry_warning_days for this run. "
            "Useful for asking 'would this be a problem in 90 days'."
        ),
    )
    check.add_argument("--json", action="store_true")
    check.set_defaults(handler=_handle_check_credential)


def _handle_check_credential(args: argparse.Namespace) -> Dict[str, Any]:
    from dataclasses import replace as _replace

    config = SharePointSiteConfig.from_mapping(load_target_config(args.config, args.target))
    if args.warning_days:
        config = _replace(
            config,
            certificate=_replace(config.certificate, expiry_warning_days=args.warning_days),
        )

    credential = config.build_credential()
    status = credential.expiry_status()
    state = status.get("state", EXPIRY_UNKNOWN)

    exit_code = 0
    if state == EXPIRY_EXPIRED:
        exit_code = 1
    elif state == EXPIRY_EXPIRING:
        exit_code = EXIT_CREDENTIAL_WARNING
    elif state == EXPIRY_UNKNOWN:
        exit_code = EXIT_CREDENTIAL_UNKNOWN

    if state in EXPIRY_ACTIONABLE:
        message = status.get("message", "")
        print(f"WARNING: {message}", file=sys.stderr)
        _pipeline_warning(message)

    return {
        "ok": exit_code == 0,
        "target_name": args.target,
        "environment": config.environment,
        "site_url": config.site_url,
        "credential": credential.describe(),
        "expiry": status,
        "exit_code": exit_code,
    }


def _add_verify_tenant_parser(subparsers: Any) -> None:
    """Register `verify-tenant`.

    A subcommand rather than a standalone script because everything it needs
    already lives here: config section loading, the `requests` transport
    injection, the structured-error envelope, and `--json`. A separate script
    would have to duplicate all four. `scripts/verify_sharepoint_tenant.py`
    exists as a thin forwarder for operators and pipelines that invoke scripts.
    """
    verify = subparsers.add_parser(
        "verify-tenant",
        help=(
            "Probe a real SharePoint site to settle the publishing assumptions "
            "that only a tenant can settle. Read-only unless --write is given."
        ),
    )
    verify.add_argument("--config", required=True, type=Path)
    verify.add_argument(
        "--target",
        default="sharepoint_site",
        help=(
            "Configuration section to read, as publishing.<target> "
            "(default: sharepoint_site)."
        ),
    )
    verify.add_argument(
        "--site-url",
        default="",
        help=(
            "Verify against this site instead of the configured one. The way to "
            "point a configured app registration at a scratch site."
        ),
    )
    verify.add_argument(
        "--write",
        action="store_true",
        help=(
            "Opt in to the write phases. Without this the run creates nothing, "
            "and the assumptions only a write can settle are reported as not "
            "reached."
        ),
    )
    verify.add_argument(
        "--allow-populated-site",
        action="store_true",
        help=(
            "Override the guard that refuses to write to a site holding existing "
            "pages in the publisher's namespace. Use only on a site you own."
        ),
    )
    verify.add_argument(
        "--max-existing-pages",
        type=int,
        default=DEFAULT_MAX_EXISTING_PAGES,
        help=(
            "Refuse to write when the site already holds more pages than this "
            f"(default: {DEFAULT_MAX_EXISTING_PAGES})."
        ),
    )
    verify.add_argument(
        "--skip-home-page",
        action="store_true",
        help="Do not change the site home page, even briefly.",
    )
    verify.add_argument(
        "--skip-menu-state",
        action="store_true",
        help="Do not exercise SaveMenuState, which rewrites the whole nav tree.",
    )
    verify.add_argument(
        "--keep-scratch-page",
        action="store_true",
        help=(
            "Leave the scratch page, navigation nodes, and home page in place for "
            "inspection. The run then reports incomplete cleanup and exits 2."
        ),
    )
    verify.add_argument("--report", type=Path, help="Write the full report as JSON.")
    verify.add_argument("--json", action="store_true")
    verify.set_defaults(handler=_handle_verify_tenant)


def _add_target_arguments(subparser: argparse.ArgumentParser) -> None:
    subparser.add_argument("--config", required=True, type=Path)
    subparser.add_argument(
        "--target",
        default=DEFAULT_TARGET,
        choices=available_target_names(),
        help=f"Publish destination (default: {DEFAULT_TARGET}).",
    )
    subparser.add_argument(
        "--package-dir", type=Path, help="Built package directory. Required by file-upload targets."
    )
    subparser.add_argument(
        "--model", type=Path, help="Canonical model JSON. Required by generated targets."
    )
    subparser.add_argument(
        "--output-dir", type=Path, help="Destination directory for generated targets."
    )
    subparser.add_argument("--remote-folder", default="", help="Override the config remote folder.")

    # Destination overrides. Flags rather than environment variables on purpose:
    # a flag can only appear in a reviewed pipeline file, while a variable group
    # can be edited without anyone seeing a diff. See docs_studio_publish/targeting.py.
    subparser.add_argument(
        "--site-url",
        default="",
        help=(
            "Publish to this SharePoint site instead of the configured one. "
            "Forces the run to be recorded as non-production. Required alongside "
            "--tenant-id or --client-id."
        ),
    )
    subparser.add_argument(
        "--tenant-id",
        default="",
        help="Authenticate against this tenant instead of the configured one. Needs --site-url.",
    )
    subparser.add_argument(
        "--client-id",
        default="",
        help=(
            "Authenticate as this application instead of the configured one. "
            "Needs --site-url."
        ),
    )
    subparser.add_argument(
        "--fail-on-credential-warning",
        action="store_true",
        help=(
            f"Exit {EXIT_CREDENTIAL_WARNING} when the credential is inside its "
            "expiry warning window, instead of only printing a warning."
        ),
    )
    subparser.add_argument("--evidence", type=Path)
    subparser.add_argument("--json", action="store_true")


def _handle_build(args: argparse.Namespace) -> Dict[str, Any]:
    # With a governance repository, the toolchain's build script runs inside
    # it. Without one, the working directory is both, as it always was.
    governance_root = find_governance_root(
        getattr(args, "governance_root", None), start=Path(args.config).resolve().parent
    )
    split = (
        {"toolchain_root": TOOLCHAIN_ROOT, "governance_root": governance_root}
        if governance_root is not None
        else {}
    )
    return build_publish_package(
        repo_root=Path.cwd(),
        config_path=Path(args.config),
        timeout=args.timeout,
        with_pandoc=not args.no_pandoc,
        strict_exports=args.strict_exports,
        **split,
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
    # Validate the shared link templates up front, so a bad block fails before
    # any target runs.
    LinkTemplates.from_config(document)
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
        links=document.get("links") or {},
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


def _handle_derive(args: argparse.Namespace) -> Dict[str, Any]:
    from .derive import derive_repository, render_changes
    from .governance_repo import load_manifest

    root = find_governance_root(args.governance_root)
    if root is None:
        return {"ok": False, "exit_code": 4, "error": "no governance repository found; pass --governance-root"}
    changes = derive_repository(load_manifest(root), write=not args.check)
    stale = bool(changes) and args.check
    return {
        "ok": not stale,
        "exit_code": 1 if stale else 0,
        "governance_root": str(root),
        "mode": "check" if args.check else "write",
        "changes": [{"path": c.path, "kind": c.kind, "sections": c.sections} for c in changes],
        "report": render_changes(changes, write=not args.check),
    }


def _governance_root_or_error(given: Path | None) -> Path | None:
    return find_governance_root(given)


def _handle_index(args: argparse.Namespace) -> Dict[str, Any]:
    from .governance.board import index_report

    root = _governance_root_or_error(args.governance_root)
    if root is None:
        return {"ok": False, "exit_code": 4, "error": "no governance repository found; pass --governance-root"}
    return dict(index_report(root, check=args.check), governance_root=str(root))


def _handle_signoff(args: argparse.Namespace) -> Dict[str, Any]:
    from .governance.board import signoff_report

    root = _governance_root_or_error(args.governance_root)
    if root is None:
        return {"ok": False, "exit_code": 4, "error": "no governance repository found; pass --governance-root"}
    return dict(signoff_report(
        root, args.action, args.target, date=args.date, decision=args.decision, board=args.board, by=args.by,
        decided=args.decided, reference=args.reference, evidence=args.evidence, no_chair=args.no_chair,
        conditions=args.conditions, expires=args.expires, adopt=args.adopt, reason=args.reason, at=args.at,
        kind=args.kind, amends=args.amends,
    ), governance_root=str(root))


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
        raw = read_config_file(config_path)
    except Exception:  # noqa: BLE001 - the safe default is the point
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
        options=VerifyOptions(
            write_enabled=args.write,
            allow_populated_site=args.allow_populated_site,
            max_existing_pages=args.max_existing_pages,
            include_home_page=not args.skip_home_page,
            include_menu_state=not args.skip_menu_state,
            keep_scratch_page=args.keep_scratch_page,
        ),
        site_url_override=args.site_url,
        target_name=args.target,
    )
    if args.report is not None:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


def _print_verification(result: Dict[str, Any]) -> None:
    mode = "WRITE" if result.get("options", {}).get("write_enabled") else "read-only"
    print(
        f"Tenant verification ({mode}) against {result.get('site_url', '')} "
        f"as run {result.get('run_id', '')}"
    )

    print("\nPhases")
    for phase in result.get("phases", []):
        marker = {
            STATUS_PASSED: "ok  ",
            STATUS_FAILED: "FAIL",
        }.get(phase["status"], "--  ")
        print(f"  [{marker}] {phase['phase']}: {phase['detail']}")

    print("\nAssumptions")
    for assumption in result.get("assumptions", []):
        answer = f" ({assumption['answer']})" if assumption.get("answer") else ""
        print(f"  {assumption['id']} {assumption['status'].upper()}{answer}")
        print(f"      {assumption['title']}")
        for line in assumption.get("evidence", []):
            print(f"      evidence: {line}")
        if assumption.get("diagnosis"):
            print(f"      diagnosis: {assumption['diagnosis']}")
        for remedy in assumption.get("remedy", []):
            print(f"      remedy: {remedy}")

    recommended = result.get("recommended_config") or {}
    if recommended:
        print("\nRecommended configuration changes")
        for assumption_id, fragment in recommended.items():
            for path, value in _flatten_config(fragment):
                print(f"  {assumption_id}: set {path} to {json.dumps(value)}")

    scratch = result.get("scratch") or {}
    if scratch.get("manual_cleanup_required"):
        print("\n*** CLEANUP INCOMPLETE - MANUAL ACTION REQUIRED ***", file=sys.stderr)
        for item in scratch.get("manual_cleanup", []):
            print(f"  remove: {json.dumps(item)}", file=sys.stderr)

    summary = result.get("summary", {})
    print(
        f"\n{summary.get('phases_passed', 0)} phase(s) passed, "
        f"{summary.get('phases_failed', 0)} failed, "
        f"{summary.get('phases_skipped', 0)} skipped, "
        f"{summary.get('phases_not_reached', 0)} not reached."
    )
    # Unsettled counts are printed alongside the settled ones so that a
    # read-only run reading "0 refuted" cannot be mistaken for a clean bill of
    # health on all six assumptions.
    print(
        f"{summary.get('assumptions_confirmed', 0)} assumption(s) confirmed, "
        f"{summary.get('assumptions_refuted', 0)} refuted, "
        f"{summary.get('assumptions_inconclusive', 0)} inconclusive, "
        f"{summary.get('assumptions_skipped', 0)} skipped, "
        f"{summary.get('assumptions_not_reached', 0)} not reached."
    )


def _flatten_config(
    fragment: Any, prefix: str = ""
) -> List[Tuple[str, Any]]:
    """Render a recommended-config fragment as dotted paths an operator can act on.

    A nested fragment such as `{"certificate": {"assertion_algorithm": "PS256"}}`
    is more useful printed as the path to edit than as raw JSON.
    """
    if not isinstance(fragment, dict):
        return [(prefix or "value", fragment)]
    flattened: List[Tuple[str, Any]] = []
    for key, value in fragment.items():
        path = f"{prefix}.{key}" if prefix else str(key)
        flattened.extend(_flatten_config(value, path))
    return flattened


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

    if isinstance(result.get("report"), list):
        # A command that reports in lines (derive, index, signoff) says them.
        for line in result["report"]:
            print(line)
        if result.get("error"):
            print(f"error: {result['error']}")
        return

    if "corpus_source" in result:
        if result.get("checked"):
            print(
                f"Authoring surface would start: {result['entry_count']} readable file(s) "
                f"across {result['root_count']} root(s), corpus from "
                f"{result['corpus_source_detail']}."
            )
        else:
            print("Authoring surface stopped. Nothing was written.")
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
