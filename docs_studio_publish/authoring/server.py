"""The loopback HTTP surface. It reads, and there is nothing here that writes.

The read-only guarantee is structural rather than promised. `_Handler` defines
`do_GET` and nothing else: there is no `do_POST`, `do_PUT`, `do_PATCH` or
`do_DELETE` attribute for a route table to grow into, so a write cannot be added
by editing a dispatch dictionary. `handle_request` answers 405 to every method
but GET, and the tests assert both facts -- the absence of the attributes and the
refusal -- because the plan's phase 1 is the slice designed to be reviewable in
one sitting and the review is about the read boundary.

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
  reader happens to have open.
* **A static allowlist that is a dictionary, not a directory.** The three served
  assets are looked up by exact URL path in a literal mapping. No part of a
  request is ever joined onto a filesystem path, so there is no traversal to
  defend against, and the server cannot be walked into serving repository
  contents. Document reads go through `roots.resolve_repo_path`, which resolves
  first and checks containment second.

Every response carries a content security policy that forbids everything except
same-origin script and style, so even a bug that emitted authored HTML could not
load a remote asset or run an inline script.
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
from .corpus import load_config, load_projection, repository_state
from .documents import read_document

BIND_HOST = "127.0.0.1"
TOKEN_HEADER = "X-Docs-Studio-Token"
TOKEN_PARAM = "t"
TOKEN_PLACEHOLDER = "__DOCS_STUDIO_TOKEN__"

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
    """One run: its token, its repository, and the config it reads."""

    repo_root: Path
    token: str
    config: Dict[str, Any] = field(default_factory=dict)
    model_path: Path | None = None
    port: int = 0

    def projection(self) -> Dict[str, Any]:
        return load_projection(
            self.repo_root, config=self.config, model_path=self.model_path
        ).to_dict()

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


def new_session(options: AuthoringOptions) -> AuthoringSession:
    return AuthoringSession(
        repo_root=options.repo_root.resolve(),
        token=secrets.token_urlsafe(32),
        config=load_config(options.repo_root, options.config_path),
        model_path=options.model_path,
        port=options.port,
    )


# -- request handling, with no socket in sight ---------------------------


def handle_request(
    session: AuthoringSession,
    *,
    method: str,
    target: str,
    headers: Mapping[str, str] | None = None,
) -> Response:
    """Answer one request. The whole routing table, and all of the checks.

    Written as a function over a session so the tests can exercise every branch
    -- the token, the Host and Origin checks, the allowlist, the containment
    cases -- without binding a socket. A verification phase that starts a server
    is a phase that can hang, and the shell-usage rule makes one invocation the
    whole cycle.
    """
    sent = {str(key).lower(): str(value) for key, value in (headers or {}).items()}

    if method.upper() != "GET":
        # Not a handler that could grow into one: the only methods this surface
        # implements are GET, and phase 1 has no write path to route to.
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
    document = read_document(session.repo_root, requested, config=session.config)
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
    return _json(200, {"ok": True, **document.to_dict()})


def _json(status: int, payload: Dict[str, Any]) -> Response:
    return Response(
        status,
        "application/json; charset=utf-8",
        json.dumps(payload).encode("utf-8"),
    )


# -- guards --------------------------------------------------------------


REQUIRED_MARKERS: Tuple[str, ...] = (
    "docs_studio_publish",
    "DocsStudio/EAFoundations",
    "docs/single_source/doc_system_config.v1.json",
)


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
            "Run this from the repository root: the authoring surface resolves "
            "every path relative to it.",
            details={"working_directory": str(repo_root), "missing": missing},
        )


def check_branch(state: Mapping[str, Any], *, allow_branch: bool) -> None:
    """Refuse to start on a protected branch unless told to.

    The plan's section 7.3 asks for this in phase 1. Its reasoning is about
    saves, which this phase cannot perform, so the guard is here for the phase
    that can -- reviewed once, with phase 1's small surface, rather than arriving
    with the write path.
    """
    if allow_branch or not state.get("protected"):
        return
    raise ProtectedBranchError(
        f"Refusing to start on {state.get('branch')!r}. Governance content reaches "
        "a protected branch through a pull request with a fingerprint-bound "
        "approval. Switch to a feature branch, or pass --allow-branch to browse "
        "from here anyway.",
        details={"branch": state.get("branch", ""), "override": "--allow-branch"},
    )


# -- serving -------------------------------------------------------------


class _Handler(BaseHTTPRequestHandler):
    """GET, and deliberately nothing else.

    No `do_POST`, `do_PUT`, `do_PATCH` or `do_DELETE`: an unimplemented method
    is refused by the base class before any code here runs, and `handle_request`
    refuses it again if it ever arrives another way.
    """

    server_version = "DocsStudioAuthoring"
    sys_version = ""

    def do_GET(self) -> None:  # noqa: N802 - the stdlib's naming
        session = self.server.session  # type: ignore[attr-defined]
        try:
            response = handle_request(
                session,
                method="GET",
                target=self.path,
                headers={key: value for key, value in self.headers.items()},
            )
        except Exception as exc:  # noqa: BLE001
            # A local read-only tool should say what went wrong in the page
            # rather than drop the connection and leave a traceback in a
            # terminal the reader is not looking at.
            response = _json(
                500,
                {
                    "ok": False,
                    "error": "read_failed",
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

    state = repository_state(repo_root)
    check_branch(state, allow_branch=options.allow_branch)

    session = new_session(options)
    # `state` was just read, so the startup projection does not ask git again.
    projection = load_projection(
        repo_root,
        config=session.config,
        model_path=session.model_path,
        include_repository=False,
    )

    if options.check_only:
        return {
            "ok": True,
            "checked": True,
            "repository": state,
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
        print("\nStopped. Nothing was written.", flush=True)
    finally:
        httpd.server_close()

    return {
        "ok": True,
        "url": session.url(),
        "repository": state,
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
    return (
        "Docs Studio authoring surface -- read-only.",
        f"  open        {session.url()}",
        f"  repository  {session.repo_root}",
        f"  branch      {branch} ({modified} modified file(s) in the working tree)",
        f"  corpus      {corpus} from {projection.source_detail}",
        "  writes      none. This phase serves no POST, PUT, PATCH or DELETE.",
        "  next        edit a file, then run python scripts/verify.py",
        "  stop        Ctrl+C",
    )
