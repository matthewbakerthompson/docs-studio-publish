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


class ModelValidationError(PublishError):
    """The canonical model does not match the published schema contract."""

    code = "model_validation_error"


class ModelQualityError(PublishError):
    """The canonical model is structurally valid but not fit to publish."""

    code = "model_quality_error"


class ExportToolchainError(PublishError):
    """The pinned export toolchain declaration is missing, invalid, or out of scope.

    Separate from the model errors because the remedy is different: the content
    is fine and the renderer that would style it is not accounted for.
    """

    code = "export_toolchain_error"


class ApprovalAuthorizationError(PublishError):
    """The authorization inputs handed to the approval gate are unusable.

    Raised rather than returned, and deliberately not degraded into "group
    membership was not checked". A verifier that asked for group authorization
    and was given a blank group name has a configuration bug, and the only safe
    reading of that is a hard stop: silently continuing would produce a passing
    gate whose evidence claims a group was verified.
    """

    code = "approval_authorization_error"


class SeparationOfDutiesError(PublishError):
    """An approval was recorded by the principal who requested it.

    Raised at decision-construction time, where a self-approval is a programming
    or automation defect rather than untrusted input. The gate in
    `validate_approval_evidence` is the actual control, because approval evidence
    normally reaches the pipeline as JSON that no Python here constructed.
    """

    code = "approval_separation_of_duties_error"


class PublishTargetError(PublishError):
    """The requested publish target is unknown or misconfigured."""

    code = "publish_target_error"


class SharePointAuthError(PublishError):
    code = "sharepoint_auth_error"


class SharePointTargetError(PublishError):
    code = "sharepoint_target_error"


class SharePointUploadError(PublishError):
    code = "sharepoint_upload_error"
