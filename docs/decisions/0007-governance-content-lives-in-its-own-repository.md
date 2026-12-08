# 0007 — Keep the governance content in its own repository, and read it through its manifest

Accepted 2026-12-02.

## Context

This repository started as the toolchain *and* a copy of the governance content:
the principles, standards and patterns, their catalogs, the chunks and fragments,
the templates, and the build config. The same content was also authored in
ArchitectureMethod, on two of its unmerged branches, and in a prototype
governance repository, `architecture-governance-method`. Each copy had something
the others lacked -- the key-control rename was only here; the patterns'
machine-readable checks only on ArchitectureMethod's October branch; PAT-013 to
PAT-019 only on its card-estate branch -- and nothing reconciled them.

The content also has more readers than this toolchain: `terrane-governance`
checks, indexes and draws it; terrane pins it and reads its index; the
`pattern-verify` runner reads the patterns' checks; intake and review read the
standards. Keeping the content inside any one of those tools makes every other
one depend on that tool's repository, and it mixes two change histories -- the
governance record's and the code's -- that an auditor and a reviewer each need
on their own.

## Decision

**The content lives in the governance repository; this repository holds no
content and reads it through that repository's `governance.yaml`.**

- The governance repository took in the fullest version of every record from all
  four places, merged three ways with no conflicts. The copy here was removed.
- `docs_studio_publish/governance_repo.py` finds the governance repository
  (`--governance-root`, `DOCS_STUDIO_GOVERNANCE_ROOT`, or the folder with
  `governance.yaml` above the config or working directory), and fills the build
  config's content globs, template engine roots, document variables and branded
  export templates from the manifest. Nothing in this repository assumes a
  layout. The manifest is the same file `terrane-governance` reads.
- The governance repository's `config/publish.config.json` holds publishing
  settings only.
- The build writes its outputs under the governance repository and records both
  commits, `source_commit` and `toolchain_commit`.
- The governance repository owns the pipeline run: its pull requests trigger it
  and its commit is what an approval binds to. Its pipeline file pins a release
  of this repository and extends `azure-pipelines/governance-approval.yml`; an
  Azure DevOps "Required template" check keeps the credentials reachable only
  through that template. The governance repository lists `pipelines/` as a
  governed folder, so a toolchain upgrade needs approval.
- Tests whose claims are about the shipped content run against a private copy of
  the real governance repository and skip, with instructions, when there is
  none. There is no bundled stand-in, for the reason this decision exists: a
  fixture that agreed with the corpus's numbers would be a second copy of them.

## Consequences

- The governance repository's history is the change history of the governance
  record, and this repository's is the history of the code.
- Content authors cannot edit the code that runs with the SharePoint and GRC
  credentials, and code changes cannot reach the content.
- Two releases have to be coordinated when the content format changes and the
  parser changes with it. During the content restructure the governance
  repository can pin this repository by commit rather than by tag to keep that
  cheap.
- The baseline and head of a pull request are built by the same toolchain
  release, so the fingerprint comparison isolates content changes; a release
  change is caught by the governed-path rule on `pipelines/` instead.
- Not yet decided, and not decided here: whether `terrane-governance` and this
  repository become one toolchain. Both read the same manifest today, and they
  differ in places (the lifecycle vocabulary, each other's parser).
