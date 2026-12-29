"""Extract requirement units from Markdown without changing rule matching."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import re

from .parser import Requirement
from .rules import Finding

MARKDOWN_SUFFIXES = {".md", ".markdown"}

_ATX_HEADING = re.compile(r"^ {0,3}#{1,6}(?:\s|$)")
_SETEXT_UNDERLINE = re.compile(r"^ {0,3}(?:=+|-+)[ \t]*$")
_OPENING_FENCE = re.compile(r"^( {0,3})(`{3,}|~{3,})(.*)$")
_THEMATIC_BREAK = re.compile(
    r"^ {0,3}(?:(?:-[ \t]*){3,}|(?:\*[ \t]*){3,}|(?:_[ \t]*){3,})[ \t]*$"
)
_LIST_ITEM = re.compile(r"^ {0,3}(?:[*+-]|\d{1,9}[.)])(?:[ \t]+|$)")
_BLOCKQUOTE_PREFIX = re.compile(r"^ {0,3}> ?")
_TABLE_ROW = re.compile(r"^ {0,3}\|")
_HTML_HEADING = re.compile(r"^ {0,3}</?h[1-6]\b", re.IGNORECASE)


def is_markdown_path(path: str | Path | None) -> bool:
    if path is None:
        return False
    return Path(path).suffix.lower() in MARKDOWN_SUFFIXES


def remap_finding(finding: Finding, requirement: Requirement) -> Finding:
    """Map joined-text offsets onto the original line and columns."""
    path = finding.path or requirement.path
    if requirement.origin is None:
        if path == finding.path:
            return finding
        return replace(finding, path=path)
    line_number, start, end = _original_span(
        requirement.origin, finding.start, finding.end
    )
    return replace(
        finding,
        line_number=line_number,
        start=start,
        end=end,
        path=path,
    )


def parse_markdown_requirements(
    text: str, *, path: str | None = None
) -> list[Requirement]:
    """Return paragraph and list-item units with wrapped lines joined.

    Headings, fenced code, indented code, thematic breaks, and tables are
    skipped. Multi-sentence units stay together.
    """
    lines = text.splitlines()
    skip = _fenced_code_lines(lines)
    requirements: list[Requirement] = []
    i = 0
    while i < len(lines):
        if skip[i] or _is_blank(lines[i]):
            i += 1
            continue
        kind = _line_kind(lines, i, skip)
        if kind in {"heading", "thematic", "code", "table"}:
            i += 1
            if kind == "heading" and i < len(lines) and not skip[i]:
                underline = _strip_blockquotes(lines[i])[1]
                if _SETEXT_UNDERLINE.match(underline):
                    i += 1
            continue
        start = i
        i += 1
        while i < len(lines) and not skip[i] and not _is_blank(lines[i]):
            nxt = _line_kind(lines, i, skip)
            if nxt in {"heading", "thematic", "code", "table", "list"}:
                break
            if kind != "list" and nxt == "list":
                break
            if kind == "list" and nxt == "list":
                break
            i += 1
        requirement = _join_unit(lines, start, i, kind == "list", path=path)
        if requirement is not None:
            requirements.append(requirement)
    return requirements


def _fenced_code_lines(lines: list[str]) -> list[bool]:
    skip = [False] * len(lines)
    i = 0
    while i < len(lines):
        stripped = _strip_blockquotes(lines[i])[1]
        opening = _OPENING_FENCE.match(stripped)
        if opening is None:
            i += 1
            continue
        fence = opening.group(2)
        skip[i] = True
        i += 1
        while i < len(lines):
            skip[i] = True
            body = _strip_blockquotes(lines[i])[1]
            closing = _OPENING_FENCE.match(body)
            if (
                closing is not None
                and closing.group(2)[0] == fence[0]
                and len(closing.group(2)) >= len(fence)
                and closing.group(3).strip() == ""
            ):
                i += 1
                break
            i += 1
    return skip


def _strip_blockquotes(line: str) -> tuple[int, str]:
    column = 0
    rest = line
    while True:
        match = _BLOCKQUOTE_PREFIX.match(rest)
        if match is None:
            return column, rest
        column += match.end()
        rest = rest[match.end() :]


def _is_blank(line: str) -> bool:
    return not _strip_blockquotes(line)[1].strip()


def _line_kind(lines: list[str], index: int, skip: list[bool]) -> str:
    _, body = _strip_blockquotes(lines[index])
    if _ATX_HEADING.match(body) or _HTML_HEADING.match(body):
        return "heading"
    if (
        index + 1 < len(lines)
        and not skip[index + 1]
        and not _LIST_ITEM.match(body)
        and _SETEXT_UNDERLINE.match(_strip_blockquotes(lines[index + 1])[1])
    ):
        return "heading"
    if _THEMATIC_BREAK.match(body) and not _LIST_ITEM.match(body):
        return "thematic"
    if body.startswith("    ") or body.startswith("\t"):
        return "code"
    if _TABLE_ROW.match(body):
        return "table"
    if _LIST_ITEM.match(body):
        return "list"
    return "paragraph"


def _content_piece(line: str, *, strip_list_marker: bool) -> tuple[int, str] | None:
    quote_col, body = _strip_blockquotes(line)
    if strip_list_marker:
        marker = _LIST_ITEM.match(body)
        if marker is not None:
            body = body[marker.end() :]
            quote_col += marker.end()
    stripped = body.rstrip()
    if not stripped.strip():
        return None
    indent = len(stripped) - len(stripped.lstrip(" \t"))
    content = stripped[indent:]
    if not content:
        return None
    return quote_col + indent, content


def _join_unit(
    lines: list[str],
    start: int,
    end: int,
    is_list: bool,
    *,
    path: str | None,
) -> Requirement | None:
    pieces: list[tuple[int, int, str]] = []
    for index in range(start, end):
        piece = _content_piece(lines[index], strip_list_marker=is_list and index == start)
        if piece is None:
            continue
        column, content = piece
        pieces.append((index + 1, column, content))
    if not pieces:
        return None
    origin: list[tuple[int, int]] = []
    parts: list[str] = []
    for offset, (line_number, column, content) in enumerate(pieces):
        if offset:
            origin.append((line_number, column))
            parts.append(" ")
        for char_index, _character in enumerate(content):
            origin.append((line_number, column + char_index))
        parts.append(content)
    text = "".join(parts)
    return Requirement(
        text=text,
        line_number=pieces[0][0],
        path=path,
        origin=tuple(origin),
    )


def _original_span(
    origin: tuple[tuple[int, int], ...], start: int, end: int
) -> tuple[int, int, int]:
    if not origin:
        return 1, start, end
    start = max(0, min(start, len(origin) - 1))
    start_line, start_col = origin[start]
    if end <= start:
        return start_line, start_col, start_col
    last = min(end - 1, len(origin) - 1)
    end_line, end_col = origin[last]
    if start_line == end_line:
        return start_line, start_col, end_col + 1
    last_on_start = start_col
    for index in range(start, last + 1):
        line, column = origin[index]
        if line != start_line:
            break
        last_on_start = column
    return start_line, start_col, last_on_start + 1
