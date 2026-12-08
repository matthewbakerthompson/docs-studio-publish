/* Docs Studio authoring surface, front end.
 *
 * Reads two endpoints, renders, and posts one. It holds no business logic:
 * which statuses exist, which fields a collection has, which tone each status
 * gets, what blocks an entity from being adopted, whether a save is refused,
 * saved or gated, and what a document's markdown renders to are all decided in
 * Python, where the tests are. That is deliberate -- the plan's risk table names
 * a large single-file front end as the top maintenance risk of porting
 * ArchPort's, and the mitigation is that the logic does not live here.
 *
 * The form is generated from the field table the server sends, so adding a
 * field is a line in `fields.py` and nothing here. ArchPort's client re-parsed
 * frontmatter with its own regex and disagreed with the build about what
 * `derived_principles: [BSA-04]` meant; there is no frontmatter parser in this
 * file at all.
 *
 * Everything is built with createElement and textContent. The one place
 * innerHTML is used is the document body, which the server rendered from
 * markdown with every authored character escaped. There is no other path from
 * authored content into markup.
 *
 * Inline notices -- a placeholder owner, an unknown principle id, an empty
 * evidence list -- are shown as you type and are never the decision. They warn
 * early against the same lists the server checks against; the server checks
 * again and its answer is the one that counts.
 */

(() => {
  "use strict";

  const TOKEN = (document.querySelector('meta[name="docs-studio-token"]') || {}).content || "";
  const PREFS_KEY = "docsStudio.authoring.v1";
  const ID_PATTERN = /^[A-Z]{2,6}-\d{1,3}$/;

  const el = {
    mode: document.getElementById("modeBadge"),
    factBranch: document.getElementById("factBranch"),
    factTree: document.getElementById("factTree"),
    factSource: document.getElementById("factSource"),
    factAdoption: document.getElementById("factAdoption"),
    refresh: document.getElementById("btnRefresh"),
    rootList: document.getElementById("rootList"),
    railNote: document.getElementById("railNote"),
    search: document.getElementById("search"),
    severity: document.getElementById("filterSeverity"),
    status: document.getElementById("filterStatus"),
    gaps: document.getElementById("filterGaps"),
    summary: document.getElementById("listSummary"),
    tree: document.getElementById("tree"),
    overview: document.getElementById("overview"),
    document: document.getElementById("document"),
    datalists: document.getElementById("datalists"),
  };

  let model = null;
  let applyingHash = false;

  const state = {
    root: "",
    search: "",
    severity: "",
    status: "",
    onlyGaps: false,
    collapsedGroups: {},
    collapsedRoots: {},
    path: "",
    view: "rendered",
    // The open document, the edits made to it, and what the server said about
    // the last attempt to save them. Cleared whenever another document opens.
    doc: null,
    draft: {},
    outcome: null,
    saving: false,
  };

  /* ── preferences ──────────────────────────────────────────────────── */

  // Filters, collapse state, selected root and the rendered/source choice
  // persist, as they did in ArchPort. The search box deliberately does not: a
  // persisted query that hides 99 of 100 standards on next launch reads as a
  // broken corpus rather than as a filter someone left on.
  function loadPrefs() {
    let saved = {};
    try {
      saved = JSON.parse(window.localStorage.getItem(PREFS_KEY) || "{}") || {};
    } catch (error) {
      saved = {};
    }
    state.root = typeof saved.root === "string" ? saved.root : "";
    state.severity = typeof saved.severity === "string" ? saved.severity : "";
    state.status = typeof saved.status === "string" ? saved.status : "";
    state.onlyGaps = saved.onlyGaps === true;
    state.view = saved.view === "source" ? "source" : "rendered";
    state.collapsedGroups = saved.collapsedGroups || {};
    state.collapsedRoots = saved.collapsedRoots || {};
  }

  function savePrefs() {
    try {
      window.localStorage.setItem(
        PREFS_KEY,
        JSON.stringify({
          root: state.root,
          severity: state.severity,
          status: state.status,
          onlyGaps: state.onlyGaps,
          view: state.view,
          collapsedGroups: state.collapsedGroups,
          collapsedRoots: state.collapsedRoots,
        })
      );
    } catch (error) {
      /* A surface that cannot remember a filter still works. */
    }
  }

  /* ── transport ────────────────────────────────────────────────────── */

  async function api(path, params) {
    const url = new URL(path, window.location.origin);
    Object.entries(params || {}).forEach(([key, value]) => url.searchParams.set(key, value));
    const response = await fetch(url, {
      headers: { "X-Docs-Studio-Token": TOKEN },
      cache: "no-store",
    });
    let payload = null;
    try {
      payload = await response.json();
    } catch (error) {
      throw new Error(`The server answered ${response.status} with something that is not JSON.`);
    }
    if (!response.ok || payload.ok === false) {
      throw new Error(payload.detail || payload.error || `The server answered ${response.status}.`);
    }
    return payload;
  }

  // A save is the one request whose non-2xx answers are the point: a refusal and
  // a gate both carry the reasons in the body. So this returns the payload
  // rather than throwing, and only a transport failure is an exception.
  async function postSave(body) {
    const response = await fetch(new URL("/api/file", window.location.origin), {
      method: "POST",
      headers: {
        "X-Docs-Studio-Token": TOKEN,
        "Content-Type": "application/json",
      },
      cache: "no-store",
      body: JSON.stringify(body),
    });
    try {
      return await response.json();
    } catch (error) {
      throw new Error(`The server answered ${response.status} with something that is not JSON.`);
    }
  }

  /* ── helpers ──────────────────────────────────────────────────────── */

  function node(tag, className, text) {
    const element = document.createElement(tag);
    if (className) element.className = className;
    if (text !== undefined && text !== null && text !== "") element.textContent = String(text);
    return element;
  }

  function chip(text, tone) {
    const span = node("span", `chip chip--tone-${tone || "other"}`, text);
    return span;
  }

  function statusTone(status) {
    return (model && model.status_tones && model.status_tones[status]) || "other";
  }

  function severityTone(severity) {
    const tones = (model && model.severity_tones) || {};
    return tones[String(severity || "").toUpperCase()] || "other";
  }

  function rootByKey(key) {
    return ((model && model.roots) || []).find((root) => root.key === key) || null;
  }

  function activeRoot() {
    return rootByKey(state.root) || (model && model.roots && model.roots[0]) || null;
  }

  function entriesInRoot(root) {
    if (!root || !model) return [];
    const prefix = `${root.path}/`;
    return model.entries.filter((entry) => entry.path.startsWith(prefix));
  }

  function categoryOf(entry, root) {
    const rest = entry.path.slice(root.path.length + 1);
    const cut = rest.indexOf("/");
    return cut === -1 ? "" : rest.slice(0, cut);
  }

  function categoryLabel(key) {
    if (!key) return "Documents";
    return key
      .replace(/[_-]+/g, " ")
      .replace(/\b\w/g, (character) => character.toUpperCase());
  }

  function matches(entry) {
    if (state.severity && entry.severity !== state.severity) return false;
    if (state.status && entry.status !== state.status) return false;
    if (state.onlyGaps && !entry.gap_count) return false;
    const query = state.search.trim().toLowerCase();
    if (!query) return true;
    const haystack = [
      entry.id,
      entry.title,
      entry.path,
      entry.name,
      entry.domain,
      entry.owner_group,
      entry.severity,
      entry.status,
      entry.status_declared,
      entry.summary,
    ]
      .join(" ")
      .toLowerCase();
    return query.split(/\s+/).every((term) => haystack.includes(term));
  }

  function visibleEntries() {
    return entriesInRoot(activeRoot()).filter(matches);
  }

  function hoverSummary(entry) {
    // What an author here needs at a glance, which is not what ArchPort showed:
    // the reasons this entity cannot be adopted yet.
    const lines = [entry.title || entry.name, entry.path];
    if (entry.status) {
      lines.push(
        entry.status_declared && entry.status_declared !== entry.status
          ? `Status: ${entry.status} (declared ${entry.status_declared})`
          : `Status: ${entry.status}`
      );
    }
    if (entry.owner_group) lines.push(`Owner: ${entry.owner_group}`);
    if (entry.kind === "entity") {
      lines.push(
        entry.gap_count
          ? `${entry.gap_count} adoption gap(s): ${entry.gaps.map((gap) => gap.code).join(", ")}`
          : "No gaps for a control record."
      );
    }
    return lines.filter(Boolean).join("\n");
  }

  function toast(message) {
    const existing = document.querySelector(".toast");
    if (existing) existing.remove();
    const element = node("div", "toast", message);
    document.body.appendChild(element);
    window.setTimeout(() => element.remove(), 1900);
  }

  /* ── header facts ─────────────────────────────────────────────────── */

  function renderFacts() {
    const repository = model.repository || {};

    // One badge, and it is the truth about this run rather than decoration: on a
    // protected branch the surface reads and will refuse every write, and the
    // author should learn that here, not from a failed save.
    const writable = model.writable === true;
    el.mode.textContent = writable ? "editing frontmatter" : "read-only";
    el.mode.className = `mode mode--${writable ? "write" : "read"}`;
    el.mode.title = writable
      ? "Saves change files in your working tree. Nothing is committed and nothing is published."
      : model.write_note || "This run cannot write.";

    el.factBranch.textContent = repository.git_available
      ? repository.branch + (repository.protected ? " (protected)" : "")
      : "unknown";
    el.factBranch.className = "mono";
    el.factBranch.parentElement.classList.toggle("fact--warn", repository.protected === true);

    const modified = repository.modified_file_count || 0;
    el.factTree.textContent =
      modified === 0 ? "clean" : `${modified} modified file${modified === 1 ? "" : "s"}`;
    el.factTree.parentElement.classList.toggle("fact--warn", modified > 0);

    el.factSource.textContent =
      model.source === "model" ? model.source_detail : `${model.source_detail} (no build artifact)`;

    const adoption = model.adoption || {};
    const standards = (model.counts || {}).standards || 0;
    el.factAdoption.textContent =
      `${adoption.adopted_standard_count || 0} of ${standards} adopted, ` +
      `${adoption.ready_to_adopt_count || 0} ready, ` +
      `${adoption.blocked_standard_count || 0} blocked`;

    const notes = (model.notes || []).slice();
    notes.push(
      model.writable === true
        ? "A save is a working-tree change. It lands through a commit and a pull request, as before."
        : model.write_note || "This run reads only."
    );
    el.railNote.textContent = notes.join(" ");
  }

  /* ── roots rail ───────────────────────────────────────────────────── */

  function renderRoots() {
    el.rootList.replaceChildren();
    (model.groups || []).forEach((group) => {
      const roots = model.roots.filter((root) => root.group === group);
      if (!roots.length) return;

      const wrapper = node("div", "rootGroup");
      const collapsed = state.collapsedRoots[group] === true;

      const header = node("button", `rootGroup__header${collapsed ? " is-collapsed" : ""}`);
      header.type = "button";
      header.setAttribute("aria-expanded", String(!collapsed));
      header.appendChild(node("span", "caret", "\u25BE"));
      header.appendChild(node("span", null, group));
      header.addEventListener("click", () => {
        state.collapsedRoots[group] = !collapsed;
        savePrefs();
        renderRoots();
      });

      const items = node("div", "rootGroup__items");
      roots.forEach((root) => {
        const button = node("button", "root");
        button.type = "button";
        button.setAttribute("aria-current", String(root.key === state.root));
        button.title =
          `${root.path}\n${root.count} file(s)` +
          (root.gap_count ? `\n${root.gap_count} with adoption gaps` : "");
        button.appendChild(node("span", "root__label", root.label));
        button.appendChild(node("span", "root__count", root.count));
        button.addEventListener("click", () => selectRoot(root.key));
        items.appendChild(button);
      });

      wrapper.appendChild(header);
      wrapper.appendChild(items);
      el.rootList.appendChild(wrapper);
    });
  }

  function selectRoot(key) {
    state.root = key;
    savePrefs();
    renderRoots();
    renderTree();
  }

  /* ── filters ──────────────────────────────────────────────────────── */

  function renderFilters() {
    fillSelect(el.severity, "All severities", model.severities || [], state.severity);
    fillSelect(el.status, "All statuses", (model.policy || {}).statuses || [], state.status);
    el.gaps.checked = state.onlyGaps;
  }

  function fillSelect(select, allLabel, values, selected) {
    select.replaceChildren();
    const all = node("option", null, allLabel);
    all.value = "";
    select.appendChild(all);
    values.forEach((value) => {
      const option = node("option", null, value);
      option.value = value;
      select.appendChild(option);
    });
    select.value = values.includes(selected) ? selected : "";
    if (select.value !== selected) {
      if (select === el.severity) state.severity = select.value;
      if (select === el.status) state.status = select.value;
    }
  }

  /* ── tree ─────────────────────────────────────────────────────────── */

  function renderTree() {
    const root = activeRoot();
    el.tree.replaceChildren();
    if (!root) return;

    const entries = visibleEntries();
    const total = entriesInRoot(root).length;
    const withGaps = entries.filter((entry) => entry.gap_count).length;
    el.summary.textContent =
      `${entries.length} of ${total} shown` + (withGaps ? `, ${withGaps} with adoption gaps` : "");

    if (!entries.length) {
      el.tree.appendChild(
        node("p", "empty", "Nothing in this root matches the search and filters.")
      );
      return;
    }

    const groups = new Map();
    entries.forEach((entry) => {
      const key = categoryOf(entry, root);
      if (!groups.has(key)) groups.set(key, []);
      groups.get(key).push(entry);
    });

    const keys = Array.from(groups.keys()).sort();
    const showHeaders = keys.length > 1 || (keys.length === 1 && keys[0] !== "");

    keys.forEach((key) => {
      const wrapper = node("div", "group");
      const collapseKey = `${root.key}/${key}`;
      const collapsed = state.collapsedGroups[collapseKey] === true;

      if (showHeaders) {
        const header = node("button", `group__header${collapsed ? " is-collapsed" : ""}`);
        header.type = "button";
        header.setAttribute("aria-expanded", String(!collapsed));
        header.appendChild(node("span", "caret", "\u25BE"));
        header.appendChild(node("span", null, categoryLabel(key)));
        header.appendChild(node("span", "group__count", groups.get(key).length));
        header.addEventListener("click", () => {
          state.collapsedGroups[collapseKey] = !collapsed;
          savePrefs();
          renderTree();
        });
        wrapper.appendChild(header);
      }

      const items = node("div", "group__items");
      groups.get(key).forEach((entry) => items.appendChild(rowFor(entry)));
      wrapper.appendChild(items);
      el.tree.appendChild(wrapper);
    });
  }

  function rowFor(entry) {
    const button = node("button", "row");
    button.type = "button";
    button.dataset.path = entry.path;
    button.setAttribute("aria-current", String(entry.path === state.path));
    button.title = hoverSummary(entry);

    const top = node("span", "row__top");
    if (entry.id) top.appendChild(node("span", "row__id", entry.id));
    if (entry.severity) top.appendChild(chip(entry.severity, severityTone(entry.severity)));
    if (entry.status) top.appendChild(chip(entry.status, statusTone(entry.status)));
    if (entry.kind !== "entity") {
      const kind = node("span", "chip chip--kind", "not in model");
      kind.title =
        "The model does not carry this file, so it is listed from the tree with its authored title.";
      top.appendChild(kind);
    }
    if (entry.gap_count) {
      top.appendChild(node("span", "row__spacer"));
      const badge = node("span", "gapBadge", `${entry.gap_count} gap${entry.gap_count === 1 ? "" : "s"}`);
      top.appendChild(badge);
    }

    button.appendChild(top);
    button.appendChild(node("span", "row__title", entry.title || entry.name));
    button.addEventListener("click", () => openPath(entry.path));
    return button;
  }

  function markSelection() {
    el.tree.querySelectorAll(".row").forEach((row) => {
      row.setAttribute("aria-current", String(row.dataset.path === state.path));
    });
  }

  /* ── document ─────────────────────────────────────────────────────── */

  async function openPath(path, options) {
    if (!path) return;
    if (!(options && options.keepDraft) && !confirmDiscard()) return;
    const entry = entryForPath(path) || {};
    try {
      const document_ = await api("/api/file", { path, collection: entry.collection || "" });
      if (path !== state.path) {
        state.draft = {};
        state.outcome = null;
      }
      state.path = path;
      markSelection();
      updateHash();
      renderDocument(document_);
    } catch (error) {
      showError(error.message);
    }
  }

  function entryForPath(path) {
    return (model.entries || []).find((entry) => entry.path === path) || null;
  }

  function renderDocument(doc) {
    if (!doc) return;
    const first = state.doc === null || state.doc.path !== doc.path;
    state.doc = doc;
    const entry = entryForPath(doc.path) || {};
    el.overview.hidden = true;
    el.document.hidden = false;
    el.document.replaceChildren();

    el.document.appendChild(documentHead(doc, entry));

    const body = node("div", "docBody");
    body.appendChild(panels(doc, entry));
    body.appendChild(editor(doc));
    body.appendChild(viewSwitch());

    const prose = node("div", "prose");
    prose.hidden = state.view !== "rendered";
    // Server-rendered from markdown with every authored character escaped.
    prose.innerHTML = doc.html;
    body.appendChild(prose);

    const source = node("pre", "source", doc.text);
    source.hidden = state.view !== "source";
    body.appendChild(source);

    body.appendChild(documentFoot(doc));
    el.document.appendChild(body);

    const bar = actionBar(doc);
    if (bar) el.document.appendChild(bar);
    // Only on arrival. A re-render after a save should leave the reader where
    // the save left them, beside the field they just changed.
    if (first) el.document.parentElement.scrollTop = 0;
  }

  function documentHead(doc, entry) {
    const head = node("header", "docHead");
    if (entry.id || doc.entity_id) head.appendChild(node("span", "docHead__id", entry.id || doc.entity_id));
    head.appendChild(node("h2", "docHead__title", entry.title || doc.name));

    const chips = node("div", "docHead__chips");
    if (entry.severity) chips.appendChild(chip(entry.severity, severityTone(entry.severity)));
    if (entry.status) chips.appendChild(chip(entry.status, statusTone(entry.status)));
    const count = changedKeys().length;
    if (count) {
      chips.appendChild(
        node("span", "chip chip--dirty", `${count} unsaved change${count === 1 ? "" : "s"}`)
      );
    }
    head.appendChild(chips);

    const pathRow = node("div", "docPath");
    pathRow.appendChild(node("code", null, doc.path));
    const copy = node("button", "button button--quiet", "Copy path");
    copy.type = "button";
    copy.addEventListener("click", () => copyPath(doc.path));
    pathRow.appendChild(copy);
    pathRow.appendChild(
      node("span", null, `${doc.line_count} lines, ${doc.byte_count} bytes`)
    );
    head.appendChild(pathRow);
    return head;
  }

  function copyPath(path) {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(path).then(
        () => toast("Path copied."),
        () => toast("Copying was refused. Select the path to copy it.")
      );
      return;
    }
    toast("This browser offers no clipboard. Select the path to copy it.");
  }

  function panels(doc, entry) {
    const row = node("div", "panelRow");

    if (entry.status) {
      const panel = node("section", "panel");
      panel.appendChild(node("h3", null, "Lifecycle status"));
      const line = node("div", "statusLine");
      line.appendChild(chip(entry.status, statusTone(entry.status)));
      const declared = entry.status_declared;
      if (declared && declared !== entry.status) {
        line.appendChild(node("span", "statusLine__note", `declared ${declared}`));
      } else if (!declared) {
        line.appendChild(node("span", "statusLine__note", "nothing declared"));
      }
      panel.appendChild(line);
      if (declared && declared !== entry.status) {
        panel.appendChild(
          node(
            "p",
            "translated",
            `The author wrote ${declared}, which is not part of the governed vocabulary and ` +
              `was translated to ${entry.status}. Only ${
                (model.policy || {}).adopted_status || "the adopted status"
              } is published as an asserted control, so this entity is not one.`
          )
        );
      } else if (!declared) {
        panel.appendChild(
          node(
            "p",
            "translated",
            `No status is declared in the file, so the default ${entry.status} applies.`
          )
        );
      }
      row.appendChild(panel);
    }

    if (entry.kind === "entity") {
      const panel = node("section", "panel");
      panel.appendChild(node("h3", null, "Gaps for a control record"));
      const gaps = node("div", `gaps${entry.gap_count ? "" : " gaps--clear"}`);
      if (!entry.gap_count) {
        const item = node("div", "gaps__item");
        item.appendChild(node("span", "gaps__code", "none"));
        item.appendChild(
          node("span", "gaps__message", "Nothing stands in the way of adopting this.")
        );
        gaps.appendChild(item);
      } else {
        entry.gaps.forEach((gap) => {
          const item = node("div", "gaps__item");
          item.appendChild(node("span", "gaps__code", gap.code));
          // Each gap names the field that closes it, so the list of what blocks
          // adoption is also the way to the fix. The mapping comes from the
          // server; a gap it does not map stays plain text rather than guessing.
          const target = formFor(doc.collection).blocker_field[gap.code];
          if (target && doc.editable) {
            const jump = node("button", "gaps__jump", gap.message);
            jump.type = "button";
            jump.title = `Go to ${target}`;
            jump.addEventListener("click", () => focusField(target));
            item.appendChild(jump);
          } else {
            item.appendChild(node("span", "gaps__message", gap.message));
          }
          gaps.appendChild(item);
        });
      }
      panel.appendChild(gaps);
      row.appendChild(panel);
    }

    const composition = compositionPanel(doc);
    if (composition) row.appendChild(composition);
    return row;
  }

  function compositionPanel(doc) {
    const chunks = doc.chunk_ids || [];
    const includes = doc.include_paths || [];
    const unresolved = doc.unresolved || [];
    if (!chunks.length && !includes.length && !unresolved.length && doc.expanded) return null;

    const panel = node("section", "panel");
    panel.appendChild(node("h3", null, "Composition"));
    if (chunks.length) {
      panel.appendChild(
        node("p", "translated", `Composed from ${chunks.length} chunk(s): ${chunks.join(", ")}`)
      );
    }
    if (includes.length) {
      panel.appendChild(
        node("p", "translated", `Includes ${includes.length} fragment(s): ${includes.join(", ")}`)
      );
    }
    if (!doc.expanded && doc.expansion_note) {
      panel.appendChild(node("p", "notice", doc.expansion_note));
    }
    unresolved.forEach((problem) => {
      panel.appendChild(
        node(
          "p",
          "notice",
          `Unresolved directive (${problem}). The quality gate refuses an unresolved marker, ` +
            "so the next build would fail on this."
        )
      );
    });
    return panel;
  }

  /* ── the form ─────────────────────────────────────────────────────────
   *
   * The model's fields, grouped, generated from what the server declared. This
   * is the primary surface: thirteen of the fields the build reads live in
   * frontmatter, and this is where they are changed.
   */

  // The field table for one collection, flattened out of what /api/model sent.
  // Read from the model rather than from the document so a file read stays a
  // file read: the table and the vocabularies are corpus-wide and arrive once.
  function formFor(collection) {
    const form = model.form || {};
    const slice = (form.collections || {})[collection] || {};
    return {
      fields: slice.fields || [],
      groups: slice.groups || [],
      id_key: slice.id_key || "",
      unread_keys: form.unread_keys || {},
      blocker_field: form.blocker_field || {},
      not_an_entity: form.not_an_entity || "",
    };
  }

  function vocab() {
    return { ...(model.vocabularies || {}), placeholder_owners: model.placeholder_owners || [] };
  }

  function editor(doc) {
    const section = node("section", "editor");
    const form = formFor(doc.collection);
    const fields = form.fields;

    if (!doc.editable || !fields.length) {
      section.appendChild(node("h3", "editor__title", "Fields"));
      section.appendChild(
        node(
          "p",
          "notice",
          doc.why_not_editable || form.not_an_entity || "This file has no editable fields."
        )
      );
      if (doc.frontmatter_error) {
        section.appendChild(node("p", "error", doc.frontmatter_error));
      }
      if ((doc.frontmatter || []).length) {
        section.appendChild(authoredList(doc));
      }
      return section;
    }

    const head = node("div", "editor__head");
    head.appendChild(node("h3", "editor__title", "Fields the build reads"));
    head.appendChild(
      node(
        "p",
        "editor__note",
        "Only the keys you change are rewritten. Everything else in the file, including its " +
          "formatting, is left exactly as it is."
      )
    );
    section.appendChild(head);

    if (state.outcome) section.appendChild(verdict(state.outcome));

    form.groups.forEach((group) => {
      const inGroup = fields.filter((field) => field.group === group);
      if (!inGroup.length) return;
      const set = node("fieldset", "formGroup");
      set.appendChild(node("legend", null, group));
      inGroup.forEach((field) => set.appendChild(control(doc, field)));
      section.appendChild(set);
    });

    // Keys the file declares that the build never reads. Said plainly rather
     // than offered as a control, because a field that changes nothing is worse
     // than a missing one: it looks like work.
    const authored = new Set((doc.frontmatter || []).map((item) => item.key));
    Object.entries(form.unread_keys).forEach(([key, why]) => {
      if (authored.has(key)) section.appendChild(node("p", "editor__note", `${key}: ${why}`));
    });
    return section;
  }

  function authoredList(doc) {
    const list = node("dl", "meta");
    (doc.frontmatter || []).forEach((field) => {
      list.appendChild(node("dt", null, field.key));
      const value = node("dd", null, field.value || "\u2014");
      if (field.note) value.appendChild(node("span", "meta__note", field.note));
      list.appendChild(value);
    });
    return list;
  }

  // The value a control should show: the draft if it has been touched, the
  // file's value otherwise.
  function shown(doc, key) {
    if (Object.prototype.hasOwnProperty.call(state.draft, key)) return state.draft[key];
    return (doc.values || {})[key];
  }

  function edit(key, value) {
    const original = (state.doc.values || {})[key];
    if (same(original, value)) delete state.draft[key];
    else state.draft[key] = value;
  }

  function same(left, right) {
    if (Array.isArray(left) || Array.isArray(right)) {
      const a = Array.isArray(left) ? left : left === null || left === undefined ? [] : [left];
      const b = Array.isArray(right) ? right : right === null || right === undefined ? [] : [right];
      return a.length === b.length && a.every((item, index) => String(item) === String(b[index]));
    }
    const a = left === null || left === undefined ? "" : left;
    const b = right === null || right === undefined ? "" : right;
    if (typeof a === "boolean" || typeof b === "boolean") return Boolean(a) === Boolean(b);
    return String(a) === String(b);
  }

  function changedKeys() {
    return Object.keys(state.draft);
  }

  function control(doc, field) {
    const wrapper = node("div", `formRow${field.wide ? " formRow--wide" : ""}`);
    wrapper.dataset.field = field.key;

    const label = node("label", "formRow__label", field.label);
    const id = `f_${field.key}`;
    label.htmlFor = id;
    wrapper.appendChild(label);

    const value = shown(doc, field.key);
    let input = null;

    if (field.control === "select") {
      input = node("select", "field__control");
      const all = (vocab()[field.vocabulary] || []).slice();
      // A value already in the file that is outside the vocabulary stays
      // selectable. Silently dropping it would make the form lie about the file.
      if (value && !all.includes(String(value))) all.push(String(value));
      if (!field.closed || !value) all.unshift("");
      all.forEach((option) => {
        const item = node("option", null, option || "\u2014 not set \u2014");
        item.value = option;
        item.selected = String(value || "") === option;
        input.appendChild(item);
      });
      input.addEventListener("change", () => {
        edit(field.key, input.value);
        redraw(field.key);
      });
    } else if (field.control === "boolean") {
      input = node("input");
      input.type = "checkbox";
      input.className = "formRow__check";
      input.checked = Boolean(value);
      input.addEventListener("change", () => {
        edit(field.key, input.checked);
        redraw(field.key);
      });
    } else if (field.control === "list") {
      input = tokens(field, Array.isArray(value) ? value : value ? [value] : []);
    } else if (field.control === "textarea") {
      input = node("textarea", "field__control field__control--tall");
      input.value = value === null || value === undefined ? "" : String(value);
      input.rows = 3;
      input.addEventListener("input", () => {
        edit(field.key, input.value);
        grow(input);
        redraw(field.key);
      });
      window.setTimeout(() => grow(input), 0);
    } else {
      input = node("input", "field__control");
      input.type = "text";
      input.autocomplete = "off";
      input.spellcheck = false;
      input.value = value === null || value === undefined ? "" : String(value);
      if (field.vocabulary) input.setAttribute("list", listFor(field.vocabulary));
      input.addEventListener("input", () => {
        edit(field.key, input.value);
        redraw(field.key);
      });
    }

    input.id = id;
    if (state.saving) input.disabled = true;
    const holder = node("div", "formRow__control");
    holder.appendChild(input);
    if (field.help) holder.appendChild(node("p", "formRow__help", field.help));
    notes(doc, field).forEach((line) => holder.appendChild(line));
    wrapper.appendChild(holder);
    if (Object.prototype.hasOwnProperty.call(state.draft, field.key)) {
      wrapper.classList.add("formRow--dirty");
    }
    return wrapper;
  }

  function grow(area) {
    area.style.height = "auto";
    area.style.height = `${Math.min(area.scrollHeight + 2, 420)}px`;
  }

  // A list-valued field. Chips for what is there, one input for what to add,
  // because `evidence_types: [Config, Log]` is a set of tokens and typing it as
  // one comma-joined string is how a stray bracket gets into the file.
  function tokens(field, values) {
    const box = node("div", "tokens");
    const current = values.slice();

    const commit = (next) => {
      edit(field.key, next);
      redraw(field.key);
    };

    current.forEach((item, index) => {
      const chipEl = node("span", "token", String(item));
      const drop = node("button", "token__drop", "\u00d7");
      drop.type = "button";
      drop.title = `Remove ${item}`;
      drop.setAttribute("aria-label", `Remove ${item}`);
      drop.addEventListener("click", () => {
        const next = current.slice();
        next.splice(index, 1);
        commit(next);
      });
      chipEl.appendChild(drop);
      box.appendChild(chipEl);
    });

    const input = node("input", "tokens__input");
    input.type = "text";
    input.autocomplete = "off";
    input.spellcheck = false;
    input.placeholder = current.length ? "add another" : "type a value, then Enter";
    if (field.vocabulary) input.setAttribute("list", listFor(field.vocabulary));
    const add = () => {
      const raw = input.value.trim().replace(/,$/, "").trim();
      if (!raw) return;
      if (current.some((item) => String(item) === raw)) {
        input.value = "";
        return;
      }
      commit(current.concat([raw]));
    };
    input.addEventListener("keydown", (event) => {
      if (event.key === "Enter" || event.key === ",") {
        event.preventDefault();
        add();
      } else if (event.key === "Backspace" && !input.value && current.length) {
        commit(current.slice(0, -1));
      }
    });
    input.addEventListener("blur", add);
    box.appendChild(input);
    return box;
  }

  // Warnings shown while typing. Every one of them checks the same list the
  // server checks; none of them decides anything.
  function notes(doc, field) {
    const out = [];
    const value = shown(doc, field.key);
    const lists = vocab();

    if (field.vocabulary === "principle_ids") {
      const items = Array.isArray(value) ? value : value ? [value] : [];
      const known = lists.principle_ids || [];
      const unknown = items.filter((item) => !known.includes(String(item)));
      if (unknown.length) {
        out.push(
          node(
            "p",
            "formRow__refuse",
            `${unknown.join(", ")} is not a principle in this corpus. A reference to nothing ` +
              "fails the quality gate, so this save would be refused."
          )
        );
      }
    }

    if (field.key === "owner" && value) {
      const placeholders = lists.placeholder_owners || [];
      if (placeholders.some((item) => String(item).toLowerCase() === String(value).trim().toLowerCase())) {
        out.push(
          node(
            "p",
            "formRow__warn",
            `${value} is a placeholder, not a group that can answer for this. It blocks adoption.`
          )
        );
      }
    }

    if (field.key === "status" && String(value || "") === adoptedStatus()) {
      const blockers = ((entryForPath(doc.path) || {}).gaps || []).length;
      const pending = changedKeys().filter((key) => key !== "status").length;
      if (blockers && !pending) {
        out.push(
          node(
            "p",
            "formRow__refuse",
            `${blockers} blocker${blockers === 1 ? "" : "s"} above. Saving this will be refused ` +
              "until they are closed."
          )
        );
      } else if (blockers && pending) {
        out.push(
          node(
            "p",
            "formRow__warn",
            "The blockers above were read before your unsaved edits. Save will check them again."
          )
        );
      }
    }
    return out;
  }

  function adoptedStatus() {
    return (model.policy || {}).adopted_status || "Adopted";
  }

  // Datalists are built once per vocabulary and shared by every control that
  // wants one, so a corpus of 700 principle ids is in the document once.
  function listFor(name) {
    const id = `dl_${name}`;
    if (!document.getElementById(id)) {
      const list = node("datalist");
      list.id = id;
      (vocab()[name] || []).forEach((value) => {
        const option = node("option");
        option.value = value;
        list.appendChild(option);
      });
      el.datalists.appendChild(list);
    }
    return id;
  }

  // Re-render in place, keeping the caret. Only the token editor and the
  // controls whose notes depend on another field need the whole form back, so a
  // plain keystroke redraws the head and the action bar and nothing else.
  function redraw(key) {
    const doc = state.doc;
    if (!doc) return;
    const active = document.activeElement;
    const heavy = key === "status" || fieldOf(doc, key).control === "list";
    if (heavy) {
      const caret = active && active.value !== undefined ? active.selectionStart : null;
      renderDocument(doc);
      restore(key, caret);
      return;
    }
    refreshHead(doc);
    refreshBar(doc);
    const row = el.document.querySelector(`[data-field="${key}"]`);
    if (row) {
      row.classList.toggle(
        "formRow--dirty",
        Object.prototype.hasOwnProperty.call(state.draft, key)
      );
    }
  }

  function fieldOf(doc, key) {
    return formFor(doc.collection).fields.find((field) => field.key === key) || {};
  }

  function restore(key, caret) {
    const target = document.getElementById(`f_${key}`);
    if (!target) return;
    const input = target.classList.contains("tokens")
      ? target.querySelector(".tokens__input")
      : target;
    if (!input || !input.focus) return;
    input.focus();
    if (caret !== null && input.setSelectionRange) {
      try {
        input.setSelectionRange(caret, caret);
      } catch (error) {
        /* a select has no caret */
      }
    }
  }

  function refreshHead(doc) {
    const head = el.document.querySelector(".docHead");
    if (head) head.replaceWith(documentHead(doc, entryForPath(doc.path) || {}));
  }

  function refreshBar(doc) {
    const bar = el.document.querySelector(".actionBar");
    const next = actionBar(doc);
    if (bar && next) bar.replaceWith(next);
    else if (bar) bar.remove();
    else if (next) el.document.appendChild(next);
  }

  function focusField(key) {
    const row = el.document.querySelector(`[data-field="${key}"]`);
    if (!row) return;
    row.scrollIntoView({ block: "center", behavior: "smooth" });
    restore(key, null);
    row.classList.add("formRow--sought");
    window.setTimeout(() => row.classList.remove("formRow--sought"), 1400);
  }

  /* ── saving, and the three verdicts ───────────────────────────────── */

  function actionBar(doc) {
    if (!doc.editable) return null;
    const bar = node("div", "actionBar");
    const count = changedKeys().length;

    const writable = model.writable === true;
    const said = node("p", "actionBar__state");
    if (state.saving) said.textContent = "Saving\u2026";
    else if (!writable) said.textContent = model.write_note || "This run cannot write.";
    else if (!count) said.textContent = "No changes to save.";
    else {
      said.textContent = `${count} field${count === 1 ? "" : "s"} changed: ${changedKeys().join(", ")}.`;
    }
    bar.appendChild(said);

    const revert = node("button", "button button--quiet", "Discard changes");
    revert.type = "button";
    revert.disabled = !count || state.saving;
    revert.addEventListener("click", () => {
      state.draft = {};
      state.outcome = null;
      renderDocument(doc);
    });
    bar.appendChild(revert);

    const commit = node("button", "button button--primary", "Save to working tree");
    commit.type = "button";
    commit.disabled = !count || state.saving || !writable;
    commit.title = "Ctrl+S. Writes this file and nothing else. Nothing is committed.";
    commit.addEventListener("click", () => save());
    bar.appendChild(commit);
    return bar;
  }

  async function save() {
    const doc = state.doc;
    if (!doc || state.saving || !changedKeys().length) return;
    state.saving = true;
    state.outcome = null;
    renderDocument(doc);
    let outcome = null;
    try {
      outcome = await postSave({
        path: doc.path,
        frontmatter: state.draft,
        expected_sha256: doc.sha256,
      });
    } catch (error) {
      outcome = { verdict: "refused", error: "transport", detail: error.message };
    }
    state.saving = false;
    state.outcome = outcome;

    if (outcome.verdict !== "saved") {
      // Nothing was written, so the draft stays exactly as it was. A refusal
      // that also discarded the author's typing would be the worst of both.
      renderDocument(doc);
      return;
    }

    state.draft = {};
    // Reload the model so status, gaps and the adoption count come from the
    // re-read the build would do rather than from what was posted. The saved
    // document itself came back with the response, already re-read from disk.
    try {
      model = await api("/api/model");
      renderFacts();
      renderRoots();
      renderFilters();
      renderTree();
      markSelection();
    } catch (error) {
      /* the save landed; a stale list is not worth losing the verdict over */
    }
    renderDocument(outcome.document || doc);
  }

  // One block, three tones. Refused and gated look alike on purpose -- both
  // wrote nothing -- and differ in what they say and what they offer.
  function verdict(outcome) {
    const kind = outcome.verdict || "refused";
    const panel = node("section", `verdict verdict--${kind}`);

    const head = node("div", "verdict__head");
    head.appendChild(
      node(
        "span",
        "verdict__tag",
        kind === "saved" ? "Saved" : kind === "gated" ? "Not adopted" : "Refused"
      )
    );
    head.appendChild(node("p", "verdict__detail", outcome.detail || ""));
    const close = node("button", "verdict__close", "\u00d7");
    close.type = "button";
    close.title = "Dismiss";
    close.setAttribute("aria-label", "Dismiss");
    close.addEventListener("click", () => {
      state.outcome = null;
      renderDocument(state.doc);
    });
    head.appendChild(close);
    panel.appendChild(head);

    if ((outcome.blockers || []).length) {
      panel.appendChild(
        node("p", "verdict__lede", `What has to be true first, from the same check the build runs:`)
      );
      const list = node("div", "gaps");
      outcome.blockers.forEach((blocker) => {
        const item = node("div", "gaps__item");
        item.appendChild(node("span", "gaps__code", blocker.code));
        const target = formFor(state.doc.collection).blocker_field[blocker.code];
        if (target) {
          const jump = node("button", "gaps__jump", blocker.message);
          jump.type = "button";
          jump.addEventListener("click", () => focusField(target));
          item.appendChild(jump);
        } else {
          item.appendChild(node("span", "gaps__message", blocker.message));
        }
        list.appendChild(item);
      });
      panel.appendChild(list);
    }

    // A gate keeps the author's other edits: it offers the status that would
    // save instead of asking them to retype anything.
    if (kind === "gated" && outcome.alternative_status) {
      const row = node("p", "verdict__lede");
      row.appendChild(
        node("span", null, `Your other edits are still here. To keep them, save as `)
      );
      const swap = node("button", "gaps__jump", outcome.alternative_status);
      swap.type = "button";
      swap.addEventListener("click", () => {
        edit("status", outcome.alternative_status);
        state.outcome = null;
        renderDocument(state.doc);
        focusField("status");
      });
      row.appendChild(swap);
      row.appendChild(node("span", null, " instead."));
      panel.appendChild(row);
    }

    const findings = outcome.findings || [];
    if (findings.length) {
      panel.appendChild(
        node(
          "p",
          "verdict__lede",
          kind === "saved"
            ? `${findings.length} finding${findings.length === 1 ? "" : "s"} left on this file. ` +
              "That is your work list, not an error: the save landed."
            : "Findings against this file:"
        )
      );
      const list = node("div", "gaps");
      findings.forEach((finding) => {
        const item = node("div", "gaps__item");
        item.appendChild(node("span", "gaps__code", finding.code));
        item.appendChild(node("span", "gaps__message", finding.message));
        list.appendChild(item);
      });
      panel.appendChild(list);
    }

    if (kind === "saved") {
      panel.appendChild(
        node(
          "p",
          "verdict__note",
          "This changed a file in your working tree and nothing else. No git state was " +
            "touched and nothing is published: review the diff, commit, and open a pull " +
            "request as before."
        )
      );
    }
    (outcome.notes || []).forEach((line) => {
      panel.appendChild(node("p", "verdict__note", line));
    });
    if (outcome.checked_against) {
      panel.appendChild(node("p", "verdict__note", `Checked against ${outcome.checked_against}.`));
    }
    return panel;
  }

  function viewSwitch() {
    const wrapper = node("div", "viewSwitch");
    [
      ["rendered", "Rendered"],
      ["source", "Source"],
    ].forEach(([value, label]) => {
      const button = node("button", "viewSwitch__button", label);
      button.type = "button";
      button.setAttribute("aria-pressed", String(state.view === value));
      button.addEventListener("click", () => {
        state.view = value;
        savePrefs();
        if (state.doc) renderDocument(state.doc);
      });
      wrapper.appendChild(button);
    });
    wrapper.appendChild(node("span", "viewSwitch__spacer"));
    wrapper.appendChild(
      node(
        "span",
        "list__summary",
        state.view === "rendered"
          ? "Directives are expanded, so this is what the build will publish."
          : "The bytes on disk, directives unexpanded."
      )
    );
    return wrapper;
  }

  function documentFoot(doc) {
    const foot = node("p", "docFoot");
    foot.appendChild(
      node("span", null, "A save changes this file in your working tree and nothing else. Run ")
    );
    foot.appendChild(node("code", null, "python scripts/verify.py"));
    foot.appendChild(
      node(
        "span",
        null,
        ", then commit. The change reaches readers through a pull request with a " +
          "fingerprint-bound approval."
      )
    );
    const digest = node("p", "list__summary", `sha256 ${doc.sha256}`);
    const wrapper = node("div");
    wrapper.appendChild(foot);
    wrapper.appendChild(digest);
    return wrapper;
  }

  function showError(message) {
    el.overview.hidden = true;
    el.document.hidden = false;
    el.document.replaceChildren(node("p", "error", message));
    state.doc = null;
  }

  /* ── overview ─────────────────────────────────────────────────────── */

  function renderOverview() {
    el.document.hidden = true;
    el.overview.hidden = false;
    el.overview.replaceChildren();

    const adoption = model.adoption || {};
    const policy = model.policy || {};
    const counts = model.counts || {};

    el.overview.appendChild(node("h2", null, "The adoption position"));
    el.overview.appendChild(
      node(
        "p",
        "overview__lede",
        `${counts.standards || 0} standards, ${counts.principles || 0} principles and ` +
          `${counts.patterns || 0} patterns, read from ${model.source_detail}. Only content whose ` +
          `status resolves to ${policy.adopted_status} is published as an asserted control. ` +
          "Pick a root on the left to browse, or open a standard to see its text beside what " +
          "still blocks it."
      )
    );

    el.overview.appendChild(statusSection(adoption, policy));
    el.overview.appendChild(blockerSection(adoption));
    el.overview.appendChild(readySection(adoption));
    el.overview.appendChild(usageSection());
  }

  function statusSection(adoption, policy) {
    const section = node("section");
    section.appendChild(node("h3", null, "Status by collection"));
    const breakdown = node("div", "breakdown");
    const statuses = policy.statuses || [];

    Object.entries(adoption.collections || {}).forEach(([collection, summary]) => {
      const row = node("div", "breakdown__row");
      row.appendChild(node("span", "breakdown__name", collection));
      const bar = node("div", "bar");
      const total = summary.total || 0;
      statuses.forEach((status) => {
        const value = (summary.by_status || {})[status] || 0;
        if (!value) return;
        const share = total ? (value / total) * 100 : 0;
        const part = node("span", `bar__part bar__part--tone-${statusTone(status)}`);
        part.style.setProperty("--part-width", `${share}%`);
        part.title = `${value} ${status}`;
        if (share > 9) part.textContent = String(value);
        bar.appendChild(part);
      });
      row.appendChild(bar);
      breakdown.appendChild(row);
    });

    section.appendChild(breakdown);

    const legend = node("div", "legend");
    statuses.forEach((status) => {
      const item = node("span", "legend__item");
      item.appendChild(chip(status, statusTone(status)));
      legend.appendChild(item);
    });
    section.appendChild(legend);
    return section;
  }

  function blockerSection(adoption) {
    const section = node("section");
    section.appendChild(node("h3", null, "What blocks adoption, across the corpus"));
    const codes = Object.entries(adoption.blocker_codes || {}).sort((a, b) => b[1] - a[1]);
    if (!codes.length) {
      section.appendChild(node("p", "overview__lede", "Nothing. Every standard is fit to adopt."));
      return section;
    }
    const table = document.createElement("table");
    const head = document.createElement("thead");
    const headRow = document.createElement("tr");
    ["Blocker", "Standards"].forEach((label, index) => {
      const cell = node("th", index ? "align-right" : null, label);
      headRow.appendChild(cell);
    });
    head.appendChild(headRow);
    table.appendChild(head);
    const body = document.createElement("tbody");
    codes.forEach(([code, count]) => {
      const row = document.createElement("tr");
      row.appendChild(node("td", "codeName", code));
      row.appendChild(node("td", "align-right numeric", count));
      body.appendChild(row);
    });
    table.appendChild(body);
    section.appendChild(table);
    section.appendChild(
      node(
        "p",
        "overview__lede",
        "These are advisory while an entity is not adopted, and errors that fail the build the " +
          "moment it is. Filter the list to the entities that carry them with the checkbox above."
      )
    );
    return section;
  }

  function readySection(adoption) {
    const section = node("section");
    const ready = adoption.ready_to_adopt || [];
    section.appendChild(node("h3", null, `Ready to adopt (${ready.length})`));
    if (!ready.length) {
      section.appendChild(
        node(
          "p",
          "overview__lede",
          "No standard currently passes every adopted-only check, so none can be adopted without work."
        )
      );
      return section;
    }
    const list = node("div", "pillList");
    ready.forEach((id) => {
      const pill = node("button", "pill", id);
      pill.type = "button";
      pill.addEventListener("click", () => openById(id));
      list.appendChild(pill);
    });
    section.appendChild(list);
    return section;
  }

  function usageSection() {
    const section = node("section");
    section.appendChild(node("h3", null, "Using this view"));
    const list = document.createElement("ul");
    [
      "Press / to search the selected root by id, title, owner or path.",
      "Arrow up and down move through the list; the document opens as you go.",
      "A link like #SEC-01 opens that standard directly, in whichever root holds it.",
      "Refresh re-reads the working tree, so an edit made in your editor shows up here.",
    ].forEach((text) => {
      const item = document.createElement("li");
      item.textContent = text;
      list.appendChild(item);
    });
    section.appendChild(list);
    return section;
  }

  /* ── deep links ───────────────────────────────────────────────────── */

  function updateHash() {
    const hash = `#root=${encodeURIComponent(state.root)}&path=${encodeURIComponent(state.path)}`;
    if (window.location.hash !== hash) {
      applyingHash = true;
      window.history.replaceState(null, "", hash);
      applyingHash = false;
    }
  }

  function parseHash() {
    const raw = window.location.hash.replace(/^#/, "");
    if (!raw) return null;
    if (!raw.includes("=")) {
      // `#SEC-01`, the short form worth pasting into a ticket. Anything else
      // bare is left alone, so a stray fragment does not read as a lookup that
      // then reports the corpus does not contain it.
      const bare = decodeURIComponent(raw).trim().toUpperCase();
      return ID_PATTERN.test(bare) ? { id: bare } : null;
    }
    const params = new URLSearchParams(raw);
    return {
      root: params.get("root") || "",
      path: params.get("path") || "",
      id: (params.get("standard") || params.get("id") || "").toUpperCase(),
    };
  }

  function rootHolding(path, preferred) {
    const preferredRoot = rootByKey(preferred);
    if (preferredRoot && path.startsWith(`${preferredRoot.path}/`)) return preferredRoot.key;
    // Declaration order puts the collection roots before their domain filters,
    // so the first match is the widest root that holds the file. ArchPort needed
    // a ranking heuristic here because it had legacy copies of the same
    // standard; the model's source_path makes this a lookup.
    const found = (model.roots || []).find((root) => path.startsWith(`${root.path}/`));
    return found ? found.key : state.root;
  }

  function openById(id) {
    const entry = (model.entries || []).find(
      (candidate) => (candidate.id || "").toUpperCase() === id
    );
    if (!entry) {
      toast(`Nothing in the corpus is called ${id}.`);
      return;
    }
    selectRoot(rootHolding(entry.path, state.root));
    openPath(entry.path);
  }

  function applyHash() {
    const target = parseHash();
    if (!target) return false;
    if (target.path) {
      const entry = entryForPath(target.path);
      if (entry) {
        selectRoot(rootHolding(entry.path, target.root));
        openPath(entry.path);
        return true;
      }
    }
    if (target.id) {
      openById(target.id);
      return true;
    }
    return false;
  }

  /* ── events ───────────────────────────────────────────────────────── */

  function bindEvents() {
    el.refresh.addEventListener("click", () => refresh({ keepSelection: true }));

    el.search.addEventListener("input", () => {
      state.search = el.search.value;
      renderTree();
    });

    el.severity.addEventListener("change", () => {
      state.severity = el.severity.value;
      savePrefs();
      renderTree();
    });

    el.status.addEventListener("change", () => {
      state.status = el.status.value;
      savePrefs();
      renderTree();
    });

    el.gaps.addEventListener("change", () => {
      state.onlyGaps = el.gaps.checked;
      savePrefs();
      renderTree();
    });

    window.addEventListener("hashchange", () => {
      if (!applyingHash) applyHash();
    });

    document.addEventListener("keydown", (event) => {
      const target = event.target;
      const typing =
        target &&
        (target.tagName === "INPUT" || target.tagName === "SELECT" || target.tagName === "TEXTAREA");

      if (event.key === "/" && !typing) {
        event.preventDefault();
        el.search.focus();
        el.search.select();
        return;
      }
      if (event.key === "Escape" && target === el.search) {
        if (el.search.value) {
          el.search.value = "";
          state.search = "";
          renderTree();
        } else {
          el.search.blur();
        }
        return;
      }
      if ((event.key === "s" || event.key === "S") && (event.ctrlKey || event.metaKey)) {
        event.preventDefault();
        save();
        return;
      }
      if (event.key === "ArrowDown" || event.key === "ArrowUp") {
        if (typing && target !== el.search) return;
        const entries = visibleEntries();
        if (!entries.length) return;
        event.preventDefault();
        const current = entries.findIndex((entry) => entry.path === state.path);
        const step = event.key === "ArrowDown" ? 1 : -1;
        const next = current === -1 ? 0 : Math.min(entries.length - 1, Math.max(0, current + step));
        openPath(entries[next].path);
        const row = el.tree.querySelector(`.row[data-path="${CSS.escape(entries[next].path)}"]`);
        if (row) row.scrollIntoView({ block: "nearest" });
      }
    });

    // Unsaved edits live only in this tab. Losing them to a stray reload would
    // be the tool's fault, so both exits ask.
    window.addEventListener("beforeunload", (event) => {
      if (!changedKeys().length) return;
      event.preventDefault();
      event.returnValue = "";
    });
  }

  function confirmDiscard() {
    const count = changedKeys().length;
    if (!count) return true;
    const answer = window.confirm(
      `${count} unsaved change${count === 1 ? "" : "s"} to ${state.path}. Leave without saving?`
    );
    if (answer) {
      state.draft = {};
      state.outcome = null;
    }
    return answer;
  }

  /* ── boot ─────────────────────────────────────────────────────────── */

  async function refresh(options) {
    if (!confirmDiscard()) return;
    const keep = options && options.keepSelection ? state.path : "";
    try {
      model = await api("/api/model");
    } catch (error) {
      el.summary.textContent = "";
      showError(`The corpus could not be read: ${error.message}`);
      return;
    }
    if (!rootByKey(state.root)) state.root = model.default_root;
    renderFacts();
    renderRoots();
    renderFilters();
    renderTree();
    if (keep && entryForPath(keep)) {
      openPath(keep, { keepDraft: true });
    } else {
      state.path = "";
      state.doc = null;
      renderOverview();
    }
  }

  async function boot() {
    loadPrefs();
    bindEvents();
    await refresh();
    applyHash();
  }

  boot();
})();
