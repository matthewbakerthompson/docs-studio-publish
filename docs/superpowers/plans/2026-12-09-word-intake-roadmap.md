# Word intake and review: plan roadmap

**Spec:** `docs/superpowers/specs/2026-12-08-word-intake-design.md` (approved 2026-12-09; revision 3, 2026-12-23, puts the intake pipeline on a schedule).

The spec covers five subsystems that can each ship and be tested on their own.
Each subsystem gets its own plan, written when the one before it is merged,
so that it names the interfaces that actually landed. The order follows the
spec's section 9.

| # | Plan | Delivers | Depends on | Status |
|---|---|---|---|---|
| 1 | [Approval model](2026-12-09-word-intake-1-approval-model.md) | Two fingerprints; sign-off kinds, `amends`, `governance-signoff/2`; `approval.require` by status and kind; `approval.requirements`; `signoff baseline` and the exemption; the `--adopt` check | Nothing | Built, merged in PR #10 |
| 2 | Word round trip | One-record Word export (stamp, Record details, Track Changes on, diagrams as pictures with source); the two submission templates; `intake convert`; reading comments and tracked changes into a review log; the clean copy and the comparison | 1 (fingerprints, for the report), and PR #7's list fix on `main` | To write |
| 3 | Intake pipeline | Graph client for the two lists and the library (fakeable); `intake run`, which takes the open requests in the Approvals list, with the steps copy, check, draw, log, prepare and land; `intake request`; `intake collect`; pull-request operations per host; `azure-pipelines/governance-intake.yml` (the early stop and the lock) and the governance repository's `pipelines/azure-pipelines.intake.yml` (the 15-minute schedule); the `intake` settings block | 1, 2 | To write |
| 4 | Approval-stage verification | GovernanceApproval checks sign-offs against the Approvals list and skips the person when they cover the change; Validate copes with an empty requester; Publish sets the row to Published or Adopted | 1, 3 | To write |
| 5 | SharePoint and Power Automate | Setup checklist for the lists, library, page and permissions; written specs for the seven flows, with exported solutions kept beside them; the operating guide and writer guide; the flow test script; one end-to-end run in a tenant | 3, 4 | To write |

## Before plan 2

PR #7 (`fix/markdown-lists-without-blankline`) merged into
`feature/location-neutral-config` *after* that branch had merged to `main`
through PR #6. Its two commits (`f555078`, `e9ba86c`) are therefore not on
`main`. Plan 2's Word copies and clean copies depend on that fix, so a pull
request bringing `232053c` to `main` comes first.

Done: `232053c` is on `main`.
