/* Docs Studio authoring surface, front end.
 *
 * Reads two endpoints and renders. It holds no business logic: which statuses
 * exist, which tone each one gets, what blocks an entity from being adopted and
 * what a document's markdown renders to are all decided in Python, where the
 * tests are. That is deliberate -- the plan's risk table names a large
 * single-file front end as the top maintenance risk of porting ArchPort's, and
 * the mitigation is that the logic does not live here.
 *
 * Everything is built with createElement and textContent. The one place
 * innerHTML is used is the document body, which the server rendered from
 * markdown with every authored character escaped. There is no other path from
 * authored content into markup.
 */

(() => {
  "use strict";

  const TOKEN = (document.querySelector('meta[name="docs-studio-token"]') || {}).content || "";
  const PREFS_KEY = "docsStudio.authoring.v1";
  const ID_PATTERN = /^[A-Z]{2,6}-\d{1,3}$/;

  const el = {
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
    notes.push("Nothing here writes. Editing happens in the file, and lands through a commit.");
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

  async function openPath(path) {
    if (!path) return;
    try {
      const document_ = await api("/api/file", { path });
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
    const entry = entryForPath(doc.path) || {};
    el.overview.hidden = true;
    el.document.hidden = false;
    el.document.replaceChildren();

    el.document.appendChild(documentHead(doc, entry));

    const body = node("div", "docBody");
    body.appendChild(panels(doc, entry));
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
    el.document.parentElement.scrollTop = 0;
  }

  function documentHead(doc, entry) {
    const head = node("header", "docHead");
    if (entry.id) head.appendChild(node("span", "docHead__id", entry.id));
    head.appendChild(node("h2", "docHead__title", entry.title || doc.name));

    const chips = node("div", "docHead__chips");
    if (entry.severity) chips.appendChild(chip(entry.severity, severityTone(entry.severity)));
    if (entry.status) chips.appendChild(chip(entry.status, statusTone(entry.status)));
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
          item.appendChild(node("span", "gaps__message", gap.message));
          gaps.appendChild(item);
        });
      }
      panel.appendChild(gaps);
      row.appendChild(panel);
    }

    if ((doc.frontmatter || []).length) {
      const panel = node("section", "panel");
      panel.appendChild(node("h3", null, "Frontmatter, as authored"));
      const list = node("dl", "meta");
      doc.frontmatter.forEach((field) => {
        list.appendChild(node("dt", null, field.key));
        list.appendChild(node("dd", null, field.value || "\u2014"));
      });
      panel.appendChild(list);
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
        if (state.path) openPath(state.path);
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
      node(
        "span",
        null,
        "This surface reads. To change this document, edit the file in your editor, then run "
      )
    );
    foot.appendChild(node("code", null, "python scripts/verify.py"));
    foot.appendChild(
      node(
        "span",
        null,
        " and commit. The change reaches readers through a pull request with a fingerprint-bound approval."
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
  }

  /* ── boot ─────────────────────────────────────────────────────────── */

  async function refresh(options) {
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
      openPath(keep);
    } else {
      state.path = "";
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
