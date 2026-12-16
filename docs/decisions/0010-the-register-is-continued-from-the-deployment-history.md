# 10. The register is continued from the deployment history

Date: 2026-12-16

## Status

Accepted.

## Context

The publication register is a chain, and each publish appends to the copy an
earlier run kept as a pipeline artifact. The pipeline took that copy from the
newest finished run of `main`, failed runs included, because a run can publish and
then fail.

The newest run of `main` need not have published at all. One that failed in
`Validate` holds no register. The download task then matches nothing and succeeds,
and the next publish opened a new chain at record 1. `register_cli verify` accepted
it, because a chain cannot show that its own beginning is missing. A cancelled run
was skipped for a different reason, and took its record with it.

## Decision

**Azure DevOps says where the register is and what it has to mention.** Both answers
come from the deployment history of the production environment, which
[ADR 0009](0009-the-publishing-build-confirms-approvals-itself.md) already reads.

- **Where.** The newest run of this pipeline on `main` that deployed there and kept a
  register. Failed and cancelled deployments count, because the register is written
  after the upload. Each run's own build record has to confirm the pipeline and the
  branch, since a run can appear in the history without having passed a check.
- **What.** Every run in that history. One that published needs a record. One that
  failed needs a record or an attempt. The next record names any run the register
  says nothing about, and is not a `genesis` if one of them published.

**One register is continued, never two merged.** Runs that overlapped each wrote the
same place in the chain, and a register holding both never verifies again. The newer
one is continued, and the other run is named as missing.

**A missing run is reported and does not fail the deployment.** The run ends as
succeeded with issues, with an error on it, once for each missing run. A failed
deployment does not count as published, so failing it would leave an older commit as
the last published one. The release check reads that, and could then let older
content go out over newer. The first record of all is flagged the same way, because
nothing here can tell a first publish from a history Azure DevOps no longer has.

**When the register cannot be found or does not arrive whole, the run fails and
nothing is recorded.** It keeps no register either, because the next publish would
continue whatever it kept. Re-running the job records the publish. The register
lists its files with their digests in `manifest.json`, so that a download that broke
off can be told from a complete one.

## Alternatives

- **Tag the runs that keep a register, and filter the download on the tag.** A filter
  that finds nothing looks the same as a lookup that failed, so it cannot tell a
  first publish from a lost history. The tag is also written by the run itself.
- **Walk the runs of `main` until one has a register.** It finds the same register,
  and says nothing about what that register ought to mention.
- **Look before the upload, and withhold the publish when the register is missing.**
  That would make the register an input to the gate
  ([ADR 0005](0005-evidence-retention-and-the-publication-register.md)).

## Consequences

- The search needs nothing new in Azure DevOps. The build service identity already
  has the Reader role on the production environment.
- The check is as good as the deployment history. A pipeline or a production
  environment that is deleted and created again has none, and Microsoft does not
  document whether deployment records outlive the runs they name. A register lost
  that way starts again at record 1, and the flag on that run is the only sign. The
  evidence archive is the copy meant to last.
- A publish that is not recorded still fails its run, so until it is re-run, Azure
  DevOps does not count that content as published. The same was already true of any
  step that fails after the upload.
- If a run's register can never be downloaded again, no later publish can be recorded
  until that run is deleted.
- The steps are tested by running the template in Windows PowerShell against a local
  stand-in for the API, with the two artifact tasks emulated from their source. No
  live run has confirmed it yet.
