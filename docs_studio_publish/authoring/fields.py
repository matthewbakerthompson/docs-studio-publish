"""The form, declared once: which frontmatter keys an author may set, and how.

This is the surface phase 2 exists for. ArchPort's editor could not change a
frontmatter key, and every field the adoption decision turns on -- `owner`,
`evidence_types`, `verification_summary`, `severity`, and `status` itself -- is a
frontmatter key. So the primary editing surface here is a form over the model's
fields rather than a pane of prose.

Declared as data, in one place, for the same reason the browsable roots are:
ArchPort declared its roots twice and its sidebar and its server disagreed about
whether one of them existed. The server validates against this table, the front
end renders from this table, and neither holds its own copy.

Three decisions in the table are worth reading as decisions.

**The order is the work order.** `Control readiness` comes first because those
four keys are exactly what `quality._adoption_defects` reports for a standard,
so the top of the form is the list of things standing between this file and
adoption. `Lifecycle` is second because setting it is the act those four gate.
Everything else follows.

**`supported_by_patterns` is not offered.** `APP-01` declares it and nothing
reads it: the build's parse takes `supported_by_pattern_ids` from traceability,
not from this key, so an author who edited it would be typing into a field with
no effect anywhere. The plan's open question 4 asked whether the form should
offer it, and offering an unread field is worse than not offering it. It stays
visible in the authored-frontmatter panel, labelled as read by nothing, so the
answer is on screen rather than only in this comment.

**Patterns have no form.** A pattern's metadata is a bold definition list in its
body (`parsing.parse_pattern_file`), not frontmatter, so there is no key to edit
surgically. Editing one is body editing, which is a later phase. The surface
says that rather than showing an empty form.

Vocabularies are resolved against the corpus and the governance policy at
request time, never hardcoded here: `status` from `GovernancePolicy.statuses`,
`derived_principles` from the principle ids the model carries. That is what makes
`quality._check_references`'s `dangling_reference` unreachable by typo rather
than merely reported after the fact.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Mapping, Sequence, Tuple

TEXT = "text"
TEXTAREA = "textarea"
SELECT = "select"
LIST = "list"
BOOLEAN = "boolean"


@dataclass(frozen=True)
class Field:
    """One frontmatter key, and everything the server and the form need about it."""

    key: str
    model_field: str
    label: str
    control: str
    group: str
    help: str = ""
    # Where the control's values come from. A `select` is closed to them; a
    # `text` or `list` offers them as completions and accepts anything else.
    vocabulary: str = ""
    closed: bool = False
    wide: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "key": self.key,
            "model_field": self.model_field,
            "label": self.label,
            "control": self.control,
            "group": self.group,
            "help": self.help,
            "vocabulary": self.vocabulary,
            "closed": self.closed,
            "wide": self.wide,
        }


READINESS = "Control readiness"
LIFECYCLE = "Lifecycle"
TRACEABILITY = "Traceability"
CLASSIFICATION = "Classification"
IDENTITY = "Identity"

STANDARD_FIELDS: Tuple[Field, ...] = (
    Field(
        "owner",
        "owner_group",
        "Owner group",
        TEXT,
        READINESS,
        help=(
            "The accountable the organization's group. A placeholder inherited from the "
            "source method blocks adoption."
        ),
        vocabulary="owner_groups",
    ),
    Field(
        "evidence_types",
        "evidence_types",
        "Evidence types",
        LIST,
        READINESS,
        help=(
            "What an auditor can be shown. A control with nothing to collect "
            "against is untestable, so an empty list blocks adoption."
        ),
        vocabulary="evidence_types",
    ),
    Field(
        "verification_summary",
        "verification_summary",
        "Verification summary",
        TEXTAREA,
        READINESS,
        help="The control's test procedure: how compliance is checked.",
        wide=True,
    ),
    Field(
        "severity",
        "severity",
        "Severity",
        TEXT,
        READINESS,
        help="The risk rating the control carries downstream.",
        vocabulary="severities",
    ),
    Field(
        "status",
        "status",
        "Lifecycle status",
        SELECT,
        LIFECYCLE,
        help=(
            "Only the adopted status publishes as an asserted control, and it is "
            "refused while anything above is unfinished."
        ),
        vocabulary="statuses",
        closed=True,
    ),
    Field(
        "version",
        "version",
        "Version",
        TEXT,
        LIFECYCLE,
        help="The document version, for example v1.1.",
    ),
    Field(
        "derived_principles",
        "derived_principle_ids",
        "Derived from principles",
        LIST,
        TRACEABILITY,
        help="Principle ids. An id the model does not carry is refused, not warned about.",
        vocabulary="principle_ids",
    ),
    Field(
        "reference_ids",
        "reference_ids",
        "Framework references",
        LIST,
        TRACEABILITY,
        help="External framework identifiers this requirement is derived from.",
        vocabulary="reference_ids",
        wide=True,
    ),
    Field(
        "required_fields",
        "required_fields",
        "Required catalog fields",
        LIST,
        TRACEABILITY,
        help="Catalog attributes a machine check can assert against.",
        vocabulary="required_fields",
    ),
    Field(
        "domain",
        "domain",
        "Domain",
        TEXT,
        CLASSIFICATION,
        vocabulary="domains",
    ),
    Field(
        "togaf_domain",
        "togaf_domain",
        "TOGAF domain",
        TEXT,
        CLASSIFICATION,
        vocabulary="togaf_domains",
    ),
    Field(
        "phase",
        "phase",
        "Phase",
        TEXT,
        CLASSIFICATION,
        vocabulary="phases",
    ),
    Field(
        "is_key_control",
        "is_key_control",
        "Key control",
        BOOLEAN,
        CLASSIFICATION,
        help="Whether failing this standard blocks a change outright.",
    ),
    Field(
        "title",
        "title",
        "Title",
        TEXT,
        IDENTITY,
        help="Placeholder text here blocks adoption, because it reaches the control record.",
        wide=True,
    ),
)

PRINCIPLE_FIELDS: Tuple[Field, ...] = (
    Field(
        "status",
        "status",
        "Lifecycle status",
        SELECT,
        LIFECYCLE,
        help="Principles carry the same vocabulary as standards.",
        vocabulary="statuses",
        closed=True,
    ),
    Field(
        "title",
        "title",
        "Title",
        TEXT,
        IDENTITY,
        wide=True,
    ),
    Field(
        "domain",
        "domain",
        "Domain",
        TEXT,
        CLASSIFICATION,
        vocabulary="domains",
    ),
)

FIELDS_BY_COLLECTION: Dict[str, Tuple[Field, ...]] = {
    "standards": STANDARD_FIELDS,
    "principles": PRINCIPLE_FIELDS,
    "patterns": (),
}

# The frontmatter key that carries an entity's id, per collection. Never
# editable: an id that stopped matching the filename or the model would break
# every reference to it, so it is a refusal rather than a field.
ID_KEY_BY_COLLECTION: Dict[str, str] = {
    "standards": "standard_id",
    "principles": "principle_id",
}

# Keys this repository's parse does not read. Shown with the reason rather than
# silently offered as if editing them did something.
UNREAD_KEYS: Dict[str, str] = {
    "supported_by_patterns": (
        "Nothing reads this key. The build takes a standard's approved patterns "
        "from the patterns that declare they satisfy it, so a value here has no "
        "effect on the model, the quality gate or any publish target."
    ),
}

# Which field fixes which adoption blocker. Declared here rather than derived in
# the front end from a finding's wording, because a message is prose and a
# mapping is a contract: this is what lets the list of what blocks adoption
# double as the navigation to the field that unblocks it. `adopted_placeholder_
# text` maps to nothing on purpose -- it can fire on any of several fields, and
# guessing which from the message would be a parser of English.
BLOCKER_FIELD: Dict[str, str] = {
    "adopted_missing_owner": "owner",
    "adopted_placeholder_owner": "owner",
    "adopted_no_evidence_type": "evidence_types",
    "adopted_missing_verification": "verification_summary",
    "adopted_missing_severity": "severity",
}

WHY_NOT_EDITABLE: Dict[str, str] = {
    "patterns": (
        "A pattern's metadata is authored as a definition list in its body, not "
        "as frontmatter, so there is no key here to change on its own. Editing "
        "one is body editing."
    ),
    "": (
        "The model does not carry this file as an entity, so there are no model "
        "fields to edit. Chunks and domain narratives are read here, not written."
    ),
}


def fields_for(collection: str) -> Tuple[Field, ...]:
    return FIELDS_BY_COLLECTION.get(collection, ())


def field_by_key(collection: str, key: str) -> Field | None:
    return next((f for f in fields_for(collection) if f.key == key), None)


def groups_for(collection: str) -> List[str]:
    """The group labels in declaration order, which is the order of the form."""
    groups: List[str] = []
    for spec in fields_for(collection):
        if spec.group not in groups:
            groups.append(spec.group)
    return groups


def spec_to_dict() -> Dict[str, Any]:
    """The whole table, as the front end consumes it."""
    return {
        "collections": {
            collection: {
                "editable": bool(specs),
                "why_not": "" if specs else WHY_NOT_EDITABLE.get(collection, ""),
                "id_key": ID_KEY_BY_COLLECTION.get(collection, ""),
                "groups": groups_for(collection),
                "fields": [spec.to_dict() for spec in specs],
            }
            for collection, specs in FIELDS_BY_COLLECTION.items()
        },
        "unread_keys": dict(UNREAD_KEYS),
        "blocker_field": dict(BLOCKER_FIELD),
        "not_an_entity": WHY_NOT_EDITABLE[""],
    }


def coerce(spec: Field, value: Any) -> Any:
    """Normalise one posted value into what its control means.

    Applied before anything is compared or rendered, so that a form that sends
    `"true"` for a checkbox and `["A", "", "B"]` for a list editor cannot make a
    write look like a change when it is not one.
    """
    if spec.control == BOOLEAN:
        if isinstance(value, bool):
            return value
        return str(value).strip().lower() in ("true", "yes", "1", "on")
    if spec.control == LIST:
        return [item for item in _as_items(value) if item]
    return "" if value is None else str(value).strip()


def _as_items(value: Any) -> List[str]:
    if isinstance(value, (list, tuple)):
        return [str(item).strip() for item in value]
    if value is None:
        return []
    # A single string is split the way the build's `_to_list` splits one, so a
    # list pasted as text means here what it will mean to the parse.
    return [part.strip() for part in str(value).replace(",", ";").split(";")]


def current_values(collection: str, frontmatter: Mapping[str, Any]) -> Dict[str, Any]:
    """What the form should show, read from the file rather than from the model.

    From the file because the model normalises: `status` in `model.v1.json` is
    the governed value, and a form pre-filled with `Proposed` for a file that
    says `Active` would silently rewrite the authored word on the next save.
    """
    values: Dict[str, Any] = {}
    for spec in fields_for(collection):
        raw = frontmatter.get(spec.key)
        if spec.control == BOOLEAN:
            values[spec.key] = bool(raw)
        elif spec.control == LIST:
            values[spec.key] = [str(item) for item in _as_items(raw) if str(item).strip()]
        elif raw is None:
            values[spec.key] = ""
        elif isinstance(raw, bool):
            values[spec.key] = "true" if raw else "false"
        else:
            values[spec.key] = str(raw)
    return values


def vocabularies(model: Mapping[str, Any], statuses: Sequence[str]) -> Dict[str, List[str]]:
    """Completions, gathered from the corpus and the policy rather than invented.

    `principle_ids` is the one that matters: offering the ids the model actually
    carries is what makes a dangling reference unreachable by typo. The rest are
    the values the corpus already uses, which keeps a hundred standards agreeing
    on how to spell an evidence type without anyone maintaining a list.
    """
    principles = _ids(model.get("principles"))
    return {
        "statuses": list(statuses),
        "principle_ids": principles,
        "pattern_ids": _ids(model.get("patterns")),
        "severities": _observed(model.get("standards"), "severity"),
        "domains": sorted(
            set(_observed(model.get("standards"), "domain"))
            | set(_observed(model.get("principles"), "domain"))
        ),
        "togaf_domains": _observed(model.get("standards"), "togaf_domain"),
        "phases": _observed(model.get("standards"), "phase"),
        "owner_groups": _observed(model.get("standards"), "owner_group"),
        "evidence_types": _observed_items(model.get("standards"), "evidence_types"),
        "reference_ids": _observed_items(model.get("standards"), "reference_ids"),
        "required_fields": _observed_items(model.get("standards"), "required_fields"),
    }


def _ids(entities: Any) -> List[str]:
    return sorted(
        {
            str(entity.get("id")).strip()
            for entity in entities or []
            if isinstance(entity, Mapping) and str(entity.get("id") or "").strip()
        }
    )


def _observed(entities: Any, key: str) -> List[str]:
    return sorted(
        {
            str(entity.get(key)).strip()
            for entity in entities or []
            if isinstance(entity, Mapping) and str(entity.get(key) or "").strip()
        }
    )


def _observed_items(entities: Any, key: str) -> List[str]:
    seen = set()
    for entity in entities or []:
        if not isinstance(entity, Mapping):
            continue
        for item in entity.get(key) or []:
            text = str(item).strip()
            if text and text.lower() != "none":
                seen.add(text)
    return sorted(seen)
