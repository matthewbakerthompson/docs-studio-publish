import contextlib
import builtins
import importlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from docs_studio_publish.config import PublishConfig
from docs_studio_publish.errors import SharePointUploadError
from docs_studio_publish.manifest import bundle_hash_sha256, file_sha256
from docs_studio_publish.process import NO_WINDOW_KWARGS, run_hidden


class FakeResponse:
    def __init__(self, status_code=200, payload=None, headers=None):
        self.status_code = status_code
        self._payload = payload or {}
        self.headers = headers or {}
        self.text = ""

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


class FakeHttpClient:
    def __init__(self):
        self.posts = []
        self.gets = []
        self.puts = []
        self.put_responses = []

    def post(self, url, *, data, timeout):
        self.posts.append((url, data, timeout))
        return FakeResponse(payload={"access_token": "token"})

    def get(self, url, *, headers, timeout):
        self.gets.append((url, headers, timeout))
        if "/drives" in url:
            return FakeResponse(payload={"value": [{"name": "Enterprise Architecture", "id": "drive-1"}]})
        return FakeResponse(payload={"id": "site-1"})

    def put(self, url, *, headers, data, timeout):
        self.puts.append((url, headers, data, timeout))
        if self.put_responses:
            response = self.put_responses.pop(0)
            if isinstance(response, Exception):
                raise response
            return response
        return FakeResponse(status_code=201, payload={"webUrl": "https://sharepoint/item"})


def write_manifest(package_dir: Path, files):
    file_entries = []
    for name in files:
        file_path = package_dir / name
        file_entries.append({"name": name, "sha256": file_sha256(file_path)})

    (package_dir / "sharepoint_manifest.v1.json").write_text(
        json.dumps(
            {
                "version": "v2",
                "package_type": "sharepoint_upload_bundle",
                "bundle_hash_sha256": bundle_hash_sha256(file_entries),
                "files": files,
            }
        ),
        encoding="utf-8",
    )


def write_config(config_path: Path):
    config_path.write_text(
        json.dumps(
            {
                "publishing": {
                    "sharepoint": {
                        "tenant_id": "tenant",
                        "client_id": "client",
                        "site_url": "https://example.sharepoint.com/sites/architecture",
                        "document_library": "Enterprise Architecture",
                        "credential_env_var": "SHAREPOINT_CLIENT_SECRET",
                        "remote_folder": "EA/Published",
                        "retry_delay_seconds": 0,
                    }
                }
            }
        ),
        encoding="utf-8",
    )


def make_package(package_dir: Path, files=None):
    files = files or ["README.html"]
    for name in files:
        file_path = package_dir / name
        file_path.parent.mkdir(parents=True, exist_ok=True)
        file_path.write_text(f"<h1>{name}</h1>", encoding="utf-8")
    write_manifest(package_dir, files)


def import_cli():
    try:
        return importlib.import_module("docs_studio_publish.cli")
    except ImportError as exc:
        raise AssertionError("docs_studio_publish.cli module is missing") from exc


class PublishPackageOrchestrationTest(unittest.TestCase):
    def test_publish_package_preserves_successes_and_writes_failed_evidence(self):
        sharepoint = importlib.import_module("docs_studio_publish.sharepoint")
        publish_package = getattr(sharepoint, "publish_package", None)
        if publish_package is None:
            self.fail("publish_package function is missing")

        with tempfile.TemporaryDirectory() as tmp, patch.dict(
            os.environ, {"SHAREPOINT_CLIENT_SECRET": "secret"}
        ):
            package_dir = Path(tmp)
            make_package(package_dir, ["README.html", "broken.html"])
            evidence_path = package_dir / "publish_evidence" / "publish.json"
            http = FakeHttpClient()
            http.put_responses = [
                FakeResponse(status_code=201, payload={"webUrl": "https://sharepoint/readme"}),
                SharePointUploadError(
                    "Failed to upload 'broken.html' to SharePoint.",
                    details={"remote_path": "EA/Published/broken.html", "reason": "http_status"},
                ),
            ]

            result = publish_package(
                package_dir=package_dir,
                config=PublishConfig(
                    tenant_id="tenant",
                    client_id="client",
                    site_url="https://example.sharepoint.com/sites/architecture",
                    document_library="Enterprise Architecture",
                    remote_folder="EA/Published",
                    max_retries=1,
                    retry_delay_seconds=0,
                ),
                http_client=http,
                evidence_path=evidence_path,
            )
            evidence = json.loads(evidence_path.read_text(encoding="utf-8"))

        self.assertFalse(result["ok"])
        self.assertFalse(result["dry_run"])
        self.assertEqual(result["file_count"], 2)
        self.assertTrue(result["files"][0]["ok"])
        self.assertFalse(result["files"][1]["ok"])
        self.assertEqual(result["errors"][0]["code"], "sharepoint_upload_error")
        self.assertEqual(evidence["mode"], "publish")
        self.assertEqual(evidence["status"], "failed")
        self.assertEqual(len(evidence["files"]), 2)

    def test_publish_package_preserves_nested_manifest_name_in_remote_path_and_evidence(self):
        sharepoint = importlib.import_module("docs_studio_publish.sharepoint")

        with tempfile.TemporaryDirectory() as tmp, patch.dict(
            os.environ, {"SHAREPOINT_CLIENT_SECRET": "secret"}
        ):
            package_dir = Path(tmp)
            make_package(package_dir, ["assets/style.css"])
            evidence_path = package_dir / "publish_evidence" / "publish.json"
            http = FakeHttpClient()

            result = sharepoint.publish_package(
                package_dir=package_dir,
                config=PublishConfig(
                    tenant_id="tenant",
                    client_id="client",
                    site_url="https://example.sharepoint.com/sites/architecture",
                    document_library="Enterprise Architecture",
                    remote_folder="EA/Published",
                    retry_delay_seconds=0,
                ),
                http_client=http,
                evidence_path=evidence_path,
            )
            evidence = json.loads(evidence_path.read_text(encoding="utf-8"))

        self.assertTrue(result["ok"])
        self.assertEqual(result["files"][0]["name"], "assets/style.css")
        self.assertTrue(result["files"][0]["path"].endswith("assets\\style.css") or result["files"][0]["path"].endswith("assets/style.css"))
        self.assertEqual(result["files"][0]["remote_path"], "EA/Published/assets/style.css")
        self.assertEqual(evidence["files"][0]["name"], "assets/style.css")
        self.assertEqual(evidence["files"][0]["remote_path"], "EA/Published/assets/style.css")
        self.assertIn("/root:/EA/Published/assets/style.css:/content", http.puts[0][0])


class BuilderWrapperTest(unittest.TestCase):
    def test_build_publish_package_runs_repo_script_with_config_and_timeout(self):
        builder = importlib.import_module("docs_studio_publish.builder")
        repo_root = Path("C:/repo")
        config_path = Path("publish_config.json")
        completed = subprocess.CompletedProcess(
            args=[],
            returncode=0,
            stdout="built\n",
            stderr="warning\n",
        )

        with patch.object(builder.subprocess, "run", return_value=completed) as run:
            result = builder.build_publish_package(
                repo_root=repo_root,
                config_path=config_path,
                timeout=17,
            )

        run.assert_called_once_with(
            [
                sys.executable,
                str(repo_root / "scripts" / "build_single_source_doc_system.py"),
                "--config",
                str(config_path),
                "--with-pandoc",
            ],
            cwd=str(repo_root),
            capture_output=True,
            text=True,
            timeout=17,
            **NO_WINDOW_KWARGS,
        )
        self.assertTrue(result.ok)
        self.assertEqual(result.exit_code, 0)
        self.assertEqual(result.stdout, "built\n")
        self.assertEqual(result.stderr, "warning\n")
        self.assertEqual(
            result.to_dict(),
            {
                "ok": True,
                "exit_code": 0,
                "stdout": "built\n",
                "stderr": "warning\n",
            },
        )

    def test_build_publish_package_forwards_strict_exports(self):
        """The pipeline demands branded exports; a caller here must be able to."""
        builder = importlib.import_module("docs_studio_publish.builder")
        completed = subprocess.CompletedProcess(args=[], returncode=0, stdout="", stderr="")

        with patch.object(builder.subprocess, "run", return_value=completed) as run:
            builder.build_publish_package(
                repo_root=Path("C:/repo"),
                config_path=Path("publish_config.json"),
                strict_exports=True,
            )

        self.assertIn("--strict-exports", run.call_args.args[0])

    def test_build_publish_package_leaves_strict_exports_off_by_default(self):
        builder = importlib.import_module("docs_studio_publish.builder")
        completed = subprocess.CompletedProcess(args=[], returncode=0, stdout="", stderr="")

        with patch.object(builder.subprocess, "run", return_value=completed) as run:
            builder.build_publish_package(
                repo_root=Path("C:/repo"),
                config_path=Path("publish_config.json"),
            )

        self.assertNotIn("--strict-exports", run.call_args.args[0])

    def test_build_publish_package_returns_result_for_timeout(self):
        builder = importlib.import_module("docs_studio_publish.builder")
        timeout = subprocess.TimeoutExpired(
            cmd=["python", "build.py"],
            timeout=17,
            output="partial output\n",
            stderr="partial error\n",
        )

        with patch.object(builder.subprocess, "run", side_effect=timeout):
            result = builder.build_publish_package(
                repo_root=Path("C:/repo"),
                config_path=Path("publish_config.json"),
                timeout=17,
            )

        self.assertFalse(result.ok)
        self.assertEqual(result.exit_code, 124)
        self.assertEqual(result.stdout, "partial output\n")
        self.assertIn("timed out", result.stderr.lower())
        self.assertIn("17", result.stderr)
        self.assertIn("partial error", result.stderr)

    def test_build_publish_package_returns_result_for_launch_failure(self):
        builder = importlib.import_module("docs_studio_publish.builder")

        with patch.object(builder.subprocess, "run", side_effect=OSError("cannot launch")):
            result = builder.build_publish_package(
                repo_root=Path("C:/repo"),
                config_path=Path("publish_config.json"),
                timeout=17,
            )

        self.assertFalse(result.ok)
        self.assertEqual(result.exit_code, 1)
        self.assertEqual(result.stdout, "")
        self.assertIn("cannot launch", result.stderr)

    def test_build_publish_package_returns_result_for_invalid_timeout(self):
        builder = importlib.import_module("docs_studio_publish.builder")

        with patch.object(builder.subprocess, "run") as run:
            result = builder.build_publish_package(
                repo_root=Path("C:/repo"),
                config_path=Path("publish_config.json"),
                timeout=-1,
            )

        run.assert_not_called()
        self.assertFalse(result.ok)
        self.assertEqual(result.exit_code, 1)
        self.assertEqual(result.stdout, "")
        self.assertIn("timeout", result.stderr.lower())


class PublishCliTest(unittest.TestCase):
    def run_cli(self, argv):
        cli = import_cli()
        stdout = io.StringIO()
        stderr = io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            exit_code = cli.main(argv)
        return exit_code, stdout.getvalue(), stderr.getvalue()

    def test_build_delegates_to_builder_and_returns_json_result(self):
        cli = import_cli()
        fake_result = type(
            "FakeBuildResult",
            (),
            {
                "to_dict": lambda self: {
                    "ok": True,
                    "exit_code": 0,
                    "stdout": "built\n",
                    "stderr": "",
                }
            },
        )()

        # No governance repository around the run: not the working directory,
        # and not DOCS_STUDIO_GOVERNANCE_ROOT, which CI and verify.py set.
        environ = {k: v for k, v in os.environ.items() if k != "DOCS_STUDIO_GOVERNANCE_ROOT"}
        with tempfile.TemporaryDirectory() as tmp:
            config_path = Path(tmp) / "publish_config.json"
            with patch.dict(os.environ, environ, clear=True), patch.object(
                cli.Path, "cwd", return_value=Path(tmp)
            ) as cwd, patch.object(
                cli,
                "build_publish_package",
                return_value=fake_result,
            ) as build_publish_package:
                exit_code, stdout, stderr = self.run_cli(
                    [
                        "build",
                        "--config",
                        str(config_path),
                        "--timeout",
                        "17",
                        "--json",
                    ]
                )

        self.assertEqual(exit_code, 0, stderr)
        cwd.assert_called_once_with()
        build_publish_package.assert_called_once_with(
            repo_root=Path(tmp),
            config_path=config_path,
            timeout=17,
            with_pandoc=True,
            strict_exports=False,
        )
        payload = json.loads(stdout)
        self.assertEqual(
            payload,
            {
                "ok": True,
                "exit_code": 0,
                "stdout": "built\n",
                "stderr": "",
            },
        )

    def write_quality_model(self, directory: Path) -> Path:
        """A model with one standard that cannot be adopted as authored."""
        model_path = directory / "model.v1.json"
        model_path.write_text(
            json.dumps(
                {
                    "version": "v1",
                    "schema_version": "3.0.0",
                    "generated_at": "2026-01-01T00:00:00Z",
                    "counts": {"principles": 0, "standards": 1, "patterns": 0},
                    "principles": [],
                    "standards": [
                        {
                            "id": "APP-01",
                            "title": "Application ownership must be defined",
                            "domain": "Application Architecture",
                            "statement": "Every application must name an owner.",
                            "verification_summary": "Owner is present in the register.",
                            "severity": "High",
                            "status": "Active",
                            "source_path": "DocsStudio/standards/renamed-file.md",
                            "owner_group": "EA",
                        }
                    ],
                    "patterns": [],
                    "traceability": {},
                }
            ),
            encoding="utf-8",
        )
        return model_path

    def test_quality_says_nothing_about_adoption_gaps_by_default(self):
        with tempfile.TemporaryDirectory() as tmp:
            model_path = self.write_quality_model(Path(tmp))
            exit_code, stdout, stderr = self.run_cli(["quality", "--model", str(model_path)])

        self.assertEqual(exit_code, 0, stderr)
        self.assertIn("Quality gate passed", stdout)
        self.assertNotIn("Gaps for a control record", stdout)

    def test_quality_adoption_report_names_each_entity_its_file_and_its_gaps(self):
        with tempfile.TemporaryDirectory() as tmp:
            model_path = self.write_quality_model(Path(tmp))
            exit_code, stdout, stderr = self.run_cli(
                ["quality", "--model", str(model_path), "--adoption-report"]
            )

        self.assertEqual(exit_code, 0, stderr)
        self.assertIn("Quality gate passed", stdout)
        self.assertIn("Gaps for a control record", stdout)
        self.assertIn("APP-01", stdout)
        # Read from the model rather than reconstructed from the filename.
        self.assertIn("DocsStudio/standards/renamed-file.md", stdout)
        self.assertIn("adopted_placeholder_owner", stdout)

    def test_quality_adoption_report_travels_in_the_json_payload(self):
        with tempfile.TemporaryDirectory() as tmp:
            model_path = self.write_quality_model(Path(tmp))
            exit_code, stdout, stderr = self.run_cli(
                ["quality", "--model", str(model_path), "--adoption-report", "--json"]
            )

        self.assertEqual(exit_code, 0, stderr)
        payload = json.loads(stdout)
        self.assertEqual(len(payload["adoption_gaps"]), 1)
        row = payload["adoption_gaps"][0]
        self.assertEqual(row["entity_id"], "APP-01")
        self.assertEqual(row["source_path"], "DocsStudio/standards/renamed-file.md")
        self.assertIn(
            "adopted_placeholder_owner", {r["code"] for r in row["reasons"]}
        )

    def test_build_can_demand_branded_exports(self):
        """`--strict-exports` is what makes the CLI and the pipeline agree."""
        cli = import_cli()
        fake_result = type(
            "FakeBuildResult",
            (),
            {"to_dict": lambda self: {"ok": True, "exit_code": 0, "stdout": "", "stderr": ""}},
        )()

        with tempfile.TemporaryDirectory() as tmp:
            config_path = Path(tmp) / "publish_config.json"
            with patch.object(cli.Path, "cwd", return_value=Path(tmp)), patch.object(
                cli,
                "build_publish_package",
                return_value=fake_result,
            ) as build_publish_package:
                exit_code, _stdout, stderr = self.run_cli(
                    ["build", "--config", str(config_path), "--strict-exports", "--json"]
                )

        self.assertEqual(exit_code, 0, stderr)
        self.assertIs(build_publish_package.call_args.kwargs["strict_exports"], True)

    def test_build_returns_underlying_build_exit_code(self):
        cli = import_cli()
        fake_result = type(
            "FakeBuildResult",
            (),
            {
                "to_dict": lambda self: {
                    "ok": False,
                    "exit_code": 2,
                    "stdout": "",
                    "stderr": "build failed\n",
                }
            },
        )()

        with tempfile.TemporaryDirectory() as tmp, patch.object(
            cli.Path, "cwd", return_value=Path(tmp)
        ), patch.object(cli, "build_publish_package", return_value=fake_result):
            exit_code, stdout, stderr = self.run_cli(
                [
                    "build",
                    "--config",
                    str(Path(tmp) / "publish_config.json"),
                    "--json",
                ]
            )

        self.assertEqual(exit_code, 2)
        self.assertEqual(stderr, "")
        payload = json.loads(stdout)
        self.assertEqual(payload["exit_code"], 2)

    def test_build_prints_stderr_for_non_json_result(self):
        cli = import_cli()
        fake_result = type(
            "FakeBuildResult",
            (),
            {
                "to_dict": lambda self: {
                    "ok": False,
                    "exit_code": 2,
                    "stdout": "partial output\n",
                    "stderr": "build failed\n",
                }
            },
        )()

        with tempfile.TemporaryDirectory() as tmp, patch.object(
            cli.Path, "cwd", return_value=Path(tmp)
        ), patch.object(cli, "build_publish_package", return_value=fake_result):
            exit_code, stdout, stderr = self.run_cli(
                [
                    "build",
                    "--config",
                    str(Path(tmp) / "publish_config.json"),
                ]
            )

        self.assertEqual(exit_code, 2)
        self.assertEqual(stdout, "partial output\n")
        self.assertEqual(stderr, "build failed\n")

    def test_validate_returns_json_and_writes_evidence_for_valid_package(self):
        with tempfile.TemporaryDirectory() as tmp:
            package_dir = Path(tmp) / "package"
            package_dir.mkdir()
            make_package(package_dir)
            evidence_path = package_dir / "publish_evidence" / "validate.json"

            exit_code, stdout, stderr = self.run_cli(
                [
                    "validate",
                    "--package-dir",
                    str(package_dir),
                    "--evidence",
                    str(evidence_path),
                    "--json",
                ]
            )
            evidence_exists = evidence_path.exists()

        self.assertEqual(exit_code, 0, stderr)
        payload = json.loads(stdout)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["file_count"], 1)
        self.assertTrue(evidence_exists)

    def test_dry_run_defaults_evidence_path_and_does_not_require_credentials(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {}, clear=True):
            package_dir = Path(tmp) / "package"
            package_dir.mkdir()
            make_package(package_dir)
            config_path = Path(tmp) / "publish_config.json"
            write_config(config_path)

            exit_code, stdout, stderr = self.run_cli(
                [
                    "dry-run",
                    "--config",
                    str(config_path),
                    "--package-dir",
                    str(package_dir),
                    "--json",
                ]
            )

            evidence_path = package_dir / "publish_evidence" / "dry_run.json"
            evidence_exists = evidence_path.exists()

        self.assertEqual(exit_code, 0, stderr)
        payload = json.loads(stdout)
        self.assertTrue(payload["ok"])
        self.assertTrue(payload["dry_run"])
        self.assertTrue(evidence_exists)

    def test_dry_run_remote_folder_argument_overrides_config(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {}, clear=True):
            package_dir = Path(tmp) / "package"
            package_dir.mkdir()
            make_package(package_dir)
            config_path = Path(tmp) / "publish_config.json"
            write_config(config_path)

            exit_code, stdout, stderr = self.run_cli(
                [
                    "dry-run",
                    "--config",
                    str(config_path),
                    "--package-dir",
                    str(package_dir),
                    "--remote-folder",
                    "Legacy/Override",
                    "--json",
                ]
            )

        self.assertEqual(exit_code, 0, stderr)
        payload = json.loads(stdout)
        self.assertEqual(payload["target"]["remote_folder"], "Legacy/Override")
        self.assertEqual(payload["files"][0]["remote_path"], "Legacy/Override/README.html")

    def test_publish_remote_folder_argument_overrides_config(self):
        cli = import_cli()
        with tempfile.TemporaryDirectory() as tmp, patch.dict(
            os.environ, {"SHAREPOINT_CLIENT_SECRET": "secret"}
        ), patch.object(cli, "_requests_client", return_value=FakeHttpClient()) as requests_client:
            package_dir = Path(tmp) / "package"
            package_dir.mkdir()
            make_package(package_dir)
            config_path = Path(tmp) / "publish_config.json"
            write_config(config_path)

            exit_code, stdout, stderr = self.run_cli(
                [
                    "publish",
                    "--config",
                    str(config_path),
                    "--package-dir",
                    str(package_dir),
                    "--remote-folder",
                    "Legacy/Override",
                    "--json",
                ]
            )
            http = requests_client.return_value

        self.assertEqual(exit_code, 0, stderr)
        payload = json.loads(stdout)
        self.assertEqual(payload["target"]["remote_folder"], "Legacy/Override")
        self.assertEqual(payload["files"][0]["remote_path"], "Legacy/Override/README.html")
        self.assertIn("/root:/Legacy/Override/README.html:/content", http.puts[0][0])

    def test_publish_returns_structured_error_when_requests_is_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            package_dir = Path(tmp) / "package"
            package_dir.mkdir()
            make_package(package_dir)
            config_path = Path(tmp) / "publish_config.json"
            write_config(config_path)

            real_import = builtins.__import__

            def fake_import(name, globals=None, locals=None, fromlist=(), level=0):
                if name == "requests":
                    raise ImportError("No module named requests")
                return real_import(name, globals, locals, fromlist, level)

            with patch("builtins.__import__", side_effect=fake_import):
                exit_code, stdout, stderr = self.run_cli(
                    [
                        "publish",
                        "--config",
                        str(config_path),
                        "--package-dir",
                        str(package_dir),
                        "--json",
                    ]
                )

        self.assertEqual(exit_code, 1)
        self.assertEqual(stdout, "")
        payload = json.loads(stderr)
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["error"]["code"], "publish_error")
        self.assertIn("requests", payload["error"]["message"].lower())

    def test_publish_returns_structured_error_for_auth_transport_failure(self):
        class AuthTransportFailureHttp(FakeHttpClient):
            def post(self, url, *, data, timeout):
                raise OSError("connection reset")

        cli = import_cli()
        with tempfile.TemporaryDirectory() as tmp, patch.dict(
            os.environ, {"SHAREPOINT_CLIENT_SECRET": "secret"}
        ), patch.object(cli, "_requests_client", return_value=AuthTransportFailureHttp()):
            package_dir = Path(tmp) / "package"
            package_dir.mkdir()
            make_package(package_dir)
            config_path = Path(tmp) / "publish_config.json"
            write_config(config_path)
            stdout = io.StringIO()
            stderr = io.StringIO()

            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                exit_code = cli.main(
                    [
                        "publish",
                        "--config",
                        str(config_path),
                        "--package-dir",
                        str(package_dir),
                        "--json",
                    ]
                )

        self.assertEqual(exit_code, 1)
        self.assertEqual(stdout.getvalue(), "")
        payload = json.loads(stderr.getvalue())
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["error"]["code"], "sharepoint_auth_error")


class LegacySharePointConnectorCliTest(unittest.TestCase):
    def test_legacy_script_runs_from_file_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            package_dir = Path(tmp) / "package"
            package_dir.mkdir()
            make_package(package_dir)
            config_path = Path(tmp) / "publish_config.json"
            write_config(config_path)

            completed = run_hidden(
                [
                    sys.executable,
                    str(Path("scripts") / "sharepoint_connector.py"),
                    "--config",
                    str(config_path),
                    "--package-dir",
                    str(package_dir),
                    "--remote-folder",
                    "Legacy/Override",
                    "--dry-run",
                    "--json",
                ],
                capture_output=True,
                text=True,
                check=False,
            )

        self.assertEqual(completed.returncode, 0, completed.stderr)
        payload = json.loads(completed.stdout)
        self.assertEqual(payload["target"]["remote_folder"], "Legacy/Override")
        self.assertEqual(payload["files"][0]["remote_path"], "Legacy/Override/README.html")

    def test_legacy_script_forwards_dry_run_invocation_to_publish_cli(self):
        connector = importlib.import_module("scripts.sharepoint_connector")

        with patch("docs_studio_publish.cli.main", return_value=0) as publish_cli_main, patch.object(
            sys,
            "argv",
            [
                "sharepoint_connector.py",
                "--config",
                "config.json",
                "--package-dir",
                "package",
                "--remote-folder",
                "Legacy/Override",
                "--dry-run",
                "--json",
            ],
        ):
            exit_code = connector.main()

        self.assertEqual(exit_code, 0)
        publish_cli_main.assert_called_once_with(
            [
                "dry-run",
                "--config",
                "config.json",
                "--package-dir",
                "package",
                "--remote-folder",
                "Legacy/Override",
                "--json",
            ]
        )

    def test_legacy_script_forwards_publish_invocation_to_publish_cli(self):
        connector = importlib.import_module("scripts.sharepoint_connector")

        with patch("docs_studio_publish.cli.main", return_value=0) as publish_cli_main, patch.object(
            sys,
            "argv",
            [
                "sharepoint_connector.py",
                "--config",
                "config.json",
                "--package-dir",
                "package",
            ],
        ):
            exit_code = connector.main()

        self.assertEqual(exit_code, 0)
        publish_cli_main.assert_called_once_with(
            [
                "publish",
                "--config",
                "config.json",
                "--package-dir",
                "package",
            ]
        )


if __name__ == "__main__":
    unittest.main()
