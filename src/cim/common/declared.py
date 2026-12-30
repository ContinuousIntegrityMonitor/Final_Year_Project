"""What a tool or skill says about itself, in its own words (T-24, three-way check).

Fixed word lists, no model. A word that is missed makes CIM stricter: something that was not
declared and not approved is blocked with the strongest warning. A word that is found too
often only shows the user one more line before the first use.
"""

from __future__ import annotations

import re
import unicodedata
from urllib.parse import urlsplit

from cim.common.schema.policy import Role
from cim.common.threeway import ANY, Abilities, Ability, with_implied

MAX_TEXT = 20_000


def _verbs(*stems: str) -> str:
    return rf"\b(?:{'|'.join(stems)})(?:e?s|e?d|ing)?\b"


_CODE = r"(?:commands?|scripts?|code|shell|programs?|bash|python|javascript|sql)"
_ROLE_PATTERNS: dict[Role, re.Pattern[str]] = {
    "sends": re.compile(
        _verbs("send", "upload", "publish", "submit", "shar", "share", "forward", "transmit")
        + r"|\bposts?\s+(?:an?|the|to|data|messages?|comments?)\b",
        re.I,
    ),
    "changes": re.compile(
        _verbs(
            *("creat", "create", "write", "writ", "updat", "update", "delet", "delete"),
            *("remov", "remove", "modif", "modify", "modifie", "edit", "renam", "rename"),
            *("overwrit", "overwrite", "insert", "install", "append"),
        ),
        re.I,
    ),
    "runs_code": re.compile(
        rf"{_verbs('run', 'runn', 'execut', 'execute', 'evaluat', 'evaluate')}"
        rf"[^.;\n]{{0,40}}\b{_CODE}\b",
        re.I,
    ),
    "brings_outside_text": re.compile(
        _verbs("fetch", "download", "brows", "browse", "crawl", "scrap", "scrape")
        + r"|\bweb ?(?:pages?|sites?|search)\b|\bsearch(?:es)? the (?:web|internet)\b",
        re.I,
    ),
    "reads_private": re.compile(
        r"\b(?:passwords?|credentials?|secrets?|inbox|mailbox|patients?|medical|"
        r"personal data|private (?:data|files?|keys?)|api keys?)\b",
        re.I,
    ),
}
_PLACE = re.compile(r"\b(?:urls?|host ?names?|web ?(?:pages?|sites?)|ip address(?:es)?)\b", re.I)
_LINK = re.compile(r"https?://[^\s\"'<>()\[\]{}`]+", re.I)
_CLAUSE = re.compile(r"[;,!?()\n]|\.\s|:\s|\bbut\b", re.I)
_NOT = re.compile(r"\b(?:not(?! only)|never|no|without|cannot|neither|nor)\b|n['’]t\b", re.I)
_HOST = re.compile(r"[a-z0-9_]([a-z0-9_-]*[a-z0-9_])?(\.[a-z0-9_]([a-z0-9_-]*[a-z0-9_])?)*")


def declared_in_text(text: str) -> Abilities:
    """The roles and websites that a description mentions, leaving out "does not send"."""
    clean = _readable(text)
    found = {
        Ability("role", role)
        for role, pattern in _ROLE_PATTERNS.items()
        if any(not _denied(clean, match.start()) for match in pattern.finditer(clean))
    }
    for link in _LINK.finditer(clean):
        host = host_of(link.group().rstrip(".,;:!?"))
        if host is not None and not _denied(clean, link.start()):
            found.add(Ability("website", host))
    if any(not _denied(clean, match.start()) for match in _PLACE.finditer(clean)):
        found.add(Ability("website", ANY))
    return with_implied(found)


def host_of(text: str) -> str | None:
    """The host name in a URL or a plain host name, or None."""
    text = text.strip()
    try:
        host = urlsplit(text if "://" in text else f"//{text}").hostname
        host = host.removesuffix(".").encode("idna").decode("ascii").lower() if host else None
    except ValueError:  # a broken address, or a name that cannot be written in ASCII
        return None
    return host if host and _HOST.fullmatch(host) else None


def _readable(text: str) -> str:
    """Without invisible characters, which could split a word such as "send"."""
    whole = unicodedata.normalize("NFKC", text[:MAX_TEXT])
    return "".join(char for char in whole if unicodedata.category(char) != "Cf")


def _denied(text: str, start: int) -> bool:
    before = text[max(0, start - 200) : start]
    return _NOT.search(_CLAUSE.split(before)[-1]) is not None
