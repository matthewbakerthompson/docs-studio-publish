# Docs Repository Structure

This repository includes a reusable governance content structure that can be adapted for an enterprise architecture, standards, and patterns program.

## Source Content

```text
DocsStudio/EAFoundations/
  Principles/
  Standards/
  Patterns/
```

- `Principles/` contains individual principle markdown files grouped by domain.
- `Standards/` contains individual standard markdown files grouped by architecture domain.
- `Patterns/` contains reusable architecture pattern markdown files.

The current content is a starter governance corpus and can be renamed, edited, or reclassified for a target organization.

## Build Configuration

```text
docs/single_source/
  doc_system_config.v1.json
  chunks/
  export_templates/
  fragments/
  glossary/
  schemas/
  templates/
```

- `doc_system_config.v1.json` maps source folders to generated outputs.
- `chunks/` and `fragments/` provide reusable text blocks.
- `schemas/` and registry files define document types and chunk contracts.
- `export_templates/` contains HTML/CSS/Pandoc export assets.
- `templates/` contains policy, procedure, and standard source templates.

## Reference Catalogs

```text
docs/EAFoundations/
```

This folder contains reference catalogs and generated-support files used by the build pipeline. The build can regenerate the standards CSV index from individual standards.

## Generated Outputs

Generated files are written under:

```text
artifacts/doc_system/
```

This folder is ignored by git. Typical outputs include:

- `catalog/model.v1.json`
- `site/index.html`
- `documents/*.docx`
- `documents/*.pdf`
- `documents/*.export.html` when Pandoc-backed HTML export is enabled
- `sharepoint_package/`

## Backstage Assets

```text
backstage/
  catalog/
  entities/
  templates/
  techdocs/
```

These are portable seed assets for an existing Backstage instance. The runnable Backstage sandbox application is intentionally not included.
