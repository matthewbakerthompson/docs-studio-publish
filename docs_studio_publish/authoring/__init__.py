"""The local authoring surface: read-only in this phase, by construction.

`docs/plans/docs_studio_editor_extraction.md` phase 1. What lands here is a
loopback HTTP surface that shows the corpus, one document's text, and the
adoption position of every entity in one place -- which is the one thing
`docs-studio-publish quality --adoption-report` genuinely cannot do, because a
terminal cannot show a standard and its blockers side by side while someone
decides.

Three properties are the whole design, and each one is a decision the plan
argued for rather than a convenience:

* **Nothing writes.** There is no request handler for POST, PUT, PATCH or
  DELETE anywhere in this package -- not a handler that refuses, no handler at
  all -- so the worst bug reachable here is a wrong label. Phase 2 adds the
  write path with the validation of the plan's section 6; until it does, this
  package cannot change a byte of the repository.
* **Nothing is loaded from a network.** Markdown is rendered to HTML in Python
  (`markdown.py`), so no third-party JavaScript is vendored and no asset is
  fetched from a CDN. The repository removed a Google Fonts `@import` for that
  reason; an authoring surface that phoned home would be the same finding with
  a worse blast radius.
* **Nothing is parsed twice.** Entities come from `model.v1.json` when the
  build has written one and from `docs_studio_publish.parsing` when it has not,
  which is the same parse the build performs. Adoption blockers come from
  `quality.entity_adoption_gaps`, and lifecycle vocabulary from
  `lifecycle.GovernancePolicy`. This package holds no second opinion about what
  a standard says or whether it is fit to be adopted.
"""

from .corpus import CorpusProjection, load_projection
from .documents import DocumentView, read_document
from .markdown import render_markdown
from .roots import ROOTS, resolve_repo_path, root_by_key
from .server import AuthoringOptions, ProtectedBranchError, RepositoryRootError, serve

__all__ = [
    "AuthoringOptions",
    "CorpusProjection",
    "DocumentView",
    "ProtectedBranchError",
    "ROOTS",
    "RepositoryRootError",
    "load_projection",
    "read_document",
    "render_markdown",
    "resolve_repo_path",
    "root_by_key",
    "serve",
]
