# 4. Pin the Node build toolchain in package.json, and keep the PDF engine out of it

Date: 2026-08-31

## Status

Accepted. Extends ADR 0001 (PDF export engine) and ADR 0002 (Python dependency
pinning) to the Node side of the build.

## Context

Two Node tools take part in this repository, and until now only one of them was
pinned anywhere.

`pagedjs-cli` is pinned in
`docs/single_source/export_templates/export_toolchain.v1.json`. That file is
covered by `presentation_sha256`, so moving the pin changes the publication
fingerprint and requires governance approval. The pipeline reads the version out
of the declaration at run time and installs it globally, and the Chrome for
Testing cache is keyed on the same value. **Exactly one file names that version**,
and a test asserts no executable line in the pipeline YAML carries a second copy
of it. This record deliberately does not name it either.

`mermaid-cli` and `puppeteer` were pinned nowhere. Nothing in the repository
installed them; `scripts/tools/render_mermaid.py` searched a list of places
somebody might have put them and rendered with whatever it found. The version
this laptop happens to have is 11.16.0, whose own manifest asks for
`mermaid: ^11.14.0` and accepts `puppeteer: ^23 || ^24 || ^25`. Two of the three
components that decide what a diagram looks like were therefore floating behind
a tool that was itself unversioned.

### What the diagrams actually are

Before deciding where `mermaid-cli` belongs, it is worth establishing what it
produces, because the obvious assumption turns out to be wrong.

`render_mermaid.py` writes PNGs into `artifacts/diagrams/`. `artifacts/` is in
`.gitignore`, so those PNGs are not committed. Searching the repository for
`artifacts/diagrams`, `diagram_0` and `teams_01_architecture` finds three files:
`CONTRIBUTING.md`, the tool that writes them, and the test that checks the tool.
No document references them. `docs/architecture.md` contains no image links at
all — it carries the mermaid fences directly, which is what renders when the file
is viewed in Azure Repos. And `scripts/build_single_source_doc_system.py`
contains no reference to diagrams of any kind, so they never enter the published
package either.

The rendered PNGs are, today, consumed by nothing. That is a finding in its own
right and is listed for the documentation pass. What matters here is the
consequence: `mermaid-cli` cannot change `content_sha256`, `render_sha256` or
`presentation_sha256`, because nothing it emits reaches a published artefact.

## Decision

### 1. Commit `package.json` and `package-lock.json`, declaring `mermaid-cli` and `puppeteer`

Pinned exactly — `@mermaid-js/mermaid-cli@11.16.0` and `puppeteer@25.8.0`, which
are the versions that rendered the current images. `puppeteer` is declared
explicitly rather than left to mermaid-cli's peer range, because the puppeteer
version selects the Chrome for Testing build that rasterises every diagram; a
pinned CLI in front of a floating browser looks pinned and is not.

`package-lock.json` is committed. It carries an `integrity` hash for every
resolved package, which is the same guarantee `--require-hashes` gives the Python
side. `npm ci` is the supported install; `npm install` is not, because it may
rewrite the lock.

### 2. `pagedjs-cli` does not go in `package.json`

This was the substantive choice, and the reasoning is worth recording because the
opposite choice is superficially attractive: putting it in the lock would pin its
transitive tree, which is a real gap (see Consequences).

It stays out for three reasons.

**One place, not two.** The toolchain declaration is the governed source of
truth. A second declaration in `package.json` — an ungoverned file — would create
a version that can disagree with it, which is precisely the failure the
declaration was built to eliminate. Deriving one from the other would need a
generator plus a committed output that a person can still edit by hand, so it
does not remove the second copy, it only makes it harder to notice.

**The wrong side of the governance boundary.** If `package.json` became the
installer, changing the renderer that paginates every published PDF would be a
one-line edit to a file with no approval attached. The narrowness of the
toolchain declaration is what makes it a credible approval gate; widening the set
of files that can move a governed version defeats it.

**Blast radius out of proportion to the gain.** `pagedjs-cli` is installed
globally and found on `PATH` by `resolve_pdf_engine`. A devDependency lands in
`node_modules/.bin`, which is not on `PATH`, so the move would change engine
resolution in the build script, the toolchain verifier, the pipeline's install
step and its Chrome cache key — all in the governed rendering path — to arrive at
the same version that is already pinned.

Enforcement is a test rather than a convention.
`scripts/testing/tooling/test_node_toolchain.py` asserts that no package named in
the toolchain declaration appears in `package.json`'s dependencies or in the
lockfile's direct dependencies, and that no version string from the declaration
appears anywhere in `package.json`. The invariant is not "the two agree"; it is
"there is only one of them".

### 3. `mermaid-cli` is build tooling, not governed output

It sits with the Python locks, on the reproducibility side of the line, not the
approval side. The reasoning is the finding above: its output is not committed,
not referenced, and not published, so it cannot move any fingerprint component. A
governance approval whose subject cannot affect the approved artefact is
ceremony, and ceremony that fires often enough teaches people to click through
it.

The cautious answer would have been to govern it anyway. That would be wrong in a
way that costs something: every diagram tweak would demand an approval, and the
approvals that matter would be harder to see among them.

### 4. The pin is enforced by the render stamp, not just declared

A pin nobody checks is a comment. `render_mermaid.py` now records the resolved
mermaid-cli version in `.render_stamp.v1.json` and treats a change to it as
staleness, so bumping the renderer re-renders the diagrams instead of leaving
images that no longer match the tool that claims to have made them.

Two deliberate softenings: an unreadable version (no Node installed) is treated as
current rather than as changed, so the phase still skips cleanly on a machine
that could not render anyway; and a stamp written before the field existed is
accepted, so adopting this does not force an unrelated verification run to
re-render everything to backfill one key.

`find_mermaid_install` now prefers the repository's own `node_modules` over an
ad-hoc install elsewhere, so the tree the lockfile pinned is the tree that runs.

### 5. CI installs no Node diagram tooling

Established rather than assumed: the pipeline has no render step, never invokes
`scripts/verify.py` or `render_mermaid.py`, and the build script it does run
contains no reference to diagrams. CI has never rendered a diagram. So
`mermaid-cli` is a `devDependency` and the pipeline is unchanged on the Node
side — it still installs `pagedjs-cli` globally at the declared version and keys
the Chrome for Testing cache on it.

If CI later adopts `scripts/verify.py`, it will need an `npm ci` step and the
Chrome download discussed below. That is a deliberate future decision, not an
oversight now.

## Consequences

**`pagedjs-cli`'s transitive tree stays unpinned.** Installing the declared
version globally resolves its dependencies fresh on every agent. The CLI's own
manifest resolves `puppeteer` to 20.9.0 today — observed in the global install
run on this machine — but nothing here holds it there. The mitigation is partial
and worth naming as partial: the pipeline pins the Chrome for Testing version it
caches, so the browser that paginates is fixed even when the tree around it is
not. Closing the rest would mean a local install and the engine-resolution rework
described above.

**The Chromium download is not covered by any lock.** This is the honest limit of
`package-lock.json`. npm's integrity hashes cover the npm tree, including
`puppeteer` itself, but puppeteer's install step then downloads a Chrome for
Testing binary from Google's CDN, and that download is outside npm's view. Pinning
puppeteer pins *which* Chrome build is requested, because the mapping is fixed per
puppeteer release, so the arrangement is version-reproducible. It is not
byte-reproducible: nothing in this repository verifies a digest of the browser it
just downloaded, and the fetch is a live dependency on a third-party CDN at
install time. Closing that would mean mirroring the browser into an internal
artefact feed and checking a digest against it — a reasonable thing for a
regulated company to do, and a bigger commitment than a lockfile.

**Node is now a declared prerequisite** with a version floor (`>=20`) in
`package.json`. `CONTRIBUTING.md` says so.

**`npm ci` must be re-run when `package.json` changes**, and a stale lock is a
test failure rather than a surprise at render time.
