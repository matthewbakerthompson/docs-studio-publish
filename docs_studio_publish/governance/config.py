"""Where a governance repository keeps things, and what it calls itself.

A repository says so in `governance.yaml` at its root. One without that file
is read with the layout the method's own governance repository has, and the
organization variables its older single-source config held, so a repository
that predates the package builds the same as it did before; `terrane-governance
init` writes the file out in full, and a repository that wants another layout
changes it there.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Optional

from .approval_rules import ApprovalRules, ApprovalRulesError, parse_approval
from .yamlish import YamlError, as_bool, loads

CONFIG_NAME = "governance.yaml"
#: The single-source config the method's repository carried before the package.
LEGACY_CONFIG = "docs/single_source/doc_system_config.v1.json"

#: Each path is relative to the repository's root.
DEFAULT_PATHS: Dict[str, str] = {
    "principles": "DocsStudio/EAFoundations/Principles",
    "standards": "DocsStudio/EAFoundations/Standards",
    "patterns": "DocsStudio/EAFoundations/Patterns",
    "documents": "DocsStudio/enterprise_docs",
    # The standards as one table; optional, and checked against the
    # documents when it is there.
    "catalog": "docs/standards/standards_catalog.enterprise.v1.csv",
    "chunks": "docs/single_source/chunks",
    "chunk_registry": "docs/single_source/chunks/registry/chunk_registry.v1.json",
    "fragments": "docs/single_source/fragments",
    # Which chunks each type of document must place.
    "doctype_registry": "docs/single_source/schemas/doctype_registry.v1.json",
    # The templates `terrane-governance new` starts a document from.
    "templates": "docs/single_source/templates",
    "glossary": "docs/single_source/glossary/glossary_registry.v1.json",
    "index": "index/governance.v1.json",
    # The policy and control registers: one row a policy, one row a control,
    # with the columns process-studio and terrane use. Optional; the index
    # lists them when they are there.
    "policy_register": "",
    "control_register": "",
    # The publication register is committed: it is the record of what was
    # published, and a record kept under an ignored folder is not one.
    "register": "register",
    # A board's sign-offs, one file each, committed beside the register.
    "signoffs": "register/signoffs",
    # Written once by `signoff baseline`: the text each record had when approval kinds began.
    "baseline": "register/baseline.v1.json",
    "out": "artifacts/governance",
}

#: The folder an enterprise document sits in says what kind it is.
DEFAULT_DOCUMENT_KINDS: Dict[str, str] = {
    "policies": "policy", "procedures": "procedure", "guidelines": "guideline",
    "standards": "enterprise_standard", "work_instructions": "work_instruction", "templates": "template",
}

DEFAULT_VARIABLES: Dict[str, Any] = {
    "org": {"name": "<YOUR_ORG>", "classification": "Internal Use", "governance": "Architecture Review Board"},
    # The document footer's "Source System": the governance repository
    # itself, by default the organization's.
    "system": {"name": "<YOUR_ORG>", "version": "v1.0"},
}

#: The keys `governance.yaml` takes at its top level.
KEYS = {"name", "organization", "paths", "variables", "lifecycle", "document_kinds", "site", "estate", "charts",
        "new", "approval"}


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class Config:
    root: Path
    name: str = "Architecture governance"
    organization: str = "<YOUR_ORG>"
    paths: Dict[str, str] = field(default_factory=lambda: dict(DEFAULT_PATHS))
    variables: Dict[str, Any] = field(default_factory=lambda: dict(DEFAULT_VARIABLES))
    #: Authored status, lower case, to the governed word (`lifecycle.py`).
    lifecycle: Dict[str, str] = field(default_factory=dict)
    document_kinds: Dict[str, str] = field(default_factory=lambda: dict(DEFAULT_DOCUMENT_KINDS))
    site: Dict[str, Any] = field(default_factory=dict)
    #: A terrane estate beside the governance, whose library patterns name
    #: these patterns by id; relative to the root.
    estate: str = ""
    #: `mermaid: terrane | source`, and whether the traceability charts draw.
    charts: Dict[str, Any] = field(default_factory=dict)
    #: Changes to the kinds `terrane-governance new` writes (`templates.py`).
    new: Dict[str, Any] = field(default_factory=dict)
    #: The governed statuses a record holds only with a board sign-off on
    #: its present text (`approval: require: Adopted`); none by default.
    signoff_required: frozenset = frozenset()
    #: The whole `approval:` block: the kinds of sign-off each status needs,
    #: and what counts as a record's requirements.
    approval: ApprovalRules = field(default_factory=ApprovalRules)
    #: Where the settings came from: the file, the older config, or defaults.
    source: str = "defaults"

    def path(self, key: str) -> Optional[Path]:
        rel = self.paths.get(key)
        return (self.root / rel) if rel else None

    def rel(self, path: Path) -> str:
        try:
            return Path(path).resolve().relative_to(self.root.resolve()).as_posix()
        except ValueError:
            return Path(path).as_posix()

    def chart_option(self, key: str, default: Any) -> Any:
        return self.charts.get(key, default)

    @property
    def draw_traceability(self) -> bool:
        return as_bool(self.charts.get("traceability", "true"), True)

    @property
    def mermaid_mode(self) -> str:
        return str(self.charts.get("mermaid") or "terrane").strip().lower()

    @property
    def library_source(self) -> str:
        """Whose library patterns name these patterns: "estate" when an
        estate is set, "shipped" when the settings say terrane's own
        library was written for this governance, else "none".

        Never assumed: a library pattern's `method_ref: PAT-001` means this
        repository's PAT-001 only if the two were written for each other,
        and an organization's own PAT-001 shown as built from terrane's
        API front door would be a confident wrong answer."""
        if self.estate:
            return "estate"
        return "shipped" if str(self.charts.get("library") or "").strip().lower() == "shipped" else "none"


def _merge(base: Dict[str, Any], extra: Any, where: str) -> Dict[str, Any]:
    if extra in (None, ""):
        return dict(base)
    if not isinstance(extra, dict):
        raise ConfigError("%s: %s is a mapping" % (CONFIG_NAME, where))
    out = dict(base)
    out.update({str(k): v for k, v in extra.items()})
    return out


def _approval(value: Any) -> ApprovalRules:
    try:
        return parse_approval(value, CONFIG_NAME)
    except ApprovalRulesError as exc:
        raise ConfigError(str(exc)) from None


def load_config(root: Path) -> Config:
    """The repository's settings: `governance.yaml`, else the older config's
    variables over the default layout, else the defaults."""
    root = Path(root)
    if not root.is_dir():
        raise ConfigError("%s is not a folder" % root)
    path = root / CONFIG_NAME
    if path.is_file():
        try:
            data = loads(path.read_text(encoding="utf-8"))
        except YamlError as exc:
            raise ConfigError("%s: %s" % (CONFIG_NAME, exc)) from None
        if not isinstance(data, dict):
            raise ConfigError("%s: a mapping of settings" % CONFIG_NAME)
        unknown = sorted(set(data) - KEYS)
        if unknown:
            raise ConfigError("%s does not take %s; it takes %s" % (CONFIG_NAME, ", ".join(unknown),
                                                                  ", ".join(sorted(KEYS))))
        lifecycle = data.get("lifecycle") or {}
        if not isinstance(lifecycle, dict):
            raise ConfigError("%s: lifecycle is a mapping" % CONFIG_NAME)
        status_map = lifecycle.get("map") or {}
        if not isinstance(status_map, dict):
            raise ConfigError("%s: lifecycle.map is a mapping of authored status to governed status" % CONFIG_NAME)
        approval = _approval(data.get("approval"))
        return Config(
            root=root,
            name=str(data.get("name") or "Architecture governance"),
            organization=str(data.get("organization") or "<YOUR_ORG>"),
            paths=_merge(DEFAULT_PATHS, data.get("paths"), "paths"),
            variables=_merge(DEFAULT_VARIABLES, data.get("variables"), "variables"),
            lifecycle={str(k).strip().lower(): str(v).strip() for k, v in status_map.items()},
            document_kinds=_merge(DEFAULT_DOCUMENT_KINDS, data.get("document_kinds"), "document_kinds"),
            site=_merge({}, data.get("site"), "site"),
            estate=str(data.get("estate") or ""),
            charts=_merge({}, data.get("charts"), "charts"),
            new=_merge({}, data.get("new"), "new"),
            signoff_required=frozenset(approval.require),
            approval=approval,
            source=CONFIG_NAME,
        )
    legacy = root / LEGACY_CONFIG
    if legacy.is_file():
        try:
            data = json.loads(legacy.read_text(encoding="utf-8"))
        except ValueError as exc:
            raise ConfigError("%s: %s" % (LEGACY_CONFIG, exc)) from None
        variables = dict(DEFAULT_VARIABLES)
        variables.update((data.get("template_engine") or {}).get("global_variables") or {})
        organization = str((variables.get("system") or {}).get("name") or "<YOUR_ORG>")
        return Config(root=root, name=str(data.get("name") or "Architecture governance"), organization=organization,
                      variables=variables, source=LEGACY_CONFIG)
    return Config(root=root)


def config_text(name: str, organization: str) -> str:
    """`governance.yaml` written out in full, for `init`."""
    lines = [
        "# What this governance repository calls itself and where it keeps things.",
        "# Read by terrane-governance; every path is relative to this file.",
        "name: %s" % name,
        "organization: %s" % organization,
        "",
        "paths:",
    ]
    lines += ["  %s: %s" % (k, v) for k, v in STARTER_PATHS.items()]
    lines += [
        "",
        "# {{org.name}} and the rest, in any document or chunk.",
        "variables:",
        "  org:",
        "    name: %s" % organization,
        "    classification: Internal Use",
        "    governance: Architecture Review Board",
        "  system:",
        "    name: %s governance" % organization,
        "    version: v1.0",
        "",
        "# What an authored status means here. The governed words are Draft,",
        "# Proposed, Adopted, Deferred, Deprecated and Retired. Adopted is asserted;",
        "# Deprecated stays in force until Retired.",
        "lifecycle:",
        "  map:",
        "    Active: Proposed",
        "    Approved: Proposed",
        "",
        "charts:",
        "  # Mermaid flowcharts drawn by terrane where it is installed, or kept as source.",
        "  mermaid: terrane",
        "  traceability: true",
        "  # Whose library patterns name these patterns by id: set estate: to a",
        "  # terrane estate's folder, or library: shipped when this governance is",
        "  # the one terrane's own library was written for. None by default.",
        "  library: none",
        "",
        "# A board's decision is recorded with `terrane-governance signoff record` and",
        "# binds to the text it approved. Name the statuses a record holds only with",
        "# one: `require: Adopted` holds every Adopted record to a board sign-off.",
        "# Or name the kinds each status needs (editorial, adoption_review, board):",
        "#   require:",
        "#     Proposed: [editorial, adoption_review]",
        "#     Adopted: [editorial, adoption_review, board]",
        "approval:",
        "  require: none",
        "",
        "# estate: ../our-estate",
        "",
    ]
    return "\n".join(lines)


#: The layout `init` starts a repository with: plain folders by kind.
STARTER_PATHS: Dict[str, str] = {
    "principles": "principles",
    "standards": "standards",
    "patterns": "patterns",
    "documents": "documents",
    "catalog": "",
    "chunks": "chunks",
    "chunk_registry": "chunks/registry.json",
    "fragments": "fragments",
    "doctype_registry": "chunks/doctypes.json",
    "templates": "templates",
    "glossary": "glossary.json",
    "index": "index/governance.v1.json",
    "register": "register",
    # A board's sign-offs, one file each, committed beside the register.
    "signoffs": "register/signoffs",
    "out": "artifacts/governance",
}
