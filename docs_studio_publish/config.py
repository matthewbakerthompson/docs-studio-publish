from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict

from .errors import PublishConfigError
from .targeting import ENVIRONMENT_PRODUCTION


_MISSING = object()

# Keys that exist to explain the section to whoever opens it next. Read by
# nothing on purpose, and named here so the unrecognized-key report can tell
# deliberate prose from a key that silently does nothing.
DOCUMENTATION_KEYS = ("notes",)
DOCUMENTATION_KEY_SUFFIX = "_notes"

SHAREPOINT_KNOWN_KEYS = (
    "tenant_id",
    "client_id",
    "site_url",
    "document_library",
    "credential_env_var",
    "remote_folder",
    "max_retries",
    "retry_delay_seconds",
    "environment",
    "allow_target_override",
    "override_allowed_site_prefixes",
    "overridden_fields",
)


def unrecognized_keys(section: Dict[str, Any], known: Any) -> list:
    """Keys in a config section that no code reads and no convention explains.

    There must be no third state in which a key exists, looks meaningful, and
    does nothing -- `publishing.sharepoint.mode` was exactly that, and its
    neighbouring `notes` told operators to set it. So every unknown key is
    reported into the target descriptor and therefore into publish evidence,
    and documentation keys are excluded by a stated rule rather than by being
    individually remembered.
    """
    allowed = set(known)
    return sorted(
        key
        for key in section
        if key not in allowed
        and key not in DOCUMENTATION_KEYS
        and not str(key).endswith(DOCUMENTATION_KEY_SUFFIX)
    )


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
    # Whether this section is the governed production destination. Explicit in
    # configuration rather than inferred from whether a site happens to be
    # filled in. `overridden_fields` is written by `targeting.resolve_target_section`
    # and never authored; it is what makes a redirected run self-describing in
    # evidence.
    environment: str = ENVIRONMENT_PRODUCTION
    overridden_fields: tuple = ()
    unrecognized_keys: tuple = ()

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
            environment=str(sp_cfg.get("environment") or ENVIRONMENT_PRODUCTION),
            overridden_fields=tuple(sp_cfg.get("overridden_fields") or ()),
            unrecognized_keys=tuple(unrecognized_keys(sp_cfg, SHAREPOINT_KNOWN_KEYS)),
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


def read_config_file(config_path: Path) -> Dict[str, Any]:
    """Read a publish configuration document."""
    try:
        data = json.loads(config_path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise PublishConfigError(
            "Publish configuration file not found.",
            details={"path": str(config_path)},
        ) from exc
    except json.JSONDecodeError as exc:
        raise PublishConfigError(
            "Publish configuration file is not valid JSON.",
            details={"reason": "invalid_json", "path": str(config_path)},
        ) from exc

    if not isinstance(data, dict):
        raise PublishConfigError(
            "Publish configuration must be a JSON object.",
            details={"invalid_sections": ["root"]},
        )
    # A config that lives in a governance repository resolves statuses with
    # that repository's lifecycle map, the same one terrane-governance reads.
    from .governance_repo import apply_config_repository

    return apply_config_repository(data, config_path)


def load_publish_config(config_path: Path) -> PublishConfig:
    return PublishConfig.from_mapping(read_config_file(config_path))


def load_target_config(config_path: Path, target: str) -> Dict[str, Any]:
    """Return the `publishing.<target>` section for any publish target.

    Targets own their own settings, so this stays deliberately untyped: each
    target validates the keys it actually needs.
    """
    data = read_config_file(config_path)
    publishing = data.get("publishing", {})
    if not isinstance(publishing, dict):
        raise PublishConfigError(
            "Publish configuration section is invalid.",
            details={"invalid_sections": ["publishing"]},
        )

    section = publishing.get(target, {})
    if section is None:
        section = {}
    if not isinstance(section, dict):
        raise PublishConfigError(
            f"Publish configuration for target {target!r} is invalid.",
            details={"invalid_sections": [f"publishing.{target}"]},
        )
    return dict(section)


def configured_target_names(config_path: Path) -> list:
    """List the targets that have a `publishing.<target>` section."""
    data = read_config_file(config_path)
    publishing = data.get("publishing", {})
    if not isinstance(publishing, dict):
        return []
    return sorted(key for key, value in publishing.items() if isinstance(value, dict))
