"""The baseline: the text and status each record had when approval kinds began.

Records approved before the register took kinds keep the approvals they had
at the status they held then. `signoff baseline` writes, once, the full-text
fingerprint and governed status of each record that has no sign-off in the
register; a record whose present text still matches its entry is covered for
the kinds the rules require for the entry's status, until its text changes. A
Draft entry covers nothing.

The file is written once and never added to or edited. It is still a file in
the repository that a pull request could change, so it is read defensively:
what does not read is a problem, and exempts nothing.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterable, List, Optional

from .lifecycle import VOCABULARY
from .register import RegisterError, _no_duplicates, utc_now

FORMAT = "governance-baseline/1"
_HASH = re.compile(r"^[0-9a-f]{64}$")


class BaselineError(ValueError):
    pass


@dataclass(frozen=True)
class Entry:
    #: The full-text fingerprint the record was baselined on.
    sha256: str
    #: Its governed status then (lifecycle VOCABULARY).
    status: str


@dataclass
class Baseline:
    path: Optional[Path]
    records: Dict[str, Entry] = field(default_factory=dict)
    problems: List[str] = field(default_factory=list)


def read_baseline(config, known: Iterable[str]) -> Baseline:
    path = config.path("baseline")
    out = Baseline(path)
    if path is None or not path.is_file():
        return out
    rel = config.rel(path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_no_duplicates)
    except (ValueError, OSError, RegisterError) as exc:
        out.problems.append("%s does not read: %s" % (rel, exc))
        return out
    if not isinstance(data, dict) or data.get("format") != FORMAT:
        out.problems.append("%s is not a %s file" % (rel, FORMAT))
        return out
    records = data.get("records")
    if not isinstance(records, dict):
        out.problems.append("%s has no records mapping" % rel)
        return out
    bad = [str(rid) for rid, value in records.items() if not _entry_ok(value)]
    if bad:
        out.problems.append("%s: %s not {sha256: a SHA-256, status: one of %s}: %s" % (
            rel, "an entry is" if len(bad) == 1 else "entries are", ", ".join(VOCABULARY), ", ".join(sorted(bad))))
        return out
    known = set(known)
    for rid, value in records.items():
        if rid not in known:
            out.problems.append("%s names %s, which is not a record" % (rel, rid))
        else:
            out.records[rid] = Entry(value["sha256"], value["status"])
    return out


def _entry_ok(value) -> bool:
    return (isinstance(value, dict) and isinstance(value.get("sha256"), str) and bool(_HASH.match(value["sha256"]))
            and value.get("status") in VOCABULARY)


def unsigned(board) -> List[str]:
    """The records the baseline takes: those with no sign-off in the register
    (spec 6.7). A record with one, even a file that does not read, is under
    the register's rules already, and its format 1 approval stands on its own."""
    signed = {s.record for s in board.signoffs.signoffs} | {rid for rid, _ in board.signoffs.problems if rid}
    return [rid for rid in sorted(board.digests) if rid not in signed]


def write_baseline(board) -> Path:
    """The baseline, written once from the board's present fingerprints."""
    path = board.config.path("baseline")
    if path is None:
        raise BaselineError("governance.yaml names no baseline path")
    rel = board.config.rel(path)
    if path.exists():
        raise BaselineError("%s exists; a baseline is written once" % rel)
    data = {"format": FORMAT, "written_at": utc_now(), "commit": board.commit,
            "records": {rid: {"sha256": board.digests[rid], "status": board.statuses[rid].governed}
                        for rid in unsigned(board)}}
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with open(path, "x", encoding="utf-8", newline="\n") as handle:
            handle.write(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    except FileExistsError:
        raise BaselineError("%s exists; a baseline is written once" % rel) from None
    return path
