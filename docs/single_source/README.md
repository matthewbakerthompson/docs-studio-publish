# Single Source Documentation System

This system makes your principles/standards/patterns stack **modular and synchronized**:

- Update canonical sources once
- Rebuild
- Outputs update everywhere (HTML, SharePoint package, and document sets)

## Canonical Sources

Configured in `docs/single_source/doc_system_config.v1.json`:

- `DocsStudio/EAFoundations/Principles/*/*.md`
- `DocsStudio/EAFoundations/Standards/*/*.md`
- `DocsStudio/EAFoundations/Patterns/PAT-*.md`

## Semantic Chunk and Glossary Sources

- `docs/single_source/chunks/registry/chunk_registry.v1.json`
- `docs/single_source/chunks/**/*`
- `docs/single_source/schemas/doctype_registry.v1.json`
- `docs/single_source/glossary/glossary_registry.v1.json`

Chunk usage syntax:

- `{{chunk:cross.governance.change_history.v1}}`
- `{{chunk:cross.governance.glossary_reference.v1}}`

Central glossary source document:

- `docs/single_source/glossary/CENTRAL_GLOSSARY_V1.md`

## Versioning and Approval

Docs should include semantic chunks for version and approval evidence:

- `{{chunk:cross.governance.version_control_record.v1}}`
- `{{chunk:cross.governance.approval_record.v1}}`

Build the governance register:

```powershell
python .\scripts\build_docs_governance_register.py
```

Run the hard governance gate (CI-safe):

```powershell
python .\scripts\build_docs_governance_register.py --fail-on-issues
```

Validate ARB signoff records (schema gate):

```powershell
python .\scripts\validate_arb_signoffs.py --fail-on-issues
```

Signoff store scaffold:

- `artifacts/doc_system/governance/arb_signoffs.v1.json`
- `docs/single_source/schemas/arb_signoffs.schema.v1.json`

Upsert signoff record safely (no manual JSON edits):

```powershell
python .\scripts\upsert_arb_signoff.py `
  --document-id POL-001 `
  --document-version 1.0 `
  --bundle-hash <64-char-sha256> `
  --approval-status approved `
  --arb-cycle-id ARB-2026-03-15 `
  --approved-by "jane.doe,alex.lee" `
  --chair-approved true `
  --decision-date 2026-03-15 `
  --approval-reference "ARB-DEC-2026-0315-01" `
  --approval-evidence-link "https://sharepoint/site/arb/minutes/2026-03-15" `
  --strict-validate
```

Approve against the latest built bundle hash (auto-read from `build_summary.v1.json`):

```powershell
python .\scripts\approve_arb_signoff.py `
  --document-id POL-001 `
  --document-version 1.0 `
  --arb-cycle-id ARB-2026-03-15 `
  --approved-by "jane.doe,alex.lee" `
  --chair-approved true `
  --decision-date 2026-03-15 `
  --approval-reference "ARB-DEC-2026-0315-01" `
  --approval-evidence-link "https://sharepoint/site/arb/minutes/2026-03-15" `
  --strict-validate
```

List signoffs:

```powershell
python .\scripts\list_arb_signoffs.py
python .\scripts\list_arb_signoffs.py --document-id POL-001 --latest-only
```

Revoke signoff (non-destructive, sets status to deferred):

```powershell
python .\scripts\revoke_arb_signoff.py `
  --signoff-id <signoff-id> `
  --reason "Superseded by updated version" `
  --strict-validate
```

Conversion scope baseline report (standards/procedures/patterns):

```powershell
python .\scripts\analyze_docs_conversion_scope.py
```

Seed and apply EA title chunks into the live EA docs (Principles, Standards, Patterns):

```powershell
python .\scripts\seed_ea_title_chunks.py
python .\scripts\apply_ea_title_chunks.py
```

Or run both in one step:

```powershell
npm run docs:chunks:sync:ea-titles
```

Build chunk library catalog:

```powershell
python .\scripts\build_chunk_library.py
```

Build chunk impact report (usage by document):

```powershell
python .\scripts\chunk_impact_report.py
python .\scripts\chunk_impact_report.py --chunk-id ea.title.standard.app-01.v1
```

Chunk library outputs:

- `docs/single_source/chunks/CHUNK_LIBRARY_V1.md`
- `docs/single_source/templates/CHUNK_LIBRARY_V1.md`
- `artifacts/doc_system/site/chunk_library.html`
- `artifacts/doc_system/governance/chunk_library.v1.json`

Promotion gate (hash-bound to ARB signoff):

```powershell
python .\scripts\promote_docs_if_approved.py
```

Release workflow entrypoint:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\pipelines\promote_docs_artifacts.ps1
```

## Builder

Script:

- `scripts/build_single_source_doc_system.py`

Run:

```powershell
python scripts\build_single_source_doc_system.py
```

Optional DOCX/PDF conversion (requires pandoc on PATH):

```powershell
python scripts\build_single_source_doc_system.py --with-pandoc
```

Without pandoc, the builder falls back to Python exporters (`python-docx` and
`reportlab`) if they are installed — they are in the `build-docs` extra, not the
core dependency set. **Their output is plain and unbranded**, and it lands under
the same filenames as the branded export, so a fallback PDF is not obviously a
fallback. `--strict-exports` turns that downgrade into a build failure; use it
whenever the exports matter. `build_summary.v1.json` records the route taken for
every format either way.

## Outputs

Generated under `artifacts/doc_system/`:

- `catalog/model.v1.json` (normalized model + traceability)
- `site/index.html` (styled catalog page)
- `documents/psp_catalog.v1.md` (compiled markdown catalog)
- `documents/policy_template.styled.md`
- `documents/procedure_template.styled.md`
- `documents/general_standard_template.styled.md`
- `sharepoint_package/*` (upload-ready bundle + manifest)
- `build_summary.v1.json` (build metadata)

Corresponding `.docx` and `.pdf` files are produced for the catalog and templates either through pandoc (preferred when requested) or built-in fallback exporters.

## Why This Is Modular

The model is built from the source files each run:

- Standards keep references to derived principles and supporting patterns
- Patterns keep references to satisfied standards and derived principles
- Principles track downstream standards/patterns

Because every output renders from this normalized model, changing one standard (or principle/pattern) propagates consistently after rebuild.

## SharePoint Publishing

This system currently produces a **SharePoint package** (files + manifest) at:

- `artifacts/doc_system/sharepoint_package/sharepoint_manifest.v1.json`

Use your existing SharePoint deployment/upload tooling to publish this package to the right site libraries.

