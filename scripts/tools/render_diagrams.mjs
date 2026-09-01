#!/usr/bin/env node
/**
 * Render every mermaid diagram in the repository in one process, one browser.
 *
 * mermaid-cli's own command line renders one diagram per invocation, and this
 * repository needs two renders per diagram: one to measure the diagram's natural
 * width, one at the scale that lands it on the target width. Ten diagrams is
 * therefore twenty `node` processes and twenty browser launches, each of which
 * flashes a Windows Terminal window on screen, because mermaid-cli launches
 * `chrome-headless-shell` and that allocates a pseudoconsole.
 *
 * mermaid-cli's markdown mode (`-i in.md -o out.md`) does collapse the launches,
 * but it applies one `deviceScaleFactor` to every diagram in the file, and these
 * diagrams have natural widths from 711px to 1619px, so a single scale cannot put
 * them all on the same output width. Its outputs are also named `out-1.png`,
 * `out-2.png` from the output template, not after the diagram.
 *
 * So this drives mermaid-cli's exported `renderMermaid` directly instead: one
 * browser, one page per render, per-diagram scale, and the caller's filenames.
 * The scale arithmetic lives in the Python caller, which owns the naming and the
 * reporting; this file is the part that has to be JavaScript.
 *
 * Usage:
 *   node scripts/tools/render_diagrams.mjs <spec.json>
 *
 * The spec names the mermaid-cli installation to render with, the browser launch
 * options, and one job per diagram. A JSON record of what was rendered goes to
 * stdout; everything else goes to stderr, so the caller can parse stdout whole.
 *
 * A job may ask for `png` or `svg`. PNG is the two-pass measure-then-scale route
 * described above and is what the repository's own documentation images use. SVG
 * is one pass -- a vector has no output width to hit -- and is what the published
 * PDF and HTML exports embed, because there the diagram is text that a paged-media
 * engine renders at the reader's resolution rather than a raster pinned to one.
 *
 * Every SVG job must name its `svgId`. mermaid defaults the root element's id to
 * `my-svg` and derives marker, gradient and clip-path ids from it, so leaving it
 * unset makes two renders of two different diagrams collide when both are inlined
 * into one HTML document. The caller passes an id derived from the diagram source,
 * which also makes the ids a function of the source rather than of render order.
 */

import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";
import { pathToFileURL } from "node:url";

/**
 * Width and height of a PNG, read from its IHDR chunk.
 *
 * The rendered bytes are the only place the final pixel size exists: it is the
 * diagram's laid-out width times the device scale factor, decided by Chromium
 * rather than by anything we asked for. Reading it back avoids predicting it.
 */
function pngSize(bytes) {
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  // 8-byte signature, then the IHDR chunk: 4-byte length, 4-byte type, width, height.
  return [view.getUint32(16), view.getUint32(20)];
}

/** Load mermaid-cli and puppeteer out of an installation we do not live inside. */
async function loadRenderer(installRoot) {
  const requireFrom = createRequire(path.join(installRoot, "package.json"));
  const cliPath = requireFrom.resolve("@mermaid-js/mermaid-cli");
  const { renderMermaid } = await import(pathToFileURL(cliPath).href);

  // puppeteer is a peer dependency of mermaid-cli, so it sits in the same
  // installation. Its entry point is CommonJS, and importing CommonJS from ESM
  // can nest the namespace one level deep depending on the build.
  let puppeteer = await import(pathToFileURL(requireFrom.resolve("puppeteer")).href);
  while (puppeteer && typeof puppeteer.launch !== "function" && puppeteer.default) {
    puppeteer = puppeteer.default;
  }
  if (!puppeteer || typeof puppeteer.launch !== "function") {
    throw new Error(`Could not load puppeteer from ${installRoot}`);
  }
  return { renderMermaid, puppeteer };
}

/** Run `worker` over `items` with at most `limit` in flight, preserving order. */
async function pool(items, limit, worker) {
  const results = new Array(items.length);
  let next = 0;
  const runners = Array.from({ length: Math.min(limit, items.length) }, async () => {
    while (true) {
      const index = next++;
      if (index >= items.length) {
        return;
      }
      results[index] = await worker(items[index], index);
    }
  });
  await Promise.all(runners);
  return results;
}

async function main() {
  const specPath = process.argv[2];
  if (!specPath) {
    process.stderr.write("usage: node render_diagrams.mjs <spec.json>\n");
    return 2;
  }
  const spec = JSON.parse(fs.readFileSync(specPath, "utf-8"));
  const { renderMermaid, puppeteer } = await loadRenderer(spec.installRoot);

  const configCache = new Map();
  const mermaidConfigFor = (configPath) => {
    if (!configCache.has(configPath)) {
      // Mirrors mermaid-cli's own merge of the --theme default under the config
      // file, so a config that omits a theme behaves the way the CLI behaves.
      const authored = configPath ? JSON.parse(fs.readFileSync(configPath, "utf-8")) : {};
      configCache.set(configPath, { theme: spec.theme ?? "default", ...authored });
    }
    return configCache.get(configPath);
  };

  const browser = await puppeteer.launch(spec.launch ?? { headless: true });
  let results;
  try {
    results = await pool(spec.jobs, spec.concurrency ?? 4, async (job) => {
      const format = job.format ?? "png";
      const record = { name: job.name, output: job.output, format };
      try {
        const render = async (scale) => {
          const { data } = await renderMermaid(browser, job.source, format, {
            viewport: {
              width: spec.pageWidth ?? 800,
              height: spec.pageHeight ?? 600,
              deviceScaleFactor: scale,
            },
            backgroundColor: spec.backgroundColor ?? "white",
            mermaidConfig: mermaidConfigFor(job.config),
            svgId: job.svgId,
          });
          return data;
        };

        let data;
        if (format === "svg") {
          if (!job.svgId) {
            throw new Error("an svg job must name its svgId; see this file's header");
          }
          // One render, at scale 1. deviceScaleFactor is a rasterisation setting
          // and changes nothing in the serialised vector, so measuring first
          // would cost a second browser page to learn nothing.
          data = await render(1);
          record.renders = 1;
        } else {
          data = await render(1);
          record.natural = pngSize(data);
          record.scale = scaleFor(record.natural, spec);
          if (record.scale !== 1) {
            data = await render(record.scale);
          }
          record.final = pngSize(data);
          record.renders = record.scale !== 1 ? 2 : 1;
        }
        fs.mkdirSync(path.dirname(job.output), { recursive: true });
        fs.writeFileSync(job.output, data);
        record.bytes = data.byteLength;
        record.sha256 = crypto.createHash("sha256").update(data).digest("hex");
        record.ok = true;
      } catch (error) {
        record.ok = false;
        record.error = String((error && error.message) || error);
      }
      return record;
    });
  } finally {
    await browser.close();
  }

  process.stdout.write(
    JSON.stringify(
      {
        ok: results.every((record) => record.ok),
        browserLaunches: 1,
        renders: results.reduce((n, r) => n + (r.renders ?? 1), 0),
        results,
      },
      null,
      2,
    ),
  );
  return results.every((record) => record.ok) ? 0 : 1;
}

/**
 * The device scale factor that puts a diagram on the target width.
 *
 * Lives here rather than in the Python caller because it needs the natural width,
 * which only exists after the measuring render. Capped on height as well as
 * width, so a tall narrow diagram comes out narrower than the target instead of
 * becoming an unusable file.
 *
 * Rounded to six significant figures because that is what mermaid-cli's command
 * line received when this was called once per diagram with `-s %g`, and matching
 * it keeps the output pixel-identical to the renderer this replaced.
 */
function scaleFor([width, height], spec) {
  const fitted = Math.min(spec.targetWidth / width, spec.maxHeight / height);
  const clamped = Math.max(spec.minScale ?? 1, Math.min(spec.maxScale ?? 4, fitted));
  return Number(clamped.toPrecision(6));
}

process.exitCode = await main();
