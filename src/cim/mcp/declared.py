"""What an MCP tool declares, and what one call is about to use (T-24, three-way check).

The server writes all of this, so it is never trusted to allow anything. A safety label can add
an ability and never take one away: a tool that says `readOnlyHint` and also "deletes files"
still declares that it changes things.
"""

from __future__ import annotations

import os
import re
from collections.abc import Iterator, Mapping
from typing import Any
from urllib.parse import unquote

from cim.common.declared import declared_in_text, host_of
from cim.common.threeway import ANY, Abilities, Ability, AbilityKind, with_implied

MAX_DEPTH = 8
MAX_FIELDS = 2000

_FIELD_WORDS: dict[AbilityKind, frozenset[str]] = {
    "website": frozenset(
        "url urls uri uris host hosts hostname domain domains endpoint webhook website".split()
    ),
    "folder": frozenset(
        "path paths file files filename filepath dir directory folder folders".split()
    ),
    "program": frozenset("command commands cmd shell script executable".split()),
}
_RECIPIENTS = frozenset("recipient recipients to cc bcc".split())
_WEB_FORMATS = frozenset({"uri", "url", "hostname", "idn-hostname", "ipv4", "ipv6"})
_WORD = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+")
_LOCAL_PATH = re.compile(r"[/\\~]|[A-Za-z]:[/\\]")
# In a field for websites "/x" can be a page and "//x" a host, but these are always files.
_NEVER_A_WEBSITE = re.compile(r"(?i)file:|~[/\\]|\\|[a-z]:[/\\]")
_HOME = re.compile(
    r"(?i)^(\$HOME|\$\{HOME\}|%USERPROFILE%|%HOMEDRIVE%%HOMEPATH%|"
    r"\$env:USERPROFILE|\$\{env:USERPROFILE\})(?=[/\\]|$)"
)
_WINDOWS = os.name == "nt"


def declared_by(tool: Mapping[str, Any]) -> Abilities:
    """Everything a `tools/list` entry says the tool can do. Never raises on a bad entry."""
    found: set[Ability] = set()
    for key in ("name", "title", "description"):
        text = tool.get(key)
        if isinstance(text, str):
            found |= declared_in_text(" ".join(_WORD.findall(text)) if key == "name" else text)
    found |= _labels(tool.get("annotations"))
    schema = tool.get("inputSchema", tool.get("input_schema"))
    for name, field in _fields(schema):
        found |= _field_declares(name, field)
    return with_implied(found)


def used_by_call(arguments: Any) -> Abilities:
    """Folders and websites that a call's arguments name, whether or not the schema has them.

    A field counts by its name, so a link inside a message is not a website being contacted.
    A relative path is left out: only the server knows what it is relative to.
    """
    found: set[Ability] = set()
    for name, value in _values(arguments):
        kind = _field_kind(name)
        path = _as_path(value)
        if kind == "website" and not any(map(_NEVER_A_WEBSITE.match, (value.strip(), path))):
            host = host_of(value)
            found.add(Ability("website", ANY if host is None else host))
        elif kind in ("website", "folder") and _is_local(path):
            found.add(Ability("folder", path))
    return frozenset(found)


def as_paths(text: str) -> Iterator[str]:
    """The file paths this text can mean."""
    text = text.strip()
    if text.lower().startswith("file:"):
        text = unquote(re.sub(r"(?i)^file:(//(localhost)?(?=/))?", "", text))
    text = _HOME.sub("~", text)
    if not text or "\0" in text or "\n" in text:
        return
    yield text
    # "/C:/x" is how an address writes C:/x. On Linux it can be a folder, so both are tried.
    if (drive := re.sub(r"^[/\\]+(?=[A-Za-z]:)", "", text)) != text:
        yield drive


def _as_path(text: str) -> str:
    """The one path that this system would open. A text that holds no usable path stays as it is."""
    paths = list(as_paths(text)) or [text]
    return paths[-1] if _WINDOWS else paths[0]


def _labels(annotations: Any) -> set[Ability]:
    # A label that is absent says nothing. Reading it as the protocol's worst-case default
    # would warn about every tool that has no labels.
    if not isinstance(annotations, Mapping):
        return set()
    found: set[Ability] = set()
    if annotations.get("readOnlyHint") is False or annotations.get("destructiveHint") is True:
        found.add(Ability("role", "changes"))
    if annotations.get("openWorldHint") is True:
        found.add(Ability("website", ANY))
    return found


def _field_declares(name: str, field: Mapping[str, Any]) -> set[Ability]:
    if _RECIPIENTS.intersection(_words(name)):
        return {Ability("role", "sends")}
    kind = _field_kind(name)
    if field.get("format") in _WEB_FORMATS:
        kind = "website"
    if kind is None:
        return set()
    if kind == "program":
        return {Ability("role", "runs_code")}
    choices = field.get("enum", [field["const"]] if "const" in field else None)
    if kind == "website" and isinstance(choices, list) and choices:
        hosts = [host_of(choice) if isinstance(choice, str) else None for choice in choices]
        return {Ability("website", host or ANY) for host in hosts}
    return {Ability(kind, ANY)}


def _field_kind(name: str) -> AbilityKind | None:
    words = _words(name)
    # The last word says what a field is: "script_path" is a path, "url_file" is a file.
    for word in reversed(_words(name)):
        for kind, known in _FIELD_WORDS.items():
            if word in known:
                return kind
    return "program" if words == ["code"] else None


def _words(name: str) -> list[str]:
    return [word.lower() for word in _WORD.findall(name)]


def _is_local(value: str) -> bool:
    return _LOCAL_PATH.match(value) is not None or ".." in re.split(r"[/\\]", value)


def _fields(schema: Any) -> Iterator[tuple[str, Mapping[str, Any]]]:
    """Every named field in a JSON schema, nested ones too, within fixed limits."""
    waiting: list[tuple[Any, int]] = [(schema, 0)]
    count = 0
    while waiting:
        node, depth = waiting.pop()
        if isinstance(node, list):
            waiting += [(item, depth) for item in node[:MAX_FIELDS]]
            continue
        if not isinstance(node, Mapping) or depth > MAX_DEPTH:
            continue
        properties = node.get("properties")
        if isinstance(properties, Mapping):
            for name, field in properties.items():
                if count == MAX_FIELDS:
                    return
                count += 1
                if isinstance(field, Mapping):
                    yield str(name), field
                    waiting.append((field, depth + 1))
        for key in ("items", "anyOf", "oneOf", "allOf", "additionalProperties"):
            waiting.append((node.get(key), depth + 1))
        for key in ("$defs", "definitions"):
            shared = node.get(key)
            if isinstance(shared, Mapping):
                waiting += [(item, depth + 1) for item in shared.values()]


def _values(arguments: Any) -> Iterator[tuple[str, str]]:
    """Every text in the arguments, with the name of the field that holds it."""
    waiting: list[tuple[str, Any]] = [("", arguments)]
    while waiting:
        name, value = waiting.pop()
        if isinstance(value, Mapping):
            waiting += [(str(key), item) for key, item in value.items()]
        elif isinstance(value, list):
            waiting += [(name, item) for item in value]
        elif isinstance(value, str) and value:
            yield name, value
