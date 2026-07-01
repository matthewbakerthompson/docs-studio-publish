# Docs Studio Operations Guide

Practical instructions for managing the governance documentation repository over time: single-source editing, building, exporting, approving, and publishing.

## 1. Mental Model

This repository is a **single-source documentation factory**.

```text
Canonical markdown (edit here)
  -> build pipeline
  -> generated artifacts (do not edit by hand)
  -> validate / approve / publish
  -> SharePoint, Backstage, local exports
```

Three rules to remember:

1. **Edit source, not outputs.** Change files under `DocsStudio/EAFoundations/` and supporting config/chunks — never hand-edit `artifacts/`.
2. **Rebuild after every source change.** Generated HTML, DOCX, PDF, catalogs, and SharePoint packages all come from the build.
3. **Approvals bind to a specific commit and package hash.** A manager approval applies only to the exact built bundle it was requested for.

---

## 2. Single Source Strategy

### What is the single source of truth?

| Layer | Location | Who edits it | Purpose |
|-------|----------|--------------|---------|
| **Canonical governance content** | `DocsStudio/EAFoundations/Principles/` | Content owners | Principle statements |
| | `DocsStudio/EAFoundations/Standards/` | Domain owners / EA | Individual standards |
| | `DocsStudio/EAFoundations/Patterns/` | Architecture team | Reusable patterns |
| **Reusable text blocks** | `docs/single_source/chunks/` | EA / governance admins | Shared sections (approval blocks, footers, glossary refs) |
| **Build configuration** | `docs/single_source/doc_system_config.v1.json` | Pipeline maintainers | Source globs, output paths, SharePoint settings |
| **Reference catalogs** | `docs/EAFoundations/` | Usually generated or curated | CSV/MD indexes consumed by build |
| **Generated outputs** | `artifacts/doc_system/` | Nobody (build only) | HTML site, DOCX, PDF, SharePoint package |
| **Backstage seed assets** | `backstage/` | Platform team | Catalog entities — projections, not a second source |

### What to edit for common changes

| You want to… | Edit here | Then… |
|--------------|-----------|-------|
| Change a standard's text | `DocsStudio/EAFoundations/Standards/<domain>/<STD-ID>_*.md` | Rebuild |
| Add a new pattern | `DocsStudio/EAFoundations/Patterns/PAT-NNN_*.md` | Rebuild |
| Update a principle | `DocsStudio/EAFoundations/Principles/<domain>/<ID>_*.md` | Rebuild |
| Change shared approval/version footer | `docs/single_source/chunks/cross/governance/*.md` | Rebuild |
| Change export styling | `docs/single_source/export_templates/` | Rebuild with `--with-pandoc` if using Pandoc |
| Change SharePoint target library | `docs/single_source/doc_system_config.v1.json` | Rebuild; update secrets in Azure DevOps |
| Change who gets Teams approvals | Azure DevOps variables + Power Automate | No repo change |

### What never to edit

- Anything under `artifacts/` — it is regenerated and git-ignored
- Published SharePoint files as the authoritative copy — the repo is authoritative
- Backstage entity YAML as the primary definition of a standard — import/project from repo outputs instead

### How single source propagates

The build reads all configured source markdown, resolves chunks (`{{chunk:...}}`), builds a normalized model (`catalog/model.v1.json`), and renders every output from that model:

```text
DocsStudio/EAFoundations/**/*.md
  + docs/single_source/chunks/**
  + docs/single_source/doc_system_config.v1.json
    -> scripts/build_single_source_doc_system.py
      -> artifacts/doc_system/catalog/model.v1.json
      -> artifacts/doc_system/site/index.html
      -> artifacts/doc_system/documents/*.{docx,pdf,md,html}
      -> artifacts/doc_system/sharepoint_package/*
```

Change one standard once, rebuild once, and the catalog, site, document exports, and SharePoint package all update together.

---

## 3. One-Time Setup (CardWorks)

### 3.1 Get the repository

```powershell
git clone https://dev.azure.com/<org>/<project>/_git/<repo-name> C:\dev\docs-studio-publish
cd C:\dev\docs-studio-publish
```

Or clone from GitHub and push/mirror to Azure DevOps if that is your source of truth.

### 3.2 Install tooling on a developer workstation

```powershell
python --version    # 3.10+
git --version
python -m pip install -e .
```

Optional but recommended:

- **Pandoc** — better DOCX/HTML exports
- **Git** — PR workflow

### 3.3 Configure SharePoint publish settings

Edit `docs/single_source/doc_system_config.v1.json` for your tenant:

- SharePoint site URL
- Document library name
- Remote folder path
- Azure app registration tenant ID and client ID
- Environment variable name for the client secret (default: `SHAREPOINT_CLIENT_SECRET`)

Do **not** put secrets in the repo. Store `SHAREPOINT_CLIENT_SECRET` in Azure DevOps variable groups or Key Vault.

See `docs/sharepoint_publish_runbook.md` for Azure app registration steps.

### 3.4 Import Azure DevOps pipeline

1. Azure DevOps → Pipelines → New pipeline
2. Select the repo
3. Choose existing YAML: `azure-pipelines/governance-approval.yml`
4. Set variables:
   - `POWER_AUTOMATE_FLOW_URL`
   - `APPROVAL_CALLBACK_TOKEN`
   - `APPROVER_GROUP`
5. Add branch policy on `main`: require pipeline to pass before merge

### 3.5 Create Power Automate flow

Follow `docs/teams_approval_workflow.md`:

- HTTP trigger receives approval request + `evidence_path`
- Teams approval (Approve / Reject)
- Write terminal decision JSON to `evidence_path`
- Update Azure DevOps PR status

### 3.6 Customize starter content for CardWorks

Repurpose copied governance content:

1. Update organization names, owners, and references in `DocsStudio/EAFoundations/`
2. Remove or defer standards/patterns you are not adopting yet
3. Adjust domain folder names only if you also update `doc_system_config.v1.json`
4. Run a full build and review outputs before first publish

---

## 4. Day-to-Day Content Workflow

### 4.1 Create a branch

```powershell
git checkout main
git pull
git checkout -b feature/update-data-01-standard
```

### 4.2 Edit canonical source

Example: update a standard

```text
DocsStudio/EAFoundations/Standards/data/DATA-01_data_ownership_*.v1.md
```

Use existing frontmatter and file naming patterns. Keep one standard per file where possible.

### 4.3 Build locally

```powershell
python .\scripts\build_single_source_doc_system.py
```

With Pandoc (recommended for branded exports):

```powershell
python .\scripts\build_single_source_doc_system.py --with-pandoc
```

### 4.4 Validate before opening a PR

```powershell
python -m docs_studio_publish.cli validate `
  --package-dir .\artifacts\doc_system\sharepoint_package `
  --json

python -m docs_studio_publish.cli dry-run `
  --config .\docs\single_source\doc_system_config.v1.json `
  --package-dir .\artifacts\doc_system\sharepoint_package `
  --json
```

Both should return `"ok": true`.

### 4.5 Commit source only

```powershell
git add DocsStudio/EAFoundations/Standards/data/DATA-01_*.md
git status    # confirm artifacts/ is NOT staged
git commit -m "Update DATA-01 data ownership standard"
git push -u origin feature/update-data-01-standard
```

**Never commit `artifacts/`.** It is git-ignored and rebuilt by CI.

### 4.6 Open pull request

In Azure DevOps, open a PR to `main`.

---

## 5. Governance Approval Workflow

### When is management approval required?

Only when the PR changes files under:

- `DocsStudio/EAFoundations/Principles/**`
- `DocsStudio/EAFoundations/Standards/**`
- `DocsStudio/EAFoundations/Patterns/**`
- `docs/EAFoundations/Principles/**`
- `docs/EAFoundations/Standards/**`
- `docs/EAFoundations/Patterns/**`

Changes to pipeline code, chunks, templates, Backstage assets, and README do **not** require Teams management approval.

### What happens on a governed-content PR

```text
1. Pipeline collects changed paths
2. Pipeline builds and validates package
3. If governed content changed:
     a. Dry-run publish package
     b. Send Teams approval (rev 1, 2, 3…)
     c. Wait for manager decision
     d. Record decision in approval history
     e. Gate passes only on Approve + matching commit/hash
4. PR can merge when pipeline succeeds
```

### Manager actions in Teams

| Action | Meaning |
|--------|---------|
| **Approve** | Merge allowed for this exact commit |
| **Approve + comment** | Merge allowed; comments are advisory |
| **Reject + comment** | Merge blocked; dev must fix and push again |

There is no third button. If changes are required before merge, the manager must **Reject**.

### Resubmission after rejection

```text
1. Manager rejects with comments
2. Developer reads comments (also in approval history)
3. Developer edits source files in the same branch
4. Developer pushes new commit
5. Pipeline starts new approval cycle (revision 2)
6. Prior rejection comments appear in the new approval request
7. Manager approves
8. Gate passes for the new commit only
```

### Approval audit trail

Evidence is stored per PR and commit:

```text
approval_evidence/pr-{pullRequestId}-{commitSha}.json
approval_evidence/pr-{pullRequestId}/approval_history.json
```

Do not overwrite these files manually.

---

## 6. Exporting Artifacts

Generated outputs live under `artifacts/doc_system/`. They are not in git — you export them explicitly.

### 6.1 Local build export (most common)

After build:

```powershell
python .\scripts\build_single_source_doc_system.py --with-pandoc
```

Key outputs:

| Path | Contents |
|------|----------|
| `artifacts/doc_system/catalog/model.v1.json` | Normalized governance model |
| `artifacts/doc_system/site/index.html` | Browseable HTML catalog |
| `artifacts/doc_system/documents/` | DOCX, PDF, MD exports |
| `artifacts/doc_system/sharepoint_package/` | Upload-ready bundle + manifest |
| `artifacts/doc_system/build_summary.v1.json` | Build metadata and hashes |

### 6.2 Zip the export for download or archival

```powershell
$stamp = Get-Date -Format "yyyyMMdd-HHmm"
$dest = ".\exports\doc_system-$stamp.zip"
New-Item -ItemType Directory -Path .\exports -Force | Out-Null
Compress-Archive -Path .\artifacts\doc_system\* -DestinationPath $dest -Force
Write-Host "Exported to $dest"
```

Use this to:

- Move a build to a machine without the full repo
- Archive a release snapshot
- Attach to a change record

### 6.3 Export SharePoint package only

```powershell
$stamp = Get-Date -Format "yyyyMMdd-HHmm"
Compress-Archive `
  -Path .\artifacts\doc_system\sharepoint_package\* `
  -DestinationPath ".\exports\sharepoint_package-$stamp.zip" `
  -Force
```

### 6.4 Export from Azure DevOps pipeline

Add a pipeline step after build (optional):

```yaml
- publish: $(Build.SourcesDirectory)/artifacts/doc_system
  artifact: doc-system-build
  displayName: Publish build artifacts
```

Download from the pipeline run → Artifacts tab.

### 6.5 Publish to SharePoint (live export)

After merge to `main` (and approval if governed content changed):

```powershell
$secureSecret = Read-Host "SharePoint client secret" -AsSecureString
$env:SHAREPOINT_CLIENT_SECRET = [System.Net.NetworkCredential]::new("", $secureSecret).Password
try {
  python -m docs_studio_publish.cli publish `
    --config .\docs\single_source\doc_system_config.v1.json `
    --package-dir .\artifacts\doc_system\sharepoint_package `
    --json
}
finally {
  Remove-Item Env:\SHAREPOINT_CLIENT_SECRET -ErrorAction SilentlyContinue
}
```

Publish evidence is written to:

```text
artifacts/doc_system/sharepoint_package/publish_evidence/publish.json
```

Keep this file with change records for audit.

---

## 7. Managing Content Over Time

### 7.1 Adding a new standard

1. Copy an existing standard file in the correct domain folder as a template
2. Assign a new ID (e.g. `DATA-12`)
3. Fill frontmatter: title, owner, status, version, derived principles, references
4. Write the standard body; use chunks for shared governance sections
5. Build and validate locally
6. PR → Teams approval (governed path) → merge
7. Publish to SharePoint

### 7.2 Updating an existing standard

1. Edit the source markdown file only
2. Bump version in frontmatter if this is a material change
3. Rebuild
4. PR with clear description of what changed and why
5. Teams approval → merge → publish

Do not create a second file for the same standard ID unless you are intentionally superseding with a new filename/version pattern.

### 7.3 Retiring or deferring a standard

Prefer status changes in frontmatter (`Active` → `Deferred` / `Retired`) over deleting files. Deletion removes traceability.

1. Update status and add a short retirement note in the document
2. Rebuild — the model will reflect the new status
3. Governed PR + approval
4. Publish so SharePoint reflects retirement

### 7.4 Reorganizing folders

If you move standards between domain folders:

1. Update `docs/single_source/doc_system_config.v1.json` if globs change
2. Move files with `git mv` to preserve history
3. Search for cross-references in other standards/patterns
4. Full rebuild and validation
5. Expect a large governed PR — coordinate with approvers

### 7.5 Updating shared chunks

Chunks affect many documents.

1. Edit `docs/single_source/chunks/...`
2. Run build
3. Review impact — multiple outputs may change from one chunk edit
4. PR may or may not require Teams approval (chunks are outside governed folders)
5. Still run full validation before merge

### 7.6 Versioning convention (recommended)

Use frontmatter fields consistently:

- `version` — document version (e.g. `v1.1`)
- `status` — `Active`, `Draft`, `Deferred`, `Retired`
- `owner` / `owner_group` — accountable team

Include governance chunks in formal standards:

- `{{chunk:cross.governance.version_control_record.v1}}`
- `{{chunk:cross.governance.approval_record.v1}}`

Teams approval evidence + publish evidence serve as the audit trail for approved releases.

---

## 8. Backstage Over Time

Backstage is a **consumer**, not a source of truth.

```text
Repo canonical markdown
  -> build model
  -> Backstage catalog entities (backstage/entities/)
  -> TechDocs wrappers point back to built docs
```

When governance content changes:

1. Rebuild locally
2. Update Backstage entity metadata if titles, IDs, or links changed
3. Register updated catalog locations in your Backstage instance
4. Do not author standards only in Backstage

See `backstage/README.md` for import notes.

---

## 9. Recommended Release Cadence

### Continuous (small changes)

- Feature branch → PR → Teams approval (if governed) → merge
- Publish to SharePoint after merge
- Suitable for individual standard updates

### Scheduled (batch releases)

- Collect approved PRs over a sprint/month
- Merge to `main`
- Run one publish to SharePoint
- Export zip archive for records
- Notify stakeholders

### Emergency fix

- Short-lived branch, minimal edit, expedited Teams approval
- Merge and publish immediately
- Document in PR description and approval comments

---

## 10. Roles

| Role | Responsibility |
|------|----------------|
| **Content author** | Edit `DocsStudio/EAFoundations/`, build locally, open PR |
| **Domain owner** | Review accuracy of standards in their domain |
| **EA leadership / manager** | Teams approve/reject governed changes |
| **Platform engineer** | Maintain pipeline, Power Automate, SharePoint config, secrets |
| **Backstage admin** | Import/update catalog seed assets |

---

## 11. Routine Commands Cheat Sheet

```powershell
# Setup
python -m pip install -e .

# Build
python .\scripts\build_single_source_doc_system.py --with-pandoc

# Validate package
python -m docs_studio_publish.cli validate --package-dir .\artifacts\doc_system\sharepoint_package --json

# Dry-run SharePoint paths (no credentials)
python -m docs_studio_publish.cli dry-run --config .\docs\single_source\doc_system_config.v1.json --package-dir .\artifacts\doc_system\sharepoint_package --json

# Live publish (credentials required)
python -m docs_studio_publish.cli publish --config .\docs\single_source\doc_system_config.v1.json --package-dir .\artifacts\doc_system\sharepoint_package --json

# Run tests
python -m unittest scripts.testing.publish.test_publish_config -v
python -m unittest scripts.testing.approval.test_approval -v

# Export zip
Compress-Archive -Path .\artifacts\doc_system\* -DestinationPath .\exports\doc-system.zip -Force
```

---

## 12. Troubleshooting

| Problem | Likely cause | Fix |
|---------|--------------|-----|
| Validate fails on bundle hash | Artifacts manually edited or stale build | Rebuild from clean source |
| Dry-run fails | Missing manifest file or bad path | Run full build first |
| Approval gate fails after manager approved | New commit pushed after approval | Manager re-approves latest commit |
| Approval gate fails with hash mismatch | Build on agent differs from approval request | Re-run pipeline on same commit |
| Publish fails auth | Missing/wrong `SHAREPOINT_CLIENT_SECRET` | Check Azure DevOps secrets and app registration |
| Teams approval never completes | Power Automate not writing to `evidence_path` | Check flow logs and path from request payload |
| Two PRs conflict on same standard | Concurrent edits | Rebase, resolve git conflict, new approval cycle |
| DOCX/PDF quality poor | Pandoc not installed | Install Pandoc and use `--with-pandoc` |

---

## 13. Related Documentation

- `docs/repository_structure.md` — folder layout
- `docs/developer_guide.md` — architecture and extension points
- `docs/single_source/README.md` — chunk and builder details
- `docs/sharepoint_publish_runbook.md` — SharePoint setup
- `docs/teams_approval_workflow.md` — Teams + Azure DevOps approval
- `docs/publish_package_contract.md` — manifest and evidence contract
- `CONTRIBUTING.md` — PR checklist
