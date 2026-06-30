from __future__ import annotations

from typing import Any, Dict


class PublishError(Exception):
    """Base error with a stable code for API and CLI callers."""

    code = "publish_error"

    def __init__(self, message: str, *, details: Dict[str, Any] | None = None):
        super().__init__(message)
        self.message = message
        self.details = details or {}

    def to_dict(self) -> Dict[str, Any]:
        return {
            "code": self.code,
            "message": self.message,
            "details": self.details,
        }


class PublishConfigError(PublishError):
    code = "publish_config_missing"


class MissingSecretError(PublishError):
    code = "publish_secret_missing"


class ManifestValidationError(PublishError):
    code = "manifest_validation_error"


class SharePointAuthError(PublishError):
    code = "sharepoint_auth_error"


class SharePointTargetError(PublishError):
    code = "sharepoint_target_error"


class SharePointUploadError(PublishError):
    code = "sharepoint_upload_error"
