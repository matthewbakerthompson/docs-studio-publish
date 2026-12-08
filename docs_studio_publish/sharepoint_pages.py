"""Microsoft Graph client for modern SharePoint site pages.

Separate from `docs_studio_publish.sharepoint`, which uploads files to a
document library. Files and pages are different resources with different
endpoints, so they get different clients; authentication is shared rather than
duplicated by composing `GraphSharePointClient`.

Everything here is `v1.0` Graph. See `docs/sharepoint_site_publishing_research.md`
for the endpoint survey, the permission analysis, and the list of behaviours
that could not be verified without a live tenant.

Sequential rather than batched
------------------------------
Graph `$batch` caps at 20 sub-requests, does not reduce resource unit cost, and
does not guarantee ordering. A page create and its publish action therefore
cannot safely share a batch. At ~145 pages the sequential cost sits well inside
a single minute of the smallest tenant's throttling budget, so batching would
add a correctness risk and buy nothing.
"""

from __future__ import annotations

import time
from typing import Any, Dict, List, Mapping, Protocol

from .config import PublishConfig
from .errors import (
    SharePointAuthError,
    SharePointPageError,
    SharePointPermissionError,
    SharePointTargetError,
)
from .sharepoint import GraphSharePointClient

GRAPH_BASE = GraphSharePointClient.GRAPH_BASE

# The permission ask is staged rather than single. `Sites.Selected` plus a
# site-scoped `write` grant is the least-privilege request and is what an
# enterprise security review will accept; `Sites.ReadWrite.All` is tenant-wide
# and is the documented fallback for when the Pages API does not honour the
# site-scoped grant. Both are named in errors so a failure tells an admin what
# to grant and in which order.
PREFERRED_APPLICATION_PERMISSION = "Sites.Selected"
PREFERRED_SITE_ROLE = "write"
FALLBACK_APPLICATION_PERMISSION = "Sites.ReadWrite.All"

# Kept under the original name because config validation and the target quote it.
REQUIRED_APPLICATION_PERMISSION = PREFERRED_APPLICATION_PERMISSION

# Page bodies are large. A page create carries every requirement of a standard,
# and the standards index carries a row per standard.
PAGE_TIMEOUT_SECONDS = 120
LIST_TIMEOUT_SECONDS = 60

# Guard against a paging loop if the service keeps returning a nextLink. 145
# pages at the default page size is a handful of requests; 50 is generous.
MAX_PAGE_LIST_REQUESTS = 50


class JsonHttpClient(Protocol):
    """The transport shape a live publish needs.

    Wider than `sharepoint.HttpClient` because pages are written with JSON
    bodies rather than raw bytes. `requests.Session` satisfies both.
    """

    def get(self, url: str, *, headers: Dict[str, str], timeout: int) -> Any: ...

    def post(self, url: str, **kwargs: Any) -> Any: ...

    def patch(self, url: str, **kwargs: Any) -> Any: ...


def graph_error_detail(response: Any) -> Dict[str, Any]:
    """Pull the Graph error envelope out of a response, tolerating any body.

    Graph returns `{"error": {"code": ..., "message": ...}}`, but a proxy or a
    gateway can return HTML. Callers need a dict either way, because these
    details end up in evidence.
    """
    detail: Dict[str, Any] = {"status_code": getattr(response, "status_code", 0)}
    try:
        payload = response.json()
    except Exception:
        payload = None

    if isinstance(payload, Mapping):
        error = payload.get("error")
        if isinstance(error, Mapping):
            detail["graph_code"] = str(error.get("code", ""))
            detail["graph_message"] = str(error.get("message", ""))[:500]
            return detail

    text = getattr(response, "text", "") or ""
    if text:
        detail["response_text"] = text[:500]
    return detail


class SharePointPagesClient:
    """Create, update, and publish site pages through Microsoft Graph.

    Authentication and site resolution are delegated to
    `GraphSharePointClient` so there is exactly one token acquisition path in
    the package.
    """

    def __init__(
        self,
        *,
        config: PublishConfig,
        http_client: JsonHttpClient,
        user_agent: str = "",
        token_provider: Any | None = None,
    ):
        self.config = config
        self.http_client = http_client
        self.user_agent = user_agent
        # When the caller owns a provider, Graph and SharePoint REST share one
        # credential and one token cache. Without one, the client-secret path
        # inside GraphSharePointClient is used unchanged.
        self._graph = GraphSharePointClient(
            config=config, http_client=http_client, token_provider=token_provider
        )
        # Set once the page collection has been read successfully. It is the
        # evidence that separates a broken credential from a permission that
        # covers reads but not page content.
        self._page_listing_succeeded = False

    # -- setup -----------------------------------------------------------

    def authenticate(self) -> None:
        self._graph.authenticate()

    def resolve_site_id(self) -> str:
        return self._graph.resolve_site_id()

    # -- reads -----------------------------------------------------------

    def list_pages(self) -> Dict[str, Dict[str, Any]]:
        """Index every page in the site by lower-cased name.

        One list call rather than a filtered lookup per page: the listing
        already carries everything needed to decide create versus update, and
        145 filtered lookups would be 145 avoidable requests.

        `canvasLayout` is deliberately never expanded. Expanding it returns HTTP
        500 for some pages in some tenants (sp-dev-docs issue 9637), and the
        generator owns page content so there is nothing to diff against.

        Names are lower-cased because SharePoint file names are
        case-insensitive: `Gov-Index.aspx` and `gov-index.aspx` are the same
        page, and treating them as different would create a duplicate.
        """
        site_id = self.resolve_site_id()
        url = (
            f"{GRAPH_BASE}/sites/{site_id}/pages"
            "?$select=id,name,title,webUrl,publishingState&$top=100"
        )
        indexed: Dict[str, Dict[str, Any]] = {}

        for _ in range(MAX_PAGE_LIST_REQUESTS):
            payload = self._request_json(
                "get", url, timeout=LIST_TIMEOUT_SECONDS, operation="list pages"
            )
            for entry in payload.get("value", []) or []:
                name = str(entry.get("name", "")).strip()
                if not name:
                    continue
                indexed[name.lower()] = {
                    "id": str(entry.get("id", "")),
                    "name": name,
                    "title": str(entry.get("title", "")),
                    "web_url": str(entry.get("webUrl", "")),
                    "publishing_level": str(
                        (entry.get("publishingState") or {}).get("level", "")
                    ),
                }
            self._page_listing_succeeded = True
            next_link = payload.get("@odata.nextLink")
            if not next_link:
                return indexed
            url = str(next_link)

        raise SharePointTargetError(
            "SharePoint returned more pages than this client will follow.",
            details={"max_requests": MAX_PAGE_LIST_REQUESTS},
        )

    # -- writes ----------------------------------------------------------

    def create_page(self, body: Mapping[str, Any]) -> Dict[str, Any]:
        site_id = self.resolve_site_id()
        return self._request_json(
            "post",
            f"{GRAPH_BASE}/sites/{site_id}/pages",
            json_body=body,
            timeout=PAGE_TIMEOUT_SECONDS,
            operation="create page",
            page_name=str(body.get("name", "")),
        )

    def update_page(self, page_id: str, body: Mapping[str, Any]) -> Dict[str, Any]:
        """Replace a page.

        Graph does not support partial `canvasLayout` updates, so the caller
        must supply the whole layout. That suits a generated site: the model is
        the source of truth and the page is overwritten from it.
        """
        site_id = self.resolve_site_id()
        return self._request_json(
            "patch",
            f"{GRAPH_BASE}/sites/{site_id}/pages/{page_id}/microsoft.graph.sitePage",
            json_body=body,
            timeout=PAGE_TIMEOUT_SECONDS,
            operation="update page",
            page_name=str(body.get("name", "")),
        )

    def delete_page(self, page_id: str, *, page_name: str = "") -> None:
        """Remove a page.

        The publisher itself never deletes: it owns a namespace and overwrites
        inside it, so a page disappearing would be a governance event rather
        than a build step. This exists for the tenant verification tool, which
        must be able to remove the scratch page it created even when a later
        phase failed. Returns 204 with no body.
        """
        site_id = self.resolve_site_id()
        self._request_json(
            "delete",
            f"{GRAPH_BASE}/sites/{site_id}/pages/{page_id}",
            timeout=PAGE_TIMEOUT_SECONDS,
            operation="delete page",
            page_name=page_name,
            expect_empty=True,
        )

    def publish_page(self, page_id: str, *, page_name: str = "") -> None:
        """Make the latest version readable. Returns 204 with no body."""
        site_id = self.resolve_site_id()
        self._request_json(
            "post",
            f"{GRAPH_BASE}/sites/{site_id}/pages/{page_id}"
            "/microsoft.graph.sitePage/publish",
            timeout=PAGE_TIMEOUT_SECONDS,
            operation="publish page",
            page_name=page_name,
            expect_empty=True,
        )

    # -- transport -------------------------------------------------------

    def _headers(self, *, json_body: bool) -> Dict[str, str]:
        headers = dict(self._graph.auth_headers())
        # Strips OData metadata from responses, as Graph's own page
        # documentation recommends for round-tripping page payloads.
        headers["Accept"] = "application/json;odata.metadata=none"
        if json_body:
            headers["Content-Type"] = "application/json"
        if self.user_agent:
            # Learn states decorated traffic is prioritized over undecorated
            # traffic when SharePoint is shedding load.
            headers["User-Agent"] = self.user_agent
        return headers

    def _request_json(
        self,
        method: str,
        url: str,
        *,
        timeout: int,
        operation: str,
        json_body: Mapping[str, Any] | None = None,
        page_name: str = "",
        expect_empty: bool = False,
    ) -> Dict[str, Any]:
        headers = self._headers(json_body=json_body is not None)
        attempts = max(1, self.config.max_retries)
        response: Any = None

        for attempt in range(1, attempts + 1):
            try:
                response = self._send(method, url, headers=headers, json_body=json_body, timeout=timeout)
            except Exception as exc:
                if attempt < attempts:
                    time.sleep(self.config.retry_delay_seconds * attempt)
                    continue
                raise SharePointPageError(
                    f"Could not reach Microsoft Graph to {operation}.",
                    details={
                        "operation": operation,
                        "page_name": page_name,
                        "attempts": attempt,
                        "reason": "transport_error",
                    },
                ) from exc

            status = getattr(response, "status_code", 0)
            if 200 <= status < 300:
                if expect_empty or status == 204:
                    return {}
                return _response_payload(response, operation=operation, page_name=page_name)

            self._raise_for_permission(response, operation=operation, page_name=page_name)

            if not _is_retryable(status) or attempt == attempts:
                raise SharePointPageError(
                    f"Microsoft Graph refused to {operation}.",
                    details={
                        "operation": operation,
                        "page_name": page_name,
                        "attempts": attempt,
                        **graph_error_detail(response),
                    },
                )

            time.sleep(self._retry_delay(response, attempt))

        raise SharePointPageError(
            f"Microsoft Graph refused to {operation}.",
            details={
                "operation": operation,
                "page_name": page_name,
                "attempts": attempts,
                **graph_error_detail(response),
            },
        )

    def _send(
        self,
        method: str,
        url: str,
        *,
        headers: Dict[str, str],
        json_body: Mapping[str, Any] | None,
        timeout: int,
    ) -> Any:
        if method == "get":
            return self.http_client.get(url, headers=headers, timeout=timeout)
        sender = getattr(self.http_client, method, None)
        if sender is None:
            raise SharePointPageError(
                f"The injected HTTP client does not support {method.upper()}.",
                details={"method": method},
            )
        if json_body is None:
            return sender(url, headers=headers, timeout=timeout)
        return sender(url, headers=headers, json=json_body, timeout=timeout)

    def _raise_for_permission(
        self, response: Any, *, operation: str, page_name: str
    ) -> None:
        """Turn 401/403 into an actionable message rather than a raw status.

        A tenant that has not consented to the Pages API fails here on the
        first write, and the useful thing to say is which grant is missing.
        """
        status = getattr(response, "status_code", 0)
        if status not in (401, 403):
            return

        detail = graph_error_detail(response)
        if status == 401 and detail.get("graph_code") in ("InvalidAuthenticationToken",):
            raise SharePointAuthError(
                "Microsoft Graph rejected the access token.",
                details={"operation": operation, **detail},
            )

        if self._page_listing_succeeded and operation != "list pages":
            # The signature of a site-scoped grant that the Pages API does not
            # honour: reading the page collection works, writing page content
            # does not. Saying so is the difference between an admin escalating
            # the permission and an admin re-checking a credential that is fine.
            raise SharePointPermissionError(
                f"The tenant refused to {operation}, but listing pages on the same "
                f"site succeeded with the same token. That combination means the "
                f"credential and the site grant are working and the Pages API is "
                f"not honouring '{PREFERRED_APPLICATION_PERMISSION}' here. Confirm "
                f"the site grant includes the '{PREFERRED_SITE_ROLE}' role, then "
                f"escalate to the tenant-wide Microsoft Graph application "
                f"permission '{FALLBACK_APPLICATION_PERMISSION}' with admin "
                f"consent.",
                details={
                    "operation": operation,
                    "page_name": page_name,
                    "page_listing_succeeded": True,
                    "required_permission": REQUIRED_APPLICATION_PERMISSION,
                    "required_site_role": PREFERRED_SITE_ROLE,
                    "fallback_permission": FALLBACK_APPLICATION_PERMISSION,
                    **detail,
                },
            )

        raise SharePointPermissionError(
            f"The tenant refused to {operation}. Request the Microsoft Graph "
            f"application permission '{PREFERRED_APPLICATION_PERMISSION}' with admin "
            f"consent, then grant this application the "
            f"'{PREFERRED_SITE_ROLE}' role on the target site: "
            f"'{PREFERRED_APPLICATION_PERMISSION}' grants nothing on its own. If "
            f"page writes still fail once page listing works, escalate to the "
            f"tenant-wide '{FALLBACK_APPLICATION_PERMISSION}'.",
            details={
                "operation": operation,
                "page_name": page_name,
                "page_listing_succeeded": self._page_listing_succeeded,
                "required_permission": REQUIRED_APPLICATION_PERMISSION,
                "required_site_role": PREFERRED_SITE_ROLE,
                "fallback_permission": FALLBACK_APPLICATION_PERMISSION,
                **detail,
            },
        )

    def _retry_delay(self, response: Any, attempt: int) -> float:
        """Honour `Retry-After`.

        Throttled requests still count against the tenant quota, so ignoring
        the header makes throttling worse rather than better. SharePoint Online
        does not support IETF `RateLimit` headers, so there is nothing else to
        read.
        """
        fallback = self.config.retry_delay_seconds * attempt
        headers = getattr(response, "headers", None) or {}
        try:
            return float(headers.get("Retry-After", fallback))
        except (TypeError, ValueError):
            return fallback


def _response_payload(response: Any, *, operation: str, page_name: str) -> Dict[str, Any]:
    try:
        payload = response.json()
    except Exception as exc:
        raise SharePointPageError(
            f"Microsoft Graph returned an unreadable body for {operation}.",
            details={"operation": operation, "page_name": page_name},
        ) from exc
    return payload if isinstance(payload, dict) else {}


def _is_retryable(status_code: int) -> bool:
    return status_code == 429 or status_code >= 500


def page_summary(payload: Mapping[str, Any]) -> Dict[str, Any]:
    """Reduce a Graph page response to the fields evidence records."""
    return {
        "page_id": str(payload.get("id", "")),
        "web_url": str(payload.get("webUrl", "")),
        "publishing_level": str((payload.get("publishingState") or {}).get("level", "")),
    }


__all__: List[str] = [
    "FALLBACK_APPLICATION_PERMISSION",
    "GRAPH_BASE",
    "PREFERRED_APPLICATION_PERMISSION",
    "PREFERRED_SITE_ROLE",
    "REQUIRED_APPLICATION_PERMISSION",
    "JsonHttpClient",
    "SharePointPagesClient",
    "graph_error_detail",
    "page_summary",
]
