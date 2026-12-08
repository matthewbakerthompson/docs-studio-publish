"""Warning about a certificate before it expires, rather than when it does.

`credentials.py` already refuses an expired certificate with a clean message at
the moment it tries to sign. That is correct and it is also too late: the
publish worked yesterday and stops today. These tests cover the part that
happens *ahead* of that moment -- the expiry window, where it surfaces, and the
`check-credential` command that exists so the warning is not tied to somebody
happening to publish.
"""

from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

from docs_studio_publish import cli
from docs_studio_publish.credentials import (
    CERTIFICATE_EXPIRY_WARNING_DAYS,
    EXPIRY_EXPIRED,
    EXPIRY_EXPIRING,
    EXPIRY_OK,
    EXPIRY_UNKNOWN,
    EXPIRY_UNOBSERVABLE,
    CertificateCredential,
    CertificateSettings,
    ClientSecretCredential,
)
from docs_studio_publish.errors import PublishConfigError
from docs_studio_publish.targets.sharepoint_site import (
    SharePointSiteConfig,
    credential_warnings,
)

_KEY_CACHE = {}


def rsa_key():
    if "key" not in _KEY_CACHE:
        _KEY_CACHE["key"] = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return _KEY_CACHE["key"]


def certificate_expiring_in(days: float):
    key = rsa_key()
    now = datetime.now(timezone.utc)
    not_valid_after = now + timedelta(days=days)
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "ea-governance-publisher")])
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


def pem_for(certificate) -> bytes:
    key_bytes = rsa_key().private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    return key_bytes + certificate.public_bytes(serialization.Encoding.PEM)


class CertificateExpiryStatusTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def credential(self, days: float, *, warning_days: int = CERTIFICATE_EXPIRY_WARNING_DAYS):
        path = self.root / f"cert-{days}.pem"
        path.write_bytes(pem_for(certificate_expiring_in(days)))
        return CertificateCredential(
            settings=CertificateSettings(
                private_key_path=str(path), expiry_warning_days=warning_days
            )
        )

    def test_a_certificate_well_inside_its_life_reports_ok(self):
        status = self.credential(200).expiry_status()

        self.assertEqual(status["state"], EXPIRY_OK)
        self.assertGreater(status["days_remaining"], 150)
        self.assertNotIn("message", status)

    def test_a_certificate_inside_the_window_reports_the_date_and_the_remedy(self):
        status = self.credential(10).expiry_status()

        self.assertEqual(status["state"], EXPIRY_EXPIRING)
        self.assertLessEqual(status["days_remaining"], 10)
        self.assertIn("rotation runbook", status["message"].lower())
        self.assertIn(status["not_valid_after"][:10], status["message"])

    def test_the_window_is_configurable_per_target(self):
        """A slower change process needs a longer runway, not a code change."""
        self.assertEqual(self.credential(60).expiry_status()["state"], EXPIRY_OK)
        self.assertEqual(
            self.credential(60, warning_days=90).expiry_status()["state"],
            EXPIRY_EXPIRING,
        )

    def test_an_already_expired_certificate_reports_expired(self):
        status = self.credential(-2).expiry_status()

        self.assertEqual(status["state"], EXPIRY_EXPIRED)
        self.assertLess(status["days_remaining"], 0)
        self.assertIn("expired", status["message"].lower())

    def test_an_unreadable_key_is_unknown_rather_than_an_exception(self):
        """A dry run on a branch with no PEM still has to produce a plan."""
        credential = CertificateCredential(
            settings=CertificateSettings(private_key_path=str(self.root / "absent.pem"))
        )

        status = credential.expiry_status()

        self.assertEqual(status["state"], EXPIRY_UNKNOWN)
        self.assertIn("absent.pem", status["reason"])

    def test_a_thumbprint_only_credential_says_the_expiry_is_not_visible(self):
        key_only = self.root / "key.pem"
        key_only.write_bytes(
            rsa_key().private_bytes(
                encoding=serialization.Encoding.PEM,
                format=serialization.PrivateFormat.PKCS8,
                encryption_algorithm=serialization.NoEncryption(),
            )
        )
        credential = CertificateCredential(
            settings=CertificateSettings(
                private_key_path=str(key_only), thumbprint="AB" * 20
            )
        )

        status = credential.expiry_status()

        self.assertEqual(status["state"], EXPIRY_UNKNOWN)
        self.assertIn("certificate_path", status["reason"])

    def test_a_client_secret_reports_unobservable_rather_than_ok(self):
        """`ok` would be a claim this code cannot support."""
        status = ClientSecretCredential(env_var="SHAREPOINT_CLIENT_SECRET").expiry_status()

        self.assertEqual(status["state"], EXPIRY_UNOBSERVABLE)
        self.assertIn("Entra", status["reason"])

    def test_expiry_status_leaks_no_key_material(self):
        pem = pem_for(certificate_expiring_in(5)).decode("ascii")
        status = self.credential(5).expiry_status()

        serialized = json.dumps(status)
        self.assertNotIn("PRIVATE KEY", serialized)
        for line in pem.splitlines():
            if line and not line.startswith("-----"):
                self.assertNotIn(line, serialized)


class TargetDescriptorExpiryTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def config_for(self, days: float, **certificate_extra):
        path = self.root / "cert.pem"
        path.write_bytes(pem_for(certificate_expiring_in(days)))
        return SharePointSiteConfig.from_mapping(
            {
                "tenant_id": "tenant",
                "client_id": "client",
                "site_url": "https://contoso.sharepoint.com/sites/gov",
                "credential_type": "certificate",
                "certificate": {"private_key_path": str(path), **certificate_extra},
            }
        )

    def test_the_descriptor_carries_the_expiry_so_evidence_does_too(self):
        descriptor = self.config_for(200).target_descriptor()

        self.assertEqual(descriptor["credential_expiry"]["state"], EXPIRY_OK)
        self.assertIn("not_valid_after", descriptor["credential_expiry"])
        # describe() is still contractually forbidden from opening the key file,
        # so the expiry lives beside it rather than inside it.
        self.assertNotIn("not_valid_after", descriptor["credential"])

    def test_only_an_actionable_state_becomes_a_warning(self):
        self.assertEqual(credential_warnings(self.config_for(200).target_descriptor()), [])

        warnings = credential_warnings(self.config_for(5).target_descriptor())

        self.assertEqual(len(warnings), 1)
        self.assertEqual(warnings[0]["kind"], "credential_expiry")
        self.assertEqual(warnings[0]["state"], EXPIRY_EXPIRING)

    def test_an_expiry_window_typo_is_a_configuration_error(self):
        """A misspelled certificate key must not read as "not configured"."""
        with self.assertRaises(PublishConfigError) as raised:
            self.config_for(200, expiry_warn_days=30)

        self.assertIn(
            "certificate.expiry_warn_days", raised.exception.details["invalid_fields"]
        )


class CheckCredentialCommandTest(unittest.TestCase):
    """The command that can run on a schedule, which is the only real monitoring."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def write_config(self, days: float | None, **certificate_extra):
        certificate = dict(certificate_extra)
        if days is not None:
            pem = self.root / "cert.pem"
            pem.write_bytes(pem_for(certificate_expiring_in(days)))
            certificate["private_key_path"] = str(pem)
        config_path = self.root / "config.json"
        config_path.write_text(
            json.dumps(
                {
                    "publishing": {
                        "sharepoint_site": {
                            "tenant_id": "tenant",
                            "client_id": "client",
                            "site_url": "https://contoso.sharepoint.com/sites/gov",
                            "credential_type": "certificate",
                            "certificate": certificate,
                        }
                    }
                }
            ),
            encoding="utf-8",
        )
        return config_path

    def run_cli(self, argv):
        stdout = io.StringIO()
        stderr = io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = cli.main(argv)
        return code, stdout.getvalue(), stderr.getvalue()

    def check(self, config_path, *extra):
        return self.run_cli(
            ["check-credential", "--config", str(config_path), "--json", *extra]
        )

    def test_a_healthy_certificate_exits_zero(self):
        code, stdout, _stderr = self.check(self.write_config(200))

        self.assertEqual(code, 0)
        self.assertEqual(json.loads(stdout)["expiry"]["state"], EXPIRY_OK)

    def test_a_certificate_inside_the_window_exits_five(self):
        code, stdout, stderr = self.check(self.write_config(10))

        self.assertEqual(code, cli.EXIT_CREDENTIAL_WARNING)
        self.assertEqual(json.loads(stdout)["expiry"]["state"], EXPIRY_EXPIRING)
        self.assertIn("WARNING", stderr)

    def test_an_expired_certificate_exits_one(self):
        code, stdout, _stderr = self.check(self.write_config(-1))

        self.assertEqual(code, 1)
        self.assertEqual(json.loads(stdout)["expiry"]["state"], EXPIRY_EXPIRED)

    def test_an_unreadable_credential_exits_four_rather_than_passing(self):
        config_path = self.write_config(None, private_key_path=str(self.root / "gone.pem"))

        code, stdout, _stderr = self.check(config_path)

        self.assertEqual(code, cli.EXIT_CREDENTIAL_UNKNOWN)
        self.assertEqual(json.loads(stdout)["expiry"]["state"], EXPIRY_UNKNOWN)

    def test_the_window_can_be_widened_for_a_forward_look(self):
        config_path = self.write_config(60)

        self.assertEqual(self.check(config_path)[0], 0)
        self.assertEqual(
            self.check(config_path, "--warning-days", "90")[0],
            cli.EXIT_CREDENTIAL_WARNING,
        )

    def test_human_output_names_the_date_and_the_window(self):
        code, stdout, _stderr = self.run_cli(
            ["check-credential", "--config", str(self.write_config(10))]
        )

        self.assertEqual(code, cli.EXIT_CREDENTIAL_WARNING)
        self.assertIn("expiring", stdout)
        self.assertIn("warning window", stdout)

    def test_the_command_never_prints_key_material(self):
        config_path = self.write_config(10)
        _code, stdout, stderr = self.check(config_path)

        for stream in (stdout, stderr):
            self.assertNotIn("PRIVATE KEY", stream)


if __name__ == "__main__":
    unittest.main()
