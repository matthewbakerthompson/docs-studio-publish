"""Install the hash-pinned locks into a throwaway interpreter and verify there.

`python scripts/verify.py` answers "is this tree good?" against whatever happens
to be installed. That is the right question almost always, and the wrong one
exactly once: immediately after `requirements/*.txt` moves. A lock bump is the
one change a developer machine cannot verify, because the machine is still
running the versions the lock no longer names. A green suite then proves the
*old* dependency set works and says nothing at all about the new one.

This closes that gap in one process:

    python scripts/tools/verify_locked_environment.py

It probes the current interpreter, builds a fresh virtual environment outside the
repository, installs `requirements/build.txt` and then `requirements/dev.txt`
with `--require-hashes` and the project with `--no-deps --no-build-isolation` --
the same three lines, in the same order, that every pipeline stage runs -- probes
again, and then runs the whole verification cycle through the new interpreter.
The two probes are printed side by side, so the report names what moved and what
each version can still do rather than only whether the suite was green.

The probe is deliberately not a mock. It generates a real RSA key, signs a real
client assertion through `docs_studio_publish.credentials`, verifies the
signature with the real public key, reads the real PDFs in `artifacts/`, and
counts what pytest actually collects. A test suite that fakes its transport
cannot tell you that a new `cryptography` still signs, and a suite that silently
collects fewer tests still reports green.

    --keep            leave the environment behind (it prints where it is)
    --path DIR        build it somewhere specific
    --requirements    runtime instead of dev, to check the least-privilege set
    --skip-verify     install and probe only, do not run the verification cycle
    --probe           run only the probe, in this interpreter, and print it

Exit codes: 0 verified, 1 a step failed, 4 the environment could not be built.
"""

from __future__ import annotations

import argparse
import contextlib
import importlib
import io
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parents[2]

for _extra in (str(REPO_ROOT), str(REPO_ROOT / "scripts"), str(REPO_ROOT / "scripts/tools")):
    if _extra not in sys.path:
        sys.path.insert(0, _extra)

from docs_studio_publish.process import run_hidden  # noqa: E402

REQUIREMENTS_DIR = REPO_ROOT / "requirements"
DOCUMENTS_DIR = REPO_ROOT / "artifacts/doc_system/documents"
TESTS_DIR = REPO_ROOT / "scripts/testing"

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_UNAVAILABLE = 4

OK = "ok"
FAILED = "failed"
SKIPPED = "skipped"

# Reported by version in both probes, so the comparison names every package the
# lock bump was supposed to move -- and any it moved by accident.
WATCHED_DISTRIBUTIONS = (
    "cryptography",
    "requests",
    "urllib3",
    "idna",
    "certifi",
    "charset-normalizer",
    "pypdf",
    "pytest",
    "pygments",
    "lxml",
    "python-docx",
    "reportlab",
    "pillow",
    "pyyaml",
    "packaging",
    "pip",
    "setuptools",
    "wheel",
)


# --------------------------------------------------------------------------
# The probe: what the installed libraries can actually do
# --------------------------------------------------------------------------


def _distribution_versions() -> Dict[str, str]:
    from importlib import metadata

    found: Dict[str, str] = {}
    for name in WATCHED_DISTRIBUTIONS:
        try:
            found[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            found[name] = "-"
    return found


def _check_cryptography_primitives() -> str:
    """Key generation, PEM round trip, X.509 parsing and both fingerprints.

    Everything `docs_studio_publish.credentials` reaches for, exercised directly
    so a failure names the primitive rather than surfacing as a credential error.
    """
    from datetime import datetime, timedelta, timezone

    import cryptography
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding, rsa
    from cryptography.x509.oid import NameOID

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    now = datetime.now(timezone.utc)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "locked-env-probe")])
    certificate = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=30))
        .sign(key, hashes.SHA256())
    )

    plain = key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    encrypted = key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.BestAvailableEncryption(b"correct horse"),
    )
    serialization.load_pem_private_key(plain, password=None)
    serialization.load_pem_private_key(encrypted, password=b"correct horse")

    reloaded = x509.load_pem_x509_certificate(
        certificate.public_bytes(serialization.Encoding.PEM)
    )
    sha1 = reloaded.fingerprint(hashes.SHA1())
    sha256 = reloaded.fingerprint(hashes.SHA256())
    if len(sha1) != 20 or len(sha256) != 32:
        raise AssertionError("fingerprint lengths changed")

    signature = key.sign(b"probe", padding.PKCS1v15(), hashes.SHA256())
    reloaded.public_key().verify(signature, b"probe", padding.PKCS1v15(), hashes.SHA256())

    # `credentials._load_certificate` prefers `not_valid_after_utc` and falls back
    # to the naive `not_valid_after`, which has been deprecated since 42. Whether
    # the fallback still exists is worth reporting rather than assuming, because
    # the day it is removed the fallback becomes dead code, not a bug.
    legacy = "present" if hasattr(reloaded, "not_valid_after") else "REMOVED"
    return (
        f"cryptography {cryptography.__version__}: RSA keygen, PKCS8 PEM (plain and "
        f"encrypted), X.509 parse, SHA-1 and SHA-256 fingerprints, PKCS1v15 "
        f"sign/verify all work; legacy Certificate.not_valid_after {legacy}, "
        f"not_valid_after_utc={reloaded.not_valid_after_utc:%Y-%m-%d}"
    )


def _check_client_assertion() -> str:
    """Sign a real client assertion through the package and verify it.

    This is the check the test suite cannot fully stand in for: the suite fakes
    the token endpoint, so it proves the request *shape*. Here the signature is
    verified against the certificate's public key with both paddings, which is
    the part a `cryptography` major could break silently.
    """
    import base64
    from datetime import datetime, timedelta, timezone

    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding, rsa
    from cryptography.x509.oid import NameOID

    from docs_studio_publish.credentials import (
        CertificateCredential,
        CertificateSettings,
    )

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    now = datetime.now(timezone.utc)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "locked-env-probe")])

    def certificate_for(not_valid_after):
        return (
            x509.CertificateBuilder()
            .subject_name(name)
            .issuer_name(name)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(min(now - timedelta(days=1), not_valid_after - timedelta(days=1)))
            .not_valid_after(not_valid_after)
            .sign(key, hashes.SHA256())
        )

    def unpad(value: str) -> bytes:
        return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))

    key_pem = key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    healthy = certificate_for(now + timedelta(days=365))
    token_url = "https://login.microsoftonline.com/t/oauth2/v2.0/token"

    results: List[str] = []
    with tempfile.TemporaryDirectory(prefix="locked-env-cert-") as tmp:
        pem_path = Path(tmp) / "app.pem"
        pem_path.write_bytes(key_pem + healthy.public_bytes(serialization.Encoding.PEM))

        for algorithm, pad in (
            ("RS256", padding.PKCS1v15()),
            (
                "PS256",
                padding.PSS(
                    mgf=padding.MGF1(hashes.SHA256()),
                    salt_length=padding.PSS.DIGEST_LENGTH,
                ),
            ),
        ):
            credential = CertificateCredential(
                settings=CertificateSettings(
                    private_key_path=str(pem_path), assertion_algorithm=algorithm
                )
            )
            fields = credential.token_request_fields(
                client_id="client",
                scope="https://graph.microsoft.com/.default",
                token_url=token_url,
            )
            header_b64, claims_b64, signature_b64 = fields["client_assertion"].split(".")
            healthy.public_key().verify(
                unpad(signature_b64),
                f"{header_b64}.{claims_b64}".encode("ascii"),
                pad,
                hashes.SHA256(),
            )
            header = json.loads(unpad(header_b64))
            if "x5t" not in header or "x5t#S256" not in header:
                raise AssertionError(f"{algorithm} assertion lost a thumbprint header")
            results.append(f"{algorithm} verified")

        # The expiry reader is the other real use of cryptography, and it is the
        # one the nightly credential-expiry pipeline depends on.
        states = {}
        for label, days in (("ok", 365), ("expiring", 10), ("expired", -2)):
            path = Path(tmp) / f"{label}.pem"
            path.write_bytes(
                key_pem
                + certificate_for(now + timedelta(days=days)).public_bytes(
                    serialization.Encoding.PEM
                )
            )
            status = CertificateCredential(
                settings=CertificateSettings(private_key_path=str(path))
            ).expiry_status()
            states[label] = status["state"]
            if status["state"] != label:
                raise AssertionError(
                    f"a certificate {days} days from expiry reported {status['state']!r}, "
                    f"expected {label!r}"
                )

    return (
        f"client assertion signed and verified for real ({', '.join(results)}); "
        f"expiry states read from notAfter: {states}"
    )


def _check_pypdf() -> str:
    """Read the PDFs the build actually produced, and prove the read was not empty.

    A degraded reader that returns no text would pass a "does it open" check and
    fail the thing the quality gate is for, so the page count and the branding
    markers are both asserted here rather than merely printed.
    """
    import pypdf

    check_pdf_quality = importlib.import_module("check_pdf_quality")

    pdfs = sorted(DOCUMENTS_DIR.glob("*.pdf"))
    if not pdfs:
        return f"skipped: no PDFs in {DOCUMENTS_DIR.relative_to(REPO_ROOT)}"

    markers = check_pdf_quality.DEFAULT_MARKERS + check_pdf_quality.DEFAULT_CORPUS_MARKERS
    records = [check_pdf_quality.inspect(path, markers) for path in pdfs]
    empty = [r["name"] for r in records if r["text_length"] < 200]
    if empty:
        raise AssertionError(f"extracted almost no text from {', '.join(empty)}")
    unbranded = [
        f"{r['name']} missing {m}"
        for r in records
        for m in check_pdf_quality.DEFAULT_MARKERS
        if not r["markers"].get(m)
    ]
    if unbranded:
        raise AssertionError("; ".join(unbranded))
    without_furniture = [r["name"] for r in records if not r["page_furniture"]]
    if without_furniture:
        raise AssertionError(f"no running footer in {', '.join(without_furniture)}")

    detail = ", ".join(f"{r['name'].split('.')[0]} {r['pages']}p" for r in records)
    return (
        f"pypdf {pypdf.__version__}: {len(records)} PDF(s), "
        f"{sum(r['pages'] for r in records)} pages, "
        f"{sum(r['text_length'] for r in records)} chars extracted, branding present "
        f"[{detail}]"
    )


def _check_pytest_collection() -> str:
    """Count what pytest collects, so a silent drop in coverage is visible.

    The dangerous outcome of a framework upgrade is not a red suite, it is a
    green one that collects fewer tests than it used to. The number is reported
    rather than asserted against a constant, because the two probes are compared
    against each other and a constant here would go stale the first time someone
    adds a test.
    """
    import pytest

    buffer = io.StringIO()
    working_directory = os.getcwd()
    try:
        with contextlib.redirect_stdout(buffer), contextlib.redirect_stderr(buffer):
            code = int(
                pytest.main(
                    [str(TESTS_DIR), "--collect-only", "-q", "-p", "no:cacheprovider"]
                )
            )
    finally:
        os.chdir(working_directory)
    output = buffer.getvalue()
    if code != 0:
        raise AssertionError(f"collection exited {code}: {output.strip().splitlines()[-5:]}")
    match = re.search(r"(\d+)\s+tests?\s+collected", output)
    collected = (
        int(match.group(1))
        if match
        else len([line for line in output.splitlines() if "::" in line])
    )
    return f"pytest {pytest.__version__}: {collected} test(s) collected"


def _check_http_stack() -> str:
    """What can be said about the HTTP stack without a network.

    Which is less than it looks. A real `Session` is built, a real TLS context is
    created from the pinned `urllib3`, and the CA bundle is read from disk -- so
    an import-level or constructor-level break in `requests`/`urllib3` is caught.
    No socket is opened, so nothing here is evidence about certificate
    validation, proxies, redirects, retries or timeouts against a live host.
    """
    import certifi
    import requests

    # Imported by name so the dependency audit does not report a direct
    # dependency the project does not declare: urllib3 and idna arrive through
    # requests and are probed here, not used by the source tree.
    urllib3 = importlib.import_module("urllib3")
    idna = importlib.import_module("idna")

    session = requests.Session()
    adapter = session.get_adapter("https://graph.microsoft.com")
    prepared = session.prepare_request(
        requests.Request(
            "POST",
            "https://login.microsoftonline.com/t/oauth2/v2.0/token",
            data={"grant_type": "client_credentials"},
        )
    )
    # `body` is str for a urlencoded form and bytes for anything else, and which
    # one it is has moved between requests releases. Normalise rather than assume.
    body = prepared.body if isinstance(prepared.body, str) else (prepared.body or b"").decode()
    if "grant_type" not in body:
        raise AssertionError("requests did not encode the form body")

    context = urllib3.util.ssl_.create_urllib3_context()
    bundle = Path(certifi.where())
    if not bundle.is_file() or bundle.stat().st_size < 10_000:
        raise AssertionError("the certifi CA bundle is missing or implausibly small")

    encoded = idna.encode("m\u00fcnchen.example.com").decode("ascii")
    return (
        f"requests {requests.__version__} / urllib3 {urllib3.__version__} / "
        f"idna {idna.__version__}: Session and {type(adapter).__name__} construct, form "
        f"body encodes, TLS context {context.minimum_version.name}, CA bundle "
        f"{bundle.stat().st_size // 1024} KB, IDNA {encoded}. NO SOCKET WAS OPENED"
    )


def _check_xml_and_document_stack() -> str:
    """lxml through the exporter that actually uses it, plus the PDF fallback.

    python-docx is the only thing in this repository that touches lxml, so the
    honest way to exercise lxml is to build and re-read a document rather than to
    parse a string lxml was never going to fail on.
    """
    import io as _io
    from importlib import metadata

    import docx
    import reportlab
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    # By name, for the same reason as urllib3 above: lxml is python-docx's
    # dependency, not one this project declares.
    etree = importlib.import_module("lxml.etree")

    document = docx.Document()
    document.add_heading("Locked environment probe", level=1)
    document.add_paragraph("Probe body")
    stream = _io.BytesIO()
    document.save(stream)
    stream.seek(0)
    text = "\n".join(p.text for p in docx.Document(stream).paragraphs)
    if "Probe body" not in text:
        raise AssertionError("python-docx round trip lost the body")

    parsed = etree.fromstring(b"<a><b attr='1'>text</b></a>")
    if parsed.find("b").get("attr") != "1":
        raise AssertionError("lxml parse returned the wrong tree")

    pdf_stream = _io.BytesIO()
    page = canvas.Canvas(pdf_stream, pagesize=A4)
    page.drawString(72, 720, "Probe body")
    page.showPage()
    page.save()
    if not pdf_stream.getvalue().startswith(b"%PDF"):
        raise AssertionError("reportlab did not emit a PDF")

    return (
        f"lxml {etree.__version__} via python-docx {metadata.version('python-docx')} "
        f"round trip, reportlab {reportlab.Version} emitted "
        f"{len(pdf_stream.getvalue())} bytes"
    )


def _check_pygments() -> str:
    """Pygments arrives with the exporters and highlights fenced code."""
    import pygments
    from pygments.formatters import HtmlFormatter
    from pygments.lexers import PythonLexer

    html = pygments.highlight("x = 1\n", PythonLexer(), HtmlFormatter())
    if "highlight" not in html:
        raise AssertionError("pygments produced no highlighted markup")
    return f"pygments {pygments.__version__}: highlighted markup produced"


PROBES: Sequence[Tuple[str, Callable[[], str]]] = (
    ("cryptography", _check_cryptography_primitives),
    ("client-assertion", _check_client_assertion),
    ("pypdf", _check_pypdf),
    ("pytest-collection", _check_pytest_collection),
    ("http-stack", _check_http_stack),
    ("xml-and-documents", _check_xml_and_document_stack),
    ("pygments", _check_pygments),
)


def run_probe() -> Dict[str, Any]:
    checks: List[Dict[str, Any]] = []
    for name, function in PROBES:
        started = time.time()
        try:
            detail = function()
            status = SKIPPED if detail.startswith("skipped") else OK
        except Exception as exc:  # noqa: BLE001 - a failed probe is the report
            status, detail = FAILED, f"{type(exc).__name__}: {exc}"
        checks.append(
            {
                "name": name,
                "status": status,
                "detail": detail,
                "seconds": round(time.time() - started, 1),
            }
        )
    return {
        "python": sys.version.split()[0],
        "executable": sys.executable,
        "platform": f"{platform.system()} {platform.release()}",
        "versions": _distribution_versions(),
        "checks": checks,
    }


# --------------------------------------------------------------------------
# The orchestrator: build the environment, install the locks, probe, verify
# --------------------------------------------------------------------------


def _run(command: Sequence[str], *, timeout: int = 1800):
    return run_hidden(
        list(command),
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        timeout=timeout,
    )


def _step(label: str, command: Sequence[str], *, timeout: int = 1800) -> Dict[str, Any]:
    started = time.time()
    try:
        completed = _run(command, timeout=timeout)
        returncode = completed.returncode
        output = (completed.stdout or "") + (completed.stderr or "")
    except subprocess.TimeoutExpired:
        returncode, output = 124, f"{label} timed out after {timeout}s"
    print(
        f"[env] {label}: exit {returncode} in {time.time() - started:.1f}s",
        flush=True,
    )
    return {
        "label": label,
        "command": list(command),
        "returncode": returncode,
        "seconds": round(time.time() - started, 1),
        "output": output,
    }


def _probe_through(python: Path, tag: str) -> Dict[str, Any]:
    """Run this file's `--probe` mode in another interpreter and read the JSON."""
    with tempfile.TemporaryDirectory(prefix="locked-env-probe-") as tmp:
        out = Path(tmp) / "probe.json"
        step = _step(
            f"probe ({tag})",
            [str(python), str(Path(__file__).resolve()), "--probe", "--json", str(out)],
            timeout=1800,
        )
        if out.is_file():
            report = json.loads(out.read_text(encoding="utf-8"))
        else:
            report = {
                "python": "?",
                "executable": str(python),
                "platform": "?",
                "versions": {name: "?" for name in WATCHED_DISTRIBUTIONS},
                "checks": [
                    {
                        "name": "probe",
                        "status": FAILED,
                        "detail": step["output"][-2000:] or "the probe wrote no report",
                        "seconds": step["seconds"],
                    }
                ],
            }
    report["tag"] = tag
    return report


def _version_table(before: Dict[str, Any], after: Dict[str, Any]) -> List[str]:
    lines = [
        f"{'package':22s} {'before':>14s}   {'after':>14s}   moved",
        "-" * 70,
    ]
    for name in WATCHED_DISTRIBUTIONS:
        was = before["versions"].get(name, "?")
        now = after["versions"].get(name, "?")
        lines.append(f"{name:22s} {was:>14s}   {now:>14s}   {'yes' if was != now else ''}")
    return lines


def _check_table(before: Dict[str, Any], after: Dict[str, Any]) -> List[str]:
    by_name = {check["name"]: check for check in before["checks"]}
    lines = [f"{'probe':20s} {'before':>9s} {'after':>9s}  detail (after)", "-" * 78]
    for check in after["checks"]:
        was = by_name.get(check["name"], {}).get("status", "-")
        lines.append(f"{check['name']:20s} {was:>9s} {check['status']:>9s}  {check['detail']}")
    return lines


def _collected(report: Dict[str, Any]):
    for check in report["checks"]:
        if check["name"] == "pytest-collection":
            match = re.search(r"(\d+) test\(s\) collected", check["detail"])
            if match:
                return int(match.group(1))
    return None


def orchestrate(args: argparse.Namespace) -> int:
    lock = REQUIREMENTS_DIR / f"{args.requirements}.txt"
    build_lock = REQUIREMENTS_DIR / "build.txt"
    for path in (build_lock, lock):
        if not path.is_file():
            print(f"missing lock file {path}")
            return EXIT_UNAVAILABLE

    if args.path:
        venv_dir = Path(args.path).resolve()
    else:
        venv_dir = Path(tempfile.gettempdir()) / "docs-studio-locked-env"
    if venv_dir.exists():
        shutil.rmtree(venv_dir, ignore_errors=True)

    print(f"[env] repository       {REPO_ROOT}")
    print(f"[env] environment      {venv_dir}")
    print(f"[env] locks            build.txt then {lock.name}")
    print()

    steps: List[Dict[str, Any]] = []
    print("[env] probing the interpreter that is here now", flush=True)
    before = _probe_through(Path(sys.executable), "installed now")

    steps.append(_step("create venv", [sys.executable, "-m", "venv", str(venv_dir)], timeout=600))
    if steps[-1]["returncode"] != 0:
        print(steps[-1]["output"])
        return EXIT_UNAVAILABLE

    python = venv_dir / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not python.is_file():
        print(f"the environment has no interpreter at {python}")
        return EXIT_UNAVAILABLE

    pip = [str(python), "-m", "pip", "install", "--disable-pip-version-check"]
    steps.append(_step("install build.txt", pip + ["--require-hashes", "-r", str(build_lock)]))
    steps.append(_step(f"install {lock.name}", pip + ["--require-hashes", "-r", str(lock)]))
    steps.append(
        _step("install the project", pip + ["--no-deps", "--no-build-isolation", "-e", "."])
    )
    steps.append(_step("pip check", [str(python), "-m", "pip", "check"], timeout=300))

    install_failed = [step for step in steps if step["returncode"] != 0]
    after = _probe_through(python, "locked")

    verify = None
    if not args.skip_verify and not install_failed:
        print("[env] running the whole verification cycle through the new interpreter", flush=True)
        verify = _step(
            "verify.py",
            [str(python), str(REPO_ROOT / "scripts/verify.py")],
            timeout=args.verify_timeout,
        )

    width = 78
    print()
    print("=" * width)
    print("Locked environment verification")
    print("=" * width)
    print(f"before  {before['python']}  {before['executable']}")
    print(f"after   {after['python']}  {after['executable']}")
    print()
    print("\n".join(_version_table(before, after)))
    print()
    for step in steps:
        state = "ok" if step["returncode"] == 0 else f"FAILED ({step['returncode']})"
        print(f"{step['label']:24s} {state:>16s}  {step['seconds']:>6.1f}s")
    print()
    print("\n".join(_check_table(before, after)))

    was, now = _collected(before), _collected(after)
    print()
    if was is not None and now is not None:
        verdict = "unchanged" if was == now else f"CHANGED by {now - was:+d}"
        print(f"pytest collection: {was} -> {now} ({verdict})")
    else:
        print("pytest collection: could not be counted in one of the two interpreters")

    if verify is not None:
        print()
        print("-" * width)
        print(verify["output"].rstrip())
        print("-" * width)

    failed_probes = [c["name"] for c in after["checks"] if c["status"] == FAILED]
    problems: List[str] = []
    problems += [f"{s['label']} exited {s['returncode']}" for s in install_failed]
    problems += [f"probe {name} failed under the locked versions" for name in failed_probes]
    if was is not None and now is not None and was != now:
        problems.append(f"pytest collected {now} tests, was {was}")
    if verify is not None and verify["returncode"] != 0:
        problems.append(f"verify.py exited {verify['returncode']}")

    print()
    if problems:
        print(f"NOT VERIFIED. {len(problems)} problem(s):")
        for problem in problems:
            print(f"  - {problem}")
        for step in install_failed:
            print()
            print(f"--- {step['label']}")
            print("\n".join(step["output"].splitlines()[-40:]))
    else:
        print("VERIFIED against the locked dependency set.")
    print("=" * width)

    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(
            json.dumps(
                {
                    "ok": not problems,
                    "environment": str(venv_dir),
                    "before": before,
                    "after": after,
                    "steps": [{k: v for k, v in s.items() if k != "output"} for s in steps],
                    "verify_exit_code": verify["returncode"] if verify else None,
                    "problems": problems,
                },
                indent=2,
            ),
            encoding="utf-8",
        )

    if args.keep:
        print(f"\nThe environment was kept at {venv_dir}")
    else:
        shutil.rmtree(venv_dir, ignore_errors=True)
        print(f"\nRemoved {venv_dir}")

    return EXIT_FAILED if problems else EXIT_OK


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python scripts/tools/verify_locked_environment.py",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--probe", action="store_true", help="Probe this interpreter and stop")
    parser.add_argument("--path", default=None, help="Where to build the environment")
    parser.add_argument("--keep", action="store_true", help="Do not delete the environment")
    parser.add_argument(
        "--requirements",
        choices=("dev", "runtime"),
        default="dev",
        help="Which lock to install alongside build.txt",
    )
    parser.add_argument("--skip-verify", action="store_true", help="Install and probe only")
    parser.add_argument("--verify-timeout", type=int, default=2400)
    parser.add_argument("--json", type=Path, default=None, help="Write the record here")
    args = parser.parse_args(argv)

    if args.probe:
        report = run_probe()
        if args.json:
            args.json.parent.mkdir(parents=True, exist_ok=True)
            args.json.write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(f"python {report['python']} at {report['executable']}")
        for name, version in report["versions"].items():
            print(f"  {name:22s} {version}")
        for check in report["checks"]:
            print(f"  {check['name']:20s} {check['status']:>8s}  {check['detail']}")
        return EXIT_FAILED if any(c["status"] == FAILED for c in report["checks"]) else EXIT_OK

    return orchestrate(args)


if __name__ == "__main__":
    raise SystemExit(main())
