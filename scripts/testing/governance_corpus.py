"""The real governance corpus, for the tests whose claims are about it.

The governance content lives in its own repository (see
docs/decisions/0007-governance-content-lives-in-its-own-repository.md). The
tests that make claims about the content that ships -- the authoring
surface's projection, the write path's verdicts on `APP-01` -- run against
that repository, as they did when the content lived here, and they run
against a private copy of it: a test that writes must never be able to leave
a governance file edited, in this checkout or anyone else's.

The repository is found the way the toolchain finds it: the
``DOCS_STUDIO_GOVERNANCE_ROOT`` environment variable, else a sibling checkout
named ``architecture-governance-method``. With neither, the tests that need it
skip and say why. There is deliberately no bundled stand-in: a fixture that
agreed with the corpus's numbers would be a second copy of them that could
drift, which is the failure the split exists to remove.
"""

from __future__ import annotations

import atexit
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from typing import Optional

TOOLCHAIN_ROOT = Path(__file__).resolve().parents[2]
ENV_VAR = "DOCS_STUDIO_GOVERNANCE_ROOT"
SIBLING = TOOLCHAIN_ROOT.parent / "architecture-governance-method"
_IGNORE = shutil.ignore_patterns(".git", "artifacts", "node_modules", "__pycache__", ".terrane")

_copy: Optional[Path] = None


def source_root() -> Optional[Path]:
    """The governance repository the tests read, or None when there is none."""
    given = os.environ.get(ENV_VAR)
    for candidate in ([Path(given)] if given else []) + [SIBLING]:
        if (candidate / "governance.yaml").is_file():
            return candidate.resolve()
    return None


def corpus_root() -> Optional[Path]:
    """A private copy of the governance repository, made once per test run,
    or None when there is no repository to copy."""
    global _copy
    if _copy is None:
        source = source_root()
        if source is None:
            return None
        scratch = Path(tempfile.mkdtemp(prefix="governance-corpus-"))
        atexit.register(shutil.rmtree, scratch, True)
        _copy = scratch / source.name
        shutil.copytree(source, _copy, ignore=_IGNORE)
    return _copy


def require_corpus() -> None:
    """For `setUpModule`: skip the module when there is no corpus to test."""
    if corpus_root() is None:
        raise unittest.SkipTest(
            f"no governance repository: set {ENV_VAR} to a checkout of it, "
            f"or check it out beside this repository as {SIBLING.name}"
        )


def make_adoptable(root: Path, doc: Path) -> None:
    """Give a copy what the repository as shipped leaves to the organization
    and a record in force needs: the organization's name, and the record's
    review dates. Neither moves the text a sign-off is bound to."""
    manifest = root / "governance.yaml"
    manifest.write_text(manifest.read_text(encoding="utf-8").replace("<YOUR_ORG>", "Example Financial"),
                        encoding="utf-8")
    text = doc.read_text(encoding="utf-8")
    dated = text.replace("\nstatus: ", "\neffective_date: 2027-01-04\nnext_review_date: 2028-01-04\nstatus: ", 1)
    assert dated != text, f"{doc.name} has no status field to put the dates beside"
    doc.write_text(dated, encoding="utf-8")


def missing_root() -> Path:
    """A path that is never a governance repository, so a module whose corpus
    is missing still imports and its setUpModule can skip it."""
    return TOOLCHAIN_ROOT / ".no-governance-repository"
