"""Reading one document for display, directives and all.

The model does not carry document bodies and the plan's section 3 argued at
length that it must not start: a `body` field would put the full prose of ~130
documents inside `content_sha256`, so an editorial touch in a section no reader
of the *requirement* can see would demand a governance approval. So the body is
read from `source_path`, here, and the model stays the contract it is.

Two things this module does that a naive read would not.

**Directives are expanded for display.** `APP-01`'s H1 is
`# {{chunk:ea.title.standard.app-01.v1}}` and its references section is two
`{{include:}}` directives, so a document shown verbatim has no title and no
references. Expansion goes through `scripts/template_engine.py` -- the engine the
build composes documents with -- rather than a client-side registry fetch, so
what a reader sees here is what the build will publish. A directive that is alone
on its line is marked with its provenance so the reader can tell composed text
from authored text; a directive inside a heading is expanded in place, because
splitting the line would leave an empty heading.

**An unresolved directive is surfaced rather than swallowed.** The engine
substitutes `<!-- MISSING CHUNK: id -->` for a directive the registry does not
carry, which in a browser is an invisible comment. The quality gate treats the
same condition as an error (`quality._check_unresolved_markers`), so a document
carrying one would fail the next build. It is turned into a visible warning here,
which is the earliest anyone currently finds out.

Nothing in this module writes. `sha256` of the bytes read is reported because the
plan's section 7.4 needs it for phase 2's optimistic-concurrency check, and
because a reader comparing two machines has nothing else to compare.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Tuple

import yaml

from ..parsing import _parse_frontmatter
from ..governance_repo import TOOLCHAIN_ROOT
from .fields import (
    ID_KEY_BY_COLLECTION,
    UNREAD_KEYS,
    WHY_NOT_EDITABLE,
    current_values,
    fields_for,
)
from .markdown import CHUNK_CLOSE, CHUNK_OPEN, UNRESOLVED, render_markdown
from .roots import relative_to_repo, resolve_repo_path, resolve_write_path

# A directive alone on its line, which is the form that can carry a provenance
# marker without changing the block structure around it.
_STANDALONE_DIRECTIVE_RE = re.compile(r"^\{\{(chunk|include):([^}]+)\}\}$")
_DIRECTIVE_RE = re.compile(r"\{\{(chunk|include):([^}]+)\}\}")
# What the template engine leaves behind when it cannot resolve one.
_ENGINE_PROBLEM_RE = re.compile(
    r"<!--\s*(MISSING CHUNK|MISSING INCLUDE|CIRCULAR CHUNK|CIRCULAR INCLUDE|INVALID CHUNK ID)"
    r"(?::\s*([^>]*?))?\s*-->"
)


@dataclass
class DocumentView:
    """One document, as a reader of this surface sees it."""


    path: str
    name: str
    sha256: str
    byte_count: int
    line_count: int
    text: str
    html: str
    frontmatter: List[Tuple[str, str]] = field(default_factory=list)
    chunk_ids: List[str] = field(default_factory=list)
    include_paths: List[str] = field(default_factory=list)
    unresolved: List[str] = field(default_factory=list)
    expanded: bool = True
    expansion_note: str = ""
    collection: str = ""
    entity_id: str = ""
    editable: bool = False
    why_not_editable: str = ""
    values: Dict[str, Any] = field(default_factory=dict)
    frontmatter_error: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "path": self.path,
            "name": self.name,
            "sha256": self.sha256,
            "byte_count": self.byte_count,
            "line_count": self.line_count,
            "text": self.text,
            "html": self.html,
            "frontmatter": [
                # `note` is where a key nothing reads says so. `APP-01` declares
                # `supported_by_patterns` and the build's parse ignores it, so an
                # author editing it would be typing into a field with no effect.
                {"key": key, "value": value, "note": UNREAD_KEYS.get(key, "")}
                for key, value in self.frontmatter
            ],
            "chunk_ids": self.chunk_ids,
            "include_paths": self.include_paths,
            "unresolved": self.unresolved,
            "expanded": self.expanded,
            "expansion_note": self.expansion_note,
            "collection": self.collection,
            "entity_id": self.entity_id,
            "editable": self.editable,
            "why_not_editable": self.why_not_editable,
            "values": self.values,
            "frontmatter_error": self.frontmatter_error,
        }


def read_document(
    repo_root: Path,
    rel_path: str,
    *,
    config: Dict[str, Any] | None = None,
    collection: str = "",
) -> DocumentView | None:
    """Read one document by repository-relative path, or None if it is out of scope.

    Returning None rather than raising for an out-of-scope path keeps the
    containment decision in one place: the caller answers 404 and has no way to
    read a file the roots do not cover.

    `collection` is what the model says this file is, passed in rather than
    guessed, so the form the reader gets is the form for the entity the build
    will parse out of it.
    """
    resolved = resolve_repo_path(repo_root, rel_path)
    if resolved is None or not resolved.is_file():
        return None

    raw = resolved.read_bytes()
    text = raw.decode("utf-8", errors="replace")
    frontmatter_error = ""
    try:
        meta, body_source = _parse_frontmatter(text)
    except yaml.YAMLError as exc:
        # A file whose frontmatter is broken is exactly the file someone needs
        # to open, so it is shown with the reason rather than refused. Saving it
        # is a different matter: the write path refuses, because it cannot locate
        # a key in a block it cannot parse.
        meta, body_source = {}, text
        frontmatter_error = (
            "This file's frontmatter is not valid YAML, so no field could be read "
            f"out of it and nothing here can be saved until it is fixed: "
            f"{str(exc).strip().splitlines()[0]}"
        )

    chunk_ids: List[str] = []
    include_paths: List[str] = []
    for kind, name in _DIRECTIVE_RE.findall(text):
        target = chunk_ids if kind == "chunk" else include_paths
        cleaned = name.strip()
        if cleaned and cleaned not in target:
            target.append(cleaned)

    body, unresolved, expanded, note = _expand_for_display(
        repo_root, resolved, text, body_source, config or {}
    )

    relative = relative_to_repo(resolved, repo_root)
    specs = fields_for(collection)
    editable = bool(specs) and not frontmatter_error and resolve_write_path(repo_root, relative)
    return DocumentView(
        path=relative,
        name=resolved.name,
        sha256=hashlib.sha256(raw).hexdigest(),
        byte_count=len(raw),
        line_count=text.count("\n") + (0 if text.endswith("\n") or not text else 1),
        text=text,
        html=render_markdown(body),
        frontmatter=_frontmatter_rows(meta),
        chunk_ids=chunk_ids,
        include_paths=include_paths,
        unresolved=unresolved,
        expanded=expanded,
        expansion_note=note,
        collection=collection,
        entity_id=str(meta.get(ID_KEY_BY_COLLECTION.get(collection, "")) or ""),
        editable=bool(editable),
        why_not_editable=_why_not(collection, specs, repo_root, relative, frontmatter_error),
        # Read from the file rather than from the model: the model's `status` is
        # the governed value, and a form pre-filled with `Proposed` for a file
        # that says `Active` would rewrite the authored word on the next save.
        values=current_values(collection, meta),
        frontmatter_error=frontmatter_error,
    )


def _why_not(
    collection: str, specs: Any, repo_root: Path, relative: str, frontmatter_error: str
) -> str:
    if frontmatter_error:
        return frontmatter_error
    if not specs:
        return WHY_NOT_EDITABLE.get(collection, WHY_NOT_EDITABLE[""])
    if resolve_write_path(repo_root, relative) is None:
        return (
            "This file is readable here and not writable. Only the EA foundation "
            "roots are writable, because they hold the entities whose frontmatter "
            "is the model."
        )
    return ""


def _expand_for_display(
    repo_root: Path, path: Path, text: str, body: str, config: Dict[str, Any]
) -> Tuple[str, List[str], bool, str]:
    """Resolve chunk and include directives, reporting what could not be resolved.

    The engine is handed the whole file, frontmatter included, because
    `TemplateEngine.process_text` strips the frontmatter itself and then
    substitutes from it -- `{{standard_id}}` in the shared footer resolves from
    those values. It returns the body alone. `body` is the authored fallback for
    the paths where expansion cannot run.

    Every failure degrades to that fallback and says why, rather than refusing to
    show the document. An author whose chunk registry is broken is exactly the
    person who needs to read the file.
    """
    engine_config = config.get("template_engine") if isinstance(config, dict) else None
    if not isinstance(engine_config, dict) or engine_config.get("enabled") is False:
        return (
            body,
            [],
            False,
            "Directives are shown unexpanded: the build config declares no template engine.",
        )

    engine_class = _template_engine_class(repo_root)
    if engine_class is None:
        return (
            body,
            [],
            False,
            "Directives are shown unexpanded: the toolchain's scripts/template_engine.py could not be loaded.",
        )

    def _path(key: str) -> Path | None:
        value = engine_config.get(key)
        return repo_root / str(value) if value else None

    engine = engine_class(
        global_config=engine_config.get("global_variables") or {},
        fragments_root=_path("fragments_root"),
        chunks_root=_path("chunks_root"),
        chunk_registry_path=_path("chunk_registry_path"),
    )

    try:
        resolved, _ = engine.process_text(_mark_directives(text), source_dir=path.parent)
    except (OSError, ValueError, RecursionError) as exc:
        return (
            body,
            [],
            False,
            f"Directives are shown unexpanded: expansion failed ({type(exc).__name__}: {exc}).",
        )

    unresolved: List[str] = []

    def _flag(match: re.Match) -> str:
        problem = match.group(1).lower().replace("_", " ")
        name = (match.group(2) or "").strip()
        message = f"{problem}: {name}" if name else problem
        if message not in unresolved:
            unresolved.append(message)
        return f"{UNRESOLVED}{message}@@"

    return _ENGINE_PROBLEM_RE.sub(_flag, resolved), unresolved, True, ""


_ENGINE_CACHE: Dict[str, Any] = {}


def _template_engine_class(repo_root: Path) -> Any:
    """Load the toolchain's `scripts/template_engine.py`.

    The engine is the toolchain's, not the governance repository's: the
    repository being browsed holds content and no code. `repo_root` is kept
    for callers and is not where the engine is read from.

    Loaded by path rather than imported by name for the reason
    `docs_studio_publish.parsing` takes its root as a parameter: `scripts/` is
    not a package and is only on `sys.path` when something put it there. An
    installed console entry point has not, and an import that works under
    `scripts/verify.py` and silently degrades under the CLI would mean the
    surface expanded directives in the test suite and not for the user.
    """
    source = TOOLCHAIN_ROOT / "scripts" / "template_engine.py"
    key = str(source)
    if key in _ENGINE_CACHE:
        return _ENGINE_CACHE[key]

    engine_class = None
    if source.is_file():
        import importlib.util

        spec = importlib.util.spec_from_file_location(
            "docs_studio_publish_authoring_template_engine", source
        )
        if spec is not None and spec.loader is not None:
            module = importlib.util.module_from_spec(spec)
            try:
                spec.loader.exec_module(module)
                engine_class = getattr(module, "TemplateEngine", None)
            except Exception:  # noqa: BLE001 - degrade to unexpanded, and say so
                engine_class = None
    _ENGINE_CACHE[key] = engine_class
    return engine_class


def _mark_directives(text: str) -> str:
    """Wrap standalone directives so the expansion carries its provenance.

    Only whole-line directives are wrapped. `APP-01` line 20 is
    `# {{chunk:ea.title.standard.app-01.v1}}`, where inserting marker lines would
    leave `#` alone on its line and the document would render with no title --
    the round trip the plan's open question 2 flagged as unestablished.
    """
    marked: List[str] = []
    for line in text.replace("\r\n", "\n").split("\n"):
        match = _STANDALONE_DIRECTIVE_RE.match(line.strip())
        if match:
            label = f"{match.group(1)}:{match.group(2).strip()}"
            marked.extend([f"{CHUNK_OPEN}{label}@@", line.strip(), CHUNK_CLOSE])
        else:
            marked.append(line)
    return "\n".join(marked)


def _frontmatter_rows(meta: Dict[str, Any]) -> List[Tuple[str, str]]:
    """Frontmatter as display rows, in the order the author wrote them."""
    rows: List[Tuple[str, str]] = []
    for key, value in (meta or {}).items():
        rows.append((str(key), _display(value)))
    return rows


def _display(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (list, tuple)):
        return ", ".join(_display(item) for item in value)
    if isinstance(value, dict):
        return json.dumps(value, sort_keys=True)
    if value is None:
        return ""
    return str(value)
