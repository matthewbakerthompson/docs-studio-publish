# Docs Studio Publish: distribution design

- Date: 2026-12-07
- Status: Draft when written. Plan 1 was built from it and merged on 2026-12-08 (docs-studio-publish #5 and #6, architecture-governance-method #2). Section 2 describes the repositories as they stood on 2026-12-07; the roadmap beside plan 1 keeps the current state.
- Repositories touched: `docs-studio-publish` (the toolchain), `architecture-governance-method` (the content and its publish settings), `ArchitectureMethod` (tooling and copies that move out)
- Builds on: `architecture-governance-method/docs/integrations/SINGLE_SOURCE_PUBLISH_STRATEGY_V1.md` (authoritative), `architecture-governance-method/docs/INTEGRATION_CONTRACT.md`, decision 0003 in the governance repository (one toolchain), decision 0007 in the toolchain (content lives in its own repository)

## 1. Intent

The governance content is finished and lives in its own repository. The toolchain that
publishes it is already a separate repository. This design says what the toolchain must
do next so that three outcomes hold:

1. **Documents.** Every record people read as a document is available as branded HTML,
   PDF and DOCX.
2. **SharePoint.** The organization reads governance on SharePoint, and every page and
   file traces back to the record, the version and the commit it came from.
3. **Other systems.** Risk and GRC tools, coding agents working in application
   repositories, Backstage and terrane all consume the same approved governance. Where a
   system can read the governance repository directly, it should, and the toolchain adds
   nothing.

**Why.** One governed source, read by every audience at the same approved version, with
a way back to the source from anywhere. The toolchain will run inside a corporate
environment whose repository host, organization names, SharePoint tenant, package feeds
and CI system are not known yet and will differ from the author's own setup.

## 2. Where things stand (checked 2026-12-07)

**Repositories.** `docs-studio-publish` is on GitHub. PR #4 there ("Read governance from
its own repository; one toolchain for index, sign-offs and GRC") is open and holds all
the work since the split. Every later step builds on it. `architecture-governance-method`
PR #1 is merged.

| Outcome | Built | Missing |
|---|---|---|
| Documents | Branded DOCX, PDF and HTML with a pinned Pandoc and PDF engine, rendered diagrams, an offline site. | Only the 26 patterns and 4 styled templates are rendered as documents (`export_profiles.include_source_documents: ["patterns"]`). Standards and principles can be switched on by config. Enterprise documents (policies, procedures, guidelines, work instructions) have no collection key at all. Output exists only as Azure DevOps pipeline artifacts, kept under a retention lease. There is no versioned release anyone can fetch. |
| SharePoint | Two targets: `sharepoint` uploads the document bundle to a library; `sharepoint_site` creates real site pages through Microsoft Graph. Both dry-run cleanly. | Never run against a real tenant. The pipeline publishes only the library. Site pages are published by running the CLI by hand, and whether a page publish is gated has not been decided (`docs/architecture.md`, "The pipeline does not publish `sharepoint_site`"). Site pages are summaries built from the model, not the record's full text. The link back to the source is thin: the page footer names the source path as plain text, with no link and no commit. Library uploads set no metadata columns. Withholding by status exists only in `sharepoint_site`. The library target and the document export publish every status, and one standard is Deferred today. A withheld page that is already live is not removed or replaced. |
| Other systems | `backstage` target (catalog entities, TechDocs for patterns); `oscal` and `auditboard` GRC exports; terrane pins a tag of the governance repository and reads `index/governance.v1.json` (format `governance-index/1`). | Nothing for coding agents. Backstage TechDocs for standards and principles, one System per domain, and a template generator are not built (integration contract). The strategy's cross-target links (§11) and record-to-item state (§8) are not built. |

**Location neutrality.** The toolchain's code holds no repository, organization or
tenant location. The governance pipeline pins the toolchain as `<PROJECT>/docs-studio-publish`
at `refs/tags/<RELEASE>`, and Backstage link templates are config. The tooling still
in ArchitectureMethod is not neutral:

- `backstage/templates/*` and `examples/pattern-kits/*` hardcode `https://github.com/ea-platform/...`;
- the verify step is a GitHub Actions workflow calling `ea-platform/pattern-verify/.github/workflows/verify.yml@v0.1.0`;
- `tools/pattern_verify/enact.py` writes `.github/CODEOWNERS` with the team `@ea-platform/architecture-governance`;
- `tools/pattern_verify/cli.py` defaults `--patterns-dir` to ArchitectureMethod's own `DocsStudio/EAFoundations/Patterns`.

**The approval gate assumes Azure Repos.**
- The `Publish` stage finds the pull request that produced a merge commit through the
  Azure Repos API (`scripts/approval/Resolve-ApprovedPullRequest.ps1`, `pullrequestquery`).
- The governance repository's pipeline declares the toolchain resource as `type: git`.

So the governance repository's own gate works only on Azure Repos today.

**Copies in ArchitectureMethod.**
- It still holds the original `docs_studio_publish/` package.
- `scripts/sharepoint_connector.py` imports that package. ArchitectureMethod's studio
  server still calls the connector.
- Six tests under `scripts/testing/publish/` exercise them. One of the six,
  `test_studio_server_sharepoint_publish.py`, drives the connector through the server. The pattern check packs exist in both
repositories. The governance repository's are the maintained ones: same check counts,
plus governance blocks.

## 3. Goals, non-goals, anti-goals

### Goals

- **G1. One release per approved publish.** Each approved publish produces one
  numbered governance release that holds everything a reader or a system needs.
- **G2. Documents for every kind people read.** Patterns, standards, principles and
  enterprise documents are rendered as HTML, PDF and DOCX. Enterprise documents
  (policies, procedures, guidelines, work instructions, enterprise standards) become
  governed records, held to the same bar as standards.
- **G3. SharePoint that traces back.**
  - Every record has a full-text page, published by the pipeline under the same
    approval as the documents.
  - Every page and file names its record, status, version, release and commit, and
    links to the source at that commit and to its peers in Backstage.
- **G4. Coding agents read what applies to their repository.** An agent working in an
  application repository gets, from a pinned release:
  - the patterns granted to that repository;
  - the requirements of the standards those patterns satisfy;
  - the checks, and how to run the checker.
- **G5. Other systems read the same release.** Backstage, GRC tools and terrane.
- **G6. Runs in any corporate environment.**
  - No location of a repository, organization, tenant, feed, host or CI system is
    held in code or shipped defaults.
  - It works with the repositories on Azure DevOps Repos or on GitHub (Enterprise
    Server or Cloud). That includes the governance repository's own approval gate.

### Non-goals

- A query service for agents (an MCP server). Later, reading the same release files.
- A Collibra target. The strategy keeps it as a future target.
- The authoring editor (`docs-studio-publish/docs/plans/docs_studio_editor_extraction.md` is its own plan).
- Moving publish state to Snowflake (strategy phase 7).
- Choosing the organization's hosting. The design works with either host.
- Making any record Adopted. That is the organization's work: naming itself, owners,
  board sign-offs.
- Backstage backend actions for the scaffolder templates (a TypeScript module). See 6.5.
- Retiring ArchitectureMethod's own copies of the governance content under
  `DocsStudio/EAFoundations/`. ArchitectureMethod's application still reads them. That
  is a separate decision.

### Anti-goals (failure even if it works)

- A consumer sees content the board did not approve, or a page or file that cannot say
  which version it is.
- A second copy of content that can drift: generated files edited by hand, or governance
  text maintained in ArchitectureMethod as well.
- A location hardcoded anywhere, so the corporate install becomes a fork.
- A consumer has to install Pandoc or Node, or run the build, to read governance.
- An agent reads text that differs from what SharePoint shows for the same release.

## 4. Constraints

- **The single-source strategy is authoritative.** That means:
  - hub and spoke, with thin adapters;
  - change only through pull requests in the governance repository;
  - no direct edits in any target.

  The alternatives in its §2 are not reopened.
- **Approval binds to the built output.** The fingerprint's three digests are
  `content_sha256`, `render_sha256` and `presentation_sha256`. The `Publish` stage
  recomputes the fingerprint and refuses if it differs. Anything that changes on every
  release (release number, merge commit, publish date) therefore cannot be inside the
  approved bytes. It is also not known when the build runs: the release number is
  assigned after approval, and the merge commit differs from the pull-request commit
  that was built.
- **The output is byte-stable.** The same model gives the same bytes on Windows and
  Linux. DOCX and PDF embed timestamps, so their file bytes sit outside the content
  digest.
- **Tooling and content live apart.** Decision 0001 in the governance repository: no
  toolchain code lives there. Decision 0003: docs-studio-publish is the one toolchain.
- **The CI is Azure DevOps.** The toolchain ships its pipeline as an Azure DevOps
  template that the governance repository extends at a pinned release. The repository
  host is separate from that and still undecided.
- **No tenant run yet.** Nothing has run against a real SharePoint tenant, including
  authentication. `docs/sharepoint_site_publishing_research.md` lists what is unverified.
- **Corporate networks.** The build downloads Chrome for Testing (for `pagedjs-cli`
  and mermaid-cli), Pandoc, and Python and npm packages. A corporate agent may reach
  none of these and will use internal mirrors.

## 5. Approaches considered

1. **A versioned release at the centre (chosen).** Each approved publish produces one
   release: a tag on the governance repository plus a bundle with the index, model,
   documents, GRC exports, Backstage entities and an agent pack. SharePoint and Backstage
   are published from it; terrane, GRC tools and application repositories pin a version
   and fetch it.
   - *Gains:* one thing is approved and everyone pins it. Consumers never run the
     toolchain. Every page can say which version it came from.
   - *Costs:* a bundle format to keep stable, and a release store whose host depends on
     the organization's hosting decision.
2. **Commit the generated output into the governance repository**, in a `published/`
   folder, so that reading the repository at a tag covers everything.
   - *Gains:* no release host.
   - *Costs:* DOCX and PDF churn in history. Generated files next to authored ones invite
     hand edits. Every publish becomes a commit the board's approval would also have to
     cover.
3. **The raw repository only.** The toolchain only pushes to SharePoint and Backstage.
   - *Gains:* least new work.
   - *Costs:* every consumer re-parses markdown and resolves chunks. An agent would see
     unresolved chunk directives. GRC tools would have no OSCAL file to fetch. SharePoint
     would be the documents' only home.

Approach 1 was recommended and the owner went ahead with it, adding the corporate
constraint (G6). It extends what terrane already does: pin a version. And because approval
already binds to the built output, the release can carry its approval with it.

**Decided by the owner on 2026-12-07:**
- **Coding agents** are agents working in application repositories, reading plain
  files. A query service waits.
- **Corporate environment.** Nothing is hardcoded to the author's repositories, and
  every location is configured.
- **The approval gate** works whether the governance repository is on Azure Repos or on
  GitHub (6.8).
- **SharePoint site pages** carry each record's full text. The pipeline publishes them
  under the same approval as the documents (6.3).
- **Enterprise documents** are governed records like standards: in the model, under the
  quality gate and the board sign-off rule, and covered by approval (6.2).

## 6. Design

### 6.1 The governance release

**What a release is.** A version, a bundle and a manifest.

**Where it is made.** A new `Release` stage runs after `GovernanceApproval` and before
`Publish`.
- It packages this run's artifacts. On `main`, this run is the Validate rebuild of the
  merged commit, and that rebuild is what `Publish` already uploads.
- It refuses unless the run's fingerprint equals the one the approval was granted for.
  That is the binding `Publish` already enforces.
- It holds the release store's write credential and never the SharePoint tenant
  credential. This keeps the existing rule: the stage that authenticates to the tenant
  downloads nothing it does not publish. That is why `Publish` does not download
  `governance-site` today.
- `Publish` then checks every file it uploads against the digests in `release.json`.
  This is what "SharePoint is published from the release" means in practice.

**Version.** Calendar style, `YYYY.M.N` with no zero padding (for example `2026.12.1`
or `2027.1.1`), with N counting releases in the month.
- It is valid SemVer, which Azure Artifacts Universal Packages require. A zero-padded
  month would not be.
- The governance repository's published merge commit is tagged `<tag_prefix><version>`.
- `tag_prefix` is configured and empty by default, so terrane's pin and the release
  share one name.

**Layout:**

```text
governance-release-<version>/
  release.json                manifest (below)
  index/governance.v1.json    the index, as committed
  model/model.v1.json         the canonical model
  documents/<kind>/<ID>.docx|.pdf|.html|.md
  site/                       the offline site
  grc/oscal/catalog.oscal.json
  grc/auditboard/...          controls, requirements, crosswalk, withdrawals, exclusions
  backstage/                  catalog entities and TechDocs
  agent/                      the agent pack (6.4)
  evidence/                   approval evidence and the publication fingerprint
```

`<kind>` is `principles`, `standards`, `patterns`, `policies`, `procedures`,
`guidelines`, `work-instructions` or `enterprise-standards` (ESTD-001, kind
`enterprise_standard` in the index). File names are the record id, never the title:
ids are permanent and titles change. Nothing has been published live yet, so the
rename costs nothing today.

**Manifest (`release.json`, format `governance-release/1`):**
- `version`
- `source_commit` (the governance merge commit) and `source_ref` (the tag)
- `toolchain_version` and `toolchain_commit`
- `fingerprint`: the three digests and `combined_sha256`
- `approval`: the Azure DevOps run and approval ids, taken from the evidence the
  pipeline already records
- `created_at`
- `records`: id, kind, status, version and the relative paths of its files
- `files`: path and sha256 for every file

The release adds files and keys only within a minor change. Renaming or removing one
changes the format name, the same rule the index follows.

**Release store.** One interface with adapters, selected by a top-level `release.store`
in the governance repository's publish config:

| Adapter | Writes to | Note |
|---|---|---|
| `filesystem` | A directory or a UNC share | Build first: tests, local use, and the fallback |
| `azure_artifacts` | A Universal Package in a named Azure Artifacts feed | Natural fit, since the CI is Azure DevOps whatever hosts the repositories |
| `github_release` | A release on the tag, through the API at a configured base URL | GitHub Enterprise Server or Cloud |
| `generic_http` | A generic repository in Artifactory or Nexus, by PUT | Many corporates already run one |

Every adapter is configured only with names and base URLs taken from config or pipeline
variables. Credentials come from the pipeline (service connection or secret variable),
never from config. Which adapters to build after `filesystem` waits on the organization's
choice of host (see 8).

**Publication register.** The register's entry for each publish records the release
version and the sha256 of `release.json`. That ties the durable evidence already archived
under a Purview retention label to the release.

**New CLI.** `release build` packages the approved outputs and verifies the fingerprint.
`release publish` writes to the store and pushes the tag. `release fetch --version <v>
--dest <dir>` reads from the store for consumers. Each also has a dry run. Consumers can
equally use their host's native command (`az artifacts universal download`,
`gh release download`, `curl`). Each is documented, and none is required.

### 6.2 Documents for every kind people read

- Turn on `standards` and `principles` in the governance repository's
  `export_profiles.include_source_documents`. The keys already exist in
  `SOURCE_DOCUMENT_GLOB_KEYS`.
- **Make enterprise documents governed records** (owner's decision).
  - **Model.** The model gains a `documents` collection, which is a schema version bump.
    Each document is found from `governance.yaml` `paths.documents`, and its kind
    (policy, procedure, guideline, work instruction, enterprise standard) comes from its
    id prefix, matching the index. Each record carries id, kind, title, status, owner,
    version, effective and next review dates, and the policy it belongs to where there
    is one. A policy record joins its row in the policy register by `policy_id`, and the
    two must agree.
  - **Same bar as a standard.**
    - The lifecycle vocabulary and the adoption bar apply: organization named, board
      sign-off on the present text, governance blocks placed and filled (the doctypes in
      `schemas/doctype_registry.v1.json`), a real owner, and review dates.
    - The `signoff` command accepts document ids.
    - The text joins `content_sha256`, so approval covers it.
  - **Downstream.** The index already lists documents and gains the same status fields.
    The release manifest, the library columns and the withholding rule then work for
    documents as they do for standards.
  - **Export.** Add a `documents` export collection, so they are rendered as HTML, PDF
    and DOCX. This sets `<kind>` in the release layout.
- Name outputs by id (6.1) and group them by kind.
- **Cost.** About 160 more records at three formats each; the PDF route is the expensive
  one. Measure the build time on a pipeline agent before turning it on. If the time is
  too long, parallelise the exports or render only changed records, reusing unchanged
  outputs by their content digest.
- **Statuses.** The release carries every record with its status. Today only
  `sharepoint_site` withholds by status, so the library target gains the same
  withholding rule, read from the same lifecycle settings. Each target's withholding
  policy decides what it shows (see 8 on Draft and Proposed).

### 6.3 SharePoint that traces back

**Full-text pages, published under approval** (owner's decision).
- **Text.** Each record's site page carries its whole resolved text: the same resolved
  markdown its HTML, PDF and DOCX documents are rendered from. This replaces today's
  summary built from the model. The summary facts (status, owner, requirements,
  relationships) stay as a header block above the text.
- **Diagrams.** Mermaid diagrams appear as images. The rendered files are uploaded to a
  configured site assets folder under names derived from their source digest. As
  decided in toolchain decision 0006, the rendered image bytes are not in any approval
  digest, because they are not reproducible across machines. The gate tracks each
  diagram's source instead.
- **Approval covers the page text.** The rendered page bodies join `render_sha256`, so a
  change to page text needs approval like a change to document text.
- **Who publishes.** The `Publish` stage publishes the pages. To make that possible:
  - the page target's credential is scoped into the `docs-studio-production`
    environment;
  - `docs/architecture.md` is updated: its "the pipeline does not publish
    `sharepoint_site`" section records the decision taken.
- **What to verify first.** SharePoint's text web part accepts only a subset of HTML.
  The renderer maps headings, paragraphs, lists, tables, links and code to what that
  subset allows. Images go in image web parts. Anything that cannot be mapped is
  refused at build time, never silently dropped. Before the renderer is built,
  `verify-tenant` gains probes that confirm on a scratch site what the text and image
  web parts keep (see the research document's list of what is unverified).

**Two kinds of link.** The approval constraint (section 4) splits linkage in two:

1. **Stable links**, inside the approved page body. They are derived only from the record:
   - the record id;
   - the source file on the default branch (`source_url_template` with `{path}`);
   - "propose a change" (`edit_url_template`);
   - the record's Backstage entity (`backstage_entity_url_template`);
   - the record's files in the library.
2. **Provenance**, set at publish time as metadata on the page and on each file, and
   outside the approved bytes:
   - release version;
   - source commit;
   - a link to the source at that commit (`{commit}`);
   - the record's content digest.

   All of it is derived from approved inputs only.

**One link block.** A new top-level `links` block in the publish config is read by every
target. It sits at the top level, not under `publishing`, because every block under
`publishing` is a target's section. Its keys are `source_url_template`,
`source_at_commit_url_template`, `edit_url_template` and `backstage_entity_url_template`
(built in plan 1). Its placeholders are `{path}`, `{commit}`, `{ref}`, `{version}`, `{kind}`, `{id}`,
`{id_lower}` and `{name}`. The Backstage target's existing keys stay as overrides. The
documentation gives examples for Azure DevOps Repos and for GitHub Enterprise. The code
holds no defaults.

**Cross-links without a second pass.** SharePoint page names (`gov-{kind}-{id}`), library
paths and Backstage entity names are all deterministic from the record id. So the strategy's
§11 cross-target links between SharePoint and Backstage are computed from templates, and
need no read-back pass. Collibra would still need one, if it is ever added.

**Library columns.** Library files get the strategy's §5.3 columns:
- `Asset_ID`, `Asset_Type`, `Domain`, `Owner`, `Version`, `Status`, `Last_Reviewed`,
  `Classification`, `Related_IDs`, `Backstage_Ref`;
- and new ones: `Release_Version`, `Source_Commit`, `Source_Url` (a hyperlink at that
  commit) and `Record_Digest`.

Site pages get the same provenance as columns on the Site Pages library.

**Provisioning the columns.** A `provision` plan, run as a dry run, lists the columns each
library needs. A site owner creates them once. The setup checklist gains that item. The tool
may create them itself only if the granted permission allows it, and the tool reports which
of the two happened.

**State.** SharePoint is its own state. Pages are found by their deterministic name, and
files by path and `Asset_ID`. A publish compares each item's `Record_Digest` and writes
only what changed. This gives the strategy §8 idempotency without separate map tables:
a pipeline agent is ephemeral and has nowhere durable to keep them. The publication
register remains the record of what was published.

**Retired and withheld records.**
- Already live:
  - a Retired record's page is replaced by a tombstone page (retired on, superseded by,
    link to the last released version);
  - its library files move to an `Archive` folder (strategy §9).
- Never published: a withheld record is simply not published.
- Nothing is deleted.

**Before any live publish.**
- `verify-tenant` gains probes for column writes on a library item and on a Site Pages
  item.
- A scratch-site run must pass before the first production publish.

### 6.4 The agent pack (coding agents in application repositories)

**In the release, `agent/`:**
- `patterns/<PAT-ID>/pattern.md`: the resolved pattern, with chunks filled. It is the same
  resolved text that the release's HTML, PDF and DOCX documents and its full-text
  SharePoint page (6.3) are rendered from.
- `patterns/<PAT-ID>/checks.json`: the pattern's section 7 `verification` block, parsed.
- `patterns/<PAT-ID>/schemas/`: the pattern-application schema, from the governance
  repository's `patterns/checks/<PAT-ID>/`.
- `patterns/<PAT-ID>/standards.json`, for each standard the pattern satisfies:
  - its requirements: key (`SEC-03-R01`), obligation and text;
  - its evidence types and verification summary.
- `requirements.json`: every standard's requirements, for lookup.
- `AGENTS.governance.md`: the generated instructions section (below).
- `manifest.json`: the release version and each pattern's version and digest.
- `tools/`: the checker as a wheel, built from the toolchain release that produced the
  bundle.
  - Its version is `toolchain_version`, so the checker and the pack it reads can never
    disagree about the check format.
  - Application CI installs it, and its few dependencies, from the organization's
    Python mirror.
  - No new feed or toolchain publish pipeline is needed.

**One pattern version per release.** A release carries one version of each pattern. The
checker already invalidates a grant whose `pattern.version` differs from the pack's
(`tools/pattern_verify/runner.py`, `evaluate_grant`). So:
- if a repository bumps its pin to a release where a granted pattern has a new version,
  the bump pull request fails the grant check and needs a re-grant;
- a repository that does not re-grant keeps its old pin.

**In an application repository** (written by the apply-grant pull request or the scaffolder
template). Today that is up to five files: claim, grant, `catalog-info.yaml`, the verify
workflow, `CODEOWNERS`. This design adds:
- `.architecture/governance.lock`. It holds:
  - the pinned release version;
  - the release store by a logical name (for example `governance-releases`) that the
    platform team maps to a real feed or URL in CI variables, so no URL is committed
    to an application repository.
- An `AGENTS.md` section between `<!-- governance:begin -->` and `<!-- governance:end -->`
  markers, copied from `AGENTS.governance.md`. It tells the agent:
  - where the grant and claim are (`.architecture/`);
  - to read the granted patterns and their requirements from `.governance/agent/`;
  - how to run the checker, and to treat its result as the bar;
  - never to edit `.architecture/grants/`.

  The markers let a later pin bump replace only that section.
- `.governance/` is fetched, never committed, and is added to `.gitignore`.
- **The CI step:**
  1. fetch the pinned release's `agent/`;
  2. install the checker from `agent/tools/`;
  3. check out the governance registry at its current state;
  4. run the checker with `--patterns-dir .governance/agent/patterns`,
     `--registry-dir` and `--catalog-url`.

  The registry is live governance data (attestations, vendor records, grant
  conditions), so it is read at head and not pinned. Its repository and the catalog
  URL come from organization-level CI variables (a variable group on Azure DevOps,
  organization variables on GitHub), named in `platform.yaml`. Nothing about them is
  committed to an application repository.

  Developers and agents run the same steps locally.

Bumping the pinned release is a pull request in the application repository. Automating it
is later work (a scheduled pipeline, or Renovate where the organization runs it).

### 6.5 Tooling moves out of ArchitectureMethod

| From ArchitectureMethod | To docs-studio-publish | Change on the way |
|---|---|---|
| `tools/pattern_verify/` | `docs_studio_publish/verify/`, entry point `pattern-verify` | `--patterns-dir` becomes required, or is read from the fetched release. Its Python dependencies go in a `verify` extra, so application CI installs no exporter libraries. Pandoc and Node are never needed for it. |
| `scripts/testing/pattern_verify/` | `scripts/testing/verify/` | None |
| `tools/pattern_verify/ci/verify.yml` (the shared GitHub workflow) | `ci/` | Joined by an Azure DevOps template doing the same steps (6.4). |
| `backstage/templates/pat-*`, `apply-grant`, `playbook-saas-adoption`, `saas-identity` | `backstage/templates/` (the seed folder is already there) | Every location becomes a template parameter or a platform profile value (6.6). Apply-grant writes the lock file and the `AGENTS.md` section. |
| `examples/pattern-kits/` (including `saas-identity` and `catalog`), `examples/governance-registry/` | `examples/` | They stay fictional. `ea-platform` stays only as an example name. |

**What the templates need in a real Backstage is out of scope here.**
- They call `governance:fetch-grant`, `governance:apply-grant` and
  `governance:read-initiative`. These exist only as the checker's Python emulation
  (`scaffold.py`).
- They also call `publish:github:pull-request`, which has no built-in Azure DevOps
  equivalent.
- Running them in a real Backstage needs a TypeScript backend module. That is later work.

The move keeps them working exactly as they do today, through the emulation.

**Both CI flavours.** The verify step ships as a GitHub Actions reusable workflow and as an
Azure DevOps pipeline template. A platform profile (6.6) chooses which one the templates
write.

**CODEOWNERS on Azure DevOps.** Azure DevOps has no CODEOWNERS file. Its equivalent is
automatically-included reviewer policies with path filters, which can route each path to
its own approvers, as the registry's CODEOWNERS does.
- A setup script generated from `platform.yaml` creates those policies, for the
  registry and for each application repository's grants folder.
- A committed pipeline YAML file does not create an Azure DevOps pipeline or a
  pull-request build policy by itself. The same script registers the verify pipeline and
  its build policy, and the setup checklist names it.

**Cleanup in ArchitectureMethod** comes after the move lands:
- Remove the old `docs_studio_publish/` package and the tests that exercise only it.
- Make `scripts/sharepoint_connector.py` forward to the installed standalone package,
  pinned as a dependency. The studio server still calls the connector, so
  `test_studio_server_sharepoint_publish.py` stays and must keep passing.
- Remove the moved tooling, leaving a short pointer to its new home.

### 6.6 Location neutrality

- **Rule.** No repository URL, organization, project, team, tenant, feed or host name in
  code, templates or shipped defaults. Every location comes from one of three places:
  1. the governance repository's `config/publish.config.json` (the top-level `links`
     and `release` blocks, the SharePoint and Backstage sections);
  2. pipeline variables or variable groups;
  3. for an application repository, a logical name in its lock file, resolved by CI
     variables.
- **Platform profile.** One file, `platform.yaml` in the governance repository, names
  how the organization is set up. Templates and the checker read it, so no template
  carries an organization's name:
  - repository host kind (`azure_repos` or `github`) and, for GitHub, the web and API base URLs;
  - organization or project;
  - CI flavour;
  - governance team names;
  - release store name.
- **A test enforces the rule.** It scans shipped code, templates and default configs for
  host patterns (`github.com`, `dev.azure.com`, `visualstudio.com`, `sharepoint.com`,
  `ea-platform`). It fails on any match outside `docs/` and `examples/`. Third-party
  action references (for example `actions/checkout`) are allow-listed by name.
- **Corporate mirrors.**
  - Python and npm installs already use hash-checked lock files, so they work against an
    internal index or registry set in `pip.conf` and `.npmrc`.
  - Chrome for Testing is set by `PUPPETEER_DOWNLOAD_BASE_URL`, or pre-provisioned on
    the agent.
  - Pandoc comes from an internal package source.

  The setup checklist names each, and `toolchain --verify` already reports what is
  installed.

### 6.7 Backstage, GRC tools and terrane

- **Backstage.**
  - The `backstage` target writes into the release's `backstage/`. Getting it into an
    organization's Backstage has two modes in config:
    - `catalog_repository`: the `Publish` stage pushes the entities to a configured
      repository and branch that Backstage watches;
    - `url`: Backstage reads the release store directly, where its URL reader is allowed
      to.

    The strategy's §15 leaves pull versus push open. Both modes are small.
  - Add TechDocs for standards and principles. This is new work: pattern TechDocs today
    are summaries built from the model (`targets/backstage.py`). The new pages are rendered
    from the resolved markdown the documents use, so a reader in Backstage sees the
    record's full text.
  - One System per domain and the template generator stay later work.
- **GRC and risk tools.** The OSCAL catalog and the AuditBoard files are in the release
  under `grc/`. A risk tool imports from a pinned release. A ServiceNow IRM projection of
  the OSCAL catalog is later work, following the integration contract's mapping.
- **terrane.** No change. It pins a tag of the governance repository, and that tag now also
  names a release. Reading the index to check the estate's `method_ref` ids is terrane's
  own open work.

### 6.8 The approval gate on either host

The owner decided the governance repository's gate must work on Azure Repos and on GitHub.
**The Azure DevOps Environment check stays the approval authority in both cases**:
Azure Pipelines can build a GitHub repository, and the evidence, segregation-of-duties
rule and fingerprint binding are unchanged. What changes is every place that talks to the
repository host.

| Today (Azure Repos only) | Both hosts |
|---|---|
| `Resolve-ApprovedPullRequest.ps1` finds the pull request for a merge commit through `pullrequestquery` | A provider switch, `azure_repos` or `github`. The GitHub path asks for the pull requests associated with a commit through the GitHub REST API, at the base URL configured for GitHub Enterprise. |
| `ado_approval.py` `pull_request_for_merge_commit` parses the Azure Repos response | One normalized result (pull request id, source commit, target branch) from either provider. The promotion rules read only that result. |
| The pipeline builds the pull-request link as `<collection>/<project>/_git/<repo>/pullrequest/<id>` | Derived from the host kind: on Azure Repos from the pipeline's own variables, on GitHub from `repository.web_url` in the platform profile. No template, so none can be left unset. |
| An Azure Repos branch policy makes the Validate run required | On GitHub, branch protection with the Azure Pipelines check as a required status check. The setup script from 6.5 configures whichever applies. |
| The governance repository's pipeline declares resources as `type: git` | Two sample pipeline files in the governance repository, one per host (`type: git`, or `type: github` with a service connection named in `platform.yaml`). Setup picks one. |

**To verify on a GitHub repository built by Azure Pipelines:**
- `System.PullRequest.*` is populated the way the pipeline expects. The Validate stage
  reads the pull request id, source commit, and source and target branches.
- `Build.Reason` is `PullRequest`.

A parity test runs the promotion rules against recorded responses from both providers and
requires the same decision.

## 7. Order of work

0. **Land PR #4** in docs-studio-publish and cut a toolchain release tag the governance
   pipeline can pin.
1. **Location neutrality and the move.**
   - The host-pattern test and the top-level `links` block.
   - The platform profile.
   - The approval gate on either host (6.8).
   - Move the checker, templates and examples, parameterised on the way.
   - The ArchitectureMethod cleanup.
2. **Documents for every kind.**
   - Enterprise documents become governed records: the model schema bump, the adoption
     bar, sign-offs, and coverage by approval.
   - Standards, principles and enterprise documents are exported.
   - Id-based names, and a build-time measurement.
3. **The release.**
   - Manifest, bundle, `release build`, `publish` and `fetch`.
   - The `filesystem` store and the tag.
   - The `Publish` stage produces it.
   - The register records it.
4. **The agent pack.**
   - The lock file and the fetch.
   - The checker reads from the release.
   - Apply-grant writes the lock file and the `AGENTS.md` section.
   - Both CI flavours.
5. **SharePoint.**
   - `verify-tenant` probes for web parts and columns, run on a scratch site first.
   - Full-text pages, with diagrams as images.
   - Page bodies join `render_sha256`, and `Publish` publishes the pages.
   - Stable links in the page body, and provenance columns.
   - Provisioning and tombstones.
   - The first scratch-site run of the whole pipeline.
6. **Consumers from the release.**
   - Backstage delivery mode and TechDocs for standards and principles.
   - GRC tools from the release.
   - The store adapter for the organization's chosen host.

Later: an MCP server over the release; Collibra; Backstage domain Systems and the template
generator; moving state to Snowflake; automated pin bumps.

## 8. Decisions still open for the owner

- **Draft and Proposed on SharePoint.**
  - Today the site target withholds only Deferred and Retired, so Draft and Proposed
    pages would publish org-wide.
  - The strategy's §7 rule 8 says a Draft is not published.
  - Nothing is Adopted yet, so withholding both would leave SharePoint empty.
- **The release store host.** It waits on the hosting decision. `filesystem` is built
  either way.
- **Backstage delivery mode.** `catalog_repository` or `url` (strategy §15).

## 9. Left to the builder

- Internal module structure of the release command and the store adapters.
- How to parallelise or cache document exports if the build is too slow.
- How the `Publish` stage obtains permission to push the tag (a setup checklist item, for
  whoever administers the repository).
- Column internal names and types in SharePoint, within the list in 6.3.
- Exact wording of `AGENTS.governance.md`, within what 6.4 says it must tell the agent.

## 10. Calls made in writing this, for the owner to check

- Calendar versions (`YYYY.M.N`, valid SemVer), with the tag and the release sharing one
  name.
- A separate `Release` stage packages the release. It holds the store credential and
  never the tenant credential.
- The checker travels inside the release as a wheel, versioned with the toolchain.
- The governance registry and the catalog URL reach application CI through
  organization-level variables.
- Bumping a pin to a release where a granted pattern's version changed needs a re-grant.
  That is the checker's existing rule.
- On Azure DevOps, path-filtered reviewer policies stand in for CODEOWNERS, set by a
  generated setup script.
- Real Backstage backend actions for the templates are later work.
- File names in the release and in SharePoint are the record id, not the title.
- Provenance (release, commit, link at commit) is metadata set at publish time, not page
  text. This keeps approval binding intact.
- SharePoint is its own state. This departs from the strategy's §8 map tables, keeps its
  idempotency goal, and drops a store that an ephemeral pipeline agent cannot keep.
- SharePoint and Backstage cross-links come from templates, with no second enrichment pass.
- The checker and the Backstage templates live in docs-studio-publish, with the checker
  behind a `verify` extra.
- The `filesystem` store is built first. `azure_artifacts` is listed second because the CI
  is Azure DevOps whatever hosts the repositories.
- Retired records become tombstones and archived files. Nothing is deleted.
