# 0005 — Answer evidence retention twice, and keep a publication register

Accepted 2026-08-31.

## Context

An audit raised two findings against this repository, and they are the same
finding at two time scales.

Approval evidence, quality reports and publish evidence are published as Azure
DevOps pipeline artifacts. They inherit the project's default retention, which is
typically thirty days. Records-retention expectations at a card-services company
are measured in years. An auditor sampling a change from ten months ago finds the
pipeline run and nothing attached to it.

The pull-request-to-`main` rebuild surfaced a nearer problem. The approval
granted on a pull request now travels to the publishing build as an artifact, so
if that artifact expires before the pull request merges, promotion fails closed.
Safe, and still an operational failure with no mitigation and no warning.

The second finding is about a question rather than a file. An auditor's first
question is not "who approved this change"; it is *"give me the population of
published standards as of 30 June, and prove that was the population."* Today
that is answerable only by reconstruction — git history plus surviving pipeline
artifacts plus a rebuild — performed under time pressure by someone who may not
be the person who built any of it.

## Decision

**Two horizons, answered separately, because they fail differently.**

### Short horizon: an Azure DevOps retention lease

`azure-pipelines/templates/retain-run.yml` places a retention lease on the run
through the Retention Leases API, using the job's own OAuth token. Default 180
days, taken after the evidence artifacts have been published.

Chosen over the alternatives because the problem is a hand-off between two runs
of one pipeline, and a lease is the only option that solves exactly that without
introducing a second place the evidence lives. Copying evidence to durable
storage would also work, but the publishing build would then have to *read* it
back, which would make a mutable external store an input to the promotion path.
An artifact on a completed run can only have been written by that run; a blob in
a container can be written by anyone with the key. That distinction is the whole
reason the evidence is an artifact and not a file in the repository, and a
short-horizon convenience is not worth giving it up.

The lease is explicitly **not** the records answer. It lives inside Azure DevOps,
so it dies with the project, the organization, or a retention policy change made
by somebody who has never read this file. It is configured in months rather than
years so that nobody mistakes it for one.

### Long horizon: a publication register, archived to a records library

`docs_studio_publish/register.py` writes one immutable record per production
publish: the publication fingerprint the build recomputed, the approval that
authorized it, the commit and run that performed it, the adoption position, and
the full population of adopted standards. Records are chained by digest.
`azure-pipelines/templates/record-publication.yml` writes one after every publish
and copies the whole register to a SharePoint library configured under
`publishing.evidence_archive`.

Four destinations were weighed.

**A SharePoint library with a Microsoft Purview retention label** — chosen.
The organization is an M365 shop, this content already publishes to SharePoint, and the
transport already exists in `docs_studio_publish/sharepoint.py`. Decisively, a
published retention label cannot be shortened or removed by the identity that
wrote the file, which gives the property that matters — the publisher cannot
erase the record of having published — without new infrastructure. It is also
where a records manager already looks, which is not a small thing: evidence in a
location nobody thinks to search is not retained evidence.

**Azure Blob Storage with an immutability policy** — rejected, on balance, and
it is the strongest technical option. A legal-hold or time-based immutability
policy on a container is enforced by the storage service itself and cannot be
undone by anyone, which is stronger than a retention label. It was rejected
because it requires a subscription, a storage account, a lifecycle policy, a
second identity and a second credential rotation path, none of which the organization
has today for this system — and because the register would then be in a place no
auditor has ever been given access to. The mechanism is deliberately not coupled
to SharePoint: `evidence_archive` is its own config section with its own
transport, so moving to Blob later is a new archive backend and not a redesign.

**The GRC system — AuditBoard** — rejected, and this is the interesting one.
AuditBoard is where the adopted standards already land as control rows, so it is
superficially the natural home for the evidence about them. It is the wrong home
for precisely that reason. Evidence about changes to a control, held inside the
system that holds the control, is attested by the same administrators and
protected by the same permissions; an auditor testing whether control records
were changed without approval would be handed the change evidence by the system
under test. That is a circularity a competent auditor will object to, and the
objection is correct. AuditBoard remains the destination for the controls
themselves. The register points *at* it, and is not kept *in* it.

**A git tag or a register file committed on publish** — rejected as the primary
mechanism. Both put the record of a publish under the control of anyone with
push access, which is a wider set than the set that can publish, and a tag can be
moved. The chain digest gives the register the tamper-evidence a tag was supposed
to provide, without the write-access problem.

## Whether a retention failure blocks a publish

It blocks it **before** the upload and never after, and the switch defaults off.

The reasoning turns on there being two different moments, not one.

*Before the upload*, refusing is coherent. Nothing has gone out; the change is
merely late; the cost is a delayed publish and a clear error. That is where
`register_cli preflight` runs, and where `requireEvidenceArchive` bites.

*After the upload*, refusing is incoherent. The bytes are in SharePoint. Failing
the run does not unpublish them; it produces the worst of the three possible
outcomes — content published, no durable record that it was, and a red build
implying neither happened. So the steps after the publish record loudly and never
withhold.

The default is `false`, and that is an honest default rather than a lax one.
Until the library exists, requiring it would block every publish on a control
that has not been set up — the failure mode this repository is supposed to avoid,
where a control appears live because a config file says so. There is also a real
argument the other way that the organization may accept: if publishing without durable
evidence is itself the control failure, then an M365 outage *should* stop
governance publishing, exactly as a broken approval gate does. That is a records
policy decision, not this repository's, so the mechanism is built, the switch is
one variable, and the recommendation is to turn it on once the archive is live.

## Consequences

Answering "what was published on 30 June" becomes opening `index.csv`, finding
the last row on or before that date, and opening the population file it names.
No build, no rebuild, no code from this repository.

A publish that fails halfway now leaves an attempt record naming the reason, so a
date with no publication has an explanation beside it rather than a gap.

The register is one more thing that can be wrong, and it is deliberately kept
where being wrong is survivable: nothing in `approval.py` or `ado_approval.py`
imports it, no control reads it, and a broken register produces a red build and
never an unapproved publish. Guarded by
`scripts/testing/approval/test_publication_register.py`.

Two things do not exist until a human creates them: the SharePoint library with
its retention label, and the retention-lease permission on the build identity.
Both are listed in
[`../publication_register.md`](../publication_register.md#5-what-a-human-has-to-do-first),
and until they are done the pipeline says so on every run rather than passing
quietly.
