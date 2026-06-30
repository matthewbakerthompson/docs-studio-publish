# Teams Governance Approval Workflow

This runbook describes the Azure DevOps + Microsoft Teams approval gate for governed documentation changes.

## Scope

Management approval is required only when a pull request changes obvious governed content folders:

- `docs/EAFoundations/Principles/**`
- `docs/EAFoundations/Standards/**`
- `docs/EAFoundations/Patterns/**`
- `DocsStudio/EAFoundations/Principles/**`
- `DocsStudio/EAFoundations/Standards/**`
- `DocsStudio/EAFoundations/Patterns/**`

Changes to pipeline code, publish utilities, Backstage assets, chunks, fragments, templates, and reference/support files do not trigger management approval.

## Architecture

```mermaid
flowchart TD
    prUpdated["Azure DevOps PR Updated"] --> collectPaths["Collect Changed Paths"]
    collectPaths --> detectPaths["Detect Governed Content Changes"]
    detectPaths --> governanceDecision{"Governance Content Changed"}
    governanceDecision -->|"No"| normalChecks["Run Normal Build And Validation"]
    governanceDecision -->|"Yes"| buildPackage["Build And Validate Package"]
    buildPackage --> dryRun["Dry Run Publish Package"]
    dryRun --> buildRequest["Build Approval Request Payload"]
    buildRequest --> teamsApproval["Power Automate Teams Approval"]
    teamsApproval --> adoCallback["Power Automate Updates Azure DevOps Status"]
    adoCallback --> approvalGate["Pipeline Validates Approval Evidence"]
    approvalGate --> promotionGate["Publish Or Promotion Allowed"]
```

## Repository Components

- [`azure-pipelines/governance-approval.yml`](../azure-pipelines/governance-approval.yml): Azure DevOps pipeline definition.
- [`docs_studio_publish/approval.py`](../docs_studio_publish/approval.py): path detection, request payload, and approval gate validation.
- [`docs_studio_publish/approval_cli.py`](../docs_studio_publish/approval_cli.py): CLI used by the pipeline.
- [`scripts/approval/Get-ChangedPaths.ps1`](../scripts/approval/Get-ChangedPaths.ps1): collects PR changed paths.
- [`scripts/approval/Invoke-ApprovalRequest.ps1`](../scripts/approval/Invoke-ApprovalRequest.ps1): submits the approval request to Power Automate.
- [`scripts/approval/Wait-ApprovalEvidence.ps1`](../scripts/approval/Wait-ApprovalEvidence.ps1): waits for terminal approval evidence.
- [`examples/approval_config.sample.json`](../examples/approval_config.sample.json): sample configuration values.

## Azure DevOps Setup

1. Import [`azure-pipelines/governance-approval.yml`](../azure-pipelines/governance-approval.yml) as a pipeline in Azure DevOps.
2. Configure pipeline variables or variable group secrets:
   - `POWER_AUTOMATE_FLOW_URL`: HTTP trigger URL for the approval flow.
   - `APPROVAL_CALLBACK_TOKEN`: shared secret used by Power Automate when writing approval evidence or updating Azure DevOps.
   - `APPROVER_GROUP`: display name for the management approver group shown in Teams.
3. Grant the pipeline permission to read pull request metadata and publish pipeline artifacts.
4. Optionally add a branch policy that requires the governance approval pipeline to succeed before merge.

## Approval Policy

Teams Approvals are binary: **Approve** or **Reject**.

| Teams action | Automation meaning | Merge allowed? |
|--------------|-------------------|----------------|
| Approve | Unconditional approval for this commit/hash | Yes |
| Approve + comment | Approved; comments are advisory only | Yes |
| Reject + comment | Changes required before merge | No |

There is no third Teams button. When a manager requires changes before merge, they must **Reject** and enter comments. The developer updates the repo, pushes a new commit, and the pipeline starts a **new approval cycle**.

Each new commit invalidates prior approvals because the package hash changes.

## Revision Chain

Every approval cycle is recorded without overwriting prior decisions.

Evidence files are keyed by pull request and commit:

```text
approval_evidence/pr-42-abc123.json
approval_evidence/pr-42-def456.json
approval_evidence/pr-42/approval_history.json
```

The request payload includes:

```json
"revision_chain": {
  "revision": 2,
  "supersedes_approval_id": "teams-approval-001",
  "prior_rejection_comments": "Clarify exception process in section 4."
}
```

The append-only history file stores one record per terminal decision:

```json
{
  "version": "1",
  "pull_request_id": 42,
  "records": [
    {
      "revision": 1,
      "approval_id": "teams-approval-001",
      "status": "rejected",
      "approver": "manager.user",
      "comments": "Clarify exception process in section 4.",
      "commit_sha": "abc123",
      "bundle_hash_sha256": "...",
      "supersedes_approval_id": "",
      "evidence_path": "approval_evidence/pr-42-abc123.json"
    },
    {
      "revision": 2,
      "approval_id": "teams-approval-002",
      "status": "approved",
      "approver": "manager.user",
      "comments": "",
      "commit_sha": "def456",
      "bundle_hash_sha256": "...",
      "supersedes_approval_id": "teams-approval-001",
      "evidence_path": "approval_evidence/pr-42-def456.json"
    }
  ]
}
```

Resubmission loop:

```text
1. Pipeline sends Teams approval rev 1
2. Manager rejects with comments
3. Power Automate writes pr-42-abc123.json with status=rejected
4. Pipeline records history and fails the gate
5. Developer pushes fixes
6. Pipeline sends Teams approval rev 2, including prior rejection comments in the request
7. Manager approves
8. Gate passes only for the new commit/hash
```

## Power Automate Flow

Create a cloud flow with an **When an HTTP request is received** trigger.

### Request schema

The pipeline sends a JSON object with this shape:

```json
{
  "approval_required": true,
  "evidence_path": "D:/agent/approval_evidence/pr-42-abc123.json",
  "request": {
    "version": "1",
    "requested_at": "2026-06-30T16:00:00Z",
    "status": "pending",
    "requested_by": "dev.user",
    "approver_group": "Enterprise Architecture Leadership",
    "azure_devops": {
      "organization": "https://dev.azure.com/your-org",
      "project": "YourProject",
      "repository_id": "00000000-0000-0000-0000-000000000000",
      "pull_request_id": 42,
      "pull_request_url": "https://dev.azure.com/your-org/YourProject/_git/docs/pullrequest/42",
      "source_branch": "refs/heads/feature/governance-update",
      "commit_sha": "abc123"
    },
    "package": {
      "bundle_hash_sha256": "0123456789abcdef...",
      "package_dir": "artifacts/doc_system/sharepoint_package"
    },
    "governance_changes": {
      "approval_required": true,
      "changed_paths": [
        "DocsStudio/EAFoundations/Standards/data/DATA-01.v1.md"
      ]
    },
    "evidence": {
      "dry_run_path": "artifacts/doc_system/sharepoint_package/publish_evidence/dry_run.json"
    },
    "callback": {
      "token": "shared-secret"
    },
    "revision_chain": {
      "revision": 2,
      "supersedes_approval_id": "teams-approval-001",
      "prior_rejection_comments": "Clarify exception process in section 4."
    }
  }
}
```

### Flow actions

1. Parse the HTTP request body.
2. Start and wait for an approval in Microsoft Teams.
   - Title: `Governance docs approval required — PR {id} rev {revision}`
   - Details: PR URL, commit SHA, bundle hash, changed governed paths, and any `prior_rejection_comments`.
   - Assigned to: management approver group or named approvers.
3. On approve:
   - Write the terminal decision JSON to `evidence_path` from the request wrapper.
   - Set `status` to `approved`.
   - Set `approval_id`, `approver`, `decided_at`, and optional advisory `comments`.
   - Preserve the existing `revision_chain` block from the pending request.
   - Update Azure DevOps pull request status through REST API.
4. On reject:
   - Write the terminal decision JSON to `evidence_path`.
   - Set `status` to `rejected`.
   - Require comments in Teams and store them in `comments`.
   - Post a failed Azure DevOps status against the PR/build with the rejection reason.
   - Optionally post a PR comment telling the developer to push fixes and resubmit.
5. Do not overwrite prior evidence files. Each commit gets its own evidence file.

### Azure DevOps REST callback

Use the Azure DevOps Git Pull Request Statuses API:

```http
POST https://dev.azure.com/{organization}/{project}/_apis/git/repositories/{repositoryId}/pullRequests/{pullRequestId}/statuses?api-version=7.1
```

Example body for approval:

```json
{
  "state": "succeeded",
  "description": "Governance approval granted",
  "context": {
    "name": "DocsStudio-GovernanceApproval",
    "genre": "governance"
  },
  "properties": {
    "commit_sha": "abc123",
    "bundle_hash_sha256": "0123456789abcdef...",
    "approval_id": "teams-approval-001"
  }
}
```

Use a service connection, managed identity, or PAT stored in Azure Key Vault. Do not embed secrets in the repository.

## Approval Evidence Contract

Approval evidence is a JSON object bound to the exact artifact being approved.

Required fields:

- `version`
- `status`: `pending`, `approved`, or `rejected`
- `approval_id`
- `approver`
- `decided_at`
- `azure_devops.commit_sha`
- `azure_devops.pull_request_id`
- `package.bundle_hash_sha256`
- `governance_changes.changed_paths`

- `revision_chain.revision`
- `revision_chain.supersedes_approval_id`
- `comments` on reject are required by process; on approve they are advisory only

The pipeline only allows promotion when:

1. `status` is `approved`
2. `azure_devops.commit_sha` matches the current build commit
3. `package.bundle_hash_sha256` matches the current package manifest hash
4. `approval_id` and `approver` are present

Rejections are recorded in `approval_history.json` but always fail the gate.

Example approved evidence:

```json
{
  "version": "1",
  "status": "approved",
  "approval_id": "teams-approval-001",
  "approver": "manager.user",
  "decided_at": "2026-06-30T16:15:00Z",
  "azure_devops": {
    "commit_sha": "abc123",
    "pull_request_id": 42
  },
  "package": {
    "bundle_hash_sha256": "0123456789abcdef..."
  },
  "governance_changes": {
    "changed_paths": [
      "DocsStudio/EAFoundations/Standards/data/DATA-01.v1.md"
    ]
  },
  "revision_chain": {
    "revision": 2,
    "supersedes_approval_id": "teams-approval-001",
    "prior_rejection_comments": "",
    "comments_advisory_on_approve": true
  },
  "evidence": {
    "power_automate_run_id": "0858665A-089B-4FED-9B1B-8F4B9A7D1234"
  }
}
```

## Local Commands

Detect governed changes from a changed-path list:

```powershell
python -m docs_studio_publish.approval_cli detect `
  --paths-file .\changed_paths.txt `
  --json
```

Build an approval request after building the package:

```powershell
python -m docs_studio_publish.approval_cli build-request `
  --paths-file .\changed_paths.txt `
  --package-dir .\artifacts\doc_system\sharepoint_package `
  --organization "https://dev.azure.com/your-org" `
  --project "YourProject" `
  --repository-id "00000000-0000-0000-0000-000000000000" `
  --pull-request-id 42 `
  --pull-request-url "https://dev.azure.com/your-org/YourProject/_git/docs/pullrequest/42" `
  --source-branch "refs/heads/feature/governance-update" `
  --commit-sha "abc123" `
  --json
```

Validate approval evidence against the current build:

```powershell
python -m docs_studio_publish.approval_cli check-gate `
  --evidence .\approval_evidence.json `
  --commit-sha "abc123" `
  --bundle-hash-sha256 "0123456789abcdef..." `
  --json
```

## Tests

```powershell
python -m unittest scripts.testing.approval.test_approval -v
```

## Operating Notes

- Teams only supports binary approve/reject. Use reject when changes are required before merge.
- Approve with comments is allowed and treated as unconditional approval; comments do not block merge.
- A manager approval applies only to the commit SHA and package hash included in the request.
- If the PR changes after approval or rejection, the pipeline starts a new approval cycle with the next revision number.
- Rejections remain in `approval_history.json` for audit; the developer fixes the repo and pushes a new commit to re-enter the same flow.
- Concurrent PRs each maintain their own approval history keyed by pull request ID.
- Keep Power Automate and Azure DevOps credentials in secret stores, not in source control.
