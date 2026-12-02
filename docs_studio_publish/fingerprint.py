"""Publication fingerprints for output-driven approval gating.

Governance approval has to bind to what actually gets published, not to which
files a pull request happened to touch. Path-based detection misses whole
classes of change: a build-script fix, an edit to a shared chunk, or a new
export template can rewrite the text of every standard while leaving every
governed content path untouched.

The built package hash cannot serve this purpose. DOCX, PDF, and HTML exports
embed build timestamps, so two builds of byte-identical content produce
different bundle hashes. A fingerprint therefore has to be derived from
normalized content rather than from rendered bytes.

Three values are tracked separately, because they answer different questions:

* `content_sha256` covers the canonical model, which is what every publish
  target reads. If it moves, the published requirements themselves moved.
* `render_sha256` covers the text actually written into the package. If it
  moves while content does not, the document assembly logic changed: a section
  dropped, a table reordered, a label reworded.
* `presentation_sha256` covers authored render inputs such as the DOCX
  reference and export CSS. If it moves, approved text is unchanged but the
  document a reader receives looks different.

Known limit: DOCX and PDF are excluded from `render_sha256` because their bytes
are not reproducible. They are generated from the same markdown that is
covered, so a content change still surfaces; a change to pandoc invocation
flags alone would not.

Excluding those bytes is necessary but not sufficient. Anything *derived* from
them has to stay out of the covered text as well, or the instability arrives by
another route and the gate stops meaning anything. Measured over five builds of
identical content: Chromium writes the same PDF at 469349-469355 bytes and
pandoc writes the same DOCX at 46696-46697. The package's README.html used to
print each file's size rounded to 0.1 KB, which put a function of those bytes
inside the digest -- one of the five builds crossed a rounding boundary and
reported a render change that did not exist. Rounding coarser would not fix it;
every quantization has boundaries, and a gate that fires at random occasionally
is harder to trust than one that fires always. Sizes now live only in
`sharepoint_manifest.v1.json`, which is excluded. Guarded by
scripts/testing/approval/test_render_reproducibility.py.

The renderer's own version is the other input that changes a document without
changing a word of it. `export.css` and `export_template.html` now drive the PDF
as well as the HTML export, so a branding edit reaches `presentation_sha256`
already; the pinned pagedjs-cli version selects the Chromium build behind every
page break, and pandoc's version decides the DOCX. Both are declared in
`docs/single_source/export_templates/export_toolchain.v1.json`, which is on the
covered list below, so a bump requires approval like any other authored render
input. The pipeline reads its pins from that file instead of holding its own
copy, which is what stops the two from drifting.

Covering the pipeline definition itself would have closed the same gap and was
rejected: it would demand governance approval for every timeout, retry count
and artifact rename in the file, and a gate that fires for changes no reader
can see is a gate reviewers learn to wave through. Both halves of that -- a
version bump moving the digest, an unrelated pipeline edit leaving it alone --
are guarded by scripts/testing/approval/test_export_toolchain_pin.py.

The diagram renderer joined that list, and the rendered diagrams did not.
Published documents now carry rendered mermaid diagrams rather than fenced
diagram source, which makes mermaid-cli and the browser puppeteer downloads
renderers of published content exactly as pagedjs-cli is -- so ADR 0006
governs them, and `package.json` and `package-lock.json` are covered below.
They are covered instead of a new role in the toolchain declaration because
npm has to read the version out of `package.json` to install it, and a version
named in two files is a version that can disagree with itself; the lockfile
comes too, since it is what pins the browser build behind every diagram.

The rendered bytes stay out. Measured over three runs of
scripts/tools/probe_diagram_determinism.py: rendered SVG is byte-identical
across processes (25/25) but changes entirely when a font changes (0/25
survive), and rendered PNG is not byte-identical even twice in one browser
(19/25 to 23/25, a different subset each run). So diagram bytes would move
this digest on a CI agent whose fonts differ, or at random, for content no
author touched. `render_fingerprint` therefore replaces each embedded diagram
with the digest of its *source*, which an author does control. Guarded by
scripts/testing/approval/test_render_reproducibility.py.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Mapping, Sequence, Tuple

from .diagrams import neutralize_rendered_diagrams
from .toolchain import EXPORT_TOOLCHAIN_PATH

# The only field that differs between two builds of identical content;
# everything else in the model is derived deterministically. Guarded by
# PublicationFingerprintTest.test_fingerprint_ignores_generated_at.
VOLATILE_MODEL_FIELDS: Tuple[str, ...] = ("generated_at",)

# Authored inputs that change how approved content renders without changing the
# model. Binary files are included by content hash, so `reference.docx` counts,
# and so does the export toolchain declaration: the engine versions pinned there
# are what actually paginate and style the published documents.
DEFAULT_PRESENTATION_PATHS: Tuple[str, ...] = (
    "docs/single_source/export_templates/export.css",
    "docs/single_source/export_templates/export_template.html",
    EXPORT_TOOLCHAIN_PATH,
    "docs/single_source/export_templates/reference.docx",
    # The diagram renderer, which draws every figure in every published pattern
    # document. Its version cannot also live in the toolchain declaration: npm
    # reads it from here to install it, and one version named in two files is
    # one version too many. The lockfile is covered as well because it is what
    # decides the Chrome for Testing build that does the drawing, and because
    # this tree exists only to render diagrams -- there is no operational noise
    # in it to generate the false approvals the declaration's scope rules avoid.
    "package.json",
    "package-lock.json",
)

# Text outputs whose bytes are reproducible once the build timestamp is
# neutralized. DOCX and PDF are deliberately absent.
DEFAULT_RENDER_SUFFIXES: Tuple[str, ...] = (".md", ".html", ".json", ".csv")

# The manifest records per-file hashes and sizes of the non-reproducible
# binaries, and the evidence files carry their own timestamps, so both are
# excluded. README.html is deliberately not on this list: it is a published
# artifact readers land on, and it is generated by the build script rather than
# from a governed content path, so excluding it would let a branding or layout
# change to it publish with no approval -- the exact gap this gate closes.
EXCLUDED_RENDER_NAMES: Tuple[str, ...] = ("sharepoint_manifest.v1.json",)
EXCLUDED_RENDER_DIRS: Tuple[str, ...] = ("publish_evidence",)

GENERATED_AT_PLACEHOLDER = "<GENERATED_AT>"

FINGERPRINT_VERSION = "1"


def _sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical_content_bytes(model: Mapping[str, Any]) -> bytes:
    """Serialize a model for hashing, dropping fields that vary per build.

    Keys are sorted and separators are tight so that formatting choices in the
    writer can never change the fingerprint.
    """
    stripped = {key: value for key, value in model.items() if key not in VOLATILE_MODEL_FIELDS}
    return json.dumps(
        stripped,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")


def content_fingerprint(model: Mapping[str, Any]) -> str:
    """Hash the published governance content."""
    return _sha256_hex(canonical_content_bytes(model))


def presentation_fingerprint(
    repo_root: Path,
    paths: Sequence[str] = DEFAULT_PRESENTATION_PATHS,
    *,
    governance_root: Path | None = None,
    governance_paths: Sequence[str] = (),
) -> Tuple[str, Tuple[str, ...]]:
    """Hash the authored render inputs, returning the digest and what was found.

    A missing file is represented by its absence from the hashed list rather
    than by a placeholder, so deleting a template changes the fingerprint.

    That also makes the baseline fingerprint safe to compute against an older
    target branch. A branch that predates one of these paths -- the export
    toolchain declaration, most recently -- is fingerprinted from the inputs it
    does have instead of raising, and the missing entry makes the digest differ
    from head, so the pull request that introduces the file requires approval.
    Failing here instead would lose the baseline entirely, which also requires
    approval but reports it as "no comparison could be made" rather than naming
    the presentation change.
    """
    entries = []
    found = []
    for relative_path in sorted(paths):
        candidate = repo_root / relative_path
        if not candidate.is_file():
            continue
        entries.append(f"{relative_path}:{_sha256_hex(candidate.read_bytes())}")
        found.append(relative_path)
    # The governance repository's own render inputs -- its branded templates --
    # labelled apart from the toolchain's so the two can never be confused, and
    # hashed only when a governance root is given, so a fingerprint computed
    # the old way is byte-for-byte what it was.
    if governance_root is not None:
        for relative_path in sorted(governance_paths):
            candidate = governance_root / relative_path
            if not candidate.is_file():
                continue
            label = f"governance:{relative_path}"
            entries.append(f"{label}:{_sha256_hex(candidate.read_bytes())}")
            found.append(label)
    return _sha256_hex("\n".join(entries).encode("utf-8")), tuple(found)


def _is_render_candidate(path: Path, root: Path, suffixes: Sequence[str]) -> bool:
    if path.suffix.lower() not in suffixes:
        return False
    if path.name in EXCLUDED_RENDER_NAMES:
        return False
    relative_parts = path.relative_to(root).parts[:-1]
    return not any(part in EXCLUDED_RENDER_DIRS for part in relative_parts)


def render_fingerprint(
    package_dir: Path,
    *,
    generated_at: str = "",
    suffixes: Sequence[str] = DEFAULT_RENDER_SUFFIXES,
) -> Tuple[str, int]:
    """Hash the reproducible text of a built package.

    The build interpolates its `generated_at` timestamp into rendered output, so
    that exact string is replaced with a placeholder before hashing. This is a
    targeted substitution rather than a pattern scrub: only the one value known
    to vary is neutralized, so a genuine date change in authored content is
    still detected.

    An embedded diagram is neutralized the same way and for the same reason, but
    it collapses to the digest of the diagram source rather than to a constant,
    so the covered text still changes when the diagram does. See the module
    docstring for the measurements that make this necessary.
    """
    if not package_dir.is_dir():
        return _sha256_hex(b""), 0

    entries = []
    for candidate in sorted(package_dir.rglob("*")):
        if not candidate.is_file() or not _is_render_candidate(candidate, package_dir, suffixes):
            continue
        text = candidate.read_text(encoding="utf-8", errors="replace")
        if generated_at:
            text = text.replace(generated_at, GENERATED_AT_PLACEHOLDER)
        text, _ = neutralize_rendered_diagrams(text)
        relative_name = candidate.relative_to(package_dir).as_posix()
        entries.append(f"{relative_name}:{_sha256_hex(text.encode('utf-8'))}")

    return _sha256_hex("\n".join(entries).encode("utf-8")), len(entries)


@dataclass(frozen=True)
class PublicationFingerprint:
    """What a build would publish, reduced to comparable digests."""

    content_sha256: str
    presentation_sha256: str
    combined_sha256: str
    render_sha256: str = ""
    render_file_count: int = 0
    presentation_inputs: Tuple[str, ...] = ()
    schema_version: str = ""
    version: str = FINGERPRINT_VERSION

    def to_dict(self) -> Dict[str, Any]:
        return {
            "version": self.version,
            "content_sha256": self.content_sha256,
            "render_sha256": self.render_sha256,
            "render_file_count": self.render_file_count,
            "presentation_sha256": self.presentation_sha256,
            "combined_sha256": self.combined_sha256,
            "presentation_inputs": list(self.presentation_inputs),
            "schema_version": self.schema_version,
        }

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "PublicationFingerprint":
        if not isinstance(payload, Mapping):
            raise ValueError("Publication fingerprint must be a JSON object.")
        try:
            content = str(payload["content_sha256"]).strip().lower()
            presentation = str(payload["presentation_sha256"]).strip().lower()
            combined = str(payload["combined_sha256"]).strip().lower()
        except KeyError as exc:
            raise ValueError(f"Publication fingerprint is missing {exc.args[0]!r}.") from exc

        inputs = payload.get("presentation_inputs") or []
        if not isinstance(inputs, (list, tuple)):
            raise ValueError("presentation_inputs must be an array.")

        return cls(
            content_sha256=content,
            presentation_sha256=presentation,
            combined_sha256=combined,
            render_sha256=str(payload.get("render_sha256", "")).strip().lower(),
            render_file_count=int(payload.get("render_file_count", 0)),
            presentation_inputs=tuple(str(item) for item in inputs),
            schema_version=str(payload.get("schema_version", "")),
            version=str(payload.get("version", FINGERPRINT_VERSION)),
        )


def compute_publication_fingerprint(
    *,
    model: Mapping[str, Any],
    repo_root: Path,
    package_dir: Path | None = None,
    presentation_paths: Sequence[str] = DEFAULT_PRESENTATION_PATHS,
    governance_root: Path | None = None,
    governance_presentation_paths: Sequence[str] = (),
) -> PublicationFingerprint:
    """Build the fingerprint for one model, its render output, and its templates.

    Two fingerprints are only comparable when computed from the same components,
    so `render_file_count` is recorded to make a methodology mismatch visible
    rather than silent.
    """
    content = content_fingerprint(model)
    presentation, inputs = presentation_fingerprint(
        repo_root,
        presentation_paths,
        governance_root=governance_root,
        governance_paths=governance_presentation_paths,
    )
    render, render_count = (
        render_fingerprint(package_dir, generated_at=str(model.get("generated_at", "")))
        if package_dir is not None
        else ("", 0)
    )
    combined = _sha256_hex(f"{content}:{render}:{presentation}".encode("utf-8"))
    return PublicationFingerprint(
        content_sha256=content,
        presentation_sha256=presentation,
        combined_sha256=combined,
        render_sha256=render,
        render_file_count=render_count,
        presentation_inputs=inputs,
        schema_version=str(model.get("schema_version", "")),
    )


def write_publication_fingerprint(
    fingerprint: PublicationFingerprint,
    output_path: Path,
) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(fingerprint.to_dict(), indent=2), encoding="utf-8")
    return output_path


def load_publication_fingerprint(path: Path) -> PublicationFingerprint:
    if not path.exists():
        raise FileNotFoundError(f"Publication fingerprint not found: {path}")
    return PublicationFingerprint.from_dict(json.loads(path.read_text(encoding="utf-8")))
