from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List

from .errors import ManifestValidationError


MANIFEST_NAME = "sharepoint_manifest.v1.json"
_REQUIRED_FIELDS = ("version", "package_type", "bundle_hash_sha256", "files")
_STRING_FIELDS = ("version", "package_type", "bundle_hash_sha256")
_SHA256_PATTERN = re.compile(r"^[0-9a-fA-F]{64}$")


@dataclass(frozen=True)
class PackageValidation:
    package_dir: Path
    manifest_path: Path
    version: str
    package_type: str
    bundle_hash_sha256: str
    files: List[Dict[str, Any]]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "package_dir": str(self.package_dir),
            "manifest_path": str(self.manifest_path),
            "version": self.version,
            "package_type": self.package_type,
            "bundle_hash_sha256": self.bundle_hash_sha256,
            "files": self.files,
            "file_count": len(self.files),
        }


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def bundle_hash_sha256(files: List[Dict[str, Any]]) -> str:
    digest = hashlib.sha256()
    unique = {}
    for file_info in files:
        normalized_name = Path(file_info["name"]).as_posix()
        unique[normalized_name] = file_info["sha256"]
    for name in sorted(unique):
        digest.update(name.encode("utf-8"))
        digest.update(b"\x00")
        digest.update(unique[name].encode("ascii"))
        digest.update(b"\x00")
    return digest.hexdigest()


def load_package_manifest(package_dir: Path) -> Dict[str, Any]:
    manifest_path = package_dir / MANIFEST_NAME
    if not manifest_path.exists():
        raise ManifestValidationError(
            "Manifest not found.",
            details={"path": str(manifest_path)},
        )

    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ManifestValidationError(
            "Manifest file is not valid JSON.",
            details={"reason": "invalid_json", "path": str(manifest_path)},
        ) from exc

    if not isinstance(manifest, dict):
        raise ManifestValidationError(
            "Manifest must be a JSON object.",
            details={"invalid_sections": ["root"]},
        )
    return manifest


def validate_package(package_dir: Path) -> PackageValidation:
    manifest_path = package_dir / MANIFEST_NAME
    manifest = load_package_manifest(package_dir)

    missing_fields = []
    invalid_fields = []
    for field in _STRING_FIELDS:
        if field not in manifest or manifest[field] is None or manifest[field] == "":
            missing_fields.append(field)
        elif not isinstance(manifest[field], str):
            invalid_fields.append(field)

    files = manifest.get("files")
    if "files" not in manifest or files is None or files == []:
        if "files" not in missing_fields:
            missing_fields.append("files")
    elif not isinstance(files, list):
        invalid_fields.append("files")

    if missing_fields:
        raise ManifestValidationError(
            "Manifest is missing required fields.",
            details={"missing_fields": missing_fields},
        )

    if isinstance(manifest.get("bundle_hash_sha256"), str) and not _SHA256_PATTERN.fullmatch(
        manifest["bundle_hash_sha256"]
    ):
        invalid_fields.append("bundle_hash_sha256")

    if invalid_fields:
        raise ManifestValidationError(
            "Manifest contains invalid field values.",
            details={"invalid_fields": invalid_fields},
        )

    file_entries = []
    missing_files = []
    invalid_files = []
    package_root = package_dir.resolve()
    for name in files:
        if not isinstance(name, str):
            invalid_files.append(name)
            continue

        relative_path = Path(name)
        file_path = package_dir / relative_path
        if relative_path.is_absolute() or ".." in relative_path.parts:
            invalid_files.append(name)
            continue

        resolved_file_path = file_path.resolve()
        try:
            resolved_file_path.relative_to(package_root)
        except ValueError:
            invalid_files.append(name)
            continue

        if not file_path.is_file():
            missing_files.append(name)
            continue

        file_entries.append(
            {
                "name": name,
                "path": str(file_path),
                "size_bytes": file_path.stat().st_size,
                "sha256": file_sha256(file_path),
            }
        )

    if invalid_files:
        raise ManifestValidationError(
            "Manifest contains invalid file entries.",
            details={"invalid_files": invalid_files},
        )

    if missing_files:
        raise ManifestValidationError(
            "Manifest lists files that do not exist.",
            details={"missing_files": missing_files},
        )

    actual_bundle_hash = bundle_hash_sha256(file_entries)
    expected_bundle_hash = manifest["bundle_hash_sha256"]
    if expected_bundle_hash.lower() != actual_bundle_hash:
        raise ManifestValidationError(
            "Manifest bundle hash does not match package contents.",
            details={
                "expected_bundle_hash_sha256": expected_bundle_hash,
                "actual_bundle_hash_sha256": actual_bundle_hash,
            },
        )

    return PackageValidation(
        package_dir=package_dir,
        manifest_path=manifest_path,
        version=manifest["version"],
        package_type=manifest["package_type"],
        bundle_hash_sha256=manifest["bundle_hash_sha256"],
        files=file_entries,
    )
