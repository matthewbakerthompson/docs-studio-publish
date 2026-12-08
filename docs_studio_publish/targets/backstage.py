"""Backstage catalog target.

Generates Backstage catalog entities and per-pattern TechDocs from the canonical
model, replacing the hand-maintained pilot seeds that drifted from the content.

Entity model rationale
----------------------
Governance artifacts are modeled as `Resource` with an explicit `spec.type`
(`architecture-principle`, `architecture-standard`, `architecture-pattern`)
rather than `Component`. A standard is not a piece of software: `Component`
implies a buildable, deployable unit and pollutes software-catalog views.
`Resource` is the most neutral owned-entity kind that Backstage accepts with no
backend plugin, so this output imports into a stock instance unchanged.

If the organization later adds a catalog processor for custom kinds, only
`_KIND` and `_entity_ref` need to change.

Lifecycle status
----------------
Retired entities are not emitted. Backstage models entities as owned things that
exist, and an owned Resource carrying a standard that is no longer in force
gives engineers a rule to follow and an owner a thing to maintain, both wrongly.
A retired standard should leave the catalog the way a decommissioned service
does.

Draft, Proposed and Deferred entities *are* emitted, labelled with their status
and with `adopted`. Backstage is a discovery surface: an engineer being able to
find a proposed standard, and see that it is proposed, is more useful than not
finding it. The labels are what makes that safe, and they are labels rather than
annotations so they can be filtered and faceted in the catalog UI.
"""

from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List, Mapping

import yaml

from ..lifecycle import GovernancePolicy, is_adopted, is_retired, status_of
from ..links import LinkTemplates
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

TARGET_NAME = "backstage"

_KIND = "Resource"
_NAMESPACE = "default"

_TYPE_PRINCIPLE = "architecture-principle"
_TYPE_STANDARD = "architecture-standard"
_TYPE_PATTERN = "architecture-pattern"

_ANNOTATION_PREFIX = "architecture.governance"

# Backstage entity names: alphanumeric plus -_. and at most 63 characters.
_NAME_SAFE_RE = re.compile(r"[^a-z0-9._-]+")
_LABEL_SAFE_RE = re.compile(r"[^a-zA-Z0-9._-]+")


def _entity_name(prefix: str, raw_id: str) -> str:
    slug = _NAME_SAFE_RE.sub("-", str(raw_id).strip().lower()).strip("-._")
    return f"{prefix}-{slug}"[:63].rstrip("-._")


def _group_name(raw: str) -> str:
    slug = _NAME_SAFE_RE.sub("-", str(raw).strip().lower()).strip("-._")
    return slug[:63].rstrip("-._") or "unowned"


def _label_value(raw: str) -> str:
    return _LABEL_SAFE_RE.sub("-", str(raw).strip()).strip("-._")[:63]


def _entity_ref(prefix: str, raw_id: str) -> str:
    return f"resource:{_NAMESPACE}/{_entity_name(prefix, raw_id)}"


def _dump_entities(entities: Iterable[Mapping[str, Any]]) -> str:
    return yaml.safe_dump_all(
        list(entities),
        sort_keys=False,
        default_flow_style=False,
        allow_unicode=True,
        width=100,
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


def _description(text: str, limit: int = 900) -> str:
    """Backstage renders descriptions inline, so keep them readable but bounded."""
    collapsed = re.sub(r"\s+", " ", text).strip()
    if len(collapsed) <= limit:
        return collapsed
    return collapsed[: limit - 1].rstrip() + "…"


class BackstageTarget(PublishTarget):
    name = TARGET_NAME
    description = (
        "Generate Backstage catalog entities and per-pattern TechDocs from the canonical model."
    )
    requires_model = True
    requires_output_dir = True

    def plan(self, context: PublishContext) -> Dict[str, Any]:
        files = self._render(context)
        return target_result(
            target=self.name,
            mode=MODE_DRY_RUN,
            ok=True,
            actions=plan_rendered_files(files),
            extra={"output_dir": str(context.require_output_dir())},
        )

    def publish(self, context: PublishContext) -> Dict[str, Any]:
        output_dir = context.require_output_dir()
        files = self._render(context)
        actions = write_rendered_files(output_dir, files)
        return target_result(
            target=self.name,
            mode=MODE_PUBLISH,
            ok=True,
            actions=actions,
            extra={"output_dir": str(output_dir)},
        )

    def _render(self, context: PublishContext) -> Dict[str, str]:
        model = load_model(context.require_model_path())
        cfg = context.target_config
        docs_base_url = _clean(cfg.get("docs_base_url"))
        owner_fallback = _clean(cfg.get("default_owner")) or "ea"
        # One prefix for every governance annotation, on a domain the
        # organization controls; the default is only a default.
        self._prefix = _clean(cfg.get("annotation_prefix")) or _ANNOTATION_PREFIX
        self._docs_url_template = _clean(cfg.get("docs_url_template"))
        self._docs_base_url = docs_base_url
        # The target's own templates win; the shared `links` block fills any
        # that are empty. Both render through LinkTemplates, so path encoding
        # applies to either source.
        shared = LinkTemplates.from_mapping(context.links)
        self._source_links = LinkTemplates(
            source_url_template=_clean(cfg.get("source_url_template")) or shared.source_url_template,
            edit_url_template=_clean(cfg.get("edit_url_template")) or shared.edit_url_template,
        )
        # Owners map to the organization's own groups, which Backstage loads
        # from the identity provider; generating Groups here would compete with
        # them. Generation stays the default so a bare catalog still resolves.
        self._owner_map = {
            _clean(k): _clean(v) for k, v in (cfg.get("owner_map") or {}).items() if _clean(k) and _clean(v)
        }
        generate_groups = cfg.get("generate_groups", True) is not False
        policy = GovernancePolicy.from_mapping(self.governance_policy_config(context))

        def catalogued(collection: str) -> List[Mapping[str, Any]]:
            return [
                e
                for e in model.get(collection, [])
                if _clean(e.get("id")) and not is_retired(e, policy)
            ]

        principles = catalogued("principles")
        standards = catalogued("standards")
        patterns = catalogued("patterns")

        # Withholding an entity has to withhold the edges into it too. Backstage
        # accepts a `dependsOn` naming an entity it does not have, and shows a
        # relation that leads nowhere; pruning keeps the graph to what exists.
        emitted = {
            "principle": {_clean(e.get("id")) for e in principles},
            "standard": {_clean(e.get("id")) for e in standards},
            "pattern": {_clean(e.get("id")) for e in patterns},
        }

        files: Dict[str, str] = {}
        if generate_groups:
            files["entities/groups.yaml"] = _dump_entities(self._groups(standards, owner_fallback))
        files.update({
            "entities/domains.yaml": _dump_entities(self._domains(standards)),
            "entities/principles.yaml": _dump_entities(
                self._principles(principles, docs_base_url, owner_fallback)
            ),
            "entities/standards.yaml": _dump_entities(
                self._standards(standards, docs_base_url, owner_fallback, emitted)
            ),
            "entities/patterns.yaml": _dump_entities(
                self._patterns(patterns, docs_base_url, owner_fallback, emitted)
            ),
        })

        techdocs_targets: List[str] = []
        for pattern in patterns:
            pattern_id = _clean(pattern.get("id"))
            slug = _entity_name("pattern", pattern_id)
            files[f"techdocs/{slug}/catalog-info.yaml"] = _dump_entities(
                [self._techdocs_entity(pattern, owner_fallback)]
            )
            files[f"techdocs/{slug}/mkdocs.yml"] = self._mkdocs(pattern)
            files[f"techdocs/{slug}/docs/index.md"] = self._techdocs_index(
                pattern, model, docs_base_url
            )
            techdocs_targets.append(f"./techdocs/{slug}/catalog-info.yaml")

        files["catalog-info.yaml"] = _dump_entities(
            [self._location(model, techdocs_targets, groups=generate_groups)]
        )
        # Emitted counts, not the model's declared counts: retired entities are
        # not in the catalog, and a README that reported the model's totals would
        # describe a catalog that does not exist.
        files["README.md"] = self._readme(
            model,
            {
                "principles": len(principles),
                "standards": len(standards),
                "patterns": len(patterns),
                "adopted_standards": sum(1 for s in standards if is_adopted(s)),
                "retired_excluded": sum(
                    len(
                        [
                            e
                            for e in model.get(collection, [])
                            if _clean(e.get("id")) and is_retired(e, policy)
                        ]
                    )
                    for collection in ("principles", "standards", "patterns")
                ),
            },
        )
        return files

    # -- entity builders -------------------------------------------------

    def _location(
        self, model: Mapping[str, Any], techdocs_targets: List[str], *, groups: bool = True
    ) -> Dict[str, Any]:
        return {
            "apiVersion": "backstage.io/v1alpha1",
            "kind": "Location",
            "metadata": {
                "name": "architecture-governance",
                "description": (
                    "Generated Architecture governance catalog: principles, standards, "
                    "and patterns. Do not edit by hand."
                ),
                "annotations": {
                    f"{self._prefix}/generated-at": _clean(model.get("generated_at")),
                    f"{self._prefix}/model-schema-version": _clean(
                        model.get("schema_version")
                    ),
                },
            },
            # No `type`: the targets inherit the type of the location that
            # registered this one -- a repository URL in practice -- rather than
            # being read from the Backstage server's own disk.
            "spec": {
                "targets": [
                    *(["./entities/groups.yaml"] if groups else []),
                    "./entities/domains.yaml",
                    "./entities/principles.yaml",
                    "./entities/standards.yaml",
                    "./entities/patterns.yaml",
                    *techdocs_targets,
                ],
            },
        }

    def _owner_ref(self, owner: str) -> str:
        """The entity ref of an owner: the organization's own group when
        owner_map names one, else the group this target generates."""
        mapped = self._owner_map.get(_clean(owner))
        if mapped:
            return mapped if ":" in mapped else f"group:{_NAMESPACE}/{mapped}"
        return f"group:{_NAMESPACE}/{_group_name(owner)}"

    def _groups(
        self, standards: List[Mapping[str, Any]], owner_fallback: str
    ) -> List[Dict[str, Any]]:
        owners = sorted(
            {_clean(s.get("owner_group")) for s in standards if _clean(s.get("owner_group"))}
        )
        if not owners:
            owners = [owner_fallback]
        return [
            {
                "apiVersion": "backstage.io/v1alpha1",
                "kind": "Group",
                "metadata": {
                    "name": _group_name(owner),
                    "title": owner,
                    "description": f"Accountable owner group for {owner} governance content.",
                },
                "spec": {"type": "team", "children": []},
            }
            for owner in owners
        ]

    def _domains(self, standards: List[Mapping[str, Any]]) -> List[Dict[str, Any]]:
        domains: Dict[str, int] = {}
        for standard in standards:
            domain = _clean(standard.get("domain"))
            if domain:
                domains[domain] = domains.get(domain, 0) + 1
        return [
            {
                "apiVersion": "backstage.io/v1alpha1",
                "kind": "Domain",
                "metadata": {
                    "name": _entity_name("domain", domain),
                    "title": domain,
                    "description": f"{count} architecture standard(s) govern this domain.",
                },
                "spec": {"owner": self._owner_ref("ea")},
            }
            for domain, count in sorted(domains.items())
        ]

    def _base_metadata(
        self,
        *,
        prefix: str,
        raw_id: str,
        title: str,
        description: str,
        docs_base_url: str,
        source_path: str,
        extra_annotations: Mapping[str, str] | None = None,
        extra_labels: Mapping[str, str] | None = None,
        tags: Iterable[str] = (),
    ) -> Dict[str, Any]:
        annotations = {f"{self._prefix}/id": raw_id}
        if source_path:
            annotations[f"{self._prefix}/source-path"] = source_path
            # Where the record is authored, so "View source" and "Edit" in
            # Backstage open the governance repository's file. Backstage sets
            # managed-by-location itself and an entity must not.
            view_url = self._source_links.render("source_url_template", path=source_path)
            if view_url:
                annotations["backstage.io/view-url"] = view_url
            edit_url = self._source_links.render("edit_url_template", path=source_path)
            if edit_url:
                annotations["backstage.io/edit-url"] = edit_url
        if extra_annotations:
            annotations.update({k: v for k, v in extra_annotations.items() if v})

        metadata: Dict[str, Any] = {
            "name": _entity_name(prefix, raw_id),
            "title": f"{raw_id} — {title}" if title else raw_id,
            "description": description,
            "annotations": annotations,
        }
        labels = {k: _label_value(v) for k, v in (extra_labels or {}).items() if _clean(v)}
        if labels:
            metadata["labels"] = labels
        tag_list = sorted({_label_value(t).lower() for t in tags if _clean(t)})
        if tag_list:
            metadata["tags"] = tag_list
        docs_url = self._docs_url(prefix, raw_id)
        if docs_url:
            metadata["links"] = [
                {
                    "url": docs_url,
                    "title": f"{raw_id} published document",
                    "icon": "docs",
                }
            ]
        return metadata

    def _docs_url(self, prefix: str, raw_id: str) -> str:
        """Where a reader finds the record's published page, or "".

        `docs_url_template` names any page scheme -- {kind}, {id}, {id_lower}
        and {name} are filled in -- for example a SharePoint page library.
        `docs_base_url` alone means the `site` target's pages, which are named
        `<kind>-<id>.html` like the entities here. It used to append
        `<ID>.html`, a file no target writes.
        """
        name = _entity_name(prefix, raw_id)
        if self._docs_url_template:
            return self._docs_url_template.format(kind=prefix, id=raw_id, id_lower=raw_id.lower(), name=name)
        if self._docs_base_url:
            return f"{self._docs_base_url.rstrip('/')}/{name}.html"
        return ""

    def _principles(
        self,
        principles: List[Mapping[str, Any]],
        docs_base_url: str,
        owner_fallback: str,
    ) -> List[Dict[str, Any]]:
        entities = []
        for principle in principles:
            raw_id = _clean(principle.get("id"))
            entities.append(
                {
                    "apiVersion": "backstage.io/v1alpha1",
                    "kind": _KIND,
                    "metadata": self._base_metadata(
                        prefix="principle",
                        raw_id=raw_id,
                        title=_clean(principle.get("title")),
                        description=_description(_clean(principle.get("statement"))),
                        docs_base_url=docs_base_url,
                        source_path=_clean(principle.get("source_path")),
                        extra_annotations={
                            f"{self._prefix}/domain": _clean(principle.get("domain")),
                        },
                        extra_labels={
                            "status": status_of(principle),
                            "adopted": "true" if is_adopted(principle) else "false",
                        },
                        tags=["architecture-principle"],
                    ),
                    "spec": {
                        "type": _TYPE_PRINCIPLE,
                        "owner": self._owner_ref(owner_fallback),
                    },
                }
            )
        return entities

    def _standards(
        self,
        standards: List[Mapping[str, Any]],
        docs_base_url: str,
        owner_fallback: str,
        emitted: Mapping[str, set],
    ) -> List[Dict[str, Any]]:
        entities = []
        for standard in standards:
            raw_id = _clean(standard.get("id"))
            owner = _clean(standard.get("owner_group")) or owner_fallback
            depends_on = [
                _entity_ref("principle", pid)
                for pid in _id_list(standard, "derived_principle_ids")
                if pid in emitted["principle"]
            ]
            references = _id_list(standard, "reference_ids")
            entities.append(
                {
                    "apiVersion": "backstage.io/v1alpha1",
                    "kind": _KIND,
                    "metadata": self._base_metadata(
                        prefix="standard",
                        raw_id=raw_id,
                        title=_clean(standard.get("title")),
                        description=_description(_clean(standard.get("statement"))),
                        docs_base_url=docs_base_url,
                        source_path=_clean(standard.get("source_path")),
                        extra_annotations={
                            f"{self._prefix}/domain": _clean(standard.get("domain")),
                            f"{self._prefix}/verification": _description(
                                _clean(standard.get("verification_summary")), 300
                            ),
                            f"{self._prefix}/evidence-types": ", ".join(
                                _id_list(standard, "evidence_types")
                            ),
                            f"{self._prefix}/framework-references": ", ".join(references),
                            f"{self._prefix}/required-fields": ", ".join(
                                _id_list(standard, "required_fields")
                            ),
                        },
                        extra_labels={
                            "severity": _clean(standard.get("severity")),
                            "status": status_of(standard),
                            # A boolean label alongside the status, so a catalog
                            # filter for "what is actually in force" does not
                            # depend on knowing which status word means adopted.
                            "adopted": "true" if is_adopted(standard) else "false",
                            "key-control": "true"
                            if standard.get("is_key_control")
                            else "false",
                        },
                        tags=[
                            "architecture-standard",
                            _clean(standard.get("domain")),
                            _clean(standard.get("severity")),
                        ],
                    ),
                    "spec": {
                        "type": _TYPE_STANDARD,
                        "owner": self._owner_ref(owner),
                        **({"dependsOn": depends_on} if depends_on else {}),
                    },
                }
            )
        return entities

    def _patterns(
        self,
        patterns: List[Mapping[str, Any]],
        docs_base_url: str,
        owner_fallback: str,
        emitted: Mapping[str, set],
    ) -> List[Dict[str, Any]]:
        entities = []
        for pattern in patterns:
            raw_id = _clean(pattern.get("id"))
            depends_on = [
                _entity_ref("standard", sid)
                for sid in _id_list(pattern, "satisfies_standard_ids")
                if sid in emitted["standard"]
            ] + [
                _entity_ref("principle", pid)
                for pid in _id_list(pattern, "derived_principle_ids")
                if pid in emitted["principle"]
            ]
            entities.append(
                {
                    "apiVersion": "backstage.io/v1alpha1",
                    "kind": _KIND,
                    "metadata": self._base_metadata(
                        prefix="pattern",
                        raw_id=raw_id,
                        title=_clean(pattern.get("name")),
                        description=_description(_clean(pattern.get("summary"))),
                        docs_base_url=docs_base_url,
                        source_path=_clean(pattern.get("source_path")),
                        extra_annotations={
                            f"{self._prefix}/domain": _clean(
                                pattern.get("primary_domain")
                            ),
                            f"{self._prefix}/last-reviewed": _clean(
                                pattern.get("last_reviewed")
                            ),
                            f"{self._prefix}/satisfies-standards": ", ".join(
                                _id_list(pattern, "satisfies_standard_ids")
                            ),
                        },
                        extra_labels={
                            "status": status_of(pattern),
                            "adopted": "true" if is_adopted(pattern) else "false",
                        },
                        tags=["architecture-pattern", _clean(pattern.get("primary_domain"))],
                    ),
                    "spec": {
                        "type": _TYPE_PATTERN,
                        "owner": self._owner_ref(owner_fallback),
                        **({"dependsOn": depends_on} if depends_on else {}),
                    },
                }
            )
        return entities

    def _techdocs_entity(
        self, pattern: Mapping[str, Any], owner_fallback: str
    ) -> Dict[str, Any]:
        raw_id = _clean(pattern.get("id"))
        slug = _entity_name("pattern", raw_id)
        return {
            "apiVersion": "backstage.io/v1alpha1",
            "kind": _KIND,
            "metadata": {
                "name": f"{slug}-docs"[:63],
                "title": f"{raw_id} documentation",
                "description": f"TechDocs for {raw_id} — {_clean(pattern.get('name'))}.",
                "annotations": {"backstage.io/techdocs-ref": "dir:."},
                "tags": ["architecture-pattern-docs"],
            },
            "spec": {
                "type": "documentation",
                "owner": self._owner_ref(owner_fallback),
                "dependsOn": [_entity_ref("pattern", raw_id)],
            },
        }

    def _mkdocs(self, pattern: Mapping[str, Any]) -> str:
        raw_id = _clean(pattern.get("id"))
        name = _clean(pattern.get("name"))
        return yaml.safe_dump(
            {
                "site_name": f"{raw_id} — {name}" if name else raw_id,
                "docs_dir": "docs",
                "nav": [{"Overview": "index.md"}],
                "plugins": ["techdocs-core"],
            },
            sort_keys=False,
            default_flow_style=False,
            allow_unicode=True,
        )

    def _techdocs_index(
        self,
        pattern: Mapping[str, Any],
        model: Mapping[str, Any],
        docs_base_url: str,
    ) -> str:
        raw_id = _clean(pattern.get("id"))
        standards_by_id = {
            _clean(s.get("id")): s for s in model.get("standards", []) if _clean(s.get("id"))
        }
        principles_by_id = {
            _clean(p.get("id")): p for p in model.get("principles", []) if _clean(p.get("id"))
        }

        lines: List[str] = [
            f"# {raw_id} — {_clean(pattern.get('name'))}",
            "",
            _clean(pattern.get("summary")),
            "",
            "## Status",
            "",
            f"- Status: {status_of(pattern)}",
            f"- Adopted: {'yes' if is_adopted(pattern) else 'no — this pattern is not in force'}",
            f"- Version: {_clean(pattern.get('version')) or 'Unversioned'}",
            f"- Primary domain: {_clean(pattern.get('primary_domain')) or 'Unassigned'}",
        ]
        last_reviewed = _clean(pattern.get("last_reviewed"))
        if last_reviewed:
            lines.append(f"- Last reviewed: {last_reviewed}")

        satisfied = _id_list(pattern, "satisfies_standard_ids")
        lines += ["", "## Standards satisfied by adopting this pattern", ""]
        if satisfied:
            for sid in satisfied:
                standard = standards_by_id.get(sid)
                if standard is None:
                    lines.append(f"- **{sid}** (not found in the current catalog)")
                    continue
                lines.append(
                    f"- **{sid}** — {_clean(standard.get('title'))} "
                    f"({_clean(standard.get('severity')) or 'severity unset'})"
                )
                statement = _clean(standard.get("statement_short")) or _clean(
                    standard.get("statement")
                )
                if statement:
                    lines.append(f"    - {_description(statement, 300)}")
        else:
            lines.append("This pattern is not yet linked to any standard.")

        derived = _id_list(pattern, "derived_principle_ids")
        if derived:
            lines += ["", "## Principles this pattern advances", ""]
            for pid in derived:
                principle = principles_by_id.get(pid)
                title = _clean(principle.get("title")) if principle else ""
                lines.append(f"- **{pid}**{f' — {title}' if title else ''}")

        lines += [
            "",
            "## Canonical source",
            "",
            f"This page is generated from `{_clean(pattern.get('source_path'))}` at "
            f"model schema version {_clean(model.get('schema_version'))}. "
            "Edit the source document, not this page.",
        ]
        docs_url = self._docs_url("pattern", raw_id)
        if docs_url:
            lines += [
                "",
                f"The approved published document is available at [{raw_id}]({docs_url}).",
            ]
        return "\n".join(lines) + "\n"

    def _readme(self, model: Mapping[str, Any], counts: Mapping[str, int]) -> str:
        return "\n".join(
            [
                "# Generated Backstage governance catalog",
                "",
                "Every file in this directory is generated from the canonical Docs Studio",
                "model. Do not edit them by hand: the next build will overwrite the change.",
                "",
                "## Contents",
                "",
                f"- {counts.get('principles', 0)} principles",
                f"- {counts.get('standards', 0)} standards, of which "
                f"{counts.get('adopted_standards', 0)} are adopted and in force",
                f"- {counts.get('patterns', 0)} patterns, each with a TechDocs site",
                "",
                "## Lifecycle status",
                "",
                "Every entity carries a `status` label and an `adopted` label. Only adopted",
                "content is in force; filter on `adopted=true` for the catalog of rules that",
                "actually apply. Draft, proposed and deferred entities are present so they are",
                "discoverable while under review, and their labels are what keeps that safe.",
                "",
                f"{counts.get('retired_excluded', 0)} retired entity(ies) were not emitted at",
                "all. A retired standard should leave the catalog the way a decommissioned",
                "service does, rather than remain an owned Resource nobody maintains.",
                "",
                "## Entity model",
                "",
                "Principles, standards, and patterns are emitted as `Resource` entities with",
                "an explicit `spec.type` of `architecture-principle`, `architecture-standard`,",
                "or `architecture-pattern`. `Component` is deliberately avoided: it implies a",
                "buildable, deployable unit and would pollute software-catalog views.",
                "",
                "Traceability is expressed with `spec.dependsOn`, so a standard points at the",
                "principles it derives from and a pattern points at the standards it satisfies.",
                "",
                "## Importing",
                "",
                "Register `catalog-info.yaml` as a Location in your Backstage instance, or",
                "point `catalog.locations` at it in `app-config.yaml`.",
                "",
                f"Generated at {_clean(model.get('generated_at'))} from model schema version",
                f"{_clean(model.get('schema_version'))}.",
                "",
            ]
        )
