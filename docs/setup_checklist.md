# Setup Checklist

> **Where the content is.** Since 2026-12-02 the governance content lives in its own
> repository, `architecture-governance-method`, and this repository holds only the
> toolchain ([decision 0007](decisions/0007-governance-content-lives-in-its-own-repository.md)).
> Content paths below -- `principles/`, `standards/`, `patterns/`, `chunks/`,
> `config/publish.config.json` and the rest -- are paths in that repository, and the
> commands run from its root with this toolchain installed.

Everything that has to be done by a human, in a portal, before this system
works. Nothing on this list can be done from this repository, which is why it is
gathered here rather than left scattered across the documents that explain each
piece in depth.

Hand this document to whoever is standing the system up. Work down it in order:
later items depend on earlier ones. Each item names **who** can do it, **what
breaks** until it is done, and **how to tell** it worked. Every item links to
the document that explains it properly — this page is the index, not the
explanation.

## How to read the failure column

Two failure modes matter and they are not the same.

**Fails loudly** means the pipeline or the CLI stops and names the missing
thing. Annoying, safe.

**Does nothing silently** means the system reports success while the control it
was supposed to apply is not applied. Those items are marked **⚠ silent** and
are the ones worth checking rather than assuming.

## Roles

| Role | Who this usually is |
|---|---|
| **Entra admin** | Microsoft Entra ID Application Administrator, plus a Privileged Role Administrator or Global Administrator to grant tenant-wide admin consent |
| **SharePoint admin** | SharePoint Administrator in the Microsoft 365 admin centre |
| **Site owner** | Owner of the specific SharePoint site being published to |
| **Records management** | Whoever owns Microsoft Purview retention policy at the organization |
| **ADO project admin** | Azure DevOps Project Administrator |
| **Build engineer** | Whoever maintains this repository and its pipelines |

---

## Phase 1 — Identity and permissions

The publishing application. Everything else depends on this existing.

### 1.1 Register the Entra application

**Who:** Entra admin
**Until done:** nothing can authenticate. Every publish fails loudly.

Register a single-tenant application for the publisher. Record the **tenant ID**
and **client ID** — both go into the build config later. One application can
serve every target; a second application is only needed if you take the stronger
evidence-archive option in [2.4](#24-grant-the-publishing-app-write-access-to-the-evidence-library).

Detail: [`sharepoint_publish_runbook.md`](sharepoint_publish_runbook.md),
[`sharepoint_site_publishing_research.md`](sharepoint_site_publishing_research.md#what-a-tenant-admin-must-do).

### 1.2 Create a client secret

**Who:** Entra admin
**Until done:** the `sharepoint` document-library target cannot publish. Fails loudly.

Create a client secret and record its expiry date. It is read from the
environment variable named by `credential_env_var`, default
`SHAREPOINT_CLIENT_SECRET`. Never commit it; it belongs in the Key Vault backing
the secrets variable group ([4.3](#43-create-the-variable-groups)).

### 1.3 Grant Microsoft Graph `Sites.Selected`, with admin consent

**Who:** Entra admin (consent needs a Privileged Role Administrator or Global Administrator)
**Until done:** the `sharepoint_site` target cannot list or write pages. Fails loudly.

Add the Microsoft Graph **application** permission `Sites.Selected` and grant
admin consent. This is the small, site-scoped ask and it is deliberately staged
ahead of the tenant-wide one — do not skip to `Sites.ReadWrite.All`.

### 1.4 Grant the application a per-site `write` role on the target site

**Who:** Entra admin, or an operator holding `Sites.FullControl.All`
**Until done:** ⚠ **silent-ish.** `Sites.Selected` on its own grants nothing. The
consent screen shows the permission as granted, and page operations still fail.
This is the item most likely to look done and not be.

The grant is made against the site **id**, not the site name. Getting the wrong
site here produces a grant that is present and useless.

**Verify:** `python -m docs_studio_publish.cli verify-tenant --config ... --site-url <site>`
exits 0. Detail:
[`sharepoint_tenant_verification.md`](sharepoint_tenant_verification.md).

### 1.5 Only if 1.4 proves insufficient — escalate to `Sites.ReadWrite.All`

**Who:** Entra admin
**Until done:** page create/update keeps returning 401 or 403 after listing succeeded.

`Sites.ReadWrite.All` is **tenant-wide read/write across every SharePoint site
and every OneDrive for Business**. It cannot be scoped down and it should attract
a security review. Ask for it only when `verify-tenant --write` has produced
evidence that the narrow grant is not enough — the tool reports which of the two
failure modes it saw so the escalation can be asked for with evidence.

### 1.6 Certificate: generate, upload, and store the key

**Who:** build engineer generates; **Entra admin** uploads
**Until done:** site navigation and the site home page cannot be automated. Refused
at dry-run time, loudly — not silently skipped.

Only needed if you want automated site chrome. SharePoint's own REST API refuses
app-only tokens minted from a secret, so a certificate-signed client assertion is
the only route to it; Microsoft Graph does not enforce this, which is why page
publishing itself needs no certificate.

Upload the `.cer` to the app registration under Certificates & secrets. Keep the
PEM outside git — a file path the publisher can read, or the environment variable
named by `certificate.private_key_env_var` on a build agent.

Detail: [`sharepoint_tenant_verification.md`](sharepoint_tenant_verification.md)
section 13, which is also the rotation runbook.

### 1.7 Grant the SharePoint API permission, with admin consent

**Who:** Entra admin
**Until done:** navigation and home-page writes fail. Loudly.

This is a **different permission system** from Graph, granted separately on the
same app registration: the **SharePoint** API, with a site-scoped `manage` role.
Microsoft documents no mapping from these endpoints to site roles, so whether
`manage` suffices or `Sites.FullControl.All` is required is genuinely unknown.
Ask for `manage`, and be ready to be told it is not enough.

### 1.8 Put a calendar reminder on every credential expiry

**Who:** build engineer
**Until done:** ⚠ **silent.** Nothing in Entra or SharePoint warns a service
principal. Publishing works perfectly until the date and then stops.

The scheduled check in [4.8](#48-create-the-credential-expiry-pipeline) is the
automated half; a certificate whose expiry the tool cannot read — a
thumbprint-only configuration — is invisible to it, and the reminder is all you
have.

---

## Phase 2 — SharePoint sites

### 2.1 Create the governance site

**Who:** SharePoint admin or site owner
**Until done:** there is nothing to publish to.

A communication site. Record its URL for the build config.

### 2.2 Create a scratch site for verification

**Who:** SharePoint admin or site owner
**Until done:** `verify-tenant --write` has to run against real content, which is
not acceptable.

`verify-tenant` creates and removes a page. Give it somewhere disposable, and
have the Entra admin repeat the per-site grant from [1.4](#14-grant-the-application-a-per-site-write-role-on-the-target-site)
against the scratch site too.

### 2.3 Create the evidence library

**Who:** SharePoint admin or site owner
**Until done:** ⚠ **silent by default.** Every publish reports the archive as
unconfigured and the publication register survives only as a pipeline artifact,
inheriting the project's ordinary retention — typically thirty days against a
records obligation measured in years.

It must be a **separate** library from the one governance content publishes to,
so it can carry a retention label and a read-only audience without either
applying to published content. Suggested: a site
`.../sites/architecture-governance-evidence`, library `Governance Evidence`.

Detail:
[`publication_register.md`](publication_register.md#5-what-a-human-has-to-do-first).

### 2.4 Grant the publishing app write access to the evidence library

**Who:** Entra admin
**Until done:** the archive copy fails. Reported, and by default not fatal.

A site-scoped `Sites.Selected` `write` grant on the evidence site.

**The stronger option**, if your records people ask for it: register a *second*
application used only for the archive copy, and give the publishing application
no access to the evidence site at all. It costs another registration, another
secret, and another expiry to track. What it buys is that the identity which
publishes cannot rewrite the record of what it published — the retention label in
[3.1](#31-create-and-publish-a-purview-retention-label) already prevents deletion,
so this is the belt to that pair of braces, and it is only worth it where the
threat model includes the publishing pipeline itself.

### 2.5 Grant internal audit read access to the evidence library

**Who:** SharePoint admin or site owner
**Until done:** ⚠ **silent.** Nothing fails. Evidence nobody can find is not
retained evidence, and you find out during an audit.

---

## Phase 3 — Records management

### 3.1 Create and publish a Purview retention label

**Who:** records management
**Until done:** ⚠ **silent.** Files land in the evidence library with ordinary
library retention. Nothing reports a problem, because nothing in this repository
can see Purview.

Suggested `EA Governance Evidence - 7 Years`, retain-then-delete, **marked as a
record** so the label cannot be removed or shortened by the identity that writes
the files. **Seven years is a starting point for a conversation with the organization
records management, not a decision this repository can make.**

### 3.2 Decide the retention trigger

**Who:** records management
**Until done:** the label may compute retention from the wrong event.

From creation date is the right trigger here: each register record is immutable
and is never modified.

### 3.3 Apply the label to the evidence library as its default

**Who:** records management, with the site owner
**Until done:** ⚠ **silent.** The label exists and applies to nothing.

---

## Phase 4 — Azure DevOps

### 4.1 Create the `docs-studio-governance-approval` environment

**Who:** ADO project admin
**Until done:** the `GovernanceApproval` stage cannot run, so no governed change
can complete its pull request. Fails loudly.

Add an **Approvals** check naming the approver group, with *allow approvers to
approve their own runs* **off**. **This check is the governance decision.**
Nothing else is — not the Teams card, not a flow response.

Detail:
[`teams_approval_workflow.md`](teams_approval_workflow.md).

### 4.2 Create the `docs-studio-production` environment

**Who:** ADO project admin
**Until done:** the `Publish` stage cannot run. Fails loudly.

**Branch control** limited to `refs/heads/main`, and **no approvals check**. A
second approval here would re-open a cycle the pull request already closed.

### 4.3 Create the variable groups

**Who:** ADO project admin, with a Key Vault admin for the second
**Until done:** the pipeline's fail-fast guard stops the run and names the
missing variable.

- `docs-studio-governance` — holds `APPROVER_GROUP`.
- `docs-studio-governance-secrets` — Key Vault linked; holds the SharePoint
  client secret and, optionally, the Teams notification flow URL.

Authorize both groups for the pipeline. An unauthorized group presents as a
missing variable, which is a confusing way to learn about an authorization
problem.

### 4.4 Grant the build service identity read access to approvals and repository

**Who:** ADO project admin
**Until done:** the step that records who approved fails **closed** — the run goes
red rather than recording an empty approver. Loud, and deliberately so.

The build service identity needs **View builds** and repository **Read**.

### 4.5 Allow the build identity to manage retention leases

**Who:** ADO project admin
**Until done:** ⚠ **partly silent.** The lease step logs a warning on every run
and the build stays green, but a pull request open across a quarter close will
find its own approval evidence expired and promotion will fail closed — safe, and
an operational failure with no warning.

Project Settings → Pipelines → Settings. **Verify:** the *Retain this run's
evidence* step reports a `validUntil` date rather than a warning.

Also decide the project's artifact retention floor, which is a policy decision
rather than a code one.

### 4.6 Apply the `main` branch policy

**Who:** ADO project admin
**Until done:** ⚠ **silent in the direction that matters.** Anyone who can push
can put governance content on `main`. The pipeline still refuses to publish a
commit with no pull request behind it, so the control holds — but it holds
detectively, after the fact, rather than preventing the push.

The policy is **required, not optional**. Reviewer count, no self-approval, reset
votes on new commits, build validation, and — the part most often missed — deny
*Force push* and *Bypass policies*, including for Project and Build
Administrators. "Policy administrators can bypass the policy" is not an answer an
auditor accepts.

[`teams_approval_workflow.md`](teams_approval_workflow.md) states the settings in
full.

### 4.7 Create the governance pipeline

**Who:** ADO project admin or build engineer
**Until done:** none of the above is exercised.

New pipeline → existing YAML → `azure-pipelines/governance-approval.yml`. Three
stages: `Validate` on every pull request and on `main`, `GovernanceApproval` on
pull requests when approval is required, `Publish` from `main` only.

### 4.8 Create the credential-expiry pipeline

**Who:** ADO project admin or build engineer
**Until done:** ⚠ **silent.** The YAML exists in the repository and does nothing
until someone creates a pipeline from it. A warning attached to a publish only
fires when somebody publishes, which is the wrong cadence for something that
expires on a date.

New pipeline → existing YAML → `azure-pipelines/credential-expiry-check.yml`. It
is schedule-only; it has no CI or pull request trigger. Point its failure
notification at whoever owns the credential.

### 4.9 Optional — create the Teams notification flow

**Who:** build engineer, with whoever owns Power Automate
**Until done:** the build warns and continues. Approvers use the Azure DevOps
notification instead.

An HTTP-triggered flow posting an adaptive card. **The card notifies; it does not
decide.** Nothing a flow returns is trusted. Store its URL in the Key Vault group
as the optional notification variable.

---

## Phase 5 — In this repository, once the above exists

These are repository edits rather than portal work, but they are the last mile
and nothing above takes effect without them.

### 5.1 Fill in the tenant details in the build config

**Who:** build engineer
**Until done:** live publishing is disabled. Fails loudly.

In `config/publish.config.json`, populate `tenant_id`,
`client_id`, and `site_url` for both `publishing.sharepoint` and
`publishing.sharepoint_site`.

### 5.2 Fill in `publishing.evidence_archive`

**Who:** build engineer
**Until done:** the archive is reported as unconfigured on every run.

`tenant_id`, `client_id`, `site_url`, `document_library`. Confirm
`retention_label` and `retention_years` match what was actually published in
Purview — those fields **record** the intent and apply nothing, so a mismatch
between them and Purview is a discrepancy worth seeing.

**Verify:**

```powershell
python -m docs_studio_publish.register_cli preflight --config config\publish.config.json --probe --json
```

### 5.3 Turn on `requireEvidenceArchive`

**Who:** build engineer, once the organization has decided
**Until done:** a publish proceeds with no durable evidence destination.

Set `requireEvidenceArchive: "true"` in
`azure-pipelines/governance-approval.yml` once the archive is live and the organization
has decided that publishing without durable evidence is itself a control failure.
The preflight runs **before** the upload, because that is the only moment at
which withholding a publish is coherent.

### 5.4 Adopt content deliberately

**Who:** The organization's content owners
**Until done:** ⚠ **this is the safe state, not a defect.** Nothing reaches
AuditBoard as a control row.

The starter content was copied from another organization's architecture method
and the organization has adopted none of it. Inherited `Active` and `Approved` values
resolve to `Proposed`, never to `Adopted`, so nothing can become an asserted
control by accident. See
[`operations_guide.md`](operations_guide.md#36-customize-starter-content-for-the-organization).

---

## Governance repository on GitHub

Only if the governance repository is on GitHub rather than Azure Repos. Azure
DevOps still runs the pipeline and still holds the approval; nothing in Phase 4
is skipped.

1. **Service connection.** Create an Azure Pipelines GitHub service connection
   for the repository, and have the governance pipeline use it for its
   `self` repository trigger and its pull-request validation.
2. **Token.** Add the secret `GOVERNANCE-REPOSITORY-TOKEN` to the
   `docs-studio-governance-secrets` variable group (the Key Vault-linked group
   from [4.3](#43-create-the-variable-groups), which is why the name uses dashes
   and not underscores). Use a fine-grained personal access token with read
   access to the repository's contents and pull requests, and put a calendar
   reminder on its expiry like any other credential (1.8). Do not use a GitHub
   App installation token: it expires after one hour, so every publish after the
   first hour would be refused. A GitHub App works only if a step mints a fresh
   installation token on each run. Without the secret the publishing build
   cannot trace a commit to its pull request and refuses to publish.
3. **Branch protection.** Apply the same policy as [4.6](#46-apply-the-main-branch-policy)
   on GitHub: require pull-request reviews, dismiss stale approvals when new
   commits are pushed, block force pushes, and do not allow bypassing, including
   for administrators. Require the pipeline's **overall** check, the one that
   stays pending until the GovernanceApproval stage has finished, and not only
   the Validate check, so a pull request cannot merge before approval.
4. **Platform profile.** In `platform.yaml` set `repository.host: github` and
   give both `repository.web_url` and `repository.api_url`. These are the
   host's base URLs, not the repository's URL:

   | | `web_url` | `api_url` |
   | --- | --- | --- |
   | github.com | `https://github.com` | `https://api.github.com` |
   | GitHub Enterprise Server | `https://<host>` | `https://<host>/api/v3` |

   (`https://github.com/api/v3` does not work.)
5. **Which pipeline file.** Use `pipelines/azure-pipelines.yml` or
   `pipelines/azure-pipelines.github.yml` according to where the *toolchain*
   repository is hosted (the `resources.repositories` entry that pins the
   release), not according to the host named in `platform.yaml`.

### First-pull-request verification

On the first pull request and the first publish with a GitHub-hosted governance
repository, confirm each of these before relying on the gate:

- `System.PullRequest.PullRequestNumber` and `System.PullRequest.SourceCommitId`
  are populated, and `Build.Reason` is `PullRequest`. (The log of the *Read the
  platform profile* step shows the number it chose.)
- `Build.RequestedForEmail` is populated. If it is empty the request step exits 1.
  It must also be in the same identity form as the approver (the user principal
  name). If it is not, the separation-of-duties check reads `unresolved` and
  every approval is refused.
- In the Publish stage, the artifact download finds the approval on
  `refs/pull/<number>/merge`.

---

## Upgrading to this release

For an existing Azure Repos adopter moving to the release that introduced the
platform profile. After the pinned release is bumped, every run, including
non-pull-request builds on `main`, fails at *Read the platform profile* until the
governance repository has both of these:

1. `platform.yaml` at the repository root:

   ```yaml
   format: platform-profile/1
   repository:
     host: azure_repos
   ```

2. `paths.platform: platform.yaml` in `governance.yaml`.

Both files are governed, so the upgrade pull request needs approval like any
other governance change. The governance repository's change can land before the
toolchain bump, because the old release ignores both. Also note:

- `resolve-pull-request` now requires `--target-branch`. This matters only to
  anyone calling it outside the shipped pipeline template.
- Backstage view and edit URLs are now percent-encoded, so a path with a space or
  `#` changes its generated link.
- `GOVERNANCE-REPOSITORY-TOKEN` is not needed on Azure Repos.

---

## Corporate network

Behind a proxy or an internal mirror, nothing in the toolchain needs the public
internet if these are pointed inward:

- **Python and npm installs.** Point them at an internal index or registry through
  `pip.ini` (Windows agents) or `pip.conf` (Linux and macOS agents), and
  `.npmrc`. The lock files are hash-checked, so a mirror cannot
  substitute a package.
- **Chrome for Testing.** Set `PUPPETEER_DOWNLOAD_BASE_URL` to an internal
  mirror, or pre-provision Chrome on the agent.
- **Pandoc.** Install it from an internal package source.

Afterwards `python -m docs_studio_publish.toolchain --verify --json` confirms
what was installed.

---

## Where the detail lives

| Topic | Document |
|---|---|
| Entra app, secrets, troubleshooting a live publish | [`sharepoint_publish_runbook.md`](sharepoint_publish_runbook.md) |
| Every tenant assumption, how to test it, and certificate rotation | [`sharepoint_tenant_verification.md`](sharepoint_tenant_verification.md) |
| Why the permission ask is staged, and what could not be verified | [`sharepoint_site_publishing_research.md`](sharepoint_site_publishing_research.md) |
| Environments, checks, variable groups, branch policy, Teams flow | [`teams_approval_workflow.md`](teams_approval_workflow.md) |
| Evidence library, retention label, the auditor's own instructions | [`publication_register.md`](publication_register.md) |
| Workstation toolchains — Python, Pandoc, Node | [`../CONTRIBUTING.md`](../CONTRIBUTING.md) |
