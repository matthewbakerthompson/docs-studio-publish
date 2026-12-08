from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Any, Dict, List, Protocol
from urllib.parse import quote, urlparse

from .config import PublishConfig
from .credentials import GRAPH_RESOURCE
from .evidence import build_evidence, write_evidence
from .errors import (
    MissingSecretError,
    SharePointAuthError,
    SharePointTargetError,
    SharePointUploadError,
)
from .manifest import validate_package


class HttpResponse(Protocol):
    status_code: int
    headers: Dict[str, str]
    text: str

    def json(self) -> Dict[str, Any]:
        ...

    def raise_for_status(self) -> None:
        ...


class HttpClient(Protocol):
    def post(
        self, url: str, *, data: Dict[str, str], timeout: int
    ) -> HttpResponse:
        ...

    def get(
        self, url: str, *, headers: Dict[str, str], timeout: int
    ) -> HttpResponse:
        ...

    def put(
        self,
        url: str,
        *,
        headers: Dict[str, str],
        data: bytes,
        timeout: int,
    ) -> HttpResponse:
        ...


_CONTENT_TYPES = {
    ".css": "text/css",
    ".doc": "application/msword",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".htm": "text/html",
    ".html": "text/html",
    ".jpeg": "image/jpeg",
    ".jpg": "image/jpeg",
    ".js": "application/javascript",
    ".json": "application/json",
    ".md": "text/markdown",
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".ppt": "application/vnd.ms-powerpoint",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    ".svg": "image/svg+xml",
    ".txt": "text/plain",
    ".xls": "application/vnd.ms-excel",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".zip": "application/zip",
}


def _target_dict(config: PublishConfig) -> Dict[str, Any]:
    """The destination descriptor that reaches the result and publish evidence.

    `environment` and `overridden_fields` are here so a build log can be read
    afterwards and answer "where did this go" without anyone having to reconstruct
    the command line. A redirected run is marked `non_production`, which is what
    stops its evidence being mistaken for the production publish of record.
    """
    descriptor: Dict[str, Any] = {
        "site_url": config.site_url,
        "document_library": config.document_library,
        "remote_folder": config.remote_folder,
        "environment": config.environment,
        "overridden_fields": list(config.overridden_fields),
    }
    if config.unrecognized_keys:
        descriptor["unrecognized_config_keys"] = list(config.unrecognized_keys)
    return descriptor


def _remote_path(file_name: str, remote_folder: str = "") -> str:
    normalized_file_name = file_name.replace("\\", "/").lstrip("/")
    normalized_folder = remote_folder.replace("\\", "/").strip("/")
    if normalized_folder:
        return f"{normalized_folder}/{normalized_file_name}"
    return normalized_file_name


def _safe_remote_path(file_name: str, remote_folder: str = "") -> str:
    normalized_file_name = file_name.replace("\\", "/")
    normalized_folder = remote_folder.replace("\\", "/")
    if _looks_absolute(normalized_file_name) or _looks_absolute(normalized_folder):
        raise ValueError("Remote path must be relative.")

    if normalized_folder:
        remote_path = f"{normalized_folder}/{normalized_file_name}"
    else:
        remote_path = normalized_file_name

    segments = remote_path.split("/")
    if any(segment in ("", ".", "..") for segment in segments):
        raise ValueError("Remote path contains unsafe path segments.")
    return remote_path


def _looks_absolute(path_value: str) -> bool:
    return (
        path_value.startswith("/")
        or path_value.startswith("\\")
        or (len(path_value) >= 2 and path_value[1] == ":")
    )


def _encoded_graph_path(remote_path: str) -> str:
    return "/".join(quote(segment, safe="") for segment in remote_path.split("/"))


def _guess_content_type(path: Path) -> str:
    return _CONTENT_TYPES.get(path.suffix.lower(), "application/octet-stream")


def dry_run_publish_package(
    package_dir: Path,
    config: PublishConfig,
    evidence_path: Path | None = None,
) -> Dict[str, Any]:
    config.validate_for_dry_run()
    package = validate_package(package_dir)
    target = _target_dict(config)
    files = _dry_run_files(package.files, config.remote_folder)
    errors: List[Dict[str, Any]] = []

    result = {
        "ok": True,
        "dry_run": True,
        "file_count": len(files),
        "package": package.to_dict(),
        "target": target,
        "files": files,
        "errors": errors,
    }

    if evidence_path is not None:
        evidence = build_evidence(
            mode="dry-run",
            status="ok",
            package=result["package"],
            target=target,
            files=files,
            errors=errors,
        )
        write_evidence(evidence, evidence_path)

    return result


def publish_package(
    *,
    package_dir: Path,
    config: PublishConfig,
    http_client: HttpClient,
    evidence_path: Path | None = None,
) -> Dict[str, Any]:
    config.validate_for_publish()
    package = validate_package(package_dir)
    target = _target_dict(config)
    client = GraphSharePointClient(config=config, http_client=http_client)
    client.authenticate()

    results: List[Dict[str, Any]] = []
    errors: List[Dict[str, Any]] = []
    for file_info in package.files:
        try:
            upload_result = client.upload_file(
                Path(file_info["path"]),
                remote_folder=config.remote_folder,
                remote_name=file_info["name"],
            )
            results.append({**file_info, **upload_result})
        except SharePointUploadError as exc:
            error = exc.to_dict()
            errors.append(error)
            results.append({**file_info, "ok": False, "error": error})

    ok = not errors
    if evidence_path is not None:
        evidence = build_evidence(
            mode="publish",
            status="ok" if ok else "failed",
            package=package.to_dict(),
            target=target,
            files=results,
            errors=errors,
        )
        write_evidence(evidence, evidence_path)

    return {
        "ok": ok,
        "dry_run": False,
        "file_count": len(results),
        "package": package.to_dict(),
        "target": target,
        "files": results,
        "errors": errors,
    }


class GraphSharePointClient:
    GRAPH_BASE = "https://graph.microsoft.com/v1.0"
    TOKEN_URL = "https://login.microsoftonline.com/{tenant_id}/oauth2/v2.0/token"

    def __init__(
        self,
        *,
        config: PublishConfig,
        http_client: HttpClient,
        token_provider: Any | None = None,
    ):
        self.config = config
        self.http_client = http_client
        # Supplied when the caller already owns a credential that may be a
        # certificate, and when a sibling client must not acquire a second token
        # for the same app. Absent for the document-library path, which has only
        # ever needed a client secret.
        self._token_provider = token_provider
        self._access_token: str | None = None
        self._site_id: str | None = None
        self._drive_id: str | None = None

    def authenticate(self) -> str:
        self.config.validate_for_publish()
        if self._token_provider is not None:
            self._access_token = self._token_provider.token_for(GRAPH_RESOURCE)
            return self._access_token

        client_secret = os.environ.get(self.config.credential_env_var, "")
        if not client_secret:
            raise MissingSecretError(
                f"Client secret not found in environment variable '{self.config.credential_env_var}'.",
                details={"credential_env_var": self.config.credential_env_var},
            )

        try:
            response = self.http_client.post(
                self.TOKEN_URL.format(tenant_id=self.config.tenant_id),
                data={
                    "grant_type": "client_credentials",
                    "client_id": self.config.client_id,
                    "client_secret": client_secret,
                    "scope": "https://graph.microsoft.com/.default",
                },
                timeout=30,
            )
            response.raise_for_status()
            self._access_token = response.json()["access_token"]
        except Exception as exc:
            raise SharePointAuthError("Failed to authenticate with Microsoft Graph.") from exc

        return self._access_token

    def resolve_site_id(self) -> str:
        if self._site_id:
            return self._site_id

        parsed = urlparse(self.config.site_url)
        if not parsed.hostname or not parsed.path:
            raise SharePointTargetError(
                "SharePoint site_url must include a host and site path.",
                details={"site_url": self.config.site_url},
            )

        try:
            response = self.http_client.get(
                f"{self.GRAPH_BASE}/sites/{parsed.hostname}:{parsed.path.rstrip('/')}",
                headers=self._headers(),
                timeout=30,
            )
            response.raise_for_status()
            self._site_id = response.json()["id"]
        except Exception as exc:
            raise SharePointTargetError("Failed to resolve SharePoint site.") from exc

        return self._site_id

    def resolve_drive_id(self) -> str:
        if self._drive_id:
            return self._drive_id

        try:
            response = self.http_client.get(
                f"{self.GRAPH_BASE}/sites/{self.resolve_site_id()}/drives",
                headers=self._headers(),
                timeout=30,
            )
            response.raise_for_status()
            drives = response.json().get("value", [])
        except Exception as exc:
            raise SharePointTargetError("Failed to list SharePoint document libraries.") from exc

        for drive in drives:
            if drive.get("name", "").lower() == self.config.document_library.lower():
                self._drive_id = drive.get("id")
                break

        if not self._drive_id:
            raise SharePointTargetError(
                f"Document library '{self.config.document_library}' not found.",
                details={"document_library": self.config.document_library},
            )

        return self._drive_id

    def upload_file(
        self,
        local_path: Path,
        remote_folder: str = "",
        remote_name: str | None = None,
    ) -> Dict[str, Any]:
        content = local_path.read_bytes()
        upload_name = remote_name or local_path.name
        try:
            remote_path = _safe_remote_path(upload_name, remote_folder)
        except ValueError as exc:
            raise SharePointUploadError(
                "Remote SharePoint path is unsafe.",
                details={"remote_folder": remote_folder, "file_name": upload_name},
            ) from exc
        headers = {
            **self._headers(),
            "Content-Type": _guess_content_type(local_path),
        }
        url = (
            f"{self.GRAPH_BASE}/drives/{self.resolve_drive_id()}/root:/"
            f"{_encoded_graph_path(remote_path)}:/content"
        )

        last_error: Exception | None = None
        max_attempts = max(1, self.config.max_retries)
        for attempt in range(1, max_attempts + 1):
            try:
                response = self.http_client.put(url, headers=headers, data=content, timeout=120)
            except Exception as exc:
                last_error = exc
                if attempt < max_attempts:
                    time.sleep(self.config.retry_delay_seconds * attempt)
                    continue
                raise SharePointUploadError(
                    f"Failed to upload '{upload_name}' to SharePoint.",
                    details={
                        "remote_path": remote_path,
                        "attempts": attempt,
                        "reason": "transport_error",
                    },
                ) from exc

            if response.status_code in (200, 201):
                payload = response.json()
                return {
                    "ok": True,
                    "name": upload_name,
                    "remote_path": remote_path,
                    "web_url": payload.get("webUrl", ""),
                    "size": len(content),
                    "content_type": _guess_content_type(local_path),
                }

            if not self._is_retryable_status(response.status_code):
                try:
                    response.raise_for_status()
                except Exception as exc:
                    last_error = exc
                raise SharePointUploadError(
                    f"Failed to upload '{upload_name}' to SharePoint.",
                    details={
                        "remote_path": remote_path,
                        "attempts": attempt,
                        "reason": "http_status",
                        "status_code": response.status_code,
                    },
                ) from last_error

            try:
                response.raise_for_status()
            except Exception as exc:
                last_error = exc

            if attempt < max_attempts:
                time.sleep(self._retry_delay(response, attempt))

        raise SharePointUploadError(
            f"Failed to upload '{upload_name}' to SharePoint.",
            details={
                "remote_path": remote_path,
                "attempts": max_attempts,
                "reason": "http_status",
                "status_code": response.status_code,
            },
        ) from last_error

    def publish_package(self, package_dir: Path) -> Dict[str, Any]:
        raise NotImplementedError("Live SharePoint publishing is implemented in a future task.")

    def auth_headers(self) -> Dict[str, str]:
        """Expose the bearer header so sibling Graph clients reuse one token.

        Site page publishing talks to different Graph endpoints but must not
        acquire a second token for the same app.
        """
        return self._headers()

    def _headers(self) -> Dict[str, str]:
        if not self._access_token:
            raise SharePointAuthError("Not authenticated. Call authenticate() first.")
        return {"Authorization": f"Bearer {self._access_token}"}

    def _retry_delay(self, response: HttpResponse, attempt: int) -> float:
        if response.status_code == 429:
            try:
                return float(response.headers.get("Retry-After", self.config.retry_delay_seconds * attempt))
            except ValueError:
                return self.config.retry_delay_seconds * attempt
        return self.config.retry_delay_seconds * attempt

    def _is_retryable_status(self, status_code: int) -> bool:
        return status_code == 429 or status_code >= 500


def _dry_run_files(files: List[Dict[str, Any]], remote_folder: str) -> List[Dict[str, Any]]:
    dry_run_files = []
    for file_info in files:
        try:
            remote_path = _safe_remote_path(file_info["name"], remote_folder)
        except ValueError as exc:
            raise SharePointUploadError(
                "Remote SharePoint path is unsafe.",
                details={"remote_folder": remote_folder, "file_name": file_info["name"]},
            ) from exc

        dry_run_files.append(
            {
                **file_info,
                "ok": True,
                "dry_run": True,
                "remote_path": remote_path,
                "content_type": _guess_content_type(Path(file_info["name"])),
            }
        )
    return dry_run_files
