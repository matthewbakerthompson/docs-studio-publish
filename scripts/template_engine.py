"""
Template engine for the single-source documentation system.

Capabilities:
  - {{chunk:CHUNK-ID}} reusable chunk insertion via registry
  - {{variable}} substitution from frontmatter + global config
  - {{include:path/to/fragment.md}} for reusable fragment inlining
  - Date functions: {{today}}, {{review_date(+N)}}
  - Nested variable access: {{org.name}}, {{document.version}}

Usage:
    from template_engine import TemplateEngine
    engine = TemplateEngine(config, fragments_root)
    resolved_md, metadata = engine.process_file(Path("docs/my_policy.md"))
"""

from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# Frontmatter is model data, so the parser belongs with the rest of the corpus
# parsing rather than here. Imported rather than copied: a template engine that
# read frontmatter differently from the build would be a second answer to what
# a document declares.
from docs_studio_publish.parsing import _parse_frontmatter


def _deep_get_raw(data: Dict[str, Any], dotted_key: str, default: Any = None) -> Any:
    """Resolve a dotted key and return the raw value (preserving lists, dicts, etc.)."""
    parts = dotted_key.split(".")
    current: Any = data
    for part in parts:
        if isinstance(current, dict):
            current = current.get(part)
        else:
            return default
        if current is None:
            return default
    return current


# An HTML tag as markdown sees one: `<YOUR_ORG>`, `</b>`, `<br/>`. Not an
# autolink (`<https://...>`, `<a@b.c>`), which is markdown, so it is left alone.
_TAG_LIKE = re.compile(r"<(/?[A-Za-z][\w.-]*(?:\s[^<>:@]*)?/?)>")


def escape_markup(value: str) -> str:
    """A substituted value as literal text in markdown, not as a raw HTML tag.

    `<YOUR_ORG>` is the placeholder an organization's name starts as, and to
    pandoc it is an unknown HTML tag: the markdown reader keeps it as raw HTML, so
    the DOCX drops it and the HTML hides it as an element. Writing the angle
    brackets as entities makes them characters in every format, and leaves the
    value readable in the published markdown.
    """
    return _TAG_LIKE.sub(lambda m: f"&lt;{m.group(1)}&gt;", value)


def _deep_get(data: Dict[str, Any], dotted_key: str, default: str = "") -> str:
    """Resolve a dotted key like 'org.name' from a nested dict."""
    raw = _deep_get_raw(data, dotted_key)
    if raw is None:
        return default
    return str(raw)


class TemplateEngine:
    """Process markdown templates with variable substitution and includes."""

    CHUNK_RE = re.compile(r"\{\{chunk:([^}]+)\}\}")
    INCLUDE_RE = re.compile(r"\{\{include:([^}]+)\}\}")
    FOREACH_RE = re.compile(
        r"\{\{foreach:([^}]+)\}\}(.*?)\{\{/foreach\}\}", re.DOTALL
    )
    VAR_RE = re.compile(r"\{\{([^}]+)\}\}")
    DATE_FN_RE = re.compile(r"^review_date\(\+(\d+)\)$")

    def __init__(
        self,
        global_config: Dict[str, Any] | None = None,
        fragments_root: Path | None = None,
        chunks_root: Path | None = None,
        chunk_registry_path: Path | None = None,
        max_include_depth: int = 10,
        escape_values: bool = False,
    ):
        self.global_config = global_config or {}
        # On for the build, whose output pandoc reads as markdown; off for the
        # authoring preview, whose renderer already shows every character as
        # written and would print the entities.
        self.escape_values = escape_values
        self.fragments_root = fragments_root
        self.chunks_root = chunks_root
        self.chunk_registry_path = chunk_registry_path
        self.max_include_depth = max_include_depth
        self._include_stack: List[str] = []
        self._chunk_stack: List[str] = []
        self._chunk_registry_cache: Dict[str, str] | None = None

    def process_file(self, path: Path) -> Tuple[str, Dict[str, Any]]:
        """Process a markdown file: parse frontmatter, resolve includes, substitute variables.

        Returns (resolved_markdown, metadata_dict).
        """
        text = path.read_text(encoding="utf-8")
        return self.process_text(text, source_dir=path.parent)

    def process_text(
        self, text: str, source_dir: Path | None = None
    ) -> Tuple[str, Dict[str, Any]]:
        """Process raw markdown text."""
        meta, body = _parse_frontmatter(text)
        if not meta:
            # A document without frontmatter (a pattern, an enterprise document)
            # gives its fields as `**Field**: value` lines.
            meta = {re.sub(r"[^a-z0-9]+", "_", k.strip().lower()).strip("_"): v.strip().strip("`")
                    for k, v in re.findall(r"(?m)^[ \t]*(?:[-*][ \t]+)?\*\*([^*\r\n]+)\*\*:[ \t]*(.*?)[ \t]*$", body)
                    if v.strip()}
            if "owner" not in meta and meta.get("owner_group"):
                meta["owner"] = meta["owner_group"]
        resolved_body = self._resolve_chunks(body, source_dir or Path("."), depth=0)
        resolved_body = self._resolve_includes(resolved_body, source_dir or Path("."), depth=0)
        resolved_body = self._resolve_foreach(resolved_body, meta)
        resolved_body = self._substitute_variables(resolved_body, meta)
        return resolved_body, meta

    def _resolve_chunks(self, text: str, base_dir: Path, depth: int) -> str:
        if depth >= self.max_include_depth:
            return text

        def _replacer(m: re.Match) -> str:
            chunk_id = m.group(1).strip()
            if not chunk_id:
                return "<!-- INVALID CHUNK ID -->"
            if chunk_id in self._chunk_stack:
                return f"<!-- CIRCULAR CHUNK: {chunk_id} -->"

            resolved = self._find_chunk(chunk_id, base_dir)
            if resolved is None:
                return f"<!-- MISSING CHUNK: {chunk_id} -->"

            self._chunk_stack.append(chunk_id)
            try:
                content = resolved.read_text(encoding="utf-8")
                _, chunk_body = _parse_frontmatter(content)
                return self._resolve_chunks(chunk_body, resolved.parent, depth + 1)
            finally:
                self._chunk_stack.pop()

        return self.CHUNK_RE.sub(_replacer, text)

    def _load_chunk_registry(self) -> Dict[str, str]:
        if self._chunk_registry_cache is not None:
            return self._chunk_registry_cache
        if not self.chunk_registry_path or not self.chunk_registry_path.exists():
            self._chunk_registry_cache = {}
            return self._chunk_registry_cache
        try:
            payload = json.loads(self.chunk_registry_path.read_text(encoding="utf-8"))
            items = payload.get("chunks") if isinstance(payload, dict) else []
            out: Dict[str, str] = {}
            if isinstance(items, list):
                for item in items:
                    if not isinstance(item, dict):
                        continue
                    cid = str(item.get("id") or "").strip()
                    cpath = str(item.get("path") or "").strip().replace("\\", "/")
                    if cid and cpath:
                        out[cid] = cpath
            self._chunk_registry_cache = out
        except Exception:
            self._chunk_registry_cache = {}
        return self._chunk_registry_cache

    def _find_chunk(self, chunk_id: str, base_dir: Path) -> Path | None:
        registry = self._load_chunk_registry()
        rel = registry.get(chunk_id)
        if rel:
            # Resolve from chunks_root if provided, else relative to base_dir.
            if self.chunks_root:
                candidate = (self.chunks_root / rel).resolve()
                if candidate.exists():
                    return candidate
            candidate = (base_dir / rel).resolve()
            if candidate.exists():
                return candidate

        # Fallback convention: <chunks_root>/<chunk_id>.md
        if self.chunks_root:
            candidate = (self.chunks_root / f"{chunk_id}.md").resolve()
            if candidate.exists():
                return candidate
        return None

    def _resolve_includes(self, text: str, base_dir: Path, depth: int) -> str:
        if depth >= self.max_include_depth:
            return text

        def _replacer(m: re.Match) -> str:
            rel_path = m.group(1).strip()
            abs_key = str((base_dir / rel_path).resolve())

            if abs_key in self._include_stack:
                return f"<!-- CIRCULAR INCLUDE: {rel_path} -->"
            self._include_stack.append(abs_key)

            resolved = self._find_fragment(rel_path, base_dir)
            if resolved is None:
                self._include_stack.pop()
                return f"<!-- MISSING INCLUDE: {rel_path} -->"

            content = resolved.read_text(encoding="utf-8")
            _, fragment_body = _parse_frontmatter(content)
            result = self._resolve_includes(fragment_body, resolved.parent, depth + 1)
            self._include_stack.pop()
            return result

        return self.INCLUDE_RE.sub(_replacer, text)

    def _find_fragment(self, rel_path: str, base_dir: Path) -> Path | None:
        """Search for a fragment file in the fragments root, then relative to base_dir."""
        if self.fragments_root:
            candidate = self.fragments_root / rel_path
            if candidate.exists():
                return candidate
        candidate = base_dir / rel_path
        if candidate.exists():
            return candidate
        return None

    def _resolve_foreach(self, text: str, meta: Dict[str, Any]) -> str:
        """Expand {{foreach:key}}...{{/foreach}} blocks over list values."""
        merged = {**self.global_config, **meta}

        def _replacer(m: re.Match) -> str:
            key = m.group(1).strip()
            body_template = m.group(2)
            value = _deep_get_raw(merged, key)
            if not isinstance(value, list):
                if isinstance(value, str) and value:
                    value = [v.strip() for v in value.split(",") if v.strip()]
                else:
                    return ""
            if not value:
                return "_None_"
            lines: List[str] = []
            for item in value:
                rendered = body_template.replace("{{_item}}", self._as_text(str(item)))
                lines.append(rendered)
            return "".join(lines)

        return self.FOREACH_RE.sub(_replacer, text)

    def _substitute_variables(self, text: str, meta: Dict[str, Any]) -> str:
        merged = {**self.global_config, **meta}

        def _replacer(m: re.Match) -> str:
            key = m.group(1).strip()

            if key == "today":
                return dt.date.today().isoformat()

            date_fn = self.DATE_FN_RE.match(key)
            if date_fn:
                days = int(date_fn.group(1))
                return (dt.date.today() + dt.timedelta(days=days)).isoformat()

            raw = _deep_get_raw(merged, key)
            if isinstance(raw, list):
                return self._as_text(", ".join(str(x) for x in raw)) if raw else "_None_"
            value = _deep_get(merged, key)
            if value:
                return self._as_text(value)

            return m.group(0)

        return self.VAR_RE.sub(_replacer, text)

    def _as_text(self, value: str) -> str:
        return escape_markup(value) if self.escape_values else value

    def extract_metadata(self, path: Path) -> Dict[str, Any]:
        """Extract only the frontmatter metadata without processing the body."""
        text = path.read_text(encoding="utf-8")
        meta, _ = _parse_frontmatter(text)
        return meta


def process_directory(
    directory: Path,
    engine: TemplateEngine,
    extensions: tuple[str, ...] = (".md",),
) -> List[Tuple[Path, str, Dict[str, Any]]]:
    """Process all matching files in a directory tree.

    Returns list of (path, resolved_markdown, metadata).
    """
    results: List[Tuple[Path, str, Dict[str, Any]]] = []
    for path in sorted(directory.rglob("*")):
        if path.suffix.lower() in extensions and path.is_file():
            resolved, meta = engine.process_file(path)
            results.append((path, resolved, meta))
    return results
