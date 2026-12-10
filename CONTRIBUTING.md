# Contributing

> **Where the content is.** Since 2026-12-02 the governance content lives in its own
> repository, `architecture-governance-method`, and this repository holds only the
> toolchain ([decision 0007](docs/decisions/0007-governance-content-lives-in-its-own-repository.md)).
> Content paths below -- `principles/`, `standards/`, `patterns/`, `chunks/`,
> `config/publish.config.json` and the rest -- are paths in that repository, and the
> commands run from its root with this toolchain installed.

## Setup

Three toolchains, all three required for a full build. Python produces the
content, Pandoc renders the branded documents, and Node renders the PDFs and the
diagrams. Skipping any of them still lets you work, but the build will tell you
it downgraded and `python scripts/verify.py` will not report a clean cycle.

### 1. Python

Python 3.11 or later. **Use a virtual environment**; the dependency set is
pinned exactly, and installing it into a shared interpreter alongside unrelated
projects is how the pins stop meaning anything.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --require-hashes -r requirements\build.txt
python -m pip install --require-hashes -r requirements\dev.txt
python -m pip install --no-deps --no-build-isolation -e .
```

Those are the same commands the pipeline runs, in the same order, which is the
point: a failure here is a failure there.

- `requirements\build.txt` pins pip, setuptools and wheel, so the last line
  builds the project without downloading an unpinned build backend.
- `requirements\dev.txt` pins everything the code imports plus the document
  exporters and the test tooling. `requirements\runtime.txt` is the shorter set a
  publish run needs and is what the `GovernanceApproval` and `Publish` stages
  install — no `python-docx`, no `reportlab`, and so no `lxml` and no `Pillow` in
  the stage that holds the tenant credential.
- `--require-hashes` means pip installs the exact bytes named in the lock file or
  fails. There is no third outcome.

Do not `pip install -e .` on its own. It works, and it resolves versions from
ranges, which is the behaviour the lock files exist to remove.

To add or bump a Python dependency, edit the range in `pyproject.toml`, then:

```powershell
python .\scripts\tools\lock_dependencies.py --compile
```

That regenerates all three lock files with pip's own resolver — no extra tool to
install — and holds every version that is already pinned, so an unrelated bump
does not ride along. Pass `--upgrade` when you actually want versions to move.
Commit the changed lock files with the `pyproject.toml` change; `pip check` in
the pipeline fails the build if the two disagree.

`python .\scripts\tools\lock_dependencies.py --audit` reports the dependency set
without changing anything: what the source tree imports, what is declared, what
is installed that nothing needs, and which distributions the build actually
loads. Run it when an environment starts behaving oddly.

For security bumps, check first and move only what has a reason to move:

```powershell
python .\scripts\tools\lock_dependencies.py --advisories
python .\scripts\tools\lock_dependencies.py --security-upgrades
```

`--advisories` reports every known advisory against the currently pinned versions
and exits non-zero if there are any. `--security-upgrades` recompiles with only
the affected pins released, prints what moved, and re-checks afterwards, so the
diff names the packages that moved and the advisory that moved them. Everything
else stays exactly where it is, which is what keeps the current PDF baselines
reproducible. `-P <name>` releases a single pin when you need one bumped for some
other reason.

### 2. Pandoc and the PDF engine

Both are pinned, and the pins live in one place:

```powershell
python -m docs_studio_publish.toolchain --verify --json
```

That prints what is declared in
`docs/single_source/export_templates/export_toolchain.v1.json` and what is
installed, and exits non-zero when they disagree. **Read the declaration for the
versions.** No version number appears in prose anywhere in this repository,
including here, because a number written into a document is a second thing that
can disagree with the pin — and that disagreement is the exact defect the
declaration was built to eliminate.

```powershell
choco install pandoc --version=<the declared version> -y --allow-downgrade
npm install -g pagedjs-cli@<the declared version>
```

`pagedjs-cli` is a Node program, so Node is a hard requirement for branded PDFs.
Its first run downloads about 150 MB of Chrome for Testing into
`~/.cache/puppeteer` and reuses it afterwards.

Bumping either version changes what every published document looks like, so it
moves the publication fingerprint and requires governance approval. Bumping a
Python dependency does not — see
`docs/decisions/0002-python-dependency-pinning.md` for why the two are kept
apart.

### 3. Diagram rendering

Node 20 or later. `package.json` declares `mermaid-cli` and `puppeteer`, and
`package-lock.json` pins the whole tree with an integrity hash per package:

```powershell
npm ci
```

Use `npm ci`, not `npm install`: `ci` installs exactly what the lock says, `install`
may rewrite it. The first run downloads about 150 MB of Chrome for Testing into
`~/.cache/puppeteer` and reuses it afterwards.

`pagedjs-cli` is deliberately not in `package.json`. Its version is governed and
lives only in the export toolchain declaration, so that no second file can
disagree with it; `scripts/testing/tooling/test_node_toolchain.py` fails if one
appears. `mermaid-cli` is on the other side of that line — its PNGs land in the
gitignored `artifacts/` directory, are referenced by no document and never enter
the published package, so bumping it needs no governance approval. See
`docs/decisions/0004-node-build-toolchain.md`.

The render step skips itself when nothing has changed, and the recorded
`mermaid-cli` version is part of what "changed" means, so bumping the pin
re-renders. Set `DOCS_STUDIO_MERMAID_ROOT` if you install the tooling elsewhere;
the repository's own `node_modules` is preferred over anything else on the
machine.

**What the rendered PNGs are for.** They are a local readability aid: a way to
open a diagram larger than a markdown preview shows it, and to confirm a change
to a mermaid fence still renders. The fence in the document is the source of
truth, Azure Repos renders mermaid natively, and no document links to a PNG. Do
not "fix" that by committing the images and adding image links — it would put a
second representation of every diagram beside the first, where the two can
disagree, and every reader would see a broken image until someone remembered to
commit a binary.

## Verifying your work

One command, one process, the whole cycle:

```powershell
python .\scripts\verify.py
```

It runs the mermaid parse check, the internal link check, the full pytest suite,
the diagram render, the `--with-pandoc` build, and PDF content extraction, then
prints a single report naming every phase and everything it skipped. The PDF
phase also checks that every table cell the printed page shows and every
code-block line of each document's HTML export is in its PDF, once, with each code line on its own, and that no
page is blank: at page breaks paged.js has dropped table rows and cut off, run
together and repeated code blocks.

Exit codes: `0` verified, `1` a phase failed, `2` the content quality gate, `3` a
branded export downgraded under `--strict-exports`, `4` a phase could not run,
`5` the PDF was not rendered by the engine this repository pins.

`4` and `5` are worth reading twice, because they are the two the build script
and this script number differently. The build exits `4` on pinned-engine drift;
`4` here already means "a phase could not run", so that finding is remapped to
`5` rather than either side being renumbered — the build's codes are a contract
the pipeline branches on. `BUILD_EXIT_CODES` in `scripts/verify.py` is the map.

Phases can be excluded (`--skip-build`, `--skip-diagrams`, `--skip-tests`,
`--only tests`) and the report says plainly which ones were, but the default is
the full cycle and that is what to run before opening a pull request. Do not
assemble your own verification out of several commands: every extra shell
invocation is a terminal window on someone's screen, and a partial check that
looks complete is worse than no check.

Run it again with `-v` when you want the evidence behind the phases that passed,
not only the failures.

## Branch Workflow

Create a feature branch for changes:

```powershell
git checkout -b feature/<short-description>
```

Keep generated artifacts out of commits unless a reviewer explicitly asks for
them. The `artifacts/` directory is ignored by default.

## Making Content Changes

Canonical source files live under:

```text
{principles,standards,patterns}/
```

Use existing domain folders and frontmatter patterns when adding principles,
standards, or patterns. Then run `python .\scripts\verify.py`.

If your pull request changes governed content under `Principles`, `Standards`,
or `Patterns`, expect the Azure DevOps governance approval pipeline to request a
management approval before merge. See `docs/teams_approval_workflow.md`.

## Making Pipeline Changes

Pipeline code lives mainly in:

- `scripts/build_single_source_doc_system.py`
- `scripts/template_engine.py`
- `docs_studio_publish/`

Then run `python .\scripts\verify.py`. The test suite is discovered from
`scripts/testing/`, so a new test file is picked up with no list to update.

## Making SharePoint Publish Changes

Do not add secrets to the repository. Live publish reads the client secret from
the environment variable named by config.

Before live publish changes are accepted, verify:

- dry-run works without credentials
- structured errors are returned for missing config or missing secret
- retry behavior is covered by tests
- evidence still includes package hash, target, per-file results, and errors

## Making Backstage Changes

Backstage assets live under:

```text
backstage/
```

Do not add a generated Backstage app runtime to this repository. Keep this folder
to portable catalog, entity, scaffolder, and TechDocs seed assets.

Files under `backstage/templates/*/skeleton/` may include Backstage template
expressions and are not expected to parse as final YAML until rendered.

## Pull Request Checklist

- [ ] Explain whether the change affects content, build, publish, Backstage, docs, or governance approval.
- [ ] Run `python .\scripts\verify.py` and include the report in the PR.
- [ ] If `pyproject.toml` changed, regenerate the lock files and commit them in the same change.
- [ ] Note whether the PR changes governed `Principles`, `Standards`, or `Patterns` content, or the export toolchain declaration, and therefore requires management approval.
- [ ] Keep secrets and generated artifacts out of the commit.
- [ ] Update documentation when workflows, commands, or folder responsibilities change.
