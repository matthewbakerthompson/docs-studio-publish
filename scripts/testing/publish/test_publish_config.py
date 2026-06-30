import tempfile
import unittest
from pathlib import Path

from docs_studio_publish.config import PublishConfig, load_publish_config
from docs_studio_publish.errors import PublishConfigError


class PublishConfigTest(unittest.TestCase):
    def test_dry_run_config_allows_missing_sharepoint_credentials(self):
        raw = {
            "publishing": {
                "sharepoint": {
                    "document_library": "Enterprise Architecture",
                    "credential_env_var": "SHAREPOINT_CLIENT_SECRET",
                }
            }
        }

        cfg = PublishConfig.from_mapping(raw)

        self.assertEqual(cfg.document_library, "Enterprise Architecture")
        self.assertEqual(cfg.credential_env_var, "SHAREPOINT_CLIENT_SECRET")
        cfg.validate_for_dry_run()

    def test_live_publish_requires_sharepoint_target_fields(self):
        raw = {
            "publishing": {
                "sharepoint": {
                    "tenant_id": "",
                    "client_id": "",
                    "site_url": "",
                    "document_library": "Enterprise Architecture",
                }
            }
        }
        cfg = PublishConfig.from_mapping(raw)

        with self.assertRaises(PublishConfigError) as raised:
            cfg.validate_for_publish()

        self.assertEqual(raised.exception.code, "publish_config_missing")
        self.assertIn("tenant_id", raised.exception.details["missing_fields"])
        self.assertIn("client_id", raised.exception.details["missing_fields"])
        self.assertIn("site_url", raised.exception.details["missing_fields"])

    def test_load_publish_config_reads_json_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            config_path = Path(tmp) / "doc_system_config.sample.json"
            config_path.write_text(
                """{
  "publishing": {
    "sharepoint": {
      "tenant_id": "tenant",
      "client_id": "client",
      "site_url": "https://example.sharepoint.com/sites/architecture",
      "document_library": "Enterprise Architecture",
      "credential_env_var": "SHAREPOINT_CLIENT_SECRET"
    }
  }
}""",
                encoding="utf-8",
            )

            cfg = load_publish_config(config_path)

        self.assertEqual(cfg.tenant_id, "tenant")
        self.assertEqual(cfg.client_id, "client")
        self.assertEqual(cfg.site_url, "https://example.sharepoint.com/sites/architecture")

    def test_malformed_json_produces_publish_config_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            config_path = Path(tmp) / "doc_system_config.sample.json"
            config_path.write_text("{", encoding="utf-8")

            with self.assertRaises(PublishConfigError) as raised:
                load_publish_config(config_path)

        self.assertEqual(raised.exception.code, "publish_config_missing")
        self.assertEqual(raised.exception.details["reason"], "invalid_json")

    def test_non_dict_config_sections_produce_publish_config_error(self):
        cases = [
            (["not", "an", "object"], "root"),
            ({"publishing": ["not", "an", "object"]}, "publishing"),
            ({"publishing": {"sharepoint": ["not", "an", "object"]}}, "publishing.sharepoint"),
        ]

        for raw, expected_section in cases:
            with self.subTest(section=expected_section):
                with self.assertRaises(PublishConfigError) as raised:
                    PublishConfig.from_mapping(raw)

                self.assertEqual(raised.exception.code, "publish_config_missing")
                self.assertIn(expected_section, raised.exception.details["invalid_sections"])

    def test_invalid_retry_values_produce_publish_config_error(self):
        raw = {
            "publishing": {
                "sharepoint": {
                    "max_retries": "many",
                    "retry_delay_seconds": "soon",
                }
            }
        }

        with self.assertRaises(PublishConfigError) as raised:
            PublishConfig.from_mapping(raw)

        self.assertEqual(raised.exception.code, "publish_config_missing")
        self.assertIn("max_retries", raised.exception.details["invalid_fields"])
        self.assertIn("retry_delay_seconds", raised.exception.details["invalid_fields"])

    def test_non_string_config_field_produces_publish_config_error(self):
        raw = {
            "publishing": {
                "sharepoint": {
                    "document_library": [],
                }
            }
        }

        with self.assertRaises(PublishConfigError) as raised:
            PublishConfig.from_mapping(raw)

        self.assertEqual(raised.exception.code, "publish_config_missing")
        self.assertIn("document_library", raised.exception.details["invalid_fields"])

    def test_scalar_non_string_config_field_produces_publish_config_error(self):
        raw = {
            "publishing": {
                "sharepoint": {
                    "site_url": 123,
                }
            }
        }

        with self.assertRaises(PublishConfigError) as raised:
            PublishConfig.from_mapping(raw)

        self.assertEqual(raised.exception.code, "publish_config_missing")
        self.assertIn("site_url", raised.exception.details["invalid_fields"])

    def test_boolean_retry_values_produce_publish_config_error(self):
        raw = {
            "publishing": {
                "sharepoint": {
                    "max_retries": True,
                    "retry_delay_seconds": False,
                }
            }
        }

        with self.assertRaises(PublishConfigError) as raised:
            PublishConfig.from_mapping(raw)

        self.assertEqual(raised.exception.code, "publish_config_missing")
        self.assertIn("max_retries", raised.exception.details["invalid_fields"])
        self.assertIn("retry_delay_seconds", raised.exception.details["invalid_fields"])

    def test_negative_retry_values_produce_publish_config_error(self):
        raw = {
            "publishing": {
                "sharepoint": {
                    "max_retries": -1,
                    "retry_delay_seconds": -0.1,
                }
            }
        }

        with self.assertRaises(PublishConfigError) as raised:
            PublishConfig.from_mapping(raw)

        self.assertEqual(raised.exception.code, "publish_config_missing")
        self.assertIn("max_retries", raised.exception.details["invalid_fields"])
        self.assertIn("retry_delay_seconds", raised.exception.details["invalid_fields"])

    def test_explicit_zero_retry_settings_are_preserved(self):
        raw = {
            "publishing": {
                "sharepoint": {
                    "max_retries": 0,
                    "retry_delay_seconds": 0,
                }
            }
        }

        cfg = PublishConfig.from_mapping(raw)

        self.assertEqual(cfg.max_retries, 0)
        self.assertEqual(cfg.retry_delay_seconds, 0.0)

    def test_dry_run_validation_fails_when_document_library_is_empty(self):
        raw = {
            "publishing": {
                "sharepoint": {
                    "document_library": "",
                }
            }
        }
        cfg = PublishConfig.from_mapping(raw)

        with self.assertRaises(PublishConfigError) as raised:
            cfg.validate_for_dry_run()

        self.assertEqual(raised.exception.code, "publish_config_missing")
        self.assertIn("document_library", raised.exception.details["missing_fields"])


if __name__ == "__main__":
    unittest.main()
