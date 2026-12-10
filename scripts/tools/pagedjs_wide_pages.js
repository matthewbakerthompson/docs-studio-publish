/*
 * Mark every page paged.js laid out on the named page `wide`, so the build can
 * find those pages in the PDF and set /Rotate on them.
 *
 * Loaded by pagedjs-cli through `--additional-script`; see
 * docs_studio_publish/landscape.py, which reads the marks back and owns the why.
 * In short: a governance stylesheet can put a drawing too wide for the portrait
 * column on a page of its own (`page: wide`, A4 landscape). The pinned
 * pagedjs-cli 0.4.3 / Chromium 116 prints every sheet at the first sheet's size,
 * so the template turns that page onto the portrait sheet, and the PDF needs
 * /Rotate 90 on it to read upright in a viewer. Which pages those are is known
 * here, in the paginated document, and nowhere else.
 *
 * The only channel out of pagedjs-cli is the PDF, so the mark is written into
 * it: an empty element on each such page, named `docs-studio-wide-page-<n>`, and
 * a hidden link to it. Chromium writes a named destination for every element a
 * link in the document points at -- pagedjs-cli's own `--outline-tags` relies on
 * the same thing -- and a named destination names the page it is on. The
 * element is out of flow and has no size, so it moves nothing on the page; the
 * link holder is not displayed, so it prints nothing.
 *
 * Runs after paged.js has laid out every page and before the PDF is printed. A
 * document with no wide page gets no marks, and the build then changes nothing.
 */
(function () {
  "use strict";

  var Paged = window.Paged;
  if (!Paged || typeof Paged.registerHandlers !== "function" || !Paged.Handler) {
    return;
  }

  var PREFIX = "docs-studio-wide-page-";

  class MarkWidePages extends Paged.Handler {
    afterRendered(pages) {
      var holder = document.createElement("div");
      holder.style.display = "none";
      holder.setAttribute("aria-hidden", "true");
      pages.forEach(function (page, index) {
        var element = page && page.element;
        if (!element || !element.classList.contains("pagedjs_wide_page")) {
          return;
        }
        var mark = document.createElement("span");
        mark.id = PREFIX + (index + 1);
        mark.style.cssText = "position:absolute;width:0;height:0;overflow:hidden;";
        (element.querySelector(".pagedjs_area") || element).appendChild(mark);
        var link = document.createElement("a");
        link.href = "#" + mark.id;
        holder.appendChild(link);
      });
      if (holder.firstChild) {
        document.body.insertBefore(holder, document.body.firstChild);
      }
    }
  }

  Paged.registerHandlers(MarkWidePages);
})();
