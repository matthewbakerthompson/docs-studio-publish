#!/usr/bin/env node
/**
 * Which table cells of each HTML export a printed page shows, and its text.
 *
 * check_pdf_quality.py holds every table cell of a document's HTML export against
 * the text of its PDF. A template may hide cells on paper on purpose -- the
 * governance repository's design leaves the "Field | Value" header row of a record
 * table unprinted -- and the HTML export on disk does not say so: that design marks
 * the table with a script when the page opens, and a print rule hides the header of
 * a marked table. Only the page, opened the way the PDF engine opens it, can tell.
 * So this opens each export with print media, lets its scripts run, and reports
 * every <td> and <th> in document order with whether the page shows it.
 *
 * It reports the page's text as well, the words the printed page shows: a
 * template's script may also copy text -- that design puts a document's owner on
 * its cover -- so text the file holds once can rightly be printed twice.
 *
 * Usage:
 *   node scripts/tools/printed_cells.mjs <spec.json>
 *
 * The spec names the puppeteer installation (`installRoot`) and the `files`. A JSON
 * record goes to stdout, one entry per file in the spec's order:
 *
 *   {"files": [{"path": "...", "cells": [{"shown": true, "text": "..."}, ...],
 *               "text": "..."}]}
 *
 * A file that cannot be opened gets `"cells": null` and `"text": null`. Everything
 * else goes to stderr, so the caller can parse stdout whole.
 *
 * The browser runs in Chromium's own headless mode, not the shell binary, for the
 * reason render_diagrams.mjs gives: on Windows 11 the shell binary opens a terminal
 * window every time it starts.
 */

import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";
import { pathToFileURL } from "node:url";

/** Load puppeteer out of an installation we do not live inside. */
async function loadPuppeteer(installRoot) {
  const requireFrom = createRequire(path.join(installRoot, "package.json"));
  let puppeteer = await import(pathToFileURL(requireFrom.resolve("puppeteer")).href);
  while (puppeteer && typeof puppeteer.launch !== "function" && puppeteer.default) {
    puppeteer = puppeteer.default;
  }
  if (!puppeteer || typeof puppeteer.launch !== "function") {
    throw new Error(`Could not load puppeteer from ${installRoot}`);
  }
  return puppeteer;
}

/** Runs in the page: every cell, in document order, and whether it is shown. */
function readCells() {
  return Array.from(document.querySelectorAll("td, th")).map((cell) => ({
    shown:
      typeof cell.checkVisibility === "function"
        ? cell.checkVisibility({ visibilityProperty: true })
        : cell.getClientRects().length > 0,
    text: cell.textContent,
  }));
}

/** Runs in the page: the text it shows, leaving out what no reader sees. */
function readText() {
  const pieces = [];
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  for (let node = walker.nextNode(); node; node = walker.nextNode()) {
    const parent = node.parentElement;
    if (!parent || parent.closest("script, style, template, noscript")) continue;
    if (typeof parent.checkVisibility === "function" && !parent.checkVisibility({ visibilityProperty: true })) continue;
    pieces.push(node.nodeValue);
  }
  return pieces.join(" ");
}

const spec = JSON.parse(fs.readFileSync(process.argv[2], "utf-8"));
const puppeteer = await loadPuppeteer(spec.installRoot);
const browser = await puppeteer.launch({ headless: true });
const files = [];
try {
  for (const file of spec.files) {
    const page = await browser.newPage();
    try {
      await page.emulateMediaType("print");
      await page.goto(pathToFileURL(path.resolve(file)).href, { waitUntil: "load", timeout: 120000 });
      files.push({ path: file, cells: await page.evaluate(readCells), text: await page.evaluate(readText) });
    } catch (error) {
      process.stderr.write(`${file}: ${error.message}\n`);
      files.push({ path: file, cells: null, text: null });
    } finally {
      await page.close();
    }
  }
} finally {
  await browser.close();
}
process.stdout.write(JSON.stringify({ files }));
