# Docs Studio Publish

Exportable Docs Studio publishing utilities and starter governance repository for building, validating, dry-running, and publishing standards, patterns, principles, and supporting documentation.

## What Is Included

- `docs_studio_publish/`: reusable Python package.
- `DocsStudio/EAFoundations/`: source governance content organized by principles, standards, and patterns.
- `docs/EAFoundations/`: generated/reference EA foundation catalogs used by the build pipeline.
- `docs/single_source/`: build configuration, reusable chunks, fragments, schemas, glossary, and export templates.
- `scripts/build_single_source_doc_system.py`: builds the canonical model, HTML site, DOCX/PDF/HTML document outputs, and SharePoint package.
- `scripts/template_engine.py`: resolves variables, chunks, fragments, and lightweight frontmatter.
- `scripts/sharepoint_connector.py`: legacy-compatible wrapper for existing automation.
- `backstage/`: curated Backstage catalog, entity, template, and TechDocs seed assets.
- `examples/doc_system_config.sample.json`: SharePoint publish-settings sample.
- `docs/sharepoint_publish_runbook.md`: setup and operating runbook.
- `docs/publish_package_contract.md`: manifest, CLI, and evidence contract.
- `docs/teams_approval_workflow.md`: Azure DevOps + Teams approval gate for governed content changes.
- `docs/repository_structure.md`: content structure and generated-output guide.
- `docs/developer_guide.md`: maintainer architecture, workflows, extension points, and pitfalls.
- `CONTRIBUTING.md`: contributor setup, test commands, and PR checklist.
- `NOTICE.md`: attribution and permitted-source notice for the original repository.
- `scripts/testing/publish/`: focused unit tests for the package and wrapper.
- `azure-pipelines/governance-approval.yml`: Azure DevOps pipeline for governance approval gating.

## Attribution

This repository includes functionality and content copied and adapted with permission from Matthew Baker Thompson's `ArchitectureMethod` repository. See `NOTICE.md`.

## Install

```powershell
python -m pip install -e .
```

For best DOCX/PDF/HTML output, install Pandoc on the workstation. Without Pandoc, the build uses Python fallback exporters for DOCX and PDF where available.

## Build The Docs System

```powershell
python .\scripts\build_single_source_doc_system.py
```

For Pandoc-backed DOCX/PDF/HTML exports:

```powershell
python .\scripts\build_single_source_doc_system.py --with-pandoc
```

Outputs are written under:

```text
artifacts/doc_system/
```

## Validate A Package

```powershell
python -m docs_studio_publish.cli validate --package-dir .\artifacts\doc_system\sharepoint_package --json
```

## Dry Run

```powershell
python -m docs_studio_publish.cli dry-run --config .\examples\doc_system_config.sample.json --package-dir .\artifacts\doc_system\sharepoint_package --json
```

Dry-run validates the local package and writes evidence without SharePoint credentials or network calls.

## Live Publish

See `docs/sharepoint_publish_runbook.md` for Azure app registration assumptions, safer secret handling, and troubleshooting.

## Governance Approval

Management approval is required only when a pull request changes governed content under the obvious `Principles`, `Standards`, or `Patterns` folders. Engineering-only changes continue through the normal pipeline without Teams approval.

See `docs/teams_approval_workflow.md` for Azure DevOps pipeline setup, Power Automate flow design, and approval evidence contract.

## Developer Documentation

- Start with `docs/operations_guide.md` for day-to-day content, export, approval, and publishing workflow.
- Use `docs/developer_guide.md` for architecture and maintenance guidance.
- Use `CONTRIBUTING.md` for day-to-day branch, build, test, and PR workflow.
- Use `docs/repository_structure.md` when adding or reorganizing standards, patterns, principles, chunks, or templates.

## Backstage

The `backstage/` folder contains portable seed assets:

- `catalog/`: Backstage location descriptors.
- `entities/`: catalog entities for EA foundations and pilot examples.
- `templates/`: scaffolder template seed assets.
- `techdocs/`: TechDocs wrapper content.

The generated Backstage sandbox runtime from the source repository is intentionally excluded. Import these assets into an existing Backstage instance or a dedicated Backstage app.

See `backstage/README.md` for notes on Scaffolder template files that contain pre-render YAML/template expressions.

## Test

```powershell
python -m unittest scripts.testing.publish.test_publish_config -v
python -m unittest scripts.testing.publish.test_manifest_validation -v
python -m unittest scripts.testing.publish.test_sharepoint_dry_run -v
python -m unittest scripts.testing.publish.test_sharepoint_graph_client -v
python -m unittest scripts.testing.publish.test_publish_cli -v
python -m unittest scripts.testing.approval.test_approval -v
```
