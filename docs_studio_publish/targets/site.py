"""Static governance site target -- an offline archival export format.

Renders a browsable multi-page site from the canonical model: a landing page,
section indexes, one page per domain, and one page per principle, standard, and
pattern, plus an external stylesheet and a client-side search index.

What this is, and what it is not
--------------------------------
This is an **export format**, peer to the AuditBoard CSVs: a rendering of the
model that can be filed, mailed, or opened from a network share years later.
It is read-only. Nothing here is where a governance decision gets made, because
a decision needs the content to be changeable and this target cannot change it.
The reader-facing destination is `sharepoint_site`; the authoring surface is
Docs Studio, which lives in the `ArchitectureMethod` repository this one was
split out of (see `docs/inherited_system_comparison.md`).

Three properties are the reason it is kept rather than a duplicate of anything:
the per-status reader notice below, the print stylesheet that preserves that
notice on paper, and working with scripting disabled.

Design constraints
------------------
The site is built to survive being served from a SharePoint document library,
where custom scripting is often disabled:

* Navigation is plain anchors between real pages. Nothing needed for reading a
  standard depends on JavaScript.
* Search is progressive enhancement. If the script is blocked, the search box is
  never shown and the full listing is still present in the HTML.
* File names are flat, because relative links across nested folders are
  unreliable in document libraries. Only `assets/` is a subdirectory.

Lifecycle status
----------------
Every entity is rendered whatever its status, and non-adopted entities carry a
notice saying so. An archival copy that silently omitted content would be a
worse record than one that includes it and labels it, so nothing is withheld
here. `sharepoint_site`, which is the reader-facing destination, makes the
opposite choice for retired and deferred content.

What the site must never do is render a draft indistinguishably from something in
force, so the notice is a block of prose above the requirements rather than only
a badge in a metadata list.
"""

from __future__ import annotations

import html
import json
import re
from typing import Any, Dict, Iterable, List, Mapping, Sequence

from ..lifecycle import (
    STATUS_DEFERRED,
    STATUS_DEPRECATED,
    STATUS_RETIRED,
    DEFAULT_POLICY,
    GovernancePolicy,
    is_adopted,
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

TARGET_NAME = "site"

_SLUG_RE = re.compile(r"[^a-z0-9]+")


def _clean(value: Any) -> str:
    return str(value).strip() if value is not None else ""


def _esc(value: Any) -> str:
    return html.escape(_clean(value), quote=True)


def _slug(value: str) -> str:
    return _SLUG_RE.sub("-", _clean(value).lower()).strip("-") or "unassigned"


def _id_list(entity: Mapping[str, Any], key: str) -> List[str]:
    value = entity.get(key, [])
    if isinstance(value, str):
        return [part.strip() for part in value.replace(",", " ").split() if part.strip()]
    if isinstance(value, list):
        return [_clean(item) for item in value if _clean(item)]
    return []


def _page_name(prefix: str, raw_id: str) -> str:
    return f"{prefix}-{_slug(raw_id)}.html"


def _severity_rank(severity: str) -> int:
    return {"HIGH": 0, "MEDIUM": 1, "LOW": 2}.get(_clean(severity).upper(), 3)


# What a reader needs to know about a status, in their terms rather than the
# vocabulary's. Written per status because "not adopted" is not one situation:
# a draft is unfinished, a proposal is waiting on a decision, and a retired
# standard used to be binding, which changes what a reader should do next.
_STATUS_NOTICE: Dict[str, str] = {
    "Proposed": (
        "This content is proposed and has not been adopted. It is published for "
        "review and is not in force. Do not treat it as a requirement."
    ),
    "Draft": (
        "This content is a draft. It is incomplete, has not been adopted, and is "
        "not in force."
    ),
    STATUS_DEFERRED: (
        "This content has been deferred: it was considered and deliberately not "
        "adopted at this time. It is not in force."
    ),
    STATUS_DEPRECATED: (
        "This content is deprecated. It is still in force, and what already complies "
        "is still assessed against it, but it is being phased out: do not adopt it for "
        "new work, and plan to move off it before it is retired."
    ),
    STATUS_RETIRED: (
        "This content is retired. It was in force and no longer is. It is kept "
        "for reference and for the history of anything assessed against it."
    ),
}


def _status_notice(
    entity: Mapping[str, Any], policy: GovernancePolicy | None = None
) -> str:
    """The banner for a non-adopted entity, or nothing when it is adopted."""
    active_policy = policy or DEFAULT_POLICY
    if is_adopted(entity, active_policy):
        return ""
    status = status_of(entity, active_policy)
    explanation = _STATUS_NOTICE.get(
        status, "This content has not been adopted and is not in force."
    )
    return (
        f'<p class="notice"><strong>{_esc(status)}</strong> — {_esc(explanation)}</p>'
    )


class StaticSiteTarget(PublishTarget):
    name = TARGET_NAME
    description = (
        "Render a browsable multi-page governance site (landing page, indexes, "
        "and one page per principle, standard, and pattern)."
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
        site_title = _clean(cfg.get("site_title")) or "Architecture Governance"
        classification = _clean(cfg.get("classification_label")) or "Internal"

        principles = [e for e in model.get("principles", []) if _clean(e.get("id"))]
        standards = [e for e in model.get("standards", []) if _clean(e.get("id"))]
        patterns = [e for e in model.get("patterns", []) if _clean(e.get("id"))]

        principle_by_id = {_clean(p.get("id")): p for p in principles}
        standard_by_id = {_clean(s.get("id")): s for s in standards}
        pattern_by_id = {_clean(p.get("id")): p for p in patterns}

        domains: Dict[str, List[Mapping[str, Any]]] = {}
        for standard in standards:
            domains.setdefault(_clean(standard.get("domain")) or "Unassigned", []).append(
                standard
            )

        ctx = _RenderState(
            site_title=site_title,
            classification=classification,
            model=model,
            principle_by_id=principle_by_id,
            standard_by_id=standard_by_id,
            pattern_by_id=pattern_by_id,
        )

        files: Dict[str, str] = {
            "assets/site.css": _STYLESHEET,
            "assets/search.js": _SEARCH_SCRIPT,
            "assets/search-index.json": json.dumps(
                self._search_index(principles, standards, patterns),
                ensure_ascii=False,
                separators=(",", ":"),
            ),
            "index.html": self._landing(ctx, principles, standards, patterns, domains),
            "principles.html": self._principles_index(ctx, principles),
            "standards.html": self._standards_index(ctx, standards, domains),
            "patterns.html": self._patterns_index(ctx, patterns),
        }

        for domain, domain_standards in domains.items():
            files[f"domain-{_slug(domain)}.html"] = self._domain_page(
                ctx, domain, domain_standards
            )
        for principle in principles:
            files[_page_name("principle", _clean(principle.get("id")))] = (
                self._principle_page(ctx, principle)
            )
        for standard in standards:
            files[_page_name("standard", _clean(standard.get("id")))] = (
                self._standard_page(ctx, standard)
            )
        for pattern in patterns:
            files[_page_name("pattern", _clean(pattern.get("id")))] = self._pattern_page(
                ctx, pattern
            )

        summary = {
            "pages": sum(1 for name in files if name.endswith(".html")),
            "principles": len(principles),
            "standards": len(standards),
            "patterns": len(patterns),
            "domains": len(domains),
            "assets": sum(1 for name in files if name.startswith("assets/")),
        }
        return files, summary

    # -- search ----------------------------------------------------------

    def _search_index(
        self,
        principles: Sequence[Mapping[str, Any]],
        standards: Sequence[Mapping[str, Any]],
        patterns: Sequence[Mapping[str, Any]],
    ) -> List[Dict[str, str]]:
        entries: List[Dict[str, str]] = []
        for principle in principles:
            raw_id = _clean(principle.get("id"))
            entries.append(
                {
                    "id": raw_id,
                    "kind": "Principle",
                    "title": _clean(principle.get("title")),
                    "domain": _clean(principle.get("domain")),
                    "text": _clean(principle.get("statement"))[:400],
                    "href": _page_name("principle", raw_id),
                }
            )
        for standard in standards:
            raw_id = _clean(standard.get("id"))
            entries.append(
                {
                    "id": raw_id,
                    "kind": "Standard",
                    "title": _clean(standard.get("title")),
                    "domain": _clean(standard.get("domain")),
                    # Carried into the index so a search result cannot present a
                    # draft as though it were in force.
                    "status": status_of(standard),
                    "text": _clean(standard.get("statement"))[:400],
                    "href": _page_name("standard", raw_id),
                }
            )
        for pattern in patterns:
            raw_id = _clean(pattern.get("id"))
            entries.append(
                {
                    "id": raw_id,
                    "kind": "Pattern",
                    "title": _clean(pattern.get("name")),
                    "domain": _clean(pattern.get("primary_domain")),
                    "text": _clean(pattern.get("summary"))[:400],
                    "href": _page_name("pattern", raw_id),
                }
            )
        return entries

    # -- pages -----------------------------------------------------------

    def _landing(
        self,
        ctx: "_RenderState",
        principles: Sequence[Mapping[str, Any]],
        standards: Sequence[Mapping[str, Any]],
        patterns: Sequence[Mapping[str, Any]],
        domains: Mapping[str, Sequence[Mapping[str, Any]]],
    ) -> str:
        adopted = sum(1 for s in standards if is_adopted(s))
        body = [
            '<section class="hero">',
            f"<h1>{_esc(ctx.site_title)}</h1>",
            "<p class=\"lede\">Principles set direction, standards set requirements, "
            "and patterns provide the approved route to compliance.</p>",
            "</section>",
            # Adopted standards replace the key-control count in the headline
            # stats. How many standards are actually in force is the first thing
            # a reader of a governance catalog needs to know, and it is the only
            # number here that changes what they should do.
            _para_adoption(adopted, len(standards)),
            _search_widget(),
            '<section class="stats" aria-label="Catalog summary">',
            _stat(len(principles), "Principles", "principles.html"),
            _stat(len(standards), "Standards", "standards.html"),
            _stat(adopted, "Adopted standards", "standards.html"),
            _stat(len(patterns), "Patterns", "patterns.html"),
            "</section>",
            "<h2>Browse by domain</h2>",
            '<ul class="cards">',
        ]
        for domain in sorted(domains):
            domain_standards = domains[domain]
            high = sum(
                1 for s in domain_standards if _clean(s.get("severity")).upper() == "HIGH"
            )
            body.append(
                f'<li class="card"><a href="domain-{_slug(domain)}.html">'
                f"<span class=\"card-title\">{_esc(domain)}</span>"
                f'<span class="card-meta">{len(domain_standards)} standards'
                f'{f" · {high} high severity" if high else ""}</span></a></li>'
            )
        body.append("</ul>")
        return ctx.page(
            title=ctx.site_title,
            breadcrumb=[],
            body="\n".join(body),
            active="index.html",
        )

    def _principles_index(
        self, ctx: "_RenderState", principles: Sequence[Mapping[str, Any]]
    ) -> str:
        by_domain: Dict[str, List[Mapping[str, Any]]] = {}
        for principle in principles:
            by_domain.setdefault(
                _clean(principle.get("domain")) or "Unassigned", []
            ).append(principle)

        body = [
            "<h1>Principles</h1>",
            f"<p class=\"lede\">{len(principles)} principles establish the intent that "
            "standards implement.</p>",
            _search_widget(),
        ]
        for domain in sorted(by_domain):
            body.append(f"<h2>{_esc(domain)}</h2>")
            body.append('<ul class="list">')
            for principle in sorted(by_domain[domain], key=lambda p: _clean(p.get("id"))):
                raw_id = _clean(principle.get("id"))
                body.append(
                    f'<li><a href="{_page_name("principle", raw_id)}">'
                    f'<code>{_esc(raw_id)}</code> {_esc(principle.get("title"))}</a>'
                    f'<span class="list-meta">'
                    f'{len(_id_list(principle, "supports_standard_ids"))} standards</span></li>'
                )
            body.append("</ul>")
        return ctx.page(
            title="Principles",
            breadcrumb=[("Principles", "")],
            body="\n".join(body),
            active="principles.html",
        )

    def _standards_index(
        self,
        ctx: "_RenderState",
        standards: Sequence[Mapping[str, Any]],
        domains: Mapping[str, Sequence[Mapping[str, Any]]],
    ) -> str:
        ordered = sorted(
            standards,
            key=lambda s: (_severity_rank(s.get("severity")), _clean(s.get("id"))),
        )
        rows = []
        for standard in ordered:
            raw_id = _clean(standard.get("id"))
            severity = _clean(standard.get("severity")).upper()
            rows.append(
                "<tr>"
                f'<td><a href="{_page_name("standard", raw_id)}"><code>{_esc(raw_id)}</code></a></td>'
                f'<td><a href="{_page_name("standard", raw_id)}">{_esc(standard.get("title"))}</a></td>'
                f'<td><a href="domain-{_slug(_clean(standard.get("domain")))}.html">'
                f'{_esc(standard.get("domain"))}</a></td>'
                f'<td>{_severity_badge(severity)}</td>'
                f'<td>{_status_badge(standard)}</td>'
                f'<td>{_esc(standard.get("owner_group"))}</td>'
                f'<td>{"Yes" if standard.get("is_key_control") else "No"}</td>'
                "</tr>"
            )
        adopted = sum(1 for s in standards if is_adopted(s))
        body = [
            "<h1>Standards</h1>",
            f"<p class=\"lede\">{len(standards)} standards, ordered by severity, of "
            f"which {adopted} are adopted and in force. Every standard links to the "
            "principles it derives from and the patterns that satisfy it.</p>",
            _search_widget(),
            '<div class="table-wrap">',
            '<table class="data">',
            "<thead><tr><th>ID</th><th>Title</th><th>Domain</th><th>Severity</th>"
            "<th>Status</th><th>Owner</th><th>Key control</th></tr></thead>",
            f"<tbody>{''.join(rows)}</tbody>",
            "</table>",
            "</div>",
            "<h2>Domains</h2>",
            '<ul class="list">',
        ]
        for domain in sorted(domains):
            body.append(
                f'<li><a href="domain-{_slug(domain)}.html">{_esc(domain)}</a>'
                f'<span class="list-meta">{len(domains[domain])} standards</span></li>'
            )
        body.append("</ul>")
        return ctx.page(
            title="Standards",
            breadcrumb=[("Standards", "")],
            body="\n".join(body),
            active="standards.html",
        )

    def _patterns_index(
        self, ctx: "_RenderState", patterns: Sequence[Mapping[str, Any]]
    ) -> str:
        body = [
            "<h1>Patterns</h1>",
            f"<p class=\"lede\">{len(patterns)} approved patterns. Adopting a pattern is "
            "the fast route to satisfying its standards.</p>",
            _search_widget(),
            '<ul class="cards">',
        ]
        for pattern in sorted(patterns, key=lambda p: _clean(p.get("id"))):
            raw_id = _clean(pattern.get("id"))
            satisfied = _id_list(pattern, "satisfies_standard_ids")
            body.append(
                f'<li class="card"><a href="{_page_name("pattern", raw_id)}">'
                f'<span class="card-title"><code>{_esc(raw_id)}</code> '
                f'{_esc(pattern.get("name"))}</span>'
                f'<span class="card-meta">{len(satisfied)} standards satisfied · '
                f'{_esc(pattern.get("status"))}</span></a></li>'
            )
        body.append("</ul>")
        return ctx.page(
            title="Patterns",
            breadcrumb=[("Patterns", "")],
            body="\n".join(body),
            active="patterns.html",
        )

    def _domain_page(
        self,
        ctx: "_RenderState",
        domain: str,
        standards: Sequence[Mapping[str, Any]],
    ) -> str:
        ordered = sorted(
            standards,
            key=lambda s: (_severity_rank(s.get("severity")), _clean(s.get("id"))),
        )
        body = [
            f"<h1>{_esc(domain)}</h1>",
            f'<p class="lede">{len(ordered)} standards govern this domain.</p>',
            '<ul class="list">',
        ]
        for standard in ordered:
            raw_id = _clean(standard.get("id"))
            body.append(
                f'<li><a href="{_page_name("standard", raw_id)}">'
                f'<code>{_esc(raw_id)}</code> {_esc(standard.get("title"))}</a>'
                f'<span class="list-meta">'
                f'{_severity_badge(_clean(standard.get("severity")).upper())}</span></li>'
            )
        body.append("</ul>")
        return ctx.page(
            title=domain,
            breadcrumb=[("Standards", "standards.html"), (domain, "")],
            body="\n".join(body),
            active="standards.html",
        )

    def _principle_page(
        self, ctx: "_RenderState", principle: Mapping[str, Any]
    ) -> str:
        raw_id = _clean(principle.get("id"))
        body = [
            f'<p class="eyebrow">Principle</p>',
            f"<h1><code>{_esc(raw_id)}</code> {_esc(principle.get('title'))}</h1>",
            f'<p class="badges">{_status_badge(principle)}</p>',
            _status_notice(principle),
            f'<blockquote class="statement">{_esc(principle.get("statement"))}</blockquote>',
            _definition_list(
                [("Domain", _clean(principle.get("domain")) or "Unassigned")]
            ),
        ]
        supported = _id_list(principle, "supports_standard_ids")
        body.append("<h2>Standards implementing this principle</h2>")
        if supported:
            body.append('<ul class="list">')
            for sid in supported:
                standard = ctx.standard_by_id.get(sid)
                title = _clean(standard.get("title")) if standard else ""
                body.append(
                    f'<li><a href="{_page_name("standard", sid)}"><code>{_esc(sid)}</code> '
                    f"{_esc(title)}</a></li>"
                )
            body.append("</ul>")
        else:
            body.append(
                '<p class="empty">No standard currently implements this principle.</p>'
            )

        patterns = _id_list(principle, "supports_pattern_ids")
        if patterns:
            body.append("<h2>Patterns advancing this principle</h2>")
            body.append('<ul class="list">')
            for pid in patterns:
                pattern = ctx.pattern_by_id.get(pid)
                name = _clean(pattern.get("name")) if pattern else ""
                body.append(
                    f'<li><a href="{_page_name("pattern", pid)}"><code>{_esc(pid)}</code> '
                    f"{_esc(name)}</a></li>"
                )
            body.append("</ul>")

        body.append(_source_note(principle))
        return ctx.page(
            title=f"{raw_id} — {_clean(principle.get('title'))}",
            breadcrumb=[("Principles", "principles.html"), (raw_id, "")],
            body="\n".join(body),
            active="principles.html",
        )

    def _standard_page(self, ctx: "_RenderState", standard: Mapping[str, Any]) -> str:
        raw_id = _clean(standard.get("id"))
        severity = _clean(standard.get("severity")).upper()
        items = _id_list(standard, "statement_items")

        body = [
            '<p class="eyebrow">Standard</p>',
            f"<h1><code>{_esc(raw_id)}</code> {_esc(standard.get('title'))}</h1>",
            '<p class="badges">'
            + _severity_badge(severity)
            + (
                '<span class="badge badge-gate">Key control</span>'
                if standard.get("is_key_control")
                else ""
            )
            + _status_badge(standard)
            + "</p>",
            _status_notice(standard),
            "<h2>Requirements</h2>",
        ]
        if items:
            body.append('<ol class="requirements">')
            body += [f"<li>{_esc(item)}</li>" for item in items]
            body.append("</ol>")
        else:
            body.append(
                f'<blockquote class="statement">{_esc(standard.get("statement"))}</blockquote>'
            )

        body.append(
            _definition_list(
                [
                    ("Domain", _clean(standard.get("domain")) or "Unassigned"),
                    ("TOGAF domain", _clean(standard.get("togaf_domain"))),
                    ("Owner", _clean(standard.get("owner_group"))),
                    ("Severity", severity),
                    ("Status", _clean(standard.get("status"))),
                    ("Version", _clean(standard.get("version"))),
                    ("Phase", _clean(standard.get("phase"))),
                ]
            )
        )

        body.append("<h2>Verification and evidence</h2>")
        verification = _clean(standard.get("verification_summary"))
        body.append(
            f"<p>{_esc(verification)}</p>"
            if verification
            else '<p class="empty">No verification method is defined.</p>'
        )
        evidence = [
            e for e in _id_list(standard, "evidence_types") if e.lower() != "none"
        ]
        required_fields = _id_list(standard, "required_fields")
        body.append(
            _definition_list(
                [
                    ("Accepted evidence", ", ".join(evidence) or "None defined"),
                    (
                        "Required catalog fields",
                        ", ".join(f"<code>{_esc(f)}</code>" for f in required_fields)
                        or "None",
                    ),
                ],
                allow_html=True,
            )
        )

        derived = _id_list(standard, "derived_principle_ids")
        if derived:
            body.append("<h2>Derived from principles</h2>")
            body.append('<ul class="list">')
            for pid in derived:
                principle = ctx.principle_by_id.get(pid)
                title = _clean(principle.get("title")) if principle else ""
                body.append(
                    f'<li><a href="{_page_name("principle", pid)}"><code>{_esc(pid)}</code> '
                    f"{_esc(title)}</a></li>"
                )
            body.append("</ul>")

        supporting = _id_list(standard, "supported_by_pattern_ids")
        body.append("<h2>Approved patterns</h2>")
        if supporting:
            body.append('<ul class="list">')
            for pid in supporting:
                pattern = ctx.pattern_by_id.get(pid)
                name = _clean(pattern.get("name")) if pattern else ""
                body.append(
                    f'<li><a href="{_page_name("pattern", pid)}"><code>{_esc(pid)}</code> '
                    f"{_esc(name)}</a></li>"
                )
            body.append("</ul>")
        else:
            body.append(
                '<p class="empty">No approved pattern is linked yet, so compliance '
                "must be designed case by case.</p>"
            )

        references = _id_list(standard, "reference_ids")
        if references:
            body.append("<h2>Authoritative framework references</h2>")
            body.append(
                '<p class="refs">'
                + " ".join(f"<code>{_esc(r)}</code>" for r in references)
                + "</p>"
            )

        body.append(_source_note(standard))
        return ctx.page(
            title=f"{raw_id} — {_clean(standard.get('title'))}",
            breadcrumb=[
                ("Standards", "standards.html"),
                (
                    _clean(standard.get("domain")) or "Unassigned",
                    f"domain-{_slug(_clean(standard.get('domain')))}.html",
                ),
                (raw_id, ""),
            ],
            body="\n".join(body),
            active="standards.html",
        )

    def _pattern_page(self, ctx: "_RenderState", pattern: Mapping[str, Any]) -> str:
        raw_id = _clean(pattern.get("id"))
        body = [
            '<p class="eyebrow">Pattern</p>',
            f"<h1><code>{_esc(raw_id)}</code> {_esc(pattern.get('name'))}</h1>",
            f'<p class="badges">{_status_badge(pattern)}</p>',
            _status_notice(pattern),
            f'<blockquote class="statement">{_esc(pattern.get("summary"))}</blockquote>',
            _definition_list(
                [
                    ("Primary domain", _clean(pattern.get("primary_domain"))),
                    ("TOGAF domain", _clean(pattern.get("togaf_domain"))),
                    ("Status", status_of(pattern)),
                    ("Version", _clean(pattern.get("version"))),
                    ("Last reviewed", _clean(pattern.get("last_reviewed"))),
                ]
            ),
        ]
        satisfied = _id_list(pattern, "satisfies_standard_ids")
        body.append("<h2>Standards satisfied by this pattern</h2>")
        if satisfied:
            body.append('<ul class="list">')
            for sid in satisfied:
                standard = ctx.standard_by_id.get(sid)
                title = _clean(standard.get("title")) if standard else ""
                severity = (
                    _severity_badge(_clean(standard.get("severity")).upper())
                    if standard
                    else ""
                )
                body.append(
                    f'<li><a href="{_page_name("standard", sid)}"><code>{_esc(sid)}</code> '
                    f'{_esc(title)}</a><span class="list-meta">{severity}</span></li>'
                )
            body.append("</ul>")
        else:
            body.append('<p class="empty">This pattern is not linked to any standard.</p>')

        derived = _id_list(pattern, "derived_principle_ids")
        if derived:
            body.append("<h2>Principles advanced</h2>")
            body.append('<ul class="list">')
            for pid in derived:
                principle = ctx.principle_by_id.get(pid)
                title = _clean(principle.get("title")) if principle else ""
                body.append(
                    f'<li><a href="{_page_name("principle", pid)}"><code>{_esc(pid)}</code> '
                    f"{_esc(title)}</a></li>"
                )
            body.append("</ul>")

        body.append(_source_note(pattern))
        return ctx.page(
            title=f"{raw_id} — {_clean(pattern.get('name'))}",
            breadcrumb=[("Patterns", "patterns.html"), (raw_id, "")],
            body="\n".join(body),
            active="patterns.html",
        )


class _RenderState:
    """Shared chrome and lookup tables for a single site render."""

    def __init__(
        self,
        *,
        site_title: str,
        classification: str,
        model: Mapping[str, Any],
        principle_by_id: Mapping[str, Mapping[str, Any]],
        standard_by_id: Mapping[str, Mapping[str, Any]],
        pattern_by_id: Mapping[str, Mapping[str, Any]],
    ):
        self.site_title = site_title
        self.classification = classification
        self.model = model
        self.principle_by_id = principle_by_id
        self.standard_by_id = standard_by_id
        self.pattern_by_id = pattern_by_id

    def page(
        self,
        *,
        title: str,
        breadcrumb: Sequence[tuple],
        body: str,
        active: str,
    ) -> str:
        nav_items = (
            ("Overview", "index.html"),
            ("Principles", "principles.html"),
            ("Standards", "standards.html"),
            ("Patterns", "patterns.html"),
        )
        nav = "".join(
            f'<a href="{href}"{" class=\"active\"" if href == active else ""}>{label}</a>'
            for label, href in nav_items
        )
        crumbs = ['<a href="index.html">Home</a>']
        for label, href in breadcrumb:
            crumbs.append(
                f'<a href="{href}">{_esc(label)}</a>'
                if href
                else f"<span>{_esc(label)}</span>"
            )
        generated = _clean(self.model.get("generated_at"))
        schema_version = _clean(self.model.get("schema_version"))
        return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_esc(title)} — {_esc(self.site_title)}</title>
<link rel="stylesheet" href="assets/site.css">
</head>
<body>
<header class="site-header">
  <div class="wrap">
    <a class="brand" href="index.html">{_esc(self.site_title)}</a>
    <span class="classification">{_esc(self.classification)}</span>
    <nav class="site-nav">{nav}</nav>
  </div>
</header>
<nav class="breadcrumb" aria-label="Breadcrumb"><div class="wrap">{" / ".join(crumbs)}</div></nav>
<main class="wrap">
{body}
</main>
<footer class="site-footer">
  <div class="wrap">
    <p>Generated from the canonical governance model on {_esc(generated)} (schema {_esc(schema_version)}).
    This site is generated output; raise changes against the source documents.</p>
  </div>
</footer>
<script src="assets/search.js" defer></script>
</body>
</html>
"""


def _para_adoption(adopted: int, total: int) -> str:
    """State the adoption position in prose, including when it is zero.

    Especially when it is zero. A catalog that lists a hundred standards and has
    adopted none of them must say so on its front page, or a reader reasonably
    assumes everything listed is binding.
    """
    if not total:
        return ""
    if adopted == total:
        return '<p class="notice">Every standard in this catalog is adopted and in force.</p>'
    return (
        f'<p class="notice"><strong>{adopted} of {total} standards are adopted</strong> '
        f"and in force. The remaining {total - adopted} are published for review and "
        "are not requirements. Each page states its own status.</p>"
    )


def _stat(value: int, label: str, href: str) -> str:
    return (
        f'<a class="stat" href="{href}"><span class="stat-value">{value}</span>'
        f'<span class="stat-label">{_esc(label)}</span></a>'
    )


def _severity_badge(severity: str) -> str:
    if not severity:
        return ""
    tone = {"HIGH": "high", "MEDIUM": "medium", "LOW": "low"}.get(severity, "neutral")
    return f'<span class="badge badge-{tone}">{_esc(severity)}</span>'


def _status_badge(
    entity: Mapping[str, Any], policy: GovernancePolicy | None = None
) -> str:
    """The status badge, toned so adopted and not-adopted differ at a glance."""
    status = status_of(entity, policy)
    tone = "adopted" if is_adopted(entity, policy) else "unadopted"
    return f'<span class="badge badge-{tone}">{_esc(status)}</span>'


def _definition_list(pairs: Iterable[tuple], *, allow_html: bool = False) -> str:
    rows = []
    for label, value in pairs:
        if not _clean(value):
            continue
        rendered = value if allow_html else _esc(value)
        rows.append(f"<dt>{_esc(label)}</dt><dd>{rendered}</dd>")
    return f'<dl class="meta">{"".join(rows)}</dl>' if rows else ""


def _source_note(entity: Mapping[str, Any]) -> str:
    source = _clean(entity.get("source_path"))
    if not source:
        return ""
    return (
        '<p class="source">Canonical source: '
        f"<code>{_esc(source)}</code></p>"
    )


def _search_widget() -> str:
    """Hidden until the script enables it, so a blocked script leaves no dead UI."""
    return (
        '<div class="search" id="search" hidden>'
        '<label class="sr-only" for="search-input">Search the catalog</label>'
        '<input id="search-input" type="search" autocomplete="off" '
        'placeholder="Search principles, standards, and patterns">'
        '<ul id="search-results" class="search-results"></ul>'
        "</div>"
    )


_STYLESHEET = """/* Generated governance site. Flat, print-friendly, no external dependencies. */
:root {
  --bg: #ffffff;
  --bg-alt: #f6f7f9;
  --text: #1a1d21;
  --text-soft: #5b6470;
  --line: #e2e5ea;
  --accent: #12507e;
  --high: #a3282d;
  --medium: #8a5a12;
  --low: #3d6b45;
  --adopted: #1f5c3a;
  --unadopted: #8a5a12;
  --notice-bg: #fdf6e3;
  --radius: 6px;
}
* { box-sizing: border-box; }
body {
  margin: 0;
  background: var(--bg);
  color: var(--text);
  font: 16px/1.6 -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
}
.wrap { max-width: 1060px; margin: 0 auto; padding: 0 24px; }
a { color: var(--accent); text-decoration: none; }
a:hover { text-decoration: underline; }
code {
  font: 0.9em ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  background: var(--bg-alt);
  border: 1px solid var(--line);
  border-radius: 3px;
  padding: 0 4px;
}
.sr-only {
  position: absolute; width: 1px; height: 1px;
  overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap;
}

.site-header { border-bottom: 1px solid var(--line); background: var(--bg-alt); }
.site-header .wrap { display: flex; align-items: center; gap: 16px; flex-wrap: wrap; padding-top: 14px; padding-bottom: 14px; }
.brand { font-weight: 600; font-size: 17px; color: var(--text); }
.classification {
  font-size: 11px; letter-spacing: 0.08em; text-transform: uppercase;
  color: var(--text-soft); border: 1px solid var(--line); border-radius: 999px; padding: 2px 8px;
}
.site-nav { margin-left: auto; display: flex; gap: 18px; flex-wrap: wrap; }
.site-nav a { color: var(--text-soft); font-size: 14px; }
.site-nav a.active { color: var(--accent); font-weight: 600; }

.breadcrumb { border-bottom: 1px solid var(--line); font-size: 13px; color: var(--text-soft); }
.breadcrumb .wrap { padding-top: 10px; padding-bottom: 10px; }

main { padding-top: 28px; padding-bottom: 56px; }
h1 { font-size: 28px; line-height: 1.25; margin: 0 0 12px; }
h2 { font-size: 19px; margin: 32px 0 10px; padding-bottom: 6px; border-bottom: 1px solid var(--line); }
.eyebrow { font-size: 12px; letter-spacing: 0.09em; text-transform: uppercase; color: var(--text-soft); margin: 0 0 4px; }
.lede { font-size: 17px; color: var(--text-soft); margin: 0 0 20px; max-width: 68ch; }
.hero { margin-bottom: 8px; }

.statement {
  margin: 0 0 20px; padding: 14px 18px;
  border-left: 3px solid var(--accent); background: var(--bg-alt);
  border-radius: 0 var(--radius) var(--radius) 0; font-size: 17px;
}
.requirements { margin: 0 0 20px; padding-left: 22px; }
.requirements li { margin-bottom: 8px; }

.stats { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 12px; margin: 20px 0 8px; }
.stat { border: 1px solid var(--line); border-radius: var(--radius); padding: 14px 16px; display: block; }
.stat:hover { border-color: var(--accent); text-decoration: none; }
.stat-value { display: block; font-size: 26px; font-weight: 600; color: var(--text); }
.stat-label { display: block; font-size: 13px; color: var(--text-soft); }

.cards { list-style: none; margin: 0; padding: 0; display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 12px; }
.card { border: 1px solid var(--line); border-radius: var(--radius); }
.card a { display: block; padding: 14px 16px; }
.card a:hover { text-decoration: none; }
.card:hover { border-color: var(--accent); }
.card-title { display: block; font-weight: 600; color: var(--text); margin-bottom: 4px; }
.card-meta { display: block; font-size: 13px; color: var(--text-soft); }

.list { list-style: none; margin: 0 0 20px; padding: 0; }
.list li {
  display: flex; align-items: baseline; gap: 12px;
  padding: 9px 0; border-bottom: 1px solid var(--line);
}
.list-meta { margin-left: auto; font-size: 13px; color: var(--text-soft); white-space: nowrap; }

.table-wrap { overflow-x: auto; border: 1px solid var(--line); border-radius: var(--radius); }
table.data { width: 100%; border-collapse: collapse; font-size: 14px; }
table.data th, table.data td { text-align: left; padding: 9px 12px; border-bottom: 1px solid var(--line); }
table.data th { background: var(--bg-alt); font-size: 12px; text-transform: uppercase; letter-spacing: 0.05em; color: var(--text-soft); }
table.data tr:last-child td { border-bottom: 0; }

dl.meta { display: grid; grid-template-columns: minmax(140px, auto) 1fr; gap: 6px 18px; margin: 0 0 20px; font-size: 14px; }
dl.meta dt { color: var(--text-soft); }
dl.meta dd { margin: 0; }

.badges { display: flex; gap: 8px; flex-wrap: wrap; margin: 0 0 20px; }
.badge {
  display: inline-block; font-size: 12px; font-weight: 600; letter-spacing: 0.04em;
  border: 1px solid var(--line); border-radius: 999px; padding: 2px 10px; color: var(--text-soft);
}
.badge-high { color: var(--high); border-color: var(--high); }
.badge-medium { color: var(--medium); border-color: var(--medium); }
.badge-low { color: var(--low); border-color: var(--low); }
.badge-gate { color: var(--accent); border-color: var(--accent); }
.badge-adopted { color: var(--adopted); border-color: var(--adopted); }
/* Filled rather than outlined, so "not adopted" reads as a state and not as
   one more attribute in a row of pills. */
.badge-unadopted { color: #fff; background: var(--unadopted); border-color: var(--unadopted); }

.notice {
  margin: 0 0 20px; padding: 12px 16px;
  border: 1px solid var(--unadopted); border-left-width: 4px;
  border-radius: 0 var(--radius) var(--radius) 0;
  background: var(--notice-bg); font-size: 15px;
}
.notice strong { color: var(--unadopted); }

.refs { display: flex; gap: 6px; flex-wrap: wrap; margin: 0 0 20px; }
.empty { color: var(--text-soft); font-style: italic; }
.source { margin-top: 32px; font-size: 13px; color: var(--text-soft); }

.search { position: relative; margin: 0 0 24px; }
.search input {
  width: 100%; padding: 10px 14px; font-size: 15px;
  border: 1px solid var(--line); border-radius: var(--radius); background: var(--bg); color: var(--text);
}
.search input:focus { outline: 2px solid var(--accent); outline-offset: -1px; }
.search-results { list-style: none; margin: 6px 0 0; padding: 0; border: 1px solid var(--line); border-radius: var(--radius); display: none; max-height: 380px; overflow-y: auto; }
.search-results.visible { display: block; }
.search-results li { border-bottom: 1px solid var(--line); }
.search-results li:last-child { border-bottom: 0; }
.search-results a { display: block; padding: 10px 14px; }
.search-results a:hover { background: var(--bg-alt); text-decoration: none; }
.search-kind { font-size: 11px; text-transform: uppercase; letter-spacing: 0.06em; color: var(--text-soft); }
.search-snippet { display: block; font-size: 13px; color: var(--text-soft); }

.site-footer { border-top: 1px solid var(--line); background: var(--bg-alt); font-size: 13px; color: var(--text-soft); }
.site-footer .wrap { padding-top: 18px; padding-bottom: 24px; }

@media print {
  .site-nav, .breadcrumb, .search, .site-footer { display: none; }
  /* The notice must survive printing: a printed draft with no marking on it is
     exactly how an unadopted standard gets treated as a requirement. */
  .notice { border-color: var(--text); background: none; }
  body { font-size: 11pt; }
  a { color: var(--text); }
}
"""


_SEARCH_SCRIPT = """/* Progressive enhancement. Navigation never depends on this file: if a
   document library blocks scripting, the search box is simply never revealed. */
(function () {
  "use strict";

  var container = document.getElementById("search");
  var input = document.getElementById("search-input");
  var results = document.getElementById("search-results");
  if (!container || !input || !results) return;

  var entries = null;

  function load() {
    if (entries !== null) return Promise.resolve(entries);
    return fetch("assets/search-index.json")
      .then(function (response) {
        if (!response.ok) throw new Error("index unavailable");
        return response.json();
      })
      .then(function (data) {
        entries = Array.isArray(data) ? data : [];
        return entries;
      });
  }

  function escapeHtml(value) {
    return String(value == null ? "" : value).replace(/[&<>"']/g, function (ch) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch];
    });
  }

  function score(entry, terms) {
    var id = (entry.id || "").toLowerCase();
    var title = (entry.title || "").toLowerCase();
    var text = (entry.text || "").toLowerCase();
    var domain = (entry.domain || "").toLowerCase();
    var total = 0;
    for (var i = 0; i < terms.length; i++) {
      var term = terms[i];
      if (id === term) total += 100;
      else if (id.indexOf(term) === 0) total += 60;
      else if (title.indexOf(term) !== -1) total += 25;
      else if (domain.indexOf(term) !== -1) total += 10;
      else if (text.indexOf(term) !== -1) total += 6;
      else return 0;
    }
    return total;
  }

  function render(matches, query) {
    if (!query) {
      results.className = "search-results";
      results.innerHTML = "";
      return;
    }
    if (!matches.length) {
      results.className = "search-results visible";
      results.innerHTML =
        '<li><a href="#" aria-disabled="true">No match for ' + escapeHtml(query) + "</a></li>";
      return;
    }
    results.innerHTML = matches
      .slice(0, 25)
      .map(function (entry) {
        return (
          '<li><a href="' + escapeHtml(entry.href) + '">' +
          '<span class="search-kind">' + escapeHtml(entry.kind) +
          (entry.status ? " &middot; " + escapeHtml(entry.status) : "") + "</span> " +
          "<strong>" + escapeHtml(entry.id) + "</strong> " + escapeHtml(entry.title) +
          '<span class="search-snippet">' + escapeHtml((entry.text || "").slice(0, 140)) + "</span>" +
          "</a></li>"
        );
      })
      .join("");
    results.className = "search-results visible";
  }

  function search() {
    var query = input.value.trim();
    var terms = query.toLowerCase().split(/\\s+/).filter(Boolean);
    if (!terms.length || !entries) {
      render([], "");
      return;
    }
    var matches = [];
    for (var i = 0; i < entries.length; i++) {
      var value = score(entries[i], terms);
      if (value > 0) matches.push({ entry: entries[i], score: value });
    }
    matches.sort(function (a, b) {
      return b.score - a.score || String(a.entry.id).localeCompare(String(b.entry.id));
    });
    render(
      matches.map(function (m) { return m.entry; }),
      query
    );
  }

  load()
    .then(function () {
      container.hidden = false;
      input.addEventListener("input", search);
      input.addEventListener("search", search);
      document.addEventListener("click", function (event) {
        if (!container.contains(event.target)) render([], "");
      });
    })
    .catch(function () {
      /* Index unreachable: leave the box hidden rather than showing a broken control. */
    });
})();
"""
