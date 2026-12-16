"""What Azure DevOps itself recorded about a run, for the build that publishes.

The approval evidence a publish spends is a file that a pull request's run
wrote. A pull request can change the pipeline file it runs, so its run can write
any file it likes, under the same artifact name. The publishing build therefore
takes two facts from Azure DevOps rather than from that file:

  * **Which commit was last published.** The newest successful deployment to the
    production environment names a run, and the run names its commit. Comparing
    this build with that commit decides whether an approval is needed at all.
    "Last published" rather than "the previous commit on main", because a change
    that was merged and refused is on `main` too, and the next pull request must
    not carry it out under its own "nothing changed".
  * **Which run of this pull request was approved, and by whom.** The newest
    successful deployment to the approval environment by a run of this pull
    request. A run reaches that environment only once its checks have passed.

The publication register asks the same history a third question, after the
upload: which earlier runs deployed to production, and so which run holds the
register to continue. No control reads the answer.

The deployment history is the right source because a run cannot write to it. It
is only as strong as the settings around it: the Approvals check makes a
deployment mean that a person approved, the Required template check makes it mean
that the run extended this pipeline's template, and a required review of the
pipeline file stops that file from changing what the template runs.
`docs/setup_checklist.md` lists all three.

Every function here is a pure function of JSON already fetched; the REST calls
are in `scripts/approval/`. Each refuses rather than guesses. The deployment
record's `owner.id` is the run id in practice but Microsoft's reference does not
say so, which is why a run is never used until its own build record has confirmed
the pipeline and the branch.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Dict, List, Mapping, Sequence, Tuple

from .ado_approval import (
    CONFIRMED_WITH_AZURE_DEVOPS,
    EnvironmentApprovalError,
    find_stage_approval_id,
    parse_environment_approval,
)

# A job that finished with a warning did deploy; the other results did not.
DEPLOYED_RESULTS = frozenset({"succeeded", "succeededwithissues"})

# What the Publish stage calls the register it keeps, stage attempt then job attempt.
_REGISTER_ARTIFACT = re.compile(r"publication-register-(\d+)-(\d+)")

_COMMIT = re.compile(r"^[0-9a-f]{40}$")
_TIMESTAMP = re.compile(r"^(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(?:\.(\d{1,9}))?(?:Z|\+00:00)?$")


@dataclass(frozen=True)
class RunRecord:
    """One pipeline run, as its build record describes it."""

    run_id: int
    source_branch: str
    source_version: str
    requested_for: str


def _items(payload: Any, what: str) -> List[Mapping[str, Any]]:
    """Read a list response, with or without its `{"count", "value"}` wrapper."""
    listed = payload.get("value") if isinstance(payload, Mapping) else payload
    if not isinstance(listed, list):
        raise EnvironmentApprovalError(f"The {what} response is not a list.")
    return [item for item in listed if isinstance(item, Mapping)]


def _number(value: Any) -> int:
    """A positive id, or 0. Ids arrive as JSON numbers; a bool is not one."""
    if isinstance(value, bool):
        return 0
    try:
        return max(int(value), 0)
    except (TypeError, ValueError):
        return 0


def _nested_id(record: Mapping[str, Any], key: str) -> int:
    inner = record.get(key)
    return _number(inner.get("id")) if isinstance(inner, Mapping) else 0


def _instant(value: Any) -> Tuple[str, str] | None:
    """A sortable UTC instant. Azure DevOps varies the number of fraction digits."""
    match = _TIMESTAMP.match(str(value or "").strip())
    return (match.group(1), (match.group(2) or "").ljust(9, "0")) if match else None


def find_environment_id(payload: Any, *, name: str) -> int:
    """The id of the environment with exactly this name.

    The API's `name` filter is not documented as exact, so the match is made here.
    """
    matches = [
        _number(item.get("id"))
        for item in _items(payload, "environments")
        if str(item.get("name") or "").casefold() == name.casefold()
    ]
    if len(matches) != 1 or not matches[0]:
        raise EnvironmentApprovalError(
            f"The environment {name!r} could not be found. Either it has not been created, "
            "or the build service identity cannot see it. Give that identity the Reader "
            "role on the environment.",
            details={"environment": name, "matches": len(matches)},
        )
    return matches[0]


def _finished_deployments(
    payload: Any, *, environment_id: int, definition_id: int
) -> List[Tuple[Tuple[str, str], int, str]]:
    """This pipeline's deployments to the environment: when, by which run, and how it went.

    A record with no finish time cannot be placed in order and is left out.
    """
    found = []
    for record in _items(payload, "deployment records"):
        run_id = _nested_id(record, "owner")
        finished = _instant(record.get("finishTime"))
        if (
            run_id
            and finished
            and _number(record.get("environmentId")) == environment_id
            and _nested_id(record, "definition") == definition_id
        ):
            found.append((finished, run_id, str(record.get("result") or "").casefold()))
    return found


def _newest_first(deployments: Sequence[Tuple[Tuple[str, str], int, str]]) -> List[int]:
    """The order records come back in is not documented, so they are sorted here."""
    return list(dict.fromkeys(run_id for _, run_id, _ in sorted(deployments, reverse=True)))


def deployed_run_ids(payload: Any, *, environment_id: int, definition_id: int) -> List[int]:
    """Runs of this pipeline that deployed to the environment, newest first."""
    return _newest_first([
        deployment
        for deployment in _finished_deployments(
            payload, environment_id=environment_id, definition_id=definition_id
        )
        if deployment[2] in DEPLOYED_RESULTS
    ])


def deployment_history(
    payload: Any, *, environment_id: int, definition_id: int
) -> List[Dict[str, Any]]:
    """Every run that may have written to the publication register, newest first.

    A run whose deployment failed or was cancelled counts. The register is written
    after the upload and after a refusal too, so such a run usually holds the
    newest one. `published` says whether any attempt succeeded, which none can do
    without having recorded the publish.
    """
    ran = [
        deployment
        for deployment in _finished_deployments(
            payload, environment_id=environment_id, definition_id=definition_id
        )
        if deployment[2] != "skipped"
    ]
    published = {run_id for _, run_id, result in ran if result in DEPLOYED_RESULTS}
    return [{"run_id": run_id, "published": run_id in published} for run_id in _newest_first(ran)]


def confirm_run(
    build: Any, *, run_id: int, definition_id: int, source_branch: str
) -> RunRecord:
    """Check that a build record is the run it was asked for, of this pipeline and branch."""
    if not isinstance(build, Mapping):
        raise EnvironmentApprovalError("A build response must be a JSON object.")
    found = {
        "run_id": _number(build.get("id")),
        "definition_id": _nested_id(build, "definition"),
        "source_branch": str(build.get("sourceBranch") or ""),
    }
    wanted = {
        "run_id": run_id,
        "definition_id": definition_id,
        "source_branch": source_branch,
    }
    if found != wanted:
        raise EnvironmentApprovalError(
            f"Run {run_id} is not a run of this pipeline on {source_branch}.",
            details={"found": found, "wanted": wanted},
        )
    version = str(build.get("sourceVersion") or "").strip().lower()
    if not _COMMIT.fullmatch(version):
        raise EnvironmentApprovalError(
            f"The record of run {run_id} names no commit.", details={"run_id": run_id}
        )
    requester = build.get("requestedFor")
    return RunRecord(
        run_id=run_id,
        source_branch=source_branch,
        source_version=version,
        requested_for=(
            str(requester.get("uniqueName") or "").strip()
            if isinstance(requester, Mapping)
            else ""
        ),
    )


def held_register(
    build: Any, artifacts: Any, *, run_id: int, definition_id: int, source_branch: str
) -> str:
    """The register artifact of a run's newest attempt, or nothing.

    Nothing for a run of anything but this pipeline on this branch. A pull request
    can publish an artifact under any name, and `deployment_history` lists
    deployments that failed, which a run can have without passing a check.
    """
    try:
        confirm_run(
            build, run_id=run_id, definition_id=definition_id, source_branch=source_branch
        )
    except EnvironmentApprovalError:
        return ""
    if build.get("deleted"):
        return ""
    held = [
        (int(match.group(1)), int(match.group(2)), match.group(0))
        for item in _items(artifacts, "artifacts")
        if (match := _REGISTER_ARTIFACT.fullmatch(str(item.get("name") or "")))
    ]
    return max(held)[2] if held else ""


def approved_run(
    records: Any,
    builds: Any,
    *,
    environment_id: int,
    definition_id: int,
    pull_request_id: int,
) -> RunRecord:
    """The newest run of this pull request that reached the approval environment.

    Only a run that finished cleanly counts. A partial success means something
    went wrong that nobody planned for, and its evidence is not used.
    """
    branch = f"refs/pull/{pull_request_id}/merge"
    clean = {
        _number(build.get("id")): build
        for build in _items(builds, "builds")
        if str(build.get("status") or "").casefold() == "completed"
        and str(build.get("result") or "").casefold() == "succeeded"
        and str(build.get("sourceBranch") or "") == branch
    }
    for run_id in deployed_run_ids(
        records, environment_id=environment_id, definition_id=definition_id
    ):
        if run_id in clean:
            return confirm_run(
                clean[run_id], run_id=run_id, definition_id=definition_id, source_branch=branch
            )
    raise EnvironmentApprovalError(
        f"Azure DevOps records no approved run of pull request {pull_request_id}. Publishing "
        "needs one, because this content differs from what was last published.",
        details={"pull_request_id": pull_request_id, "clean_runs": sorted(clean)},
    )


def confirm_approval(
    *,
    run: RunRecord,
    timeline: Mapping[str, Any],
    approvals: Mapping[str, Any],
    environment: str,
    stage: str,
    pull_request_id: int,
) -> Dict[str, Any]:
    """Read the approval that gated the run, as the gate's `confirmed_approval`."""
    approval = parse_environment_approval(
        approvals, approval_id=find_stage_approval_id(timeline, stage_identifier=stage)
    )
    return {
        "source": CONFIRMED_WITH_AZURE_DEVOPS,
        "pull_request_id": pull_request_id,
        "environment": environment,
        "stage": stage,
        "run_id": run.run_id,
        "requested_for": run.requested_for,
        "approval": approval.to_dict(),
    }
