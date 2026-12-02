"""Tests for the boundary: the token, the Host and Origin checks, the allowlist,
and the fact that exactly one route and exactly one module can write.

Every test drives `handle_request` directly with a fake request. No socket is
bound and no thread is started, because a verification phase that starts an HTTP
server is a phase that can hang, and `python scripts/verify.py` is meant to be
the whole cycle in one process.

The verdicts themselves are tested in `test_authoring_writes.py`, against the
real corpus. What is tested here is what a request has to carry before the write
path is reached at all.
"""

import re
import tempfile
import sys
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
    write_permission,
)

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from governance_corpus import corpus_root, missing_root, require_corpus  # noqa: E402

# The governance repository's content, on a private copy (governance_corpus).
REPO_ROOT = corpus_root() or missing_root()


def setUpModule():
    require_corpus()
PORT = 54321
TOKEN = "a-token-for-this-run"
# Verbs this surface has never implemented. POST is not among them: it is the
# one write route, and it is the reason the rest of this list matters.
UNIMPLEMENTED_METHODS = ("PUT", "PATCH", "DELETE")


def make_session(**overrides) -> AuthoringSession:
    return AuthoringSession(
        repo_root=REPO_ROOT,
        token=TOKEN,
        config=load_config(REPO_ROOT),
        port=PORT,
        **overrides,
    )


def get(session, target, headers=None):
    """A GET that carries the things a browser would: this host, this token."""
    sent = {"Host": f"127.0.0.1:{PORT}", authoring_server.TOKEN_HEADER: TOKEN}
    sent.update(headers or {})
    return handle_request(session, method="GET", target=target, headers=sent)


def post(session, target, body=b"{}", headers=None):
    """A POST that carries everything the page's own save carries."""
    sent = {
        "Host": f"127.0.0.1:{PORT}",
        "Origin": f"http://127.0.0.1:{PORT}",
        "Content-Type": "application/json",
        authoring_server.TOKEN_HEADER: TOKEN,
    }
    sent.update(headers or {})
    # A header given as None is one the request does not carry, which is how the
    # absence of an Origin or a token is expressed here.
    sent = {key: value for key, value in sent.items() if value is not None}
    return handle_request(session, method="POST", target=target, headers=sent, body=body)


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
            "/api/file?path=standards/../README.md",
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


class OneWayToWriteTest(unittest.TestCase):
    """There is one write route and one writing module, asserted four ways."""

    def setUp(self):
        self.session = make_session()

    def test_no_verb_beyond_get_and_post_is_implemented(self):
        for method in UNIMPLEMENTED_METHODS:
            with self.subTest(method=method):
                self.assertFalse(
                    hasattr(authoring_server._Handler, f"do_{method}"),
                    f"do_{method} exists, so there is a second way in",
                )

    def test_every_other_method_is_refused(self):
        """405 here; at the socket the base class answers 501 first, because
        there is no `do_PUT` to dispatch to. Two refusals, and the outer one is
        the absence of code rather than a check that could be edited out."""
        for method in (*UNIMPLEMENTED_METHODS, "OPTIONS", "TRACE"):
            with self.subTest(method=method):
                response = handle_request(
                    self.session,
                    method=method,
                    target="/api/file?path=x.md",
                    headers={"Host": f"127.0.0.1:{PORT}", authoring_server.TOKEN_HEADER: TOKEN},
                )
                self.assertEqual(response.status, 405)

    def test_post_is_accepted_on_one_path_and_nowhere_else(self):
        for target in ("/api/model", "/", "/app.js", "/api/files"):
            with self.subTest(target=target):
                self.assertEqual(post(self.session, target).status, 404)

    def test_only_the_writes_module_touches_the_filesystem(self):
        """Every byte this package writes goes through `writes.save_document`.

        Read off the sources rather than argued in a docstring, so a helper that
        grew a `write_text` somewhere convenient fails the suite.
        """
        markers = ("write_text(", "write_bytes(", "os.replace", ".mkdir(", "shutil.")
        package = Path(__file__).resolve().parents[3] / "docs_studio_publish" / "authoring"
        for path in sorted(package.rglob("*.py")):
            if path.name == "writes.py":
                continue
            source = path.read_text(encoding="utf-8")
            for marker in markers:
                with self.subTest(module=path.name, marker=marker):
                    self.assertNotIn(marker, source)


class WriteRequestTest(unittest.TestCase):
    """What a save has to carry before `writes` is reached at all."""

    def setUp(self):
        self.session = make_session()

    def test_a_write_without_an_origin_is_refused(self):
        """Required on a write, not merely checked when present.

        A read with no Origin is a plain navigation. A write with no Origin is a
        request no page on this surface makes.
        """
        response = post(self.session, "/api/file", headers={"Origin": None})
        self.assertEqual(response.status, 403)
        self.assertEqual(response.json()["error"], "origin_required")

    def test_a_cross_origin_write_is_refused(self):
        response = post(
            self.session, "/api/file", headers={"Origin": "https://docs.example.invalid"}
        )
        self.assertEqual(response.json()["error"], "origin_not_allowed")

    def test_a_write_without_the_token_is_refused(self):
        response = post(
            self.session, "/api/file", headers={authoring_server.TOKEN_HEADER: None}
        )
        self.assertEqual(response.json()["error"], "token_required")

    def test_a_write_that_is_not_json_is_refused(self):
        response = post(
            self.session, "/api/file", b"path=x", headers={"Content-Type": "text/plain"}
        )
        self.assertEqual(response.status, 415)

    def test_a_write_carrying_no_frontmatter_object_is_refused(self):
        response = post(self.session, "/api/file", b'{"path": "x.md"}')
        self.assertEqual(response.status, 400)
        self.assertEqual(response.json()["error"], "malformed_request")

    def test_an_oversized_write_is_refused_without_being_parsed(self):
        body = b"x" * (authoring_server.MAX_REQUEST_BYTES + 1)
        response = post(self.session, "/api/file", body)
        self.assertEqual(response.status, 413)

    def test_a_read_only_run_refuses_the_save_and_says_which_branch(self):
        session = make_session(writable=False, write_refusal="started on main")
        body = b'{"path": "x.md", "frontmatter": {"owner": "X"}}'
        response = post(session, "/api/file", body)
        self.assertEqual(response.status, 403)
        self.assertEqual(response.json()["error"], "writes_disabled")
        self.assertIn("started on main", response.json()["detail"])

    def test_a_read_only_run_marks_every_document_uneditable(self):
        model = get(session := make_session(writable=False, write_refusal="no"), "/api/model")
        self.assertFalse(model.json()["writable"])
        entry = next(
            item
            for item in model.json()["entries"]
            if item["kind"] == "entity" and item["collection"] == "standards"
        )
        payload = get(
            session, f"/api/file?path={entry['path']}&collection=standards"
        ).json()
        self.assertFalse(payload["editable"])
        self.assertEqual(payload["why_not_editable"], "no")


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

    def test_the_override_buys_reading_and_not_writing(self):
        """What the branch guard became when a write path appeared.

        `--allow-branch` used to lift a refusal to start. Lifting it now would
        make the flag the way a governance change reaches `main` without a pull
        request, so it no longer reaches writing: on a protected branch the
        surface browses and refuses every save, and there is no flag that turns
        that back on.
        """
        writable, refusal = write_permission({"protected": True, "branch": "main"})
        self.assertFalse(writable)
        self.assertIn("main", refusal)

        # A dirty tree is the normal state of authoring -- the tool's own first
        # save creates one -- so it is not a reason to refuse.
        writable, refusal = write_permission(
            {"protected": False, "branch": "feature/x", "modified_file_count": 9}
        )
        self.assertTrue(writable)
        self.assertEqual(refusal, "")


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
