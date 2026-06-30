# Docs Studio Publish

Exportable Docs Studio publishing utilities for building, validating, dry-running, and publishing SharePoint-ready documentation packages.

## What Is Included

- `docs_studio_publish/`: reusable Python package.
- `scripts/sharepoint_connector.py`: legacy-compatible wrapper for existing automation.
- `examples/doc_system_config.sample.json`: SharePoint publish-settings sample.
- `docs/sharepoint_publish_runbook.md`: setup and operating runbook.
- `docs/publish_package_contract.md`: manifest, CLI, and evidence contract.
- `scripts/testing/publish/`: focused unit tests for the package and wrapper.

## Install

```powershell
python -m pip install -e .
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

## Test

```powershell
python -m unittest scripts.testing.publish.test_publish_config -v
python -m unittest scripts.testing.publish.test_manifest_validation -v
python -m unittest scripts.testing.publish.test_sharepoint_dry_run -v
python -m unittest scripts.testing.publish.test_sharepoint_graph_client -v
python -m unittest scripts.testing.publish.test_publish_cli -v
```
