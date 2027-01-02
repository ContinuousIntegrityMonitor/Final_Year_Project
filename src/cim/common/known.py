"""Known passwords and keys: is one of them in this text? (T-29 part 2, ADR-015)

The values come from this process's environment and from the usual key files. They stay in
memory: no copy and no hash is written anywhere. A match is a reason to hold. No match proves
nothing, because encrypted or reworded data cannot be recognised; the session mark covers that.
"""

from __future__ import annotations

import base64
import binascii
import codecs
import html
import json
import os
import re
import unicodedata
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import unquote

KEY_FILES = (
    "~/.ssh/id_rsa",
    "~/.ssh/id_ed25519",
    "~/.ssh/id_ecdsa",
    "~/.aws/credentials",
    "~/.netrc",
    "~/.git-credentials",
    "~/.npmrc",
    "~/.pypirc",
    ".env",
    ".env.local",
    ".env.production",
)
LAYERS = 3  # Base64 inside Base64 inside percent-encoding is still read
DECODE_LIMIT = 256_000  # characters of a message that are decoded; the rest is only compared
_BUDGET = 4_000_000  # characters produced by decoding, so a message cannot stall CIM
_GAP = "\ue000"  # between decoded pieces that are searched in one go: no value spans it
_MAX_FILE = 1_000_000
_WINDOWS = os.name == "nt"

SHORTEST_KEY = 8  # a value whose name says that it is a password or key
_MIN_OTHER = 20
_MIN_SQUASHED = 12
_PIECE = 12

SECRET_NAME = re.compile(
    r"(?i)token|secret|passw(or)?d|passphrase|api_?key|access_?key|private_?key|credential|"
    r"^key$|_key$|_auth$|_pat$"
)
_SETTING = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][\w./:-]*)\s*=\s*(.*?)\s*$")
_PATH = re.compile(r"[/\\~]|\.{1,2}[/\\]|[A-Za-z]:[/\\]")  # how a file's path can start
_NETWORK = re.compile(r"[/\\]{2}")
_NOT_TEXT = re.compile(f"[^0-9a-z{_GAP}]+")
_BASE64 = re.compile(r"[A-Za-z0-9+/_-]{16,}")
_HEX = re.compile(r"[0-9a-fA-F]{16,}")
_MARKS = (
    (codecs.BOM_UTF8, "utf-8-sig"),
    (codecs.BOM_UTF32_LE, "utf-32"),  # starts like UTF-16, so it is tried first
    (codecs.BOM_UTF32_BE, "utf-32"),
    (codecs.BOM_UTF16_LE, "utf-16"),
    (codecs.BOM_UTF16_BE, "utf-16"),
)
# The digits of Urdu, Arabic and other scripts, and the wide letters of Asian fonts.
_OTHER_SIGN = re.compile(r"[^\D0-9]|[\uff21-\uff3a\uff41-\uff5a]")
_ESCAPE = re.compile(r"\\u([0-9a-fA-F]{4})|\\x([0-9a-fA-F]{2})")


@dataclass(frozen=True)
class _Value:
    label: str  # the variable or file it came from, never the value
    exact: str
    squashed: str  # "" when too short to compare this way
    pieces: tuple[str, ...]


class KnownSecrets:
    def __init__(self, values: Iterable[tuple[str, str]]) -> None:
        self._values = tuple(_value(label, text) for label, text in dict.fromkeys(values))

    def __len__(self) -> int:
        return len(self._values)

    def find(self, value: Any) -> str | None:
        """Where the secret in this JSON value came from, or None."""
        if not self._values:
            return None
        text = "\n".join(_texts(value))
        for reading in _readings(text):
            if (label := self._match(reading)) is not None:
                return label
        return None

    def _match(self, text: str) -> str | None:
        squashed = _squash(text)
        backwards = squashed[::-1]
        for known in self._values:
            if known.exact in text:
                return known.label
            for wanted in (known.squashed, *known.pieces):
                if wanted and (wanted in squashed or wanted in backwards):
                    return known.label
        return None


def load_known(
    env: Mapping[str, str] | None = None, files: Iterable[str | Path] = KEY_FILES
) -> KnownSecrets:
    """Read the values once, when CIM starts. A file that cannot be read is skipped."""
    source = os.environ if env is None else env
    found = [
        (name, value.strip())
        for name, value in source.items()
        if SECRET_NAME.search(name) and _usable(value.strip(), SHORTEST_KEY)
    ]
    for file in files:
        path = Path(os.path.expanduser(file))
        try:
            if path.stat().st_size > _MAX_FILE:
                continue
            text = _as_text(path.read_bytes())
        except (OSError, ValueError):
            continue
        found += [(path.name, value) for value in _in_file(text)]
    return KnownSecrets(found)


def _as_text(raw: bytes) -> str:
    """Notepad and PowerShell can save a key file as UTF-16, with or without a mark in front."""
    for start, encoding in _MARKS:
        if raw.startswith(start):
            return raw.decode(encoding, errors="replace")
    if raw[1::2].count(0) > len(raw) // 4:
        return raw.decode("utf-16-le", errors="replace")
    if raw[::2].count(0) > len(raw) // 4:
        return raw.decode("utf-16-be", errors="replace")
    return raw.decode("utf-8", errors="replace")  # one bad byte must not hide the other keys


def _in_file(text: str) -> Iterator[str]:
    if "PRIVATE KEY-----" in text:
        body = "".join(line.strip() for line in text.splitlines() if "-----" not in line)
        if _usable(body, _MIN_OTHER):
            yield body
        return
    previous = ""
    for line in text.splitlines():
        if line.lstrip().startswith(("#", ";")):
            continue
        if setting := _SETTING.match(line):
            name, value = setting[1], setting[2].strip("\"'")
            shortest = SHORTEST_KEY if SECRET_NAME.search(name) else _MIN_OTHER
            if _usable(value, shortest) and (shortest == SHORTEST_KEY or _looks_random(value)):
                yield value
            continue
        for word in line.split():  # .netrc: "password abc"; .git-credentials: a web address
            if previous == "password" and _usable(word, SHORTEST_KEY):
                yield word
            elif login := re.match(r"\w+://[^/@:]*:([^/@]+)@", word):
                if _usable(password := unquote(login[1]), SHORTEST_KEY):
                    yield password
            previous = word


def _usable(value: str, shortest: int) -> bool:
    if len(value) < shortest or len(set(value)) < 5:
        return False
    return not _names_a_file(value)


def _names_a_file(value: str) -> bool:
    """Is this value only the path of a file or folder that exists?

    On Windows a network path is not looked up: that would contact its host, and the value can
    come from a downloaded project's .env. It stays protected, like any other value.
    """
    if not _PATH.match(value) or (_WINDOWS and _NETWORK.match(value)):
        return False
    return os.path.exists(os.path.expanduser(value))


def _looks_random(value: str) -> bool:
    return bool(re.search(r"\d", value) and re.search(r"[A-Za-z]", value) and " " not in value)


def _value(label: str, text: str) -> _Value:
    squashed = _squash(text.replace(_GAP, " "))
    if len(squashed) < _MIN_SQUASHED:
        return _Value(label, text, "", ())
    # The first piece is left out: many keys of one kind begin the same way ("sk-ant-api03").
    pieces = (squashed[at : at + _PIECE] for at in range(_PIECE, len(squashed), _PIECE))
    return _Value(
        label, text, squashed, tuple(p for p in pieces if len(p) == _PIECE and len(set(p)) > 5)
    )


def _plain_sign(found: re.Match[str]) -> str:
    sign = found[0]
    return str(unicodedata.decimal(sign)) if sign.isdecimal() else chr(ord(sign) - 0xFEE0)


def _squash(text: str) -> str:
    """Letters and digits only, so added spaces, dashes or capitals do not hide a value.

    The gaps between decoded pieces stay, so that two pieces never make up a value together.
    """
    if not text.isascii():
        text = _OTHER_SIGN.sub(_plain_sign, text)
    return _NOT_TEXT.sub("", text.lower())


def _texts(value: Any) -> Iterator[str]:
    """Every text and number. Field names come last: between them they would split a value."""
    names: list[str] = []
    waiting = [value]
    while waiting:
        item = waiting.pop()
        if isinstance(item, str):
            yield item
        elif isinstance(item, dict):
            names += item
            waiting += reversed(item.values())
        elif isinstance(item, list):
            waiting += reversed(item)
        elif isinstance(item, int | float) and not isinstance(item, bool):
            yield json.dumps(item)
    yield from names


def _readings(text: str) -> Iterator[str]:
    """The text, and what it says after decoding, a few layers deep.

    An ordinary mail gives some 250 short pieces. Each layer is one text: on Windows a single
    search with a pattern can take ten times as long as usual for as long as the program runs,
    and with several searches per piece that made every message wait (entry 59).
    """
    yield text.replace(_GAP, " ")
    layer, budget = [text[:DECODE_LIMIT]], _BUDGET
    for _ in range(LAYERS):
        following = []
        for decoded in _decoded(layer):
            budget -= len(decoded)
            if budget < 0:
                break
            following.append(decoded)
        if not following:
            return
        yield _joined(following)
        if budget < 0:
            return
        layer = following


def _joined(pieces: list[str]) -> str:
    return _GAP.join(piece.replace(_GAP, " ") for piece in pieces)


def _decoded(pieces: list[str]) -> Iterator[str]:
    for text in pieces:
        if "%" in text and (plain := unquote(text, errors="replace")) != text:
            yield plain
        if "&" in text and (plain := html.unescape(text)) != text:
            yield plain
        if (
            "\\" in text
            and (plain := _ESCAPE.sub(lambda m: chr(int(m[1] or m[2], 16)), text)) != text
        ):
            yield plain
    # No run of Base64 or hex goes over a gap, so these look at all pieces together.
    together = _joined(pieces)
    # A value can start anywhere inside a longer run, so every alignment is tried.
    for run in _BASE64.findall(re.sub(r"\s+", "", together)):
        standard = run.replace("-", "+").replace("_", "/")
        for start in range(4):
            usable = (len(standard) - start) // 4 * 4
            tail = standard[start + usable :]
            block = standard[start : start + usable] + (tail.ljust(4, "=") if len(tail) > 1 else "")
            try:
                yield base64.b64decode(block).decode("latin-1")
            except (binascii.Error, ValueError):
                continue
    for run in _HEX.findall(re.sub(r"\\x|0x|[\s:,-]+", "", together)):
        for start in range(2):
            yield bytes.fromhex(run[start : start + (len(run) - start) // 2 * 2]).decode("latin-1")
