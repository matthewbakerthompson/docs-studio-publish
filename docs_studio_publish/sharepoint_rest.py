"""SharePoint REST client for the things Microsoft Graph does not expose.

Two site-level settings matter to a governance portal and neither has a Graph
equivalent: the navigation a reader sees in the site chrome, and which page the
site opens on. Both live behind `{tenant}.sharepoint.com/_api/...`.

Why this needs a certificate
----------------------------
The classic SharePoint REST surface rejects app-only tokens minted from a client
secret. Entra stamps such a token `appidacr=1`; a token minted from a
certificate-signed client assertion is stamped `appidacr=2`, and only the latter
is accepted. The rejection happens at the token-type layer, before the `roles`
claim or a `Sites.Selected` site grant is even evaluated, which is why the error
an operator sees is the unhelpful "Unsupported app only token" rather than
anything about permissions. That message is detected here and translated.

Audience
--------
This client asks the shared `TokenProvider` for a token scoped to the tenant
host, not to Graph. Graph tokens are rejected here and vice versa; see
`docs_studio_publish.credentials` for how the two are kept apart.

Request shapes
--------------
Reads ask for `odata=nometadata` and get flat JSON. Writes send
`odata=verbose` with an explicit `__metadata` type, because that is the shape
every attested working example uses. Deletes are tunnelled through POST with
`X-HTTP-Method: DELETE`, which SharePoint documents, so the injected transport
only ever needs `get` and `post`.

A form digest is fetched from `_api/contextinfo` and sent on every write.
Microsoft's own guidance for OAuth callers says to do this. Several
practitioners report bearer-authenticated writes succeeding without it; sending
it is harmless if it is redundant and required if it is not.

See `docs/sharepoint_site_publishing_research.md` for citations and for the
list of behaviours that could not be verified without a live tenant.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Dict, List, Mapping, Protocol, Sequence
from urllib.parse import urlparse

from .credentials import TokenProvider, sharepoint_resource
from .errors import SharePointRestError

NAV_QUICK_LAUNCH = "quicklaunch"
NAV_TOP_NAVIGATION = "topnavigationbar"
NAV_LOCATIONS = (NAV_QUICK_LAUNCH, NAV_TOP_NAVIGATION)

NAV_API_NODES = "nodes"
NAV_API_MENU_STATE = "menu_state"
NAV_APIS = (NAV_API_NODES, NAV_API_MENU_STATE)

# The map provider names SharePoint uses for the two chrome locations. Passed to
# MenuState so the read and the save address the same tree.
_MAP_PROVIDERS = {
    NAV_QUICK_LAUNCH: "SPNavigationProvider",
    NAV_TOP_NAVIGATION: "SPNavigationProvider",
}

# Navigation writes and a home-page change are single small requests. The long
# timeout the page client needs does not apply.
REST_TIMEOUT_SECONDS = 60

# The permissions these operations need. Named in errors so a failure tells an
# admin what to grant rather than what broke.
REQUIRED_SITE_ROLE = "manage"
REQUIRED_SHAREPOINT_PERMISSION = "Sites.Selected (SharePoint) with the 'manage' site grant"

# The exact text SharePoint returns when it refuses a secret-issued token. The
# string is stable and load-bearing: it is the only signal that distinguishes a
# credential-type problem from a permission problem.
_UNSUPPORTED_APP_ONLY = "unsupported app only token"


class RestHttpClient(Protocol):
    def get(self, url: str, *, headers: Dict[str, str], timeout: int) -> Any: ...

    def post(self, url: str, **kwargs: Any) -> Any: ...


@dataclass(frozen=True)
class NavigationLink:
    """One node this tool owns in the site chrome."""

    title: str
    url: str

    def to_node_body(self) -> Dict[str, Any]:
        return {
            "__metadata": {"type": "SP.NavigationNode"},
            "Title": self.title,
            "Url": self.url,
            "IsExternal": False,
        }

    def to_dict(self) -> Dict[str, str]:
        return {"title": self.title, "url": self.url}


def last_url_segment(url: str) -> str:
    """The file name a navigation node points at, lower-cased.

    Node ownership is decided by this rather than by title: a title match would
    let this tool delete a site owner's hand-made link that happens to be called
    "Standards", which would be a destructive surprise.
    """
    path = urlparse(url).path or url
    segment = path.rstrip("/").rsplit("/", 1)[-1]
    return segment.strip().lower()


class SharePointRestClient:
    def __init__(
        self,
        *,
        site_url: str,
        token_provider: TokenProvider,
        http_client: RestHttpClient,
        user_agent: str = "",
        max_retries: int = 3,
        retry_delay_seconds: float = 2.0,
    ):
        self.site_url = site_url.rstrip("/")
        self.token_provider = token_provider
        self.http_client = http_client
        self.user_agent = user_agent
        self.max_retries = max(1, max_retries)
        self.retry_delay_seconds = max(0.0, retry_delay_seconds)
        self._resource = sharepoint_resource(site_url)
        self._form_digest: str | None = None

    # -- reads -----------------------------------------------------------

    def read_navigation(self, location: str = NAV_QUICK_LAUNCH) -> List[Dict[str, Any]]:
        """List the nodes currently in a chrome location."""
        payload = self._request(
            "get",
            f"{self._api}/web/navigation/{_validated_location(location)}",
            operation=f"read {location}",
        )
        nodes: List[Dict[str, Any]] = []
        for entry in payload.get("value", []) or []:
            if not isinstance(entry, Mapping):
                continue
            nodes.append(
                {
                    "id": entry.get("Id"),
                    "title": str(entry.get("Title", "")),
                    "url": str(entry.get("Url", "")),
                }
            )
        return nodes

    def read_home_page(self) -> str:
        """The site's welcome page, relative to the web root."""
        payload = self._request(
            "get",
            f"{self._api}/web?$select=WelcomePage",
            operation="read the site home page",
        )
        return str(payload.get("WelcomePage", ""))

    def read_menu_state(self, location: str = NAV_QUICK_LAUNCH) -> Dict[str, Any]:
        provider = _MAP_PROVIDERS[_validated_location(location)]
        payload = self._request(
            "get",
            f"{self._api}/navigation/MenuState?mapProviderName='{provider}'",
            operation=f"read the {location} menu state",
        )
        state = payload.get("MenuState")
        if isinstance(state, Mapping):
            return dict(state)
        return dict(payload)

    # -- planning (read-only) --------------------------------------------

    def plan_navigation(
        self,
        *,
        desired: Sequence[NavigationLink],
        owned_page_names: Sequence[str],
        location: str = NAV_QUICK_LAUNCH,
    ) -> Dict[str, Any]:
        """Diff the chrome against what this tool wants, writing nothing."""
        existing = self.read_navigation(location)
        return diff_navigation(
            existing=existing,
            desired=desired,
            owned_page_names=owned_page_names,
            location=_validated_location(location),
        )

    def plan_home_page(self, welcome_page: str) -> Dict[str, Any]:
        current = self.read_home_page()
        return {
            "current": current,
            "desired": welcome_page,
            "unchanged": _same_page(current, welcome_page),
        }

    # -- writes ----------------------------------------------------------

    def apply_navigation(
        self,
        *,
        desired: Sequence[NavigationLink],
        owned_page_names: Sequence[str],
        location: str = NAV_QUICK_LAUNCH,
        api: str = NAV_API_NODES,
    ) -> Dict[str, Any]:
        """Make the chrome match `desired`, touching only nodes this tool owns.

        Idempotent by construction: when the owned nodes already match, in the
        same order, nothing is sent.
        """
        location = _validated_location(location)
        api = _validated_api(api)
        plan = self.plan_navigation(
            desired=desired, owned_page_names=owned_page_names, location=location
        )
        if plan["unchanged"]:
            return {**plan, "api": api, "applied": False}

        if api == NAV_API_MENU_STATE:
            self._save_menu_state(
                desired=desired, owned_page_names=owned_page_names, location=location
            )
        else:
            for node in plan["delete"]:
                self._delete_node(location, node["id"])
            for link in desired:
                self._create_node(location, link)

        return {**plan, "api": api, "applied": True}

    def set_home_page(self, welcome_page: str) -> Dict[str, Any]:
        """Point the site at a generated page, if it is not already there."""
        plan = self.plan_home_page(welcome_page)
        if plan["unchanged"]:
            return {**plan, "applied": False}

        self._request(
            "post",
            f"{self._api}/web/rootfolder",
            operation="set the site home page",
            json_body={
                "__metadata": {"type": "SP.Folder"},
                "WelcomePage": welcome_page,
            },
            extra_headers={"X-HTTP-Method": "MERGE", "IF-MATCH": "*"},
        )
        return {**plan, "applied": True}

    # -- internals -------------------------------------------------------

    @property
    def _api(self) -> str:
        return f"{self.site_url}/_api"

    def form_digest(self) -> str:
        if self._form_digest is not None:
            return self._form_digest
        payload = self._request(
            "post",
            f"{self._api}/contextinfo",
            operation="read the request form digest",
            with_digest=False,
        )
        digest = payload.get("FormDigestValue")
        if not digest:
            context = payload.get("d", {})
            if isinstance(context, Mapping):
                info = context.get("GetContextWebInformation", {})
                if isinstance(info, Mapping):
                    digest = info.get("FormDigestValue")
        self._form_digest = str(digest or "")
        return self._form_digest

    def create_navigation_node(
        self,
        location: str,
        link: NavigationLink,
        *,
        with_digest: bool | None = None,
    ) -> Dict[str, Any]:
        """Add exactly one node and return what SharePoint said about it.

        `apply_navigation` is the right entry point for publishing, because it
        reconciles the whole owned set. This exists for the tenant verification
        tool, which needs two things `apply_navigation` cannot give it: the
        identity of the single node it created, so cleanup can remove that node
        and nothing else, and control over whether `X-RequestDigest` is sent, so
        it can find out whether the digest is actually required. `with_digest`
        left as `None` keeps the default behaviour of sending it.
        """
        return self._request(
            "post",
            f"{self._api}/web/navigation/{_validated_location(location)}",
            operation=f"add the '{link.title}' navigation link",
            json_body=link.to_node_body(),
            with_digest=with_digest,
        )

    def delete_navigation_node(self, location: str, node_id: Any) -> None:
        """Remove one node by id. Public for the same cleanup reason as above."""
        self._delete_node(_validated_location(location), node_id)

    def save_menu_state(
        self, menu_state_body: Mapping[str, Any], *, location: str = NAV_QUICK_LAUNCH
    ) -> Dict[str, Any]:
        """POST a prepared `SaveMenuState` body.

        Public so the tenant verification tool can append a single keyless node
        and then read the tree back. A 2xx from this endpoint does not prove a
        node was created — that is the whole open question about `SaveMenuState`
        — so the caller has to compose the write with a verifying read, which
        means it needs the write on its own.
        """
        _validated_location(location)
        return self._request(
            "post",
            f"{self._api}/navigation/SaveMenuState",
            operation=f"save the {location} menu state",
            json_body=menu_state_body,
            expect_empty=True,
        )

    def _create_node(self, location: str, link: NavigationLink) -> None:
        self.create_navigation_node(location, link)

    def _delete_node(self, location: str, node_id: Any) -> None:
        self._request(
            "post",
            f"{self._api}/web/navigation/{location}({node_id})",
            operation=f"remove navigation node {node_id}",
            extra_headers={"X-HTTP-Method": "DELETE", "IF-MATCH": "*"},
            expect_empty=True,
        )

    def _save_menu_state(
        self,
        *,
        desired: Sequence[NavigationLink],
        owned_page_names: Sequence[str],
        location: str,
    ) -> None:
        current = self.read_menu_state(location)
        self.save_menu_state(
            menu_state_payload(
                current=current,
                desired=desired,
                owned_page_names=owned_page_names,
            ),
            location=location,
        )

    def _headers(
        self,
        *,
        json_body: bool,
        with_digest: bool,
        extra_headers: Mapping[str, str] | None,
    ) -> Dict[str, str]:
        headers = dict(self.token_provider.auth_headers(self._resource))
        headers["Accept"] = "application/json;odata=nometadata"
        if json_body:
            headers["Content-Type"] = "application/json;odata=verbose"
            headers["Accept"] = "application/json;odata=verbose"
        if with_digest:
            digest = self.form_digest()
            if digest:
                headers["X-RequestDigest"] = digest
        if self.user_agent:
            headers["User-Agent"] = self.user_agent
        if extra_headers:
            headers.update(extra_headers)
        return headers

    def _request(
        self,
        method: str,
        url: str,
        *,
        operation: str,
        json_body: Mapping[str, Any] | None = None,
        extra_headers: Mapping[str, str] | None = None,
        with_digest: bool | None = None,
        expect_empty: bool = False,
    ) -> Dict[str, Any]:
        if with_digest is None:
            with_digest = method != "get"
        headers = self._headers(
            json_body=json_body is not None,
            with_digest=with_digest,
            extra_headers=extra_headers,
        )
        attempts = self.max_retries
        response: Any = None

        for attempt in range(1, attempts + 1):
            try:
                if method == "get":
                    response = self.http_client.get(url, headers=headers, timeout=REST_TIMEOUT_SECONDS)
                elif json_body is None:
                    response = self.http_client.post(url, headers=headers, timeout=REST_TIMEOUT_SECONDS)
                else:
                    response = self.http_client.post(
                        url, headers=headers, json=json_body, timeout=REST_TIMEOUT_SECONDS
                    )
            except Exception as exc:
                if attempt < attempts:
                    time.sleep(self.retry_delay_seconds * attempt)
                    continue
                raise SharePointRestError(
                    f"Could not reach SharePoint to {operation}.",
                    details={"operation": operation, "attempts": attempt, "reason": "transport_error"},
                ) from exc

            status = getattr(response, "status_code", 0)
            if 200 <= status < 300:
                if expect_empty or status == 204:
                    return {}
                return _json_body(response)

            self._raise_for_credential_type(response, operation=operation)

            if status not in (429,) and status < 500:
                raise SharePointRestError(
                    f"SharePoint refused to {operation}.",
                    details={
                        "operation": operation,
                        "attempts": attempt,
                        **rest_error_detail(response),
                    },
                )

            if attempt == attempts:
                break
            time.sleep(self._retry_delay(response, attempt))

        raise SharePointRestError(
            f"SharePoint refused to {operation}.",
            details={
                "operation": operation,
                "attempts": attempts,
                **rest_error_detail(response),
            },
        )

    def _raise_for_credential_type(self, response: Any, *, operation: str) -> None:
        """Separate "wrong kind of token" from "not enough permission".

        These are the same HTTP status but completely different remedies, and
        the raw SharePoint message for the first one mentions neither
        certificates nor secrets.
        """
        status = getattr(response, "status_code", 0)
        if status not in (401, 403):
            return

        detail = rest_error_detail(response)
        haystack = " ".join(
            str(detail.get(key, "")) for key in ("rest_message", "response_text")
        ).lower()

        if _UNSUPPORTED_APP_ONLY in haystack:
            raise SharePointRestError(
                f"SharePoint rejected the token used to {operation} because it was "
                "issued from a client secret. The SharePoint REST API accepts "
                "app-only tokens only when they are issued from a certificate-signed "
                "client assertion. Set publishing.<target>.credential_type to "
                "'certificate' and configure the certificate section, or set "
                "navigation_mode to 'in_page' and set_home_page to false to skip "
                "the operations that need REST.",
                details={
                    "operation": operation,
                    "remedy": "certificate-based app-only auth",
                    **detail,
                },
            )

        raise SharePointRestError(
            f"SharePoint refused to {operation}. The certificate authenticated, so "
            "this is a permission problem, not a credential problem. Navigation and "
            "home-page changes are site management operations: grant "
            f"{REQUIRED_SHAREPOINT_PERMISSION}, or the tenant-wide "
            "Sites.FullControl.All if site-scoped grants are not available.",
            details={
                "operation": operation,
                "required_permission": REQUIRED_SHAREPOINT_PERMISSION,
                "required_site_role": REQUIRED_SITE_ROLE,
                **detail,
            },
        )

    def _retry_delay(self, response: Any, attempt: int) -> float:
        fallback = self.retry_delay_seconds * attempt
        headers = getattr(response, "headers", None) or {}
        try:
            return float(headers.get("Retry-After", fallback))
        except (TypeError, ValueError):
            return fallback


def diff_navigation(
    *,
    existing: Sequence[Mapping[str, Any]],
    desired: Sequence[NavigationLink],
    owned_page_names: Sequence[str],
    location: str,
) -> Dict[str, Any]:
    """Compare owned nodes with the desired set. Pure, so it is directly testable."""
    owned = {str(name).strip().lower() for name in owned_page_names if str(name).strip()}
    mine: List[Dict[str, Any]] = []
    foreign = 0
    for node in existing:
        if last_url_segment(str(node.get("url", ""))) in owned:
            mine.append(dict(node))
        else:
            foreign += 1

    current = [(str(node.get("title", "")), str(node.get("url", ""))) for node in mine]
    wanted = [(link.title, link.url) for link in desired]
    unchanged = current == wanted

    return {
        "location": location,
        "existing_owned": [
            {"title": title, "url": url} for title, url in current
        ],
        "foreign_nodes": foreign,
        "desired": [link.to_dict() for link in desired],
        "create": [] if unchanged else [link.to_dict() for link in desired],
        "delete": [] if unchanged else mine,
        "unchanged": unchanged,
    }


def menu_state_payload(
    *,
    current: Mapping[str, Any],
    desired: Sequence[NavigationLink],
    owned_page_names: Sequence[str],
) -> Dict[str, Any]:
    """Build a `SaveMenuState` body that replaces only the owned nodes.

    Nodes this tool does not own are echoed back untouched, owned nodes are
    marked deleted, and the desired links are appended without a `Key` so the
    service assigns one. That last part is the least certain thing in this
    module: MenuState is documented as a read-write round trip but node creation
    through it is attested by practitioners rather than by Microsoft.
    """
    owned = {str(name).strip().lower() for name in owned_page_names if str(name).strip()}
    nodes: List[Dict[str, Any]] = []

    for node in current.get("Nodes", []) or []:
        if not isinstance(node, Mapping):
            continue
        url = str(node.get("SimpleUrl", "") or node.get("Url", ""))
        preserved = dict(node)
        if last_url_segment(url) in owned:
            preserved["IsDeleted"] = True
        nodes.append(preserved)

    for link in desired:
        nodes.append(
            {
                "NodeType": 0,
                "Title": link.title,
                "SimpleUrl": link.url,
                "FriendlyUrlSegment": "",
                "IsDeleted": False,
                "IsHidden": False,
                "Nodes": [],
            }
        )

    menu_state: Dict[str, Any] = {
        "StartingNodeKey": str(current.get("StartingNodeKey", "")),
        "StartingNodeTitle": str(current.get("StartingNodeTitle", "")),
        "SPSitePrefix": str(current.get("SPSitePrefix", "/")),
        "SPWebPrefix": str(current.get("SPWebPrefix", "/")),
        "FriendlyUrlPrefix": str(current.get("FriendlyUrlPrefix", "")),
        "SimpleUrl": str(current.get("SimpleUrl", "")),
        "Nodes": nodes,
    }
    return {"menuState": menu_state}


def rest_error_detail(response: Any) -> Dict[str, Any]:
    """Extract what SharePoint said, tolerating any body shape."""
    detail: Dict[str, Any] = {"status_code": getattr(response, "status_code", 0)}
    payload: Any = None
    try:
        payload = response.json()
    except Exception:
        payload = None

    if isinstance(payload, Mapping):
        error = payload.get("error") or payload.get("odata.error")
        if isinstance(error, Mapping):
            detail["rest_code"] = str(error.get("code", ""))
            message = error.get("message")
            if isinstance(message, Mapping):
                message = message.get("value", "")
            detail["rest_message"] = str(message or "")[:500]
            return detail

    text = getattr(response, "text", "") or ""
    if text:
        detail["response_text"] = text[:500]
    return detail


def _json_body(response: Any) -> Dict[str, Any]:
    try:
        payload = response.json()
    except Exception:
        return {}
    if isinstance(payload, Mapping):
        # `odata=verbose` wraps everything in `d`; flatten so callers do not care
        # which Accept header produced the body.
        wrapped = payload.get("d")
        if isinstance(wrapped, Mapping) and "FormDigestValue" not in payload:
            flattened = dict(wrapped)
            if "results" in flattened and "value" not in flattened:
                flattened["value"] = flattened["results"]
            return flattened
        return dict(payload)
    return {}


def _same_page(current: str, desired: str) -> bool:
    return current.strip().strip("/").lower() == desired.strip().strip("/").lower()


def _validated_location(location: str) -> str:
    if location not in NAV_LOCATIONS:
        raise SharePointRestError(
            f"Unknown navigation location '{location}'. Use one of: "
            f"{', '.join(NAV_LOCATIONS)}.",
            details={"navigation_location": location},
        )
    return location


def _validated_api(api: str) -> str:
    if api not in NAV_APIS:
        raise SharePointRestError(
            f"Unknown navigation API '{api}'. Use one of: {', '.join(NAV_APIS)}.",
            details={"navigation_api": api},
        )
    return api


__all__ = [
    "NAV_API_MENU_STATE",
    "NAV_API_NODES",
    "NAV_APIS",
    "NAV_LOCATIONS",
    "NAV_QUICK_LAUNCH",
    "NAV_TOP_NAVIGATION",
    "REQUIRED_SHAREPOINT_PERMISSION",
    "NavigationLink",
    "SharePointRestClient",
    "diff_navigation",
    "last_url_segment",
    "menu_state_payload",
    "rest_error_detail",
]
