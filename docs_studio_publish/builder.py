from __future__ import annotations

import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Dict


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


def build_publish_package(*, repo_root: Path, config_path: Path, timeout: int = 300) -> BuildResult:
    if timeout <= 0:
        return BuildResult(
            ok=False,
            exit_code=1,
            stdout="",
            stderr=f"Invalid timeout value: {timeout}. Timeout must be greater than zero.",
        )

    script = repo_root / "scripts" / "build_single_source_doc_system.py"
    try:
        proc = subprocess.run(
            [sys.executable, str(script), "--config", str(config_path)],
            cwd=str(repo_root),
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
