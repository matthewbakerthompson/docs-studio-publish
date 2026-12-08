"""The local authoring surface: browse the corpus, and fix what blocks adoption.

`docs/plans/docs_studio_editor_extraction.md` phases 1 and 2. Phase 1 showed the
corpus, one document's text and the adoption position of every entity in one
place -- the one thing `docs-studio-publish quality --adoption-report` cannot do,
because a terminal cannot show a standard and its blockers side by side while
someone decides. Phase 2 is how the person deciding then fixes it, without
leaving the tool.

**The primary editing surface is a form over the model's fields, not a pane of
prose.** In this repository the frontmatter *is* the model:
`parsing.parse_standard_file` reads thirteen fields out of it and only
`statement` and `statement_items` out of the body. ArchPort's 2,269-line editor
could not change a single frontmatter key, which is why it was not ported, and
building a prose editor here would reintroduce exactly that limitation.

Four properties are the whole design, and each is a decision the plan argued for
rather than a convenience:

* **One way to write, and it writes warnings but never errors.** `POST
  /api/file` is the only write route and `writes.save_document` is the only
  function that writes a byte. A save is refused when it would corrupt the file
  or break the build, saved with the author's work list when it is merely
  unfinished, and gated when -- and only when -- it claims the adopted status
  while `quality._adoption_defects` still returns something. So a build failure
  caused by an editor save is impossible by construction, and the editor never
  holds a rule stricter than the gate, because it calls the gate.
* **A save is a working-tree change and nothing else.** No git command that
  writes is ever run; the review flow is unchanged and the surface says so after
  every save rather than ending on a green tick that reads as "published".
* **Nothing is loaded from a network.** Markdown is rendered to HTML in Python
  (`markdown.py`), so no third-party JavaScript is vendored and no asset is
  fetched from a CDN. The repository removed a Google Fonts `@import` for that
  reason; an authoring surface that phoned home would be the same finding with
  a worse blast radius.
* **Nothing is parsed twice, and nothing is checked twice.** Entities come from
  `model.v1.json` when the build has written one and from
  `docs_studio_publish.parsing` when it has not, which is the same parse the
  build performs -- including on the way back out, since a candidate is parsed
  from disk before it is accepted rather than trusted as posted. Findings come
  from `quality.evaluate_model_quality`, blockers from
  `quality.entity_adoption_gaps`, and vocabulary from
  `lifecycle.GovernancePolicy`. This package holds no second opinion about what
  a standard says or whether it is fit to be adopted.
"""

from .corpus import CorpusProjection, load_corpus_model, load_projection
from .documents import DocumentView, read_document
from .fields import FIELDS_BY_COLLECTION, fields_for
from .frontmatter import apply_changes, locate
from .markdown import render_markdown
from .roots import ROOTS, resolve_repo_path, resolve_write_path, root_by_key
from .server import AuthoringOptions, ProtectedBranchError, RepositoryRootError, serve
from .writes import (
    VERDICT_GATED,
    VERDICT_REFUSED,
    VERDICT_SAVED,
    SaveOutcome,
    save_document,
)

__all__ = [
    "AuthoringOptions",
    "CorpusProjection",
    "DocumentView",
    "FIELDS_BY_COLLECTION",
    "ProtectedBranchError",
    "ROOTS",
    "RepositoryRootError",
    "SaveOutcome",
    "VERDICT_GATED",
    "VERDICT_REFUSED",
    "VERDICT_SAVED",
    "apply_changes",
    "fields_for",
    "load_corpus_model",
    "load_projection",
    "locate",
    "read_document",
    "render_markdown",
    "resolve_repo_path",
    "resolve_write_path",
    "root_by_key",
    "save_document",
    "serve",
]
