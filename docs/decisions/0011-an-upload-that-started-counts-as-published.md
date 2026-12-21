# 11. An upload that started counts as published

Date: 2026-12-16

## Status

Accepted. Replaces one part of
[ADR 0009](0009-the-publishing-build-confirms-approvals-itself.md): the last published
commit is no longer "the commit that was last deployed", meaning deployed with
success. It also ends a consequence that
[ADR 0010](0010-the-register-is-continued-from-the-deployment-history.md) accepted:
content whose record failed now does count as published.

## Context

A build of `main` asks Azure DevOps which commit was last published. It compares
itself with that commit to decide whether it needs an approval, and checks just before
the upload that nothing newer is live.

The answer was the newest deployment to the production environment that succeeded. But
the upload is one step of that deployment, and the steps that record, verify and
archive the publish follow it in the same job. When one of them failed, the deployment
failed, and its content was live all the same. The next check then compared with an
older commit:

- an older approved run that was waiting, or was run again, passed the check and could
  put older content back;
- the next merge that changed nothing was refused, because it differed from that older
  commit and had no approval of its own.

## Decision

**A commit counts as published once the last check before its upload has let it
through**, unless the agent then passed over the upload. The result of the upload, the
job or the deployment does not matter.

- The deployment history says which runs to look at: back to the newest one that
  succeeded, and any that overlapped it.
- Each run's timeline says whether and when the upload step ran. That includes the
  timelines that hold its earlier attempts, because re-running a stage moves the
  attempt before it out of the run's own timeline.
- The newest upload wins, and not the deployment that finished last. A run whose last
  steps hang can finish after a newer publish.

**The upload need not have succeeded.** It goes file by file and carries on after an
error, so a step that failed may have replaced some of what is live. An older run must
not go over it. It is also safe to compare with, because the gate let that commit
through.

**The check has to have succeeded, in the same job.** That the upload step has a start
time proves nothing. When Azure DevOps ends a job itself, because its agent was lost for
example, it writes one on every step the job had not reached. Counting those would make a
commit that never reached the gate the baseline, and the next pull request would carry it
out as "nothing changed".

**The step counts only in the stage that deployed, of a run of this pipeline on
`main`.** A deployment also fails when a check refuses it, so any run can leave a failed
one, and a pull request can name its steps anything. Azure DevOps starts no step of a
stage before the checks on its environment have passed, so a step that ran in that stage
came from this template.

**What cannot be known is not assumed.** A deleted run keeps its build record for a while
and loses its timeline. If its deployment had failed, nothing can say whether it
uploaded. Such a run is never a baseline, so the next publish needs an approval. It
still holds its place in the order, so nothing older goes out after it.

**Where two commits have no order, the run numbers do.** Git cannot order them when
`main` was rewritten, or when the commit went with a deleted run. A run is then refused
if the other one has the higher number. A new run always has the highest, so this never
blocks publishing for good.

**A run may publish its own commit again.** That is what re-running the job does after a
later step failed. An unchanged publish would otherwise find that the last published
commit is no longer the one it compared itself with, and stop.

**Publishes take turns.** The `Publish` stage sets `lockBehavior: sequential`, and Azure
DevOps makes a lock for a stage that does. A deployment can be read only once it has
finished, so two runs at once could each miss the other's upload. They would also both
continue the same register.

## Alternatives

- **Move the steps after the upload into a second job.** The deployment would then end
  with the upload, and a failure after it would not count against it. It leaves the
  cases where the deployment itself ends badly: an upload that broke off, a run that was
  cancelled, an agent that was lost. The second job would also need the evidence handed
  over as artifacts, published after the upload, and that can fail in the same way.
- **Count every deployment that failed.** One that the gate refused failed too. Its
  commit would become the baseline, and the next pull request would carry the refused
  change out as "nothing changed".
- **Let the run say that it uploaded, with a tag or an artifact.** It would have to be
  written after the upload, where it can fail, or before it, where it says too much.
- **Read it from the publication register.** The register is a record and never an input
  to a control ([ADR 0005](0005-evidence-retention-and-the-publication-register.md)).
- **Ask for an Exclusive Lock check on the production environment.** Somebody has to
  remember to add it, and its default drops the runs that are waiting unless the stage
  sets `lockBehavior`, which makes the lock on the stage anyway. The setup checklist
  keeps it as the fallback.

## Consequences

- After a publish that failed past that check, the next merge that changes nothing is
  published, and finishes what that run began. Its register record says
  `not_required`. The approval for the content is the one the failed run was published
  under, and the register leads there: it holds that run as a record, as an attempt, or
  under `missing_runs`.
- After a publish that stopped before its upload, nothing changes. The next merge is
  still refused until the first has been published.
- The retention lease is now taken on a publish that failed as well. Its timeline is what
  says that its content is live.
- The names of the stage and of the two steps are part of this decision. A release that
  renames one no longer recognizes the uploads of earlier ones. A test holds the names to
  the template.
- A failed run whose build record is gone as well cannot be told from a pull request's run
  that a check refused. Either leaves the next publish without a baseline until something
  approved goes out.
- The lock belongs to the stage's name, as Microsoft describes it. A pull request could
  add a stage of the same name to its pipeline file and hold publishing up while that
  runs. It can publish nothing that way, and the run can be cancelled.
- The check costs a few more API calls, usually two.
- The shape of a timeline, of one with an earlier attempt, of a job that was ended from
  outside, and of a deleted run was checked against public Azure DevOps projects.
  Deployment records cannot be read there. The first failed publish still has to confirm
  that a record's `stageName` is the stage's identifier or display name. If it is
  neither, a failed publish is passed over, as it was before. The lock has not been seen
  working either.
