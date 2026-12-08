"""What a check found, in one shape for every check."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, List

SEVERITIES = ("error", "warning", "note")


@dataclass(frozen=True)
class Finding:
    #: A short, stable name for the kind of finding: `reference.dangling`.
    code: str
    severity: str
    #: The record it is about, or "" for the repository as a whole.
    record: str
    message: str

    def line(self) -> str:
        where = "%s: " % self.record if self.record else ""
        return "%s: %s%s [%s]" % (self.severity, where, self.message, self.code)


def count(findings: Iterable[Finding], severity: str) -> int:
    return sum(1 for f in findings if f.severity == severity)


def ordered(findings: Iterable[Finding]) -> List[Finding]:
    """Errors first, then warnings, then notes; by record and code inside."""
    rank = {s: i for i, s in enumerate(SEVERITIES)}
    return sorted(findings, key=lambda f: (rank.get(f.severity, 9), f.record, f.code, f.message))
