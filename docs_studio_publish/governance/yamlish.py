"""The YAML a governance repository writes, read without PyYAML.

Frontmatter and `governance.yaml` use a small part of YAML: mappings by
indentation, block lists, inline lists and mappings, quoted strings, and
the folded and literal block scalars. This reads that part and refuses the
rest by line number rather than guessing.

Every scalar comes back as a string. A frontmatter value of `true` and one
of `"true"` are the same field to a reader of the document, and PyYAML would
make one a boolean and the other a string, so the same file would read two
ways depending on what happened to be installed. Callers that want a
boolean or a number ask for it (`as_bool`).
"""

from __future__ import annotations

import re
from typing import Any, List, Optional, Tuple


class YamlError(ValueError):
    pass


def as_bool(value: Any, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    text = str(value if value is not None else "").strip().lower()
    if text in ("true", "yes", "on", "1"):
        return True
    if text in ("false", "no", "off", "0"):
        return False
    return default


def as_list(value: Any) -> List[str]:
    """A list field as a list of strings: a list stays one, a string is
    split on commas and semicolons, nothing is an empty list."""
    if value is None:
        return []
    if isinstance(value, list):
        items = [str(x) for x in value]
    else:
        items = re.split(r"[;,]", str(value))
    return [x.strip() for x in items if x.strip()]


def _strip_comment(line: str) -> str:
    """The line without a trailing comment, leaving a `#` inside quotes."""
    out, quote = [], ""
    skip = False
    for i, ch in enumerate(line):
        if skip:
            out.append(ch)
            skip = False
            continue
        if quote:
            out.append(ch)
            # `''` inside single quotes and `\"` inside double quotes are
            # the quote character itself, not the end of the string.
            if quote == "'" and ch == "'" and line[i + 1:i + 2] == "'":
                skip = True
            elif quote == '"' and ch == "\\":
                skip = True
            elif ch == quote:
                quote = ""
            continue
        # A quote opens a string only where a value starts: after the
        # indent, a `key:`, a `- ` or inside a flow. In `Rock 'n roll # x`
        # the apostrophe is a letter and the `#` starts a comment.
        before = line[:i].rstrip(" \t")
        if ch in "'\"" and (not before or before[-1] in "[{,:-"):
            quote = ch
        elif ch == "#" and (i == 0 or line[i - 1] in " \t"):
            break
        out.append(ch)
    return "".join(out).rstrip()


class _Line:
    __slots__ = ("indent", "text", "number", "raw")

    def __init__(self, indent: int, text: str, number: int, raw: str):
        self.indent, self.text, self.number, self.raw = indent, text, number, raw


#: YAML's escapes in a double-quoted string, by the letter after the backslash.
ESCAPES = {"0": "\0", "a": "\a", "b": "\b", "t": "\t", "\t": "\t", "n": "\n", "v": "\v", "f": "\f", "r": "\r",
           "e": "\x1b", " ": " ", '"': '"', "/": "/", "\\": "\\", "N": "\x85", "_": "\xa0", "L": "\u2028",
           "P": "\u2029"}


def _unescape(body: str, number: int) -> str:
    """A double-quoted string's text with its escapes read: `\\u00e9` is é,
    and an escape YAML does not have is refused rather than kept."""
    out, i = [], 0
    while i < len(body):
        ch = body[i]
        if ch != "\\":
            out.append(ch)
            i += 1
            continue
        letter = body[i + 1:i + 2]
        width = {"x": 2, "u": 4, "U": 8}.get(letter)
        if width:
            digits = body[i + 2:i + 2 + width]
            if len(digits) != width or not re.match(r"^[0-9A-Fa-f]+$", digits):
                raise YamlError("line %d: \\%s wants %d hex digits" % (number, letter, width))
            out.append(chr(int(digits, 16)))
            i += 2 + width
            continue
        if letter not in ESCAPES:
            raise YamlError("line %d: \\%s is not an escape in a quoted string" % (number, letter or "at the end"))
        out.append(ESCAPES[letter])
        i += 2
    return "".join(out)


def _unquote(text: str, number: int) -> str:
    if len(text) >= 2 and text[0] == text[-1] == '"':
        return _unescape(text[1:-1], number)
    if len(text) >= 2 and text[0] == text[-1] == "'":
        return text[1:-1].replace("''", "'")
    if text[:1] in "'\"":
        raise YamlError("line %d: a quoted string that does not close: %s" % (number, text))
    return text


def _split_flow(body: str, number: int) -> List[str]:
    """The items of an inline list or mapping, split on top-level commas."""
    items, depth, quote, start = [], 0, "", 0
    for i, ch in enumerate(body):
        if quote:
            if ch == quote:
                quote = ""
            continue
        if ch in "'\"":
            quote = ch
        elif ch in "[{":
            depth += 1
        elif ch in "]}":
            depth -= 1
        elif ch == "," and depth == 0:
            items.append(body[start:i])
            start = i + 1
    if quote or depth:
        raise YamlError("line %d: an inline list or mapping that does not close" % number)
    items.append(body[start:])
    return [x.strip() for x in items if x.strip()]


def _key_value(text: str) -> Optional[Tuple[str, str]]:
    """`key: value` split at the first colon that ends a key, or None."""
    if text[:1] in "'\"":
        quote = text[0]
        end = text.find(quote, 1)
        while end != -1 and quote == "'" and text[end + 1:end + 2] == "'":
            end = text.find(quote, end + 2)
        if end != -1 and text[end + 1:end + 2] == ":" and (len(text) == end + 2 or text[end + 2] in " \t"):
            return _unquote(text[:end + 1], 0), text[end + 2:].strip()
        return None
    m = re.match(r"^([^:{}\[\],#&*!|>'\"%@`][^:]*?):(?:\s+(.*))?$", text)
    if not m:
        return None
    return m.group(1).strip(), (m.group(2) or "").strip()


def _scalar(text: str, number: int) -> Any:
    text = text.strip()
    if text.startswith("["):
        if not text.endswith("]"):
            raise YamlError("line %d: an inline list that does not close" % number)
        return [_scalar(x, number) for x in _split_flow(text[1:-1], number)]
    if text.startswith("{"):
        if not text.endswith("}"):
            raise YamlError("line %d: an inline mapping that does not close" % number)
        out = {}
        for item in _split_flow(text[1:-1], number):
            kv = _key_value(item) or (_key_value(item + " ") if item.endswith(":") else None)
            if kv is None:
                raise YamlError("line %d: %r in an inline mapping is not key: value" % (number, item))
            out[kv[0]] = _scalar(kv[1], number)
        return out
    if text in ("~", "null"):
        return None
    if text.startswith(("&", "*", "!")):
        raise YamlError("line %d: anchors, aliases and tags are not read here" % number)
    return _unquote(text, number)


class _Parser:
    def __init__(self, text: str):
        self.lines: List[_Line] = []
        for number, raw in enumerate(text.replace("\r\n", "\n").replace("\r", "\n").split("\n"), 1):
            if raw.strip() in ("---", "...") and not self.lines:
                continue
            body = _strip_comment(raw)
            if not body.strip():
                # Kept as a blank so a block scalar can keep its paragraphs.
                self.lines.append(_Line(-1, "", number, raw))
                continue
            if "\t" in raw[:len(raw) - len(raw.lstrip())]:
                raise YamlError("line %d: indent with spaces, not tabs" % number)
            self.lines.append(_Line(len(body) - len(body.lstrip(" ")), body.strip(), number, raw))
        self.i = 0

    def _skip_blank(self) -> None:
        while self.i < len(self.lines) and self.lines[self.i].indent < 0:
            self.i += 1

    def _peek(self) -> Optional[_Line]:
        self._skip_blank()
        return self.lines[self.i] if self.i < len(self.lines) else None

    def document(self) -> Any:
        first = self._peek()
        if first is None:
            return {}
        value = self._block(first.indent)
        rest = self._peek()
        if rest is not None:
            raise YamlError("line %d: indented less than the document it is in" % rest.number)
        return value

    def _block(self, indent: int) -> Any:
        line = self._peek()
        if line.text == "-" or line.text.startswith("- "):
            return self._list(indent)
        if _key_value(line.text) is None and not line.text.endswith(":"):
            self.i += 1
            return _scalar(line.text, line.number)
        return self._mapping(indent)

    def _list(self, indent: int) -> list:
        out = []
        while True:
            line = self._peek()
            if line is None or line.indent < indent:
                return out
            if line.indent > indent:
                raise YamlError("line %d: indented further than the list it is in" % line.number)
            if not (line.text == "-" or line.text.startswith("- ")):
                return out
            rest = line.text[1:].strip()
            self.i += 1
            if not rest:
                nxt = self._peek()
                out.append(self._block(nxt.indent) if nxt is not None and nxt.indent > indent else None)
                continue
            if _key_value(rest) is not None or rest.endswith(":") and not rest.startswith(("'", '"', "[", "{")):
                # `- key: value` opens a mapping whose further keys sit
                # under the first one.
                inner = indent + (len(line.text) - len(rest))
                self.lines[self.i - 1] = _Line(inner, rest, line.number, line.raw)
                self.i -= 1
                out.append(self._mapping(inner))
                continue
            out.append(self._value_after(rest, indent, line.number))

    def _mapping(self, indent: int) -> dict:
        out: dict = {}
        while True:
            line = self._peek()
            if line is None or line.indent < indent:
                return out
            if line.indent > indent:
                raise YamlError("line %d: indented further than the mapping it is in" % line.number)
            kv = _key_value(line.text if not line.text.endswith(":") else line.text + " ")
            if kv is None:
                if line.text == "-" or line.text.startswith("- "):
                    return out
                raise YamlError("line %d: expected key: value, found %r" % (line.number, line.text))
            key, value = kv
            if key in out:
                raise YamlError("line %d: %r is given twice" % (line.number, key))
            self.i += 1
            if value:
                out[key] = self._value_after(value, indent, line.number)
                continue
            nxt = self._peek()
            if nxt is not None and nxt.indent > indent:
                out[key] = self._block(nxt.indent)
            elif nxt is not None and nxt.indent == indent and (nxt.text == "-" or nxt.text.startswith("- ")):
                out[key] = self._list(indent)
            else:
                out[key] = ""

    def _value_after(self, value: str, indent: int, number: int) -> Any:
        if value[:1] in "|>" and re.match(r"^[|>][-+0-9]*$", value):
            m = re.match(r"^([|>])(?:([1-9])([-+])?|([-+])([1-9])?)?$", value)
            if not m:
                raise YamlError("line %d: %r is not a block scalar's header" % (number, value))
            chomp = m.group(3) or m.group(4) or ""
            explicit = m.group(2) or m.group(5)
            return self._block_scalar(m.group(1) + chomp, indent, int(explicit) if explicit else None, number)
        if value[:1] in "[{" and not value.endswith(("]", "}")):
            # An inline list or mapping that runs over several lines.
            parts = [value]
            while self.i < len(self.lines):
                more = self.lines[self.i]
                self.i += 1
                if more.indent < 0:
                    continue
                parts.append(more.text)
                if more.text.endswith(("]", "}")):
                    break
            return _scalar(" ".join(parts), number)
        # A plain scalar may run on over more-indented lines.
        parts = [value]
        if value[:1] not in "'\"[{":
            while True:
                nxt = self._peek()
                if nxt is None or nxt.indent <= indent or _key_value(nxt.text) is not None \
                        or nxt.text.startswith("- "):
                    break
                parts.append(nxt.text)
                self.i += 1
        return _scalar(" ".join(parts), number)

    def _block_scalar(self, style: str, indent: int, explicit: Optional[int] = None, number: int = 0) -> str:
        """A literal or folded block, read from the lines as written: a line
        that looks like a comment (`# Rollback`) is text inside a block."""
        lines: List[str] = []
        block_indent = indent + explicit if explicit else None
        while self.i < len(self.lines):
            line = self.lines[self.i]
            raw = line.raw.rstrip()
            if not raw.strip():
                self.i += 1
                lines.append("")
                continue
            raw_indent = len(raw) - len(raw.lstrip(" "))
            if raw_indent <= indent:
                break
            if block_indent is None:
                block_indent = raw_indent
            if raw_indent < block_indent:
                raise YamlError("line %d: indented less than the block above it" % line.number)
            self.i += 1
            lines.append(raw[block_indent:])
        trailing = 0
        while lines and not lines[-1]:
            lines.pop()
            trailing += 1
        if style.startswith("|"):
            text = "\n".join(lines)
        else:
            paragraphs, current = [], []
            for line in lines:
                if line:
                    current.append(line.strip())
                else:
                    paragraphs.append(" ".join(current))
                    current = []
            paragraphs.append(" ".join(current))
            text = "\n".join(p for p in paragraphs)
        if style.endswith("-"):
            return text
        # `+` keeps the blank lines at the block's end; plain keeps one newline.
        return text + "\n" * (1 + trailing if style.endswith("+") else 1)


def loads(text: str) -> Any:
    """The document in `text`: a mapping, a list or a string."""
    return _Parser(text).document()


def frontmatter(text: str) -> Tuple[dict, str, bool]:
    """The `---` block a document opens with, the body after it, and
    whether there was one. A block that does not parse is refused rather
    than read as no block at all."""
    body = text.replace("\r\n", "\n")
    if body.startswith("﻿"):
        body = body[1:]
    m = re.match(r"^---[ \t]*\n(.*?\n)?---[ \t]*(?:\n|$)", body, re.S)
    if not m:
        return {}, body, False
    meta = loads(m.group(1) or "")
    if not isinstance(meta, dict):
        raise YamlError("the frontmatter is not a mapping of fields")
    return meta, body[m.end():], True
