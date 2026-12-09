"""The baseline: the text each record had when approval kinds began.

Records approved before the register took kinds keep the approvals they had.
`signoff baseline` writes each record's full-text fingerprint once; a record
whose present text still matches its entry is covered for every kind, until
its text changes. The file is hand-editable in a pull request, so it is read
defensively: what does not read is a problem, and exempts nothing.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterable, List, Optional

from .register import RegisterError, _no_duplicates, utc_now

FORMAT = "governance-baseline/1"
_HASH = re.compile(r"^[0-9a-f]{64}$")


class BaselineError(ValueError):
    pass


@dataclass
class Baseline:
    path: Optional[Path]
    #: Record id to the full-text fingerprint it was baselined on.
    records: Dict[str, str] = field(default_factory=dict)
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
    bad = [rid for rid, value in records.items() if not isinstance(value, str) or not _HASH.match(value)]
    if bad:
        out.problems.append("%s: %s %s not a SHA-256: %s" % (
            rel, "an entry" if len(bad) == 1 else "entries", "is" if len(bad) == 1 else "are",
            ", ".join(sorted(map(str, bad)))))
        return out
    known = set(known)
    for rid, value in records.items():
        if rid not in known:
            out.problems.append("%s names %s, which is not a record" % (rel, rid))
        else:
            out.records[rid] = value
    return out


def write_baseline(board) -> Path:
    """The baseline, written once from the board's present fingerprints."""
    path = board.config.path("baseline")
    if path is None:
        raise BaselineError("governance.yaml names no baseline path")
    rel = board.config.rel(path)
    if path.exists():
        raise BaselineError("%s exists; a baseline is written once" % rel)
    data = {"format": FORMAT, "written_at": utc_now(), "commit": board.commit,
            "records": {rid: board.digests[rid] for rid in sorted(board.digests)}}
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with open(path, "x", encoding="utf-8", newline="\n") as handle:
            handle.write(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    except FileExistsError:
        raise BaselineError("%s exists; a baseline is written once" % rel) from None
    return path
