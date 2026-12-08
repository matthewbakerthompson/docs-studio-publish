# Single source: what the toolchain keeps here

The single-source content -- the principles, standards and patterns, the chunks
and fragments they place, the templates, the doctype rules and the glossary --
lives in the governance repository, which says where each is in its
`governance.yaml`. See
[decision 0007](../decisions/0007-governance-content-lives-in-its-own-repository.md).

What stays here is what belongs to the toolchain:

| Path | What it is |
| --- | --- |
| `export_templates/export_template.html`, `export.css`, `reference.docx` | The default branded templates. A governance repository that names its own (`paths.export_templates`) replaces them for its builds. |
| `export_templates/export_toolchain.v1.json` | The pinned Pandoc and PDF-engine versions. Covered by `presentation_sha256`, so a renderer change needs governance approval. |
| `schemas/model.v1.schema.json` | The canonical model's schema: the contract every publish target reads. |
| `schemas/export_toolchain.v1.schema.json` | The schema of the toolchain declaration. |

## Building

```powershell
python scripts\build_single_source_doc_system.py --governance-root <governance repository> --with-pandoc
```

The builder reads `governance.yaml` for the content paths, the template engine
roots, the document variables and the export templates, and the governance
repository's `config/publish.config.json` for everything else. It resolves
chunks and fragments, builds and validates the canonical model, runs the content
quality gate, renders the site and the documents, and writes the SharePoint
package -- all under the governance repository's `artifacts/doc_system/`:

- `catalog/model.v1.json` (the canonical model) and
  `catalog/standards_catalog.enterprise.v1.csv`
- `site/index.html`
- `documents/` (the catalog, the styled templates, and each published source
  document, as DOCX, PDF and HTML)
- `sharepoint_package/` (the upload-ready bundle and its manifest)
- `quality_report.v1.json`, `build_summary.v1.json`

Without Pandoc the builder falls back to Python exporters (`python-docx`,
`reportlab`, from the `build-docs` extra), whose output is plain and unbranded
and lands under the same filenames. `--strict-exports` turns that downgrade into
a build failure; `build_summary.v1.json` records the route every format took.
