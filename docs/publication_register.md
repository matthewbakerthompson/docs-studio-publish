# The publication register, and how governance evidence survives

> **Where the content is.** Since 2026-12-02 the governance content lives in its own
> repository, `architecture-governance-method`, and this repository holds only the
> toolchain ([decision 0007](decisions/0007-governance-content-lives-in-its-own-repository.md)).
> Content paths below -- `principles/`, `standards/`, `patterns/`, `chunks/`,
> `config/publish.config.json` and the rest -- are paths in that repository, and the
> commands run from its root with this toolchain installed.

This document covers two things an audit asked for and one thing it did not ask
for but will need: how evidence outlives the pipeline that produced it, how to
answer *"what was the published population on 30 June"* without running any code,
and exactly what a human has to create before either is actually live.

The design reasoning — why a SharePoint library rather than Blob Storage, why not
AuditBoard, and why a retention failure blocks a publish before the upload and
never after — is in
[decision record 0005](decisions/0005-evidence-retention-and-the-publication-register.md).
This document is the operational half.

> **Not yet live.** The register is written on every publish today. The durable
> copy is not, because the library it copies to does not exist yet. Every run
> reports which state it is in. See
> [What a human has to do first](#5-what-a-human-has-to-do-first), which is
> reproduced in order alongside every other portal step in
> [`setup_checklist.md`](setup_checklist.md).

> **The register is a record, and never a control input.** Nothing that decides
> whether a publish may proceed reads it. If you are changing anything here,
> that is the property to preserve; §3 says how it is enforced and why it is the
> one most likely to be eroded by a reasonable-sounding change.

---

## 1. For the auditor: answering the population question

Everything in this section is done with a browser and a spreadsheet. None of it
needs this repository, a build agent, or Python.

You have been given a folder — from the SharePoint evidence library, from a
pipeline artifact, or on a memory stick. It looks like this:

```
publication-register/
  README.md          how to read and check this register
  index.html         one row per publication, newest first
  index.csv          the same, for a spreadsheet
  index.jsonl        the same, one JSON object per line
  records/           one immutable JSON record per publication
  population/        one CSV per publication: the adopted standards at that moment
  attempts/          publishes that were tried and did not complete
  manifest.json      the files above with their digests, to check that a copy is complete
```

### "What was the published population as of 30 June?"

1. Open `index.csv` in Excel, or `index.html` in a browser.
2. Find the **last row whose `published_at` is on or before 30 June**. That
   publication was the one in force on that date. A publication later that day
   does not count, and one later that week is never substituted for it.
3. Open the file named in that row's `population_file` column.

That CSV is the answer. One row per standard that was **adopted** — that is,
asserted by the organization as a control — at the moment of that publish, with its
owner, domain, severity, version, and a digest of its control text.

If no row's `published_at` is on or before the date, nothing had been published
yet. That is the answer, not a failure to find one.

### "Prove that was the population."

Three independent checks, in increasing order of effort.

**The record digests itself.** Open the `records/*.json` file named on the same
index row. It ends with `record_sha256`. That is the SHA-256 of the record with
that one field removed, serialized as compact JSON with sorted keys. Recompute it
with any hash tool. The population is inside the record, so this also proves the
CSV beside it has not been edited — `adoption.population_sha256` digests the
population on its own.

**The records form a chain.** Each record carries
`chain.previous_record_sha256`, the digest of the record before it. Editing an
interior record therefore breaks its own digest *and* the back-link of every
record after it. A missing sequence number means a record was removed.

A chain cannot show that its own beginning or end is gone, because what is left is
still a chain. For that, each publish compares the register with Azure DevOps' list
of deployments, and names each run the register says nothing about. See *Runs with
no record* in `index.html` or `README.md`; there is no such section when nothing is
missing.

**Azure DevOps holds the provenance, and this folder does not.** Every record
names `approval.approval_id` and `source.run_id`. Both are held by Azure DevOps.
Anyone with read access to the project can re-fetch the approval:

```http
GET {collection}/{project}/_apis/pipelines/approvals/{approval_id}?$expand=steps&api-version=7.1
```

A record naming an approval Azure DevOps has no trace of, or naming a different
approver than Azure DevOps reports, has been tampered with. This is the check
that does not depend on the register being honest about itself.

### "Was this control's text the same in June as it is now?"

Each population row carries `control_text_sha256`, a digest over the fields that
make a standard the control it is — its statement, verification summary, owner,
severity, evidence types and version. Two publishes whose digests match for a
standard published the same control. Two that differ did not, and the two records
say when it changed and under whose approval.

### "There is a gap here. What happened in July?"

Look in `attempts/`, and at the bottom of `index.html`. A publish that was tried
and did not complete is recorded there with the reason: the approval did not
hold, the upload was partial, the destination was not production. Attempts are
never part of any population and are never chained. They exist so that a date
with no publication has an explanation beside it.

### "This run deployed, and there is no record of it."

`index.html` and `README.md` list such runs under *Runs with no record*. For a date
between such a run and the record that names it, the index may give the wrong
population. Look for the run's own record in the evidence library. The library may
hold two records with the same number: the missing one, and the one written in its
place because the pipeline no longer had it.

---

## 2. What a record contains, and why

One record per **production publish**, written after the publish, from the
evidence the publish itself produced.

| Section | Holds | Why it is there |
|---|---|---|
| `publication` | `combined_sha256` and its three components, model schema version, entity counts | The content binding. Recomputed by the publishing build, never read out of the approval. |
| `approval` | decision, approval id, approver, requester, approver group, pull request, decision time | Points at the Azure DevOps record rather than replacing it, so the two can be compared. |
| `source` | commit, branch, repository, run id, run url | Ties the record to a build an auditor can open. |
| `targets` | destination, environment, file counts, redirect flags | Where the bytes actually went. |
| `adoption` | counts by lifecycle status per collection, the policy those counts were taken under, population digest | The auditor's question, in summary form. |
| `population` | every adopted standard, with a digest of its control text | The auditor's question, in full. |
| `chain` | `previous_record_sha256`, chain state, and `missing_runs` when there are any | Tamper evidence. The state is `genesis` when Azure DevOps lists no earlier publish. `unlinked` means a record before this one existed and is not here. |
| `record_sha256` | digest of everything above | Tamper evidence. |

### The adoption position, and why the policy travels with it

Standards carry `Adopted`, `Proposed`, `Draft`, `Deferred` or `Retired`, and only
`Adopted` reaches AuditBoard as a control row. The register asks the same
question the AuditBoard export asks — `is_adopted` under the same
`GovernancePolicy` — so the register and the control export cannot disagree about
what the organization was asserting.

The record stores the resolved lifecycle policy alongside the counts. "Adopted"
is a configured word, and a record that said *12 adopted standards* without
recording which value counted as adopted would become unreadable the day
the organization decides `Active` is its own word for adoption. It also records each
standard's declared status beside its resolved one, so an inherited `Active` that
resolves to `Proposed` is visible as an inheritance rather than as a decision.

### What is deliberately not in a record

The approval decision itself, the rejection history, and the approver's identity
as Azure DevOps holds it. Those live in Azure DevOps, and the register points at
them. Copying them here would create a second copy that could disagree with the
first, and an auditor comparing two copies wants one of them to be the system of
record rather than both being transcripts.

---

## 3. What makes something a publication

A record is written only when **all** of the following are true. Each is checked
against the publish evidence written by the run that did the uploading, not
against the intent of the run that started.

* The promotion gate permitted this build. `register_cli record` re-runs
  `evaluate_promotion` against the fingerprint **this build recomputed** and the
  approval **this build confirmed** with Azure DevOps, so a register entry can
  never claim a publication the gate would have refused.
* Evidence exists for every target, and records `mode: publish` — not a dry run.
* Every target reports `status: ok`, with no failed files and no errors. A
  partial upload is the case this check mostly exists for: it is the one that
  looks most like success from a distance.
* The destination was the configured `production` environment.
* No command-line redirect was in play. A run redirected with `--site-url` is
  recorded as `non_production` by `docs_studio_publish/targeting.py`, and its
  evidence must never be read as the publication of record.

Anything else is written to `attempts/` with the reason, and the pipeline step
exits non-zero so the run is red.

### The register cannot loosen the gate

Nothing in `approval.py` or `ado_approval.py` imports the register, and no
control reads it. The dependency runs one way and only one way:
`register_cli` imports `evaluate_promotion`, which is a second enforcement of the
gate's rule rather than a substitute for the first. This is asserted in
`scripts/testing/approval/test_publication_register.py` rather than left as an
intention — two tests, one checking that no approval module imports the register
and one checking that the dependency does not run the other way.

The tests exist because the erosion here would be reasonable-sounding. A durable,
digest-chained register that already holds the last approved fingerprint looks
like an excellent thing to compare against, and reading it would save a
recomputation. It is a far more attractive substitute than an evidence file ever
was. But the day a gate reads the register, the register stops being independent
evidence of what happened and becomes part of the machine it exists to be
evidence about — and an auditor who asks "what proves this?" is handed something
that helped decide the answer.

So: on the data-flow diagram, the register is a **terminal output of `Publish`**
with no return edge. If a change puts an arrow back from it into anything that
gates, that change is wrong regardless of how well it is written.

### Which register a publish continues

Each publish appends to the copy an earlier run kept as an artifact.
`scripts/approval/Resolve-PreviousRegister.ps1` finds that run in the deployment
history of the production environment. It takes the newest run of this pipeline on
`main` that deployed there and kept a register, whether or not its publish
succeeded. The reasons are in
[decision record 0010](decisions/0010-the-register-is-continued-from-the-deployment-history.md).

The search runs after the upload, so it can fail a run but never withhold a publish.

| What it finds | What happens |
|---|---|
| A register that mentions every run Azure DevOps lists | The record continues it. |
| No earlier publish | The record opens the chain, as `genesis`. The run ends as *succeeded with issues*. **Check that this really is the first publish.** If it is not, the earlier register has been lost. |
| A register that says nothing about some run, or none at all although something was published | The record is written and names those runs in `chain.missing_runs`. The run ends as *succeeded with issues*, with an error on it. Later publishes do not report the same run again. |
| Azure DevOps cannot be asked, or the register does not arrive whole | Nothing is recorded and no register is kept. The run fails. |

In the last case, **re-run the failed job**. It publishes the same content again and
records it. Do that before the next merge is published. After that, this run is
older than what is live and is refused, and the register names it as missing
instead. If it keeps failing because the earlier run's register cannot be
downloaded any more, delete that run. The next publish then continues the register
before it, and names the deleted run as missing.

In the case before it, look for the named run's own record: first in that run's
`publication-register-…` artifact, then in the evidence library. Two publishes that
overlapped are one cause. Both continued the same register, and only one of the two
could be continued after that.

---

## 4. The two retention horizons

### Short: the run keeps its own artifacts

`azure-pipelines/templates/retain-run.yml` places a retention lease on the run,
defaulting to 180 days (`evidenceLeaseDays`). It runs at the end of the `Validate`
job — after the evidence artifacts are published, since a lease on a run with
nothing attached protects nothing — and again at the end of `Publish`, where it runs
after a failure too. A publish can fail with its content live, and the run is what
tells the next one so.

This exists because the approval granted on a pull request now travels to the
`main` build as an artifact. A pull request open across a quarter close would
otherwise find its own evidence expired, and promotion would fail closed: safe,
and an operational failure with no warning.

A lease failure **warns** rather than fails. The lease protects a hand-off, not
the audit record; if the call is refused the artifacts still exist for the
project default, and failing the build would block a change for a durability
improvement that has not yet been needed. Pass `failOnError: true` to reverse
that.

### Long: the register, copied somewhere it will survive

The register is published as the `publication-register-<stage attempt>-<job attempt>`
pipeline artifact — which
inherits pipeline retention and is therefore a fallback, not the answer — and
then copied to the library configured under `publishing.evidence_archive`.

`register_cli preflight --probe` runs **before** the upload, because that is the
only moment at which withholding a publish is coherent. With
`requireEvidenceArchive` set to `true`, an unusable archive stops the publish
before anything goes out. Afterwards the archive copy is attempted, reported, and
never allowed to withhold anything, because by then there is nothing left to
withhold.

---

## 5. What a human has to do first

None of the following can be done from this repository, and until they are done
the pipeline reports each one as unconfigured on every run rather than passing
quietly.

These items also appear, in dependency order and alongside every other portal
step this system needs, in [`setup_checklist.md`](setup_checklist.md). Use that
if you are standing the whole system up; use this if evidence retention is the
only part you own.

### Azure DevOps

- [ ] **Allow the build identity to manage retention leases.**
      Project Settings → Pipelines → Settings, and confirm the build service
      identity may set leases on this pipeline. Without it the lease step logs a
      warning on every run and the pull-request-to-`main` hand-off keeps the
      project default. *Verify:* the `Retain this run's evidence` step reports a
      `validUntil` date rather than a warning.
- [ ] **Set a project artifact retention floor** that is at least as long as
      `evidenceLeaseDays`, or accept that the lease is doing all the work.
      This is a policy decision, not a code one.

### Microsoft Purview (records management)

- [ ] **Create and publish a retention label** — suggested name
      `EA Governance Evidence - 7 Years`, retention period seven years,
      retain-then-delete, **and mark it as a record** so the label cannot be
      removed or shortened by the identity that writes the files.
      **Seven years is a starting point for a conversation with the organization
      records management, not a decision this repository can make.**
- [ ] **Decide the retention trigger** — from creation date is the right one
      here, since each record is immutable and never modified.

### SharePoint / Microsoft 365

- [ ] **Create a document library for evidence**, separate from the library
      governance content publishes to. Suggested: a site
      `.../sites/architecture-governance-evidence`, library
      `Governance Evidence`. It must be separate so it can carry the retention
      label and a read-only audience without either applying to published
      content.
- [ ] **Apply the retention label to that library** as its default.
- [ ] **Grant the publishing app write access to it.** The existing Entra app can
      be used; it needs a site-scoped `Sites.Selected` `write` grant on the new
      site.
- [ ] *(Optional, stronger)* **Register a second Entra app with write access to
      the evidence library only**, and name its secret's environment variable in
      `publishing.evidence_archive.credential_env_var`. This gives the property
      that the identity which publishes content cannot alter the record of having
      published it. It costs a second credential rotation path, so it is offered
      rather than assumed.
- [ ] **Grant internal audit read access** to the library. Evidence nobody can
      find is not retained evidence.

### In this repository, once the above exists

- [ ] Fill in `publishing.evidence_archive` in
      `config/publish.config.json`: `tenant_id`, `client_id`,
      `site_url`, `document_library`. Confirm `retention_label` and
      `retention_years` match what was actually published in Purview — those
      fields **record** the intent and apply nothing, so a mismatch between them
      and Purview is a discrepancy worth seeing.
- [ ] Verify reachability before relying on it:

      python -m docs_studio_publish.register_cli preflight --config config/publish.config.json --probe --json

- [ ] Set `requireEvidenceArchive: "true"` in
      `azure-pipelines/governance-approval.yml` once the archive is live and
      the organization has decided that publishing without durable evidence is itself a
      control failure.

---

## 6. Commands

Everything below is for operators and for verifying the mechanism. An auditor
needs none of it.

```powershell
# Is the durable archive configured, and can this identity reach it?
python -m docs_studio_publish.register_cli preflight `
  --config config/publish.config.json --probe --json

# Recompute every digest and every link across the whole register.
python -m docs_studio_publish.register_cli verify `
  --register-dir artifacts/publication_register --json

# The published population of adopted standards as of a date.
python -m docs_studio_publish.register_cli population `
  --register-dir artifacts/publication_register `
  --as-of 2026-06-30 --output population_2026-06-30.csv --json

# Copy the register to the durable evidence archive.
python -m docs_studio_publish.register_cli archive `
  --register-dir artifacts/publication_register `
  --config config/publish.config.json --json
```

`record` is deliberately not listed as an operator command. It is run by the
pipeline, against evidence produced by a publish that just happened, and running
it by hand would produce a record describing a publish that did not occur.

The same goes for `deployment-history`, `held-register` and `seed`, which find the
register an earlier run kept and continue it.

Exit codes match the other CLIs in this package: `0` succeeded, `1` refused —
nothing was published, or the gate would not permit it — and `2` the inputs or
configuration were unusable.

`verify` lists missing runs under `gaps` and still exits `0`. A gap is not evidence
that anything was altered, and the run that found it has already reported it.

---

## 7. Where a date-bounded question is answered

| Question | Where the answer is |
|---|---|
| What standards were asserted as controls on 30 June? | `population/` file named on the last index row on or before that date |
| Who approved the publication in force on 30 June? | `approval.approver` on that record; confirm against Azure DevOps by approval id |
| Has this record been altered? | Recompute `record_sha256`; check `chain.previous_record_sha256` against the record before it |
| Why is there no publication in July? | `attempts/`, and the second table in `index.html` |
| Is the register complete? | *Runs with no record* in `index.html`; `chain.missing_runs` on a record; the production environment's deployment history in Azure DevOps |
| Did this standard's text change between two publishes? | Compare `control_text_sha256` for that standard in the two population files |
| What is the register's own retention? | `publishing.evidence_archive.retention_label` in the build config, and the label actually applied in Purview — check both |
