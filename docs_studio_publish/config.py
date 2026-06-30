from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict

from .errors import PublishConfigError


_MISSING = object()


@dataclass(frozen=True)
class PublishConfig:
    tenant_id: str = ""
    client_id: str = ""
    site_url: str = ""
    document_library: str = "Documents"
    credential_env_var: str = "SHAREPOINT_CLIENT_SECRET"
    remote_folder: str = ""
    max_retries: int = 3
    retry_delay_seconds: float = 2.0

    @classmethod
    def from_mapping(cls, data: Dict[str, Any]) -> "PublishConfig":
        if not isinstance(data, dict):
            raise PublishConfigError(
                "Publish configuration must be a JSON object.",
                details={"invalid_sections": ["root"]},
            )

        publishing_cfg = data.get("publishing", {})
        if not isinstance(publishing_cfg, dict):
            raise PublishConfigError(
                "Publish configuration section is invalid.",
                details={"invalid_sections": ["publishing"]},
            )

        sp_cfg = publishing_cfg.get("sharepoint", {})
        if not isinstance(sp_cfg, dict):
            raise PublishConfigError(
                "SharePoint publish configuration section is invalid.",
                details={"invalid_sections": ["publishing.sharepoint"]},
            )

        invalid_fields = []
        string_values = {}
        string_defaults = {
            "tenant_id": "",
            "client_id": "",
            "site_url": "",
            "document_library": "Documents",
            "credential_env_var": "SHAREPOINT_CLIENT_SECRET",
            "remote_folder": "",
        }
        for field_name, default in string_defaults.items():
            try:
                string_values[field_name] = _string_value_or_default(sp_cfg, field_name, default)
            except TypeError:
                invalid_fields.append(field_name)
                string_values[field_name] = default

        try:
            max_retries = _non_negative_int_value_or_default(sp_cfg, "max_retries", 3)
        except (TypeError, ValueError):
            invalid_fields.append("max_retries")
            max_retries = 3

        try:
            retry_delay_seconds = _non_negative_float_value_or_default(
                sp_cfg, "retry_delay_seconds", 2.0
            )
        except (TypeError, ValueError):
            invalid_fields.append("retry_delay_seconds")
            retry_delay_seconds = 2.0

        if invalid_fields:
            raise PublishConfigError(
                "SharePoint publish configuration contains invalid values.",
                details={"invalid_fields": invalid_fields},
            )

        return cls(
            tenant_id=string_values["tenant_id"],
            client_id=string_values["client_id"],
            site_url=string_values["site_url"],
            document_library=string_values["document_library"],
            credential_env_var=string_values["credential_env_var"],
            remote_folder=string_values["remote_folder"],
            max_retries=max_retries,
            retry_delay_seconds=retry_delay_seconds,
        )

    def validate_for_dry_run(self) -> None:
        if not self.document_library:
            raise PublishConfigError(
                "SharePoint document_library is required.",
                details={"missing_fields": ["document_library"]},
            )

    def validate_for_publish(self) -> None:
        missing = []
        if not self.tenant_id:
            missing.append("tenant_id")
        if not self.client_id:
            missing.append("client_id")
        if not self.site_url:
            missing.append("site_url")
        if not self.document_library:
            missing.append("document_library")
        if not self.credential_env_var:
            missing.append("credential_env_var")
        if missing:
            raise PublishConfigError(
                "SharePoint publish configuration is incomplete.",
                details={"missing_fields": missing},
            )


def _value_or_default(data: Dict[str, Any], key: str, default: Any) -> Any:
    value = data.get(key, _MISSING)
    if value is _MISSING or value is None:
        return default
    return value


def _string_value_or_default(data: Dict[str, Any], key: str, default: str) -> str:
    value = _value_or_default(data, key, default)
    if not isinstance(value, str):
        raise TypeError(f"{key} must be a string")
    return value


def _non_negative_int_value_or_default(data: Dict[str, Any], key: str, default: int) -> int:
    value = _value_or_default(data, key, default)
    if isinstance(value, bool):
        raise TypeError(f"{key} must be an integer")
    parsed = int(value)
    if parsed < 0:
        raise ValueError(f"{key} must be non-negative")
    return parsed


def _non_negative_float_value_or_default(data: Dict[str, Any], key: str, default: float) -> float:
    value = _value_or_default(data, key, default)
    if isinstance(value, bool):
        raise TypeError(f"{key} must be a number")
    parsed = float(value)
    if parsed < 0:
        raise ValueError(f"{key} must be non-negative")
    return parsed


def load_publish_config(config_path: Path) -> PublishConfig:
    try:
        data = json.loads(config_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise PublishConfigError(
            "Publish configuration file is not valid JSON.",
            details={"reason": "invalid_json", "path": str(config_path)},
        ) from exc
    return PublishConfig.from_mapping(data)
