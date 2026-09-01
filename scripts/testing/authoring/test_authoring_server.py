"""Tests for the read boundary: the token, the Host and Origin checks, the
allowlist, and the guarantee that nothing here can write.

Every test drives `handle_request` directly with a fake request. No socket is
bound and no thread is started, because a verification phase that starts an HTTP
server is a phase that can hang, and `python scripts/verify.py` is meant to be
the whole cycle in one process.
"""

import re
import tempfile
import unittest
from pathlib import Path

from docs_studio_publish.authoring import server as authoring_server
from docs_studio_publish.authoring.corpus import load_config
from docs_studio_publish.authoring.server import (
    CONTENT_SECURITY_POLICY,
    SECURITY_HEADERS,
    STATIC_DIR,
    STATIC_ROUTES,
    AuthoringSession,
    ProtectedBranchError,
    RepositoryRootError,
    check_branch,
    check_repository_root,
    handle_request,
)

REPO_ROOT = Path(__file__).resolve().parents[3]
PORT = 54321
TOKEN = "a-token-for-this-run"
WRITE_METHODS = ("POST", "PUT", "PATCH", "DELETE")


def make_session() -> AuthoringSession:
    return AuthoringSession(
        repo_root=REPO_ROOT,
        token=TOKEN,
        config=load_config(REPO_ROOT),
        port=PORT,
    )


def get(session, target, headers=None):
    """A GET that carries the things a browser would: this host, this token."""
    sent = {"Host": f"127.0.0.1:{PORT}", authoring_server.TOKEN_HEADER: TOKEN}
    sent.update(headers or {})
    return handle_request(session, method="GET", target=target, headers=sent)


class RoutingTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.session = make_session()
        # One projection for the whole class: it parses the corpus, and doing
        # that per test would make the suite pay for it a dozen times.
        cls.model = get(cls.session, "/api/model")

    def test_the_model_route_serves_the_projection(self):
        self.assertEqual(self.model.status, 200)
        payload = self.model.json()
        self.assertEqual(len(payload["roots"]), 17)
        self.assertTrue(payload["entries"])
        self.assertIn("statuses", payload["policy"])
        self.assertIn("blocker_codes", payload["adoption"])

    def test_a_document_can_be_read_by_source_path(self):
        entry = next(
            item
            for item in self.model.json()["entries"]
            if item["kind"] == "entity" and item["collection"] == "standards"
        )
        response = get(self.session, f"/api/file?path={entry['path']}")
        self.assertEqual(response.status, 200)
        payload = response.json()
        self.assertEqual(payload["path"], entry["path"])
        self.assertTrue(payload["html"])
        self.assertEqual(len(payload["sha256"]), 64)

    def test_a_path_outside_the_roots_is_refused(self):
        response = get(self.session, "/api/file?path=README.md")
        self.assertEqual(response.status, 404)
        self.assertEqual(response.json()["error"], "out_of_scope")

    def test_a_traversal_attempt_is_refused(self):
        response = get(
            self.session,
            "/api/file?path=DocsStudio/EAFoundations/Standards/../../../README.md",
        )
        self.assertEqual(response.status, 404)

    def test_an_unknown_route_is_not_found(self):
        self.assertEqual(get(self.session, "/api/files").status, 404)

    def test_the_index_carries_this_run_s_token(self):
        response = get(self.session, "/")
        self.assertEqual(response.status, 200)
        self.assertIn(TOKEN, response.text)
        self.assertNotIn(authoring_server.TOKEN_PLACEHOLDER, response.text)


class StaticAllowlistTest(unittest.TestCase):
    def setUp(self):
        self.session = make_session()

    def test_only_the_named_assets_are_served(self):
        for route in STATIC_ROUTES:
            with self.subTest(route=route):
                self.assertEqual(get(self.session, route).status, 200)

    def test_nothing_else_under_the_static_directory_is_reachable(self):
        for target in (
            "/index.html.bak",
            "/static/app.css",
            "/app.css/../../../pyproject.toml",
            "/../pyproject.toml",
            "/roots.py",
            "/server.py",
        ):
            with self.subTest(target=target):
                self.assertEqual(get(self.session, target).status, 404)

    def test_the_allowlist_is_a_mapping_of_exact_paths(self):
        """No request text reaches a path join, so there is no traversal to fix."""
        for route, (filename, _) in STATIC_ROUTES.items():
            self.assertTrue(route.startswith("/"))
            self.assertNotIn("/", filename)
            self.assertTrue((STATIC_DIR / filename).is_file())


class NoRemoteAssetTest(unittest.TestCase):
    """A CDN reference would be a compliance regression, so it is a test.

    A Google Fonts `@import` was removed from this repository because it made
    every view of a governance document an outbound call to a third party from an
    internal compliance surface. The same finding applies here with a worse blast
    radius: a remote asset would also stop the surface working offline.
    """

    def test_no_served_asset_references_a_url(self):
        for name in ("index.html", "app.css", "app.js"):
            with self.subTest(asset=name):
                text = (STATIC_DIR / name).read_text(encoding="utf-8")
                self.assertEqual(re.findall(r"https?://[^\s\"')]+", text), [])

    def test_no_font_or_image_is_loaded_from_anywhere(self):
        source = (STATIC_DIR / "app.css").read_text(encoding="utf-8")
        css = re.sub(r"/\*.*?\*/", "", source, flags=re.S)
        for construct in ("@import", "@font-face", "url("):
            with self.subTest(construct=construct):
                self.assertNotIn(construct, css)


class TokenTest(unittest.TestCase):
    def setUp(self):
        self.session = make_session()

    def test_a_request_without_the_token_is_refused(self):
        response = handle_request(
            self.session,
            method="GET",
            target="/api/model",
            headers={"Host": f"127.0.0.1:{PORT}"},
        )
        self.assertEqual(response.status, 403)
        self.assertEqual(response.json()["error"], "token_required")

    def test_a_wrong_token_is_refused(self):
        response = get(
            self.session, "/api/model", {authoring_server.TOKEN_HEADER: "not-the-token"}
        )
        self.assertEqual(response.status, 403)

    def test_the_token_may_arrive_in_the_query_so_the_page_can_load(self):
        response = handle_request(
            self.session,
            method="GET",
            target=f"/?{authoring_server.TOKEN_PARAM}={TOKEN}",
            headers={"Host": f"127.0.0.1:{PORT}"},
        )
        self.assertEqual(response.status, 200)

    def test_even_a_static_asset_needs_the_token(self):
        response = handle_request(
            self.session,
            method="GET",
            target="/app.js",
            headers={"Host": f"127.0.0.1:{PORT}"},
        )
        self.assertEqual(response.status, 403)


class HostAndOriginTest(unittest.TestCase):
    def setUp(self):
        self.session = make_session()

    def test_a_host_that_is_not_loopback_on_this_port_is_refused(self):
        for host in ("docs.example.invalid", f"docs.example.invalid:{PORT}", "127.0.0.1:9999", ""):
            with self.subTest(host=host):
                response = get(self.session, "/api/model", {"Host": host})
                self.assertEqual(response.status, 403)
                self.assertEqual(response.json()["error"], "host_not_allowed")

    def test_localhost_on_this_port_is_accepted(self):
        self.assertEqual(get(self.session, "/", {"Host": f"localhost:{PORT}"}).status, 200)

    def test_a_cross_origin_request_is_refused(self):
        response = get(
            self.session, "/api/model", {"Origin": "https://docs.example.invalid"}
        )
        self.assertEqual(response.status, 403)
        self.assertEqual(response.json()["error"], "origin_not_allowed")

    def test_the_page_s_own_origin_is_accepted(self):
        self.assertEqual(
            get(self.session, "/", {"Origin": f"http://127.0.0.1:{PORT}"}).status, 200
        )

    def test_every_response_carries_a_restrictive_policy(self):
        names = dict(SECURITY_HEADERS)
        self.assertEqual(names["Content-Security-Policy"], CONTENT_SECURITY_POLICY)
        self.assertIn("default-src 'none'", CONTENT_SECURITY_POLICY)
        self.assertIn("img-src 'none'", CONTENT_SECURITY_POLICY)
        self.assertEqual(names["X-Frame-Options"], "DENY")
        self.assertEqual(names["X-Content-Type-Options"], "nosniff")


class ReadOnlyTest(unittest.TestCase):
    """Phase 1's headline property, asserted three ways."""

    def setUp(self):
        self.session = make_session()

    def test_no_write_method_is_implemented_at_all(self):
        for method in WRITE_METHODS:
            with self.subTest(method=method):
                self.assertFalse(
                    hasattr(authoring_server._Handler, f"do_{method}"),
                    f"do_{method} exists, so this phase has a write path",
                )

    def test_every_method_but_get_is_refused(self):
        """405 here; at the socket the base class answers 501 before this runs,
        because `do_POST` does not exist to be dispatched to. Two refusals, and
        the outer one is the absence of code rather than a check that could be
        edited out."""
        for method in (*WRITE_METHODS, "OPTIONS", "TRACE"):
            with self.subTest(method=method):
                response = handle_request(
                    self.session,
                    method=method,
                    target="/api/file?path=x.md",
                    headers={"Host": f"127.0.0.1:{PORT}", authoring_server.TOKEN_HEADER: TOKEN},
                )
                self.assertEqual(response.status, 405)

    def test_the_package_contains_no_filesystem_write(self):
        """A read-only surface should have nothing that could write, anywhere."""
        writes = ("write_text(", "write_bytes(", "os.replace", ".mkdir(", "shutil.")
        package = REPO_ROOT / "docs_studio_publish" / "authoring"
        for path in sorted(package.rglob("*.py")):
            source = path.read_text(encoding="utf-8")
            for marker in writes:
                with self.subTest(module=path.name, marker=marker):
                    self.assertNotIn(marker, source)


class StartupGuardTest(unittest.TestCase):
    def test_running_outside_the_repository_root_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(RepositoryRootError) as raised:
                check_repository_root(Path(tmp))
        self.assertTrue(raised.exception.details["missing"])

    def test_the_repository_root_is_accepted(self):
        check_repository_root(REPO_ROOT)

    def test_a_protected_branch_is_refused_unless_overridden(self):
        state = {"protected": True, "branch": "main"}
        with self.assertRaises(ProtectedBranchError) as raised:
            check_branch(state, allow_branch=False)
        self.assertEqual(raised.exception.details["override"], "--allow-branch")
        check_branch(state, allow_branch=True)
        check_branch({"protected": False, "branch": "feature/x"}, allow_branch=False)


class CommandLineTest(unittest.TestCase):
    def setUp(self):
        from docs_studio_publish.cli import _build_parser

        self.parser = _build_parser()

    def test_author_is_a_declared_verb(self):
        args = self.parser.parse_args(["author", "--check"])
        self.assertTrue(args.check)
        self.assertEqual(args.port, 0)
        self.assertFalse(args.allow_branch)

    def test_there_is_no_host_flag(self):
        """ArchPort's one flag was all it took to expose a write-capable API."""
        with self.assertRaises(SystemExit):
            self.parser.parse_args(["author", "--host", "0.0.0.0"])


if __name__ == "__main__":
    unittest.main()
