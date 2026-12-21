"""Changing one frontmatter key without touching any other byte of the file.

In this repository the frontmatter *is* the model: `parsing.parse_standard_file`
reads thirteen fields out of it and only `statement` and `statement_items` out of
the body. So an authoring surface that cannot change a frontmatter key cannot
move a standard toward adoption, and one that rewrites the whole block to change
a key has made every review harder.

**PyYAML is a dependency and `yaml.safe_dump` is the wrong tool here.** Loading
`APP-01`'s frontmatter and dumping it back gives block-style lists where the
author wrote flow style, drops the double quotes around `title`, and does not
preserve key order. Changing `owner` would rewrite eighteen lines. In a
governance repository the diff is the audit trail, and a reviewer reading a
one-field change should see one line, not seventeen lines of reformatting with
the real change hidden among them.

So this module edits by character offset. It locates the byte range of the one
key being changed and splices a new line into it; every other byte of the file,
including the body, the key order, the quoting of untouched values and the line
endings, is carried through untouched because it is never re-emitted. Four
consequences worth stating, because each is a property a test asserts:

* **An unchanged value is not rewritten at all.** Before replacing a span the
  current value is parsed and compared with the requested one; equal means the
  span is left alone. Writing every field of every file back with its current
  value is therefore byte-identical output, which is what the round-trip test
  checks.
* **Quoting style is inherited, not decided.** A value that was double-quoted
  stays double-quoted; one that was bare stays bare unless the new value needs
  quoting to survive YAML. The module never adds quotes for tidiness.
* **A block-style list stays block style.** Nothing in this corpus writes one
  today, so this costs a few lines and buys the guarantee that the first file
  that does will not be reflowed into flow style by an unrelated edit.
* **Nothing is emitted that does not read back.** Every rendered line is parsed
  with `yaml.safe_load` and compared with the value it was rendered from. A
  value that cannot be represented is refused rather than written, so the write
  path cannot produce frontmatter the build would fail to parse.

Line endings are per-span: a replacement is spliced between the bytes that
surrounded the line it replaced, so a file with mixed endings -- which happens on
Windows when two tools have touched it -- does not acquire a whole-file
normalisation diff from a one-key edit.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Mapping, Sequence, Tuple

import yaml

# A top-level key line. Indented lines are continuations of the key above, which
# is what makes a block-style list part of its key's span rather than a key of
# its own.
_KEY_LINE_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_.\-]*)[ \t]*:(?=[ \t]|$)")
_BLOCK_ITEM_RE = re.compile(r"^[ \t]*-[ \t]")
_COMMENT_OR_BLANK_RE = re.compile(r"^[ \t]*(?:#.*)?$")

# Reasons a candidate is refused. Carried as codes so a response names one thing
# and the front end can say something specific about it.
NO_FRONTMATTER = "no_frontmatter"
UNPARSABLE = "frontmatter_unparsable"
UNREPRESENTABLE = "unrepresentable_value"


@dataclass(frozen=True)
class KeySpan:
    """One frontmatter key and the exact character range its value occupies."""

    key: str
    start: int
    end: int
    raw: str
    newline: str

    @property
    def is_block_list(self) -> bool:
        lines = self.raw.splitlines()
        return len(lines) > 1 and any(_BLOCK_ITEM_RE.match(line) for line in lines[1:])

    @property
    def scalar_text(self) -> str:
        """What follows the colon on the key's own line, quotes and all."""
        head = self.raw.splitlines()[0] if self.raw else ""
        _, _, after = head.partition(":")
        return after.strip()


@dataclass(frozen=True)
class Frontmatter:
    """A located frontmatter block: where it is, what it holds, how it is spelled."""

    text: str
    block_start: int
    block_end: int
    values: Dict[str, Any] = field(default_factory=dict)
    spans: Dict[str, KeySpan] = field(default_factory=dict)
    order: Tuple[str, ...] = ()
    newline: str = "\n"

    @property
    def insert_at(self) -> int:
        """Where a key absent from the block gets appended: after the last one."""
        if not self.order:
            return self.block_end
        return self.spans[self.order[-1]].end


@dataclass
class EditResult:
    """What an edit did, or the one reason it did nothing."""

    text: str = ""
    changed: List[str] = field(default_factory=list)
    added: List[str] = field(default_factory=list)
    unchanged: List[str] = field(default_factory=list)
    error: str = ""
    detail: str = ""

    @property
    def ok(self) -> bool:
        return not self.error

    @property
    def touched(self) -> List[str]:
        return [*self.changed, *self.added]


def read(text: str) -> Tuple[Frontmatter | None, str, str]:
    """Find the frontmatter block, using the same rule the build's parser uses.

    Deliberately mirrors `parsing._parse_frontmatter`: leading whitespace, an
    opening `---`, and the first following `---` line closing it. A block this
    function disagreed with the parser about would be a block the editor wrote
    into and the build read differently, which is the failure this repository's
    single-parse rule exists to prevent.

    Returns the block plus a refusal code and a sentence, so a caller can tell
    "there is no frontmatter here" from "there is, and its YAML is broken". The
    second is the state a file is in after someone hand-edits it badly, and it
    has to arrive as a refusal rather than as a traceback.
    """
    # A byte-order mark, as the parser drops it, counts as lead. It stays in
    # `text`, so the offsets are offsets into the file and a write keeps it.
    lead = 1 if text.startswith("\ufeff") else 0
    lead += len(text[lead:]) - len(text[lead:].lstrip())
    if not text[lead:].startswith("---"):
        return None, NO_FRONTMATTER, "This file opens with no `---` frontmatter block."

    after_fence = lead + 3
    closing = re.search(r"\n---[ \t]*\r?\n", text[after_fence:])
    if closing is None:
        return (
            None,
            NO_FRONTMATTER,
            "The frontmatter block opened with `---` and is never closed, so the "
            "build's parser reads the whole file as body.",
        )

    block_start = after_fence
    block_end = after_fence + closing.start()
    inner = text[block_start:block_end]

    try:
        loaded = yaml.safe_load(inner)
    except yaml.YAMLError as exc:
        return None, UNPARSABLE, f"The frontmatter is not valid YAML: {_first_line(exc)}"
    if not isinstance(loaded, dict):
        return (
            None,
            UNPARSABLE,
            "The frontmatter parses to something that is not a mapping of keys to "
            "values, so no field can be located in it.",
        )

    spans, order = _spans(text, block_start, inner)
    block = Frontmatter(
        text=text,
        block_start=block_start,
        block_end=block_end,
        values=loaded,
        spans=spans,
        order=tuple(order),
        newline="\r\n" if "\r\n" in inner else "\n",
    )
    return block, "", ""


def locate(text: str) -> Frontmatter | None:
    block, _, _ = read(text)
    return block


def _first_line(error: Exception) -> str:
    return str(error).strip().splitlines()[0] if str(error).strip() else type(error).__name__


def _spans(text: str, block_start: int, inner: str) -> Tuple[Dict[str, KeySpan], List[str]]:
    """Map each top-level key to the character range of its whole value.

    A key's range runs to the line before the next top-level key, minus any
    trailing blank or comment lines, which belong to the file rather than to the
    value and would otherwise be swallowed by a replacement.
    """
    starts: List[Tuple[str, int]] = []
    offset = 0
    for line in inner.splitlines(keepends=True):
        bare = line.rstrip("\r\n")
        match = _KEY_LINE_RE.match(bare)
        if match:
            starts.append((match.group(1), block_start + offset))
        offset += len(line)

    spans: Dict[str, KeySpan] = {}
    order: List[str] = []
    for index, (key, start) in enumerate(starts):
        boundary = starts[index + 1][1] if index + 1 < len(starts) else block_start + len(inner)
        end = _trim_trailing(text, start, boundary)
        newline = "\r\n" if text[end : end + 2] == "\r\n" else "\n"
        if key in order:
            # A duplicate key is a file the YAML loader has already resolved
            # last-wins. Editing the first would leave the second in force, so
            # the last one is the one this module owns.
            order.remove(key)
        spans[key] = KeySpan(key, start, end, text[start:end], newline)
        order.append(key)
    return spans, order


def _trim_trailing(text: str, start: int, boundary: int) -> int:
    """Pull blank and comment lines back out of a span's tail."""
    end = start
    cursor = start
    while cursor < boundary:
        break_at = text.find("\n", cursor, boundary)
        line_end = boundary if break_at == -1 else break_at
        line = text[cursor:line_end].rstrip("\r")
        if not _COMMENT_OR_BLANK_RE.match(line):
            end = cursor + len(line)
        if break_at == -1:
            break
        cursor = line_end + 1
    return end if end > start else boundary


def apply_changes(text: str, changes: Mapping[str, Any]) -> EditResult:
    """Rewrite only the keys whose value actually differs.

    Returns the new text and the keys touched. A requested key whose current
    value already equals the requested one is reported as unchanged and its line
    is not rewritten, so a form that posts every field it rendered still
    produces a one-line diff.
    """
    block, code, detail = read(text)
    if block is None:
        return EditResult(error=code, detail=f"{detail} Nothing was written.")

    edits: List[Tuple[int, int, str]] = []
    result = EditResult()

    for key, value in changes.items():
        span = block.spans.get(key)
        if span is not None and _equal(block.values.get(key), value):
            result.unchanged.append(key)
            continue

        newline = span.newline if span is not None else block.newline
        rendered = render_line(key, value, span, newline=newline)
        if rendered is None:
            return EditResult(
                error=UNREPRESENTABLE,
                detail=(
                    f"{key} was given a value this surface will not write, because "
                    "the line it would produce does not read back as the value that "
                    "was sent. Nothing was written."
                ),
            )

        if span is None:
            result.added.append(key)
            edits.append((block.insert_at, block.insert_at, block.newline + rendered))
        else:
            result.changed.append(key)
            edits.append((span.start, span.end, rendered))

    # Applied last-first, so an earlier edit's offsets are still the offsets its
    # span was measured at.
    updated = text
    for start, end, replacement in sorted(edits, key=lambda item: item[0], reverse=True):
        updated = updated[:start] + replacement + updated[end:]

    result.text = updated
    return result


def render_line(
    key: str, value: Any, span: KeySpan | None, *, newline: str = "\n"
) -> str | None:
    """The whole replacement text for one key, or None if it cannot be written.

    None is a refusal, not a fallback. Every candidate is parsed back with
    `yaml.safe_load` and compared with the value it came from, so a line whose
    meaning would differ between here and the build is never produced.
    """
    for candidate in _candidates(key, value, span, newline):
        if _reads_back_as(candidate, key, value):
            return candidate
    return None


def _candidates(key: str, value: Any, span: KeySpan | None, newline: str) -> List[str]:
    """Renderings to try, smallest diff first."""
    if isinstance(value, bool):
        return [f"{key}: {'true' if value else 'false'}"]
    if isinstance(value, (int, float)):
        return [f"{key}: {value}"]

    if isinstance(value, (list, tuple)):
        items = [str(item) for item in value]
        if not items:
            return [f"{key}: []"]
        if span is not None and span.is_block_list:
            indent = _block_indent(span)
            bare = [f"{key}:"] + [f"{indent}- {_scalar(item, prefer='')}" for item in items]
            quoted = [f"{key}:"] + [f"{indent}- {_quoted(item)}" for item in items]
            return [newline.join(bare), newline.join(quoted)]
        return [
            f"{key}: [{', '.join(_scalar(item, prefer='') for item in items)}]",
            f"{key}: [{', '.join(_quoted(item) for item in items)}]",
        ]

    text = "" if value is None else str(value)
    return [
        f"{key}: {_scalar(text, prefer=_existing_quote(span))}",
        f"{key}: {_quoted(text)}",
    ]


def _block_indent(span: KeySpan) -> str:
    for line in span.raw.splitlines()[1:]:
        match = re.match(r"^([ \t]*)-", line)
        if match:
            return match.group(1)
    return "  "


def _existing_quote(span: KeySpan | None) -> str:
    """The quoting the author used, so an edit does not restyle the line."""
    if span is None or span.is_block_list:
        return ""
    current = span.scalar_text
    if len(current) >= 2 and current[0] == current[-1] and current[0] in "\"'":
        return current[0]
    return ""


def _scalar(text: str, *, prefer: str) -> str:
    if not text:
        return '""'
    if prefer == '"':
        return _quoted(text)
    if prefer == "'":
        return "'" + text.replace("'", "''") + "'"
    return text


def _quoted(text: str) -> str:
    escaped = (
        text.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\r", "\\r")
        .replace("\n", "\\n")
        .replace("\t", "\\t")
    )
    return f'"{escaped}"'


def _reads_back_as(candidate: str, key: str, value: Any) -> bool:
    try:
        loaded = yaml.safe_load(candidate)
    except yaml.YAMLError:
        return False
    if not isinstance(loaded, dict) or set(loaded) != {key}:
        return False
    return _equal(loaded[key], value)


def _equal(current: Any, requested: Any) -> bool:
    """Whether a rewrite would change anything, comparing values not spellings."""
    if isinstance(current, bool) or isinstance(requested, bool):
        return isinstance(current, bool) == isinstance(requested, bool) and bool(
            current
        ) == bool(requested)
    if isinstance(current, (list, tuple)) or isinstance(requested, (list, tuple)):
        return _as_list(current) == _as_list(requested)
    if isinstance(current, (int, float)) and isinstance(requested, (int, float)):
        return current == requested
    return _as_text(current) == _as_text(requested)


def _as_list(value: Any) -> List[str]:
    if isinstance(value, (list, tuple)):
        return [str(item) for item in value]
    if value is None or value == "":
        return []
    return [str(value)]


def _as_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def keys_in_order(text: str) -> Sequence[str]:
    """The frontmatter keys as the author wrote them, for a caller that reports."""
    block = locate(text)
    return block.order if block else ()
