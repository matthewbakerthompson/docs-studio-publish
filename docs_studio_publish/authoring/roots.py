"""The browsable roots, and the containment rule that bounds them.

Two things live here, and they are together because one is meaningless without
the other: the list of directories this surface will show, and the function that
decides whether a requested path is inside one of them.

**Seventeen roots, not twenty-nine.** The plan's section 2.2 audited ArchPort's
twenty-five server-side keys and twenty-nine sidebar options against this
repository's tree and kept the ones that exist here and hold governance content.
Dropped: the six `enterprise_docs` types and the legacy standards tree, because
those directories do not exist here; `ea_reference`, because it holds content
already marked for regeneration or deletion; and the generated build output,
because browsing build output from an authoring surface is how someone ends up
editing a generated file. Deferred: templates, fragments, the duplicate chunk
key, and the export templates -- the last of which must stay unreadable-for-write
forever, because every file in it is covered by `presentation_sha256`.

The roots are declared once, here, and served to the front end from
`/api/model`. ArchPort declared them twice -- once in `_docs_scope_map` and once
as `<option>` elements -- which is why its sidebar and its server disagreed
about whether `ea_reference` existed.

**Containment resolves first and checks second.** `resolve_repo_path` is ported
from ArchPort's `_resolve_docs_path`
(`scripts/archport_studio_server.py:168-181`) with its shape intact, because the
order is the part hand-written path validators get wrong: it resolves the
candidate and *then* asks whether the resolved path is inside an allowed root,
so `..` segments and symlinks that escape are caught after resolution rather
than by pattern-matching before it. Two additions, both from the plan's section
5.2: the suffix allowlist is applied here rather than only to listings, and the
cases the audit could only reason about -- `..`, `C:\\`, `//server/share`, a path
resolving onto a root rather than under it -- are covered by tests in
`scripts/testing/authoring/`.

**Write scope is narrower than read scope, and it is narrower by one root.**
Everything under the sixteen EA foundation roots is writable, because those hold
the entities whose frontmatter is the model. The chunk tree is readable and not
writable: a chunk carries no model fields to edit, and changing one changes the
rendered text of every document that includes it while touching no governed
path. That is a different act from correcting one standard's owner and it is not
the act phase 2 is for.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Mapping, Tuple

# Markdown and nothing else. The EA foundation roots hold `.md` exclusively, and
# the chunk tree holds `.md` plus a registry JSON that is machinery rather than
# authored content. Reading is therefore restricted to the one extension a
# reader of this corpus has any business opening, which also means a request can
# never name a binary the renderer would have to guess at.
READABLE_SUFFIXES: Tuple[str, ...] = (".md",)


@dataclass(frozen=True)
class Root:
    """One browsable directory, as both the server and the sidebar see it."""

    key: str
    label: str
    group: str
    path: str
    # Which model collection, if any, an entity found under this root belongs
    # to. A root with no collection -- the chunk tree -- lists documents that
    # the model does not carry, and says so rather than inventing entities.
    collection: str = ""

    def directory(self, repo_root: Path) -> Path:
        return repo_root / self.path

    @property
    def writable(self) -> bool:
        """Whether phase 2's write path may land a file here.

        The same distinction the `collection` field already draws, because it is
        the same distinction: the write path edits an entity's frontmatter, and a
        root that carries no collection carries no entity whose frontmatter there
        would be to edit. The chunk tree is the case that matters -- a chunk has
        no model fields, and editing one changes the rendered text of every
        document that includes it, which is a different act with a different
        blast radius from correcting one standard's owner.
        """
        return bool(self.collection)


#: The layout a governance repository keeps unless its governance.yaml says
#: otherwise: plain folders by kind. Read by build_roots and configure_roots.
DEFAULT_LAYOUT: Dict[str, str] = {
    "principles": "principles",
    "standards": "standards",
    "patterns": "patterns",
    "chunks": "chunks",
}


def build_roots(layout: Mapping[str, str]) -> List[Root]:
    """The roots for a repository whose content folders are `layout`'s."""
    _PRINCIPLES = layout["principles"]
    _STANDARDS = layout["standards"]
    _PATTERNS = layout["patterns"]
    _CHUNKS = layout["chunks"]
    return [
        Root("ea_principles", "Principles", "EA foundations", _PRINCIPLES, "principles"),
        Root("ea_standards", "Standards", "EA foundations", _STANDARDS, "standards"),
        Root(
            "ea_patterns",
            "Patterns",
            "EA foundations",
            _PATTERNS,
            "patterns",
        ),
        Root(
            "ea_pri_business",
            "Business & strategy",
            "Principles by domain",
            f"{_PRINCIPLES}/business_strategy",
            "principles",
        ),
        Root(
            "ea_pri_simplicity",
            "Simplicity & reuse",
            "Principles by domain",
            f"{_PRINCIPLES}/simplicity_reuse",
            "principles",
        ),
        Root(
            "ea_pri_security",
            "Security & risk",
            "Principles by domain",
            f"{_PRINCIPLES}/security_risk",
            "principles",
        ),
        Root(
            "ea_pri_data",
            "Data as enterprise asset",
            "Principles by domain",
            f"{_PRINCIPLES}/data_enterprise",
            "principles",
        ),
        Root(
            "ea_pri_scalability",
            "Scalability & resilience",
            "Principles by domain",
            f"{_PRINCIPLES}/scalability_resilience",
            "principles",
        ),
        Root(
            "ea_std_data",
            "Data architecture",
            "Standards by domain",
            f"{_STANDARDS}/data",
            "standards",
        ),
        Root(
            "ea_std_application",
            "Application architecture",
            "Standards by domain",
            f"{_STANDARDS}/application",
            "standards",
        ),
        Root(
            "ea_std_integration",
            "Integration & interface",
            "Standards by domain",
            f"{_STANDARDS}/integration",
            "standards",
        ),
        Root(
            "ea_std_operability",
            "Operability & lifecycle",
            "Standards by domain",
            f"{_STANDARDS}/operability",
            "standards",
        ),
        Root(
            "ea_std_platform",
            "Platform & infrastructure",
            "Standards by domain",
            f"{_STANDARDS}/platform",
            "standards",
        ),
        Root(
            "ea_std_security",
            "Security & risk",
            "Standards by domain",
            f"{_STANDARDS}/security",
            "standards",
        ),
        Root(
            "ea_std_vendor",
            "Vendor & external",
            "Standards by domain",
            f"{_STANDARDS}/vendor",
            "standards",
        ),
        Root(
            "ea_std_governance",
            "Governance & risk",
            "Standards by domain",
            f"{_STANDARDS}/governance",
            "standards",
        ),
        Root(
            "single_source_chunks",
            "Chunks",
            "Single source",
            _CHUNKS,
        ),
    ]


#: Declared once and served to the front end from `/api/model`. A list, and
#: rebuilt in place by configure_roots, so every module that imported it sees
#: the governance repository's folders without importing it again.
ROOTS: List[Root] = build_roots(DEFAULT_LAYOUT)


DEFAULT_ROOT_KEY = "ea_standards"


_BY_KEY: Dict[str, Root] = {root.key: root for root in ROOTS}


def configure_roots(manifest: Any) -> List[Root]:
    """Point the roots at a governance repository's folders, from its manifest.

    A folder the manifest does not name keeps its default. Updates ROOTS and
    the key index in place and returns the roots.
    """
    layout = dict(DEFAULT_LAYOUT)
    for key in layout:
        rel = manifest.rel(key) if manifest is not None else None
        if rel:
            layout[key] = rel
    ROOTS[:] = build_roots(layout)
    _BY_KEY.clear()
    _BY_KEY.update({root.key: root for root in ROOTS})
    return list(ROOTS)


def root_by_key(key: str) -> Root | None:
    return _BY_KEY.get(str(key or "").strip())


def root_groups() -> List[str]:
    """The group labels in declaration order, which is sidebar order."""
    groups: List[str] = []
    for root in ROOTS:
        if root.group not in groups:
            groups.append(root.group)
    return groups


def read_roots(repo_root: Path) -> List[Path]:
    """Every directory this surface may read from, in declaration order."""
    return [root.directory(repo_root) for root in ROOTS]


def write_roots(repo_root: Path) -> List[Path]:
    """Every directory a save may land in: read scope minus the unwritable roots."""
    return [root.directory(repo_root) for root in ROOTS if root.writable]


def resolve_repo_path(repo_root: Path, rel_path: str, *, for_write: bool = False) -> Path | None:
    """Resolve a repository-relative path, or None if it is out of scope.

    Ported from ArchPort's `_resolve_docs_path` with the order of operations
    preserved: normalise separators, refuse absolute paths and anything carrying
    a drive or scheme colon, resolve, and only then test containment against the
    allowed roots. A path that resolves onto a root directory rather than under
    it is contained by the same rule ArchPort used, and is refused a step later
    by the suffix allowlist, since a directory has no `.md` suffix.

    `for_write` narrows the roots to the writable ones and is the whole of the
    read/write scope split. Note that the suffix allowlist applies on both
    paths: ArchPort applied its equivalent to listings only, so its editor could
    write a `.json` into a directory the build parses as markdown.
    """
    raw = str(rel_path or "").strip().replace("\\", "/")
    if not raw or raw.startswith("/") or ":" in raw:
        return None
    if Path(raw).suffix.lower() not in READABLE_SUFFIXES:
        return None

    candidate = (repo_root / raw).resolve()
    for root in write_roots(repo_root) if for_write else read_roots(repo_root):
        try:
            root_resolved = root.resolve()
        except OSError:
            continue
        if candidate == root_resolved or candidate.is_relative_to(root_resolved):
            return candidate
    return None


def resolve_write_path(repo_root: Path, rel_path: str) -> Path | None:
    return resolve_repo_path(repo_root, rel_path, for_write=True)


def relative_to_repo(path: Path, repo_root: Path) -> str:
    """The forward-slash repository-relative path, which is what the model uses."""
    for base in (repo_root, repo_root.resolve()):
        try:
            return str(path.relative_to(base)).replace("\\", "/")
        except ValueError:
            continue
    return str(path).replace("\\", "/")
