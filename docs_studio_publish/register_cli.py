"""Pipeline-facing commands for the publication register and its durable copy.

Split from `approval_cli` and `ado_approval_cli` for the reason those two are
split from each other: the gate is a control and this is a record. Keeping them in
separate modules is also what makes "the register is never an input to the gate"
checkable rather than merely intended -- `approval.py` and `ado_approval.py`
import nothing from here, and a test asserts it.

The dependency that does exist runs one way. `record` re-runs `evaluate_promotion`
against the fingerprint the publishing build recomputed, and refuses to write a
publication the gate would not have permitted. That is a second enforcement of the
same rule, not a shortcut around the first.

Exit codes follow the other CLIs in this package:

    0  the command succeeded
    1  the register refused: nothing was published, or the gate would not permit it
    2  the inputs or the configuration were unusable
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Mapping, Sequence

from .ado_approval import evaluate_promotion, load_json, load_json_document, write_json
from .ado_approval_cli import add_promotion_basis_arguments, merged_pages, promotion_basis
from .ado_deployments import deployment_history, held_register
from .config import PublishConfig, load_target_config, read_config_file, unrecognized_keys
from .errors import PublishError
from .fingerprint import load_publication_fingerprint
from .lifecycle import GovernancePolicy
from .model import load_model
from .targets import PublishContext, get_target
from .register import (
    PublicationRegisterError,
    RegisterStore,
    build_attempt_record,
    build_publication_record,
    parse_as_of,
    population_as_of,
    publish_completion_problems,
    render_population_csv,
    summarize_publish_evidence,
    verify_register,
)
from .sharepoint import GraphSharePointClient

# The section of the build config that names where the durable copy goes. A
# sibling of the publish targets rather than a key inside one, because the
# evidence archive is not a place governance content is published to -- it is
# where the record of having published it is kept, and it will usually be a
# different library with a different retention label and a different audience.
ARCHIVE_TARGET = "evidence_archive"

# The target whose asserted population the register is a record of. `record`
# writes the adopted population, which is the same set `targets/auditboard.py`
# exports as the control table, so the policy has to be resolved the way that
# target resolves it -- including a `publishing.auditboard.governance` override,
# which is documented as supported. Reading only the top-level `governance` block
# agreed with the target by accident, because the shipped config declares one
# there and nowhere else; the day anyone used the override, the register would
# have attested a population the export never asserted, and the register is the
# tamper-evident document an auditor reads.
POPULATION_POLICY_TARGET = "auditboard"

ARCHIVE_KNOWN_KEYS = (
    "enabled",
    "tenant_id",
    "client_id",
    "site_url",
    "document_library",
    "credential_env_var",
    "remote_folder",
    "max_retries",
    "retry_delay_seconds",
    "environment",
    "retention_label",
    "retention_years",
)

ARCHIVE_NOT_CONFIGURED = "archive_not_configured"
ARCHIVE_DISABLED = "archive_disabled"
ARCHIVE_READY = "archive_ready"
ARCHIVE_REACHABLE = "archive_reachable"


def _emit(payload: Dict[str, Any], *, as_json: bool) -> None:
    if as_json:
        print(json.dumps(payload, indent=2))
        return
    for key, value in payload.items():
        rendered = value if isinstance(value, (str, int, float, bool)) else json.dumps(value)
        print(f"{key}={rendered}")


def _load_json(path: Path) -> Dict[str, Any]:
    if not path.exists():
        raise PublicationRegisterError(
            f"Required file not found: {path}", details={"path": str(path)}
        )
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise PublicationRegisterError(
            f"{path} must contain a JSON object.", details={"path": str(path)}
        )
    return payload


def _governance_policy(
    config_path: Path | None, *, target_name: str = POPULATION_POLICY_TARGET
) -> GovernancePolicy:
    """Read the lifecycle vocabulary the record's adoption counts are taken under.

    Resolved through `PublishTarget.governance_policy_config` -- the same call the
    target makes -- rather than by reading `governance` off the top of the config.
    The two are not the same function: a `publishing.<target>.governance` block
    wins for that target, and a register that ignored it would describe a
    population under one vocabulary while the control export asserted another.
    Sharing the resolution is what makes "the register and the export cannot
    disagree about what was asserted" true rather than merely intended.

    Tolerant of an unreadable config for the same reason `cli._governance_policy`
    is: the fallback is the stricter position, so failing here would only tempt
    somebody to remove the flag to get a record written.
    """
    if config_path is None:
        return GovernancePolicy()
    try:
        document = read_config_file(config_path)
        section = load_target_config(config_path, target_name)
    except (OSError, PublishError, json.JSONDecodeError):
        return GovernancePolicy()
    context = PublishContext(
        target_config=section,
        governance=document.get("governance") or {},
    )
    resolved = get_target(target_name).governance_policy_config(context)
    return GovernancePolicy.from_mapping(resolved)


# -- the durable copy ----------------------------------------------------


def archive_config(section: Mapping[str, Any]) -> PublishConfig:
    """Build a Graph upload configuration from the `evidence_archive` section.

    Constructed directly rather than through `PublishConfig.from_mapping`, which
    reads `publishing.sharepoint` by name. The archive borrows the same transport
    and nothing else: it is a different library, usually a different site, and
    always a different retention policy.
    """
    return PublishConfig(
        tenant_id=str(section.get("tenant_id") or ""),
        client_id=str(section.get("client_id") or ""),
        site_url=str(section.get("site_url") or ""),
        document_library=str(section.get("document_library") or ""),
        credential_env_var=str(section.get("credential_env_var") or "SHAREPOINT_CLIENT_SECRET"),
        remote_folder=str(section.get("remote_folder") or ""),
        max_retries=int(section.get("max_retries") or 3),
        retry_delay_seconds=float(section.get("retry_delay_seconds") or 2.0),
        environment=str(section.get("environment") or "production"),
        unrecognized_keys=tuple(unrecognized_keys(dict(section), ARCHIVE_KNOWN_KEYS)),
    )


def describe_archive(section: Mapping[str, Any]) -> Dict[str, Any]:
    """Say whether the archive is configured, and name exactly what is missing.

    Three states, kept apart because they call for three different responses:
    absent (nobody has set this up), disabled (somebody turned it off on purpose,
    which is a decision an auditor may ask about), and ready.
    """
    if not section:
        return {
            "state": ARCHIVE_NOT_CONFIGURED,
            "missing": ["publishing.evidence_archive"],
            "detail": (
                "The build config has no publishing.evidence_archive section, so there is "
                "nowhere durable for the register to go. Until one exists, the register "
                "lives only as a pipeline artifact and inherits pipeline retention."
            ),
        }
    if section.get("enabled") is False:
        return {
            "state": ARCHIVE_DISABLED,
            "missing": [],
            "detail": "publishing.evidence_archive.enabled is false, so no durable copy is written.",
        }

    config = archive_config(section)
    missing = [
        name
        for name, value in (
            ("tenant_id", config.tenant_id),
            ("client_id", config.client_id),
            ("site_url", config.site_url),
            ("document_library", config.document_library),
            ("credential_env_var", config.credential_env_var),
        )
        if not value
    ]
    if missing:
        return {
            "state": ARCHIVE_NOT_CONFIGURED,
            "missing": missing,
            "detail": (
                "The evidence archive section exists but is incomplete. It cannot be "
                "written to until the library named in docs/publication_register.md has "
                "been created and these fields filled in."
            ),
        }
    return {
        "state": ARCHIVE_READY,
        "missing": [],
        "site_url": config.site_url,
        "document_library": config.document_library,
        "remote_folder": config.remote_folder,
        "retention_label": str(section.get("retention_label") or ""),
        "retention_years": section.get("retention_years", 0),
        "unrecognized_config_keys": list(config.unrecognized_keys),
        "detail": "The evidence archive is configured. Reachability is only proven by --probe.",
    }


def _requests_client() -> Any:
    try:
        import requests
    except ImportError as exc:
        raise PublicationRegisterError(
            "The optional 'requests' dependency is required to write the durable copy.",
            details={"dependency": "requests"},
        ) from exc
    return requests.Session()


def _cmd_preflight(args: argparse.Namespace) -> int:
    """Answer, before anything is published, whether the record can be kept.

    Run ahead of the publish so the fail-closed choice is available at all. After
    the upload there is nothing to withhold: the bytes are already in SharePoint,
    and refusing at that point would produce the worst outcome of the three --
    content published, no record of it, and a red build implying neither.
    """
    section = load_target_config(args.config, ARCHIVE_TARGET)
    payload = describe_archive(section)

    if payload["state"] == ARCHIVE_READY and args.probe:
        config = archive_config(section)
        try:
            client = GraphSharePointClient(config=config, http_client=_requests_client())
            client.authenticate()
            payload["drive_id"] = client.resolve_drive_id()
            payload["state"] = ARCHIVE_REACHABLE
            payload["detail"] = "The evidence archive library was resolved and is writable by this identity."
        except PublishError as exc:
            payload["state"] = ARCHIVE_NOT_CONFIGURED
            payload["detail"] = f"The evidence archive could not be reached: {exc.message}"
            payload["error"] = exc.to_dict()

    ok = payload["state"] in {ARCHIVE_READY, ARCHIVE_REACHABLE}
    payload["ok"] = ok or not args.require
    payload["required"] = bool(args.require)
    _emit(payload, as_json=args.json)
    return 0 if payload["ok"] else 1


def _cmd_archive(args: argparse.Namespace) -> int:
    section = load_target_config(args.config, ARCHIVE_TARGET)
    described = describe_archive(section)
    store = RegisterStore(args.register_dir.resolve())
    files = store.files()

    if described["state"] != ARCHIVE_READY:
        payload = {
            "ok": not args.require,
            "uploaded": 0,
            "file_count": len(files),
            **described,
        }
        _emit(payload, as_json=args.json)
        return 0 if payload["ok"] else 1

    if not files:
        raise PublicationRegisterError(
            "There is nothing in the register directory to archive.",
            details={"register_dir": str(store.root)},
        )

    config = archive_config(section)
    client = GraphSharePointClient(config=config, http_client=_requests_client())
    client.authenticate()

    uploaded: List[Dict[str, Any]] = []
    errors: List[Dict[str, Any]] = []
    for path in files:
        relative = path.relative_to(store.root).as_posix()
        try:
            uploaded.append(
                client.upload_file(path, remote_folder=config.remote_folder, remote_name=relative)
            )
        except PublishError as exc:
            errors.append({"name": relative, **exc.to_dict()})

    payload = {
        "ok": not errors,
        "uploaded": len(uploaded),
        "file_count": len(files),
        "errors": errors,
        "site_url": config.site_url,
        "document_library": config.document_library,
        "remote_folder": config.remote_folder,
    }
    _emit(payload, as_json=args.json)
    return 0 if payload["ok"] else 1


# -- finding the register to continue ------------------------------------


def _cmd_deployment_history(args: argparse.Namespace) -> int:
    """List the runs that deployed to production, for the search and for `record`."""
    runs = deployment_history(
        merged_pages(args.records),
        environment_id=args.environment_id,
        definition_id=args.definition_id,
    )
    write_json({"runs": runs}, args.output)
    _emit({"runs": runs, "output": str(args.output)}, as_json=args.json)
    return 0


def _cmd_held_register(args: argparse.Namespace) -> int:
    artifact = held_register(
        load_json(args.build),
        load_json_document(args.artifacts),
        run_id=args.run_id,
        definition_id=args.definition_id,
        source_branch=args.branch,
    )
    _emit({"run_id": args.run_id, "artifact": artifact}, as_json=args.json)
    return 0


def _cmd_seed(args: argparse.Namespace) -> int:
    """Start this run's register, from an earlier one when there is one."""
    store = RegisterStore(args.register_dir.resolve())
    if args.earlier is None:
        # Never an empty folder, so that the next run can tell a register with no
        # records from one that did not arrive.
        store.write_indexes()
    else:
        store.continue_from(args.earlier.resolve())
    _emit(
        {
            "ok": True,
            "record_count": len(store.records()),
            "attempt_count": len(store.attempts()),
        },
        as_json=args.json,
    )
    return 0


def _deployed_runs(path: Path) -> List[Dict[str, Any]]:
    """The runs in a `deployment-history` file, oldest first.

    Strict, because anything unreadable taken as "nothing was deployed" would let
    a record open a second chain.
    """
    runs = load_json(path).get("runs")
    if not isinstance(runs, list) or not all(
        isinstance(run, dict) and run.get("run_id") and isinstance(run.get("published"), bool)
        for run in runs
    ):
        raise PublicationRegisterError(
            f"{path} is not a deployment history.", details={"path": str(path)}
        )
    return [
        {"run_id": str(run["run_id"]), "published": run["published"]} for run in reversed(runs)
    ]


# -- writing a record ----------------------------------------------------


def _publish_evidence(paths: Sequence[Path]) -> List[Dict[str, Any]]:
    loaded: List[Dict[str, Any]] = []
    for path in paths:
        if not path.exists():
            # A named evidence file that is not there means the step that would
            # have written it did not run or did not finish. That is a fact about
            # the publish, not an argument error, so it travels as a missing
            # record rather than as an exception.
            loaded.append({"mode": "missing", "status": "missing", "target": {"site_url": str(path)}})
            continue
        loaded.append(_load_json(path))
    return loaded


def _cmd_record(args: argparse.Namespace) -> int:
    """Write one register entry, or one attempt, and never confuse the two."""
    store = RegisterStore(args.register_dir.resolve())
    history = _deployed_runs(args.deployment_history)
    fingerprint = load_publication_fingerprint(args.head_fingerprint)
    evidence = _publish_evidence(args.publish_evidence or [])

    def refuse(reason: str, problems: Sequence[str]) -> int:
        attempt = build_attempt_record(
            reason=reason,
            problems=problems,
            combined_sha256=fingerprint.combined_sha256,
            commit_sha=args.commit_sha,
            run_id=args.run_id,
            run_url=args.run_url,
            publish_evidence=[item for item in evidence if isinstance(item, dict)],
        )
        written = store.append_attempt(attempt)
        _emit(
            {
                "ok": False,
                "status": "attempt_recorded",
                "reason": reason,
                "problems": list(problems),
                **written,
            },
            as_json=args.json,
        )
        return 1

    if not args.approval_evidence.exists():
        # The Publish stage stopped before it had any: Azure DevOps confirmed no
        # approval to fetch. That is a refusal, and the register says so.
        return refuse(
            "promotion_refused",
            ["This build had no approval evidence to publish under, so nothing was published."],
        )
    approval = _load_json(args.approval_evidence)

    # The same three bindings the Publish stage enforced, re-derived here from the
    # fingerprint THIS build computed. Not a substitute for that step: it runs
    # after it, changes nothing, and exists so a register entry can never claim a
    # publication the gate would have refused.
    promotion = evaluate_promotion(
        approval,
        combined_sha256=fingerprint.combined_sha256,
        pull_request_id=args.pull_request_id,
        last_merge_source_commit=args.last_merge_source_commit,
        **promotion_basis(args),
    )

    if not promotion.ok:
        return refuse(
            "promotion_refused",
            [
                f"evaluate-promotion refused this build with reason {promotion.reason!r}, so no "
                "approved publication took place."
            ],
        )

    summaries = [summarize_publish_evidence(item) for item in evidence]
    problems = publish_completion_problems(summaries)
    if problems:
        return refuse("publish_incomplete", problems)

    position = store.next_position(history, run_id=args.run_id)
    record = build_publication_record(
        fingerprint=fingerprint,
        approval_evidence=approval,
        publish_evidence=evidence,
        model=load_model(args.model),
        policy=_governance_policy(args.config),
        commit_sha=args.commit_sha,
        branch=args.branch,
        repository=args.repository,
        run_id=args.run_id,
        run_url=args.run_url,
        position=position,
    )
    written = store.append(record)

    # A missing run is not a failure of this command. This publish is recorded, and
    # the pipeline reports what is missing without failing the deployment.
    _emit(
        {
            "ok": True,
            "status": record["status"],
            "chain_state": record["chain"]["state"],
            "missing_runs": list(position.missing_runs),
            "adopted_standard_count": record["adoption"]["adopted_standard_count"],
            "combined_sha256": record["publication"]["combined_sha256"],
            **written,
        },
        as_json=args.json,
    )
    return 0


def _cmd_verify(args: argparse.Namespace) -> int:
    store = RegisterStore(args.register_dir.resolve())
    report = verify_register(store.records() + store.attempts())
    _emit(report, as_json=args.json)
    return 0 if report["ok"] else 1


def _cmd_population(args: argparse.Namespace) -> int:
    """The auditor's question, answered from the command line as well as by hand."""
    store = RegisterStore(args.register_dir.resolve())
    as_of = parse_as_of(args.as_of)
    record = population_as_of(store.records(), as_of)

    if record is None:
        _emit(
            {
                "ok": False,
                "as_of": as_of.isoformat().replace("+00:00", "Z"),
                "reason": "no_publication_on_or_before_that_date",
                "detail": (
                    "Nothing had been published at that instant. This is the answer, not a "
                    "failure to find one: the nearest later publication is deliberately not "
                    "substituted for it."
                ),
            },
            as_json=args.json,
        )
        return 1

    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(render_population_csv(record), encoding="utf-8", newline="")

    payload = {
        "ok": True,
        "as_of": as_of.isoformat().replace("+00:00", "Z"),
        "sequence": record["sequence"],
        "published_at": record["published_at"],
        "combined_sha256": record["publication"]["combined_sha256"],
        "adopted_status": record["adoption"]["adopted_status"],
        "adopted_standard_count": record["adoption"]["adopted_standard_count"],
        "approval_id": record["approval"]["approval_id"],
        "approver": record["approval"]["approver"],
        "record_sha256": record["record_sha256"],
        "output": str(args.output) if args.output is not None else "",
    }
    if args.json:
        payload["population"] = record["population"]
    _emit(payload, as_json=args.json)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Record what was published, keep the record, and read it back"
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    preflight = subparsers.add_parser(
        "preflight",
        help="Report whether the durable evidence archive is configured and reachable",
    )
    preflight.add_argument("--config", type=Path, required=True)
    preflight.add_argument(
        "--probe",
        action="store_true",
        help="Authenticate and resolve the library. Without it, only configuration is checked.",
    )
    preflight.add_argument(
        "--require",
        action="store_true",
        help=(
            "Exit 1 when the archive is not usable. This is the fail-closed switch: "
            "run it before the publish so a publish that cannot be evidenced does not happen."
        ),
    )
    preflight.add_argument("--json", action="store_true", help="Emit structured JSON")
    preflight.set_defaults(func=_cmd_preflight)

    history = subparsers.add_parser(
        "deployment-history",
        help="List the runs that deployed to an environment, from its deployment records",
    )
    history.add_argument("--records", type=Path, nargs="+", required=True)
    history.add_argument("--environment-id", type=int, required=True)
    history.add_argument("--definition-id", type=int, required=True)
    history.add_argument("--output", type=Path, required=True)
    history.add_argument("--json", action="store_true", help="Emit structured JSON")
    history.set_defaults(func=_cmd_deployment_history)

    held = subparsers.add_parser(
        "held-register",
        help="Name the newest register artifact of a run, if it is of this pipeline and branch",
    )
    held.add_argument("--build", type=Path, required=True)
    held.add_argument("--artifacts", type=Path, required=True)
    held.add_argument("--run-id", type=int, required=True)
    held.add_argument("--definition-id", type=int, required=True)
    held.add_argument("--branch", required=True)
    held.add_argument("--json", action="store_true", help="Emit structured JSON")
    held.set_defaults(func=_cmd_held_register)

    seed = subparsers.add_parser(
        "seed", help="Start this run's register, as a copy of an earlier one or empty"
    )
    seed.add_argument("--register-dir", type=Path, required=True)
    seed.add_argument(
        "--from",
        dest="earlier",
        type=Path,
        help="The earlier register. Refused unless every file it lists arrived unchanged.",
    )
    seed.add_argument("--json", action="store_true", help="Emit structured JSON")
    seed.set_defaults(func=_cmd_seed)

    record = subparsers.add_parser(
        "record", help="Append one publication to the register, or record why there is none"
    )
    record.add_argument("--register-dir", type=Path, required=True)
    record.add_argument(
        "--head-fingerprint",
        type=Path,
        required=True,
        help=(
            "Fingerprint recomputed by THIS build. Never a fingerprint read out of the "
            "approval evidence: the record would then describe content nobody compared."
        ),
    )
    record.add_argument("--approval-evidence", type=Path, required=True)
    record.add_argument("--model", type=Path, required=True)
    record.add_argument(
        "--config",
        type=Path,
        help=(
            "Build config supplying the lifecycle vocabulary, resolved the way the "
            f"{POPULATION_POLICY_TARGET} target resolves it: a "
            f"publishing.{POPULATION_POLICY_TARGET}.governance block wins over the "
            "top-level `governance` section, so the register cannot record a "
            "population under a policy the control export did not apply."
        ),
    )
    record.add_argument(
        "--publish-evidence",
        type=Path,
        action="append",
        default=[],
        help="Evidence written by a live publish; repeatable, one per target.",
    )
    record.add_argument("--pull-request-id", type=int, required=True)
    record.add_argument("--last-merge-source-commit", required=True)
    add_promotion_basis_arguments(record)
    record.add_argument("--commit-sha", required=True)
    record.add_argument("--branch", default="")
    record.add_argument("--repository", default="")
    record.add_argument("--run-id", default="")
    record.add_argument("--run-url", default="")
    record.add_argument(
        "--deployment-history",
        type=Path,
        required=True,
        help=(
            "Output of `deployment-history`. The register has to mention every run it "
            "lists, and the record names the ones it does not."
        ),
    )
    record.add_argument("--json", action="store_true", help="Emit structured JSON")
    record.set_defaults(func=_cmd_record)

    verify = subparsers.add_parser(
        "verify", help="Recompute every digest and link, and report where the register breaks"
    )
    verify.add_argument("--register-dir", type=Path, required=True)
    verify.add_argument("--json", action="store_true", help="Emit structured JSON")
    verify.set_defaults(func=_cmd_verify)

    population = subparsers.add_parser(
        "population", help="The published population of adopted standards as of a date"
    )
    population.add_argument("--register-dir", type=Path, required=True)
    population.add_argument(
        "--as-of",
        required=True,
        help="YYYY-MM-DD, read as the close of that day in UTC, or a full ISO-8601 instant.",
    )
    population.add_argument("--output", type=Path, help="Write the population as CSV.")
    population.add_argument("--json", action="store_true", help="Emit structured JSON")
    population.set_defaults(func=_cmd_population)

    archive = subparsers.add_parser(
        "archive", help="Copy the register to the durable evidence archive"
    )
    archive.add_argument("--register-dir", type=Path, required=True)
    archive.add_argument("--config", type=Path, required=True)
    archive.add_argument(
        "--require",
        action="store_true",
        help="Exit 1 when the archive is not configured, instead of reporting it and passing.",
    )
    archive.add_argument("--json", action="store_true", help="Emit structured JSON")
    archive.set_defaults(func=_cmd_archive)

    return parser


def main(argv: List[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except PublishError as exc:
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
