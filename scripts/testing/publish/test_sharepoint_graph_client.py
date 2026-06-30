import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from docs_studio_publish.config import PublishConfig
from docs_studio_publish.errors import (
    MissingSecretError,
    SharePointAuthError,
    SharePointTargetError,
    SharePointUploadError,
)
from docs_studio_publish.sharepoint import GraphSharePointClient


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


def valid_config():
    return PublishConfig(
        tenant_id="tenant",
        client_id="client",
        site_url="https://example.sharepoint.com/sites/architecture",
        document_library="Enterprise Architecture",
        credential_env_var="SHAREPOINT_CLIENT_SECRET",
        max_retries=2,
        retry_delay_seconds=0,
    )


class SharePointGraphClientTest(unittest.TestCase):
    def test_authenticate_requires_secret(self):
        client = GraphSharePointClient(config=valid_config(), http_client=FakeHttpClient())

        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(MissingSecretError):
                client.authenticate()

    def test_authenticate_wraps_token_transport_error(self):
        class TokenTransportFailureHttp(FakeHttpClient):
            def post(self, url, *, data, timeout):
                raise OSError("connection reset")

        client = GraphSharePointClient(config=valid_config(), http_client=TokenTransportFailureHttp())

        with patch.dict(os.environ, {"SHAREPOINT_CLIENT_SECRET": "secret"}):
            with self.assertRaises(SharePointAuthError) as raised:
                client.authenticate()

        self.assertEqual(raised.exception.code, "sharepoint_auth_error")

    def test_resolve_site_id_wraps_transport_error(self):
        class SiteTransportFailureHttp(FakeHttpClient):
            def get(self, url, *, headers, timeout):
                raise OSError("network unavailable")

        client = GraphSharePointClient(config=valid_config(), http_client=SiteTransportFailureHttp())

        with patch.dict(os.environ, {"SHAREPOINT_CLIENT_SECRET": "secret"}):
            client.authenticate()
            with self.assertRaises(SharePointTargetError) as raised:
                client.resolve_site_id()

        self.assertEqual(raised.exception.code, "sharepoint_target_error")

    def test_resolve_drive_id_wraps_transport_error(self):
        class DriveTransportFailureHttp(FakeHttpClient):
            def get(self, url, *, headers, timeout):
                if "/drives" in url:
                    raise OSError("network unavailable")
                return FakeResponse(payload={"id": "site-1"})

        client = GraphSharePointClient(config=valid_config(), http_client=DriveTransportFailureHttp())

        with patch.dict(os.environ, {"SHAREPOINT_CLIENT_SECRET": "secret"}):
            client.authenticate()
            with self.assertRaises(SharePointTargetError) as raised:
                client.resolve_drive_id()

        self.assertEqual(raised.exception.code, "sharepoint_target_error")

    def test_upload_file_resolves_site_drive_and_uploads(self):
        http = FakeHttpClient()
        client = GraphSharePointClient(config=valid_config(), http_client=http)

        with tempfile.TemporaryDirectory() as tmp, patch.dict(
            os.environ, {"SHAREPOINT_CLIENT_SECRET": "secret"}
        ):
            local_file = Path(tmp) / "README.html"
            local_file.write_text("<h1>Hello</h1>", encoding="utf-8")
            client.authenticate()
            result = client.upload_file(local_file, remote_folder="EA")

        self.assertTrue(result["ok"])
        self.assertEqual(result["remote_path"], "EA/README.html")
        self.assertEqual(result["web_url"], "https://sharepoint/item")
        self.assertEqual(len(http.gets), 2)
        self.assertEqual(len(http.puts), 1)

    def test_missing_document_library_raises_target_error(self):
        class MissingDriveHttp(FakeHttpClient):
            def get(self, url, *, headers, timeout):
                if "/drives" in url:
                    return FakeResponse(payload={"value": [{"name": "Other", "id": "drive-2"}]})
                return FakeResponse(payload={"id": "site-1"})

        client = GraphSharePointClient(config=valid_config(), http_client=MissingDriveHttp())

        with patch.dict(os.environ, {"SHAREPOINT_CLIENT_SECRET": "secret"}):
            client.authenticate()
            with self.assertRaises(SharePointTargetError):
                client.resolve_drive_id()

    def test_upload_raises_after_retry_exhaustion(self):
        http = FakeHttpClient()
        http.put_responses = [
            FakeResponse(status_code=500),
            FakeResponse(status_code=500),
        ]
        client = GraphSharePointClient(config=valid_config(), http_client=http)

        with tempfile.TemporaryDirectory() as tmp, patch.dict(
            os.environ, {"SHAREPOINT_CLIENT_SECRET": "secret"}
        ):
            local_file = Path(tmp) / "README.html"
            local_file.write_text("<h1>Hello</h1>", encoding="utf-8")
            client.authenticate()
            with self.assertRaises(SharePointUploadError):
                client.upload_file(local_file)

        self.assertEqual(len(http.puts), 2)

    def test_non_retryable_upload_error_does_not_retry(self):
        http = FakeHttpClient()
        http.put_responses = [FakeResponse(status_code=403)]
        client = GraphSharePointClient(config=valid_config(), http_client=http)

        with tempfile.TemporaryDirectory() as tmp, patch.dict(
            os.environ, {"SHAREPOINT_CLIENT_SECRET": "secret"}
        ), patch("docs_studio_publish.sharepoint.time.sleep") as sleep:
            local_file = Path(tmp) / "README.html"
            local_file.write_text("<h1>Hello</h1>", encoding="utf-8")
            client.authenticate()
            with self.assertRaises(SharePointUploadError) as raised:
                client.upload_file(local_file)

        self.assertEqual(len(http.puts), 1)
        sleep.assert_not_called()
        self.assertEqual(raised.exception.details["status_code"], 403)

    def test_rate_limited_upload_retries_and_succeeds(self):
        http = FakeHttpClient()
        http.put_responses = [
            FakeResponse(status_code=429, headers={"Retry-After": "0"}),
            FakeResponse(status_code=201, payload={"webUrl": "https://sharepoint/item"}),
        ]
        client = GraphSharePointClient(config=valid_config(), http_client=http)

        with tempfile.TemporaryDirectory() as tmp, patch.dict(
            os.environ, {"SHAREPOINT_CLIENT_SECRET": "secret"}
        ), patch("docs_studio_publish.sharepoint.time.sleep") as sleep:
            local_file = Path(tmp) / "README.html"
            local_file.write_text("<h1>Hello</h1>", encoding="utf-8")
            client.authenticate()
            result = client.upload_file(local_file)

        self.assertTrue(result["ok"])
        self.assertEqual(len(http.puts), 2)
        sleep.assert_called_once_with(0.0)

    def test_transport_exception_is_retried_and_wrapped(self):
        http = FakeHttpClient()
        http.put_responses = [
            OSError("connection reset"),
            OSError("connection reset"),
        ]
        client = GraphSharePointClient(config=valid_config(), http_client=http)

        with tempfile.TemporaryDirectory() as tmp, patch.dict(
            os.environ, {"SHAREPOINT_CLIENT_SECRET": "secret"}
        ), patch("docs_studio_publish.sharepoint.time.sleep"):
            local_file = Path(tmp) / "README.html"
            local_file.write_text("<h1>Hello</h1>", encoding="utf-8")
            client.authenticate()
            with self.assertRaises(SharePointUploadError) as raised:
                client.upload_file(local_file)

        self.assertEqual(len(http.puts), 2)
        self.assertEqual(raised.exception.details["attempts"], 2)
        self.assertEqual(raised.exception.details["reason"], "transport_error")

    def test_upload_url_encodes_remote_path_but_returns_readable_path(self):
        http = FakeHttpClient()
        client = GraphSharePointClient(config=valid_config(), http_client=http)

        with tempfile.TemporaryDirectory() as tmp, patch.dict(
            os.environ, {"SHAREPOINT_CLIENT_SECRET": "secret"}
        ):
            local_file = Path(tmp) / "README #1.html"
            local_file.write_text("<h1>Hello</h1>", encoding="utf-8")
            client.authenticate()
            result = client.upload_file(local_file, remote_folder="EA Docs/#draft?set")

        self.assertEqual(result["remote_path"], "EA Docs/#draft?set/README #1.html")
        self.assertIn(
            "/root:/EA%20Docs/%23draft%3Fset/README%20%231.html:/content",
            http.puts[0][0],
        )

    def test_unsafe_remote_folder_raises_before_upload(self):
        http = FakeHttpClient()
        client = GraphSharePointClient(config=valid_config(), http_client=http)

        with tempfile.TemporaryDirectory() as tmp, patch.dict(
            os.environ, {"SHAREPOINT_CLIENT_SECRET": "secret"}
        ):
            local_file = Path(tmp) / "README.html"
            local_file.write_text("<h1>Hello</h1>", encoding="utf-8")
            client.authenticate()
            with self.assertRaises(SharePointUploadError):
                client.upload_file(local_file, remote_folder="../bad")

        self.assertEqual(len(http.puts), 0)


if __name__ == "__main__":
    unittest.main()
