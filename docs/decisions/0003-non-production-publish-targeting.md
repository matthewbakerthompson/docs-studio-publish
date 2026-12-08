# 0003 — Redirect a publish with command-line flags, and force the run non-production

Accepted 2026-08-31.

## Context

`docs/single_source/doc_system_config.v1.json` is a tracked file, and it carries
`tenant_id`, `client_id`, and `site_url`. Pointing a publish at a scratch
SharePoint site therefore meant editing it, which in this repository means a
commit, a pull request, and — because the publishing configuration sits inside
the governed config — a governance approval, in order to run a test.

That is not a cost anybody pays twice. The observable consequence is that the
publishing path gets tested against production or not at all, which is the worse
of the two failure modes this repository is being hardened against.

`verify-tenant` already had `--site-url` for exactly this reason. `publish` and
`dry-run` had nothing.

Three mechanisms were available.

**Command-line flags.** Explicit, and every one of them appears in the build log
as part of the command. Weakness: three separate flags, and forgetting one on a
single invocation of several produces a half-redirected run.

**Environment variables.** They match how CI injects things and how
`credential_env_var` already works. Weakness: invisible in a command line, and
sticky in a shell — a variable set for one test is still set for the next
command.

**An untracked overlay file or profile.** A coherent set of values travels
together, and one flag selects it. Weakness: nobody sees it in review.

## Decision

**Command-line flags: `--site-url`, `--tenant-id`, `--client-id` on `dry-run`
and `publish`.** Implemented in `docs_studio_publish/targeting.py`.

Environment variables were rejected for a reason specific to this pipeline
rather than a stylistic one. The governed `Publish` stage of
`azure-pipelines/governance-approval.yml` already reads its tenant secret from a
variable group, and a variable group can be edited by anyone with project
permissions without producing a diff anyone reviews. An environment variable
that could redirect the destination would therefore be an unreviewed way to
change where approved governance content lands — the exact hazard the mechanism
is supposed to avoid creating. A flag can only appear in the pipeline YAML,
which is in the repository and goes through the same review as the content.

The overlay file was rejected because it is invisible in review *and* invisible
in the build log, which is the worst possible combination for a control whose
entire purpose is to be reconstructable after the fact.

The "forgot one of three flags" weakness is closed by construction rather than
by adding a file:

* Any override must include `--site-url`.
* That site must differ from the configured `site_url`.

So there is no reachable state in which the credential moved and the destination
did not. That specific shape — production site, unreviewed tenant or application
— is the one redirect that must be impossible, because it is not a scratch run
at all.

### Two properties that are not negotiable

**A production publish cannot silently use an override.**

1. Overrides are read only from `argv`. No environment variable, no file, and no
   config key can request one.
2. Supplying any override *forces* the effective environment to
   `non_production`, whatever the configuration says. The classification is not
   something an invocation can argue about.
3. The effective target is printed as a banner — on stdout in human mode, and on
   stderr plus an Azure DevOps `task.logissue` warning whenever a redirect is in
   effect, so it reaches the run summary and not only a log.
4. `environment` and `overridden_fields` are written into the `target` block of
   publish evidence, so a redirected run's evidence cannot be read later as the
   production publish of record.
5. The pipeline's publish step passes no override flags, and adding one is a
   reviewed change to a tracked file.

**An override cannot become a way around governance.**

The reasoning is set out in full in
[`../publish_targets.md`](../publish_targets.md#can-an-override-bypass-governance),
and the short form is: an override changes the destination and never the
content; the set of destinations it may reach is itself a tracked, reviewed
config value (`override_allowed_site_prefixes`); the credential's per-site
`Sites.Selected` grants bound it independently of anything in this repository;
and the CLI was never the governance boundary — the pipeline is, and it is
unchanged.

### Classification is explicit, and production can refuse

Two new keys on `publishing.sharepoint` and `publishing.sharepoint_site`:

* `environment` — `production` or `non_production`. Stated rather than inferred
  from whether `site_url` happens to be filled in. An absent value is read as
  `production`, because the safe reading of "nobody said" is the one that
  refuses to treat an unclassified target as scratch, and the banner says the
  target is unclassified so the ambiguity is visible rather than assumed away.
* `allow_target_override` — set it to `false` and the section refuses every
  command-line redirect.

`allow_target_override` defaults to **`true`**, and that is a deliberate choice
rather than an oversight. Defaulting to `false` would mean the only way to run a
scratch publish is to edit the tracked file, which is the cost this whole
mechanism exists to remove; the feature would ship switched off. The safety does
not come from redirection being hard. It comes from redirection being impossible
to do silently and impossible to aim at the production target. `false` is there
for an organization that decides a particular section must be unredirectable,
and unpinning it is then a reviewed change — which is the correct trade to make
deliberately, not the correct default.

## Consequences

A scratch publish is one flag, and it announces itself. The tracked config never
has to be edited to run one.

`content_sha256` for `sharepoint_site` moves when `--site-url` moves, because
page bodies contain links derived from the site path. That is a feature: a
scratch dry run cannot produce the approved production digest, so its plan can
never be mistaken for the approved artifact, and an approved fingerprint cannot
be spent on content rendered for a different site.

An operator who needs to redirect to a site outside
`override_allowed_site_prefixes` has to open a pull request to add it. That is
one governance act to establish a legal scratch destination, not one per test,
and it keeps "where may approved content be sent" a reviewed question.
