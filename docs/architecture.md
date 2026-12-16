# Docs Studio Publish Architecture

> **Where the content is.** Since 2026-12-02 the governance content lives in its own
> repository, `architecture-governance-method`, and this repository holds only the
> toolchain ([decision 0007](decisions/0007-governance-content-lives-in-its-own-repository.md)).
> Content paths below -- `principles/`, `standards/`, `patterns/`, `chunks/`,
> `config/publish.config.json` and the rest -- are paths in that repository, and the
> commands run from its root with this toolchain installed.

How governance content is authored once, validated, approved, and delivered to
every consuming system.

- Audience: architects, platform engineers, and reviewers who need to understand
  or extend the system.
- For day-to-day operation see [`operations_guide.md`](operations_guide.md).
- For adding a destination see [`publish_targets.md`](publish_targets.md).
- For why the browsable site publishes as SharePoint pages, and what that costs,
  see [`sharepoint_site_publishing_research.md`](sharepoint_site_publishing_research.md).
- For the approval gate in depth see [`teams_approval_workflow.md`](teams_approval_workflow.md).
- For how evidence outlives the pipeline see
  [`publication_register.md`](publication_register.md).
- For what a human must create in a portal before any of this runs, see
  [`setup_checklist.md`](setup_checklist.md).
- For decisions recorded on their own, such as the PDF export engine, see
  [`decisions/`](decisions/README.md).
- For the local authoring surface, `author`, see section 4.2a of
  [`operations_guide.md`](operations_guide.md).

### A note on the diagrams

The diagrams below are mermaid fences, and the fence is the source of truth.
Azure Repos renders mermaid natively, so a reader browsing this file in the
repository sees the rendered diagram with nothing to install and nothing to keep
in sync.

`python .\scripts\tools\render_mermaid.py` renders the same fences to PNG under
`artifacts/diagrams/`. That is a **local readability aid** — a way to open a
diagram at a size you can actually read, and to confirm a change to a fence still
renders. The PNGs are gitignored, no document links to them, and nothing in the
published package contains one. Do not add image links to this file: it would
put a second representation of every diagram beside the first, where the two can
disagree, and the image would be broken for every reader until someone
remembered to commit a binary. See
[`decisions/0004-node-build-toolchain.md`](decisions/0004-node-build-toolchain.md).

## 1. Design Principles

Four decisions shape everything else.

**Author once, derive everything.** Markdown under `principles/`, `standards/` and `patterns/` is
the only source of truth. Documents, sites, catalogs, and control exports are all
derived. Nothing is maintained in two places.

**One contract, many consumers.** The build produces a single canonical model.
Every destination reads that model rather than re-parsing documents, so consumers
cannot disagree about what a standard says.

**Fail before publishing, not after.** Schema validation and a content quality
gate run before any artifact is written. A broken parse stops the build instead
of propagating into a risk system.

**Approve output, not diffs.** Governance approval binds to what would be
published, measured by reproducible fingerprints, not to which files a pull
request happened to touch.

## 2. System Context

```mermaid
flowchart TD
    authors["Domain Owners
    and Architects"] -->|"author markdown"| repo["Governance Repository
    architecture-governance-method
    content, registers, sign-offs"]

    repo --> build["Build, in this toolchain
    scripts/build_single_source_doc_system.py"]
    build --> model["Canonical Model
    model.v1.json
    principles, standards, patterns
    each with a governed status"]

    model --> tSharePoint["sharepoint"]
    model --> tSpSite["sharepoint_site"]
    model --> tSite["site"]
    model --> tBackstage["backstage"]
    model --> tAudit["auditboard"]
    model --> tOscal["oscal"]

    tSharePoint --> cSharePoint["SharePoint Document Library
    DOCX / PDF / HTML bundle
    files people download and attach"]
    tSpSite --> cSpSite["SharePoint Site Pages
    real pages via Graph
    what readers browse"]
    tSite --> cSite["Offline HTML Site
    preview, no-tenant review, archival"]
    tBackstage --> cBackstage["Backstage Catalog
    entities and TechDocs"]
    tAudit --> cAudit["AuditBoard
    control catalog
    Adopted content only"]
    tOscal --> cOscal["Any GRC tool
    OSCAL catalog
    Adopted content only"]
```

SharePoint appears twice because it holds two different kinds of thing. Formal
documents are files that people download, print, and attach to audit evidence, so
they go to a document library. The browsable catalog is something people read in a
browser, so it is published as real SharePoint pages. The `site` target renders
the same catalog to disk, but as a preview and archival copy rather than the
destination a reader is sent to.

Not every target is delivered by the pipeline. The `Validate` stage generates
the `site`, `backstage`, `auditboard` and `oscal` outputs as pipeline
artifacts, for Backstage and the GRC tool to import. The `Publish` stage
uploads only the SharePoint document bundle, then writes the publication
register to the evidence archive. SharePoint site pages are published from the
command line (`publish --target sharepoint_site`).

The whole governance system is drawn in
[`diagrams/system/`](diagrams/system/README.md): the people, the approval path,
the consumers, what has to be configured in Azure DevOps and Entra ID, and the
planned Word intake. Those pictures come from a Terrane model and two Mermaid
files kept beside them, and the same folder is in the governance repository.
The fences in this document stay the source of truth for what they show.

Authored content dominates the repository, which is why the authoring experience
and the approval gate matter more than the size of the codebase suggests.

Counts are deliberately absent from the diagram, and from this document
generally. Every one of them — file counts, page counts, entity counts, warning
counts — is a number somebody would have to maintain by hand against a system
that already reports it, and a number maintained by hand is wrong within the
week. The live figures are in `artifacts/doc_system/quality_report.v1.json` and
`build_summary.v1.json`, which the build rewrites on every run. Where a number
below survives, it is because it states a rule rather than a measurement.

## 3. The Canonical Model

The model is the contract between authoring and every consumer. It is versioned
(`schema_version`, currently `3.0.0` — see
[`model.py`](../docs_studio_publish/model.py)) and validated against
[`single_source/schemas/model.v1.schema.json`](single_source/schemas/model.v1.schema.json).
The major bump to `2.0.0` is the lifecycle change described below: `status`
stopped being free text and became a closed vocabulary, which redefines a field
existing consumers read. The major bump to `3.0.0` renamed the standard field
that carried the retired fast-path-gate terminology to `is_key_control`. Which
standards carry the flag did not change; the name did, to the one the AuditBoard
export already published it under. A consumer still reading the old name now
reads nothing, and the major version is how it finds that out.

```mermaid
flowchart TD
    subgraph sources["Authored Sources"]
        principles["Principles
        markdown"]
        standards["Standards
        markdown, 8 domains"]
        patterns["Patterns
        markdown"]
        chunks["Shared chunks
        and fragments"]
        config["publish.config.json"]
    end

    sources --> parse["Parse and resolve
    frontmatter, chunk markers,
    section extraction"]

    parse --> model["model.v1.json"]

    model --> mPrinciples["principles[]
    id, title, statement,
    supports_standard_ids"]
    model --> mStandards["standards[]
    id, title, statement,
    statement_items, severity,
    owner_group, evidence_types,
    derived_principle_ids,
    status, status_declared"]
    model --> mPatterns["patterns[]
    id, name, summary,
    satisfies_standard_ids"]
    model --> mTrace["traceability
    principle_to_standards
    principle_to_patterns
    standard_to_patterns"]
```

Three model details carry disproportionate weight.

`statement_items` preserves each authored requirement individually rather than
only as joined prose. Control catalogs map one requirement to one testable row,
so the individual items are what downstream risk systems actually need.

`traceability` is computed once, centrally. Without it, each target would derive
relationships independently and drift.

`status` and `status_declared` are the pair that decides what the organization asserts.
They are the subject of the next section.

### The content lifecycle

A `status` field always existed. What did not exist was a **vocabulary**: the
field held whatever the authoring template happened to say, and the AuditBoard
target filtered on `status == "active"`. That is a sharper exposure than it
looks, because the inherited standards do not declare *nothing* — every one of
them declares `Active`, and the patterns declare `Approved`. The pipeline was
reading a sentence-shaped assertion made by a **different organization** as
the organization having adopted a control.

[`lifecycle.py`](../docs_studio_publish/lifecycle.py) closes that with a closed
vocabulary and an auditable translation.

| Status | Means | Reaches AuditBoard as |
|---|---|---|
| `Adopted` | An affirmative act by the organization. In force. | A control row |
| `Proposed` | Complete enough to review; no decision taken. | Nothing — listed in `excluded_standards.csv` |
| `Draft` | Being authored, not fit to review. The default. | Nothing — listed in `excluded_standards.csv` |
| `Deferred` | Considered and deliberately not adopted. | Nothing — listed in `excluded_standards.csv` |
| `Retired` | Was in force and no longer is. | A row in `withdrawn_controls.csv` |

Two properties do the real work, and neither is incidental.

**`Adopted` is spelled with a word that appears nowhere in the inherited
content**, so no copied value can be mistaken for an organization's decision. It can
only arrive by someone typing it.

**`Active` and `Approved` alias to `Proposed`, not to `Adopted`.** The source
method's assertion survives as "someone thinks this is ready", which is what it
honestly is here, and stops short of "The organization asserts this control". The
authored value is preserved in `status_declared`, so a report can show that a
standard saying `Active` was read as `Proposed` — the translation stays visible
in the artifact rather than only in the code that performed it.

Everything is configurable from the `governance` section of the build config,
because the organization may well decide `Active` is its own word for adoption. One
thing is refused rather than honoured: a configuration whose default status
equals its adopted status, which would make every unstated entity an asserted
control with no author having said so.

Absence and exclusion are not the same thing, which is why `excluded_standards.csv`
and `withdrawn_controls.csv` exist. Omission alone leaves an auditor unable to
tell a standard that was withheld from one that was never written. Those two
files make the gap between the content set and the control set **visible rather
than inferred**, and `withdrawn_controls.csv` in particular is an explicit
instruction to close a control out rather than a disappearance AuditBoard has to
interpret.

Targets must not invent their own status logic. Use `is_adopted`, `is_retired`,
and `status_of`, which apply the configured policy including any alias table the
organization has added. A target that string-compares `status == "Active"` will
silently match nothing.

### Schema versioning

Additive fields are a minor bump and safe for existing consumers. Removing or
redefining a field is a major bump, and the schema and
[`model.py`](../docs_studio_publish/model.py) change together. The lifecycle
change above is why the contract is at `2.0.0`.

## 4. Build And Quality Gate

```mermaid
flowchart TD
    start(["Build starts"]) --> parse["Parse authored markdown
    resolve chunks and frontmatter"]
    parse --> buildModel["Assemble model.v1.json"]
    buildModel --> schema["Validate against
    model.v1.schema.json"]

    schema -->|"invalid"| failSchema(["Exit non-zero
    model_validation_error"])
    schema -->|"valid"| quality["Content quality gate"]

    quality --> qDecide{"Errors?"}
    qDecide -->|"Yes"| failQuality(["Exit code 2
    nothing written"])
    qDecide -->|"No, warnings only"| render["Render outputs"]

    render --> docs["documents/
    MD, DOCX via pandoc,
    HTML and PDF from the same
    export_template.html + export.css"]
    render --> pkg["sharepoint_package/
    bundle plus manifest"]
    render --> catalogs["catalog/ and
    reference CSV"]
    render --> report["quality_report.v1.json"]
```

The gate ordering is deliberate. It runs **before** any artifact is written, so a
failed build leaves the previously committed catalogs untouched. Errors block;
warnings report. `quality_report.v1.json` carries the live counts, including the
adoption position: how many entities are adopted, and for the rest, the specific
defects blocking adoption named per entity.

The gate exists because of a real defect. The build originally looked for a
section heading named `Standard Statement` while authored files use the plural
`Standard Statements`, so the statement of **every standard** resolved to an
empty string and published that way. Blank statements are now a build-stopping
error.

| Check | Severity | Rationale |
|-------|----------|-----------|
| Blank statement or title | Error | Publishes an empty requirement |
| Missing or duplicate ID | Error | Breaks identity in every consumer |
| Unresolved template marker | Error | Leaks `{{...}}` into published text |
| Dangling traceability reference | Error | Broken links in site and catalog |
| Count mismatch | Error | Model is internally inconsistent |
| Missing verification summary | Warning | Reduces auditability |
| Missing evidence types | Warning | Weakens control testing |
| Standard with no supporting pattern | Warning | No documented route to compliance |

### The PDF is an HTML/CSS artifact

Worth stating explicitly, because it constrains anyone editing either file: the
PDF and the HTML export are rendered from the **same** `export_template.html`
and `export.css`. Pandoc produces the HTML, and the build then hands that HTML to
a CSS paged-media engine, `pagedjs-cli`, which is Chromium plus a Paged.js
polyfill. A change to the template or the stylesheet therefore changes both
outputs, and a change made to fix one can break the other. That coupling is the
point: the alternative engines that do not consume CSS would have forked PDF
branding away from HTML permanently. See
[`decisions/0001-pdf-export-engine.md`](decisions/0001-pdf-export-engine.md) for
the engine comparison and why the rejected options were rejected.

The build spawns the engine itself rather than passing pandoc a `--pdf-engine`.
Pandoc would spawn it with flags of its own choosing, outside the windowless
launch this repository uses everywhere else, and npm installs a Node CLI on
Windows as a batch shim whose execution routes through `cmd.exe`. Invoking it
directly lets the build resolve the shim to its underlying `node` entry point and
keep the interpreter — and its console window — out of the process tree.

WeasyPrint is **opt-in only**. It is not in the automatic engine search; reaching
it requires `DOCS_STUDIO_PDF_ENGINE=weasyprint`. It used to be reachable
automatically, which turned a clean "no PDF engine installed" message into a
native-library import error on any machine where something had put a
`weasyprint` executable on `PATH`.

Neither pandoc nor the PDF engine is a Python dependency, so neither can be
guaranteed present. The build therefore does not assume a route — it reports the
one it took for each format, for example
`Export routes: docx=pandoc, html=pandoc, pdf=pandoc:pagedjs-cli`, records the
same structure under `export_routes` in `build_summary.v1.json`, and prints a
warning block naming any format that fell back to a Python exporter.
`--strict-exports` turns that warning into a build failure with exit code 3.

The flag is off locally and on in the pipeline, and that asymmetry is
deliberate. Authoring has to work on a machine with no toolchain installed;
publishing unbranded two-kilobyte PDFs as governance evidence must not be
something a green build can hide. The fallback route is real and still shipping
documents — `python-docx` and `reportlab` emit plain unstyled text — so silence
about which route ran was the actual defect.

### The renderers are pinned, and the pin is a governed input

The PDF a reader receives is a function of the engine that rendered it. Paged.js
runs on the Chromium build its Puppeteer dependency downloads, so the pinned
`pagedjs-cli` version decides every page break, widow, and margin box; pandoc's
version decides the DOCX and the intermediate HTML the PDF is paginated from.

Neither version is derivable from repository content, so neither can reach
`content_sha256` or `render_sha256`. Bumping one used to restyle every published
document with no digest moving, and therefore no governance approval.

[`single_source/export_templates/export_toolchain.v1.json`](single_source/export_templates/export_toolchain.v1.json)
closes that by being an authored render input like `export.css`: it is covered by
`presentation_sha256`, so a bump moves the fingerprint and demands approval. The
pipeline reads its pins rather than carrying its own copy, so the two cannot
drift apart, and the loader rejects unknown keys rather than ignoring them —
renderer identity and version belong in it, cache directories and timeouts do
not. Adding an operational setting would quietly widen what needs governance
approval, so it fails loudly instead.

The pipeline definition itself is deliberately **not** a covered path. It would
work, and it would also demand governance approval for every timeout and artifact
rename in a long YAML file. Reviewers asked to approve changes that alter nothing
a reader sees learn to approve without reading, which costs more than the gap it
closes.

### Dependencies are split by what a stage can do

The Python dependency set is not one list. It is a core plus three extras, and
the split is a least-privilege argument rather than a tidiness one.

| Set | Holds | Installed by |
|---|---|---|
| Core | Two packages: a YAML parser and an HTTP client | everything |
| `build-docs` | `python-docx` and `reportlab`, the fallback exporters | the document build |
| `certificate-auth` | `cryptography`, for signing the JWT client assertion | certificate deployments and the test suite |
| `dev` | pytest, and the PDF reader the verification cycle uses | developers and `Validate` |

`python-docx` and `reportlab` were core and were moved out. They are needed by
exactly one stage, and they carry the two largest native-code surfaces in the
whole set: `reportlab` pulls Pillow, `python-docx` pulls lxml. The `Publish`
stage authenticates to a production tenant with a client secret and uploads a
bundle it did not build. An image library and an XML parser there were surface
with no corresponding capability.

Ranges live in `pyproject.toml` and say what the code is compatible with. Exact
versions with artefact hashes live in `requirements/*.txt` and say what a
reproducible build installs — `runtime.txt` for `GovernanceApproval` and
`Publish`, `dev.txt` for `Validate` and developers, `build.txt` for the pinned
build backend that goes in first. Changing a lock file is a build change, not a
governed one; the publication fingerprint covers the export toolchain declaration
and nothing under `requirements/`. See
[`decisions/0002-python-dependency-pinning.md`](decisions/0002-python-dependency-pinning.md).

The Node toolchain is pinned the same way, in `package.json` and
`package-lock.json`, and is installed with `npm ci` so the lock is obeyed rather
than rewritten. `pagedjs-cli` is deliberately excluded from it: its version is
governed and lives only in the export toolchain declaration, and a test enforces
that **only one file may name a governed version**. `mermaid-cli` sits on the
other side of that line, because its output lands in the gitignored `artifacts/`
directory, is referenced by no document, and never enters the published package —
so it cannot move any fingerprint component. See
[`decisions/0004-node-build-toolchain.md`](decisions/0004-node-build-toolchain.md).

## 5. Publish Target Abstraction

Every destination implements one interface, so adding a consumer never modifies
an existing one.

```mermaid
classDiagram
    class PublishTarget {
        <<abstract>>
        +str name
        +str description
        +bool requires_network
        +bool requires_package
        +bool requires_model
        +bool requires_output_dir
        +bool plan_reads_target
        +validate(context)
        +plan(context)
        +publish(context)
        +describe()
    }

    class PublishContext {
        +Mapping target_config
        +Path model_path
        +Path package_dir
        +Path output_dir
        +Path evidence_path
        +Any http_client
    }

    class SharePointTarget {
        requires_package
        requires_network
    }
    class SharePointSiteTarget {
        requires_model
        requires_network
        plan_reads_target
    }
    class StaticSiteTarget {
        requires_model
        requires_output_dir
    }
    class BackstageTarget {
        requires_model
        requires_output_dir
    }
    class AuditBoardTarget {
        requires_model
        requires_output_dir
    }

    PublishTarget <|-- SharePointTarget
    PublishTarget <|-- SharePointSiteTarget
    PublishTarget <|-- StaticSiteTarget
    PublishTarget <|-- BackstageTarget
    PublishTarget <|-- AuditBoardTarget
    PublishTarget ..> PublishContext : consumes
```

The `requires_*` flags let the CLI fail fast with a clear message rather than
crashing partway through a publish on a missing input. `http_client` is injected
through the context so transport stays swappable and tests never reach the
network. `plan_reads_target` is separate from `requires_network` because a target
can need the destination to describe its own plan: `sharepoint_site` cannot tell a
create from an update without listing the pages that already exist, so the CLI
supplies a transport for `dry-run` too. Reading is not a side effect; `plan` must
still never write.

Targets fall into two shapes:

| Shape | Targets | Publish means | Credentials |
|-------|---------|---------------|-------------|
| Remote | `sharepoint` | Authenticate and upload the document bundle | Required |
| Remote | `sharepoint_site` | Authenticate and create or update site pages | Required |
| Generated | `site`, `backstage`, `auditboard` | Render files to disk | None |

Generated targets are safe to run on any branch, which is why the pipeline
produces all of them on every build. `sharepoint_site` is safe on a branch too,
but only in dry run: without credentials it degrades rather than failing, still
reporting the full page set and its content hash, just without resolving which
pages already exist.

### Credentials and trust boundary

Three targets never leave the build agent. Two cross into the tenant, and they
are the only places a credential is needed.

| Target | Credential | Grant |
|--------|-----------|-------|
| `sharepoint` | Client secret from `SHAREPOINT_CLIENT_SECRET` | Entra ID application, uploading to one document library |
| `sharepoint_site` | Client secret or certificate, chosen by `credential_type` | Graph `Sites.Selected` with a site-scoped `write` role, escalating to `Sites.ReadWrite.All`; site chrome needs a separate SharePoint API grant |
| `site`, `backstage`, `auditboard` | None | None |

#### Two credential types

`credential_type` selects the app-only credential `sharepoint_site` uses.
`client_secret` remains the default, because it is enough for every page
operation and always will be.

| `credential_type` | Reaches | Cost |
|---|---|---|
| `client_secret` (default) | Everything on Microsoft Graph: create, update, and publish pages | A secret in the environment variable named by `credential_env_var` |
| `certificate` | The same, plus the SharePoint REST calls that set site chrome navigation and the site home page | A certificate on the app registration, a PEM the publisher can read, and a rotation schedule |

The split is a **token-type** restriction, not a permission one. Entra stamps an
app-only token minted from a secret with `appidacr=1`; SharePoint's own REST API
accepts only `appidacr=2`, which a certificate-signed client assertion produces.
No additional grant changes that. Graph does not enforce it, which is why page
publishing needs no certificate.

Signing a JWT client assertion needs RSA and X.509 handling that the base
install does not carry, so certificate auth is an optional dependency extra,
`certificate-auth`, providing `cryptography`. A client-secret deployment
installs nothing extra. MSAL was rejected for this: it performs its own HTTP and
would bypass the injected transport that keeps the publish tests off the
network.

The key never becomes an artifact. It is loaded lazily on first token
acquisition, so validation and dry-run plans never open the file; the credential
refuses to pickle or deep-copy; and everything that reaches a plan, an evidence
file, or an error dict carries only the key's *source* — `file:<path>` or
`env:<NAME>`.

#### The permission ask spans two permission systems

Worth stating precisely, because flattening it to a single grant misrepresents
what a tenant admin is being asked for.

| Permission system | Grant | Buys | Status |
|---|---|---|---|
| Microsoft Graph | `Sites.Selected` plus a site-scoped `write` role | Page create, update, publish | Requested first |
| Microsoft Graph | `Sites.ReadWrite.All` | The same, tenant-wide | Documented fallback, requested only on evidence |
| SharePoint API | A site grant with the `manage` role | `_api/web/navigation`, `_api/web/rootfolder` | Only if site chrome is wanted |

The Graph escalation is staged on purpose. `Sites.ReadWrite.All` is **tenant-wide
read/write across every SharePoint site and every OneDrive for Business**; it
cannot be scoped down, and it should attract a security review. So the small ask
goes first, and the implementation produces the evidence for escalating rather
than a guess: it records whether page listing succeeded, and a subsequent `401`
or `403` on a write returns an error that says listing worked, names the `write`
role to re-check, and names `Sites.ReadWrite.All` as the escalation.

The SharePoint API grant is a **different permission system**, granted
separately on the same app registration. **Microsoft documents no mapping from
these endpoints to site roles**, so whether the `manage` role suffices or
`Sites.FullControl.All` is required is unverified. Ask for `manage`, and be
ready to be told it is not enough.

#### Site chrome is additive, and the isolation is deliberate

Navigation and the site home page are **automated** when `credential_type` is
`certificate`. They remain a one-time manual task for a site owner only on a
client-secret deployment.

`navigation_mode: "site_chrome"` renders **byte-identical page HTML** to
`in_page` and writes the chrome separately, through a different API, after the
pages. Turning it on therefore cannot move the `content_sha256` that
`sharepoint_site` reports over its page bodies, and cannot change what an
approver approved. That isolation is the design: a presentation setting must not
be able to disturb an approval binding, and a chrome write that fails still
leaves readers with working in-page anchors.

Because chrome is additive rather than substitutive, it can be refused cleanly
instead of degraded silently. Requesting `site_chrome` or `set_home_page` with
`credential_type: "client_secret"` is a configuration error raised at
**dry-run** time rather than at publish time, so an unpublishable configuration
is caught before anything is written. A publish that quietly skipped the chrome
would report success while leaving the site unchanged, which is worse than
failing.

### Target configuration

Settings live under `publishing.<target>` in the build config. Each target reads
only its own section and validates only the keys it needs.

Governance policy is the deliberate exception, and it is worth stating precisely
because getting it wrong is silent. The lifecycle vocabulary is **one** policy
shared by every target, so it is read from the **top level** of the build config
and supplied to targets through the publish context. A
`publishing.<target>.governance` block overrides it for that one target; nothing
ships with one.

**Resolution order: a non-empty target-specific block wins, otherwise the
top-level section applies.** That order is implemented once, in
`PublishTarget.governance_policy_config`, rather than in each target.

This is a fixed bug, not a design note. `backstage` and `auditboard` each read
the policy from `publishing.<target>.governance`, while the shipped config
declares it at the top level — so both found nothing and silently fell back to
the built-in default policy. The defaults are the safe position, which is why
nothing looked wrong: the failure was that the organization's configured vocabulary was
being ignored by the two targets whose whole job is deciding what the organization
asserts.

### Target outputs

The three targets that write files to disk. `sharepoint` sends the built package
rather than rendering from the model, and `sharepoint_site` writes pages into a
tenant rather than a directory, so neither appears here.

```mermaid
flowchart LR
    model["model.v1.json"] --> site["site target"]
    model --> bs["backstage target"]
    model --> ab["auditboard target"]

    site --> siteOut["landing page, index pages,
    per-domain pages, one page per
    principle / standard / pattern
    plus css and search js"]

    bs --> bsOut["catalog-info.yaml Location
    entities/ Resource and Group
    techdocs/ per pattern"]

    ab --> abOut["controls.csv Adopted only
    control_requirements.csv
    framework_crosswalk.csv
    excluded_standards.csv
    withdrawn_controls.csv
    controls.json"]
```

Three modelling decisions are worth stating explicitly.

**Backstage uses `Resource`, not `Component`.** A standard is something teams
consume and comply with, not something built and deployed. Owners become `Group`
entities and traceability is expressed with `dependsOn`, so the Backstage graph
shows why a standard exists.

**AuditBoard exports one row per requirement, not per document.** Auditors test
requirements. Exporting whole statements as single controls would produce an
untestable catalog. Control IDs derive from standard IDs so AuditBoard history
stays attached to the right control across re-exports.

**AuditBoard exports only `Adopted` standards, and evidences what it withheld.**
A non-adopted standard is omitted from `controls.csv` entirely rather than
exported with a non-active status column, because omission is the only behaviour
that stays safe when someone imports the file without reading it — a status
column protects nothing if the importer does not filter on it, and that failure
is silent and in the unsafe direction. Omission alone would be wrong for a
control that previously existed, so `Retired` standards go to
`withdrawn_controls.csv` with a reason, and everything else excluded is listed in
`excluded_standards.csv` with its status.

**The `site` target is preview and archival, not the reader-facing destination.**
That role belongs to `sharepoint_site`. `site` is what you use for offline
preview, for review on a branch with no tenant, and for an archival copy that
needs no network. Its constraints are unchanged and still right for that job:
navigation is plain HTML that works with no scripting, search is progressive
enhancement, file names are flat, and assets sit in one subdirectory, so the
bundle survives a tenant that sanitizes custom JavaScript or handles deep
relative paths poorly.

## 6. Approval Architecture

This is the part most likely to be misunderstood, so it is worth reading closely.

### The problem

Approval must answer "is the published governance content changing?" Path-based
detection answers a different question: "which files did this pull request
touch?" Those diverge badly. A change to the build script, a shared chunk, or an
export template can rewrite every standard while touching no governed path.

The obvious fix — comparing the built bundle hash — does not work. Measured on
this repository, most of the package is **not byte-reproducible**, because DOCX,
PDF, and HTML exports embed build timestamps. The bundle hash binds an approval
to one build, but cannot tell you whether two builds mean the same thing.

### The publication fingerprint

```mermaid
flowchart TD
    model["model.v1.json"] -->|"drop generated_at,
    sort keys"| content["content_sha256
    the published requirements"]

    pkg["sharepoint_package/
    text files only"] -->|"neutralize the one
    build timestamp;
    exclude manifest,
    evidence, DOCX, PDF"| render["render_sha256
    document assembly"]

    tmpl["export templates, css,
    and export_toolchain.v1.json"] -->|"raw content hash"| present["presentation_sha256
    how it looks"]

    content --> combined["combined_sha256"]
    render --> combined
    present --> combined
```

`generated_at` is the only value that varies between two builds of identical
content, so it is the only thing normalized. This is a targeted substitution
rather than a pattern scrub, so a genuine date in authored content is still
detected.

Each digest answers a different reviewer question:

| Digest | A change means |
|--------|----------------|
| `content_sha256` | The published requirements themselves moved |
| `render_sha256` | Document assembly changed: a section dropped, a table reordered |
| `presentation_sha256` | Text is unchanged but the document looks different — a template, a stylesheet, or the pinned renderer |

Known limit: DOCX and PDF are excluded from `render_sha256` because their bytes
are not reproducible. They derive from markdown that *is* covered, so a content
change still surfaces; a change to pandoc invocation flags alone would not.

### Deciding whether approval is required

```mermaid
flowchart TD
    pr(["Pull request updated"]) --> headBuild["Build this branch"]
    headBuild --> headFp["Fingerprint it"]

    headFp --> baseWt["git worktree of merge target"]
    baseWt --> baseBuild["Build it with the same
    toolchain release"]
    baseBuild --> baseFp["Fingerprint it"]

    baseBuild -->|"build fails"| noBase["Baseline unavailable"]

    baseFp --> compare{"Any digest
    differs?"}
    noBase --> required

    compare -->|"content, render, or
    presentation"| required["Approval required"]
    compare -->|"all identical"| pathCheck{"Governed path
    touched?"}

    pathCheck -->|"yes"| required
    pathCheck -->|"no"| skip(["No approval needed"])

    required --> gate["GovernanceApproval stage
    Azure DevOps Environment check"]
```

The same toolchain release builds and fingerprints both sides, so a difference is
a difference in content. Two fingerprints are comparable only when one algorithm
produced both. A change of release is itself a governed change, because the
governance repository pins it in `pipelines/`.

A build of `main` runs the same comparison with a different baseline, the commit
that was last published, to decide whether it may publish without an approval. A
commit counts as published once the gate has let its upload start, even if its run then failed
([decision 0011](decisions/0011-an-upload-that-started-counts-as-published.md)).

A missing baseline requires approval. Failing open would let the first build
after any branch or pipeline change publish unreviewed.

The governed-path condition is retained deliberately, so the gate is **never
weaker** than the path-based one it replaces. A governed file edit still requires
approval even when rendered output is byte-identical.

### Who decides, and how the decision is bound

The approval authority is an **Azure DevOps Environment check** on the
`GovernanceApproval` stage. This is worth stating flatly, because an earlier
design put the decision in a Power Automate flow and the Teams card is still
there. The card **notifies**; it does not decide. Nothing a flow returns is
trusted, the flow is optional, and if its URL is unset the build says so and
carries on with approvers using the Azure DevOps notification instead.

```mermaid
sequenceDiagram
    participant Dev as Developer
    participant Val as Stage Validate
    participant Gov as Stage GovernanceApproval
    participant Env as ADO Environment check
    participant Mgr as Approver
    participant Pub as Stage Publish

    Dev->>Val: Push commit to PR
    Val->>Val: Tests, build, quality gate, fingerprint
    Val->>Val: Build and fingerprint merge target
    Val->>Val: Compare

    alt Published output unchanged and no governed path
        Val-->>Dev: Checks pass, no approval needed
    else Output changed
        Val->>Val: Dry-run publish, publish evidence, retention lease
        Val->>Gov: Approval required, with reasons and fingerprint
        Gov->>Env: Wait on the environment check
        Env->>Mgr: Approval request, plus an optional Teams card
        Mgr-->>Env: Approve or Reject
        Gov->>Gov: Read the decision back, bind commit, bundle, fingerprint
        Gov->>Gov: Check segregation of duties
        alt Approved, duties satisfied, all three match
            Gov-->>Dev: Merge allowed
        else Rejected or mismatch
            Gov-->>Dev: Blocked, new cycle required
        end
    end

    Dev->>Val: Merge to main
    Val->>Env: Which commit was last published?
    Val->>Val: Compare with it: does this need an approval?
    Val->>Pub: The answer
    Pub->>Pub: Resolve the PR behind this commit
    opt Approval needed
        Pub->>Env: Which run of that PR was approved, and by whom?
        Pub->>Pub: Take the evidence from that run, and compare
    end
    Pub->>Pub: Publish, then write the publication register
```

Approvals are binary. An approver who wants changes must **Reject** with
comments; a new commit starts a new cycle. Approval is bound to commit SHA,
bundle hash, and publication fingerprint, so it cannot carry over to content that
changed after it was granted.

The `Publish` stage does not trust the approval it is handed, because a pull
request's run wrote that file and a pull request can change what its run does. Two
answers come from Azure DevOps instead: which commit was last published, which
decides whether an approval is needed at all, and which run was approved, by whom
([decision 0009](decisions/0009-the-publishing-build-confirms-approvals-itself.md)).
The stage then resolves the pull request that produced the commit, recomputes the
fingerprint from what it is about to publish, and refuses when anything does not
match. A commit pushed straight to `main` has no approval to consume and the stage stops —
which is the control working, not a defect.

**Planned: the Word intake.** The intake design (on the `feature/word-intake`
branch) moves the approval of record text out of Azure DevOps. Writers submit
Word files on a SharePoint site; two editors approve each round in Teams, an EA
dev checks the converted result, and the department's SVP approves the clean
copy. Every decision is written to an append-only SharePoint list.
`GovernanceApproval` then stops waiting for a person when verified sign-offs
cover every record the change touches, and asks the approver group only for
changes outside record text: branding, templates, pipelines, settings. None of
this is built. It is drawn, dashed as planned, in
[`diagrams/system/`](diagrams/system/README.md).

### Segregation of duties

An approval by the person who requested it is not an approval. The gate compares
requester and approver, and the comparison is deliberately **three-valued**:

| Verdict | Means | Gate |
|---|---|---|
| `different` | Two principals | Passes |
| `same` | One principal wearing two hats | Refused as self-approval |
| `unresolved` | The two strings cannot be decided locally | **Refused** |

`unresolved` is the interesting one. A two-valued comparison has to guess when it
cannot tell — and guessing `different` means an identity format the code does not
recognize silently becomes a passing self-approval. So it is a third outcome and
a refusal, and it is not waivable.

There is a break-glass path, and it needs **two independent keys**. The evidence
must declare it — with a justification of real length, a ticket, an authorizing
person, and an expiry — **and** the caller must pass `--allow-break-glass`. Either
one alone fails. The pipeline never passes the flag, so break-glass is something
a human does knowingly from a shell, and what was used is recorded in the gate's
own checks.

### The publication register is a record, never a control input

Each production publish appends to a tamper-evident register: an immutable JSON
record per publication, digest-chained to the one before it, carrying the
fingerprint, the approval it points at, the source commit and run, and the full
population of adopted standards at that moment. It is archived to a SharePoint
library under a Purview retention label, which is the horizon a records
obligation actually needs.

**Nothing that gates a publish reads it.** Not `approval.py`, not
`ado_approval.py`, not the environment check. The dependency runs one way and
only one way: `register_cli` imports `evaluate_promotion`, so writing a record
**re-runs** the gate's rule against the fingerprint the publishing build
recomputed. A register entry therefore cannot claim a publication the gate would
have refused, and the register cannot loosen the gate because the gate cannot see
it.

That property is asserted by a test rather than left as an intention, because it
is the one most likely to be eroded by a well-meaning change. A durable,
trusted-looking register that already holds the last known-good fingerprint is a
far more attractive thing to substitute for a recomputation than an evidence file
ever was — and the day something reads it to decide, the record stops being
independent evidence of what happened and becomes part of the machine it was
supposed to be evidence about.

Anything that is not a completed production publish goes to `attempts/` with the
reason, is never chained, and is never part of any population. See
[`publication_register.md`](publication_register.md).

Each publish continues the register an earlier run kept. Which run that is, and
which runs the register has to mention, come from the production environment's
deployment history rather than from the register. A chain that lost its beginning
still verifies, so the register cannot answer either question about itself
([ADR 0010](decisions/0010-the-register-is-continued-from-the-deployment-history.md)).

## 7. Pipeline Topology

Three stages, each with a different job and a different dependency set.

```mermaid
flowchart TD
    subgraph validate["Stage 1: Validate (PRs and main) - requirements/dev.txt"]
        direction TB
        v1["Install pinned deps,
        Pandoc, CSS PDF engine"]
        v2["Verify export toolchain
        against the declaration"]
        v3["Run the unit suite
        by discovery"]
        v4["Collect changed paths"]
        v5["Build with quality gate
        and strict exports"]
        v6["Validate package"]
        v7["Fingerprint build"]
        v8["Build and fingerprint
        merge target"]
        v9["Detect publication changes"]
        v10["Generate site, backstage,
        auditboard"]
        v11["Dry-run the document
        library upload"]
        v12["Publish artifacts,
        then lease the run"]
        v1 --> v2 --> v3 --> v4 --> v5 --> v6 --> v7 --> v8 --> v9 --> v10 --> v11 --> v12
    end

    validate --> needed{"Approval
    required?"}

    needed -->|"no"| merge(["Checks pass"])

    subgraph govern["Stage 2: GovernanceApproval (PRs only) - requirements/runtime.txt"]
        direction TB
        g1["Environment check
        docs-studio-governance-approval
        approver group, no self-approval"]
        g2["Read the decision back
        from the approvals API"]
        g3["Bind commit, bundle hash,
        fingerprint; check duties"]
        g1 --> g2 --> g3
    end

    needed -->|"yes"| govern
    govern --> merge

    subgraph publish["Stage 3: Publish (main only) - requirements/runtime.txt"]
        direction TB
        p1["Resolve the PR, and confirm
        its approval with Azure DevOps"]
        p2["Download approved package"]
        p3["Re-validate byte-exact,
        recompute the fingerprint"]
        p4["Upload document bundle
        to SharePoint"]
        p5["Publish evidence"]
        p6["Write and archive the
        publication register"]
        p1 --> p2 --> p3 --> p4 --> p5 --> p6
    end

    merge --> envGate{"ADO Environment
    docs-studio-production
    branch control: main"}
    envGate --> publish

    p6 -.->|"record only,
    never read by a gate"| register[("Evidence library
    Purview retention label")]
```

The dashed edge is the point of drawing the register at all. It leaves `Publish`
and goes nowhere else. No arrow returns from it into the gate, into
`GovernanceApproval`, or into the fingerprint comparison, and that absence is the
design rather than an omission — see
[the register section above](#the-publication-register-is-a-record-never-a-control-input).

The first two steps are about the export toolchain, and the ordering is the
point. Both installs can exit zero and still leave the agent unable to render:
Chocolatey reports success for a package whose shim is not yet on this session's
`PATH`, and npm links `pagedjs-cli` as shell scripts that pandoc's own `PATH`
lookup cannot spawn. The verification step therefore calls the same
`resolve_pdf_engine` the build calls, rather than a lookalike check, so what it
proves is what the build needs. Without it the first evidence of a broken
toolchain is a `--strict-exports` failure several steps later that names the
symptom instead of the cause.

The pandoc install is no longer `continueOnError`. Tolerating the failure made
sense while a missing pandoc merely produced thinner documents; it does not now
that the build runs with `--strict-exports`, because the same failure stops the
pipeline anyway — later, and misdescribed. Transient registry failures, the real
reason to be lenient, are handled by `retryCountOnTaskFailure: 2` instead.

The browser is cached rather than the npm package, keyed on the pinned
`pagedjs-cli` version that the pipeline reads from the toolchain declaration. The
version is pinned because it selects the renderer — it fixes a Puppeteer release,
which fixes a Chrome for Testing build. An unpinned install would change the
browser behind every published PDF with no review, and bumping the pin
invalidates the cache automatically. Reusing the hosted image's preinstalled
Chrome would also avoid the download and was rejected for a different reason —
that Chrome rotates every few weeks with no pin available, which would make a
past build unreproducible.

The diagram deliberately carries no test count. The number changes several times
a day, and what matters architecturally is that the stage runs the whole unit
suite **by discovery**, so a new test file is picked up without editing the
pipeline. An explicit module list would silently skip tests nobody added to it.

### The stages do not share a dependency set

`Validate` installs `requirements/dev.txt` because it builds documents and runs
tests. `GovernanceApproval` and `Publish` install `requirements/runtime.txt`,
which is core plus certificate support and nothing else. The stage that holds the
production tenant credential does not have `python-docx`, `reportlab`, `lxml`, or
Pillow available to it, because it does not build anything — it uploads a bundle
`Validate` already built and an approver already approved.

Every stage installs `requirements/build.txt` first, so the editable install
never reaches out for an unpinned build backend mid-way through an otherwise
hash-checked install.

### The retention lease, and why it warns rather than fails

The pipeline places an Azure DevOps retention lease on each run — at the end of
`Validate`, after the evidence artifacts are published, since a lease on a run
with nothing attached protects nothing, and again at the end of `Publish`.

This exists because the approval granted on a pull request now travels to the
`main` build as an artifact. A pull request open across a quarter close would
otherwise find its own evidence expired, and promotion would fail closed: safe,
and an operational failure with no warning.

A lease failure **warns** rather than fails. The lease protects a hand-off, not
the audit record; if the call is refused the artifacts still exist for the
project default, and failing the build would block a change for a durability
improvement that has not yet been needed. It needs the build identity to be
permitted to set leases —
[`setup_checklist.md`](setup_checklist.md#45-allow-the-build-identity-to-manage-retention-leases)
covers granting that and how to tell it worked.

**The pipeline does not publish `sharepoint_site`.** This is worth reading
twice, because the target exists and the rest of this document describes it in
detail. What the pipeline actually does is generate `site`, `backstage`, and
`auditboard` on every run, dry-run the *document library* upload when approval
is required, and — in the Publish stage, from `main` only — upload the document
bundle. Site pages are published by running the CLI by hand. Closing that gap
needs the target's credential scoped into the `docs-studio-production`
environment and a decision about whether a page publish should be gated the same
way the bundle is; neither has been made.

Artifacts are published from the Validate stage because the agent workspace is
discarded when a job ends, and governance evidence feeding a risk system has to
outlive the build: approval evidence, quality report, SharePoint package,
governance site, Backstage catalog, and AuditBoard export. Approval evidence
publishes unconditionally so a rejection is captured too.

The Publish stage runs only from `main`, downloads the *approved* package rather
than rebuilding it, re-validates it byte-exactly, and is gated by an Azure DevOps
Environment so the tenant secret is scoped and a second human check is possible.

## 8. Determinism

Approvals bind to content hashes, so identical content must produce identical
bytes on a developer's Windows workstation and on a Linux build agent. Two
mechanisms enforce this.

Generated files are written with newline translation disabled. The default
behavior rewrites every `\n` to `\r\n` on Windows, which corrupts content that
already carries CRLF and makes output platform-dependent.

Collections are sorted before rendering, and no timestamp is written into
content that gets hashed.

Verified: the `site`, `backstage`, and `auditboard` targets each produce
byte-identical output across repeated runs.

## 9. Extension Points

| Need | Where to change | Notes |
|------|-----------------|-------|
| New standard, principle, or pattern | Authored markdown | Rebuild; every consumer follows |
| New publish destination | New module in `targets/`, register it | See `publish_targets.md` |
| New quality rule | `quality.py` | Choose error or warning deliberately |
| New model field | Schema plus `model.py` | Additive is a minor bump |
| Change what triggers approval | `approval.py` reasons, `fingerprint.py` inputs | Never make the gate weaker |
| Change the lifecycle vocabulary or aliases | Top-level `governance` in the build config | Not code. A target block overrides it for one target |
| Change what a published document looks like | `export_template.html`, `export.css`, or `export_toolchain.v1.json` | All three are covered by `presentation_sha256`, so all three need approval |
| Change what a publication record holds | `register.py` | It must stay a record. Nothing that gates a publish may read it |

## 10. Deliberately Not Built

**Collibra.** The model already carries the fields an asset import would need. If
Collibra becomes a required consumer, add a target module rather than exporting
from documents.

**An SPFx web part.** It would give the best reader experience — a real React UI,
real search, custom CSS — at the cost of a tenant app catalog, a packaged solution
approved at tenant level, and a second build and release pipeline that governance
content would then depend on. Revisit only if sanitized page fidelity proves
unacceptable.

**Automated `control_type` and `control_frequency`.** These are not inferable
from governance content and are set during AuditBoard onboarding.

**A pipeline stage that publishes `sharepoint_site`.** See section 7. The target
is complete and the CLI runs it; the pipeline does not.

### Superseded decisions

**"Automated site navigation is deliberately not built." Superseded.** The
earlier reasoning was that automating the quick launch and the site home page
meant accepting a new credential type, a certificate lifecycle, and somewhere to
keep a private key, in exchange for a five-minute task a site owner does once.
That trade was reconsidered and reversed: certificate-based client-assertion
auth is implemented, and both operations are automated behind
`credential_type: "certificate"`. What tipped it was not the five minutes. It
was that a manual step has no evidence trail, drifts silently when a page is
renamed, and cannot be reproduced by whoever inherits the site — none of which
is acceptable in a system whose entire premise is that published output is
derived and re-derivable. The certificate lifecycle is a real cost and is
documented rather than minimized. On a client-secret deployment the manual step
is still the answer.

**"Rich SharePoint pages remain a stretch goal." Superseded.** While it was
unknown whether the tenant permits custom HTML and JavaScript pages, the
deliberate choice was to design for the document-library path and treat richer
pages as a stretch goal. That reasoning is obsolete: publishing modern SharePoint
pages through the Microsoft Graph `sitePages` API is **generally available in
`v1.0`**, needs no tenant policy exception, and works with the client secret this
repository already uses. Rich pages are now the `sharepoint_site` target.

The research also established that document-library HTML is a bad reader-facing
destination on its own merits, not merely a compromise. Whether an HTML file in a
library renders or downloads is decided by the library's **Browser File Handling**
setting; on `Strict` the browser downloads it. The governance site then becomes a
file people save rather than a site people read, and no change to the generator
can fix it.

What was traded away is real and is not recovered. Page content lives in a text
web part whose HTML is sanitized server-side, no stylesheet can be attached, and
**Microsoft publishes no allowlist of surviving tags**, so the rendered result is
unconfirmed until it runs against a live tenant. The document-library path is
therefore retained rather than replaced — DOCX and PDF are genuinely files — and
the `site` target keeps its offline and archival role. See
[`sharepoint_site_publishing_research.md`](sharepoint_site_publishing_research.md)
for the citations and the full list of what could not be verified.

## 11. Known Gaps

- **The authoring surface edits fields, not text.** `author` browses the
  corpus and edits the frontmatter the build reads (section 4.2a of
  [`operations_guide.md`](operations_guide.md)). Editing a document's body,
  creating one from a template, authoring a reusable chunk and exporting a
  single document on demand are not built; `cli build` and `cli quality` cover
  the batch cases.
- Live SharePoint publishing is disabled until `tenant_id`, `client_id`, and
  `site_url` are populated in the build config, for both `publishing.sharepoint`
  and `publishing.sharepoint_site` — and until the app registration, grants,
  environments, variable groups, and branch policy behind them exist.
  [`setup_checklist.md`](setup_checklist.md) is the ordered list of who does
  what, and what silently does nothing until they have.
- **Nothing in `sharepoint_site` has ever run against a real tenant, and that
  now includes the authentication.** No token has been minted from the
  certificate assertion this code constructs. "Certificate auth is implemented"
  means the assertion is well formed and its signature verifies in tests against
  the generating certificate — it does not mean Entra accepts it. Microsoft's
  own material contradicts itself on whether Entra locates the certificate by
  the SHA-1 `x5t` or the SHA-256 `x5t#S256` thumbprint; both are sent, because
  that is the only choice that works either way, and neither has been exercised.
- The HTML subset the renderer emits is conservative, but the **sanitizer
  allowlist is undocumented and therefore unverified**: specifically whether
  `<code>` survives, whether a `<colgroup>` keeps its inline widths, and whether
  tables retain borders with no stylesheet. The first live publish is the test.
- Whether Graph `Sites.Selected` with a site-scoped `write` role suffices for
  page create and update. The documentation does not say it does and community
  reports say it does not, which is why the ask is staged rather than settled in
  advance.
- Whether a SharePoint API grant with the `manage` role authorizes
  `_api/web/navigation` and `_api/web/rootfolder`, or whether
  `Sites.FullControl.All` is needed. Microsoft documents no endpoint-to-role
  mapping, so the size of the chrome ask is genuinely unknown.
- Smaller unknowns handled by choosing the safe default rather than by knowing:
  whether `X-RequestDigest` is required for app-only certificate writes (always
  sent), whether `SaveMenuState` creates keyless nodes (`navigation_api:
  "nodes"` is the default because of this), and whether an arbitrary GUID is
  accepted as a text web part `id` (the Microsoft-documented GUID is used).
- [`sharepoint_site_publishing_research.md`](sharepoint_site_publishing_research.md)
  carries the full unverified list with citations. It is longer than this
  summary and is the right thing to read before a first tenant run.
- Content quality warnings are outstanding — standards that declare no evidence
  type, standards with no supporting pattern, and standards whose inherited
  status was translated. `quality_report.v1.json` carries the live counts and
  names the entity behind each one; a figure repeated here would be a second
  number to maintain and would be wrong by the time it was read.
- **Nothing is `Adopted`.** That is the correct state, not a gap in the
  implementation: adopting starter content on the organization's behalf would create
  exactly the asserted control an audit objected to. But it does mean the
  AuditBoard control export is currently empty of controls, and the register's
  population files will be too until the organization adopts something.
- The durable evidence archive is not live. The register is written on every
  publish; the library it copies to does not exist yet, so every run reports the
  archive as unconfigured and the register survives only as a pipeline artifact.
  See [`setup_checklist.md`](setup_checklist.md#23-create-the-evidence-library).
- **Mermaid inside a published pattern document does not render in the DOCX or
  PDF export.** Twelve pattern documents under
  `patterns/` carry mermaid fences. Azure Repos and the
  HTML site render them; Pandoc and `pagedjs-cli` do not, so a reader of the PDF
  gets the diagram source as a code block. The renderer at
  `scripts/tools/render_mermaid.py` covers only this file and
  [`teams_approval_workflow.md`](teams_approval_workflow.md), and the build does
  not invoke it, so no rendered image is available to substitute. Closing this
  means rendering pattern diagrams during the build and rewriting the fence to an
  image reference for the export path only — a behaviour change, and it would put
  a rendered binary inside the governed publication fingerprint, which is a
  governance decision rather than a rendering one.
- No `CODEOWNERS` file, so content and code review are not yet separated by
  ownership.
- The per-standard title chunks under `single_source/chunks/ea/titles/` appear to
  be inert; editing one changed no output.
- Until the merge target contains the fingerprint modules, every pull request
  reports `baseline_unavailable` and requires approval. This resolves once the
  change reaches the target branch.
