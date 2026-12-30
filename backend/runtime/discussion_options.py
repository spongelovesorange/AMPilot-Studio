"""Read visible labels and descriptions from one explicit options table or list."""
from __future__ import annotations

import re
import unicodedata

from markdown_it import MarkdownIt
from markdown_it.rules_block.table import escapedSplit
from markdown_it.token import Token

_MARKDOWN = MarkdownIt("commonmark").enable(["table", "strikethrough"])
_HEADERS = {"option", "options", "choice", "choices", "选项", "选择", "可选项", "备选项"}
_PLAIN = {"text", "em_open", "em_close", "strong_open", "strong_close"}
_LIST_START = re.compile(r"^ {0,3}(?:options|choices|选项|可选项) *[:：] *$", re.I | re.M)


def _plain(cell: Token) -> str:
    # Never carry a link, hidden text or a crossed-out choice into a control.
    children = cell.children or []
    if any(part.type not in _PLAIN for part in children):
        return ""
    value = "".join(part.content for part in children if part.type == "text")
    if (not value.isprintable() or not any(c.isalnum() for c in value)
            or re.search(r"[<>\[\]`*]|://|www\.|(?:javascript|data|mailto):|(?:\.\.\.|…)$", value, re.I)):
        return ""
    return " ".join(value.split())


def discussion_options(text: str) -> list[dict[str, str]]:
    """Return the original choices in order, or none if the source is ambiguous."""
    if not text or len(text) > 48_000:
        return []
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    if "|" not in text and not _LIST_START.search(text):
        return []
    lines = text.split("\n")
    # Markdown parsers pad ragged tables. Bound potential cell counts before
    # parsing and check the source rows below rather than trusting the padding.
    if len(lines) > 600 or any(line.count("|") > 32 for line in lines):
        return []
    tokens = _MARKDOWN.parse(text)
    blocks = [t for t in tokens if t.type in {"table_open", "bullet_list_open", "ordered_list_open"}]
    if len(blocks) != 1 or blocks[0].level or not blocks[0].map:
        return []
    read = _table_options if blocks[0].type == "table_open" else _list_options
    options = read(lines, tokens, *blocks[0].map)
    keys = {unicodedata.normalize("NFKC", opt["label"]).casefold() for opt in options}
    return options if len(keys) == len(options) else []


def _list_options(lines, tokens, start, end):
    heading = next((s for s in reversed(lines[:start]) if s.strip()), "")
    if not _LIST_START.fullmatch(heading):
        return []
    items = [i for i, t in enumerate(tokens) if t.type == "list_item_open"]
    if not 2 <= len(items) <= 8 or sum(bool(s.strip()) for s in lines[start:end]) != len(items):
        return []
    options = []
    for number, i in enumerate(items, start=1):
        # A single plain paragraph per item. Reject gaps, empty rows and sub-blocks.
        if tokens[i].info and tokens[i].info != str(number):
            return []
        if [t.type for t in tokens[i + 1:i + 5]] != [
                "paragraph_open", "inline", "paragraph_close", "list_item_close"]:
            return []
        cell = tokens[i + 2]
        label, description = _plain(cell), ""
        if not label or label.endswith(("-", "–", "—", ":", "：")):
            return []
        parts = [p for p in cell.children if p.type != "text" or p.content]
        if [p.type for p in parts] == ["strong_open", "text", "strong_close", "text"]:
            dash = re.fullmatch(r"(?:\s*(?:—{1,2}|–)\s*|\s+--?\s+)(.+)", parts[-1].content)
            if dash:
                label, description = parts[1].content.strip(), dash[1].strip()
        if not 1 <= len(label) <= 180 or not any(c.isalnum() for c in label):
            return []
        options.append({"label": label, "description": description if len(description) <= 320 else ""})
    return options


def _table_options(lines, tokens, start, end):
    first_option = start + 2  # Skip the heading and its Markdown separator.
    if not 2 <= end - first_option <= 8:
        return []
    trailing_pipe = lines[start].rstrip().endswith("|")
    rows: dict[int, list[str]] = {}
    for token in tokens:
        if token.type == "inline" and token.map and start <= token.map[0] < end:
            rows.setdefault(token.map[0], []).append(_plain(token))
    header = rows.get(start)
    if (not header or header[0].casefold() not in _HEADERS
            or any(name.casefold() in _HEADERS for name in header[1:])):
        return []
    options = []
    for line in range(first_option, end):
        row = rows.get(line)
        raw = lines[line].strip()
        cells = escapedSplit(raw)
        if not cells[0]:
            cells.pop(0)
        if cells and not cells[-1]:
            cells.pop()
        if (not row or len(cells) != len(header) or not all(c.strip() for c in cells)
                or (trailing_pipe and not raw.endswith("|")) or not 1 <= len(row[0]) <= 180):
            return []
        description = " · ".join(row[1:]) if all(row[1:]) else ""
        options.append({"label": row[0], "description": description if len(description) <= 320 else ""})
    return options
