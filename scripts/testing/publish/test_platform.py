"""Tests for the platform profile: which repository host the governance repo is on."""

import contextlib
import io
import tempfile
import unittest
from pathlib import Path

from docs_studio_publish import approval, platform
from docs_studio_publish.governance_repo import load_manifest
from docs_studio_publish.platform import Platform, PlatformError, load_platform

AZURE = """\
format: platform-profile/1
repository:
  host: azure_repos
"""


def make_root(tmp, profile=AZURE, *, platform_path="platform.yaml", write_profile=True):
    root = Path(tmp)
    manifest = "name: Test\n"
    if platform_path:
        manifest += f"paths:\n  platform: {platform_path}\n"
    else:
        manifest += "paths:\n  standards: standards\n"
    (root / "governance.yaml").write_text(manifest, encoding="utf-8")
    if write_profile and platform_path:
        target = root / platform_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(profile, encoding="utf-8")
    return root


def github(web="https://github.example.test", api="https://github.example.test/api/v3"):
    return f"format: platform-profile/1\nrepository:\n  host: github\n  web_url: {web}\n  api_url: {api}\n"


class PlatformProfileTests(unittest.TestCase):
    def load(self, profile, **kwargs):
        with tempfile.TemporaryDirectory() as tmp:
            return load_platform(make_root(tmp, profile, **kwargs))

    def refused(self, profile, **kwargs):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(PlatformError) as ctx:
                load_platform(make_root(tmp, profile, **kwargs))
        return str(ctx.exception)

    def test_an_azure_repos_profile_loads_and_answers_get(self):
        self.assertEqual(self.load(AZURE).get("repository.host"), "azure_repos")

    def test_github_needs_web_and_api_urls(self):
        message = self.refused(github(api='""'))
        self.assertIn("repository.api_url", message)
        self.assertIn("repository.web_url", self.refused(github(web='""')))

    def test_an_unknown_host_is_refused(self):
        message = self.refused(AZURE.replace("azure_repos", "bitbucket"))
        self.assertIn("azure_repos", message)
        self.assertIn("github", message)

    def test_a_placeholder_left_in_is_refused(self):
        message = self.refused(github(web="<GITHUB_WEB_URL>"))
        self.assertIn("placeholder", message)

    def test_an_unknown_top_level_key_is_refused(self):
        self.refused(AZURE + "teams: {}\n")

    def test_an_unknown_repository_key_is_refused(self):
        self.refused(AZURE + "  organisation: x\n")

    def test_a_format_other_than_platform_profile_1_is_refused(self):
        self.refused(AZURE.replace("platform-profile/1", "platform-profile/2"))

    def test_a_manifest_without_paths_platform_is_refused(self):
        self.assertIn("paths.platform", self.refused(AZURE, platform_path=None))

    def test_a_missing_profile_file_is_named(self):
        message = self.refused(AZURE, platform_path="config/platform.yaml", write_profile=False)
        self.assertIn("config/platform.yaml", message)

    def test_api_url_is_normalized(self):
        loaded = self.load(github(api="https://github.example.test/api/v3/", web="https://github.example.test/"))
        self.assertEqual(loaded.api_url, "https://github.example.test/api/v3")
        self.assertEqual(loaded.web_url, "https://github.example.test")

    def test_get_refuses_an_unknown_key(self):
        with self.assertRaises(PlatformError):
            self.load(AZURE).get("repository.nope")

    def test_pull_request_urls_per_host(self):
        azure = self.load(AZURE)
        self.assertEqual(
            azure.pull_request_url(42, repository="gov", collection_uri="https://ado.example.test/coll/", project="Arch"),
            "https://ado.example.test/coll/Arch/_git/gov/pullrequest/42",
        )
        self.assertEqual(
            self.load(github()).pull_request_url(42, repository="ea/gov"),
            "https://github.example.test/ea/gov/pull/42",
        )
        with self.assertRaises(PlatformError):
            azure.pull_request_url(42, repository="gov", project="Arch")

    def test_the_cli_prints_a_value_and_exits_two_on_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = str(make_root(tmp, github()))
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = platform.main(["get", "repository.api_url", "--governance-root", root])
            self.assertEqual((code, out.getvalue().strip()), (0, "https://github.example.test/api/v3"))

            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = platform.main(["pull-request-url", "--governance-root", root, "--number", "7",
                                      "--repository", "ea/gov"])
            self.assertEqual((code, out.getvalue().strip()), (0, "https://github.example.test/ea/gov/pull/7"))

            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = platform.main(["get", "repository.nope", "--governance-root", root])
            self.assertEqual(code, 2)
            self.assertEqual(out.getvalue(), "")
            self.assertIn("repository.nope", err.getvalue())

    def test_the_profile_is_a_governed_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            prefixes = load_manifest(make_root(tmp)).governed_prefixes()
        self.assertIn("platform.yaml/", prefixes)
        self.assertTrue(approval.is_governance_path("platform.yaml", prefixes))
        self.assertFalse(approval.is_governance_path("platform.yaml.bak", prefixes))

    def test_the_manifest_is_itself_a_governed_path(self):
        """The pointer to the profile must be governed too, or the profile can be repointed."""
        with tempfile.TemporaryDirectory() as tmp:
            prefixes = load_manifest(make_root(tmp)).governed_prefixes()
        self.assertTrue(approval.is_governance_path("governance.yaml", prefixes))

    def test_a_profile_path_outside_the_governance_root_is_refused(self):
        for value in ("../elsewhere/platform.yaml", "config/../../platform.yaml", "/etc/platform.yaml",
                      "C:/elsewhere/platform.yaml"):
            with self.subTest(value=value):
                with tempfile.TemporaryDirectory() as tmp:
                    root = Path(tmp) / "gov"
                    root.mkdir()
                    (root / "governance.yaml").write_text(
                        "name: Test\npaths:\n  platform: '" + value + "'\n", encoding="utf-8")
                    (Path(tmp) / "elsewhere").mkdir()
                    (Path(tmp) / "elsewhere" / "platform.yaml").write_text(AZURE, encoding="utf-8")
                    with self.assertRaises(PlatformError) as ctx:
                        load_platform(root)
                self.assertIn(value.strip("/"), str(ctx.exception).replace(chr(92), "/"))
                self.assertIn("inside the governance repository", str(ctx.exception))

    def test_a_missing_paths_platform_message_shows_the_profile_to_add(self):
        message = self.refused(AZURE, platform_path=None)
        self.assertIn("platform-profile/1", message)
        self.assertIn("host: azure_repos", message)
        self.assertIn("platform: platform.yaml", message)


if __name__ == "__main__":
    unittest.main()
