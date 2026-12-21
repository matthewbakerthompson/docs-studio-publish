# Governance Approval Workflow

> **Where the content is.** Since 2026-12-02 the governance content lives in its own
> repository, `architecture-governance-method`, and this repository holds only the
> toolchain ([decision 0007](decisions/0007-governance-content-lives-in-its-own-repository.md)).
> Content paths below -- `principles/`, `standards/`, `patterns/`, `chunks/`,
> `config/publish.config.json` and the rest -- are paths in that repository, and the
> commands run from its root with this toolchain installed.

This runbook describes the Azure DevOps approval gate for governed documentation
changes: how a change is detected, who approves it, how the approval is bound to
the content it was granted for, and how the publishing build on `main` spends
that approval instead of asking for another one.

> **Planned.** The Word intake design (on the `feature/word-intake` branch)
> moves the approval of record text to SharePoint and Teams. This gate would
> then pass without a person when verified sign-offs cover every record a
> change touches, and ask the approver group only for changes outside record
> text: branding, templates, pipelines, settings. Nothing in this runbook
> changes until that is built. The planned path is drawn in
> [`diagrams/system/`](diagrams/system/README.md).

## What changed, and why

The approval decision used to be a Microsoft Teams approval run by a Power
Automate cloud flow, which wrote a decision JSON file into the build agent's
workspace. The gate read that file and believed it.

That design could not work and would not have been safe if it had:

- **A cloud flow cannot write to a Microsoft-hosted agent's filesystem.** The
  runbook's own example evidence path was `D:/agent/approval_evidence/...`, a
  directory that exists only inside a job that is already running and is
  destroyed when it ends. The loop could never close.
- **The evidence was forgeable.** Anything able to write that path could produce
  an approval. The `APPROVAL_CALLBACK_TOKEN` that was supposed to prevent it was
  sent *to* the flow and never verified on the way back, so it authenticated
  nothing.
- **The wait exceeded the job.** The pipeline polled for 240 minutes, longer than
  the hosted-agent job timeout on most Azure DevOps tiers.

The authority is now an **Azure DevOps Environment approval check**. Azure DevOps
decides who may act on it, refuses everyone else, and records the decision against
the run. Teams is reduced to a notification: a card that says a run is waiting and
links to it. It carries no decision and no token.

> **The one thing an Environment check does not give you.** It attests that a
> human in the configured set approved *this run*. It says nothing about *what*
> they approved. Preserving that binding is the pipeline's job, and it is the
> reason the publication fingerprint exists. See
> [Binding the approval to the content](#binding-the-approval-to-the-content).

## Scope

Approval binds to **what gets published**, not to which files a pull request
happened to touch. A build is gated when any of the following is true:

1. The published governance content changed.
2. The rendered text of the package changed.
3. The authored presentation inputs changed.
4. A governed folder of the governance repository changed. With
   `--governance-root` the folders are the ones its `governance.yaml` names --
   by default:
   - `principles/**`, `standards/**`, `patterns/**`, `documents/**`
   - `chunks/**`, `fragments/**`, `templates/**`
   - `branding/**` (the export templates)
   - `pipelines/**` (which toolchain release builds the content)
5. The comparison could not be made at all.

### Why path detection alone is not enough

Path detection answers a question about inputs, but approval is about output. A
change to the build script, to a shared chunk, or to an export template can
rewrite the text of every standard while touching no governed path. This is not
hypothetical: a single-word fix to a heading pattern in the build script emptied
the statement of every standard in the catalog, and under path-only detection
that would have published with no governance approval.

Condition 4 is retained so the gate is never weaker than the path-based one it
replaces. A governed file edit still requires approval even when the rendered
output is byte-identical.

### Why the bundle hash cannot be used for this

The DOCX, PDF, and HTML exports embed build timestamps, so two builds of
identical content produce different bundle hashes. Measured on this repository,
most of the package is not byte-reproducible. The bundle hash still binds an
approval to one build; it cannot tell you whether two builds mean the same
thing.

That is what the publication fingerprint is for, and it is why the fingerprint —
not the bundle hash and not the commit — is the value allowed to travel from the
pull request build to the publishing build.

## Publication Fingerprint

[`docs_studio_publish/fingerprint.py`](../docs_studio_publish/fingerprint.py)
reduces a build to digests that are stable across machines and clocks:

| Digest | Covers | A change means |
|--------|--------|----------------|
| `content_sha256` | Canonical model, excluding `generated_at` | The published requirements moved |
| `render_sha256` | Reproducible package text, build timestamp neutralized | Document assembly changed |
| `presentation_sha256` | Authored export templates, CSS, and the pinned export toolchain | The document looks different |
| `combined_sha256` | All three | Anything above |

`generated_at` is the only value the fingerprint normalizes, and the only one it
needs to: everything else it hashes is byte-reproducible. DOCX and PDF are
excluded because their bytes are not — repeated builds of identical content
produce files that differ by a handful of bytes, in the embedded timestamps.
Both derive from markdown that is covered, so a content change still surfaces.

Excluding those bytes only works if nothing covered reports on them. The
package's `README.html` is covered, and it once printed each file's size rounded
to a tenth of a kilobyte; a build that crossed a rounding boundary reported a
render change that had not happened. Sizes are now recorded only in
`sharepoint_manifest.v1.json`, which is excluded. `README.html` itself stays
covered on purpose — it is a landing page readers see, generated by the build
script rather than from a governed content path, so the digest is the only thing
that would put a branding change to it in front of an approver.

```powershell
python -m docs_studio_publish.approval_cli fingerprint `
  --model .\artifacts\doc_system\catalog\model.v1.json `
  --repo-root . `
  --package-dir .\artifacts\doc_system\sharepoint_package
```

### The baseline

Every build compares itself with a baseline, built from its commit in a git
worktree and then fingerprinted:

| Build | Baseline | Question |
|---|---|---|
| Pull request | The merge target | Does this change need an approval? |
| `main` | The commit that was last published | May this be published without one? |

The same toolchain release builds and fingerprints both sides, so a difference is
a difference in content. A change of release is a change to the governance
repository's `pipelines/` folder, which is governed.

If the baseline cannot be built or fingerprinted, detection reports
`baseline_unavailable` and **requires approval**. Failing open would let the
first build after any branch or pipeline change publish unreviewed.

On `main` the answer opens no approval. It only decides whether the `Publish`
stage must find one that was granted on the pull request. See
[The main path](#the-main-path).

## Architecture

```mermaid
flowchart TD
    prUpdated["Pull Request Updated"] --> validate["Validate: Test, Build, Fingerprint"]
    validate --> baseFp["Build And Fingerprint Merge Target"]
    baseFp --> detect{"Published Output Changed
    Or Governed Path Touched"}

    detect -->|"No"| checksPass["Checks Pass, No Approval Opened"]
    detect -->|"Yes"| request["Build Pending Approval Request
    Carrying The Fingerprint"]
    request --> notify["Teams Card: Notification Only"]
    request --> envCheck["Azure DevOps Environment Approval
    docs-studio-governance-approval"]
    envCheck --> record["Read Approver From The Approvals API
    Amend Decision Onto The Request"]
    record --> prGate["Enforce Gate: Author Is Not Approver"]

    prGate --> artifact["Artifact: governance-approval"]

    checksPass -.->|"pull request completes"| mainBuild
    artifact -.->|"pull request completes"| mainBuild["Main: Rebuild And Refingerprint"]
    mainBuild --> lastPublished{"Same As What Was
    Last Published"}
    lastPublished -->|"Yes"| resolveSame["Resolve Merge Commit To Its Pull Request"]
    resolveSame --> publish["Publish To SharePoint"]
    lastPublished -->|"No"| resolvePr["Resolve Merge Commit To Its Pull Request"]
    resolvePr --> confirm{"Azure DevOps Confirms An
    Approved Run Of It"}
    confirm -->|"No"| refuse["Refuse To Publish"]
    confirm -->|"Yes"| download["Download The Evidence From That Run"]
    download --> promote{"Same Approval, Same Pull Request,
    Same Head Commit, Same Fingerprint"}
    promote -->|"No"| refuse
    promote -->|"Yes"| publish
```

## Binding the approval to the content

An Azure DevOps approval is a statement about a run and a person. On its own it
would let any content at all be published, as long as someone clicked approve
somewhere in the run. Three bindings turn it into a statement about content, and
all three are enforced before anything is uploaded.

### 1. The fingerprint travels with the decision

The pending approval request built in `Validate` carries
`package.publication_fingerprint`. The deployment job that runs after the approval
**amends** that request into a decision — it does not build a new object — so the
fingerprint, the bundle hash, the requester and the revision chain arrive at the
gate exactly as the build that computed them wrote them.

Immediately after recording the decision, still on the pull request, the pipeline
runs the real gate:

```powershell
python -m docs_studio_publish.approval_cli check-gate `
  --evidence <decision> `
  --commit-sha $(Build.SourceVersion) `
  --bundle-hash-sha256 <manifest hash> `
  --publication-fingerprint-sha256 <this build's combined digest> `
  --json
```

### 2. The publishing build re-verifies against its own recomputation

`main` rebuilds and recomputes the fingerprint from its own checkout, then
compares that value against the approval:

```powershell
python -m docs_studio_publish.ado_approval_cli evaluate-promotion `
  --evidence <downloaded approval> `
  --head-fingerprint <fingerprint THIS build computed> `
  --pull-request-id <resolved> `
  --last-merge-source-commit <resolved> `
  --approval-required <whether THIS build differs from what was last published> `
  --confirmed-approval <the approval, read back from Azure DevOps> `
  --json
```

`--head-fingerprint` must always be a fingerprint the promoting build computed.
Reading the digest out of the evidence would compare the approval against itself,
and the gate would pass for any content whatsoever.

**The same rule is why the publication register can never be an input here.** The
register holds, durably and tamper-evidently, the fingerprint of the last thing
that was published — which makes it look like an ideal thing to compare against,
and would save this build a recomputation. It is exactly the self-comparison
above, wearing better clothes. Nothing in `approval.py` or `ado_approval.py`
imports the register, and a test asserts that they do not. The dependency runs
one way: `register_cli` imports `evaluate_promotion`, so writing a record re-runs
this gate rather than replacing it. See
[`publication_register.md`](publication_register.md#3-what-makes-something-a-publication).

### 3. The approval is bound to the pull request and to the revision that merged

The commit SHA on the evidence is **not** required to appear in `main`'s history,
and that is deliberate. A pull request build runs against `refs/pull/N/merge`, an
ephemeral commit; a squash or rebase completion creates a commit that never
existed on the branch. An ancestry check would fail for legitimate merges while
proving nothing the pull request id does not already prove.

Instead:

| Bound value | Where `main` gets its side of the comparison | What it stops |
|---|---|---|
| `azure_devops.pull_request_id` | Pull Request Query API, from the merge commit | An approval from a different change being replayed |
| `azure_devops.source_commit_sha` | The pull request's `lastMergeSourceCommit` | An approval granted for revision 1 being spent on the revision 2 that merged |
| `package.publication_fingerprint.combined_sha256` | Recomputed by this build | Publishing content the approver never saw |
| `approval_id`, `approver`, and the run and environment | The deployment history, the run's timeline and the approvals API | Evidence nobody granted |

The last row is what makes the others worth checking. The evidence is a file that
a pull request's run wrote, and a pull request can change the pipeline file it
runs, so its run can write a file that satisfies every other row.

### The same authority on both repository hosts

The approval authority is the Azure DevOps Environment check on either host
(Azure Repos or GitHub); the segregation-of-duties rule, the evidence and the
fingerprint binding are identical. Only the pull-request lookup changes. The
platform profile names the host: on Azure Repos the publishing build asks the
Pull Request Query API, and on GitHub it asks for the pull requests that contain
the merge commit, using a read token from the publish variable group. Both
answers go through the same resolver, which still requires a completed pull
request into the publishing branch and still yields the head commit the approval
has to name.

## The main path

A merge to `main` no longer opens a second governance cycle. It consumes the one
that ran on the pull request.

1. `Validate` runs as usual: tests, build, quality gate, package validation, and
   the publication fingerprint. It asks Azure DevOps which commit was last
   deployed to `docs-studio-production`, compares this build with that commit, and
   outputs `PublishNeedsApproval`. With nothing to compare with, the answer is
   yes. `ApprovalRequired` is always `false` here, so no approval is opened.
2. `Publish` resolves `Build.SourceVersion` back to the pull request that
   produced it, using the Pull Request Query API with two queries in one request
   — `lastMergeCommit` for merge-commit completions and `commit` for squash and
   rebase completions.
3. When an approval is needed, it asks Azure DevOps which run of that pull request
   was approved: the newest clean run on `refs/pull/{id}/merge` that reached
   `docs-studio-governance-approval`. It reads that run's approval id, status and
   approver back from the API, and downloads `governance-approval` from that run.
   No such run, no publish.
   When none is needed, the build records that itself, in the same format.
4. It runs `evaluate-promotion`. Anything that does not hold refuses the publish.

### Why "last published" and not "the previous commit"

A change can reach `main` and be refused there. It stays on `main`, so the next
pull request is built on top of it. If that one changes only a README, it needs no
approval, and it says so honestly. Compared with the previous commit nothing
changed, and the refused change would go out with it. Compared with what was last
published, it needs an approval it does not have.

The cost: while an approved change is still publishing, or after its publish
stopped before the upload, the next merge is refused as well. To recover, get the
first one published. Then start a **new run** of this pipeline on `main` for the
next one. Re-running its failed stage is not enough, because that keeps the answer
`Validate` reached before.

### What counts as published

A commit counts once the last check before its upload has let it through, even if
the run fails after that. The steps that record the publish come after the upload in
the same job, so Azure DevOps can call a deployment failed while its content is live.
The build therefore reads the timeline of each recent run in the deployment history,
and takes the newest upload it finds there
([decision 0011](decisions/0011-an-upload-that-started-counts-as-published.md)).

Just before the upload, the build asks again what was last published. An unchanged
publish stops if that has moved. An approved one stops if something newer is
already live, so re-running an old run cannot put its content back. Either may
publish its own commit again, so a job that failed after its upload can be re-run.
To go back on purpose, revert the change through a pull request.

Publishes run one at a time, in turn. The `Publish` stage sets
`lockBehavior: sequential` for this.

### A direct push to main fails closed

Step 2 is the control. A commit that no completed pull request produced resolves
to no pull request, `Resolve-ApprovedPullRequest.ps1` exits non-zero, and the
stage stops before it has looked for any evidence at all. There is no evidence to
find and no path that treats a missing pull request as "probably fine".

This is a *detective* control at the pipeline layer. The *preventive* control is
the branch policy — see
[The main branch policy](#the-main-branch-policy-hand-this-to-your-azure-devops-administrator).
Both are needed: the branch policy stops the push, and the pipeline check means
that even if the policy is removed or bypassed, nothing publishes.

### Why the artifact, and not a tag or a file in the repository

A git tag can be created by anyone with push access, and a file in the repository
by anyone who can open a pull request. A pipeline artifact can be written only by
the run it belongs to.

That is not enough by itself, because a pull request chooses what its run does: it
can change the pipeline file. So the artifact is never the reason a publish is
allowed. It carries what Azure DevOps does not know, which content was approved,
and only from the run Azure DevOps names as approved. Two settings make sure that
run did what this pipeline does: the **Required template** check, and a required
review of any change to the pipeline file
([`setup_checklist.md`](setup_checklist.md#48-require-the-template-on-everything-the-pipeline-can-reach)
4.8 and 4.6).

The cost is retention: if the pull request run's artifacts have been deleted,
`main` cannot find the approval and refuses to publish. Set a retention lease on
runs of this pipeline, or re-run the pull request build, before re-running an old
`main` build.

## What Azure DevOps exposes about the approver

This matters, because the author-versus-approver check in
[`docs_studio_publish/approval.py`](../docs_studio_publish/approval.py) is only as
good as the approver identity it is handed.

**There is no predefined variable naming the approver.** Nothing like
`$(Environment.Approver)` exists. The identity has to be fetched, in two
documented REST calls, both made with the job's own `System.AccessToken`:

1. **Build Timeline** — `GET {collection}/{project}/_apis/build/builds/{buildId}/timeline?api-version=7.1`

   The approval id is the `id` of the record with `"type": "Checkpoint.Approval"`
   whose `parentId` is a `Checkpoint` record whose `parentId` is the `Stage`
   record for the gated stage. That three-hop walk is implemented in
   `find_stage_approval_id`.

2. **Approvals** — `GET {collection}/{project}/_apis/pipelines/approvals?approvalIds={id}&$expand=steps&api-version=7.1`

   Each entry in `steps[]` carries `actualApprover`, an `IdentityRef` with
   `displayName`, `uniqueName` (the UPN) and `id` (the directory object id), plus
   `status`, `comment` and `lastModifiedOn`.

   **`$expand=steps` is not optional.** Without it the response has a status and
   no approver at all.

### What this means for the duties check

- **The approver is recorded as a UPN.** `uniqueName` is preferred over the object
  id and the display name, because the author side is taken from
  `Build.RequestedForEmail`, which is also a UPN. Two UPNs compare cleanly;
  an object id against a UPN is `unresolved`, which the gate rejects.
- **The author is `Build.RequestedForEmail`, not `Build.RequestedFor`.** The
  latter is a display name, and a display name against an unrelated UPN prefix is
  `unresolved` — a refusal, not a comparison. The pipeline fails the build with an
  explicit message when `Build.RequestedForEmail` is empty, rather than falling
  back to a value that will reject later for an unhelpful reason.
- **Authorization is enforced one layer up, not in code.** Azure DevOps refuses
  the approval to anyone outside the environment's configured approver set, so
  the deployment job's steps do not run unless an authorized person approved. The
  pipeline therefore does **not** pass `--approver-group` to `check-gate`, and the
  gate records `approver_group: not_verified_in_code` — which is the truth. The
  membership was verified; it was not verified *here*.

### Residual gaps, stated plainly

These are the things a real pipeline run would confirm or contradict, and the
things that remain true even when it confirms them:

- **The approvals API with `System.AccessToken` is reasoned from documentation and
  from widely reported practice, not from a run of this pipeline.** If the build
  service identity is refused, the recording step fails and no approval is
  recorded — it fails closed — but the remedy would be to grant the identity
  access to the project's approvals, or to use a service connection.
- **The deployment history is used as documented, with one assumption.** A
  deployment record's `owner.id` is taken to be the run id, which Microsoft's
  reference does not say. Each run is checked against its own build record before
  it is used, so if the assumption is wrong every publish that needs an approval
  is refused. No run of this pipeline has confirmed it yet.
- **An approval covers everything on the branch that is not published yet.** If a
  change reaches `main` without an approval, it is refused. The next pull request
  that *is* approved publishes both, and its approver was shown only its own
  change. Preventing the first step is the job of the branch policy below.
- **All of this rests on two settings nothing here can see.** Without the Required
  template check, a changed pipeline file can read the publishing secret, show the
  approvers something other than what they approve, or deploy to production once it
  is merged. Without a required review of the pipeline file, one that still extends
  the template can do the same by swapping the toolchain or setting a variable the
  steps inherit.
- **The check before the upload relies on publishes taking turns.** A run cannot see
  the upload of another run that has not finished yet. The lock on the `Publish` stage
  keeps two from running at once, and no run of this pipeline has confirmed that yet
  ([`setup_checklist.md`](setup_checklist.md#42-create-the-docs-studio-production-environment)
  4.2 says how to check).
- **A failed publish is recognized by the names of its stage and steps.** Microsoft's
  reference does not say whether a deployment record's `stageName` is the stage's
  identifier or its display name, so either is accepted. If it is neither, a publish
  that failed after its upload is passed over.
- **A failed run that was deleted leaves a question.** Nothing can say whether it
  uploaded, so the next publish needs an approval. The retention lease on every publish
  run keeps this rare.
- **The order of two commits needs main's history.** If `main` is rewritten, so that
  neither commit comes before the other, the run with the higher number counts as the
  newer one.
- **`actualApprover.uniqueName` can be absent for some identity types**, notably
  service principals and certain guest accounts. The code falls back to the object
  id, and the gate will then report `approver_identity_unresolved` and refuse. That
  is a refusal, not a silent pass, but it would stop a legitimate approval.
- **Azure DevOps's own "approvers may not approve their own runs" setting is about
  the person who *queued* the run**, not the author of the commit. On a pull
  request build that is usually the same person, but not always. It is a useful
  second layer and it is not a substitute for the check in code.
- **Nested group membership is not enumerated anywhere.** If the environment's
  approver set is a group, neither this pipeline nor the gate can list its members
  without a Microsoft Graph credential. Azure DevOps resolves it; nothing in this
  repository re-derives it.

## Authorization And Segregation Of Duties

Binding an approval to an artifact answers "was *this build* approved". It does
not answer "was it approved by *someone entitled to approve it*, who is not the
person who wrote it". Those are separate controls and they are enforced at
different layers.

### The author cannot approve their own change

[`validate_approval_evidence`](../docs_studio_publish/approval.py) compares
`approver` against `requested_by` on every call. There is no parameter that
turns the comparison off, so there is nothing for an auditor to prove was unused.
[`check_approval_gate`](../docs_studio_publish/approval.py) is a thin
pass-through to it rather than a second implementation.

It runs twice: once on the pull request, immediately after the approval is
recorded, so a self-approval fails while the reviewer is still there; and again
on `main` inside `evaluate-promotion`, so removing the pull request check would
not open the hole.

It fails closed. All of the following reject:

| Evidence | Gate reason |
|---|---|
| `approver` empty, absent, or `null` | `approver_missing` |
| `requested_by` empty, absent, or `null` | `requested_by_missing` |
| The two denote one principal | `self_approval_rejected` |
| The two cannot be compared | `approver_identity_unresolved` |

### Identity comparison is three-valued

`approver` and `requested_by` arrive from different systems in different forms.
[`docs_studio_publish/identity.py`](../docs_studio_publish/identity.py) classifies
each value as a UPN or email address, a directory object ID, a down-level
`DOMAIN\user` name, or a display name, then returns `same`, `different`, or
**`unresolved`**.

`unresolved` is the important one. An object ID and a display name cannot be
reconciled without a directory lookup, and calling that pair `different` would let
an author approve their own change by writing their name in one field and their
object ID in the other. The gate treats `unresolved` as a rejection.

Detected as the same person: case differences in any form; `mailto:`/`smtp:`
prefixes; the `Display Name <address>` wrapper; object IDs with or without braces;
`Last, First` against `First Last`; `.`, `_`, `-`, and space as interchangeable
separators inside a name; and a UPN prefix that tokenizes to the display name
(`matt.thompson@…` against `Matt Thompson`).

**Not** detected, and stated plainly because assuming otherwise is how this
control gets over-trusted:

- **Two directory accounts for one human.** `matt.thompson@example.com` against
  `mthompson@example.onmicrosoft.com` reads as two people and the approval
  passes. This is the largest residual gap. Only a lookup mapping both to one
  object ID closes it. Mitigate by sourcing both fields from one authoritative
  identity provider — which is what taking the approver from the Azure DevOps
  approval record and the author from `Build.RequestedForEmail` is intended to do.
- **A display name against an unrelated UPN prefix.** `Matt Thompson` against
  `mthompson@example.com` is `unresolved`, so it rejects rather than passing —
  but that is a refusal, not a detection.
- Diacritic variants (`Jose Garcia` against `José García`), plus-addressed
  variants, and secondary SMTP aliases all read as different principals.

The comparison is deliberately asymmetric. Refusing an approval accepts a weak
heuristic match, because over-matching there only refuses more. Authorizing a
group member requires a strong match, because over-matching there would authorize
somebody who is not a member.

### Which layer holds group authority

A Microsoft Graph group lookup inside the gate would need an application
credential and would fail on a network blip, and the tempting response to a failed
lookup is to let the build through. That converts an authorization control into a
connectivity check. So:

- The author-versus-approver check is **always in code**. It needs no credential.
- Group membership is resolved by the layer that holds the authority. With an
  Environment approval check that layer is Azure DevOps, which enforces it
  structurally: the job does not run otherwise.

The gate can still be handed a resolved membership by a caller that has one, and
records which layer attested to it:

```powershell
python -m docs_studio_publish.approval_cli check-gate `
  --evidence .\governance_approval.v1.json `
  --commit-sha "abc123" `
  --bundle-hash-sha256 "0123456789abcdef..." `
  --publication-fingerprint-sha256 "fedcba9876543210..." `
  --approver-group "Enterprise Architecture Leadership" `
  --approver-group-member "lead.architect@example.com" `
  --approver-group-member "chief.architect@example.com" `
  --json
```

With `--approver-group` supplied, all of the following reject:

| Condition | Gate reason |
|---|---|
| Evidence names no group | `approver_group_undeclared` |
| Evidence names a different group | `approver_group_mismatch` |
| The group resolved to no members | `approver_group_unresolved` |
| The approver is not a member | `approver_not_authorized` |

An empty member list rejects rather than passing. A resolver that could not reach
the directory returns nothing, and failing open on an authorization check is worse
than having no check, because the evidence then claims something that never
happened.

**The pipeline does not supply it.** It holds no credential that can enumerate an
Entra group, so the gate result says `approver_group: not_verified_in_code` and a
pass never implies more than it verified.

### Break-glass

There is one legitimate case for waiving the author-versus-approver check: the
only entitled approver is the author. It is available, and it takes two
independent keys, neither of which can be turned by omission.

1. The evidence must contain a `break_glass` block with `invoked` set to the
   boolean `true`. A missing block, a missing field, `false`, the string
   `"true"`, or any other truthy value all mean no waiver was requested.
2. The verifier must pass `--allow-break-glass`. Without it, evidence declaring a
   waiver **fails the gate** rather than being ignored.

A waiver must also carry a justification of at least 40 characters, a ticket
reference, an `authorized_by` who is *resolvably different* from both the
requester and the approver, and an expiry with an explicit UTC offset. An
unresolvable independence comparison fails, so a waiver cannot be self-authorized
by writing the same person in a different identity form. An expired waiver fails,
so a block left in a template cannot be reused indefinitely.

A waiver waives exactly one thing. It does not waive group authorization, the
commit, bundle-hash or fingerprint binding, or `approver_identity_unresolved` —
the remedy for an ambiguous identity is consistent identity forms, not an
exception to a comparison nobody made.

An approval granted this way reports `approved_break_glass`, not `approved`, so it
is distinguishable in evidence without reading the block.

```json
"break_glass": {
  "invoked": true,
  "justification": "The sole named approver authored this change during a regulatory filing freeze.",
  "ticket": "GOV-4821",
  "authorized_by": "ciso.office@example.com",
  "expires_at": "2026-09-30T17:00:00Z"
}
```

Authored as a reviewable file rather than as command-line flags, and passed to
`build-request` with `--break-glass-file`. Note that the pipeline does not pass
`--allow-break-glass` to `check-gate`, so invoking a waiver also requires a
deliberate, reviewable pipeline change.

## Azure DevOps Setup

> This section is the detail. For the ordered version — every portal step this
> system needs, who can perform each one, and what silently does nothing until
> they have — see [`setup_checklist.md`](setup_checklist.md#phase-4--azure-devops).

### 1. Environments

Two environments, with different jobs to do. Keeping them separate is what stops
`main` from asking for a second approval.

| Environment | Purpose | Checks to configure |
|---|---|---|
| `docs-studio-governance-approval` | The governance decision, taken on the pull request | **Approvals** — approver group, self-approval disabled, timeout ≤ the job timeout. **Required template** |
| `docs-studio-production` | Scope for the tenant secret, and the publish target | **Branch control** — `refs/heads/main` and the toolchain's `refs/tags/<RELEASE>`. **Required template**. **No approvals check.** |

The Required template check also goes on the secrets group in section 2. Its
values, and how to test it, are in
[`setup_checklist.md`](setup_checklist.md#48-require-the-template-on-everything-the-pipeline-can-reach).

For `docs-studio-governance-approval`, under **Pipelines → Environments → …
→ Approvals and checks → Approvals**:

- **Approvers**: the group named in `APPROVER_GROUP`. Use a group, not named
  individuals, so the list survives people leaving.
- **Advanced → Allow approvers to approve their own runs**: **uncheck this.** It
  is enabled by default. It blocks the person who *queued* the run, which is a
  useful second layer even though it is not the same question as "did the author
  approve their own change".
- **Minimum number of approvers**: 1 or more, per your control requirement.
- **Timeout**: the default is 30 days. The stage waits, not the job, so this does
  not consume agent time.
- **Instructions**: point at the run's `governance-approval` artifact and the
  pull request, and say that approval binds to the publication fingerprint shown
  in the run.

> The approver list is fixed when checks start running. Changing the group
> mid-approval does not affect a run already waiting.

### 2. Variable groups

Two groups, because a Key Vault–linked group can contain only Key Vault secrets,
and Key Vault secret names cannot contain underscores.

**`docs-studio-governance`** — plain variable group, not secret:

| Variable | Value |
|---|---|
| `APPROVER_GROUP` | The display name of the group configured as approvers on `docs-studio-governance-approval`. Recorded on every approval request and every piece of evidence. |

**`docs-studio-governance-secrets`** — linked to Azure Key Vault
`kv-docs-studio-governance` via a service connection whose identity has **Get**
and **List** on secrets:

| Key Vault secret | Used by | Required? |
|---|---|---|
| `sharepoint-client-secret` | `Publish` → SharePoint upload | Yes |
| `teams-notification-flow-url` | `Validate` → Teams notification card | No — absent means no card is posted |

Both groups must be authorized for this pipeline (**Variable group → Pipeline
permissions**). An unauthorized group is the most common cause of the failure the
guard below catches.

`APPROVAL_CALLBACK_TOKEN` and `POWER_AUTOMATE_FLOW_URL` are **retired**. Do not
recreate them. Nothing calls back, and the notification URL is a different
variable with a different meaning.

### 3. The fail-fast variable guard

[`azure-pipelines/templates/require-variables.yml`](../azure-pipelines/templates/require-variables.yml)
runs at the top of every stage that uses these variables and rejects two distinct
failures:

- **Still a macro.** An undeclared Azure DevOps variable is not an error —
  `$(APPROVER_GROUP)` simply stays in the string and the literal text reaches the
  command as data. This is what used to put `$(APPROVER_GROUP)` into an approval
  request as the name of the approving group.
- **Declared but empty.** The group is linked and the value was never set, or the
  Key Vault secret is missing or unreadable.

Values reach the guard through `env:`, never interpolated into the script body, so
a secret is not written into the script text. The guard prints the variable name,
the verdict and the length — never the value.

Optional variables are checked for the macro symptom and allowed to be empty; an
empty optional prints a `GOVERNANCE NOTE` naming what degrades.

### 4. Job authorization

- Grant the build service **View builds** on the project, so the timeline and
  approvals APIs are readable, and **Read** on the repository for the pull request
  query.
- Give it the **Reader** role on both environments, so a build of `main` can read
  their deployment history.
- `System.AccessToken` is mapped explicitly into the steps that need it. It is
  not available to steps that do not ask for it.

## The main branch policy, hand this to your Azure DevOps administrator

The previous runbook said "optionally add a branch policy". That is a control
gap: without it, anyone with push access can put governance content on `main`
directly. The pipeline refuses to publish such a commit, but a refusal after the
fact is a detective control. This is the preventive one.

On **Repos → Branches → `main` → Branch policies**, set:

| Policy | Setting | Why |
|---|---|---|
| Require a minimum number of reviewers | **2** | Code review, separate from governance approval |
| — Allow requestors to approve their own changes | **Off** | Segregation of duties at the pull request layer |
| — Prohibit the most recent pusher from approving their own changes | **On** | Stops an approval being invalidated by a later push |
| — Reset code reviewer votes when new changes are pushed | **On** | An approval must apply to what merges |
| Check for linked work items | **Required** | Auditable change reason |
| Automatically included reviewers → the approver group, **Required**, path filter `/pipelines/*;/governance.yaml;/platform.yaml`, requestors may not approve their own | **Required** | These files decide what the gate runs, so an approver has to see every change to them |
| Build validation → `docs-studio-publish governance` | **Required**, expires after 12 hours | The governance pipeline must pass on the merge result |
| Status check → the governance approval, if you add one | Optional | Redundant with build validation here |

On **Repos → Branches → `main` → Branch security**, deny **Force push (rewrite
history and delete branches)** and **Bypass policies when pushing** and **Bypass
policies when completing pull requests** to every group including Project
Administrators and Build Administrators. A policy that administrators can bypass
silently is not a control an auditor will accept.

Set the merge strategy explicitly. Any of squash, rebase or merge-commit works —
the approval binds to the pull request id and the head commit, not to a commit in
`main`'s history — but pick one, because "whatever the developer chose" is one
more thing to reason about during an incident.

## Repository Components

- [`azure-pipelines/governance-approval.yml`](../azure-pipelines/governance-approval.yml): the pipeline definition.
- [`azure-pipelines/templates/require-variables.yml`](../azure-pipelines/templates/require-variables.yml): the fail-fast variable guard.
- [`docs_studio_publish/approval.py`](../docs_studio_publish/approval.py): change detection, request payload, and the approval gate.
- [`docs_studio_publish/ado_approval.py`](../docs_studio_publish/ado_approval.py): reading an Azure DevOps Environment approval and spending it in a later build.
- [`docs_studio_publish/ado_approval_cli.py`](../docs_studio_publish/ado_approval_cli.py): the CLI the pipeline calls for the above.
- [`docs_studio_publish/fingerprint.py`](../docs_studio_publish/fingerprint.py): reproducible publication fingerprints.
- [`docs_studio_publish/approval_cli.py`](../docs_studio_publish/approval_cli.py): fingerprint, detect, build-request, check-gate.
- [`scripts/approval/Get-ChangedPaths.ps1`](../scripts/approval/Get-ChangedPaths.ps1): collects pull request changed paths.
- [`scripts/approval/Get-EnvironmentApproval.ps1`](../scripts/approval/Get-EnvironmentApproval.ps1): reads the Azure DevOps approval and records it as evidence.
- [`scripts/approval/Resolve-ApprovedPullRequest.ps1`](../scripts/approval/Resolve-ApprovedPullRequest.ps1): resolves a commit on `main` back to its pull request.
- [`scripts/approval/Send-ApprovalNotification.ps1`](../scripts/approval/Send-ApprovalNotification.ps1): posts the Teams card. Notification only.

### Retired

Deleted rather than left in place, because a script that looks like a control is
read as one:

| Retired | Why |
|---|---|
| `Wait-ApprovalEvidence.ps1` | Nothing writes a decision into the workspace any more, and the 240-minute poll exceeded the job timeout. The Environment check waits at the stage, not inside a job. |
| `Invoke-ApprovalRequest.ps1` | Replaced by `Send-ApprovalNotification.ps1`. The name said "request a decision"; it now sends a card. |
| `Resolve-ApprovalEvidencePath.ps1` | The `evidence_path` contract is gone. Evidence is a pipeline artifact, not a path a cloud service is told to write to. |
| `Record-ApprovalDecision.ps1` | Folded into `ado_approval_cli record-approval --history-dir`, so the decision and its history record are written by one call and cannot disagree. |

## Approval Policy

The Azure DevOps approval prompt is binary: **Approve** or **Reject**.

| Action | Meaning | Merge allowed? |
|---|---|---|
| Approve | Unconditional approval for this pull request head and this fingerprint | Yes |
| Approve + comment | Approved; comments are advisory only | Yes |
| Reject + comment | Changes required before merge | No |

There is no third button. When a reviewer requires changes before merge, they
**Reject** and enter comments. The developer pushes a new commit, the pull request
build runs again, and a **new approval cycle** starts.

Every new commit invalidates prior approvals, in three independent ways: the
`Checkpoint.Approval` belongs to the previous run, the head commit recorded on the
evidence no longer matches the pull request's `lastMergeSourceCommit`, and the
publication fingerprint has moved if the content changed.

A rejection skips the `GovernanceApproval` stage entirely, so no evidence artifact
is produced for it. The rejection itself, with the rejecting identity and comment,
is recorded by Azure DevOps against the run and the approval id — which is a
stronger record than the JSON file it replaces, and one nobody in the pipeline can
edit.

## Revision Chain

Approval cycles are recorded without overwriting prior decisions. The request
payload includes:

```json
"revision_chain": {
  "revision": 2,
  "supersedes_approval_id": "b1f2…",
  "prior_rejection_comments": "Clarify exception process in section 4."
}
```

The append-only history file stores one record per terminal decision and is
published as the `approval-history` artifact:

```json
{
  "version": "1",
  "pull_request_id": 42,
  "records": [
    {
      "revision": 1,
      "approval_id": "aab27959-a5be-4ee3-97ca-f19b3602cd2f",
      "status": "approved",
      "approver": "lead.architect@example.com",
      "comments": "",
      "commit_sha": "def456",
      "bundle_hash_sha256": "…",
      "supersedes_approval_id": "",
      "evidence_path": "…/governance_approval.v1.json"
    }
  ]
}
```

`approval_id` is now the Azure DevOps approval GUID, so a record can be
re-verified against the source system:

```http
GET https://dev.azure.com/{organization}/{project}/_apis/pipelines/approvals/{approval_id}?$expand=steps&api-version=7.1
```

## Teams Notification Flow

Optional, and it decides nothing.

Create a cloud flow with an **When an HTTP request is received** trigger and post
an adaptive card to the approver channel. The pipeline sends:

```json
{
  "notification_only": true,
  "decision_authority": "azure_devops_environment",
  "environment": "docs-studio-governance-approval",
  "approval_url": "https://dev.azure.com/org/Project/_build/results?buildId=4711",
  "pull_request_url": "https://dev.azure.com/org/Project/_git/docs/pullrequest/42",
  "pull_request_id": 42,
  "commit_sha": "abc123",
  "requested_by": "dev.user@example.com",
  "approver_group": "Enterprise Architecture Leadership",
  "revision": 2,
  "reasons": ["published_content_changed"],
  "changed_paths": ["standards/data/DATA-01.v1.md"],
  "publication_fingerprint_sha256": "fedcba9876543210…",
  "prior_rejection_comments": "Clarify exception process in section 4."
}
```

The flow must **not**:

- run a Teams Approval action and treat the result as the decision;
- write any file anywhere;
- call back into Azure DevOps.

The card's only job is to carry `approval_url` so a reviewer can click through to
the waiting run. If the flow is down or the URL is unset, the step prints a `GOVERNANCE NOTE`
and the build continues — the approval is still pending in Azure DevOps and still
visible on the run. It deliberately does not use `continueOnError`, because a
"succeeded with issues" run is rejected as an evidence source by the publishing
build.

## Approval Evidence Contract

Approval evidence is a JSON object bound to the exact content being approved. It
is produced by the pipeline, published as the `governance-approval` artifact, and
never written by anything outside the run.

Required fields:

- `version`, `status` (`approved` or `not_required`), `approval_id`, `decided_at`
- `approver` — the UPN Azure DevOps reported as `actualApprover`
- `requested_by` — required, and required to be a different principal from `approver`
- `approver_group` — the group named in `APPROVER_GROUP`
- `azure_devops.commit_sha`, `azure_devops.pull_request_id`
- `azure_devops.source_commit_sha` — the pull request head the approval was granted for
- `package.bundle_hash_sha256`
- `package.publication_fingerprint.combined_sha256`
- `azure_devops_approval` — `authority`, `environment`, `approval_id`, `run_id`, `approvers[]`
- `governance_changes.changed_paths`, `revision_chain.revision`

There is no `callback` block. It was removed rather than blanked: a retained token
field would imply a shared secret still protects something.

`main` allows a publish only when all of these hold:

1. The merge commit resolves to exactly one completed pull request.
2. `azure_devops.pull_request_id` equals that pull request.
3. `azure_devops.source_commit_sha` equals its `lastMergeSourceCommit`.
4. Either this build found that nothing changed since the last publish, or
   `status` is `approved` and Azure DevOps confirms it: same run, environment,
   approval id and approver, and the approver is not the person the run was for.
5. `package.publication_fingerprint.combined_sha256` equals the fingerprint **this
   build** recomputed.
6. `approval_id` is present.
7. `approver` and `requested_by` are both present and resolve to **different**
   principals.
8. Any declared `break_glass` block is complete, unexpired, independently
   authorized, and permitted by the verifier.

Conditions 2 and 3 replace the commit-SHA equality check that a same-build gate
uses. The commit on the evidence cannot appear in `main`'s history and the bundle
hash cannot be reproduced, so those two checks are exercised on the pull request
build, against that build, and the cross-build bindings are the pull request, the
head commit and the fingerprint.

## Local Commands

Fingerprint a build:

```powershell
python -m docs_studio_publish.approval_cli fingerprint `
  --model .\artifacts\doc_system\catalog\model.v1.json `
  --repo-root . `
  --package-dir .\artifacts\doc_system\sharepoint_package `
  --output .\fingerprint.head.json
```

Decide whether approval is required:

```powershell
python -m docs_studio_publish.approval_cli detect `
  --paths-file .\changed_paths.txt `
  --head-fingerprint .\fingerprint.head.json `
  --baseline-fingerprint .\fingerprint.base.json `
  --json
```

Reported reasons are `published_content_changed`, `rendered_output_changed`,
`presentation_changed`, `governed_paths_changed`, and `baseline_unavailable`.

Inspect what a pending request binds:

```powershell
python -m docs_studio_publish.ado_approval_cli show-request `
  --request .\approval_request.json --json
```

Find the approval id in a saved timeline, and read the approver out of a saved
approvals response:

```powershell
python -m docs_studio_publish.ado_approval_cli approval-id `
  --timeline .\build_timeline.json --stage GovernanceApproval --json
```

Replay the promotion decision `main` makes. The confirmed approval is written by
`scripts/approval/Confirm-PullRequestApproval.ps1`:

```powershell
python -m docs_studio_publish.ado_approval_cli evaluate-promotion `
  --evidence .\governance_approval.v1.json `
  --head-fingerprint .\fingerprint.head.json `
  --pull-request-id 42 `
  --last-merge-source-commit "abc123…" `
  --approval-required true `
  --confirmed-approval .\confirmed_approval.v1.json `
  --json
```

Exit codes: `0` may publish, `1` refused, `2` the inputs were unusable.

## Tests

```powershell
python -m pytest scripts\testing\approval -q
```

Or the whole verification cycle, in one process:

```powershell
python .\scripts\verify.py
```

## Operating Notes

- The decision lives in Azure DevOps. If you need to know who approved something,
  the run and the approval id are authoritative; the evidence artifact is a copy.
- A manager's approval applies to one pull request head commit and one publication
  fingerprint. Anything else requires a new cycle.
- Re-running an old `main` build fails if the originating pull request run's
  artifacts have been cleaned up. Add a retention lease before you need one.
- Concurrent pull requests each maintain their own approval history keyed by pull
  request id.
- Keep the SharePoint credential and the notification URL in Key Vault, referenced
  through the linked variable group. Never in the repository, and never as plain
  pipeline variables.
