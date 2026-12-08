"""The authored declaration of which renderer produces published documents.

The PDF a reader receives is a function of the engine that rendered it. Paged.js
runs on the Chromium build its puppeteer dependency downloads, so the pinned
`pagedjs-cli` version decides every page break, widow and margin box; pandoc's
version decides the DOCX and the intermediate HTML the PDF is paginated from.
Neither version is derivable from repository content, so neither reaches
`content_sha256` or `render_sha256`, and bumping one used to restyle every
published document with no digest moving and therefore no governance approval.

`docs/single_source/export_templates/export_toolchain.v1.json` closes that by
being an authored render input like `export.css`: it sits in
`DEFAULT_PRESENTATION_PATHS`, so a bump moves `presentation_sha256`. The
pipeline reads its pins instead of carrying its own copy, so the two cannot
drift apart.

Deliberately not solved by adding the pipeline definition itself to the covered
paths. That would work, and it would also demand governance approval for every
timeout, retry count and artifact rename in a 540-line YAML file -- reviewers
who are asked to approve changes that alter nothing a reader sees learn to
approve without reading, which costs more than the gap it closes.

The same argument sets the scope of the declaration. A key belongs in it only if
changing that key changes how a published document looks: renderer identity and
pinned version qualify; cache directories, install flags, timeouts and output
paths do not. `load_export_toolchain` rejects unknown keys rather than ignoring
them, so a well-meaning addition of an operational setting fails loudly instead
of quietly widening what needs approval.

JSON rather than YAML because both consumers read it with no new dependency:
`json` in the standard library here and in the build script, `ConvertFrom-Json`
in PowerShell on the pipeline agent. A YAML variable template would be read by
Azure Pipelines at compile time for free, but the build script would then need a
YAML parser to see the same pins, and the declaration has to be one file that
both read or it is not a single source of truth.

Version verification is a prefix comparison rather than equality, because the
version a binary reports is not always the version its package manager installs:
chocolatey's `pandoc` 3.9.0.2 is pandoc 3.9 plus a packaging revision, and
`pagedjs-cli` 0.4.3 has no `--version` flag at all, so its installed version is
read from `npm ls`. Observed versions are recorded in `build_summary.v1.json` --
never in the built package, whose text `render_sha256` covers, because a digest
that depends on the local toolchain would report a render change on every
machine that renders identical words.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Mapping, Sequence, Tuple

from .errors import ExportToolchainError
from .process import run_hidden

# Repository-relative so the same constant serves the fingerprint path list, the
# build script and the pipeline.
EXPORT_TOOLCHAIN_PATH = "docs/single_source/export_templates/export_toolchain.v1.json"

TOOLCHAIN_SCHEMA_VERSION = "1.0.0"

# Enforced, not documented: an unknown key is rejected so operational settings
# cannot accumulate in a file whose every edit demands governance approval.
ALLOWED_TOP_LEVEL_KEYS: Tuple[str, ...] = ("schema_version", "engines")
ALLOWED_ENGINE_KEYS: Tuple[str, ...] = ("name", "package_manager", "package_id", "version")
REQUIRED_ENGINE_ROLES: Tuple[str, ...] = ("document", "pdf")
SUPPORTED_PACKAGE_MANAGERS: Tuple[str, ...] = ("npm", "chocolatey")

_VERSION_PATTERN = re.compile(r"^\d+(\.\d+)*$")
_VERSION_IN_OUTPUT = re.compile(r"\d+(?:\.\d+)+")


def find_executable(name: str) -> str | None:
    """Find a binary that pandoc, or this process, is actually able to spawn.

    npm installs a CLI as three files: an extensionless shell script, a `.cmd`
    shim and a `.ps1` shim. Pandoc's own PATH lookup finds none of them, so
    `--pdf-engine=pagedjs-cli` fails on Windows even with the tool installed,
    and `shutil.which` can return the extensionless script, which Windows cannot
    execute. Probing executable extensions in order and using an absolute path
    is what makes such a tool usable here.
    """
    if sys.platform != "win32":
        return shutil.which(name)
    for ext in (".cmd", ".bat", ".exe", ".com"):
        found = shutil.which(f"{name}{ext}")
        if found:
            return found
    return None


# The last line npm's `cmd-shim` writes into a Windows bin shim, which is the
# only line in it that names the script the shim exists to run:
#
#   endLocal & goto #_undefined_# 2>NUL || title %COMSPEC% & "%_prog%"  "%dp0%\node_modules\pagedjs-cli\src\cli.js" %*
#
# Matched narrowly, on `%_prog%` immediately followed by a `%dp0%`-relative
# script, so a hand-written shim is not misread. npm's own `npm.cmd` reaches its
# entry point through a variable and names `npm-prefix.js` first; a looser
# pattern would confidently run the wrong file.
_NPM_SHIM_LAUNCH = re.compile(r'"%_prog%"\s+"%dp0%[\\/](?P<entry>[^"]+\.js)"', re.IGNORECASE)


def resolve_launch_argv(executable: str) -> list[str]:
    """The argv that starts `executable` without routing it through `cmd.exe`.

    npm installs a Node CLI on Windows as a batch shim, and running a batch file
    runs `cmd.exe`. A `cmd.exe` in the process tree is only windowless while it
    inherits a windowless console, which is a property of whichever process
    launched its parent rather than anything this repository can guarantee --
    pandoc, for one, spawns an engine with flags of its own choosing. The shim
    names the script it would hand to node, so reading it lets the caller run
    `node <script>` and keep the interpreter out of the tree altogether.

    Returns `[executable]` unchanged whenever there is nothing to unwrap, which
    is every non-Windows case and any shim not written by npm: an unrecognised
    shim must still run, just without this improvement.
    """
    path = Path(executable)
    if path.suffix.lower() not in (".cmd", ".bat"):
        return [executable]
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return [executable]

    match = _NPM_SHIM_LAUNCH.search(text)
    if not match:
        return [executable]
    entry = (path.parent / match.group("entry")).resolve()
    if not entry.is_file():
        return [executable]

    # Prefer the interpreter beside the shim, which is the one the shim itself
    # prefers, so a multi-version node install resolves to the same runtime.
    sibling = path.parent / ("node.exe" if sys.platform == "win32" else "node")
    node = str(sibling) if sibling.is_file() else shutil.which("node")
    if not node:
        return [executable]
    return [node, str(entry)]


@dataclass(frozen=True)
class EnginePin:
    """One declared renderer: what to install, and at exactly which version."""

    role: str
    name: str
    package_manager: str
    package_id: str
    version: str

    @property
    def install_hint(self) -> str:
        if self.package_manager == "npm":
            return f"npm install -g {self.package_id}@{self.version}"
        return f"choco install {self.package_id} --version={self.version}"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "role": self.role,
            "name": self.name,
            "package_manager": self.package_manager,
            "package_id": self.package_id,
            "version": self.version,
        }


@dataclass(frozen=True)
class ExportToolchain:
    """The declared export toolchain, plus the digest of the file it came from."""

    schema_version: str
    engines: Mapping[str, EnginePin]
    declaration_sha256: str
    path: str = EXPORT_TOOLCHAIN_PATH

    @property
    def document_engine(self) -> EnginePin:
        return self.engines["document"]

    @property
    def pdf_engine(self) -> EnginePin:
        return self.engines["pdf"]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "path": self.path,
            "schema_version": self.schema_version,
            "declaration_sha256": self.declaration_sha256,
            "engines": {role: pin.to_dict() for role, pin in sorted(self.engines.items())},
        }


def _require_string(payload: Mapping[str, Any], key: str, *, where: str) -> str:
    value = payload.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ExportToolchainError(
            f"Export toolchain declaration: {where}.{key} must be a non-empty string.",
            details={"field": f"{where}.{key}"},
        )
    return value.strip()


def _parse_engine(role: str, payload: Any) -> EnginePin:
    where = f"engines.{role}"
    if not isinstance(payload, Mapping):
        raise ExportToolchainError(
            f"Export toolchain declaration: {where} must be an object.",
            details={"field": where},
        )
    unknown = sorted(set(payload) - set(ALLOWED_ENGINE_KEYS))
    if unknown:
        raise ExportToolchainError(
            f"Export toolchain declaration: {where} has unsupported key(s) "
            f"{', '.join(unknown)}. Only a renderer's identity and pinned version "
            "belong here; operational settings would make unrelated edits require "
            "governance approval.",
            details={"field": where, "unknown_keys": unknown},
        )

    manager = _require_string(payload, "package_manager", where=where)
    if manager not in SUPPORTED_PACKAGE_MANAGERS:
        raise ExportToolchainError(
            f"Export toolchain declaration: {where}.package_manager must be one of "
            f"{', '.join(SUPPORTED_PACKAGE_MANAGERS)}.",
            details={"field": f"{where}.package_manager", "value": manager},
        )

    version = _require_string(payload, "version", where=where)
    if not _VERSION_PATTERN.match(version):
        raise ExportToolchainError(
            f"Export toolchain declaration: {where}.version must be an exact "
            "dotted version. A range or 'latest' would let the renderer move "
            "under a governance pipeline with no review.",
            details={"field": f"{where}.version", "value": version},
        )

    return EnginePin(
        role=role,
        name=_require_string(payload, "name", where=where),
        package_manager=manager,
        package_id=_require_string(payload, "package_id", where=where),
        version=version,
    )


def parse_export_toolchain(
    raw: Any,
    *,
    source: str = EXPORT_TOOLCHAIN_PATH,
    declaration_sha256: str = "",
) -> ExportToolchain:
    """Validate a declaration payload, rejecting anything outside its scope."""
    if not isinstance(raw, Mapping):
        raise ExportToolchainError(
            "Export toolchain declaration must be a JSON object.",
            details={"path": source},
        )

    unknown = sorted(set(raw) - set(ALLOWED_TOP_LEVEL_KEYS))
    if unknown:
        raise ExportToolchainError(
            "Export toolchain declaration has unsupported top-level key(s) "
            f"{', '.join(unknown)}. This file is covered by presentation_sha256, so "
            "anything added to it demands governance approval when edited; only "
            "pinned renderers belong here.",
            details={"path": source, "unknown_keys": unknown},
        )

    schema_version = _require_string(raw, "schema_version", where="declaration")

    engines_raw = raw.get("engines")
    if not isinstance(engines_raw, Mapping):
        raise ExportToolchainError(
            "Export toolchain declaration: engines must be an object.",
            details={"path": source, "field": "engines"},
        )
    unknown_roles = sorted(set(engines_raw) - set(REQUIRED_ENGINE_ROLES))
    if unknown_roles:
        raise ExportToolchainError(
            f"Export toolchain declaration: unknown engine role(s) {', '.join(unknown_roles)}.",
            details={"path": source, "unknown_roles": unknown_roles},
        )
    missing_roles = [role for role in REQUIRED_ENGINE_ROLES if role not in engines_raw]
    if missing_roles:
        raise ExportToolchainError(
            f"Export toolchain declaration: missing engine role(s) "
            f"{', '.join(missing_roles)}. An absent role is an unpinned renderer.",
            details={"path": source, "missing_roles": missing_roles},
        )

    engines = {role: _parse_engine(role, engines_raw[role]) for role in REQUIRED_ENGINE_ROLES}
    return ExportToolchain(
        schema_version=schema_version,
        engines=engines,
        declaration_sha256=declaration_sha256,
        path=source,
    )


def export_toolchain_path(repo_root: Path) -> Path:
    return repo_root / EXPORT_TOOLCHAIN_PATH


def load_export_toolchain(repo_root: Path) -> ExportToolchain:
    """Read and validate the declaration for a repository checkout.

    Raises rather than defaulting. A default would be a second, unreviewed pin:
    the caller that cannot find the declaration has to say so.
    """
    path = export_toolchain_path(repo_root)
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise ExportToolchainError(
            "Export toolchain declaration not found. The pinned PDF and document "
            "engines are what make a published document reproducible, so the "
            "build will not guess them.",
            details={"path": str(path), "reason": "missing"},
        ) from exc
    try:
        raw = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ExportToolchainError(
            "Export toolchain declaration is not valid JSON.",
            details={"path": str(path), "reason": "invalid_json"},
        ) from exc

    # Hashed from the file's bytes rather than from the parsed payload, so the
    # digest recorded in build evidence is the one presentation_sha256 saw,
    # whitespace and key order included.
    return parse_export_toolchain(
        raw,
        source=EXPORT_TOOLCHAIN_PATH,
        declaration_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
    )


def versions_agree(pinned: str, version_output: str) -> bool:
    """Decide whether an installed tool reports the pinned version.

    Equality is the wrong test. Chocolatey's pandoc 3.9.0.2 is pandoc 3.9 with a
    packaging revision, and `npm ls` prints `pagedjs-cli@0.4.3` inside other
    text. So any dotted version found in the output is compared component-wise
    against the pin and the shorter of the two may be a prefix of the longer.
    Single-component tokens are ignored: matching a bare "3" against a pin of
    3.9.0.2 would make the check pass on almost any output.
    """
    if not pinned or not version_output:
        return False
    pinned_parts = pinned.split(".")
    for token in _VERSION_IN_OUTPUT.findall(version_output):
        parts = token.split(".")
        shorter, longer = sorted((pinned_parts, parts), key=len)
        if longer[: len(shorter)] == shorter:
            return True
    return False


def probe_installed_version(pin: EnginePin) -> Tuple[str | None, str]:
    """Read the version actually installed, returning (version_output, source).

    Tolerant by design: a probe that cannot run is reported as unknown rather
    than as drift, because "npm is not on PATH" and "the wrong renderer is
    installed" call for different responses.
    """
    if pin.package_manager == "npm":
        # pagedjs-cli 0.4.3 has no --version flag -- it exits 1 with "unknown
        # option" -- so the installed version comes from npm's own view of the
        # global tree, which is also what the pin was handed to.
        npm = find_executable("npm")
        if not npm:
            return None, "npm-unavailable"
        command = [*resolve_launch_argv(npm), "ls", "-g", pin.package_id, "--depth=0"]
        source = "npm ls -g"
    else:
        executable = find_executable(pin.name)
        if not executable:
            return None, "not-installed"
        command = [*resolve_launch_argv(executable), "--version"]
        source = f"{pin.name} --version"

    try:
        completed = run_hidden(command, capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.SubprocessError):
        return None, f"{source}:failed"
    output = (completed.stdout or "") + "\n" + (completed.stderr or "")
    first = next((line.strip() for line in output.splitlines() if line.strip()), "")
    if pin.package_manager == "npm":
        match = re.search(rf"{re.escape(pin.package_id)}@(\S+)", output)
        return (match.group(1) if match else None), source
    return (first or None), source


def evaluate_export_toolchain(
    toolchain: ExportToolchain,
    *,
    resolved_pdf_engine: str | None = None,
    probe: Any = probe_installed_version,
) -> Dict[str, Any]:
    """Compare the declaration against what is installed, for build evidence.

    Returned rather than printed or enforced here, so the build script decides
    what a disagreement costs and the same record lands in
    `build_summary.v1.json` as audit evidence of what actually rendered.
    """
    engines: Dict[str, Any] = {}
    drifted: list[str] = []
    unverified: list[str] = []
    for role, pin in sorted(toolchain.engines.items()):
        observed, source = probe(pin)
        agrees = versions_agree(pin.version, observed or "")
        engines[role] = {
            **pin.to_dict(),
            "declared_version": pin.version,
            "observed_version": observed,
            "observed_from": source,
            "agrees_with_declaration": bool(observed) and agrees,
            "verified": bool(observed),
            "install_hint": pin.install_hint,
        }
        if not observed:
            unverified.append(role)
        elif not agrees:
            drifted.append(role)

    engine_name_matches = (
        None if resolved_pdf_engine is None else resolved_pdf_engine == toolchain.pdf_engine.name
    )
    if engine_name_matches is False:
        drifted.append("pdf-engine-name")
        engines["pdf"]["resolved_engine"] = resolved_pdf_engine

    return {
        "declaration": toolchain.to_dict(),
        "engines": engines,
        "resolved_pdf_engine": resolved_pdf_engine,
        "pdf_engine_matches_declaration": engine_name_matches,
        "drifted": sorted(drifted),
        "unverified": sorted(unverified),
        "ok": not drifted,
    }


def render_toolchain_report(evaluation: Mapping[str, Any]) -> list[str]:
    """Build the log lines describing declared versus installed renderers."""
    lines = []
    for role, entry in sorted((evaluation.get("engines") or {}).items()):
        observed = entry.get("observed_version") or f"unknown ({entry.get('observed_from')})"
        state = (
            "ok"
            if entry.get("agrees_with_declaration")
            else ("unverified" if not entry.get("verified") else "DRIFTED")
        )
        lines.append(
            f"Export toolchain [{role}]: declared {entry['name']} {entry['declared_version']}, "
            f"installed {observed} -> {state}"
        )
    if evaluation.get("pdf_engine_matches_declaration") is False:
        lines.append(
            "Export toolchain: the build resolved "
            f"{evaluation.get('resolved_pdf_engine')!r}, which is not the declared PDF engine. "
            "The published PDF would be rendered by an engine no one pinned."
        )
    for role in evaluation.get("drifted") or ():
        entry = (evaluation.get("engines") or {}).get(role)
        if entry:
            lines.append(
                f"Export toolchain [{role}]: install the pinned version -- "
                f"{entry['install_hint']}"
            )
    return lines


def _main(argv: Sequence[str] | None = None) -> int:
    """Report or verify the declared toolchain from a shell.

    Exists so the pipeline can check the pins with the same code the build uses,
    instead of a lookalike written in PowerShell.
    """
    parser = argparse.ArgumentParser(
        prog="python -m docs_studio_publish.toolchain",
        description="Read and verify the pinned export toolchain declaration.",
    )
    parser.add_argument("--repo-root", default=".", help="Checkout to read the declaration from")
    parser.add_argument(
        "--verify",
        action="store_true",
        help="Probe the installed engines and compare them with the declaration",
    )
    parser.add_argument(
        "--require-pdf-engine",
        action="store_true",
        help="Exit non-zero when the installed PDF engine is not the pinned one",
    )
    parser.add_argument("--json", action="store_true", help="Print the machine-readable record")
    args = parser.parse_args(argv)

    try:
        toolchain = load_export_toolchain(Path(args.repo_root))
    except ExportToolchainError as exc:
        print(json.dumps(exc.to_dict(), indent=2) if args.json else exc.message, file=sys.stderr)
        return 1

    if not args.verify:
        payload = toolchain.to_dict()
        print(json.dumps(payload, indent=2) if args.json else json.dumps(payload))
        return 0

    evaluation = evaluate_export_toolchain(toolchain)
    for line in render_toolchain_report(evaluation):
        print(line)
    if args.json:
        print(json.dumps(evaluation, indent=2))
    if args.require_pdf_engine and "pdf" in evaluation["drifted"]:
        return 2
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(_main())
