# Repository Structure

Two repositories, and this is the one that runs. The governance content lives in
its own repository and this toolchain reads it; see
[decision 0007](decisions/0007-governance-content-lives-in-its-own-repository.md).

## This repository: the toolchain

```text
docs_studio_publish/        the package: model, quality gate, lifecycle, targets,
                            approval, fingerprint, register, authoring surface
  governance_repo.py        finds the governance repository, reads governance.yaml
  targets/                  sharepoint, sharepoint_site, site, backstage, auditboard
scripts/
  build_single_source_doc_system.py   the build: content -> model -> site, documents, package
  template_engine.py        chunks, fragments and variables
  verify.py                 the whole verification cycle, against a governance repository
  approval/                 the PowerShell the pipeline's approval steps run
  tools/                    diagnostics; governance_checkout.py finds the governance repository
  testing/                  the test suite; governance_corpus.py gives content tests a copy of it
docs/intake/                setting up approvals in SharePoint and Teams
docs/diagrams/system/       pictures of the whole governance system: Terrane and Mermaid
                            sources, SVG and PNG; the same folder is in the governance repository
docs/single_source/
  export_templates/         the default export templates and export_toolchain.v1.json (pinned renderers)
  schemas/                  the canonical model's schema and the toolchain declaration's
azure-pipelines/            the pipeline templates a governance repository extends
backstage/templates/        the scaffolder template seed
examples/                   sample configs
requirements/, package.json the pinned Python and Node toolchains
```

Nothing here is governance content, and nothing here is generated output.

## The governance repository

Its layout is whatever its `governance.yaml` says. The layout it ships with:

```text
governance.yaml             where everything is; read by this toolchain
principles/<domain>/        one document per principle
standards/<domain>/         one document per standard, and a narrative per domain
patterns/                   one document per reference pattern
patterns/checks/PAT-nnn/    the schema each pattern's application file is checked against
documents/<kind>/           policies, procedures, guidelines, enterprise standards, work instructions
chunks/, fragments/         text documents share
templates/, schemas/        what each kind of document starts from and must place
glossary/                   the glossary
reference/                  framework references, curated links between standards
branding/                   the organization's export templates
config/publish.config.json  this toolchain's publishing settings
pipelines/                  the Azure DevOps pipelines that extend this repository's templates
index/governance.v1.json    the index other repositories read (terrane)
```

## Generated outputs

A build writes under the governance repository's `artifacts/doc_system/`, which
that repository does not commit:

- `catalog/model.v1.json`, the canonical model every target reads
- `catalog/standards_catalog.enterprise.v1.csv`, the standards as one table
- `site/index.html`
- `documents/*.docx`, `*.pdf`, `*.export.html`
- `sharepoint_package/`
- `quality_report.v1.json`, `build_summary.v1.json`

Publish targets write wherever `--output-dir` says, conventionally
`artifacts/publish/<target>/`.
