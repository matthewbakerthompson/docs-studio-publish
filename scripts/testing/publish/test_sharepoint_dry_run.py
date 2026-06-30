import json
import os
import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from docs_studio_publish.config import PublishConfig
from docs_studio_publish.errors import SharePointUploadError
from docs_studio_publish.sharepoint import dry_run_publish_package


def compute_bundle_hash(package_dir: Path, files):
    digest = hashlib.sha256()
    unique = {}
    for name in files:
        path = package_dir / name
        if path.exists() and path.is_file():
            unique[path.name] = path
    for name in sorted(unique):
        path = unique[name]
        digest.update(name.encode("utf-8"))
        digest.update(b"\x00")
        digest.update(hashlib.sha256(path.read_bytes()).hexdigest().encode("ascii"))
        digest.update(b"\x00")
    return digest.hexdigest()


def write_manifest(package_dir: Path, files):
    (package_dir / "sharepoint_manifest.v1.json").write_text(
        json.dumps(
            {
                "version": "v2",
                "package_type": "sharepoint_upload_bundle",
                "bundle_hash_sha256": compute_bundle_hash(package_dir, files),
                "files": files,
            }
        ),
        encoding="utf-8",
    )


class SharePointDryRunTest(unittest.TestCase):
    def test_dry_run_validates_package_without_network_or_credentials(self):
        with tempfile.TemporaryDirectory() as tmp:
            package_dir = Path(tmp)
            (package_dir / "README.html").write_text("<h1>Hello</h1>", encoding="utf-8")
            write_manifest(package_dir, ["README.html"])
            evidence_path = package_dir / "publish_evidence" / "dry_run.json"
            cfg = PublishConfig(document_library="Enterprise Architecture")

            result = dry_run_publish_package(
                package_dir=package_dir,
                config=cfg,
                evidence_path=evidence_path,
            )

            self.assertTrue(result["ok"])
            self.assertTrue(result["dry_run"])
            self.assertEqual(result["file_count"], 1)
            self.assertEqual(result["files"][0]["name"], "README.html")
            self.assertTrue(evidence_path.exists())

    def test_dry_run_includes_target_when_configured(self):
        with tempfile.TemporaryDirectory() as tmp:
            package_dir = Path(tmp)
            (package_dir / "README.html").write_text("<h1>Hello</h1>", encoding="utf-8")
            write_manifest(package_dir, ["README.html"])
            cfg = PublishConfig(
                site_url="https://example.sharepoint.com/sites/architecture",
                document_library="Enterprise Architecture",
                remote_folder="EA/Published",
            )

            result = dry_run_publish_package(package_dir=package_dir, config=cfg)

        self.assertEqual(result["target"]["site_url"], "https://example.sharepoint.com/sites/architecture")
        self.assertEqual(result["target"]["document_library"], "Enterprise Architecture")
        self.assertEqual(result["target"]["remote_folder"], "EA/Published")

    def test_dry_run_does_not_authenticate_or_create_live_client(self):
        with tempfile.TemporaryDirectory() as tmp:
            package_dir = Path(tmp)
            (package_dir / "README.html").write_text("<h1>Hello</h1>", encoding="utf-8")
            write_manifest(package_dir, ["README.html"])
            cfg = PublishConfig(
                tenant_id="tenant",
                client_id="client",
                site_url="https://example.sharepoint.com/sites/architecture",
                document_library="Enterprise Architecture",
                credential_env_var="SHAREPOINT_CLIENT_SECRET",
            )

            with patch.dict(os.environ, {"SHAREPOINT_CLIENT_SECRET": "bogus"}, clear=False):
                with patch(
                    "docs_studio_publish.sharepoint.GraphSharePointClient",
                    side_effect=AssertionError("dry-run must not create a live client"),
                ):
                    result = dry_run_publish_package(package_dir=package_dir, config=cfg)

        self.assertTrue(result["ok"])
        self.assertTrue(result["dry_run"])

    def test_dry_run_rejects_unsafe_remote_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            package_dir = Path(tmp)
            (package_dir / "README.html").write_text("<h1>Hello</h1>", encoding="utf-8")
            write_manifest(package_dir, ["README.html"])
            cfg = PublishConfig(
                document_library="Enterprise Architecture",
                remote_folder="../bad",
            )

            with self.assertRaises(SharePointUploadError) as raised:
                dry_run_publish_package(package_dir=package_dir, config=cfg)

        self.assertEqual(raised.exception.details["remote_folder"], "../bad")


if __name__ == "__main__":
    unittest.main()
