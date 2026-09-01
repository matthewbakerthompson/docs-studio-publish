# 0002 — Pin Python dependencies with hashes, using pip alone

Accepted 2026-08-31.

## Context

This repository is moving from one developer's laptop to a company-owned Azure
Repos project, and dependency management was the weakest part of its
reproducibility story. `pyproject.toml` floated `PyYAML`, `python-docx` and
`reportlab` entirely and bounded only `requests`. There was no lockfile of any
kind. The pipeline installed `pytest` unpinned, which made the test runner the
one tool that could behave differently between two runs of the same commit. Two
dependencies were used and undeclared. And an agent investigating WeasyPrint had
upgraded `fonttools` and `tinycss2` transitively and left WeasyPrint installed,
so the environment that produced the PDF baselines on disk could not be
reconstructed from anything in the repository.

Two different questions were being answered by one file, badly. "What is this
code compatible with" and "what does a reproducible build install" are not the
same question, and a single list of loose ranges answers neither.

The audit also found the interpreter itself: development was happening in a
shared global `site-packages` holding 334 distributions from unrelated projects.
No pinning scheme survives that, because nothing installed is ever missing.

## Decision

**`pyproject.toml` declares bounded ranges. Hash-pinned lock files under
`requirements/` declare exact versions. CI installs the lock files.**

Three lock files, because three different things install:

| File | Pins | Installed by |
|---|---|---|
| `requirements/build.txt` | pip, setuptools, wheel and what they require | every stage, first |
| `requirements/runtime.txt` | what a publish run needs, and no more | `GovernanceApproval`, `Publish` |
| `requirements/dev.txt` | the above plus document build, test and verification tooling | `Validate`, developers |

### What each stage installs, and why it is not the same

The split above is a least-privilege boundary, not a size optimisation. Working
out what each stage genuinely needs gave three different answers.

`Validate` builds documents, runs the whole test suite, and exercises every
publish target in dry run. It needs everything, so it installs `dev.txt`.

`Publish` holds the SharePoint credential and pushes to the production tenant. It
runs `evaluate-promotion`, `validate`, and `publish --target sharepoint`. That
path needs `requests` for the Graph transport, `PyYAML` because
`docs_studio_publish.targets` imports the Backstage target eagerly at registry
construction whichever target is selected, and `cryptography` if the tenant is
configured for certificate authentication rather than a client secret. It never
builds a document. `python-docx` and `reportlab` therefore moved into a
`build-docs` extra, which takes `lxml` and `Pillow` out of the stage that
authenticates to production — the two largest native-code surfaces in the set,
present only to support exporters that stage cannot reach. A stage's dependency
list is part of its attack surface, and this one was carrying an XML parser and
an image library for no capability it has.

`GovernanceApproval` needs no third-party package at all. `approval_cli` and
`ado_approval_cli` reach only `approval.py`, `ado_approval.py`, `identity.py` and
`errors.py`, all of which are standard library only; the Azure DevOps REST calls
in that stage are made by PowerShell, not by Python. It installs `runtime.txt`
anyway, which is two packages more than it needs. That is a deliberate trade: an
install of `build.txt` plus `pip install -e . --no-deps` would be smaller, but it
would leave the project's own declared requirements unmet, so `pip check` could
no longer run there and the stage would lose the guard that catches drift between
`pyproject.toml` and the locks. Two packages is a fair price for keeping every
stage identical and every stage checked.

Every stage runs the same three lines:

```powershell
python -m pip install --require-hashes -r requirements/build.txt
python -m pip install --require-hashes -r requirements/<runtime|dev>.txt
python -m pip install --no-deps --no-build-isolation -e .
python -m pip check
```

`build.txt` is first because it decides how the other two behave. Pinning pip is
not pedantry: the resolver is part of what makes an install reproducible, and the
line it replaces was `pip install --upgrade pip`, which takes whatever shipped
that week. Pinning setuptools is what makes `--no-build-isolation` possible, and
that flag closes the last unhashed network fetch in the install — the isolated
build environment pip otherwise populates by downloading a build backend that no
lock file names.

`--no-deps` on the project itself is there so no resolver runs after the lock has
been applied. `pip check` then verifies that what the lock installed actually
satisfies what `pyproject.toml` declares, which is what stops the two from
drifting: adding a dependency without regenerating the locks fails the build at
the install step instead of as an `ImportError` four steps later.

**The mechanism is pip and nothing else.** `scripts/tools/lock_dependencies.py`
runs `pip install --dry-run --report`, which is pip's own resolver writing its
resolution as JSON, then reads the hashes from the package index — every artefact
of each resolved version, not only the wheel this machine would have downloaded,
so a lock compiled on Windows and Python 3.12 installs on an agent running 3.11.

Regenerating holds versions that are already pinned unless `--upgrade` is passed,
and on a first generation holds the versions installed in the environment whose
output was reviewed. A lock file regenerated for an unrelated reason must not
quietly move the `reportlab` that produced the PDFs currently on disk.

## Alternatives

**`pip-tools`.** The obvious choice, and the first one implemented. It reaches
into pip's internals to do its job, and the version installable here
(`7.5.1`) crashes on this pip with `InstallRequirement object has no attribute
use_pep517` before resolving anything. That is not bad luck, it is the standing
cost of the design: pip-tools has to be version-matched to pip, and this team is
not going to enjoy debugging that pairing on an agent image that rotates.

**`uv`.** Fast, correct, and genuinely pleasant. Rejected on workflow cost rather
than merit. It is a second package manager to install on every laptop and every
build agent, its lock format is readable only by itself, and it is moving quickly
enough that pinning *it* becomes another version to manage. The team maintaining
this repository are architects, not Python specialists; "the thing you already
have, with two extra flags" is worth a great deal here, and the resolver in the
box is good enough for eight direct dependencies.

**A hand-maintained hash-pinned requirements file.** No new tool, and no chance
anyone keeps the transitive closure correct by hand. Hashes computed by a person
are hashes nobody recomputes.

**Pinning in `pyproject.toml` directly.** Would make the package unusable
alongside anything else and would put build reproducibility and library
compatibility in the same list again, which is the problem being solved.

## Holding versions still, except where there is a reason not to

Pinning creates an obligation: pinned versions age, and an old pin with a CVE
against it is worse than a floating one because it is durable. The two pressures
pull opposite ways — holding versions is what keeps today's PDF baselines
reproducible, and moving them is what keeps the set patched — so the resolution
is that only a security finding may move a version.

`lock_dependencies.py --advisories` checks every pinned version against the
advisory data the package index carries, which is the OSV corpus `pip-audit`
queries. It reaches it over the same index API the hashes come from, so the check
adds no tool to anyone's workflow and no dependency to this project.
`--security-upgrades` then recompiles with only the affected pins released and
re-runs the check afterwards, so the resulting diff contains the packages that
had a reason to move and nothing else.

The first run of it was more interesting than expected. Nine of the twenty-five
pinned packages had advisories, not the one this work set out to fix, and three
of the findings were caused by upper bounds in this file rather than by upstream:
`cryptography<47` was holding out the releases that fix CVE-2026-69247 through
CVE-2026-69249. An upper bound that forbids the patched version is worse than no
bound at all, because it converts a routine upgrade into a change nobody can make
without editing a constraint they may not think to look at. The bound was raised
to `<51`. The findings against `pip` and `setuptools` were held back for longer,
on the argument that the software that installs software cannot be verified from
a developer machine. That argument was answered rather than overruled — see the
next section — and both have now moved: `pip` to 26.2.1 and `setuptools` to
83.0.0, the first pair that leaves no advisory outstanding against any of the
twenty-four pinned versions. The note that recorded the hold understated it,
which is its own argument for not holding: `pip` 25.3 carried six advisories
rather than one, and the bump that note proposed would have left CVE-2026-13346
open. Crossing `setuptools` 81, which removed `setup.py install` and
`easy_install`, cost nothing here because the project is built declaratively
through `setuptools.build_meta`.

## Verifying a bump against the versions it actually pins

A lock bump is the one change a developer machine cannot verify. The machine is
still running the versions the lock no longer names, so `python scripts/verify.py`
goes green against the *old* set and says nothing whatever about the new one.
That gap is not theoretical: the security bump that took `cryptography` across
four majors to 50.0.1 was compiled, reviewed and reported as passing the whole
suite without a single line of any upgraded release having executed.

`scripts/tools/verify_locked_environment.py` closes it in one invocation. It
builds a throwaway virtual environment outside the tree, installs `build.txt`
and then `dev.txt` with `--require-hashes` and the project with
`--no-deps --no-build-isolation` — the same three lines every stage runs, in the
same order — and then runs the whole verification cycle through the new
interpreter. It probes before and after and prints the two side by side, because
the number that matters after a `pytest` upgrade is not whether the suite was
green but whether it collected the same tests as it did yesterday.

The probe does the things the suite deliberately fakes. Publish tests run against
an injected transport so they need no network, which is right, and which means a
green suite is not evidence that a new `cryptography` can still sign. So the probe
generates a real RSA key, signs a real client assertion through
`docs_studio_publish.credentials`, and verifies the signature against the
certificate's public key under both RS256 and PS256. It is also what exercises
`pip` and `setuptools`, which nothing else here does, and is why the bump above
could finally be taken.

It earned its place on the first run. `pypdf` 6.9 → 6.16 changed the heuristic
deciding when the gap between two glyphs is a space, and the `letter-spacing` on
the CONFIDENTIAL footer in `export.css` crossed the new threshold: three of the
four published PDFs began extracting it as `CO N F I D E N T I A L`. Not one byte
of any document changed. The quality gate was asserting on the extractor's
spacing heuristic rather than on the document, so `contains_marker` in
`check_pdf_quality.py` now matches whitespace-insensitively — the invariant
`words_sha256` already applied to comparison, applied to presence — and there are
tests over that matching, where before there were none.

## The boundary with governance

These two things look similar and must not be confused:

* **The export toolchain declaration**
  (`docs/single_source/export_templates/export_toolchain.v1.json`) pins Pandoc
  and `pagedjs-cli`. It is covered by `presentation_sha256`, so a bump moves the
  publication fingerprint and **requires governance approval**. That is correct:
  those versions decide what a published document looks like.
* **Python dependency pinning** governs how the build is assembled, not what it
  produces. Neither `pyproject.toml` nor anything under `requirements/` is in
  `DEFAULT_PRESENTATION_PATHS`, so bumping `requests` for a security advisory
  **requires no governance approval** and cannot be mistaken for a change to
  published content.

This is why the Python pins are not in the toolchain declaration, and must not
be moved there. That file is deliberately narrow — its loader rejects any key it
does not recognise, and
`scripts/testing/approval/test_export_toolchain_pin.py` asserts as much. Widening
it would mean routine dependency maintenance demanding an approval cycle, which
is the reliable way to teach approvers to click through.

`test_the_pipeline_and_the_schema_are_not_covered` already states this boundary
as a test for the pipeline and the schema. The lock files sit on the same side of
it.

## The `pandoc-pdf` extra is removed

ADR 0001 retained WeasyPrint as an option and kept the extra that installs it.
That is withdrawn, on evidence collected while pinning:

* The extra could never make the feature work. WeasyPrint links against GTK's
  `libgobject-2.0-0`, which pip cannot supply on any platform. On Windows the
  wheel installs and the import fails; on Linux it works only where GTK was
  already installed out of band. An extra that installs half a feature is a trap.
* Installing it did active harm here. It put a `weasyprint` executable on PATH,
  and `resolve_pdf_engine()` searched `HTML_PDF_ENGINES` in order — so the moment
  `pagedjs-cli` was missing, the build selected WeasyPrint and reported a native
  library error instead of a clean "no PDF engine installed". Removing the extra
  only closed one end of that: it stopped this project installing the trap, and
  left it armed on any machine where WeasyPrint arrived some other way — which is
  exactly the state this laptop is in. So WeasyPrint has also been taken out of
  `HTML_PDF_ENGINES` and moved to a new `OPT_IN_PDF_ENGINES`, which nothing
  searches. The rule the change encodes is that an engine chosen automatically
  must be one that resolving on PATH proves is usable; WeasyPrint is not, and
  `prince` is. It stays reachable through `DOCS_STUDIO_PDF_ENGINE=weasyprint`,
  because an explicit request that fails still names what the operator asked for.
* It dragged `fonttools` from 4.55.3 to 4.63.0 and `tinycss2` from 1.4.0 to
  1.5.1 in an environment where nothing else declared either.

WeasyPrint remains a defensible engine on a Linux agent, and ADR 0001's reasoning
about it stands. It is simply not something this project should offer to install
for you.

## Consequences

The undeclared dependencies are declared. `pypdf` is now in the `dev` extra
rather than nowhere: `scripts/verify.py` imports `check_pdf_quality`, which reads
published PDFs with it, so it is on the path that decides whether a branded
export actually rendered.

`requires-python` moves from `>=3.10` to `>=3.11`. The lock files are compiled
for one interpreter and CI runs one interpreter; claiming support for a version
that is never locked, never installed and never tested is a reproducibility claim
this project cannot back, and the failure it produces — a hash-checked install
missing a marker-conditional package — reads as a broken lockfile rather than as
an unsupported Python.

The `pandoc-pdf` extra is gone, so `pyproject.toml` no longer offers an engine
the project has decided against.

Bumping a dependency is now two steps rather than one: edit the range, run
`scripts/tools/lock_dependencies.py --compile`. That is the cost, and it is paid
only by whoever bumps. Everyone else, and every pipeline stage, runs plain `pip
install -r`.

Nothing in this record changes a published byte. It changes only the confidence
that the next build produces the same ones.
