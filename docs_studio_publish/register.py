"""The publication register: what was published, when, and under whose approval.

## The question this exists to answer

An auditor sampling a change asks "who approved this one". That is answerable
today, from the approval evidence, provided the pipeline artifact still exists.
The question they ask *first* is different and harder:

    Give me the population of published standards as of 30 June, and prove that
    was the population.

Answering that from git history plus pipeline artifacts is a reconstruction --
performed under time pressure, months later, by someone who may not be the person
who built any of it, using a repository whose build may no longer produce the same
bytes. This module turns it into a lookup: one file per production publish,
holding the population as it stood at that moment, in a form a spreadsheet can
open.

## What a register record is not

It is **not** an input to any control. Nothing in `approval.py` or
`ado_approval.py` imports this module, and nothing here is ever read back by the
gate. The gate recomputes the publication fingerprint from scratch and compares it
to the approval; a register that could be substituted for that recomputation would
be a way to publish content nobody approved. Guarded by
`scripts/testing/approval/test_publication_register.py`.

The dependency runs the other way, and only one way: building a record *re-runs*
`evaluate_promotion` against the same recomputed fingerprint the Publish stage
used, and refuses to record a publication the gate would not have permitted. That
is a second, independent enforcement rather than a substitute for the first.

## Why a record is not the same as a commit

`main` at commit `abc123` is what the repository held. It is not what was
published: a publish can fail, upload half a bundle, or be redirected to a scratch
site. So a record is written from the *publish evidence of the run that did the
uploading*, and only when every target reported success, the destination was the
configured production one, and no command-line redirect was in play. A failed or
partial publish is still recorded -- as an attempt, in a different place, with a
different status -- because a gap in the register with nothing explaining it is
its own audit finding.

## Tamper evidence

Each record carries the SHA-256 of the record before it, and its own digest over
everything else it says, including the full population. Editing an interior record
therefore breaks every digest after it, and `verify_register` says which one and
where. That is *evidence of tampering*, not prevention: preventing deletion is the
job of the retention label or immutability policy on the store the register lives
in, which is an organizational configuration and is documented as one in
`docs/publication_register.md`.

Provenance is attestable independently of all of that. Every record names the
Azure DevOps run id and the approval id that authorized it, and both can be
re-fetched from Azure DevOps by anyone with read access to the project. A register
that claims an approval Azure DevOps has no record of is a register that has been
tampered with, and the check needs nothing from this repository.
"""

from __future__ import annotations

import csv
import hashlib
import html
import io
import json
import os
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Mapping, Sequence, Tuple

from .errors import PublishError
from .evidence import utc_now_iso
from .fingerprint import PublicationFingerprint
from .lifecycle import STATUS_DEPRECATED, GovernancePolicy, resolve_entity_status, status_breakdown
from .targeting import ENVIRONMENT_PRODUCTION

REGISTER_VERSION = "1"

# A record describes one production publish. An attempt describes a publish that
# was tried and did not complete. They are kept apart on purpose: the register is
# read as "the population as of a date", and a half-finished upload was never a
# population.
RECORD_STATUS_PUBLISHED = "published"
RECORD_STATUS_FAILED = "failed"

# How a record joins the chain. `unlinked` is the honest reading of "there was a
# record before this one and it is not here", and it is never silently upgraded to
# `genesis` -- a second genesis is exactly what a deleted history looks like.
CHAIN_GENESIS = "genesis"
CHAIN_LINKED = "linked"
CHAIN_UNLINKED = "unlinked"

RECORDS_DIRNAME = "records"
POPULATION_DIRNAME = "population"
ATTEMPTS_DIRNAME = "attempts"
INDEX_FILENAME = "index.jsonl"
INDEX_CSV_FILENAME = "index.csv"
INDEX_HTML_FILENAME = "index.html"
README_FILENAME = "README.md"
MANIFEST_FILENAME = "manifest.json"

# What a register is. Everything else in the folder is derived from these files,
# and none of them changes once written.
_LISTED_FILE = re.compile(rf"({RECORDS_DIRNAME}|{POPULATION_DIRNAME}|{ATTEMPTS_DIRNAME})/[^/\\:]+")

# The fields of a standard that make it the control it is. Digested per standard
# so an auditor can prove the *text* of one control as of one date without
# rebuilding anything: the digest is in the record, and the same digest can be
# recomputed from the published document.
CONTROL_TEXT_FIELDS: Tuple[str, ...] = (
    "title",
    "domain",
    "severity",
    "owner_group",
    "statement",
    "statement_items",
    "verification_summary",
    "evidence_types",
    "reference_ids",
    "version",
    "is_key_control",
)

_POPULATION_COLUMNS: Tuple[str, ...] = (
    "standard_id",
    "title",
    "domain",
    "owner_group",
    "severity",
    "version",
    "lifecycle_status",
    "status_declared",
    "control_text_sha256",
    "authoritative_source",
)

_INDEX_COLUMNS: Tuple[str, ...] = (
    "sequence",
    "published_at",
    "combined_sha256",
    "adopted_standard_count",
    "approval_decision",
    "approval_id",
    "approver",
    "requested_by",
    "pull_request_id",
    "commit_sha",
    "record_sha256",
    "record_file",
    "population_file",
)

_SHA256 = re.compile(r"^[0-9a-f]{64}$")


class PublicationRegisterError(PublishError):
    """A register record could not be built, or would not have been true.

    Raised rather than returned because every caller is a pipeline step or an
    operator command whose only correct response is to stop and say so. Declared
    here rather than in `errors.py` so this module can be added without touching a
    file the approval gate also owns.
    """

    code = "publication_register_error"


def _text(value: Any) -> str:
    return str(value).strip() if value is not None else ""


def _canonical_bytes(payload: Any) -> bytes:
    """Serialize for hashing so formatting can never move a digest."""
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode(
        "utf-8"
    )


def _sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _write_csv(columns: Sequence[str], rows: Sequence[Mapping[str, Any]]) -> str:
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(
        buffer, fieldnames=list(columns), quoting=csv.QUOTE_ALL, lineterminator="\r\n"
    )
    writer.writeheader()
    for row in rows:
        writer.writerow({column: row.get(column, "") for column in columns})
    return buffer.getvalue()


def parse_instant(value: Any) -> datetime | None:
    """Parse an ISO-8601 instant, refusing one with no offset.

    Naive timestamps are rejected rather than assumed to be UTC. "As of 30 June"
    is a question whose answer can change by a day if a time zone is guessed, and
    the whole point of the register is that the answer does not depend on who is
    reading it.
    """
    text = _text(value)
    if not text:
        return None
    if text[-1] in {"Z", "z"}:
        text = f"{text[:-1]}+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(timezone.utc)


def parse_as_of(value: Any) -> datetime:
    """Read an `--as-of` argument, treating a bare date as the end of that day.

    "The population as of 30 June" means the population at the close of 30 June,
    not at midnight as it began. Reading a bare date as `00:00` would silently
    exclude everything published on the day the auditor asked about.
    """
    text = _text(value)
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        text = f"{text}T23:59:59Z"
    instant = parse_instant(text)
    if instant is None:
        raise PublicationRegisterError(
            "An as-of date must be YYYY-MM-DD, or an ISO-8601 instant carrying a UTC offset.",
            details={"as_of": _text(value)},
        )
    return instant


# -- the population ------------------------------------------------------


def control_text_digest(standard: Mapping[str, Any]) -> str:
    """Digest the fields that make a standard the control it is."""
    return _sha256_hex(
        _canonical_bytes({field_name: standard.get(field_name) for field_name in CONTROL_TEXT_FIELDS})
    )


def adopted_population(
    model: Mapping[str, Any], policy: GovernancePolicy | None = None
) -> List[Dict[str, Any]]:
    """The standards the organization was asserting as controls, at the moment of a publish.

    Deliberately the same question `targets/auditboard.py` asks -- `is_adopted`
    under the same policy -- so the register and the control export cannot
    disagree about what was asserted. If they could, the register would be
    evidence about a different system than the one an auditor is testing.

    "The same policy" means resolved the same way, not merely of the same type:
    `register_cli._governance_policy` resolves it through the target's own
    `governance_policy_config`, so a `publishing.auditboard.governance` override
    reaches this function too.
    """
    active = policy or GovernancePolicy()
    rows: List[Dict[str, Any]] = []
    for standard in model.get("standards", []):
        if not isinstance(standard, Mapping):
            continue
        resolution = resolve_entity_status(standard, active)
        # In force, as `docs_studio_publish.controls` selects: a Deprecated
        # standard is still an asserted control until it is Retired.
        if resolution.status not in (active.adopted_status, STATUS_DEPRECATED):
            continue
        rows.append(
            {
                "standard_id": _text(standard.get("id")),
                "title": _text(standard.get("title")),
                "domain": _text(standard.get("domain")),
                "owner_group": _text(standard.get("owner_group")),
                "severity": _text(standard.get("severity")),
                "version": _text(standard.get("version")),
                "lifecycle_status": resolution.status,
                "status_declared": resolution.declared,
                "control_text_sha256": control_text_digest(standard),
                "authoritative_source": _text(standard.get("source_path")),
            }
        )
    return sorted(rows, key=lambda row: row["standard_id"])


def adoption_position(
    model: Mapping[str, Any], policy: GovernancePolicy | None = None
) -> Dict[str, Any]:
    """Counts by lifecycle status, plus the vocabulary those counts were taken under.

    The policy travels with the counts because "Adopted" is a configured word.
    A register that recorded 12 adopted standards without recording which value
    counted as adopted would be unreadable the day the organization decides `Active` is
    its own word for adopted.
    """
    active = policy or GovernancePolicy()
    population = adopted_population(model, active)
    return {
        "adopted_status": active.adopted_status,
        "policy": active.to_dict(),
        "collections": {
            collection: status_breakdown(
                [e for e in model.get(collection, []) if isinstance(e, Mapping)], active
            )
            for collection in ("principles", "standards", "patterns")
        },
        "adopted_standard_count": len(population),
        "population_sha256": _sha256_hex(_canonical_bytes(population)),
    }


# -- record construction -------------------------------------------------


def _require_sha256(value: Any, field_name: str) -> str:
    cleaned = _text(value).lower()
    if not _SHA256.fullmatch(cleaned):
        raise PublicationRegisterError(
            f"{field_name} must be a 64-character SHA-256 hex digest.",
            details={"field": field_name, "value": _text(value)[:16]},
        )
    return cleaned


def summarize_publish_evidence(evidence: Mapping[str, Any]) -> Dict[str, Any]:
    """Reduce one publish evidence file to what the register needs from it.

    Reads `target.environment` and `target.overridden_fields` rather than
    inferring production from whether a site URL is filled in, because that is
    exactly the distinction `docs_studio_publish/targeting.py` exists to make
    explicit and a register that lost it would record a scratch-site publish as
    the publication of record.
    """
    if not isinstance(evidence, Mapping):
        raise PublicationRegisterError("Publish evidence must be a JSON object.")

    target = evidence.get("target") if isinstance(evidence.get("target"), Mapping) else {}
    files = evidence.get("files") if isinstance(evidence.get("files"), list) else []
    errors = evidence.get("errors") if isinstance(evidence.get("errors"), list) else []
    failed = [entry for entry in files if isinstance(entry, Mapping) and entry.get("ok") is False]

    return {
        "mode": _text(evidence.get("mode")),
        "status": _text(evidence.get("status")),
        "generated_at": _text(evidence.get("generated_at")),
        "environment": _text(target.get("environment")),
        "overridden_fields": [_text(item) for item in (target.get("overridden_fields") or [])],
        "site_url": _text(target.get("site_url")),
        "document_library": _text(target.get("document_library")),
        "remote_folder": _text(target.get("remote_folder")),
        "file_count": len(files),
        "failed_file_count": len(failed),
        "error_count": len(errors),
        "bundle_hash_sha256": _text(
            (evidence.get("package") or {}).get("bundle_hash_sha256")
            if isinstance(evidence.get("package"), Mapping)
            else ""
        ).lower(),
    }


def publish_completion_problems(summaries: Sequence[Mapping[str, Any]]) -> List[str]:
    """Every reason this set of publishes is not a publication, in auditor's words.

    Four distinct failures, kept distinct because the remedy differs and because
    "the register is missing an entry" is a question somebody will ask about each
    of them:

      * no publish happened at all;
      * a publish reported failure, or left files unuploaded -- a partial upload
        is the case this whole function exists for, since it is the one that looks
        most like success from a distance;
      * a dry run was handed in, which describes what *would* have happened;
      * the destination was not the configured production one, or a command-line
        redirect was in play, so the bytes went somewhere that is not the
        publication of record.
    """
    problems: List[str] = []
    if not summaries:
        problems.append("no publish evidence was supplied, so nothing was published")

    for index, summary in enumerate(summaries):
        label = summary.get("site_url") or summary.get("document_library") or f"target {index + 1}"
        if summary.get("mode") != "publish":
            problems.append(
                f"{label}: evidence records mode {summary.get('mode') or 'missing'!r}, not a live publish"
            )
        if summary.get("status") != "ok":
            problems.append(
                f"{label}: publish status is {summary.get('status') or 'missing'!r}"
            )
        if summary.get("failed_file_count") or summary.get("error_count"):
            problems.append(
                f"{label}: {summary.get('failed_file_count', 0)} file(s) failed to upload and "
                f"{summary.get('error_count', 0)} error(s) were recorded, so the bundle is partial"
            )
        if summary.get("environment") != ENVIRONMENT_PRODUCTION:
            problems.append(
                f"{label}: destination is recorded as "
                f"{summary.get('environment') or 'unknown'!r}, not {ENVIRONMENT_PRODUCTION!r}"
            )
        if summary.get("overridden_fields"):
            problems.append(
                f"{label}: the destination was redirected on the command line "
                f"({', '.join(summary['overridden_fields'])}), so this is not the publication of record"
            )
    return problems


def approval_summary(evidence: Mapping[str, Any]) -> Dict[str, Any]:
    """The decision facts a record carries, copied from the approval evidence.

    Copied, not derived: these are descriptive fields on the record, and none of
    them is ever compared against anything by a control. The one value that *is*
    load-bearing -- the publication fingerprint -- is taken from the fingerprint
    the publishing build recomputed, never from here.
    """
    if not isinstance(evidence, Mapping):
        raise PublicationRegisterError("Approval evidence must be a JSON object.")

    azure_devops = evidence.get("azure_devops") if isinstance(evidence.get("azure_devops"), Mapping) else {}
    approval = (
        evidence.get("azure_devops_approval")
        if isinstance(evidence.get("azure_devops_approval"), Mapping)
        else {}
    )
    return {
        "decision": _text(evidence.get("status")),
        "approval_id": _text(evidence.get("approval_id")) or _text(approval.get("approval_id")),
        "authority": _text(approval.get("authority")),
        "environment": _text(approval.get("environment")),
        "approver": _text(evidence.get("approver")),
        "requested_by": _text(evidence.get("requested_by")),
        "approver_group": _text(evidence.get("approver_group")),
        "decided_at": _text(evidence.get("decided_at")) or _text(evidence.get("attested_at")),
        "pull_request_id": azure_devops.get("pull_request_id", 0),
        "pull_request_url": _text(azure_devops.get("pull_request_url")),
        "source_commit_sha": _text(azure_devops.get("source_commit_sha")).lower(),
        "approval_run_id": _text(approval.get("run_id")) or _text(azure_devops.get("run_id")),
        "approval_run_url": _text(approval.get("run_url")) or _text(azure_devops.get("run_url")),
        "reasons": [
            _text(reason)
            for reason in ((evidence.get("governance_changes") or {}).get("reasons") or [])
            if _text(reason)
        ],
    }


def compute_record_digest(record: Mapping[str, Any]) -> str:
    """Digest everything a record says except the digest itself."""
    body = {key: value for key, value in record.items() if key != "record_sha256"}
    return _sha256_hex(_canonical_bytes(body))


def seal_record(record: Dict[str, Any]) -> Dict[str, Any]:
    record["record_sha256"] = compute_record_digest(record)
    return record


@dataclass(frozen=True)
class ChainPosition:
    """Where a new record sits relative to the ones already in the register."""

    sequence: int
    previous_record_sha256: str
    state: str
    # Runs that deployed before this one and that nothing here mentions.
    missing_runs: Tuple[Mapping[str, Any], ...] = ()

    def to_dict(self) -> Dict[str, Any]:
        joined: Dict[str, Any] = {
            "state": self.state,
            "previous_record_sha256": self.previous_record_sha256,
        }
        if self.missing_runs:
            joined["missing_runs"] = [dict(run) for run in self.missing_runs]
        return joined


def _named_as_missing(record: Mapping[str, Any]) -> List[Mapping[str, Any]]:
    return (record.get("chain") or {}).get("missing_runs") or []


def missing_runs(
    entries: Sequence[Mapping[str, Any]], history: Sequence[Mapping[str, Any]], *, run_id: str
) -> Tuple[Mapping[str, Any], ...]:
    """The runs Azure DevOps lists as deployed that the register says nothing about.

    The chain cannot show this by itself: when its beginning or its end is lost,
    what remains still verifies. `history` is every run that deployed, oldest
    first, and `entries` is the register's records and attempts. A run that
    published needs a record. One that failed needs a record or an attempt. A run
    an earlier record already named here counts as mentioned, so each is reported
    once. `run_id` is the run being recorded now.
    """
    recorded, mentioned = set(), set()
    for entry in entries:
        published = _text(entry.get("status")) == RECORD_STATUS_PUBLISHED
        own = _text((entry.get("source") or {}).get("run_id"))
        (recorded if published else mentioned).add(own)
        for run in _named_as_missing(entry):
            (recorded if run.get("published") else mentioned).add(_text(run.get("run_id")))
    return tuple(
        run
        for run in history
        if run["run_id"] != run_id
        and run["run_id"] not in recorded
        and (run["published"] or run["run_id"] not in mentioned)
    )


def chain_position(
    records: Sequence[Mapping[str, Any]], missing: Sequence[Mapping[str, Any]] = ()
) -> ChainPosition:
    """Decide the sequence and back-link for the next record.

    An empty register is `genesis`, unless `missing` names a run that published: a
    record came before this one then, and it is not here. A register whose newest
    record has no digest is `unlinked`: it can still be appended to, and
    `verify_register` reports the break rather than this function papering over it.
    """
    published = [record for record in records if _text(record.get("status")) == RECORD_STATUS_PUBLISHED]
    if not published:
        restarted = any(run["published"] for run in missing)
        return ChainPosition(
            sequence=1,
            previous_record_sha256="",
            state=CHAIN_UNLINKED if restarted else CHAIN_GENESIS,
            missing_runs=tuple(missing),
        )

    latest = max(published, key=lambda record: int(record.get("sequence", 0)))
    previous = _text(latest.get("record_sha256")).lower()
    return ChainPosition(
        sequence=int(latest.get("sequence", len(published))) + 1,
        previous_record_sha256=previous,
        state=CHAIN_LINKED if _SHA256.fullmatch(previous) else CHAIN_UNLINKED,
        missing_runs=tuple(missing),
    )


def build_publication_record(
    *,
    fingerprint: PublicationFingerprint,
    approval_evidence: Mapping[str, Any],
    publish_evidence: Sequence[Mapping[str, Any]],
    model: Mapping[str, Any],
    policy: GovernancePolicy | None = None,
    commit_sha: str,
    branch: str = "",
    repository: str = "",
    run_id: str = "",
    run_url: str = "",
    position: ChainPosition | None = None,
    published_at: str = "",
) -> Dict[str, Any]:
    """Assemble one register record, or refuse because it would not be true.

    `fingerprint` must be the one the publishing build recomputed for itself. It
    is not read out of the approval evidence, for the same reason
    `evaluate_promotion` does not: a record whose fingerprint came from the
    approval would say the approval matched itself.
    """
    summaries = [summarize_publish_evidence(item) for item in publish_evidence]
    problems = publish_completion_problems(summaries)
    if problems:
        raise PublicationRegisterError(
            "This run did not complete a production publish, so it is not a publication. "
            "Record it as an attempt instead.",
            details={"problems": problems},
        )

    slot = position or ChainPosition(sequence=1, previous_record_sha256="", state=CHAIN_GENESIS)
    active = policy or GovernancePolicy()
    population = adopted_population(model, active)

    record = {
        "record_version": REGISTER_VERSION,
        "sequence": int(slot.sequence),
        "status": RECORD_STATUS_PUBLISHED,
        "published_at": published_at or utc_now_iso(),
        "publication": {
            "combined_sha256": _require_sha256(fingerprint.combined_sha256, "combined_sha256"),
            "content_sha256": _text(fingerprint.content_sha256).lower(),
            "render_sha256": _text(fingerprint.render_sha256).lower(),
            "presentation_sha256": _text(fingerprint.presentation_sha256).lower(),
            "model_schema_version": _text(model.get("schema_version")),
            "model_generated_at": _text(model.get("generated_at")),
            "counts": {
                collection: len(model.get(collection, []) or [])
                for collection in ("principles", "standards", "patterns")
            },
        },
        "approval": approval_summary(approval_evidence),
        "source": {
            "commit_sha": _text(commit_sha).lower(),
            "branch": _text(branch),
            "repository": _text(repository),
            "run_id": _text(run_id),
            "run_url": _text(run_url),
        },
        "targets": summaries,
        "adoption": adoption_position(model, active),
        "population": population,
        "chain": slot.to_dict(),
    }
    return seal_record(record)


def build_attempt_record(
    *,
    reason: str,
    problems: Sequence[str] = (),
    combined_sha256: str = "",
    commit_sha: str = "",
    run_id: str = "",
    run_url: str = "",
    publish_evidence: Sequence[Mapping[str, Any]] = (),
    attempted_at: str = "",
) -> Dict[str, Any]:
    """Record a publish that was tried and is not a publication.

    Written so that a gap in the register has something beside it explaining the
    gap. An attempt is never chained and never appears in a population lookup:
    it is the record of an absence, not a publication with a caveat.
    """
    record = {
        "record_version": REGISTER_VERSION,
        "status": RECORD_STATUS_FAILED,
        "attempted_at": attempted_at or utc_now_iso(),
        "reason": _text(reason),
        "problems": [_text(problem) for problem in problems if _text(problem)],
        "publication": {"combined_sha256": _text(combined_sha256).lower()},
        "source": {
            "commit_sha": _text(commit_sha).lower(),
            "run_id": _text(run_id),
            "run_url": _text(run_url),
        },
        "targets": [summarize_publish_evidence(item) for item in publish_evidence],
    }
    return seal_record(record)


# -- reading the register ------------------------------------------------


def index_row(record: Mapping[str, Any]) -> Dict[str, Any]:
    """One record reduced to the line an auditor scans, and nothing more."""
    approval = record.get("approval") or {}
    publication = record.get("publication") or {}
    adoption = record.get("adoption") or {}
    source = record.get("source") or {}
    return {
        "sequence": int(record.get("sequence", 0)),
        "published_at": _text(record.get("published_at")),
        "combined_sha256": _text(publication.get("combined_sha256")),
        "adopted_standard_count": int(adoption.get("adopted_standard_count", 0)),
        "approval_decision": _text(approval.get("decision")),
        "approval_id": _text(approval.get("approval_id")),
        "approver": _text(approval.get("approver")),
        "requested_by": _text(approval.get("requested_by")),
        "pull_request_id": approval.get("pull_request_id", 0),
        "commit_sha": _text(source.get("commit_sha")),
        "record_sha256": _text(record.get("record_sha256")),
        "record_file": f"{RECORDS_DIRNAME}/{record_stem(record)}.json",
        "population_file": f"{POPULATION_DIRNAME}/{record_stem(record)}.adopted_standards.csv",
    }


def record_stem(record: Mapping[str, Any]) -> str:
    """A filename that sorts chronologically and names what it holds.

    Sequence first so a directory listing is the register in order, then the
    date so a human scanning a document library can find "around June" without
    opening anything, then the fingerprint so two records can never collide.
    """
    sequence = int(record.get("sequence", 0))
    published = _text(record.get("published_at"))[:10] or "unknown-date"
    digest = _text((record.get("publication") or {}).get("combined_sha256"))[:12] or "nofingerprint"
    return f"{sequence:05d}-{published}-{digest}"


def population_as_of(
    records: Sequence[Mapping[str, Any]], as_of: datetime
) -> Mapping[str, Any] | None:
    """The record that was in force at an instant, or nothing if none was.

    "In force" means the most recent publication at or before the instant. A
    publication later that day does not count, and an empty answer is returned
    rather than the nearest record: "nothing had been published yet" is a true
    and useful answer, and substituting the first later publication would be a
    lie about a date.
    """
    candidates = []
    for record in records:
        if _text(record.get("status")) != RECORD_STATUS_PUBLISHED:
            continue
        published = parse_instant(record.get("published_at"))
        if published is not None and published <= as_of:
            candidates.append((published, int(record.get("sequence", 0)), record))
    if not candidates:
        return None
    return max(candidates, key=lambda entry: (entry[0], entry[1]))[2]


def history_gaps(records: Sequence[Mapping[str, Any]]) -> List[str]:
    """Runs the register knows it holds nothing about, in an auditor's words."""
    return [
        f"record {int(record.get('sequence', 0)):05d}: run {_text(run.get('run_id'))} "
        + (
            "published before this, and this register holds no record of it"
            if run.get("published")
            else "deployed before this and failed, and this register does not say what it uploaded"
        )
        for record in records
        for run in _named_as_missing(record)
    ]


def verify_register(records: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    """Recompute every digest and every link, and say precisely what is wrong.

    Five things are checked, and each failure names the record it belongs to so
    the answer to "has this been altered" is a location rather than a verdict:
    the record digest, the population digest inside it, the sequence, the
    back-link, and the ordering of publication times.

    `gaps` is separate from `problems`. A gap is something a record says about
    the runs before it, so it is not evidence that anything was altered, and the
    run that found it has already reported it.
    """
    published = sorted(
        (record for record in records if _text(record.get("status")) == RECORD_STATUS_PUBLISHED),
        key=lambda record: int(record.get("sequence", 0)),
    )
    problems: List[str] = []
    previous: Mapping[str, Any] | None = None

    for position, record in enumerate(published, start=1):
        sequence = int(record.get("sequence", 0))
        label = f"record {sequence:05d}"

        stored = _text(record.get("record_sha256")).lower()
        recomputed = compute_record_digest(record)
        if stored != recomputed:
            problems.append(
                f"{label}: record_sha256 does not match the record's own contents "
                f"(stored {stored[:12]}..., recomputed {recomputed[:12]}...)"
            )

        adoption = record.get("adoption") or {}
        population = record.get("population") or []
        if _text(adoption.get("population_sha256")) != _sha256_hex(_canonical_bytes(population)):
            problems.append(f"{label}: the population does not match its recorded digest")
        if int(adoption.get("adopted_standard_count", -1)) != len(population):
            problems.append(
                f"{label}: adopted_standard_count says "
                f"{adoption.get('adopted_standard_count')} and the population holds {len(population)}"
            )

        if sequence != position:
            problems.append(
                f"{label}: sequence is not contiguous -- expected {position:05d}. "
                "A missing sequence means a record was removed."
            )

        chain = record.get("chain") or {}
        back_link = _text(chain.get("previous_record_sha256")).lower()
        if previous is None:
            if back_link:
                problems.append(f"{label}: the first record links back to something not in the register")
        else:
            # Compared against the previous record's *recomputed* digest, not the
            # value stored on it. Editing an interior record then breaks both its
            # own digest and every link after it, which is the property that makes
            # this a chain. Comparing against the stored value would leave a
            # quietly edited record with an intact-looking chain behind it.
            expected = compute_record_digest(previous)
            if back_link != expected:
                problems.append(
                    f"{label}: links back to {back_link[:12] or '<nothing>'}... but the record "
                    f"before it digests to {expected[:12]}..."
                )
            earlier = parse_instant(previous.get("published_at"))
            current = parse_instant(record.get("published_at"))
            if earlier and current and current < earlier:
                problems.append(f"{label}: published_at goes backwards from the record before it")
        previous = record

    return {
        "ok": not problems,
        "record_count": len(published),
        "attempt_count": sum(
            1 for record in records if _text(record.get("status")) == RECORD_STATUS_FAILED
        ),
        "head_sequence": int(published[-1].get("sequence", 0)) if published else 0,
        "head_record_sha256": _text(published[-1].get("record_sha256")) if published else "",
        "gaps": history_gaps(published),
        "problems": problems,
    }


# -- rendering for a reader who does not have this code ------------------


def render_population_csv(record: Mapping[str, Any]) -> str:
    return _write_csv(_POPULATION_COLUMNS, record.get("population") or [])


def render_index_csv(records: Sequence[Mapping[str, Any]]) -> str:
    rows = [index_row(record) for record in records if _text(record.get("status")) == RECORD_STATUS_PUBLISHED]
    return _write_csv(_INDEX_COLUMNS, sorted(rows, key=lambda row: row["sequence"]))


def render_index_jsonl(records: Sequence[Mapping[str, Any]]) -> str:
    rows = [index_row(record) for record in records if _text(record.get("status")) == RECORD_STATUS_PUBLISHED]
    lines = [
        json.dumps(row, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        for row in sorted(rows, key=lambda row: row["sequence"])
    ]
    return "\n".join(lines) + ("\n" if lines else "")


def render_index_html(records: Sequence[Mapping[str, Any]], *, attempts: Sequence[Mapping[str, Any]] = ()) -> str:
    """A page that answers the auditor's question without any tooling at all.

    Deliberately one self-contained file with no scripts, no stylesheet link and
    no fonts to fetch: it has to render from a document library, from a network
    share, and from a USB stick handed to an external auditor in five years.
    """
    rows = sorted(
        (index_row(record) for record in records if _text(record.get("status")) == RECORD_STATUS_PUBLISHED),
        key=lambda row: row["sequence"],
        reverse=True,
    )

    def cell(value: Any) -> str:
        return html.escape(str(value))

    body = [
        "<!DOCTYPE html>",
        '<html lang="en"><head><meta charset="utf-8">',
        "<title>Publication register</title>",
        "<style>body{font-family:Segoe UI,Calibri,sans-serif;margin:2rem;color:#1f2937}"
        "table{border-collapse:collapse;width:100%;font-size:0.9rem}"
        "th,td{border:1px solid #d1d5db;padding:0.4rem 0.6rem;text-align:left;vertical-align:top}"
        "th{background:#1e3a8a;color:#fff}code{font-family:Consolas,monospace;font-size:0.85em}"
        "</style></head><body>",
        "<h1>Publication register</h1>",
        "<p>One row per production publish of the governance content, newest first. "
        "To answer <em>what was the published population on a given date</em>, find the "
        "newest row whose <strong>published at</strong> is on or before that date and open "
        "its population file.</p>",
        f"<p>{len(rows)} publication(s) recorded.</p>",
        "<table><thead><tr>"
        "<th>#</th><th>Published at (UTC)</th><th>Adopted standards</th>"
        "<th>Approval</th><th>Approver</th><th>Author</th><th>Pull request</th>"
        "<th>Publication fingerprint</th><th>Files</th></tr></thead><tbody>",
    ]
    for row in rows:
        body.append(
            "<tr>"
            f"<td>{row['sequence']:05d}</td>"
            f"<td>{cell(row['published_at'])}</td>"
            f"<td>{row['adopted_standard_count']}</td>"
            f"<td>{cell(row['approval_decision'])}<br><code>{cell(row['approval_id'])}</code></td>"
            f"<td>{cell(row['approver'])}</td>"
            f"<td>{cell(row['requested_by'])}</td>"
            f"<td>{cell(row['pull_request_id'])}</td>"
            f"<td><code>{cell(row['combined_sha256'][:16])}…</code></td>"
            f"<td><a href=\"{cell(row['record_file'])}\">record</a> · "
            f"<a href=\"{cell(row['population_file'])}\">population</a></td>"
            "</tr>"
        )
    body.append("</tbody></table>")

    gaps = history_gaps(records)
    if gaps:
        body.append("<h2>Runs with no record</h2>")
        body.append(
            "<p>These runs deployed to production, and nothing else here describes them. "
            "For a date between such a run and the record that names it, the table above "
            "may give the wrong population. Look for the run's own record in the "
            "evidence library.</p>"
        )
        body.append("<ul>" + "".join(f"<li>{cell(gap)}</li>" for gap in gaps) + "</ul>")

    if attempts:
        body.append("<h2>Publishes that did not complete</h2>")
        body.append(
            "<p>These runs attempted a publish and did not finish one. They are not "
            "publications and are not part of any population. They are recorded so that "
            "a gap between sequence numbers, or a date with no publication, has an "
            "explanation beside it.</p>"
        )
        body.append("<table><thead><tr><th>Attempted at (UTC)</th><th>Reason</th><th>Run</th></tr></thead><tbody>")
        for attempt in attempts:
            source = attempt.get("source") or {}
            body.append(
                "<tr>"
                f"<td>{cell(_text(attempt.get('attempted_at')))}</td>"
                f"<td>{cell(_text(attempt.get('reason')))}</td>"
                f"<td>{cell(_text(source.get('run_id')))}</td>"
                "</tr>"
            )
        body.append("</tbody></table>")

    body.append("</body></html>")
    return "\n".join(body) + "\n"


def render_readme(records: Sequence[Mapping[str, Any]]) -> str:
    """How to read and how to check this register, written for someone without the repo."""
    verification = verify_register(records)
    gaps: List[str] = []
    if verification["gaps"]:
        gaps = [
            "## Runs with no record",
            "",
            "These runs deployed to production, and nothing else here describes them. For a",
            "date between such a run and the record that names it, the steps below may give",
            "the wrong population. Look for the run's own record in the evidence library.",
            "",
            *(f"- {gap}" for gap in verification["gaps"]),
            "",
        ]
    return "\n".join(
        [
            "# Publication register",
            "",
            "This directory is the record of what was published, when, and under whose",
            "approval. It is written by the governance publishing pipeline after a publish",
            "completes, and never by hand.",
            "",
            f"Records: {verification['record_count']}. "
            f"Incomplete publishes recorded as attempts: {verification['attempt_count']}.",
            "",
            *gaps,
            "## Answering \"what was the published population on <date>\"",
            "",
            "1. Open `index.csv` in a spreadsheet, or `index.html` in a browser.",
            "2. Find the last row whose `published_at` is on or before the date you were",
            "   asked about. That publication was the one in force on that date.",
            "3. Open the `population_file` named on that row. It lists every standard that",
            "   was adopted -- that is, asserted as a control -- at that moment, with its",
            "   owner, severity, version and a digest of its control text.",
            "",
            "No software from this repository is needed for any of those three steps.",
            "",
            "## Checking that a record has not been altered",
            "",
            "Each record in `records/` carries `record_sha256`, the SHA-256 of the record",
            "with that one field removed, and `chain.previous_record_sha256`, the digest of",
            "the record before it. Editing any record therefore breaks its own digest and",
            "the back-link of every record after it.",
            "",
            "Two checks need nothing but a hash tool:",
            "",
            "- recompute a record's digest and compare it with `record_sha256`;",
            "- confirm each record's `chain.previous_record_sha256` equals the previous",
            "  record's `record_sha256`.",
            "",
            "## Checking provenance against Azure DevOps",
            "",
            "Every record names the approval that authorized it and the pipeline run that",
            "performed it. Both are held by Azure DevOps, not by this directory, and can be",
            "re-fetched by anyone with read access to the project:",
            "",
            "```http",
            "GET {collection}/{project}/_apis/pipelines/approvals/{approval_id}?$expand=steps&api-version=7.1",
            "```",
            "",
            "A record naming an approval Azure DevOps has no trace of, or naming a different",
            "approver than Azure DevOps reports, is a record that has been tampered with.",
            "",
            "## What is deliberately not here",
            "",
            "This register records publications. It is not the approval evidence and does",
            "not replace it: the approval decision, the approver, and the rejection history",
            "are held by Azure DevOps against the run and the approval id. This register",
            "points at those, so that the two can be compared rather than one being trusted.",
            "",
        ]
    )


# -- the store -----------------------------------------------------------


@dataclass
class RegisterStore:
    """A register held as a directory of files, appended to and never rewritten.

    Append-only is enforced by construction rather than by convention: a record
    file is written once and `append` refuses a sequence or a filename that
    already exists. The derived indexes (`index.csv`, `index.jsonl`,
    `index.html`, `README.md`) are regenerated from the records on every append,
    because the records are the register and an index that disagreed with them
    would be a second, weaker source of truth.
    """

    root: Path

    @property
    def records_dir(self) -> Path:
        return self.root / RECORDS_DIRNAME

    @property
    def population_dir(self) -> Path:
        return self.root / POPULATION_DIRNAME

    @property
    def attempts_dir(self) -> Path:
        return self.root / ATTEMPTS_DIRNAME

    def _read_dir(self, directory: Path) -> List[Dict[str, Any]]:
        if not directory.is_dir():
            return []
        loaded: List[Dict[str, Any]] = []
        for path in sorted(directory.glob("*.json")):
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                raise PublicationRegisterError(
                    f"Register file is unreadable: {path.name}",
                    details={"path": str(path), "reason": str(exc)},
                ) from exc
            if not isinstance(payload, dict):
                raise PublicationRegisterError(
                    f"Register file is not a JSON object: {path.name}",
                    details={"path": str(path)},
                )
            loaded.append(payload)
        return loaded

    def records(self) -> List[Dict[str, Any]]:
        return sorted(self._read_dir(self.records_dir), key=lambda record: int(record.get("sequence", 0)))

    def attempts(self) -> List[Dict[str, Any]]:
        return self._read_dir(self.attempts_dir)

    def next_position(
        self, history: Sequence[Mapping[str, Any]] = (), *, run_id: str = ""
    ) -> ChainPosition:
        records = self.records()
        return chain_position(
            records, missing_runs([*records, *self.attempts()], history, run_id=run_id)
        )

    def continue_from(self, source: Path) -> None:
        """Start this register as a copy of an earlier one, if all of it is there.

        A download can stop part way and leave files behind. Continuing from those
        would lose records with nothing to show for it, so each file the earlier
        register listed has to be present and unchanged. A file it did not list was
        still being written when its run stopped, and is left behind.
        """
        try:
            listed = json.loads((source / MANIFEST_FILENAME).read_text(encoding="utf-8"))["files"]
            arrived = {
                name: (source / name).read_bytes() for name in listed if _LISTED_FILE.fullmatch(name)
            }
            damaged = [
                name for name in listed
                if name not in arrived or _sha256_hex(arrived[name]) != listed[name]
            ]
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise PublicationRegisterError(
                "The earlier register did not arrive whole.",
                details={"source": str(source), "reason": str(exc)},
            ) from exc
        if damaged:
            raise PublicationRegisterError(
                "The earlier register did not arrive whole.",
                details={"source": str(source), "damaged": damaged},
            )
        for name, data in arrived.items():
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        self.write_indexes()

    def _write_manifest(self) -> None:
        """List what `continue_from` has to find.

        Replaced in one step, so a run that is stopped here leaves the old list or
        the new one, and never part of one.
        """
        files = {
            path.relative_to(self.root).as_posix(): _sha256_hex(path.read_bytes())
            for directory in (self.records_dir, self.population_dir, self.attempts_dir)
            if directory.is_dir()
            for path in sorted(directory.iterdir())
        }
        unfinished = self.root / f"{MANIFEST_FILENAME}.tmp"
        unfinished.write_text(json.dumps({"files": files}, indent=2), encoding="utf-8")
        os.replace(unfinished, self.root / MANIFEST_FILENAME)

    def append(self, record: Mapping[str, Any]) -> Dict[str, Any]:
        stem = record_stem(record)
        record_path = self.records_dir / f"{stem}.json"
        if record_path.exists():
            raise PublicationRegisterError(
                "A register record with this sequence and fingerprint already exists. The "
                "register is append-only; it is never rewritten in place.",
                details={"path": str(record_path)},
            )
        existing = {int(item.get("sequence", 0)) for item in self.records()}
        if int(record.get("sequence", 0)) in existing:
            raise PublicationRegisterError(
                "A register record already occupies this sequence number.",
                details={"sequence": record.get("sequence")},
            )

        self.records_dir.mkdir(parents=True, exist_ok=True)
        self.population_dir.mkdir(parents=True, exist_ok=True)
        record_path.write_text(json.dumps(record, indent=2, ensure_ascii=False), encoding="utf-8")
        population_path = self.population_dir / f"{stem}.adopted_standards.csv"
        population_path.write_text(render_population_csv(record), encoding="utf-8", newline="")

        self.write_indexes()
        return {
            "record_path": str(record_path),
            "population_path": str(population_path),
            "sequence": int(record.get("sequence", 0)),
            "record_sha256": _text(record.get("record_sha256")),
        }

    def append_attempt(self, record: Mapping[str, Any]) -> Dict[str, Any]:
        self.attempts_dir.mkdir(parents=True, exist_ok=True)
        stamp = _text(record.get("attempted_at")).replace(":", "").replace("-", "")
        digest = _text(record.get("record_sha256"))[:12]
        path = self.attempts_dir / f"attempt-{stamp or 'undated'}-{digest}.json"
        path.write_text(json.dumps(record, indent=2, ensure_ascii=False), encoding="utf-8")
        self.write_indexes()
        return {"attempt_path": str(path)}

    def write_indexes(self) -> None:
        records = self.records()
        attempts = self.attempts()
        self.root.mkdir(parents=True, exist_ok=True)
        (self.root / INDEX_FILENAME).write_text(render_index_jsonl(records), encoding="utf-8", newline="")
        (self.root / INDEX_CSV_FILENAME).write_text(render_index_csv(records), encoding="utf-8", newline="")
        (self.root / INDEX_HTML_FILENAME).write_text(
            render_index_html(records, attempts=attempts), encoding="utf-8", newline=""
        )
        (self.root / README_FILENAME).write_text(render_readme(records), encoding="utf-8", newline="")
        self._write_manifest()

    def files(self) -> List[Path]:
        """Every file in the register, for a caller that has to copy it somewhere."""
        if not self.root.is_dir():
            return []
        return sorted(path for path in self.root.rglob("*") if path.is_file())
