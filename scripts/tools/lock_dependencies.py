"""Audit what this repository actually depends on, and pin all of it to hashes.

Three jobs, one process, because they answer parts of the same question.

`--audit` reports the truth about dependencies without changing anything: every
third-party module the source tree imports, whether each one is declared in
`pyproject.toml`, what is installed in this interpreter that nothing declares,
and -- the part that matters when an environment has been polluted -- which
distributions the build and verification entry points actually import. A package
can be installed and still be inert. This says which.

`--compile` regenerates the hash-pinned lock files under `requirements/`. Those
files, not `pyproject.toml`, are what CI installs from, so a build cannot
silently acquire a new transitive dependency between one run and the next.

`--advisories` checks every currently pinned version against what the index
knows, which is the OSV corpus `pip-audit` queries, without adding `pip-audit` to
anyone's workflow. `--security-upgrades` then recompiles with only the affected
pins released and re-checks afterwards, so a security bump moves the packages
that have a reason to move and nothing else. That restraint is the point: holding
every other version is what keeps the current PDF baselines reproducible.

    python scripts/tools/lock_dependencies.py --audit
    python scripts/tools/lock_dependencies.py --advisories
    python scripts/tools/lock_dependencies.py --security-upgrades
    python scripts/tools/lock_dependencies.py --compile
    python scripts/tools/lock_dependencies.py --compile -P requests
    python scripts/tools/lock_dependencies.py --compile --upgrade

The mechanism is pip and nothing else. `pip install --dry-run --report` runs
pip's own resolver and writes the resolution as JSON; the hashes are then read
from the package index, every artefact of each resolved version rather than only
the one this machine would have downloaded, so the lock installs on a CI agent
running a different Python than the one that compiled it.

pip-tools and uv both do this job well and both were tried. pip-tools 7.5.1 is
what is installable here and it crashes against this pip
(`InstallRequirement has no attribute use_pep517`), which is the ordinary cost of
a tool that reaches into pip's internals. uv works, but it is a second package
manager to install on every laptop and every agent, and its lock format is
readable only by itself. Neither cost buys anything a resolver already in the box
does not. See docs/decisions/0002-python-dependency-pinning.md.

Without `--upgrade`, versions already pinned in a lock file are held, and on the
first run the versions installed in this interpreter are held instead. That is
deliberate: regenerating a lock file for an unrelated reason must not quietly
move the `reportlab` that produced the PDFs currently on disk.

Bumping anything here changes only how the build is assembled. It is not a
governed change: the publication fingerprint covers
`docs/single_source/export_templates/export_toolchain.v1.json`, and neither
`pyproject.toml` nor anything under `requirements/` is on that list.
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from importlib import metadata
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Sequence, Set, Tuple

REPO_ROOT = Path(__file__).resolve().parents[2]

for _extra in (str(REPO_ROOT), str(REPO_ROOT / "scripts"), str(REPO_ROOT / "scripts/tools")):
    if _extra not in sys.path:
        sys.path.insert(0, _extra)

from docs_studio_publish.process import run_hidden  # noqa: E402

REQUIREMENTS_DIR = REPO_ROOT / "requirements"
PYPROJECT = REPO_ROOT / "pyproject.toml"

INDEX_JSON_URL = "https://pypi.org/pypi/{name}/{version}/json"
INDEX_TIMEOUT_SECONDS = 30

# Source roots scanned for imports. Everything the repository executes is here.
SOURCE_ROOTS: Tuple[str, ...] = ("docs_studio_publish", "scripts")

# Modules imported from a `scripts/` directory that is put on sys.path at
# runtime. First-party despite not living in an installed package.
LOCAL_MODULES: frozenset[str] = frozenset(
    {
        "docs_studio_publish",
        "build_single_source_doc_system",
        "template_engine",
        "extract_mermaid",
        "render_mermaid",
        "check_pdf_quality",
        "verify",
        "diagnose_console_windows",
        "lock_dependencies",
    }
)

# pip, setuptools and wheel are pinned once, in build.txt, and installed before
# anything else. Repeating them in the other lock files would create two pins of
# one package that a careless regeneration could leave disagreeing.
INSTALLER_PACKAGES: frozenset[str] = frozenset({"pip", "setuptools", "wheel"})


@dataclass
class LockTarget:
    """One lock file: what is resolved into it, and who installs from it."""

    name: str
    output: Path
    specs: Tuple[str, ...]
    consumers: str
    owns_installer: bool = False
    seed_extras: Tuple[str, ...] = ()


def build_input_specs() -> Tuple[str, ...]:
    path = REQUIREMENTS_DIR / "build.in"
    if not path.is_file():
        return ()
    return tuple(
        line.strip()
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    )


def lock_targets() -> Tuple[LockTarget, ...]:
    return (
        LockTarget(
            name="build",
            output=REQUIREMENTS_DIR / "build.txt",
            specs=build_input_specs(),
            consumers="installed first in every stage, so `pip install -e .` fetches nothing",
            owns_installer=True,
        ),
        LockTarget(
            name="runtime",
            output=REQUIREMENTS_DIR / "runtime.txt",
            specs=(".[certificate-auth]",),
            consumers="the GovernanceApproval and Publish stages -- least privilege, no document build",
            seed_extras=("certificate-auth",),
        ),
        LockTarget(
            name="dev",
            output=REQUIREMENTS_DIR / "dev.txt",
            specs=(".[certificate-auth,build-docs,dev]",),
            consumers="the Validate stage and every developer machine",
            seed_extras=("certificate-auth", "build-docs", "dev"),
        ),
    )


# --------------------------------------------------------------------------
# Reading what is declared
# --------------------------------------------------------------------------


def canonical(name: str) -> str:
    """PEP 503 normalisation, so `PyYAML` and `pyyaml` are one package."""
    return re.sub(r"[-_.]+", "-", name).lower()


def requirement_name(spec: str) -> str:
    match = re.match(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)", spec)
    return canonical(match.group(1)) if match else ""


def declared_requirements() -> Tuple[List[str], Dict[str, List[str]]]:
    import tomllib

    project = tomllib.loads(PYPROJECT.read_text(encoding="utf-8")).get("project", {})
    core = list(project.get("dependencies", []))
    extras = {k: list(v) for k, v in (project.get("optional-dependencies") or {}).items()}
    return core, extras


# --------------------------------------------------------------------------
# Reading what is installed
# --------------------------------------------------------------------------


def installed_distributions() -> Dict[str, str]:
    found: Dict[str, str] = {}
    for dist in metadata.distributions():
        name = dist.metadata.get("Name")
        if name:
            found[canonical(name)] = dist.version or "?"
    return found


def requires_of(name: str) -> List[str]:
    try:
        return list(metadata.requires(name) or [])
    except metadata.PackageNotFoundError:
        return []


def _marker_holds(spec: str, extras: Iterable[str]) -> bool:
    """Whether a `Requires-Dist` applies here, tolerating a missing `packaging`."""
    if ";" not in spec:
        return True
    try:
        from packaging.requirements import Requirement
    except ImportError:
        # Without a marker evaluator the safe direction is to include: an
        # over-broad reachable set understates pollution rather than inventing it.
        return True
    try:
        requirement = Requirement(spec)
    except Exception:  # noqa: BLE001 - a malformed Requires-Dist is not fatal here
        return True
    if requirement.marker is None:
        return True
    return any(requirement.marker.evaluate({"extra": extra}) for extra in ("", *extras))


def reachable_closure(roots: Iterable[str], root_extras: Dict[str, Set[str]]) -> Set[str]:
    """Every distribution reachable from `roots` through Requires-Dist."""
    seen: Set[str] = set()
    queue: List[str] = [canonical(r) for r in roots]
    while queue:
        current = queue.pop()
        if current in seen:
            continue
        seen.add(current)
        for spec in requires_of(current):
            if not _marker_holds(spec, root_extras.get(current, set())):
                continue
            child = requirement_name(spec)
            if child and child not in seen:
                queue.append(child)
    return seen


# --------------------------------------------------------------------------
# Reading what is imported
# --------------------------------------------------------------------------


def python_files() -> List[Path]:
    files: List[Path] = []
    for root in SOURCE_ROOTS:
        base = REPO_ROOT / root
        if base.is_dir():
            files.extend(sorted(p for p in base.rglob("*.py") if "__pycache__" not in p.parts))
    return files


def top_level_imports(path: Path) -> Set[str]:
    """Top-level module names imported by one file, including inside functions."""
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    except (OSError, SyntaxError):
        return set()
    names: Set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                names.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            names.add(node.module.split(".")[0])
    return names


def module_to_distribution() -> Dict[str, str]:
    mapping: Dict[str, str] = {}
    for module, dists in metadata.packages_distributions().items():
        if dists:
            mapping[module] = canonical(dists[0])
    return mapping


def third_party_imports() -> Dict[str, List[str]]:
    """Third-party top-level module -> the files that import it."""
    stdlib = set(sys.stdlib_module_names)
    found: Dict[str, List[str]] = {}
    for path in python_files():
        for module in top_level_imports(path):
            if module in stdlib or module in LOCAL_MODULES or module.startswith("_"):
                continue
            found.setdefault(module, []).append(
                str(path.relative_to(REPO_ROOT)).replace("\\", "/")
            )
    return {k: sorted(v) for k, v in sorted(found.items())}


# The entry points whose import graph decides whether a package can influence
# what this repository produces. Importing them is the evidence: a distribution
# absent from sys.modules afterwards did not participate in any output.
IMPORT_PROBES: Tuple[Tuple[str, str], ...] = (
    ("the document build", "build_single_source_doc_system"),
    ("the publish CLI", "docs_studio_publish.cli"),
    ("the approval CLI", "docs_studio_publish.approval_cli"),
    ("the diagram renderer", "render_mermaid"),
    ("the PDF content check", "check_pdf_quality"),
)


def participating_distributions() -> Tuple[Set[str], List[str]]:
    """Import every entry point and report which distributions that pulled in."""
    problems: List[str] = []
    before = set(sys.modules)
    for label, module in IMPORT_PROBES:
        try:
            __import__(module)
        except Exception as exc:  # noqa: BLE001 - a probe that cannot import is reported
            problems.append(
                f"{label} ({module}) could not be imported: {type(exc).__name__}: {exc}"
            )
    mapping = module_to_distribution()
    stdlib = set(sys.stdlib_module_names)
    distributions: Set[str] = set()
    for module in set(sys.modules) - before:
        top = module.split(".")[0]
        if top in stdlib or top in LOCAL_MODULES:
            continue
        if top in mapping:
            distributions.add(mapping[top])
    return distributions, problems


# Packages the audit is asked about by name, because an earlier agent installed
# them while investigating WeasyPrint and left them behind. Reported whether or
# not they are present, so "absent" is an answer rather than a silence.
WATCHED: Tuple[str, ...] = ("weasyprint", "fonttools", "tinycss2", "pillow", "pypdf")


# --------------------------------------------------------------------------
# The audit report
# --------------------------------------------------------------------------


@dataclass
class Audit:
    lines: List[str] = field(default_factory=list)
    problems: List[str] = field(default_factory=list)

    def say(self, text: str = "") -> None:
        self.lines.append(text)

    def heading(self, text: str) -> None:
        self.say()
        self.say(text)
        self.say("-" * len(text))


def run_audit(*, full: bool = False) -> Audit:
    audit = Audit()
    core, extras = declared_requirements()
    installed = installed_distributions()
    all_declared = {requirement_name(spec) for spec in core}
    for specs in extras.values():
        all_declared |= {requirement_name(spec) for spec in specs}

    audit.say(f"interpreter   {sys.version.split()[0]} on {sys.platform}")
    audit.say(f"executable    {sys.executable}")
    audit.say(f"distributions {len(installed)} importable from this interpreter")

    audit.heading("Declared in pyproject.toml")
    for spec in core:
        name = requirement_name(spec)
        audit.say(f"  core            {spec:<26} installed {installed.get(name, 'MISSING')}")
    for group, specs in sorted(extras.items()):
        for spec in specs:
            name = requirement_name(spec)
            audit.say(
                f"  [{group}]".ljust(18) + f"{spec:<26} installed {installed.get(name, 'MISSING')}"
            )

    audit.heading("Third-party modules imported by the source tree")
    mapping = module_to_distribution()
    for module, files in third_party_imports().items():
        dist = mapping.get(module, "?")
        if dist == "?":
            state = "NOT INSTALLED"
        elif dist in all_declared:
            state = "declared"
        else:
            state = "UNDECLARED"
        audit.say(f"  {module:<14} -> {dist:<16} {state:<14} {files[0]}")
        for extra_file in files[1:]:
            audit.say(f"  {'':<14}    {'':<16} {'':<14} {extra_file}")
        if state != "declared":
            audit.problems.append(
                f"{module} is imported by {files[0]} but pyproject declares no {dist}"
            )

    participating, probe_problems = participating_distributions()
    audit.problems.extend(probe_problems)

    audit.heading("Distributions the build and verification entry points import")
    audit.say("  Evidence, not inference: every entry point was imported and this is")
    audit.say("  what appeared in sys.modules.")
    audit.say()
    for name in sorted(participating):
        audit.say(f"  {name:<22} {installed.get(name, '?')}")

    audit.heading("Packages asked about by name")
    audit.say("  `imported` is what the probe above observed. `named in source` is the")
    audit.say("  static scan, which also sees imports inside a function body that the")
    audit.say("  probe never executes -- so the two disagreeing is information, not a bug.")
    audit.say()
    imported_modules = {module for module in third_party_imports()}
    for name in WATCHED:
        version = installed.get(name)
        if not version:
            audit.say(f"  {name:<12} not installed")
            continue
        named = any(mapping.get(module) == name for module in imported_modules)
        requiring = sorted(
            other
            for other in installed
            if name in {requirement_name(spec) for spec in requires_of(other)}
        )
        via = ", ".join(requiring) if requiring else "nothing installed"
        audit.say(
            f"  {name:<12} {version:<10} "
            f"imported={'yes' if name in participating else 'no ':<4} "
            f"named in source={'yes' if named else 'no ':<4} "
            f"required by {via}"
        )

    root_extras = {canonical("docs-studio-publish"): set(extras)}
    reachable = reachable_closure(all_declared, root_extras)
    orphans = sorted(set(installed) - reachable - {canonical("docs-studio-publish")})
    audit.heading("Installed but not reachable from anything this project declares")
    audit.say(f"  {len(orphans)} distribution(s).")
    if len(orphans) > 40 and not full:
        audit.say("  This interpreter is shared with unrelated projects, which is itself the")
        audit.say("  finding. Re-run with --full to list them.")
    else:
        for name in orphans:
            audit.say(f"  {name:<26} {installed[name]}")

    return audit


# --------------------------------------------------------------------------
# Resolving and hashing
# --------------------------------------------------------------------------


def existing_pins(path: Path) -> Dict[str, str]:
    if not path.is_file():
        return {}
    pins: Dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith(("#", "--hash")):
            continue
        match = re.match(r"^([A-Za-z0-9][A-Za-z0-9._-]*)==([^\s\\;]+)", stripped)
        if match:
            pins[canonical(match.group(1))] = match.group(2)
    return pins


def held_versions(target: LockTarget, release: Iterable[str] = ()) -> Dict[str, str]:
    """Versions to hold across a regeneration: the lock's own, then this environment's.

    The lock file wins where it has an opinion. Where it does not -- the first
    time it is generated -- the installed version wins, so the first lock
    describes the environment whose output was reviewed rather than whatever the
    index published this morning.

    The installer is exempt from that second rule. Which pip built the wheel has
    no bearing on what the documents look like, and holding whatever pip happens
    to be on this laptop would defeat the point of bounding it in build.in.

    `release` names packages to stop holding, so the resolver may move them. That
    is how a security bump happens: everything else stays exactly where it is, so
    the diff names the package that moved and the reason it moved.
    """
    released = {canonical(name) for name in release}
    if target.owns_installer:
        return {k: v for k, v in existing_pins(target.output).items() if k not in released}

    installed = installed_distributions()
    core, extras = declared_requirements()
    wanted = {requirement_name(spec) for spec in core}
    for group in target.seed_extras:
        wanted |= {requirement_name(spec) for spec in extras.get(group, [])}

    root_extras = {canonical("docs-studio-publish"): set(extras)}
    closure = reachable_closure(wanted, root_extras)
    held = {name: installed[name] for name in sorted(closure) if name in installed}
    held.update(existing_pins(target.output))
    return {name: version for name, version in held.items() if name not in released}


def resolve(
    target: LockTarget, *, upgrade: bool, release: Iterable[str] = ()
) -> Tuple[Dict[str, str], str]:
    """Run pip's resolver without installing, and read the resolution back."""
    with tempfile.TemporaryDirectory(prefix="docs-studio-lock-") as tmp:
        report_path = Path(tmp) / "report.json"
        command = [
            sys.executable,
            "-m",
            "pip",
            "install",
            "--dry-run",
            "--ignore-installed",
            "--quiet",
            "--disable-pip-version-check",
            "--report",
            str(report_path),
        ]
        if not upgrade:
            held = held_versions(target, release=release)
            if held:
                constraint_path = Path(tmp) / "held.txt"
                constraint_path.write_text(
                    "\n".join(f"{name}=={version}" for name, version in sorted(held.items())) + "\n",
                    encoding="utf-8",
                )
                command += ["-c", str(constraint_path)]
        command += list(target.specs)

        completed = run_hidden(
            command, cwd=str(REPO_ROOT), capture_output=True, text=True, timeout=900
        )
        if completed.returncode != 0 or not report_path.is_file():
            output = ((completed.stdout or "") + (completed.stderr or "")).strip()
            return {}, output or f"pip exited {completed.returncode}"

        report = json.loads(report_path.read_text(encoding="utf-8"))

    resolved: Dict[str, str] = {}
    for entry in report.get("install", []):
        url = (entry.get("download_info") or {}).get("url", "")
        if not url.startswith(("http://", "https://")):
            # The project itself, installed from the working tree. It is not a
            # dependency of itself and has no index artefact to hash.
            continue
        info = entry.get("metadata") or {}
        name = canonical(str(info.get("name", "")))
        version = str(info.get("version", ""))
        if not name or not version:
            continue
        if not target.owns_installer and name in INSTALLER_PACKAGES:
            continue
        resolved[name] = version
    return resolved, ""


_RELEASE_CACHE: Dict[Tuple[str, str], Tuple[Dict[str, Any], str]] = {}


def release_metadata(name: str, version: str) -> Tuple[Dict[str, Any], str]:
    """The index's record for one release: artefacts and known advisories.

    Fetched once per release and cached, because the hashes and the advisory scan
    both want it and three lock files overlap heavily.
    """
    key = (name, version)
    if key in _RELEASE_CACHE:
        return _RELEASE_CACHE[key]
    url = INDEX_JSON_URL.format(name=urllib.parse.quote(name), version=urllib.parse.quote(version))
    try:
        with urllib.request.urlopen(url, timeout=INDEX_TIMEOUT_SECONDS) as response:
            payload = json.loads(response.read().decode("utf-8"))
        result: Tuple[Dict[str, Any], str] = (payload, "")
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError) as exc:
        result = ({}, f"{name}=={version}: could not read the index record ({exc})")
    _RELEASE_CACHE[key] = result
    return result


def artefact_hashes(name: str, version: str) -> Tuple[List[str], str]:
    """Every sha256 the index publishes for this release.

    All of them, not only the artefact this machine would download. A lock
    compiled on Windows and Python 3.12 has to install on an agent running a
    different Python, where pip selects a different wheel of the same version.
    """
    payload, problem = release_metadata(name, version)
    if problem:
        return [], problem
    digests = sorted(
        {
            artefact["digests"]["sha256"]
            for artefact in payload.get("urls", [])
            if not artefact.get("yanked") and artefact.get("digests", {}).get("sha256")
        }
    )
    if not digests:
        return [], f"{name}=={version}: the index publishes no unyanked artefact"
    return digests, ""


# --------------------------------------------------------------------------
# Advisories
# --------------------------------------------------------------------------


def locked_pins() -> Dict[str, str]:
    """Every version currently pinned across the lock files, merged.

    The three files overlap, and where they do they agree by construction, so one
    flat mapping is enough to scan.
    """
    pins: Dict[str, str] = {}
    for target in lock_targets():
        pins.update(existing_pins(target.output))
    return pins


def advisories_for(name: str, version: str) -> Tuple[List[Dict[str, Any]], str]:
    """Known advisories against one pinned release.

    Read from the index record, which carries what OSV knows. That is the same
    corpus `pip-audit` queries, without asking anyone to install `pip-audit`.
    Withdrawn advisories are dropped: an advisory somebody retracted is not a
    reason to move a version that is otherwise reproducing today's output.
    """
    payload, problem = release_metadata(name, version)
    if problem:
        return [], problem
    return [
        item
        for item in payload.get("vulnerabilities", [])
        if not item.get("withdrawn")
    ], ""


def describe_advisory(item: Mapping[str, Any]) -> str:
    identifier = str(item.get("id", "?"))
    cves = [alias for alias in item.get("aliases", []) if str(alias).startswith("CVE-")]
    fixed = ", ".join(str(v) for v in item.get("fixed_in", [])) or "no fixed version published"
    label = f"{identifier}" + (f" ({', '.join(cves)})" if cves else "")
    return f"{label}: fixed in {fixed}"


def scan_advisories(pins: Mapping[str, str]) -> Tuple[List[str], Dict[str, List[Dict[str, Any]]], List[str]]:
    """Report lines, the affected pins, and anything that could not be checked."""
    lines: List[str] = []
    affected: Dict[str, List[Dict[str, Any]]] = {}
    problems: List[str] = []
    for name in sorted(pins):
        version = pins[name]
        items, problem = advisories_for(name, version)
        if problem:
            problems.append(problem)
            continue
        if not items:
            continue
        affected[name] = items
        for item in items:
            lines.append(f"  {name}=={version}  {describe_advisory(item)}")
    if not affected:
        lines.append(f"  none against the {len(pins)} pinned version(s)")
    return lines, affected, problems


LOCK_HEADER = """\
# {name}: {consumers}
#
# Generated. Do not edit by hand:
#     python scripts/tools/lock_dependencies.py --compile
#
# Every version is exact and every artefact is hash-checked, so
#     pip install --require-hashes -r {relative}
# can only ever install these bytes. A new transitive dependency cannot appear on
# its own; it has to show up here first, in a diff someone reads.
#
# Ranges live in pyproject.toml and say what the code is compatible with. This
# file says what a reproducible build installs. Changing it is a build change,
# not a governed one -- the publication fingerprint covers the export toolchain
# declaration and nothing here.
#
# Resolved by pip {resolver} on Python {python}/{platform} against
# {source}. Hashes cover every artefact the index publishes for each version, so
# a different interpreter selecting a different wheel still verifies.
{extra}
"""


def write_lock(target: LockTarget, resolved: Dict[str, str], resolver: str) -> List[str]:
    problems: List[str] = []
    body: List[str] = []
    for name in sorted(resolved):
        version = resolved[name]
        digests, problem = artefact_hashes(name, version)
        if problem:
            problems.append(problem)
            continue
        pin = f"{name}=={version}"
        continuation = " \\\n".join(f"    --hash=sha256:{digest}" for digest in digests)
        body.append(f"{pin} \\\n{continuation}")

    extra = ""
    if target.owns_installer:
        extra = (
            "#\n"
            "# Installed with --require-hashes before anything else, then\n"
            "# `pip install --no-build-isolation -e .` uses this setuptools instead of\n"
            "# downloading an unpinned one to build the project in an isolated\n"
            "# environment. That download was the last unhashed fetch in the install.\n"
        )
    header = LOCK_HEADER.format(
        name=target.name,
        consumers=target.consumers,
        relative=str(target.output.relative_to(REPO_ROOT)).replace("\\", "/"),
        resolver=resolver,
        python=".".join(str(part) for part in sys.version_info[:2]),
        platform=sys.platform,
        source=", ".join(target.specs) or "(no inputs)",
        extra=extra,
    )
    target.output.parent.mkdir(parents=True, exist_ok=True)
    target.output.write_text(header + "\n" + "\n".join(body) + "\n", encoding="utf-8")
    return problems


def pip_version() -> str:
    try:
        return metadata.version("pip")
    except metadata.PackageNotFoundError:
        return "?"


def run_compile(
    *, upgrade: bool, release: Iterable[str] = ()
) -> Tuple[List[str], List[str], Dict[str, Tuple[str, str]]]:
    """Recompile every lock file, reporting what moved as well as what is pinned."""
    lines: List[str] = []
    problems: List[str] = []
    moved: Dict[str, Tuple[str, str]] = {}
    before = locked_pins()
    resolver = pip_version()
    for target in lock_targets():
        if not target.specs:
            problems.append(f"{target.name}: no inputs to resolve")
            continue
        resolved, failure = resolve(target, upgrade=upgrade, release=release)
        if failure:
            problems.append(f"{target.name}: pip could not resolve\n{failure}")
            continue
        problems.extend(write_lock(target, resolved, resolver))
        lines.append(f"{target.name}: {len(resolved)} pinned package(s) -> {target.output.name}")
        lines.append("  " + ", ".join(f"{n}=={v}" for n, v in sorted(resolved.items())))
        for name, version in resolved.items():
            if name in before and before[name] != version:
                moved[name] = (before[name], version)
            elif name not in before:
                moved[name] = ("(new)", version)
    for name in sorted(set(before) - set(locked_pins())):
        moved[name] = (before[name], "(removed)")
    return lines, problems, moved


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python scripts/tools/lock_dependencies.py",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--audit", action="store_true", help="Report the true dependency set")
    parser.add_argument("--compile", action="store_true", help="Regenerate the hash-pinned locks")
    parser.add_argument(
        "--advisories", action="store_true", help="Check every pinned version for known advisories"
    )
    parser.add_argument(
        "--security-upgrades",
        action="store_true",
        help="Compile, releasing only the pins with a known advisory. Everything else holds.",
    )
    parser.add_argument(
        "--upgrade", action="store_true", help="Let the resolver move versions that are already held"
    )
    parser.add_argument(
        "-P",
        "--upgrade-package",
        action="append",
        default=[],
        metavar="NAME",
        help="Release one pin so the resolver may move it; repeatable",
    )
    parser.add_argument("--full", action="store_true", help="List every unrelated distribution")
    parser.add_argument("--json", type=Path, default=None, help="Write the audit record here")
    args = parser.parse_args(argv)

    if args.security_upgrades:
        args.compile = True
        args.advisories = True
    if not any((args.audit, args.compile, args.advisories)):
        args.audit = True

    problems: List[str] = []
    audit: Audit | None = None
    release: List[str] = list(args.upgrade_package)

    if args.audit:
        audit = run_audit(full=args.full)
        print("\n".join(audit.lines))
        problems.extend(audit.problems)

    if args.advisories:
        print("\nadvisories against the currently pinned versions")
        print("-" * 47)
        lines, affected, scan_problems = scan_advisories(locked_pins())
        print("\n".join(lines))
        problems.extend(scan_problems)
        if args.security_upgrades and affected:
            release.extend(affected)
            print()
            print(f"  releasing {len(affected)} pin(s) so the resolver may move them:")
            print(f"    {', '.join(sorted(affected))}")
            print("  every other version is held, so the diff names what moved and why.")
        elif affected and not args.security_upgrades:
            problems.append(
                f"{len(affected)} pinned package(s) have advisories: {', '.join(sorted(affected))}. "
                "Re-run with --security-upgrades to move them and nothing else."
            )

    if args.compile:
        print("\ncompiling lock files")
        print("-" * 20)
        lines, compile_problems, moved = run_compile(upgrade=args.upgrade, release=release)
        print("\n".join(f"  {line}" for line in lines))
        problems.extend(compile_problems)
        print()
        if moved:
            print(f"  {len(moved)} version(s) changed:")
            for name in sorted(moved):
                was, now = moved[name]
                print(f"    {name:<22} {was} -> {now}")
        else:
            print("  no version changed")

    if args.compile and args.advisories:
        print("\nadvisories remaining after the recompile")
        print("-" * 40)
        _RELEASE_CACHE.clear()
        lines, remaining, rescan_problems = scan_advisories(locked_pins())
        print("\n".join(lines))
        problems.extend(rescan_problems)
        if remaining:
            problems.append(
                "advisories remain after upgrading: "
                + ", ".join(f"{n}=={locked_pins()[n]}" for n in sorted(remaining))
            )

    print()
    if problems:
        print(f"{len(problems)} problem(s):")
        for problem in problems:
            print(f"  - {problem}")
    else:
        print("no problems found")

    if args.json and audit is not None:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(
            json.dumps({"report": audit.lines, "problems": problems}, indent=2),
            encoding="utf-8",
        )

    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
