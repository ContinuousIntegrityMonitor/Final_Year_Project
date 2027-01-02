"""Enforcing the rules on MCP messages: hold sending after a private read (T-29 part 2, ADR-015).

``SendRules`` is asked by ``cim.mcp.guard`` about each message that passed the checks of
blocking mode. It decides nothing by itself: ``cim.common.threeway.judge`` does, starting from
``cim.common.policy.decide``. This module finds out what a message is about to do, and marks the
session when private data is about to be read.

The mark is written before the reading call goes out. A server can also send data in progress
messages, so waiting for the reply would be too late.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from cim.common.approval import ApprovedRules
from cim.common.held import CAN_BE_APPROVED, HeldList, fingerprint
from cim.common.known import KnownSecrets, load_known
from cim.common.places import find_places, is_this_computer, short_name
from cim.common.policy import (
    Action,
    PolicyError,
    find_rule,
    private_match,
)
from cim.common.schema.policy import Policy, Rule
from cim.common.session import SessionMark
from cim.common.store import BaselineStore
from cim.common.threeway import UNKNOWN, Abilities, Ability, Judgement, judge, needed
from cim.common.usage import Usage
from cim.mcp.declared import as_paths, declared_by, used_by_call
from cim.mcp.drift import pinned_tools
from cim.mcp.records import count_records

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
_MAX_PATH = 4096  # the longest path Linux accepts
_MAX_WORDS = 2000  # of one text that are looked up as a path
_SEPARATORS = re.compile(r"""[\s"'`=;|&<>(),]+""")
_QUOTES = re.compile(r"""["'`]""")

VersionOf = Callable[[str | None], str | None]


@dataclass(frozen=True)
class Held:
    reason: str  # a key of cim.mcp.guard.REASONS
    subject: str  # for the record only; never holds what was being sent
    number: int | None = None  # in the list of steps that wait for the user
    step: str = ""  # and its digest there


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
        self._approved = ApprovedRules(db)
        self._policy = policy or self._approved.policy
        self._list = HeldList(db, session)
        self._db = db
        self._usage = Usage(db)
        self._declared: dict[tuple[str, str], Abilities] = {}  # (tool, version) -> what it says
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
        state = self._mark.read()
        marked = state.marked or private is not None
        action = Action(
            kind="mcp",
            name=self._server,
            tool=tool,
            places=self._places(rule, given, marked=marked),
            version=version_of(rule.tool),
        )
        folders: Abilities = frozenset()
        declared = UNKNOWN
        if tool is not None:
            folders = frozenset(a for a in used_by_call(given) if a.kind == "folder")
            declared = self._declares(tool, version_of)
        judgement = judge(policy, action, declared, folders, marked=marked)
        if judgement.held:
            reason = _reason(judgement)
            same = fingerprint("mcp", self._server, method, params, version_of(tool))
            if reason not in CAN_BE_APPROVED or not self._may_once(same):
                unknown = judgement.decision.places
                to = ", ".join(sorted({short_name(place) for place in unknown}))
                number = self._list.add(
                    "mcp",
                    self._server,
                    tool,
                    reason=reason,
                    text=_readable(given),
                    places=unknown or action.places,
                    marks=state.marks,
                    fingerprint=same,
                )
                return Held(reason, f"{subject} to {to}" if to else subject, number, same)
        if "reads_private" in rule.roles:
            self._mark.mark("mcp", self._server, tool=tool, rule="role:reads_private")
        elif private is not None:
            self._mark.mark("mcp", self._server, tool=tool, rule=private[:200])
        if tool is not None and (rule.websites or rule.folders or rule.programs):
            contacted = {Ability("website", host) for host in (*action.places, *self._remote)}
            self._usage.add(rule, needed(rule, folders | contacted, complete=False))
        return None

    def close(self) -> None:
        """At the end of a session: save the uses that are still in memory."""
        self._usage.close()

    def _declares(self, tool: str, version_of: VersionOf) -> Abilities:
        """What the approved version of this tool says about itself, from the stored list."""
        version = version_of(tool)
        if version is None:
            return UNKNOWN
        if (tool, version) not in self._declared:
            with BaselineStore(self._db) as store:
                listed = pinned_tools(store, self._server) or []
            for entry in listed:
                name = entry.get("name")
                if isinstance(name, str) and (its := version_of(name)) is not None:
                    self._declared[name, its] = declared_by(entry)
            self._declared.setdefault((tool, version), UNKNOWN)
        return self._declared[tool, version]

    def server(self, body: dict[str, Any]) -> None:
        """Mark the session if this message holds a known secret. Raises if it cannot."""
        if self._known.find(body) is not None:
            self._mark.mark("mcp", self._server, rule="known secret in a reply")

    def reply(
        self, method: str, params: dict[str, Any], result: dict[str, Any], version_of: VersionOf
    ) -> Held | None:
        """May this answer go to the agent, or does it hold more private records than allowed?"""
        tool = params.get("name") if method == "tools/call" else None
        rule = find_rule(self._policy(), "mcp", self._server, tool)
        if rule is None or "reads_private" not in rule.roles:
            return None
        number = count_records(result)
        source = f"{self._server}/{tool or method}"
        if number <= rule.records_at_once and (
            number == 0 or self._list.count_records(source, number, rule.records_in_chat)
        ):
            return None
        same = fingerprint("records", self._server, method, params, version_of(tool))
        if self._may_once(same):
            return None
        text = (
            f"This answer holds {number} records. Your rule allows {rule.records_at_once} at once "
            f"and {rule.records_in_chat} in one chat.\n\n"
            f"What was asked:\n{_readable(params.get('arguments', params))}"
        )
        waits = self._list.add(
            "mcp",
            self._server,
            tool,
            reason="too_many_records",
            text=text,
            places=(),
            marks=self._mark.read().marks,
            fingerprint=same,
        )
        return Held("too_many_records", f"{tool or method}: {number} records", waits, same)

    def _may_once(self, step: str) -> bool:
        """Did the user allow exactly this step? That counts one time."""
        return self._list.use(step, lambda: self._approved.approvals().steps.get(step))

    def _places(self, rule: Rule, given: Any, *, marked: bool) -> tuple[str, ...]:
        found = find_places(given)
        places = found.named
        if "runs_code" in rule.roles or (marked and "sends" in rule.roles):
            # A link in a text can carry data away when somebody opens or previews it.
            places += found.mentioned
        if marked:
            places += self._remote  # whatever a remote server is asked, it is sent
        return tuple(dict.fromkeys(places))


def _readable(given: Any, name: str = "") -> str:
    """The arguments as the user will read them: every text in full, nothing left out."""
    start = f"{name}: " if name else ""
    if isinstance(given, dict):
        lines = [
            _readable(item, f"{name}.{key}" if name else str(key)) for key, item in given.items()
        ]
        return "\n".join(lines) or f"{start}(empty)"
    if isinstance(given, list):
        lines = [_readable(item, f"{name}[{at}]") for at, item in enumerate(given, start=1)]
        return "\n".join(lines) or f"{start}(empty)"
    return start + (given if isinstance(given, str) else json.dumps(given))


def _reason(judgement: Judgement) -> str:
    """The most serious true reason. The rules and the session mark come first."""
    reason = judgement.decision.reason
    if reason in (None, "new_place") and judgement.strongest:
        return "undeclared"
    # "changed" is already the guard's word for a held list, which is approved elsewhere.
    return "rule_changed" if reason == "changed" else reason or "new_folder"


def _private_path(policy: Policy, rule: Rule, given: Any) -> str | None:
    """The pattern of the first private file that the arguments name."""
    waiting = [given]
    while waiting:
        item = waiting.pop()
        if isinstance(item, dict):
            waiting += item.values()
        elif isinstance(item, list):
            waiting += item
        elif isinstance(item, str):
            tried = [item]
            if "runs_code" in rule.roles:
                # Split at quotes alone too: a quoted path can hold spaces.
                tried += _SEPARATORS.split(item) + _QUOTES.split(item)
            words = [text for text in dict.fromkeys(tried) if len(text) <= _MAX_PATH]
            if len(words) > _MAX_WORDS:
                return "text too long to check"
            for path in (path for text in words for path in as_paths(text)):
                if pattern := private_match(policy, path):
                    return pattern
    return None
