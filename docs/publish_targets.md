# Publish Targets

> **Where the content is.** Since 2026-12-02 the governance content lives in its own
> repository, `architecture-governance-method`, and this repository holds only the
> toolchain ([decision 0007](decisions/0007-governance-content-lives-in-its-own-repository.md)).
> Content paths below -- `principles/`, `standards/`, `patterns/`, `chunks/`,
> `config/publish.config.json` and the rest -- are paths in that repository, and the
> commands run from its root with this toolchain installed.

How governance content reaches each downstream system, and how to add a new
destination without touching the ones that already work.

## The Shape Of The System

Authored markdown is the source of truth. The build turns it into one canonical
model, and every destination reads that model.

```text
{principles,standards,patterns}/**/*.md
  -> scripts/build_single_source_doc_system.py
    -> artifacts/doc_system/catalog/model.v1.json   (the contract)
      -> sharepoint        (document bundle upload)
      -> sharepoint_site   (real SharePoint pages, via Graph)
      -> site              (offline multi-page HTML site)
      -> backstage         (catalog entities + TechDocs)
      -> auditboard        (control catalog export)
```

Two SharePoint targets, because SharePoint holds two different things. Formal
documents are files people download and print, so they go to a document library.
The browsable catalog is something people read in a browser, so it is published
as SharePoint pages. Putting HTML files in a library does not achieve the second:
depending on the tenant's Browser File Handling setting, the browser downloads
them instead of rendering them.

Nothing parses documents a second time. A change to a standard's wording reaches
SharePoint, Backstage, and AuditBoard from the same parse, so the systems cannot
disagree about what the standard says.

## The Model Contract

`docs/single_source/schemas/model.v1.schema.json` defines the model. The build
validates against it, and `model.v1.json` carries a `schema_version` so a
consumer can detect an incompatible producer.

Breaking the contract means bumping the major version in
`docs_studio_publish/model.py` and updating the schema in the same change.
Additive fields are minor bumps and safe for existing consumers.

## Lifecycle Status

Every principle, standard, and pattern carries a `status` from a fixed
vocabulary, normalized by `docs_studio_publish/lifecycle.py` before any target
sees the model. `Adopted` means the organization asserts the content as in
force; `Deprecated` means it is still in force but being phased out (new work
does not adopt it, and what complies is still assessed until it is retired);
`Proposed` means it has been offered but not decided; `Draft` means it is
incomplete; `Deferred` means it was considered and deliberately not adopted;
`Retired` means it was in force and no longer is.

The six words, and what each authored word reads as, are the same in
terrane-governance, and a test reads the governance repository with both
toolchains and requires every record's status to agree. What an authored word
reads as is set once, in the governance repository's `governance.yaml`
(`lifecycle: map:`); a publish config inside that repository takes the map from
there and is overruled where it restates an entry.

The authored value is preserved in `status_declared`, so a report can show that
a standard saying `Active` was read as `Proposed`. An empty `status_declared`
means nothing was authored and the default applied.

Targets must not invent their own status logic. Use `is_adopted`,
`is_in_force`, `is_retired`, and `status_of` from `lifecycle` (and, for a GRC
export, `docs_studio_publish.controls`), which apply the configured policy including
any alias table the organization has added. A target that string-compares
`status == "Active"` will silently match nothing.

| Status | `auditboard`, `oscal` | `sharepoint_site` | `site` | `backstage` |
|---|---|---|---|---|
| `Adopted` | Control | Published | Published | Published |
| `Deprecated` | Control, labelled `Deprecated` | Published with a notice | Published with a notice | Published, labelled |
| `Proposed` | Excluded, named | Published with a notice | Published with a notice | Published, labelled |
| `Draft` | Excluded, named | Published with a notice | Published with a notice | Published, labelled |
| `Deferred` | Excluded, named | Withheld | Published with a notice | Published, labelled |
| `Retired` | Withdrawn | Withheld | Published with a notice | Not catalogued |

The split is deliberate. `auditboard` and `sharepoint_site` are assertions to
third parties, so they are conservative. `site` is an offline archival export
where hiding content would destroy the traceability it exists to provide, so it
shows everything and marks it. `backstage` is a developer discovery tool where a
draft standard is useful information, but a retired one is noise.

## Available Targets

```powershell
python -m docs_studio_publish.cli targets
```

| Target | Required inputs | Network | Output |
|--------|-----------------|---------|--------|
| `sharepoint` | `--package-dir` | Yes | Uploads the built document bundle |
| `sharepoint_site` | `--model` | Yes | Creates and updates real SharePoint pages |
| `site` | `--model`, `--output-dir` | No | Offline multi-page HTML governance site |
| `backstage` | `--model`, `--output-dir` | No | Catalog entities and per-pattern TechDocs |
| `auditboard` | `--model`, `--output-dir` | No | Control, requirement, and crosswalk exports |
| `oscal` | `--model`, `--output-dir` | No | Tool-neutral OSCAL control catalog |

Only the two SharePoint targets need credentials. The others render files that the
receiving system imports, which keeps them testable and safe to run on any branch.
`sharepoint_site` degrades rather than failing when credentials are absent: its
dry run still reports the full page set and its content hash, just without
resolving which pages already exist.

### Configuration

Settings live under `publishing.<target>` in the build config. A target reads
only its own section and validates only the keys it needs, so adding a
destination cannot break another one.

```json
{
  "publishing": {
    "site": { "site_title": "Architecture Governance" },
    "auditboard": { "control_id_prefix": "EA-" }
  }
}
```

A key that no target reads is reported, not ignored. The two SharePoint sections
list every key they understand, and anything else appears as
`unrecognized_config_keys` in the target descriptor and therefore in publish
evidence. A misspelled key inside `certificate` is stricter still and fails the
command outright, because `private_key_pathh` silently reading as "no key
configured" is the failure this check exists to prevent. Keys named `notes`, or
ending `_notes`, are documentation by convention and are never reported.

The `governance` section is read from the **top level** of the build config and
applies to every target. A `publishing.<target>.governance` block overrides it
for that one target; nothing ships with one. The resolution order — non-empty
target block first, top-level section otherwise — is implemented once, in
`PublishTarget.governance_policy_config`, so a new target inherits it rather than
re-deriving it.

That single implementation is a fixed bug. `backstage` and `auditboard` each read
the policy from their own `publishing.<target>.governance`, which the shipped
config does not have, so both silently fell back to the built-in default policy
and the organization's configured vocabulary reached neither of them. The defaults are
the safe position, which is exactly why nothing looked wrong. If you add a target
that resolves lifecycle status, call `self.governance_policy_config(context)` —
never `context.target_config["governance"]`.

## Choosing a destination

Every publishing section states whether it is the governed production
destination:

| Key | Default | Meaning |
|---|---|---|
| `environment` | `production` | `production` or `non_production`. Stated, not inferred from whether `site_url` is filled in. An absent value reads as `production` and the run's banner says the target is unclassified. |
| `allow_target_override` | `true` | Set to `false` and the section refuses every command-line redirect. |
| `override_allowed_site_prefixes` | `[]` | When non-empty, the reviewed list of site URL prefixes a redirect may point at. Empty means unrestricted. |

`dry-run` and `publish` accept `--site-url`, `--tenant-id`, and `--client-id`,
so a scratch or non-production run needs no edit to the tracked config:

```powershell
python -m docs_studio_publish.cli dry-run --target sharepoint_site `
  --config .\config\publish.config.json `
  --model .\artifacts\doc_system\catalog\model.v1.json `
  --site-url https://contoso.sharepoint.com/sites/gov-scratch
```

Two rules govern a redirect, and both exist to make one specific thing
impossible:

* **A redirect must include `--site-url`.** `--tenant-id` or `--client-id`
  alone is refused.
* **That site must differ from the configured one.** Naming the configured site
  is refused as a redirect that redirects nothing.

Together they mean there is no way to move the credential while still writing to
the production site. That combination is not a scratch run; it is writing to
production with an application nobody reviewed.

### A production publish cannot silently use an override

Overrides are read only from `argv`. Supplying any of them **forces** the run's
environment to `non_production`, whatever the configuration says, and that
classification reaches four places:

* a banner on stdout in human mode, naming the destination for every run,
  redirected or not;
* a banner on stderr plus an Azure DevOps `task.logissue` warning whenever a
  redirect is in effect, so it lands in the run summary rather than only in a
  log;
* `target.environment` and `target.overridden_fields` in the command result;
* the same two fields in the `target` block of publish evidence, so a
  redirected run's evidence can never be read as the production publish of
  record.

The pipeline's publish step passes no override flags. Adding one would be a
reviewed change to `azure-pipelines/governance-approval.yml`.

### Can an override bypass governance?

Two ways it could, and what stops each.

**Approved content to an unapproved destination.** A redirect could in principle
send the governance catalog to any SharePoint site. Three things bound it. The
credential's per-site `Sites.Selected` grants mean the application physically
cannot write to a site an admin has not granted it — that control lives in the
tenant and no flag here touches it. `override_allowed_site_prefixes`, when set,
restricts the legal destinations to a list that is itself tracked and reviewed,
so adding a destination is a pull request rather than a flag. And the redirect
is recorded in evidence, so a run that went somewhere unexpected is visible
afterwards rather than deniable.

**Unapproved content anywhere.** An override changes only the destination; it
cannot change what is rendered. The approval gate lives in the pipeline, not in
the CLI: `Publish` runs only from `main`, only after resolving the pull request
that produced the commit, and only when the fingerprint it recomputes matches
the one the approval was granted for. A developer running `publish` from a
laptop has always been outside that gate, override or not — the override adds no
capability, because editing the config file was already possible for anyone who
could run the command. What the override changes is that the run now *announces*
itself as non-production, which is strictly more visibility than the edit-the-
file route it replaces.

There is one interaction worth stating rather than leaving to be discovered.
For `sharepoint_site`, `--site-url` moves `content_sha256`, because page bodies
carry links derived from the site path. A scratch dry run therefore cannot
produce the approved production digest, so its plan cannot be mistaken for the
approved artifact and an approved fingerprint cannot be spent on content
rendered for a different site.

### Credential expiry

`certificate.expiry_warning_days` (default 30) sets how far ahead of `notAfter`
the tool starts complaining. Inside that window every `dry-run` and `publish`
carries a `warnings` entry, prints it on stderr, and raises an Azure DevOps
build warning; `--fail-on-credential-warning` turns it into exit code 5.

A warning attached to a publish only fires when somebody publishes, which is the
wrong cadence for something that expires on a date. Run the check on a schedule
instead:

```powershell
python -m docs_studio_publish.cli check-credential `
  --config .\config\publish.config.json
```

Exit codes: `0` healthy, `1` already expired, `4` the credential could not be
read, `5` inside the warning window. Rotation runbook: section 13 of
[`sharepoint_tenant_verification.md`](sharepoint_tenant_verification.md).

### Commands

Every target supports both verbs with the same arguments. `dry-run` reports the
planned actions without writing anything.

```powershell
python -m docs_studio_publish.cli dry-run --target backstage `
  --config .\config\publish.config.json `
  --model .\artifacts\doc_system\catalog\model.v1.json `
  --output-dir .\artifacts\doc_system\backstage_published

python -m docs_studio_publish.cli publish --target backstage `
  --config .\config\publish.config.json `
  --model .\artifacts\doc_system\catalog\model.v1.json `
  --output-dir .\artifacts\doc_system\backstage_published
```

`sharepoint_site` takes no `--output-dir`, because its destination is the tenant.

```powershell
python -m docs_studio_publish.cli dry-run --target sharepoint_site --json `
  --config .\config\publish.config.json `
  --model .\artifacts\doc_system\catalog\model.v1.json

$env:SHAREPOINT_CLIENT_SECRET = "<from the secret store>"
python -m docs_studio_publish.cli publish --target sharepoint_site `
  --config .\config\publish.config.json `
  --model .\artifacts\doc_system\catalog\model.v1.json `
  --evidence .\artifacts\doc_system\publish_evidence\sharepoint_site.json
```

With `credential_type: "certificate"` there is no secret to export. The PEM comes
from `certificate.private_key_path`, or from an environment variable when the
publish runs on a build agent:

```powershell
$env:SHAREPOINT_CERT_PEM = Get-Content -Raw C:\ProgramData\ea-governance\publisher.pem
python -m docs_studio_publish.cli publish --target sharepoint_site `
  --config .\config\publish.config.json `
  --model .\artifacts\doc_system\catalog\model.v1.json
```

## Target Notes

### sharepoint

Uploads the built package. This target wraps the pre-existing SharePoint
publishing code rather than reimplementing it, so established automation and
evidence formats keep working. The HTTP client is injected through the context,
which is why tests never reach the network.

### sharepoint_site

This is the reader-facing destination, so it withholds `Deferred` and `Retired`
content: a reader arriving at an official governance page should not find
material the organization decided against. `Draft` and `Proposed` pages do publish, with
a notice stating the content is not in force, because review needs readers.
Change the withheld set with `withheld_statuses` on the target config.

Publishes the browsable catalog as **modern SharePoint pages** through the
Microsoft Graph `sitePages` API, which is generally available in `v1.0`. One page
per principle, standard, and pattern, plus a landing page, three section indexes,
and a page per domain. Run `dry-run` for the exact page set: it reports every
page it would create or update, with credentials or without them.

The permission ask is staged: Graph **`Sites.Selected`** with a site-scoped
`write` grant first, escalating to the tenant-wide **`Sites.ReadWrite.All`** only
if page content operations fail. A client secret is sufficient for every page
operation. `docs/sharepoint_site_publishing_research.md` records the endpoint
survey, the staged permission request in the form an admin can act on, the
certificate lifecycle, the alternatives that were rejected, and everything that
could not be verified without a live tenant.
[`setup_checklist.md`](setup_checklist.md#phase-1--identity-and-permissions) is
the ordered list of who grants what, including the one that most often looks
granted and is not: `Sites.Selected` on its own conveys no access until a
per-site role is added against the site **id**.

Three constraints drive the design:

* **Page content is sanitized.** It lives in a text web part, and Microsoft
  publishes no allowlist of surviving HTML. The renderer emits a deliberately
  small subset: block elements, inline emphasis, anchors, and tables. No
  stylesheet can be attached, so no classes and no inline styles are emitted, and
  body headings start at `<h2>` because the page title area renders the heading.
  A test enforces the subset, so widening it has to be a deliberate decision.
* **Navigation is always carried in page content.** Quick launch and top
  navigation are not in Graph, so every page renders its own anchors and readers
  are never dependent on site chrome.
* **Page names are identity.** Graph does not allow an update to change a page's
  `name`, so the `.aspx` name is what create-versus-update matches on, compared
  case-insensitively because SharePoint file names are. Changing
  `page_name_prefix` orphans every page published under the old prefix.

Requests are sequential, not batched. Graph `$batch` caps at 20 sub-requests,
does not reduce resource unit cost, and does not guarantee ordering, so a page
create and its publish action cannot safely share a batch. At the current catalog
size the sequential cost sits well inside one minute of the smallest tenant's
throttling budget. `429` and `5xx` are retried honouring `Retry-After`.

Dry run reads the tenant but never writes it, and reports each page as a create
or an update. That distinction is what the approval workflow consumes, so keep
`plan` read-only.

Both verbs also return `content_sha256`, a digest over every page body that would
be sent. No page carries a timestamp, so the digest moves only when published
content moves — which is what makes it usable as an approval binding for a target
that writes to a tenant rather than to `--package-dir`, where the
`render_sha256` in `fingerprint.py` cannot see it.

#### Credential types

`credential_type` selects between two app-only credentials:

| Value | What it can do | Setup cost |
|---|---|---|
| `client_secret` (default) | Everything on Microsoft Graph: create, update, publish pages. | A secret in the environment variable named by `credential_env_var`. |
| `certificate` | The same, plus the SharePoint REST operations: site chrome navigation and the site home page. | A certificate on the app registration and a PEM the publisher can read. |

The split is not a preference. SharePoint's REST API refuses app-only tokens
issued from a secret: Entra stamps those `appidacr=1` and SharePoint accepts only
`appidacr=2`, which a certificate-signed client assertion produces. Graph does
not enforce this, which is why page publishing needs no certificate.

Graph and SharePoint REST need tokens for **different audiences**, so one
credential is used to mint two tokens, cached separately by resource. A key is
loaded lazily on first use, never serialized, and never present in a plan, an
evidence file, or an error: `target.credential` reports the key's *source*
(`file:<path>` or `env:<NAME>`) and nothing more.

#### Site chrome

Off by default. When `credential_type` is `certificate`:

* `navigation_mode: "site_chrome"` writes the four top-level links to
  `navigation_location` (`quicklaunch` or `topnavigationbar`). It renders the
  *identical* in-page anchors as `in_page` and then adds the chrome, so switching
  it on does not change a single page byte and cannot move `content_sha256`.
* `set_home_page: true` points the site at the generated overview page.
* `navigation_api` selects the mechanism: `nodes` adds and removes individual
  navigation nodes, `menu_state` replaces the whole tree in one
  `SaveMenuState` call.

Both operations are idempotent and run **after** the pages, so no link can point
at a page that does not exist yet. Navigation ownership is decided by URL, not by
title: only nodes pointing at generated pages are ever removed, so links a site
owner added by hand survive and are reported as foreign nodes in the plan.

Requesting either operation with `credential_type: "client_secret"` is a
configuration error raised at **dry-run** time, not a silent skip. The message
names the `appidacr` mechanism and offers both remedies. A publish that quietly
omitted the chrome would report success while leaving the site unchanged.

### site

Renders a browsable site with a landing page, per-domain pages, and a page for
every principle, standard, and pattern.

Retained for offline preview, review on a branch with no tenant, and archival —
not as the reader-facing destination. That is `sharepoint_site`. Navigation is
plain HTML and needs no scripting; search is progressive enhancement that
degrades to working links if the tenant strips JavaScript. File names are flat
and assets live in one subdirectory, because document libraries handle deep
relative paths poorly.

Because it is an archival record rather than a destination readers are sent to,
it publishes every status and marks the ones that are not in force with a notice
above the content and a badge in the index. Withholding deferred or retired
content here would leave a record that cannot say what was withheld.

It is read-only, so no governance decision is made here. Adoption is decided
where the content can be changed, which is the authoring surface — see
[`inherited_system_comparison.md`](inherited_system_comparison.md).

### backstage

Governance artifacts are `Resource` entities, not `Component` entities: a
standard is something teams consume and comply with, not something that is built
and deployed. Owners become `Group` entities, and traceability from standard to
principle is expressed with `dependsOn` so the Backstage graph shows why a
standard exists.

Entities are generated. Hand-editing them means the next build silently reverts
the change.

Status and adoption appear as labels so a team can filter the catalog. Retired
entities are not emitted at all, and `dependsOn` edges into a withheld entity
are pruned with it — Backstage rejects an entity referencing something the
catalog does not contain, so an unpruned edge would fail the whole import.

### Links

The governance repository's `config/publish.config.json` can carry a top-level
`links` block that turns an artifact into a link back to its source, so no
repository address is written into this toolchain. (It is not part of
`platform.yaml`, which accepts only `format` and `repository`.) Each key is a
URL template:

| Key | Read today by |
| --- | --- |
| `source_url_template` | Backstage, as the fallback for `backstage.io/view-url` |
| `edit_url_template` | Backstage, as the fallback for `backstage.io/edit-url` |
| `source_at_commit_url_template` | No target yet; reserved for later targets |
| `backstage_entity_url_template` | No target yet; reserved for later targets |

The placeholders are `{path}`, `{commit}`, `{ref}`, `{version}`, `{kind}`, `{id}`,
`{id_lower}` and `{name}`. A template that uses any other placeholder, or one the
target cannot supply, is refused. `{path}` is normalized to forward slashes and
percent-encoded, so a file name with a space or `#` still makes a working link.
A target's own template (for example `publishing.backstage.source_url_template`)
wins over the shared one.

### auditboard

Only `Adopted` standards become controls. A non-adopted standard is omitted from
`controls.csv` entirely rather than exported with a non-active status column,
because omission is the only behaviour that stays safe when someone imports the
file without reading it. A status column protects nothing if the importer does
not filter on it, and the failure is silent and in the unsafe direction.

Omission alone would be wrong for a control that previously existed, so
`Retired` standards are written to `withdrawn_controls.csv` with a withdrawal
reason. That is an explicit instruction to close the control, not a disappearance
AuditBoard has to interpret. Standards excluded for any other reason are listed
in `excluded_standards.csv` with their status, so the gap between the content set
and the control set is visible rather than inferred.

A standard becomes a control; each authored requirement becomes its own testable
row in `control_requirements.csv`. Auditors test requirements, not documents, so
exporting whole statements as single controls would make the catalog untestable.
Requirements and crosswalk rows follow the same adopted-only filter as controls,
so no requirement can reference a control that was not exported.

Each requirement's id and obligation are authored in the standard, as
`- R01 (must): ...`. The id is `<control id>-R01` and is never renumbered, so
inserting or withdrawing a statement does not move another requirement's test
history. The obligation (`must`, `should`, `may`) is the one the standard
states, exported as `Mandatory`, `Recommended` or `Optional`. Content without
authored ids falls back to position and wording, and the quality gate will not
let such a standard be `Adopted`.

Control IDs derive from standard IDs, so identity is stable across exports and
AuditBoard history stays attached to the right control. `control_type` and
`control_frequency` are deliberately not inferred from governance content; they
are set during onboarding.

### oscal

The tool-neutral form of the same control export, for whichever GRC tool
replaces AuditBoard: an OSCAL 1.1.2 catalog (`catalog.oscal.json`). It makes the
same selection as `auditboard` (both ask `docs_studio_publish.controls`): only
`Adopted` standards are controls, and a `Retired` one is a control with
`status: withdrawn`, which is OSCAL's own way of saying close it.

- A standard is a control, grouped by domain, labelled with the same prefixed id
  the `auditboard` export uses, so the two exports join.
- Each authored requirement is a statement item labelled with its permanent
  requirement id, with its obligation as a property.
- `verification_summary`, `evidence_types` and `required_fields` are an
  `assessment-method` part.
- Each framework reference is a link to a back-matter resource described from
  the reference catalog the model carries (`references`).
- Properties OSCAL does not define carry `prop_namespace`, a URI the
  organization owns; empty means the toolchain's URN.
- Every uuid is a version-5 uuid of a stable name, so the same content gives
  the same catalog.

A tool that imports OSCAL reads the catalog directly; one that does not gets a
thin projection of it, which is what `auditboard` is. Test procedures,
frequency, results and exception instances stay in the GRC tool.

### collibra

Not implemented. The model already carries the fields an asset import needs, so
add a target module if Collibra becomes a required consumer. Do not export to it
from documents.

## Adding A Target

1. Add a module under `docs_studio_publish/targets/`.
2. Subclass `PublishTarget`, set `name`, `description`, and the `requires_*`
   flags. The CLI reads those flags to fail fast with a useful message instead
   of crashing partway through on a missing input.
3. Implement `plan` and `publish`. For a target that writes files, render into a
   `{relative_path: content}` mapping, then use `plan_rendered_files` and
   `write_rendered_files` — they keep output byte-stable across platforms. For a
   remote target, take the transport from `context.http_client` and never build
   one; that is what keeps tests off the network. Set `plan_reads_target` if
   `plan` must query the destination to be meaningful, and the CLI will supply a
   transport for `dry-run` too. `plan` may read; it must never write.
4. Return `target_result(...)` so evidence stays uniform.
5. Register the target in `docs_studio_publish/targets/__init__.py`.
6. Add a `publishing.<target>` section to the sample config.
7. Add tests. Assert field mapping and that rendering twice produces identical
   bytes.

Generated output must be deterministic. Approvals bind to a content hash, so the
same model has to produce the same bytes on a developer's Windows workstation
and on a Linux build agent. `write_rendered_files` handles the newline half of
this; sort collections yourself and never write a timestamp into content that is
hashed.
