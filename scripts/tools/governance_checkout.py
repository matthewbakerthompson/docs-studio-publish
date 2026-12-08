"""Where the governance repository is, for this toolchain's developer scripts.

`scripts/verify.py` and the diagnostic tools build and inspect governance
content this repository does not hold. They find it the way the toolchain does
-- an explicit path, then ``DOCS_STUDIO_GOVERNANCE_ROOT`` -- and, because they
are developer conveniences rather than the published package, one step further:
a checkout beside this repository named ``architecture-governance-method``.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict, Optional

from docs_studio_publish.governance_repo import (
    ENV_VAR,
    MANIFEST_NAME,
    TOOLCHAIN_ROOT,
    apply_manifest,
    find_governance_root,
    load_manifest,
)

SIBLING_NAME = "architecture-governance-method"


def locate(explicit: Optional[os.PathLike | str] = None) -> Optional[Path]:
    """The governance repository, or None when none can be found."""
    found = find_governance_root(explicit, start=Path.cwd()) if (explicit or os.environ.get(ENV_VAR)) else None
    if found is not None:
        return found
    if (Path.cwd() / MANIFEST_NAME).is_file():
        return Path.cwd().resolve()
    sibling = TOOLCHAIN_ROOT.parent / SIBLING_NAME
    return sibling.resolve() if (sibling / MANIFEST_NAME).is_file() else None


def build_config(root: Path) -> Dict[str, Any]:
    """The governance repository's publish config, with its manifest's paths."""
    manifest = load_manifest(root)
    return apply_manifest(json.loads(manifest.publish_config.read_text(encoding="utf-8")), manifest)


def missing_message() -> str:
    return (
        f"no governance repository: pass --governance-root, set {ENV_VAR}, "
        f"or check it out beside this repository as {SIBLING_NAME}"
    )
