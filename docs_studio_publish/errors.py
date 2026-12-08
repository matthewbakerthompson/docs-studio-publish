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


class SharePointPermissionError(PublishError):
    """The token authenticated but the tenant refused the operation.

    Separated from the auth error so the CLI can name the missing application
    permission instead of implying the credential itself is wrong.
    """

    code = "sharepoint_permission_error"


class SharePointPageError(PublishError):
    """A site page could not be created, updated, or published."""

    code = "sharepoint_page_error"


class SharePointCertificateError(PublishError):
    """The certificate credential is missing, unreadable, or expired.

    Distinct from the auth error because the remedy is different: the operator
    has to fix a file, an environment variable, or a rotation, not a scope.

    Details for this error carry file paths and environment variable *names*
    only. Never put key material, a passphrase, or a decoded PEM in them: this
    dict is serialized into CLI output and publish evidence.
    """

    code = "sharepoint_certificate_error"


class SharePointRestError(PublishError):
    """A SharePoint REST operation failed.

    Navigation and the site home page have no Microsoft Graph equivalent, so
    they go through `_api/...`, which has its own auth rules and its own failure
    modes.
    """

    code = "sharepoint_rest_error"
