# 9. The publishing build confirms approvals with Azure DevOps itself

Date: 2026-12-16

## Status

Accepted.

## Context

A change is approved on its pull request and published from `main`, in another run.
What crosses between them is an evidence file, which the pull request's run
publishes as an artifact. The publishing build checked that file's pull request,
head commit and fingerprint, and published.

The file was trusted because only the run it belongs to can write an artifact. But
a pull request can change the pipeline file it runs, so whoever opens it decides
what that run writes. A hand-written file saying "no approval was needed", and one
with an invented approval id and approver, both passed.

There was a second way through that needed no forgery. A change that reached `main`
without an approval was refused, but stayed on `main`. The next pull request that
changed nothing attested exactly that, for a fingerprint that included the refused
change, and published it.

## Decision

**Nothing in the evidence file is the reason a publish is allowed.** A build of
`main` gets two answers from Azure DevOps.

- **Is an approval needed?** It finds the commit that was last deployed to the
  production environment, builds it as the baseline, and runs the same detection a
  pull request does. A pull request no longer attests that it needs no approval.
- **Which run was approved, and by whom?** It finds the newest clean run of the
  pull request that deployed to the approval environment, reads that run's approval
  back from the approvals API, and downloads the evidence from that run only. The
  gate compares the two and refuses on any difference.

The evidence still carries what Azure DevOps does not record, which is the content
the approval was for.

`evaluate_promotion` takes both answers as arguments. The first has no default, so
a caller cannot get the permissive answer by leaving it out.

## Alternatives

- **Compare with the previous commit on `main`.** Cheaper to find, and it leaves
  the second way through open. It is also wrong for a rebase merge, where the
  previous commit is part of the same pull request.
- **Compare with the fingerprint artifact of the last publish.** It saves a build,
  but artifacts expire, and a fingerprint from an older release of this toolchain
  cannot be compared with a new one.
- **Read the last fingerprint from the publication register.** The register is a
  record and never an input to a control ([ADR 0005](0005-evidence-retention-and-the-publication-register.md)).
- **Sign the evidence.** The signing key would have to be reachable from a pull
  request's run, which is the run that cannot be trusted.

## Consequences

- A build of `main` builds the content twice, as a pull request already did.
- While an approved change is still publishing, or after its publish failed, the
  next merge is refused until the first has been published.
- The build service identity needs the Reader role on both environments.
- Both answers are true of a moment, so the build checks again just before the
  upload. An unchanged publish stops if anything has been published since. An
  approved one stops if something newer has, so an old approval cannot put old
  content back. Going back is a revert through a pull request.
- Two setup steps carry the rest, and nothing here can tell whether they were done.
  The Required template check makes a deployment mean that the run extended this
  template. A required review of the pipeline file covers what that check does not:
  a file that extends the template but swaps the toolchain or sets a variable the
  steps inherit.
- The agent obeys commands it finds in a step's output, and these steps print text
  from the governance repository. Each step therefore declares the variables it may
  set, so a commit message or a file name cannot change the answer. For the same
  reason no Python command starts in that repository's folder, where a file could
  stand in for one of this toolchain's modules.
- The scripts that make these calls are tested by running them in Windows
  PowerShell against a local stand-in for the API. The first real run still has to
  confirm the shapes of the responses. Every one of them fails closed.
