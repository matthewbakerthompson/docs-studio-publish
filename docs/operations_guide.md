# Docs Studio Operations Guide

> **Where the content is.** Since 2026-12-02 the governance content lives in its own
> repository, `architecture-governance-method`, and this repository holds only the
> toolchain ([decision 0007](decisions/0007-governance-content-lives-in-its-own-repository.md)).
> Content paths below -- `principles/`, `standards/`, `patterns/`, `chunks/`,
> `config/publish.config.json` and the rest -- are paths in that repository, and the
> commands run from its root with this toolchain installed.

Practical instructions for managing the governance documentation repository over time: single-source editing, building, exporting, approving, and publishing.

## 1. Mental Model

This repository is a **single-source documentation factory**.

```text
Canonical markdown (edit here)
  -> build pipeline
  -> canonical model (model.v1.json) + quality gate
  -> generated artifacts (do not edit by hand)
  -> validate / approve / publish
  -> SharePoint, HTML site, Backstage, AuditBoard, local exports
```

Four rules to remember:

1. **Edit source, not outputs.** Change files under `principles/`, `standards/` and `patterns/` and supporting config/chunks — never hand-edit `artifacts/`.
2. **Rebuild after every source change.** Generated HTML, DOCX, PDF, catalogs, and SharePoint packages all come from the build.
3. **The model is the contract.** Every destination reads `model.v1.json`. Nothing parses documents a second time, so all consumers stay consistent by construction.
4. **Approvals bind to a specific commit and package hash.** A manager approval applies only to the exact built bundle it was requested for.

---

## 2. Single Source Strategy

### What is the single source of truth?

| Layer | Location | Who edits it | Purpose |
|-------|----------|--------------|---------|
| **Canonical governance content** | `principles/` | Content owners | Principle statements |
| | `standards/` | Domain owners / EA | Individual standards |
| | `patterns/` | Architecture team | Reusable patterns |
| **Reusable text blocks** | `chunks/` | EA / governance admins | Shared sections (approval blocks, footers, glossary refs) |
| **Build configuration** | `config/publish.config.json` | Pipeline maintainers | Source globs, output paths, SharePoint settings |
| **Reference catalogs** | `reference/` | Usually generated or curated | CSV/MD indexes consumed by build |
| **Generated outputs** | `artifacts/doc_system/` | Nobody (build only) | HTML site, DOCX, PDF, SharePoint package, Backstage catalog, AuditBoard export |
| **Model contract** | `docs/single_source/schemas/model.v1.schema.json` | Pipeline maintainers | Schema every consumer can rely on |
| **Backstage seed assets** | `backstage/` | Platform team | Only non-generated assets (locations, templates, wrappers) |

### What to edit for common changes

| You want to… | Edit here | Then… |
|--------------|-----------|-------|
| Change a standard's text | `standards/<domain>/<STD-ID>_*.md` | Rebuild |
| Add a new pattern | `patterns/PAT-NNN_*.md` | Rebuild |
| Update a principle | `principles/<domain>/<ID>_*.md` | Rebuild |
| Change shared approval/version footer | `chunks/cross/governance/*.md` | Rebuild |
| Change export styling | `docs/single_source/export_templates/` | Rebuild with `--with-pandoc` if using Pandoc |
| Change SharePoint target library | `config/publish.config.json` | Rebuild; update secrets in Azure DevOps |
| Change who approves governed changes | The approver group on the Azure DevOps Environment check, and `APPROVER_GROUP` | No repo change |

### What never to edit

- Anything under `artifacts/` — it is regenerated and git-ignored
- Published SharePoint files as the authoritative copy — the repo is authoritative
- Generated Backstage entity YAML — it is rebuilt from the model on every build
- AuditBoard control text directly in AuditBoard — re-export instead, or the catalog and the standard diverge

### How single source propagates

The build reads all configured source markdown, resolves chunks (`{{chunk:...}}`), builds a normalized model (`catalog/model.v1.json`), and renders every output from that model:

```text
{principles,standards,patterns}/**/*.md
  + chunks/**
  + config/publish.config.json
    -> scripts/build_single_source_doc_system.py
      -> artifacts/doc_system/catalog/model.v1.json
      -> artifacts/doc_system/site/index.html
      -> artifacts/doc_system/documents/*.{docx,pdf,md,html}
      -> artifacts/doc_system/sharepoint_package/*

artifacts/doc_system/catalog/model.v1.json
  -> site target       -> browsable multi-page HTML governance site
  -> backstage target  -> catalog entities + per-pattern TechDocs
  -> auditboard target -> controls, requirements, framework crosswalk
```

Change one standard once, rebuild once, and the catalog, site, document exports, SharePoint package, Backstage entities, and AuditBoard controls all update together.

Adding a destination means adding a target module that reads the model. It never
means adding another parser or another copy of the content.

---

## 3. One-Time Setup (the organization)

> Most of the work in this section happens in a portal rather than in this
> repository, and the portal steps are collected — ordered, with who does each
> one and what silently does nothing until they have — in
> [`setup_checklist.md`](setup_checklist.md). Hand that document to whoever is
> standing the system up. This section is the operator's view of the same work.

### 3.1 Get the repository

```powershell
git clone https://dev.azure.com/<org>/<project>/_git/<repo-name> C:\dev\docs-studio-publish
cd C:\dev\docs-studio-publish
```

Or clone from GitHub and push/mirror to Azure DevOps if that is your source of truth.

### 3.2 Install tooling on a developer workstation

Three toolchains. `CONTRIBUTING.md` has the full setup; this is the shape of it.

```powershell
python --version    # 3.11 or later
node --version      # 20 or later
git --version

python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --require-hashes -r requirements\build.txt
python -m pip install --require-hashes -r requirements\dev.txt
python -m pip install --no-deps --no-build-isolation -e .

npm ci
```

Do not `pip install -e .` on its own. It works, and it resolves versions from
ranges, which is the behaviour the hash-checked lock files exist to remove.
`requirements\dev.txt` is the developer set; `requirements\runtime.txt` is the
shorter set the publishing stages install.

`npm ci` installs the pinned diagram toolchain. Use `ci`, not `install`: `ci`
obeys `package-lock.json`, `install` may rewrite it.

Also needed for branded exports:

- **Pandoc** and the CSS paged-media PDF engine — both pinned in
  `docs/single_source/export_templates/export_toolchain.v1.json`. See §4.3.
- **Git** — PR workflow

### 3.3 Configure SharePoint publish settings

Edit `config/publish.config.json` for your tenant:

- SharePoint site URL
- Document library name
- Remote folder path
- Azure app registration tenant ID and client ID
- Environment variable name for the client secret (default: `SHAREPOINT_CLIENT_SECRET`)

Do **not** put secrets in the repo. Store `SHAREPOINT_CLIENT_SECRET` in Azure DevOps variable groups or Key Vault.

See `docs/sharepoint_publish_runbook.md` for Azure app registration steps.

### 3.4 Import Azure DevOps pipeline

1. Azure DevOps → Pipelines → New pipeline
2. Select the **governance repository**, not this one
3. Choose existing YAML: `pipelines/azure-pipelines.yml`, or
   `pipelines/azure-pipelines.github.yml` when this toolchain's repository is on
   GitHub. It extends this repository's `azure-pipelines/governance-approval.yml`,
   which has three stages: `Validate` on every pull request and on `main`,
   `GovernanceApproval` on pull requests when approval is required, and `Publish`
   from `main` only.
4. Create the two environments the pipeline gates on:
   - `docs-studio-governance-approval` — add an **Approvals** check naming the
     approver group, with "allow approvers to approve their own runs" **off**.
     This check is the governance decision.
   - `docs-studio-production` — **Branch control** allowing `refs/heads/main` and
     the toolchain's `refs/tags/<RELEASE>`, and no approvals check. A second approval here would re-open a cycle the
     pull request already closed.

   Add a **Required template** check to both, and to the secrets group in step 5.
   Without it a pull request can change its own pipeline file and still reach the
   approval and the secret. The values are in
   [`setup_checklist.md`](setup_checklist.md#48-require-the-template-on-everything-the-pipeline-can-reach).
5. Link the two variable groups, `docs-studio-governance` and
   `docs-studio-governance-secrets` (Key Vault linked), to the pipeline.
6. Apply the `main` branch policy, including a required review by the approver
   group of any change under `pipelines/`. It is **required**, not optional — see
   `docs/teams_approval_workflow.md`, which states the settings in full.
7. Grant the build service identity the **Reader** role on both environments, so a
   build of `main` can read what was last published and which run was approved.
   Grant it permission to set retention leases too, or the
   pull-request-to-`main` evidence hand-off keeps only the project default.
8. Create a second pipeline from the governance repository's
   `pipelines/credential-expiry-check.yml`. It is schedule-only and does nothing
   at all until someone creates it.

Section 6 of `docs/teams_approval_workflow.md` covers all of this in detail,
including which variable belongs in which group.
[`setup_checklist.md`](setup_checklist.md#phase-4--azure-devops) is the ordered
version with the failure mode of each step.

### 3.5 Create the Teams notification flow (optional)

Follow `docs/teams_approval_workflow.md`.

The flow posts a card **notifying** approvers and linking them to the Azure
DevOps approval. It does not carry the decision: the decision is the Azure DevOps
Environment check, and nothing a flow returns is trusted. The flow is optional —
if `TEAMS-NOTIFICATION-FLOW-URL` is unset, the run says so as a `GOVERNANCE NOTE:`
line in the step log and as a section on the run summary, stays green, and
approvers use the Azure DevOps notification instead.

**That green run is deliberate, and it is a control rather than leniency.** A
`##vso[task.logissue type=warning]` would mark the task `SucceededWithIssues` and
the run `PartiallySucceeded`, and the `Publish` stage downloads the pull
request's approval evidence with `allowPartiallySucceededBuilds: false`. So a
warning about a supported configuration — no Teams flow — would make a
legitimately granted approval unspendable after the merge, with no recovery,
because `refs/pull/N/merge` is not rebuilt. Nothing on the `Validate` path may
raise a build warning; see section 5.

### 3.6 Customize starter content for the organization

The starter content — the standards, principles, and patterns this repository
ships with — was copied from another organization's architecture method.
The organization has not adopted any of it. Until it does, none of it may reach AuditBoard as a control
row, because a published standard is read by an auditor as a control the company
has asserted and will be asked to evidence.

The build enforces that for you. Every entity carries a lifecycle `status` drawn
from a fixed vocabulary, and only `Adopted` content becomes a control:

| Status | Meaning to a risk function | AuditBoard | SharePoint site | Static site | Backstage |
|---|---|---|---|---|---|
| `Adopted` | In force. A control the organization asserts. | Control row | Published | Published | Published |
| `Proposed` | Written and offered, decision not taken. | Excluded | Published, marked | Published, marked | Published, labelled |
| `Draft` | Incomplete. Not offered for a decision. | Excluded | Published, marked | Published, marked | Published, labelled |
| `Deferred` | Considered and deliberately not adopted. | Excluded, named | Withheld | Published, marked | Published, labelled |
| `Retired` | Was in force, no longer is. | Withdrawal row | Withheld | Published, marked | Not catalogued |

The inherited `status: Active` and `**Status**: Approved` values are aliased to
`Proposed`, not to `Adopted`. `Adopted` is a word that appears nowhere in the
copied content, so it can only arrive by someone typing it. Content declaring no
status defaults to `Draft`. Both cases produce a warning, never an error, so the
build keeps working while you make the decisions.

#### Adopting a standard

1. Open the standard under `standards/<domain>/`.
2. Set the real accountable group. `owner: EA` is a placeholder from the source
   method and will block adoption; use the organization's team that will answer for
   the control, for example `owner: Card Platform Engineering`.
3. Populate `evidence_types` with something an auditor can collect — `Link`,
   `Attestation`, `ReferenceId`. `None` blocks adoption.
4. Confirm `verification_summary` and `severity` say how the control is tested
   and how much it matters.
5. Change `status: Active` to `status: Adopted`.
6. Run `python .\scripts\verify.py`. If the standard is not ready, the quality
   gate fails with the specific defects, named per entity.

#### Deferring or drafting the rest

Set `status: Deferred` for content the organization has looked at and decided against,
and `status: Draft` for content nobody has assessed yet. `Deferred` is the
stronger evidence position: it records that a decision was taken. Leaving
content at the inherited `Active` is not neutral — it reads as `Proposed`, which
claims the standard has been offered for a decision it has not.

`standards/platform/PLAT-09_*.v1.md` is marked `Deferred` as a worked
example; `.../integration/INT-14_*.v1.md` already carried `status: Draft` and
shows the other path. Nothing is marked `Adopted`, deliberately: adopting starter
content on the organization's behalf would create exactly the asserted control the audit
objected to. The `Adopted` path is exercised in
`scripts/testing/publish/test_lifecycle_and_adoption.py`.

#### Seeing where you stand

Every build prints the adoption position and writes it to
`artifacts/doc_system/quality_report.v1.json` under `adoption`:

```text
[build] Adoption position
[build]   standards:  Adopted=… Proposed=… Draft=… Deferred=… Retired=…
[build]   … standard(s) adopted and exported as controls; … withheld.
[build]   … entity(ies) cannot be adopted until defects are fixed.
[build]     blockers: adopted_placeholder_owner=… adopted_no_evidence_type=…
```

Run a build to see the real figures. They are not reproduced here on purpose: an
adoption position copied into a document is a claim about what the organization asserts,
and a stale one is the worst kind of wrong.

To check a model without a full build:

```powershell
python -m docs_studio_publish.cli quality --model artifacts/doc_system/catalog/model.v1.json --config config/publish.config.json
```

Pass `--config` so the organization's vocabulary and placeholder lists apply; without
it the built-in defaults are used, which are stricter but not necessarily right.

#### Adjusting the policy

The `governance` section of `config/publish.config.json` owns
the vocabulary and the placeholder lists. Replace `placeholders.owner_groups`
with the organization's actual placeholder strings once real owning teams exist, and add
to `placeholders.text_patterns` (regular expressions) as you find other markers
left by the source method. Setting `placeholders.block_adoption` to `false`
downgrades every placeholder error to a warning — it exists for a migration
window, not as a resting state.

Other starter-content work:

1. Update organization names and references in `principles/`, `standards/` and `patterns/`
2. Adjust domain folder names only if you also update `publish.config.json`
3. Run a full build and review outputs before first publish

### 3.7 Approval rules and the baseline

`approval: require:` in `governance.yaml` says which sign-offs a status needs
on a record's present text. It takes two forms.

- **The list form** names the statuses that need a `board` sign-off, and is
  the form of the public governance repository:

  ```yaml
  approval:
    require: [Adopted, Deprecated]
  ```

- **The mapping form** names the kinds of sign-off each status needs:

  ```yaml
  approval:
    require:
      Proposed: [editorial, adoption_review]
      Adopted: [editorial, adoption_review, board]
      Deprecated: [editorial, adoption_review, board]
  ```

  A repository that does not switch to the mapping form behaves as before.

A status the rules do not name needs no sign-off, with one exception: an
in-force status (`Adopted` or `Deprecated`) that they do not name needs what
`Adopted` needs. So `require: [Adopted]` still holds a Deprecated record to a
`board` sign-off, as it always has. The quality gate, the baseline and the
`--adopt` check read this the same way.

`approval:` takes `require` and `requirements` only; any other key is an error.
`approval.requirements` says what counts as a record's requirements, by
heading name rather than number. The defaults are:

- a standard: the sections `Standard Statements`, `Applicability`,
  `Exceptions and Considerations` and `Verification & Evidence`, and the fields
  `title`, `severity`, `is_key_control`, `required_fields`, `evidence_types`
  and `verification_summary`;
- a pattern: the sections `When to use / when not to use`,
  `Standards & principles traceability`, `Architecture`, `Pattern steps`,
  `Required configuration / standards-aligned defaults`,
  `Verification / capture` and `Compliance notes / exceptions`, and no fields;
- any other kind of record has no requirements parts, so every change to it
  takes the full route.

A kind given no sections and no fields has no requirements parts either. A
record in which none of the configured sections is found is treated the same
way: its requirements fingerprint is its full-text fingerprint, so a change to
it cannot pass as minor. A section's heading line is part of what is
fingerprinted, so renumbering a required section is a change to the
requirements.

#### Kinds of sign-off

There are four kinds of sign-off: `editorial`, `adoption_review`, `board` and
`minor`. A status can require any of the first three. `approval.require`
refuses `minor`, because a minor sign-off carries other approvals over a
change rather than being one of them.

A `minor` sign-off (`--kind minor --amends <approval_sha256>`) amends a text that
already has a recorded `governance-signoff/2` approval. It carries that text's
approvals over to the present one, provided what the record requires is
unchanged. A chain of minor sign-offs carries them as far as every link keeps
the present text's requirements fingerprint. If what the record requires has
changed, nothing is carried and the change takes the full route. A minor
sign-off cannot amend baseline text, because baseline text has no recorded
approval.

Neither fingerprint includes what `derive` writes or the organization's own
settings, so a derived edit or filling in the organization's name changes
neither. A standard's section 5.1 counts as derived only where the repository
keeps a reference catalog (`paths.references`), and its section 5.2.2 only
where the standard names `related_standards`. Otherwise those sections are the
author's text, and an edit to them is a change.

#### Upgrading from format 1

A `governance-signoff/1` file has no kind and reads as `board`. It is matched
against the digest it was taken on, before derived text and organization
settings were left out. So an existing approval keeps standing until the
record's text changes, exactly as before the upgrade. A format 1 approval never
anchors a minor sign-off. New sign-offs are written as `governance-signoff/2`.
The baseline leaves out a record that already has sign-offs, so its approvals
are read as they stand.

#### The baseline

Records approved before the register took kinds keep the approvals each had at
the status it held then. `signoff baseline` records each record's full-text
fingerprint and its status once, in `register/baseline.v1.json`:

```bash
docs-studio-publish signoff baseline --governance-root <path>
```

Set `lifecycle: map:` in `governance.yaml` first. The baseline records each
record's status as it reads when the file is written, and the cover follows
that status. A record whose `Active` still reads as `Proposed` is baselined as
Proposed, and mapping `Active` to `Adopted` afterwards does not change its
entry.

Run it once, in the organization's own copy, when it switches to the mapping
form, and commit the file through a reviewed pull request. It refuses to run
when the file exists, because a baseline is written once and never added to.
It leaves out every record that already has a sign-off in the register: that
record is under the register's rules, and its approvals, format 1 included,
stand on their own.

A record whose present text still matches its entry is covered for the kinds
the rules require for the status in its entry, until its text changes. A record
baselined as Proposed has the Proposed kinds, one baselined as Adopted has the
Adopted kinds, and a record baselined as Draft has none, so raising it to
Adopted by hand still needs its sign-offs. `signoff list` shows which: for
example `baselined as Adopted: covers board until its text changes`, or
`baselined as Draft; covers no sign-off`. A decision on that same text that
turns a kind down ends the cover for that kind: a rejection, a deferral, or an
approval later revoked.

A baseline file or a sign-off file that does not read, or a baseline that names
an unknown record, exempts nothing. `signoff list` reports it, and the build's
quality gate fails on it with `signoff_register_invalid`, naming the file.

#### The `--adopt` check

`--adopt` goes with a board approval only; with any other kind it is refused.
`signoff record ... --adopt` checks the record before it writes anything. If a
check fails it says why, writes no sign-off and leaves the status as it was.

**The adoption bar,** under both forms. The record must already meet what the
build holds a record in force to: a named organization, a real owner, its
governance blocks, evidence and verification, requirement ids, a severity,
`effective_date` and `next_review_date`, and no value left unfilled. The
organization's name and the two dates can be filled in after the other
sign-offs without voiding them. A decision recorded without `--adopt` is not
held to this bar.

**The other sign-offs,** under the mapping form. Every kind `Adopted` needs,
other than the board's own, must cover the record's present text. When
`adoption_review` is one of them:

- It adopts a baseline record whose text is unchanged and whose entry carries
  the adoption review (it was baselined at a status whose rules include
  `adoption_review`, such as Proposed under the mapping above).
- Otherwise the board sign-off's `--reference` must be the reference of the
  submission's `adoption_review` sign-off. A live, approving `adoption_review`
  sign-off with that same reference must cover the record's present text,
  directly or through minor sign-offs.

If neither holds it says the present text is not the text its submission was
approved on, and that the later submission goes to the board. The text ARB
adopts is the text the submission's reviewer approved.

---

## 4. Day-to-Day Content Workflow

### 4.1 Create a branch

```powershell
git checkout main
git pull
git checkout -b feature/update-data-01-standard
```

### 4.2 Edit canonical source

Example: update a standard

```text
standards/data/DATA-01_data_ownership_*.v1.md
```

Use existing frontmatter and file naming patterns. Keep one standard per file where possible.

### 4.2a Browse the corpus, and edit the fields the build reads

```powershell
docs-studio-publish author
```

Starts a local surface on `127.0.0.1` and prints a URL carrying a token for that run. Open it in a browser -- Ctrl+click the printed URL in Windows Terminal -- and stop the surface with Ctrl+C. Nothing is launched for you: opening a browser means starting an external process, and this repository's rule is that those go through `run_hidden` or not at all.

It answers the questions that are hard to answer from a file tree: what exists, what a document renders to once its chunks are expanded, which lifecycle status each entity actually carries, and what specifically is preventing a standard from being adopted. Statuses inherited from the source material -- `Active`, `Approved`, `Draft` -- are not part of this repository's lifecycle vocabulary and are read as `Proposed`; the surface shows both values side by side so that translation is visible rather than surprising.

It also lets you fix what it reports. The editing surface is a **form over the model's fields** -- owner, evidence types, severity, verification summary, status and the rest -- because in this repository the frontmatter *is* the model: `parse_standard_file` reads thirteen fields out of frontmatter and only the statement out of the body. There is no prose editor; body text is still edited in your editor.

**A save changes one file in your working tree and nothing else.** No git command that writes is ever run, nothing is staged, nothing is published. Review the diff, run `python .\scripts\verify.py`, then commit and open a pull request exactly as before.

Every save gets one of three answers:

| Answer | When | What is written |
|---|---|---|
| **Saved** | The change parses back into an entity. Findings that remain come back as your work list. | The keys you changed, and only those |
| **Refused** | The change would corrupt the file or break the build: malformed YAML, an id that stopped matching the filename, a reference to a principle that does not exist, a digest that no longer matches the file on disk | Nothing |
| **Not adopted** | You set the status to `Adopted` while `quality`'s adoption check still returns blockers. The refusal names them and offers to save your other edits under the previous status | Nothing |

An unfinished draft always saves -- most of this corpus is unfinished, and a gate that refused drafts would make authoring impossible. What cannot be saved is anything that would fail the build, because the candidate is parsed back through the build's own parser before it is moved into place. The editor writes warnings and never errors.

Notes:

- **Only the keys you changed are rewritten.** A one-field change is a one-line diff: key order, quoting and the body are carried through untouched, because the diff is the audit trail.
- The surface refuses to start on `main`, `master` or `release/*`, since content reaches those through a pull request. `--allow-branch` buys browsing and **not** writing: on a protected branch it starts read-only, says so in the header, and refuses every save. There is no flag that turns writing back on.
- It binds loopback only and there is no flag to change that. Requests must carry the run's token and come from a loopback `Host`; a save must additionally carry an `Origin` naming this surface.
- A save carries the `sha256` of the bytes it was written against and is refused if the file changed underneath, so an edit made in your IDE while the page was open is not silently overwritten.
- Chunks under `chunks` are readable and not writable: a chunk carries no model fields, and changing one changes every document that includes it. Patterns have no form, because a pattern's metadata is a definition list in its body rather than frontmatter.
- Run a build first if you want it to read `artifacts/doc_system/catalog/model.v1.json`. Without one it parses the working tree, which is slower and is reported in the header.
- `--check` runs the guards, reads the corpus, prints what it would serve, and exits without binding a socket.

To take `APP-01` from blocked to adopted: open it, read the two items under *Gaps for a control record*, click one to jump to the field that closes it, set `owner` to a real group and add an evidence type, save (it saves, with whatever findings remain), then set the status to `Adopted` and save again.

### 4.3 Build locally

```powershell
python .\scripts\build_single_source_doc_system.py
```

With Pandoc (recommended for branded exports):

```powershell
python .\scripts\build_single_source_doc_system.py --with-pandoc
```

Branded PDF additionally needs a CSS paged-media engine, because the PDF is
rendered from the same `export.css` as the HTML export. Both it and Pandoc are
pinned in one place, and this is how you read the pins:

```powershell
python -m docs_studio_publish.toolchain --verify --json
```

That prints what
`docs/single_source/export_templates/export_toolchain.v1.json` declares and what
is installed, and exits non-zero when they disagree. Install the declared
versions:

```powershell
choco install pandoc --version=<the declared version> -y --allow-downgrade
npm install -g pagedjs-cli@<the declared version>
```

**Do not copy a version number out of any document, including this one.** The
declaration owns them, the pipeline reads the same file, and a number written
into prose is a second thing that can be wrong. The pin matters because
`pagedjs-cli` chooses the browser that renders every PDF — its version fixes a
Puppeteer release, which fixes a Chrome for Testing build — so an unpinned
install would change the renderer without review. The declaration is covered by
`presentation_sha256`, so bumping it requires governance approval.

The first install downloads roughly 150 MB of Chrome for Testing and can take
several minutes on a slow connection. It is a one-off: the browser lands in
`~/.cache/puppeteer` and later installs reuse it. CI caches that directory,
keyed on the pinned version, so only a cache miss pays the download.

Without it, PDF silently used to downgrade to a plain unstyled reportlab
rendering. The build now names the route it took for every format, for example
`Export routes: docx=pandoc, html=pandoc, pdf=pandoc:pagedjs-cli`, and prints a
warning block when a requested pandoc export fell back. Add `--strict-exports`
to turn that warning into a build failure (exit code 3); the pipeline always
does, local builds do not, so authoring still works without the engine
installed.

WeasyPrint is opt-in only and is not in the automatic engine search. Reaching it
takes `DOCS_STUDIO_PDF_ENGINE=weasyprint`, and on Windows it will then fail to
import against GTK libraries pip cannot supply.

The build stops with exit code 2 if the content quality gate finds errors, and it
does so before writing documents or catalogs. Read the reported findings and fix
the authored markdown. If you need to see partial output while content is still
in progress, add `--skip-quality-gate` locally — but never in the pipeline.

### 4.4 Validate before opening a PR

```powershell
python -m docs_studio_publish.cli quality `
  --model .\artifacts\doc_system\catalog\model.v1.json

python -m docs_studio_publish.cli validate `
  --package-dir .\artifacts\doc_system\sharepoint_package `
  --json

python -m docs_studio_publish.cli dry-run `
  --target sharepoint `
  --config .\config\publish.config.json `
  --package-dir .\artifacts\doc_system\sharepoint_package `
  --json
```

All should return `"ok": true`.

If the change affects downstream consumers, dry-run those targets too:

```powershell
foreach ($t in @('site','backstage','auditboard')) {
  python -m docs_studio_publish.cli dry-run `
    --target $t `
    --config .\config\publish.config.json `
    --model .\artifacts\doc_system\catalog\model.v1.json `
    --output-dir .\artifacts\doc_system\${t}_published
}
```

### 4.5 Commit source only

```powershell
git add standards/data/DATA-01_*.md
git status    # confirm artifacts/ is NOT staged
git commit -m "Update DATA-01 data ownership standard"
git push -u origin feature/update-data-01-standard
```

**Never commit `artifacts/`.** It is git-ignored and rebuilt by CI.

### 4.6 Open pull request

In Azure DevOps, open a PR to `main`.

---

## 5. Governance Approval Workflow

### When is management approval required?

Whenever the PR changes **what gets published**, or touches a governed folder:

- The published content changed (any standard, principle, or pattern text)
- The rendered document text changed
- The export templates or CSS changed
- Any file under `{principles,standards,patterns}/**`
  or `documents/**`, `chunks/**`, `fragments/**`, `templates/**`, `branding/**` or `pipelines/**` changed
- The comparison against `main` could not be made

The important consequence: **a code change can require governance approval.** A
fix to the build script or an edit to a shared chunk can rewrite the text of
every standard without touching a governed folder, and the gate now catches it.
Refactoring that leaves published output identical does not require approval.

### What happens on a PR

```text
1. Pipeline collects changed paths
2. Pipeline builds and validates package
3. Pipeline fingerprints this build
4. Pipeline builds main in a worktree and fingerprints it
5. If published output changed, or a governed path changed:
     a. Dry-run publish package
     b. GovernanceApproval stage waits on the Azure DevOps Environment check
     c. An optional Teams card notifies approvers and links them to it
     d. Approver decides in Azure DevOps; the decision is read back from the
        approvals API and recorded in approval history
     e. Gate passes only on Approve + matching commit, hash, and fingerprint,
        and only when requester and approver are different principals
6. PR can merge when pipeline succeeds
```

The decision lives in Azure DevOps. The Teams card is a notification and carries
no authority; if its flow URL is unset, or the post is refused, the run records a
`GOVERNANCE NOTE:` and stays green, and approvers use the Azure DevOps
notification instead.

**The `Validate` stage may not finish `SucceededWithIssues`.** This is the
constraint that ties the three stages together, and it is invisible in any single
file. On a pull request, that stage's run is the only carrier of the approval to
the merge build, which downloads its evidence with
`allowPartiallySucceededBuilds: false`. Two things set that state — a
`task.logissue type=warning`, and a `continueOnError: true` task that fails — so
both are banned on that path for any condition the design treats as normal. An
absent Teams flow, a missing retention-lease permission, and a baseline that
cannot be built are all normal. They report as notes and the run stays green.

The download stays strict rather than being relaxed, because its job is to reject
a run where something genuinely *unexpected* happened.
`scripts/testing/approval/test_validate_stage_result.py` reconstructs the whole
`Validate` path from the YAML — inline steps, the templates they use, and the
PowerShell they invoke — and fails on any new warning or `continueOnError` unless
it is registered with a reason.

Build warnings still exist elsewhere and are still right where they are: a
redirected publish and an expiring credential both raise one. None of those call
sites is reachable from `Validate`, and a test asserts that too.

### Approver actions

| Action | Meaning |
|--------|---------|
| **Approve** | Merge allowed for this exact commit |
| **Approve + comment** | Merge allowed; comments are advisory |
| **Reject + comment** | Merge blocked; dev must fix and push again |

There is no third button. If changes are required before merge, the approver must **Reject**.

An approver cannot approve their own request. Requester and approver are compared
three ways — `same`, `different`, `unresolved` — and only `different` passes. An
identity the comparison cannot resolve is a refusal, not a pass, so an unfamiliar
identity format can never quietly become a self-approval. Overriding this needs
two independent keys: a declared break-glass block in the evidence *and*
`--allow-break-glass` on the command. The pipeline never passes the flag.

### Resubmission after rejection

```text
1. Manager rejects with comments
2. Developer reads comments (also in approval history)
3. Developer edits source files in the same branch
4. Developer pushes new commit
5. Pipeline starts new approval cycle (revision 2)
6. Prior rejection comments appear in the new approval request
7. Manager approves
8. Gate passes for the new commit only
```

### Approval audit trail

Evidence is stored per PR and commit:

```text
approval_evidence/pr-{pullRequestId}-{commitSha}.json
approval_evidence/pr-{pullRequestId}/approval_history.json
```

Do not overwrite these files manually.

### How long the evidence lasts

Pipeline artifacts inherit the project's default retention, typically thirty
days, which is shorter than a records-retention obligation by years. Two things
extend it, and they cover different horizons:

* The pipeline places a **retention lease** on each run, so a pull request that
  stays open for months still finds its own approval evidence when it merges.
  This lives inside Azure DevOps and is measured in months.
* Each production publish appends to a **publication register**, which is copied
  to a records library. This is what an auditor is given, and it is readable with
  a browser and a spreadsheet.

To answer *"what standards were published as of 30 June"*, open the register's
`index.csv`, find the last row on or before that date, and open the population
file it names. Full instructions, including how to check the register has not
been altered, are in
[`publication_register.md`](publication_register.md#1-for-the-auditor-answering-the-population-question).

> The durable copy needs a SharePoint library and a retention label that do not
> exist yet. Until they do, every publish reports the archive as unconfigured and
> the register survives only as a pipeline artifact. The checklist is
> [here](publication_register.md#5-what-a-human-has-to-do-first).

---

## 6. Exporting Artifacts

Generated outputs live under `artifacts/doc_system/`. They are not in git — you export them explicitly.

### 6.1 Local build export (most common)

After build:

```powershell
python .\scripts\build_single_source_doc_system.py --with-pandoc
```

Key outputs:

| Path | Contents |
|------|----------|
| `artifacts/doc_system/catalog/model.v1.json` | Normalized governance model |
| `artifacts/doc_system/quality_report.v1.json` | Content quality findings from the gate |
| `artifacts/doc_system/site/index.html` | Browseable HTML catalog |
| `artifacts/doc_system/documents/` | DOCX, PDF, MD exports |
| `artifacts/doc_system/sharepoint_package/` | Upload-ready bundle + manifest |
| `artifacts/doc_system/build_summary.v1.json` | Build metadata and hashes |

Consumer targets are generated on demand rather than by the build, into whatever
`--output-dir` you pass:

| Target | Typical output dir | Contents |
|--------|--------------------|----------|
| `site` | `artifacts/doc_system/site_published/` | Multi-page HTML site for a document library |
| `backstage` | `artifacts/doc_system/backstage_published/` | `catalog-info.yaml` entities + TechDocs |
| `auditboard` | `artifacts/doc_system/auditboard_published/` | `controls.csv`, `control_requirements.csv`, `framework_crosswalk.csv`, `controls.json` |

### 6.2 Zip the export for download or archival

```powershell
$stamp = Get-Date -Format "yyyyMMdd-HHmm"
$dest = ".\exports\doc_system-$stamp.zip"
New-Item -ItemType Directory -Path .\exports -Force | Out-Null
Compress-Archive -Path .\artifacts\doc_system\* -DestinationPath $dest -Force
Write-Host "Exported to $dest"
```

Use this to:

- Move a build to a machine without the full repo
- Archive a release snapshot
- Attach to a change record

### 6.3 Export SharePoint package only

```powershell
$stamp = Get-Date -Format "yyyyMMdd-HHmm"
Compress-Archive `
  -Path .\artifacts\doc_system\sharepoint_package\* `
  -DestinationPath ".\exports\sharepoint_package-$stamp.zip" `
  -Force
```

### 6.4 Export from Azure DevOps pipeline

Add a pipeline step after build (optional):

```yaml
- publish: $(Build.SourcesDirectory)/artifacts/doc_system
  artifact: doc-system-build
  displayName: Publish build artifacts
```

Download from the pipeline run → Artifacts tab.

### 6.5 Publish to SharePoint (live export)

After merge to `main` (and approval if governed content changed):

```powershell
$secureSecret = Read-Host "SharePoint client secret" -AsSecureString
$env:SHAREPOINT_CLIENT_SECRET = [System.Net.NetworkCredential]::new("", $secureSecret).Password
try {
  python -m docs_studio_publish.cli publish `
    --config .\config\publish.config.json `
    --package-dir .\artifacts\doc_system\sharepoint_package `
    --json
}
finally {
  Remove-Item Env:\SHAREPOINT_CLIENT_SECRET -ErrorAction SilentlyContinue
}
```

Publish evidence is written to:

```text
artifacts/doc_system/sharepoint_package/publish_evidence/publish.json
```

Keep this file with change records for audit.

### 6.6 Verify a tenant before publishing site pages

Publishing governance content as modern SharePoint site pages, rather than as
uploaded documents, depends on six behaviours of Entra and SharePoint that only
a real tenant can settle — whether the narrow `Sites.Selected` grants suffice,
whether the client assertion is accepted as constructed, and whether the
navigation and home-page writes are authorized. Before the first live site-page
publish in a new tenant, run the verification command against a scratch site:

```powershell
# Read-only. Creates nothing. Always run this first.
python -m docs_studio_publish.cli verify-tenant `
  --config .\config\publish.config.json `
  --site-url https://contoso.sharepoint.com/sites/gov-scratch

# Write phases, on a scratch site you own. Creates and then removes one page.
python -m docs_studio_publish.cli verify-tenant `
  --config .\config\publish.config.json `
  --site-url https://contoso.sharepoint.com/sites/gov-scratch `
  --write --report .\artifacts\tenant_verification.json
```

Exit 0 means every assumption held. Exit 1 means one was refuted; read
`actions` in the report. **Exit 2 means scratch artifacts remain on the site
and must be deleted by hand** — the report names each one exactly.

`docs/sharepoint_tenant_verification.md` is the full runbook: prerequisites,
the permissions to request, how to choose a scratch site, every failure mode,
and the text to hand a tenant admin when a grant is missing.

### 6.7 Publish to a scratch or non-production site

`config/publish.config.json` is tracked, so redirecting a
publish by editing it costs a commit, a PR, and a governance approval. Use the
flags instead — they work on `dry-run` and `publish`:

```powershell
python -m docs_studio_publish.cli dry-run --target sharepoint_site `
  --config .\config\publish.config.json `
  --model .\artifacts\doc_system\catalog\model.v1.json `
  --site-url https://contoso.sharepoint.com/sites/gov-scratch
```

`--tenant-id` and `--client-id` are available too, but only alongside
`--site-url`: a redirect must move the destination, never only the credential.

Any redirect **forces the run to be recorded as `non_production`** — in the
banner it prints, in the command result, and in publish evidence — so a
redirected run can never be mistaken later for the production publish of record.
Ask for the configured production target and you get no banner on stderr and
`production` in evidence. The distinction is always visible.

A section can refuse to be redirected (`allow_target_override: false`), and can
restrict where redirects may point (`override_allowed_site_prefixes`). See
`docs/publish_targets.md` for the fields and
`docs/decisions/0003-non-production-publish-targeting.md` for why it works this
way.

### 6.8 Check the publishing certificate before it expires

Certificate credentials expire, and nothing in Entra or SharePoint warns a
service principal. Publishing works perfectly until the date and then stops.

```powershell
python -m docs_studio_publish.cli check-credential `
  --config .\config\publish.config.json
```

Exit `0` healthy, `1` already expired, `4` unreadable, `5` inside the warning
window (30 days by default; `--warning-days 90` asks a wider question).
`dry-run` and `publish` also warn inside the window and record
`target.credential_expiry` in evidence, but a warning on a build that goes green
is not monitoring — run this on a **schedule** and let exit 5 fail the run.

Rotation runbook: section 13 of `docs/sharepoint_tenant_verification.md`. It
also covers the case where the right answer is to stay on client-secret auth and
not hold a private key at all.

---

## 7. Managing Content Over Time

### 7.1 Adding a new standard

1. Copy an existing standard file in the correct domain folder as a template
2. Assign a new ID (e.g. `DATA-12`)
3. Fill frontmatter: title, owner, status, version, derived principles, references
4. Write the standard body; use chunks for shared governance sections
5. Build and validate locally
6. PR → Teams approval (governed path) → merge
7. Publish to SharePoint

### 7.2 Updating an existing standard

1. Edit the source markdown file only
2. Bump version in frontmatter if this is a material change
3. Rebuild
4. PR with clear description of what changed and why
5. Teams approval → merge → publish

Do not create a second file for the same standard ID unless you are intentionally superseding with a new filename/version pattern.

### 7.3 Retiring or deferring a standard

Prefer status changes in frontmatter (`Adopted` → `Retired`, or `Proposed` →
`Deferred`) over deleting files. Deletion removes traceability, and it also
removes the evidence that a control was closed out rather than forgotten: a
`Retired` standard produces a withdrawal row for AuditBoard, whereas a deleted
one simply stops appearing.

1. Update status and add a short retirement note in the document
2. Rebuild — the model will reflect the new status
3. Governed PR + approval
4. Publish so SharePoint reflects retirement

### 7.4 Reorganizing folders

If you move standards between domain folders:

1. Update `config/publish.config.json` if globs change
2. Move files with `git mv` to preserve history
3. Search for cross-references in other standards/patterns
4. Full rebuild and validation
5. Expect a large governed PR — coordinate with approvers

### 7.5 Updating shared chunks

Chunks affect many documents.

1. Edit `chunks/...`
2. Run build
3. Review impact — multiple outputs may change from one chunk edit
4. PR may or may not require Teams approval (chunks are outside governed folders)
5. Still run full validation before merge

### 7.6 Versioning convention (recommended)

Use frontmatter fields consistently:

- `version` — document version (e.g. `v1.1`)
- `status` — one of `Adopted`, `Proposed`, `Draft`, `Deferred`, `Retired`. An
  inherited `Active` or `Approved` is aliased to `Proposed` and the authored word
  is kept in `status_declared`; nothing becomes `Adopted` by accident
- `owner` / `owner_group` — accountable team

Include governance chunks in formal standards:

- `{{chunk:cross.governance.version_control_record.v1}}`
- `{{chunk:cross.governance.approval_record.v1}}`

Teams approval evidence + publish evidence serve as the audit trail for approved releases.

---

## 8. Backstage Over Time

Backstage is a **consumer**, not a source of truth.

```text
Repo canonical markdown
  -> build model (model.v1.json)
  -> backstage target generates catalog entities + per-pattern TechDocs
  -> Backstage instance reads the generated location
```

Entities are generated, not maintained. When governance content changes:

1. Change the authored markdown and rebuild
2. Regenerate the target output; entity metadata and links follow automatically
3. Register the generated catalog location in your Backstage instance once
4. Do not hand-edit generated entities, and do not author standards in Backstage

See `backstage/README.md` for import notes.

---

## 8a. AuditBoard Over Time

AuditBoard is also a consumer. The `auditboard` target exports a control catalog
in which each standard becomes a control and each individual requirement becomes
a testable row.

Control identity is stable: control IDs derive from standard IDs through
`control_id_prefix`. Keep standard IDs stable and AuditBoard history stays
attached to the right control. Renaming a standard ID breaks that linkage, so
retire and supersede instead.

`control_type` and `control_frequency` are set during AuditBoard onboarding, not
derived from governance content.

---

## 9. Recommended Release Cadence

### Continuous (small changes)

- Feature branch → PR → Teams approval (if governed) → merge
- Publish to SharePoint after merge
- Suitable for individual standard updates

### Scheduled (batch releases)

- Collect approved PRs over a sprint/month
- Merge to `main`
- Run one publish to SharePoint
- Export zip archive for records
- Notify stakeholders

### Emergency fix

- Short-lived branch, minimal edit, expedited Teams approval
- Merge and publish immediately
- Document in PR description and approval comments

---

## 10. Roles

| Role | Responsibility |
|------|----------------|
| **Content author** | Edit `principles/`, `standards/` and `patterns/`, build locally, open PR |
| **Domain owner** | Review accuracy of standards in their domain |
| **EA leadership / manager** | Teams approve/reject governed changes |
| **Platform engineer** | Maintain pipeline, environments, SharePoint config, secrets, credential rotation |
| **Backstage admin** | Import/update catalog seed assets |

---

## 11. Routine Commands Cheat Sheet

```powershell
# Setup: pinned Python set, then the pinned Node diagram toolchain
python -m pip install --require-hashes -r requirements\build.txt
python -m pip install --require-hashes -r requirements\dev.txt
python -m pip install --no-deps --no-build-isolation -e .
npm ci

# Check the export toolchain the way the pipeline does, with the same code
python -m docs_studio_publish.toolchain --verify --json

# Browse the corpus and edit frontmatter to close adoption gaps (loopback, working tree only)
python -m docs_studio_publish.cli author

# Build
python .\scripts\build_single_source_doc_system.py --with-pandoc

# Build the way the pipeline does: fail if an export loses its branding
python .\scripts\build_single_source_doc_system.py --with-pandoc --strict-exports

# Run the content quality gate
python -m docs_studio_publish.cli quality --model .\artifacts\doc_system\catalog\model.v1.json

# Fingerprint what this build would publish
python -m docs_studio_publish.approval_cli fingerprint --model .\artifacts\doc_system\catalog\model.v1.json --repo-root . --package-dir .\artifacts\doc_system\sharepoint_package

# List publish targets
python -m docs_studio_publish.cli targets

# Validate package
python -m docs_studio_publish.cli validate --package-dir .\artifacts\doc_system\sharepoint_package --json

# Dry-run SharePoint paths (no credentials)
python -m docs_studio_publish.cli dry-run --target sharepoint --config .\config\publish.config.json --package-dir .\artifacts\doc_system\sharepoint_package --json

# Generate a consumer target (no credentials)
python -m docs_studio_publish.cli publish --target auditboard --config .\config\publish.config.json --model .\artifacts\doc_system\catalog\model.v1.json --output-dir .\artifacts\doc_system\auditboard_published

# Verify tenant behaviour before the first site-page publish (read-only)
python -m docs_studio_publish.cli verify-tenant --config .\config\publish.config.json --site-url https://contoso.sharepoint.com/sites/gov-scratch

# Redirect a run to a scratch site without editing tracked config (forces non_production)
python -m docs_studio_publish.cli dry-run --target sharepoint_site --config .\config\publish.config.json --model .\artifacts\doc_system\catalog\model.v1.json --site-url https://contoso.sharepoint.com/sites/gov-scratch

# Is the publishing certificate about to expire? (0 ok, 1 expired, 4 unreadable, 5 expiring)
python -m docs_studio_publish.cli check-credential --config .\config\publish.config.json

# Live publish to SharePoint (credentials required)
python -m docs_studio_publish.cli publish --target sharepoint --config .\config\publish.config.json --package-dir .\artifacts\doc_system\sharepoint_package --json

# Is the durable evidence archive configured and reachable?
python -m docs_studio_publish.register_cli preflight --config .\config\publish.config.json --probe --json

# The published population of adopted standards as of a date
python -m docs_studio_publish.register_cli population --register-dir .\artifacts\publication_register --as-of 2026-06-30 --output population.csv --json

# Recompute every digest and link in the publication register
python -m docs_studio_publish.register_cli verify --register-dir .\artifacts\publication_register --json

# Verify everything, in one process: mermaid, links, tests, diagrams, build, PDF
python .\scripts\verify.py

# Export zip
Compress-Archive -Path .\artifacts\doc_system\* -DestinationPath .\exports\doc-system.zip -Force
```

---

## 12. Troubleshooting

| Problem | Likely cause | Fix |
|---------|--------------|-----|
| Build exits with code 2 | Content quality gate found errors | Read the findings, fix the authored markdown, rebuild |
| Standard statement empty in output | Section heading not recognized | Use `## Standard Statements` with authored bullet items |
| Validate fails on bundle hash | Artifacts manually edited or stale build | Rebuild from clean source |
| Dry-run fails | Missing manifest file or bad path | Run full build first |
| Unknown publish target | Target name misspelled | Run `docs_studio_publish.cli targets` |
| Target fails on missing config | No `publishing.<target>` section | Add the section to the build config |
| Approval gate fails after manager approved | New commit pushed after approval | Manager re-approves latest commit |
| Approval gate fails with hash mismatch | Build on agent differs from approval request | Re-run pipeline on same commit |
| Approval required on a code-only PR | The change alters published output | Expected. Review the reported reasons and approve, or make the change output-neutral |
| Every PR reports `baseline_unavailable` | Target branch predates the fingerprint modules | Resolves once this change merges to the target branch |
| Approval gate fails with fingerprint mismatch | Content changed after approval was granted | New approval cycle on the current content |
| Publish fails auth | Missing/wrong `SHAREPOINT_CLIENT_SECRET` | Check Azure DevOps secrets and app registration |
| Site-page publish returns 403 after listing pages fine | Graph site grant does not cover page content | Run `verify-tenant --write` on a scratch site; the report names the grant to escalate |
| SharePoint REST rejects the token as "unsupported app only token" | Token came from a client secret; REST requires certificate auth | Switch `credential_type` to `certificate`; see `docs/sharepoint_tenant_verification.md` |
| `verify-tenant` exits 2 | Scratch page, nav node, or home page survived cleanup | Delete each item listed under `cleanup.manual_cleanup` by hand before re-running |
| Publish fails naming a certificate expiry date | The certificate expired; both Graph and REST tokens come from it | Rotate: section 13 of `docs/sharepoint_tenant_verification.md`. To publish pages meanwhile, switch to `client_secret` with `navigation_mode: in_page` |
| `check-credential` or a publish exits 5 | Certificate is inside its expiry warning window | Rotate now, during the overlap window while the current key still works |
| `check-credential` exits 4 | The credential could not be read at all — missing PEM, wrong path, thumbprint-only config | Not a pass. Fix the path, or accept that a thumbprint-only credential's expiry is invisible to this tool |
| `--tenant-id` rejected as needing `--site-url` | A redirect that moves the credential but not the destination would write to production with an unreviewed app | Expected. Add `--site-url` naming the scratch site |
| Redirect refused naming `allow_target_override` | The section is pinned as unredirectable | Intended. Unpinning it is a reviewed change to the config file |
| Redirect refused naming `override_allowed_site_prefixes` | The destination is outside the reviewed list of legal scratch sites | Open a PR to add the prefix, or use a listed destination |
| Evidence says `unrecognized_config_keys` | A config key nothing reads — a typo, or a key removed in a later version | Remove it or correct it; it is doing nothing |
| Teams card never arrives | `TEAMS-NOTIFICATION-FLOW-URL` unset, or the flow returned an error | Look for `GOVERNANCE NOTE:` in the step log and on the run summary. The run stays green on purpose — a warning here would cost the approval its carrier. Approve from the Azure DevOps run, which is the authority either way |
| `Publish` stops at "Resolve the pull request that produced this commit" | The commit was pushed straight to `main`, so no approval exists to consume | Expected, and the control working. Revert the push and land the change through a pull request |
| `Find the commit that was last published` fails with "could not be found" | The environment does not exist, or the build service identity cannot see it | Create it, or give that identity the Reader role on it |
| `Publish` stops at "Confirm the approval with Azure DevOps" | This content differs from what was last published, and no run of the pull request was approved | If an earlier merge is still publishing, or stopped before its upload, get that one published first, then start a **new run** on `main`; re-running the failed stage keeps the old answer. Otherwise the content was never approved: land a change that goes through approval |
| `Publish` stops at "Check that nothing newer has been published" | Another run published after this one compared itself, or this is an older run. A run that failed after its upload counts, because its content is live | Expected. Start a new run on `main`. To go back to older content, revert the change through a pull request |
| `Publish` waits and runs no step | Another run is publishing, and publishes take turns | Expected. It starts when the other one ends |
| Re-running a failed `Validate` fails again on an artifact that already exists | A run keeps what its first attempt published, and the names in `Validate` are fixed | Start a new run instead of re-running the stage |
| `Publish` refuses with `promotion_approval_mismatch` | The evidence does not match the approval Azure DevOps recorded. `mismatched` in the output names the fields | Treat it as tampering until you know otherwise. Compare the approved run with the pull request's pipeline file |
| `Publish` reports the content is not what was approved | The bundle rebuilt on `main` differs from the approved fingerprint | Check whether anything merged after the approval; if so, a new approval cycle is required |
| "Recorded no approval" / approver missing | The approvals API was called without `$expand=steps`, or the job token cannot read approvals | The step fails closed. Confirm the build service identity may read the project's approvals |
| Two PRs conflict on same standard | Concurrent edits | Rebase, resolve git conflict, new approval cycle |
| DOCX/PDF quality poor | Pandoc not installed | Install Pandoc and use `--with-pandoc` |
| Build reports `pdf=fallback` and ~2 KB PDFs | No CSS paged-media engine on PATH | Install the version `python -m docs_studio_publish.toolchain --verify` names, then rebuild |
| Pipeline fails at `Verify export toolchain` | Pandoc or the PDF engine did not survive its install step | Read the named install step in the same job; the message says which tool is missing |
| `Install CSS PDF engine` is slow on one run | Chromium cache miss, so Puppeteer re-downloaded the browser | Expected after a pinned-version bump or cache expiry; the next run hits the cache |
| Build exits with code 3 | `--strict-exports` set and an export downgraded | Install the engine named in the warning block, or drop the flag locally |
| Toolchain check reports `DRIFTED` | An installed renderer is not the declared one | Install the declared version. A renderer nobody pinned rendered that document |
| `DOCS_STUDIO_PDF_ENGINE=weasyprint` fails with `libgobject-2.0-0` | WeasyPrint needs GTK native libraries pip cannot install | Use the declared engine. WeasyPrint is opt-in only and is not selected automatically |
| Diagram render fails naming `mermaid-cli` | The Node toolchain is not installed | `npm ci` at the repository root. Not `npm install` |
| `Retain this run's evidence` records a `GOVERNANCE NOTE:` | The build identity may not set retention leases | Grant it; see the setup checklist. The run stays green deliberately — a warning here would break the approval hand-off — and the evidence keeps only the project default retention until the grant lands |
| Publish succeeded but no register record | The run was not a completed production publish | Read `attempts/`; it names the reason. A redirected or partial run is never a publication |
| `Publish` fails with "has not been recorded in the publication register" | The run could not find the earlier register, or it did not download whole | If the upload went through, the content is live. Re-run the failed job, which publishes the same content again and records it |
| `Publish` succeeds with issues at "Report what the register does not hold" | Either this was the first publish, or an earlier run deployed and the register says nothing about it | The message says which. Check that a first publish really is the first. For a missing run, look for its record in its artifacts and in the evidence archive. See [`publication_register.md`](publication_register.md#which-register-a-publish-continues) |

---

## 13. Related Documentation

- `docs/setup_checklist.md` — **every portal step a human must perform, in order,
  with who does it and what breaks until they have.** Start here for a new
  deployment
- `docs/architecture.md` — architecture and data flow, with diagrams
- `docs/repository_structure.md` — folder layout
- `docs/developer_guide.md` — architecture and extension points
- `docs/single_source/README.md` — chunk and builder details
- `docs/sharepoint_publish_runbook.md` — SharePoint setup
- `docs/sharepoint_tenant_verification.md` — verifying tenant behaviour before the first site-page publish
- `docs/teams_approval_workflow.md` — Teams + Azure DevOps approval
- `docs/publish_package_contract.md` — manifest and evidence contract
- `docs/single_source/schemas/model.v1.schema.json` — canonical model contract
- `docs/publish_targets.md` — target reference and how to add a destination
- `docs/publication_register.md` — evidence retention, and answering the population question as of a date
- `CONTRIBUTING.md` — PR checklist
