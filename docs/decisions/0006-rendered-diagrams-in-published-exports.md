# 6. Render diagrams into published exports, and govern the renderer but not its output

Date: 2026-08-31

## Status

Accepted. Supersedes sections 3 and 5 of
[ADR 0004](0004-node-build-toolchain.md): `mermaid-cli` is no longer build tooling
outside the governance boundary, and CI no longer builds without Node. Extends
ADR 0001 (PDF export engine).

## Context

The twelve pattern documents in `DocsStudio/EAFoundations/Patterns/` carry 25
mermaid fences between them, and those diagrams are the part of a pattern a reader
needs most: the architecture of the thing, which the prose around it describes but
does not draw.

Two things were true when this was picked up, and the second one was not expected.

**Pandoc and `pagedjs-cli` render no mermaid.** Neither ships mermaid's
JavaScript, so a fence handed to either arrives in the output as a fenced code
block. A reader of the DOCX or the PDF would get the instructions for drawing the
picture instead of the picture.

**But no fence reached either of them, because the pattern documents were not
exported at all.** `build_single_source_doc_system.py` exported the generated
catalog and the three styled templates — four documents. The catalog lists every
pattern by id, name, domain, summary and satisfied standards; it does not include
pattern bodies, so no diagram was in it. The HTML site and the SharePoint pages
likewise build their pattern pages from the model rather than from the authored
markdown. The published corpus contained no diagram, rendered or otherwise, and
no code block of diagram source either.

So the premise behind the request was half right in a way worth recording: the
diagrams were missing from the published documents, but not because they had been
rendered badly. They were missing because the documents that hold them were not
published. Rendering diagrams into exports therefore only means something
alongside publishing the documents that contain them, and this record covers both.

### What the renderer actually guarantees

Rendered bytes entering an approval digest is only safe if the rendering is
reproducible, so it was measured rather than assumed.
`scripts/tools/probe_diagram_determinism.py` renders all 25 diagrams twice inside
one browser, again from a fresh `node` process and browser, and again with only the
configured font family changed. Three runs agree:

| | SVG | PNG |
|---|---|---|
| identical twice in one process | 25/25 | 19–23 of 25 |
| identical from a fresh process | 25/25 | 19–22 of 25 |
| identical after a font change | 0/25 | — |

Three findings come out of that.

**SVG is deterministic, once the root element id is fixed.** mermaid derives the
id of every marker, gradient and clip path from the root `svg` id and defaults it
to `my-svg`, so it is set from the digest of the diagram source. Without that, two
diagrams inlined into one HTML document collide.

**PNG is not deterministic at all.** Same source, same process, same browser, same
page, and the bytes differ — and *which* diagrams differ changes from run to run.
Since the SVG for those same diagrams is byte-identical, the layout is stable and
what varies is rasterisation alone: Chromium does not promise the same pixels
twice and does not deliver them.

**Neither format is portable.** Changing only the font family moved every SVG,
because mermaid measures each text label in the browser and writes the resulting
geometry into the file. The numbers in a rendered diagram are a function of the
fonts the renderer can see, and this Windows laptop and the Linux CI agent do not
have the same ones.

## Decision

### 1. Publish the pattern documents, and render their diagrams per route

`export_profiles.include_source_documents` in the build config lists the authored
collections published as documents in their own right; it is `["patterns"]`.
Each is copied into the documents directory, exported to DOCX, PDF and HTML, and
included in the SharePoint package. The collection is named rather than the glob,
so the path stays declared once in `source_of_truth`.

Format is chosen per route, because the routes are not alike:

- **SVG for PDF and HTML.** The PDF is `export.css` applied to pandoc's HTML by a
  Chromium-backed paged-media engine, where a vector is native and renders at the
  reader's resolution instead of at whatever DPI the build picked. It is also
  text, which is what makes the rest of this record possible.
- **PNG for DOCX.** Word's SVG support depends on the reader's Office build and
  pandoc's docx writer has no reliable path to it, so a raster at print resolution
  is the honest answer there.

The SVG is inlined rather than linked, because the HTML export is built with
`--embed-resources` to stand alone in a document library and the PDF is paginated
from that HTML in a separate process where a relative path need not resolve.

The published markdown keeps its fences. It is the source, and leaving it alone is
what puts an author's diagram edit inside `render_sha256` by the ordinary route.

### 2. The rendered bytes are in no digest; each diagram's source is

This is the substantive choice, and the measurements above make it the only
available one. PNG bytes would move a digest at random on one machine. SVG bytes
would move it between the laptop and the agent. Either way the gate would fire on
every build of content nobody edited, and an approval that is always required is an
approval reviewers learn to click through — which is worse than the raw mermaid
this record set out to remove, because it also devalues the approvals that matter.

So `docs_studio_publish.diagrams` wraps each inlined SVG in an HTML comment naming
the SHA-256 of its mermaid source, and `render_fingerprint` replaces the marked
span with that digest before hashing — the same treatment `generated_at` gets, and
for the same reason, except that what replaces the bytes is not a constant. The
covered text therefore moves by exactly as much as an author's edit and not at all
for a re-render. Both directions are pinned in
`scripts/testing/approval/test_render_reproducibility.py`, including that pandoc
passes the markers through and that prose adjacent to a diagram is still covered.

That the arrangement holds end to end, rather than only in unit tests, is checked
by `scripts/tools/prove_digest_stability.py`: it builds the same sources twice with
the diagram cache cleared between them and gets one `render_sha256`, edits a single
diagram and gets a different one, reverts the edit and gets the first one back.

Rejected: hashing the rendered SVG with the geometry normalised away. Every
coordinate in the file is geometry, so "normalising" it means deleting the drawing
and hashing the labels — which is the source digest with extra steps and a
normaliser to maintain.

The PNGs are written to `artifacts/` and embedded by pandoc. They never enter the
package, so they reach no digest by any route.

### 3. `mermaid-cli` and `puppeteer` are governed — reversing ADR 0004 §3

ADR 0004 put `mermaid-cli` on the reproducibility side of the line, not the
approval side, and the reasoning was specific: its output went to gitignored
`artifacts/`, was referenced by no document, entered no package, and therefore
could not move any fingerprint component. A governance approval whose subject
cannot affect the approved artefact is ceremony.

That was correct and is now false. The renderer draws figures in published,
approved documents; bumping it redraws them without changing a word of text, which
is precisely what `presentation_sha256` exists to catch — the same argument that
governs `pagedjs-cli` and `export.css`.

`package.json` and `package-lock.json` are therefore in
`DEFAULT_PRESENTATION_PATHS`.

**They are covered instead of a new engine role in the toolchain declaration**,
which is the opposite of how `pagedjs-cli` is handled, for one reason: npm has to
read the version out of `package.json` to install it, so a role in the declaration
would be a *second* place naming the same version. ADR 0004's invariant is not
"the two agree", it is "there is only one of them", and that invariant is what is
being preserved here rather than the file it happens to live in. The declaration
must never gain a diagram role, and a test asserts it names no mermaid version.

The lockfile is covered as well as the manifest, because it is what fixes the
Chrome for Testing build that does the drawing, and because this npm tree exists
only to render diagrams — there is no operational noise in it of the kind the
declaration's scope rules keep out. Every entry in it shapes a published figure.

### 4. `--strict-exports` refuses rather than degrading

A document whose diagrams could not be rendered is exported with its fences intact
and recorded on a distinct export route, `diagrams-unrendered`, which
`summarize_export_routes` reads as degraded and `--strict-exports` turns into a
failure — exactly as a missing PDF engine already does. A pandoc build that
branded the document perfectly and printed twenty lines of `flowchart LR` at a
reader is not a successful export, and a gate that reads it as one is the failure
this whole change exists to remove.

A local build without the renderer still produces readable drafts, and says
loudly what they are missing.

### 5. CI installs Node and a browser — reversing ADR 0004 §5

ADR 0004 established that CI had never rendered a diagram and so needed no Node.
The build renders diagrams now, so the pipeline runs `npm ci` at the repository
root and caches the Chrome for Testing download, keyed on the lockfile hash. This
brings puppeteer's CDN browser fetch inside the governance boundary, which ADR
0004 named as the honest limit of `package-lock.json` and which remains one: npm's
integrity hashes cover the npm tree, and nothing here verifies a digest of the
browser binary it downloads. Mirroring that browser into an internal feed is the
close-out, and is still a bigger commitment than a lockfile.

No pipeline step names a version. `npm ci` reads the lockfile; the cache key is
derived from it.

## Consequences

**Four documents became sixteen, and the build got slower.** Measured by
`scripts/tools/time_export_build.py`, which builds each shape in one process so the
numbers are comparable: 18.3s for the previous export set (4 documents, 12
exports), 77.5s with the patterns published and the diagram cache cold, 61.3s with
it warm. So the 25 diagrams cost about 16s and the 36 additional exports — 12
documents × 3 formats, each PDF a Chromium pagination — cost about 43s. Assets are
content-addressed on everything that decides their bytes, so only the first build
after a diagram or renderer change pays the 16s.

**Two diagrams had never rendered anywhere.** `PAT-011` and `PAT-012` each had a
flowchart with an unquoted `(` inside a node label, which mermaid cannot parse.
They failed in Azure Repos too and nothing reported it, because no check covered
`DocsStudio/`. Both are fixed by quoting the labels, and `scripts/verify.py`'s
mermaid phase now covers the published source documents so the next one is caught
before a strict build refuses.

**Seven diagrams printed a literal `\n` at readers.** mermaid turns `\n` into a
line break in a flowchart label and leaves it as two characters in a sequence
diagram note. Seven notes were written with `\n` and rendered it visibly; they now
use `<br/>`. The determinism probe reports this class of defect, in both
directions, so the corpus cannot drift back into it.

**A pattern edit now requires governance approval, which it did not before.**
Publishing these documents brings their whole text inside `render_sha256`, not
just their diagrams. That is the intended consequence of publishing them: they are
now documents a reader receives rather than sources a build reads.

**The rendered figures differ between the laptop and the agent** and always will,
because the fonts do. Nothing is broken by that, and the digests deliberately do
not see it — but two PDFs of the same commit built in the two places are not
byte-identical, and a reader comparing them will find the diagrams slightly
different sizes. The published PDF should be the one CI built, for that reason
among others.

**The build still never deletes an output it no longer produces**, and publishing
more documents made that matter more. Removing a collection from
`include_source_documents` leaves the previous run's documents in the package, and
`render_sha256` keeps digesting them, so the gate would report a corpus that the
build no longer produces. This record does not fix it — the diagram cache lives
under the same output root, so a wipe is its own decision — but it is now on the
list, and `prove_digest_stability.py` clears the package itself for exactly this
reason.

**The PDF check reads what a reader would see.**
`scripts/tools/check_pdf_quality.py` fails any published PDF whose extracted text
contains mermaid keywords, which is the one check no digest and no build log can
replace: the approval gate is deliberately blind to the rendered bytes, so
something has to look at the picture.
