"""Publish target contract.

A publish target turns approved governance content into something a downstream
system consumes. Two shapes exist and both are supported here:

* Remote targets (SharePoint) authenticate and push files over the network.
* Generated targets (Backstage, AuditBoard) render files that another system
  imports, so their `publish` writes to disk and needs no credentials.

Targets return plain dicts, matching the evidence and manifest conventions used
elsewhere in the package.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Mapping, Sequence

MODE_DRY_RUN = "dry-run"
MODE_PUBLISH = "publish"

ACTION_UPLOAD = "upload"
ACTION_WRITE = "write"


@dataclass(frozen=True)
class PublishContext:
    """Inputs available to a target. Not every target uses every field."""

    target_config: Mapping[str, Any] = field(default_factory=dict)
    model_path: Path | None = None
    package_dir: Path | None = None
    output_dir: Path | None = None
    evidence_path: Path | None = None
    overrides: Mapping[str, Any] = field(default_factory=dict)

    # The build config's top-level `governance` section. Every target shares one
    # lifecycle vocabulary, so it is supplied here rather than duplicated into
    # each `publishing.<target>` section. A target section may still carry its
    # own `governance` block, which wins for that target.
    governance: Mapping[str, Any] = field(default_factory=dict)

    # The build config's top-level `links` block of URL templates. Shared by
    # every target, so the organization's repository host is named once. A
    # target section's own templates still win for that target.
    links: Mapping[str, Any] = field(default_factory=dict)

    # Injected by the caller for network targets, so transport stays swappable
    # and tests never reach the network.
    http_client: Any | None = None

    def require_model_path(self) -> Path:
        if self.model_path is None:
            raise ValueError("This target requires --model.")
        return self.model_path

    def require_package_dir(self) -> Path:
        if self.package_dir is None:
            raise ValueError("This target requires --package-dir.")
        return self.package_dir

    def require_output_dir(self) -> Path:
        if self.output_dir is None:
            raise ValueError("This target requires --output-dir.")
        return self.output_dir


@dataclass(frozen=True)
class TargetAction:
    """One unit of work a target would perform, or did perform."""

    kind: str
    name: str
    detail: str = ""
    ok: bool = True

    def to_dict(self) -> Dict[str, Any]:
        return {
            "kind": self.kind,
            "name": self.name,
            "detail": self.detail,
            "ok": self.ok,
        }


def target_result(
    *,
    target: str,
    mode: str,
    ok: bool,
    actions: Sequence[TargetAction] = (),
    errors: Sequence[Dict[str, Any]] = (),
    extra: Mapping[str, Any] | None = None,
) -> Dict[str, Any]:
    """Assemble the common result envelope every target returns.

    `target_name` rather than `target` because the SharePoint result already uses
    `target` for its remote descriptor, and existing evidence consumers read it.
    """
    result: Dict[str, Any] = {
        "ok": ok,
        "target_name": target,
        "mode": mode,
        "dry_run": mode == MODE_DRY_RUN,
        "action_count": len(actions),
        "actions": [action.to_dict() for action in actions],
        "errors": list(errors),
    }
    if extra:
        result.update(extra)
    return result


class PublishTarget(ABC):
    """Base class for every publish destination."""

    name: str = ""
    description: str = ""

    # Declared so the CLI can fail fast with a useful message instead of
    # letting a target crash halfway through on a missing input.
    requires_network: bool = False
    requires_package: bool = False
    requires_model: bool = False
    requires_output_dir: bool = False

    # A target that can only tell a create from an update by looking at the
    # destination sets this, and the CLI supplies a transport for `dry-run` too.
    # Reading is not a side effect; `plan` must still never write.
    plan_reads_target: bool = False

    # Whether `--site-url`, `--tenant-id`, and `--client-id` mean anything here.
    # Only the targets that write to a tenant have a destination to redirect; a
    # generated target writes to `--output-dir` and redirecting it is what
    # `--output-dir` already is.
    supports_target_override: bool = False

    def governance_policy_config(self, context: PublishContext) -> Mapping[str, Any]:
        """The lifecycle policy this target should resolve statuses with.

        A target-section `governance` block wins, because a target that has to
        differ has said so explicitly. Otherwise the build config's single
        top-level section applies -- which is the one the organization's actually edits,
        and which used to be read by nothing because every target looked for it
        inside its own section.
        """
        section = context.target_config.get("governance")
        if isinstance(section, Mapping) and section:
            return section
        return context.governance or {}

    def validate(self, context: PublishContext) -> None:
        """Raise if the context cannot satisfy this target. Override to extend."""
        if self.requires_model:
            context.require_model_path()
        if self.requires_package:
            context.require_package_dir()
        if self.requires_output_dir:
            context.require_output_dir()

    @abstractmethod
    def plan(self, context: PublishContext) -> Dict[str, Any]:
        """Describe what a publish would do, without side effects on the target."""

    @abstractmethod
    def publish(self, context: PublishContext) -> Dict[str, Any]:
        """Perform the publish."""

    def describe(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "requires_network": self.requires_network,
            "requires_package": self.requires_package,
            "requires_model": self.requires_model,
            "requires_output_dir": self.requires_output_dir,
        }


def write_rendered_files(
    output_dir: Path,
    files: Mapping[str, str],
) -> List[TargetAction]:
    """Write rendered text files, creating parent directories as needed.

    Written with `newline=""` so the bytes on disk match the rendered string
    exactly. The default translation would rewrite every `\\n` to `\\r\\n` on
    Windows, which both corrupts content that already carries CRLF and makes
    output platform-dependent. Generated artifacts feed a hash-bound approval,
    so identical content must produce identical bytes everywhere.
    """
    actions: List[TargetAction] = []
    for relative_name in sorted(files):
        destination = output_dir / relative_name
        destination.parent.mkdir(parents=True, exist_ok=True)
        content = files[relative_name]
        with destination.open("w", encoding="utf-8", newline="") as handle:
            handle.write(content)
        actions.append(
            TargetAction(
                kind=ACTION_WRITE,
                name=relative_name,
                detail=f"{len(content.encode('utf-8'))} bytes",
            )
        )
    return actions


def plan_rendered_files(files: Mapping[str, str]) -> List[TargetAction]:
    """Describe files that would be written, without touching disk."""
    return [
        TargetAction(
            kind=ACTION_WRITE,
            name=relative_name,
            detail=f"{len(files[relative_name].encode('utf-8'))} bytes",
        )
        for relative_name in sorted(files)
    ]
