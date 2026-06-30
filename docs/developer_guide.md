# Developer Guide

This guide is for developers maintaining or extending the Docs Studio publish distribution.

## System Overview

The repository has three major responsibilities:

1. Maintain governance source content for principles, standards, and patterns.
2. Build that content into a canonical model and distributable document outputs.
3. Publish or project those outputs to downstream channels such as SharePoint and Backstage.

The intended flow is:

```text
DocsStudio/EAFoundations + docs/single_source config
  -> scripts/build_single_source_doc_system.py
  -> artifacts/doc_system/catalog/model.v1.json
  -> artifacts/doc_system/site/index.html
  -> artifacts/doc_system/documents/*
  -> artifacts/doc_system/sharepoint_package/*
  -> docs_studio_publish CLI validate/dry-run/publish
```

Backstage assets are a parallel consumer of the same governance model. They should point back to canonical source documents rather than becoming a second source of truth.

## Key Directories

- `DocsStudio/EAFoundations/`: canonical governance markdown for principles, standards, and patterns.
- `docs/single_source/`: build config, reusable chunks, fragments, schemas, glossary, templates, and export assets.
- `docs/EAFoundations/`: reference catalogs and generated-support files consumed by the build.
- `docs_studio_publish/`: reusable Python package for package validation, evidence, SharePoint dry-run, and live publish.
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

The build reads `docs/single_source/doc_system_config.v1.json`. That config controls source globs, output paths, export formats, template engine roots, and SharePoint publish settings.

## Publish CLI

Use the module CLI for package operations:

```powershell
python -m docs_studio_publish.cli validate --package-dir .\artifacts\doc_system\sharepoint_package --json
python -m docs_studio_publish.cli dry-run --config .\docs\single_source\doc_system_config.v1.json --package-dir .\artifacts\doc_system\sharepoint_package --json
python -m docs_studio_publish.cli publish --config .\docs\single_source\doc_system_config.v1.json --package-dir .\artifacts\doc_system\sharepoint_package --json
```

Dry-run must not require credentials or network access. Live publish imports `requests`, authenticates to Microsoft Graph, resolves the target site/library, uploads manifest-listed files, and writes evidence.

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

## Tests

Run focused tests after changing package, build, or publish behavior:

```powershell
python -m unittest scripts.testing.publish.test_publish_config -v
python -m unittest scripts.testing.publish.test_manifest_validation -v
python -m unittest scripts.testing.publish.test_sharepoint_dry_run -v
python -m unittest scripts.testing.publish.test_sharepoint_graph_client -v
python -m unittest scripts.testing.publish.test_publish_cli -v
```

Run compile checks after changing Python modules:

```powershell
python -m py_compile .\scripts\build_single_source_doc_system.py .\scripts\template_engine.py .\docs_studio_publish\*.py .\scripts\sharepoint_connector.py
```

Run a real package smoke test after build or manifest changes:

```powershell
python .\scripts\build_single_source_doc_system.py --with-pandoc
python -m docs_studio_publish.cli validate --package-dir .\artifacts\doc_system\sharepoint_package --json
python -m docs_studio_publish.cli dry-run --config .\docs\single_source\doc_system_config.v1.json --package-dir .\artifacts\doc_system\sharepoint_package --json
```

## Extension Points

- Add new document types in `docs/single_source/schemas/doctype_registry.v1.json`.
- Add reusable text in `docs/single_source/chunks/` and register it in `chunks/registry/chunk_registry.v1.json`.
- Add build outputs in `scripts/build_single_source_doc_system.py`.
- Add publish destinations by following the `docs_studio_publish.sharepoint` pattern: validate locally, keep credentials external, emit structured evidence.
- Governance approval is implemented in `docs_studio_publish.approval` and `azure-pipelines/governance-approval.yml`. It binds Teams approvals to commit SHA and package hash for changes under the obvious `Principles`, `Standards`, and `Patterns` folders only.

## Governance Approval

Management approval is required only when a pull request changes governed content under:

- `docs/EAFoundations/Principles/**`
- `docs/EAFoundations/Standards/**`
- `docs/EAFoundations/Patterns/**`
- `DocsStudio/EAFoundations/Principles/**`
- `DocsStudio/EAFoundations/Standards/**`
- `DocsStudio/EAFoundations/Patterns/**`

Supporting files such as chunks, fragments, templates, Backstage assets, and pipeline code do not trigger management approval.

See `docs/teams_approval_workflow.md` for Azure DevOps pipeline setup, Power Automate callback design, and approval evidence contract.

## Common Pitfalls

- Do not edit files under `artifacts/` by hand; rebuild them.
- Do not put secrets in config files. Use environment variables.
- Do not use `examples/doc_system_config.sample.json` as the build config. It is a SharePoint publish-settings sample.
- Do not make Backstage a second source of truth. It should consume generated/cataloged projections.
- Do not change manifest hash behavior without updating tests for nested paths and duplicate basenames.
