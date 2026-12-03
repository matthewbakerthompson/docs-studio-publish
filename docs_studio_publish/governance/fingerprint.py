"""What a build would publish, reduced to digests that can be compared.

An approval has to bind to what gets published, not to which files a change
happened to touch: an edit to a shared chunk rewrites every document that
places it while leaving each document's file alone. So three digests are
kept, because they answer three questions:

* `content_sha256`, the canonical model: did the governed content move?
* `render_sha256`, every record's resolved text: did what a reader reads
  move, though the content did not (a chunk reworded, a fragment added)?
* `presentation_sha256`, the stylesheet, the drawings and the versions of
  what drew them: does the published thing look different, the words the
  same?

All three are digests of text the build makes the same way every time: no
timestamps go in, and terrane's drawings are byte-for-byte repeatable, so
two builds of the same content give the same three digests.
"""

from __future__ import annotations

import hashlib
import json
from typing import Dict, Iterable, Mapping, Tuple


def canonical(value) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def content_sha256(model: dict) -> str:
    return sha256(canonical(model))


def render_sha256(texts: Mapping[str, str]) -> str:
    """Over each record's resolved text, keyed by its path."""
    digest = hashlib.sha256()
    for key in sorted(texts):
        digest.update(key.encode("utf-8") + b"\x00")
        digest.update(sha256(texts[key].encode("utf-8")).encode("ascii") + b"\x00")
    return digest.hexdigest()


def presentation_sha256(parts: Iterable[Tuple[str, bytes]]) -> str:
    digest = hashlib.sha256()
    for name, data in sorted(parts):
        digest.update(name.encode("utf-8") + b"\x00" + sha256(data).encode("ascii") + b"\x00")
    return digest.hexdigest()


def fingerprint(model: dict, texts: Mapping[str, str], presentation: Iterable[Tuple[str, bytes]]) -> Dict[str, str]:
    out = {"content_sha256": content_sha256(model), "render_sha256": render_sha256(texts),
           "presentation_sha256": presentation_sha256(presentation)}
    out["publication_sha256"] = sha256(canonical(out))
    return out
