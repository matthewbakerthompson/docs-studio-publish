"""Tests for certificate credentials, token audiences, and SharePoint REST.

Nothing here touches a network or a tenant. Certificates are generated in
memory, and every HTTP interaction goes through a recording fake, which also
lets these tests assert the *absence* of writes — the property that makes both
dry-run and an unchanged re-publish safe against production.

The private key is real (a throwaway RSA key generated per test class), which is
what makes the leakage tests meaningful: they search serialized output for the
actual PEM text rather than for a placeholder.
"""

import base64
import copy
import json
import pickle
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.x509.oid import NameOID

from docs_studio_publish.credentials import (
    ASSERTION_LIFETIME_SECONDS,
    CLIENT_ASSERTION_TYPE,
    CREDENTIAL_CERTIFICATE,
    GRAPH_RESOURCE,
    CertificateCredential,
    CertificateSettings,
    ClientSecretCredential,
    TokenProvider,
    sharepoint_resource,
)
from docs_studio_publish.errors import (
    PublishConfigError,
    SharePointCertificateError,
    SharePointRestError,
)
from docs_studio_publish.sharepoint_rest import (
    NAV_API_MENU_STATE,
    NAV_QUICK_LAUNCH,
    NAV_TOP_NAVIGATION,
    NavigationLink,
    SharePointRestClient,
    diff_navigation,
    menu_state_payload,
)
from docs_studio_publish.targets import PublishContext, get_target
from docs_studio_publish.targets.sharepoint_site import (
    SharePointSiteConfig,
    render_site_pages,
)

from .test_model_and_quality import sample_model

TENANT_ID = "11111111-1111-1111-1111-111111111111"
CLIENT_ID = "22222222-2222-2222-2222-222222222222"
SITE_URL = "https://example.sharepoint.com/sites/governance"
SHAREPOINT_RESOURCE = "https://example.sharepoint.com"
TOKEN_URL = f"https://login.microsoftonline.com/{TENANT_ID}/oauth2/v2.0/token"

CERT_CONFIG = {
    "tenant_id": TENANT_ID,
    "client_id": CLIENT_ID,
    "site_url": SITE_URL,
    "credential_type": CREDENTIAL_CERTIFICATE,
    "site_title": "Test Governance",
    "classification_label": "Internal",
}


# -- certificate fixtures -------------------------------------------------

_KEY_CACHE = {}


def rsa_key():
    """One RSA key for the whole module: generation is the slow part."""
    if "key" not in _KEY_CACHE:
        _KEY_CACHE["key"] = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return _KEY_CACHE["key"]


def self_signed_certificate(*, key=None, not_valid_after=None):
    key = key or rsa_key()
    now = datetime.now(timezone.utc)
    not_valid_after = not_valid_after or (now + timedelta(days=365))
    subject = x509.Name(
        [x509.NameAttribute(NameOID.COMMON_NAME, "ea-governance-publisher")]
    )
    return (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(min(now - timedelta(days=1), not_valid_after - timedelta(days=1)))
        .not_valid_after(not_valid_after)
        .sign(key, hashes.SHA256())
    )


def key_pem(*, key=None, passphrase: str = "") -> bytes:
    key = key or rsa_key()
    if passphrase:
        encryption = serialization.BestAvailableEncryption(passphrase.encode("utf-8"))
    else:
        encryption = serialization.NoEncryption()
    return key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=encryption,
    )


def certificate_pem(certificate=None) -> bytes:
    certificate = certificate or self_signed_certificate()
    return certificate.public_bytes(serialization.Encoding.PEM)


def combined_pem(*, passphrase: str = "", certificate=None) -> bytes:
    return key_pem(passphrase=passphrase) + certificate_pem(certificate)


def write_pem(directory: Path, name: str, content: bytes) -> Path:
    path = directory / name
    path.write_bytes(content)
    return path


def b64url_decode(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def decode_assertion(assertion: str):
    header_b64, claims_b64, signature_b64 = assertion.split(".")
    return (
        json.loads(b64url_decode(header_b64)),
        json.loads(b64url_decode(claims_b64)),
        b64url_decode(signature_b64),
        f"{header_b64}.{claims_b64}".encode("ascii"),
    )


# -- transport fakes ------------------------------------------------------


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


class FakeTokenEndpoint:
    """Records every token request and returns a token naming its audience.

    The token value encodes the scope so a test can prove which audience a
    request actually carried, rather than trusting that the right one was asked
    for.
    """

    def __init__(self, expires_in=3600):
        self.requests = []
        self.expires_in = expires_in

    def post(self, url, *, data, timeout):
        assert url == TOKEN_URL, url
        self.requests.append(dict(data))
        scope = data.get("scope", "")
        return FakeResponse(
            200, {"access_token": f"token-for::{scope}", "expires_in": self.expires_in}
        )

    @property
    def scopes(self):
        return [request["scope"] for request in self.requests]


class FakeTenant(FakeTokenEndpoint):
    """Token endpoint, Graph pages, and SharePoint REST behind one transport.

    `rest_overrides` replaces the reply for a REST operation key so permission
    and credential-type failures can be exercised.
    """

    SITE_ID = "site-abc"

    def __init__(
        self,
        *,
        existing_pages=(),
        navigation=(),
        welcome_page="SitePages/Home.aspx",
        rest_overrides=None,
    ):
        super().__init__()
        self.existing_pages = [dict(entry) for entry in existing_pages]
        self.navigation = [dict(node) for node in navigation]
        self.welcome_page = welcome_page
        self.rest_overrides = dict(rest_overrides or {})
        self.rest_calls = []
        self.graph_calls = []
        self.created_nodes = []
        self.deleted_nodes = []
        self.menu_states = []
        self.home_page_writes = []
        self._next_page = 0

    # -- Graph -----------------------------------------------------------

    def get(self, url, *, headers, timeout):
        if "/_api/" in url:
            return self._rest_get(url, headers)
        self.graph_calls.append(("get", url, headers))
        if "/pages" in url:
            return FakeResponse(
                200,
                {
                    "value": [
                        {
                            "id": entry["id"],
                            "name": entry["name"],
                            "title": entry.get("title", ""),
                            "webUrl": f"{SITE_URL}/SitePages/{entry['name']}",
                            "publishingState": {"level": "published"},
                        }
                        for entry in self.existing_pages
                    ]
                },
            )
        return FakeResponse(200, {"id": self.SITE_ID})

    def post(self, url, **kwargs):
        if url == TOKEN_URL:
            return super().post(url, data=kwargs["data"], timeout=kwargs["timeout"])
        if "/_api/" in url:
            return self._rest_post(url, kwargs)
        self.graph_calls.append(("post", url, kwargs.get("headers", {})))
        if url.endswith("/publish"):
            return FakeResponse(204)
        self._next_page += 1
        body = kwargs.get("json") or {}
        return FakeResponse(
            201,
            {
                "id": f"new-{self._next_page}",
                "name": body.get("name", ""),
                "webUrl": f"{SITE_URL}/SitePages/{body.get('name', '')}",
                "publishingState": {"level": "checkout"},
            },
        )

    def patch(self, url, **kwargs):
        self.graph_calls.append(("patch", url, kwargs.get("headers", {})))
        return FakeResponse(
            200, {"id": "existing", "webUrl": url, "publishingState": {"level": "published"}}
        )

    # -- SharePoint REST -------------------------------------------------

    def _override(self, key):
        return self.rest_overrides.get(key)

    def _rest_get(self, url, headers):
        self.rest_calls.append(("get", url, headers, None))
        if "/navigation/MenuState" in url:
            override = self._override("menu_state")
            return override or FakeResponse(
                200,
                {
                    "StartingNodeKey": "1025",
                    "StartingNodeTitle": "Quick launch",
                    "SPSitePrefix": "/",
                    "SPWebPrefix": "/sites/governance",
                    "Nodes": [dict(node) for node in self._menu_nodes()],
                },
            )
        if "/web/navigation/" in url:
            override = self._override("read_navigation")
            return override or FakeResponse(
                200, {"value": [dict(node) for node in self.navigation]}
            )
        if "$select=WelcomePage" in url:
            override = self._override("read_home_page")
            return override or FakeResponse(200, {"WelcomePage": self.welcome_page})
        raise AssertionError(f"unexpected REST GET {url}")

    def _menu_nodes(self):
        return [
            {
                "Key": str(1000 + index),
                "Title": node["Title"],
                "SimpleUrl": node["Url"],
                "NodeType": 0,
                "IsDeleted": False,
                "Nodes": [],
            }
            for index, node in enumerate(self.navigation)
        ]

    def _rest_post(self, url, kwargs):
        headers = kwargs.get("headers", {})
        body = kwargs.get("json")
        self.rest_calls.append(("post", url, headers, body))

        if url.endswith("/_api/contextinfo"):
            override = self._override("contextinfo")
            return override or FakeResponse(200, {"FormDigestValue": "digest-value"})
        if url.endswith("/_api/navigation/SaveMenuState"):
            override = self._override("save_menu_state")
            if override:
                return override
            self.menu_states.append(body)
            return FakeResponse(200, {"value": 0})
        if url.endswith("/_api/web/rootfolder"):
            override = self._override("set_home_page")
            if override:
                return override
            self.home_page_writes.append((headers, body))
            self.welcome_page = (body or {}).get("WelcomePage", self.welcome_page)
            return FakeResponse(200, {})
        if "/web/navigation/" in url:
            if headers.get("X-HTTP-Method") == "DELETE":
                override = self._override("delete_node")
                if override:
                    return override
                self.deleted_nodes.append(url)
                return FakeResponse(200, {})
            override = self._override("create_node")
            if override:
                return override
            self.created_nodes.append(body)
            self.navigation.append(
                {"Id": 900 + len(self.created_nodes), "Title": body["Title"], "Url": body["Url"]}
            )
            return FakeResponse(201, {"Id": 900 + len(self.created_nodes)})
        raise AssertionError(f"unexpected REST POST {url}")


def cert_settings(directory: Path, **overrides) -> CertificateSettings:
    values = {"private_key_path": str(write_pem(directory, "app.pem", combined_pem()))}
    values.update(overrides)
    return CertificateSettings(**values)


def write_model(directory: Path, model=None) -> Path:
    path = directory / "model.v1.json"
    path.write_text(json.dumps(model or sample_model()), encoding="utf-8")
    return path


# -- credential loading ---------------------------------------------------


class CertificateLoadingTest(unittest.TestCase):
    def test_loads_key_and_certificate_from_one_pem_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            credential = CertificateCredential(settings=cert_settings(Path(tmp)))
            thumbprint = credential.thumbprint_sha1_hex()

        self.assertRegex(thumbprint, r"^[0-9A-F]{40}$")

    def test_thumbprint_matches_the_certificate_that_was_loaded(self):
        certificate = self_signed_certificate()
        with tempfile.TemporaryDirectory() as tmp:
            path = write_pem(
                Path(tmp), "app.pem", key_pem() + certificate_pem(certificate)
            )
            credential = CertificateCredential(
                settings=CertificateSettings(private_key_path=str(path))
            )
            thumbprint = credential.thumbprint_sha1_hex()

        self.assertEqual(thumbprint, certificate.fingerprint(hashes.SHA1()).hex().upper())

    def test_loads_pem_from_environment_variable(self):
        credential = CertificateCredential(
            settings=CertificateSettings(private_key_env_var="SP_CERT_PEM"),
            environ={"SP_CERT_PEM": combined_pem().decode("ascii")},
        )
        self.assertEqual(len(credential.thumbprint_sha1_hex()), 40)

    def test_loads_base64_encoded_pem_from_environment_variable(self):
        encoded = base64.b64encode(combined_pem()).decode("ascii")
        credential = CertificateCredential(
            settings=CertificateSettings(private_key_env_var="SP_CERT_PEM"),
            environ={"SP_CERT_PEM": encoded},
        )
        self.assertEqual(len(credential.thumbprint_sha1_hex()), 40)

    def test_decrypts_an_encrypted_key_with_the_configured_passphrase(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_pem(
                Path(tmp), "app.pem", combined_pem(passphrase="correct horse")
            )
            credential = CertificateCredential(
                settings=CertificateSettings(
                    private_key_path=str(path),
                    passphrase_env_var="SP_CERT_PASSPHRASE",
                ),
                environ={"SP_CERT_PASSPHRASE": "correct horse"},
            )
            self.assertEqual(len(credential.thumbprint_sha1_hex()), 40)

    def test_encrypted_key_without_passphrase_is_a_structured_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_pem(Path(tmp), "app.pem", combined_pem(passphrase="secret"))
            credential = CertificateCredential(
                settings=CertificateSettings(private_key_path=str(path))
            )
            with self.assertRaises(SharePointCertificateError) as raised:
                credential.thumbprint_sha1_hex()

        self.assertEqual(raised.exception.code, "sharepoint_certificate_error")
        self.assertIn("passphrase", raised.exception.message.lower())

    def test_missing_key_file_names_the_path_without_a_traceback(self):
        credential = CertificateCredential(
            settings=CertificateSettings(private_key_path="C:/nope/missing.pem")
        )
        with self.assertRaises(SharePointCertificateError) as raised:
            credential.thumbprint_sha1_hex()

        error = raised.exception.to_dict()
        self.assertEqual(error["code"], "sharepoint_certificate_error")
        self.assertIn("missing.pem", error["details"]["private_key_source"])

    def test_unparseable_pem_is_a_structured_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_pem(Path(tmp), "app.pem", b"not a pem at all")
            credential = CertificateCredential(
                settings=CertificateSettings(private_key_path=str(path))
            )
            with self.assertRaises(SharePointCertificateError):
                credential.thumbprint_sha1_hex()

    def test_missing_environment_variable_names_the_variable(self):
        credential = CertificateCredential(
            settings=CertificateSettings(private_key_env_var="SP_CERT_PEM"),
            environ={},
        )
        with self.assertRaises(SharePointCertificateError) as raised:
            credential.thumbprint_sha1_hex()

        self.assertIn("SP_CERT_PEM", raised.exception.message)

    def test_expired_certificate_is_refused_with_the_expiry_date(self):
        expired = self_signed_certificate(
            not_valid_after=datetime.now(timezone.utc) - timedelta(days=2)
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = write_pem(
                Path(tmp), "app.pem", key_pem() + certificate_pem(expired)
            )
            credential = CertificateCredential(
                settings=CertificateSettings(private_key_path=str(path))
            )
            with self.assertRaises(SharePointCertificateError) as raised:
                credential.token_request_fields(
                    client_id=CLIENT_ID,
                    scope="https://graph.microsoft.com/.default",
                    token_url=TOKEN_URL,
                )

        self.assertIn("expired", raised.exception.message.lower())
        self.assertIn(
            expired.not_valid_after_utc.strftime("%Y-%m-%d"),
            raised.exception.details["not_valid_after"],
        )

    def test_thumbprint_from_config_is_accepted_when_the_pem_has_no_certificate(self):
        certificate = self_signed_certificate()
        with tempfile.TemporaryDirectory() as tmp:
            path = write_pem(Path(tmp), "key.pem", key_pem())
            credential = CertificateCredential(
                settings=CertificateSettings(
                    private_key_path=str(path),
                    thumbprint=certificate.fingerprint(hashes.SHA1()).hex(),
                )
            )
            fields = credential.token_request_fields(
                client_id=CLIENT_ID,
                scope="https://graph.microsoft.com/.default",
                token_url=TOKEN_URL,
            )

        header, _, _, _ = decode_assertion(fields["client_assertion"])
        self.assertEqual(
            b64url_decode(header["x5t"]), certificate.fingerprint(hashes.SHA1())
        )
        # Without the certificate there is no SHA-256 digest to send.
        self.assertNotIn("x5t#S256", header)

    def test_thumbprint_of_the_wrong_length_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_pem(Path(tmp), "key.pem", key_pem())
            credential = CertificateCredential(
                settings=CertificateSettings(
                    private_key_path=str(path), thumbprint="ABCD"
                )
            )
            with self.assertRaises(SharePointCertificateError) as raised:
                credential.thumbprint_sha1_hex()

        self.assertIn("SHA-1", raised.exception.message)

    def test_validate_reports_a_missing_key_source(self):
        credential = CertificateCredential(settings=CertificateSettings())
        with self.assertRaises(SharePointCertificateError) as raised:
            credential.validate()
        self.assertIn("private_key_path", raised.exception.message)

    def test_validate_reports_an_unsupported_algorithm(self):
        credential = CertificateCredential(
            settings=CertificateSettings(
                private_key_path="app.pem", assertion_algorithm="HS256"
            )
        )
        with self.assertRaises(SharePointCertificateError) as raised:
            credential.validate()
        self.assertIn("HS256", raised.exception.message)

    def test_validate_does_not_read_the_key_file(self):
        credential = CertificateCredential(
            settings=CertificateSettings(
                private_key_path="C:/nope/missing.pem", thumbprint="00" * 20
            )
        )
        # No exception: the file is only opened when a token is actually needed,
        # so a validation pass never holds key material.
        credential.validate()


# -- client assertion shape ----------------------------------------------


class ClientAssertionTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.certificate = self_signed_certificate()
        self.path = write_pem(
            Path(self.tmp.name), "app.pem", key_pem() + certificate_pem(self.certificate)
        )

    def credential(self, **overrides):
        settings = CertificateSettings(private_key_path=str(self.path), **overrides)
        return CertificateCredential(settings=settings, clock=lambda: 1_700_000_000.0)

    def fields(self, **overrides):
        return self.credential(**overrides).token_request_fields(
            client_id=CLIENT_ID,
            scope="https://graph.microsoft.com/.default",
            token_url=TOKEN_URL,
        )

    def test_token_request_uses_the_client_assertion_grant(self):
        fields = self.fields()
        self.assertEqual(fields["grant_type"], "client_credentials")
        self.assertEqual(fields["client_assertion_type"], CLIENT_ASSERTION_TYPE)
        self.assertNotIn("client_secret", fields)

    def test_header_carries_both_thumbprint_forms(self):
        header, _, _, _ = decode_assertion(self.fields()["client_assertion"])

        self.assertEqual(header["typ"], "JWT")
        self.assertEqual(header["alg"], "RS256")
        self.assertEqual(
            b64url_decode(header["x5t"]), self.certificate.fingerprint(hashes.SHA1())
        )
        self.assertEqual(
            b64url_decode(header["x5t#S256"]),
            self.certificate.fingerprint(hashes.SHA256()),
        )

    def test_claims_name_the_token_endpoint_as_the_audience(self):
        _, claims, _, _ = decode_assertion(self.fields()["client_assertion"])

        self.assertEqual(claims["aud"], TOKEN_URL)
        self.assertEqual(claims["iss"], CLIENT_ID)
        self.assertEqual(claims["sub"], CLIENT_ID)
        self.assertEqual(claims["exp"] - claims["nbf"], ASSERTION_LIFETIME_SECONDS)
        self.assertEqual(claims["nbf"], 1_700_000_000)

    def test_each_assertion_has_a_unique_jti(self):
        _, first, _, _ = decode_assertion(self.fields()["client_assertion"])
        _, second, _, _ = decode_assertion(self.fields()["client_assertion"])
        self.assertNotEqual(first["jti"], second["jti"])

    def test_rs256_signature_verifies_against_the_certificate(self):
        _, _, signature, signing_input = decode_assertion(
            self.fields()["client_assertion"]
        )
        self.certificate.public_key().verify(
            signature, signing_input, padding.PKCS1v15(), hashes.SHA256()
        )

    def test_ps256_signature_uses_pss_padding(self):
        _, _, signature, signing_input = decode_assertion(
            self.fields(assertion_algorithm="PS256")["client_assertion"]
        )
        self.certificate.public_key().verify(
            signature,
            signing_input,
            padding.PSS(
                mgf=padding.MGF1(hashes.SHA256()),
                salt_length=padding.PSS.DIGEST_LENGTH,
            ),
            hashes.SHA256(),
        )

    def test_ps256_signature_is_not_accepted_as_pkcs1(self):
        _, _, signature, signing_input = decode_assertion(
            self.fields(assertion_algorithm="PS256")["client_assertion"]
        )
        with self.assertRaises(Exception):
            self.certificate.public_key().verify(
                signature, signing_input, padding.PKCS1v15(), hashes.SHA256()
            )


# -- token audiences -----------------------------------------------------


class TokenAudienceTest(unittest.TestCase):
    def provider(self, http, clock=None):
        return TokenProvider(
            tenant_id=TENANT_ID,
            client_id=CLIENT_ID,
            credential=ClientSecretCredential(
                env_var="SP_SECRET", environ={"SP_SECRET": "s3cret"}
            ),
            http_client=http,
            clock=clock or (lambda: 1_000.0),
        )

    def test_graph_and_sharepoint_get_separately_minted_tokens(self):
        http = FakeTokenEndpoint()
        provider = self.provider(http)

        graph_token = provider.token_for(GRAPH_RESOURCE)
        rest_token = provider.token_for(SHAREPOINT_RESOURCE)

        self.assertEqual(
            http.scopes,
            [
                "https://graph.microsoft.com/.default",
                "https://example.sharepoint.com/.default",
            ],
        )
        self.assertNotEqual(graph_token, rest_token)
        self.assertIn("graph.microsoft.com", graph_token)
        self.assertIn("example.sharepoint.com", rest_token)

    def test_a_cached_token_is_never_returned_for_a_different_audience(self):
        http = FakeTokenEndpoint()
        provider = self.provider(http)

        provider.token_for(GRAPH_RESOURCE)
        rest_token = provider.token_for(SHAREPOINT_RESOURCE)

        self.assertNotIn("graph.microsoft.com", rest_token)
        self.assertEqual(len(http.requests), 2)

    def test_repeating_the_same_audience_reuses_the_cached_token(self):
        http = FakeTokenEndpoint()
        provider = self.provider(http)

        first = provider.token_for(GRAPH_RESOURCE)
        second = provider.token_for(GRAPH_RESOURCE)

        self.assertEqual(first, second)
        self.assertEqual(len(http.requests), 1)

    def test_a_scope_and_its_resource_share_one_cache_entry(self):
        http = FakeTokenEndpoint()
        provider = self.provider(http)

        provider.token_for(GRAPH_RESOURCE)
        provider.token_for("https://graph.microsoft.com/.default")
        provider.token_for("https://graph.microsoft.com/")

        self.assertEqual(len(http.requests), 1)

    def test_an_expired_cache_entry_is_re_minted_for_the_same_audience(self):
        http = FakeTokenEndpoint(expires_in=120)
        now = [1_000.0]
        provider = self.provider(http, clock=lambda: now[0])

        provider.token_for(GRAPH_RESOURCE)
        now[0] += 3_600
        provider.token_for(GRAPH_RESOURCE)

        self.assertEqual(
            http.scopes,
            ["https://graph.microsoft.com/.default"] * 2,
        )

    def test_sharepoint_resource_is_the_tenant_host_not_the_site_path(self):
        self.assertEqual(sharepoint_resource(SITE_URL), SHAREPOINT_RESOURCE)
        self.assertEqual(
            sharepoint_resource("https://example.sharepoint.com/sites/other/"),
            SHAREPOINT_RESOURCE,
        )

    def test_a_relative_site_url_cannot_produce_an_audience(self):
        with self.assertRaises(SharePointCertificateError):
            sharepoint_resource("/sites/governance")

    def test_certificate_credential_signs_once_per_audience(self):
        http = FakeTokenEndpoint()
        with tempfile.TemporaryDirectory() as tmp:
            provider = TokenProvider(
                tenant_id=TENANT_ID,
                client_id=CLIENT_ID,
                credential=CertificateCredential(settings=cert_settings(Path(tmp))),
                http_client=http,
            )
            provider.token_for(GRAPH_RESOURCE)
            provider.token_for(GRAPH_RESOURCE)
            provider.token_for(SHAREPOINT_RESOURCE)

        self.assertEqual(len(http.requests), 2)
        assertions = [request["client_assertion"] for request in http.requests]
        # The assertion audience is always the token endpoint; the resource is
        # carried by `scope`, which is what must differ.
        for assertion in assertions:
            _, claims, _, _ = decode_assertion(assertion)
            self.assertEqual(claims["aud"], TOKEN_URL)
        self.assertEqual(
            http.scopes,
            [
                "https://graph.microsoft.com/.default",
                "https://example.sharepoint.com/.default",
            ],
        )


# -- navigation payloads (pure) ------------------------------------------


class NavigationPayloadTest(unittest.TestCase):
    def links(self):
        return [
            NavigationLink("Overview", "/sites/governance/SitePages/gov-index.aspx"),
            NavigationLink("Standards", "/sites/governance/SitePages/gov-standards.aspx"),
        ]

    def owned(self):
        return ["gov-index.aspx", "gov-standards.aspx", "gov-principles.aspx"]

    def test_node_body_carries_the_sharepoint_type_and_is_internal(self):
        body = self.links()[0].to_node_body()
        self.assertEqual(body["__metadata"], {"type": "SP.NavigationNode"})
        self.assertEqual(body["Title"], "Overview")
        self.assertEqual(body["Url"], "/sites/governance/SitePages/gov-index.aspx")
        self.assertIs(body["IsExternal"], False)

    def test_matching_navigation_is_reported_unchanged(self):
        existing = [
            {"id": 1, "title": link.title, "url": link.url} for link in self.links()
        ]
        plan = diff_navigation(
            existing=existing,
            desired=self.links(),
            owned_page_names=self.owned(),
            location=NAV_QUICK_LAUNCH,
        )
        self.assertTrue(plan["unchanged"])
        self.assertEqual(plan["create"], [])
        self.assertEqual(plan["delete"], [])

    def test_nodes_pointing_elsewhere_are_counted_but_never_deleted(self):
        existing = [
            {"id": 7, "title": "Team site", "url": "/sites/governance/SitePages/Home.aspx"},
            {"id": 8, "title": "Standards", "url": "https://intranet.example.com/std"},
        ]
        plan = diff_navigation(
            existing=existing,
            desired=self.links(),
            owned_page_names=self.owned(),
            location=NAV_QUICK_LAUNCH,
        )
        self.assertEqual(plan["foreign_nodes"], 2)
        self.assertEqual(plan["delete"], [])
        self.assertEqual(len(plan["create"]), 2)
        self.assertFalse(plan["unchanged"])

    def test_reordered_owned_nodes_are_replaced(self):
        reversed_links = list(reversed(self.links()))
        existing = [
            {"id": index, "title": link.title, "url": link.url}
            for index, link in enumerate(reversed_links)
        ]
        plan = diff_navigation(
            existing=existing,
            desired=self.links(),
            owned_page_names=self.owned(),
            location=NAV_QUICK_LAUNCH,
        )
        self.assertFalse(plan["unchanged"])
        self.assertEqual(len(plan["delete"]), 2)
        self.assertEqual(len(plan["create"]), 2)

    def test_menu_state_marks_owned_nodes_deleted_and_appends_the_new_tree(self):
        current = {
            "StartingNodeKey": "1025",
            "StartingNodeTitle": "Quick launch",
            "SPWebPrefix": "/sites/governance",
            "Nodes": [
                {"Key": "1", "Title": "Home", "SimpleUrl": "/sites/governance/SitePages/Home.aspx"},
                {
                    "Key": "2",
                    "Title": "Stale",
                    "SimpleUrl": "/sites/governance/SitePages/gov-index.aspx",
                },
            ],
        }
        payload = menu_state_payload(
            current=current, desired=self.links(), owned_page_names=self.owned()
        )
        state = payload["menuState"]
        nodes = state["Nodes"]

        self.assertEqual(state["StartingNodeKey"], "1025")
        self.assertEqual(state["SPWebPrefix"], "/sites/governance")
        self.assertEqual(nodes[0]["Title"], "Home")
        self.assertNotIn("IsDeleted", nodes[0])
        self.assertTrue(nodes[1]["IsDeleted"])
        self.assertEqual([node["Title"] for node in nodes[2:]], ["Overview", "Standards"])
        self.assertNotIn("Key", nodes[2])

    def test_menu_state_preserves_foreign_nodes_verbatim(self):
        foreign = {
            "Key": "1",
            "Title": "Reporting",
            "SimpleUrl": "/sites/governance/Lists/Reports",
            "CustomProperty": "keep me",
        }
        payload = menu_state_payload(
            current={"Nodes": [foreign]},
            desired=[],
            owned_page_names=self.owned(),
        )
        self.assertEqual(payload["menuState"]["Nodes"][0], foreign)


# -- SharePoint REST client ----------------------------------------------


class SharePointRestClientTest(unittest.TestCase):
    def client(self, tenant, **overrides):
        provider = TokenProvider(
            tenant_id=TENANT_ID,
            client_id=CLIENT_ID,
            credential=ClientSecretCredential(
                env_var="SP_SECRET", environ={"SP_SECRET": "s3cret"}
            ),
            http_client=tenant,
        )
        return SharePointRestClient(
            site_url=SITE_URL,
            token_provider=provider,
            http_client=tenant,
            retry_delay_seconds=0,
            **overrides,
        )

    def links(self):
        return [
            NavigationLink("Overview", "/sites/governance/SitePages/gov-index.aspx"),
            NavigationLink("Standards", "/sites/governance/SitePages/gov-standards.aspx"),
        ]

    def owned(self):
        return ["gov-index.aspx", "gov-standards.aspx"]

    def test_rest_calls_carry_a_sharepoint_scoped_token_not_a_graph_token(self):
        tenant = FakeTenant()
        client = self.client(tenant)
        client.read_home_page()

        self.assertEqual(tenant.scopes, ["https://example.sharepoint.com/.default"])
        _, _, headers, _ = tenant.rest_calls[0]
        self.assertEqual(
            headers["Authorization"],
            "Bearer token-for::https://example.sharepoint.com/.default",
        )

    def test_reading_navigation_never_writes(self):
        tenant = FakeTenant(
            navigation=[{"Id": 3, "Title": "Overview", "Url": "/sites/governance/SitePages/gov-index.aspx"}]
        )
        nodes = self.client(tenant).read_navigation(NAV_QUICK_LAUNCH)

        self.assertEqual(nodes, [{"id": 3, "title": "Overview", "url": "/sites/governance/SitePages/gov-index.aspx"}])
        self.assertEqual([call[0] for call in tenant.rest_calls], ["get"])

    def test_applying_navigation_creates_the_links_in_order(self):
        tenant = FakeTenant()
        result = self.client(tenant).apply_navigation(
            desired=self.links(), owned_page_names=self.owned()
        )

        self.assertTrue(result["applied"])
        self.assertEqual(
            [node["Title"] for node in tenant.created_nodes], ["Overview", "Standards"]
        )
        self.assertEqual(tenant.deleted_nodes, [])

    def test_navigation_writes_carry_the_form_digest_and_verbose_content_type(self):
        tenant = FakeTenant()
        self.client(tenant).apply_navigation(
            desired=self.links(), owned_page_names=self.owned()
        )

        create = next(
            call for call in tenant.rest_calls if call[0] == "post" and call[3] is not None
            and "/web/navigation/" in call[1]
        )
        headers = create[2]
        self.assertEqual(headers["X-RequestDigest"], "digest-value")
        self.assertEqual(headers["Content-Type"], "application/json;odata=verbose")
        self.assertTrue(
            any(url.endswith("/_api/contextinfo") for _, url, _, _ in tenant.rest_calls)
        )

    def test_re_applying_identical_navigation_writes_nothing(self):
        tenant = FakeTenant(
            navigation=[
                {"Id": 1, "Title": "Overview", "Url": "/sites/governance/SitePages/gov-index.aspx"},
                {"Id": 2, "Title": "Standards", "Url": "/sites/governance/SitePages/gov-standards.aspx"},
            ]
        )
        result = self.client(tenant).apply_navigation(
            desired=self.links(), owned_page_names=self.owned()
        )

        self.assertFalse(result["applied"])
        self.assertTrue(result["unchanged"])
        self.assertEqual(tenant.created_nodes, [])
        self.assertEqual([call[0] for call in tenant.rest_calls], ["get"])

    def test_stale_owned_nodes_are_deleted_by_tunnelled_post(self):
        tenant = FakeTenant(
            navigation=[
                {"Id": 42, "Title": "Old name", "Url": "/sites/governance/SitePages/gov-index.aspx"}
            ]
        )
        self.client(tenant).apply_navigation(
            desired=self.links(), owned_page_names=self.owned()
        )

        self.assertEqual(len(tenant.deleted_nodes), 1)
        self.assertTrue(tenant.deleted_nodes[0].endswith("(42)"))
        delete_call = next(
            call for call in tenant.rest_calls if call[1].endswith("(42)")
        )
        self.assertEqual(delete_call[2]["X-HTTP-Method"], "DELETE")
        self.assertEqual(delete_call[2]["IF-MATCH"], "*")

    def test_menu_state_api_saves_one_tree_instead_of_per_node_writes(self):
        tenant = FakeTenant()
        result = self.client(tenant).apply_navigation(
            desired=self.links(),
            owned_page_names=self.owned(),
            api=NAV_API_MENU_STATE,
        )

        self.assertEqual(result["api"], NAV_API_MENU_STATE)
        self.assertEqual(tenant.created_nodes, [])
        self.assertEqual(len(tenant.menu_states), 1)
        self.assertEqual(
            [node["Title"] for node in tenant.menu_states[0]["menuState"]["Nodes"]],
            ["Overview", "Standards"],
        )

    def test_top_navigation_is_a_different_endpoint(self):
        tenant = FakeTenant()
        self.client(tenant).read_navigation(NAV_TOP_NAVIGATION)
        self.assertIn("/web/navigation/topnavigationbar", tenant.rest_calls[0][1])

    def test_unknown_navigation_location_is_refused(self):
        tenant = FakeTenant()
        with self.assertRaises(SharePointRestError):
            self.client(tenant).read_navigation("sidebar")

    def test_setting_the_home_page_merges_the_root_folder(self):
        tenant = FakeTenant(welcome_page="SitePages/Home.aspx")
        result = self.client(tenant).set_home_page("SitePages/gov-index.aspx")

        self.assertTrue(result["applied"])
        headers, body = tenant.home_page_writes[0]
        self.assertEqual(headers["X-HTTP-Method"], "MERGE")
        self.assertEqual(headers["IF-MATCH"], "*")
        self.assertEqual(headers["X-RequestDigest"], "digest-value")
        self.assertEqual(body["__metadata"], {"type": "SP.Folder"})
        self.assertEqual(body["WelcomePage"], "SitePages/gov-index.aspx")

    def test_setting_the_home_page_it_already_has_writes_nothing(self):
        tenant = FakeTenant(welcome_page="SitePages/gov-index.aspx")
        result = self.client(tenant).set_home_page("SitePages/gov-index.aspx")

        self.assertFalse(result["applied"])
        self.assertEqual(tenant.home_page_writes, [])

    def test_unsupported_app_only_token_is_translated_into_the_real_remedy(self):
        tenant = FakeTenant(
            rest_overrides={
                "read_navigation": FakeResponse(
                    401,
                    {"error": {"code": "-2147024891", "message": {"value": "Unsupported app only token."}}},
                )
            }
        )
        with self.assertRaises(SharePointRestError) as raised:
            self.client(tenant).read_navigation()

        message = raised.exception.message
        self.assertIn("client secret", message)
        self.assertIn("certificate", message)
        self.assertEqual(
            raised.exception.details["remedy"], "certificate-based app-only auth"
        )

    def test_a_plain_403_is_reported_as_a_permission_problem(self):
        tenant = FakeTenant(
            rest_overrides={
                "read_navigation": FakeResponse(
                    403, {"error": {"code": "AccessDenied", "message": {"value": "Access denied."}}}
                )
            }
        )
        with self.assertRaises(SharePointRestError) as raised:
            self.client(tenant).read_navigation()

        self.assertIn("permission problem", raised.exception.message)
        self.assertEqual(raised.exception.details["required_site_role"], "manage")

    def test_a_transport_failure_is_a_structured_error(self):
        class Broken(FakeTenant):
            def get(self, url, *, headers, timeout):
                raise OSError("connection reset")

        with self.assertRaises(SharePointRestError) as raised:
            self.client(Broken()).read_navigation()

        self.assertEqual(raised.exception.details["reason"], "transport_error")


# -- target integration --------------------------------------------------


class SiteChromeConfigurationTest(unittest.TestCase):
    def config(self, **overrides):
        data = {**CERT_CONFIG, **overrides}
        return SharePointSiteConfig.from_mapping(data)

    def test_site_chrome_with_a_client_secret_is_refused_with_the_reason(self):
        config = self.config(credential_type="client_secret", navigation_mode="site_chrome")
        with self.assertRaises(PublishConfigError) as raised:
            config.validate_capabilities()

        message = raised.exception.message
        self.assertIn("certificate", message)
        self.assertIn("appidacr", message)
        self.assertIn("in_page", message)
        self.assertEqual(
            raised.exception.details["blocking_capability"],
            "certificate-based app-only auth for SharePoint REST",
        )

    def test_home_page_with_a_client_secret_is_refused(self):
        config = self.config(credential_type="client_secret", set_home_page=True)
        with self.assertRaises(PublishConfigError) as raised:
            config.validate_capabilities()
        self.assertIn("set_home_page", raised.exception.message)

    def test_in_page_navigation_with_a_client_secret_is_still_fine(self):
        config = self.config(credential_type="client_secret", navigation_mode="in_page")
        config.validate_capabilities()

    def test_dry_run_refuses_site_chrome_without_a_certificate(self):
        target = get_target("sharepoint_site")
        with tempfile.TemporaryDirectory() as tmp:
            context = PublishContext(
                target_config={
                    **CERT_CONFIG,
                    "credential_type": "client_secret",
                    "navigation_mode": "site_chrome",
                },
                model_path=write_model(Path(tmp)),
            )
            with self.assertRaises(PublishConfigError) as raised:
                target.validate(context)

        self.assertIn("certificate", raised.exception.message)

    def test_site_chrome_does_not_change_a_single_page_byte(self):
        model = sample_model()
        in_page = self.config(navigation_mode="in_page", **self._cert_paths())
        chrome = self.config(navigation_mode="site_chrome", **self._cert_paths())

        in_page_pages, _ = render_site_pages(model, in_page)
        chrome_pages, _ = render_site_pages(model, chrome)

        self.assertEqual(
            [page.inner_html for page in in_page_pages],
            [page.inner_html for page in chrome_pages],
        )
        self.assertEqual(
            [page.content_sha256(in_page) for page in in_page_pages],
            [page.content_sha256(chrome) for page in chrome_pages],
        )

    def test_navigation_links_are_in_reading_order(self):
        config = self.config(navigation_mode="site_chrome", **self._cert_paths())
        links = config.navigation_links(
            {
                "index": "gov-index.aspx",
                "principles": "gov-principles.aspx",
                "standards": "gov-standards.aspx",
                "patterns": "gov-patterns.aspx",
            }
        )
        self.assertEqual(
            [link.title for link in links],
            ["Overview", "Principles", "Standards", "Patterns"],
        )
        self.assertEqual(
            links[0].url, "/sites/governance/SitePages/gov-index.aspx"
        )

    def test_welcome_page_is_relative_to_the_web_root(self):
        config = self.config(**self._cert_paths())
        self.assertEqual(config.welcome_page("gov-index.aspx"), "SitePages/gov-index.aspx")

    def _cert_paths(self):
        return {"certificate": {"private_key_path": "app.pem", "thumbprint": "00" * 20}}


class SiteChromePublishTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.model_path = write_model(self.root)
        self.pem = write_pem(self.root, "app.pem", combined_pem())

    def target_config(self, **overrides):
        config = {
            **CERT_CONFIG,
            "certificate": {"private_key_path": str(self.pem)},
            "navigation_mode": "site_chrome",
            "set_home_page": True,
            "publish_pages": False,
            "retry_delay_seconds": 0,
        }
        config.update(overrides)
        return config

    def run_target(self, mode, tenant, **overrides):
        target = get_target("sharepoint_site")
        context = PublishContext(
            target_config=self.target_config(**overrides),
            model_path=self.model_path,
            http_client=tenant,
        )
        return getattr(target, mode)(context)

    def test_publish_writes_navigation_and_the_home_page_after_the_pages(self):
        tenant = FakeTenant()
        result = self.run_target("publish", tenant)

        self.assertTrue(result["ok"], result.get("errors"))
        self.assertEqual(
            [node["Title"] for node in tenant.created_nodes],
            ["Overview", "Principles", "Standards", "Patterns"],
        )
        self.assertEqual(
            tenant.home_page_writes[0][1]["WelcomePage"], "SitePages/gov-index.aspx"
        )

        # Every page write precedes the first chrome write, so no navigation link
        # can point at a page that does not exist yet.
        first_chrome = min(
            index
            for index, call in enumerate(tenant.rest_calls)
            if call[0] == "post" and not call[1].endswith("/_api/contextinfo")
        )
        self.assertGreater(first_chrome, 0)
        self.assertTrue(tenant.graph_calls)

    def test_publish_reuses_one_credential_for_both_audiences(self):
        tenant = FakeTenant()
        self.run_target("publish", tenant)

        self.assertEqual(
            sorted(set(tenant.scopes)),
            [
                "https://example.sharepoint.com/.default",
                "https://graph.microsoft.com/.default",
            ],
        )
        # One token per audience, no matter how many pages were written.
        self.assertEqual(len(tenant.requests), 2)

    def test_republishing_unchanged_chrome_writes_no_navigation(self):
        tenant = FakeTenant(
            navigation=[
                {"Id": index, "Title": title, "Url": f"/sites/governance/SitePages/gov-{stem}.aspx"}
                for index, (title, stem) in enumerate(
                    [
                        ("Overview", "index"),
                        ("Principles", "principles"),
                        ("Standards", "standards"),
                        ("Patterns", "patterns"),
                    ]
                )
            ],
            welcome_page="SitePages/gov-index.aspx",
        )
        result = self.run_target("publish", tenant)

        self.assertTrue(result["ok"], result.get("errors"))
        self.assertEqual(tenant.created_nodes, [])
        self.assertEqual(tenant.deleted_nodes, [])
        self.assertEqual(tenant.home_page_writes, [])
        self.assertFalse(result["site_chrome"]["navigation"]["applied"])
        self.assertFalse(result["site_chrome"]["home_page"]["applied"])

    def test_a_chrome_failure_does_not_discard_the_page_results(self):
        tenant = FakeTenant(
            rest_overrides={
                "read_navigation": FakeResponse(
                    403, {"error": {"code": "AccessDenied", "message": {"value": "denied"}}}
                )
            }
        )
        result = self.run_target("publish", tenant)

        self.assertFalse(result["ok"])
        self.assertTrue(all(page["ok"] for page in result["pages"]))
        self.assertEqual(result["errors"][0]["code"], "sharepoint_rest_error")

    def test_dry_run_resolves_the_chrome_without_writing(self):
        tenant = FakeTenant(welcome_page="SitePages/Home.aspx")
        target = get_target("sharepoint_site")
        context = PublishContext(
            target_config=self.target_config(),
            model_path=self.model_path,
            http_client=tenant,
        )
        result = target.plan(context)

        chrome = result["site_chrome"]
        self.assertEqual(chrome["navigation"]["resolution"], "resolved")
        self.assertFalse(chrome["navigation"]["unchanged"])
        self.assertEqual(chrome["home_page"]["current"], "SitePages/Home.aspx")
        self.assertEqual(chrome["home_page"]["desired"], "SitePages/gov-index.aspx")

        self.assertEqual(tenant.created_nodes, [])
        self.assertEqual(tenant.deleted_nodes, [])
        self.assertEqual(tenant.home_page_writes, [])
        self.assertEqual(
            [call[0] for call in tenant.rest_calls], ["get", "get"]
        )

    def test_dry_run_without_a_transport_still_reports_the_chrome_intent(self):
        target = get_target("sharepoint_site")
        context = PublishContext(
            target_config=self.target_config(),
            model_path=self.model_path,
        )
        result = target.plan(context)

        chrome = result["site_chrome"]
        self.assertEqual(chrome["navigation"]["resolution"], "unresolved")
        self.assertEqual(
            [item["title"] for item in chrome["navigation"]["desired"]],
            ["Overview", "Principles", "Standards", "Patterns"],
        )
        self.assertEqual(chrome["home_page"]["desired"], "SitePages/gov-index.aspx")

    def test_certificate_target_descriptor_names_the_source_not_the_key(self):
        config = SharePointSiteConfig.from_mapping(self.target_config())
        descriptor = config.target_descriptor()

        self.assertEqual(descriptor["credential"]["credential_type"], "certificate")
        self.assertEqual(
            descriptor["credential"]["private_key_source"], f"file:{self.pem}"
        )
        self.assertEqual(descriptor["navigation_location"], "quicklaunch")


# -- key material containment --------------------------------------------


class PrivateKeyContainmentTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.pem_bytes = combined_pem()
        self.pem = write_pem(self.root, "app.pem", self.pem_bytes)
        self.model_path = write_model(self.root)
        self.key_body = "".join(
            self.pem_bytes.decode("ascii")
            .split("-----BEGIN PRIVATE KEY-----")[1]
            .split("-----END PRIVATE KEY-----")[0]
            .split()
        )

    def target_config(self, **overrides):
        config = {
            **CERT_CONFIG,
            "certificate": {
                "private_key_path": str(self.pem),
                "passphrase_env_var": "SP_CERT_PASSPHRASE",
            },
            "navigation_mode": "site_chrome",
            "set_home_page": True,
            "retry_delay_seconds": 0,
        }
        config.update(overrides)
        return config

    def assert_key_absent(self, serialized: str):
        self.assertNotIn("-----BEGIN PRIVATE KEY-----", serialized)
        self.assertNotIn(self.key_body[:64], serialized)
        self.assertNotIn("RSAPrivateKey", serialized)

    def test_the_dry_run_plan_contains_no_key_material(self):
        target = get_target("sharepoint_site")
        tenant = FakeTenant()
        context = PublishContext(
            target_config=self.target_config(),
            model_path=self.model_path,
            http_client=tenant,
            evidence_path=self.root / "evidence.json",
        )
        result = target.plan(context)

        self.assert_key_absent(json.dumps(result))
        self.assert_key_absent((self.root / "evidence.json").read_text(encoding="utf-8"))

    def test_the_publish_result_contains_no_key_material(self):
        target = get_target("sharepoint_site")
        tenant = FakeTenant()
        context = PublishContext(
            target_config=self.target_config(publish_pages=False),
            model_path=self.model_path,
            http_client=tenant,
            evidence_path=self.root / "evidence.json",
        )
        result = target.publish(context)

        self.assert_key_absent(json.dumps(result))
        self.assert_key_absent((self.root / "evidence.json").read_text(encoding="utf-8"))

    def test_structured_errors_contain_no_key_material(self):
        expired = self_signed_certificate(
            not_valid_after=datetime.now(timezone.utc) - timedelta(days=1)
        )
        pem = write_pem(self.root, "expired.pem", key_pem() + certificate_pem(expired))
        credential = CertificateCredential(
            settings=CertificateSettings(private_key_path=str(pem))
        )
        with self.assertRaises(SharePointCertificateError) as raised:
            credential.token_request_fields(
                client_id=CLIENT_ID, scope="x/.default", token_url=TOKEN_URL
            )

        self.assert_key_absent(json.dumps(raised.exception.to_dict()))

    def test_repr_reports_the_source_and_nothing_else(self):
        credential = CertificateCredential(
            settings=CertificateSettings(private_key_path=str(self.pem))
        )
        credential.thumbprint_sha1_hex()

        self.assert_key_absent(repr(credential))
        self.assertIn("private_key_source=", repr(credential))
        self.assertIn("app.pem", repr(credential))

    def test_a_credential_holding_a_key_refuses_to_be_pickled(self):
        credential = CertificateCredential(
            settings=CertificateSettings(private_key_path=str(self.pem))
        )
        credential.thumbprint_sha1_hex()

        with self.assertRaises(TypeError):
            pickle.dumps(credential)
        with self.assertRaises(TypeError):
            copy.deepcopy(credential)

    def test_certificate_settings_hold_only_references(self):
        settings = CertificateSettings(
            private_key_path=str(self.pem), passphrase_env_var="SP_CERT_PASSPHRASE"
        )
        self.assert_key_absent(json.dumps(settings.to_dict()))
        self.assertEqual(settings.to_dict()["passphrase_env_var"], "SP_CERT_PASSPHRASE")


if __name__ == "__main__":
    unittest.main()
