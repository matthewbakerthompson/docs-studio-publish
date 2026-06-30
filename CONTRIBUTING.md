# Contributing

## Setup

Use Python 3.10 or later.

```powershell
python -m pip install -e .
```

Pandoc is recommended for branded DOCX and HTML exports. The build can use Python fallbacks for DOCX and PDF when Pandoc is unavailable.

## Branch Workflow

Create a feature branch for changes:

```powershell
git checkout -b feature/<short-description>
```

Keep generated artifacts out of commits unless a reviewer explicitly asks for them. The `artifacts/` directory is ignored by default.

## Making Content Changes

Canonical source files live under:

```text
DocsStudio/EAFoundations/
```

Use existing domain folders and frontmatter patterns when adding principles, standards, or patterns.

After content changes, run:

```powershell
python .\scripts\build_single_source_doc_system.py
python -m docs_studio_publish.cli validate --package-dir .\artifacts\doc_system\sharepoint_package --json
python -m docs_studio_publish.cli dry-run --config .\docs\single_source\doc_system_config.v1.json --package-dir .\artifacts\doc_system\sharepoint_package --json
```

If your pull request changes governed content under `Principles`, `Standards`, or `Patterns`, expect the Azure DevOps governance approval pipeline to request a Teams management approval before merge. See `docs/teams_approval_workflow.md`.

## Making Pipeline Changes

Pipeline code lives mainly in:

- `scripts/build_single_source_doc_system.py`
- `scripts/template_engine.py`
- `docs_studio_publish/`

After pipeline changes, run:

```powershell
python -m unittest scripts.testing.publish.test_publish_config -v
python -m unittest scripts.testing.publish.test_manifest_validation -v
python -m unittest scripts.testing.publish.test_sharepoint_dry_run -v
python -m unittest scripts.testing.publish.test_sharepoint_graph_client -v
python -m unittest scripts.testing.publish.test_publish_cli -v
python -m unittest scripts.testing.approval.test_approval -v
python -m py_compile .\scripts\build_single_source_doc_system.py .\scripts\template_engine.py .\docs_studio_publish\*.py .\scripts\sharepoint_connector.py
```

Also run a real build and package validation:

```powershell
python .\scripts\build_single_source_doc_system.py --with-pandoc
python -m docs_studio_publish.cli validate --package-dir .\artifacts\doc_system\sharepoint_package --json
```

## Making SharePoint Publish Changes

Do not add secrets to the repository. Live publish reads the client secret from the environment variable named by config.

Before live publish changes are accepted, verify:

- dry-run works without credentials
- structured errors are returned for missing config or missing secret
- retry behavior is covered by tests
- evidence still includes package hash, target, per-file results, and errors

## Making Backstage Changes

Backstage assets live under:

```text
backstage/
```

Do not add a generated Backstage app runtime to this repository. Keep this folder to portable catalog, entity, scaffolder, and TechDocs seed assets.

Files under `backstage/templates/*/skeleton/` may include Backstage template expressions and are not expected to parse as final YAML until rendered.

## Pull Request Checklist

- [ ] Explain whether the change affects content, build, publish, Backstage, docs, or governance approval.
- [ ] Run the relevant tests and include command output in the PR.
- [ ] Run a build when changing source content or pipeline code.
- [ ] Validate the generated SharePoint package after build-related changes.
- [ ] Note whether the PR changes governed `Principles`, `Standards`, or `Patterns` content and therefore requires Teams management approval.
- [ ] Keep secrets and generated artifacts out of the commit.
- [ ] Update documentation when workflows, commands, or folder responsibilities change.
