"""Governance lifecycle status: the vocabulary behind the model's `status` field.

A `status` field already existed. It was already required on standards and
patterns by the model contract, already carried into `model.v1.json`, already
rendered on site pages, and already read by the AuditBoard target, which
filtered on `status == "active"`. What did not exist was a *vocabulary*. The
field held whatever the authoring template happened to say.

That distinction matters, because the exposure is not the one it looks like from
the outside. The ~100 standards copied from the source architecture method do
not declare nothing: every one of them declares `Active`, and the twelve
patterns declare `Approved`. So the pipeline was already reading a
sentence-shaped assertion made by a *different organization* as the organization having
adopted a control. A default of "unstated means unpublished" would have changed
nothing, because nothing was unstated.

The fix is therefore about provenance, not about adding a field. This module
governs the existing `status` field: it defines a closed vocabulary, resolves
authored values into it, and records what the author actually wrote so the
translation is auditable. Two properties do the real work:

* The adopted state is spelled with a word that appears nowhere in the
  inherited content, so no copied value can be mistaken for an organization's
  decision.
* `Active` and `Approved` resolve to `Proposed`, not to `Adopted`. The source
  method's assertion survives as "someone thinks this is ready", which is what
  it honestly is here, and stops short of "The organization asserts this control".

Everything is configurable from the `governance` section of the build config,
because the organization will have its own org strings and may well decide that
`Active` is its own word for adopted.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Mapping, Sequence, Tuple

# -- vocabulary ----------------------------------------------------------

# Chosen for a reader who is a second-line risk reviewer or an external
# auditor, because that is who eventually reads these words in evidence.
#
# Adopted   An affirmative act by the organization. "Active" describes a document;
#           "Adopted" describes a decision, and only a decision can be the
#           basis of an asserted control. It is also absent from all inherited
#           content, so it cannot be arrived at by accident.
# Proposed  Complete enough to review, awaiting an adoption decision. Distinct
#           from Draft on purpose: the inherited standards are finished prose,
#           and calling them Draft would misrepresent finished text as unfinished
#           work. Distinct from Deferred on purpose too: no decision has been
#           taken, and Deferred asserts that one has.
# Draft     Being authored, not yet fit to review. The safe default.
# Deferred  Considered and deliberately not adopted at this time, retained for
#           later. Preferred over "Rejected", which forecloses, and it is a
#           decision on the record rather than an absence of one.
# Deprecated  Adopted and still in force, on its way out: new work does not
#           adopt it, and what already complies keeps being assessed until it
#           is Retired. Distinct from Retired because withdrawing the control
#           early would stop testing a requirement that still binds; the same
#           word, with the same meaning, as terrane-governance's vocabulary.
# Retired   Was Adopted and is no longer in force. Kept distinct from Deferred
#           because a Retired control has a compliance history that has to be
#           closed out, and a Deferred one never had one to close.
STATUS_ADOPTED = "Adopted"
STATUS_PROPOSED = "Proposed"
STATUS_DRAFT = "Draft"
STATUS_DEFERRED = "Deferred"
STATUS_DEPRECATED = "Deprecated"
STATUS_RETIRED = "Retired"

CANONICAL_STATUSES: Tuple[str, ...] = (
    STATUS_ADOPTED,
    STATUS_PROPOSED,
    STATUS_DRAFT,
    STATUS_DEFERRED,
    STATUS_DEPRECATED,
    STATUS_RETIRED,
)

DEFAULT_STATUS = STATUS_DRAFT

# Inherited values map to Proposed rather than Adopted. See the module docstring:
# this single line is what stops ~100 copied standards from being asserted
# controls, and it is overridable because the organization may adopt the word `Active`.
DEFAULT_STATUS_ALIASES: Dict[str, str] = {
    "wip": STATUS_DRAFT,
    "work in progress": STATUS_DRAFT,
    "active": STATUS_PROPOSED,
    "approved": STATUS_PROPOSED,
    "review": STATUS_PROPOSED,
    "in review": STATUS_PROPOSED,
    "under review": STATUS_PROPOSED,
    "candidate": STATUS_PROPOSED,
    "sunset": STATUS_DEPRECATED,
    "superseded": STATUS_RETIRED,
    "withdrawn": STATUS_RETIRED,
    "on hold": STATUS_DEFERRED,
    "not adopted": STATUS_DEFERRED,
}

# How a resolved status came about. Reported rather than stored, because it is
# derivable from the declared value and storing it would be a third field
# saying what two already say.
SOURCE_DECLARED = "declared"
SOURCE_ALIASED = "aliased"
SOURCE_DEFAULTED = "defaulted"
SOURCE_UNRECOGNIZED = "unrecognized"

# -- placeholder detection ----------------------------------------------

# Owner values inherited from the source method. `Enterprise Architecture` and
# `EA` are on this list precisely because they are the audit finding, and they
# are the entries most likely to need removing: if the organization stands up a real
# group by that name, take it out of the config and the check stops firing.
DEFAULT_PLACEHOLDER_OWNERS: Tuple[str, ...] = (
    "EA",
    "Enterprise Architecture",
    "Architecture Governance",
    "Architecture Operations",
    "ArchPort",
    "ArchPort Docs Studio",
    "TBD",
    "TBC",
    "None",
    "Unassigned",
    "Unowned",
    "Unknown",
    "Owner",
)

# Deliberately narrow. A pattern that fires on ordinary governance prose would
# make the gate cry wolf and get switched off, so this covers only strings that
# cannot be a finished sentence: the source method's product name and the
# markers an unfinished template leaves behind.
DEFAULT_PLACEHOLDER_PATTERNS: Tuple[str, ...] = (
    r"\bArchPort\b",
    r"\bTBD\b",
    r"\bTBC\b",
    r"\bXXX+\b",
    r"\bFIXME\b",
    r"\bTODO\b",
    r"\bLorem ipsum\b",
    r"\[Insert[^\]]*\]",
    r"<Insert[^>]*>",
    r"\bPOL-XXX\b",
)

# The entity fields a placeholder in which would reach a control record.
PLACEHOLDER_SCANNED_FIELDS: Tuple[str, ...] = (
    "title",
    "name",
    "statement",
    "summary",
    "verification_summary",
    "owner_group",
)


@dataclass(frozen=True)
class StatusResolution:
    """One authored status value, resolved into the governed vocabulary."""

    status: str
    declared: str
    source: str

    @property
    def was_translated(self) -> bool:
        return self.source != SOURCE_DECLARED


@dataclass(frozen=True)
class GovernancePolicy:
    """Everything about lifecycle and placeholders that the organization can tune.

    Read from the `governance` section of `doc_system_config.v1.json`. Defaults
    are the safe position rather than the current content's position: nothing
    here has to be configured for the gate to protect the control catalog.
    """

    default_status: str = DEFAULT_STATUS
    adopted_status: str = STATUS_ADOPTED
    statuses: Tuple[str, ...] = CANONICAL_STATUSES
    aliases: Mapping[str, str] = field(default_factory=lambda: dict(DEFAULT_STATUS_ALIASES))
    placeholder_owners: Tuple[str, ...] = DEFAULT_PLACEHOLDER_OWNERS
    placeholder_patterns: Tuple[str, ...] = DEFAULT_PLACEHOLDER_PATTERNS
    placeholders_block_adoption: bool = True
    #: Statuses whose records need a board sign-off on file (governance.yaml
    #: `approval: require:`), the rule terrane-governance enforces too.
    signoff_required: Tuple[str, ...] = ()
    #: The kinds of sign-off each status needs (the mapping form of
    #: `approval: require:`); a status in `signoff_required` alone needs `board`.
    signoff_kinds: Mapping[str, Tuple[str, ...]] = field(default_factory=dict)
    #: The governance repository's `organization`; `<YOUR_ORG>` until named.
    organization: str = ""

    @property
    def organization_unnamed(self) -> bool:
        """Whether the repository still says a placeholder for its organization.

        Nothing is asserted as an organization's control before it is named:
        terrane-governance refuses an Adopted record that says `<YOUR_ORG>`.
        """
        return bool(re.fullmatch(r"<[^<>]+>", self.organization.strip()))

    def requires_signoff(self, status: str) -> bool:
        wanted = status.lower()
        return wanted in {s.lower() for s in self.signoff_required} or wanted in {
            s.lower() for s, kinds in self.signoff_kinds.items() if kinds}

    def required_kinds(self, status: str) -> Tuple[str, ...]:
        """The kinds of sign-off a status needs: the mapped kinds, else
        `board` where the list form names it, else none."""
        wanted = status.lower()
        for name, kinds in self.signoff_kinds.items():
            if name.lower() == wanted and kinds:
                return tuple(kinds)
        return ("board",) if self.requires_signoff(status) else ()

    def needed_kinds(self, status: str) -> Tuple[str, ...]:
        """The kinds a record at `status` needs to hold it, with an in-force
        status the rules do not name held to the adopted status's kinds: the
        one definition in `governance.approval_rules.needed_kinds`, which the
        baseline and `--adopt` use too."""
        from .governance.approval_rules import needed_kinds

        named = set(self.statuses) | set(self.signoff_required) | set(self.signoff_kinds) | {status}
        return needed_kinds({s: self.required_kinds(s) for s in named}, status, self.adopted_status)

    def __post_init__(self) -> None:
        by_lower = {status.lower(): status for status in self.statuses}
        aliases = {
            str(key).strip().lower(): str(value).strip()
            for key, value in self.aliases.items()
            if str(key).strip()
        }
        object.__setattr__(self, "_by_lower", by_lower)
        object.__setattr__(self, "_aliases", aliases)
        object.__setattr__(
            self,
            "_compiled",
            tuple(
                (raw, re.compile(raw, re.IGNORECASE))
                for raw in self.placeholder_patterns
                if _safe_pattern(raw)
            ),
        )
        object.__setattr__(
            self,
            "_owners_lower",
            {str(owner).strip().lower() for owner in self.placeholder_owners if str(owner).strip()},
        )

    # -- status ----------------------------------------------------------

    def resolve(self, raw: Any) -> StatusResolution:
        """Resolve an authored value, never raising and never guessing upward.

        An unrecognized value falls back to the default rather than being kept
        verbatim. Keeping it would leave a value outside the vocabulary in the
        model, where a downstream `status == "Adopted"` test would silently miss
        it -- and a typo must not be able to produce an asserted control.
        """
        declared = str(raw).strip() if raw is not None else ""
        if not declared:
            return StatusResolution(self.default_status, "", SOURCE_DEFAULTED)

        lowered = declared.lower()
        canonical = self._by_lower.get(lowered)
        if canonical:
            return StatusResolution(canonical, declared, SOURCE_DECLARED)

        aliased = self._aliases.get(lowered)
        if aliased:
            resolved = self._by_lower.get(aliased.lower(), self.default_status)
            return StatusResolution(resolved, declared, SOURCE_ALIASED)

        return StatusResolution(self.default_status, declared, SOURCE_UNRECOGNIZED)

    def is_adopted_status(self, status: Any) -> bool:
        return self.resolve(status).status == self.adopted_status

    # -- placeholders ----------------------------------------------------

    def is_placeholder_owner(self, owner: Any) -> bool:
        value = str(owner).strip().lower() if owner is not None else ""
        return bool(value) and value in self._owners_lower

    def placeholder_hits(self, text: Any) -> List[str]:
        """The placeholder strings present in one piece of text, in order."""
        value = str(text).strip() if text is not None else ""
        if not value:
            return []
        hits: List[str] = []
        for _, compiled in self._compiled:
            match = compiled.search(value)
            if match and match.group(0) not in hits:
                hits.append(match.group(0))
        return hits

    # -- construction ----------------------------------------------------

    @classmethod
    def from_mapping(cls, config: Mapping[str, Any] | None) -> "GovernancePolicy":
        """Build a policy from the `governance` section, tolerating absence.

        Tolerant rather than strict: a malformed governance block must not stop
        the build, because the consequence of falling back is the *safe*
        position. A strict reading would tempt someone to delete the section to
        get a build out, which is the opposite of what it is for.
        """
        section = config if isinstance(config, Mapping) else {}
        lifecycle = _mapping(section.get("lifecycle"))
        placeholders = _mapping(section.get("placeholders"))

        statuses = _string_tuple(lifecycle.get("statuses")) or CANONICAL_STATUSES
        by_lower = {status.lower(): status for status in statuses}

        adopted = str(lifecycle.get("adopted_status") or STATUS_ADOPTED).strip()
        adopted = by_lower.get(adopted.lower(), statuses[0])

        default = str(lifecycle.get("default_status") or DEFAULT_STATUS).strip()
        default = by_lower.get(default.lower(), DEFAULT_STATUS)
        # A default of "adopted" would make every unstated entity an asserted
        # control with no author having said so, which is the one thing this
        # module exists to prevent. Refused rather than honoured.
        if default == adopted:
            default = next(
                (status for status in statuses if status != adopted), DEFAULT_STATUS
            )

        declared_aliases = _mapping(lifecycle.get("status_aliases"))
        aliases = dict(DEFAULT_STATUS_ALIASES)
        if lifecycle.get("replace_status_aliases") is True:
            aliases = {}
        aliases.update(
            {
                str(key).strip().lower(): str(value).strip()
                for key, value in declared_aliases.items()
                if str(key).strip() and str(value).strip()
            }
        )

        return cls(
            default_status=default,
            adopted_status=adopted,
            statuses=statuses,
            aliases=aliases,
            placeholder_owners=(
                _string_tuple(placeholders.get("owner_groups")) or DEFAULT_PLACEHOLDER_OWNERS
            ),
            placeholder_patterns=(
                _string_tuple(placeholders.get("text_patterns")) or DEFAULT_PLACEHOLDER_PATTERNS
            ),
            placeholders_block_adoption=placeholders.get("block_adoption", True) is not False,
            signoff_required=tuple(
                by_lower.get(s.lower(), s) for s in _string_tuple(section.get("signoff_required"))
            ),
            signoff_kinds=_kinds_by_status(section.get("signoff_kinds"), by_lower),
            organization=str(section.get("organization") or "").strip(),
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "default_status": self.default_status,
            "adopted_status": self.adopted_status,
            "statuses": list(self.statuses),
            "status_aliases": dict(self._aliases),
            "placeholder_owner_count": len(self._owners_lower),
            "placeholder_pattern_count": len(self._compiled),
            "placeholders_block_adoption": self.placeholders_block_adoption,
            "signoff_required": list(self.signoff_required),
            "signoff_kinds": {status: list(kinds) for status, kinds in self.signoff_kinds.items()},
            "organization_unnamed": self.organization_unnamed,
        }


def _kinds_by_status(value: Any, by_lower: Mapping[str, str]) -> Dict[str, Tuple[str, ...]]:
    if not isinstance(value, Mapping):
        return {}
    return {by_lower.get(str(status).strip().lower(), str(status).strip()): _string_tuple(kinds)
            for status, kinds in value.items() if str(status).strip()}


def _safe_pattern(raw: str) -> bool:
    try:
        re.compile(raw)
    except re.error:
        return False
    return True


def _mapping(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _string_tuple(value: Any) -> Tuple[str, ...]:
    if isinstance(value, str):
        parts = [part.strip() for part in value.split(",")]
    elif isinstance(value, Sequence):
        parts = [str(item).strip() for item in value]
    else:
        return ()
    return tuple(part for part in parts if part)


# Constructed after the module-level helpers `__post_init__` reaches for.
DEFAULT_POLICY = GovernancePolicy()


# -- entity helpers ------------------------------------------------------


def resolve_entity_status(
    entity: Mapping[str, Any], policy: GovernancePolicy | None = None
) -> StatusResolution:
    """Resolve one entity's status, preferring the authored value when present.

    Idempotent, so it is safe to call on a model the build already normalized
    and on one it has not. `status_declared` is preferred as the input because
    it is the authored value; falling back to `status` is what makes an older
    model -- where `status` still says `Active` -- resolve to `Proposed` rather
    than being trusted as adopted.
    """
    active_policy = policy or DEFAULT_POLICY
    declared = entity.get("status_declared")
    if declared is None:
        return active_policy.resolve(entity.get("status"))

    resolution = active_policy.resolve(declared)
    if resolution.source == SOURCE_DEFAULTED and str(entity.get("status") or "").strip():
        # `status_declared` is present and empty: the author stated nothing and
        # the build wrote the default into `status`. Keep that, do not re-derive.
        return StatusResolution(
            active_policy.resolve(entity.get("status")).status, "", SOURCE_DEFAULTED
        )
    return resolution


def status_of(entity: Mapping[str, Any], policy: GovernancePolicy | None = None) -> str:
    return resolve_entity_status(entity, policy).status


def is_adopted(entity: Mapping[str, Any], policy: GovernancePolicy | None = None) -> bool:
    """The single question every publish target should ask before asserting."""
    active_policy = policy or DEFAULT_POLICY
    return status_of(entity, active_policy) == active_policy.adopted_status


def is_in_force(entity: Mapping[str, Any], policy: GovernancePolicy | None = None) -> bool:
    """Whether a requirement binds: Adopted, or Deprecated and not yet Retired.

    A GRC export asks this, not `is_adopted`: a deprecated standard is still a
    control, labelled as on its way out, until it is retired and withdrawn.
    """
    active_policy = policy or DEFAULT_POLICY
    return status_of(entity, active_policy) in (active_policy.adopted_status, STATUS_DEPRECATED)


def is_retired(entity: Mapping[str, Any], policy: GovernancePolicy | None = None) -> bool:
    return status_of(entity, policy) == STATUS_RETIRED


def apply_status(
    entity: Dict[str, Any], policy: GovernancePolicy | None = None
) -> StatusResolution:
    """Normalize one entity in place, recording what the author wrote.

    Called by the build so `model.v1.json` carries the governed value in
    `status` and the authored value in `status_declared`. Every consumer then
    reads one vocabulary, and the translation stays visible in the artifact
    rather than only in this file.
    """
    resolution = resolve_entity_status(entity, policy)
    entity["status"] = resolution.status
    entity["status_declared"] = resolution.declared
    return resolution


def status_breakdown(
    entities: Iterable[Mapping[str, Any]], policy: GovernancePolicy | None = None
) -> Dict[str, Any]:
    """Counts by status and by how each status was arrived at."""
    active_policy = policy or DEFAULT_POLICY
    statuses: Counter = Counter()
    sources: Counter = Counter()
    total = 0
    for entity in entities:
        if not isinstance(entity, Mapping):
            continue
        total += 1
        resolution = resolve_entity_status(entity, active_policy)
        statuses[resolution.status] += 1
        sources[resolution.source] += 1
    return {
        "total": total,
        "by_status": {status: statuses.get(status, 0) for status in active_policy.statuses},
        "by_source": {
            source: sources.get(source, 0)
            for source in (
                SOURCE_DECLARED,
                SOURCE_ALIASED,
                SOURCE_DEFAULTED,
                SOURCE_UNRECOGNIZED,
            )
        },
    }
