"""Which standards are asserted controls, and their requirements.

Every GRC export asks the same two questions of the model, so they are asked
here once and each export is a thin projection of the answer into one tool's
shape: the `auditboard` CSVs, the tool-neutral `oscal` catalog, and whichever
tool replaces them. Changing GRC tools is then a new projection, not a new
reading of the governance.

- **Which standards.** Standards in force are asserted controls: Adopted, and
  Deprecated (still binding, on its way out, and labelled so). A Retired
  standard is named as withdrawn, so a control created from an earlier export
  is closed rather than left open and untested. Everything else is excluded.
- **Which requirements.** A standard's authored requirements (`R01 (must): ...`),
  keyed by the id the author wrote, which is never renumbered. Content that has
  not authored ids falls back to position and wording; the quality gate does
  not let such a standard be Adopted, so the fallback never reaches a control.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Mapping, Sequence

from .lifecycle import STATUS_RETIRED, GovernancePolicy, is_in_force, status_of

#: An authored obligation, by its verb.
OBLIGATIONS = ("must", "should", "may")


@dataclass(frozen=True)
class Requirement:
    key: str  # R01: authored and permanent, or positional for unauthored content
    obligation: str  # must | should | may, or "" when it cannot be told
    text: str
    authored: bool


@dataclass
class ControlSelection:
    #: The asserted controls: Adopted and Deprecated standards.
    in_force: List[Mapping[str, Any]] = field(default_factory=list)
    retired: List[Mapping[str, Any]] = field(default_factory=list)
    #: Everything not in force, the retired included.
    not_in_force: List[Mapping[str, Any]] = field(default_factory=list)


def _clean(value: Any) -> str:
    return str(value).strip() if value is not None else ""


def select_controls(model: Mapping[str, Any], policy: GovernancePolicy) -> ControlSelection:
    identified = sorted(
        (s for s in model.get("standards", []) if isinstance(s, Mapping) and _clean(s.get("id"))),
        key=lambda s: _clean(s.get("id")),
    )
    selection = ControlSelection()
    for standard in identified:
        if is_in_force(standard, policy):
            selection.in_force.append(standard)
        else:
            selection.not_in_force.append(standard)
            if status_of(standard, policy) == STATUS_RETIRED:
                selection.retired.append(standard)
    return selection


def inferred_obligation(text: str) -> str:
    """The obligation a sentence's verb implies, for content with none authored."""
    lowered = f" {text.lower()} "
    if re.search(r"\bmust not\b|\bmust\b|\bshall\b|\brequired\b", lowered):
        return "must"
    if re.search(r"\bshould\b|\brecommended\b", lowered):
        return "should"
    if re.search(r"\bmay\b|\bcan\b|\boptional\b", lowered):
        return "may"
    return ""


def requirements_of(standard: Mapping[str, Any]) -> List[Requirement]:
    authored = [r for r in standard.get("requirements") or [] if isinstance(r, Mapping)]
    if authored:
        texts: Sequence[Any] = authored
    else:
        items = standard.get("statement_items") or []
        texts = [{"text": t} for t in items if _clean(t)] or [{"text": standard.get("statement")}]
    out: List[Requirement] = []
    for index, row in enumerate(texts, start=1):
        text = _clean(row.get("text"))
        if not text:
            continue
        key = _clean(row.get("key"))
        obligation = _clean(row.get("obligation")).lower()
        out.append(Requirement(
            key=key or f"R{index:02d}",
            obligation=obligation if obligation in OBLIGATIONS else inferred_obligation(text),
            text=text,
            authored=bool(key),
        ))
    return out
