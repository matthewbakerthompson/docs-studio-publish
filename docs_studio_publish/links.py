"""URL templates that point readers back to the governance repository.

The organization's repository, tenant and host are never known here; the build
config's top-level `links` block supplies each as a template over a fixed set
of placeholders. Every target reads the same block.
"""

from __future__ import annotations

import string
from dataclasses import dataclass
from typing import Any, FrozenSet, Mapping, Tuple
from urllib.parse import quote

from .errors import PublishConfigError

LINK_TEMPLATE_KEYS: Tuple[str, ...] = (
    "source_url_template",
    "source_at_commit_url_template",
    "edit_url_template",
    "backstage_entity_url_template",
)

PLACEHOLDERS: FrozenSet[str] = frozenset(
    {"path", "commit", "ref", "version", "kind", "id", "id_lower", "name"}
)


def _is_notes_key(key: str) -> bool:
    return key == "notes" or key.endswith("_notes")


def _fields(template: str) -> Tuple[str, ...]:
    return tuple(name for _, name, _, _ in string.Formatter().parse(template) if name is not None)


@dataclass(frozen=True)
class LinkTemplates:
    source_url_template: str = ""
    source_at_commit_url_template: str = ""
    edit_url_template: str = ""
    backstage_entity_url_template: str = ""

    @classmethod
    def from_mapping(cls, block: Mapping[str, Any]) -> "LinkTemplates":
        values = {}
        for key, raw in (block or {}).items():
            if _is_notes_key(str(key)):
                continue
            if key not in LINK_TEMPLATE_KEYS:
                raise PublishConfigError(
                    f"links.{key} is not a known link template; expected one of: "
                    + ", ".join(LINK_TEMPLATE_KEYS)
                )
            template = "" if raw is None else str(raw).strip()
            try:
                fields = _fields(template)
            except ValueError as exc:
                raise PublishConfigError(f"links.{key} is not a valid template: {exc}") from exc
            for name in fields:
                if name not in PLACEHOLDERS:
                    raise PublishConfigError(
                        f"links.{key} uses the placeholder {{{name}}}; accepted placeholders: "
                        + ", ".join("{" + p + "}" for p in sorted(PLACEHOLDERS))
                    )
            values[key] = template
        return cls(**values)

    @classmethod
    def from_config(cls, document: Mapping[str, Any]) -> "LinkTemplates":
        return cls.from_mapping((document or {}).get("links") or {})

    def render(self, key: str, **values: str) -> str:
        if key not in LINK_TEMPLATE_KEYS:
            raise PublishConfigError(f"links.{key} is not a known link template")
        template = getattr(self, key)
        if not template:
            return ""
        supplied = dict(values)
        if "path" in supplied:
            supplied["path"] = quote(str(supplied["path"]).replace("\\", "/"), safe="/")
        for name in _fields(template):
            if name not in supplied:
                raise PublishConfigError(
                    f"links.{key} needs a value for {{{name}}}, which was not given"
                )
        return template.format(**supplied)
