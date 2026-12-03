"""The publication register: what was published, when, where, and as what.

An auditor's first question is not who approved one standard but which
standards were in force on the thirtieth of June, and proof of it. Answered
from git history and old build logs, that is a reconstruction months later
by someone who did not build any of it. Answered from the register, it is a
lookup: one file per publication, holding the population as it stood (every
record's id, status, version and the digest of its text), in the content
repository, committed like everything else.

Records are appended, never rewritten. Each carries the digest of the one
before it and a digest of itself, so a record edited after the fact, or one
taken out of the middle, shows when `verify` recomputes the chain. The
register is written after a publish and read by nothing that decides one:
the gate recomputes everything from the content each time, so a register
that could be edited could not be used to publish anything.
"""

from __future__ import annotations

import csv
import datetime as dt
import io
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from .fingerprint import canonical, sha256

FORMAT = "governance-publication/1"
RECORDS = "publications"
README = """# Publication register

One file per publication under `publications/`, named by its sequence, its
date and its target, and `index.csv` listing them, written by
terrane-governance. Each file holds the population that was published: every
record's id, kind, title, governed status, the status its document stated,
its version, the SHA-256 of its resolved text and the board sign-off that
approved that text, if one did (`signoffs/`).

The records are a chain. Each names the digest of the record before it
(`previous_sha256`) and carries a digest of everything it says
(`record_sha256`, over the record without that field, as canonical JSON:
keys sorted, no spaces, UTF-8). To check the register without the tool,
recompute each digest and follow the links; with it:

    terrane-governance register verify

and to read the population in force at an instant:

    terrane-governance register as-of 2026-06-30
"""


class RegisterError(ValueError):
    pass


@dataclass
class Entry:
    path: Path
    record: dict


#: The one way an instant is written: ISO 8601's extended form with its
#: offset. Python 3.11 reads the basic form too and 3.10 does not, so a
#: record a newer interpreter accepted could stop a register read on an
#: older one; what is not this shape is refused before it is stored.
INSTANT = re.compile(r"^(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2}(?::\d{2}(?:\.\d{1,6})?)?)(Z|[+-]\d{2}:\d{2})$")
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def parse_instant(text: str) -> dt.datetime:
    """An instant written with its offset."""
    text = str(text).strip()
    m = INSTANT.match(text)
    if not m:
        if re.match(r"^\d{4}-\d{2}-\d{2}T[\d:.]+$", text):
            raise RegisterError("%s names no offset; write it as UTC (Z) or with its offset" % text)
        raise RegisterError("%s is not an instant: write it as 2026-06-30T12:00:00Z or with its offset" % text)
    try:
        return dt.datetime.fromisoformat("%sT%s%s" % (m.group(1), m.group(2), m.group(3).replace("Z", "+00:00")))
    except ValueError as exc:
        raise RegisterError("%s is not an instant: %s" % (text, exc)) from None


def normalize_instant(text: str) -> str:
    """An instant as the register stores it: UTC, written with Z."""
    value = parse_instant(text).astimezone(dt.timezone.utc)
    return value.isoformat().replace("+00:00", "Z")


def end_of(text: str) -> Tuple[dt.datetime, bool]:
    """The bound an as-of question sets, and whether it is exclusive: a bare
    date asks about the whole of that day, so it ends before the next
    day's first instant (a record at 23:59:59.5 is in it); an instant is
    itself the bound."""
    text = str(text).strip()
    if DATE.match(text):
        day = dt.date.fromisoformat(text) + dt.timedelta(days=1)
        return dt.datetime(day.year, day.month, day.day, tzinfo=dt.timezone.utc), True
    return parse_instant(text), False


def _no_duplicates(pairs):
    """A JSON object whose keys are each given once: a record with a second
    `status` key reads as the last one, and would verify while saying two
    things."""
    seen = {}
    for key, value in pairs:
        if key in seen:
            raise RegisterError("the key %r is given twice" % key)
        seen[key] = value
    return seen


def record_digest(record: dict) -> str:
    body = {k: v for k, v in record.items() if k != "record_sha256"}
    return sha256(canonical(body))


def population(build) -> List[dict]:
    by_id = build.corpus.by_id()
    out = []
    for rid in sorted(by_id):
        r = by_id[rid]
        status = build.statuses[rid]
        res = build.resolved.get(rid)
        st = (build.standings or {}).get(rid)
        out.append({"id": rid, "kind": r.kind, "title": r.title, "status": status.governed,
                    "status_declared": status.declared, "version": r.version,
                    "text_sha256": res.sha256 if res is not None else "",
                    "signoff": st.signoff.id if st is not None and st.approved else ""})
    return out


class Register:
    def __init__(self, folder: Path):
        self.folder = Path(folder)
        self.records_dir = self.folder / RECORDS

    def entries(self) -> List[Entry]:
        if not self.records_dir.is_dir():
            return []
        out = []
        for path in sorted(self.records_dir.glob("*.json")):
            try:
                out.append(Entry(path, json.loads(path.read_text(encoding="utf-8"),
                                                  object_pairs_hook=_no_duplicates)))
            except (ValueError, RegisterError) as exc:
                raise RegisterError("%s does not read: %s" % (path.name, exc)) from None
        return out

    def next_record(self, build, target: str, destination: str, published_at: Optional[str] = None,
                    drawn_by: str = "") -> dict:
        entries = self.entries()
        last = entries[-1].record if entries else None
        record = {
            "format": FORMAT,
            "sequence": (int(last["sequence"]) + 1) if last else 1,
            "previous_sha256": last["record_sha256"] if last else "",
            "published_at": normalize_instant(published_at) if published_at else utc_now(),
            "date": build.date,
            "target": target,
            "destination": destination,
            "commit": build.commit,
            "tool": "terrane-governance %s" % _version(),
            "drawn_by": drawn_by,
            "fingerprint": dict(build.fingerprint),
            "findings": {"errors": build.errors, "warnings": build.warnings},
            "status": dict(build.model["status"]),
            "population": population(build),
        }
        parse_instant(record["published_at"])
        if last and parse_instant(record["published_at"]) < parse_instant(last["published_at"]):
            raise RegisterError("this publication is dated %s, before the last one in the register (%s)" % (
                record["published_at"], last["published_at"]))
        record["record_sha256"] = record_digest(record)
        return record

    def append(self, record: dict) -> Path:
        problems = self.verify()
        if problems:
            raise RegisterError("the register does not verify, so nothing is added to it:\n  " + "\n  ".join(problems))
        # The record must follow the register as it is now, not as it was
        # when the record was made: two publishes prepared side by side would
        # otherwise both be added, and break the chain for every one after.
        entries = self.entries()
        last = entries[-1].record if entries else None
        if record.get("sequence") != len(entries) + 1 or \
                record.get("previous_sha256", "") != (last["record_sha256"] if last else ""):
            raise RegisterError("the register gained a publication since this one was prepared; publish again")
        if record.get("record_sha256") != record_digest(record):
            raise RegisterError("the record's digest does not match what it says")
        self.records_dir.mkdir(parents=True, exist_ok=True)
        name = "%04d-%s-%s.json" % (record["sequence"], record["published_at"][:10], record["target"])
        path = self.records_dir / name
        if path.exists():
            raise RegisterError("%s is already in the register" % path.name)
        path.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
        self.write_index()
        readme = self.folder / "README.md"
        if not readme.exists():
            readme.write_text(README, encoding="utf-8", newline="\n")
        return path

    def write_index(self) -> None:
        rows = [index_row(e.record) for e in self.entries()]
        buffer = io.StringIO()
        writer = csv.DictWriter(buffer, fieldnames=INDEX_FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
        (self.folder / "index.csv").write_text(buffer.getvalue(), encoding="utf-8", newline="\n")

    def verify(self) -> List[str]:
        """Every digest recomputed and every link followed; what is wrong,
        in words, or nothing."""
        problems: List[str] = []
        previous = ""
        for n, entry in enumerate(self.entries(), 1):
            record, name = entry.record, entry.path.name
            if record.get("format") != FORMAT:
                problems.append("%s: not a %s record" % (name, FORMAT))
                continue
            if record.get("record_sha256") != record_digest(record):
                problems.append("%s: its digest does not match what it says; it was changed after it was written"
                                % name)
            if int(record.get("sequence", 0)) != n:
                problems.append("%s: sequence %s where %d was expected; a record is missing or out of place" % (
                    name, record.get("sequence"), n))
            if record.get("previous_sha256", "") != previous:
                problems.append("%s: it does not follow the record before it" % name)
            previous = record.get("record_sha256", "")
        problems.extend(self._index_problems())
        return problems

    def _index_problems(self) -> List[str]:
        """`index.csv` against the records: the chain cannot show its own
        last record taken away, but the index written beside it still
        lists it. (Both removed together leave a shorter, valid register;
        only a copy kept elsewhere, the repository's history, shows that.)"""
        path = self.folder / "index.csv"
        entries = self.entries()
        if not path.is_file():
            return ["index.csv is missing beside %d publication%s" % (len(entries), "" if len(entries) == 1 else "s")
                    ] if entries else []
        with path.open(newline="", encoding="utf-8") as handle:
            rows = [(row.get("sequence", ""), row.get("record_sha256", "")) for row in csv.DictReader(handle)]
        records = [(str(e.record.get("sequence", "")), e.record.get("record_sha256", "")) for e in entries]
        if rows != records:
            listed = {r[0] for r in rows}
            held = {r[0] for r in records}
            gone = sorted(listed - held, key=lambda s: int(s) if s.isdigit() else 0)
            if gone:
                return ["index.csv lists publication%s %s, which %s no longer in publications/" % (
                    "" if len(gone) == 1 else "s", ", ".join(gone), "is" if len(gone) == 1 else "are")]
            return ["index.csv does not list the publications as they are; it was edited, or written before the "
                    "last one"]
        return []

    def as_of(self, when: str, target: Optional[str] = None) -> Optional[dict]:
        """The publication in force at an instant, or at the end of a day:
        the last one by then, of the target named, or of any."""
        bound, exclusive = end_of(when)
        found = None
        for entry in self.entries():
            record = entry.record
            if target and record.get("target") != target:
                continue
            at = parse_instant(record["published_at"])
            if at < bound or (not exclusive and at == bound):
                found = record
        return found


INDEX_FIELDS = ["sequence", "published_at", "target", "destination", "commit", "records", "adopted",
                "content_sha256", "publication_sha256", "record_sha256"]


def index_row(record: dict) -> Dict[str, str]:
    return {"sequence": str(record["sequence"]), "published_at": record["published_at"],
            "target": record["target"], "destination": record["destination"], "commit": record.get("commit", ""),
            "records": str(len(record.get("population") or [])),
            "adopted": str((record.get("status") or {}).get("Adopted", 0)),
            "content_sha256": (record.get("fingerprint") or {}).get("content_sha256", ""),
            "publication_sha256": (record.get("fingerprint") or {}).get("publication_sha256", ""),
            "record_sha256": record.get("record_sha256", "")}


def population_csv(record: dict) -> str:
    buffer = io.StringIO()
    fields = ["id", "kind", "title", "status", "status_declared", "version", "text_sha256", "signoff"]
    writer = csv.DictWriter(buffer, fieldnames=fields, lineterminator="\n")
    writer.writeheader()
    for row in record.get("population") or []:
        writer.writerow({k: row.get(k, "") for k in fields})
    return buffer.getvalue()


def _version() -> str:
    from . import __version__
    return __version__


def summary_line(record: dict) -> str:
    fp = record.get("fingerprint") or {}
    return "%4d  %s  %-8s %4d records, %d adopted  content %s  %s" % (
        record["sequence"], record["published_at"], record["target"], len(record.get("population") or []),
        (record.get("status") or {}).get("Adopted", 0), fp.get("content_sha256", "")[:12], record["destination"])
