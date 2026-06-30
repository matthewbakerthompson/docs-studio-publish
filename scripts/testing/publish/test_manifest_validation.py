import json
import hashlib
import tempfile
import unittest
from pathlib import Path

from docs_studio_publish.errors import ManifestValidationError
from docs_studio_publish.manifest import bundle_hash_sha256, file_sha256, load_package_manifest, validate_package


STALE_BUNDLE_HASH = "a" * 64


def compute_bundle_hash(package_dir: Path, files):
    file_entries = []
    for name in files:
        if not isinstance(name, str):
            continue
        path = package_dir / name
        if path.exists() and path.is_file():
            file_entries.append({"name": Path(name).as_posix(), "sha256": file_sha256(path)})
    return bundle_hash_sha256(file_entries)


def write_manifest(package_dir: Path, **overrides):
    files = overrides.get("files", ["README.html"])
    manifest = {
        "version": "v2",
        "package_type": "sharepoint_upload_bundle",
        "bundle_hash_sha256": compute_bundle_hash(package_dir, files),
        "files": files,
    }
    manifest.update(overrides)
    (package_dir / "sharepoint_manifest.v1.json").write_text(
        json.dumps(manifest),
        encoding="utf-8",
    )


class ManifestValidationTest(unittest.TestCase):
    def test_validate_package_returns_file_hashes(self):
        with tempfile.TemporaryDirectory() as tmp:
            package_dir = Path(tmp)
            (package_dir / "README.html").write_text("<h1>Hello</h1>", encoding="utf-8")
            write_manifest(package_dir)

            result = validate_package(package_dir)

        self.assertEqual(result.package_type, "sharepoint_upload_bundle")
        self.assertEqual(len(result.files), 1)
        self.assertEqual(result.files[0]["name"], "README.html")
        self.assertIn("sha256", result.files[0])

    def test_validate_package_returns_expected_file_hash(self):
        file_contents = "<h1>Hello</h1>"
        expected_hash = hashlib.sha256(file_contents.encode("utf-8")).hexdigest()

        with tempfile.TemporaryDirectory() as tmp:
            package_dir = Path(tmp)
            (package_dir / "README.html").write_text(file_contents, encoding="utf-8")
            write_manifest(package_dir)

            result = validate_package(package_dir)

        self.assertEqual(result.files[0]["sha256"], expected_hash)

    def test_validate_package_rejects_missing_manifest_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ManifestValidationError) as raised:
                load_package_manifest(Path(tmp))

        self.assertEqual(raised.exception.code, "manifest_validation_error")
        self.assertIn("Manifest not found", raised.exception.message)

    def test_validate_package_rejects_missing_listed_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            package_dir = Path(tmp)
            write_manifest(package_dir, files=["missing.html"])

            with self.assertRaises(ManifestValidationError) as raised:
                validate_package(package_dir)

        self.assertEqual(raised.exception.details["missing_files"], ["missing.html"])

    def test_validate_package_rejects_path_traversal_file_entry(self):
        with tempfile.TemporaryDirectory() as tmp:
            package_dir = Path(tmp) / "package"
            package_dir.mkdir()
            outside_file = package_dir.parent / "outside.html"
            outside_file.write_text("<h1>Outside</h1>", encoding="utf-8")
            write_manifest(package_dir, files=["../outside.html"])

            with self.assertRaises(ManifestValidationError) as raised:
                validate_package(package_dir)

        self.assertEqual(raised.exception.details["invalid_files"], ["../outside.html"])

    def test_validate_package_rejects_absolute_file_entry(self):
        with tempfile.TemporaryDirectory() as tmp:
            package_dir = Path(tmp) / "package"
            package_dir.mkdir()
            outside_file = package_dir.parent / "outside.html"
            outside_file.write_text("<h1>Outside</h1>", encoding="utf-8")
            write_manifest(package_dir, files=[str(outside_file)])

            with self.assertRaises(ManifestValidationError) as raised:
                validate_package(package_dir)

        self.assertEqual(raised.exception.details["invalid_files"], [str(outside_file)])

    def test_validate_package_rejects_non_string_file_entry(self):
        with tempfile.TemporaryDirectory() as tmp:
            package_dir = Path(tmp)
            write_manifest(package_dir, files=["README.html", 123])

            with self.assertRaises(ManifestValidationError) as raised:
                validate_package(package_dir)

        self.assertEqual(raised.exception.details["invalid_files"], [123])

    def test_validate_package_rejects_invalid_bundle_hash(self):
        with tempfile.TemporaryDirectory() as tmp:
            package_dir = Path(tmp)
            (package_dir / "README.html").write_text("<h1>Hello</h1>", encoding="utf-8")
            write_manifest(package_dir, bundle_hash_sha256="abc123")

            with self.assertRaises(ManifestValidationError) as raised:
                validate_package(package_dir)

        self.assertIn("bundle_hash_sha256", raised.exception.details["invalid_fields"])

    def test_validate_package_rejects_stale_bundle_hash(self):
        with tempfile.TemporaryDirectory() as tmp:
            package_dir = Path(tmp)
            (package_dir / "README.html").write_text("<h1>Hello</h1>", encoding="utf-8")
            write_manifest(package_dir, bundle_hash_sha256=STALE_BUNDLE_HASH)

            with self.assertRaises(ManifestValidationError) as raised:
                validate_package(package_dir)

        self.assertEqual(raised.exception.details["expected_bundle_hash_sha256"], STALE_BUNDLE_HASH)
        self.assertIn("actual_bundle_hash_sha256", raised.exception.details)

    def test_validate_package_rejects_tampered_nested_duplicate_basename(self):
        with tempfile.TemporaryDirectory() as tmp:
            package_dir = Path(tmp)
            (package_dir / "a").mkdir()
            (package_dir / "b").mkdir()
            (package_dir / "a" / "README.html").write_text("<h1>A</h1>", encoding="utf-8")
            (package_dir / "b" / "README.html").write_text("<h1>B</h1>", encoding="utf-8")
            write_manifest(package_dir, files=["a/README.html", "b/README.html"])

            result = validate_package(package_dir)

            self.assertEqual([file_info["name"] for file_info in result.files], ["a/README.html", "b/README.html"])
            (package_dir / "a" / "README.html").write_text("<h1>Tampered</h1>", encoding="utf-8")

            with self.assertRaises(ManifestValidationError) as raised:
                validate_package(package_dir)

        self.assertIn("actual_bundle_hash_sha256", raised.exception.details)

    def test_validate_package_rejects_non_string_required_field(self):
        cases = [
            ("version", 2),
            ("package_type", []),
            ("bundle_hash_sha256", 123),
        ]

        for field, value in cases:
            with self.subTest(field=field):
                with tempfile.TemporaryDirectory() as tmp:
                    package_dir = Path(tmp)
                    (package_dir / "README.html").write_text("<h1>Hello</h1>", encoding="utf-8")
                    write_manifest(package_dir, **{field: value})

                    with self.assertRaises(ManifestValidationError) as raised:
                        validate_package(package_dir)

                self.assertIn(field, raised.exception.details["invalid_fields"])

    def test_validate_package_rejects_empty_file_list(self):
        with tempfile.TemporaryDirectory() as tmp:
            package_dir = Path(tmp)
            write_manifest(package_dir, files=[])

            with self.assertRaises(ManifestValidationError) as raised:
                validate_package(package_dir)

        self.assertIn("files", raised.exception.details["missing_fields"])


if __name__ == "__main__":
    unittest.main()
