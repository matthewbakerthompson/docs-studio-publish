# Docs Studio Publish

Exportable Docs Studio publishing utilities and starter governance repository for building, validating, dry-running, and publishing standards, patterns, principles, and supporting documentation.

## What Is Included

- `docs_studio_publish/`: reusable Python package.
- `docs_studio_publish/targets/`: one module per publish destination (SharePoint document library, SharePoint site pages, offline static site, Backstage, AuditBoard).
- `docs_studio_publish/model.py`: the canonical model contract and its schema validator.
- `docs_studio_publish/quality.py`: the content quality gate that runs before anything is published.
- `docs_studio_publish/lifecycle.py`: the governed status vocabulary that decides what CardWorks asserts as a control.
- `docs_studio_publish/fingerprint.py`: reproducible fingerprints that drive approval from published output.
- `docs_studio_publish/register.py`: the tamper-evident publication register, written after a publish and read by nothing that gates one.
- `docs_studio_publish/credentials.py`: the two app-only credential types, client secret and certificate.
- `DocsStudio/EAFoundations/`: source governance content organized by principles, standards, and patterns.
- `docs/EAFoundations/`: generated/reference EA foundation catalogs used by the build pipeline.
- `docs/single_source/`: build configuration, reusable chunks, fragments, schemas, glossary, and export templates.
- `scripts/build_single_source_doc_system.py`: builds the canonical model, HTML site, DOCX/PDF/HTML document outputs, and SharePoint package.
- `scripts/template_engine.py`: resolves variables, chunks, fragments, and lightweight frontmatter.
- `scripts/sharepoint_connector.py`: legacy-compatible wrapper for existing automation.
- `backstage/`: curated Backstage catalog, entity, template, and TechDocs seed assets.
- `docs/single_source/schemas/model.v1.schema.json`: JSON Schema for the canonical model.
- `docs/single_source/export_templates/export_toolchain.v1.json`: the pinned Pandoc and PDF-engine versions, covered by `presentation_sha256`.
- `examples/doc_system_config.sample.json`: publish-settings sample for every target.
- `docs/setup_checklist.md`: everything a human has to do in a portal before any of this works. **Start here for a new deployment.**
- `docs/sharepoint_publish_runbook.md`: setup and operating runbook.
- `docs/architecture.md`: architecture and data flow, with diagrams.
- `docs/decisions/`: decision records, one per decision worth defending later.
- `docs/operations_guide.md`: day-to-day content, export, approval, and publishing workflow.
- `docs/publish_package_contract.md`: manifest, CLI, and evidence contract.
- `docs/publish_targets.md`: target reference and how to add a destination.
- `docs/sharepoint_site_publishing_research.md`: why the browsable site publishes as real SharePoint pages, the permission analysis, and what could not be verified.
- `docs/teams_approval_workflow.md`: the Azure DevOps Environment approval gate for governed content changes, and the Teams card that notifies it.
- `docs/publication_register.md`: how evidence outlives the pipeline, and how an auditor answers the population question.
- `docs/repository_structure.md`: content structure and generated-output guide.
- `docs/developer_guide.md`: maintainer architecture, workflows, extension points, and pitfalls.
- `CONTRIBUTING.md`: contributor setup, test commands, and PR checklist.
- `NOTICE.md`: attribution and permitted-source notice for the original repository.
- `scripts/testing/`: the unit suite, discovered by directory rather than by list.
- `scripts/verify.py`: the single verification entry point — mermaid, links, tests, diagrams, build, PDF extraction, in one process.
- `azure-pipelines/governance-approval.yml`: the three-stage governance pipeline — `Validate`, `GovernanceApproval`, `Publish`.
- `azure-pipelines/credential-expiry-check.yml`: the scheduled publishing-credential expiry check.

## Attribution

This repository includes functionality and content copied and adapted with permission from Matthew Baker Thompson's `ArchitectureMethod` repository. See `NOTICE.md`.

### Relationship to ArchPort

This repository was **split out of** `ArchitectureMethod` ("ArchPort"), and the
two are already integrated. Reading this repository on its own gives a
misleading picture of what exists, so the facts are stated here rather than left
to be discovered.

- **ArchPort has a full authoring application.** `ui/docs_studio.html`,
  `ui/docs_studio.js` and `ui/docs_studio.css`, served by
  `scripts/archport_studio_server.py`, are a Docs Studio editor built on Quill,
  with markdown round-tripping, chunk reuse, document creation from templates, a
  metadata guard, on-demand exports, and a `POST /api/docs/file` endpoint that
  writes standards back to disk.
- **The integration predates this repository.** ArchPort's
  `scripts/sharepoint_connector.py:51` imports `docs_studio_publish.cli` and
  forwards to it, so ArchPort's server already consumes this package as a
  library for SharePoint publishing, and has since before this repository
  existed.
- **This repository has no editor. That is a known gap, not a design choice.**
  Authoring here means editing markdown in an IDE. Nothing about that is
  deliberate, and any claim that it is should be treated as wrong: extracting
  the editor from ArchPort is planned work, not a decision already taken
  against.

One correction worth making explicitly, because the opposite was previously
implied: **branded DOCX, PDF and HTML exports are not new here.** ArchPort
already drove pandoc with the same `reference.docx` and `export_template.html`.
What this repository adds on top of them is the **pinned toolchain**, the
**rendered diagrams**, and the **export-route reporting** that names which route
each format actually took.

[`docs/inherited_system_comparison.md`](docs/inherited_system_comparison.md) is
the full audit of what each side has, what was duplicated, and where the
boundary should be.

## Install

Three toolchains. Python produces the content, Pandoc renders the branded
documents, and Node renders the PDFs and the diagrams.

### Python

Python 3.11 or later, in a virtual environment. The dependency set is pinned
exactly and hash-checked, so install the lock files rather than resolving ranges:

```powershell
python -m pip install --require-hashes -r requirements\build.txt
python -m pip install --require-hashes -r requirements\dev.txt
python -m pip install --no-deps --no-build-isolation -e .
```

Those are the same commands the pipeline runs, in the same order. Do not
`pip install -e .` on its own — it works, and it resolves versions from ranges,
which is the behaviour the lock files exist to remove.

The lock files are split by what a stage actually needs.
`requirements\dev.txt` is the developer and `Validate` set: everything the code
imports, plus the document exporters and the test tooling.
`requirements\runtime.txt` is the shorter set the `GovernanceApproval` and
`Publish` stages install — no `python-docx` and no `reportlab`, and therefore no
`lxml` and no `Pillow` in the stage that holds the tenant credential.
`requirements\build.txt` pins pip, setuptools and wheel so the editable install
never fetches an unpinned build backend.

Certificate-based SharePoint authentication is an optional extra,
`certificate-auth`. `requirements\dev.txt` already includes it, because the test
suite exercises it; a client-secret deployment needs nothing extra.

### Pandoc and the PDF engine

Both versions are pinned in exactly one place, and the pipeline reads the same
file rather than carrying its own copy:

```powershell
python -m docs_studio_publish.toolchain --verify --json
```

That prints what
[`docs/single_source/export_templates/export_toolchain.v1.json`](docs/single_source/export_templates/export_toolchain.v1.json)
declares and what is installed, and exits non-zero when they disagree. **Read the
declaration for the versions**; no version number is repeated in prose anywhere
in this repository, because a second copy is a second thing that can be wrong.

```powershell
choco install pandoc --version=<the declared version> -y --allow-downgrade
npm install -g pagedjs-cli@<the declared version>
```

The pin matters because it selects the renderer: `pagedjs-cli` is Chromium plus
a Paged.js polyfill, and its version decides the browser build behind every
published PDF. The declaration is covered by `presentation_sha256`, so bumping it
requires governance approval. The first install downloads roughly 150 MB of
Chrome for Testing into `~/.cache/puppeteer` and later installs reuse it.

The PDF is rendered from the same `export_template.html` and `export.css` as the
HTML export, so the two cannot drift — and a change to either affects both. The
build invokes the engine itself, on the HTML pandoc produced, rather than handing
pandoc a `--pdf-engine`.

Without these tools the build still produces documents, but DOCX and PDF drop to
the Python fallback exporters (`python-docx` and `reportlab`, from the
`build-docs` extra), which write plain unstyled text with none of the branding: a
PDF of roughly two kilobytes instead of a rendered document. The build names the
route each format took, for example
`Export routes: docx=pandoc, html=pandoc, pdf=pandoc:pagedjs-cli`, records it
under `export_routes` in `build_summary.v1.json`, and warns when a requested
branded export fell back. Add `--strict-exports` to turn that warning into a
build failure (exit code 3). The pipeline always does; local builds do not, so
authoring works without the toolchain installed.

WeasyPrint is **opt-in only**. It is not in the automatic engine search and
nothing selects it by accident; reaching it takes
`DOCS_STUDIO_PDF_ENGINE=weasyprint`, and on a stock Windows machine it will then
fail to import against GTK libraries pip cannot supply. See
[`docs/decisions/0001-pdf-export-engine.md`](docs/decisions/0001-pdf-export-engine.md)
for why `pagedjs-cli` and not WeasyPrint, wkhtmltopdf, or a LaTeX engine.

### Node

Node 20 or later, and `npm ci` at the repository root:

```powershell
npm ci
```

`package.json` and `package-lock.json` pin the diagram toolchain — `mermaid-cli`
and `puppeteer` — with an integrity hash per package. Use `npm ci`, not
`npm install`: `ci` installs exactly what the lock says, `install` may rewrite
it.

`pagedjs-cli` is deliberately **absent** from `package.json`, and its absence is
load-bearing: its version is governed and lives only in the export toolchain
declaration, so no second file can disagree about which renderer paginates every
published PDF. A test fails if one appears. See
[`docs/decisions/0004-node-build-toolchain.md`](docs/decisions/0004-node-build-toolchain.md).

## Build The Docs System

```powershell
python .\scripts\build_single_source_doc_system.py
```

For Pandoc-backed DOCX/PDF/HTML exports:

```powershell
python .\scripts\build_single_source_doc_system.py --with-pandoc
```

To build the way the pipeline does, failing if any export lost its branding:

```powershell
python .\scripts\build_single_source_doc_system.py --with-pandoc --strict-exports
```

Outputs are written under:

```text
artifacts/doc_system/
```

The build writes `artifacts/doc_system/catalog/model.v1.json`, the canonical model
that every publish target reads. Authored markdown is the source of truth; the
model is the contract.

## The Content Quality Gate

The build validates the model against its schema and then runs a content quality
gate. Errors fail the build with exit code 2 **before** any document or catalog is
written, so a broken parse cannot reach a published artifact. Warnings are
reported and do not block.

```powershell
python -m docs_studio_publish.cli quality --model .\artifacts\doc_system\catalog\model.v1.json
```

Add `--warnings-as-errors` to hold content to the stricter bar, or build with
`--skip-quality-gate` to inspect outputs locally while content is still in
progress. Never skip the gate in the pipeline.

To see what stands between each entity and adoption, add `--adoption-report`:

```powershell
python -m docs_studio_publish.cli quality --model .\artifacts\doc_system\catalog\model.v1.json --adoption-report
```

It lists every principle, standard and pattern with its status, the authored
file that defines it — read from the model's `source_path`, not guessed from the
filename — and either the specific reasons it could not be adopted today or
`no gaps for a control record`. It reports only: the gate's verdict and exit code
are unchanged by it. With `--json` the same rows travel under `adoption_gaps`.
`--report <path>` is a different thing and still writes the full JSON report.

## Publish Targets

Each destination is a target behind one interface. List what is available:

```powershell
python -m docs_studio_publish.cli targets
```

| Target | Produces | Needs |
| --- | --- | --- |
| `sharepoint` | Uploads the built document bundle to a document library | package, network |
| `sharepoint_site` | Creates and updates real modern SharePoint site pages via Microsoft Graph | model, network |
| `site` | Offline multi-page HTML governance site, for preview and archival | model, output dir |
| `backstage` | Catalog entities plus per-pattern TechDocs | model, output dir |
| `auditboard` | Control, requirement, and crosswalk CSV/JSON export | model, output dir |

The two SharePoint targets need credentials; the other three do not. Note that
`sharepoint_site` takes `--model` and **no** `--output-dir`, because its
destination is the tenant rather than a directory.

Generated targets write to disk and need no credentials:

```powershell
python -m docs_studio_publish.cli publish --target site --config .\docs\single_source\doc_system_config.v1.json --model .\artifacts\doc_system\catalog\model.v1.json --output-dir .\artifacts\doc_system\site_published
```

Swap `--target` for `backstage` or `auditboard`. Every target supports `dry-run`
with the same arguments, which reports the planned files without writing them.

Target settings live under `publishing.<target>` in the build config, so adding a
destination never touches another one's configuration.

### Validate A Package

```powershell
python -m docs_studio_publish.cli validate --package-dir .\artifacts\doc_system\sharepoint_package --json
```

### Dry Run

```powershell
python -m docs_studio_publish.cli dry-run --target sharepoint --config .\docs\single_source\doc_system_config.v1.json --package-dir .\artifacts\doc_system\sharepoint_package --json
```

Dry-run validates the local package and writes evidence without SharePoint credentials or network calls.

### Publish The Browsable Site As SharePoint Pages

`sharepoint_site` publishes the governance catalog as real modern SharePoint pages
through the Microsoft Graph `sitePages` API: one page per principle, standard and
pattern, plus a landing page, three section indexes, and a page per domain. It
reads `--model` and takes no `--output-dir`.

```powershell
python -m docs_studio_publish.cli dry-run --target sharepoint_site --json `
  --config .\docs\single_source\doc_system_config.v1.json `
  --model .\artifacts\doc_system\catalog\model.v1.json
```

The dry run never writes to the tenant. With credentials it reports every page as
a create or an update; without them it still reports the full page set and its
content hash, so content is reviewable on a branch with no tenant.

```powershell
$env:SHAREPOINT_CLIENT_SECRET = "<from the secret store>"
python -m docs_studio_publish.cli publish --target sharepoint_site `
  --config .\docs\single_source\doc_system_config.v1.json `
  --model .\artifacts\doc_system\catalog\model.v1.json `
  --evidence .\artifacts\doc_system\publish_evidence\sharepoint_site.json
```

The permission ask is staged. Request the Microsoft Graph **application**
permission `Sites.Selected` with a site-scoped `write` role first, and escalate
to the tenant-wide `Sites.ReadWrite.All` only if page writes fail; both need
tenant admin consent. The tool reports which of the two failure modes it saw, so
the escalation can be asked for with evidence rather than a guess.

#### Credential types

`credential_type` in the target's config section selects the app-only credential:

| Value | Reaches | Setup |
| --- | --- | --- |
| `client_secret` (default) | Every page operation: create, update, publish | A secret in the environment variable named by `credential_env_var` |
| `certificate` | The same, plus site chrome navigation and the site home page | A certificate on the app registration, plus the `certificate-auth` extra |

SharePoint's own REST API refuses app-only tokens issued from a secret, which is
why navigation and the home page need a certificate. Graph does not, which is why
pages do not. With a certificate there is no secret to export — the PEM comes
from `certificate.private_key_path`, or from the environment variable named by
`certificate.private_key_env_var` on a build agent:

```powershell
$env:SHAREPOINT_CERT_PEM = Get-Content -Raw C:\ProgramData\ea-governance\publisher.pem
python -m docs_studio_publish.cli publish --target sharepoint_site `
  --config .\docs\single_source\doc_system_config.v1.json `
  --model .\artifacts\doc_system\catalog\model.v1.json
```

Site chrome also needs a **SharePoint API** permission with the `manage` role,
granted separately from the Graph permissions above. Whether that role is
sufficient is unverified: Microsoft documents no mapping from these endpoints to
site roles.

On a client-secret deployment, navigation and the home page stay a one-time
manual task for a site owner, and asking for them in config is a dry-run error
rather than a silent skip.

Nothing here has run against a real tenant, including the authentication. Read
`docs/sharepoint_site_publishing_research.md` before a first live publish: it
separates what is documented by Microsoft from what is only attested by
practitioners, and lists what could not be verified — including whether Entra
accepts the client assertion as constructed.

### Live Publish

Both SharePoint targets read the client secret from the environment variable named
by `credential_env_var` in their own config section, `SHAREPOINT_CLIENT_SECRET` by
default. Never commit it. `sharepoint_site` reads a PEM instead when its
`credential_type` is `certificate`; no config key can hold key material inline,
and the key is loaded lazily, never serialized, and never present in a plan, an
evidence file, or an error — those carry the key's source, `file:<path>` or
`env:<NAME>`, and nothing more.

See `docs/sharepoint_publish_runbook.md` for Azure app registration assumptions, safer secret handling, and troubleshooting.

Generated output is byte-stable: the same model produces identical bytes on
Windows and Linux, so content hashes taken at approval still match at publish
time.

## Content Lifecycle

Every principle, standard, and pattern carries a `status` from a closed
vocabulary: `Adopted`, `Proposed`, `Draft`, `Deferred`, `Retired`. Only `Adopted`
content reaches AuditBoard as a control row, because a published standard is read
by an auditor as a control the company has asserted and will be asked to
evidence.

The starter content was copied from another organization's architecture method.
Its inherited `Active` and `Approved` values are aliased to **`Proposed`**, never
to `Adopted` — `Adopted` is a word that appears nowhere in the copied content, so
it can only arrive by someone typing it. What was withheld is evidenced rather
than merely absent: `excluded_standards.csv` lists what was not exported and why,
and `withdrawn_controls.csv` names controls to close out.

The vocabulary, its aliases, and the placeholder lists that block adoption are
configurable from the top-level `governance` section of the build config. A
`publishing.<target>.governance` block overrides it for one target; nothing ships
with one. See `docs_studio_publish/lifecycle.py` and
[`docs/operations_guide.md`](docs/operations_guide.md#36-customize-starter-content-for-cardworks).

## Governance Approval

Approval binds to what gets published, not to which files a pull request touched.
The pipeline fingerprints the build, fingerprints the merge target, and requires
approval when the published content, the rendered document text, or the export
templates and pinned renderers changed — or when a governed content folder
changed.

This means a code change can require governance approval. A build-script fix or a
shared-chunk edit can rewrite the text of every standard without touching a
governed folder, so path-based detection alone would publish it unreviewed.
Refactoring that leaves output identical needs no approval.

The bundle hash cannot serve this purpose, because DOCX and PDF exports embed
build timestamps and so differ between builds of identical content. The
fingerprint is three digests — `content_sha256`, `render_sha256`,
`presentation_sha256` — combined into `combined_sha256`. See
`docs_studio_publish/fingerprint.py`.

```powershell
python -m docs_studio_publish.approval_cli fingerprint `
  --model .\artifacts\doc_system\catalog\model.v1.json `
  --repo-root . `
  --package-dir .\artifacts\doc_system\sharepoint_package
```

**The approval authority is an Azure DevOps Environment check**, on the
`GovernanceApproval` stage. A Teams card notifies approvers and links them to it;
nothing a flow returns is trusted, and the card is optional. Approval is bound to
commit SHA, bundle hash, and publication fingerprint, and the `Publish` stage
recomputes the fingerprint before it uploads anything.

Segregation of duties is enforced on the identities in the evidence: requester
and approver are compared three ways — `same`, `different`, `unresolved` — and
only `different` passes. `unresolved` is a refusal rather than a pass, and is not
waivable. A break-glass path exists and needs **two independent keys**: the
evidence must declare it with a justification, ticket, authorizing person and
expiry, *and* the caller must pass `--allow-break-glass`. The pipeline never
passes it.

See `docs/teams_approval_workflow.md` for the environments, checks, variable
groups, branch policy, and evidence contract, and
[`docs/setup_checklist.md`](docs/setup_checklist.md) for what a human must create
before any of it runs.

## Evidence That Outlives The Build

Two horizons, because pipeline artifacts inherit a retention measured in days and
a records obligation is measured in years.

The pipeline places an Azure DevOps **retention lease** on each run, so a pull
request open for months still finds its own approval evidence when it merges.

Each production publish appends to a **publication register**: an immutable,
digest-chained record per publication, plus the population of adopted standards
at that moment, archived to a SharePoint library under a Purview retention label.
This is what an auditor is given, and it is readable with a browser and a
spreadsheet.

**The register is a record and never a control input.** Nothing in `approval.py`
or `ado_approval.py` imports it, and no gate reads it. The dependency runs one
way: `register_cli` imports `evaluate_promotion`, so writing a record re-runs the
gate's own rule rather than substituting for it. That property is asserted by a
test, not left as an intention, because a durable and trusted-looking register is
a far more attractive thing to substitute for a recomputation than an evidence
file ever was.

See [`docs/publication_register.md`](docs/publication_register.md) and
[`docs/decisions/0005-evidence-retention-and-the-publication-register.md`](docs/decisions/0005-evidence-retention-and-the-publication-register.md).

## Developer Documentation

- **Standing this up for the first time? Read `docs/setup_checklist.md`.** It is
  the ordered list of everything a human has to do in a portal, who can do each
  item, and what breaks — or silently does nothing — until they have.
- Start with `docs/architecture.md` for how the system fits together, with diagrams.
- Use `docs/operations_guide.md` for day-to-day content, export, approval, and publishing workflow.
- Use `docs/publish_targets.md` when adding or changing a publish destination.
- Read `docs/sharepoint_site_publishing_research.md` before changing how SharePoint pages are rendered or authenticated.
- Read `docs/decisions/` before revisiting a decision it already records, such as the PDF export engine.
- Use `docs/developer_guide.md` for architecture and maintenance guidance.
- Use `CONTRIBUTING.md` for day-to-day branch, build, test, and PR workflow.
- Use `docs/repository_structure.md` when adding or reorganizing standards, patterns, principles, chunks, or templates.

### Other commands worth knowing

```powershell
# Every tenant assumption this code makes, tested against a scratch site
python -m docs_studio_publish.cli verify-tenant --config .\docs\single_source\doc_system_config.v1.json --site-url <scratch site>

# Is the publishing credential about to expire? Run this on a schedule, not on publish
python -m docs_studio_publish.cli check-credential --config .\docs\single_source\doc_system_config.v1.json

# Redirect a run away from production without editing tracked config; forces non_production
python -m docs_studio_publish.cli dry-run --target sharepoint_site --config .\docs\single_source\doc_system_config.v1.json --model .\artifacts\doc_system\catalog\model.v1.json --site-url <scratch site>

# The publication register: is the archive reachable, does it verify, what was published as of a date
python -m docs_studio_publish.register_cli preflight --config .\docs\single_source\doc_system_config.v1.json --probe --json
python -m docs_studio_publish.register_cli verify --register-dir .\artifacts\publication_register --json
python -m docs_studio_publish.register_cli population --register-dir .\artifacts\publication_register --as-of 2026-06-30 --output population.csv
```

## Backstage

Catalog entities and TechDocs for standards, patterns, and principles are
**generated** by the `backstage` target from `model.v1.json`. Do not hand-edit
them; change the authored markdown and rebuild.

The `backstage/` folder holds only the assets that are not derived from the model:

- `catalog/`: Backstage location descriptors.
- `templates/`: scaffolder template seed assets.
- `techdocs/`: TechDocs wrapper content.

Governance artifacts are modeled as `Resource` entities owned by `Group`
entities, with traceability from standard to principle expressed through
`dependsOn`. The generated Backstage sandbox runtime from the source repository
is intentionally excluded; point a Backstage location at the generated output or
import it into an existing instance.

See `backstage/README.md` for notes on Scaffolder template files that contain pre-render YAML/template expressions.

## AuditBoard

The `auditboard` target exports the standards catalog as a control catalog:

- `controls.csv`: one row per standard, mapped to control fields.
- `control_requirements.csv`: one row per individual requirement, classified as
  `must`, `should`, or `may`, because AuditBoard tests requirements rather than
  whole documents.
- `framework_crosswalk.csv`: control-to-external-framework mappings.
- `controls.json`: the same data for API-based import.

Owner and risk vocabulary is translated through `owner_map` and `risk_rating_map`
in the target config. `control_type` and `control_frequency` are deliberately not
inferred from governance content and should be set during AuditBoard onboarding.

## Collibra

Collibra is not implemented. The canonical model already carries the fields an
asset import would need, so if Collibra becomes a required consumer, add a
`collibra` target module rather than exporting from documents. Treat it as a new
target, not a new pipeline.

## Verify

One command, one process, the whole cycle:

```powershell
python .\scripts\verify.py
```

It runs the mermaid parse check, the internal link check, the full pytest suite,
the diagram render, the `--with-pandoc` build, and PDF content extraction, then
prints a single report naming every phase and everything it skipped.

Exit codes: `0` verified, `1` a phase failed, `2` the content quality gate, `3` a
branded export downgraded under `--strict-exports`, `4` a phase could not run,
`5` the PDF was not rendered by the pinned engine.

Phases can be excluded (`--skip-build`, `--skip-diagrams`, `--skip-tests`,
`--only tests`) and the report says which ones were, but the default is the full
cycle and that is what to run before opening a pull request.

The test suite is discovered from `scripts/testing/`, so a new test file is
picked up with no list to update. To run one module while iterating:

```powershell
python -m pytest scripts\testing\publish\test_targets.py -v
```
