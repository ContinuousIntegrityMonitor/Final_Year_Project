"""Which version of what a server offers is approved, read from the records (T-24 part 2, ADR-016).

A record can say "approved" and still not count, because anything on this account can add one. It
counts when it is the first version that was seen (ADR-012), or when the user signed exactly
that version. Blocking mode, `cim mcp-approve`, `cim status` and the dashboard all ask it.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from cim.mcp.inventory import entry_digest

Entries = dict[str, Any]


def digests_of(part: str, entries: Mapping[str, Any]) -> dict[str, str]:
    if part == "prompt_text":  # these entries are digests already
        return {name: str(value) for name, value in entries.items()}
    return {name: entry_digest(value) for name, value in entries.items()}


def offer_digest(part: str, entries: Mapping[str, Any]) -> str:
    return entry_digest(digests_of(part, entries))


def in_force(part: str, said: Iterable[Entries], signed: Iterable[str]) -> Entries | None:
    """What is approved. `said`: every version recorded as approved, oldest first.
    `signed`: the digests the user signed, newest last. None when nothing was seen yet.
    """
    versions = list(said)
    if not versions:
        return None
    by_digest = {offer_digest(part, entries): entries for entries in versions}
    chosen = [by_digest[digest] for digest in signed if digest in by_digest]
    if part != "prompt_text":
        return chosen[-1] if chosen else versions[0]
    found: Entries = {}
    for entries in versions:  # prompts are met one at a time: the first text of each counts
        for name, value in entries.items():
            found.setdefault(name, value)
    for entries in chosen:
        found.update(entries)
    return found
