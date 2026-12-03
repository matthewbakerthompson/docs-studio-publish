# Plan — bringing an authoring surface into this repository

> **Note added 2026-12-02.** This document records the state of things when it was
> written. The governance content has since moved to its own repository,
> `architecture-governance-method`, so paths here beginning `DocsStudio/`,
> `docs/EAFoundations/` or `docs/single_source/` (other than the export templates
> and schemas) now refer to that repository's `principles/`, `standards/`,
> `patterns/`, `chunks/` and `config/`. See
> [decision 0007](../decisions/0007-governance-content-lives-in-its-own-repository.md).

**Status.** Proposal. Nothing here has been built. No code in either repository was
changed to write it.

**Premise.** `docs/inherited_system_comparison.md` established that this repository
has a canonical model, a quality gate, a lifecycle vocabulary, fingerprint-bound
approval, five publish targets and an Azure pipeline, and no way to author content;
and that `ArchitectureMethod` ("ArchPort") has a working authoring application that
this repository has no counterpart for. Its §7 item 9 deferred the decision to
extract that application. This is that decision.

**Three facts settled since the audit, which decide the shape of this plan.**
ArchPort is the user's own repository, so there is no licensing obstacle to moving
code out of it. The organization must not depend on ArchPort, so the audit's
recommendation (a) — ArchPort keeps the editor and consumes this repository as a
library — is dead. And ArchPort's Docs Studio, while built and working, is not used
day to day: there are no users to migrate and no live workflow to preserve. This is
a port for capability, not a migration for continuity, which means nothing has to be
preserved for its own sake and every component has to justify itself on merit.

---

## 1. Summary

**What is being proposed.** Not a port of ArchPort's editor. A smaller,
model-driven authoring surface built here, which reuses ArchPort's *design* — the
root/sidebar model, the deep links, the chunk directives, the template creation —
and reuses almost none of its *code*. Three phases land the useful part; two
further phases are optional and one component is recommended against outright.

**Why not the port.** The decisive finding is in §5.1 and it is not about code
volume. **ArchPort's editor cannot edit YAML frontmatter.** `getSourceValueForSave`
(`ArchitectureMethod/ui/docs_studio.js:638-661`) unconditionally re-prepends
`state.frontmatterRaw`, the block captured verbatim on load at
`setEditorFromSource` (`:663-682`), and the raw source textarea is populated with
the *body only* (`:671-677`). Neither of the two editing panes can change a
frontmatter key, and `renderMetaCard` (`:568-634`) is display only.

In ArchPort that was a mild limitation. Here it is disqualifying, because in this
repository the frontmatter *is* the model. `parse_individual_standards`
(`scripts/build_single_source_doc_system.py:259-307`) reads `severity`, `status`,
`owner`, `version`, `evidence_types`, `verification_summary`, `domain`,
`togaf_domain`, `phase`, `is_key_control`, `derived_principles`, `reference_ids`
and `required_fields` out of frontmatter, and reads only `statement` and
`statement_items` out of the document body (`:281-282`). Every field the adoption
decision turns on — `owner_group`, `evidence_types`, `verification_summary`,
`severity`, and `status` itself, per `_adoption_defects`
(`docs_studio_publish/quality.py:426-502`) — is a field the ported editor could not
touch. The expensive 2,269 lines deliver a body-prose editor and zero ability to
move a standard toward adoption.

**What it costs.** Roughly **9–14 developer-days** for the recommended scope
(phases 0–2), **12–19** including the optional body editor (phase 3). For
comparison, a faithful port of `ui/docs_studio.*` plus the `/api/docs/*` handlers is
roughly **25–40 days** and leaves a 2,269-line single-file JS application to be
maintained by a team that may be one person. Per-phase estimates are in §9.

**What it replaces.** Nothing that works today. It closes the gap §4.3 of the audit
named, and it closes a real hole in ArchPort at the same time: `POST
/api/docs/file` (`ArchitectureMethod/scripts/archport_studio_server.py:1981-2000`)
validates path containment and a five-item extension allowlist and nothing else,
while the governance metadata guard is client-side
(`ui/docs_studio.js:375-410`) and a direct POST bypasses it. The extracted server
validates with `docs_studio_publish/quality.py` server-side (§6).

**Recommendation.**

| | |
| --- | --- |
| **Build** | Phases 0, 1, 2 — entity parsing moved into the library; a read-only browse/search/adoption-gaps view served from `model.v1.json`; a validating metadata write path with a frontmatter form. 9–14 days. |
| **Optional** | Phase 3 — body editing as plain markdown with a rendered preview. 3–5 days. Defensible, not required. |
| **Defer** | Phase 4 — chunk insertion and template-driven creation. 5–8 days. Real capability, weakest ratio of value to surface. |
| **Reject outright** | The Quill/Turndown WYSIWYG pipeline (§5.4), the export dropdown (§5.9), the publish and SharePoint tabs (§5.10), public-preview mode (§5.11), and the six `enterprise_docs` roots (§4.2). |
| **Fall back to** | If even phases 0–2 are rejected: two CLI verbs and a pre-commit lint, no server and no front end. 2–4 days, roughly 70% of the value. §11. |

**The strongest argument against doing any of this** is in §10.4 and it is not
weak: `docs-studio-publish quality --adoption-report`
(`docs_studio_publish/cli.py:139-147`, handled at `:581-582`) already prints, per
entity, what blocks it from being adopted and which file to open. The remaining gap
is "change four frontmatter fields and a status" in a file the author has just been
told the path of — which is a text edit. Weigh a new HTTP surface, a new front end
and vendored third-party JavaScript against saving a minute per standard, roughly
100 times, once.

I still recommend phases 0–2, for one reason that survives that argument: phase 0
and the validation in phase 2 are worth building *whether or not a browser ever
reads them*, because they are what makes a single-file edit checkable before CI,
and the fallback in §11 needs exactly the same two pieces. The server and the front
end are then a thin cap on work that had to happen anyway.

---

## 2. Scope — what comes across

### 2.1 The four source files, and how much of each is in scope

| Source | Size | In scope | Verdict |
| --- | --- | --- | --- |
| `ArchitectureMethod/ui/docs_studio.js` | 2,270 lines | design, not code | Rewrite. §5 decides this component by component. |
| `ArchitectureMethod/ui/docs_studio.html` | 383 lines | structure only | Rewrite. Its `<script>` and `<link>` tags are all CDN and must not survive (§7.5). |
| `ArchitectureMethod/ui/docs_studio.css` | 1,327 lines | partially | Not self-contained: it depends on `ui/styles.css` for `.btn`, the portal header and the CSS variables `--border`, `--brand`, `--muted`, `--panel`, `--danger`, `--font-sans`, `--font-mono`, `--shadow2`, `--text` (`docs_studio.html:17`), and it overrides the portal's single-column layout at `docs_studio.css:13-18`. Lift the layout ideas, write the stylesheet fresh with its own variables. |
| `/api/docs/*` handlers of `archport_studio_server.py` | ~1,050–1,150 of 2,610 lines, in three contiguous regions: `:92-496`, `:1538-1635`, `:1980-2578` | the endpoint shapes and the scope/containment logic | Port `_resolve_docs_path` and the read/write scope split (§5.2). Rewrite the handlers against this repository's model and quality gate. |

### 2.2 Roots that survive, and roots that are dropped

ArchPort's `_docs_scope_map` (`archport_studio_server.py:100-142`) maps 25 keys —
the sidebar in `ui/docs_studio.html:75-119` offers 29 `<option>` entries, because
`ea_reference` is mapped server-side but absent from the sidebar and several keys
appear under more than one optgroup label. Verified against this repository's tree
by directory glob:

**Survive (17 keys).** All of them exist here and all of them hold governance
content or the single-source machinery that composes it.

| Key | Directory | Note |
| --- | --- | --- |
| `ea_principles` | `DocsStudio/EAFoundations/Principles` | 20 principles |
| `ea_standards` | `DocsStudio/EAFoundations/Standards` | 100 standards + 8 domain narratives |
| `ea_patterns` | `DocsStudio/EAFoundations/Patterns` | 12 patterns |
| `ea_pri_business`, `ea_pri_simplicity`, `ea_pri_security`, `ea_pri_data`, `ea_pri_scalability` | `…/Principles/{business_strategy,simplicity_reuse,security_risk,data_enterprise,scalability_resilience}` | 5 domain filters |
| `ea_std_data`, `ea_std_application`, `ea_std_integration`, `ea_std_operability`, `ea_std_platform`, `ea_std_security`, `ea_std_vendor`, `ea_std_governance` | `…/Standards/{data,application,…}` | 8 domain filters |
| `single_source_chunks` | `docs/single_source/chunks` | in active use — see `APP-01` line 20 |

**Dropped (8 keys).**

| Key | Directory | Why |
| --- | --- | --- |
| `legacy_standards` | `docs/standards` | **Does not exist here.** ArchPort's legacy tree. Its useful residue, the enterprise CSV, lives at `docs/EAFoundations/Standards/standards_catalog.enterprise.v1.csv`. |
| `ea_reference` | `docs/EAFoundations/Reference` | Exists here but holds `principles_standards_patterns_hub.v1.html` and `fast_path_architecture_hub.v1.html`, which the audit §3.3 and §7 items 3 and 11 say to regenerate or delete. Do not build an editor over content already marked for deletion. |
| `enterprise_policies`, `enterprise_procedures`, `enterprise_standards`, `enterprise_guidelines`, `enterprise_work_instructions`, `enterprise_templates` | `DocsStudio/enterprise_docs/**` | **`DocsStudio/enterprise_docs/` does not exist in this repository.** Verified by glob: every one of the 249 markdown files under `DocsStudio/` is under `EAFoundations/`. Six of ArchPort's document types, and the four of its six template-creation buttons that target them (`docs_studio.js:2047-2093`, `:2109-2138`), have nothing to author here. |

**Deferred, with reasons (4 keys).**

| Key | Directory | Note |
| --- | --- | --- |
| `single_source_templates` | `docs/single_source/templates` | Exists; needed only by phase 4 (template creation). Read-only until then. |
| `single_source_fragments` | `docs/single_source/fragments` | Exists; composed into documents, so `scripts/verify.py:200-217` deliberately excludes it from link checking. Editable in principle, no demand yet. |
| `chunk_library` | same directory as `single_source_chunks` | A second key onto one directory, existing only to drive a different UI mode (`docs_studio.js:1230-1232`). Do not carry the duplicate key; carry the mode if phase 4 happens. |
| `doc_system` | `artifacts/doc_system` | Read-only in ArchPort (`_READONLY_SCOPES`, `:145`) and gitignored here (`.gitignore:9`). Browsing build output from an editor is a nice-to-have; it is also how someone ends up editing a generated file. Leave it out. |

**Read-only and must stay that way (1 key).** `single_source_export_templates`
→ `docs/single_source/export_templates`. It is already in ArchPort's
`_READONLY_SCOPES` (`:145`) and it must remain unwritable here for a stronger
reason: `export.css`, `export_template.html`, `reference.docx` and
`export_toolchain.v1.json` are all in `DEFAULT_PRESENTATION_PATHS`
(`docs_studio_publish/fingerprint.py:101-115`). An editor that could write them
could change the appearance of every published document, and the governance
approval that binding exists to demand would arrive after the fact. See §8.

### 2.3 Explicitly out of scope — do not re-litigate

Named here so the decision is on the record rather than reached again by
whoever next opens ArchPort.

| Not coming | Why |
| --- | --- |
| `ArchitectureMethod/ui/backstage.js` | A hardcoded `SERVICES` array at `:1-4`. A mockup. This repository has a real Backstage target at `docs_studio_publish/targets/backstage.py` generated from the model. |
| `ui/insights.*` | Plotly dashboards over `/api/arb/summary` and sample artifact CSVs. Different concern. |
| `ui/arb_review.*` | Change-request intake, `localStorage` only, no backend. Different concern; audit §7 item 12. |
| `apps/arb_input/` | A separate application with its own server and Jira / ServiceNow / Collibra / Snowflake / SSO integrations. Different concern. |
| `ui/metamodel.*` and `/api/metamodel/health` | Metamodel quality KPIs over a CSV pipeline this repository does not have. |
| Anything under `ArchitectureMethod/src/` | Scorecards, dashboards, Cytoscape/BIAN visualisation, CSV→BPMN. The audit found zero references to sharepoint, docx, pandoc, pdf, auditboard or backstage in that tree. |
| `ui/shared_nav.js`, `ui/archport_api.js`, `ui/public_preview.js`, `ui/styles.css` | The ArchPort portal chrome, the module switcher to seven other ArchPort apps, and the public-preview shim. `docs_studio.html:378-380` loads all four. None has a counterpart here. |
| The non-docs half of `archport_studio_server.py` | ~1,450–1,550 lines: Collibra config and DPAPI secret storage (`:499-1243`), cloud-spend integrations (`:1474-1524`, `:1906-1978`), metamodel health (`:1526-1536`), ARB reviews (`:1638-1670`, `:2127-2138`), and the friendly-path routing to eight other UI pages (`:1672-1811`). |
| `convert_docs_to_word.ps1` | Bulk markdown→Word with no reference document and no branding. Superseded twice over. |

---

## 3. What this repository has that ArchPort does not, and what follows

ArchPort's UI is a corpus parser with an editor attached: `GET /api/docs/files`
(`archport_studio_server.py:1539-1560`) walks a directory and `_extract_md_meta`
(`:398-425`) reads the first 3,072 bytes of each file with a hand-rolled regex to
recover `title`, `standard_id`, `domain`, `severity`, `status`, `phase`, `owner`
and `version`. The client then parses frontmatter *again*, with a second
hand-rolled parser (`docs_studio.js:334-348`).

Here, that work is already done and done better. `artifacts/doc_system/catalog/model.v1.json`
carries every entity with a validated shape (`docs/single_source/schemas/model.v1.schema.json`,
`schema_version` 3.0.0), a `source_path` on each one, a `status` normalised into a
closed vocabulary and a `status_declared` preserving what the author wrote.

Three consequences, each of which changes a design decision.

**Browsing, searching, filtering and metadata display read the model, not the
corpus.** One HTTP call at startup, no per-file parsing, no second frontmatter
parser, and the labels shown in the sidebar are the same labels every publish
target sees. This also removes a whole class of ArchPort bug: the client-side
parser at `docs_studio.js:334-348` matches only `^(\w[\w_]*):\s*(.+)$`, so
`derived_principles: [BSA-04]` in `APP-01` line 12 parses as the literal string
`"[BSA-04]"`, while the build's `_parse_frontmatter`
(`scripts/template_engine.py:27-52`) prefers PyYAML and gets a list. Two parsers,
two answers, and the browser's is wrong.

**Opening a file for edit reads from `source_path`, not from the model.**

The model does not carry document bodies and should not be extended to. What it
carries for a standard is `statement` (the joined prose of the
`## Standard Statement` section), `statement_items` (its individual bullets),
`statement_short` and `verification_summary` — see the `standard` definition at
`docs/single_source/schemas/model.v1.schema.json:102-168`. `APP-01` is 103 lines;
its `statement` is two of them. Everything else — Purpose, Applicability,
Verification & Evidence, References, the `{{include:}}` directives — exists only in
the file.

Recommendation: **read through `source_path`, do not extend the model.** Reasons,
in order of weight.

1. A `body` field would put the full text of ~130 documents inside
   `content_sha256` (`docs_studio_publish/fingerprint.py:154-156`) at a different
   granularity than the fields that are there now. Today a whitespace change in
   section 3 of a standard does not move the content digest, because the model
   holds the parsed requirement rather than the prose around it. Adding bodies
   would make every editorial touch a content change requiring governance
   approval. That is a gate firing for changes no reader of the *requirement* can
   see, which `fingerprint.py:53-58` explicitly rejects as the reason not to cover
   the pipeline definition. The same argument applies here.
2. It is a breaking schema change. `MODEL_SCHEMA_VERSION`
   (`docs_studio_publish/model.py:47`) is at 3.0.0 and the commentary at `:29-46`
   is clear that consumers bind to field names. Adding a large field for one
   consumer's convenience is the wrong trade.
3. The model is a build artifact and gitignored (`.gitignore:9`). An editor that
   could only open files present in the last build could not open a file it just
   created.

**The editor must speak the lifecycle vocabulary, which ArchPort has no concept
of.** ArchPort treats status as free text; `export_public_standards_catalog.py:65`
literally defaults it to `"Active"`. Here `status` is drawn from
`CANONICAL_STATUSES` (`docs_studio_publish/lifecycle.py:68-74`) —
Adopted, Proposed, Draft, Deferred, Retired — inherited `Active` and `Approved`
alias to `Proposed` (`:81-92`), and `Adopted` is reachable only by an author
writing it. Concretely, the editor:

* offers `status` as a closed list from `GovernancePolicy.statuses`, read from the
  `governance` section of `docs/single_source/doc_system_config.v1.json` via
  `GovernancePolicy.from_mapping` (`lifecycle.py:255-308`) rather than hardcoded;
* shows both the governed `status` and the authored `status_declared`, so an author
  looking at `APP-01` sees "Proposed (declared: Active)" and understands why 100
  standards that say `Active` are not adopted;
* treats setting `Adopted` as a distinct, gated act — see §6.3.

**And the quality gate can fail a build.** `evaluate_model_quality` errors cause
exit code 2 from the build, mapped to `EXIT_QUALITY_GATE` by
`scripts/verify.py:89-93`. An editor that can write content the gate refuses is an
editor that can break the pipeline for everyone. It must therefore run the same
checks at save time — §6.

---

## 4. Port versus rewrite, per component

Verdicts: **port** (lift the code, rebind paths), **adapt** (lift the algorithm,
rewrite against this repository's contracts), **rewrite** (design survives, code
does not), **drop**.

### 4.1 Server side

| Component | ArchPort location | Verdict | Why |
| --- | --- | --- | --- |
| `_resolve_docs_path` and root containment | `archport_studio_server.py:168-181` | **Port** | 14 lines, correct, and correctness here is security. It normalises separators, rejects absolute paths and anything containing `:` (which stops `C:\…` and, after slash-normalisation, UNC), resolves, then requires `==` or `is_relative_to` against an allowed root — so `..` and symlinks that escape are caught after resolution rather than by pattern-matching before it. Port it with its shape intact and its test coverage written here, not rewritten from memory. |
| The read/write scope split | `:145-166` | **Port** | `_READONLY_SCOPES` and the read-is-everything / write-is-everything-minus rule are the right shape. Rebind to the 17 surviving keys (§2.2). |
| `_MD_ONLY_SCOPES` | `:147-156` | **Adapt** | In ArchPort it filters listings only and is not applied to writes. Apply it to writes too: the EA foundation roots hold `.md` and nothing else, and an editor that can write `.json` into `DocsStudio/EAFoundations/Standards/` is an editor that can put a file there the build will never parse. |
| `GET /api/docs/files` | `:1539-1560` | **Rewrite** | Becomes a projection of `model.v1.json` (§3), not a directory walk. |
| `_extract_md_meta` | `:398-425` | **Drop** | Superseded by the model. Where a file must be parsed (a new file, or one created since the last build), call `_parse_frontmatter` from `scripts/template_engine.py:27-52` — the same parser the build uses — never a second implementation. |
| `GET /api/docs/file` | `:1562-1601` | **Adapt** | Keep the shape (`path`, `ext`, `content`, `editable`). Add `sha256` of the bytes returned, for the optimistic-concurrency check in §7.4. |
| `POST /api/docs/file` | `:1981-2000` | **Rewrite** | This is the whole point of the exercise. The ArchPort handler is 20 lines with an extension allowlist and no content validation, no atomic write, no size limit, no concurrency check and no backup. §6 specifies the replacement. |
| `GET /api/docs/chunks`, `POST /api/docs/chunks` | `:1609-1635`, `:2002-2082` | **Adapt, phase 4** | The chunk registry and directive system are genuinely useful and in active use here (`APP-01` line 20, `:101-103`). Port the registry read and the id/path validation; drop the usage-index scan that walks `DocsStudio/` and both single-source trees on every request. |
| `POST /api/docs/chunks/library/rebuild` | `:2084-2093` | **Drop as an endpoint** | It shells to `scripts/build_chunk_library.py`, which the audit §4.2 records was never carried over here. Rebuilding a catalog is a build step; if this repository wants one, it belongs in `scripts/build_single_source_doc_system.py`, not behind an HTTP POST. |
| `POST /api/docs/publish` | `:2095-2116` | **Drop** | It shells to the build script with a 300-second timeout and returns stdout. Here the entry point is `python scripts/verify.py`, one process, which the shell-usage rule makes the only sanctioned way to verify. A second, worse path that runs the build from a browser and swallows its exit code is exactly the parallel implementation the audit was written about. |
| `POST /api/docs/export`, `/export/domain` | `:2118-2121`, `_handle_docs_export` `:2142-2290`, `_handle_docs_domain_export` `:2292-2512` | **Drop** | ~370 lines that resolve templates then shell to pandoc with `--pdf-engine=weasyprint` (`:2255`). ADR 0001 in this repository rejected WeasyPrint. This repository's export path is pinned (`export_toolchain.v1.json`), renders diagrams, reports routes and is covered by `presentation_sha256`. An ad-hoc second exporter behind a button would produce documents that look approved and are not. |
| `POST /api/docs/publish/sharepoint` | `:2123-2124`, `_handle_sharepoint_publish` `:2514-2578` | **Drop** | Publishing to a tenant from a local unauthenticated web page is not a capability worth having. `docs-studio-publish publish --target …` exists and runs where the credential lives. |
| `TemplateEngine` | `ArchitectureMethod/scripts/template_engine.py`, 321 lines | **Already here** | This repository has its own copy at `scripts/template_engine.py`, imported by the build at `scripts/build_single_source_doc_system.py:62`. Use it; do not import ArchPort's. |
| The HTTP skeleton | `SimpleHTTPRequestHandler` + `ThreadingHTTPServer`, `:1364`, `main()` at `:2591-2606` | **Adapt** | stdlib is right — no new Python dependency. Change three things: drop `--host` (ArchPort's default is `127.0.0.1` but the flag exists at `:2593`), add the loopback token and Origin check, and add the branch guard. §7. |

### 4.2 Front end

| Component | ArchPort location | Verdict | Why |
| --- | --- | --- | --- |
| Root select and sidebar | `docs_studio.html:75-119`, `docs_studio.js:1930-1940` | **Rewrite** | 17 keys, not 29, and the list is served from the server's scope map rather than duplicated in HTML. ArchPort duplicating it in both places is why the sidebar and the server disagree about `ea_reference`. |
| File tree: grouping, collapsible headers, counts, severity and status chips | `docs_studio.js:1100-1208`, colour maps `:556-566`, `:983-1000` | **Rewrite** | Excellent design, ~110 lines of DOM assembly, and the data now comes from the model. Rewriting is cheaper than rebinding. Do carry across the two details that make it usable: per-group counts and the persisted collapse state. |
| Hover summary | `:1210-1228` | **Rewrite** | Replace ArchPort's summary with the one thing an author here actually needs at a glance: the adoption blockers for that entity, which `entity_adoption_gaps` (`docs_studio_publish/quality.py:582-618`) already returns per entity with `source_path` attached. |
| Search and severity/status filters, `localStorage` persistence | `:1500-1514`, `:145-156` | **Adapt** | The algorithm is a substring match across path, name, title, standard id, category, domain, severity and status — about 15 lines. Lift the field list, write it against model entities. Add a filter the model makes possible and ArchPort could not offer: "has adoption blockers". |
| Deep linking | `:219-310`, hashchange `:2150-2190` | **Adapt** | `#root=…&path=…`, `#root=…&standard=SEC-01` and bare `#SEC-01` are all worth having. `rankStandardPath` (`:272-286`), which prefers `EAFoundations/` over legacy copies, becomes unnecessary — there are no legacy copies here (§2.2) and the model's `source_path` is authoritative, so resolution is a dictionary lookup rather than a ranked search. This is a case where the model deletes code outright. |
| Unsaved-work guard | `openFile` `:1520-1523`, `beforeunload` `:2191-2196` | **Port** | Keep, and fix the gap the ArchPort code has: the root-change handler at `:1930-1940` confirms only the *chunk editor* is clean and calls `clearActiveDocumentView()` without checking `state.dirty`, so switching root silently discards an unsaved document. |
| Quill init, `marked`, `TurndownService`, two-way sync | `:2219-2242`, `:638-698` | **Drop** — see §5.4 | |
| Frontmatter parse and re-attach | `:334-348`, `:638-661` | **Rewrite** — see §5.1 | |
| Chunk directive expansion and re-collapse | `:416-488`, `:1011-1061` | **Adapt, phase 4** | The expand-for-display / collapse-on-save round trip is the right design and is needed here because `APP-01`'s H1 is `# {{chunk:ea.title.standard.app-01.v1}}` — an unexpanded document shows no title at all. Note the marker asymmetry in the ArchPort code: `expandChunkDirectivesForDisplay` (`:472-488`) emits `[CHUNK START: id]` with a space and `restoreChunkMarkersInHtml` (`:1046-1060`) emits it without, both matched by `CHUNK_BLOCK_RE`'s `\s*` (`:424`). It works; it is also the kind of thing to write once, deliberately, with a round-trip test. |
| `normalizeGovernanceReferencesMarkdown` | `:490-526` | **Drop** | See §5.4. It rewrites authored content on load and on save. |
| `stripRedundantMetaTable` | `:412-414` | **Drop** | Removes a `\| Field \| Value \|` table after the frontmatter. No document in this corpus has one; `APP-01` does not. Do not port a workaround for content that does not exist here. |
| Metadata card | `renderMetaCard` `:568-634` | **Rewrite as a form** | §5.1. This is the single highest-value change in the whole plan. |
| Client-side metadata guard | `validateMetadataForGuard` `:375-410`, blocking save at `:1566-1575` and publish at `:1583-1592` | **Rewrite server-side** | §6. Its field list — id, `version`, `status`, `owner`, `change_type`, `approval_status` — is also the wrong list for this repository: `change_type` and `approval_status` are not model fields here, and `evidence_types`, `verification_summary` and `severity`, which adoption does require, are absent from it. |
| Template creation | `promptCreateSpec` `:1859-1910`, `applyTemplateTokens` `:1850-1857`, `createFromTemplate` `:1912-1927`, six buttons `:2047-2138` | **Adapt, phase 4, two types not six** | Four of the six target `DocsStudio/enterprise_docs/**`, which does not exist here (§2.2), and two of those four have their markdown inline in the JS rather than in a template file (`:2109-2123`, `:2124-2138`). What survives is Pattern and Standard. The ~25-key token map at `:1882-1908` is a good checklist of what a new document needs; a rewrite should derive the required keys from the template's own `{{…}}` placeholders instead of hardcoding a parallel list that can fall out of step. |
| Export dropdown | `docs_studio.html:35-66`, `docs_studio.js:1626-1774` | **Drop** — §5.9 | |
| Publishing tab and SharePoint panel | `docs_studio.html:245-282`, `docs_studio.js:1581-1622`, `:1778-1818` | **Drop** — §5.10 | |
| Public-preview mode | `publicApiGetJson` `:717-739`, write refusal `:758-760`, catalog at `./data/public_standards_catalog.json` | **Drop** — §5.11 | |
| `docs_studio.css` | 1,327 lines | **Rewrite** | §2.1. |

---

## 5. The component decisions that carry weight

### 5.1 Frontmatter: from a display card to the primary editing surface

**The finding.** ArchPort's editor cannot change a frontmatter key. Verified by
reading, not inferred:

```638:661:C:\dev\architecture\ArchitectureMethod\ui\docs_studio.js
  function getSourceValueForSave() {
    const srcPanelActive = $("panelSource").classList.contains("is-active");
    const src = $("sourceEditor").value || "";
    if (srcPanelActive) {
      if (state.activeExt === ".md" || state.activeExt === ".txt") {
        const body = collapseDisplayedChunkBlocks(src);
        const merged = state.frontmatterRaw ? state.frontmatterRaw + body : body;
        return normalizeGovernanceReferencesMarkdown(merged);
      }
      ...
    }
    if (state.activeExt === ".md" || state.activeExt === ".txt") {
      const htmlWithMarkers = restoreChunkMarkersInHtml(getEditorHtml());
      const bodyMd = state.turndown.turndown(htmlWithMarkers);
      const mergedBody = collapseDisplayedChunkBlocks(bodyMd);
      const merged = state.frontmatterRaw ? state.frontmatterRaw + mergedBody : mergedBody;
      return normalizeGovernanceReferencesMarkdown(merged);
    }
```

Both branches prepend `state.frontmatterRaw`, which `setEditorFromSource` captured
on load (`:668-669`) and which nothing between load and save writes to. The source
textarea receives `sourceDisplay`, derived from `body` (`:671-677`) — the
frontmatter is not in it. So the frontmatter that gets written is byte-identical to
the frontmatter that was read, on every save, from either pane.

**Why that is disqualifying here.** `APP-01`'s frontmatter is lines 1-18 and
contains `status: Active`, `owner: EA`, `severity: HIGH`, `evidence_types: [None]`
and `verification_summary: "Presence check on systems.owner_org_id"`. Against
`_adoption_defects` (`docs_studio_publish/quality.py:426-502`) and the placeholder
list at `lifecycle.py:108-122`, `APP-01` carries at least two adoption blockers —
`adopted_placeholder_owner` (`EA` is on the list at `lifecycle.py:109-110`) and
`adopted_no_evidence_type` (`evidence_types` is `[None]`, filtered out at
`quality.py:475`). Fixing either is a frontmatter edit. The ported editor could not
make it.

**What to build instead.** A form over the entity's model fields, rendered from
the schema and the governance policy:

* `status` as a `<select>` over `GovernancePolicy.statuses`, showing
  `status_declared` alongside so the translation is visible;
* `owner_group` as free text, validated against
  `GovernancePolicy.is_placeholder_owner` (`lifecycle.py:237-239`) with the warning
  shown inline as you type, not on save;
* `severity`, `version`, `domain`, `togaf_domain`, `phase`, `is_key_control`;
* `evidence_types`, `required_fields`, `reference_ids`, `derived_principles` as
  list editors, with `derived_principles` and `reference_ids` offering completion
  from the model so `dangling_reference` (`quality.py:267-295`) becomes unreachable
  by typo;
* `verification_summary` as a textarea.

That is the whole adoption workflow, and it is roughly 250 lines of form code
against a JSON contract that already exists.

**One hard design constraint: edit frontmatter surgically, never
parse-and-re-emit.** PyYAML is a core dependency (`pyproject.toml:49`) and
`yaml.safe_dump` is right there, and using it would be a mistake.
`derived_principles: [BSA-04]` (flow style) round-trips through PyYAML to
`derived_principles:\n- BSA-04` (block style); quoted and unquoted strings
normalise; key order is not preserved unless forced. Changing one field would
rewrite eighteen lines. In a governance repository the diff *is* the audit trail,
and every reviewer of every change would be reading a diff that hides the one line
that matters among seventeen that do not. Replace the single `key: value` line in
place, and append a new key at the end of the block if it was absent. Cover it with
a round-trip test over the whole corpus: parse every one of the ~130 files, write
every field back with its current value, assert byte-identical output.

### 5.2 Path containment and write scope — port, do not improvise

Verbatim, because this is the security boundary:

```168:181:C:\dev\architecture\ArchitectureMethod\scripts\archport_studio_server.py
def _resolve_docs_path(repo_root: Path, rel_path: str, *, for_write: bool = False) -> Path | None:
    raw = str(rel_path or "").strip().replace("\\", "/")
    if not raw or raw.startswith("/") or ":" in raw:
        return None
    cand = (repo_root / raw).resolve()
    roots = _docs_allowed_write_roots(repo_root) if for_write else _docs_allowed_read_roots(repo_root)
    for root in roots:
        try:
            root_resolved = root.resolve()
            if cand == root_resolved or cand.is_relative_to(root_resolved):
                return cand
        except Exception:
            continue
    return None
```

It resolves first and checks containment second, which is the correct order and the
one hand-written path validators usually get wrong. Port it, add three things:
apply `_MD_ONLY_SCOPES` to writes as well as listings (§4.1), cap the request body
size (ArchPort has no limit at all), and add tests for the cases the audit could
only reason about — `..` escaping, `C:\`, `//server/share`, a symlink inside a write
root pointing outside it, and a path that resolves *onto* a root directory rather
than under it.

### 5.3 Entity parsing must move into the library — this is phase 0

The editor needs to answer "if I save this text, what will the model say about it?"
That requires the build's parsing, which today lives in a script:
`parse_individual_standards` (`scripts/build_single_source_doc_system.py:259-307`),
`parse_individual_principles` (`:158-186`), `parse_patterns` (`:189-256`), and the
section extractors `_section_body`, `_extract_section` and `_extract_section_items`
(`:318-355`). These are module-level functions in a 2,000-line script that also
owns global state, writes to `sys.path` and exits by raising — `scripts/verify.py:487-492`
records exactly why it has to be run as a subprocess.

Move them into `docs_studio_publish/parsing.py`, have the build import them, and
have the editor import them. No behaviour change; a test asserting the built model
is byte-identical before and after (modulo `generated_at`) is the whole verification.

This is unglamorous and it is the load-bearing prerequisite. Without it, the editor
gets a second implementation of the parse, and a second implementation will
eventually disagree with the build — which is the failure mode the audit's §5.2
identified as the second-order cause of nine stale catalog copies.

### 5.4 The WYSIWYG pipeline: recommend against, with reasons

**Recommendation: drop Quill and Turndown. Keep `marked`, for preview only.**

1. **It cannot edit the fields that matter** (§5.1), so the expensive component
   delivers the least valuable capability.
2. **The round trip is lossy in a corpus that has tables.** Quill is initialised
   with a toolbar of headers, bold/italic, lists, blockquote, code block, link and
   clean (`docs_studio.js:2219-2231`); Turndown is initialised with
   `{ headingStyle: "atx" }` and no custom rules (`:2232`). Table is not a Quill
   format. `marked` renders a markdown table to `<table>`, and
   `clipboard.dangerouslyPasteHTML` drops what it has no format for. The strongest
   evidence that this is real is that ArchPort built a workaround for it:
   `normalizeGovernanceReferencesMarkdown` (`:490-526`) converts the
   `| Reference ID | Framework | Description |` table to bullets *before* the
   content reaches Quill, and runs again on save. That is authored content being
   rewritten by the editor. This corpus has tables — `APP-01:87-89` is a
   `| Principle | Domain | Statement |` table, and every principle file carries six
   table lines — and only one of them is the table ArchPort's workaround knows
   about.
3. **Bullet structure is model-significant here in a way it was not in ArchPort.**
   `statement_items` (`build_single_source_doc_system.py:344-355`) is the authored
   bullet list under `## Standard Statement`, and the schema says one item maps to
   one control row downstream (`model.v1.schema.json:141-145`). `APP-01` has two.
   `_BULLET_PREFIX_RE` (`:311`) accepts `-`, `*`, `+` and `1.`/`1)`, so Turndown's
   default `*` marker is tolerated — but it also accepts leading whitespace, so a
   nested list flattens into extra top-level items, and an item Quill turns into a
   paragraph disappears from the list entirely. A WYSIWYG pane that can silently
   change how many control rows a standard produces is a WYSIWYG pane worth not
   having.
4. **Removing it removes two of three vendored libraries** (§7.5), which matters
   because every vendored file is a supply-chain item to record, hash and re-check.

What replaces it: a plain `<textarea>` for the body with a `marked`-rendered
preview beside it. Authors of this corpus are writing structured markdown with
frontmatter and `{{chunk:}}` directives; a rich-text pane over that is a mismatch
regardless of the round-trip risk.

### 5.5 Search, filters and deep links — adapt, and let the model delete code

Covered in §4.2. The point worth repeating: `rankStandardPath`
(`docs_studio.js:272-286`) exists to disambiguate between `EAFoundations/` and
legacy copies of the same standard. There are no legacy copies here, and `source_path`
is authoritative, so ~15 lines of ranking heuristic become a dictionary lookup.

### 5.6 The chunk system — adapt in phase 4, and it is genuinely needed

Not optional polish. `APP-01` line 20 is `# {{chunk:ea.title.standard.app-01.v1}}`
and lines 101-103 are two `{{include:}}` directives; the corpus has 155 markdown
files under `docs/single_source/` of which most are chunks. Without expansion, the
editor shows a document whose title is a directive. Two implications:

* even phase 1 (read-only) should expand directives for *display*, which it can do
  cheaply through `scripts/template_engine.py` server-side rather than the
  client-side registry fetching ArchPort does (`docs_studio.js:430-470`);
* the quality gate already refuses unresolved markers as errors
  (`_check_unresolved_markers`, `quality.py:246-264`), which gives the save-time
  validation a precise rule: a save whose text contains `{{chunk:…}}` naming a
  chunk not in the registry is refused, because the next build would fail.

### 5.7 Template-driven creation — adapt in phase 4, two document types

Covered in §4.2. One addition: creation is the one moment when a document's
frontmatter is written from scratch, which makes it the natural place to get
`status: Draft` and a real `owner_group` right from the start. Every new document
this repository creates should be born valid, so that the ~130 inherited entities
are the only ones that ever carry adoption blockers.

### 5.8 The metadata guard — becomes §6

### 5.9 The export dropdown — drop

`runExport` (`docs_studio.js:1626-1774`) plus `_handle_docs_export`
(`archport_studio_server.py:2142-2290`) and `_handle_docs_domain_export`
(`:2292-2512`) are ~520 lines that shell to pandoc with, for PDF,
`--pdf-engine=weasyprint` (`:2255`). This repository pins pandoc 3.9.0.2 and
pagedjs-cli 0.4.3 (`docs/single_source/export_templates/export_toolchain.v1.json`),
covers those pins with `presentation_sha256`, renders mermaid diagrams into the
output, reports export routes and refuses with exit code 4 when the pinned engine
did not render — and ADR 0001 rejected WeasyPrint specifically. A second exporter
would produce a branded-looking document with none of that, from a browser, on
demand. `python scripts/verify.py` and `docs-studio-publish build` are the export
path.

### 5.10 The publishing and SharePoint tabs — drop

`runPublish` (`docs_studio.js:1581-1622`) POSTs to an endpoint that shells to the
build script with a 300-second timeout (`_run_docs_publish`,
`archport_studio_server.py:468-482`) and returns its stdout to a `<pre>`.
`runSharePointPublish` (`:1778-1818`) triggers a tenant upload from an
unauthenticated local page. Both are worse than the CLI they wrap, and the
SharePoint one moves a credentialled operation to the least controlled place in the
system. Note also that neither ArchPort subprocess call suppresses the console
window — no `creationflags`, no `startupinfo` anywhere in that file — which is a
direct violation of this repository's `run_hidden` rule
(`docs_studio_publish/process.py`) and, per the shell-usage rule, of the thing the
user has repeatedly complained about.

### 5.11 Public-preview mode — drop

`publicApiGetJson` (`docs_studio.js:717-739`) services `/api/docs/*` from
`./data/public_standards_catalog.json` and `apiPostJson` refuses writes
(`:758-760`). Its generator, `export_public_standards_catalog.py`, was not carried
over (audit §4.2) and its output in ArchPort is stale — 97 standards against a real
100, with the retired GOV-07 filename. This repository's answer to "show a reader
the catalog with no credentials" is the `site` target
(`docs_studio_publish/targets/site.py`), which works with scripting disabled and
carries a per-status reader notice. Two credential-free readers is one too many.

---

## 6. Closing ArchPort's validation hole

### 6.1 The hole

```1992:1994:C:\dev\architecture\ArchitectureMethod\scripts\archport_studio_server.py
            # Restrict editable extensions for safety.
            if p.suffix.lower() not in (".md", ".html", ".json", ".csv", ".txt"):
                return self._send_json(400, {"ok": False, "error": "unsupported_extension", "path": rel})
```

That, plus `_resolve_docs_path`, is the entirety of server-side validation on
`POST /api/docs/file` (`:1981-2000`). The governance guard is in the browser
(`ui/docs_studio.js:375-410`) and a direct POST bypasses it. The handler is also
aliased from PUT (`:2586-2587`), performs a non-atomic `write_text` with no backup,
no lock, no mtime or hash check and no size limit, and creates parent directories on
demand — so a typo in a path silently creates a new tree.

### 6.2 What runs on a single-entity write

`evaluate_model_quality` (`docs_studio_publish/quality.py:156-180`) takes a whole
model, and three of its eight checks are inherently model-level: `duplicate_id`
(`:183-212`), `dangling_reference` (`:267-295`) and `count_mismatch` (`:298-316`).
A single-file save cannot answer those from the file alone. So:

1. Parse the submitted text with `docs_studio_publish/parsing.py` (phase 0, §5.3)
   into one entity dict.
2. Load the current `model.v1.json` and **substitute** the entity in place, matched
   on `source_path`. This is an overlay, held in memory, never written.
3. Run `evaluate_model_quality` on the overlay, then filter `report.findings` to
   `entity_id == this entity`. Filtering the returned list needs no change to
   `quality.py`, which is the point — the editor and the build must run the same
   function, not two functions that agree today.
4. `count_mismatch` is skipped by construction: `counts` is written by the build and
   an overlay does not change collection lengths.
5. If `model.v1.json` is absent — it is gitignored (`.gitignore:9`), so on a fresh
   clone it is — degrade to entity-local checks only and **say so in the response**,
   with a named reason the UI displays. Never validate less than advertised
   silently; that is the failure mode `scripts/verify.py:19-23` was written to
   avoid.

### 6.3 Three verdicts, not two

The tension the plan has to resolve: a draft that is not yet valid must remain
saveable, or authoring is impossible; and a write that would fail the build must not
be silently accepted. Resolve it by noticing that those describe *different* writes.

**Refuse, nothing written (HTTP 400).** Not "unfinished" but "corrupt or
build-breaking", and never a legitimate intermediate state:

* path outside the write scope, or an extension the scope does not allow (§5.2);
* frontmatter that does not parse;
* an id in the frontmatter that disagrees with the id of the entity being edited,
  or that already belongs to a different `source_path` in the overlay
  (`duplicate_id` — two standards with the same id fail the build for everyone);
* a `dangling_reference` in `derived_principles` or `reference_ids`;
* a `status` value outside `GovernancePolicy.statuses` — an unrecognised status
  falls back to the default (`lifecycle.py:230`), so accepting it would silently
  discard what the author wrote;
* an unresolved `{{chunk:}}` or `{{include:}}` directive naming something absent
  from the registry (`_check_unresolved_markers`, `quality.py:246-264`);
* a request body over a fixed size cap;
* a file whose on-disk sha256 no longer matches the one the client loaded (§7.4).

**Save, with warnings returned (HTTP 200 and a `findings` array).** Everything that
means "not finished yet": empty statement, no evidence type, no owner group, no
verification summary, no severity, placeholder text, no supporting pattern. These
are `quality.py`'s warning tier (`_check_control_readiness`, `:319-361`;
`_check_status_declarations`, `:364-423`) plus, for a non-adopted entity, its
`_adoption_defects` reported advisorily. The file is written and the response is the
author's work list — the same list `adoption_summary` (`:521-579`) produces for the
build log, at the moment they can act on it.

Note that this tier is *most* of the findings for this corpus. `APP-01` alone would
save with at least `adopted_placeholder_owner`, `adopted_no_evidence_type`,
`no_supporting_pattern` and `status_translated`. A gate that refused it would refuse
almost every file in the repository, which is precisely why `quality.py:12-27`
splits the tiers by lifecycle status in the first place. The editor must inherit
that asymmetry rather than invent a stricter one.

**Refuse the assertion, not the save (HTTP 409, and offer the alternative).** A
write that sets `status` to the adopted status while `_adoption_defects`
(`quality.py:426-502`) returns anything at all. This is the one write that is an
organization's assertion rather than a draft, and it is the one write the build turns
into an error: `_check_adopted_content` (`:505-519`) promotes exactly those defects
to `SEVERITY_ERROR` when and only when the entity is adopted, and errors exit 2.
Refusing it in the editor is the same verdict arriving earlier, from the same
function. The response lists the blockers and the client offers "save as Proposed
instead", so the author's text is never lost.

**The invariant that falls out, and which should be a test:** the editor can write
content that produces *warnings*, and cannot write content that produces *errors*.
Build failures caused by an editor save become impossible by construction, without
the editor ever holding a stricter rule than the gate.

### 6.4 Write mechanics

Beyond validation, and all absent from ArchPort's handler: write to a temp file in
the same directory and `os.replace` onto the target; preserve the file's existing
line endings rather than writing whatever the JSON payload carried; refuse to
create files outside the two paths that legitimately create them (template creation
and chunk creation, phase 4) so that a path typo cannot mint a new tree; cap body
size; and return the new sha256 so the client's optimistic-concurrency token stays
current.

---

## 7. How this runs at the organization

### 7.1 Shape: a CLI subcommand, local, single user

**Recommendation: `docs-studio-publish author` (or `python scripts/author.py`),
binding `127.0.0.1` only, one user, launched from the repository it edits.**

Not a shared internal service. A shared service needs authentication against a
directory, authorisation, audit logging, TLS, a deployment, patching and an owner —
and it would be a *second* place where governance content can change, competing
with git. The review flow here is a pull request with a fingerprint-bound approval;
an editor is a convenience in front of a working tree, not a system of record.

Consequences for the CLI: it is a subcommand rather than a separate script so that
`_build_parser` (`docs_studio_publish/cli.py:74-154`) stays the one place the tool's
verbs are declared. It should refuse to run when the current directory is not the
repository root, since every path it resolves is repository-relative
(ArchPort infers the root from `__file__` and `os.chdir`s to it,
`archport_studio_server.py:2597-2598`, which is fine for a script and wrong for an
installed console entry point).

### 7.2 Authentication: none, and unreachable instead

ArchPort has no authentication of any kind on any endpoint — no session, no CSRF
token, no `Origin` check — and exposes `--host` (`:2593`), so one flag makes a
write-capable, unauthenticated file API reachable from the network.

Adding real authentication here would be theatre: there is no directory this
process can query, and `docs_studio_publish/approval.py:10-14` already argues that
building an authorisation check this process cannot actually perform is worse than
declining to. So:

* **no `--host` flag.** Bind `127.0.0.1` unconditionally. If someone needs it
  elsewhere they can read this document and change the code, which is the review
  step that a flag removes.
* **a per-run token.** Generate a random token at startup, print it in the launch
  URL, require it on every request. This is not authentication; it stops other
  local processes and other browser tabs from reaching the API, which on a shared
  or malware-touched workstation is the realistic threat to a write-capable
  loopback service.
* **an `Origin` check.** Reject any request whose `Origin` header is present and
  not `http://127.0.0.1:<port>`, which closes DNS-rebinding.
* **no directory listing, and a static-asset allowlist**, as ArchPort already does
  (`:1361`, `:1369-1372`).

### 7.3 Coexistence with the git-based review flow

Every save is a working-tree change that still needs a commit, a pull request, the
quality gate, the fingerprint comparison and the approval. The editor must not
pretend otherwise and must not touch git state.

* **Refuse to start on a protected branch** — `main`, `master`, `release/*` by
  default, configurable, overridable with an explicit `--allow-branch`. Cheap, and
  it prevents the most likely accident.
* **Do not refuse on a dirty tree.** A dirty tree is the normal state of authoring,
  and the tool's own first save creates one — a dirty-tree refusal would make it
  unusable after one use. Instead show the current branch and the count of modified
  files in the UI header, so the author always knows what state they are adding to.
* **Never run a git command that writes.** No auto-commit, no auto-stage, no
  branch creation. Read-only `git` invocations for the branch name and dirty count,
  through `run_hidden` (`docs_studio_publish/process.py`), so no console window
  appears.
* **Say what happens next.** After a save, the UI should state plainly that the
  change is in the working tree and lists the two commands that follow — the
  verification cycle and the commit. The editor is one step in a flow, and a tool
  that ends with a green tick invites the author to believe it is finished.

### 7.4 Concurrency, including with other agents

This tree is edited by IDEs and by agents concurrently — the git status at the time
of writing shows ~95 modified files from another agent's work. ArchPort's handler
would silently overwrite any of them. So `GET /api/docs/file` returns the sha256 of
the bytes it served, `POST` carries it back as `expected_sha256`, and a mismatch is
HTTP 409 with a diff-friendly error rather than a write.

### 7.5 Prerequisites, and why the libraries must be vendored

**Python.** 3.11+ (`pyproject.toml:28`). No new dependency: stdlib `http.server`,
plus PyYAML and the `docs_studio_publish` package, all already required.

**Node/npm.** None at runtime. The repository's npm surface is diagram rendering
only — `@mermaid-js/mermaid-cli` and `puppeteer` as `devDependencies`
(`package.json:33-36`) — and the editor must not add to it.

**Quill, marked, Turndown: vendored, and not through `package.json`.** Three
findings, each of which independently rules out an option.

1. **CDN is out.** ArchPort loads all three from `unpkg.com`
   (`ui/docs_studio.html:375-377`) and its stylesheet from `unpkg.com` plus Google
   Fonts (`:11-16`, `:18`). This repository already removed a Google Fonts
   `@import` for exactly this reason: it "made every view of a governance document
   library in the organization's tenant an outbound call to a third party from an
   internal compliance surface — and one that many corporate content-security
   policies block" (`scripts/build_single_source_doc_system.py:1609-1612`, guarded
   by `scripts/testing/approval/test_render_reproducibility.py:241-245`). A CDN
   fetch in an authoring surface is the same finding with a worse blast radius,
   because it would also make the tool stop working offline.
2. **Root `package.json` is out, and this is the non-obvious one.** `package.json`
   and `package-lock.json` are both in `DEFAULT_PRESENTATION_PATHS`
   (`docs_studio_publish/fingerprint.py:113-114`), so editing either moves
   `presentation_sha256` and requires governance approval of published document
   appearance. That is correct for mermaid-cli, which draws figures in published
   PDFs. It would be actively harmful for an editor library, which cannot affect a
   published document at all: every patch bump would demand a governance approval
   for a change no reader can see, which `fingerprint.py:53-58` names as the reason
   the pipeline definition is deliberately *not* covered. The same reasoning
   applies. `scripts/testing/tooling/test_node_toolchain.py` already asserts that
   pagedjs-cli stays absent from `package.json`; add the mirror assertion for
   editor libraries.
3. **So: vendor the files.** Check them in under the editor's own static tree with
   a `VENDOR.md` recording, per file, the version, the upstream URL, the licence
   and the sha256, and a test asserting the recorded hashes match the files on
   disk. Add a test asserting no served HTML or JS contains an `http://` or
   `https://` asset reference, which encodes finding 1 as a check rather than a
   note.

Dropping Quill and Turndown (§5.4) takes this from three vendored libraries to
one — `marked`, MIT, a single file — which is the strongest practical argument for
that decision.

---

## 8. Fingerprint and approval interaction

Read `docs_studio_publish/fingerprint.py` in full. **Nothing about an editor breaks
the approval binding.** The reasoning, and the two places care is needed:

**Saving changes content, which is what the gate is for.** An editor save changes
source markdown; the next build re-derives `model.v1.json`; `content_fingerprint`
(`:154-156`) hashes the model minus `generated_at` (`:95`, `:139-151`); the digest
moves; approval is required with reason `REASON_CONTENT_CHANGED`
(`docs_studio_publish/approval.py:74`). That is the designed behaviour, arrived at
by a new route. The editor writes no build artifact, so `render_sha256` moves only
as a consequence of content.

**`DEFAULT_GOVERNANCE_PREFIXES` already covers the paths the editor writes.**
`approval.py:62-69` lists `DocsStudio/EAFoundations/{Principles,Standards,Patterns}/`,
so a save also trips `REASON_GOVERNED_PATHS_CHANGED` independently of the
fingerprint. No change needed.

**Care point one: the editor must never be able to write a presentation path.**
`DEFAULT_PRESENTATION_PATHS` (`:101-115`) covers `export.css`,
`export_template.html`, `export_toolchain.v1.json`, `reference.docx`,
`package.json` and `package-lock.json`. None of the six is under a write root
(§2.2 keeps `single_source_export_templates` read-only, and the two root files are
not under any mapped directory), so the containment logic already refuses them —
but this is a property to assert in a test rather than to leave as a consequence of
a mapping someone might extend.

**Care point two: the editor's own code must stay off that list.** If editor
sources or vendored assets were ever added to `DEFAULT_PRESENTATION_PATHS`, every
editor bugfix would demand governance approval. §7.5 finding 2 is the same point
arriving from the npm side.

**A behaviour worth stating so nobody "fixes" it.** Editing a chunk under
`docs/single_source/chunks/` changes the rendered text of every document that
includes it while touching no governed path. `content_sha256` and `render_sha256`
catch it — that is the stated purpose of an output-driven fingerprint
(`fingerprint.py:3-7`) — but a path-based reading would not. This is the
fingerprint working as designed, not a gap.

---

## 9. Phasing

The single verification entry point is `python scripts/verify.py`. Its `tests`
phase runs `pytest scripts/testing` in-process (`scripts/verify.py:392-427`), so
**every phase below plugs in by adding tests under `scripts/testing/authoring/`,
and no phase adds a phase to `verify.py`.** That is deliberate: a verification
phase that starts an HTTP server is a phase that can hang, and the shell-usage rule
makes one invocation the whole cycle. Where a phase needs the server exercised, the
tests drive the handler functions directly with a fake request rather than binding a
socket.

### Phase 0 — move entity parsing into the library (2–3 days)

**Lands.** `docs_studio_publish/parsing.py` holding `parse_individual_standards`,
`parse_individual_principles`, `parse_patterns`, `_section_body`,
`_extract_section` and `_extract_section_items`, moved from
`scripts/build_single_source_doc_system.py:158-355`. The build imports them.

**Enables.** Everything. The editor and the build must parse identically (§5.3).

**Depends on.** Nothing.

**Verified by.** A test asserting the built `model.v1.json` is unchanged except
`generated_at`, plus the existing suite. `python scripts/verify.py` end to end,
since the build phase exercises the moved code on the real corpus.

**Reviewable in one sitting?** Yes — a pure move with a byte-equality test.

### Phase 1 — read and browse from the model, no writes (3–5 days)

**Lands.** `docs-studio-publish author`: loopback server, token, Origin check,
branch guard, static allowlist, no write endpoint at all. `GET /api/model` serving
a projection of `model.v1.json`; `GET /api/file` serving one file by `source_path`
with its sha256 and with `{{chunk:}}` directives expanded for display via
`scripts/template_engine.py`. Front end: sidebar over the 17 roots, grouped tree
with counts and severity/status chips, search, severity/status/has-blockers
filters, deep links, a read-only metadata panel showing `status` and
`status_declared`, a rendered markdown preview (vendored `marked`), and the
per-entity adoption blockers from `entity_adoption_gaps`
(`docs_studio_publish/quality.py:582-618`).

**Enables.** The thing an author most needs and cannot get today: seeing the
corpus, the adoption position and one document's text in one place. It is also the
whole of the audit's §7 item 1 recommendation — the adoption-blockers table — as a
surface rather than a terminal dump.

**Depends on.** Phase 0 only for chunk expansion; could ship without it.

**Verified by.** Tests for the model projection, the containment logic (§5.2 case
list), the token and Origin checks, the vendored-asset hashes, and the
no-external-URL assertion — all under `scripts/testing/authoring/`, all picked up
by the `tests` phase.

**Reviewable in one sitting?** Yes, and this is the slice designed to be. No write
path anywhere, so the review is about correctness of display and of the read
boundary, and the worst possible bug is a wrong label.

### Phase 2 — validating writes, frontmatter first (4–6 days)

**Lands.** `POST /api/file` with the three-verdict validation of §6, surgical
frontmatter editing (§5.1), atomic write with `expected_sha256` (§6.4, §7.4), and
the metadata form. Body text is not editable yet.

**Enables.** The adoption workflow end to end: set a real `owner_group`, declare
`evidence_types`, write a `verification_summary`, set `severity`, then move `status`
to `Adopted` and have the request refused with a precise list if it is not ready.
This is the phase that closes ArchPort's server-side hole (§6.1) and the phase that
justifies the project.

**Depends on.** Phases 0 and 1.

**Verified by.** The invariant test of §6.3 — for every entity in the corpus, the
findings the write path reports equal the findings `evaluate_model_quality` reports
for that entity on the overlay; and no accepted write produces an error-severity
finding. Plus the frontmatter round-trip test of §5.1 over all ~130 files, the
concurrency test, and an atomic-write test. Then `python scripts/verify.py`, whose
build phase is the real proof: a tree the editor wrote must still build and still
pass the gate.

### Phase 3 — body editing, plain markdown (3–5 days, optional)

**Lands.** A `<textarea>` for the body with live `marked` preview, chunk directives
expanded for display and re-collapsed on save, and the `statement_items` guard: the
save response reports how many items the `## Standard Statement` section will
produce and warns when the count changes, because that number is control rows
downstream (`model.v1.schema.json:141-145`).

**Enables.** Editing requirement text without leaving the tool.

**Depends on.** Phase 2.

**Verified by.** A round-trip test asserting that loading and saving every document
unchanged produces byte-identical files — the test ArchPort's
`normalizeGovernanceReferencesMarkdown` (`docs_studio.js:490-526`) could never have
passed, and the reason for the §5.4 decision.

**Honest position.** Optional. An IDE is already good at editing markdown bodies,
and this phase's value is not having to switch windows.

### Phase 4 — chunks and templates (5–8 days, deferred)

**Lands.** Chunk search and insertion, chunk creation with registry update,
template-driven creation for Pattern and Standard (two types, not six — §4.2).

**Enables.** Content reuse and correct-by-construction new documents.

**Depends on.** Phase 3 for insertion at a cursor.

**Verified by.** Registry round-trip tests, a directive-expansion round-trip test,
and a test that a document created from a template passes the quality gate on
creation.

**Honest position.** Real capability, weakest ratio of value to surface, and the
part most likely to be built and then not used. Decide it after phase 2 has been
lived with, not before.

---

## 10. Effort and risk

### 10.1 Effort

| Phase | Days | Cumulative |
| --- | --- | --- |
| 0 — parsing into the library | 2–3 | 2–3 |
| 1 — read-only browse from the model | 3–5 | 5–8 |
| 2 — validating writes, metadata form | 4–6 | 9–14 |
| 3 — body editing (optional) | 3–5 | 12–19 |
| 4 — chunks and templates (deferred) | 5–8 | 17–27 |

For comparison: a faithful port of `ui/docs_studio.*` plus the `/api/docs/*`
handlers — roughly 2,650 lines of JavaScript, 1,327 of CSS and 1,050–1,150 of
Python — is **25–40 days** to get working and correct here, most of it spent
rebinding the 29 roots and the directory assumptions, and it ends with the
maintenance liability described below. These are one-developer estimates with no
allowance for review cycles.

### 10.2 Risks, and what reduces each

| Risk | Severity | Mitigation |
| --- | --- | --- |
| A large single-file front end becomes unmaintainable for a one-person team | High | Do not port it. The recommended scope is a few hundred lines of form and tree code against a JSON contract, with the business logic in Python where the tests are. |
| WYSIWYG round-trip silently mutates authored content or changes `statement_items` count | High | Drop Quill and Turndown (§5.4). Phase 3's round-trip test makes any remaining mutation a test failure. |
| The editor's parse drifts from the build's parse, and the two disagree | High | Phase 0. One implementation, imported by both. This is the failure that produced nine stale catalog copies (audit §5.2). |
| The editor's validation drifts from the quality gate | High | §6.2 step 3: call `evaluate_model_quality` and filter, never reimplement. §6.3's invariant test. |
| Frontmatter rewriting produces unreviewable diffs | Medium | Surgical line edits, never parse-and-re-emit (§5.1), with a corpus-wide round-trip test. |
| An unauthenticated write-capable HTTP service is reachable | Medium | No `--host`, loopback bind, per-run token, Origin check (§7.2). |
| Concurrent edits with an IDE or another agent lose work | Medium | `expected_sha256` and HTTP 409 (§7.4). Non-trivial today: ~95 files are modified in this tree right now by another agent. |
| Vendored JavaScript becomes a stale supply-chain item nobody re-checks | Medium | One library, `VENDOR.md` with hashes, a test that the hashes match, a test that no external URL is referenced (§7.5). |
| Adding editor dependencies to `package.json` makes every bump a governance approval | Medium | §7.5 finding 2, with a mirror of the existing `test_node_toolchain.py` assertion. |
| The corpus still exists in two repositories, and an editor here deepens the divergence | Medium | Not solvable by this plan. Audit §7 item 10 is a prerequisite for the editor being a good idea rather than a second divergence engine. |
| The tool is built and not used | Medium | The phasing is the mitigation: phase 1 is small enough to abandon, and phases 0 and 2's validation is valuable without a browser (§11). |
| A save breaks the build for everyone | Low, by construction | §6.3's invariant: warnings can be written, errors cannot. |

### 10.3 What this does not fix

The editor does not resolve the GOV-07 divergence (audit §7 item 8), does not
decide where the corpus lives (item 10), does not regenerate the stale hub
snapshots (item 3), and does not replace `serve_demo.py`'s deletion (item 1). It is
orthogonal to all four, and none of them should wait for it.

### 10.4 The strongest case for not doing this at all

Stated as strongly as it deserves, because the user has been badly served by
agents that only argued for more building.

**The read half of the value already exists.** `docs-studio-publish quality
--adoption-report` (`docs_studio_publish/cli.py:139-147`, handled at `:581-582`)
already returns, for every entity in every collection, its status, its owner, the
`source_path` of the file that carries it, and the coded reasons it cannot be
adopted — and `render_entity_adoption_gaps` (`quality.py:621-662`) already formats
that for a terminal. Phase 1 of this plan is largely that data with a stylesheet.

**The write half is a text edit.** Once the report has told an author that `APP-01`
needs a real owner and an evidence type and pointed at
`DocsStudio/EAFoundations/Standards/application/APP-01_….v1.md`, the remaining work
is changing two lines of YAML in a file they already have open. Against that: an
HTTP server, a front end, a vendored third-party library, a second frontmatter
handler, and a permanent surface to maintain — to save perhaps a minute per
standard, on ~130 standards, mostly once.

**And the expensive part of what would be ported cannot help.** The WYSIWYG pane,
which is the bulk of ArchPort's 2,269 lines, cannot edit a single field the
adoption decision needs (§5.1).

**The rebuttal, and why I still recommend phases 0–2.** The argument above is an
argument against the *server and the front end*, and I accept it as far as it goes.
It is not an argument against phase 0 or against the validation in phase 2, both of
which are worth building with no browser attached: phase 0 removes a duplicate-parse
risk that has already cost this project once, and the validation makes a single-file
edit checkable in a second instead of by a full build. Those two are the fallback in
§11, and they are also the majority of phases 0–2's cost. Given that, the marginal
cost of putting a loopback UI on top — phase 1's 3–5 days — is small, and it buys
the one thing a terminal report genuinely cannot: seeing the corpus and one
document's text at the same time while deciding.

If that marginal case does not persuade the reader, take §11 and stop. It is a
legitimate outcome and it is not a failure.

---

## 11. The smaller subset, if the extraction is rejected

No server, no front end, no vendored JavaScript. Two CLI verbs and a hook.
**2–4 days.**

1. **Phase 0 unchanged** — entity parsing into `docs_studio_publish/parsing.py`.
   Worth doing on its own merits.
2. **`docs-studio-publish set-metadata --file … --set owner_group="…" --set
   evidence_types=…`** — surgical frontmatter editing (§5.1) with the full §6.3
   validation. Refuses the same writes the editor would refuse, warns the same way,
   prints the same findings.
3. **`docs-studio-publish adopt --file …`** — sets `status` to the adopted status,
   refusing with the blocker list if `_adoption_defects` returns anything
   (`quality.py:426-502`). One command for the one act the whole lifecycle
   vocabulary exists to govern.
4. **A pre-commit hook** running the entity-local checks over staged files under
   `DocsStudio/EAFoundations/`, so a content error is caught in a second at commit
   time instead of at exit code 2 in CI.

What this gives up: browsing, search, deep links, the rendered preview, seeing the
corpus and a document together, chunk insertion and template creation. What it
keeps: **the entire adoption workflow, the server-side validation that closes
ArchPort's hole, and the single-parse guarantee** — which is most of the value, at
roughly a fifth of the cost, with no new HTTP surface and nothing vendored.

If any part of this plan is built, this is the part that should be built first,
because phases 0 and 2 contain it. Phase 1 is then a decision that can be taken
later with the benefit of having used it.

---

## 12. Open questions

Things that could not be determined from reading, listed rather than inferred.

1. **Exactly what Quill's clipboard does to a markdown table in this corpus.** §5.4
   argues it is lossy from the toolbar and format configuration
   (`docs_studio.js:2219-2232`) and from the existence of ArchPort's own
   table-to-bullets workaround (`:490-526`). The loss was **not measured**. The
   experiment is cheap — load `APP-01`, whose table is at lines 87-89, into the
   ArchPort editor and save it — and it is worth running before anyone re-opens the
   WYSIWYG decision. Note the recommendation does not depend on the answer: §5.1 is
   sufficient on its own.
2. **What `expandChunkDirectivesForDisplay` (`docs_studio.js:472-488`) does to a
   directive inside a heading.** `APP-01` line 20 is `# {{chunk:…}}`, and the
   expansion inserts `[CHUNK START: id]` / `[CHUNK END]` markers that look
   block-level. Whether the round trip through a heading is clean was not
   established. It is a required test for phase 4 either way.
3. **Whether `docs/single_source/chunks/registry/chunk_registry.v1.json` exists in
   this repository.** ArchPort's client reads it at `docs_studio.js:430-445`. The
   chunk corpus is here (155 markdown files under `docs/single_source/`), and the
   audit §4.2 records that `build_chunk_library.py` was not carried over. Whether
   the registry file itself came across was not checked, and phase 4 depends on it.
4. **Whether `supported_by_patterns` in standard frontmatter is read anywhere.**
   `APP-01` line 17 declares `supported_by_patterns: "TBD"`, and
   `parse_individual_standards` (`build_single_source_doc_system.py:284-306`) does
   not appear to read it, while the model and the quality gate use
   `supported_by_pattern_ids` (`quality.py:351`). If the frontmatter key is dead,
   every standard carries an unread field and `no_supporting_pattern` fires for all
   100. This is a content-pipeline question rather than an editor question, but the
   metadata form has to decide whether to offer the field.
5. **Which roots the organization's actually wants to author.** §2.2 drops the six
   `enterprise_docs` types because the directories do not exist here. If the organization
   intends to author policies and procedures in this repository later, that changes
   phase 4's template work substantially and should be known before it is scoped.
6. **Whether an authoring tool is wanted at all, by whom, and how often.** The
   audit's open question 1 — whether ArchPort's Docs Studio was ever used — is now
   answered (it was not, day to day). The equivalent question here is unanswered
   and it is the one that decides between §9 and §11. Nothing in either repository
   answers it; the user does.
7. **Whether there is any appetite for a shared service later.** §7.1 recommends
   local-only on the reasoning available. If a shared authoring service is a real
   future requirement, the token-and-loopback design is not a step toward it and
   the decision should be taken once rather than twice.
