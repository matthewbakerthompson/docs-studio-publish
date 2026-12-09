# 8. Give very wide diagrams a landscape page, in Word as sections and in the PDF as /Rotate

Date: 2026-12-09

## Status

Accepted. Extends [ADR 0001](0001-pdf-export-engine.md) (the engine is no longer called
with exactly pandoc's arguments) and [ADR 0006](0006-rendered-diagrams-in-published-exports.md)
(how a rendered diagram is placed in each export).

## Context

Most reference-pattern diagrams are drawn left to right. PAT-023's is 3061 px wide and
under 500 px tall: fitted to the 170 mm portrait column it prints at a fifth of its size,
and its labels are under 3 pt. Thirty-two of the corpus's 46 diagrams print under half
size in that column.

An author fixing this in Word inserts a section break, makes the next section landscape,
places the drawing, and inserts a section break back to portrait. The governance
repository's PDF design already does the equivalent with a paged.js named page `wide`,
A4 landscape. But pagedjs-cli 0.4.3 on Chromium 116 prints every sheet at the size
of the first sheet, so the template turns that page onto the portrait sheet, and a reader
of the PDF has to turn their head.

## Decision

**One rule decides, in both exports.** A drawing goes landscape when the portrait column
would print it under half size and a landscape page prints it at least 25% larger. That
is the governance template's rule, measured on the SVG, with the PDF's areas at 96 px to
the inch: 170 mm (643 px) for the portrait column and 257 x 156 mm (971 x 590 px) for the
landscape page. It lives in `docs_studio_publish/landscape.py`. The DOCX route renders
the SVG as well as the PNG so that it can measure the drawing.

**Word gets real sections.** The DOCX markdown wraps such a drawing and its caption in
two raw OpenXML paragraphs (```` ```{=openxml} ````). The `w:sectPr` of the first ends the
portrait section. The `w:sectPr` of the second makes the drawing's section A4 landscape,
with the PDF's landscape margins (28/20/26 mm). The drawing moves to the end of its
section, before the next heading of level 1 to 3, as the governance template moves it
on paper. The section's heading then keeps its text on the portrait page before the
landscape one, instead of ending a page by itself. Wide drawings that end the same
section share one landscape section. Pandoc cannot finish the job, so
`fit_landscape_sections` edits the written DOCX afterwards:

- It enlarges the drawing to the landscape text area. Pandoc caps every image at the
  reference document's portrait column.
- It moves the header and footer references to the first section. Later sections then
  inherit them, as Word's "Link to Previous" does, so the landscape page carries the
  running header and "Page X of Y". Pandoc writes those references only on the body's
  last section, and a first section without references prints no header.
- It gives each section the reference document's paper size and margins, turned for the
  landscape section.

The final, document-level section stays the reference document's own portrait page.

**The PDF gets /Rotate 90.** pagedjs-cli is given one more argument,
`--additional-script scripts/tools/pagedjs_wide_pages.js`. Once paged.js has laid out
the pages, the script leaves a named destination on each `.pagedjs_wide_page`. That is
the only channel out of pagedjs-cli, and the same one its `--outline-tags` uses. After the
engine, `rotate_wide_pages` reads those destinations with pypdf, sets `/Rotate 90` on
exactly those pages, and removes the marks. It skips a marked page that is already
landscape-shaped, so an engine that prints mixed sheet sizes would need no change here.
If pypdf is missing, the build says so and the page stays turned on its sheet, which is
the template's own fallback.

**Diagrams reach pandoc as raw blocks.** The SVG for the PDF and HTML exports is now a
```` ```{=html} ```` block rather than an HTML block. Pandoc read the text inside an HTML
block as markdown, so a sequence diagram's `<style>` became a citation (`@keyframes`) and
TeX math (`[id$=...]`). That closed the SVG early, and all 18 sequence diagrams lost their
arrows and messages. The fingerprint markers are inside the raw block and still reach the
HTML.

## Consequences

- The engine call is no longer exactly pandoc's. The extra script adds nothing to a page
  and does nothing in a document that has no wide page.
- `export_toolchain.v1.json` is unchanged. pagedjs-cli 0.4.3 is still the pinned engine.
  `/Rotate` is the workaround for its single sheet size, and moving to an engine that
  prints mixed sizes would need governance approval.
- In the DOCX and the PDF a wide drawing follows the rest of its section, so the text
  that describes it comes before it. The HTML export, read on screen, keeps the author's
  order.
- pypdf, until now a verification dependency, is also used by the document build. It is
  declared in the `build-docs` extra as well as `dev`. Both lock files already pin it, so
  neither changed.
