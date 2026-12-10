# Docs Studio Publish distribution: plan roadmap

**Spec:** `docs/superpowers/specs/2026-12-07-docs-studio-publish-distribution-design.md`

The design has six phases, and each one ships on its own. Each gets its own plan, written
when the plan before it has landed. Then each plan is built against code as it actually
stands, not against a guess about it.

| Plan | Scope (design section) | Repositories | Depends on | State |
|---|---|---|---|---|
| 0 | Land docs-studio-publish PR #4 and cut a toolchain release tag | docs-studio-publish | — | PR #4 merged 2026-12-08. No release tag yet: the governance pipelines pin `refs/tags/<RELEASE>`, which the organization fills in when it pins its first release. |
| 1 | Link templates, the platform profile, the no-hardcoded-locations test, the approval gate on either host (6.6, 6.8) | docs-studio-publish, architecture-governance-method | 0 | **Merged 2026-12-08**: toolchain #5 (into #4's branch) and #6 (to `main`), governance #2. The list fix that followed (#7) reached `main` through #11 on 2026-12-10. Plan: `2026-12-07-plan-1-location-neutral-config-and-gate.md` |
| 2 | Move the checker, templates and examples out of ArchitectureMethod, parameterised; the setup script for reviewer policies; ArchitectureMethod cleanup (6.5) | docs-studio-publish, ArchitectureMethod, architecture-governance-method (`platform.yaml` sections) | 1 | To write |
| 3 | Enterprise documents as governed records; documents for every kind; id-based names (6.2) | docs-studio-publish, architecture-governance-method | 1 | To write |
| 4 | The release: manifest, bundle, `Release` stage, `filesystem` store, tag, register entry (6.1) | docs-studio-publish, architecture-governance-method | 3 | To write |
| 5 | The agent pack, lock file, fetch, checker in the release, both CI flavours (6.4) | docs-studio-publish | 2, 4 | To write |
| 6 | SharePoint: tenant probes, full-text pages, page digest, provenance columns, provisioning, tombstones (6.3) | docs-studio-publish, architecture-governance-method | 3, 4 | To write |
| 7 | Consumers from the release: Backstage delivery and TechDocs, GRC from the release, the chosen store adapter (6.7) | docs-studio-publish | 4 | To write |

Plans 2 and 3 can run in parallel once plan 1 lands. So can plans 5, 6 and 7 once their
dependencies land.

## Carried forward from plan 1

Plan 1's reviews raised these items and judged them able to wait. Each later plan picks up
the ones in its area.

**Before or in plan 2** (the scan has to be reliable before tooling moves in):
- Make the location scan deny-by-default over tracked files. Exclude only `docs/`,
  `examples/`, `scripts/testing/`, `NOTICE.md` and `package-lock.json`. Assert that each
  scanned directory exists, so a move can't silently empty the scan.
- Add the patterns `git@github.com:` and `ssh.dev.azure.com`. Read files strictly as
  UTF-8 rather than with `errors="replace"`. Remove the dead `visualstudio` placeholder
  branch.
- Optionally, rename `docs_studio_publish/platform.py` to `platform_profile.py`, since its
  name shadows the standard library's `platform` (ruling R4 kept it).

**Before plans 3, 5 and 6** (when new code starts reading the link templates):
- A placeholder contract for each key in the `links` block, so a placeholder a consumer
  never supplies is refused at load, not at render.
- Refuse format specs and conversions such as `{path!r}`.
- Settle how `{ref}` and `{name}` are encoded.
- Make a `links` value that isn't a mapping raise `PublishConfigError`.
- Add a test that a bad block fails before any target runs.
- Consider putting the validated `LinkTemplates` on `PublishContext` instead of the raw
  mapping.

**Approval gate hardening** (any plan that touches it):
- On Azure Repos, accept only entries with `status == "completed"`, as GitHub already
  requires `merged_at`.
- On GitHub:
  - refuse, rather than skip, a matching entry whose `number` is unusable;
  - refuse duplicate entries for one pull request that carry different heads.
- Tests to add: bool and string numbers; a missing head; a null base or merge SHA; an
  uppercase merge commit as input; the exact message for a missing target branch.
- Tidy-ups:
  - move the duplicated commit validation into a `_wanted_commit()` helper;
  - make `_payload(None)` a static method;
  - fix the import order.
- When `pullRequestNumber` is empty on a pull-request build, fail in *Read the platform
  profile* with a clear message.
- In the Review Focus 1 test, make the regex that slices the else arm robust to a `}`
  inside that arm.

**Platform profile robustness:**
- Mixed-type YAML keys raise a `TypeError`; use `sorted(key=str)`.
- Catch `OSError` and `UnicodeDecodeError` when reading the file.
- Tests to add: a `pull-request-url` call that should fail exits 2; a placeholder in
  `repository.host` is refused; a project name with spaces is encoded.

**At the first live run on each host:**
- Save sanitized real responses as fixtures (spec 6.8 asks for "recorded responses").
- Confirm `targetRefName` (Azure Repos) and `merge_commit_sha` (GitHub).
- On GitHub, confirm `System.PullRequest.PullRequestNumber`, `SourceCommitId` and
  `Build.RequestedForEmail`, as the setup checklist's first-run list describes.

**Separate threat review (this problem predates plan 1):**
- A pull request controls its own Validate YAML, so it may be able to publish a forged
  "no approval required" attestation that `evaluate_promotion` accepts.
- If it can, a path-scoped required reviewer on `pipelines/` may close it.
