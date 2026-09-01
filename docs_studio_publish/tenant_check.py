"""Settle, against a real tenant, the things only a real tenant can settle.

`docs/sharepoint_site_publishing_research.md` ends with a list of behaviours that
could not be verified because this repository has no credentials. Six of them
decide whether the SharePoint site publisher works at all, and each has a
documented answer that contradicts a practitioner-reported one. This module
resolves them by asking the tenant, in dependency order, and reporting which
assumption broke and what to do about it.

Why a verifier rather than "just try a publish"
-----------------------------------------------
A publish of 145 pages that fails on the first write tells an operator that
something is wrong. It does not tell them *which* of six unknowns is wrong, and
it leaves partial content behind. This tool creates exactly one page, exercises
one operation per phase, keeps going only while the phase it depends on
succeeded, and removes what it made.

Safety
------
* **Read-only unless `write_enabled` is set.** Every phase declares whether it
  writes; write phases are skipped, not attempted, without the opt-in.
* **The site is inspected before anything is written.** A site that already
  holds pages in the publisher's namespace, or more pages than a scratch site
  plausibly has, fails the guard and no write phase runs.
* **One scratch page, obviously named.** `zz-tenant-check-<run id>.aspx`
  deliberately does *not* carry the configured `page_name_prefix`, so it can
  never be mistaken for governance output and can never collide with it.
* **Cleanup runs even when a phase failed**, restores the home page before
  deleting the page it points at, and when cleanup itself fails it reports the
  exact identity of everything an operator must remove by hand.
* **Nothing sensitive is recorded.** Tokens, assertions, secrets, form digests
  and key material never enter the report; diagnostics carry a whitelist of
  header names and a redacted message.

The report names each assumption, its status, the evidence, and — where two
candidate implementations exist — which one the tenant accepted, as a
configuration recommendation.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field, replace
from functools import lru_cache
from typing import Any, Callable, Dict, List, Mapping, Sequence, Tuple

from .credentials import (
    CREDENTIAL_CERTIFICATE,
    GRAPH_RESOURCE,
    THUMBPRINT_HEADERS_BOTH,
    THUMBPRINT_HEADERS_SHA1,
    THUMBPRINT_HEADERS_SHA256,
    CertificateSettings,
    TokenProvider,
    sharepoint_resource,
)
from .errors import PublishConfigError, PublishError
from .targeting import ENVIRONMENT_NON_PRODUCTION
from .sharepoint_pages import (
    FALLBACK_APPLICATION_PERMISSION,
    PREFERRED_APPLICATION_PERMISSION,
    PREFERRED_SITE_ROLE,
    SharePointPagesClient,
)
from .sharepoint_rest import (
    NAV_API_NODES,
    NAV_LOCATIONS,
    NAV_QUICK_LAUNCH,
    REQUIRED_SHAREPOINT_PERMISSION,
    NavigationLink,
    SharePointRestClient,
    last_url_segment,
    menu_state_payload,
)
from .targets.sharepoint_site import (
    SharePointSiteConfig,
    SitePagePayload,
)

MODE_VERIFY = "verify-tenant"

# -- phases ---------------------------------------------------------------

PHASE_GRAPH_TOKEN = "graph-token"
PHASE_SHAREPOINT_TOKEN = "sharepoint-token"
PHASE_SITE_RESOLVE = "site-resolve"
PHASE_PAGE_LIST = "page-list"
PHASE_SITE_GUARD = "site-guard"
PHASE_PAGE_CREATE = "page-create"
PHASE_PAGE_PUBLISH = "page-publish"
PHASE_PAGE_UPDATE = "page-update"
PHASE_NAV_READ = "navigation-read"
PHASE_REST_DIGEST = "rest-digest"
PHASE_NAV_WRITE = "navigation-write-nodes"
PHASE_NAV_MENU_STATE = "navigation-write-menu-state"
PHASE_HOME_READ = "home-page-read"
PHASE_HOME_SET = "home-page-set"
PHASE_CLEANUP = "cleanup"

PHASE_ORDER: Tuple[str, ...] = (
    PHASE_GRAPH_TOKEN,
    PHASE_SHAREPOINT_TOKEN,
    PHASE_SITE_RESOLVE,
    PHASE_PAGE_LIST,
    PHASE_SITE_GUARD,
    PHASE_PAGE_CREATE,
    PHASE_PAGE_PUBLISH,
    PHASE_PAGE_UPDATE,
    PHASE_NAV_READ,
    PHASE_REST_DIGEST,
    PHASE_NAV_WRITE,
    PHASE_NAV_MENU_STATE,
    PHASE_HOME_READ,
    PHASE_HOME_SET,
    PHASE_CLEANUP,
)

STATUS_PASSED = "passed"
STATUS_FAILED = "failed"
STATUS_SKIPPED = "skipped"
STATUS_NOT_REACHED = "not_reached"

WRITE_OPT_IN_MESSAGE = (
    "Skipped: this phase writes to the site and --write was not supplied. "
    "Re-run with --write against a scratch site to settle the assumptions that "
    "only a write can settle."
)

# -- assumptions ----------------------------------------------------------

A_CLIENT_ASSERTION = "A1"
A_REQUEST_DIGEST = "A2"
A_SAVE_MENU_STATE = "A3"
A_REST_SITE_ROLE = "A4"
A_ROOTFOLDER_MERGE = "A5"
A_GRAPH_PAGE_WRITE = "A6"

STATUS_CONFIRMED = "confirmed"
STATUS_REFUTED = "refuted"
STATUS_INCONCLUSIVE = "inconclusive"

# Higher wins, so a later phase cannot quietly downgrade a refutation into a
# confirmation. `inconclusive` outranks `confirmed` because a partial success
# followed by an ambiguous result is not a confirmation.
_ASSUMPTION_PRECEDENCE = {
    STATUS_NOT_REACHED: 0,
    STATUS_SKIPPED: 1,
    STATUS_CONFIRMED: 2,
    STATUS_INCONCLUSIVE: 3,
    STATUS_REFUTED: 4,
}


@dataclass(frozen=True)
class Assumption:
    identifier: str
    title: str
    confirmed_means: str
    research_reference: str


ASSUMPTIONS: Tuple[Assumption, ...] = (
    Assumption(
        identifier=A_CLIENT_ASSERTION,
        title="Entra accepts the client assertion as this tool constructs it.",
        confirmed_means=(
            "A token was minted with the configured signature algorithm and "
            "thumbprint headers."
        ),
        research_reference="section 6, 'A documented contradiction worth knowing about'",
    ),
    Assumption(
        identifier=A_REQUEST_DIGEST,
        title=(
            "Whether X-RequestDigest is required for bearer-authenticated "
            "app-only SharePoint REST writes."
        ),
        confirmed_means=(
            "A REST write succeeded, and the report names whether the digest was "
            "needed for it to succeed."
        ),
        research_reference="section 3, 'Form digest'",
    ),
    Assumption(
        identifier=A_SAVE_MENU_STATE,
        title="SaveMenuState creates navigation nodes that have no Key.",
        confirmed_means=(
            "A keyless node was posted through SaveMenuState and a subsequent "
            "read of the navigation shows it present."
        ),
        research_reference="section 3, navigation_api table",
    ),
    Assumption(
        identifier=A_REST_SITE_ROLE,
        title=(
            "The configured SharePoint API grant authorizes _api/web/navigation "
            "and _api/web/rootfolder, rather than needing Sites.FullControl.All."
        ),
        confirmed_means="Those endpoints answered rather than returning 401 or 403.",
        research_reference="section 6, 'Permissions for the REST operations'",
    ),
    Assumption(
        identifier=A_ROOTFOLDER_MERGE,
        title=(
            "POST _api/web/rootfolder with X-HTTP-Method: MERGE is accepted on a "
            "modern communication site by an app-only certificate token."
        ),
        confirmed_means=(
            "The MERGE was accepted and a read-back shows the site's WelcomePage "
            "actually changed."
        ),
        research_reference="section 3, 'Setting the home page'",
    ),
    Assumption(
        identifier=A_GRAPH_PAGE_WRITE,
        title=(
            "The configured Microsoft Graph grant suffices for page create, "
            "update, and publish, rather than needing Sites.ReadWrite.All."
        ),
        confirmed_means="A page was created, published, and updated with that grant.",
        research_reference="section 1, 'How to tell whether Stage 1 is sufficient'",
    ),
)

_ASSUMPTIONS_BY_ID = {item.identifier: item for item in ASSUMPTIONS}

# -- scratch identity -----------------------------------------------------

# Deliberately not the configured `page_name_prefix`: the scratch page must be
# impossible to confuse with governance output, and the site guard checks the
# configured prefix to decide whether a site holds real content.
SCRATCH_PAGE_PREFIX = "zz-tenant-check-"
SCRATCH_TITLE = "DO NOT USE - tenant verification scratch page"
SCRATCH_NODE_TITLE_PREFIX = "DO NOT USE tenant check"

# A fresh communication site has a handful of pages. Anything much larger is
# somebody's real site.
DEFAULT_MAX_EXISTING_PAGES = 25


def scratch_page_name(run_id: str) -> str:
    return f"{SCRATCH_PAGE_PREFIX}{run_id}.aspx"


def scratch_node_title(run_id: str, suffix: str) -> str:
    return f"{SCRATCH_NODE_TITLE_PREFIX} {run_id} {suffix}"


def scratch_page_html(run_id: str, *, revision: int = 1) -> str:
    """Body for the scratch page, doubling as a sanitizer probe.

    The elements here are exactly the ones the research could not confirm
    survive a text web part: `code`, a `colgroup` carrying inline widths, and a
    bordered table. An operator who opens the published page learns something
    the API cannot report, so the markup is worth more than a placeholder.
    """
    return (
        "<p><strong>This page was created by an automated tenant verification "
        "run and is safe to delete.</strong></p>"
        f"<p>Run identifier: <strong>{run_id}</strong>. Revision "
        f"{revision}.</p>"
        "<h2>Sanitizer probe</h2>"
        "<p>Each item below is an element whose survival through the SharePoint "
        "text web part sanitizer is undocumented. Compare this list against "
        "what the published page actually renders.</p>"
        "<ul>"
        "<li><strong>strong</strong> and <em>em</em></li>"
        "<li><code>code element</code></li>"
        "<li><a href=\"#\">anchor</a></li>"
        "</ul>"
        "<blockquote><p>Block quote.</p></blockquote>"
        "<table>"
        "<colgroup><col style=\"width:30%\"><col style=\"width:70%\"></colgroup>"
        "<thead><tr><th>Column</th><th>Expected width</th></tr></thead>"
        "<tbody>"
        "<tr><td>First</td><td>30 per cent</td></tr>"
        "<tr><td>Second</td><td>70 per cent</td></tr>"
        "</tbody>"
        "</table>"
        "<hr>"
        "<p>If this page still exists, the verification run did not finish its "
        "cleanup. Delete it.</p>"
    )


# -- redaction ------------------------------------------------------------

REDACTED = "[redacted]"

# A private key, a JWT, and a bearer header are the three shapes that could
# carry credential material into a report or a build log.
_PEM_RE = re.compile(r"-----BEGIN[^-]{0,80}-----.*?-----END[^-]{0,80}-----", re.DOTALL)
_BEARER_RE = re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]+")
# A JWT header is always base64url of a JSON object, so it always starts `eyJ`.
# The second alternative catches a token whose header this tool did not predict,
# with segment lengths no host name or identifier in a report reaches, so it
# cannot swallow a site URL.
_JWT_RE = re.compile(
    r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}"
    r"|\b[A-Za-z0-9_-]{24,}\.[A-Za-z0-9_-]{24,}\.[A-Za-z0-9_-]{24,}\b"
)

# Keys whose *value* is never safe to record, whatever it looks like. The form
# digest is here because it is a CSRF token: harmless in a report but pointless
# to publish, and the interesting fact about it is presence, not value.
SENSITIVE_KEYS = frozenset(
    {
        "authorization",
        "access_token",
        "client_assertion",
        "client_secret",
        "cookie",
        "id_token",
        "passphrase",
        "password",
        "refresh_token",
        "set-cookie",
        "x-requestdigest",
    }
)

# Headers worth reporting because they are the subject of an assumption or shape
# the request. Everything else is dropped rather than redacted, because a
# whitelist cannot leak a header nobody thought about.
_DIAGNOSTIC_HEADERS = (
    "Accept",
    "Content-Type",
    "IF-MATCH",
    "User-Agent",
    "X-HTTP-Method",
)


def redact_text(value: str) -> str:
    """Strip credential shapes out of a free-text diagnostic."""
    if not value:
        return value
    cleaned = _PEM_RE.sub("[redacted private key]", value)
    cleaned = _BEARER_RE.sub("Bearer [redacted]", cleaned)
    return _JWT_RE.sub("[redacted token]", cleaned)


def redact_value(value: Any) -> Any:
    """Recursively redact a structure destined for the report."""
    if isinstance(value, Mapping):
        return {
            key: (
                REDACTED
                if str(key).lower() in SENSITIVE_KEYS
                else redact_value(inner)
            )
            for key, inner in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [redact_value(item) for item in value]
    if isinstance(value, str):
        return redact_text(value)
    return value


def header_summary(headers: Mapping[str, str] | None) -> Dict[str, str]:
    """Describe a request's headers without reproducing any value that matters.

    Authorization and the form digest are reported as present or absent. That is
    the only fact a diagnosis needs from them, and it is what settles whether
    the digest was required.
    """
    headers = headers or {}
    lowered = {str(name).lower(): value for name, value in headers.items()}
    summary = {
        name: str(headers[name]) for name in _DIAGNOSTIC_HEADERS if name in headers
    }
    summary["authorization"] = (
        "bearer present" if lowered.get("authorization") else "absent"
    )
    summary["x_request_digest"] = (
        "present" if lowered.get("x-requestdigest") else "absent"
    )
    return summary


# -- error signature to diagnosis ----------------------------------------


@lru_cache(maxsize=None)
def _needle_pattern(needle: str) -> re.Pattern[str]:
    """Compile a needle so one error code cannot match a longer one.

    ``AADSTS700021`` (assertion rejected) is a leading substring of
    ``AADSTS7000215`` (bad client secret), so a plain ``in`` test blames an
    expired secret on the client assertion. Requiring a non-alphanumeric
    boundary on any alphanumeric end of the needle keeps the codes distinct
    while leaving phrase needles such as ``key was not found`` unaffected.
    """
    prefix = r"(?<![0-9a-z])" if needle[:1].isalnum() else ""
    suffix = r"(?![0-9a-z])" if needle[-1:].isalnum() else ""
    return re.compile(prefix + re.escape(needle) + suffix)


@dataclass(frozen=True)
class ErrorSignature:
    """One recognisable failure and what it means for an assumption.

    Declarative rather than an if-chain so the same table can be tested, and
    documented, as the mapping it is.
    """

    key: str
    finding: str
    remedy: Tuple[str, ...]
    assumption_id: str = ""
    needles: Tuple[str, ...] = ()
    status_codes: Tuple[int, ...] = ()
    phases: Tuple[str, ...] = ()
    requires_listing_success: bool = False
    refutes: bool = True
    recommended_config: Mapping[str, Any] = field(default_factory=dict)

    def matches(self, signal: "Signal") -> bool:
        if self.needles and not any(
            _needle_pattern(needle).search(signal.haystack)
            for needle in self.needles
        ):
            return False
        if self.status_codes and signal.status_code not in self.status_codes:
            return False
        if self.phases and signal.phase not in self.phases:
            return False
        if self.requires_listing_success and not signal.page_listing_succeeded:
            return False
        return True

    def to_dict(self) -> Dict[str, Any]:
        return {
            "signature": self.key,
            "assumption": self.assumption_id,
            "finding": self.finding,
            "remedy": list(self.remedy),
            "recommended_config": dict(self.recommended_config),
        }


@dataclass(frozen=True)
class Signal:
    """The facts a diagnosis is drawn from."""

    phase: str
    status_code: int
    haystack: str
    page_listing_succeeded: bool = False
    credential_type: str = ""


_GRAPH_PAGE_PHASES = (PHASE_PAGE_CREATE, PHASE_PAGE_UPDATE, PHASE_PAGE_PUBLISH)
_REST_NAV_PHASES = (
    PHASE_NAV_READ,
    PHASE_REST_DIGEST,
    PHASE_NAV_WRITE,
    PHASE_NAV_MENU_STATE,
)

# Ordered most specific first: a needle-bearing signature beats a status-only
# one, because "unsupported app only token" and a bare 403 are the same HTTP
# status with completely different remedies.
ERROR_SIGNATURES: Tuple[ErrorSignature, ...] = (
    ErrorSignature(
        key="entra_certificate_not_found",
        assumption_id=A_CLIENT_ASSERTION,
        needles=("aadsts700027", "key was not found"),
        finding=(
            "Entra could not locate the certificate named by the client assertion "
            "header, so the signature was never checked. This is a header-shape "
            "problem, not a key problem."
        ),
        remedy=(
            "Check that the certificate is uploaded to the app registration and "
            "that the SHA-1 thumbprint reported as certificate_sha1 in this "
            "report is one of the thumbprints the portal lists.",
            "Send only the SHA-1 thumbprint: set publishing.<target>."
            "certificate.assertion_thumbprint_headers to 'sha1'.",
            "If that also fails, try the shape Microsoft Learn documents: "
            "assertion_algorithm 'PS256' with assertion_thumbprint_headers "
            "'sha256'.",
        ),
        recommended_config={
            "certificate": {"assertion_thumbprint_headers": THUMBPRINT_HEADERS_SHA1}
        },
    ),
    ErrorSignature(
        key="entra_assertion_rejected",
        assumption_id=A_CLIENT_ASSERTION,
        needles=("aadsts700024", "aadsts700021", "aadsts50027", "invalid_client"),
        finding=(
            "Entra rejected the client assertion itself: the token endpoint "
            "refused the JWT before evaluating any permission."
        ),
        remedy=(
            "Confirm tenant_id and client_id match the app registration, since "
            "the assertion's audience and issuer are built from them.",
            "Check the build agent's clock: the assertion carries nbf and exp and "
            "a clock more than a few minutes out invalidates it.",
            "Try the alternative signature shapes reported under "
            "assertion_variants_tried in this report.",
        ),
    ),
    ErrorSignature(
        key="entra_secret_invalid",
        needles=("aadsts7000215", "aadsts7000222", "invalid client secret"),
        finding=(
            "Entra rejected the client secret. This is a credential problem, not "
            "one of the six assumptions."
        ),
        remedy=(
            "Re-issue the secret on the app registration and update the "
            "environment variable named by credential_env_var.",
            "Check the secret has not expired: Entra does not warn.",
        ),
    ),
    ErrorSignature(
        key="entra_application_unknown",
        needles=("aadsts700016", "aadsts900023", "aadsts90002"),
        finding=(
            "Entra does not recognise the application or the tenant named in the "
            "token request."
        ),
        remedy=(
            "Check tenant_id and client_id against the app registration overview "
            "page.",
            "Confirm the app registration lives in the same tenant as the "
            "SharePoint site.",
        ),
    ),
    ErrorSignature(
        key="entra_resource_principal_missing",
        needles=("aadsts500011", "resource principal named"),
        finding=(
            "The tenant has no service principal for the requested audience. For "
            "the SharePoint audience this usually means the app registration has "
            "no SharePoint API permission at all, so the resource was never "
            "provisioned."
        ),
        remedy=(
            "Add a SharePoint application permission (Sites.Selected, or "
            "Sites.FullControl.All) to the app registration and grant admin "
            "consent, then re-run.",
            "Confirm the site_url host is the tenant's real SharePoint host.",
        ),
        assumption_id=A_REST_SITE_ROLE,
    ),
    ErrorSignature(
        key="entra_application_disabled",
        needles=("aadsts7000112", "aadsts700231", "disabled"),
        finding="The service principal is disabled in the tenant.",
        remedy=("Ask a tenant admin to enable the enterprise application.",),
    ),
    ErrorSignature(
        key="sharepoint_rest_needs_certificate",
        assumption_id=A_REST_SITE_ROLE,
        needles=("unsupported app only token",),
        finding=(
            "SharePoint refused the token because it was not issued from a "
            "certificate-signed client assertion. Entra stamps a secret-issued "
            "token appidacr=1 and the REST surface accepts only appidacr=2, so "
            "this happens before any permission is evaluated."
        ),
        remedy=(
            "Set publishing.<target>.credential_type to 'certificate' and "
            "configure the certificate section.",
            "If it is already 'certificate', the token was not minted from the "
            "certificate: check that the graph-token phase reported a "
            "certificate credential rather than a client secret.",
            "Alternatively accept in-page navigation only: set navigation_mode "
            "to 'in_page' and set_home_page to false.",
        ),
        recommended_config={"credential_type": CREDENTIAL_CERTIFICATE},
    ),
    ErrorSignature(
        key="sharepoint_rest_digest_required",
        assumption_id=A_REQUEST_DIGEST,
        needles=(
            "security validation for this page is invalid",
            "invalid form digest",
            "-2130575251",
        ),
        finding=(
            "SharePoint rejected the write for a missing or stale form digest, "
            "which settles that X-RequestDigest is required rather than "
            "redundant."
        ),
        remedy=(
            "No change: the client already fetches the digest from "
            "_api/contextinfo once and sends it on every write.",
        ),
        refutes=False,
    ),
    ErrorSignature(
        key="graph_token_rejected",
        needles=("invalidauthenticationtoken",),
        finding=(
            "Microsoft Graph rejected the token. The credential or the tenant is "
            "wrong, not the permission."
        ),
        remedy=(
            "Re-check tenant_id, client_id, and the credential.",
            "Confirm the token was minted for the Graph audience: this tool "
            "keeps the Graph and SharePoint tokens in separate cache entries, "
            "and a mismatch here would be a bug worth reporting.",
        ),
    ),
    ErrorSignature(
        key="graph_page_content_denied",
        assumption_id=A_GRAPH_PAGE_WRITE,
        status_codes=(401, 403),
        phases=_GRAPH_PAGE_PHASES,
        requires_listing_success=True,
        finding=(
            "Listing pages on this site succeeded with the same token, but page "
            "content was refused. That is the documented signature of a "
            f"'{PREFERRED_APPLICATION_PERMISSION}' site grant the Pages API does "
            "not honour for writes."
        ),
        remedy=(
            f"Confirm the site grant includes the '{PREFERRED_SITE_ROLE}' role, "
            "granted against this exact site id, which is reported under the "
            "site-resolve phase.",
            "If it does, quote this phase as the evidence and escalate to the "
            f"tenant-wide Microsoft Graph application permission "
            f"'{FALLBACK_APPLICATION_PERMISSION}' with admin consent.",
        ),
        # No recommended_config: the fix is a permission grant in Entra, not a
        # field in this repository's config. Putting a prose note here would
        # print under "recommended configuration changes" as if it were one.
    ),
    ErrorSignature(
        key="graph_page_listing_denied",
        assumption_id=A_GRAPH_PAGE_WRITE,
        status_codes=(401, 403),
        phases=(PHASE_PAGE_LIST,),
        finding=(
            "Reading the page collection was refused, so nothing downstream can "
            "be tested. The per-site grant is missing or was made against a "
            "different site."
        ),
        remedy=(
            "Re-run the per-site grant against the site id reported by the "
            "site-resolve phase, not against the site name.",
            "Do not escalate to a tenant-wide permission yet: a listing failure "
            "does not distinguish a missing grant from an insufficient one.",
        ),
        refutes=False,
    ),
    ErrorSignature(
        key="graph_site_not_found",
        status_codes=(404,),
        phases=(PHASE_SITE_RESOLVE,),
        finding=(
            "Graph could not resolve the site from site_url. The credential may "
            "be fine."
        ),
        remedy=(
            "Check site_url is the full site URL including /sites/<name>.",
            "Confirm the site exists and has not been renamed or archived.",
        ),
    ),
    ErrorSignature(
        key="rest_navigation_denied",
        assumption_id=A_REST_SITE_ROLE,
        status_codes=(401, 403),
        phases=_REST_NAV_PHASES,
        finding=(
            "The certificate authenticated but SharePoint refused the navigation "
            "endpoint. Navigation is a site management operation, so the role "
            "that suffices for page content does not cover it."
        ),
        remedy=(
            f"Grant {REQUIRED_SHAREPOINT_PERMISSION}.",
            "If site-scoped grants are not honoured for web-level settings, "
            "escalate the SharePoint API permission to Sites.FullControl.All.",
            "Or decline the chrome: pages carry their own anchor navigation, so "
            "navigation_mode 'in_page' leaves no reader stranded.",
        ),
    ),
    ErrorSignature(
        key="rest_rootfolder_denied",
        assumption_id=A_REST_SITE_ROLE,
        status_codes=(401, 403),
        phases=(PHASE_HOME_SET, PHASE_HOME_READ),
        finding=(
            "SharePoint refused the web root folder, which is where the site's "
            "home page lives. The grant does not cover web-level settings."
        ),
        remedy=(
            f"Grant {REQUIRED_SHAREPOINT_PERMISSION}, or escalate to "
            "Sites.FullControl.All.",
            "Or set the home page once by hand in site settings and leave "
            "set_home_page false.",
        ),
    ),
    ErrorSignature(
        key="rest_rootfolder_merge_rejected",
        assumption_id=A_ROOTFOLDER_MERGE,
        status_codes=(400, 404, 405, 409, 501),
        phases=(PHASE_HOME_SET,),
        finding=(
            "The endpoint answered but refused the MERGE. The home page cannot be "
            "set this way on this site."
        ),
        remedy=(
            "Set set_home_page to false and change the home page once by hand: "
            "site contents, Site Pages, the page's context menu, Make homepage.",
            "The generated Overview page still works as a destination; only the "
            "automation of pointing at it is unavailable.",
        ),
        recommended_config={"set_home_page": False},
    ),
    ErrorSignature(
        key="menu_state_rejected",
        assumption_id=A_SAVE_MENU_STATE,
        status_codes=(400, 403, 500),
        phases=(PHASE_NAV_MENU_STATE,),
        finding=(
            "SaveMenuState refused the tree. Node creation through MenuState is "
            "practitioner-attested rather than documented, and this tenant does "
            "not support it."
        ),
        remedy=(
            "Keep navigation_api at its default 'nodes', which uses the "
            "better-attested _api/web/navigation/quicklaunch collection.",
        ),
        recommended_config={"navigation_api": NAV_API_NODES},
    ),
    ErrorSignature(
        key="throttled",
        status_codes=(429,),
        finding=(
            "SharePoint throttled the request. This is a capacity signal, not an "
            "assumption: the per-tenant bucket is shared with every other "
            "application."
        ),
        remedy=(
            "Wait and re-run. The clients already honour Retry-After.",
            "If it recurs on a near-idle site, ask the tenant admin which other "
            "application is consuming the bucket.",
        ),
    ),
    ErrorSignature(
        key="transport_error",
        needles=("transport_error",),
        finding=(
            "The request never reached Microsoft. Nothing about the tenant's "
            "behaviour can be inferred."
        ),
        remedy=(
            "Check outbound network access, DNS, and any proxy that intercepts "
            "TLS to login.microsoftonline.com, graph.microsoft.com, and the "
            "tenant's SharePoint host.",
        ),
    ),
)


def build_signal(
    *,
    phase: str,
    error: Mapping[str, Any],
    page_listing_succeeded: bool = False,
    credential_type: str = "",
) -> Signal:
    """Flatten an error into the haystack the signature table matches against."""
    details = error.get("details")
    details = details if isinstance(details, Mapping) else {}
    parts = [str(error.get("code", "")), str(error.get("message", ""))]
    for key, value in details.items():
        if str(key).lower() in SENSITIVE_KEYS:
            continue
        parts.append(f"{key}={value}")
    status_code = details.get("status_code", 0)
    try:
        status_code = int(status_code)
    except (TypeError, ValueError):
        status_code = 0
    return Signal(
        phase=phase,
        status_code=status_code,
        haystack=" ".join(parts).lower(),
        page_listing_succeeded=page_listing_succeeded,
        credential_type=credential_type,
    )


def diagnose(signal: Signal) -> ErrorSignature | None:
    for signature in ERROR_SIGNATURES:
        if signature.matches(signal):
            return signature
    return None


# -- ledger ---------------------------------------------------------------


class AssumptionLedger:
    """Accumulates what each phase proved, one assumption at a time."""

    def __init__(self) -> None:
        self._records: Dict[str, Dict[str, Any]] = {}
        for assumption in ASSUMPTIONS:
            self._records[assumption.identifier] = {
                "id": assumption.identifier,
                "title": assumption.title,
                "confirmed_means": assumption.confirmed_means,
                "research_reference": assumption.research_reference,
                "status": STATUS_NOT_REACHED,
                "answer": "",
                "evidence": [],
                "diagnosis": "",
                "remedy": [],
                "recommended_config": {},
            }

    def note(self, identifier: str, evidence: str) -> None:
        """Record evidence without moving the status."""
        record = self._records[identifier]
        if evidence and evidence not in record["evidence"]:
            record["evidence"].append(evidence)

    def resolve(
        self,
        identifier: str,
        status: str,
        evidence: str = "",
        *,
        answer: str = "",
        diagnosis: str = "",
        remedy: Sequence[str] = (),
        recommended_config: Mapping[str, Any] | None = None,
    ) -> None:
        record = self._records[identifier]
        self.note(identifier, evidence)
        if answer:
            record["answer"] = answer
        if _ASSUMPTION_PRECEDENCE[status] < _ASSUMPTION_PRECEDENCE[record["status"]]:
            return
        record["status"] = status
        if diagnosis:
            record["diagnosis"] = diagnosis
        if remedy:
            record["remedy"] = list(remedy)
        if recommended_config:
            record["recommended_config"] = dict(recommended_config)

    def confirm(self, identifier: str, evidence: str, *, answer: str = "") -> None:
        self.resolve(identifier, STATUS_CONFIRMED, evidence, answer=answer)

    def refute(
        self,
        identifier: str,
        evidence: str,
        *,
        diagnosis: str,
        remedy: Sequence[str] = (),
        answer: str = "",
        recommended_config: Mapping[str, Any] | None = None,
    ) -> None:
        self.resolve(
            identifier,
            STATUS_REFUTED,
            evidence,
            answer=answer,
            diagnosis=diagnosis,
            remedy=remedy,
            recommended_config=recommended_config,
        )

    def skip(self, identifier: str, evidence: str) -> None:
        self.resolve(identifier, STATUS_SKIPPED, evidence)

    def inconclusive(
        self, identifier: str, evidence: str, *, diagnosis: str = ""
    ) -> None:
        self.resolve(
            identifier, STATUS_INCONCLUSIVE, evidence, diagnosis=diagnosis
        )

    def apply_signature(self, signature: ErrorSignature, evidence: str) -> None:
        if not signature.assumption_id:
            return
        if signature.refutes:
            self.refute(
                signature.assumption_id,
                evidence,
                diagnosis=signature.finding,
                remedy=signature.remedy,
                recommended_config=signature.recommended_config,
            )
        else:
            self.note(signature.assumption_id, evidence)
            record = self._records[signature.assumption_id]
            if not record["diagnosis"]:
                record["diagnosis"] = signature.finding
                record["remedy"] = list(signature.remedy)

    def status(self, identifier: str) -> str:
        return self._records[identifier]["status"]

    def to_list(self) -> List[Dict[str, Any]]:
        return [
            dict(self._records[assumption.identifier]) for assumption in ASSUMPTIONS
        ]

    def counts(self) -> Dict[str, int]:
        tally = {
            STATUS_CONFIRMED: 0,
            STATUS_REFUTED: 0,
            STATUS_INCONCLUSIVE: 0,
            STATUS_SKIPPED: 0,
            STATUS_NOT_REACHED: 0,
        }
        for record in self._records.values():
            tally[record["status"]] += 1
        return tally


# -- phases ---------------------------------------------------------------


@dataclass
class PhaseRecord:
    name: str
    status: str
    writes: bool
    detail: str = ""
    evidence: Dict[str, Any] = field(default_factory=dict)
    error: Dict[str, Any] | None = None
    diagnosis: Dict[str, Any] | None = None

    def to_dict(self) -> Dict[str, Any]:
        record: Dict[str, Any] = {
            "phase": self.name,
            "status": self.status,
            "writes": self.writes,
            "detail": self.detail,
            "evidence": self.evidence,
        }
        if self.error is not None:
            record["error"] = self.error
        if self.diagnosis is not None:
            record["diagnosis"] = self.diagnosis
        return record


# -- transport ------------------------------------------------------------


class DiagnosticTransport:
    """Proxies the injected transport and logs what a diagnosis needs.

    Only a method, a URL, a status code, and a whitelist of header names are
    kept. Request bodies are never recorded, which matters because the token
    request body carries the client secret or the signed assertion.
    """

    MAX_CALLS = 200

    def __init__(self, inner: Any):
        self._inner = inner
        self.calls: List[Dict[str, Any]] = []
        self.dropped_calls = 0

    def get(self, url: str, **kwargs: Any) -> Any:
        return self._send("get", url, kwargs)

    def post(self, url: str, **kwargs: Any) -> Any:
        return self._send("post", url, kwargs)

    def patch(self, url: str, **kwargs: Any) -> Any:
        return self._send("patch", url, kwargs)

    def put(self, url: str, **kwargs: Any) -> Any:
        return self._send("put", url, kwargs)

    def delete(self, url: str, **kwargs: Any) -> Any:
        return self._send("delete", url, kwargs)

    def _send(self, method: str, url: str, kwargs: Mapping[str, Any]) -> Any:
        sender = getattr(self._inner, method, None)
        if sender is None:
            raise PublishError(
                f"The injected HTTP client does not support {method.upper()}, "
                "which the tenant verification tool needs.",
                details={"method": method},
            )
        entry: Dict[str, Any] = {
            "method": method.upper(),
            "url": redact_text(str(url)),
            "headers": header_summary(kwargs.get("headers")),
        }
        try:
            response = sender(url, **kwargs)
        except Exception as exc:
            entry["status_code"] = 0
            entry["error"] = redact_text(f"{type(exc).__name__}: {exc}")
            self._log(entry)
            raise
        entry["status_code"] = getattr(response, "status_code", 0)
        self._log(entry)
        return response

    def _log(self, entry: Dict[str, Any]) -> None:
        if len(self.calls) >= self.MAX_CALLS:
            self.dropped_calls += 1
            return
        self.calls.append(entry)


# -- options --------------------------------------------------------------


@dataclass(frozen=True)
class VerifyOptions:
    """Everything an operator can choose. Defaults are the safe ones."""

    write_enabled: bool = False
    allow_populated_site: bool = False
    max_existing_pages: int = DEFAULT_MAX_EXISTING_PAGES
    include_home_page: bool = True
    include_menu_state: bool = True
    keep_scratch_page: bool = False
    navigation_location: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "write_enabled": self.write_enabled,
            "allow_populated_site": self.allow_populated_site,
            "max_existing_pages": self.max_existing_pages,
            "include_home_page": self.include_home_page,
            "include_menu_state": self.include_menu_state,
            "keep_scratch_page": self.keep_scratch_page,
        }


# The order the token-endpoint variants are tried in when the configured one is
# refused. `sha1` first because that is what the Microsoft Q&A answers describe
# Entra actually matching on; the Learn-documented `sha256`/PS256 pair second.
ASSERTION_VARIANTS: Tuple[Tuple[str, str], ...] = (
    (THUMBPRINT_HEADERS_BOTH, "RS256"),
    (THUMBPRINT_HEADERS_SHA1, "RS256"),
    (THUMBPRINT_HEADERS_SHA256, "PS256"),
    (THUMBPRINT_HEADERS_BOTH, "PS256"),
)


def variant_label(headers: str, algorithm: str) -> str:
    return f"{headers}/{algorithm}"


# -- verifier -------------------------------------------------------------


class TenantVerifier:
    """Runs the phases in dependency order and assembles the report."""

    def __init__(
        self,
        *,
        config: SharePointSiteConfig,
        http_client: Any,
        options: VerifyOptions | None = None,
        run_id: str = "",
        target_name: str = "sharepoint_site",
    ):
        self.config = config
        self.options = options or VerifyOptions()
        self.target_name = target_name
        self.run_id = run_id or uuid.uuid4().hex[:12]
        self.transport = DiagnosticTransport(http_client)

        self.location = self.options.navigation_location or config.navigation_location
        if self.location not in NAV_LOCATIONS:
            self.location = NAV_QUICK_LAUNCH

        self.ledger = AssumptionLedger()
        self.phases: Dict[str, PhaseRecord] = {}
        self._requires: Dict[str, Tuple[str, ...]] = {}
        self.errors: List[Dict[str, Any]] = []

        self.page_name = scratch_page_name(self.run_id)
        self.page_id = ""
        self.page_web_url = ""
        self.created_node_ids: List[Any] = []
        self.original_welcome_page = ""
        self.home_page_changed = False
        self.manual_cleanup: List[Dict[str, Any]] = []
        self.leftovers: List[Dict[str, Any]] = []

        self.certificate_sha1 = ""
        self.assertion_variant = ""
        self.variants_tried: List[Dict[str, Any]] = []
        self.digest_answer = ""

        self._provider: TokenProvider | None = None
        self._pages: SharePointPagesClient | None = None
        self._rest: SharePointRestClient | None = None
        self._existing_pages: Dict[str, Dict[str, Any]] = {}

    # -- public ----------------------------------------------------------

    def run(self) -> Dict[str, Any]:
        try:
            self._phase_graph_token()
            self._phase_sharepoint_token()
            self._phase_site_resolve()
            self._phase_page_list()
            self._phase_site_guard()
            self._phase_page_create()
            self._phase_page_publish()
            self._phase_page_update()
            self._phase_navigation_read()
            self._phase_rest_digest()
            self._phase_navigation_write()
            self._phase_menu_state()
            self._phase_home_read()
            self._phase_home_set()
        except Exception as exc:  # pragma: no cover - orchestration guard
            # A failure outside a phase runner must not cost the operator the
            # report or, more importantly, the cleanup.
            self.errors.append(
                {
                    "code": "verification_error",
                    "message": redact_text(f"{type(exc).__name__}: {exc}"),
                    "details": {"phase": "orchestration"},
                }
            )
        finally:
            self._phase_cleanup()
        self._settle_unreached()
        return self._report()

    # -- phase plumbing --------------------------------------------------

    def _status(self, name: str) -> str:
        record = self.phases.get(name)
        return record.status if record else STATUS_NOT_REACHED

    def _passed(self, name: str) -> bool:
        return self._status(name) == STATUS_PASSED

    def _record(
        self,
        name: str,
        status: str,
        writes: bool,
        *,
        detail: str = "",
        evidence: Mapping[str, Any] | None = None,
        error: Mapping[str, Any] | None = None,
        diagnosis: Mapping[str, Any] | None = None,
    ) -> PhaseRecord:
        record = PhaseRecord(
            name=name,
            status=status,
            writes=writes,
            detail=detail,
            evidence=dict(redact_value(dict(evidence or {}))),
            error=dict(redact_value(dict(error))) if error else None,
            diagnosis=dict(diagnosis) if diagnosis else None,
        )
        self.phases[name] = record
        return record

    def _blame(self, unmet: Sequence[str]) -> str:
        """Name the phase that actually broke, not the one in between.

        Blaming the immediate dependency is misleading once failures propagate:
        `page-create` blocked by `site-guard` blocked by `page-list` should send
        the operator to `page-list`, which is where the error detail lives.
        """
        roots: List[str] = []
        queue = list(unmet)
        seen: set[str] = set()
        while queue:
            current = queue.pop(0)
            if current in seen:
                continue
            seen.add(current)
            record = self.phases.get(current)
            if record is None:
                # Ordered after this phase, so it cannot be the cause.
                continue
            if record.status in (STATUS_FAILED, STATUS_SKIPPED):
                if current not in roots:
                    roots.append(current)
                continue
            queue.extend(self._requires.get(current, ()))
        blamed = roots or list(unmet)
        return ", ".join(
            "blocked by the {name} phase ({status})".format(
                name=item,
                status=(
                    self.phases[item].status
                    if item in self.phases
                    else STATUS_NOT_REACHED
                ),
            )
            for item in blamed
        )

    def _run_phase(
        self,
        name: str,
        runner: Callable[[], Tuple[str, Dict[str, Any]]],
        *,
        writes: bool = False,
        requires: Sequence[str] = (),
        skip_reason: str = "",
    ) -> PhaseRecord:
        self._requires[name] = tuple(requires)
        if skip_reason:
            return self._record(name, STATUS_SKIPPED, writes, detail=skip_reason)

        # The write opt-in is checked before dependencies so that a read-only run
        # says "this phase writes" rather than blaming a dependency that was
        # itself only skipped for the same reason.
        if writes and not self.options.write_enabled:
            return self._record(name, STATUS_SKIPPED, writes, detail=WRITE_OPT_IN_MESSAGE)

        unmet = [item for item in requires if not self._passed(item)]
        if unmet:
            return self._record(
                name,
                STATUS_NOT_REACHED,
                writes,
                detail="Not attempted: " + self._blame(unmet) + ".",
            )

        try:
            detail, evidence = runner()
        except PublishError as exc:
            return self._fail(name, writes, exc.to_dict())
        except Exception as exc:
            return self._fail(
                name,
                writes,
                {
                    "code": "unexpected_error",
                    "message": f"{type(exc).__name__}: {exc}",
                    "details": {},
                },
            )
        return self._record(name, STATUS_PASSED, writes, detail=detail, evidence=evidence)

    def _fail(
        self, name: str, writes: bool, error: Mapping[str, Any]
    ) -> PhaseRecord:
        redacted = dict(redact_value(dict(error)))
        self.errors.append({**redacted, "phase": name})
        signature = diagnose(
            build_signal(
                phase=name,
                error=redacted,
                page_listing_succeeded=self._passed(PHASE_PAGE_LIST),
                credential_type=self.config.credential_type,
            )
        )
        diagnosis = None
        if signature is not None:
            diagnosis = signature.to_dict()
            self.ledger.apply_signature(
                signature, f"The {name} phase failed: {signature.key}."
            )
        return self._record(
            name,
            STATUS_FAILED,
            writes,
            detail=str(redacted.get("message", "")),
            error=redacted,
            diagnosis=diagnosis,
        )

    # -- clients ---------------------------------------------------------

    @property
    def uses_certificate(self) -> bool:
        return self.config.credential_type == CREDENTIAL_CERTIFICATE

    def _publish_config(self) -> Any:
        # PublishConfig is the document-library contract and still insists on the
        # name of a secret variable even when a certificate is in use, so a blank
        # value is filled in here rather than failing a certificate run on a
        # field it does not read.
        config = self.config
        if not config.credential_env_var:
            config = replace(config, credential_env_var="SHAREPOINT_CLIENT_SECRET")
        return config.to_publish_config()

    def _token_provider(
        self, certificate: CertificateSettings | None = None
    ) -> TokenProvider:
        config = (
            self.config
            if certificate is None
            else replace(self.config, certificate=certificate)
        )
        return TokenProvider(
            tenant_id=config.tenant_id,
            client_id=config.client_id,
            credential=config.build_credential(),
            http_client=self.transport,
        )

    def pages(self) -> SharePointPagesClient:
        if self._pages is None:
            self._pages = SharePointPagesClient(
                config=self._publish_config(),
                http_client=self.transport,
                user_agent=self.config.user_agent,
                token_provider=self._provider,
            )
        return self._pages

    def rest(self) -> SharePointRestClient:
        if self._rest is None:
            if self._provider is None:  # pragma: no cover - guarded by phase order
                raise PublishError(
                    "No token provider is available for SharePoint REST.",
                    details={"phase": PHASE_NAV_READ},
                )
            self._rest = SharePointRestClient(
                site_url=self.config.site_url,
                token_provider=self._provider,
                http_client=self.transport,
                user_agent=self.config.user_agent,
                max_retries=self.config.max_retries,
                retry_delay_seconds=self.config.retry_delay_seconds,
            )
        return self._rest

    # -- phase 1: Graph token -------------------------------------------

    def _phase_graph_token(self) -> None:
        def runner() -> Tuple[str, Dict[str, Any]]:
            if not self.uses_certificate:
                provider = self._token_provider()
                provider.token_for(GRAPH_RESOURCE)
                self._provider = provider
                self.ledger.skip(
                    A_CLIENT_ASSERTION,
                    "Not applicable: credential_type is 'client_secret', so no "
                    "client assertion is constructed.",
                )
                return (
                    "A Graph token was minted from the client secret.",
                    {
                        "resource": GRAPH_RESOURCE,
                        "credential": provider.describe(),
                    },
                )
            return self._acquire_with_variants()

        self._run_phase(PHASE_GRAPH_TOKEN, runner)

    def _acquire_with_variants(self) -> Tuple[str, Dict[str, Any]]:
        """Try the configured assertion shape, then the documented alternatives.

        This is the one assumption a verifier can settle outright rather than
        only report on: the two candidate shapes are cheap to try and the answer
        is a one-line configuration change. The configured shape goes first so an
        operator who already has the answer is not told to change anything.
        """
        configured = (
            self.config.certificate.assertion_thumbprint_headers
            or THUMBPRINT_HEADERS_BOTH,
            self.config.certificate.assertion_algorithm or "RS256",
        )
        ordered: List[Tuple[str, str]] = [configured]
        for variant in ASSERTION_VARIANTS:
            if variant not in ordered:
                ordered.append(variant)

        last_error: PublishError | None = None
        for headers, algorithm in ordered:
            label = variant_label(headers, algorithm)
            settings = replace(
                self.config.certificate,
                assertion_thumbprint_headers=headers,
                assertion_algorithm=algorithm,
            )
            provider = self._token_provider(settings)
            try:
                provider.token_for(GRAPH_RESOURCE)
            except PublishError as exc:
                self.variants_tried.append(
                    {
                        "variant": label,
                        "accepted": False,
                        "error": dict(redact_value(exc.to_dict())),
                    }
                )
                last_error = exc
                continue

            self.variants_tried.append({"variant": label, "accepted": True})
            self._provider = provider
            self.assertion_variant = label
            self._read_certificate_thumbprint(settings)

            if (headers, algorithm) == configured:
                self.ledger.confirm(
                    A_CLIENT_ASSERTION,
                    f"Entra minted a Graph token from the configured assertion "
                    f"shape ({label}).",
                    answer=label,
                )
                return (
                    f"A Graph token was minted with the configured assertion "
                    f"shape ({label}).",
                    self._token_evidence(provider, label),
                )

            self.ledger.refute(
                A_CLIENT_ASSERTION,
                f"Entra refused the configured assertion shape "
                f"({variant_label(*configured)}) and accepted {label}.",
                answer=label,
                diagnosis=(
                    "The configured client assertion shape was refused, but an "
                    f"alternative was accepted. Record {label} in configuration "
                    "so every later run works first time."
                ),
                remedy=(
                    "Set publishing.<target>.certificate."
                    f"assertion_thumbprint_headers to '{headers}' and "
                    f"certificate.assertion_algorithm to '{algorithm}'.",
                ),
                recommended_config={
                    "certificate": {
                        "assertion_thumbprint_headers": headers,
                        "assertion_algorithm": algorithm,
                    }
                },
            )
            return (
                f"A Graph token was minted, but only after falling back to the "
                f"{label} assertion shape.",
                self._token_evidence(provider, label),
            )

        self.ledger.refute(
            A_CLIENT_ASSERTION,
            "No client assertion shape was accepted by the token endpoint.",
            diagnosis=(
                "Every documented combination of thumbprint header and signature "
                "algorithm was refused, so the problem is the credential or the "
                "app registration rather than the assertion shape."
            ),
            remedy=(
                "Confirm the certificate in the app registration is the one this "
                "PEM belongs to by comparing thumbprints.",
                "Confirm tenant_id and client_id.",
                "Read the per-variant errors under assertion_variants_tried: they "
                "carry the AADSTS code.",
            ),
        )
        raise last_error or PublishError(
            "No client assertion shape was accepted by the token endpoint.",
            details={"variants_tried": len(ordered)},
        )

    def _token_evidence(self, provider: TokenProvider, label: str) -> Dict[str, Any]:
        evidence: Dict[str, Any] = {
            "resource": GRAPH_RESOURCE,
            "assertion_variant": label,
            "credential": provider.describe(),
            "variants_tried": [entry["variant"] for entry in self.variants_tried],
        }
        if self.certificate_sha1:
            evidence["certificate_sha1"] = self.certificate_sha1
        return evidence

    def _read_certificate_thumbprint(self, settings: CertificateSettings) -> None:
        """Record which certificate was loaded. Public data, and the first thing
        to compare against the app registration when AADSTS700027 appears."""
        try:
            credential = replace(self.config, certificate=settings).build_credential()
            self.certificate_sha1 = credential.thumbprint_sha1_hex()
        except PublishError:
            self.certificate_sha1 = ""

    # -- phase 2: SharePoint token ---------------------------------------

    def _phase_sharepoint_token(self) -> None:
        skip_reason = ""
        if not self.uses_certificate:
            skip_reason = (
                "Skipped: credential_type is 'client_secret'. SharePoint REST "
                "rejects app-only tokens issued from a secret before evaluating "
                "any permission, so navigation and the site home page cannot be "
                "reached with this credential. Configure a certificate to test "
                "them."
            )
            for identifier in (
                A_REQUEST_DIGEST,
                A_SAVE_MENU_STATE,
                A_REST_SITE_ROLE,
                A_ROOTFOLDER_MERGE,
            ):
                self.ledger.skip(
                    identifier,
                    "Unreachable with a client secret: every SharePoint REST "
                    "operation needs a certificate-signed client assertion.",
                )

        def runner() -> Tuple[str, Dict[str, Any]]:
            resource = sharepoint_resource(self.config.site_url)
            assert self._provider is not None
            self._provider.token_for(resource)
            return (
                "A separate token was minted for the SharePoint audience.",
                {
                    "resource": resource,
                    "note": (
                        "A Graph token is not accepted by _api endpoints, so the "
                        "two audiences are cached separately."
                    ),
                },
            )

        self._run_phase(
            PHASE_SHAREPOINT_TOKEN,
            runner,
            requires=(PHASE_GRAPH_TOKEN,),
            skip_reason=skip_reason,
        )

    # -- phase 3: site resolution ----------------------------------------

    def _phase_site_resolve(self) -> None:
        def runner() -> Tuple[str, Dict[str, Any]]:
            client = self.pages()
            client.authenticate()
            site_id = client.resolve_site_id()
            return (
                "The site resolved through Graph.",
                {
                    "site_url": self.config.site_url,
                    "site_id": site_id,
                    "note": (
                        "Quote this site id when asking for a per-site grant: "
                        "granting against the site name is the usual cause of a "
                        "grant that appears to be missing."
                    ),
                },
            )

        self._run_phase(PHASE_SITE_RESOLVE, runner, requires=(PHASE_GRAPH_TOKEN,))

    # -- phase 4: page listing -------------------------------------------

    def _phase_page_list(self) -> None:
        def runner() -> Tuple[str, Dict[str, Any]]:
            self._existing_pages = self.pages().list_pages()
            self.ledger.note(
                A_GRAPH_PAGE_WRITE,
                f"Page listing succeeded and returned {len(self._existing_pages)} "
                "page(s), so a later refusal on page content is a permission "
                "problem rather than a credential problem.",
            )
            return (
                f"Read the page collection: {len(self._existing_pages)} page(s).",
                {
                    "page_count": len(self._existing_pages),
                    "page_names": sorted(
                        entry["name"] for entry in self._existing_pages.values()
                    )[:50],
                },
            )

        self._run_phase(PHASE_PAGE_LIST, runner, requires=(PHASE_SITE_RESOLVE,))

    # -- phase 5: the content guard --------------------------------------

    def _phase_site_guard(self) -> None:
        def runner() -> Tuple[str, Dict[str, Any]]:
            prefix = self.config.page_name_prefix.lower()
            governance = sorted(
                entry["name"]
                for key, entry in self._existing_pages.items()
                if prefix and key.startswith(prefix)
            )
            self.leftovers = [
                {
                    "page_name": entry["name"],
                    "page_id": entry["id"],
                    "web_url": entry["web_url"],
                }
                for key, entry in sorted(self._existing_pages.items())
                if key.startswith(SCRATCH_PAGE_PREFIX)
                and key != self.page_name.lower()
            ]

            evidence: Dict[str, Any] = {
                "page_count": len(self._existing_pages),
                "max_existing_pages": self.options.max_existing_pages,
                "page_name_prefix": self.config.page_name_prefix,
                "governance_pages": governance,
                "scratch_page_name": self.page_name,
                "leftover_scratch_pages": self.leftovers,
                "guard_overridden": self.options.allow_populated_site,
            }

            if self.page_name.lower() in self._existing_pages:
                # Cannot happen with a fresh run id, and if it does the run must
                # not adopt a page it did not create.
                raise PublishError(
                    f"A page named '{self.page_name}' already exists on this "
                    "site. The verification run will not adopt a page it did not "
                    "create. Re-run to draw a new identifier.",
                    details={"scratch_page_name": self.page_name},
                )

            blockers: List[str] = []
            if governance:
                blockers.append(
                    f"{len(governance)} page(s) already use the configured "
                    f"page_name_prefix '{self.config.page_name_prefix}', so this "
                    "looks like the live governance site"
                )
            if len(self._existing_pages) > self.options.max_existing_pages:
                blockers.append(
                    f"the site holds {len(self._existing_pages)} pages, more than "
                    f"the {self.options.max_existing_pages} a scratch site "
                    "plausibly has"
                )
            if self.leftovers:
                blockers.append(
                    f"{len(self.leftovers)} scratch page(s) from an earlier "
                    "verification run are still present, which means a previous "
                    "cleanup did not finish"
                )

            if blockers and not self.options.allow_populated_site:
                raise PublishError(
                    "Refusing to write to this site because "
                    + "; and ".join(blockers)
                    + ". Point --site-url at an empty scratch site, or pass "
                    "--allow-populated-site if you are certain. Navigation and "
                    "home-page phases change what every visitor sees.",
                    details={
                        "blockers": blockers,
                        "governance_pages": governance,
                        "leftover_scratch_pages": self.leftovers,
                    },
                )

            if blockers:
                evidence["overridden_blockers"] = blockers
                return (
                    "Guard overridden by --allow-populated-site: "
                    + "; and ".join(blockers)
                    + ".",
                    evidence,
                )
            return ("The site looks like a scratch site.", evidence)

        self._run_phase(PHASE_SITE_GUARD, runner, requires=(PHASE_PAGE_LIST,))

    # -- phases 6-8: page writes -----------------------------------------

    def _phase_page_create(self) -> None:
        def runner() -> Tuple[str, Dict[str, Any]]:
            response = self.pages().create_page(self._scratch_body(revision=1))
            self.page_id = str(response.get("id", ""))
            self.page_web_url = str(response.get("webUrl", ""))
            if not self.page_id:
                raise PublishError(
                    "SharePoint accepted the page but returned no id, so the page "
                    "cannot be published, updated, or deleted by this run. Find "
                    f"'{self.page_name}' in Site Pages and delete it by hand.",
                    details={"scratch_page_name": self.page_name},
                )
            level = str((response.get("publishingState") or {}).get("level", ""))
            return (
                f"Created the scratch page as '{self.page_name}'.",
                {
                    "page_name": self.page_name,
                    "page_id": self.page_id,
                    "web_url": self.page_web_url,
                    "publishing_level": level,
                    "text_web_part_id_accepted": True,
                    "note": (
                        "A created page is a draft. publishing_level 'checkout' is "
                        "the documented value and confirms the draft behaviour."
                    ),
                },
            )

        self._run_phase(
            PHASE_PAGE_CREATE,
            runner,
            writes=True,
            requires=(PHASE_SITE_GUARD,),
        )

    def _phase_page_publish(self) -> None:
        def runner() -> Tuple[str, Dict[str, Any]]:
            self.pages().publish_page(self.page_id, page_name=self.page_name)
            return (
                "Published the scratch page.",
                {
                    "page_id": self.page_id,
                    "web_url": self.page_web_url,
                    "manual_observation": (
                        "Open the page and compare what renders against the "
                        "sanitizer probe list in its body. That settles which "
                        "HTML the text web part keeps, which no API reports."
                    ),
                },
            )

        self._run_phase(
            PHASE_PAGE_PUBLISH,
            runner,
            writes=True,
            requires=(PHASE_PAGE_CREATE,),
        )

    def _phase_page_update(self) -> None:
        def runner() -> Tuple[str, Dict[str, Any]]:
            response = self.pages().update_page(
                self.page_id, self._scratch_body(revision=2)
            )
            level = str((response.get("publishingState") or {}).get("level", ""))
            self.ledger.confirm(
                A_GRAPH_PAGE_WRITE,
                "Create, publish, and a whole-canvas update all succeeded with "
                "the configured Microsoft Graph grant.",
                answer="the configured Graph grant is sufficient for page content",
            )
            return (
                "Replaced the whole canvas of the scratch page.",
                {
                    "page_id": self.page_id,
                    "publishing_level": level,
                    "note": (
                        "Graph does not support partial canvasLayout updates, so "
                        "this sent the complete layout, exactly as a republish "
                        "does."
                    ),
                },
            )

        self._run_phase(
            PHASE_PAGE_UPDATE,
            runner,
            writes=True,
            requires=(PHASE_PAGE_PUBLISH,),
        )

    def _scratch_body(self, *, revision: int) -> Dict[str, Any]:
        """Build the page body through the production payload type.

        Using `SitePagePayload` rather than a hand-rolled dict means the run
        exercises the same `@odata.type`, the same single-text-web-part layout,
        and the same documented web part GUID that a real publish sends. A
        verification that used a different body shape would verify the wrong
        thing.
        """
        payload = SitePagePayload(
            name=self.page_name,
            title=f"{SCRATCH_TITLE} ({self.run_id})",
            kind="tenant-check",
            eyebrow="Tenant verification - safe to delete",
            inner_html=scratch_page_html(self.run_id, revision=revision),
        )
        return payload.to_graph_body(self.config)

    # -- phases 9-12: SharePoint REST ------------------------------------

    def _phase_navigation_read(self) -> None:
        def runner() -> Tuple[str, Dict[str, Any]]:
            nodes = self.rest().read_navigation(self.location)
            self.ledger.note(
                A_REST_SITE_ROLE,
                f"Reading _api/web/navigation/{self.location} succeeded, so the "
                "token type is accepted and the grant covers navigation reads.",
            )
            return (
                f"Read {len(nodes)} node(s) from the {self.location}.",
                {
                    "location": self.location,
                    "node_count": len(nodes),
                    "nodes": [
                        {"title": node["title"], "url": node["url"]} for node in nodes
                    ][:50],
                },
            )

        self._run_phase(
            PHASE_NAV_READ, runner, requires=(PHASE_SHAREPOINT_TOKEN,)
        )

    def _phase_rest_digest(self) -> None:
        def runner() -> Tuple[str, Dict[str, Any]]:
            digest = self.rest().form_digest()
            return (
                "Fetched a form digest from _api/contextinfo.",
                {
                    "digest_available": bool(digest),
                    "note": (
                        "_api/contextinfo is a POST that returns context and "
                        "changes nothing, which is why it runs in read-only mode. "
                        "The digest value is deliberately not recorded."
                    ),
                },
            )

        self._run_phase(
            PHASE_REST_DIGEST, runner, requires=(PHASE_NAV_READ,)
        )

    def _phase_navigation_write(self) -> None:
        def runner() -> Tuple[str, Dict[str, Any]]:
            link = NavigationLink(
                title=scratch_node_title(self.run_id, "node"),
                url=self.config.page_href(self.page_name),
            )
            attempts: List[Dict[str, Any]] = []

            # Attempt one deliberately omits X-RequestDigest. If it succeeds the
            # digest is redundant; if it fails and the retry with the digest
            # succeeds, the digest is required. Either way the answer is settled
            # rather than assumed.
            digest_needed: bool | None = None
            response: Dict[str, Any] = {}
            try:
                response = self.rest().create_navigation_node(
                    self.location, link, with_digest=False
                )
                digest_needed = False
                attempts.append({"digest_sent": False, "accepted": True})
            except PublishError as exc:
                attempts.append(
                    {
                        "digest_sent": False,
                        "accepted": False,
                        "error": dict(redact_value(exc.to_dict())),
                    }
                )
                response = self.rest().create_navigation_node(
                    self.location, link, with_digest=True
                )
                digest_needed = True
                attempts.append({"digest_sent": True, "accepted": True})

            node_id = self._resolve_node_id(response, link)
            if node_id is not None:
                self.created_node_ids.append(node_id)

            self.digest_answer = "required" if digest_needed else "not required"
            self.ledger.confirm(
                A_REQUEST_DIGEST,
                (
                    "A navigation node was created without X-RequestDigest, so "
                    "the header is redundant for bearer-authenticated app-only "
                    "writes on this tenant. Sending it remains harmless."
                )
                if digest_needed is False
                else (
                    "A navigation node was refused without X-RequestDigest and "
                    "accepted with it, so the header is required on this tenant."
                ),
                answer=self.digest_answer,
            )
            self.ledger.confirm(
                A_REST_SITE_ROLE,
                f"Writing to _api/web/navigation/{self.location} succeeded with "
                "the configured SharePoint grant.",
                answer="the configured SharePoint grant authorizes navigation",
            )
            return (
                f"Created one scratch navigation node; the form digest is "
                f"{self.digest_answer}.",
                {
                    "location": self.location,
                    "node_title": link.title,
                    "node_url": link.url,
                    "node_id": node_id,
                    "form_digest": self.digest_answer,
                    "attempts": attempts,
                },
            )

        self._run_phase(
            PHASE_NAV_WRITE,
            runner,
            writes=True,
            requires=(PHASE_NAV_READ, PHASE_PAGE_CREATE),
        )

    def _resolve_node_id(
        self, response: Mapping[str, Any], link: NavigationLink
    ) -> Any:
        """Find the created node's id, falling back to a read.

        Cleanup depends on this more than the report does, so a missing `Id` in
        the create response is worth one extra request rather than an orphaned
        node.
        """
        node_id = response.get("Id", response.get("id"))
        if node_id not in (None, ""):
            return node_id
        try:
            for node in self.rest().read_navigation(self.location):
                if str(node.get("title", "")) == link.title:
                    return node.get("id")
        except PublishError:
            return None
        return None

    def _phase_menu_state(self) -> None:
        skip_reason = ""
        if not self.options.include_menu_state:
            skip_reason = (
                "Skipped by --skip-menu-state. SaveMenuState rewrites the whole "
                "navigation tree, so it is the riskiest chrome operation."
            )
            self.ledger.skip(
                A_SAVE_MENU_STATE,
                "Not tested: the SaveMenuState phase was skipped.",
            )

        def runner() -> Tuple[str, Dict[str, Any]]:
            link = NavigationLink(
                title=scratch_node_title(self.run_id, "menustate"),
                url=self.config.page_href(self.page_name),
            )
            current = self.rest().read_menu_state(self.location)
            # `owned_page_names` is empty on purpose: nothing existing should be
            # marked deleted, so this appends one keyless node and echoes every
            # other node back verbatim.
            body = menu_state_payload(
                current=current, desired=[link], owned_page_names=[]
            )
            self.rest().save_menu_state(body, location=self.location)

            nodes = self.rest().read_navigation(self.location)
            created = next(
                (node for node in nodes if str(node.get("title", "")) == link.title),
                None,
            )
            evidence = {
                "location": self.location,
                "node_title": link.title,
                "node_created": created is not None,
                "node_id": (created or {}).get("id"),
                "nodes_after": len(nodes),
            }

            if created is None:
                self.ledger.refute(
                    A_SAVE_MENU_STATE,
                    "SaveMenuState returned success but the keyless node did not "
                    "appear in a subsequent read of the navigation.",
                    diagnosis=(
                        "SaveMenuState accepted the tree without creating the "
                        "node. It reorders and deletes but does not create on "
                        "this tenant, which is what the pnp/powershell issue "
                        "describes."
                    ),
                    remedy=(
                        "Keep navigation_api at its default 'nodes'.",
                    ),
                    answer="does not create keyless nodes",
                    recommended_config={"navigation_api": NAV_API_NODES},
                )
                return (
                    "SaveMenuState succeeded but created nothing.",
                    evidence,
                )

            self.created_node_ids.append(created.get("id"))
            self.ledger.confirm(
                A_SAVE_MENU_STATE,
                "A keyless node posted through SaveMenuState was present in a "
                "subsequent read of the navigation.",
                answer="creates keyless nodes",
            )
            return (
                "SaveMenuState created a keyless node, verified by read-back.",
                evidence,
            )

        self._run_phase(
            PHASE_NAV_MENU_STATE,
            runner,
            writes=True,
            requires=(PHASE_NAV_READ, PHASE_PAGE_CREATE),
            skip_reason=skip_reason,
        )

    def _phase_home_read(self) -> None:
        def runner() -> Tuple[str, Dict[str, Any]]:
            self.original_welcome_page = self.rest().read_home_page()
            return (
                f"The site home page is '{self.original_welcome_page}'.",
                {
                    "welcome_page": self.original_welcome_page,
                    "note": (
                        "Recorded so cleanup can restore it. The home page will "
                        "not be changed unless this read succeeded."
                    ),
                },
            )

        self._run_phase(
            PHASE_HOME_READ, runner, requires=(PHASE_SHAREPOINT_TOKEN,)
        )

    def _phase_home_set(self) -> None:
        skip_reason = ""
        if not self.options.include_home_page:
            skip_reason = (
                "Skipped by --skip-home-page. Changing the home page changes what "
                "every visitor to the site sees, even briefly."
            )
            self.ledger.skip(
                A_ROOTFOLDER_MERGE,
                "Not tested: the home-page phase was skipped.",
            )
        elif self._passed(PHASE_HOME_READ) and not self.original_welcome_page:
            skip_reason = (
                "Skipped: the site's current home page could not be read, so it "
                "could not be restored afterwards. The home page is never changed "
                "without a recorded value to put back."
            )
            self.ledger.skip(
                A_ROOTFOLDER_MERGE,
                "Not tested: the current home page was unknown, so no reversible "
                "change was possible.",
            )

        def runner() -> Tuple[str, Dict[str, Any]]:
            desired = self.config.welcome_page(self.page_name)
            result = self.rest().set_home_page(desired)
            self.home_page_changed = True
            after = self.rest().read_home_page()
            applied = after.strip().strip("/").lower() == desired.strip().strip("/").lower()

            evidence = {
                "previous": self.original_welcome_page,
                "requested": desired,
                "read_back": after,
                "merge_accepted": bool(result.get("applied", True)),
                "verified": applied,
            }
            if not applied:
                self.ledger.refute(
                    A_ROOTFOLDER_MERGE,
                    "The MERGE was accepted but a read-back shows the home page "
                    "unchanged.",
                    diagnosis=(
                        "POST _api/web/rootfolder with X-HTTP-Method: MERGE "
                        "returned success without changing WelcomePage on this "
                        "site, so the write is not effective here."
                    ),
                    remedy=(
                        "Set set_home_page to false and change the home page by "
                        "hand in site settings.",
                    ),
                    answer="accepted but ineffective",
                    recommended_config={"set_home_page": False},
                )
                return ("The home page did not change.", evidence)

            self.ledger.confirm(
                A_ROOTFOLDER_MERGE,
                "The MERGE was accepted and a read-back shows the new home page.",
                answer="accepted and effective",
            )
            self.ledger.confirm(
                A_REST_SITE_ROLE,
                "_api/web/rootfolder accepted a write with the configured "
                "SharePoint grant.",
            )
            return (
                f"Set the home page to '{desired}', verified by read-back.",
                evidence,
            )

        self._run_phase(
            PHASE_HOME_SET,
            runner,
            writes=True,
            requires=(PHASE_HOME_READ, PHASE_PAGE_PUBLISH),
            skip_reason=skip_reason,
        )

    # -- cleanup ---------------------------------------------------------

    def _phase_cleanup(self) -> None:
        """Undo everything this run created, loudest failure last.

        Ordering is not cosmetic: the home page is restored before the page it
        points at is deleted, because a site whose home page is a deleted page
        is broken for every reader.
        """
        writes = bool(
            self.home_page_changed or self.created_node_ids or self.page_id
        )
        if not writes:
            self._record(
                PHASE_CLEANUP,
                STATUS_PASSED,
                False,
                detail="Nothing to clean up: this run created nothing.",
                evidence={"created_anything": False},
            )
            return

        if self.options.keep_scratch_page:
            self._keep_everything()
            return

        # Every step is attempted even after one fails, so a single failure does
        # not strand the rest. `_cleanup_step` records what survived, and that
        # list, not a failure count, decides the verdict below.
        steps: List[Dict[str, Any]] = []

        if self.home_page_changed:
            step = self._cleanup_step(
                "restore-home-page",
                lambda: self.rest().set_home_page(self.original_welcome_page),
                identity={
                    "what": "site home page",
                    "restore_to": self.original_welcome_page,
                    "how": (
                        "Site settings, or POST _api/web/rootfolder with "
                        "X-HTTP-Method: MERGE and WelcomePage set to this value."
                    ),
                },
            )
            steps.append(step)

        for node_id in list(self.created_node_ids):
            if node_id in (None, ""):
                continue
            step = self._cleanup_step(
                f"delete-navigation-node-{node_id}",
                lambda node_id=node_id: self.rest().delete_navigation_node(
                    self.location, node_id
                ),
                identity={
                    "what": "navigation node",
                    "location": self.location,
                    "node_id": node_id,
                    "title_prefix": SCRATCH_NODE_TITLE_PREFIX,
                    "how": (
                        "Site settings, Navigation, or Edit on the quick launch, "
                        "and remove the link whose title starts with "
                        f"'{SCRATCH_NODE_TITLE_PREFIX}'."
                    ),
                },
            )
            steps.append(step)

        # Titles rather than ids as a second pass: a node created through
        # SaveMenuState may have no id this run ever saw.
        steps.extend(self._sweep_orphan_nodes())

        if self.page_id:
            step = self._cleanup_step(
                "delete-scratch-page",
                lambda: self.pages().delete_page(
                    self.page_id, page_name=self.page_name
                ),
                identity={
                    "what": "scratch site page",
                    "page_name": self.page_name,
                    "page_id": self.page_id,
                    "web_url": self.page_web_url,
                    "how": (
                        "Site contents, Site Pages, select the page and delete it."
                    ),
                },
            )
            steps.append(step)

        evidence = {
            "created_anything": True,
            "steps": steps,
            "manual_cleanup_required": bool(self.manual_cleanup),
            "manual_cleanup": self.manual_cleanup,
        }
        if self.manual_cleanup:
            self._record(
                PHASE_CLEANUP,
                STATUS_FAILED,
                True,
                detail=(
                    "CLEANUP INCOMPLETE. "
                    f"{len(self.manual_cleanup)} item(s) must be removed by hand; "
                    "each is listed with its exact identity under "
                    "manual_cleanup."
                ),
                evidence=evidence,
            )
            return
        self._record(
            PHASE_CLEANUP,
            STATUS_PASSED,
            True,
            detail=f"Removed everything this run created ({len(steps)} step(s)).",
            evidence=evidence,
        )

    def _cleanup_step(
        self,
        name: str,
        action: Callable[[], Any],
        *,
        identity: Mapping[str, Any],
    ) -> Dict[str, Any]:
        try:
            action()
        except Exception as exc:
            message = (
                exc.message
                if isinstance(exc, PublishError)
                else f"{type(exc).__name__}: {exc}"
            )
            entry = dict(redact_value({**identity, "reason": message}))
            self.manual_cleanup.append(entry)
            self.errors.append(
                {
                    "code": "cleanup_failed",
                    "message": redact_text(message),
                    "details": entry,
                    "phase": PHASE_CLEANUP,
                }
            )
            return {"step": name, "ok": False, "reason": redact_text(message)}
        return {"step": name, "ok": True}

    def _sweep_orphan_nodes(self) -> List[Dict[str, Any]]:
        """Delete any node this run left behind that was not tracked by id."""
        if not self.options.write_enabled or self._rest is None:
            return []
        title_prefix = scratch_node_title(self.run_id, "").strip()
        page_segment = self.page_name.lower()
        try:
            nodes = self.rest().read_navigation(self.location)
        except PublishError:
            return []

        steps: List[Dict[str, Any]] = []
        for node in nodes:
            node_id = node.get("id")
            if node_id in self.created_node_ids or node_id in (None, ""):
                continue
            title = str(node.get("title", ""))
            url = str(node.get("url", ""))
            if not (
                title.startswith(title_prefix)
                or last_url_segment(url) == page_segment
            ):
                continue
            steps.append(
                self._cleanup_step(
                    f"delete-orphan-navigation-node-{node_id}",
                    lambda node_id=node_id: self.rest().delete_navigation_node(
                        self.location, node_id
                    ),
                    identity={
                        "what": "navigation node",
                        "location": self.location,
                        "node_id": node_id,
                        "title": title,
                        "how": (
                            "Site settings, Navigation, and remove the link with "
                            "this title."
                        ),
                    },
                )
            )
        return steps

    def _keep_everything(self) -> None:
        """--keep-scratch-page: refuse to clean up, and say so loudly."""
        if self.home_page_changed:
            self.manual_cleanup.append(
                {
                    "what": "site home page",
                    "restore_to": self.original_welcome_page,
                    "reason": "cleanup skipped by --keep-scratch-page",
                }
            )
        for node_id in self.created_node_ids:
            self.manual_cleanup.append(
                {
                    "what": "navigation node",
                    "location": self.location,
                    "node_id": node_id,
                    "reason": "cleanup skipped by --keep-scratch-page",
                }
            )
        if self.page_id:
            self.manual_cleanup.append(
                {
                    "what": "scratch site page",
                    "page_name": self.page_name,
                    "page_id": self.page_id,
                    "web_url": self.page_web_url,
                    "reason": "cleanup skipped by --keep-scratch-page",
                }
            )
        self._record(
            PHASE_CLEANUP,
            STATUS_FAILED,
            True,
            detail=(
                "CLEANUP SKIPPED by --keep-scratch-page. Everything this run "
                "created is still on the site and must be removed by hand."
            ),
            evidence={
                "created_anything": True,
                "manual_cleanup_required": True,
                "manual_cleanup": self.manual_cleanup,
            },
        )

    # -- report ----------------------------------------------------------

    def _settle_unreached(self) -> None:
        """Explain, per assumption, why an unreached one was unreached."""
        read_only = not self.options.write_enabled
        reasons = {
            A_REQUEST_DIGEST: (
                "Only a write settles this, and no write phase ran."
            ),
            A_SAVE_MENU_STATE: (
                "Only a write settles this, and no write phase ran."
            ),
            A_ROOTFOLDER_MERGE: (
                "Only a write settles this, and no write phase ran."
            ),
            A_GRAPH_PAGE_WRITE: (
                "Page listing is a read and does not exercise page content; only "
                "a create or an update settles this."
            ),
            A_REST_SITE_ROLE: (
                "Navigation reads may have succeeded, but the write half of this "
                "assumption needs a write phase."
            ),
        }
        for identifier, reason in reasons.items():
            if self.ledger.status(identifier) != STATUS_NOT_REACHED:
                continue
            if read_only:
                self.ledger.note(
                    identifier,
                    f"{reason} Re-run with --write against a scratch site.",
                )
            else:
                self.ledger.note(
                    identifier,
                    "The phase that would have settled this did not run; see the "
                    "phase list for which dependency failed.",
                )

    def _report(self) -> Dict[str, Any]:
        phases = [
            self.phases[name].to_dict() for name in PHASE_ORDER if name in self.phases
        ]
        phase_counts = {
            STATUS_PASSED: 0,
            STATUS_FAILED: 0,
            STATUS_SKIPPED: 0,
            STATUS_NOT_REACHED: 0,
        }
        for record in phases:
            phase_counts[record["status"]] += 1

        assumptions = self.ledger.to_list()
        assumption_counts = self.ledger.counts()
        manual_cleanup_required = bool(self.manual_cleanup)
        refuted = assumption_counts[STATUS_REFUTED]

        ok = (
            phase_counts[STATUS_FAILED] == 0
            and not manual_cleanup_required
            and refuted == 0
        )
        if manual_cleanup_required:
            exit_code = 2
        elif not ok:
            exit_code = 1
        else:
            exit_code = 0

        recommended: Dict[str, Any] = {}
        for record in assumptions:
            if record["recommended_config"]:
                recommended[record["id"]] = record["recommended_config"]

        actions = [
            {
                "kind": f"phase:{record['phase']}",
                "name": record["phase"],
                "detail": record["detail"],
                "ok": record["status"] == STATUS_PASSED,
            }
            for record in phases
        ]

        report: Dict[str, Any] = {
            "ok": ok,
            "target_name": self.target_name,
            "mode": MODE_VERIFY,
            "dry_run": not self.options.write_enabled,
            "run_id": self.run_id,
            "site_url": self.config.site_url,
            "options": self.options.to_dict(),
            "credential": self._credential_descriptor(),
            "unvalidated_tool_notice": (
                "This tool has never itself been run against a Microsoft "
                "endpoint. It is correct by inspection and covered by "
                "mocked-transport tests. Treat a surprising result as possibly "
                "the tool's fault and read the phase evidence before acting."
            ),
            "phases": phases,
            "assumptions": assumptions,
            "recommended_config": recommended,
            "scratch": {
                "page_name": self.page_name,
                "page_id": self.page_id,
                "web_url": self.page_web_url,
                "navigation_node_ids": [
                    node for node in self.created_node_ids if node not in (None, "")
                ],
                "home_page_changed": self.home_page_changed,
                "original_home_page": self.original_welcome_page,
                "leftover_scratch_pages": self.leftovers,
                "manual_cleanup_required": manual_cleanup_required,
                "manual_cleanup": self.manual_cleanup,
            },
            "assertion_variants_tried": self.variants_tried,
            "certificate_sha1": self.certificate_sha1,
            "form_digest": self.digest_answer,
            "http_calls": self.transport.calls,
            "http_calls_dropped": self.transport.dropped_calls,
            "summary": {
                "phases": len(phases),
                "phases_passed": phase_counts[STATUS_PASSED],
                "phases_failed": phase_counts[STATUS_FAILED],
                "phases_skipped": phase_counts[STATUS_SKIPPED],
                "phases_not_reached": phase_counts[STATUS_NOT_REACHED],
                "assumptions_confirmed": assumption_counts[STATUS_CONFIRMED],
                "assumptions_refuted": refuted,
                "assumptions_inconclusive": assumption_counts[STATUS_INCONCLUSIVE],
                "assumptions_skipped": assumption_counts[STATUS_SKIPPED],
                "assumptions_not_reached": assumption_counts[STATUS_NOT_REACHED],
            },
            "action_count": len(actions),
            "actions": actions,
            "errors": self.errors,
            "exit_code": exit_code,
        }
        return report

    def _credential_descriptor(self) -> Dict[str, Any]:
        try:
            return dict(redact_value(self.config.build_credential().describe()))
        except PublishError as exc:
            return {
                "credential_type": self.config.credential_type,
                "error": redact_text(exc.message),
            }


# -- entry point ----------------------------------------------------------


def verify_tenant(
    *,
    target_config: Mapping[str, Any],
    http_client: Any,
    options: VerifyOptions | None = None,
    site_url_override: str = "",
    run_id: str = "",
    target_name: str = "sharepoint_site",
) -> Dict[str, Any]:
    """Verify a live SharePoint site against the six unverified assumptions.

    `navigation_mode` and `set_home_page` are deliberately *not* honoured as
    gates here. The point of the run is to discover whether the REST surface
    works, so a configuration that has settled for in-page navigation is still
    told whether it could have the chrome.
    """
    config = SharePointSiteConfig.from_mapping(target_config)
    if site_url_override:
        # Marked the same way a redirected publish is, so the report says which
        # site was actually probed and cannot be read as a verdict on production.
        config = replace(
            config,
            site_url=site_url_override.strip(),
            environment=ENVIRONMENT_NON_PRODUCTION,
            overridden_fields=("site_url",),
        )

    missing = [
        name
        for name in ("tenant_id", "client_id", "site_url")
        if not getattr(config, name)
    ]
    if missing:
        raise PublishConfigError(
            "Tenant verification needs a tenant, a client, and a site to talk to.",
            details={
                "missing_fields": missing,
                "section": f"publishing.{target_name}",
                "hint": (
                    "Pass --site-url to point a configured app registration at a "
                    "scratch site without editing the config."
                ),
            },
        )
    if config.credential_type != CREDENTIAL_CERTIFICATE and not config.credential_env_var:
        raise PublishConfigError(
            "A client-secret credential needs credential_env_var to name the "
            "environment variable holding the secret.",
            details={
                "missing_fields": ["credential_env_var"],
                "section": f"publishing.{target_name}",
            },
        )
    if http_client is None:
        raise PublishError(
            "Tenant verification needs an HTTP transport. The CLI injects one; a "
            "caller using this function directly must pass http_client.",
            details={"target": target_name},
        )

    return TenantVerifier(
        config=config,
        http_client=http_client,
        options=options,
        run_id=run_id,
        target_name=target_name,
    ).run()


__all__ = [
    "ASSUMPTIONS",
    "ASSERTION_VARIANTS",
    "A_CLIENT_ASSERTION",
    "A_GRAPH_PAGE_WRITE",
    "A_REQUEST_DIGEST",
    "A_REST_SITE_ROLE",
    "A_ROOTFOLDER_MERGE",
    "A_SAVE_MENU_STATE",
    "DEFAULT_MAX_EXISTING_PAGES",
    "ERROR_SIGNATURES",
    "MODE_VERIFY",
    "PHASE_ORDER",
    "SCRATCH_NODE_TITLE_PREFIX",
    "SCRATCH_PAGE_PREFIX",
    "STATUS_CONFIRMED",
    "STATUS_FAILED",
    "STATUS_INCONCLUSIVE",
    "STATUS_NOT_REACHED",
    "STATUS_PASSED",
    "STATUS_REFUTED",
    "STATUS_SKIPPED",
    "AssumptionLedger",
    "DiagnosticTransport",
    "ErrorSignature",
    "Signal",
    "TenantVerifier",
    "VerifyOptions",
    "build_signal",
    "diagnose",
    "header_summary",
    "redact_text",
    "redact_value",
    "scratch_page_name",
    "verify_tenant",
]
