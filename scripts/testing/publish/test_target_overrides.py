"""Redirecting a publish away from the governed production target.

Two properties are what these tests are actually protecting, and both are
stated in `docs_studio_publish/targeting.py`:

* A production publish cannot silently use an override. Every redirect forces
  the run to be recorded as `non_production`, in the result and in evidence.
* An override cannot become a way around governance. It must move the
  destination, it can only reach destinations the tracked config allows, and it
  cannot be requested from anywhere except `argv`.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from docs_studio_publish import cli
from docs_studio_publish.config import PublishConfig, unrecognized_keys
from docs_studio_publish.errors import PublishConfigError
from docs_studio_publish.manifest import bundle_hash_sha256, file_sha256
from docs_studio_publish.targeting import (
    ENVIRONMENT_NON_PRODUCTION,
    ENVIRONMENT_PRODUCTION,
    TargetOverride,
    resolve_target_section,
)

PRODUCTION_SITE = "https://contoso.sharepoint.com/sites/architecture"
SCRATCH_SITE = "https://contoso.sharepoint.com/sites/gov-scratch"


def production_section(**extra):
    section = {
        "environment": ENVIRONMENT_PRODUCTION,
        "tenant_id": "tenant-prod",
        "client_id": "client-prod",
        "site_url": PRODUCTION_SITE,
        "document_library": "Enterprise Architecture",
        "credential_env_var": "SHAREPOINT_CLIENT_SECRET",
        "retry_delay_seconds": 0,
    }
    section.update(extra)
    return section


def resolve(section, **override):
    return resolve_target_section(
        section,
        TargetOverride(**override),
        target_name="sharepoint",
    )


class TargetResolutionTest(unittest.TestCase):
    def test_no_override_keeps_the_configured_production_target(self):
        resolved, resolution = resolve(production_section())

        self.assertEqual(resolution.environment, ENVIRONMENT_PRODUCTION)
        self.assertFalse(resolution.is_override)
        self.assertEqual(resolution.effective_site_url, PRODUCTION_SITE)
        self.assertEqual(resolved["site_url"], PRODUCTION_SITE)
        self.assertEqual(resolved["overridden_fields"], [])

    def test_an_undeclared_environment_is_treated_as_production(self):
        section = production_section()
        section.pop("environment")

        _resolved, resolution = resolve(section)

        self.assertEqual(resolution.environment, ENVIRONMENT_PRODUCTION)
        self.assertFalse(resolution.environment_declared)
        self.assertIn(
            "treated as production",
            "\n".join(resolution.banner_lines(mode="publish")),
        )

    def test_redirecting_the_site_forces_a_non_production_run(self):
        resolved, resolution = resolve(production_section(), site_url=SCRATCH_SITE)

        self.assertEqual(resolution.environment, ENVIRONMENT_NON_PRODUCTION)
        self.assertEqual(resolution.configured_environment, ENVIRONMENT_PRODUCTION)
        self.assertEqual(resolution.overridden_fields, ("site_url",))
        self.assertEqual(resolved["site_url"], SCRATCH_SITE)
        self.assertEqual(resolved["environment"], ENVIRONMENT_NON_PRODUCTION)

    def test_a_config_claiming_it_was_overridden_cannot_make_that_true(self):
        """`overridden_fields` is resolver-owned, so a hand-edited file cannot lie."""
        section = production_section(overridden_fields=["site_url", "tenant_id"])

        resolved, resolution = resolve(section)

        self.assertEqual(resolved["overridden_fields"], [])
        self.assertFalse(resolution.is_override)

    def test_moving_the_credential_without_moving_the_destination_is_refused(self):
        """The one redirect that must be impossible: production site, new tenant."""
        with self.assertRaises(PublishConfigError) as raised:
            resolve(production_section(), tenant_id="tenant-scratch")

        self.assertIn("--site-url", raised.exception.message)
        self.assertEqual(raised.exception.details["missing"], ["site_url"])

    def test_pointing_the_override_at_the_configured_site_is_refused(self):
        with self.assertRaises(PublishConfigError) as raised:
            resolve(production_section(), site_url=PRODUCTION_SITE + "/")

        self.assertIn("redirect nothing", raised.exception.message)

    def test_a_pinned_section_refuses_every_redirect(self):
        section = production_section(allow_target_override=False)

        with self.assertRaises(PublishConfigError) as raised:
            resolve(section, site_url=SCRATCH_SITE)

        self.assertIn("allow_target_override", raised.exception.message)

    def test_a_destination_outside_the_reviewed_prefixes_is_refused(self):
        section = production_section(
            override_allowed_site_prefixes=["https://contoso.sharepoint.com/sites/gov-scratch"]
        )

        with self.assertRaises(PublishConfigError) as raised:
            resolve(section, site_url="https://elsewhere.sharepoint.com/sites/anything")

        self.assertIn("override_allowed_site_prefixes", raised.exception.message)

    def test_a_destination_inside_the_reviewed_prefixes_is_allowed(self):
        section = production_section(
            override_allowed_site_prefixes=["https://contoso.sharepoint.com/sites/gov-"]
        )

        _resolved, resolution = resolve(section, site_url=SCRATCH_SITE)

        self.assertEqual(resolution.environment, ENVIRONMENT_NON_PRODUCTION)
        self.assertEqual(resolution.destination_policy, "prefix_allowlist")

    def test_a_target_with_no_tenant_destination_rejects_the_flags(self):
        with self.assertRaises(PublishConfigError) as raised:
            resolve_target_section(
                {"default_owner": "ea"},
                TargetOverride(site_url=SCRATCH_SITE),
                target_name="backstage",
                supports_override=False,
            )

        self.assertIn("backstage", raised.exception.message)

    def test_an_unknown_environment_value_is_rejected(self):
        with self.assertRaises(PublishConfigError):
            resolve(production_section(environment="staging-ish"))

    def test_the_banner_names_the_destination_and_the_redirect(self):
        _resolved, resolution = resolve(production_section(), site_url=SCRATCH_SITE)
        banner = "\n".join(resolution.banner_lines(mode="publish"))

        self.assertIn("NON_PRODUCTION", banner)
        self.assertIn(SCRATCH_SITE, banner)
        self.assertIn(PRODUCTION_SITE, banner)
        self.assertIn("NOT the production publish of record", banner)


class UnrecognizedConfigKeyTest(unittest.TestCase):
    def test_a_dead_key_is_reported_rather_than_ignored(self):
        """`mode` is the key this check exists because of."""
        config = PublishConfig.from_mapping(
            {"publishing": {"sharepoint": production_section(mode="graph_api")}}
        )

        self.assertEqual(config.unrecognized_keys, ("mode",))

    def test_documentation_keys_are_not_reported(self):
        section = production_section(
            notes="what this section is",
            credential_notes="how the secret gets here",
        )

        self.assertEqual(unrecognized_keys(section, PublishConfig.__dataclass_fields__), [])


def make_package(package_dir: Path):
    (package_dir / "README.html").write_text("<h1>README</h1>", encoding="utf-8")
    entries = [{"name": "README.html", "sha256": file_sha256(package_dir / "README.html")}]
    (package_dir / "sharepoint_manifest.v1.json").write_text(
        json.dumps(
            {
                "version": "v2",
                "package_type": "sharepoint_upload_bundle",
                "bundle_hash_sha256": bundle_hash_sha256(entries),
                "files": ["README.html"],
            }
        ),
        encoding="utf-8",
    )


class OverrideThroughTheCliTest(unittest.TestCase):
    """The end a person actually touches, including what lands in evidence."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.package_dir = self.root / "package"
        self.package_dir.mkdir()
        make_package(self.package_dir)
        self.config_path = self.root / "config.json"
        self.write_config()
        self.evidence_path = self.root / "evidence.json"

    def tearDown(self):
        self._tmp.cleanup()

    def write_config(self, **extra):
        self.config_path.write_text(
            json.dumps({"publishing": {"sharepoint": production_section(**extra)}}),
            encoding="utf-8",
        )

    def run_cli(self, argv):
        stdout = io.StringIO()
        stderr = io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = cli.main(argv)
        return code, stdout.getvalue(), stderr.getvalue()

    def dry_run(self, *extra):
        return self.run_cli(
            [
                "dry-run",
                "--config",
                str(self.config_path),
                "--package-dir",
                str(self.package_dir),
                "--evidence",
                str(self.evidence_path),
                "--json",
                *extra,
            ]
        )

    def test_a_production_dry_run_records_production_in_evidence(self):
        with patch.dict(os.environ, {}, clear=True):
            code, stdout, stderr = self.dry_run()

        self.assertEqual(code, 0, stderr)
        payload = json.loads(stdout)
        self.assertEqual(payload["target"]["environment"], ENVIRONMENT_PRODUCTION)
        self.assertEqual(payload["target_environment"]["overridden_fields"], [])
        evidence = json.loads(self.evidence_path.read_text(encoding="utf-8"))
        self.assertEqual(evidence["target"]["environment"], ENVIRONMENT_PRODUCTION)
        self.assertEqual(evidence["target"]["site_url"], PRODUCTION_SITE)

    def test_a_redirected_dry_run_is_marked_non_production_everywhere(self):
        with patch.dict(os.environ, {}, clear=True):
            code, stdout, stderr = self.dry_run("--site-url", SCRATCH_SITE)

        self.assertEqual(code, 0, stderr)
        payload = json.loads(stdout)
        self.assertEqual(payload["target"]["environment"], ENVIRONMENT_NON_PRODUCTION)
        self.assertEqual(payload["target"]["site_url"], SCRATCH_SITE)
        self.assertEqual(payload["target_environment"]["configured_site_url"], PRODUCTION_SITE)

        evidence = json.loads(self.evidence_path.read_text(encoding="utf-8"))
        self.assertEqual(evidence["target"]["environment"], ENVIRONMENT_NON_PRODUCTION)
        self.assertEqual(evidence["target"]["overridden_fields"], ["site_url"])

        # The banner is what stops a redirected run passing for a real one in a
        # build log, so it has to be on stderr even in --json mode.
        self.assertIn("NON_PRODUCTION", stderr)
        self.assertIn(SCRATCH_SITE, stderr)

    def test_a_production_dry_run_prints_no_override_banner(self):
        with patch.dict(os.environ, {}, clear=True):
            _code, _stdout, stderr = self.dry_run()

        self.assertEqual(stderr, "")

    def test_a_refused_redirect_fails_the_command_instead_of_publishing(self):
        self.write_config(allow_target_override=False)

        with patch.dict(os.environ, {}, clear=True):
            code, stdout, stderr = self.dry_run("--site-url", SCRATCH_SITE)

        self.assertEqual(code, 1)
        self.assertEqual(stdout, "")
        self.assertFalse(self.evidence_path.exists())
        self.assertIn("allow_target_override", stderr)

    def test_a_redirect_reaches_the_scratch_site_and_not_the_configured_one(self):
        """The override has to actually move the destination, not just label it."""
        with patch.dict(os.environ, {}, clear=True):
            _code, stdout, _stderr = self.dry_run("--site-url", SCRATCH_SITE)

        self.assertNotIn(PRODUCTION_SITE, json.loads(stdout)["target"]["site_url"])


if __name__ == "__main__":
    unittest.main()
