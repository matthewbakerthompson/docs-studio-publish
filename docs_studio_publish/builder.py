from __future__ import annotations

import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Dict

from docs_studio_publish.process import run_hidden


@dataclass(frozen=True)
class BuildResult:
    ok: bool
    exit_code: int
    stdout: str
    stderr: str

    def to_dict(self) -> Dict[str, object]:
        return {
            "ok": self.ok,
            "exit_code": self.exit_code,
            "stdout": self.stdout,
            "stderr": self.stderr,
        }


def build_publish_package(
    *,
    repo_root: Path,
    config_path: Path,
    timeout: int = 300,
    with_pandoc: bool = True,
    strict_exports: bool = False,
    toolchain_root: Path | None = None,
    governance_root: Path | None = None,
) -> BuildResult:
    """Run the repository build script.

    `with_pandoc` defaults to true so an automated build produces the same
    branded DOCX/PDF/HTML as a local one. Without it the script falls back to
    reportlab and python-docx, which succeeds but emits materially thinner
    documents, and a governance publish should not silently downgrade.

    `strict_exports` turns a downgrade that did happen into exit code 3, and
    defaults to false to match the build script: a local build without a PDF
    engine installed must still produce a package. Without this passthrough the
    pipeline could demand branded exports and a caller going through this
    function could not, so the two disagreed about what a publishable build is.
    """
    if timeout <= 0:
        return BuildResult(
            ok=False,
            exit_code=1,
            stdout="",
            stderr=f"Invalid timeout value: {timeout}. Timeout must be greater than zero.",
        )

    # The build script is the toolchain's; it runs in the governance
    # repository it builds. Both default to `repo_root`, for a checkout that is
    # both at once.
    script = (toolchain_root or repo_root) / "scripts" / "build_single_source_doc_system.py"
    command = [sys.executable, str(script), "--config", str(config_path)]
    if governance_root is not None:
        command += ["--governance-root", str(governance_root)]
    if with_pandoc:
        command.append("--with-pandoc")
    if strict_exports:
        command.append("--strict-exports")
    try:
        proc = run_hidden(
            command,
            cwd=str(governance_root or repo_root),
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as exc:
        stderr = f"Build timed out after {timeout} seconds."
        captured_stderr = _to_text(exc.stderr)
        if captured_stderr:
            stderr = f"{stderr}\n{captured_stderr}"
        return BuildResult(
            ok=False,
            exit_code=124,
            stdout=_to_text(exc.stdout),
            stderr=stderr,
        )
    except OSError as exc:
        return BuildResult(
            ok=False,
            exit_code=1,
            stdout="",
            stderr=f"Failed to launch build process: {exc}",
        )

    return BuildResult(
        ok=proc.returncode == 0,
        exit_code=proc.returncode,
        stdout=proc.stdout or "",
        stderr=proc.stderr or "",
    )


def _to_text(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode(errors="replace")
    return str(value)
