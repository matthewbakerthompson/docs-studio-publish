"""Shipped code, pipelines and templates must not name an organization's location.

A GitHub owner, an Azure DevOps organization, a SharePoint tenant, the author's
handle or the old `ea-platform` project name belongs in a consuming repository's
configuration, never in the toolchain. The scan covers code, pipeline YAML,
templates and the toolchain's own markdown. `docs/`, `examples/` and the
repository-root markdown files are prose and samples, so they are not scanned.

`find_locations` is a module-level helper so later tests can reuse it on other
trees.
"""

import re
import unittest
from pathlib import Path
from typing import List, Tuple

REPO_ROOT = Path(__file__).resolve().parents[3]

SCAN_DIRECTORIES = ("docs_studio_publish", "azure-pipelines", "backstage", "scripts")
SCAN_FILES = ("pyproject.toml", "package.json")
SCAN_SUFFIXES = {".py", ".ps1", ".yml", ".yaml", ".json", ".toml", ".js", ".ts", ".md"}
SKIPPED_DIRECTORY_NAMES = {"__pycache__", "node_modules"}
EXCLUDED_PREFIXES = ("scripts/testing/",)

ALLOWED_GITHUB_OWNERS = {"actions"}
ALLOWED_SHAREPOINT_HOSTS = {"example", "contoso"}

GITHUB = re.compile(r"github\.com/([A-Za-z0-9_.-]+)", re.IGNORECASE)
AZURE_DEVOPS = re.compile(r"dev\.azure\.com/([A-Za-z0-9_.-]*[^\sA-Za-z0-9_.-]?)", re.IGNORECASE)
VISUALSTUDIO = re.compile(r"([A-Za-z0-9-]+)\.visualstudio\.com", re.IGNORECASE)
SHAREPOINT = re.compile(r"https?://([^/\s.]+)\.sharepoint\.com", re.IGNORECASE)
LITERALS = re.compile(r"\bea-platform\b|matthewbakerthompson", re.IGNORECASE)


def _is_placeholder(text: str) -> bool:
    return text.startswith(("{", "<"))


def find_locations(text: str) -> List[str]:
    """Return every organization-specific location literal found in text."""
    found: List[str] = []
    for match in GITHUB.finditer(text):
        if match.group(1).lower() not in ALLOWED_GITHUB_OWNERS:
            found.append(match.group(0))
    for match in AZURE_DEVOPS.finditer(text):
        if not _is_placeholder(match.group(1)):
            found.append(match.group(0))
    for match in VISUALSTUDIO.finditer(text):
        if not _is_placeholder(match.group(1)):
            found.append(match.group(0))
    for match in SHAREPOINT.finditer(text):
        host = match.group(1).lower()
        if host not in ALLOWED_SHAREPOINT_HOSTS and not _is_placeholder(host):
            found.append(match.group(0))
    found.extend(match.group(0) for match in LITERALS.finditer(text))
    return found


def scanned_files() -> List[Path]:
    paths: List[Path] = []
    for name in SCAN_FILES:
        candidate = REPO_ROOT / name
        if candidate.is_file():
            paths.append(candidate)
    for directory in SCAN_DIRECTORIES:
        root = REPO_ROOT / directory
        if not root.is_dir():
            continue
        for path in sorted(root.rglob("*")):
            if not path.is_file() or path.suffix.lower() not in SCAN_SUFFIXES:
                continue
            relative_parts = path.relative_to(REPO_ROOT).parts
            if any(
                part in SKIPPED_DIRECTORY_NAMES or part.endswith(".egg-info")
                for part in relative_parts
            ):
                continue
            if path.relative_to(REPO_ROOT).as_posix().startswith(EXCLUDED_PREFIXES):
                continue
            paths.append(path)
    return paths


def collect_findings() -> List[Tuple[str, int, str]]:
    findings: List[Tuple[str, int, str]] = []
    for path in scanned_files():
        text = path.read_text(encoding="utf-8", errors="replace")
        for number, line in enumerate(text.splitlines(), start=1):
            for match in find_locations(line):
                findings.append((path.relative_to(REPO_ROOT).as_posix(), number, match))
    return findings


class NoHardcodedLocationsTests(unittest.TestCase):
    def test_the_scanner_catches_each_pattern(self):
        for sample in (
            "github.com/acme/x",
            "https://dev.azure.com/acme",
            "acme.visualstudio.com",
            "https://acme.sharepoint.com/sites/a",
            "ea-platform/registry",
            "matthewbakerthompson",
        ):
            with self.subTest(sample=sample):
                self.assertTrue(find_locations(sample))

    def test_the_scanner_allows_placeholders_and_example_hosts(self):
        for sample in (
            "github.com/actions/checkout",
            "https://dev.azure.com/{org}",
            "https://dev.azure.com/<org>",
            "{org}.visualstudio.com",
            "https://<tenant>.sharepoint.com",
            "https://contoso.sharepoint.com",
            "https://example.sharepoint.com",
        ):
            with self.subTest(sample=sample):
                self.assertEqual(find_locations(sample), [])

    def test_shipped_files_hold_no_organization_location(self):
        findings = collect_findings()
        listing = "\n".join(f"{path}:{number}: {match}" for path, number, match in findings)
        self.assertEqual(findings, [], "organization locations in shipped files:\n" + listing)


if __name__ == "__main__":
    unittest.main()
