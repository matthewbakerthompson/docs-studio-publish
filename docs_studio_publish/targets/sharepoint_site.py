"""Publish the governance site to SharePoint as real modern pages.

Why this is a separate target from `site`
----------------------------------------
`site` renders a self-contained HTML site to disk. It is still useful: offline
preview, review on a branch with no tenant, and an archival copy that needs no
network. It also stays byte-comparable across builds, which the approval gate
depends on.

This target publishes the same governance content as SharePoint site pages via
Microsoft Graph. Nothing about the two overlaps at the presentation layer, so
folding them together would mean one class with two mutually exclusive renderers
and two mutually exclusive validation paths. They share what is actually shared:
the model shaping and the slug vocabulary, imported from `site`, so a standard
has the same identity in both.

What SharePoint permits, and what it does not
--------------------------------------------
Page content lives in a text web part, whose HTML is sanitized server-side.
Microsoft publishes no allowlist, so the markup here is deliberately
conservative: block and inline elements only, tables, anchors. No stylesheet
exists to attach, so no classes and no inline styles are emitted, and body
headings start at `<h2>` because the page title area supplies the heading.

Site chrome navigation (quick launch, top nav) is not in Graph at all, and the
SharePoint REST equivalent rejects client-secret app-only tokens outright. So
navigation is always carried inside page content as plain anchors: reading a
standard must not depend on anything a tenant policy can remove.

With `credential_type: "certificate"` the chrome navigation and the site home
page can additionally be set through SharePoint REST. That is strictly additive.
`navigation_mode: "site_chrome"` renders the same in-page anchors as
`in_page` and then also writes the chrome, so turning it on does not change a
single page byte and cannot move the approval digest.

Lifecycle status, and why this target withholds where `site` does not
---------------------------------------------------------------------
This is the reader-facing destination. Someone who finds a page here found it
because they went looking for the rules, and they will act on what it says.

So deferred and retired content is not published at all. A deferred standard was
considered and not adopted, and a retired one is no longer in force; publishing
either to the place people go for requirements creates a requirement nobody
agreed to. Drafts and proposals *are* published, because review has to happen
somewhere readers can comment, but every page states its status in the first
line of its body, above the requirements, where it cannot be scrolled past.

`site` renders everything instead, including deferred and retired. It is an
offline archival export rather than a destination readers are sent to, and a
record that omits what was withheld is a worse record than one that labels it.
Both are honest; they answer different questions.

Withholding a page does not delete one that is already published. `plan` reports
the pages it would leave in place, because silently orphaning a page readers have
bookmarked is worse than saying so.

See `docs/sharepoint_site_publishing_research.md` for citations and for the
list of behaviours that could not be verified without a live tenant.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Mapping, Sequence, Tuple
from urllib.parse import urlparse

from ..config import PublishConfig, unrecognized_keys
from ..credentials import (
    CERTIFICATE_EXPIRY_WARNING_DAYS,
    CREDENTIAL_CERTIFICATE,
    CREDENTIAL_SECRET,
    CREDENTIAL_TYPES,
    EXPIRY_ACTIONABLE,
    THUMBPRINT_HEADERS_BOTH,
    CertificateSettings,
    TokenProvider,
    build_credential,
)
from ..errors import PublishConfigError, PublishError
from ..evidence import build_evidence, write_evidence
from ..lifecycle import (
    CANONICAL_STATUSES,
    STATUS_DEFERRED,
    STATUS_DEPRECATED,
    STATUS_RETIRED,
    is_adopted,
    status_of,
)
from ..model import load_model
from ..sharepoint_pages import (
    FALLBACK_APPLICATION_PERMISSION,
    PREFERRED_SITE_ROLE,
    REQUIRED_APPLICATION_PERMISSION,
    SharePointPagesClient,
    page_summary,
)
from ..sharepoint_rest import (
    NAV_API_NODES,
    NAV_APIS,
    NAV_LOCATIONS,
    NAV_QUICK_LAUNCH,
    NavigationLink,
    SharePointRestClient,
)
from ..targeting import ENVIRONMENT_PRODUCTION, ENVIRONMENTS
from .base import (
    MODE_DRY_RUN,
    MODE_PUBLISH,
    PublishContext,
    PublishTarget,
    TargetAction,
    target_result,
)
from .site import _clean, _esc, _id_list, _severity_rank, _slug

TARGET_NAME = "sharepoint_site"

ACTION_PAGE_CREATE = "page-create"
ACTION_PAGE_UPDATE = "page-update"
ACTION_PAGE_UNRESOLVED = "page"
ACTION_NAVIGATION = "site-navigation"
ACTION_HOME_PAGE = "site-home-page"

# The text web part GUID that appears in Microsoft's own create example. Third
# parties report arbitrary GUIDs also working; the documented value is used
# because it is the only one with a first-party source.
TEXT_WEB_PART_ID = "6f9230af-2a98-4952-b205-9ede4f9ef548"

# `microsoftReserved` and `unknownFutureValue` are not usable on create.
PAGE_LAYOUTS = ("article", "home")

NAVIGATION_IN_PAGE = "in_page"
NAVIGATION_NONE = "none"
NAVIGATION_SITE_CHROME = "site_chrome"
NAVIGATION_MODES = (NAVIGATION_IN_PAGE, NAVIGATION_NONE, NAVIGATION_SITE_CHROME)

# SharePoint rejects these in a file name, so they cannot appear in a prefix.
_PREFIX_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")

_STEM_LANDING = "index"
_STEM_PRINCIPLES = "principles"
_STEM_STANDARDS = "standards"
_STEM_PATTERNS = "patterns"

# Not published to readers by default. Both are decisions that content is not a
# requirement, so putting it where people go to find requirements would undo the
# decision. Configurable, and a tenant that wants a retired archive can publish
# one by emptying this list.
DEFAULT_WITHHELD_STATUSES: Tuple[str, ...] = (STATUS_DEFERRED, STATUS_RETIRED)

# What a reader is told, in the first line of the page body. Phrased as an
# instruction rather than a label, because "Draft" alone has not stopped anyone
# from treating a document as binding.
_STATUS_NOTICE: Dict[str, str] = {
    "Proposed": (
        "This standard is proposed and has not been adopted. It is published for "
        "review and is not in force. Do not treat it as a requirement."
    ),
    "Draft": (
        "This is a draft. It is incomplete, has not been adopted, and is not in "
        "force. Do not treat it as a requirement."
    ),
    STATUS_DEFERRED: (
        "This content has been deferred: considered and deliberately not adopted "
        "at this time. It is not in force."
    ),
    STATUS_DEPRECATED: (
        "This content is deprecated. It is still in force, and what already complies "
        "is still assessed against it, but it is being phased out: do not adopt it for "
        "new work, and plan to move off it before it is retired."
    ),
    STATUS_RETIRED: (
        "This content is retired. It was in force and no longer is."
    ),
}


# -- configuration -------------------------------------------------------

# Every key this section understands. Anything else is reported as
# unrecognized in the target descriptor and therefore in publish evidence, so a
# key can never sit in the config file looking meaningful while doing nothing.
SHAREPOINT_SITE_KNOWN_KEYS: Tuple[str, ...] = (
    "tenant_id",
    "client_id",
    "site_url",
    "credential_type",
    "credential_env_var",
    "certificate",
    "site_title",
    "classification_label",
    "page_name_prefix",
    "page_url_base",
    "page_layout",
    "publish_pages",
    "show_comments",
    "show_recommended_pages",
    "navigation_mode",
    "navigation_location",
    "navigation_api",
    "set_home_page",
    "withheld_statuses",
    "user_agent",
    "max_retries",
    "retry_delay_seconds",
    "environment",
    "allow_target_override",
    "override_allowed_site_prefixes",
    "overridden_fields",
    # Optional per-target lifecycle policy. Absent from the shipped config, which
    # sets one `governance` section at the top level for every target to share.
    "governance",
)

CERTIFICATE_KNOWN_KEYS: Tuple[str, ...] = (
    "private_key_path",
    "private_key_env_var",
    "certificate_path",
    "thumbprint",
    "passphrase_env_var",
    "assertion_algorithm",
    "assertion_thumbprint_headers",
    "expiry_warning_days",
)


@dataclass(frozen=True)
class SharePointSiteConfig:
    """The `publishing.sharepoint_site` section, validated.

    Kept separate from `PublishConfig` because that type is the document-library
    contract and is consumed by existing automation. `to_publish_config`
    converts across so authentication has one implementation.
    """

    tenant_id: str = ""
    client_id: str = ""
    site_url: str = ""
    credential_type: str = CREDENTIAL_SECRET
    credential_env_var: str = "SHAREPOINT_CLIENT_SECRET"
    certificate: CertificateSettings = CertificateSettings()
    site_title: str = "Architecture Governance"
    classification_label: str = "Internal"
    page_name_prefix: str = "gov-"
    page_url_base: str = ""
    page_layout: str = "article"
    publish_pages: bool = True
    show_comments: bool = False
    show_recommended_pages: bool = False
    navigation_mode: str = NAVIGATION_IN_PAGE
    navigation_location: str = NAV_QUICK_LAUNCH
    navigation_api: str = NAV_API_NODES
    set_home_page: bool = False
    user_agent: str = ""
    max_retries: int = 3
    retry_delay_seconds: float = 2.0
    withheld_statuses: Tuple[str, ...] = DEFAULT_WITHHELD_STATUSES
    # Whether this section is the governed production destination, stated rather
    # than inferred. `overridden_fields` is written by the CLI's target resolver,
    # never authored, and is what makes a redirected run self-describing.
    environment: str = ENVIRONMENT_PRODUCTION
    overridden_fields: Tuple[str, ...] = ()
    unrecognized_keys: Tuple[str, ...] = ()

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any]) -> "SharePointSiteConfig":
        invalid: List[str] = []
        values: Dict[str, Any] = {}

        for name, default in (
            ("tenant_id", ""),
            ("client_id", ""),
            ("site_url", ""),
            ("credential_type", CREDENTIAL_SECRET),
            ("credential_env_var", "SHAREPOINT_CLIENT_SECRET"),
            ("site_title", "Architecture Governance"),
            ("classification_label", "Internal"),
            ("page_name_prefix", "gov-"),
            ("page_url_base", ""),
            ("page_layout", "article"),
            ("navigation_mode", NAVIGATION_IN_PAGE),
            ("navigation_location", NAV_QUICK_LAUNCH),
            ("navigation_api", NAV_API_NODES),
            ("user_agent", ""),
        ):
            raw = data.get(name, default)
            if raw is None:
                raw = default
            if not isinstance(raw, str):
                invalid.append(name)
                raw = default
            values[name] = raw.strip()

        for name, default in (
            ("publish_pages", True),
            ("show_comments", False),
            ("show_recommended_pages", False),
            ("set_home_page", False),
        ):
            raw = data.get(name, default)
            if raw is None:
                raw = default
            if not isinstance(raw, bool):
                invalid.append(name)
                raw = default
            values[name] = raw

        values["max_retries"] = _positive_int(data, "max_retries", 3, invalid)
        values["retry_delay_seconds"] = _non_negative_float(
            data, "retry_delay_seconds", 2.0, invalid
        )
        values["certificate"] = _certificate_settings(data.get("certificate"), invalid)
        values["withheld_statuses"] = _withheld_statuses(
            data.get("withheld_statuses"), invalid
        )

        environment = data.get("environment") or ENVIRONMENT_PRODUCTION
        if not isinstance(environment, str) or environment.strip() not in ENVIRONMENTS:
            invalid.append("environment")
            environment = ENVIRONMENT_PRODUCTION
        values["environment"] = environment.strip()
        values["overridden_fields"] = tuple(data.get("overridden_fields") or ())
        values["unrecognized_keys"] = tuple(
            unrecognized_keys(dict(data), SHAREPOINT_SITE_KNOWN_KEYS)
        )

        prefix = values["page_name_prefix"]
        if prefix and not _PREFIX_RE.match(prefix):
            invalid.append("page_name_prefix")
            values["page_name_prefix"] = "gov-"

        if values["page_layout"] not in PAGE_LAYOUTS:
            invalid.append("page_layout")
            values["page_layout"] = "article"

        if values["navigation_mode"] not in NAVIGATION_MODES:
            invalid.append("navigation_mode")
            values["navigation_mode"] = NAVIGATION_IN_PAGE

        if values["navigation_location"] not in NAV_LOCATIONS:
            invalid.append("navigation_location")
            values["navigation_location"] = NAV_QUICK_LAUNCH

        if values["navigation_api"] not in NAV_APIS:
            invalid.append("navigation_api")
            values["navigation_api"] = NAV_API_NODES

        if values["credential_type"] not in CREDENTIAL_TYPES:
            invalid.append("credential_type")
            values["credential_type"] = CREDENTIAL_SECRET

        if invalid:
            raise PublishConfigError(
                "SharePoint site publish configuration contains invalid values.",
                details={
                    "invalid_fields": sorted(set(invalid)),
                    "section": f"publishing.{TARGET_NAME}",
                    "allowed": {
                        "page_layout": list(PAGE_LAYOUTS),
                        "navigation_mode": list(NAVIGATION_MODES),
                        "navigation_location": list(NAV_LOCATIONS),
                        "navigation_api": list(NAV_APIS),
                        "credential_type": list(CREDENTIAL_TYPES),
                        "page_name_prefix": "letters, digits, dot, dash, underscore",
                        "withheld_statuses": list(CANONICAL_STATUSES),
                    },
                },
            )

        return cls(**values)

    def validate_for_publish(self) -> None:
        missing = [
            name for name in self._required_fields() if not getattr(self, name)
        ]
        if missing:
            raise PublishConfigError(
                "SharePoint site publish configuration is incomplete. Direct page "
                "publishing needs an Entra ID application with the Microsoft Graph "
                f"application permission '{REQUIRED_APPLICATION_PERMISSION}' and a "
                f"site-scoped '{PREFERRED_SITE_ROLE}' grant, or the tenant-wide "
                f"'{FALLBACK_APPLICATION_PERMISSION}'.",
                details={
                    "missing_fields": missing,
                    "section": f"publishing.{TARGET_NAME}",
                    "required_permission": REQUIRED_APPLICATION_PERMISSION,
                    "required_site_role": PREFERRED_SITE_ROLE,
                    "fallback_permission": FALLBACK_APPLICATION_PERMISSION,
                },
            )

        self.validate_capabilities()
        if self.uses_certificate:
            # Shape only: this reports a missing path or a bad algorithm name
            # without opening the key file, so validation never holds key bytes.
            self.build_credential().validate()

    def validate_capabilities(self) -> None:
        """Reject a configuration whose credential cannot do what it asks for.

        Checked on dry run as well as on publish, and without needing any
        credential to be present, because discovering at publish time that the
        chrome cannot be written is discovering it too late.
        """
        if not self.uses_certificate and self.needs_rest:
            raise PublishConfigError(
                self._rest_requires_certificate_message(),
                details={
                    "section": f"publishing.{TARGET_NAME}",
                    "credential_type": self.credential_type,
                    "navigation_mode": self.navigation_mode,
                    "set_home_page": self.set_home_page,
                    "blocking_capability": (
                        "certificate-based app-only auth for SharePoint REST"
                    ),
                    "remedy": [
                        "set credential_type to 'certificate' and configure the "
                        "certificate section",
                        f"or set navigation_mode to '{NAVIGATION_IN_PAGE}' and "
                        "set_home_page to false",
                    ],
                },
            )

    def _rest_requires_certificate_message(self) -> str:
        wanted = []
        if self.navigation_mode == NAVIGATION_SITE_CHROME:
            wanted.append(f"navigation_mode '{NAVIGATION_SITE_CHROME}'")
        if self.set_home_page:
            wanted.append("set_home_page")
        return (
            f"{' and '.join(wanted)} cannot be honoured with credential_type "
            f"'{CREDENTIAL_SECRET}'. Site navigation and the site home page have no "
            "Microsoft Graph equivalent, so they go through the SharePoint REST API, "
            "which refuses app-only tokens issued from a client secret: Entra stamps "
            "those tokens appidacr=1 and SharePoint accepts only appidacr=2, the "
            "value a certificate-signed client assertion produces. This is rejected "
            "rather than silently downgraded because a publish that quietly skipped "
            "the chrome would look successful while leaving readers without "
            "navigation. Either set credential_type to 'certificate' and configure "
            f"the certificate section, or set navigation_mode to "
            f"'{NAVIGATION_IN_PAGE}' and set_home_page to false: pages already carry "
            "their own anchor navigation, so readers are never stranded."
        )

    def _required_fields(self) -> Tuple[str, ...]:
        if self.uses_certificate:
            return ("tenant_id", "client_id", "site_url")
        return ("tenant_id", "client_id", "site_url", "credential_env_var")

    @property
    def uses_certificate(self) -> bool:
        return self.credential_type == CREDENTIAL_CERTIFICATE

    @property
    def needs_rest(self) -> bool:
        """Whether this configuration asks for anything outside Graph."""
        return self.navigation_mode == NAVIGATION_SITE_CHROME or self.set_home_page

    @property
    def credentials_complete(self) -> bool:
        return all(getattr(self, name) for name in self._required_fields())

    def build_credential(self) -> Any:
        return build_credential(
            credential_type=self.credential_type,
            credential_env_var=self.credential_env_var,
            certificate=self.certificate,
        )

    def build_token_provider(self, http_client: Any) -> TokenProvider:
        return TokenProvider(
            tenant_id=self.tenant_id,
            client_id=self.client_id,
            credential=self.build_credential(),
            http_client=http_client,
        )

    def navigation_links(self, page_names: Mapping[str, str]) -> List[NavigationLink]:
        """The chrome links, in reading order rather than alphabetical order."""
        return [
            NavigationLink(title=label, url=self.page_href(page_names[stem]))
            for label, stem in (
                ("Overview", _STEM_LANDING),
                ("Principles", _STEM_PRINCIPLES),
                ("Standards", _STEM_STANDARDS),
                ("Patterns", _STEM_PATTERNS),
            )
            if stem in page_names
        ]

    def page_href(self, page_name: str) -> str:
        base = self.link_base
        return f"{base}/{page_name}" if base else page_name

    def welcome_page(self, landing_page_name: str) -> str:
        """The home page value, relative to the web root as SharePoint expects."""
        return f"SitePages/{landing_page_name}"

    @property
    def link_base(self) -> str:
        """Server-relative folder that generated pages link to each other through.

        Derived from `site_url` unless overridden. When neither is set the links
        become bare page names, which still resolve between pages in the same
        `SitePages` folder but are recorded in the summary so a reviewer knows
        the rendered links were not absolute.
        """
        if self.page_url_base:
            return "/" + self.page_url_base.strip("/")
        if self.site_url:
            path = urlparse(self.site_url).path.rstrip("/")
            if path:
                return f"{path}/SitePages"
        return ""

    def to_publish_config(self) -> PublishConfig:
        return PublishConfig(
            tenant_id=self.tenant_id,
            client_id=self.client_id,
            site_url=self.site_url,
            document_library="Site Pages",
            credential_env_var=self.credential_env_var,
            max_retries=self.max_retries,
            retry_delay_seconds=self.retry_delay_seconds,
        )

    def target_descriptor(self) -> Dict[str, Any]:
        """The target summary that reaches CLI output and publish evidence.

        `credential` comes from the credential's own `describe`, which reports
        the source of the key and never reads it, so no key material or
        passphrase can reach a plan, an evidence file, or a build log.
        """
        descriptor: Dict[str, Any] = {
            "site_url": self.site_url,
            "page_name_prefix": self.page_name_prefix,
            "page_layout": self.page_layout,
            "navigation_mode": self.navigation_mode,
            "publish_pages": self.publish_pages,
            "set_home_page": self.set_home_page,
            # So a build log answers "where did this go" on its own, and a
            # redirected run's evidence cannot be read as the production record.
            "environment": self.environment,
            "overridden_fields": list(self.overridden_fields),
        }
        if self.unrecognized_keys:
            descriptor["unrecognized_config_keys"] = list(self.unrecognized_keys)
        if self.navigation_mode == NAVIGATION_SITE_CHROME:
            descriptor["navigation_location"] = self.navigation_location
            descriptor["navigation_api"] = self.navigation_api
        try:
            credential = self.build_credential()
            descriptor["credential"] = credential.describe()
            # Separate from `describe()`, which is contractually forbidden from
            # opening the key file. Expiry is the one public fact that can only
            # be had by reading the certificate, so it travels beside the
            # description rather than inside it.
            descriptor["credential_expiry"] = credential.expiry_status()
        except PublishError as exc:
            descriptor["credential"] = {
                "credential_type": self.credential_type,
                "error": exc.message,
            }
        return descriptor



def credential_warnings(descriptor: Mapping[str, Any]) -> List[Dict[str, Any]]:
    """Credential problems a human has to act on before they cause an outage.

    Derived from the descriptor the target already built, so the certificate is
    read once per run rather than once per consumer. Returned rather than
    printed: the CLI decides how loud to be, the result carries it for a
    pipeline to test, and it lands in evidence either way.
    """
    status = descriptor.get("credential_expiry") or {}
    if status.get("state") in EXPIRY_ACTIONABLE:
        return [{"kind": "credential_expiry", **status}]
    return []


def _certificate_settings(
    raw: Any, invalid: List[str]
) -> CertificateSettings:
    """Parse the `certificate` sub-section.

    Only paths, environment variable names, and the public thumbprint are read
    here. There is deliberately no config key that could hold key material
    inline: a PEM pasted into the config file would land in git.
    """
    if raw is None:
        return CertificateSettings()
    if not isinstance(raw, Mapping):
        invalid.append("certificate")
        return CertificateSettings()

    values: Dict[str, str] = {}
    for name, default in (
        ("private_key_path", ""),
        ("private_key_env_var", ""),
        ("certificate_path", ""),
        ("thumbprint", ""),
        ("passphrase_env_var", ""),
        ("assertion_algorithm", "RS256"),
        ("assertion_thumbprint_headers", THUMBPRINT_HEADERS_BOTH),
    ):
        value = raw.get(name, default)
        if value is None:
            value = default
        if not isinstance(value, str):
            invalid.append(f"certificate.{name}")
            value = default
        values[name] = value.strip()

    warning_days = raw.get("expiry_warning_days", CERTIFICATE_EXPIRY_WARNING_DAYS)
    if warning_days is None:
        warning_days = CERTIFICATE_EXPIRY_WARNING_DAYS
    if isinstance(warning_days, bool):
        invalid.append("certificate.expiry_warning_days")
        warning_days = CERTIFICATE_EXPIRY_WARNING_DAYS
    else:
        try:
            warning_days = int(warning_days)
        except (TypeError, ValueError):
            invalid.append("certificate.expiry_warning_days")
            warning_days = CERTIFICATE_EXPIRY_WARNING_DAYS
        if warning_days < 0:
            invalid.append("certificate.expiry_warning_days")
            warning_days = CERTIFICATE_EXPIRY_WARNING_DAYS

    for unknown in unrecognized_keys(dict(raw), CERTIFICATE_KNOWN_KEYS):
        invalid.append(f"certificate.{unknown}")

    return CertificateSettings(expiry_warning_days=warning_days, **values)


def _withheld_statuses(raw: Any, invalid: List[str]) -> Tuple[str, ...]:
    """Parse `withheld_statuses`, distinguishing "not set" from "set to none".

    `None` means the key is absent, so the safe default applies. An empty list
    is an explicit decision to publish every status, which a tenant is allowed
    to make -- so it is honoured rather than treated as absence, and the two
    cannot be confused.
    """
    if raw is None:
        return DEFAULT_WITHHELD_STATUSES
    if isinstance(raw, str):
        candidates = [part.strip() for part in raw.split(",")]
    elif isinstance(raw, (list, tuple)):
        candidates = [str(part).strip() for part in raw]
    else:
        invalid.append("withheld_statuses")
        return DEFAULT_WITHHELD_STATUSES

    by_lower = {status.lower(): status for status in CANONICAL_STATUSES}
    resolved: List[str] = []
    for candidate in candidates:
        if not candidate:
            continue
        canonical = by_lower.get(candidate.lower())
        if canonical is None:
            invalid.append("withheld_statuses")
            continue
        if canonical not in resolved:
            resolved.append(canonical)
    return tuple(resolved)


def _positive_int(
    data: Mapping[str, Any], key: str, default: int, invalid: List[str]
) -> int:
    raw = data.get(key, default)
    if raw is None:
        return default
    if isinstance(raw, bool):
        invalid.append(key)
        return default
    try:
        parsed = int(raw)
    except (TypeError, ValueError):
        invalid.append(key)
        return default
    if parsed < 1:
        invalid.append(key)
        return default
    return parsed


def _non_negative_float(
    data: Mapping[str, Any], key: str, default: float, invalid: List[str]
) -> float:
    raw = data.get(key, default)
    if raw is None:
        return default
    if isinstance(raw, bool):
        invalid.append(key)
        return default
    try:
        parsed = float(raw)
    except (TypeError, ValueError):
        invalid.append(key)
        return default
    if parsed < 0:
        invalid.append(key)
        return default
    return parsed


# -- page payload --------------------------------------------------------


@dataclass(frozen=True)
class SitePagePayload:
    """One SharePoint page, fully rendered and ready to send.

    `name` is the `.aspx` file name and is the page's durable identity: Graph
    does not allow it to be changed by an update, so it is what create-versus-
    update resolution matches on.
    """

    name: str
    title: str
    kind: str
    eyebrow: str
    inner_html: str

    def to_graph_body(self, config: SharePointSiteConfig) -> Dict[str, Any]:
        """Build the `sitePage` request body.

        A single text web part in a single full-width column. One web part
        rather than two keeps the payload free of invented instance GUIDs and
        avoids any ambiguity about whether a page may carry two text web parts
        with the same documented id.
        """
        return {
            "@odata.type": "#microsoft.graph.sitePage",
            "name": self.name,
            "title": self.title,
            "pageLayout": config.page_layout,
            "showComments": config.show_comments,
            "showRecommendedPages": config.show_recommended_pages,
            "titleArea": {
                "layout": "plain",
                "showAuthor": False,
                "showPublishedDate": False,
                "showTextBlockAboveTitle": bool(self.eyebrow),
                "textAboveTitle": self.eyebrow,
                "textAlignment": "left",
            },
            "canvasLayout": {
                "horizontalSections": [
                    {
                        "layout": "oneColumn",
                        "id": "1",
                        "emphasis": "none",
                        "columns": [
                            {
                                "id": "1",
                                "width": 12,
                                "webparts": [
                                    {
                                        "id": TEXT_WEB_PART_ID,
                                        "innerHtml": self.inner_html,
                                    }
                                ],
                            }
                        ],
                    }
                ]
            },
        }

    def content_sha256(self, config: SharePointSiteConfig) -> str:
        """Hash the exact bytes that would be sent.

        Keys sorted and separators tight so a formatting change in this module
        cannot move the digest. No timestamp is present anywhere in a page
        body, which is what makes the digest stable across runs.
        """
        canonical = json.dumps(
            self.to_graph_body(config),
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


# -- HTML for a sanitized text web part ----------------------------------


def _tag(name: str, content: str) -> str:
    return f"<{name}>{content}</{name}>"


def _para(content: str) -> str:
    return _tag("p", content)


def _heading(text: str) -> str:
    """Body headings are `h2`; the page title area renders the `h1`."""
    return _tag("h2", _esc(text))


def _quote(text: str) -> str:
    return _tag("blockquote", _para(_esc(text)))


def _bullets(items: Sequence[str]) -> str:
    return _tag("ul", "".join(_tag("li", item) for item in items))


def _numbered(items: Sequence[str]) -> str:
    return _tag("ol", "".join(_tag("li", _esc(item)) for item in items))


def _table(
    headers: Sequence[str],
    rows: Sequence[Sequence[str]],
    widths: Sequence[int] = (),
) -> str:
    """A table with an optional `colgroup`.

    Column widths in a text web part are only respected through inline styles on
    `col` elements. That is community-attested rather than documented, so a
    stripped `colgroup` has to be survivable: it is, because losing it only
    falls back to automatic column widths.
    """
    colgroup = ""
    if widths and len(widths) == len(headers):
        colgroup = _tag(
            "colgroup",
            "".join(f'<col style="width:{width}%">' for width in widths),
        )
    head = _tag("thead", _tag("tr", "".join(_tag("th", _esc(h)) for h in headers)))
    body = _tag(
        "tbody",
        "".join(_tag("tr", "".join(_tag("td", cell) for cell in row)) for row in rows),
    )
    return _tag("table", f"{colgroup}{head}{body}")


def _facts(pairs: Iterable[Tuple[str, str]]) -> str:
    """Render metadata as a two-column table.

    A table rather than a definition list: `table` in a text web part is
    attested by multiple practitioners, `dl` is not, and an unrendered `dl`
    would collapse the labels into the values.
    """
    rows = [[_esc(label), _esc(value)] for label, value in pairs if _clean(value)]
    if not rows:
        return ""
    return _table(("Field", "Value"), rows, widths=(30, 70))


class _Renderer:
    """Shared naming, linking, and lookup for one render pass."""

    def __init__(self, config: SharePointSiteConfig, model: Mapping[str, Any]):
        self.config = config
        self.model = model
        self.principle_by_id: Dict[str, Mapping[str, Any]] = {}
        self.standard_by_id: Dict[str, Mapping[str, Any]] = {}
        self.pattern_by_id: Dict[str, Mapping[str, Any]] = {}

    def page_name(self, stem: str) -> str:
        return f"{self.config.page_name_prefix}{stem}.aspx"

    def entity_name(self, prefix: str, raw_id: str) -> str:
        return self.page_name(f"{prefix}-{_slug(raw_id)}")

    def href(self, page_name: str) -> str:
        base = self.config.link_base
        return f"{base}/{page_name}" if base else page_name

    def link(self, page_name: str, label: str, *, prefix_html: str = "") -> str:
        return f'<a href="{_esc(self.href(page_name))}">{prefix_html}{_esc(label)}</a>'

    def entity_link(self, prefix: str, raw_id: str, label: str) -> str:
        """Link to an entity page, leading with its identifier.

        `strong` rather than `code`: whether `code` survives the text web part
        sanitizer is undocumented, and a stripped `code` would silently lose the
        visual distinction between an identifier and prose.
        """
        return self.link(
            self.entity_name(prefix, raw_id),
            label,
            prefix_html=f"{_tag('strong', _esc(raw_id))} ",
        )

    def navigation(self, active: str, breadcrumb: Sequence[Tuple[str, str]]) -> str:
        """Anchors inside the page body, because site chrome is out of reach."""
        if self.config.navigation_mode == NAVIGATION_NONE:
            return ""

        items = []
        for label, stem in (
            ("Overview", _STEM_LANDING),
            ("Principles", _STEM_PRINCIPLES),
            ("Standards", _STEM_STANDARDS),
            ("Patterns", _STEM_PATTERNS),
        ):
            if stem == active:
                items.append(_tag("strong", _esc(label)))
            else:
                items.append(self.link(self.page_name(stem), label))
        nav = _para(" | ".join(items))

        if not breadcrumb:
            return nav
        crumbs = [self.link(self.page_name(_STEM_LANDING), "Overview")]
        for label, page_name in breadcrumb:
            crumbs.append(
                self.link(page_name, label) if page_name else _esc(label)
            )
        return nav + _para(" &gt; ".join(crumbs))

    def footer(self, entity: Mapping[str, Any] | None = None) -> str:
        """Provenance without a timestamp.

        A publish timestamp here would change the page hash on every run and
        break the approval gate, and SharePoint already records page modified
        dates, so it would be duplicated information anyway.
        """
        parts = []
        source = _clean((entity or {}).get("source_path"))
        if source:
            parts.append(f"Canonical source: {_tag('strong', _esc(source))}.")
        parts.append(
            "This page is generated from the approved governance model. Raise "
            "changes against the source documents, not against this page."
        )
        return "<hr>" + _para(" ".join(parts))

    def eyebrow(self, label: str) -> str:
        classification = self.config.classification_label
        return f"{label} · {classification}" if classification else label


# -- rendering -----------------------------------------------------------


def render_site_pages(
    model: Mapping[str, Any], config: SharePointSiteConfig
) -> Tuple[List[SitePagePayload], Dict[str, Any]]:
    """Turn the canonical model into the full set of SharePoint pages.

    Every collection is sorted before it is rendered, so the same model always
    produces the same pages in the same order with the same bytes.
    """
    renderer = _Renderer(config, model)
    withheld = set(config.withheld_statuses)

    def publishable(entities: Iterable[Mapping[str, Any]]) -> List[Mapping[str, Any]]:
        return sorted(
            (
                e
                for e in entities
                if _clean(e.get("id")) and status_of(e) not in withheld
            ),
            key=lambda e: _clean(e.get("id")),
        )

    principles = publishable(model.get("principles", []))
    standards = publishable(model.get("standards", []))
    patterns = publishable(model.get("patterns", []))

    identified = sum(
        1
        for collection in ("principles", "standards", "patterns")
        for e in model.get(collection, [])
        if _clean(e.get("id"))
    )
    withheld_count = identified - (len(principles) + len(standards) + len(patterns))

    renderer.principle_by_id = {_clean(p.get("id")): p for p in principles}
    renderer.standard_by_id = {_clean(s.get("id")): s for s in standards}
    renderer.pattern_by_id = {_clean(p.get("id")): p for p in patterns}

    domains: Dict[str, List[Mapping[str, Any]]] = {}
    for standard in standards:
        domain = _clean(standard.get("domain")) or "Unassigned"
        domains.setdefault(domain, []).append(standard)

    pages: List[SitePagePayload] = [
        _landing_page(renderer, principles, standards, patterns, domains),
        _principles_index(renderer, principles),
        _standards_index(renderer, standards, domains),
        _patterns_index(renderer, patterns),
    ]
    for domain in sorted(domains):
        pages.append(_domain_page(renderer, domain, domains[domain]))
    for principle in principles:
        pages.append(_principle_page(renderer, principle))
    for standard in standards:
        pages.append(_standard_page(renderer, standard))
    for pattern in patterns:
        pages.append(_pattern_page(renderer, pattern))

    pages.sort(key=lambda page: page.name)

    summary = {
        "pages": len(pages),
        "principles": len(principles),
        "standards": len(standards),
        "patterns": len(patterns),
        "adopted_standards": sum(1 for s in standards if is_adopted(s)),
        "domains": len(domains),
        # Named in the summary because a page that is not published is invisible
        # by definition, and an operator comparing counts against the model
        # needs the difference explained rather than left to be discovered.
        "withheld_entities": withheld_count,
        "withheld_statuses": list(config.withheld_statuses),
        "link_base": config.link_base or "relative",
        "navigation_mode": config.navigation_mode,
    }
    return pages, summary


def _adoption_notice(adopted: int, total: int) -> str:
    """The adoption position on an index page, stated even when it is zero.

    Especially when it is zero: a catalog listing a hundred standards that has
    adopted none of them has to say so where a reader lands, or they reasonably
    assume everything in the list is binding.
    """
    if not total:
        return ""
    if adopted == total:
        return _para(
            _tag("strong", _esc("Every standard listed here is adopted and in force."))
        )
    return _para(
        _tag("strong", _esc(f"{adopted} of {total} standards are adopted and in force."))
        + " "
        + _esc(
            f"The other {total - adopted} are published for review and are not "
            "requirements. Each page states its own status."
        )
    )


def _status_notice(entity: Mapping[str, Any]) -> str:
    """The first line of a non-adopted page's body, or nothing when adopted.

    Above the requirements on purpose. In the metadata list further down it
    would be one fact among seven, which is how a draft gets read as a rule.
    """
    if is_adopted(entity):
        return ""
    status = status_of(entity)
    explanation = _STATUS_NOTICE.get(
        status, "This content has not been adopted and is not in force."
    )
    return _para(f"{_tag('strong', _esc(f'Not adopted — {status}.'))} {_esc(explanation)}")


def _by_severity(standards: Sequence[Mapping[str, Any]]) -> List[Mapping[str, Any]]:
    return sorted(
        standards,
        key=lambda s: (_severity_rank(s.get("severity")), _clean(s.get("id"))),
    )


def _landing_page(
    renderer: _Renderer,
    principles: Sequence[Mapping[str, Any]],
    standards: Sequence[Mapping[str, Any]],
    patterns: Sequence[Mapping[str, Any]],
    domains: Mapping[str, Sequence[Mapping[str, Any]]],
) -> SitePagePayload:
    gates = sum(1 for s in standards if s.get("is_key_control"))
    adopted = sum(1 for s in standards if is_adopted(s))
    body = [
        renderer.navigation(_STEM_LANDING, []),
        _para(
            "Principles set direction, standards set requirements, and patterns "
            "provide the approved route to compliance."
        ),
        _adoption_notice(adopted, len(standards)),
        _heading("Catalog"),
        _table(
            ("Section", "Count", "Open"),
            [
                [
                    _esc("Principles"),
                    str(len(principles)),
                    renderer.link(renderer.page_name(_STEM_PRINCIPLES), "Principles"),
                ],
                [
                    _esc("Standards"),
                    str(len(standards)),
                    renderer.link(renderer.page_name(_STEM_STANDARDS), "Standards"),
                ],
                [
                    _esc("Adopted standards"),
                    str(adopted),
                    renderer.link(renderer.page_name(_STEM_STANDARDS), "Standards"),
                ],
                [
                    _esc("Patterns"),
                    str(len(patterns)),
                    renderer.link(renderer.page_name(_STEM_PATTERNS), "Patterns"),
                ],
                [
                    _esc("Key controls"),
                    str(gates),
                    renderer.link(renderer.page_name(_STEM_STANDARDS), "Standards"),
                ],
            ],
            widths=(45, 15, 40),
        ),
        _heading("Browse by domain"),
    ]

    domain_items = []
    for domain in sorted(domains):
        domain_standards = domains[domain]
        high = sum(
            1 for s in domain_standards if _clean(s.get("severity")).upper() == "HIGH"
        )
        detail = f"{len(domain_standards)} standards"
        if high:
            detail += f", {high} high severity"
        link = renderer.link(renderer.page_name(f"domain-{_slug(domain)}"), domain)
        domain_items.append(f"{link} — {_esc(detail)}")
    body.append(_bullets(domain_items) if domain_items else _para(_esc("No domains.")))
    body.append(renderer.footer())

    return SitePagePayload(
        name=renderer.page_name(_STEM_LANDING),
        title=renderer.config.site_title,
        kind="landing",
        eyebrow=renderer.eyebrow("Governance"),
        inner_html="".join(part for part in body if part),
    )


def _principles_index(
    renderer: _Renderer, principles: Sequence[Mapping[str, Any]]
) -> SitePagePayload:
    by_domain: Dict[str, List[Mapping[str, Any]]] = {}
    for principle in principles:
        domain = _clean(principle.get("domain")) or "Unassigned"
        by_domain.setdefault(domain, []).append(principle)

    body = [
        renderer.navigation(_STEM_PRINCIPLES, [("Principles", "")]),
        _para(
            _esc(
                f"{len(principles)} principles establish the intent that standards "
                "implement."
            )
        ),
    ]
    for domain in sorted(by_domain):
        body.append(_heading(domain))
        body.append(
            _bullets(
                [
                    "{} — {} standards".format(
                        renderer.entity_link(
                            "principle",
                            _clean(principle.get("id")),
                            _clean(principle.get("title")),
                        ),
                        len(_id_list(principle, "supports_standard_ids")),
                    )
                    for principle in sorted(
                        by_domain[domain], key=lambda p: _clean(p.get("id"))
                    )
                ]
            )
        )
    body.append(renderer.footer())

    return SitePagePayload(
        name=renderer.page_name(_STEM_PRINCIPLES),
        title="Principles",
        kind="index",
        eyebrow=renderer.eyebrow("Governance"),
        inner_html="".join(part for part in body if part),
    )


def _standards_index(
    renderer: _Renderer,
    standards: Sequence[Mapping[str, Any]],
    domains: Mapping[str, Sequence[Mapping[str, Any]]],
) -> SitePagePayload:
    rows = []
    for standard in _by_severity(standards):
        raw_id = _clean(standard.get("id"))
        domain = _clean(standard.get("domain")) or "Unassigned"
        rows.append(
            [
                renderer.link(renderer.entity_name("standard", raw_id), raw_id),
                renderer.link(
                    renderer.entity_name("standard", raw_id),
                    _clean(standard.get("title")),
                ),
                renderer.link(renderer.page_name(f"domain-{_slug(domain)}"), domain),
                _esc(_clean(standard.get("severity")).upper()),
                _esc(status_of(standard)),
                _esc(_clean(standard.get("owner_group"))),
                _esc("Yes" if standard.get("is_key_control") else "No"),
            ]
        )

    adopted = sum(1 for s in standards if is_adopted(s))
    body = [
        renderer.navigation(_STEM_STANDARDS, [("Standards", "")]),
        _para(
            _esc(
                f"{len(standards)} standards, ordered by severity, of which "
                f"{adopted} are adopted and in force. Every standard links to the "
                "principles it derives from and the patterns that satisfy it."
            )
        ),
        _adoption_notice(adopted, len(standards)),
        _table(
            ("ID", "Title", "Domain", "Severity", "Status", "Owner", "Key control"),
            rows,
            widths=(11, 28, 17, 10, 11, 12, 11),
        ),
        _heading("Domains"),
        _bullets(
            [
                "{} — {} standards".format(
                    renderer.link(renderer.page_name(f"domain-{_slug(domain)}"), domain),
                    len(domains[domain]),
                )
                for domain in sorted(domains)
            ]
        )
        if domains
        else _para(_esc("No domains.")),
        renderer.footer(),
    ]

    return SitePagePayload(
        name=renderer.page_name(_STEM_STANDARDS),
        title="Standards",
        kind="index",
        eyebrow=renderer.eyebrow("Governance"),
        inner_html="".join(part for part in body if part),
    )


def _patterns_index(
    renderer: _Renderer, patterns: Sequence[Mapping[str, Any]]
) -> SitePagePayload:
    body = [
        renderer.navigation(_STEM_PATTERNS, [("Patterns", "")]),
        _para(
            _esc(
                f"{len(patterns)} approved patterns. Adopting a pattern is the fast "
                "route to satisfying its standards."
            )
        ),
        _bullets(
            [
                "{} — {} standards satisfied, {}".format(
                    renderer.entity_link(
                        "pattern",
                        _clean(pattern.get("id")),
                        _clean(pattern.get("name")),
                    ),
                    len(_id_list(pattern, "satisfies_standard_ids")),
                    _esc(status_of(pattern)),
                )
                for pattern in patterns
            ]
        )
        if patterns
        else _para(_esc("No patterns are published.")),
        renderer.footer(),
    ]

    return SitePagePayload(
        name=renderer.page_name(_STEM_PATTERNS),
        title="Patterns",
        kind="index",
        eyebrow=renderer.eyebrow("Governance"),
        inner_html="".join(part for part in body if part),
    )


def _domain_page(
    renderer: _Renderer, domain: str, standards: Sequence[Mapping[str, Any]]
) -> SitePagePayload:
    ordered = _by_severity(standards)
    body = [
        renderer.navigation(
            _STEM_STANDARDS,
            [("Standards", renderer.page_name(_STEM_STANDARDS)), (domain, "")],
        ),
        _para(_esc(f"{len(ordered)} standards govern this domain.")),
        _bullets(
            [
                "{} — {}".format(
                    renderer.entity_link(
                        "standard",
                        _clean(standard.get("id")),
                        _clean(standard.get("title")),
                    ),
                    _esc(_clean(standard.get("severity")).upper() or "severity unset"),
                )
                for standard in ordered
            ]
        ),
        renderer.footer(),
    ]

    return SitePagePayload(
        name=renderer.page_name(f"domain-{_slug(domain)}"),
        title=domain,
        kind="domain",
        eyebrow=renderer.eyebrow("Domain"),
        inner_html="".join(part for part in body if part),
    )


def _principle_page(
    renderer: _Renderer, principle: Mapping[str, Any]
) -> SitePagePayload:
    raw_id = _clean(principle.get("id"))
    body = [
        renderer.navigation(
            _STEM_PRINCIPLES,
            [("Principles", renderer.page_name(_STEM_PRINCIPLES)), (raw_id, "")],
        ),
        _status_notice(principle),
        _quote(_clean(principle.get("statement"))),
        _facts([("Domain", _clean(principle.get("domain")) or "Unassigned")]),
        _heading("Standards implementing this principle"),
    ]

    supported = _id_list(principle, "supports_standard_ids")
    if supported:
        body.append(
            _bullets(
                [
                    renderer.entity_link(
                        "standard",
                        sid,
                        _clean((renderer.standard_by_id.get(sid) or {}).get("title")),
                    )
                    for sid in sorted(supported)
                ]
            )
        )
    else:
        body.append(
            _para(_esc("No standard currently implements this principle."))
        )

    pattern_ids = _id_list(principle, "supports_pattern_ids")
    if pattern_ids:
        body.append(_heading("Patterns advancing this principle"))
        body.append(
            _bullets(
                [
                    renderer.entity_link(
                        "pattern",
                        pid,
                        _clean((renderer.pattern_by_id.get(pid) or {}).get("name")),
                    )
                    for pid in sorted(pattern_ids)
                ]
            )
        )

    body.append(renderer.footer(principle))

    return SitePagePayload(
        name=renderer.entity_name("principle", raw_id),
        title=f"{raw_id} {_clean(principle.get('title'))}".strip(),
        kind="principle",
        eyebrow=renderer.eyebrow("Principle"),
        inner_html="".join(part for part in body if part),
    )


def _standard_page(
    renderer: _Renderer, standard: Mapping[str, Any]
) -> SitePagePayload:
    raw_id = _clean(standard.get("id"))
    severity = _clean(standard.get("severity")).upper()
    domain = _clean(standard.get("domain")) or "Unassigned"

    labels = [severity or "severity unset", status_of(standard)]
    if standard.get("is_key_control"):
        labels.insert(0, "Key control")

    body = [
        renderer.navigation(
            _STEM_STANDARDS,
            [
                ("Standards", renderer.page_name(_STEM_STANDARDS)),
                (domain, renderer.page_name(f"domain-{_slug(domain)}")),
                (raw_id, ""),
            ],
        ),
        _para(_tag("strong", _esc(" · ".join(labels)))),
        _status_notice(standard),
        _heading("Requirements"),
    ]

    items = _id_list(standard, "statement_items")
    if items:
        body.append(_numbered(items))
    else:
        body.append(_quote(_clean(standard.get("statement"))))

    body.append(
        _facts(
            [
                ("Domain", domain),
                ("TOGAF domain", _clean(standard.get("togaf_domain"))),
                ("Owner", _clean(standard.get("owner_group"))),
                ("Severity", severity),
                ("Status", status_of(standard)),
                ("Version", _clean(standard.get("version"))),
                ("Phase", _clean(standard.get("phase"))),
            ]
        )
    )

    body.append(_heading("Verification and evidence"))
    verification = _clean(standard.get("verification_summary"))
    body.append(
        _para(_esc(verification))
        if verification
        else _para(_esc("No verification method is defined."))
    )
    evidence = [e for e in _id_list(standard, "evidence_types") if e.lower() != "none"]
    required_fields = _id_list(standard, "required_fields")
    body.append(
        _facts(
            [
                ("Accepted evidence", ", ".join(sorted(evidence)) or "None defined"),
                (
                    "Required catalog fields",
                    ", ".join(sorted(required_fields)) or "None",
                ),
            ]
        )
    )

    derived = _id_list(standard, "derived_principle_ids")
    if derived:
        body.append(_heading("Derived from principles"))
        body.append(
            _bullets(
                [
                    renderer.entity_link(
                        "principle",
                        pid,
                        _clean((renderer.principle_by_id.get(pid) or {}).get("title")),
                    )
                    for pid in sorted(derived)
                ]
            )
        )

    body.append(_heading("Approved patterns"))
    supporting = _id_list(standard, "supported_by_pattern_ids")
    if supporting:
        body.append(
            _bullets(
                [
                    renderer.entity_link(
                        "pattern",
                        pid,
                        _clean((renderer.pattern_by_id.get(pid) or {}).get("name")),
                    )
                    for pid in sorted(supporting)
                ]
            )
        )
    else:
        body.append(
            _para(
                _esc(
                    "No approved pattern is linked yet, so compliance must be "
                    "designed case by case."
                )
            )
        )

    references = _id_list(standard, "reference_ids")
    if references:
        body.append(_heading("Authoritative framework references"))
        body.append(_para(_esc(", ".join(sorted(references)))))

    body.append(renderer.footer(standard))

    return SitePagePayload(
        name=renderer.entity_name("standard", raw_id),
        title=f"{raw_id} {_clean(standard.get('title'))}".strip(),
        kind="standard",
        eyebrow=renderer.eyebrow("Standard"),
        inner_html="".join(part for part in body if part),
    )


def _pattern_page(renderer: _Renderer, pattern: Mapping[str, Any]) -> SitePagePayload:
    raw_id = _clean(pattern.get("id"))
    body = [
        renderer.navigation(
            _STEM_PATTERNS,
            [("Patterns", renderer.page_name(_STEM_PATTERNS)), (raw_id, "")],
        ),
        _status_notice(pattern),
        _quote(_clean(pattern.get("summary"))),
        _facts(
            [
                ("Primary domain", _clean(pattern.get("primary_domain"))),
                ("TOGAF domain", _clean(pattern.get("togaf_domain"))),
                ("Status", status_of(pattern)),
                ("Version", _clean(pattern.get("version"))),
                ("Last reviewed", _clean(pattern.get("last_reviewed"))),
            ]
        ),
        _heading("Standards satisfied by this pattern"),
    ]

    satisfied = _id_list(pattern, "satisfies_standard_ids")
    if satisfied:
        body.append(
            _bullets(
                [
                    "{} — {}".format(
                        renderer.entity_link(
                            "standard",
                            sid,
                            _clean(
                                (renderer.standard_by_id.get(sid) or {}).get("title")
                            ),
                        ),
                        _esc(
                            _clean(
                                (renderer.standard_by_id.get(sid) or {}).get("severity")
                            ).upper()
                            or "severity unset"
                        ),
                    )
                    for sid in sorted(satisfied)
                ]
            )
        )
    else:
        body.append(_para(_esc("This pattern is not linked to any standard.")))

    derived = _id_list(pattern, "derived_principle_ids")
    if derived:
        body.append(_heading("Principles advanced"))
        body.append(
            _bullets(
                [
                    renderer.entity_link(
                        "principle",
                        pid,
                        _clean((renderer.principle_by_id.get(pid) or {}).get("title")),
                    )
                    for pid in sorted(derived)
                ]
            )
        )

    body.append(renderer.footer(pattern))

    return SitePagePayload(
        name=renderer.entity_name("pattern", raw_id),
        title=f"{raw_id} {_clean(pattern.get('name'))}".strip(),
        kind="pattern",
        eyebrow=renderer.eyebrow("Pattern"),
        inner_html="".join(part for part in body if part),
    )


# -- target --------------------------------------------------------------


class SharePointSiteTarget(PublishTarget):
    name = TARGET_NAME
    description = (
        "Publish the browsable governance site directly to SharePoint as modern "
        "site pages via Microsoft Graph."
    )
    requires_network = True
    requires_model = True
    plan_reads_target = True
    supports_target_override = True

    def _config(self, context: PublishContext) -> SharePointSiteConfig:
        return SharePointSiteConfig.from_mapping(context.target_config)

    def validate(self, context: PublishContext) -> None:
        super().validate(context)
        # Surfaces a bad config section on dry-run instead of at publish time,
        # including a credential type that cannot perform the requested chrome
        # operations. Credentials themselves are not required here.
        self._config(context).validate_capabilities()

    def plan(self, context: PublishContext) -> Dict[str, Any]:
        """Report what a publish would do, reading the tenant but never writing.

        Two outcomes, both useful:

        * Credentials and a transport are available: every page is resolved
          against the live site and reported as a create or an update. This is
          what the approval workflow consumes.
        * Neither is available, which is the normal case on a branch: the full
          page set and its content hash are still reported, marked unresolved,
          so content can be reviewed without a tenant.
        """
        config = self._config(context)
        pages, summary = render_site_pages(
            load_model(context.require_model_path()), config
        )
        digests = {page.name: page.content_sha256(config) for page in pages}

        existing: Dict[str, Dict[str, Any]] | None = None
        resolution = "unresolved"
        resolution_detail = ""
        errors: List[Dict[str, Any]] = []
        rest: SharePointRestClient | None = None

        if config.credentials_complete and context.http_client is not None:
            try:
                provider = config.build_token_provider(context.http_client)
                client = self._client(config, context.http_client, provider)
                client.authenticate()
                existing = client.list_pages()
                resolution = "resolved"
                if config.needs_rest:
                    rest = self._rest_client(config, context.http_client, provider)
            except PublishError as exc:
                # A dry run must still produce a reviewable plan when the tenant
                # is unreachable, so this degrades rather than aborts.
                resolution = "unresolved"
                resolution_detail = exc.message
                errors.append(exc.to_dict())
        elif not config.credentials_complete:
            resolution_detail = (
                "Tenant not queried: credentials are not configured, so pages are "
                "reported without create-versus-update resolution."
            )
        else:
            resolution_detail = (
                "Tenant not queried: no HTTP transport was injected, so pages are "
                "reported without create-versus-update resolution."
            )

        actions: List[TargetAction] = []
        page_records: List[Dict[str, Any]] = []
        creates = 0
        updates = 0
        for page in pages:
            record: Dict[str, Any] = {
                "name": page.name,
                "title": page.title,
                "kind": page.kind,
                "content_sha256": digests[page.name],
                "html_bytes": len(page.inner_html.encode("utf-8")),
            }
            if existing is None:
                record["operation"] = "create-or-update"
                actions.append(
                    TargetAction(
                        kind=ACTION_PAGE_UNRESOLVED,
                        name=page.name,
                        detail=f"create or update ({record['html_bytes']} bytes of HTML)",
                    )
                )
            elif page.name.lower() in existing:
                found = existing[page.name.lower()]
                updates += 1
                record["operation"] = "update"
                record["page_id"] = found["id"]
                record["web_url"] = found["web_url"]
                actions.append(
                    TargetAction(
                        kind=ACTION_PAGE_UPDATE,
                        name=page.name,
                        detail=f"update existing page {found['id']}",
                    )
                )
            else:
                creates += 1
                record["operation"] = "create"
                actions.append(
                    TargetAction(
                        kind=ACTION_PAGE_CREATE,
                        name=page.name,
                        detail=f"create new page ({record['html_bytes']} bytes of HTML)",
                    )
                )
            page_records.append(record)

        chrome = self._site_chrome_plan(
            config,
            rest=rest,
            page_names=_section_page_names(config),
            owned_page_names=[page.name for page in pages],
        )
        for kind, key, label in (
            (ACTION_NAVIGATION, "navigation", "site navigation"),
            (ACTION_HOME_PAGE, "home_page", "site home page"),
        ):
            record = chrome.get(key)
            if not record:
                continue
            if record.get("unchanged"):
                detail = f"{label} already matches the model"
            elif record.get("resolution") == "resolved":
                detail = f"{label} would be updated"
            else:
                detail = f"{label} would be set (not resolved against the tenant)"
            actions.append(
                TargetAction(kind=kind, name=config.site_url or self.name, detail=detail)
            )

        descriptor = config.target_descriptor()
        extra = {
            "target": descriptor,
            "summary": {
                **summary,
                "creates": creates if existing is not None else 0,
                "updates": updates if existing is not None else 0,
                "unresolved": len(pages) if existing is None else 0,
            },
            "resolution": resolution,
            "resolution_detail": resolution_detail,
            "content_sha256": _combined_digest(digests),
            "pages": page_records,
            "will_publish": config.publish_pages,
            "site_chrome": chrome,
            "warnings": credential_warnings(descriptor),
        }
        self._write_evidence(
            context,
            mode=MODE_DRY_RUN,
            descriptor=descriptor,
            pages=page_records,
            errors=errors,
        )
        return target_result(
            target=self.name,
            mode=MODE_DRY_RUN,
            ok=True,
            actions=actions,
            errors=errors,
            extra=extra,
        )

    def publish(self, context: PublishContext) -> Dict[str, Any]:
        config = self._config(context)
        config.validate_for_publish()

        if context.http_client is None:
            raise PublishError(
                "Publishing to SharePoint needs an HTTP transport. The CLI injects "
                "one; a caller using the target directly must pass http_client on "
                "the PublishContext.",
                details={"target": self.name},
            )

        pages, summary = render_site_pages(
            load_model(context.require_model_path()), config
        )
        digests = {page.name: page.content_sha256(config) for page in pages}

        provider = config.build_token_provider(context.http_client)
        client = self._client(config, context.http_client, provider)
        client.authenticate()
        existing = client.list_pages()

        actions: List[TargetAction] = []
        page_records: List[Dict[str, Any]] = []
        errors: List[Dict[str, Any]] = []
        creates = 0
        updates = 0
        published = 0

        for page in pages:
            body = page.to_graph_body(config)
            found = existing.get(page.name.lower())
            operation = "update" if found else "create"
            record: Dict[str, Any] = {
                "name": page.name,
                "title": page.title,
                "kind": page.kind,
                "operation": operation,
                "content_sha256": digests[page.name],
            }
            try:
                if found:
                    response = client.update_page(found["id"], body)
                    page_id = found["id"]
                    updates += 1
                else:
                    response = client.create_page(body)
                    page_id = str(response.get("id", ""))
                    creates += 1

                record.update(page_summary(response))
                record["page_id"] = record.get("page_id") or page_id

                if config.publish_pages:
                    if not page_id:
                        raise PublishError(
                            "SharePoint did not return a page id, so the page cannot "
                            "be published and would stay a draft.",
                            details={"page_name": page.name},
                        )
                    client.publish_page(page_id, page_name=page.name)
                    record["published"] = True
                    published += 1
                else:
                    record["published"] = False

                record["ok"] = True
                actions.append(
                    TargetAction(
                        kind=ACTION_PAGE_UPDATE if found else ACTION_PAGE_CREATE,
                        name=page.name,
                        detail=(
                            f"{operation}d and published"
                            if config.publish_pages
                            else f"{operation}d as draft"
                        ),
                    )
                )
            except PublishError as exc:
                error = exc.to_dict()
                errors.append(error)
                record["ok"] = False
                record["error"] = error
                actions.append(
                    TargetAction(
                        kind=ACTION_PAGE_UPDATE if found else ACTION_PAGE_CREATE,
                        name=page.name,
                        detail=exc.message,
                        ok=False,
                    )
                )
            page_records.append(record)

        chrome: Dict[str, Any] = {}
        if config.needs_rest:
            chrome = self._apply_site_chrome(
                config,
                rest=self._rest_client(config, context.http_client, provider),
                page_names=_section_page_names(config),
                owned_page_names=[page.name for page in pages],
                actions=actions,
                errors=errors,
            )

        ok = not errors
        descriptor = config.target_descriptor()
        self._write_evidence(
            context,
            mode=MODE_PUBLISH,
            descriptor=descriptor,
            pages=page_records,
            errors=errors,
        )
        return target_result(
            target=self.name,
            mode=MODE_PUBLISH,
            ok=ok,
            actions=actions,
            errors=errors,
            extra={
                "target": descriptor,
                "warnings": credential_warnings(descriptor),
                "summary": {
                    **summary,
                    "creates": creates,
                    "updates": updates,
                    "published": published,
                    "failed": len(errors),
                },
                "content_sha256": _combined_digest(digests),
                "pages": page_records,
                "site_chrome": chrome,
            },
        )

    def _client(
        self,
        config: SharePointSiteConfig,
        http_client: Any,
        token_provider: TokenProvider | None = None,
    ) -> SharePointPagesClient:
        return SharePointPagesClient(
            config=config.to_publish_config(),
            http_client=http_client,
            user_agent=config.user_agent,
            token_provider=token_provider,
        )

    def _rest_client(
        self,
        config: SharePointSiteConfig,
        http_client: Any,
        token_provider: TokenProvider,
    ) -> SharePointRestClient:
        return SharePointRestClient(
            site_url=config.site_url,
            token_provider=token_provider,
            http_client=http_client,
            user_agent=config.user_agent,
            max_retries=config.max_retries,
            retry_delay_seconds=config.retry_delay_seconds,
        )

    def _site_chrome_plan(
        self,
        config: SharePointSiteConfig,
        *,
        rest: SharePointRestClient | None,
        page_names: Mapping[str, str],
        owned_page_names: Sequence[str],
    ) -> Dict[str, Any]:
        """Read-only view of what the chrome operations would change.

        Returns a record even when there is no transport, because the dry run is
        the artefact a reviewer approves and "navigation would be written to the
        quick launch" is part of what they are approving.
        """
        chrome: Dict[str, Any] = {}

        if config.navigation_mode == NAVIGATION_SITE_CHROME:
            links = config.navigation_links(page_names)
            record: Dict[str, Any] = {
                "location": config.navigation_location,
                "api": config.navigation_api,
                "desired": [link.to_dict() for link in links],
                "resolution": "unresolved",
            }
            if rest is not None:
                try:
                    record.update(
                        rest.plan_navigation(
                            desired=links,
                            owned_page_names=owned_page_names,
                            location=config.navigation_location,
                        )
                    )
                    record["resolution"] = "resolved"
                except PublishError as exc:
                    record["resolution_detail"] = exc.message
            chrome["navigation"] = record

        if config.set_home_page:
            landing = page_names.get(_STEM_LANDING, "")
            record = {
                "desired": config.welcome_page(landing),
                "resolution": "unresolved",
            }
            if rest is not None and landing:
                try:
                    record.update(rest.plan_home_page(config.welcome_page(landing)))
                    record["resolution"] = "resolved"
                except PublishError as exc:
                    record["resolution_detail"] = exc.message
            chrome["home_page"] = record

        return chrome

    def _apply_site_chrome(
        self,
        config: SharePointSiteConfig,
        *,
        rest: SharePointRestClient,
        page_names: Mapping[str, str],
        owned_page_names: Sequence[str],
        actions: List[TargetAction],
        errors: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        """Write the chrome after the pages exist.

        Ordering matters: a navigation link or a home page pointing at a page
        that has not been created yet would give readers a 404, so this runs
        last and only for pages that were just written.
        """
        chrome: Dict[str, Any] = {}

        if config.navigation_mode == NAVIGATION_SITE_CHROME:
            links = config.navigation_links(page_names)
            try:
                result = rest.apply_navigation(
                    desired=links,
                    owned_page_names=owned_page_names,
                    location=config.navigation_location,
                    api=config.navigation_api,
                )
                chrome["navigation"] = result
                actions.append(
                    TargetAction(
                        kind=ACTION_NAVIGATION,
                        name=config.navigation_location,
                        detail=(
                            "already matched the model"
                            if not result["applied"]
                            else f"set {len(links)} links via {result['api']}"
                        ),
                    )
                )
            except PublishError as exc:
                errors.append(exc.to_dict())
                chrome["navigation"] = {"ok": False, "error": exc.to_dict()}
                actions.append(
                    TargetAction(
                        kind=ACTION_NAVIGATION,
                        name=config.navigation_location,
                        detail=exc.message,
                        ok=False,
                    )
                )

        if config.set_home_page:
            landing = page_names.get(_STEM_LANDING, "")
            welcome = config.welcome_page(landing)
            try:
                result = rest.set_home_page(welcome)
                chrome["home_page"] = result
                actions.append(
                    TargetAction(
                        kind=ACTION_HOME_PAGE,
                        name=welcome,
                        detail=(
                            "already the home page"
                            if not result["applied"]
                            else f"home page set to {welcome}"
                        ),
                    )
                )
            except PublishError as exc:
                errors.append(exc.to_dict())
                chrome["home_page"] = {"ok": False, "error": exc.to_dict()}
                actions.append(
                    TargetAction(
                        kind=ACTION_HOME_PAGE,
                        name=welcome,
                        detail=exc.message,
                        ok=False,
                    )
                )

        return chrome

    def _write_evidence(
        self,
        context: PublishContext,
        *,
        mode: str,
        descriptor: Dict[str, Any],
        pages: Sequence[Dict[str, Any]],
        errors: Sequence[Dict[str, Any]],
    ) -> None:
        if context.evidence_path is None:
            return
        write_evidence(
            build_evidence(
                mode=mode,
                status="ok" if not errors else "failed",
                target=descriptor,
                files=list(pages),
                errors=list(errors),
            ),
            context.evidence_path,
        )


def _section_page_names(config: SharePointSiteConfig) -> Dict[str, str]:
    """The four section page names, keyed by stem.

    Derived from the prefix rather than from the rendered page list so the
    chrome plan is available before any rendering happens.
    """
    return {
        stem: f"{config.page_name_prefix}{stem}.aspx"
        for stem in (_STEM_LANDING, _STEM_PRINCIPLES, _STEM_STANDARDS, _STEM_PATTERNS)
    }


def _combined_digest(digests: Mapping[str, str]) -> str:
    """One digest over the whole page set, order-independent by construction."""
    lines = [f"{name}:{digests[name]}" for name in sorted(digests)]
    return hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()
