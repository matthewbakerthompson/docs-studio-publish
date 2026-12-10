# Developer Guide

> **Where the content is.** Since 2026-12-02 the governance content lives in its own
> repository, `architecture-governance-method`, and this repository holds only the
> toolchain ([decision 0007](decisions/0007-governance-content-lives-in-its-own-repository.md)).
> Content paths below -- `principles/`, `standards/`, `patterns/`, `chunks/`,
> `config/publish.config.json` and the rest -- are paths in that repository, and the
> commands run from its root with this toolchain installed.

This guide is for developers maintaining or extending the Docs Studio publish distribution.

Standing the system up in a tenant is a different job, and most of it is portal
work rather than code: app registrations, permission grants, SharePoint sites, a
retention label, Azure DevOps environments and checks.
[`setup_checklist.md`](setup_checklist.md) is the ordered list, naming who can
perform each step and what silently does nothing until they have. Start there
before wondering why a publish reports a destination as unconfigured.

## System Overview

The repository has three major responsibilities:

1. Maintain governance source content for principles, standards, and patterns.
2. Build that content into a canonical model and distributable document outputs.
3. Publish or project those outputs to downstream channels such as SharePoint and Backstage.

The intended flow is:

```text
governance repository (content + governance.yaml + config/publish.config.json)
  -> scripts/build_single_source_doc_system.py --governance-root <it>
  -> artifacts/doc_system/catalog/model.v1.json
  -> artifacts/doc_system/site/index.html
  -> artifacts/doc_system/documents/*
  -> artifacts/doc_system/sharepoint_package/*
  -> docs_studio_publish CLI validate/dry-run/publish
```

Backstage assets are a parallel consumer of the same governance model. They should point back to canonical source documents rather than becoming a second source of truth.

## Key Directories

- `principles/`, `standards/` and `patterns/`: canonical governance markdown for principles, standards, and patterns.
- `docs/single_source/`: build config, reusable chunks, fragments, schemas, glossary, templates, and export assets.
- `reference/`: reference catalogs and generated-support files consumed by the build.
- `docs_studio_publish/`: reusable Python package for package validation, evidence, approval, and publishing.
- `docs_studio_publish/targets/`: one module per publish target behind a common interface — `sharepoint`, `sharepoint_site`, `site`, `backstage`, `auditboard`. See `docs/publish_targets.md`.
- `scripts/build_single_source_doc_system.py`: build/conversion pipeline.
- `scripts/template_engine.py`: markdown frontmatter, variable, chunk, and include processing.
- `scripts/sharepoint_connector.py`: compatibility wrapper around `docs_studio_publish.cli`.
- `backstage/`: portable Backstage catalog, entity, scaffolder, and TechDocs seed assets.
- `artifacts/`: generated outputs. This directory is ignored by git.

## Build And Export

Run the standard build from the repository root:

```powershell
python .\scripts\build_single_source_doc_system.py
```

Run the Pandoc-backed build when Pandoc is installed:

```powershell
python .\scripts\build_single_source_doc_system.py --with-pandoc
```

The build reads `config/publish.config.json`. That config controls source globs, output paths, export formats, template engine roots, and SharePoint publish settings.

Add `--strict-exports` when the exports matter. Without it, a missing renderer
downgrades the output silently — a PDF produced by a fallback exporter rather
than the branded one still lands on disk with the same filename. With it, a
downgrade is an error.

PDF export runs `pagedjs-cli` on Node, invoked directly rather than through
Pandoc's `--pdf-engine`, so **Node and `npm ci` are prerequisites for a full
build**, not just for diagrams. WeasyPrint is opt-in only, via
`DOCS_STUDIO_PDF_ENGINE=weasyprint`; it is not in the automatic engine search.
Pandoc and `pagedjs-cli` versions are declared in
`docs/single_source/export_templates/export_toolchain.v1.json`, checked by
`python -m docs_studio_publish.toolchain --verify --json`, and covered by
`presentation_sha256` — so changing one can require governance approval.

## Publish CLI

Use the module CLI for package operations:

```powershell
python -m docs_studio_publish.cli validate --package-dir .\artifacts\doc_system\sharepoint_package --json
python -m docs_studio_publish.cli dry-run --config .\config\publish.config.json --package-dir .\artifacts\doc_system\sharepoint_package --json
python -m docs_studio_publish.cli publish --config .\config\publish.config.json --package-dir .\artifacts\doc_system\sharepoint_package --json
```

Dry-run must not require credentials or network access. Live publish authenticates to Microsoft Graph, resolves the target site/library, uploads manifest-listed files, and writes evidence.

`--target` selects among the five publish targets; `targets` lists them with what each one needs. Other subcommands worth knowing: `quality` for the content quality gate, `verify-tenant` and `check-credential` for tenant and credential readiness, and the register commands in `docs_studio_publish.register_cli`. `python -m docs_studio_publish.cli --help` is authoritative.

`--site-url`, `--tenant-id` and `--client-id` retarget a run away from the configured destination. Any of them forces the run to `non_production`, which is not a label but a behaviour: see `docs/decisions/0003-non-production-publish-targeting.md`.

## Evidence And Integrity

The publish package contains `sharepoint_manifest.v1.json`. Validation checks:

- required manifest fields
- manifest-listed files exist
- file paths are relative and safe
- per-file SHA-256 hashes
- deterministic bundle hash over normalized manifest-relative paths

Dry-run and publish can write evidence under `publish_evidence/`. Evidence is intended for audit and troubleshooting.

## Backstage Integration

The `backstage/` folder is not a runnable Backstage app. It contains seed assets for an existing Backstage instance:

- catalog locations
- entity seeds
- scaffolder templates
- TechDocs wrapper content

Do not copy generated Backstage runtime files into this repository. Scaffolder skeleton files may include template expressions and are not expected to parse as plain YAML before Backstage renders them.

## Verifying a change

There is one command, and it replaces the per-module test invocations, the
compile checks, and the manual build-and-validate smoke test that used to live
here:

```powershell
python .\scripts\verify.py
```

One process runs the mermaid parse check, the internal link check, the test
suite, the diagram render, the `--with-pandoc` build, and PDF content
extraction, then prints a single report naming every phase and what it skipped.
The PDF phase also checks that every table cell the printed page shows and
every code-block line of each document's HTML export is in its PDF, once, with each code line on its own,
and that no page is blank: at page breaks paged.js has dropped table rows and
cut off, run together and repeated code blocks.
Exit codes: `0` verified, `1` a phase failed, `2` the content quality gate, `3`
a downgraded export under `--strict-exports`, `4` a phase could not run.

Phases can be excluded — `--skip-build`, `--skip-tests`, `--skip-diagrams`,
`--only tests` — and the report says which were excluded so a partial run cannot
be mistaken for a full one. Use them while iterating, not before claiming a
change is done. Diagram rendering already skips itself when no mermaid source
has changed, so the full run is usually the cheap option anyway.

## Extension Points

- Add new document types in `docs/single_source/schemas/doctype_registry.v1.json`.
- Add reusable text in `chunks/` and register it in `chunks/registry/chunk_registry.v1.json`.
- Add build outputs in `scripts/build_single_source_doc_system.py`.
- Add a publish destination by implementing the target interface in `docs_studio_publish/targets/base.py` and registering it: validate locally, keep credentials external, emit structured evidence. Read governance policy through `PublishTarget.governance_policy_config`, never straight out of the config dictionary — a target-specific `publishing.<target>.governance` block wins over the top-level one, and a target that reads only the former silently falls back to the default policy when the config declares it at the top level. That was a real bug in `backstage` and `auditboard`.
- Change the status vocabulary in `docs_studio_publish/lifecycle.py`. It decides what reaches AuditBoard as an asserted control and what is instead recorded as deliberately excluded, so it is a governance change, not a labelling one.
- Governance approval is implemented in `docs_studio_publish.approval`, `docs_studio_publish.ado_approval`, `docs_studio_publish.fingerprint`, and `azure-pipelines/governance-approval.yml`.

## Governance Approval

**Approval binds to what would be published, not to which files the pull request
touched.** If you remember one thing from an older version of this guide, replace
it with that: the gate used to be path-based, and it is not any more.

The pipeline fingerprints the build and fingerprints the merge target, and
approval is required when any of three digests moved:

| Digest | Moves when |
|---|---|
| `content_sha256` | The published requirements themselves changed |
| `render_sha256` | Document assembly changed |
| `presentation_sha256` | An export template, the CSS, or a pinned renderer version changed |

A governed path is still a trigger, retained so the gate is never *weaker* than
the path-based one it replaces:

- `documents/**`, `chunks/**`, `fragments/**`, `templates/**`, `branding/**` or `pipelines/**`
- `{principles,standards,patterns}/**`

But the important consequence runs the other way. **Chunks, fragments, export
templates, and build code can all require approval**, because any of them can
rewrite the text of every standard without touching a governed folder. A
refactor that leaves published output byte-identical requires none.

The **approval authority is an Azure DevOps Environment check** on the
`GovernanceApproval` stage — one of three stages, alongside `Validate` and
`Publish`. A Teams card notifies approvers and links them to the decision; it
carries no authority, nothing it returns is trusted, and it is optional. The
Power Automate *callback* design that earlier versions of this guide described is
retired; nothing calls back.

Approval is bound to commit SHA, bundle hash, and publication fingerprint, and
`Publish` recomputes the fingerprint from what it is about to publish rather than
reading it out of the evidence. Requester and approver must be different
principals, decided by a three-valued comparison in `docs_studio_publish.identity`
where an unresolvable identity is a refusal rather than a pass.

See `docs/teams_approval_workflow.md` for the environments, checks, variable
groups, branch policy, duties model, break-glass path, and evidence contract, and
`docs/publication_register.md` for what is recorded after a publish — which is a
record, and is read by nothing that gates one.

## Common Pitfalls

- Do not edit files under `artifacts/` by hand; rebuild them.
- Do not write a pinned version number into prose or a second config file. The declaration that owns the pin is the only place it may appear.
- Do not make the publication register an input to anything. It records what was published; a gate that reads it becomes checkable by editing the record.
- Do not put secrets in config files. Use environment variables.
- Do not use `examples/doc_system_config.sample.json` as the build config. It is a SharePoint publish-settings sample.
- Do not make Backstage a second source of truth. It should consume generated/cataloged projections.
- Do not change manifest hash behavior without updating tests for nested paths and duplicate basenames.
