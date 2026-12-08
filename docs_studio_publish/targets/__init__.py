"""Publish target registry.

Targets are registered by name so the CLI, the pipeline, and tests all resolve
destinations the same way.
"""

from __future__ import annotations

from typing import Dict, List

from ..errors import PublishTargetError
from .auditboard import AuditBoardTarget
from .backstage import BackstageTarget
from .oscal import OscalCatalogTarget
from .base import (
    ACTION_UPLOAD,
    ACTION_WRITE,
    MODE_DRY_RUN,
    MODE_PUBLISH,
    PublishContext,
    PublishTarget,
    TargetAction,
    target_result,
)
from .sharepoint_site import SharePointSiteTarget
from .sharepoint_target import SharePointTarget
from .site import StaticSiteTarget

_TARGET_CLASSES = (
    SharePointTarget,
    SharePointSiteTarget,
    StaticSiteTarget,
    BackstageTarget,
    AuditBoardTarget,
    OscalCatalogTarget,
)

_REGISTRY: Dict[str, PublishTarget] = {
    target_class.name: target_class() for target_class in _TARGET_CLASSES
}

DEFAULT_TARGET = SharePointTarget.name


def available_target_names() -> List[str]:
    return sorted(_REGISTRY)


def get_target(name: str) -> PublishTarget:
    try:
        return _REGISTRY[name]
    except KeyError:
        raise PublishTargetError(
            f"Unknown publish target {name!r}.",
            details={"target": name, "available_targets": available_target_names()},
        ) from None


def describe_targets() -> List[Dict[str, object]]:
    return [_REGISTRY[name].describe() for name in available_target_names()]


__all__ = [
    "ACTION_UPLOAD",
    "ACTION_WRITE",
    "DEFAULT_TARGET",
    "MODE_DRY_RUN",
    "MODE_PUBLISH",
    "AuditBoardTarget",
    "BackstageTarget",
    "PublishContext",
    "PublishTarget",
    "SharePointSiteTarget",
    "SharePointTarget",
    "StaticSiteTarget",
    "TargetAction",
    "available_target_names",
    "describe_targets",
    "get_target",
    "target_result",
]
