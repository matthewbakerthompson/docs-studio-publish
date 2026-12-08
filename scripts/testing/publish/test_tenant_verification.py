"""Tests for the tenant verification tool.

No test here touches a network. Every Microsoft interaction goes through a
recording fake, which is also what lets these tests assert the *absence* of
writes — the property that makes a bare `verify-tenant` safe to run against a
production tenant.

The certificate is a real throwaway RSA key reused from the certificate auth
tests, so the redaction tests search serialized output for actual PEM text and
the token endpoint fake can decide which assertion shapes to accept by decoding
the header the credential really emitted.
"""

import base64
import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from docs_studio_publish import cli as publish_cli
from docs_studio_publish.credentials import (
    THUMBPRINT_HEADERS_BOTH,
    THUMBPRINT_HEADERS_SHA1,
    THUMBPRINT_HEADERS_SHA256,
)
from docs_studio_publish.errors import PublishConfigError, PublishError
from docs_studio_publish.tenant_check import (
    ERROR_SIGNATURES,
    A_CLIENT_ASSERTION,
    A_GRAPH_PAGE_WRITE,
    A_REQUEST_DIGEST,
    A_REST_SITE_ROLE,
    A_ROOTFOLDER_MERGE,
    A_SAVE_MENU_STATE,
    PHASE_CLEANUP,
    PHASE_GRAPH_TOKEN,
    PHASE_HOME_SET,
    PHASE_NAV_MENU_STATE,
    PHASE_NAV_READ,
    PHASE_NAV_WRITE,
    PHASE_ORDER,
    PHASE_PAGE_CREATE,
    PHASE_PAGE_LIST,
    PHASE_PAGE_PUBLISH,
    PHASE_PAGE_UPDATE,
    PHASE_SHAREPOINT_TOKEN,
    PHASE_SITE_GUARD,
    PHASE_SITE_RESOLVE,
    SCRATCH_PAGE_PREFIX,
    STATUS_CONFIRMED,
    STATUS_FAILED,
    STATUS_NOT_REACHED,
    STATUS_PASSED,
    STATUS_REFUTED,
    STATUS_SKIPPED,
    VerifyOptions,
    build_signal,
    diagnose,
    header_summary,
    redact_text,
    redact_value,
    verify_tenant,
)

from .test_sharepoint_certificate_auth import combined_pem, write_pem

TENANT_ID = "11111111-1111-1111-1111-111111111111"
CLIENT_ID = "22222222-2222-2222-2222-222222222222"
SITE_URL = "https://example.sharepoint.com/sites/gov-scratch"
TOKEN_URL = f"https://login.microsoftonline.com/{TENANT_ID}/oauth2/v2.0/token"
SECRET_ENV = "SHAREPOINT_CLIENT_SECRET"
RUN_ID = "abc123def456"

SCRATCH_PAGE = f"{SCRATCH_PAGE_PREFIX}{RUN_ID}.aspx"

# A recognisable stand-in for real key material and a real access token, used to
# prove the report cannot carry either.
FAKE_ACCESS_TOKEN = (
    "eyJ0eXAiOiJKV1QiLCJhbGciOiJSUzI1NiJ9.eyJhcHBpZGFjciI6IjIifQ."
    "c2lnbmF0dXJlLXRoYXQtbXVzdC1uZXZlci1hcHBlYXI"
)


def b64url_decode(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def assertion_variant(assertion: str) -> str:
    """Name the assertion shape the credential actually produced."""
    header = json.loads(b64url_decode(assertion.split(".")[0]))
    has_sha1 = "x5t" in header
    has_sha256 = "x5t#S256" in header
    if has_sha1 and has_sha256:
        mode = THUMBPRINT_HEADERS_BOTH
    elif has_sha1:
        mode = THUMBPRINT_HEADERS_SHA1
    else:
        mode = THUMBPRINT_HEADERS_SHA256
    return f"{mode}/{header['alg']}"


class FakeResponse:
    def __init__(self, status_code=200, payload=None, headers=None, text=""):
        self.status_code = status_code
        self._payload = payload
        self.headers = headers or {}
        self.text = text

    def json(self):
        if self._payload is None:
            raise ValueError("response has no JSON body")
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


class FakeTenant:
    """Token endpoint, Graph pages, and SharePoint REST behind one transport.

    Every knob exists to drive one branch of the verifier: `reject_variants`
    drives the client-assertion probe, `require_digest` drives the form-digest
    probe, `menu_state_creates` drives the SaveMenuState probe, and `overrides`
    replaces the reply for a named operation so a permission failure can be
    injected at any point.
    """

    SITE_ID = "example.sharepoint.com,site-guid,web-guid"

    def __init__(
        self,
        *,
        pages=(),
        navigation=(),
        welcome_page="SitePages/Home.aspx",
        overrides=None,
        reject_variants=(),
        require_digest=False,
        menu_state_creates=True,
        token_payload=None,
    ):
        self.pages = [dict(entry) for entry in pages]
        self.navigation = [dict(node) for node in navigation]
        self.welcome_page = welcome_page
        self.overrides = dict(overrides or {})
        self.reject_variants = set(reject_variants)
        self.require_digest = require_digest
        self.menu_state_creates = menu_state_creates
        self.token_payload = token_payload

        self.events = []
        self.token_requests = []
        self.created_pages = []
        self.updated_pages = []
        self.published_pages = []
        self.deleted_pages = []
        self.created_nodes = []
        self.deleted_nodes = []
        self.menu_state_bodies = []
        self.home_page_writes = []
        self._next_page = 0
        self._next_node = 900

    # -- helpers ---------------------------------------------------------

    def _override(self, key):
        value = self.overrides.get(key)
        if isinstance(value, list):
            return value.pop(0) if value else None
        return value

    def _event(self, name, detail=None):
        self.events.append((name, detail))

    def event_names(self):
        return [name for name, _ in self.events]

    def write_events(self):
        return [
            name
            for name in self.event_names()
            if name
            in (
                "create_page",
                "update_page",
                "publish_page",
                "delete_page",
                "create_node",
                "delete_node",
                "save_menu_state",
                "set_home_page",
            )
        ]

    # -- transport -------------------------------------------------------

    def get(self, url, **kwargs):
        if "/_api/" in url:
            return self._rest_get(url, kwargs)
        if "/pages" in url:
            self._event("list_pages")
            override = self._override("list_pages")
            if override:
                return override
            return FakeResponse(
                200,
                {
                    "value": [
                        {
                            "id": entry["id"],
                            "name": entry["name"],
                            "title": entry.get("title", ""),
                            "webUrl": f"{SITE_URL}/SitePages/{entry['name']}",
                            "publishingState": {"level": entry.get("level", "published")},
                        }
                        for entry in self.pages
                    ]
                },
            )
        self._event("resolve_site")
        override = self._override("resolve_site")
        return override or FakeResponse(200, {"id": self.SITE_ID})

    def post(self, url, **kwargs):
        if url == TOKEN_URL:
            return self._token(kwargs.get("data") or {})
        if "/_api/" in url:
            return self._rest_post(url, kwargs)
        if url.endswith("/publish"):
            page_id = url.split("/pages/")[1].split("/")[0]
            self._event("publish_page", page_id)
            self.published_pages.append(page_id)
            return self._override("publish_page") or FakeResponse(204)
        if url.endswith("/pages"):
            body = kwargs.get("json") or {}
            self._event("create_page", body.get("name"))
            override = self._override("create_page")
            if override:
                return override
            self._next_page += 1
            page_id = f"page-{self._next_page}"
            self.created_pages.append(body)
            self.pages.append({"id": page_id, "name": body.get("name", "")})
            return FakeResponse(
                201,
                {
                    "id": page_id,
                    "name": body.get("name", ""),
                    "webUrl": f"{SITE_URL}/SitePages/{body.get('name', '')}",
                    "publishingState": {"level": "checkout"},
                },
            )
        raise AssertionError(f"unexpected POST {url}")

    def patch(self, url, **kwargs):
        page_id = url.split("/pages/")[1].split("/")[0]
        self._event("update_page", page_id)
        self.updated_pages.append((page_id, kwargs.get("json") or {}))
        return self._override("update_page") or FakeResponse(
            200, {"id": page_id, "publishingState": {"level": "draft"}}
        )

    def delete(self, url, **kwargs):
        page_id = url.rstrip("/").rsplit("/", 1)[-1]
        self._event("delete_page", page_id)
        override = self._override("delete_page")
        if override:
            return override
        self.deleted_pages.append(page_id)
        self.pages = [entry for entry in self.pages if entry["id"] != page_id]
        return FakeResponse(204)

    # -- token endpoint --------------------------------------------------

    def _token(self, data):
        self.token_requests.append(dict(data))
        override = self._override("token")
        if override:
            return override
        assertion = data.get("client_assertion", "")
        if assertion:
            variant = assertion_variant(assertion)
            if variant in self.reject_variants:
                return FakeResponse(
                    400,
                    {
                        "error": "invalid_client",
                        "error_description": (
                            "AADSTS700027: The certificate with identifier used to "
                            "sign the client assertion is not registered on "
                            f"application. Trace ID: trace-{variant}"
                        ),
                        "correlation_id": "corr-1",
                    },
                )
        payload = self.token_payload or {
            "access_token": FAKE_ACCESS_TOKEN,
            "expires_in": 3600,
        }
        return FakeResponse(200, payload)

    # -- SharePoint REST -------------------------------------------------

    def _rest_get(self, url, kwargs):
        if "$select=WelcomePage" in url:
            self._event("read_home_page")
            override = self._override("read_home_page")
            return override or FakeResponse(200, {"WelcomePage": self.welcome_page})
        if "/navigation/MenuState" in url:
            self._event("read_menu_state")
            override = self._override("read_menu_state")
            return override or FakeResponse(
                200,
                {
                    "StartingNodeKey": "1025",
                    "StartingNodeTitle": "Quick launch",
                    "SPSitePrefix": "/",
                    "SPWebPrefix": "/sites/gov-scratch",
                    "Nodes": [
                        {
                            "Key": str(node["Id"]),
                            "Title": node["Title"],
                            "SimpleUrl": node["Url"],
                            "NodeType": 0,
                            "IsDeleted": False,
                            "Nodes": [],
                        }
                        for node in self.navigation
                    ],
                },
            )
        if "/web/navigation/" in url:
            self._event("read_navigation")
            override = self._override("read_navigation")
            return override or FakeResponse(
                200, {"value": [dict(node) for node in self.navigation]}
            )
        raise AssertionError(f"unexpected REST GET {url}")

    def _rest_post(self, url, kwargs):
        headers = kwargs.get("headers") or {}
        body = kwargs.get("json")

        if url.endswith("/_api/contextinfo"):
            self._event("contextinfo")
            override = self._override("contextinfo")
            return override or FakeResponse(200, {"FormDigestValue": "digest-value"})

        if url.endswith("/_api/navigation/SaveMenuState"):
            self._event("save_menu_state")
            override = self._override("save_menu_state")
            if override:
                return override
            self.menu_state_bodies.append(body)
            if self.menu_state_creates:
                for node in (body or {}).get("menuState", {}).get("Nodes", []):
                    if node.get("Key") or node.get("IsDeleted"):
                        continue
                    self._next_node += 1
                    self.navigation.append(
                        {
                            "Id": self._next_node,
                            "Title": node["Title"],
                            "Url": node.get("SimpleUrl", ""),
                        }
                    )
            return FakeResponse(200, {"value": 0})

        if url.endswith("/_api/web/rootfolder"):
            self._event("set_home_page", (body or {}).get("WelcomePage"))
            override = self._override("set_home_page")
            if override:
                return override
            self.home_page_writes.append((dict(headers), body))
            self.welcome_page = (body or {}).get("WelcomePage", self.welcome_page)
            return FakeResponse(200, {})

        if "/web/navigation/" in url:
            if headers.get("X-HTTP-Method") == "DELETE":
                node_id = url.rsplit("(", 1)[-1].rstrip(")")
                self._event("delete_node", node_id)
                override = self._override("delete_node")
                if override:
                    return override
                self.deleted_nodes.append(node_id)
                self.navigation = [
                    node for node in self.navigation if str(node["Id"]) != node_id
                ]
                return FakeResponse(200, {})

            self._event("create_node", (body or {}).get("Title"))
            if self.require_digest and not headers.get("X-RequestDigest"):
                return FakeResponse(
                    403,
                    {
                        "error": {
                            "code": "-2130575251, Microsoft.SharePoint.SPException",
                            "message": {
                                "value": (
                                    "The security validation for this page is "
                                    "invalid and might be corrupted."
                                )
                            },
                        }
                    },
                )
            override = self._override("create_node")
            if override:
                return override
            self._next_node += 1
            self.created_nodes.append(body)
            self.navigation.append(
                {
                    "Id": self._next_node,
                    "Title": body["Title"],
                    "Url": body["Url"],
                }
            )
            return FakeResponse(201, {"d": {"Id": self._next_node}})

        raise AssertionError(f"unexpected REST POST {url}")


class VerifyBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.pem_bytes = combined_pem()
        self.pem = write_pem(self.root, "app.pem", self.pem_bytes)

    def cert_config(self, **overrides):
        config = {
            "tenant_id": TENANT_ID,
            "client_id": CLIENT_ID,
            "site_url": SITE_URL,
            "credential_type": "certificate",
            "certificate": {"private_key_path": str(self.pem)},
            "retry_delay_seconds": 0,
            "max_retries": 1,
        }
        config.update(overrides)
        return config

    def secret_config(self, **overrides):
        config = {
            "tenant_id": TENANT_ID,
            "client_id": CLIENT_ID,
            "site_url": SITE_URL,
            "credential_env_var": SECRET_ENV,
            "retry_delay_seconds": 0,
            "max_retries": 1,
        }
        config.update(overrides)
        return config

    def verify(self, tenant, *, config=None, **option_overrides):
        options = VerifyOptions(**option_overrides)
        return verify_tenant(
            target_config=config if config is not None else self.cert_config(),
            http_client=tenant,
            options=options,
            run_id=RUN_ID,
        )

    def phases(self, report):
        return {record["phase"]: record for record in report["phases"]}

    def assumptions(self, report):
        return {record["id"]: record for record in report["assumptions"]}


# -- phase sequencing -----------------------------------------------------


class PhaseSequencingTest(VerifyBase):
    def test_read_only_run_reaches_every_read_phase_and_writes_nothing(self):
        tenant = FakeTenant()
        report = self.verify(tenant)
        phases = self.phases(report)

        for name in (
            PHASE_GRAPH_TOKEN,
            PHASE_SHAREPOINT_TOKEN,
            PHASE_SITE_RESOLVE,
            PHASE_PAGE_LIST,
            PHASE_SITE_GUARD,
            PHASE_NAV_READ,
        ):
            with self.subTest(phase=name):
                self.assertEqual(phases[name]["status"], STATUS_PASSED)

        self.assertEqual(tenant.write_events(), [])
        self.assertEqual(tenant.created_pages, [])
        self.assertEqual(tenant.created_nodes, [])
        self.assertEqual(tenant.home_page_writes, [])

    def test_phases_are_reported_in_dependency_order(self):
        report = self.verify(FakeTenant(), write_enabled=True)
        reported = [record["phase"] for record in report["phases"]]
        expected = [name for name in PHASE_ORDER if name in set(reported)]
        self.assertEqual(reported, expected)

    def test_full_write_run_passes_every_phase(self):
        tenant = FakeTenant()
        report = self.verify(tenant, write_enabled=True)
        phases = self.phases(report)

        failed = [name for name, record in phases.items() if record["status"] != STATUS_PASSED]
        self.assertEqual(failed, [], report["errors"])
        self.assertTrue(report["ok"])
        self.assertEqual(report["exit_code"], 0)

    def test_write_run_creates_exactly_one_page(self):
        tenant = FakeTenant()
        self.verify(tenant, write_enabled=True)
        self.assertEqual(len(tenant.created_pages), 1)
        self.assertEqual(tenant.created_pages[0]["name"], SCRATCH_PAGE)
        self.assertEqual(len(tenant.published_pages), 1)
        self.assertEqual(len(tenant.updated_pages), 1)

    def test_scratch_page_avoids_the_governance_namespace(self):
        tenant = FakeTenant()
        self.verify(tenant, write_enabled=True)
        name = tenant.created_pages[0]["name"]
        self.assertTrue(name.startswith(SCRATCH_PAGE_PREFIX))
        self.assertFalse(name.startswith("gov-"))
        self.assertIn(RUN_ID, name)

    def test_a_failed_read_phase_stops_the_dependent_phases_cleanly(self):
        tenant = FakeTenant(
            overrides={"list_pages": FakeResponse(403, {"error": {"code": "accessDenied"}})}
        )
        report = self.verify(tenant, write_enabled=True)
        phases = self.phases(report)

        self.assertEqual(phases[PHASE_PAGE_LIST]["status"], STATUS_FAILED)
        self.assertEqual(phases[PHASE_SITE_GUARD]["status"], STATUS_NOT_REACHED)
        self.assertEqual(phases[PHASE_PAGE_CREATE]["status"], STATUS_NOT_REACHED)
        self.assertIn("page-list", phases[PHASE_PAGE_CREATE]["detail"])
        self.assertEqual(tenant.created_pages, [])

    def test_a_page_create_failure_does_not_attempt_publish_or_update(self):
        tenant = FakeTenant(
            overrides={"create_page": FakeResponse(403, {"error": {"code": "accessDenied"}})}
        )
        report = self.verify(tenant, write_enabled=True)
        phases = self.phases(report)

        self.assertEqual(phases[PHASE_PAGE_CREATE]["status"], STATUS_FAILED)
        self.assertEqual(phases[PHASE_PAGE_PUBLISH]["status"], STATUS_NOT_REACHED)
        self.assertEqual(phases[PHASE_PAGE_UPDATE]["status"], STATUS_NOT_REACHED)
        self.assertEqual(tenant.published_pages, [])

    def test_navigation_phases_still_run_when_pages_are_denied(self):
        """The two surfaces are independent, so one refusal must not hide the other."""
        tenant = FakeTenant(
            overrides={"create_page": FakeResponse(403, {"error": {"code": "accessDenied"}})}
        )
        report = self.verify(tenant, write_enabled=True)
        phases = self.phases(report)

        self.assertEqual(phases[PHASE_NAV_READ]["status"], STATUS_PASSED)
        # The navigation write points at the scratch page, which does not exist.
        self.assertEqual(phases[PHASE_NAV_WRITE]["status"], STATUS_NOT_REACHED)


# -- the write opt-in -----------------------------------------------------


class WriteOptInTest(VerifyBase):
    def test_write_phases_are_skipped_and_name_the_flag(self):
        report = self.verify(FakeTenant())
        phases = self.phases(report)

        for name in (
            PHASE_PAGE_CREATE,
            PHASE_PAGE_PUBLISH,
            PHASE_PAGE_UPDATE,
            PHASE_NAV_WRITE,
            PHASE_NAV_MENU_STATE,
            PHASE_HOME_SET,
        ):
            with self.subTest(phase=name):
                self.assertEqual(phases[name]["status"], STATUS_SKIPPED)
                self.assertTrue(phases[name]["writes"])
                self.assertIn("--write", phases[name]["detail"])

    def test_read_only_run_is_reported_as_a_dry_run(self):
        report = self.verify(FakeTenant())
        self.assertTrue(report["dry_run"])
        self.assertFalse(report["options"]["write_enabled"])

    def test_write_only_assumptions_are_not_reached_read_only(self):
        report = self.verify(FakeTenant())
        assumptions = self.assumptions(report)

        for identifier in (
            A_REQUEST_DIGEST,
            A_SAVE_MENU_STATE,
            A_ROOTFOLDER_MERGE,
            A_GRAPH_PAGE_WRITE,
        ):
            with self.subTest(assumption=identifier):
                self.assertEqual(assumptions[identifier]["status"], STATUS_NOT_REACHED)
                self.assertTrue(
                    any("--write" in line for line in assumptions[identifier]["evidence"]),
                    assumptions[identifier]["evidence"],
                )

    def test_read_only_run_needs_no_cleanup(self):
        report = self.verify(FakeTenant())
        phases = self.phases(report)
        self.assertEqual(phases[PHASE_CLEANUP]["status"], STATUS_PASSED)
        self.assertFalse(report["scratch"]["manual_cleanup_required"])
        self.assertEqual(report["scratch"]["page_id"], "")


# -- the content guard ----------------------------------------------------


class SiteGuardTest(VerifyBase):
    def governance_site(self):
        return FakeTenant(
            pages=[
                {"id": "p-1", "name": "gov-index.aspx"},
                {"id": "p-2", "name": "gov-standards.aspx"},
            ]
        )

    def test_a_site_holding_governance_pages_refuses_writes(self):
        tenant = self.governance_site()
        report = self.verify(tenant, write_enabled=True)
        phases = self.phases(report)

        self.assertEqual(phases[PHASE_SITE_GUARD]["status"], STATUS_FAILED)
        self.assertIn("page_name_prefix", phases[PHASE_SITE_GUARD]["detail"])
        self.assertEqual(phases[PHASE_PAGE_CREATE]["status"], STATUS_NOT_REACHED)
        self.assertEqual(tenant.write_events(), [])

    def test_the_guard_lists_the_pages_it_is_protecting(self):
        report = self.verify(self.governance_site(), write_enabled=True)
        error = self.phases(report)[PHASE_SITE_GUARD]["error"]
        self.assertEqual(
            error["details"]["governance_pages"],
            ["gov-index.aspx", "gov-standards.aspx"],
        )

    def test_a_crowded_site_refuses_writes(self):
        tenant = FakeTenant(
            pages=[{"id": f"p-{i}", "name": f"Page{i}.aspx"} for i in range(30)]
        )
        report = self.verify(tenant, write_enabled=True, max_existing_pages=25)
        self.assertEqual(self.phases(report)[PHASE_SITE_GUARD]["status"], STATUS_FAILED)
        self.assertEqual(tenant.write_events(), [])

    def test_leftover_scratch_pages_fail_the_guard_and_are_named(self):
        tenant = FakeTenant(
            pages=[{"id": "old-1", "name": f"{SCRATCH_PAGE_PREFIX}999999999999.aspx"}]
        )
        report = self.verify(tenant, write_enabled=True)
        guard = self.phases(report)[PHASE_SITE_GUARD]

        self.assertEqual(guard["status"], STATUS_FAILED)
        leftovers = report["scratch"]["leftover_scratch_pages"]
        self.assertEqual(leftovers[0]["page_name"], f"{SCRATCH_PAGE_PREFIX}999999999999.aspx")
        self.assertEqual(leftovers[0]["page_id"], "old-1")

    def test_the_guard_can_be_overridden_deliberately(self):
        tenant = self.governance_site()
        report = self.verify(tenant, write_enabled=True, allow_populated_site=True)
        guard = self.phases(report)[PHASE_SITE_GUARD]

        self.assertEqual(guard["status"], STATUS_PASSED)
        self.assertTrue(guard["evidence"]["guard_overridden"])
        self.assertTrue(guard["evidence"]["overridden_blockers"])
        self.assertEqual(len(tenant.created_pages), 1)

    def test_the_guard_runs_read_only_too_so_a_dry_run_reports_it(self):
        report = self.verify(self.governance_site())
        self.assertEqual(self.phases(report)[PHASE_SITE_GUARD]["status"], STATUS_FAILED)

    def test_a_name_collision_is_refused_rather_than_adopted(self):
        tenant = FakeTenant(pages=[{"id": "p-1", "name": SCRATCH_PAGE}])
        report = self.verify(tenant, write_enabled=True)
        guard = self.phases(report)[PHASE_SITE_GUARD]

        self.assertEqual(guard["status"], STATUS_FAILED)
        self.assertIn("will not adopt a page it did not create", guard["detail"])
        self.assertEqual(tenant.created_pages, [])


# -- cleanup --------------------------------------------------------------


class CleanupTest(VerifyBase):
    def test_cleanup_removes_the_page_the_nodes_and_the_home_page_change(self):
        tenant = FakeTenant()
        report = self.verify(tenant, write_enabled=True)

        self.assertEqual(self.phases(report)[PHASE_CLEANUP]["status"], STATUS_PASSED)
        self.assertEqual(tenant.deleted_pages, ["page-1"])
        self.assertEqual(tenant.welcome_page, "SitePages/Home.aspx")
        self.assertEqual(tenant.navigation, [])
        self.assertFalse(report["scratch"]["manual_cleanup_required"])

    def test_the_home_page_is_restored_before_the_page_it_points_at_is_deleted(self):
        tenant = FakeTenant()
        self.verify(tenant, write_enabled=True)
        names = tenant.event_names()

        restore = max(
            index
            for index, (name, detail) in enumerate(tenant.events)
            if name == "set_home_page" and detail == "SitePages/Home.aspx"
        )
        self.assertLess(restore, names.index("delete_page"))

    def test_cleanup_runs_after_a_mid_run_failure(self):
        tenant = FakeTenant(
            overrides={"update_page": FakeResponse(403, {"error": {"code": "accessDenied"}})}
        )
        report = self.verify(tenant, write_enabled=True)

        self.assertEqual(self.phases(report)[PHASE_PAGE_UPDATE]["status"], STATUS_FAILED)
        self.assertEqual(self.phases(report)[PHASE_CLEANUP]["status"], STATUS_PASSED)
        self.assertEqual(tenant.deleted_pages, ["page-1"])

    def test_cleanup_runs_after_a_navigation_failure(self):
        tenant = FakeTenant(
            overrides={
                "create_node": FakeResponse(
                    403, {"error": {"code": "AccessDenied", "message": {"value": "denied"}}}
                )
            }
        )
        report = self.verify(tenant, write_enabled=True)

        self.assertEqual(self.phases(report)[PHASE_NAV_WRITE]["status"], STATUS_FAILED)
        self.assertEqual(tenant.deleted_pages, ["page-1"])
        self.assertFalse(report["scratch"]["manual_cleanup_required"])

    def test_a_failed_cleanup_names_the_page_to_delete_by_hand(self):
        tenant = FakeTenant(
            overrides={"delete_page": FakeResponse(403, {"error": {"code": "accessDenied"}})}
        )
        report = self.verify(tenant, write_enabled=True)

        cleanup = self.phases(report)[PHASE_CLEANUP]
        self.assertEqual(cleanup["status"], STATUS_FAILED)
        self.assertIn("CLEANUP INCOMPLETE", cleanup["detail"])
        self.assertTrue(report["scratch"]["manual_cleanup_required"])
        self.assertEqual(report["exit_code"], 2)

        outstanding = report["scratch"]["manual_cleanup"]
        page = next(item for item in outstanding if item["what"] == "scratch site page")
        self.assertEqual(page["page_name"], SCRATCH_PAGE)
        self.assertEqual(page["page_id"], "page-1")
        self.assertIn("SitePages", page["web_url"])
        self.assertIn("Site Pages", page["how"])

    def test_a_failed_home_page_restore_names_the_value_to_put_back(self):
        tenant = FakeTenant(
            welcome_page="SitePages/Home.aspx",
            overrides={
                "set_home_page": [
                    None,  # the verification write succeeds
                    FakeResponse(403, {"error": {"code": "AccessDenied"}}),
                ]
            },
        )
        report = self.verify(tenant, write_enabled=True)

        outstanding = report["scratch"]["manual_cleanup"]
        home = next(item for item in outstanding if item["what"] == "site home page")
        self.assertEqual(home["restore_to"], "SitePages/Home.aspx")
        self.assertEqual(report["exit_code"], 2)
        # The page is still deleted: one failed step must not abandon the rest.
        self.assertEqual(tenant.deleted_pages, ["page-1"])

    def test_keep_scratch_page_reports_everything_as_outstanding(self):
        tenant = FakeTenant()
        report = self.verify(tenant, write_enabled=True, keep_scratch_page=True)

        cleanup = self.phases(report)[PHASE_CLEANUP]
        self.assertEqual(cleanup["status"], STATUS_FAILED)
        self.assertIn("CLEANUP SKIPPED", cleanup["detail"])
        self.assertEqual(tenant.deleted_pages, [])
        self.assertEqual(report["exit_code"], 2)
        kinds = {item["what"] for item in report["scratch"]["manual_cleanup"]}
        self.assertEqual(
            kinds, {"site home page", "navigation node", "scratch site page"}
        )

    def test_cleanup_deletes_only_the_nodes_this_run_created(self):
        tenant = FakeTenant(
            navigation=[
                {"Id": 1, "Title": "Documents", "Url": "/sites/gov-scratch/Shared Documents"}
            ]
        )
        self.verify(tenant, write_enabled=True)
        self.assertEqual([node["Title"] for node in tenant.navigation], ["Documents"])
        self.assertTrue(tenant.deleted_nodes)


# -- assumptions the tool settles by trying both candidates --------------


class ClientAssertionProbeTest(VerifyBase):
    def test_the_configured_shape_is_tried_first_and_confirms_the_assumption(self):
        tenant = FakeTenant()
        report = self.verify(tenant)

        self.assertEqual(len(tenant.token_requests), 2)  # one per audience
        assumption = self.assumptions(report)[A_CLIENT_ASSERTION]
        self.assertEqual(assumption["status"], STATUS_CONFIRMED)
        self.assertEqual(assumption["answer"], "both/RS256")
        self.assertEqual(report["assertion_variants_tried"], [{"variant": "both/RS256", "accepted": True}])

    def test_a_rejected_default_falls_back_and_reports_the_working_shape(self):
        tenant = FakeTenant(reject_variants=("both/RS256",))
        report = self.verify(tenant)

        assumption = self.assumptions(report)[A_CLIENT_ASSERTION]
        self.assertEqual(assumption["status"], STATUS_REFUTED)
        self.assertEqual(assumption["answer"], f"{THUMBPRINT_HEADERS_SHA1}/RS256")
        self.assertEqual(
            assumption["recommended_config"],
            {
                "certificate": {
                    "assertion_thumbprint_headers": THUMBPRINT_HEADERS_SHA1,
                    "assertion_algorithm": "RS256",
                }
            },
        )
        self.assertEqual(self.phases(report)[PHASE_GRAPH_TOKEN]["status"], STATUS_PASSED)
        self.assertEqual(report["exit_code"], 1)

    def test_the_learn_documented_shape_is_among_the_candidates(self):
        tenant = FakeTenant(
            reject_variants=("both/RS256", f"{THUMBPRINT_HEADERS_SHA1}/RS256")
        )
        report = self.verify(tenant)
        self.assertEqual(
            self.assumptions(report)[A_CLIENT_ASSERTION]["answer"],
            f"{THUMBPRINT_HEADERS_SHA256}/PS256",
        )

    def test_when_no_shape_works_the_phase_fails_with_the_aadsts_code(self):
        tenant = FakeTenant(
            reject_variants=(
                "both/RS256",
                "both/PS256",
                f"{THUMBPRINT_HEADERS_SHA1}/RS256",
                f"{THUMBPRINT_HEADERS_SHA256}/PS256",
            )
        )
        report = self.verify(tenant)
        phase = self.phases(report)[PHASE_GRAPH_TOKEN]

        self.assertEqual(phase["status"], STATUS_FAILED)
        self.assertEqual(phase["error"]["details"]["aadsts_codes"], ["AADSTS700027"])
        self.assertEqual(
            self.assumptions(report)[A_CLIENT_ASSERTION]["status"], STATUS_REFUTED
        )
        self.assertEqual(len(report["assertion_variants_tried"]), 4)

    def test_a_configured_non_default_shape_is_not_reported_as_a_change(self):
        tenant = FakeTenant(reject_variants=("both/RS256",))
        report = self.verify(
            tenant,
            config=self.cert_config(
                certificate={
                    "private_key_path": str(self.pem),
                    "assertion_thumbprint_headers": THUMBPRINT_HEADERS_SHA1,
                }
            ),
        )
        assumption = self.assumptions(report)[A_CLIENT_ASSERTION]
        self.assertEqual(assumption["status"], STATUS_CONFIRMED)
        self.assertEqual(assumption["answer"], f"{THUMBPRINT_HEADERS_SHA1}/RS256")

    def test_the_loaded_certificate_thumbprint_is_reported_for_comparison(self):
        report = self.verify(FakeTenant())
        self.assertRegex(report["certificate_sha1"], r"^[0-9A-F]{40}$")


class FormDigestProbeTest(VerifyBase):
    def test_a_write_accepted_without_the_digest_settles_it_as_redundant(self):
        tenant = FakeTenant(require_digest=False)
        report = self.verify(tenant, write_enabled=True)
        assumption = self.assumptions(report)[A_REQUEST_DIGEST]

        self.assertEqual(assumption["status"], STATUS_CONFIRMED)
        self.assertEqual(assumption["answer"], "not required")
        self.assertEqual(report["form_digest"], "not required")

    def test_a_write_refused_without_the_digest_settles_it_as_required(self):
        tenant = FakeTenant(require_digest=True)
        report = self.verify(tenant, write_enabled=True)
        assumption = self.assumptions(report)[A_REQUEST_DIGEST]

        self.assertEqual(assumption["status"], STATUS_CONFIRMED)
        self.assertEqual(assumption["answer"], "required")
        attempts = self.phases(report)[PHASE_NAV_WRITE]["evidence"]["attempts"]
        self.assertEqual(
            [(entry["digest_sent"], entry["accepted"]) for entry in attempts],
            [(False, False), (True, True)],
        )

    def test_the_first_attempt_really_omits_the_digest_header(self):
        """The probe is only meaningful if the header is genuinely absent."""
        report = self.verify(FakeTenant(), write_enabled=True)
        creates = [
            entry
            for entry in report["http_calls"]
            if entry["method"] == "POST"
            and entry["url"].endswith("/_api/web/navigation/quicklaunch")
        ]
        self.assertTrue(creates)
        self.assertEqual(creates[0]["headers"]["x_request_digest"], "absent")

    def test_the_retry_does_send_the_digest_header(self):
        report = self.verify(FakeTenant(require_digest=True), write_enabled=True)
        creates = [
            entry
            for entry in report["http_calls"]
            if entry["method"] == "POST"
            and entry["url"].endswith("/_api/web/navigation/quicklaunch")
        ]
        self.assertEqual(
            [entry["headers"]["x_request_digest"] for entry in creates[:2]],
            ["absent", "present"],
        )


class MenuStateProbeTest(VerifyBase):
    def test_a_verified_read_back_confirms_save_menu_state_creates_nodes(self):
        tenant = FakeTenant(menu_state_creates=True)
        report = self.verify(tenant, write_enabled=True)
        assumption = self.assumptions(report)[A_SAVE_MENU_STATE]

        self.assertEqual(assumption["status"], STATUS_CONFIRMED)
        self.assertEqual(assumption["answer"], "creates keyless nodes")
        self.assertEqual(len(tenant.menu_state_bodies), 1)

    def test_a_silent_no_op_refutes_it_despite_a_success_status(self):
        tenant = FakeTenant(menu_state_creates=False)
        report = self.verify(tenant, write_enabled=True)
        assumption = self.assumptions(report)[A_SAVE_MENU_STATE]

        self.assertEqual(assumption["status"], STATUS_REFUTED)
        self.assertEqual(assumption["answer"], "does not create keyless nodes")
        self.assertEqual(assumption["recommended_config"], {"navigation_api": "nodes"})
        self.assertEqual(
            self.phases(report)[PHASE_NAV_MENU_STATE]["status"], STATUS_PASSED
        )

    def test_the_probe_marks_nothing_existing_as_deleted(self):
        tenant = FakeTenant(
            navigation=[
                {"Id": 1, "Title": "Documents", "Url": "/sites/gov-scratch/Shared Documents"}
            ]
        )
        self.verify(tenant, write_enabled=True)
        nodes = tenant.menu_state_bodies[0]["menuState"]["Nodes"]
        self.assertFalse(any(node.get("IsDeleted") for node in nodes))

    def test_it_can_be_skipped(self):
        tenant = FakeTenant()
        report = self.verify(tenant, write_enabled=True, include_menu_state=False)

        self.assertEqual(
            self.phases(report)[PHASE_NAV_MENU_STATE]["status"], STATUS_SKIPPED
        )
        self.assertEqual(
            self.assumptions(report)[A_SAVE_MENU_STATE]["status"], STATUS_SKIPPED
        )
        self.assertEqual(tenant.menu_state_bodies, [])


class HomePageProbeTest(VerifyBase):
    def test_a_verified_read_back_confirms_the_merge(self):
        tenant = FakeTenant()
        report = self.verify(tenant, write_enabled=True)
        assumption = self.assumptions(report)[A_ROOTFOLDER_MERGE]

        self.assertEqual(assumption["status"], STATUS_CONFIRMED)
        self.assertEqual(assumption["answer"], "accepted and effective")
        headers, body = tenant.home_page_writes[0]
        self.assertEqual(headers["X-HTTP-Method"], "MERGE")
        self.assertEqual(body["WelcomePage"], f"SitePages/{SCRATCH_PAGE}")

    def test_an_accepted_but_ineffective_merge_is_refuted(self):
        class Stubborn(FakeTenant):
            def _rest_post(self, url, kwargs):
                if url.endswith("/_api/web/rootfolder"):
                    self._event("set_home_page", (kwargs.get("json") or {}).get("WelcomePage"))
                    return FakeResponse(200, {})
                return super()._rest_post(url, kwargs)

        tenant = Stubborn()
        report = self.verify(tenant, write_enabled=True)
        assumption = self.assumptions(report)[A_ROOTFOLDER_MERGE]

        self.assertEqual(assumption["status"], STATUS_REFUTED)
        self.assertEqual(assumption["answer"], "accepted but ineffective")
        self.assertEqual(assumption["recommended_config"], {"set_home_page": False})

    def test_it_can_be_skipped(self):
        tenant = FakeTenant()
        report = self.verify(tenant, write_enabled=True, include_home_page=False)

        self.assertEqual(self.phases(report)[PHASE_HOME_SET]["status"], STATUS_SKIPPED)
        self.assertEqual(tenant.home_page_writes, [])
        self.assertEqual(
            self.assumptions(report)[A_ROOTFOLDER_MERGE]["status"], STATUS_SKIPPED
        )

    def test_an_unreadable_home_page_is_never_overwritten(self):
        tenant = FakeTenant(
            overrides={"read_home_page": FakeResponse(500, {"error": {"code": "x"}})}
        )
        report = self.verify(tenant, write_enabled=True)

        self.assertEqual(
            self.phases(report)[PHASE_HOME_SET]["status"], STATUS_NOT_REACHED
        )
        self.assertEqual(tenant.home_page_writes, [])


# -- client secret ---------------------------------------------------------


class ClientSecretTest(VerifyBase):
    def run_with_secret(self, tenant, **options):
        with mock.patch.dict(os.environ, {SECRET_ENV: "s3cret-value"}):
            return self.verify(tenant, config=self.secret_config(), **options)

    def test_graph_phases_work_and_rest_phases_are_skipped_with_the_reason(self):
        tenant = FakeTenant()
        report = self.run_with_secret(tenant, write_enabled=True)
        phases = self.phases(report)

        self.assertEqual(phases[PHASE_GRAPH_TOKEN]["status"], STATUS_PASSED)
        self.assertEqual(phases[PHASE_PAGE_CREATE]["status"], STATUS_PASSED)
        self.assertEqual(phases[PHASE_SHAREPOINT_TOKEN]["status"], STATUS_SKIPPED)
        self.assertIn("client_secret", phases[PHASE_SHAREPOINT_TOKEN]["detail"])
        self.assertIn("certificate", phases[PHASE_SHAREPOINT_TOKEN]["detail"])
        self.assertEqual(phases[PHASE_NAV_READ]["status"], STATUS_NOT_REACHED)

    def test_rest_assumptions_are_skipped_not_refuted(self):
        report = self.run_with_secret(FakeTenant(), write_enabled=True)
        assumptions = self.assumptions(report)

        for identifier in (
            A_REQUEST_DIGEST,
            A_SAVE_MENU_STATE,
            A_REST_SITE_ROLE,
            A_ROOTFOLDER_MERGE,
        ):
            with self.subTest(assumption=identifier):
                self.assertEqual(assumptions[identifier]["status"], STATUS_SKIPPED)
                self.assertTrue(
                    any(
                        "certificate" in line
                        for line in assumptions[identifier]["evidence"]
                    )
                )

    def test_the_assertion_assumption_is_not_applicable(self):
        report = self.run_with_secret(FakeTenant())
        assumption = self.assumptions(report)[A_CLIENT_ASSERTION]
        self.assertEqual(assumption["status"], STATUS_SKIPPED)
        self.assertIn("client_secret", " ".join(assumption["evidence"]))

    def test_page_assumptions_are_still_settled(self):
        report = self.run_with_secret(FakeTenant(), write_enabled=True)
        self.assertEqual(
            self.assumptions(report)[A_GRAPH_PAGE_WRITE]["status"], STATUS_CONFIRMED
        )
        self.assertEqual(report["exit_code"], 0)

    def test_no_rest_call_is_attempted_without_a_certificate(self):
        tenant = FakeTenant()
        self.run_with_secret(tenant, write_enabled=True)
        self.assertNotIn("read_navigation", tenant.event_names())
        self.assertNotIn("contextinfo", tenant.event_names())


# -- error signature to diagnosis ----------------------------------------


class DiagnosisMappingTest(unittest.TestCase):
    def signature(self, *, phase, code="", message="", details=None, listing=False):
        error = {"code": code, "message": message, "details": details or {}}
        return diagnose(
            build_signal(
                phase=phase, error=error, page_listing_succeeded=listing
            )
        )

    def test_aadsts700027_points_at_the_assertion_header(self):
        found = self.signature(
            phase=PHASE_GRAPH_TOKEN,
            code="sharepoint_auth_error",
            message="Failed to acquire an app-only token.",
            details={"aadsts_codes": ["AADSTS700027"], "status_code": 400},
        )
        self.assertEqual(found.key, "entra_certificate_not_found")
        self.assertEqual(found.assumption_id, A_CLIENT_ASSERTION)
        self.assertEqual(
            found.recommended_config,
            {"certificate": {"assertion_thumbprint_headers": THUMBPRINT_HEADERS_SHA1}},
        )
        self.assertTrue(any("sha1" in item for item in found.remedy))

    def test_an_invalid_secret_is_not_blamed_on_an_assumption(self):
        found = self.signature(
            phase=PHASE_GRAPH_TOKEN,
            message="AADSTS7000215: Invalid client secret provided.",
            details={"status_code": 401},
        )
        self.assertEqual(found.key, "entra_secret_invalid")
        self.assertEqual(found.assumption_id, "")

    def test_unsupported_app_only_token_points_at_the_credential_type(self):
        found = self.signature(
            phase=PHASE_NAV_READ,
            code="sharepoint_rest_error",
            message="SharePoint rejected the token.",
            details={"rest_message": "Unsupported app only token.", "status_code": 401},
        )
        self.assertEqual(found.key, "sharepoint_rest_needs_certificate")
        self.assertEqual(found.assumption_id, A_REST_SITE_ROLE)
        self.assertIn("appidacr=1", found.finding)

    def test_a_page_write_denied_after_a_successful_listing_names_the_escalation(self):
        found = self.signature(
            phase=PHASE_PAGE_CREATE,
            code="sharepoint_permission_error",
            message="The tenant refused to create page.",
            details={"status_code": 403},
            listing=True,
        )
        self.assertEqual(found.key, "graph_page_content_denied")
        self.assertEqual(found.assumption_id, A_GRAPH_PAGE_WRITE)
        self.assertTrue(any("Sites.ReadWrite.All" in item for item in found.remedy))
        self.assertTrue(any("write" in item for item in found.remedy))
        # The fix is a grant in Entra, so there is nothing to change in config.
        # recommended_config carries config fields only, never prose.
        self.assertEqual(found.recommended_config, {})

    def test_recommended_config_never_carries_prose(self):
        """Every fragment must be pasteable into the config, not read as advice."""
        allowed = {
            "navigation_api",
            "navigation_location",
            "set_home_page",
            "credential_type",
            "certificate",
            "assertion_algorithm",
            "assertion_thumbprint_headers",
        }
        for signature in ERROR_SIGNATURES:
            with self.subTest(signature=signature.key):
                for key, value in signature.recommended_config.items():
                    self.assertIn(key, allowed)
                    if isinstance(value, dict):
                        for nested in value:
                            self.assertIn(nested, allowed)

    def test_a_denied_listing_does_not_recommend_escalation(self):
        found = self.signature(
            phase=PHASE_PAGE_LIST,
            code="sharepoint_permission_error",
            message="The tenant refused to list pages.",
            details={"status_code": 403},
        )
        self.assertEqual(found.key, "graph_page_listing_denied")
        self.assertFalse(found.refutes)
        self.assertTrue(any("Do not escalate" in item for item in found.remedy))

    def test_a_digest_rejection_settles_rather_than_refutes(self):
        found = self.signature(
            phase=PHASE_NAV_WRITE,
            code="sharepoint_rest_error",
            message="SharePoint refused to add the link.",
            details={
                "rest_message": "The security validation for this page is invalid.",
                "status_code": 403,
            },
        )
        self.assertEqual(found.key, "sharepoint_rest_digest_required")
        self.assertEqual(found.assumption_id, A_REQUEST_DIGEST)
        self.assertFalse(found.refutes)

    def test_a_bare_navigation_403_points_at_the_sharepoint_grant(self):
        found = self.signature(
            phase=PHASE_NAV_WRITE,
            code="sharepoint_rest_error",
            message="SharePoint refused the write.",
            details={"rest_code": "AccessDenied", "status_code": 403},
        )
        self.assertEqual(found.key, "rest_navigation_denied")
        self.assertEqual(found.assumption_id, A_REST_SITE_ROLE)
        self.assertTrue(any("FullControl" in item for item in found.remedy))

    def test_a_rejected_rootfolder_merge_points_at_the_home_page_assumption(self):
        found = self.signature(
            phase=PHASE_HOME_SET,
            code="sharepoint_rest_error",
            message="SharePoint refused to set the site home page.",
            details={"status_code": 400},
        )
        self.assertEqual(found.key, "rest_rootfolder_merge_rejected")
        self.assertEqual(found.assumption_id, A_ROOTFOLDER_MERGE)
        self.assertEqual(found.recommended_config, {"set_home_page": False})

    def test_a_rejected_menu_state_recommends_the_node_collection(self):
        found = self.signature(
            phase=PHASE_NAV_MENU_STATE,
            code="sharepoint_rest_error",
            message="SharePoint refused to save the menu state.",
            details={"status_code": 500},
        )
        self.assertEqual(found.key, "menu_state_rejected")
        self.assertEqual(found.recommended_config, {"navigation_api": "nodes"})

    def test_throttling_is_not_mapped_to_an_assumption(self):
        found = self.signature(
            phase=PHASE_PAGE_CREATE,
            message="Microsoft Graph refused to create page.",
            details={"status_code": 429},
            listing=True,
        )
        self.assertEqual(found.key, "throttled")
        self.assertEqual(found.assumption_id, "")

    def test_a_transport_failure_claims_nothing_about_the_tenant(self):
        found = self.signature(
            phase=PHASE_SITE_RESOLVE,
            message="Could not reach Microsoft Graph.",
            details={"reason": "transport_error"},
        )
        self.assertEqual(found.key, "transport_error")

    def test_an_unrecognised_failure_is_reported_without_a_diagnosis(self):
        self.assertIsNone(
            self.signature(
                phase=PHASE_SITE_RESOLVE,
                message="Something entirely new happened.",
                details={"status_code": 418},
            )
        )

    def test_the_diagnosis_reaches_the_report(self):
        tenant = FakeTenant(
            overrides={
                "create_page": FakeResponse(
                    403, {"error": {"code": "accessDenied", "message": "no"}}
                )
            }
        )
        with tempfile.TemporaryDirectory() as tmp:
            pem = write_pem(Path(tmp), "app.pem", combined_pem())
            report = verify_tenant(
                target_config={
                    "tenant_id": TENANT_ID,
                    "client_id": CLIENT_ID,
                    "site_url": SITE_URL,
                    "credential_type": "certificate",
                    "certificate": {"private_key_path": str(pem)},
                    "retry_delay_seconds": 0,
                    "max_retries": 1,
                },
                http_client=tenant,
                options=VerifyOptions(write_enabled=True),
                run_id=RUN_ID,
            )

        phase = next(
            record for record in report["phases"] if record["phase"] == PHASE_PAGE_CREATE
        )
        self.assertEqual(phase["diagnosis"]["signature"], "graph_page_content_denied")
        assumption = next(
            record
            for record in report["assumptions"]
            if record["id"] == A_GRAPH_PAGE_WRITE
        )
        self.assertEqual(assumption["status"], STATUS_REFUTED)
        self.assertIn("Sites.ReadWrite.All", " ".join(assumption["remedy"]))


# -- secret containment ---------------------------------------------------


class RedactionTest(VerifyBase):
    def test_a_pem_block_is_replaced(self):
        text = f"before {combined_pem().decode('ascii')} after"
        cleaned = redact_text(text)
        self.assertNotIn("BEGIN PRIVATE KEY", cleaned)
        self.assertIn("[redacted private key]", cleaned)

    def test_a_bearer_header_value_is_replaced(self):
        self.assertEqual(
            redact_text(f"Authorization: Bearer {FAKE_ACCESS_TOKEN}"),
            "Authorization: Bearer [redacted]",
        )

    def test_a_bare_jwt_is_replaced(self):
        self.assertEqual(redact_text(FAKE_ACCESS_TOKEN), "[redacted token]")

    def test_a_site_url_is_not_mistaken_for_a_token(self):
        self.assertEqual(redact_text(SITE_URL), SITE_URL)
        self.assertEqual(
            redact_text("https://graph.microsoft.com/v1.0/sites/x"),
            "https://graph.microsoft.com/v1.0/sites/x",
        )

    def test_sensitive_keys_are_replaced_whatever_the_value(self):
        redacted = redact_value(
            {
                "Authorization": "Bearer abc",
                "client_secret": "s3cret",
                "X-RequestDigest": "0x1234",
                "site_url": SITE_URL,
            }
        )
        self.assertEqual(redacted["Authorization"], "[redacted]")
        self.assertEqual(redacted["client_secret"], "[redacted]")
        self.assertEqual(redacted["X-RequestDigest"], "[redacted]")
        self.assertEqual(redacted["site_url"], SITE_URL)

    def test_header_summary_reports_presence_not_value(self):
        summary = header_summary(
            {
                "Authorization": f"Bearer {FAKE_ACCESS_TOKEN}",
                "X-RequestDigest": "0xABCDEF",
                "Content-Type": "application/json;odata=verbose",
                "X-HTTP-Method": "MERGE",
            }
        )
        self.assertEqual(summary["authorization"], "bearer present")
        self.assertEqual(summary["x_request_digest"], "present")
        self.assertEqual(summary["Content-Type"], "application/json;odata=verbose")
        self.assertEqual(summary["X-HTTP-Method"], "MERGE")
        self.assertNotIn("Authorization", summary)
        self.assertNotIn("X-RequestDigest", summary)
        self.assertNotIn(FAKE_ACCESS_TOKEN, json.dumps(summary))

    def assert_clean(self, serialized):
        key_body = "".join(
            self.pem_bytes.decode("ascii")
            .split("-----BEGIN PRIVATE KEY-----")[1]
            .split("-----END PRIVATE KEY-----")[0]
            .split()
        )
        self.assertNotIn("-----BEGIN PRIVATE KEY-----", serialized)
        self.assertNotIn(key_body[:64], serialized)
        self.assertNotIn(FAKE_ACCESS_TOKEN, serialized)
        self.assertNotIn("digest-value", serialized)

    def test_a_successful_report_carries_no_credential_material(self):
        report = self.verify(FakeTenant(), write_enabled=True)
        self.assert_clean(json.dumps(report))

    def test_an_http_log_carries_no_credential_material(self):
        report = self.verify(FakeTenant(), write_enabled=True)
        self.assertTrue(report["http_calls"])
        serialized = json.dumps(report["http_calls"])
        self.assert_clean(serialized)
        self.assertTrue(
            any(entry["headers"]["authorization"] == "bearer present" for entry in report["http_calls"])
        )

    def test_a_response_body_echoing_a_token_is_redacted(self):
        tenant = FakeTenant(
            overrides={
                "create_page": FakeResponse(
                    403,
                    None,
                    text=f"Access denied for Bearer {FAKE_ACCESS_TOKEN}",
                )
            }
        )
        report = self.verify(tenant, write_enabled=True)
        self.assert_clean(json.dumps(report))
        self.assertIn(
            "[redacted]",
            json.dumps(
                next(
                    record
                    for record in report["phases"]
                    if record["phase"] == PHASE_PAGE_CREATE
                )
            ),
        )

    def test_the_credential_descriptor_names_the_source_not_the_key(self):
        report = self.verify(FakeTenant())
        self.assertEqual(report["credential"]["credential_type"], "certificate")
        self.assertEqual(
            report["credential"]["private_key_source"], f"file:{self.pem}"
        )
        self.assert_clean(json.dumps(report["credential"]))

    def test_a_client_secret_value_never_reaches_the_report(self):
        tenant = FakeTenant()
        with mock.patch.dict(os.environ, {SECRET_ENV: "super-secret-value"}):
            report = self.verify(tenant, config=self.secret_config(), write_enabled=True)
        self.assertNotIn("super-secret-value", json.dumps(report))


# -- report shape ---------------------------------------------------------


class ReportShapeTest(VerifyBase):
    def test_the_report_carries_the_expected_top_level_keys(self):
        report = self.verify(FakeTenant())
        for key in (
            "ok",
            "target_name",
            "mode",
            "dry_run",
            "run_id",
            "site_url",
            "options",
            "credential",
            "phases",
            "assumptions",
            "recommended_config",
            "scratch",
            "summary",
            "action_count",
            "actions",
            "errors",
            "exit_code",
            "unvalidated_tool_notice",
        ):
            with self.subTest(key=key):
                self.assertIn(key, report)
        self.assertEqual(report["mode"], "verify-tenant")
        self.assertEqual(report["target_name"], "sharepoint_site")

    def test_every_assumption_is_reported_exactly_once(self):
        report = self.verify(FakeTenant())
        identifiers = [record["id"] for record in report["assumptions"]]
        self.assertEqual(identifiers, ["A1", "A2", "A3", "A4", "A5", "A6"])

    def test_each_assumption_record_carries_its_status_and_evidence(self):
        report = self.verify(FakeTenant(), write_enabled=True)
        for record in report["assumptions"]:
            with self.subTest(assumption=record["id"]):
                self.assertIn(
                    record["status"],
                    {
                        STATUS_CONFIRMED,
                        STATUS_REFUTED,
                        STATUS_NOT_REACHED,
                        STATUS_SKIPPED,
                        "inconclusive",
                    },
                )
                self.assertTrue(record["title"])
                self.assertTrue(record["research_reference"])
                self.assertIsInstance(record["evidence"], list)
                self.assertIsInstance(record["remedy"], list)

    def test_every_phase_declares_whether_it_writes(self):
        report = self.verify(FakeTenant(), write_enabled=True)
        writing = {
            record["phase"] for record in report["phases"] if record["writes"]
        }
        self.assertEqual(
            writing,
            {
                PHASE_PAGE_CREATE,
                PHASE_PAGE_PUBLISH,
                PHASE_PAGE_UPDATE,
                PHASE_NAV_WRITE,
                PHASE_NAV_MENU_STATE,
                PHASE_HOME_SET,
                PHASE_CLEANUP,
            },
        )

    def test_the_summary_counts_match_the_phase_list(self):
        report = self.verify(FakeTenant())
        summary = report["summary"]
        self.assertEqual(summary["phases"], len(report["phases"]))
        self.assertEqual(
            summary["phases_passed"]
            + summary["phases_failed"]
            + summary["phases_skipped"]
            + summary["phases_not_reached"],
            len(report["phases"]),
        )

    def test_actions_mirror_the_phases_for_the_cli_conventions(self):
        report = self.verify(FakeTenant())
        self.assertEqual(report["action_count"], len(report["phases"]))
        self.assertEqual(
            [action["name"] for action in report["actions"]],
            [record["phase"] for record in report["phases"]],
        )

    def test_the_report_says_the_tool_itself_is_unvalidated(self):
        report = self.verify(FakeTenant())
        self.assertIn("never itself been run", report["unvalidated_tool_notice"])

    def test_the_report_is_json_serializable(self):
        report = self.verify(FakeTenant(), write_enabled=True)
        json.loads(json.dumps(report))

    def test_recommended_config_collects_every_settled_change(self):
        tenant = FakeTenant(reject_variants=("both/RS256",), menu_state_creates=False)
        report = self.verify(tenant, write_enabled=True)
        self.assertIn(A_CLIENT_ASSERTION, report["recommended_config"])
        self.assertIn(A_SAVE_MENU_STATE, report["recommended_config"])


class InputValidationTest(VerifyBase):
    def test_missing_tenant_details_are_named(self):
        with self.assertRaises(PublishConfigError) as raised:
            verify_tenant(
                target_config={"site_url": SITE_URL},
                http_client=FakeTenant(),
                options=VerifyOptions(),
            )
        self.assertEqual(
            raised.exception.details["missing_fields"], ["tenant_id", "client_id"]
        )
        self.assertIn("--site-url", raised.exception.details["hint"])

    def test_a_site_url_override_replaces_the_configured_site(self):
        tenant = FakeTenant()
        report = verify_tenant(
            target_config=self.cert_config(site_url="https://example.sharepoint.com/sites/live"),
            http_client=tenant,
            options=VerifyOptions(),
            site_url_override=SITE_URL,
            run_id=RUN_ID,
        )
        self.assertEqual(report["site_url"], SITE_URL)

    def test_a_missing_transport_is_refused_rather_than_dialled_out(self):
        with self.assertRaises(PublishError) as raised:
            verify_tenant(
                target_config=self.cert_config(),
                http_client=None,
                options=VerifyOptions(),
            )
        self.assertIn("HTTP transport", raised.exception.message)

    def test_a_secret_credential_needs_its_environment_variable_named(self):
        with self.assertRaises(PublishConfigError):
            verify_tenant(
                target_config=self.secret_config(credential_env_var=""),
                http_client=FakeTenant(),
                options=VerifyOptions(),
            )


# -- CLI integration ------------------------------------------------------


class VerifyTenantCliTest(VerifyBase):
    def write_config(self, path, section):
        path.write_text(
            json.dumps({"publishing": {"sharepoint_site": section}}), encoding="utf-8"
        )

    def run_cli(self, argv, tenant):
        stdout = io.StringIO()
        stderr = io.StringIO()
        with mock.patch.object(publish_cli, "_requests_client", return_value=tenant):
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                exit_code = publish_cli.main(argv)
        return exit_code, stdout.getvalue(), stderr.getvalue()

    def test_a_bare_invocation_is_read_only_and_exits_zero(self):
        config_path = self.root / "config.json"
        self.write_config(config_path, self.cert_config())
        tenant = FakeTenant()

        exit_code, stdout, stderr = self.run_cli(
            ["verify-tenant", "--config", str(config_path), "--json"], tenant
        )
        payload = json.loads(stdout)

        self.assertEqual(exit_code, 0, stderr)
        self.assertTrue(payload["dry_run"])
        self.assertEqual(tenant.write_events(), [])

    def test_write_opt_in_is_forwarded(self):
        config_path = self.root / "config.json"
        self.write_config(config_path, self.cert_config())
        tenant = FakeTenant()

        exit_code, stdout, _ = self.run_cli(
            ["verify-tenant", "--config", str(config_path), "--write", "--json"],
            tenant,
        )
        payload = json.loads(stdout)

        self.assertEqual(exit_code, 0)
        self.assertTrue(payload["options"]["write_enabled"])
        self.assertEqual(len(tenant.created_pages), 1)
        self.assertEqual(tenant.deleted_pages, ["page-1"])

    def test_human_output_lists_phases_and_assumptions(self):
        config_path = self.root / "config.json"
        self.write_config(config_path, self.cert_config())

        _, stdout, _ = self.run_cli(
            ["verify-tenant", "--config", str(config_path)], FakeTenant()
        )

        self.assertIn("Phases", stdout)
        self.assertIn(PHASE_GRAPH_TOKEN, stdout)
        self.assertIn("Assumptions", stdout)
        self.assertIn("A6", stdout)
        self.assertIn("phase(s) passed", stdout)

    def test_incomplete_cleanup_shouts_on_stderr_and_exits_two(self):
        config_path = self.root / "config.json"
        self.write_config(config_path, self.cert_config())
        tenant = FakeTenant(
            overrides={"delete_page": FakeResponse(403, {"error": {"code": "denied"}})}
        )

        exit_code, stdout, stderr = self.run_cli(
            ["verify-tenant", "--config", str(config_path), "--write"], tenant
        )

        self.assertEqual(exit_code, 2)
        self.assertIn("MANUAL ACTION REQUIRED", stderr)
        self.assertIn(SCRATCH_PAGE_PREFIX, stderr)

    def test_the_report_can_be_written_to_a_file(self):
        config_path = self.root / "config.json"
        self.write_config(config_path, self.cert_config())
        report_path = self.root / "evidence" / "verification.json"

        self.run_cli(
            [
                "verify-tenant",
                "--config",
                str(config_path),
                "--json",
                "--report",
                str(report_path),
            ],
            FakeTenant(),
        )
        payload = json.loads(report_path.read_text(encoding="utf-8"))
        self.assertEqual(payload["mode"], "verify-tenant")
        self.assertIn("assumptions", payload)

    def test_the_site_url_override_reaches_the_run(self):
        config_path = self.root / "config.json"
        self.write_config(
            config_path, self.cert_config(site_url="https://example.sharepoint.com/sites/live")
        )

        _, stdout, _ = self.run_cli(
            [
                "verify-tenant",
                "--config",
                str(config_path),
                "--site-url",
                SITE_URL,
                "--json",
            ],
            FakeTenant(),
        )
        self.assertEqual(json.loads(stdout)["site_url"], SITE_URL)

    def test_a_configuration_error_is_a_structured_envelope(self):
        config_path = self.root / "config.json"
        self.write_config(config_path, {"site_url": SITE_URL})

        exit_code, stdout, stderr = self.run_cli(
            ["verify-tenant", "--config", str(config_path), "--json"], FakeTenant()
        )

        self.assertEqual(exit_code, 1)
        self.assertEqual(stdout, "")
        payload = json.loads(stderr)
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["error"]["code"], "publish_config_missing")

    def test_skip_flags_are_forwarded(self):
        config_path = self.root / "config.json"
        self.write_config(config_path, self.cert_config())
        tenant = FakeTenant()

        _, stdout, _ = self.run_cli(
            [
                "verify-tenant",
                "--config",
                str(config_path),
                "--write",
                "--skip-home-page",
                "--skip-menu-state",
                "--json",
            ],
            tenant,
        )
        payload = json.loads(stdout)

        self.assertFalse(payload["options"]["include_home_page"])
        self.assertFalse(payload["options"]["include_menu_state"])
        self.assertEqual(tenant.home_page_writes, [])
        self.assertEqual(tenant.menu_state_bodies, [])


if __name__ == "__main__":
    unittest.main()
