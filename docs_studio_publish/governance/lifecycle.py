"""The governed status of a record, and what its author wrote.

Every document says a status, and the words vary: Active, Approved, Draft,
In review. Publishing has to decide which records it asserts as the
organization's own, and a word an author happened to use is not a decision
anyone took. So the status is read into a closed vocabulary, and the word
the author wrote is kept beside it, so the translation can be seen.

`Adopted` is asserted, and `Deprecated` stays in force until it is
`Retired`: adopted, still binding, on its way out. `Deferred` is a decision
on the record not to adopt for now. The six words, and what each authored
word reads as, are the same in docs-studio-publish, so the two toolchains
cannot disagree about a record's status.

`Active` and `Approved` read as `Proposed` by
default: content copied from a method arrives saying Active, which records
that someone thought it ready, not that this organization adopted it, and a
published site that called a hundred inherited standards adopted would be
the plausible answer rather than the true one. An organization that has
adopted them says so in `governance.yaml` (`lifecycle: map: {Active:
Adopted}`), where the decision is written down and reviewed like any other
change.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Iterable, Mapping

VOCABULARY = ("Draft", "Proposed", "Adopted", "Deferred", "Deprecated", "Retired")
ADOPTED = "Adopted"
#: Binding: adopted, or deprecated and not yet retired.
IN_FORCE = frozenset({"Adopted", "Deprecated"})

DEFAULT_MAP: Dict[str, str] = {
    "draft": "Draft", "wip": "Draft", "work in progress": "Draft",
    "proposed": "Proposed", "in review": "Proposed", "under review": "Proposed", "review": "Proposed",
    "candidate": "Proposed", "active": "Proposed", "approved": "Proposed",
    "adopted": "Adopted",
    "deferred": "Deferred", "on hold": "Deferred", "not adopted": "Deferred",
    "deprecated": "Deprecated", "sunset": "Deprecated",
    "retired": "Retired", "superseded": "Retired", "withdrawn": "Retired",
}


@dataclass(frozen=True)
class Status:
    #: One of VOCABULARY.
    governed: str
    #: What the document says, as written.
    declared: str
    #: "as written", "mapped", "unrecognized" or "unstated".
    how: str

    @property
    def adopted(self) -> bool:
        return self.governed == ADOPTED

    @property
    def in_force(self) -> bool:
        return self.governed in IN_FORCE


def status_map(overrides: Mapping[str, str]) -> Dict[str, str]:
    out = dict(DEFAULT_MAP)
    out.update({k.strip().lower(): v for k, v in overrides.items()})
    return out


def resolve(declared: str, overrides: Mapping[str, str] = ()) -> Status:
    """The governed status for what an author wrote."""
    text = (declared or "").strip()
    if not text:
        return Status("Draft", "", "unstated")
    mapping = status_map(dict(overrides))
    governed = mapping.get(text.lower())
    if governed is None:
        return Status("Draft", text, "unrecognized")
    if governed not in VOCABULARY:
        # A map that names a word outside the vocabulary is a mistake in
        # the settings; it reads as unrecognized rather than inventing one.
        return Status("Draft", text, "unrecognized")
    return Status(governed, text, "as written" if governed.lower() == text.lower() else "mapped")


def breakdown(statuses: Iterable[Status]) -> Dict[str, int]:
    """How many records are in each governed status, every status named."""
    out = {word: 0 for word in VOCABULARY}
    for status in statuses:
        out[status.governed] += 1
    return out


def bad_overrides(overrides: Mapping[str, str]) -> Dict[str, str]:
    """The settings' map entries that name a status outside the vocabulary."""
    return {k: v for k, v in overrides.items() if v not in VOCABULARY}
