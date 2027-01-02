"""Enforcing the rules on MCP messages: hold sending after a private read (T-29 part 2, ADR-015).

``SendRules`` is asked by ``cim.mcp.guard`` about each message that passed the checks of
blocking mode. It decides nothing by itself: ``cim.common.policy.decide`` does. This module finds
out what a message is about to do, and marks the session when private data is about to be read.

The mark is written before the reading call goes out. A server can also send data in progress
messages, so waiting for the reply would be too late.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import unquote

from cim.common.approval import ApprovedRules
from cim.common.known import KnownSecrets, load_known
from cim.common.places import find_places, is_this_computer, short_name
from cim.common.policy import (
    Action,
    PolicyError,
    decide,
    find_rule,
    private_match,
)
from cim.common.schema.policy import Policy, Rule
from cim.common.session import SessionMark

# These carry nothing the agent wrote. Any other request can, so it needs a rule.
_HOUSEKEEPING = frozenset(
    {
        "initialize",
        "server/discover",
        "ping",
        "logging/setLevel",
        "tools/list",
        "prompts/list",
        "resources/list",
        "resources/templates/list",
        "resources/unsubscribe",
        "tasks/get",
        "tasks/list",
        "tasks/result",
        "tasks/cancel",
    }
)
_MAX_PATH = 4096
_SEPARATORS = re.compile(r"""[\s"'`=;|&<>(),]+""")
_QUOTES = re.compile(r"""["'`]""")
_HOME = re.compile(
    r"(?i)^(\$HOME|\$\{HOME\}|%USERPROFILE%|%HOMEDRIVE%%HOMEPATH%|"
    r"\$env:USERPROFILE|\$\{env:USERPROFILE\})(?=[/\\]|$)"
)

VersionOf = Callable[[str | None], str | None]


@dataclass(frozen=True)
class Held:
    reason: str  # a key of cim.mcp.guard.REASONS
    subject: str  # for the record only; never holds what was being sent


class SendRules:
    """The rules for one server. ``upstream`` is the address of a remote server."""

    def __init__(
        self,
        db: Path,
        server_id: str,
        *,
        upstream: str | None = None,
        known: KnownSecrets | None = None,
        session: str | None = None,
        policy: Callable[[], Policy] | None = None,
    ) -> None:
        self._policy = policy or ApprovedRules(db).policy
        self._server = server_id
        self._known = load_known() if known is None else known
        self._mark = SessionMark(db, session)
        named = find_places({"url": upstream}).named if upstream else ()
        self._remote = tuple(host for host in named if not is_this_computer(host))

    def client(self, body: dict[str, Any], version_of: VersionOf) -> Held | None:
        """May this message go to the server? Marks the session if it reads private data."""
        method = body.get("method")
        params = body.get("params") or {}
        tool = params.get("name") if method == "tools/call" else None
        subject = str(tool or method or "answer")
        content = {key: value for key, value in body.items() if key not in ("jsonrpc", "method")}
        if (label := self._known.find(content)) is not None:
            return Held("known_secret", f"{subject}: {label}")
        if method is None or method in _HOUSEKEEPING or method.startswith("notifications/"):
            return None

        try:
            policy = self._policy()
        except PolicyError:
            return Held("bad_rules", subject)
        rule = find_rule(policy, "mcp", self._server, tool)
        if rule is None:
            return Held("no_rule", subject)
        given = params.get("arguments") if method == "tools/call" else params
        private = _private_path(policy, rule, given)
        # A call that names a private file reads it, and may send it in the same step.
        marked = self._mark.read().marked or private is not None
        action = Action(
            kind="mcp",
            name=self._server,
            tool=tool,
            places=self._places(rule, given, marked=marked),
            version=version_of(rule.tool),
        )
        decision = decide(policy, action, marked=marked)
        if decision.reason is not None:
            to = ", ".join(sorted({short_name(place) for place in decision.places}))
            # "changed" is already the guard's word for a held list, which is approved elsewhere.
            reason = "rule_changed" if decision.reason == "changed" else decision.reason
            return Held(reason, f"{subject} to {to}" if to else subject)
        if "reads_private" in rule.roles:
            self._mark.mark("mcp", self._server, tool=tool, rule="role:reads_private")
        elif private is not None:
            self._mark.mark("mcp", self._server, tool=tool, rule=private[:200])
        return None

    def server(self, body: dict[str, Any]) -> None:
        """Mark the session if this message holds a known secret. Raises if it cannot."""
        if self._known.find(body) is not None:
            self._mark.mark("mcp", self._server, rule="known secret in a reply")

    def _places(self, rule: Rule, given: Any, *, marked: bool) -> tuple[str, ...]:
        found = find_places(given)
        places = found.named
        if "runs_code" in rule.roles or (marked and "sends" in rule.roles):
            # A link in a text can carry data away when somebody opens or previews it.
            places += found.mentioned
        if marked:
            places += self._remote  # whatever a remote server is asked, it is sent
        return tuple(dict.fromkeys(places))


def _private_path(policy: Policy, rule: Rule, given: Any) -> str | None:
    """The pattern of the first private file that the arguments name."""
    waiting = [given]
    while waiting:
        item = waiting.pop()
        if isinstance(item, dict):
            waiting += item.values()
        elif isinstance(item, list):
            waiting += item
        elif isinstance(item, str) and len(item) <= _MAX_PATH:
            tried = [item]
            if "runs_code" in rule.roles:
                # Split at quotes alone too: a quoted path can hold spaces.
                tried += _SEPARATORS.split(item) + _QUOTES.split(item)
            for path in (path for text in dict.fromkeys(tried) for path in _as_paths(text)):
                if pattern := private_match(policy, path):
                    return pattern
    return None


def _as_paths(text: str) -> Iterator[str]:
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
