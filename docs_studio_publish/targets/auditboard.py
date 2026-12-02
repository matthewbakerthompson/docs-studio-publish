"""AuditBoard control export target.

Projects governance standards into a control catalog. The mapping is close to
one-to-one because an authored standard already carries the pieces a control
record needs:

    standard.id                   -> control identifier
    standard.statement            -> control description
    standard.verification_summary -> test procedure
    standard.owner_group          -> control owner
    standard.severity             -> risk rating
    standard.evidence_types       -> required evidence
    standard.reference_ids        -> authoritative framework crosswalk
    standard.is_key_control       -> key control flag

`statement_items` gives a finer grain: one authored requirement becomes one
testable row, which is usually how a control is actually tested.

Output is import-ready CSV plus a JSON payload for later API use. No AuditBoard
credentials are required or consumed.

Only adopted standards become controls
--------------------------------------
`controls.csv` holds adopted standards and nothing else, and no configuration
can change that. This is the file an importer maps onto the control table, so
every row in it is a control CardWorks has asserted and will be asked to
evidence. There must be no flag whose effect is "assert a hundred more".

Non-adopted standards are omitted rather than emitted with an inactive status
field, because the failure mode to design against is someone importing the file
without reading it. A row that is present is a row that gets created; a status
column only helps if the importer maps it, and mapping it wrongly or not at all
turns a Draft into a live control. Absence cannot be misread.

Retirement is the exception, and it is why `withdrawn_controls.csv` exists.
Omission is right for something never adopted, but a control that existed and
then simply stops appearing in the import leaves an open control in AuditBoard
that nobody is testing and nobody closed. So a Retired standard is named
explicitly, with the action to take, instead of vanishing.
"""

from __future__ import annotations

import csv
import io
import json
import re
from typing import Any, Dict, List, Mapping, Sequence

from ..lifecycle import (
    STATUS_RETIRED,
    GovernancePolicy,
    is_adopted,
    resolve_entity_status,
    status_of,
)
from ..model import load_model
from .base import (
    MODE_DRY_RUN,
    MODE_PUBLISH,
    PublishContext,
    PublishTarget,
    plan_rendered_files,
    target_result,
    write_rendered_files,
)

TARGET_NAME = "auditboard"

EXPORT_VERSION = "1.0.0"

_DEFAULT_RISK_BY_SEVERITY: Dict[str, str] = {
    "HIGH": "High",
    "MEDIUM": "Moderate",
    "LOW": "Low",
}

_CONTROL_COLUMNS: Sequence[str] = (
    "control_id",
    "control_title",
    "control_description",
    "control_domain",
    "control_owner",
    "risk_rating",
    "is_key_control",
    "status",
    "version",
    "test_procedure",
    "evidence_types",
    "required_data_fields",
    "framework_references",
    "related_principles",
    "related_patterns",
    "requirement_count",
    "authoritative_source",
)

_REQUIREMENT_COLUMNS: Sequence[str] = (
    "requirement_id",
    "control_id",
    "control_title",
    "requirement_text",
    "obligation",
    "risk_rating",
    "control_owner",
    "test_procedure",
    "evidence_types",
)

_CROSSWALK_COLUMNS: Sequence[str] = (
    "control_id",
    "control_title",
    "framework",
    "framework_reference_id",
    "control_domain",
    "risk_rating",
)

# Deliberately not the control columns. A withdrawal instruction is a different
# record from a control, and giving it the control shape invites someone to
# import it into the control table and recreate what they meant to close.
_WITHDRAWAL_COLUMNS: Sequence[str] = (
    "control_id",
    "control_title",
    "lifecycle_status",
    "action",
    "reason",
    "authoritative_source",
)

# The register of everything the export declined to assert. Written so the
# omission is evidence rather than an absence someone has to notice.
_EXCLUDED_COLUMNS: Sequence[str] = (
    "standard_id",
    "title",
    "lifecycle_status",
    "status_declared",
    "domain",
    "owner_group",
    "excluded_because",
)


def _clean(value: Any) -> str:
    return str(value).strip() if value is not None else ""


def _id_list(entity: Mapping[str, Any], key: str) -> List[str]:
    value = entity.get(key, [])
    if isinstance(value, str):
        return [part.strip() for part in value.replace(",", " ").split() if part.strip()]
    if isinstance(value, list):
        return [_clean(item) for item in value if _clean(item)]
    return []


def _write_csv(columns: Sequence[str], rows: Sequence[Mapping[str, Any]]) -> str:
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(
        buffer, fieldnames=list(columns), quoting=csv.QUOTE_ALL, lineterminator="\r\n"
    )
    writer.writeheader()
    for row in rows:
        writer.writerow({column: row.get(column, "") for column in columns})
    return buffer.getvalue()


#: An authored obligation, in the export's vocabulary.
_OBLIGATION_LABELS = {"must": "Mandatory", "should": "Recommended", "may": "Optional"}


def _obligation(requirement_text: str) -> str:
    """Classify a requirement by its modal verb.

    Standards are authored with deliberate `must` versus `should` language, and
    that distinction drives whether a finding is a violation or a recommendation.
    """
    lowered = f" {requirement_text.lower()} "
    if re.search(r"\bmust not\b|\bmust\b|\bshall\b|\brequired\b", lowered):
        return "Mandatory"
    if re.search(r"\bshould\b|\brecommended\b", lowered):
        return "Recommended"
    if re.search(r"\bmay\b|\bcan\b|\boptional\b", lowered):
        return "Optional"
    return "Unclassified"


def _framework_of(reference_id: str) -> str:
    """Derive the framework family from a reference id such as `NISTCSF2-ID.AM`."""
    head = reference_id.split("-", 1)[0]
    match = re.match(r"^([A-Za-z]+)", head)
    return match.group(1).upper() if match else head.upper()


class AuditBoardTarget(PublishTarget):
    name = TARGET_NAME
    description = (
        "Export governance standards as an AuditBoard-ready control catalog, "
        "requirement register, and framework crosswalk."
    )
    requires_model = True
    requires_output_dir = True

    def plan(self, context: PublishContext) -> Dict[str, Any]:
        files, summary = self._render(context)
        return target_result(
            target=self.name,
            mode=MODE_DRY_RUN,
            ok=True,
            actions=plan_rendered_files(files),
            extra={"output_dir": str(context.require_output_dir()), "summary": summary},
        )

    def publish(self, context: PublishContext) -> Dict[str, Any]:
        output_dir = context.require_output_dir()
        files, summary = self._render(context)
        actions = write_rendered_files(output_dir, files)
        return target_result(
            target=self.name,
            mode=MODE_PUBLISH,
            ok=True,
            actions=actions,
            extra={"output_dir": str(output_dir), "summary": summary},
        )

    def _render(self, context: PublishContext):
        model = load_model(context.require_model_path())
        cfg = context.target_config

        prefix = _clean(cfg.get("control_id_prefix"))
        owner_map = cfg.get("owner_map") or {}
        risk_map = {**_DEFAULT_RISK_BY_SEVERITY, **(cfg.get("risk_rating_map") or {})}
        policy = GovernancePolicy.from_mapping(self.governance_policy_config(context))

        identified = [s for s in model.get("standards", []) if _clean(s.get("id"))]

        # The one filter that matters. Applied unconditionally: `controls.csv`
        # is the control table, and no configuration may add to it.
        standards = [s for s in identified if is_adopted(s, policy)]
        not_adopted = [s for s in identified if not is_adopted(s, policy)]
        retired = [s for s in not_adopted if status_of(s, policy) == STATUS_RETIRED]

        controls = self._controls(model, standards, prefix, owner_map, risk_map)
        requirements = self._requirements(standards, controls)
        crosswalk = self._crosswalk(standards, controls)
        withdrawals = self._withdrawals(retired, prefix, policy)
        excluded = self._excluded(not_adopted, policy)

        payload = {
            "export_version": EXPORT_VERSION,
            "generated_at": _clean(model.get("generated_at")),
            "model_schema_version": _clean(model.get("schema_version")),
            "adopted_status": policy.adopted_status,
            "control_count": len(controls),
            "requirement_count": len(requirements),
            "crosswalk_count": len(crosswalk),
            "withdrawal_count": len(withdrawals),
            "excluded_count": len(excluded),
            "controls": controls,
            "withdrawals": withdrawals,
        }

        summary = {
            "controls": len(controls),
            "requirements": len(requirements),
            "crosswalk_rows": len(crosswalk),
            "key_controls": sum(1 for c in controls if c["is_key_control"] == "true"),
            "excluded_not_adopted": len(not_adopted),
            "withdrawn": len(withdrawals),
            "adopted_status": policy.adopted_status,
            # Reported rather than dropped in silence. `include_inactive` used to
            # widen `controls.csv`, and an operator who still sets it has to
            # learn that it no longer can.
            "ignored_config_keys": (
                ["include_inactive"] if cfg.get("include_inactive") else []
            ),
            "mandatory_requirements": sum(
                1 for r in requirements if r["obligation"] == "Mandatory"
            ),
        }

        files = {
            "controls.csv": _write_csv(_CONTROL_COLUMNS, controls),
            "control_requirements.csv": _write_csv(_REQUIREMENT_COLUMNS, requirements),
            "framework_crosswalk.csv": _write_csv(_CROSSWALK_COLUMNS, crosswalk),
            "withdrawn_controls.csv": _write_csv(_WITHDRAWAL_COLUMNS, withdrawals),
            "excluded_standards.csv": _write_csv(_EXCLUDED_COLUMNS, excluded),
            "controls.json": json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
            "README.md": self._readme(model, summary),
        }
        return files, summary

    def _withdrawals(
        self,
        retired: Sequence[Mapping[str, Any]],
        prefix: str,
        policy: GovernancePolicy,
    ) -> List[Dict[str, str]]:
        return [
            {
                "control_id": f"{prefix}{_clean(standard.get('id'))}",
                "control_title": _clean(standard.get("title")),
                "lifecycle_status": status_of(standard, policy),
                "action": "deactivate",
                "reason": (
                    "The standard is retired and is no longer in force. Any control "
                    "record created from an earlier export must be closed, not left "
                    "open and untested."
                ),
                "authoritative_source": _clean(standard.get("source_path")),
            }
            for standard in sorted(retired, key=lambda s: _clean(s.get("id")))
        ]

    def _excluded(
        self, not_adopted: Sequence[Mapping[str, Any]], policy: GovernancePolicy
    ) -> List[Dict[str, str]]:
        return [
            {
                "standard_id": _clean(standard.get("id")),
                "title": _clean(standard.get("title")),
                "lifecycle_status": status_of(standard, policy),
                # Resolved rather than read straight off the field, so the column
                # is right for a model built before `status_declared` existed:
                # there the authored value is still sitting in `status`.
                "status_declared": resolve_entity_status(standard, policy).declared,
                "domain": _clean(standard.get("domain")),
                "owner_group": _clean(standard.get("owner_group")),
                "excluded_because": (
                    f"Status is {status_of(standard, policy)}, not "
                    f"{policy.adopted_status}. CardWorks has not adopted this "
                    "standard, so it is not an asserted control."
                ),
            }
            for standard in sorted(not_adopted, key=lambda s: _clean(s.get("id")))
        ]

    def _controls(
        self,
        model: Mapping[str, Any],
        standards: Sequence[Mapping[str, Any]],
        prefix: str,
        owner_map: Mapping[str, Any],
        risk_map: Mapping[str, Any],
    ) -> List[Dict[str, str]]:
        pattern_names = {
            _clean(p.get("id")): _clean(p.get("name"))
            for p in model.get("patterns", [])
            if _clean(p.get("id"))
        }
        controls: List[Dict[str, str]] = []
        for standard in standards:
            raw_id = _clean(standard.get("id"))
            severity = _clean(standard.get("severity")).upper()
            owner = _clean(standard.get("owner_group"))
            related_patterns = _id_list(standard, "supported_by_pattern_ids")
            statement_items = _id_list(standard, "statement_items")
            controls.append(
                {
                    "control_id": f"{prefix}{raw_id}",
                    "control_title": _clean(standard.get("title")),
                    "control_description": _clean(standard.get("statement")),
                    "control_domain": _clean(standard.get("domain")),
                    "control_owner": _clean(owner_map.get(owner, owner)),
                    "risk_rating": _clean(risk_map.get(severity, severity)),
                    "is_key_control": "true" if standard.get("is_key_control") else "false",
                    "status": _clean(standard.get("status")),
                    "version": _clean(standard.get("version")),
                    "test_procedure": _clean(standard.get("verification_summary")),
                    "evidence_types": "; ".join(
                        e for e in _id_list(standard, "evidence_types") if e.lower() != "none"
                    ),
                    "required_data_fields": "; ".join(_id_list(standard, "required_fields")),
                    "framework_references": "; ".join(_id_list(standard, "reference_ids")),
                    "related_principles": "; ".join(
                        _id_list(standard, "derived_principle_ids")
                    ),
                    "related_patterns": "; ".join(
                        f"{pid} ({pattern_names.get(pid, 'unknown pattern')})"
                        for pid in related_patterns
                    ),
                    "requirement_count": str(len(statement_items)),
                    "authoritative_source": _clean(standard.get("source_path")),
                }
            )
        return controls

    def _requirements(
        self,
        standards: Sequence[Mapping[str, Any]],
        controls: Sequence[Mapping[str, str]],
    ) -> List[Dict[str, str]]:
        control_by_raw_id = {
            _clean(s.get("id")): c for s, c in zip(standards, controls)
        }
        requirements: List[Dict[str, str]] = []
        for standard in standards:
            raw_id = _clean(standard.get("id"))
            control = control_by_raw_id[raw_id]
            authored = [r for r in standard.get("requirements") or [] if isinstance(r, Mapping)]
            items = (
                [(_clean(r.get("key")), _clean(r.get("obligation")), _clean(r.get("text"))) for r in authored]
                or [("", "", t) for t in _id_list(standard, "statement_items")]
                or [("", "", _clean(standard.get("statement")))]
            )
            for index, (key, obligation, text) in enumerate(items, start=1):
                if not text:
                    continue
                # The authored key when there is one: it is never renumbered, so
                # the GRC tool's test history stays on the requirement. Position
                # is the fallback for content that has not authored its ids, and
                # the quality gate will not let such a standard be Adopted.
                requirement_key = key or f"R{index:02d}"
                requirements.append(
                    {
                        "requirement_id": f"{control['control_id']}-{requirement_key}",
                        "control_id": control["control_id"],
                        "control_title": control["control_title"],
                        "requirement_text": text,
                        "obligation": _OBLIGATION_LABELS.get(obligation) or _obligation(text),
                        "risk_rating": control["risk_rating"],
                        "control_owner": control["control_owner"],
                        "test_procedure": control["test_procedure"],
                        "evidence_types": control["evidence_types"],
                    }
                )
        return requirements

    def _crosswalk(
        self,
        standards: Sequence[Mapping[str, Any]],
        controls: Sequence[Mapping[str, str]],
    ) -> List[Dict[str, str]]:
        rows: List[Dict[str, str]] = []
        for standard, control in zip(standards, controls):
            for reference_id in _id_list(standard, "reference_ids"):
                rows.append(
                    {
                        "control_id": control["control_id"],
                        "control_title": control["control_title"],
                        "framework": _framework_of(reference_id),
                        "framework_reference_id": reference_id,
                        "control_domain": control["control_domain"],
                        "risk_rating": control["risk_rating"],
                    }
                )
        return rows

    def _readme(self, model: Mapping[str, Any], summary: Mapping[str, Any]) -> str:
        return "\n".join(
            [
                "# AuditBoard control export",
                "",
                "Generated from the canonical Docs Studio governance model. Do not edit by",
                "hand: the next build overwrites this directory.",
                "",
                "## Read this before importing",
                "",
                f"`controls.csv` contains only standards whose lifecycle status is"
                f" `{summary['adopted_status']}`. Every row in it is a control this"
                " organization has asserted and will be asked to evidence. No"
                " configuration option adds rows to that file.",
                "",
                f"{summary['excluded_not_adopted']} standard(s) were excluded because they are"
                " not adopted. They are listed in `excluded_standards.csv` with the status that"
                " excluded them. They are omitted from `controls.csv` rather than included with"
                " an inactive status, because a row that is present is a row an importer"
                " creates, and that must not depend on whether someone mapped a status column.",
                "",
                "## Contents",
                "",
                f"- `controls.csv` — {summary['controls']} controls, one per adopted standard.",
                f"- `control_requirements.csv` — {summary['requirements']} testable requirements,"
                " one per authored statement of an adopted standard.",
                f"- `framework_crosswalk.csv` — {summary['crosswalk_rows']} rows mapping controls"
                " to authoritative frameworks.",
                f"- `withdrawn_controls.csv` — {summary['withdrawn']} control(s) to deactivate."
                " These standards were adopted and are now retired. They are named explicitly"
                " because a control that silently stops appearing in an import stays open in"
                " AuditBoard with nobody testing it.",
                f"- `excluded_standards.csv` — {summary['excluded_not_adopted']} standard(s) that"
                " are not asserted controls, with the reason for each.",
                "- `controls.json` — the same control set for API-based import.",
                "",
                "## Field mapping",
                "",
                "| Governance field | Control field |",
                "| --- | --- |",
                "| `id` | `control_id` |",
                "| `statement` | `control_description` |",
                "| `verification_summary` | `test_procedure` |",
                "| `owner_group` | `control_owner` |",
                "| `severity` | `risk_rating` |",
                "| `evidence_types` | `evidence_types` |",
                "| `reference_ids` | `framework_references` |",
                "| `is_key_control` | `is_key_control` |",
                "",
                "## Interpretation notes",
                "",
                f"- {summary['key_controls']} controls are flagged as key controls because the"
                " governance standard behind them is declared one.",
                f"- {summary['mandatory_requirements']} requirements are classified `Mandatory`"
                " from their authored modal verb (`must` or `shall`); `should` becomes"
                " `Recommended`.",
                f"- The `status` column reads `{summary['adopted_status']}` on every row by"
                " construction, because nothing else is exported.",
                "- `control_type` and `control_frequency` are intentionally not emitted. They"
                " cannot be derived from the governance content without guessing, so they should"
                " be set during AuditBoard onboarding.",
                "",
                f"Generated at {_clean(model.get('generated_at'))} from model schema version"
                f" {_clean(model.get('schema_version'))}.",
                "",
            ]
        )
