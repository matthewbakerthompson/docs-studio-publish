"""The loopback HTTP surface: many ways to read, and exactly one way to write.

Phase 1 had no write path at all, which made its read boundary the whole review.
Phase 2 adds one, and it is deliberately singular: `POST /api/file` and nothing
else. `_Handler` defines `do_GET` and `do_POST`; there is still no `do_PUT`,
`do_PATCH` or `do_DELETE` for a route table to grow into, and `handle_request`
refuses every other method. Every byte this package writes goes through
`writes.save_document`, which validates a candidate before it is moved into
place; nothing else in the package can write a file, and a test asserts that by
reading the sources.

Four protections, each from the plan's section 7.2, and each testable:

* **Loopback only, and no flag to change it.** The bind address is
  `127.0.0.1`, written once, with no `--host` option. ArchPort had one, which is
  all it took for an unauthenticated write-capable file API to be reachable from
  a network. Someone who needs it elsewhere has to edit this line, which is the
  review step a flag removes.
* **A per-run token.** Generated at startup, carried in the launch URL, required
  on every request including the assets, compared with `compare_digest`. Not
  authentication -- there is no directory this process could query, and
  `approval.py` already argues that building a check this process cannot perform
  is worse than declining to. It stops other local processes and other browser
  tabs reaching the API, which on a shared workstation is the realistic threat.
* **A Host and Origin check.** Both must name loopback on this port. The Host
  check is what closes DNS rebinding, since a rebound name arrives with its own
  hostname in `Host`; the Origin check closes a cross-site fetch from a page the
  reader happens to have open. **On a write the Origin header is required, not
  merely checked when present.** A read that arrives without one is a plain
  navigation; a write that arrives without one is a request no page on this
  surface makes, and a write path raises the stakes enough that the absence is
  a refusal rather than a pass.
* **A static allowlist that is a dictionary, not a directory.** The three served
  assets are looked up by exact URL path in a literal mapping. No part of a
  request is ever joined onto a filesystem path, so there is no traversal to
  defend against, and the server cannot be walked into serving repository
  contents. Document reads go through `roots.resolve_repo_path`, which resolves
  first and checks containment second.

Every response carries a content security policy that forbids everything except
same-origin script and style, so even a bug that emitted authored HTML could not
load a remote asset or run an inline script.

**The branch guard does something different now that a write path exists.** In
phase 1 it refused to start on `main`, `master` or `release/*`, and
`--allow-branch` lifted that so someone could browse. Lifting it now would make
the override the way a governance change lands on a protected branch without a
pull request, which is the thing the guard exists to prevent. So the override
buys reading and not writing: on a protected branch the surface starts read-only,
says so in its banner and in the page header, and refuses every save naming the
branch. There is no flag that turns writing back on, for the same reason there is
no `--host`.
"""

from __future__ import annotations

import json
import secrets
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, Mapping, Tuple
from urllib.parse import parse_qs, urlsplit

from ..errors import PublishError
from ..lifecycle import GovernancePolicy
from ..governance_repo import MANIFEST_NAME, load_manifest
from .roots import configure_roots
from .corpus import load_config, load_corpus_model, load_projection, repository_state
from .documents import read_document
from .writes import MAX_FILE_BYTES, save_document

BIND_HOST = "127.0.0.1"
TOKEN_HEADER = "X-Docs-Studio-Token"
TOKEN_PARAM = "t"
TOKEN_PLACEHOLDER = "__DOCS_STUDIO_TOKEN__"

# The largest request this surface will read off the socket. A save carries a
# handful of frontmatter values, so this is generous; ArchPort's handler had no
# limit at all, which is a local process a local page can exhaust.
MAX_REQUEST_BYTES = 256 * 1024

STATIC_DIR = Path(__file__).resolve().parent / "static"

# The allowlist. Exact URL path to (filename, content type). A request path that
# is not a key here is a 404, and no request text reaches a path join.
STATIC_ROUTES: Dict[str, Tuple[str, str]] = {
    "/app.css": ("app.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
}
INDEX_FILE = "index.html"

CONTENT_SECURITY_POLICY = (
    "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
    "img-src 'none'; font-src 'none'; base-uri 'none'; form-action 'none'; "
    "frame-ancestors 'none'"
)

SECURITY_HEADERS: Tuple[Tuple[str, str], ...] = (
    ("Content-Security-Policy", CONTENT_SECURITY_POLICY),
    ("X-Content-Type-Options", "nosniff"),
    ("X-Frame-Options", "DENY"),
    ("Referrer-Policy", "no-referrer"),
    ("Cache-Control", "no-store"),
)


class AuthoringRefusal(PublishError):
    """The surface declined to start, for a reason the operator can act on."""


class RepositoryRootError(AuthoringRefusal):
    pass


class ProtectedBranchError(AuthoringRefusal):
    pass


@dataclass(frozen=True)
class AuthoringOptions:
    """Everything the surface is allowed to be told from the command line.

    No host. See the module docstring.
    """

    repo_root: Path
    port: int = 0
    config_path: Path | None = None
    model_path: Path | None = None
    allow_branch: bool = False
    check_only: bool = False


@dataclass
class AuthoringSession:
    """One run: its token, its repository, the config it reads, and whether it writes."""

    repo_root: Path
    token: str
    config: Dict[str, Any] = field(default_factory=dict)
    model_path: Path | None = None
    port: int = 0
    writable: bool = True
    write_refusal: str = ""

    def projection(self) -> Dict[str, Any]:
        return load_projection(
            self.repo_root,
            config=self.config,
            model_path=self.model_path,
            writable=self.writable,
            write_note=self.write_refusal,
        ).to_dict()

    def policy(self) -> GovernancePolicy:
        return GovernancePolicy.from_mapping(self.config.get("governance"))

    def corpus(self) -> Dict[str, Any]:
        """The model a save is judged against: the build's, or the sources.

        Re-read per save rather than cached for the run, because the working
        tree is edited by IDEs and by other agents while this is open, and a
        duplicate-id check against a corpus from an hour ago is a check against
        the wrong corpus.
        """
        model, _, _, _ = load_corpus_model(
            self.repo_root, config=self.config, model_path=self.model_path
        )
        return model

    def allowed_hosts(self) -> Tuple[str, ...]:
        return (f"{BIND_HOST}:{self.port}", f"localhost:{self.port}")

    def allowed_origins(self) -> Tuple[str, ...]:
        return tuple(f"http://{host}" for host in self.allowed_hosts())

    def url(self) -> str:
        return f"http://{BIND_HOST}:{self.port}/?{TOKEN_PARAM}={self.token}"


@dataclass(frozen=True)
class Response:
    """A complete answer, independent of any socket, so tests can read one."""

    status: int
    content_type: str
    body: bytes
    extra_headers: Tuple[Tuple[str, str], ...] = ()

    @property
    def text(self) -> str:
        return self.body.decode("utf-8", errors="replace")

    def json(self) -> Any:
        return json.loads(self.text)


def new_session(
    options: AuthoringOptions, *, writable: bool = True, write_refusal: str = ""
) -> AuthoringSession:
    return AuthoringSession(
        repo_root=options.repo_root.resolve(),
        token=secrets.token_urlsafe(32),
        config=load_config(options.repo_root, options.config_path),
        model_path=options.model_path,
        port=options.port,
        writable=writable,
        write_refusal=write_refusal,
    )


# -- request handling, with no socket in sight ---------------------------


def handle_request(
    session: AuthoringSession,
    *,
    method: str,
    target: str,
    headers: Mapping[str, str] | None = None,
    body: bytes = b"",
) -> Response:
    """Answer one request. The whole routing table, and all of the checks.

    Written as a function over a session so the tests can exercise every branch
    -- the token, the Host and Origin checks, the allowlist, the containment
    cases, and every verdict of the write path -- without binding a socket. A
    verification phase that starts a server is a phase that can hang, and the
    shell-usage rule makes one invocation the whole cycle.
    """
    sent = {str(key).lower(): str(value) for key, value in (headers or {}).items()}
    verb = method.upper()

    if verb not in ("GET", "POST"):
        # Not a table that could grow: GET reads and POST saves, and there is no
        # third thing this surface does.
        return _json(405, {"ok": False, "error": "method_not_allowed", "method": method})

    split = urlsplit(target)
    path = split.path
    query = parse_qs(split.query)

    host = sent.get("host", "")
    if host not in session.allowed_hosts():
        return _json(
            403,
            {
                "ok": False,
                "error": "host_not_allowed",
                "detail": (
                    "This surface answers only to loopback on the port it bound. "
                    "A request naming any other host is refused, which is what "
                    "closes DNS rebinding."
                ),
            },
        )

    origin = sent.get("origin")
    if origin and origin not in session.allowed_origins():
        return _json(
            403,
            {
                "ok": False,
                "error": "origin_not_allowed",
                "detail": "Cross-origin requests are refused.",
            },
        )
    if verb == "POST" and not origin:
        return _json(
            403,
            {
                "ok": False,
                "error": "origin_required",
                "detail": (
                    "A write must say where it came from. Every save this "
                    "surface's own page makes carries an Origin header, so a "
                    "request without one is not one of them."
                ),
            },
        )

    if not _token_matches(session, query, sent):
        return _json(
            403,
            {
                "ok": False,
                "error": "token_required",
                "detail": (
                    "Every request must carry this run's token. It is in the URL "
                    "printed at startup, and it changes each time the surface runs."
                ),
            },
        )

    if verb == "POST":
        if path != "/api/file":
            return _json(404, {"ok": False, "error": "not_found", "path": path})
        return _save(session, sent, body)

    if path in ("/", "/index.html"):
        return _index(session)
    if path in STATIC_ROUTES:
        return _static(path)
    if path == "/api/model":
        return _json(200, {"ok": True, **session.projection()})
    if path == "/api/file":
        return _file(session, query)
    return _json(404, {"ok": False, "error": "not_found", "path": path})


def _token_matches(
    session: AuthoringSession, query: Mapping[str, Any], headers: Mapping[str, str]
) -> bool:
    offered = ""
    values = query.get(TOKEN_PARAM) or []
    if values:
        offered = str(values[0])
    if not offered:
        offered = headers.get(TOKEN_HEADER.lower(), "")
    return bool(offered) and secrets.compare_digest(offered, session.token)


def _index(session: AuthoringSession) -> Response:
    """The shell, with this run's token written into it.

    The token reaches the front end as a `<meta>` value rather than an inline
    script, so the content security policy can forbid inline script outright.
    """
    source = (STATIC_DIR / INDEX_FILE).read_text(encoding="utf-8")
    return Response(
        200,
        "text/html; charset=utf-8",
        source.replace(TOKEN_PLACEHOLDER, session.token).encode("utf-8"),
    )


def _static(path: str) -> Response:
    filename, content_type = STATIC_ROUTES[path]
    return Response(200, content_type, (STATIC_DIR / filename).read_bytes())


def _file(session: AuthoringSession, query: Mapping[str, Any]) -> Response:
    values = query.get("path") or []
    requested = str(values[0]) if values else ""
    collection = str((query.get("collection") or [""])[0])
    document = read_document(
        session.repo_root, requested, config=session.config, collection=collection
    )
    if document is None:
        return _json(
            404,
            {
                "ok": False,
                "error": "out_of_scope",
                "detail": (
                    "That path is not a markdown file inside one of the browsable "
                    "roots, so this surface will not read it."
                ),
                "path": requested,
            },
        )
    payload = document.to_dict()
    if not session.writable and payload["editable"]:
        payload["editable"] = False
        payload["why_not_editable"] = session.write_refusal
    return _json(200, {"ok": True, **payload})


def _save(
    session: AuthoringSession, headers: Mapping[str, str], body: bytes
) -> Response:
    """The one write route. Parses the request, then hands the verdict to `writes`.

    Nothing is decided here: this function's whole job is to turn a request into
    arguments and an outcome into a status code, so the three verdicts live in
    one module with the checks that produce them rather than being spread across
    an HTTP handler.
    """
    if len(body) > MAX_REQUEST_BYTES:
        return _json(
            413,
            {
                "ok": False,
                "error": "request_too_large",
                "detail": f"A save may not exceed {MAX_REQUEST_BYTES // 1024} KB.",
            },
        )
    content_type = headers.get("content-type", "").split(";")[0].strip().lower()
    if content_type != "application/json":
        return _json(
            415,
            {
                "ok": False,
                "error": "unsupported_media_type",
                "detail": "A save is a JSON document.",
            },
        )
    try:
        payload = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        return _json(
            400, {"ok": False, "error": "malformed_request", "detail": str(exc)}
        )
    if not isinstance(payload, dict):
        return _json(
            400,
            {
                "ok": False,
                "error": "malformed_request",
                "detail": "A save is a JSON object.",
            },
        )

    changes = payload.get("frontmatter")
    if not isinstance(changes, dict):
        return _json(
            400,
            {
                "ok": False,
                "error": "malformed_request",
                "detail": (
                    "A save carries a `frontmatter` object of the keys to set. "
                    "This surface writes frontmatter and nothing else."
                ),
            },
        )

    outcome = save_document(
        session.repo_root,
        str(payload.get("path") or ""),
        changes,
        expected_sha256=str(payload.get("expected_sha256") or ""),
        config=session.config,
        policy=session.policy(),
        model=session.corpus(),
        writable=session.writable,
        write_refusal=session.write_refusal,
    )

    answer: Dict[str, Any] = outcome.to_dict()
    if outcome.written:
        document = read_document(
            session.repo_root,
            outcome.path,
            config=session.config,
            collection=outcome.collection,
        )
        answer["document"] = document.to_dict() if document else None
        # Read after the write so the header's working-tree count ticks up as a
        # consequence of the save the author just made. The point of the count is
        # to keep it visible that this landed in a working tree and nowhere else.
        answer["repository"] = repository_state(session.repo_root)
    return _json(outcome.status, answer)


def _json(status: int, payload: Dict[str, Any]) -> Response:
    return Response(
        status,
        "application/json; charset=utf-8",
        json.dumps(payload).encode("utf-8"),
    )


# -- guards --------------------------------------------------------------


# A governance repository says what it is in governance.yaml; nothing else is
# assumed about its layout, which the manifest declares (configure_roots).
REQUIRED_MARKERS: Tuple[str, ...] = (MANIFEST_NAME,)


def check_repository_root(repo_root: Path) -> None:
    """Refuse to run anywhere but the repository root.

    Every path this surface resolves is repository-relative, so a run started
    somewhere else would answer questions about a tree that is not there.
    ArchPort inferred its root from `__file__` and changed directory into it,
    which is fine for a script and wrong for an installed console entry point.
    """
    missing = [marker for marker in REQUIRED_MARKERS if not (repo_root / marker).exists()]
    if missing:
        raise RepositoryRootError(
            "Run this from the governance repository's root (the folder with "
            "governance.yaml): the authoring surface resolves every path relative to it.",
            details={"working_directory": str(repo_root), "missing": missing},
        )


def check_branch(state: Mapping[str, Any], *, allow_branch: bool) -> None:
    """Refuse to start on a protected branch unless told to.

    Phase 1 wrote this against a surface that could not write. Now that one can,
    the override no longer means what it meant: see `write_permission`.
    """
    if allow_branch or not state.get("protected"):
        return
    raise ProtectedBranchError(
        f"Refusing to start on {state.get('branch')!r}. Governance content reaches "
        "a protected branch through a pull request with a fingerprint-bound "
        "approval. Switch to a feature branch, or pass --allow-branch to browse "
        "from here read-only.",
        details={"branch": state.get("branch", ""), "override": "--allow-branch"},
    )


def write_permission(state: Mapping[str, Any]) -> Tuple[bool, str]:
    """Whether this run may write, and the sentence that says why not.

    **This is what the branch guard became when a write path appeared.** In
    phase 1 `--allow-branch` lifted a refusal to start; lifting it now would make
    the flag the way a governance change lands on `main` without a pull request,
    a fingerprint comparison or an approval -- which is the flow the guard exists
    to protect, and the reason there is no `--host` either. So the override buys
    reading and not writing: on a protected branch the surface starts, browses
    and refuses every save, saying which branch and what to do instead.

    Deliberately not extended to a dirty tree. A dirty tree is the normal state
    of authoring and the tool's own first save creates one; refusing there would
    make the surface unusable after one use. The header shows the count instead.
    """
    if state.get("protected"):
        branch = state.get("branch") or "this branch"
        return False, (
            f"This run is reading only. It was started on {branch}, which content "
            "reaches through a pull request with a fingerprint-bound approval, and "
            "--allow-branch buys browsing rather than writing. Switch to a feature "
            "branch to save from here."
        )
    return True, ""


# -- serving -------------------------------------------------------------


class _Handler(BaseHTTPRequestHandler):
    """GET and POST, and deliberately nothing else.

    No `do_PUT`, `do_PATCH` or `do_DELETE`: an unimplemented method is refused
    by the base class before any code here runs, and `handle_request` refuses it
    again if it ever arrives another way. ArchPort aliased PUT onto its write
    handler; one write verb is easier to reason about than two.
    """

    server_version = "DocsStudioAuthoring"
    sys_version = ""

    def do_GET(self) -> None:  # noqa: N802 - the stdlib's naming
        self._answer("GET", b"")

    def do_POST(self) -> None:  # noqa: N802 - the stdlib's naming
        self._answer("POST", self._read_body())

    def _read_body(self) -> bytes:
        """Read at most the cap, so a wrong Content-Length cannot hold the socket."""
        try:
            declared = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            return b""
        return self.rfile.read(max(0, min(declared, MAX_REQUEST_BYTES + 1)))

    def _answer(self, method: str, body: bytes) -> None:
        session = self.server.session  # type: ignore[attr-defined]
        try:
            response = handle_request(
                session,
                method=method,
                target=self.path,
                headers={key: value for key, value in self.headers.items()},
                body=body,
            )
        except Exception as exc:  # noqa: BLE001
            # A local tool should say what went wrong in the page rather than
            # drop the connection and leave a traceback in a terminal the reader
            # is not looking at. A save that reaches here wrote nothing: the
            # candidate is only moved into place after every check has passed.
            response = _json(
                500,
                {
                    "ok": False,
                    "error": "request_failed",
                    "detail": f"{type(exc).__name__}: {exc}",
                },
            )
        self._send(response)

    def _send(self, response: Response) -> None:
        self.send_response(response.status)
        self.send_header("Content-Type", response.content_type)
        self.send_header("Content-Length", str(len(response.body)))
        for name, value in SECURITY_HEADERS:
            self.send_header(name, value)
        for name, value in response.extra_headers:
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(response.body)

    def log_message(self, format: str, *args: Any) -> None:
        """Silent by default: the terminal this runs in belongs to the operator."""


def serve(options: AuthoringOptions) -> Dict[str, Any]:
    """Start the surface, or say why it will not start."""
    repo_root = options.repo_root.resolve()
    check_repository_root(repo_root)
    configure_roots(load_manifest(repo_root))

    state = repository_state(repo_root)
    check_branch(state, allow_branch=options.allow_branch)
    writable, refusal = write_permission(state)

    session = new_session(options, writable=writable, write_refusal=refusal)
    # `state` was just read, so the startup projection does not ask git again.
    projection = load_projection(
        repo_root,
        config=session.config,
        model_path=session.model_path,
        include_repository=False,
        writable=writable,
        write_note=refusal,
    )

    if options.check_only:
        return {
            "ok": True,
            "checked": True,
            "repository": state,
            "writable": writable,
            "write_refusal": refusal,
            "corpus_source": projection.source,
            "corpus_source_detail": projection.source_detail,
            "counts": projection.counts,
            "entry_count": len(projection.entries),
            "root_count": len(projection.roots),
            "exit_code": 0,
        }

    httpd = ThreadingHTTPServer((BIND_HOST, options.port), _Handler)
    session.port = httpd.server_address[1]
    httpd.session = session  # type: ignore[attr-defined]

    # Flushed explicitly: this process then blocks in `serve_forever`, so a
    # buffered banner would reach the operator only after they stopped the
    # server they were waiting for the URL of.
    for line in banner_lines(session, state, projection):
        print(line, flush=True)

    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print(
            "\nStopped. Anything saved is in the working tree and nowhere else: "
            "run python scripts/verify.py, then commit and open a pull request.",
            flush=True,
        )
    finally:
        httpd.server_close()

    return {
        "ok": True,
        "url": session.url(),
        "repository": state,
        "writable": session.writable,
        "corpus_source": projection.source,
        "exit_code": 0,
    }


def banner_lines(
    session: AuthoringSession, state: Mapping[str, Any], projection: Any
) -> Tuple[str, ...]:
    """What the operator needs to know before they open the page."""
    counts = projection.counts
    corpus = ", ".join(f"{value} {name}" for name, value in counts.items())
    branch = state.get("branch") or "unknown"
    modified = state.get("modified_file_count", 0)
    writes = (
        "frontmatter of standards and principles, into the working tree only."
        if session.writable
        else f"refused. {session.write_refusal}"
    )
    return (
        "Docs Studio authoring surface.",
        f"  open        {session.url()}",
        f"  repository  {session.repo_root}",
        f"  branch      {branch} ({modified} modified file(s) in the working tree)",
        f"  corpus      {corpus} from {projection.source_detail}",
        f"  writes      {writes}",
        "  git         never touched. A save is a working-tree change and nothing more.",
        "  next        python scripts/verify.py, then commit and open a pull request",
        "  stop        Ctrl+C",
    )
