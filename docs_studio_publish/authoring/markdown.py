"""Markdown to HTML, in Python, so that nothing has to be vendored.

The plan's section 5.4 kept `marked` for preview and its section 7.5 worked out
that it would have to be vendored -- checked in with a recorded version, upstream
URL, licence and hash, plus a test that the hash still matches and a test that no
served asset points at a URL. That is the cost of one library. Rendering here
removes the cost entirely: no third-party JavaScript is vendored, nothing is
fetched, `presentation_sha256` has nothing new to consider, and the surface works
with scripting disabled for everything except interaction.

It also buys a property a client-side renderer cannot offer. **Authored HTML is
escaped, never passed through.** `marked` emits raw HTML from markdown by
default, so a `<script>` in a governance document would run in the surface that
displays it. Here every character of authored content is escaped before any tag
is emitted, so a document can produce text and cannot produce behaviour. The
same reasoning removes `<img>`: an image reference is rendered as a labelled
reference rather than a tag, because an `<img src="https://...">` in a document
would make viewing it an outbound call from an internal compliance surface --
which is the finding that removed a Google Fonts `@import` from this repository.

Scope is the corpus, not CommonMark. Headings, paragraphs, ordered and unordered
lists with nesting, pipe tables with alignment, fenced code, blockquotes,
thematic breaks, and inline code, emphasis, strong and links. That is what the
~130 governance documents and the chunk tree are written in. Two deliberate
narrowings: underscore emphasis requires non-word boundaries, because this corpus
is full of `owner_org_id`-shaped field names that a looser rule italicises; and
mermaid fences are labelled as diagram source rather than rendered, because the
diagrams are drawn by the pinned renderer into published exports and a second
drawing path here would be a second answer to what a figure looks like.
"""

from __future__ import annotations

import html
import re
from typing import Dict, List, Tuple

# Sentinels `documents.py` writes into the text it hands over, so that chunk
# provenance and unresolved directives survive into the rendered output. They
# are recognised only as whole lines (the block forms) or as whole tokens (the
# inline form), and authored text that happened to contain one would be escaped
# before this module looked, so they cannot be forged by a document.
CHUNK_OPEN = "@@DS-CHUNK-OPEN:"
CHUNK_CLOSE = "@@DS-CHUNK-CLOSE@@"
UNRESOLVED = "@@DS-UNRESOLVED:"

_FENCE_RE = re.compile(r"^(\s*)(`{3,}|~{3,})\s*([\w+-]*)\s*$")
_HEADING_RE = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
_RULE_RE = re.compile(r"^\s{0,3}(?:-\s*-\s*-[-\s]*|\*\s*\*\s*\*[\*\s]*|_\s*_\s*_[_\s]*)$")
_BULLET_RE = re.compile(r"^(\s*)([-*+])\s+(.*)$")
_ORDERED_RE = re.compile(r"^(\s*)(\d+)[.)]\s+(.*)$")
_QUOTE_RE = re.compile(r"^\s{0,3}>\s?(.*)$")
_TABLE_DIVIDER_RE = re.compile(r"^\s*\|?(\s*:?-{1,}:?\s*\|)+\s*:?-{1,}:?\s*\|?\s*$")
_UNRESOLVED_TOKEN_RE = re.compile(re.escape(UNRESOLVED) + r"(.*?)@@")
_CODE_SPAN_RE = re.compile(r"`([^`]+)`")
_IMAGE_RE = re.compile(r"!\[([^\]]*)\]\(([^)\s]+)(?:\s+&quot;[^&]*&quot;)?\)")
_LINK_RE = re.compile(r"\[([^\]]*)\]\(([^)\s]+)(?:\s+&quot;[^&]*&quot;)?\)")
_STRONG_RE = re.compile(r"\*\*(?=\S)(.+?)(?<=\S)\*\*", re.DOTALL)
_STRONG_US_RE = re.compile(r"(?<![\w*])__(?=\S)(.+?)(?<=\S)__(?![\w*])", re.DOTALL)
_EM_RE = re.compile(r"(?<!\*)\*(?=\S)([^*]+?)(?<=\S)\*(?!\*)")
_EM_US_RE = re.compile(r"(?<![\w_])_(?=\S)([^_]+?)(?<=\S)_(?![\w_])")

# Link schemes that may become an `href`. A relative path may too, because a
# governance document links to its siblings; anything else -- `javascript:`,
# `data:`, `vbscript:` -- is rendered as text with its target shown, so a reader
# sees what the document said without the surface offering to follow it.
_SAFE_SCHEMES = ("http://", "https://", "mailto:", "#")


def render_markdown(text: str) -> str:
    """Render markdown to a fragment of escaped, self-contained HTML."""
    lines = str(text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    out: List[str] = []
    index = 0
    total = len(lines)

    while index < total:
        line = lines[index]

        fence = _FENCE_RE.match(line)
        if fence:
            index = _emit_fence(lines, index, fence, out)
            continue

        if line.strip() == CHUNK_CLOSE:
            out.append("</section>")
            index += 1
            continue
        if line.strip().startswith(CHUNK_OPEN):
            label = line.strip()[len(CHUNK_OPEN):].rstrip("@")
            out.append(
                '<section class="chunk">'
                f'<p class="chunk__label">composed from <code>{html.escape(label)}</code></p>'
            )
            index += 1
            continue

        if not line.strip():
            index += 1
            continue

        heading = _HEADING_RE.match(line)
        if heading:
            level = len(heading.group(1))
            inner = render_inline(heading.group(2))
            out.append(
                f'<h{level} id="{_slug(heading.group(2))}">{inner}</h{level}>'
            )
            index += 1
            continue

        if _RULE_RE.match(line):
            out.append("<hr />")
            index += 1
            continue

        if _QUOTE_RE.match(line):
            index = _emit_quote(lines, index, out)
            continue

        if "|" in line and index + 1 < total and _TABLE_DIVIDER_RE.match(lines[index + 1]):
            index = _emit_table(lines, index, out)
            continue

        if _BULLET_RE.match(line) or _ORDERED_RE.match(line):
            index = _emit_list(lines, index, out)
            continue

        index = _emit_paragraph(lines, index, out)

    return "\n".join(out)


def _emit_fence(
    lines: List[str], index: int, fence: re.Match, out: List[str]
) -> int:
    marker = fence.group(2)[0] * 3
    language = fence.group(3).lower()
    body: List[str] = []
    cursor = index + 1
    while cursor < len(lines):
        closing = _FENCE_RE.match(lines[cursor])
        if closing and closing.group(2).startswith(marker) and not closing.group(3):
            cursor += 1
            break
        body.append(lines[cursor])
        cursor += 1

    code = html.escape("\n".join(body))
    if language == "mermaid":
        # Not drawn here on purpose: the diagram in a published document is drawn
        # by the pinned mermaid renderer, and a second drawing path would be a
        # second answer to what the figure looks like.
        out.append(
            '<figure class="diagram">'
            '<figcaption>Diagram source. Rendered as a figure in the published exports.</figcaption>'
            f"<pre><code>{code}</code></pre></figure>"
        )
    else:
        language_attr = f' data-language="{html.escape(language)}"' if language else ""
        out.append(f"<pre{language_attr}><code>{code}</code></pre>")
    return cursor


def _emit_quote(lines: List[str], index: int, out: List[str]) -> int:
    quoted: List[str] = []
    cursor = index
    while cursor < len(lines):
        match = _QUOTE_RE.match(lines[cursor])
        if not match:
            break
        quoted.append(match.group(1))
        cursor += 1
    out.append(f"<blockquote>{render_markdown(chr(10).join(quoted))}</blockquote>")
    return cursor


def _emit_table(lines: List[str], index: int, out: List[str]) -> int:
    header = _table_cells(lines[index])
    alignments = [_alignment(cell) for cell in _table_cells(lines[index + 1])]
    cursor = index + 2
    rows: List[List[str]] = []
    while cursor < len(lines) and "|" in lines[cursor] and lines[cursor].strip():
        rows.append(_table_cells(lines[cursor]))
        cursor += 1

    def cell(tag: str, value: str, column: int) -> str:
        align = alignments[column] if column < len(alignments) else ""
        attr = f' class="align-{align}"' if align else ""
        return f"<{tag}{attr}>{render_inline(value)}</{tag}>"

    head = "".join(cell("th", value, column) for column, value in enumerate(header))
    body = "".join(
        "<tr>" + "".join(cell("td", value, column) for column, value in enumerate(row)) + "</tr>"
        for row in rows
    )
    out.append(
        f'<div class="table-scroll"><table><thead><tr>{head}</tr></thead>'
        f"<tbody>{body}</tbody></table></div>"
    )
    return cursor


def _table_cells(line: str) -> List[str]:
    stripped = line.strip()
    if stripped.startswith("|"):
        stripped = stripped[1:]
    if stripped.endswith("|"):
        stripped = stripped[:-1]
    return [cell.strip() for cell in stripped.split("|")]


def _alignment(divider: str) -> str:
    value = divider.strip()
    if value.startswith(":") and value.endswith(":"):
        return "center"
    if value.endswith(":"):
        return "right"
    return ""


def _emit_list(lines: List[str], index: int, out: List[str]) -> int:
    """Render one list, nesting on indentation, closing every level it opened."""
    stack: List[Tuple[str, int]] = []
    cursor = index

    while cursor < len(lines):
        line = lines[cursor]
        bullet = _BULLET_RE.match(line)
        ordered = _ORDERED_RE.match(line) if not bullet else None
        if not bullet and not ordered:
            if not line.strip() and _next_is_item(lines, cursor + 1):
                cursor += 1
                continue
            break

        match = bullet or ordered
        indent = len(match.group(1).replace("\t", "    "))
        tag = "ul" if bullet else "ol"
        content = match.group(3)

        while stack and indent < stack[-1][1]:
            out.append(f"</li></{stack.pop()[0]}>")
        if not stack or indent > stack[-1][1]:
            stack.append((tag, indent))
            out.append(f"<{tag}><li>")
        else:
            if stack[-1][0] != tag:
                out.append(f"</li></{stack.pop()[0]}>")
                stack.append((tag, indent))
                out.append(f"<{tag}><li>")
            else:
                out.append("</li><li>")
        out.append(render_inline(content))
        cursor += 1

    while stack:
        out.append(f"</li></{stack.pop()[0]}>")
    return cursor


def _next_is_item(lines: List[str], index: int) -> bool:
    if index >= len(lines):
        return False
    return bool(_BULLET_RE.match(lines[index]) or _ORDERED_RE.match(lines[index]))


def _emit_paragraph(lines: List[str], index: int, out: List[str]) -> int:
    buffer: List[str] = []
    cursor = index
    while cursor < len(lines):
        line = lines[cursor]
        if not line.strip():
            break
        if (
            _HEADING_RE.match(line)
            or _FENCE_RE.match(line)
            or _RULE_RE.match(line)
            or _QUOTE_RE.match(line)
            or _BULLET_RE.match(line)
            or _ORDERED_RE.match(line)
            or line.strip().startswith(CHUNK_OPEN)
            or line.strip() == CHUNK_CLOSE
        ):
            break
        buffer.append(line.strip())
        cursor += 1
    if buffer:
        out.append(f"<p>{render_inline(chr(10).join(buffer))}</p>")
    return cursor if cursor > index else index + 1


def render_inline(text: str) -> str:
    """Escape, then apply inline markdown to the escaped text.

    Escaping first is what makes authored angle brackets text rather than
    markup. Code spans and unresolved-directive tokens are lifted out before
    emphasis runs, so a `*` inside a code span stays a `*`.
    """
    escaped = html.escape(str(text or ""), quote=True)
    held: Dict[str, str] = {}

    def hold(fragment: str) -> str:
        key = f"\x00{len(held)}\x00"
        held[key] = fragment
        return key

    escaped = _CODE_SPAN_RE.sub(
        lambda m: hold(f"<code>{m.group(1)}</code>"), escaped
    )
    escaped = _UNRESOLVED_TOKEN_RE.sub(
        lambda m: hold(
            f'<span class="unresolved" title="This directive names something the '
            f'registry does not carry, so the next build would refuse it.">'
            f"{m.group(1)}</span>"
        ),
        escaped,
    )
    escaped = _IMAGE_RE.sub(
        lambda m: hold(
            '<span class="figure-ref">figure: '
            f"{m.group(1) or m.group(2)} <code>{m.group(2)}</code></span>"
        ),
        escaped,
    )
    escaped = _LINK_RE.sub(_link, escaped)
    escaped = _STRONG_RE.sub(r"<strong>\1</strong>", escaped)
    escaped = _STRONG_US_RE.sub(r"<strong>\1</strong>", escaped)
    escaped = _EM_RE.sub(r"<em>\1</em>", escaped)
    escaped = _EM_US_RE.sub(r"<em>\1</em>", escaped)

    for key, fragment in held.items():
        escaped = escaped.replace(key, fragment)
    return escaped


def _link(match: re.Match) -> str:
    label = match.group(1) or match.group(2)
    target = match.group(2)
    lowered = target.lower()
    if lowered.startswith(_SAFE_SCHEMES):
        rel = ' rel="noreferrer noopener" target="_blank"' if "//" in lowered else ""
        return f'<a href="{target}"{rel}>{label}</a>'
    if ":" in target.split("/")[0]:
        # A scheme this surface will not offer to follow. Shown, not linked.
        return f'{label} <span class="link-refused"><code>{target}</code></span>'
    # A repository-relative link. Not followable from here, because this surface
    # serves no file by URL; shown as the path so it can be opened in an editor.
    return f'{label} <span class="link-path"><code>{target}</code></span>'


def _slug(text: str) -> str:
    """GitHub-ish anchor slug, matching `scripts/verify.py`'s approximation."""
    value = re.sub(r"`([^`]*)`", r"\1", text)
    value = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", value)
    value = re.sub(r"[*_~]", "", value)
    value = re.sub(r"[^\w\- ]", "", value.lower())
    return value.strip().replace(" ", "-")
