"""App-only credentials and per-resource token acquisition.

Two things live here that the rest of the package depends on:

1. **Two credential types.** A client secret is enough for every Microsoft Graph
   operation this tool performs. It is *not* enough for the classic SharePoint
   REST surface (`{tenant}.sharepoint.com/_api/...`), which rejects app-only
   tokens minted from a secret. So certificate-based client assertion auth is
   offered alongside the secret rather than replacing it: nobody who only
   publishes pages should have to stand up a PKI.

2. **Two token audiences.** `https://graph.microsoft.com/.default` and
   `https://{tenant}.sharepoint.com/.default` are different resources and yield
   different tokens. Presenting one to the other's endpoint fails. The cache
   here is therefore keyed by resource, and there is deliberately no
   "current token" attribute that could be read for the wrong audience.

Private key material never leaves this module. It is loaded lazily, held in a
name-mangled attribute, and the objects that hold it refuse to be pickled and
redact their own `repr`. Everything that reaches the CLI, the dry-run plan, or
publish evidence comes from `describe()`, which reports *sources* (a path, an
environment variable name) and never reads a byte of the key.
"""

from __future__ import annotations

import base64
import re
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, Mapping, Protocol
from urllib.parse import urlparse

from .errors import (
    MissingSecretError,
    PublishError,
    SharePointAuthError,
    SharePointCertificateError,
)

CREDENTIAL_SECRET = "client_secret"
CREDENTIAL_CERTIFICATE = "certificate"
CREDENTIAL_TYPES = (CREDENTIAL_SECRET, CREDENTIAL_CERTIFICATE)

GRAPH_RESOURCE = "https://graph.microsoft.com"

TOKEN_URL_TEMPLATE = "https://login.microsoftonline.com/{tenant_id}/oauth2/v2.0/token"
CLIENT_ASSERTION_TYPE = "urn:ietf:params:oauth:client-assertion-type:jwt-bearer"

# Learn documents PS256 for the assertion signature; RS256 has been accepted by
# the token endpoint for as long as certificate credentials have existed and is
# what most libraries still emit. RS256 is the default because it is the safer
# bet against an older tenant, and the algorithm is configurable so an operator
# who is told to use PS256 does not need a code change.
ASSERTION_ALGORITHMS = ("RS256", "PS256")

# Which thumbprint headers the assertion carries. Learn's current example sends
# only `x5t#S256`; Microsoft Q&A answers report Entra still matching on the
# SHA-1 `x5t` and returning AADSTS700027 without it. Sending both is the only
# choice that works either way, so it is the default. The other two modes exist
# because a tenant that rejects one of them can only be found by trying, and
# once found the answer has to be recordable in configuration.
THUMBPRINT_HEADERS_BOTH = "both"
THUMBPRINT_HEADERS_SHA1 = "sha1"
THUMBPRINT_HEADERS_SHA256 = "sha256"
THUMBPRINT_HEADER_MODES = (
    THUMBPRINT_HEADERS_BOTH,
    THUMBPRINT_HEADERS_SHA1,
    THUMBPRINT_HEADERS_SHA256,
)

# The assertion is single-use and short-lived. Ten minutes is inside every
# documented limit and leaves room for clock skew on a build agent.
ASSERTION_LIFETIME_SECONDS = 600

# How far ahead of expiry a certificate starts being reported as a problem.
#
# Thirty days because that is longer than the slowest part of the rotation:
# getting a tenant admin to upload a new public certificate to the app
# registration. A window shorter than the lead time on the human step is not a
# warning, it is a countdown. Configurable per target, because an organization
# with a slower change process needs a longer one.
CERTIFICATE_EXPIRY_WARNING_DAYS = 30

SECONDS_PER_DAY = 86400.0

# The four things that can be true about a credential's remaining life.
# `unobservable` is distinct from `unknown` on purpose: a client secret's expiry
# genuinely cannot be seen from here, which is a fact about the credential type,
# while `unknown` means this particular certificate could not be read and
# something may be wrong.
EXPIRY_OK = "ok"
EXPIRY_EXPIRING = "expiring"
EXPIRY_EXPIRED = "expired"
EXPIRY_UNKNOWN = "unknown"
EXPIRY_UNOBSERVABLE = "unobservable"

# The states an operator has to act on. Used by the CLI to decide whether to
# print a warning banner and by `--fail-on-credential-warning` to decide the
# exit code.
EXPIRY_ACTIONABLE = (EXPIRY_EXPIRING, EXPIRY_EXPIRED)


class _TokenHttpClient(Protocol):
    def post(self, url: str, *, data: Dict[str, str], timeout: int) -> Any:
        ...


def graph_scope() -> str:
    return f"{GRAPH_RESOURCE}/.default"


def sharepoint_resource(site_url: str) -> str:
    """Derive the SharePoint REST resource from a site URL.

    The audience is the tenant host, not the site path: a token for
    `https://contoso.sharepoint.com` is what `_api/...` on any site in that
    tenant expects.
    """
    parsed = urlparse(site_url)
    if not parsed.scheme or not parsed.hostname:
        raise SharePointCertificateError(
            "Cannot derive the SharePoint token audience because site_url is not an absolute URL.",
            details={"site_url": site_url},
        )
    return f"{parsed.scheme}://{parsed.hostname}"


def sharepoint_scope(site_url: str) -> str:
    return f"{sharepoint_resource(site_url)}/.default"


@dataclass(frozen=True)
class CertificateSettings:
    """Where to find the certificate, never the certificate itself.

    Every field is a path, an environment variable *name*, or a public
    identifier. This dataclass is safe to serialize; the loaded key is not, and
    is never stored here.
    """

    private_key_path: str = ""
    private_key_env_var: str = ""
    certificate_path: str = ""
    thumbprint: str = ""
    passphrase_env_var: str = ""
    assertion_algorithm: str = "RS256"
    assertion_thumbprint_headers: str = THUMBPRINT_HEADERS_BOTH
    expiry_warning_days: int = CERTIFICATE_EXPIRY_WARNING_DAYS

    def to_dict(self) -> Dict[str, str]:
        return {
            "private_key_path": self.private_key_path,
            "private_key_env_var": self.private_key_env_var,
            "certificate_path": self.certificate_path,
            "thumbprint": self.thumbprint,
            "passphrase_env_var": self.passphrase_env_var,
            "assertion_algorithm": self.assertion_algorithm,
            "assertion_thumbprint_headers": self.assertion_thumbprint_headers,
        }


class ClientSecretCredential:
    """Client secret read from the environment at token time."""

    kind = CREDENTIAL_SECRET

    def __init__(self, *, env_var: str, environ: Dict[str, str] | None = None):
        self._env_var = env_var
        self._environ = environ

    def describe(self) -> Dict[str, str]:
        return {"credential_type": self.kind, "credential_env_var": self._env_var}

    def expiry_status(self) -> Dict[str, Any]:
        """A client secret's expiry is not visible from here, and says so.

        Entra sets the expiry on the app registration; the secret arrives as an
        opaque string in an environment variable with no metadata attached.
        Reporting `unobservable` rather than `ok` matters: `ok` would be a claim
        this code cannot support, and a secret expiring is the same outage as a
        certificate expiring.
        """
        return {
            "state": EXPIRY_UNOBSERVABLE,
            "credential_type": self.kind,
            "reason": (
                "A client secret carries no expiry date this tool can read. Track "
                "it on the app registration in Entra, where it was issued."
            ),
        }

    def token_request_fields(
        self, *, client_id: str, scope: str, token_url: str
    ) -> Dict[str, str]:
        secret = self._env().get(self._env_var, "")
        if not secret:
            raise MissingSecretError(
                f"Client secret not found in environment variable '{self._env_var}'.",
                details={"credential_env_var": self._env_var},
            )
        return {
            "grant_type": "client_credentials",
            "client_id": client_id,
            "client_secret": secret,
            "scope": scope,
        }

    def _env(self) -> Dict[str, str]:
        if self._environ is not None:
            return self._environ
        import os

        return dict(os.environ)

    def __repr__(self) -> str:
        return f"ClientSecretCredential(env_var={self._env_var!r})"


class CertificateCredential:
    """RSA private key plus certificate, used to sign a client assertion.

    The key is loaded on first use rather than at construction so that a dry run
    can describe the credential without touching the file, and so that a
    validation pass never has to hold key material.
    """

    kind = CREDENTIAL_CERTIFICATE

    def __init__(
        self,
        *,
        settings: CertificateSettings,
        environ: Dict[str, str] | None = None,
        clock: Callable[[], float] = time.time,
    ):
        self._settings = settings
        self._environ = environ
        self._clock = clock
        self.__loaded: _LoadedCertificate | None = None

    def describe(self) -> Dict[str, str]:
        """Describe the credential without reading the key.

        This is what reaches the dry-run plan and publish evidence, so it names
        sources only.
        """
        described = {
            "credential_type": self.kind,
            "assertion_algorithm": self._settings.assertion_algorithm,
            "assertion_thumbprint_headers": self._settings.assertion_thumbprint_headers,
            "private_key_source": self._private_key_source(),
        }
        if self._settings.certificate_path:
            described["certificate_path"] = self._settings.certificate_path
        if self._settings.thumbprint:
            described["thumbprint_source"] = "config"
        else:
            described["thumbprint_source"] = "certificate"
        return described

    def expiry_status(self) -> Dict[str, Any]:
        """How much life the certificate has left, without ever raising.

        This is the only part of the credential surface that has to open the
        PEM, and it is called on dry run as well as publish -- which is the whole
        point, because the failure this exists to prevent is a publish that works
        every day until the expiry date and then stops. It reads only the
        certificate's `notAfter`; the private key it loads alongside is held in
        the same guarded wrapper as always and nothing about it is returned.

        It never raises because it is a diagnostic. A dry run on a branch where
        the PEM is not present must still produce a plan, so an unreadable key
        is reported as `unknown` with the reason attached rather than becoming a
        failure in its own right.
        """
        status: Dict[str, Any] = {
            "credential_type": self.kind,
            "warning_days": self._settings.expiry_warning_days,
            "private_key_source": self._private_key_source(),
        }
        try:
            loaded = self._load()
        except PublishError as exc:
            return {**status, "state": EXPIRY_UNKNOWN, "reason": exc.message}
        except Exception as exc:  # noqa: BLE001 - a diagnostic must not throw
            return {**status, "state": EXPIRY_UNKNOWN, "reason": str(exc)}

        if loaded.not_valid_after is None:
            return {
                **status,
                "state": EXPIRY_UNKNOWN,
                "reason": (
                    "The credential is configured with a thumbprint rather than a "
                    "certificate, so its expiry date is not available here. Set "
                    "certificate.certificate_path, or include the CERTIFICATE "
                    "block in the PEM, to make expiry visible."
                ),
            }

        remaining = loaded.not_valid_after - self._clock()
        days = remaining / SECONDS_PER_DAY
        status.update(
            {
                "not_valid_after": loaded.not_valid_after_text,
                "days_remaining": int(days // 1) if days >= 0 else -int((-days) // 1 + 1),
            }
        )
        if remaining <= 0:
            status["state"] = EXPIRY_EXPIRED
            status["message"] = (
                f"The SharePoint certificate expired on {loaded.not_valid_after_text}. "
                "Publishing through this credential is already failing. See the "
                "rotation runbook in docs/sharepoint_tenant_verification.md."
            )
        elif days <= self._settings.expiry_warning_days:
            status["state"] = EXPIRY_EXPIRING
            status["message"] = (
                f"The SharePoint certificate expires on {loaded.not_valid_after_text}, "
                f"in {int(days)} day(s). Rotate it now: generate the replacement, "
                "upload it alongside the current one, then swap the PEM. See the "
                "rotation runbook in docs/sharepoint_tenant_verification.md."
            )
        else:
            status["state"] = EXPIRY_OK
        return status

    def validate(self) -> None:
        """Check the configuration shape without reading the key."""
        settings = self._settings
        if settings.assertion_algorithm not in ASSERTION_ALGORITHMS:
            raise SharePointCertificateError(
                "Unsupported client assertion algorithm "
                f"'{settings.assertion_algorithm}'. Use one of: "
                f"{', '.join(ASSERTION_ALGORITHMS)}.",
                details={"assertion_algorithm": settings.assertion_algorithm},
            )
        if settings.assertion_thumbprint_headers not in THUMBPRINT_HEADER_MODES:
            raise SharePointCertificateError(
                "Unsupported client assertion thumbprint header mode "
                f"'{settings.assertion_thumbprint_headers}'. Use one of: "
                f"{', '.join(THUMBPRINT_HEADER_MODES)}. Leave it unset unless a "
                "tenant verification run recommended otherwise.",
                details={
                    "assertion_thumbprint_headers": settings.assertion_thumbprint_headers
                },
            )
        if not settings.private_key_path and not settings.private_key_env_var:
            raise SharePointCertificateError(
                "Certificate auth needs a private key. Set publishing."
                "<target>.certificate.private_key_path to a PEM file, or "
                "certificate.private_key_env_var to the name of an environment "
                "variable holding the PEM.",
                details={"credential_type": self.kind},
            )
        # Whether a thumbprint is available cannot be decided without opening the
        # PEM, because the certificate is commonly in the same file. That check
        # therefore belongs to the load, not to validation, which must stay
        # free of key material.

    def token_request_fields(
        self, *, client_id: str, scope: str, token_url: str
    ) -> Dict[str, str]:
        self.validate()
        assertion = self._client_assertion(client_id=client_id, token_url=token_url)
        return {
            "grant_type": "client_credentials",
            "client_id": client_id,
            "scope": scope,
            "client_assertion_type": CLIENT_ASSERTION_TYPE,
            "client_assertion": assertion,
        }

    def thumbprint_sha1_hex(self) -> str:
        """Expose the SHA-1 thumbprint, which is public and non-secret.

        Useful for telling an operator which certificate the tool actually
        loaded when the app registration has more than one.
        """
        loaded = self._load()
        return loaded.sha1_hex

    def _client_assertion(self, *, client_id: str, token_url: str) -> str:
        loaded = self._load()
        self._reject_if_expired(loaded)

        header: Dict[str, Any] = {
            "alg": self._settings.assertion_algorithm,
            "typ": "JWT",
        }
        # Learn's current example carries only `x5t#S256`, while the token
        # endpoint has historically matched the certificate on the SHA-1 `x5t`
        # and returns AADSTS700027 when it is absent. Sending both satisfies
        # either behaviour and costs nothing, so `both` is the default; the
        # narrower modes exist so a tenant that rejects one form can be
        # accommodated without a code change.
        mode = self._settings.assertion_thumbprint_headers or THUMBPRINT_HEADERS_BOTH
        if loaded.sha1_x5t and mode in (THUMBPRINT_HEADERS_BOTH, THUMBPRINT_HEADERS_SHA1):
            header["x5t"] = loaded.sha1_x5t
        if loaded.sha256_x5t and mode in (
            THUMBPRINT_HEADERS_BOTH,
            THUMBPRINT_HEADERS_SHA256,
        ):
            header["x5t#S256"] = loaded.sha256_x5t
        if "x5t" not in header and "x5t#S256" not in header:
            # Entra locates the certificate by the thumbprint in the header, so
            # an assertion without one can only fail with AADSTS700027. Failing
            # here names the real cause instead.
            raise SharePointCertificateError(
                "The client assertion would carry no certificate thumbprint, so "
                "Entra could not identify the credential. "
                f"assertion_thumbprint_headers is '{mode}' but the loaded "
                "certificate does not supply that digest. Set it to 'both', or "
                "supply the certificate so both thumbprints can be computed.",
                details={
                    "assertion_thumbprint_headers": mode,
                    "private_key_source": self._private_key_source(),
                },
            )

        issued_at = int(self._clock())
        claims = {
            "aud": token_url,
            "iss": client_id,
            "sub": client_id,
            "jti": str(uuid.uuid4()),
            "nbf": issued_at,
            "exp": issued_at + ASSERTION_LIFETIME_SECONDS,
            "iat": issued_at,
        }

        signing_input = b".".join(
            (_b64url_json(header).encode("ascii"), _b64url_json(claims).encode("ascii"))
        )
        signature = loaded.sign(signing_input, self._settings.assertion_algorithm)
        return f"{signing_input.decode('ascii')}.{_b64url_bytes(signature)}"

    def _reject_if_expired(self, loaded: _LoadedCertificate) -> None:
        if loaded.not_valid_after is None:
            return
        if self._clock() > loaded.not_valid_after:
            raise SharePointCertificateError(
                "The SharePoint certificate credential expired on "
                f"{loaded.not_valid_after_text}. Generate a new certificate, "
                "upload it to the app registration, and point "
                "certificate.private_key_path at the new key. Until then, "
                "navigation and home-page automation cannot run; page "
                "publishing still works with a client secret.",
                details={
                    "not_valid_after": loaded.not_valid_after_text,
                    "private_key_source": self._private_key_source(),
                },
            )

    def _load(self) -> _LoadedCertificate:
        if self.__loaded is None:
            self.__loaded = _load_certificate(
                settings=self._settings,
                environ=self._env(),
            )
        return self.__loaded

    def _private_key_source(self) -> str:
        if self._settings.private_key_path:
            return f"file:{self._settings.private_key_path}"
        if self._settings.private_key_env_var:
            return f"env:{self._settings.private_key_env_var}"
        return "unset"

    def _env(self) -> Dict[str, str]:
        if self._environ is not None:
            return self._environ
        import os

        return dict(os.environ)

    def __repr__(self) -> str:
        # Guards against a stray f-string or logging call putting key material
        # into a build log.
        return f"CertificateCredential(private_key_source={self._private_key_source()!r})"

    def __getstate__(self) -> Dict[str, Any]:
        raise TypeError(
            "CertificateCredential holds private key material and cannot be "
            "serialized or copied."
        )


class _LoadedCertificate:
    """A loaded private key and its public thumbprints.

    Not a dataclass on purpose: dataclasses generate a `repr` that would print
    the key object, and `asdict` would walk into it.
    """

    __slots__ = ("_private_key", "sha1_x5t", "sha256_x5t", "sha1_hex", "not_valid_after")

    def __init__(
        self,
        *,
        private_key: Any,
        sha1_x5t: str,
        sha256_x5t: str,
        sha1_hex: str,
        not_valid_after: float | None,
    ):
        self._private_key = private_key
        self.sha1_x5t = sha1_x5t
        self.sha256_x5t = sha256_x5t
        self.sha1_hex = sha1_hex
        self.not_valid_after = not_valid_after

    @property
    def not_valid_after_text(self) -> str:
        if self.not_valid_after is None:
            return "unknown"
        from datetime import datetime, timezone

        return datetime.fromtimestamp(self.not_valid_after, tz=timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        )

    def sign(self, signing_input: bytes, algorithm: str) -> bytes:
        crypto = _import_cryptography()
        hashes = crypto["hashes"]
        padding = crypto["padding"]
        if algorithm == "PS256":
            pad = padding.PSS(
                mgf=padding.MGF1(hashes.SHA256()),
                salt_length=padding.PSS.DIGEST_LENGTH,
            )
        else:
            pad = padding.PKCS1v15()
        try:
            return self._private_key.sign(signing_input, pad, hashes.SHA256())
        except Exception as exc:
            raise SharePointCertificateError(
                "Failed to sign the client assertion with the configured "
                "private key. The key must be an RSA key; elliptic-curve keys "
                "are not accepted by the token endpoint for client assertions.",
                details={"assertion_algorithm": algorithm},
            ) from exc

    def __repr__(self) -> str:
        return f"_LoadedCertificate(sha1={self.sha1_hex!r})"

    def __getstate__(self) -> Dict[str, Any]:
        raise TypeError("_LoadedCertificate holds private key material.")


class _CachedToken:
    __slots__ = ("resource", "token", "expires_at")

    def __init__(self, *, resource: str, token: str, expires_at: float):
        self.resource = resource
        self.token = token
        self.expires_at = expires_at


class TokenProvider:
    """Acquires app-only tokens and caches them per resource.

    One provider serves one credential and every resource that credential is
    used against. The cache is a mapping keyed by normalized resource, and
    `token_for` re-checks the stored resource before returning: a token minted
    for Graph must never be handed to a caller asking for SharePoint REST, and
    the failure mode if it were would be a confusing 401 from the far end.
    """

    EXPIRY_SAFETY_SECONDS = 60

    def __init__(
        self,
        *,
        tenant_id: str,
        client_id: str,
        credential: ClientSecretCredential | CertificateCredential,
        http_client: _TokenHttpClient,
        clock: Callable[[], float] = time.time,
        timeout: int = 30,
    ):
        self._tenant_id = tenant_id
        self._client_id = client_id
        self._credential = credential
        self._http_client = http_client
        self._clock = clock
        self._timeout = timeout
        self._cache: Dict[str, _CachedToken] = {}
        self.token_requests: list[str] = []

    @property
    def credential_type(self) -> str:
        return self._credential.kind

    def describe(self) -> Dict[str, str]:
        return self._credential.describe()

    def token_for(self, resource: str) -> str:
        normalized = _normalize_resource(resource)
        cached = self._cache.get(normalized)
        if (
            cached is not None
            and cached.resource == normalized
            and cached.expires_at > self._clock()
        ):
            return cached.token

        token, expires_in = self._request_token(normalized)
        self._cache[normalized] = _CachedToken(
            resource=normalized,
            token=token,
            expires_at=self._clock() + max(0.0, expires_in - self.EXPIRY_SAFETY_SECONDS),
        )
        return token

    def auth_headers(self, resource: str) -> Dict[str, str]:
        return {"Authorization": f"Bearer {self.token_for(resource)}"}

    def _request_token(self, resource: str) -> tuple[str, float]:
        token_url = TOKEN_URL_TEMPLATE.format(tenant_id=self._tenant_id)
        fields = self._credential.token_request_fields(
            client_id=self._client_id,
            scope=f"{resource}/.default",
            token_url=token_url,
        )
        self.token_requests.append(resource)
        response: Any = None
        try:
            response = self._http_client.post(token_url, data=fields, timeout=self._timeout)
            response.raise_for_status()
            payload = response.json()
            token = payload["access_token"]
            expires_in = float(payload.get("expires_in", 3600))
        except SharePointCertificateError:
            raise
        except Exception as exc:
            raise SharePointAuthError(
                f"Failed to acquire an app-only token for {resource}.",
                details={
                    "resource": resource,
                    "credential_type": self._credential.kind,
                    **token_error_detail(response),
                },
            ) from exc
        return token, expires_in


AADSTS_CODE_RE = re.compile(r"AADSTS\d{4,6}")


def token_error_detail(response: Any) -> Dict[str, Any]:
    """Extract what the token endpoint said about a refused request.

    Worth capturing because the whole remedy hangs on the `AADSTS` code:
    `AADSTS700027` means the certificate could not be located from the
    assertion header, which is a header-shape problem, while `AADSTS7000215`
    means the secret is wrong, which is not. Without this the caller sees only
    "failed to acquire a token".

    A token *error* body is safe to record: the credential travelled in the
    request, and the response carries a code, a description, and correlation
    ids. The description is still passed through the redactor by callers, and
    nothing here reads the request.
    """
    if response is None:
        return {}

    detail: Dict[str, Any] = {"status_code": getattr(response, "status_code", 0)}
    payload: Any = None
    try:
        payload = response.json()
    except Exception:
        payload = None

    description = ""
    if isinstance(payload, Mapping):
        if payload.get("error"):
            detail["token_error"] = str(payload.get("error", ""))[:200]
        description = str(payload.get("error_description", ""))[:500]
        if description:
            detail["token_error_description"] = description
        if payload.get("correlation_id"):
            detail["correlation_id"] = str(payload.get("correlation_id", ""))[:100]
    else:
        text = getattr(response, "text", "") or ""
        if text:
            description = text[:500]
            detail["response_text"] = description

    codes = sorted(set(AADSTS_CODE_RE.findall(description)))
    if codes:
        detail["aadsts_codes"] = codes
    return detail


def build_credential(
    *,
    credential_type: str,
    credential_env_var: str,
    certificate: CertificateSettings | None = None,
    environ: Dict[str, str] | None = None,
) -> ClientSecretCredential | CertificateCredential:
    if credential_type == CREDENTIAL_SECRET:
        return ClientSecretCredential(env_var=credential_env_var, environ=environ)
    if credential_type == CREDENTIAL_CERTIFICATE:
        return CertificateCredential(
            settings=certificate or CertificateSettings(),
            environ=environ,
        )
    raise SharePointCertificateError(
        f"Unknown credential_type '{credential_type}'. Use one of: "
        f"{', '.join(CREDENTIAL_TYPES)}.",
        details={"credential_type": credential_type},
    )


def _normalize_resource(resource: str) -> str:
    normalized = resource.strip().rstrip("/")
    if normalized.endswith("/.default"):
        normalized = normalized[: -len("/.default")]
    if not normalized:
        raise SharePointAuthError("A token resource is required.")
    return normalized


def _b64url_bytes(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _b64url_json(payload: Dict[str, Any]) -> str:
    import json

    encoded = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    return _b64url_bytes(encoded)


def _import_cryptography() -> Dict[str, Any]:
    try:
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import padding
        from cryptography import x509
    except ImportError as exc:
        raise SharePointCertificateError(
            "Certificate auth needs the 'cryptography' package. Install it with "
            "'python -m pip install \"docs-studio-publish[certificate-auth]\"' "
            "or 'python -m pip install cryptography'. Client-secret auth does "
            "not need it.",
            details={"missing_package": "cryptography"},
        ) from exc
    return {
        "hashes": hashes,
        "serialization": serialization,
        "padding": padding,
        "x509": x509,
    }


def _read_pem(*, settings: CertificateSettings, environ: Dict[str, str]) -> bytes:
    if settings.private_key_path:
        path = Path(settings.private_key_path)
        try:
            return path.read_bytes()
        except OSError as exc:
            raise SharePointCertificateError(
                f"Cannot read the private key PEM at '{settings.private_key_path}'.",
                details={"private_key_source": f"file:{settings.private_key_path}"},
            ) from exc

    raw = environ.get(settings.private_key_env_var, "")
    if not raw:
        raise SharePointCertificateError(
            "Private key not found in environment variable "
            f"'{settings.private_key_env_var}'.",
            details={"private_key_source": f"env:{settings.private_key_env_var}"},
        )
    if "-----BEGIN" in raw:
        return raw.encode("utf-8")
    try:
        return base64.b64decode(raw, validate=True)
    except Exception as exc:
        raise SharePointCertificateError(
            f"Environment variable '{settings.private_key_env_var}' is neither "
            "a PEM block nor base64-encoded PEM.",
            details={"private_key_source": f"env:{settings.private_key_env_var}"},
        ) from exc


def _load_certificate(
    *, settings: CertificateSettings, environ: Dict[str, str]
) -> _LoadedCertificate:
    crypto = _import_cryptography()
    serialization = crypto["serialization"]
    hashes = crypto["hashes"]
    x509 = crypto["x509"]

    pem = _read_pem(settings=settings, environ=environ)
    password: bytes | None = None
    if settings.passphrase_env_var:
        passphrase = environ.get(settings.passphrase_env_var, "")
        password = passphrase.encode("utf-8") if passphrase else None

    try:
        private_key = serialization.load_pem_private_key(pem, password=password)
    except TypeError as exc:
        # cryptography raises TypeError when a password is supplied for an
        # unencrypted key, or omitted for an encrypted one.
        raise SharePointCertificateError(
            "The private key PEM is encrypted and no passphrase was supplied, "
            "or a passphrase was supplied for an unencrypted key. Set "
            "certificate.passphrase_env_var to the environment variable holding "
            "the passphrase, or clear it.",
            details={"passphrase_env_var": settings.passphrase_env_var},
        ) from exc
    except ValueError as exc:
        raise SharePointCertificateError(
            "The private key PEM could not be parsed. Check that the file holds "
            "an unwrapped PRIVATE KEY block and that the passphrase is correct.",
            details={
                "private_key_source": (
                    f"file:{settings.private_key_path}"
                    if settings.private_key_path
                    else f"env:{settings.private_key_env_var}"
                )
            },
        ) from exc

    certificate_pem = pem
    if settings.certificate_path:
        try:
            certificate_pem = Path(settings.certificate_path).read_bytes()
        except OSError as exc:
            raise SharePointCertificateError(
                f"Cannot read the certificate at '{settings.certificate_path}'.",
                details={"certificate_path": settings.certificate_path},
            ) from exc

    sha1_x5t = ""
    sha256_x5t = ""
    sha1_hex = ""
    not_valid_after: float | None = None
    if b"-----BEGIN CERTIFICATE-----" in certificate_pem:
        try:
            certificate = x509.load_pem_x509_certificate(certificate_pem)
        except ValueError as exc:
            raise SharePointCertificateError(
                "The certificate PEM could not be parsed.",
                details={"certificate_path": settings.certificate_path},
            ) from exc
        sha1_digest = certificate.fingerprint(hashes.SHA1())
        sha1_x5t = _b64url_bytes(sha1_digest)
        sha1_hex = sha1_digest.hex().upper()
        sha256_x5t = _b64url_bytes(certificate.fingerprint(hashes.SHA256()))
        expiry = getattr(certificate, "not_valid_after_utc", None)
        if expiry is None:
            expiry = certificate.not_valid_after
        not_valid_after = expiry.timestamp()
    elif settings.thumbprint:
        thumbprint_hex = settings.thumbprint.replace(":", "").replace(" ", "").strip()
        try:
            digest = bytes.fromhex(thumbprint_hex)
        except ValueError as exc:
            raise SharePointCertificateError(
                "certificate.thumbprint must be a hex thumbprint, for example "
                "the 40-character SHA-1 value shown on the app registration.",
                details={"thumbprint_length": len(thumbprint_hex)},
            ) from exc
        if len(digest) == 20:
            sha1_x5t = _b64url_bytes(digest)
            sha1_hex = digest.hex().upper()
        elif len(digest) == 32:
            sha256_x5t = _b64url_bytes(digest)
        else:
            raise SharePointCertificateError(
                "certificate.thumbprint must be a 40-character SHA-1 or "
                "64-character SHA-256 hex thumbprint.",
                details={"thumbprint_length": len(thumbprint_hex)},
            )
    else:
        raise SharePointCertificateError(
            "No certificate thumbprint is available. Either include the "
            "CERTIFICATE block in the PEM, set certificate.certificate_path, or "
            "set certificate.thumbprint.",
            details={"credential_type": CREDENTIAL_CERTIFICATE},
        )

    return _LoadedCertificate(
        private_key=private_key,
        sha1_x5t=sha1_x5t,
        sha256_x5t=sha256_x5t,
        sha1_hex=sha1_hex,
        not_valid_after=not_valid_after,
    )
