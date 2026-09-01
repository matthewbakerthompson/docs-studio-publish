# 0001 — Render PDF through `pagedjs-cli`

Accepted 2026-08-31.

## Context

Pandoc renders DOCX and HTML from the same markdown the SharePoint package
carries, and the HTML export is branded by `export_template.html` and
`export.css` under `docs/single_source/export_templates/`. PDF was supposed to
be branded the same way and was not.

What was actually happening: pandoc's PDF conversion needs an engine, no engine
was present, the build caught the failure and fell back to the `reportlab`
exporter, and `reportlab` writes plain unstyled text. Every published PDF was a
stub of roughly two kilobytes, and nothing in the build said so. The declared
`pandoc-pdf` extra installs WeasyPrint, which pip installs successfully on
Windows and then fails to import, because it links against GTK's
`libgobject-2.0-0` and pip cannot supply native libraries. So the one engine the
project declared was the one engine that could not run where the documents were
being built.

Two requirements fall out of that. The PDF has to be rendered from the same
stylesheet as the HTML, or the two drift and the branding has to be maintained
twice. And the build has to say which route it took, because a silent downgrade
is what let this ship.

`export.css` is written against CSS Paged Media — `@page` margin boxes,
`counter(pages)`, custom properties, grid, and flexbox. That is the bar an
engine has to clear.

## Decision

Render PDF with **`pagedjs-cli`**, pinned to `0.4.3`, invoked by pandoc through
`--pdf-engine`. Record the route taken for every format in `export_routes` in
`build_summary.v1.json`, and add `--strict-exports` to turn a downgrade into a
build failure with exit code 3 — on in CI, off locally.

`pagedjs-cli` is Chromium plus the Paged.js polyfill for the paged-media spec.
It installs from npm without admin rights, needs no native libraries, and
consumes `export.css` as written, so PDF branding is the HTML branding by
construction rather than by maintenance.

The version is pinned because it selects the renderer: `0.4.3` depends on
Puppeteer 20.9.0, which downloads Chrome for Testing 115. An unpinned install
would move the browser behind every published PDF without review, in a pipeline
whose output is governance evidence.

## Alternatives

**WeasyPrint.** Implements much of the paged-media spec and remains the declared
`pandoc-pdf` extra, because it is a reasonable choice on a Linux agent where GTK
is already present. It is not a choice on Windows: `pip install weasyprint`
succeeds and `import weasyprint` fails on `libgobject-2.0-0`, and pip has no way
to fix that. Retained as an option, rejected as *the* option.

**wkhtmltopdf.** Rejected on capability, not packaging. Its Qt WebKit engine
predates CSS custom properties, so every `var()` in `export.css` resolves to
nothing. The output would render — unbranded. That is worse than failing,
because it looks like it worked.

**xelatex, lualatex, tectonic, ConTeXt.** Rejected as a category. None of them
can consume CSS at all. Choosing one means writing and maintaining a second
presentation layer in LaTeX, which forks PDF branding away from HTML
permanently and guarantees the two diverge on the first change to either. The
whole point of routing PDF through HTML is that there is one stylesheet.

**Prince.** Renders the spec most completely of anything considered. Not free
for commercial use, and a per-seat licence for a build agent is not a cost this
project should introduce to render four documents.

**Reusing Chrome from the CI image** via `PUPPETEER_EXECUTABLE_PATH`. Would work
today and would remove the browser download. Rejected because the hosted image's
Chrome rotates every few weeks with no pin available to us, which makes the
renderer unpinned and a past build unreproducible.

## Consequences

Branded PDFs are produced: measured at the time of this decision, the four
exported documents came out between 51 KB and 458 KB, against roughly 2 KB for
the same documents on the fallback route.

The build now depends on a Node package and, transitively, on a ~150 MB Chromium
download. That is a real cost. It is paid once locally — the browser lands in
`~/.cache/puppeteer` and later installs reuse it — and in CI it is cached with
`Cache@2` keyed on the pinned CLI version, so only a pin bump or a cache expiry
pays it again.

`export_template.html` and `export.css` are now **shared by two outputs**.
Anyone editing either must check the PDF and the HTML, because a change that
fixes one can break the other. This is stated in `architecture.md` §4 as well,
because it is the kind of coupling that surprises people.

Local builds still work with no toolchain at all. They fall back, and they say
so. That asymmetry is intentional: authoring must not require a Chromium
install, and publishing unbranded stubs as governance evidence must not be
something a green pipeline can hide.

## Amendment — the build invokes the engine, not pandoc

Amended 2026-08-31. The engine and the pinned version are unchanged; only who
spawns it is.

`--pdf-engine` made pandoc responsible for starting `pagedjs-cli`. On Windows
npm installs that CLI as `pagedjs-cli.cmd`, a batch shim, so pandoc's child was
`cmd.exe` — a process this repository launches nothing directly into and sets no
creation flags on. It stayed windowless only because it inherited a windowless
console from pandoc, which is a property of pandoc's behaviour rather than a
guarantee anyone here can make.

So the build now runs the two steps itself: pandoc renders the branded HTML, and
`pagedjs-cli` paginates it. Both calls go through `run_hidden`, and the shim is
unwrapped to the `node` script it wraps, so no command interpreter starts at all.

The PDF is unchanged, which is the point. Pandoc was observed to invoke the
engine as `engine <input.html> -o <output.pdf>` with no other arguments, and the
HTML it fed the engine is the same HTML the export produces — one argv builder
now serves both, so the two cannot drift. Verified by extracting text from every
PDF before and after: identical page counts, identical text, sizes within the
few bytes Chromium varies between any two runs.

The route recorded in `build_summary.v1.json` is still `ok:pdf:pandoc:pagedjs-cli`,
because that is still what happened: pandoc converted the document and
`pagedjs-cli` rendered the pages. The label never named the spawning process.

## Amendment — WeasyPrint is opt-in, and the `pandoc-pdf` extra is gone

Amended 2026-08-31, by
[`0002-python-dependency-pinning.md`](0002-python-dependency-pinning.md).

The Alternatives section above retains WeasyPrint as "the declared `pandoc-pdf`
extra". That extra no longer exists. WeasyPrint is not installed by any extra,
and it is no longer in the automatic engine search — so a machine that happens to
have a working GTK can no longer silently render governance PDFs on a different
engine from every other machine. It is reachable only by setting
`DOCS_STUDIO_PDF_ENGINE=weasyprint`, which is a deliberate act by someone who
knows they are doing it.

The judgement in that section is unchanged: WeasyPrint remains a reasonable
engine on a Linux agent with GTK present. What changed is that choosing it is now
explicit rather than incidental.

One further caution for a later reader. The version named in the Decision and
Alternatives sections above is the version as of the date of this record, kept
because the argument depends on it — that pin selects a Puppeteer, which selects
a Chrome. **It is not a live statement of the current pin.** The pin lives in
`docs/single_source/export_templates/export_toolchain.v1.json` and is read from
there by the build, the pipeline and `python -m docs_studio_publish.toolchain
--verify`. Nothing else in this repository names it, and nothing new should:
see [`0004-node-build-toolchain.md`](0004-node-build-toolchain.md).
