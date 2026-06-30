from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def build_evidence(
    *,
    mode: str,
    status: str,
    package: Dict[str, Any] | None = None,
    target: Dict[str, Any] | None = None,
    files: List[Dict[str, Any]] | None = None,
    errors: List[Dict[str, Any]] | None = None,
) -> Dict[str, Any]:
    return {
        "generated_at": utc_now_iso(),
        "mode": mode,
        "status": status,
        "package": package or {},
        "target": target or {},
        "files": files or [],
        "errors": errors or [],
    }


def write_evidence(evidence: Dict[str, Any], output_path: Path) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(evidence, indent=2), encoding="utf-8")
    return output_path
