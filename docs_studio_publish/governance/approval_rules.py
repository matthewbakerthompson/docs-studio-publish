"""The `approval:` block of `governance.yaml`, read in one place.

`require` names the governed statuses a record holds only with a sign-off on
its text. The list form (`require: [Adopted, Deprecated]`) means a `board`
sign-off for each status listed; the mapping form names the kinds each status
needs. `requirements` says which headings and fields of a record are its
requirements, for the fingerprint a minor sign-off is judged against.

Both readers of `governance.yaml` (the package's `config.py` and the toolchain's
`governance_repo.py`) use `parse_approval`, so they cannot disagree.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, Mapping, Optional, Sequence, Tuple

#: The kinds of sign-off, in the order a record collects them.
KINDS: Tuple[str, ...] = ("editorial", "adoption_review", "board", "minor")

_NONE_WORDS = ("", "none", "false", "no")
_KEYS = ("require", "requirements")


class ApprovalRulesError(ValueError):
    pass


@dataclass(frozen=True)
class RequirementParts:
    """The headings (by name, not number) and front-matter fields that make up
    a record kind's requirements."""

    sections: Tuple[str, ...] = ()
    fields: Tuple[str, ...] = ()


DEFAULT_REQUIREMENTS: Dict[str, RequirementParts] = {
    "standard": RequirementParts(
        sections=("Standard Statements", "Applicability", "Exceptions and Considerations",
                  "Verification & Evidence"),
        fields=("title", "severity", "is_key_control", "required_fields", "evidence_types",
                "verification_summary"),
    ),
    "pattern": RequirementParts(
        sections=("When to use / when not to use", "Standards & principles traceability", "Architecture",
                  "Pattern steps", "Required configuration / standards-aligned defaults",
                  "Verification / capture", "Compliance notes / exceptions"),
        fields=(),
    ),
}

#: The record kinds `requirements` may name.
_RECORD_KINDS = ("standard", "pattern", "principle")

#: The status a record is asserted at, and the other one that stays in force.
ADOPTED = "Adopted"
DEPRECATED = "Deprecated"


def _named(require: Mapping[str, Sequence[str]], status: str) -> Tuple[str, ...]:
    wanted = str(status or "").strip().lower()
    for name, kinds in require.items():
        if str(name).lower() == wanted:
            return tuple(kinds)
    return ()


def needed_kinds(require: Mapping[str, Sequence[str]], status: str, adopted: str = ADOPTED) -> Tuple[str, ...]:
    """The kinds of sign-off a record at `status` needs on its present text:
    the kinds the rules name for that status; for an in-force status
    (`adopted`, Deprecated) the rules do not name, the kinds `adopted` needs.
    `require: [Adopted]` has always held a Deprecated record to the Adopted
    rule. The one definition the gate, the baseline and `--adopt` all use."""
    own = _named(require, status)
    in_force = {str(adopted).lower(), DEPRECATED.lower()}
    if own or str(status or "").strip().lower() not in in_force:
        return own
    return _named(require, adopted)


@dataclass(frozen=True)
class ApprovalRules:
    #: Governed status to the kinds of sign-off it needs.
    require: Mapping[str, Tuple[str, ...]] = field(default_factory=dict)
    #: Record kind to its requirements parts.
    requirements: Mapping[str, RequirementParts] = field(default_factory=lambda: dict(DEFAULT_REQUIREMENTS))

    def kinds_for(self, status: str) -> Tuple[str, ...]:
        """The kinds the rules name for exactly this status."""
        return _named(self.require, status)

    def needed_kinds(self, status: str) -> Tuple[str, ...]:
        """The kinds a record at this status needs (`needed_kinds`)."""
        return needed_kinds(self.require, status)

    def parts_for(self, record_kind: str) -> Optional[RequirementParts]:
        return self.requirements.get(str(record_kind or "").strip().lower())


def _status(word: Any, where: str) -> str:
    from .lifecycle import VOCABULARY
    text = str(word or "").strip()
    match = [v for v in VOCABULARY if v.lower() == text.lower()]
    if not match:
        raise ApprovalRulesError("%s: approval requires %r, which is not a governed status (%s)" % (
            where, text, ", ".join(VOCABULARY)))
    return match[0]


def _kinds(value: Any, status: str, where: str) -> Tuple[str, ...]:
    words = value if isinstance(value, list) else [value]
    out = []
    for word in words:
        text = str(word or "").strip().lower()
        if text in _NONE_WORDS:
            continue
        if text not in KINDS:
            raise ApprovalRulesError("%s: approval.require.%s names %r, which is not a sign-off kind (%s)" % (
                where, status, text, ", ".join(KINDS)))
        if text == "minor":
            raise ApprovalRulesError("%s: approval.require.%s names minor, which a status cannot require: a minor "
                                     "sign-off carries a text's other approvals over a change, and is not one of "
                                     "them (%s)" % (where, status, ", ".join(k for k in KINDS if k != "minor")))
        if text not in out:
            out.append(text)
    return tuple(out)


def _require(value: Any, where: str) -> Dict[str, Tuple[str, ...]]:
    if isinstance(value, dict):
        out: Dict[str, Tuple[str, ...]] = {}
        for key, kinds in value.items():
            status = _status(key, where)
            parsed = _kinds(kinds, status, where)
            if parsed:
                out[status] = parsed
        return out
    if value is not None and not isinstance(value, (str, list)):
        raise ApprovalRulesError("%s: approval.require is a governed status, a list of them, or a mapping of "
                                 "status to sign-off kinds" % where)
    words = value if isinstance(value, list) else [value]
    out = {}
    for word in words:
        if str(word or "").strip().lower() in _NONE_WORDS:
            continue
        out[_status(word, where)] = ("board",)
    return out


def _strings(value: Any, what: str, where: str) -> Tuple[str, ...]:
    if value in (None, ""):
        return ()
    if not isinstance(value, list):
        raise ApprovalRulesError("%s: %s is a list" % (where, what))
    return tuple(str(v).strip() for v in value if str(v).strip())


def _requirements(value: Any, where: str) -> Dict[str, RequirementParts]:
    out = dict(DEFAULT_REQUIREMENTS)
    if value in (None, ""):
        return out
    if not isinstance(value, dict):
        raise ApprovalRulesError("%s: approval.requirements is a mapping of record kind to sections and fields"
                                 % where)
    for kind, parts in value.items():
        name = str(kind).strip().lower()
        if name not in _RECORD_KINDS:
            raise ApprovalRulesError("%s: approval.requirements names %r, which is not a record kind (%s)" % (
                where, name, ", ".join(_RECORD_KINDS)))
        if parts is None:
            parts = {}
        if not isinstance(parts, dict) or set(parts) - {"sections", "fields"}:
            raise ApprovalRulesError("%s: approval.requirements.%s takes sections and fields only" % (where, name))
        found = RequirementParts(
            sections=_strings(parts.get("sections"), "approval.requirements.%s.sections" % name, where),
            fields=_strings(parts.get("fields"), "approval.requirements.%s.fields" % name, where),
        )
        # No sections and no fields is no requirements parts: the kind's
        # requirements fingerprint is its full text, so every change to it
        # takes the full route.
        if found.sections or found.fields:
            out[name] = found
        else:
            out.pop(name, None)
    return out


def parse_approval(value: Any, where: str = "governance.yaml") -> ApprovalRules:
    """The rules an `approval:` block states; the defaults when it is absent."""
    if value in (None, ""):
        return ApprovalRules()
    if not isinstance(value, dict) or set(value) - set(_KEYS):
        raise ApprovalRulesError("%s: approval takes require (a governed status, a list of them, or a mapping "
                                 "of status to sign-off kinds) and requirements only" % where)
    return ApprovalRules(
        require=_require(value.get("require"), where),
        requirements=_requirements(value.get("requirements"), where),
    )
