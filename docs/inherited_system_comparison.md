# Inherited System Comparison — ArchPort vs. this repository

> **Note added 2026-12-02.** This document records the state of things when it was
> written. The governance content has since moved to its own repository,
> `architecture-governance-method`, so paths here beginning `DocsStudio/`,
> `docs/EAFoundations/` or `docs/single_source/` (other than the export templates
> and schemas) now refer to that repository's `principles/`, `standards/`,
> `patterns/`, `chunks/` and `config/`. See
> [decision 0007](decisions/0007-governance-content-lives-in-its-own-repository.md).

**What this is.** An audit of `C:\dev\architecture\docs-studio-publish` against the
system it was split out of, `C:\dev\architecture\ArchitectureMethod` ("ArchPort").
It exists because this repository was built over one day without anyone reading the
repository it came from, and two of the things built here — the `site` publish
target and the demo server — duplicate an application ArchPort already had, less
capably.

**Method and constraints.** ArchPort was read and never written to. No code in
either repository was changed. Every claim below carries a file path, and a line
number where the claim depends on specific code. Where something could not be
determined it is listed in [§8 Open questions](#8-open-questions), not inferred.

**The short version.**

| | Verdict |
| --- | --- |
| Most important thing rebuilt unnecessarily | `docs_studio_publish/targets/site.py` + `scripts/tools/serve_demo.py` — a read-only static reader and a management page, reimplementing a subset of `ui/docs_studio.*`, which is a full **authoring** application with a real backend. |
| Most valuable thing genuinely added | `docs_studio_publish/model.py` — the canonical, schema-versioned `model.v1.json`. ArchPort has no single machine-readable contract; every one of its surfaces parses content independently, which is why its surfaces disagree with each other today. |
| Recommended boundary | **This repository becomes the whole system**: the editor is extracted into it from ArchPort, and ArchPort becomes personal history rather than a runtime dependency. See [§6](#6-a-recommended-architecture). This supersedes the audit's original recommendation of **(a)** — ArchPort consuming this repository as a library and keeping the editor — which the answers to [§8](#8-open-questions) Q1 and Q2 made unavailable. |

---

## 1. What ArchPort already does

### 1.1 Docs Studio is an authoring application, not a viewer

`ui/docs_studio.html` (383 lines), `ui/docs_studio.js` (2,269 lines) and
`ui/docs_studio.css`, served by `scripts/archport_studio_server.py` (~2,600 lines).
It is reached from every page in the suite as **"Standards"**:

```6:15:C:\dev\architecture\ArchitectureMethod\ui\shared_nav.js
  const modules = [
    { id: "home", label: "Home", href: "./studio.html" },
    { id: "arb_review", label: "Intake", href: "./arb_review.html" },
    { id: "capture", label: "Capture", href: "./index.html" },
    { id: "docs_studio", label: "Standards", href: "./docs_studio.html" },
    { id: "view", label: "Architecture Map", href: "./view.html" },
    { id: "insights", label: "Insights", href: "./insights.html" },
    { id: "metamodel", label: "Meta Model", href: "./metamodel.html" },
    { id: "backstage", label: "Backstage", href: "./backstage.html" },
  ];
```

What a user can actually do, organised by task:

**Browse.** A sidebar with **25 document roots** grouped into optgroups — EA
Principles/Standards/Patterns, principles by domain (5), standards by domain (8),
legacy read-only standards, six enterprise document types, five single-source roots,
and generated build outputs (`ui/docs_studio.html:75-119`; server-side map at
`archport_studio_server.py:100-142`). Files are grouped by category with collapsible
headers and per-group counts (`docs_studio.js:1100-1208`), each row showing the
standard ID, a colour-coded severity chip and a status chip
(`docs_studio.js:556-566`, `1183-1185`), with a hover summary that for chunks
includes usage counts and example consuming documents (`docs_studio.js:1210-1228`).

**Search and filter.** Free-text search across path, name, title, standard ID,
category, domain, severity and status, plus independent severity and status
dropdowns, with all three persisted to `localStorage`
(`docs_studio.js:1500-1514`, `145-155`).

**Deep-link.** `#root=…&path=…`, `#root=…&standard=SEC-01`, and bare `#SEC-01` all
resolve, with pattern IDs auto-routed to the Patterns library and a ranking function
that prefers `EAFoundations/` over legacy copies (`docs_studio.js:232-310`). The
hash is pushed on navigation and `hashchange` is handled with an unsaved-work guard
(`docs_studio.js:2150-2190`).

**Edit.** Five tabs — Library, WYSIWYG, Source, Preview, File Viewer — with the
default tab remembered. The WYSIWYG pane is Quill (`docs_studio.js:2219-2231`) with
`marked` for markdown→HTML and `TurndownService` for HTML→markdown
(`docs_studio.js:2232-2242`), kept in two-way sync with a raw source textarea.
YAML frontmatter is parsed out, rendered as a metadata card with severity/status
chips and a clickable Domain link that opens the domain narrative
(`docs_studio.js:334-349`, `568-634`), and re-attached on save
(`docs_studio.js:638-661`).

**Reuse content.** A chunk system with its own library tab: search chunks by ID,
title, lane and doctype; insert a `{{chunk:…}}` directive at the cursor; create new
chunks with auto-derived path and version; edit chunk bodies inline with
undo/preview/save and a dirty guard (`docs_studio.js:430-497`, `827-981`,
`1366-1498`). Chunk directives are expanded for display and re-collapsed on save so
the file on disk keeps the directive, not the expansion
(`docs_studio.js:426-428`, `472-488`, `638-648`).

**Create.** Six document types from templates with token substitution —
Policy, Procedure, Enterprise Standard, Pattern, Guideline, Work Instruction
(`docs_studio.js:2047-2138`). `promptCreateSpec` (`docs_studio.js:1859-1910`) builds
a ~20-key token map (IDs, title, version, status, owner, effective/next-review dates,
change type, approval fields, TOGAF and primary domain) and
`applyTemplateTokens` (`docs_studio.js:1850-1857`) substitutes it into the template
from `docs/single_source/templates/`.

**Validate.** A client-side metadata guard infers the document type and, for
standards, procedures and patterns, requires an ID plus `version`, `status`,
`owner`, `change_type` and `approval_status`, read from either frontmatter or the
inline `**Field**: value` convention (`docs_studio.js:375-410`). It blocks **saving**
(`docs_studio.js:1566-1575`) and blocks **publishing** (`docs_studio.js:1583-1592`),
surfacing the specific missing fields in a modal.

**Export.** Four formats from a dropdown — branded standalone HTML, DOCX with a
cover page, print-ready PDF, and a Domain Package ZIP of a landing page plus every
standard in a domain (`ui/docs_studio.html:36-66`), with a progress toast and a
download link (`docs_studio.js:1685-1774`).

**Publish.** A Publishing tab that runs the build pipeline with an optional pandoc
checkbox and reports export results, counts and paths, plus a SharePoint panel with
a dry-run checkbox and a connection indicator
(`ui/docs_studio.html:245-282`, `docs_studio.js:1581-1622`, `1778-1818`).

### 1.2 The backend: `scripts/archport_studio_server.py`

This is the load-bearing detail, because it decides whether this repository is a
*replacement* for ArchPort's publishing path or a *parallel implementation* of it.

**Endpoints.**

| Method | Path | Line | Behaviour |
| --- | --- | --- | --- |
| GET | `/api/docs/files` | 1539 | Lists a named root; returns per-file metadata extracted from frontmatter |
| GET | `/api/docs/file` | 1562 | Returns one file's content, ext, and editable flag |
| GET | `/api/docs/chunks` | 1609 | Chunk search by query/lane/doctype |
| GET | `/api/docs/publish/status` | 1603 | Last publish summary |
| POST | `/api/docs/file` | 1981 | **Writes the file to disk** |
| POST | `/api/docs/chunks` | 2002 | Creates/updates a chunk and its registry entry |
| POST | `/api/docs/chunks/library/rebuild` | 2084 | Regenerates the chunk library catalog |
| POST | `/api/docs/publish` | 2095 | Runs the full build pipeline |
| POST | `/api/docs/export` | 2118 | Single-document branded export |
| POST | `/api/docs/export/domain` | 2120 | Domain ZIP export |
| POST | `/api/docs/publish/sharepoint` | 2123 | SharePoint upload |

It also serves `/api/metamodel/health`, `/api/arb/reviews`, `/api/arb/summary`,
`/api/integrations/collibra/*` and `/api/integrations/cloud-spend/*`, and routes the
friendly paths `/docs-studio`, `/arb`, `/insights`, `/metamodel`, `/backstage`,
`/map` to their UI pages (`archport_studio_server.py:1672-1817`).

**What it reads and writes.** `_docs_scope_map` (`:100-142`) maps each of the 25
root keys to a directory. Read scope is every mapped directory; write scope is every
mapped directory *except* `_READONLY_SCOPES = {legacy_standards, doc_system,
single_source_export_templates}` (`:145`, `:157-165`). Every path is resolved and
containment-checked before use:

```168:181:C:\dev\architecture\ArchitectureMethod\scripts\archport_studio_server.py
def _resolve_docs_path(repo_root: Path, rel_path: str, *, for_write: bool = False) -> Path | None:
    raw = str(rel_path or "").strip().replace("\\", "/")
    if not raw or raw.startswith("/") or ":" in raw:
        return None
    cand = (repo_root / raw).resolve()
    roots = _docs_allowed_write_roots(repo_root) if for_write else _docs_allowed_read_roots(repo_root)
```

**Server-side validation on save is thin.** The write handler enforces path
containment and an extension allowlist, and nothing else:

```1992:1994:C:\dev\architecture\ArchitectureMethod\scripts\archport_studio_server.py
            # Restrict editable extensions for safety.
            if p.suffix.lower() not in (".md", ".html", ".json", ".csv", ".txt"):
                return self._send_json(400, {"ok": False, "error": "unsupported_extension", "path": rel})
```

The governance metadata guard is **client-side only** (`docs_studio.js:375-410`).
A direct `POST /api/docs/file` bypasses it entirely. That is a genuine weakness in
ArchPort and one this repository's server-side quality gate would fix — see
[§2](#2-what-the-split-out-added).

**How the Quill editor's calls map onto it.** `saveFile` (`docs_studio.js:1556-1579`)
serialises the editor — Turndown on the Quill HTML if the WYSIWYG pane is active,
the raw textarea if the Source pane is — re-collapses chunk blocks, re-attaches the
frontmatter block, normalises the Governance References table to bullets, runs the
metadata guard, and only then `POST`s `{path, content}` to `/api/docs/file`.
`createFromTemplate` (`docs_studio.js:1912-1927`) `GET`s the template, substitutes
tokens, `POST`s to the same endpoint, switches root, and opens the new file.

**How its export path relates to the eight-file module: it predates it and does not
use it.** `_handle_docs_export` (`:2142-2290`) resolves chunks and fragments through
`TemplateEngine` into a temp file (`:2198-2212`), then shells directly to `pandoc`
with `--reference-doc=reference.docx` for DOCX, `--template=export_template.html`
plus `--css=export.css` for HTML, and `--pdf-engine=weasyprint` for PDF
(`:2239-2255`). It imports nothing from `docs_studio_publish`.

**How its publish path relates to the module: it calls it, for SharePoint only.**
`POST /api/docs/publish` runs the build script as a subprocess
(`_run_docs_publish`, `:468-482`) — again not via `docs_studio_publish/builder.py`.
`POST /api/docs/publish/sharepoint` shells to `scripts/sharepoint_connector.py`
(`:2514-2578`), which is a thin argparse wrapper that delegates:

```51:65:C:\dev\architecture\ArchitectureMethod\scripts\sharepoint_connector.py
    from docs_studio_publish.cli import main as publish_cli_main

    command = "dry-run" if args.dry_run else "publish"
    forwarded = [
        command,
        "--config",
        args.config,
        "--package-dir",
        args.package_dir,
    ]
```

**So the answer is: both.** ArchPort's server **already consumes**
`docs_studio_publish` as a library for the one thing the eight-file module did —
SharePoint document-library upload. Its build, export and domain-export paths
predate the module and duplicate parts of it. The split-out is therefore **not a
replacement for the server's publishing path; it is the same library the server
already calls, grown a great deal.** The integration point exists and works today.
Nobody had to invent a new one.

### 1.3 Public preview — a credential-free reader that already existed

Docs Studio has a public mode. `publicApiGetJson` (`docs_studio.js:717-739`)
intercepts `/api/docs/*` and services it from a checked-in JSON catalog, forcing
`readonly: true`; `apiPostJson` refuses every write with *"This action is available
in authenticated deployments"* (`docs_studio.js:758-760`). The catalog is generated
by `scripts/export_public_standards_catalog.py` and the whole UI is packaged to a
static site by `scripts/build_public_preview.py:45`.

This matters for [§3](#3-what-was-rebuilt-worse-and-should-be-deleted-or-demoted):
ArchPort's answer to *"show a reader the catalog with no credentials"* is the real
application in read-only mode, not a second, lesser application.

### 1.4 The rest of ArchPort, and what is load-bearing here

| Surface | What it is | Load-bearing for governance authoring/publishing? |
| --- | --- | --- |
| `ui/docs_studio.*` + `scripts/archport_studio_server.py` | The authoring app and its backend | **Yes — this is the system** |
| `scripts/build_single_source_doc_system.py` | Build pipeline: model, HTML, DOCX/PDF, SharePoint package | **Yes** |
| `scripts/export_public_standards_catalog.py`, `build_public_preview.py` | Public read-only catalog + static site | **Yes** |
| `docs_studio_publish/` (8 files) | SharePoint upload library, called via `sharepoint_connector.py` | **Yes** |
| `scripts/build_principles_standards_patterns_hub_data.py` | Generates the hub data JSON | **Yes** — and it was not carried over ([§4](#4-what-was-genuinely-lost-or-broken-in-the-split)) |
| `scripts/build_chunk_library.py` | Rebuilds the chunk library catalog (`server.py:485-496`) | **Yes** — also not carried over |
| `ui/arb_review.*` | Change-request intake. **`localStorage` only** — no backend, no persistence beyond the browser | Adjacent. Reads `docs/standards/standards_catalog.enterprise.v1.csv` for evaluation |
| `apps/arb_input/` | A *separate* app with its own server: `/api/reviews`, `/api/standards`, `/api/ml/score`, and Jira / ServiceNow / Collibra / Snowflake / SSO integrations | Separate concern. Do not conflate with `ui/arb_review.*` |
| `ui/insights.*` | Plotly dashboards over `/api/arb/summary` and sample artifact CSVs | Separate concern |
| `ui/backstage.*` | A **hardcoded `SERVICES` array** in `backstage.js:1-4` — a mockup, not a Backstage integration | Separate concern, and much weaker than this repo's `backstage` target |
| `ui/metamodel.*` | `/api/metamodel/health` quality KPIs | Separate concern |
| `src/scorecards`, `src/dashboards`, `src/viz`, `src/workflows` | Scorecard models, executive/experimental dashboards, Cytoscape and BIAN visualisations, CSV→BPMN | Separate concern. Contain **zero** references to sharepoint / docx / pandoc / pdf / auditboard / backstage |
| `convert_docs_to_word.ps1` | Bulk markdown→Word via `utilities/convert_markdown_to_word.py`, `--standalone --toc --highlight-style=tango`, **no reference.docx, no branding** | Superseded; not comparable to either export pipeline |

**AuditBoard appears nowhere in ArchPort.** A repository-wide search returned no
matches.

### 1.5 Where the existing reviews agree and conflict

ArchPort's own review documents — `PROJECT_FULL_REVIEW.md` (2025-12-04),
`ARCHITECTURE_PROPOSAL_EXECUTIVE_SUMMARY.md` (2025-11-21),
`METAMODEL_DEFENSIBILITY_ANALYSIS.md` (v1.0, 2025-12-04),
`BPMN_AND_VISUALIZATION_ANALYSIS.md` (2025-12-04), `REVIEW_ACTION_SUMMARY.md`
(2025-12-04), `DOCUMENTATION_INDEX.md` (2026-01-10) and `README.md` — all exist and
were read.

**They do not cover this system at all.** None of the seven mentions
`docs_studio_publish`, Docs Studio publishing or export, SharePoint, Backstage,
AuditBoard, or the EA standards/patterns catalog. `DOCUMENTATION_INDEX.md:112-116`
has a section headed "Technical - UI (ArchPort Studio)" that lists only the legacy
capture UI. They are reviews of a different half of the repository: the CSV →
Collibra metamodel pipeline, BPMN generation, Cytoscape/BIAN visualisation, and
scorecards.

**Agreements.** Their two most repeated findings hold here and are worth carrying
forward: *"No formal test suite… No CI/CD pipeline… Manual testing only"*
(`PROJECT_FULL_REVIEW.md:178-181`) is exactly the gap this repository's 984 tests
and Azure pipeline close, and it is a real contribution. Their documentation-
redundancy and stale-artifact themes are the same disease as the catalog drift in
[§5](#5-where-the-data-lives-and-where-it-should-live).

**Conflict.** `PROJECT_FULL_REVIEW.md:36-38` rates ArchPort *"⭐⭐⭐⭐ (4/5) —
PRODUCTION READY"*. That rating cannot be applied to the Docs Studio publishing
path, because those reviews never examined it. Anyone who read them to decide what
ArchPort could do would have concluded it had no publishing capability. **That is
the most likely proximate cause of this whole duplication.** The reviews are
accurate about what they cover and silently misleading about what they omit.

**Counts.** They report principles as 5 consistently — that is the *metamodel*
`architecture_principles.csv`, a different thing from the 20 EA principles under
`DocsStudio/EAFoundations/Principles/`. They report no standards or patterns counts
at all. Their entity counts also disagree with each other (capabilities 13 vs 14 vs
9; systems 21 vs 22; process steps "80+" vs 62), which is the same
each-surface-counts-for-itself failure documented in [§5](#5-where-the-data-lives-and-where-it-should-live).

---

## 2. What the split-out added

Each candidate was checked against ArchPort rather than assumed. Verdicts:

### Genuinely new — keep

**The canonical model (`docs_studio_publish/model.py`, built by
`scripts/build_single_source_doc_system.py:486-587`).** `model.v1.json` at
`schema_version` `3.0.0`, with `generated_at`, `counts`, and a `source_path` on every
entity (`:184`, `:252`, `:303`, `:417`), validated against
`docs/single_source/schemas/model.v1.schema.json`. **ArchPort has no equivalent.**
Its surfaces each parse content for themselves — `export_public_standards_catalog.py`
walks the Standards tree, `build_principles_standards_patterns_hub_data.py` reads a
CSV plus a different Patterns directory, `arb_review.js` fetches the enterprise CSV,
`backstage.js` hardcodes an array. This is the single most valuable thing here and
it is the direct fix for the drift in [§5](#5-where-the-data-lives-and-where-it-should-live).

**The content quality gate (`docs_studio_publish/quality.py`).** Server-side,
pre-publish, failing the build with exit code 2 before any artifact is written.
ArchPort's only equivalent is `validateMetadataForGuard` in the browser
(`docs_studio.js:375-410`), which a direct POST bypasses. This is new *and* it
closes a real hole in ArchPort.

**The lifecycle vocabulary (`docs_studio_publish/lifecycle.py`).** A closed status
set with `Adopted` reachable only by explicit authorship, and inherited
`Active`/`Approved` aliased to `Proposed`. ArchPort treats status as free text —
`export_public_standards_catalog.py:65` literally defaults it: `meta.get("status",
"Active")`. Given the content is another organisation's, this is a substantive
governance improvement, not a rename.

**Fingerprint-based approval (`fingerprint.py`, `approval.py`, `ado_approval.py`,
`identity.py`).** Three digests over content, render and presentation; approval
bound to published output rather than changed paths; three-valued
requester/approver comparison where `unresolved` fails. ArchPort has
`promote_docs_if_approved.py` and `approve_arb_signoff.py` but nothing that binds
approval to a reproducible digest of what would be published. New.

**The publication register (`register.py`, `register_cli.py`).** Digest-chained
records plus the adopted-standards population as of a date. No ArchPort equivalent.

**Diagram rendering (`docs_studio_publish/diagrams.py`, `scripts/tools/render_mermaid.py`).**
A search for `mermaid` across `ArchitectureMethod/scripts/` returns **no files**.
Rendering mermaid to images so diagrams survive into DOCX and PDF is new.

**The pinned toolchain (`toolchain.py`, `export_toolchain.v1.json`) and
`pagedjs-cli`.** ArchPort pins nothing and uses `--pdf-engine=weasyprint`
(`build_single_source_doc_system.py:819`, `archport_studio_server.py:2255`).
Pinning the renderer, covering the pin with `presentation_sha256`, and reporting
export routes with `--strict-exports` is new and is the right call.

**Multi-target publishing.** `sharepoint_site` (Graph `sitePages`), `backstage`,
and `auditboard` are all new as *implementations*. ArchPort has
`docs/integrations/SINGLE_SOURCE_PUBLISH_STRATEGY_V1.md` describing multi-target
publishing as strategy, and a `ui/backstage.js` mockup with a hardcoded array — no
generator. AuditBoard does not exist there at all.

**`credentials.py`, `tenant_check.py`, `targeting.py`, `process.py`, the 984-test
suite, and `azure-pipelines/`.** All new, all defensible.

### Not new — this is duplication, and moves to §3

**Branded DOCX/PDF/HTML exports.** ArchPort already had these, driven from the same
template assets. `build_single_source_doc_system.py:17` states the intent —
*"Pandoc with custom reference.docx / export.css / export_template.html is
preferred"* — with the paths at `:56-58`, and `archport_studio_server.py:2239-2255`
invokes them per document. **What is new is the pinning, the diagram rendering and
the route reporting, not the branding.** The README's framing of branded exports as
a contribution overstates it.

**A browsable governance site.** ArchPort's `build_single_source_doc_system.py`
already produced a site (`/artifacts/doc_system/site/index.html`, linked from
`ui/docs_studio.html:258`) and `build_public_preview.py` already produced a
credential-free static reader. See [§3](#3-what-was-rebuilt-worse-and-should-be-deleted-or-demoted).

**The eight-file module itself.** Comparing ArchPort's `docs_studio_publish/`
(`__init__`, `errors`, `config`, `manifest`, `evidence`, `sharepoint`, `builder`,
`cli`) against this repository's: all eight names survive; `manifest.py` and
`evidence.py` are effectively identical; `config.py`, `errors.py` and `sharepoint.py`
are extended without removing anything; `cli.py` was re-routed through the target
registry but keeps every original verb, `--remote-folder` and the default evidence
paths. The core original test files exist here under the same names. **One
behavioural change:** `builder.build_publish_package` now defaults
`with_pandoc=True` (`docs_studio_publish/builder.py:26+`) where the original passed
only `--config` (`ArchitectureMethod/docs_studio_publish/builder.py:37-38`);
`--no-pandoc` restores the old default.

---

## 3. What was rebuilt worse, and should be deleted or demoted

### 3.1 `docs_studio_publish/targets/site.py` — demote

**What it is.** ~1,130 lines rendering a flat multi-page static site from
`model.v1.json`: landing page, three section indexes, a page per domain, a page per
entity, an embedded stylesheet, and a client-side scored search over an
`assets/search-index.json`.

**What it competes with.** `ui/docs_studio.*` in public-preview mode
(`docs_studio.js:702-739`), which is the same application the authors use, with
writes disabled.

| Capability | `site.py` | ArchPort Docs Studio |
| --- | --- | --- |
| Read a standard | Yes | Yes |
| Full document body | **No — statement, statement_items and metadata only** | Yes — full markdown, rendered |
| Search | Client-side scored, id/title/domain/text | Yes, plus persisted severity + status filters |
| Filter by severity/status | **No** | Yes (`docs_studio.js:1500-1514`) |
| Browse by domain | Yes | Yes, with collapsible groups and counts |
| Deep link | Per-page URLs | `#SEC-01`, `#root=…&path=…`, `#root=…&standard=…` |
| Non-adopted status notice | **Yes — better** (`site.py:96-129`) | Status chip only |
| Print stylesheet preserving the notice | **Yes — better** (`site.py:1012-1019`) | No |
| Works with scripting disabled | **Yes — better** | No |
| Edit / create / save | **No** | Yes |
| Chunk reuse, template creation, metadata guard | **No** | Yes |
| Export DOCX/PDF/HTML/ZIP | **No** | Yes |

**Verdict: demote, do not delete.** `site.py` is genuinely better at three things —
the per-status reader notice, the print behaviour, and surviving a document library
with scripting disabled — and none of those depend on duplicating a UI. Deleting it
outright would lose the offline archival artifact and the no-JavaScript guarantee,
which are real requirements. But it should stop being described as a governance
*surface*. It is an **archival export format**, peer to `auditboard`'s CSVs, and its
module docstring claim to be *"the credential-free review surface — it is where the
adoption decision gets made"* (`site.py:20-25`) should go: the adoption decision is
made where the content can be changed, which is Docs Studio.

### 3.2 `scripts/tools/serve_demo.py` — delete

551 lines generating two HTML pages and serving the repository over HTTP. Delete it.

**It is built on a false premise, stated in its own output.** The exact line:

```386:388:C:\dev\architecture\docs-studio-publish\scripts\tools\serve_demo.py
    <p style="margin-top:0">There is no editor UI, and deliberately so: the content is
    markdown in the repository, so every change is a reviewable diff with an author, a
    date, and an approval behind it. This page is the management view over that.</p>
```

An editor UI exists, it is `ui/docs_studio.*`, and it writes markdown to the
repository — so every change it makes is *also* a reviewable diff. The word
"deliberately" converts an unexamined assumption into an asserted design decision.

**The complete list of incorrect or unsupportable claims.** These are what the user
was told that was wrong:

| # | Claim | Where | Why it is wrong |
| --- | --- | --- | --- |
| 1 | *"There is no editor UI, and deliberately so"* | `serve_demo.py:386` | `ui/docs_studio.html` + `ui/docs_studio.js` + `POST /api/docs/file` (`archport_studio_server.py:1981`) is a Quill-based editor that saves to disk. |
| 2 | *"the repository has two audiences and only one of them was previously reviewable"* | `serve_demo.py:4-6` | Both were. Authors used Docs Studio; readers used its public-preview mode and `artifacts/public_site`. |
| 3 | *"The **author** surface is the part that has no UI at all"* | `serve_demo.py:12-13` | Same as #1. The author surface is the *better-developed* of ArchPort's two. |
| 4 | *"the `site` target is the only way to see what readers will see before any Entra app exists"* | `serve_demo.py:7-10` | `build_public_preview.py` produces a credential-free static reader from the real UI; `build_single_source_doc_system.py` already produced a site at `artifacts/doc_system/site/index.html`, linked from `ui/docs_studio.html:258`. |
| 5 | *"Preview it exactly as this page was produced: `serve_demo.py --rebuild`"*, presented as **the** preview route | `serve_demo.py:400-401` | Presented as the only route; it is at best a third one. |
| 6 | *"The model does not carry a source path, so this reads the filename convention"* | `serve_demo.py:179-185` | **False about this repository.** The model carries `source_path` on every entity (`build_single_source_doc_system.py:184`, `:252`, `:303`, `:417`), and `site.py:849`, `sharepoint_site.py:924`, `auditboard.py:306` and `register.py:277` all read it. `serve_demo.py` reconstructs by `path.name.split("_", 1)[0]` instead, so any entity whose filename prefix does not match its ID is silently mislabelled *"from catalog CSV"*. |
| 7 | *"the credential-free review surface — it is where the adoption decision gets made"* | `site.py:20-25` | Adoption decisions are made where content can be changed. `site.py` is read-only. |
| 8 | Implied throughout: this repository is the governance system | `docs/architecture.md`, `README.md` | Neither mentions ArchPort, the Docs Studio UI, or `archport_studio_server.py` anywhere — despite `NOTICE.md` acknowledging the content came from ArchPort, and despite ArchPort's server already calling this module. |

**It also breaks this repository's own rules.** `serve_demo.py:111` is the only place
in the repository that calls `subprocess.run` directly instead of `run_hidden`:

```110:112:C:\dev\architecture\docs-studio-publish\scripts\tools\serve_demo.py
def _run(argv: List[str], *, label: str) -> None:
    print(f"\n=== {label} ===", flush=True)
    completed = subprocess.run(argv, cwd=REPO_ROOT)
```

`.cursor/rules/shell-usage.mdc` states: *"External binaries must be launched through
`run_hidden` in `docs_studio_publish/process.py`, never `subprocess.run` directly."*
This file spawns three console windows per run on Windows.

**What would be lost by deleting it.** Two things, both cheaply replaceable:
the *"gaps for a control record"* table, which joins `quality.py`'s adoption
blockers to each entity — worth keeping as a `docs_studio_publish.cli quality
--report` output rather than a web page; and a local static file server, which is
`python -m http.server` in the artifacts directory.

### 3.3 `docs/EAFoundations/Reference/` hubs — demote

`principles_standards_patterns_hub.v1.html` (~1,940 lines with a large embedded JSON
blob at `:477-480`) and `fast_path_architecture_hub.v1.html`. These are not
duplication *created* here — they were inherited — but
`docs/EAFoundations/_inherited_archport/README.md:36-42` records a decision to leave
them in place as *"working reader-facing UI"*. They are not working: they carry a
frozen snapshot ([§5](#5-where-the-data-lives-and-where-it-should-live)), their
generator was not carried over ([§4](#4-what-was-genuinely-lost-or-broken-in-the-split)),
and they still use the retired "Fast-path" GOV-07 title. That decision should be
revisited.

---

## 4. What was genuinely lost or broken in the split

### 4.1 The library core lost nothing

Every public capability of ArchPort's eight files is present here: the eight
`publishing.sharepoint` config keys and their dry-run/live validation split; manifest
validation and both hash functions; the evidence shape; `dry_run_publish_package`
and `publish_package`; the Graph authenticate/resolve-site/resolve-drive/upload chain
with retries; all four CLI verbs; `--remote-folder`; the default evidence paths; and
all seven original error codes. `GraphSharePointClient.publish_package` still raises
`NotImplementedError` — it did in ArchPort too
(`ArchitectureMethod/docs_studio_publish/sharepoint.py:389-390`). The only default
change is `--with-pandoc` (§2).

### 4.2 Three generator scripts were not carried over

These are real losses, and each one has left a stranded artifact behind.

| Generator (ArchPort) | Produces | Present here? | Consequence |
| --- | --- | --- | --- |
| `scripts/build_principles_standards_patterns_hub_data.py` | `principles_standards_patterns_hub.v1.data.json` | **No** | The hub data here (94 standards, 3 patterns) cannot be regenerated. It is frozen. |
| `scripts/export_public_standards_catalog.py` | `ui/data/public_standards_catalog.json` | **No** | No credential-free full-content reader catalog in this repository. |
| `scripts/build_chunk_library.py` | The chunk library catalog, rebuilt via `POST /api/docs/chunks/library/rebuild` | **No** | The chunk corpus under `docs/single_source/chunks/` has no catalog builder. |

The hub generator was already imperfect in ArchPort — it hardcodes an absolute path
(`ROOT = Path(r"C:\dev\architecture\ArchitectureMethod")`, `:7`) and reads the
*legacy* `docs/standards/` CSV and Patterns directory rather than
`DocsStudio/EAFoundations/`, which is why its output was already behind. It should
not be ported as-is; it should be replaced by rendering the hub from
`model.v1.json`. But right now the hub in this repository has no producer at all.

### 4.3 The authoring capability was not carried over — and was papered over

This is the largest loss, and it is not a loss of *code* so much as of *awareness*.
`docs/superpowers/specs/2026-06-29-docs-studio-publish-package-design.md` in ArchPort
was explicit that the UI and server endpoints were **adapters that stay behind**, and
that is a defensible boundary for an eight-file library. What was not defensible was
building a read-only substitute here and then documenting it as though the authoring
surface had never existed (§3.2, claims 1–3).

Concretely, this repository cannot: edit a standard, create one from a template,
insert or author a reusable chunk, run the metadata guard interactively, export a
single document on demand, or export a domain package — all of which
`ui/docs_studio.*` does. Its `cli build` and `cli quality` cover the batch cases;
nothing covers the interactive ones.

### 4.4 One test lost coverage

`scripts/testing/publish/test_studio_server_sharepoint_publish.py` exists in ArchPort
and has no counterpart here. It covers the server endpoint rather than the package,
so its absence follows from the boundary — but it means the integration that
actually connects the two repositories today is tested on only one side of the split.

---

## 5. Where the data lives, and where it should live

### 5.1 Every copy, and which are stale

Counts below were established by structural search of each file; the method for each
is stated so the numbers can be re-checked.

| # | Copy | Principles | Standards | Patterns | Produced by | Stale? |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | `ArchitectureMethod/DocsStudio/EAFoundations/**` (source markdown) | 20 | 100 (+8 domain narratives +1 root) | 12 | Authored | Authoritative for ArchPort |
| 2 | `docs-studio-publish/DocsStudio/EAFoundations/**` (source markdown) | 20 | 100 (+narratives) | 12 | Authored | Authoritative here |
| 3 | `docs-studio-publish/artifacts/doc_system/catalog/model.v1.json` | 20 | 100 | 12 | `build_single_source_doc_system.py:486-587` | **Current** (`generated_at` 2026-09-01, `schema_version` 3.0.0) |
| 4 | `ArchitectureMethod/ui/data/public_standards_catalog.json` | 0 | **97** (+9 narratives = 106 entries) | 0 | `export_public_standards_catalog.py` | **Stale** — missing SEC-15, SEC-16, SEC-17; still has the old `GOV-07_fast_path_…` filename |
| 5 | `docs-studio-publish/docs/EAFoundations/Reference/principles_standards_patterns_hub.v1.html` (embedded at `:477-480`) | 20 | **94** | **3** | Orphaned (generator not carried over) | **Stale** — missing INT-13, INT-14, SEC-14–17 and PAT-004–012 |
| 6 | `…/principles_standards_patterns_hub.v1.data.json` | 20 | 94 | 3 | Same | **Stale**, same snapshot |
| 7 | ArchPort's three copies of the same hub — `docs/EAFoundations/Reference/`, `docs/standards/`, `docs/standards/democontent/architecture-standards/` | 20 | 94 | 3 | `build_principles_standards_patterns_hub_data.py` | **Stale**, ×3 |
| 8 | `docs-studio-publish/docs/EAFoundations/Standards/standards_catalog.enterprise.v1.csv` | — | 100 | — | Maintained; model fallback | Aligned; already carries the new GOV-07 title |
| 9 | `ArchitectureMethod/docs/standards/standards_catalog.enterprise.v1.csv` | — | — | — | Maintained | Read by `arb_review.js:740-768` and `apps/arb_input` `/api/standards` |
| 10 | `ui/backstage.js:1-4` hardcoded `SERVICES` array | — | subset | — | Hand-written | **Stale by construction** |
| 11 | Test fixtures in `scripts/testing/**` | 1–7 entities | | | Test helpers | Not production data |

**Nine live copies of the catalog across two repositories, at four different
versions.** The two repositories' *source markdown* is in sync on IDs — 100/12/20
both sides — with one divergence: GOV-07 was renamed here
(`GOV-07_eligible_work_should_prefer_approved_patterns.v1.md`, old file deleted) and
still carries the retired "Fast-path" name in ArchPort.

### 5.2 Why they drifted

Every stale copy is a **checked-in generated artifact whose generator is not run by
anything**. Copy 4 is regenerated only by an npm script (`package.json:47`) someone
must remember to run. Copies 5–7 are regenerated by a script that hardcodes an
absolute path and reads the *legacy* content tree, and which does not exist in this
repository at all. Nothing fails when they go stale, so they went stale.

The second-order cause is that **there was no contract**. Four different parsers —
`export_public_standards_catalog.py`, `build_principles_standards_patterns_hub_data.py`,
`arb_review.js`, and `build_single_source_doc_system.py` — each read the corpus
their own way and produce their own shape. `model.v1.json` is the fix, and it is
why it is the most valuable thing in this repository.

### 5.3 The dependency graph to move to

One source, one generated contract, everything else derived and nothing else
checked in:

```
DocsStudio/EAFoundations/{Principles,Standards,Patterns}/**/*.md   [the only source of truth]
        │
        └─> scripts/build_single_source_doc_system.py  ──> docs_studio_publish/quality.py  (gate; fails the build)
                        │
                        └─> artifacts/doc_system/catalog/model.v1.json   [the only contract; schema-versioned, gitignored]
                                     │
      ┌──────────────┬───────────────┼────────────────┬──────────────┬───────────────────┐
      ▼              ▼               ▼                ▼              ▼                   ▼
  site target   sharepoint_site  backstage       auditboard   document exports    Docs Studio UI
  (archival)    (reader pages)   (catalog)       (controls)   (DOCX/PDF/HTML)     (authoring + reader)
                                                                                          │
                                                                    replaces: public_standards_catalog.json
                                                                              the two hub snapshots
                                                                              backstage.js SERVICES array
```

Three rules follow:

1. **Nothing generated is checked in.** Copies 4–7 and 10 all become build outputs
   or are deleted. `model.v1.json` is already gitignored; that is correct and should
   be the pattern.
2. **Every reader surface reads `model.v1.json`,** including ArchPort's public
   preview and both hubs. `export_public_standards_catalog.py` becomes a thin
   projection of the model — it needs full markdown bodies, which the model does not
   currently carry, so either the model gains a body field or the projection reads
   `source_path` (which it already has).
3. **One copy of the source markdown.** Two repositories authoring the same corpus
   is the divergence engine; GOV-07 is the first symptom, not the last. This is
   [§6](#6-a-recommended-architecture).

---

## 6. A recommended architecture

**The question.** Given that ArchPort already has a working server, editor and
publish path, and given that it *already calls this module today* via
`sharepoint_connector.py:51`, should the boundary be (a) ArchPort's server points at
the new model and module and the duplicated surfaces here are deleted, (b) this repo
stays a CI-side pipeline ArchPort feeds, or (c) this work folds back into ArchPort?

The answer turned out to be none of the three as framed. All three assume ArchPort
survives as something the organization depends on, and [§8](#8-open-questions) Q2 rules
that out.

### Recommendation: this repository becomes the whole system

**Superseding (a).** This section was rewritten after [§8](#8-open-questions)
questions 1 and 2 were answered. The reasoning that led to (a) is preserved below
under [What was recommended before](#what-was-recommended-before-and-why-it-changed),
because a recommendation that changed on new information should show its working
rather than appear to have always said this.

**The boundary that follows from the answers.** This repository becomes the whole
system. The editor is extracted into it from ArchPort. ArchPort becomes personal
history rather than a runtime dependency.

- **The editor moves here.** `ui/docs_studio.*` plus the `/api/docs/*` handlers of
  `archport_studio_server.py` — roughly 2,650 lines of JS and perhaps 700 lines of
  Python — become a `docs_studio_publish.server` module and its UI assets. They are
  separable from everything else in ArchPort because they touch only
  `_docs_scope_map`, `TemplateEngine` and the build script.
- **It is rebuilt over `model.v1.json`, not ported wholesale.** ArchPort's surfaces
  each parse the corpus their own way, which is the cause of the drift in
  [§5](#5-where-the-data-lives-and-where-it-should-live). The editor arriving here
  should read the canonical model, and its save path should run
  `quality.py` server-side — closing the hole at
  `archport_studio_server.py:1981` that the client-side guard
  (`docs_studio.js:375-410`) leaves open.
- **`DocsStudio/EAFoundations/**` lives here, and only here.** There is no second
  copy to reconcile, so the GOV-07 divergence stops being a class of problem
  rather than being fixed once.
- **ArchPort keeps its own half** — the metamodel pipeline, BPMN, Cytoscape/BIAN
  visualisation, scorecards, the ARB intake app — and keeps its copy of the
  corpus as history. Nothing the organization runs imports from it, and
  `sharepoint_connector.py:51` becomes a convenience for its owner rather than an
  integration the organization depends on.
- `serve_demo.py` is deleted; `site.py` is demoted to an archival export target
  (§3).

The detailed extraction plan is being written separately as
`docs/plans/docs_studio_editor_extraction.md`. It is not duplicated here.

**Why the answers force this.** Two facts, and they point the same way.

*Nobody uses ArchPort's Docs Studio day to day* (Q1). There is no migration and no
user to disrupt. The only thing being moved is code, and moving code out of a
system with no users is the cheapest version of this job that will ever be
available. Every month it is deferred, the two corpora diverge further.

*ArchPort is the owner's personal repository, and the organization must not depend on it*
(Q2). This is the load-bearing one, and it cuts both ways. It **forbids** any
option that leaves an organization's runtime path reaching into ArchPort — which is what
(a) was. And it **permits** the fix, because the licensing obstacle to moving that
code is the owner's to remove and he owns it. An audit cannot recommend that a
regulated firm's governance authoring surface live in an individual's personal
repository, however cooperative that individual is; the arrangement fails on
succession, on access review, and on every question an auditor would ask about who
can change a control.

**Why not the alternatives.** The arguments against (b) and (c) are unchanged by
the new answers and still hold.

Against **(b), a CI-side pipeline ArchPort feeds**: this is what exists now, and it
is what produced the problem. "Feeding" means synchronising a 141-file markdown
corpus — 109 standards files, 12 patterns, 20 principles — between two
repositories by hand. GOV-07 has already diverged after one day.
(b) is not a boundary, it is a manual replication protocol with no reconciliation
step, and it makes the drift in [§5](#5-where-the-data-lives-and-where-it-should-live)
structural rather than accidental.

Against **(c), fold back into ArchPort**: the governance machinery here — quality
gate, lifecycle vocabulary, fingerprint approval, register, Azure pipeline, 984
tests — is the best-engineered part of either repository and directly answers the
"no test suite, no CI/CD" finding in `PROJECT_FULL_REVIEW.md:178-181`. Folding it
into a repository that also holds BIAN visualisations, a cloud-spend integration, an
ARB intake app and archived sample-data generators buries it and couples its release
to theirs. It also discards the reason the split happened: `NOTICE.md` records that
this is a *"standalone Docs Studio publish distribution"* of content used with
permission. Q2 adds a second reason: (c) would put the organization's system inside the
personal repository outright.

**What this costs, stated plainly.** It is more work than (a). (a) needed no new
code in this repository at all; this needs an editor built here. The estimate in
the original objection still stands — it is a substantially smaller job than what
was spent building `site.py` and `serve_demo.py`, and it is the job those two files
were an unwitting substitute for — but it is not free, and until it lands this
repository has no authoring surface. That gap is now recorded as a gap in
`README.md` and `docs/architecture.md`, which is the minimum honest position while
the work is outstanding.

### What was recommended before, and why it changed

**Before Q1 and Q2 were answered, this audit recommended (a): ArchPort's server
consumes this repository as a library and keeps the editor.** The reasoning was
that the integration point already existed — ArchPort imports
`docs_studio_publish.cli.main` and has since before this repository existed — so
(a) was not new architecture but finishing architecture already started, and it
was the only option on the table that left exactly one editor, one corpus and one
contract.

That reasoning was sound on what was known and is still sound as far as it goes.
The audit also recorded, at the time, that (a) had a strong objection it could not
answer:

> **(a) removes the duplication but leaves the organization without an editor.** [...]
> the only authoring UI lives in a repository the organization does not own [...] So (a)
> leaves the organization with two bad choices: run headless and author markdown in an
> IDE, [...] or fork someone else's application and inherit the maintenance.

**Q2 turned that objection from serious into fatal.** "A repository the organization does
not own" was written as a possibility to be checked; the answer is that the organization
not only does not own ArchPort, it must not depend on it. That removes (a)
entirely rather than weakening it — there is no version of (a) that does not have
the organization consuming ArchPort at runtime.

**Q2 also removed the obstacle to the answer the objection already pointed at.**
The original text said the objection "argues for doing the extraction that should
have been done in the first place", and the only thing standing in the way of that
was whether the code could be moved. It can: the owner of ArchPort owns it. So the
recommendation is not a reversal of the earlier reasoning so much as the
completion of it — the extraction the objection called for, promoted from a
"decide later" item (§7 item 9) to the recommendation itself.

One thing does not change with any of this. `serve_demo.py`'s claim that having no
editor is deliberate is the one thing that must not survive, because it converts a
known gap into a false design rationale.

---

## 7. What to do next, in order

### Reverse or delete now — all four completed 2026-09-01

1. **Done. Deleted `scripts/tools/serve_demo.py`.** It asserted things that are
   false about ArchPort (§3.2 claims 1–5, 7), one thing that is false about *this*
   repository (claim 6), and it violated the repository's own `run_hidden` rule at
   `:111`. The adoption-blockers table survives as `quality --adoption-report`,
   which reads each entity's authored file from the model's `source_path` rather
   than guessing from the filename. The flag could not be named `--report`, which
   was already taken by the JSON report path. Note that the file had never been
   committed, so unlike the hub snapshots it is not recoverable from git history.
2. **Done. Removed the false framing from `docs_studio_publish/targets/site.py`.**
   Redescribed as an offline archival export, read-only, explicitly not where a
   decision is made. The same phrase had also leaked into
   `targets/sharepoint_site.py` and `docs/publish_targets.md`; both corrected.
   No behaviour changed.
3. **Done. Deleted the stale hub snapshots** —
   `principles_standards_patterns_hub.v1.html` and `.v1.data.json` — after
   confirming nothing in the build, pipeline, tests or docs read them. They were
   tracked, so they are recoverable from git history if regenerating from
   `model.v1.json` becomes the preferred fix. The "working reader-facing UI"
   assessment at `_inherited_archport/README.md:36-42` is corrected to record why
   it was wrong. `fast_path_architecture_hub.v1.html` is untouched (item 11).
4. **Done. Corrected `README.md` and `docs/architecture.md`.** Both now record the
   split, the Quill authoring application and its backend, the
   `sharepoint_connector.py:51` import that already integrates the two, and the
   absent editor stated as a known gap rather than a design choice. The
   branded-exports overstatement is corrected in both: ArchPort already drove
   pandoc with the same templates, and what is new here is the pinned toolchain,
   the rendered diagrams and the export-route reporting.

### Keep and connect

**Items 5 and 6 are superseded by the revision to [§6](#6-a-recommended-architecture).**
Both were written under recommendation (a), in which ArchPort remained the runtime
and this repository was the library it consumed. Q2 removed that. Item 5 is now
optional — a courtesy to ArchPort as a personal repository, with no bearing on what
the organization runs. Item 6's substance does not disappear, it *relocates*: the
server-side quality gate has to be enforced in the extracted editor's write path,
and it is specified there rather than here. They are left below unedited as the
record of what was recommended before the boundary changed.

5. **Repoint ArchPort's server at this library.** `_handle_docs_export`
   (`archport_studio_server.py:2142`) and `_run_docs_publish` (`:468`) should call
   `docs_studio_publish` rather than shelling to their own pandoc invocations. This
   gets ArchPort the pinned toolchain, rendered diagrams, export-route reporting and
   `--strict-exports` for free, and removes one parallel implementation.
6. **Enforce the quality gate server-side in ArchPort.** `POST /api/docs/file`
   (`:1981`) validates only path containment and file extension; the governance
   metadata guard is client-side (`docs_studio.js:375-410`) and a direct POST
   bypasses it. Running `quality.py`'s per-entity checks in the write handler closes
   a real hole in ArchPort and is the clearest early proof that the library is worth
   consuming.
7. **Make `model.v1.json` the only catalog.** Regenerate
   `public_standards_catalog.json` and both hubs from it, delete
   `ui/backstage.js`'s hardcoded `SERVICES` array in favour of the `backstage`
   target's output, and stop checking generated catalogs into either repository.
8. **Resolve the GOV-07 divergence** in whichever direction is correct, and add a
   test that fails when the two repositories' standard IDs disagree — for as long as
   two copies of the corpus exist.

### Decide later

9. **Extract the editor — no longer a later decision.** `ui/docs_studio.*` plus the
   `/api/docs/*` handlers into a `docs_studio_publish.server` module. Promoted to
   the recommendation itself by the revision to
   [§6](#6-a-recommended-architecture): once the organization cannot depend on ArchPort,
   this stops being the optional completion of (a) and becomes the only way the
   system has an authoring surface at all. Being planned in
   `docs/plans/docs_studio_editor_extraction.md`, which also carries the case
   *against* doing it and the smaller subset to fall back to. It remains the work
   that `site.py` and `serve_demo.py` were an unwitting and much weaker substitute
   for.
10. **Decide where the corpus lives.** One repository, not two. This is a licensing
    and ownership question as much as a technical one (`NOTICE.md`) and should not be
    decided by whoever next edits a standard.
11. **Decide the fate of `fast_path_architecture_hub.v1.html`.** It carries a retired
    term in its filename and describes an operating model that
    `_inherited_archport/README.md:12-17` says is not in force. Either archive it
    with the rest of the inherited planning material or delete it.
12. **Bring the remaining ArchPort integrations into scope, or rule them out.**
    `apps/arb_input/` (Jira, ServiceNow, Collibra, Snowflake, SSO, ML scoring) and
    `ui/arb_review.*` are the intake half of the same governance loop these standards
    are published for. They are out of scope for this audit and no view is offered on
    them, but the decision to exclude them should be explicit rather than incidental.

---

## 8. Open questions

Things that could not be determined from reading the two repositories, listed rather
than inferred.

**Three of these have since been answered by the owner of both repositories, and
the answers changed [§6](#6-a-recommended-architecture) materially.** They are
recorded in place, with the original question kept above each answer so the state
of knowledge when the audit was written is still legible.

1. **Whether ArchPort's Docs Studio is actually in use, and by whom.** The code is
   there and works; nothing read establishes that anyone runs it. If it is
   abandoned, the duplication argument weakens considerably — though the false claims
   in §3.2 remain false either way.

   **Answered: built and working, but not used day to day.** There are no active
   users, so there is nothing to disrupt. This removes the migration cost from
   every option below — no one has to be moved off anything — and it means the
   duplication was of a capability nobody was exercising, not of a running
   service. It does not soften §3.2: the claims were false when written.

2. **Whether the organization has any access to ArchPort.** `NOTICE.md` records that content
   was copied with permission. It says nothing about ongoing access to the code, and
   recommendation (a) depends entirely on that answer.

   **Answered: ArchPort is the owner's own personal repository.** He controls it
   outright, which removes the licensing obstacle to moving code out of it. But
   **The organization must not depend on it.** An organization's production system whose
   authoring surface lives in an individual's personal repository is not a
   supportable arrangement regardless of how cooperative that individual is.
   These two facts pull in opposite directions and together they are what make
   recommendation (a) unavailable: (a) required the organization to consume ArchPort at
   runtime, and the second fact forbids exactly that. The first fact is what
   makes the alternative — moving the code — possible at all.
3. **Exact byte sizes.** No file sizes were measured; the ~523 KB figure for
   `public_standards_catalog.json` is carried from the brief, not verified.
4. **Whether `ui/data/public_standards_catalog.json` is stale by neglect or by
   design.** It is missing SEC-15–17 and has the old GOV-07 filename. Its generator
   is wired only to an npm script (`package.json:47`), so neglect is the likely
   explanation, but no build or CI step was found that should have run it.

   **Still open, but no longer puzzling.** Nothing was learned that settles it
   directly. It is, however, exactly what the answer to Q1 predicts: a catalog
   regenerated by hand, in a system nobody runs day to day, goes stale and no one
   notices. Read the staleness as consistent with neglect rather than as evidence
   of a deliberate freeze.
5. **When the two repositories' source corpora last agreed.** Git history was not
   examined, so the GOV-07 divergence is documented as a fact of the current working
   trees rather than dated.
6. **Whether ArchPort's `--pdf-engine=weasyprint` path currently works** on the
   machines it runs on. This repository's `docs/decisions/0001-pdf-export-engine.md`
   argues it does not on stock Windows; that was not tested against ArchPort, and no
   build was run in either repository during this audit.
7. **Whether `site.py`'s SharePoint-document-library design constraints are correct.**
   The claims at `site.py:8-18` about custom scripting being disabled and relative
   links across nested folders being unreliable are plausible and consistent with
   `docs/sharepoint_site_publishing_research.md`, but nothing here verifies them
   against a tenant.
8. **The 984-test figure.** Test *files* were enumerated; the individual test count
   was not, because no test run was performed.
