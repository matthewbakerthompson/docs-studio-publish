"""Canonical governance model contract.

`model.v1.json` is the single interchange artifact every publish target reads.
SharePoint, Backstage, and AuditBoard all bind to the field names declared here,
so the shape is validated explicitly rather than trusted from the build.

Lifecycle status is part of the contract. `status` is drawn from the closed
vocabulary in `lifecycle.py`, and `status_declared` carries what the author
actually wrote so the translation into that vocabulary stays visible in the
artifact. Only the adopted status makes an entity an asserted control; see
`lifecycle` for why the vocabulary is worded the way it is.

Validation here remains shape-only. Whether a status value is in the vocabulary,
and whether adopted content is fit to be adopted, is content fitness and belongs
to `quality.evaluate_model_quality`.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, Iterable, List, Tuple

from .errors import ModelValidationError

MODEL_NAME = "model.v1.json"

# Bump the minor version when fields are added, the major when a consumer-visible
# field is removed or its meaning changes.
#
# 2.0.0 is a major bump for a change that only adds a field, because the meaning
# of `status` changed with it. It used to be free text and every inherited
# standard held `Active`; it is now a closed vocabulary in which `Active` does
# not appear. A consumer that matched `status == "Active"` -- which the
# AuditBoard export did -- now matches nothing. That is the intended outcome, and
# the major version is how a downstream integration finds out rather than
# quietly exporting zero controls.
#
# 3.0.0 renames the standard field `fast_path_gate` to `is_key_control`. A rename
# is a removal to every consumer that reads the old name, so it takes the major
# even though no standard changed its flag: a target still asking for
# `fast_path_gate` now reads nothing and would silently publish every control as
# not-key. `is_key_control` is not new language -- the AuditBoard export has
# always emitted this field under that name, so the model now agrees with the
# risk system rather than translating into it.
#
# 4.0.0 adds `Deprecated` to the lifecycle vocabulary: adopted, still in force,
# being phased out. Content that says `Deprecated` used to resolve to `Retired`,
# so a consumer that read `Retired` as "withdraw the control" would have closed
# a control that still binds. The value a consumer sees for that content
# changed, which is a change of meaning, so it takes the major. The same
# release adds a standard's `requirements` and the model's `references`,
# `policy_register` and `control_register`, which alone would be minor.
MODEL_SCHEMA_VERSION = "4.0.0"

ENTITY_COLLECTIONS: Tuple[str, ...] = ("principles", "standards", "patterns")

TRACEABILITY_KEYS: Tuple[str, ...] = (
    "principle_to_standards",
    "principle_to_patterns",
    "standard_to_patterns",
)

_REQUIRED_PRINCIPLE_FIELDS: Tuple[str, ...] = ("id", "title", "domain", "statement")

_REQUIRED_STANDARD_FIELDS: Tuple[str, ...] = (
    "id",
    "title",
    "domain",
    "severity",
    "status",
    "owner_group",
    "statement",
    "verification_summary",
)

_REQUIRED_PATTERN_FIELDS: Tuple[str, ...] = ("id", "name", "status", "summary")

_REQUIRED_FIELDS_BY_COLLECTION: Dict[str, Tuple[str, ...]] = {
    "principles": _REQUIRED_PRINCIPLE_FIELDS,
    "standards": _REQUIRED_STANDARD_FIELDS,
    "patterns": _REQUIRED_PATTERN_FIELDS,
}


def load_model(model_path: Path) -> Dict[str, Any]:
    """Read and structurally validate a canonical model file."""
    try:
        raw = json.loads(model_path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ModelValidationError(
            "Canonical model file not found.",
            details={"path": str(model_path)},
        ) from exc
    except json.JSONDecodeError as exc:
        raise ModelValidationError(
            "Canonical model file is not valid JSON.",
            details={"reason": "invalid_json", "path": str(model_path)},
        ) from exc

    validate_model_schema(raw)
    return raw


def validate_model_schema(model: Any) -> None:
    """Raise `ModelValidationError` unless the model matches the schema contract.

    This checks shape only. Content fitness (blank statements, dangling
    references) is a separate concern handled by `quality.evaluate_model_quality`.
    """
    if not isinstance(model, dict):
        raise ModelValidationError(
            "Canonical model must be a JSON object.",
            details={"invalid_sections": ["root"]},
        )

    missing_sections = [key for key in ENTITY_COLLECTIONS if key not in model]
    if missing_sections:
        raise ModelValidationError(
            "Canonical model is missing required entity collections.",
            details={"missing_sections": missing_sections},
        )

    invalid_sections = [
        key for key in ENTITY_COLLECTIONS if not isinstance(model.get(key), list)
    ]
    if invalid_sections:
        raise ModelValidationError(
            "Canonical model entity collections must be arrays.",
            details={"invalid_sections": invalid_sections},
        )

    missing_fields: List[str] = []
    for collection in ENTITY_COLLECTIONS:
        required = _REQUIRED_FIELDS_BY_COLLECTION[collection]
        for index, entity in enumerate(model[collection]):
            if not isinstance(entity, dict):
                invalid_sections.append(f"{collection}[{index}]")
                continue
            for field in required:
                if field not in entity:
                    missing_fields.append(f"{collection}[{index}].{field}")

    if invalid_sections:
        raise ModelValidationError(
            "Canonical model contains non-object entities.",
            details={"invalid_sections": invalid_sections},
        )

    if missing_fields:
        raise ModelValidationError(
            "Canonical model entities are missing required fields.",
            details={
                "missing_fields": missing_fields[:50],
                "missing_field_count": len(missing_fields),
            },
        )

    traceability = model.get("traceability", {})
    if not isinstance(traceability, dict):
        raise ModelValidationError(
            "Canonical model traceability section must be an object.",
            details={"invalid_sections": ["traceability"]},
        )


def entity_ids(model: Dict[str, Any], collection: str) -> List[str]:
    """Return the declared ids for one entity collection, in model order."""
    return [
        str(entity.get("id", "")).strip()
        for entity in model.get(collection, [])
        if str(entity.get("id", "")).strip()
    ]


def iter_entities(model: Dict[str, Any]) -> Iterable[Tuple[str, Dict[str, Any]]]:
    """Yield `(collection, entity)` pairs across every entity collection."""
    for collection in ENTITY_COLLECTIONS:
        for entity in model.get(collection, []):
            if isinstance(entity, dict):
                yield collection, entity


def model_counts(model: Dict[str, Any]) -> Dict[str, int]:
    return {
        collection: len(model.get(collection, [])) for collection in ENTITY_COLLECTIONS
    }
