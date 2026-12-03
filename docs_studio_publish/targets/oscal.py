"""The adopted standards as a tool-neutral OSCAL control catalog.

AuditBoard is the GRC tool today and is to be replaced. A replacement should be
a configuration change, not a new reading of the governance, so the export the
next tool imports is a published standard rather than one vendor's CSV: NIST's
Open Security Controls Assessment Language (OSCAL), catalog model, JSON.

    standard                      -> control (`sec-03`, labelled with the
                                     prefixed id the AuditBoard export uses)
    standard domain               -> group
    requirements[] (R01 (must))   -> statement items, each labelled with its
                                     permanent requirement id and obligation
    verification_summary,
    evidence_types                -> an assessment-method part
    reference_ids                 -> links to back-matter resources, described
                                     from the reference catalog
    Retired standard              -> a control with `status: withdrawn`, so a
                                     tool closes it rather than leaving it open

Standards in force are controls (Adopted, and Deprecated ones labelled with
their `lifecycle-status`), and Retired ones are listed as withdrawn,
the same selection the `auditboard` target makes (`docs_studio_publish.controls`).
Properties that are not OSCAL's own carry a namespace, `prop_namespace`, which
should be a URI the organization owns; the default is a URN that claims nothing.

Every uuid is a version-5 uuid of a stable name, so building the same content
twice yields the same catalog and a diff shows only what changed.

How the catalog is assured (test procedures, frequency, results, issues,
exception instances) is the GRC tool's, not this repository's, so none of it is
written here.
"""

from __future__ import annotations

import json
import re
import uuid
from typing import Any, Dict, List, Mapping

from ..controls import requirements_of, select_controls
from ..lifecycle import GovernancePolicy, status_of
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

TARGET_NAME = "oscal"
OSCAL_VERSION = "1.1.2"
DEFAULT_NAMESPACE = "urn:docs-studio-publish:governance"
DEFAULT_TITLE = "Architecture governance control catalog"
CATALOG_FILE = "catalog.oscal.json"


def _clean(value: Any) -> str:
    return str(value).strip() if value is not None else ""


def _token(value: str) -> str:
    """An OSCAL id token: a letter or underscore, then letters, digits, `-_.`."""
    token = re.sub(r"[^A-Za-z0-9_.-]+", "-", value.strip().lower()).strip("-")
    return token if re.match(r"^[A-Za-z_]", token) else f"_{token}"


def _list(entity: Mapping[str, Any], key: str) -> List[str]:
    value = entity.get(key) or []
    if isinstance(value, str):
        value = value.replace(",", " ").split()
    return [_clean(v) for v in value if _clean(v) and _clean(v).lower() not in ("none", "tbd")]


class OscalCatalogTarget(PublishTarget):
    name = TARGET_NAME
    description = (
        "Export adopted standards as a tool-neutral OSCAL control catalog, keyed by "
        "authored requirement ids, for whichever GRC tool imports it."
    )
    requires_model = True
    requires_output_dir = True

    def plan(self, context: PublishContext) -> Dict[str, Any]:
        files, summary = self._render(context)
        return target_result(
            target=self.name, mode=MODE_DRY_RUN, ok=True, actions=plan_rendered_files(files),
            extra={"output_dir": str(context.require_output_dir()), "summary": summary},
        )

    def publish(self, context: PublishContext) -> Dict[str, Any]:
        output_dir = context.require_output_dir()
        files, summary = self._render(context)
        return target_result(
            target=self.name, mode=MODE_PUBLISH, ok=True, actions=write_rendered_files(output_dir, files),
            extra={"output_dir": str(output_dir), "summary": summary},
        )

    # -- rendering ---------------------------------------------------------------

    def _render(self, context: PublishContext):
        model = load_model(context.require_model_path())
        cfg = context.target_config
        self._ns = _clean(cfg.get("prop_namespace")) or DEFAULT_NAMESPACE
        self._prefix = _clean(cfg.get("control_id_prefix"))
        owner_map = cfg.get("owner_map") or {}
        title = _clean(cfg.get("catalog_title")) or DEFAULT_TITLE
        policy = GovernancePolicy.from_mapping(self.governance_policy_config(context))

        selection = select_controls(model, policy)
        references = {
            _clean(r.get("reference_id")): r
            for r in model.get("references") or []
            if isinstance(r, Mapping) and _clean(r.get("reference_id"))
        }

        cited: List[str] = []
        groups: Dict[str, Dict[str, Any]] = {}
        requirement_count = 0
        for standard in selection.in_force:
            control = self._control(standard, owner_map, policy)
            requirement_count += len(control["parts"][0]["parts"]) if control.get("parts") else 0
            self._group(groups, standard)["controls"].append(control)
            cited.extend(r for r in _list(standard, "reference_ids") if r not in cited)
        for standard in selection.retired:
            self._group(groups, standard)["controls"].append(self._withdrawn(standard, policy))

        resources = [self._resource(rid, references.get(rid)) for rid in cited]
        uuids = {rid: res["uuid"] for rid, res in zip(cited, resources)}
        for group in groups.values():
            for control in group["controls"]:
                for link in control.get("links", []):
                    link["href"] = "#" + uuids[link.pop("_rid")]

        catalog: Dict[str, Any] = {
            "uuid": self._uuid("catalog", title),
            "metadata": {
                "title": title,
                "last-modified": _clean(model.get("generated_at")) or "1970-01-01T00:00:00Z",
                "version": _clean(model.get("version")) or "v1",
                "oscal-version": OSCAL_VERSION,
                "props": [self._prop("adopted-status", policy.adopted_status),
                          self._prop("model-schema-version", _clean(model.get("schema_version")) or "unknown")],
            },
            "groups": [groups[k] for k in sorted(groups)],
        }
        if resources:
            catalog["back-matter"] = {"resources": resources}

        summary = {
            "controls": len(selection.in_force),
            "requirements": requirement_count,
            "withdrawn": len(selection.retired),
            # Not `excluded_not_adopted`: the auditboard export counts the retired
            # among its exclusions, and here they are in the catalog as withdrawn.
            "not_in_catalog": len(selection.not_in_force) - len(selection.retired),
            "references": len(resources),
            "unresolved_references": sorted(r for r in cited if r not in references),
            "adopted_status": policy.adopted_status,
            "prop_namespace": self._ns,
        }
        files = {
            CATALOG_FILE: json.dumps({"catalog": catalog}, indent=2, ensure_ascii=False) + "\n",
            "README.md": self._readme(model, summary),
        }
        return files, summary

    def _uuid(self, kind: str, name: str) -> str:
        return str(uuid.uuid5(uuid.NAMESPACE_URL, f"{self._ns}/{kind}/{name}"))

    def _prop(self, name: str, value: str, *, own: bool = False) -> Dict[str, str]:
        prop = {"name": name, "value": value}
        if not own:
            prop["ns"] = self._ns
        return prop

    def _group(self, groups: Dict[str, Dict[str, Any]], standard: Mapping[str, Any]) -> Dict[str, Any]:
        key = _token(_clean(standard.get("id")).split("-", 1)[0])
        if key not in groups:
            groups[key] = {"id": key, "class": "governance-domain",
                           "title": _clean(standard.get("domain")) or key.upper(), "controls": []}
        return groups[key]

    def _control(self, standard: Mapping[str, Any], owner_map: Mapping[str, Any],
                 policy: GovernancePolicy) -> Dict[str, Any]:
        sid = _clean(standard.get("id"))
        cid = _token(sid)
        owner = _clean(standard.get("owner_group"))
        props = [self._prop("label", f"{self._prefix}{sid}", own=True),
                 self._prop("lifecycle-status", status_of(standard, policy)),
                 self._prop("key-control", "true" if standard.get("is_key_control") else "false")]
        props += [self._prop("policy", pid) for pid in _list(standard, "policy_ids")]
        for name, value in (("severity", _clean(standard.get("severity")).upper()),
                            ("owner", _clean(owner_map.get(owner, owner))),
                            ("version", _clean(standard.get("version"))),
                            ("source-path", _clean(standard.get("source_path")))):
            if value:
                props.append(self._prop(name, value))

        items = []
        for requirement in requirements_of(standard):
            item_props = [self._prop("label", f"{self._prefix}{sid}-{requirement.key}", own=True)]
            if requirement.obligation:
                item_props.append(self._prop("obligation", requirement.obligation))
            if not requirement.authored:
                item_props.append(self._prop("requirement-id-authored", "false"))
            items.append({"id": f"{cid}_smt.{_token(requirement.key)}", "name": "item",
                          "props": item_props, "prose": requirement.text})
        parts: List[Dict[str, Any]] = [{"id": f"{cid}_smt", "name": "statement", "parts": items}]

        verification = _clean(standard.get("verification_summary"))
        evidence = _list(standard, "evidence_types")
        fields = _list(standard, "required_fields")
        if verification or evidence or fields:
            method: Dict[str, Any] = {"id": f"{cid}_asm", "name": "assessment-method"}
            method_props = [self._prop("evidence-type", e) for e in evidence]
            method_props += [self._prop("required-field", f) for f in fields]
            if method_props:
                method["props"] = method_props
            method["prose"] = verification or "Verification is described by the evidence listed."
            parts.append(method)

        control: Dict[str, Any] = {"id": cid, "class": "architecture-standard",
                                   "title": _clean(standard.get("title")) or sid,
                                   "props": props, "parts": parts}
        links = [{"_rid": rid, "rel": "reference", "text": rid} for rid in _list(standard, "reference_ids")]
        if links:
            control["links"] = links
        return control

    def _withdrawn(self, standard: Mapping[str, Any], policy: GovernancePolicy) -> Dict[str, Any]:
        sid = _clean(standard.get("id"))
        return {"id": _token(sid), "class": "architecture-standard",
                "title": _clean(standard.get("title")) or sid,
                "props": [self._prop("label", f"{self._prefix}{sid}", own=True),
                          self._prop("status", "withdrawn", own=True),
                          self._prop("lifecycle-status", status_of(standard, policy))]}

    def _resource(self, rid: str, row: Mapping[str, Any] | None) -> Dict[str, Any]:
        resource: Dict[str, Any] = {"uuid": self._uuid("reference", rid)}
        if row is None:
            resource["title"] = rid
            resource["props"] = [self._prop("reference-id", rid), self._prop("resolved", "false")]
            return resource
        framework = _clean(row.get("framework"))
        section = _clean(row.get("section_or_control"))
        resource["title"] = " -- ".join(p for p in (framework, section) if p) or rid
        if _clean(row.get("summary")):
            resource["description"] = _clean(row.get("summary"))
        resource["props"] = [self._prop("reference-id", rid)]
        if framework:
            resource["props"].append(self._prop("framework", framework))
        citation = ", ".join(p for p in (_clean(row.get("document_title")), _clean(row.get("version")),
                                         section) if p)
        if citation:
            resource["citation"] = {"text": citation}
        links = [{"href": _clean(row.get(k))} for k in ("canonical_url", "pdf_url") if _clean(row.get(k))]
        if links:
            resource["rlinks"] = links
        return resource

    def _readme(self, model: Mapping[str, Any], summary: Mapping[str, Any]) -> str:
        unresolved = summary["unresolved_references"]
        return "\n".join([
            "# OSCAL control catalog",
            "",
            "Generated from the canonical governance model. Do not edit by hand: the next",
            "build overwrites this directory.",
            "",
            f"`{CATALOG_FILE}` is an OSCAL {OSCAL_VERSION} catalog. It is the tool-neutral form of",
            "the control export: a GRC tool that imports OSCAL reads it directly, and one",
            "that does not gets a thin projection of it, as the `auditboard` target is.",
            "",
            f"- {summary['controls']} controls, one per standard in force: status"
            f" `{summary['adopted_status']}`, or `Deprecated` (still binding, being phased out).",
            f"- {summary['requirements']} requirements, each a statement item labelled with its"
            " permanent requirement id and its obligation (`must`, `should`, `may`).",
            f"- {summary['withdrawn']} withdrawn control(s): standards that were adopted and are now"
            " retired. A tool should close the control it created for each.",
            f"- {summary['not_in_catalog']} standard(s) are not in the catalog at all: they are not"
            " in force and never were (Draft, Proposed or Deferred).",
            f"- {summary['references']} framework references in the back matter"
            + (f"; {len(unresolved)} not in the reference catalog: {', '.join(unresolved)}." if unresolved else "."),
            "",
            f"Properties that are not OSCAL's own are in the namespace `{summary['prop_namespace']}`.",
            "",
            "Test procedures, frequency, results, issues and exception instances are the GRC",
            "tool's to hold; this catalog says what is required, not how it is assured.",
            "",
            f"Generated at {_clean(model.get('generated_at'))} from model schema version"
            f" {_clean(model.get('schema_version'))}.",
            "",
        ])
