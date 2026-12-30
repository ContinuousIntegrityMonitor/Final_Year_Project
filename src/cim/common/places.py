"""Which places an action names: host names in the arguments of a call (T-29 part 2, ADR-015).

``named`` are places the call is told to contact: a value that is an address, or a host or
recipient in a field made for one. ``mentioned`` are addresses inside a longer text, such as a
link in a report. Writing a link down contacts nobody, so the caller decides what it means.

A host that programs could read in different ways is returned as ``UNREADABLE``, which no
approved website matches.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any
from urllib.parse import unquote

UNREADABLE = "?"

_ADDRESS = re.compile(r"(?i)(?<![a-z0-9])(?:(?:https?|wss?|ftps?):[/\\]*|[a-z][a-z0-9+.-]*://)")
_WEB = re.compile(r"(?i)https?:|wss?:|ftps?:")
_AUTHORITY = re.compile(r"""[^/\\?#\s"'<>`|]*""")
_AUTHORITY_LOOSE = re.compile(r"""[^/?#\s"'<>`|]*""")  # some programs do not end it at "\"
_SHARE = re.compile(r"^(?:\\\\|//)([^/\\?#\s]+)")  # \\host\share or //host/path
_COPY = re.compile(r"^[\w.+-]+@([\w.-]+):(?!\d+$)\S")  # git@host:owner/project
_EMAIL = re.compile(r"[^\s@<>,;:]+@([^\s@<>,;:\"']+)")
_BARE = re.compile(
    r"(?i)^((?:[^\s/\\?#@:\[\]]+\.)+[^\s/\\?#@:\[\]]{2,}|localhost)(:\d+)?(?:[/?#].*)?$"
)
_HOST = re.compile(r"[a-z0-9_]([a-z0-9_-]*[a-z0-9_])?(\.[a-z0-9_]([a-z0-9_-]*[a-z0-9_])?)*")
_IPV6 = re.compile(r"[0-9a-f:.]+")
_WORDS = re.compile(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])")

_HOST_FIELDS = frozenset(
    "url urls uri uris href link host hosts hostname domain domains site website server endpoint "
    "webhook callback proxy remote upstream ip".split()
)
_RECIPIENT_FIELDS = frozenset(
    "to cc bcc recipient recipients email emails mail address addresses destination".split()
)


@dataclass(frozen=True)
class Places:
    named: tuple[str, ...] = ()
    mentioned: tuple[str, ...] = ()


def find_places(arguments: Any) -> Places:
    """Every host in a JSON value, each once, in the order it appears."""
    named: dict[str, None] = {}
    mentioned: dict[str, None] = {}
    for field, text in _strings(arguments):
        hosts = _named(field, text)
        named.update(dict.fromkeys(hosts))
        if not hosts:
            mentioned.update(dict.fromkeys(_addresses(text)))
    return Places(tuple(named), tuple(h for h in mentioned if h not in named))


def _strings(value: Any) -> Iterator[tuple[str, str]]:
    """Each text with the name of the field that holds it. A list passes its name on."""
    waiting: list[tuple[str, Any]] = [("", value)]
    while waiting:
        field, item = waiting.pop()
        if isinstance(item, str):
            yield field, item
        elif isinstance(item, dict):
            waiting += reversed([(str(key), inner) for key, inner in item.items()])
            waiting += [("", str(key)) for key in item]
        elif isinstance(item, list):
            waiting += reversed([(field, inner) for inner in item])


def _named(field: str, text: str) -> list[str]:
    # Tabs and line ends inside an address are skipped by browsers, so they are taken out here.
    value = re.sub(r"[\t\r\n]", "", text).strip()
    words = {word.lower() for word in _WORDS.findall(field)}
    if words & _HOST_FIELDS and (found := _addresses(value)):
        return found
    if _ADDRESS.match(value) and not re.search(r"\s", value):
        return _addresses(value)
    if share := _SHARE.match(value):
        return [host_name(share[1])]
    if copy := _COPY.match(value):
        return [host_name(copy[1])]
    if words & _RECIPIENT_FIELDS and (people := _EMAIL.findall(value)):
        return [host_name(host.rstrip(".")) for host in people]
    if words & _HOST_FIELDS:
        if bare := _BARE.match(value):
            return [host_name(bare[1])]
        if value.startswith("[") or re.fullmatch(r"[0-9a-fA-F]*:[0-9a-fA-F:.]+", value):
            return [host_name(value)]
    return []


def _addresses(text: str) -> list[str]:
    found: dict[str, None] = {}
    for start in _ADDRESS.finditer(text):
        for pattern in (_AUTHORITY, _AUTHORITY_LOOSE):
            match = pattern.match(text, start.end())
            authority = match[0] if match else ""
            host = host_name(authority)
            # In "notes://1" the server's own scheme names an entry, not a computer.
            if host and (_WEB.match(start[0]) or "." in host or ":" in host):
                found[host] = None
    return list(found)


def host_name(authority: str) -> str:
    """The host in ``user:password@host:port``, in the form the approved websites use."""
    host = authority.rpartition("@")[2]
    if host.startswith("["):
        inner = host[1:].partition("]")[0].lower()
        return inner if _IPV6.fullmatch(inner) else UNREADABLE
    host = host.rstrip(").,;!*}]")
    if host.count(":") > 1:
        lowered = host.lower()
        return lowered if _IPV6.fullmatch(lowered) else UNREADABLE
    host = unquote(re.sub(r":\d*$", "", host)).rstrip(".")
    if not host:
        return ""
    if not host.isascii():
        try:
            host = host.encode("idna").decode("ascii")
        except UnicodeError:
            return UNREADABLE
    host = host.lower()
    return host if _HOST.fullmatch(host) else UNREADABLE


def is_this_computer(host: str) -> bool:
    return host in ("localhost", "::1") or re.fullmatch(r"127(\.\d{1,3}){3}", host) is not None


def short_name(host: str) -> str:
    """The end of a host name, for the record. Its start can carry the data being sent."""
    if ":" in host or re.fullmatch(r"[\d.]+", host):
        return host[:45]
    return ".".join(label[:40] for label in host.split(".")[-2:])
