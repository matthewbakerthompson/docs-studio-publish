"""SharePoint publish target.

Thin adapter over `docs_studio_publish.sharepoint`. The Graph upload logic and
its result shape are deliberately left untouched so existing automation and
evidence consumers keep working; this only puts it behind the common contract.
"""

from __future__ import annotations

from typing import Any, Dict

from ..config import PublishConfig
from ..errors import PublishError
from ..sharepoint import dry_run_publish_package, publish_package
from .base import MODE_DRY_RUN, MODE_PUBLISH, PublishContext, PublishTarget

TARGET_NAME = "sharepoint"


class SharePointTarget(PublishTarget):
    name = TARGET_NAME
    description = "Upload the approved document bundle to a SharePoint library via Microsoft Graph."
    requires_network = True
    requires_package = True
    supports_target_override = True

    def _config(self, context: PublishContext) -> PublishConfig:
        config = PublishConfig.from_mapping({"publishing": {self.name: dict(context.target_config)}})
        remote_folder = str(context.overrides.get("remote_folder", "") or "")
        if remote_folder:
            from dataclasses import replace

            config = replace(config, remote_folder=remote_folder)
        return config

    def validate(self, context: PublishContext) -> None:
        super().validate(context)
        self._config(context).validate_for_dry_run()

    def plan(self, context: PublishContext) -> Dict[str, Any]:
        result = dry_run_publish_package(
            package_dir=context.require_package_dir(),
            config=self._config(context),
            evidence_path=context.evidence_path,
        )
        return {**result, "target_name": self.name, "mode": MODE_DRY_RUN}

    def publish(self, context: PublishContext) -> Dict[str, Any]:
        http_client = context.http_client or requests_client()
        result = publish_package(
            package_dir=context.require_package_dir(),
            config=self._config(context),
            http_client=http_client,
            evidence_path=context.evidence_path,
        )
        return {**result, "target_name": self.name, "mode": MODE_PUBLISH}


def requests_client() -> Any:
    """Build the default HTTP transport for a live publish."""
    try:
        import requests
    except ImportError as exc:
        raise PublishError(
            "The optional 'requests' dependency is required for live publish.",
            details={"dependency": "requests"},
        ) from exc
    return requests.Session()
