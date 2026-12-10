"""The governance repository this toolchain publishes, and where it keeps things.

The governance content does not live in this repository. It lives in its own
repository, which says where everything is in a `governance.yaml` at its root
-- the same manifest terrane-governance reads. This module finds that
repository, reads the manifest, and turns its paths into the configuration
the build and the publish targets already understand, so neither has to assume
a layout.

Resolution order for the root, first match wins:

1. an explicit path (``--governance-root``);
2. the ``DOCS_STUDIO_GOVERNANCE_ROOT`` environment variable;
3. the nearest folder holding ``governance.yaml`` above a starting point --
   the build config's own folder when one is given, else the working
   directory.

A repository with no manifest is not a governance repository, and nothing
here guesses one.
"""

from __future__ import annotations

import copy
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Mapping, Optional, Tuple

import yaml

from .governance.approval_rules import ApprovalRulesError, parse_approval

#: This toolchain's own checkout, which holds the build script, the pinned
#: export toolchain and the diagram renderer.
TOOLCHAIN_ROOT = Path(__file__).resolve().parent.parent

MANIFEST_NAME = "governance.yaml"
ENV_VAR = "DOCS_STUDIO_GOVERNANCE_ROOT"
DEFAULT_PUBLISH_CONFIG = "config/publish.config.json"

#: The three branded templates a document export uses, by the name each has
#: in the templates folder and the key each has in the build config.
EXPORT_TEMPLATE_FILES: Tuple[Tuple[str, str], ...] = (
    ("reference_docx", "reference.docx"),
    ("export_css", "export.css"),
    ("export_html_template", "export_template.html"),
)

#: Manifest path keys whose folders are governed. A change under any of them
#: is a governance change whatever it does to the published output: content,
#: the text documents place, the templates and branding that shape how it
#: reads, and the pipeline files that pin which release of this toolchain
#: builds it -- the baseline and the head of a pull request are built by the
#: same release, so a release change is caught here rather than by comparing
#: their fingerprints -- and the platform profile, which says how the gate
#: resolves pull requests.
GOVERNED_PATH_KEYS: Tuple[str, ...] = (
    "principles",
    "standards",
    "patterns",
    "documents",
    "chunks",
    "fragments",
    "templates",
    "export_templates",
    "pipelines",
    "platform",
)


class GovernanceRepoError(ValueError):
    """The governance repository could not be found or read."""


@dataclass(frozen=True)
class GovernanceManifest:
    root: Path
    name: str = ""
    organization: str = ""
    paths: Dict[str, str] = field(default_factory=dict)
    variables: Dict[str, Any] = field(default_factory=dict)
    #: What an authored status reads as (`lifecycle: map:`), the one home of
    #: that decision; terrane-governance reads the same key.
    lifecycle_map: Dict[str, str] = field(default_factory=dict)
    #: Statuses whose records need a board sign-off (`approval: require:`).
    signoff_required: Tuple[str, ...] = ()
    #: The kinds of sign-off each of those statuses needs; `("board",)` for
    #: the list form.
    signoff_kinds: Dict[str, Tuple[str, ...]] = field(default_factory=dict)

    def rel(self, key: str) -> Optional[str]:
        """A manifest path as written, relative to the root, or None when unset."""
        value = self.paths.get(key)
        if value in (None, ""):
            return None
        return str(value).strip().strip("/").replace("\\", "/") or None

    def path(self, key: str) -> Optional[Path]:
        rel = self.rel(key)
        return (self.root / rel) if rel else None

    @property
    def publish_config(self) -> Path:
        return self.root / (self.rel("publish_config") or DEFAULT_PUBLISH_CONFIG)

    def governed_prefixes(self) -> Tuple[str, ...]:
        """Repository-relative folder prefixes whose changes need governance
        approval, each ending in a slash."""
        out = []
        for key in GOVERNED_PATH_KEYS:
            rel = self.rel(key)
            if rel:
                out.append(rel + "/")
        # The manifest names every other governed path, so it is governed too;
        # otherwise a pull request that needs no approval could repoint one.
        out.append(MANIFEST_NAME + "/")
        return tuple(sorted(set(out)))


def _find_upwards(start: Path) -> Optional[Path]:
    here = start.resolve()
    if here.is_file():
        here = here.parent
    for candidate in (here, *here.parents):
        if (candidate / MANIFEST_NAME).is_file():
            return candidate
    return None


def find_governance_root(
    explicit: Optional[os.PathLike | str] = None,
    *,
    start: Optional[os.PathLike | str] = None,
    environ: Optional[Mapping[str, str]] = None,
) -> Optional[Path]:
    """The governance repository's root, or None when there is none to find.

    An explicit path or the environment variable must point at a folder with
    a manifest; finding none there is an error rather than a fall-through, so
    a mistyped path never quietly builds something else.
    """
    env = os.environ if environ is None else environ
    for given, where in ((explicit, "--governance-root"), (env.get(ENV_VAR), ENV_VAR)):
        if given:
            root = Path(given).expanduser().resolve()
            if not (root / MANIFEST_NAME).is_file():
                raise GovernanceRepoError(f"{where} points at {root}, which has no {MANIFEST_NAME}")
            return root
    return _find_upwards(Path(start) if start else Path.cwd())


def load_manifest(root: os.PathLike | str) -> GovernanceManifest:
    root = Path(root).resolve()
    path = root / MANIFEST_NAME
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except FileNotFoundError as exc:
        raise GovernanceRepoError(f"{root} has no {MANIFEST_NAME}") from exc
    except yaml.YAMLError as exc:
        raise GovernanceRepoError(f"{path} is not valid YAML: {exc}") from exc
    if not isinstance(data, dict):
        raise GovernanceRepoError(f"{path} must be a mapping")
    paths = data.get("paths") or {}
    variables = data.get("variables") or {}
    lifecycle = data.get("lifecycle") or {}
    status_map = lifecycle.get("map") if isinstance(lifecycle, dict) else None
    if status_map is not None and not isinstance(status_map, dict):
        raise GovernanceRepoError(f"{path}: lifecycle.map must be a mapping")
    try:
        rules = parse_approval(data.get("approval"), str(path))
    except ApprovalRulesError as exc:
        raise GovernanceRepoError(str(exc)) from None
    if not isinstance(paths, dict) or not isinstance(variables, dict):
        raise GovernanceRepoError(f"{path}: paths and variables must be mappings")
    return GovernanceManifest(
        root=root,
        name=str(data.get("name") or ""),
        organization=str(data.get("organization") or ""),
        paths={str(k): ("" if v is None else str(v)) for k, v in paths.items()},
        variables=variables,
        lifecycle_map={str(k): str(v) for k, v in (status_map or {}).items()},
        signoff_required=tuple(rules.require),
        signoff_kinds={status: tuple(kinds) for status, kinds in rules.require.items()},
    )


def apply_lifecycle(cfg: Mapping[str, Any], manifest: GovernanceManifest) -> Dict[str, Any]:
    """The config with the manifest's status map as its lifecycle aliases.

    The manifest is the one home of what an authored status reads as, and
    terrane-governance reads it from there too; a publish config that restates
    an entry is overruled by the manifest, so the two toolchains cannot resolve
    the same document to different statuses.
    """
    out = copy.deepcopy(dict(cfg))
    governance = out.setdefault("governance", {})
    # What adoption needs is the repository's rule too: its board sign-off
    # requirement and whether it has named its organization.
    governance["signoff_required"] = list(manifest.signoff_required)
    governance["signoff_kinds"] = {status: list(kinds) for status, kinds in manifest.signoff_kinds.items()}
    governance["organization"] = manifest.organization
    if manifest.lifecycle_map:
        lifecycle = governance.setdefault("lifecycle", {})
        aliases = dict(lifecycle.get("status_aliases") or {})
        aliases.update(manifest.lifecycle_map)
        lifecycle["status_aliases"] = aliases
    return out


def apply_config_repository(cfg: Mapping[str, Any], config_path: os.PathLike | str) -> Dict[str, Any]:
    """A publish config read from inside a governance repository takes that
    repository's lifecycle map. A config outside one is returned as written."""
    root = _find_upwards(Path(config_path))
    if root is None:
        return dict(cfg)
    return apply_lifecycle(cfg, load_manifest(root))


def apply_manifest(cfg: Mapping[str, Any], manifest: GovernanceManifest) -> Dict[str, Any]:
    """The build config with the manifest's paths filled in.

    The publish config holds publishing settings only; where the content is,
    which templates brand the exports, and the document variables come from
    the manifest. A value the publish config does set is kept, so a
    deployment can still override one path without restating the rest.
    Every path stays relative to the governance root.
    """
    out = apply_lifecycle(cfg, manifest)

    source = out.setdefault("source_of_truth", {})
    for key, manifest_key, pattern in (
        ("principles_individual_glob", "principles", "*/*.md"),
        ("standards_individual_glob", "standards", "*/*.md"),
        ("patterns_glob", "patterns", "PAT-*.md"),
    ):
        rel = manifest.rel(manifest_key)
        if rel and not source.get(key):
            source[key] = f"{rel}/{pattern}"

    engine = out.setdefault("template_engine", {})
    for key, manifest_key in (
        ("fragments_root", "fragments"),
        ("chunks_root", "chunks"),
        ("chunk_registry_path", "chunk_registry"),
        ("doctype_registry_path", "doctype_registry"),
        ("glossary_registry_path", "glossary"),
    ):
        rel = manifest.rel(manifest_key)
        if rel and not engine.get(key):
            engine[key] = rel
    if manifest.variables and not engine.get("global_variables"):
        from .record_governance import NOT_YET

        # What an unapproved record's approval and version records show, under
        # the manifest's variables; a record's own fields override both.
        engine["global_variables"] = {**NOT_YET, "approval_status": "Not approved yet",
                                      **copy.deepcopy(manifest.variables)}

    templates_rel = manifest.rel("export_templates")
    if templates_rel:
        templates = out.setdefault("export_profiles", {}).setdefault("templates", {})
        for key, filename in EXPORT_TEMPLATE_FILES:
            if not templates.get(key) and (manifest.root / templates_rel / filename).is_file():
                templates[key] = f"{templates_rel}/{filename}"
    return out


def describe(manifest: GovernanceManifest) -> str:
    label = manifest.name or manifest.root.name
    return f"{label} ({manifest.root})"
