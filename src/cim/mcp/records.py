"""How many records an answer holds, such as patients or customers (T-29, ADR-019).

A tool may show one patient, and the same tool may hand over the whole clinic. No rule about
places sees the difference, because the agent is allowed to have the answer. So CIM counts.

It counts what looks like a list: rows of a table, items of a list, lines that are each an
object, or the same field name again and again. An answer in ordinary sentences has none of
these and counts as one record. A server that hides its records in prose is not noticed; the
limit is against a tool that gives too much, not against a server that lies.
"""

from __future__ import annotations

import csv
import json
import re
from collections import Counter
from typing import Any

MOST_TEXT = 5_000_000
_FIELD = re.compile(r'^[\s>*-]*"?([A-Za-z_][\w -]{0,40}?)"?\s*[:=]\s*\S', re.MULTILINE)
_MARKDOWN_LINE = re.compile(r"^\s*\|.*\|\s*$", re.MULTILINE)
_MARKDOWN_RULE = re.compile(r"^\s*\|[\s:|-]+\|\s*$", re.MULTILINE)
_BULLET = re.compile(r"^\s{0,3}(?:[-*+•]|\d+[.)])\s+\S", re.MULTILINE)


def count_records(result: dict[str, Any]) -> int:
    """The records in the result of one call. An empty answer has none."""
    texts = 0
    content = result.get("content", result.get("contents", result.get("messages")))
    for item in content if isinstance(content, list) else ():
        if isinstance(item, dict):
            inner = item.get("resource", item.get("content", item))
            text = inner.get("text") if isinstance(inner, dict) else inner
            if isinstance(text, str):
                texts += in_text(text)
    # A server gives the same data twice: as text for older clients, and as an object.
    return max(texts, in_value(result.get("structuredContent")))


def in_text(text: str) -> int:
    stripped = text[:MOST_TEXT].strip()
    if not stripped:
        return 0
    if stripped[0] in "[{":
        try:
            return in_value(json.loads(stripped))
        except (ValueError, RecursionError):
            pass
    lines = [line for line in stripped.splitlines() if line.strip()]
    objects = sum(1 for line in lines if line.strip().startswith("{") and line.rstrip()[-1] == "}")
    rows = max(0, len(_MARKDOWN_LINE.findall(stripped)) - 2 * len(_MARKDOWN_RULE.findall(stripped)))
    fields = Counter(name.casefold() for name in _FIELD.findall(stripped))
    most = max(fields.values(), default=0)
    bullets = len(_BULLET.findall(stripped))
    return max(1, objects, rows, most, 0 if rows else _table(lines), bullets)


def in_value(value: Any) -> int:
    """The biggest list of objects in there, lists inside other lists added up."""
    if value is None:
        return 0
    found = 1
    level = [value]
    while level:
        following: list[Any] = []
        records = 0
        for item in level:
            children = item if isinstance(item, list) else []
            if isinstance(item, dict):
                children = list(item.values())
                # {"P-001": {...}, "P-002": {...}} is a list as well.
                if len(children) > 1 and all(isinstance(child, dict) for child in children):
                    records += len(children)
            elif isinstance(item, list):
                records += sum(1 for child in item if child not in (None, "", [], {}))
            following += [child for child in children if isinstance(child, dict | list)]
        found = max(found, records)
        level = following
    return found


def _table(lines: list[str]) -> int:
    """Rows of a table with commas, tabs or semicolons. The first line has the names."""
    for sign in ("\t", ";", ",", "|"):
        if lines[0].count(sign) < 1:
            continue
        try:
            widths = [len(row) for row in csv.reader(lines, delimiter=sign)]
        except csv.Error:
            continue
        same = widths.count(widths[0])
        if widths[0] > 1 and same > 2 and same >= 0.8 * len(widths):
            return same - 1
    return 0
