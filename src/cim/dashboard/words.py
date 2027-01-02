"""Turn a board into sentences for a reader who does not write code.

Everything the page says about the user's tools and skills is worded here, so the wording can be
read, tested and corrected in one place. Three rules:

- Say what happened, what it could mean and what to do, in that order.
- Never call something safe that was not judged. Few uses means "getting to know it", and enough
  uses means "same as before": CIM knows only what is usual for it, not whether that is right.
- Names come from other people's software. `quoted` cleans and quotes them, so a tool cannot name
  itself after one of CIM's own messages and pass for it.
"""

from __future__ import annotations

import json
import unicodedata
from dataclasses import dataclass, field
from typing import Literal

from cim.common import wording
from cim.dashboard.board import (
    HELD_REASONS,
    HELD_STEP_CODE,
    NOT_STARTED_CODE,
    PRIVATE_READ_CODE,
    RULE_REASONS,
    SEND_REASON,
    STEP_REASONS,
    UPDATE_CODE,
    Board,
    DriftedFeature,
    FrameAlert,
    SchemaChange,
    ToolCall,
)
from cim.dashboard.evidence import Key
from cim.hook.payload import tool_kind
from cim.mcp.envelope import WARMUP
from cim.mcp.summary import BLOCKED_CODE
from cim.skills.board import SkillAlert, SkillChange, SkillRow, SkillRun

State = Literal["attention", "learning", "normal"]
Overall = Literal["broken", "empty", "attention", "learning", "normal"]

STATE_WORDS: dict[State, str] = {
    "attention": "Needs a look",
    "learning": "Getting to know it",
    "normal": "Same as before",
}
NAME_LIMIT = 60
TEXT_LIMIT = 200
MONITOR_CODES = frozenset({"collector_restarted", "collector_failed"})
MISSED_CODES = frozenset({"proxy_malformed_frame", "proxy_capture_failed", "skill_score_failed"})
# Told on other cards, or only under Activity.
_NOT_ABOUT_ONE_TOOL = (
    MONITOR_CODES
    | MISSED_CODES
    | {
        BLOCKED_CODE,
        UPDATE_CODE,
        NOT_STARTED_CODE,
        HELD_STEP_CODE,
        PRIVATE_READ_CODE,
    }
)
# Why a message was stopped. The alert's own `detail` holds a name chosen by the provider, so it
# is shown only in the technical details.
_STOPPED = {
    "unreadable": "A message that CIM could not read.",
    "mixed": "A message that was a request and an answer at the same time.",
    "unmatched": "An answer that nobody had asked for.",
    "duplicate_id": "A request that used the same number as another one.",
    "changed": "Something that was changed after it was approved.",
    "new": "Something that was added after the provider was approved.",
    "duplicate": "A list with the same name in it more than once.",
    "bad_entry": "A list with something unusable in it.",
    "endless": "A list that did not end.",
    "not_listed": "The use of a tool that is not on the approved list.",
    "server_asks": "A request from the provider to use your assistant or to question you.",
    "not_recorded": "A message that CIM could not save in its history.",
    "check_failed": "A message that CIM could not check.",
    "no_rule": "The use of a tool that nobody has approved yet.",
    "bad_rules": "The use of a tool, because CIM could not read the approved rules.",
    "rule_changed": "The use of a tool that was changed after its rule was approved.",
    "new_place": "Contact with a website or person that is not approved.",
    "new_folder": "The use of a folder on this computer that is not approved.",
    "undeclared": "Something that neither you nor the tool's maker had mentioned.",
    "send_after_private_read": "Something that could have sent out private data read earlier.",
    "known_secret": "A message with one of your passwords or keys in it.",
    "too_many_records": "An answer with more private records than your rule allows.",
}
# Why a step that the assistant takes by itself was held (`REASONS` in cim.hook.check).
_STEP_HELD = {
    "no_rule": "nobody has approved it yet",
    "changed": "it was changed after it was approved",
    "new_place": "it would contact a website that is not approved",
    "send_after_private_read": "it could have sent out private data that was read earlier",
    "protected": "it would change CIM’s own records or settings",
    "git_settings": "it would change where your code is sent, or which programs git starts",
    "asked": "it asked for the internet and your files at the same time",
    "room_skipped": "a command ran outside the closed-off space that CIM had prepared",
    "room_failed": "CIM could not prepare a closed-off space for it",
    "other_tool": "CIM can only check this command when it is run in the normal way",
    "mark_failed": "CIM could not note that private data was being read",
    "not_understood": "CIM could not understand what it was about to do",
    "check_failed": "CIM’s own check failed",
}
# Why a provider did not start (`_note_not_started` in cim.mcp.local).
_NOT_STARTED = {
    "not_approved": "You have not approved its program files yet.",
    "bad_copy": "The copy of its files that you approved was changed or is missing.",
    "no_sandbox": "CIM could not set up the closed-off space it runs this provider in.",
    "bad_rules": "CIM could not trust the approved rules, so it could not tell what to allow.",
    "failed": "CIM could not prepare it.",
}
_START_AFRESH = (
    "If you are finished with the private data, close that chat and open a new one. Then open a "
    "terminal yourself, type cim rules review and choose to start afresh."
)
_ANSWER_ONCE = "You can say yes or no to this one step. It is under “Waiting for your decision”."
_ASK_FOR_RULE = (
    "If you want this to be possible, ask the person who set up CIM for a rule. It counts only "
    "after you approve it yourself. If you did not expect it, leave it stopped."
)
_PARTS = {"skills-watcher": "the part that watches your skills", "http-gateway": "the web gateway"}
_PLACES = {
    "private_ip": "an address on your own network",
    "public_ip": "an address on the internet",
    "domain": "a website or online service",
    "path": "a file or folder location",
    "other": "plain text",
    "unix_socket": "another program on this computer",
}


@dataclass
class Attention:
    """One card: everything that needs a look about one tool, one skill or CIM itself."""

    key: str
    kind: Literal["tool", "skill", "agent", "cim"]
    title: str
    where: str
    last_ts: str
    happened: list[str] = field(default_factory=list)
    meaning: str = ""
    advice: str = ""
    technical: list[str] = field(default_factory=list)
    about: Key | None = None  # the one tool or skill it is about


@dataclass(frozen=True)
class Thing:
    """One tool or skill in the list of what is installed."""

    name: str
    about: str
    state: State
    note: str
    uses: int
    key: Key
    files: str  # whether its files, or its description, are still the same


@dataclass(frozen=True)
class Provider:
    name: str
    tools: tuple[Thing, ...]


@dataclass(frozen=True)
class Happening:
    """One line of recent activity. Repeats of the same thing in a row are counted."""

    ts: str
    text: str
    tone: Literal["plain", "attention"]
    times: int = 1


@dataclass(frozen=True)
class Summary:
    overall: Overall
    title: str
    text: str


def clean(text: str, limit: int = NAME_LIMIT) -> str:
    """One line without control or direction-changing characters, cut to `limit`."""
    plain = "".join(" " if unicodedata.category(ch)[0] in "CZ" else ch for ch in text)
    plain = " ".join(plain.split())
    return plain if len(plain) <= limit else plain[: limit - 1].rstrip() + "…"


def quoted(name: str) -> str:
    return f"“{clean(name) or 'unnamed'}”"


def count(number: int, one: str, many: str | None = None) -> str:
    return f"{number} {one if number == 1 else many or one + 's'}"


def file_words(path: str) -> str:
    if path == "SKILL.md":
        return "its instructions (SKILL.md)"
    return f"the file {quoted(path)}"


def tool_change(change: SchemaChange) -> str:
    """The sentence for one drift record (`cim.mcp.drift` writes the detail text)."""
    detail = change.detail
    prefix = f"{change.tool}: "
    if change.tool and detail.startswith(prefix):
        detail = detail[len(prefix) :]
    if detail == "description changed":
        return "The text that tells your assistant what it does was changed."
    if detail == "tool added":
        return "It appeared after you started using this provider."
    if detail == "tool removed":
        return "Its provider no longer offers it."
    if detail.startswith("added parameter "):
        name = detail.removeprefix("added parameter ").rsplit(" (", 1)[0]
        return f"It now asks for something it did not ask for before: {quoted(name)}."
    if detail.startswith("removed parameter "):
        return f"It no longer asks for {quoted(detail.removeprefix('removed parameter '))}."
    if detail.startswith("parameter ") and " type " in detail:
        name = detail.removeprefix("parameter ").rsplit(" type ", 1)[0]
        return f"It now expects a different kind of information for {quoted(name)}."
    if detail == "schema changed":
        return "The information it asks for was changed."
    if detail.startswith("advertised "):
        return "It is listed more than once, so your assistant could pick the wrong copy."
    if "have no name" in detail:
        return "Some tools in this provider's list have no name."
    return f"Its details were changed: {clean(detail, TEXT_LIMIT)}."


def skill_change(change: SkillChange) -> str:
    what = file_words(change.path)
    if change.change == "create":
        return f"A new file was added: {quoted(change.path)}."
    if change.change == "rename":
        return f"The file {quoted(change.old_path or '')} was renamed to {quoted(change.path)}."
    verb = "were" if change.path == "SKILL.md" else "was"
    end = "deleted" if change.change == "delete" else "edited"
    return f"{what[0].upper()}{what[1:]} {verb} {end}."


def _place(value: str) -> str:
    kind, _, port = value.partition(":")
    words = _PLACES.get(kind, quoted(kind))
    return f"{words} (port {clean(port)})" if port else words


def drifted(item: DriftedFeature) -> str:
    """The sentence for one feature a behaviour alert names."""
    values = item.values
    if item.feature == "value_class":
        return f"It was sent {joined([_place(v) for v in values])}, which is not usual for it."
    if item.feature == "destinations":
        return f"It contacted {joined([_place(v) for v in values])}, which is not usual for it."
    if item.feature == "argument_shape":
        return "It was given different information from what it is usually given."
    if item.feature == "outcome":
        if "timeout" in values:
            return "It did not answer in time, which is not usual for it."
        if "error" in values:
            return "It reported an error, which is not usual for it."
        return "It ended differently from usual."
    if item.feature == "result_size":
        return "Its answer was a very different size from usual."
    if item.feature == "binaries":
        names = joined([quoted(v.rsplit("/", 1)[-1]) for v in values])
        return f"It started a program it does not usually start: {names}."
    if item.feature == "write_targets":
        return f"It saved files somewhere unusual for it: {joined([quoted(v) for v in values])}."
    if item.feature == "processes":
        return "It started an unusual number of programs."
    if item.feature == "binaries_n":
        return "It used an unusual number of different programs."
    if item.feature == "writes_n":
        return "It saved files in an unusual number of places."
    if item.feature == "destinations_n":
        return "It contacted an unusual number of addresses."
    return "It behaved differently from usual."


def joined(parts: list[str]) -> str:
    if not parts:
        return "something new"
    if len(parts) == 1:
        return parts[0]
    return ", ".join(parts[:-1]) + " and " + parts[-1]


def _behaviour(features: tuple[DriftedFeature, ...]) -> list[str]:
    return [drifted(item) for item in features] or ["It behaved differently from usual."]


def _scores(ts: str, features: tuple[DriftedFeature, ...]) -> list[str]:
    return [
        f"{ts}  {clean(f.feature)}: score {f.score_milli / 1000:.1f}, "
        f"limit {f.threshold_milli / 1000:.1f}"
        for f in features
        if f.threshold_milli
    ]


_USE_MEANING = (
    "You may simply have asked for something new. It can also mean that something misled your "
    "assistant into misusing it."
)


def _advice(kind: str, changed: bool, unusual: bool) -> str:
    if changed and unusual:
        return (
            f"Stop using this {kind} for now. Ask the person who set it up, or someone you "
            "trust with computers, to check it."
        )
    if changed:
        return (
            f"Did you or someone you trust update this {kind}? If not, or if you are not sure, "
            "don’t use it until someone has checked it."
        )
    return (
        "Think back to what you asked your assistant to do at that time. If this does not fit, "
        f"stop using this {kind} and ask someone you trust with computers to check it."
    )


def _title(kind: str, name: str, changed: bool, unusual: bool, gone: bool) -> str:
    subject = f"The {kind} {quoted(name)}"
    if changed and unusual:
        return f"{subject} was changed and behaved unusually"
    if unusual:
        return f"{subject} behaved unusually"
    return f"{subject} was removed" if gone else f"{subject} was changed"


def attention(board: Board) -> list[Attention]:
    """What needs a look, one card per tool or skill, CIM's own problems first, then newest."""
    cards = (
        _stopped_cards(board)
        + _start_cards(board)
        + _agent_card(board)
        + _tool_cards(board)
        + _skill_cards(board)
    )
    cards.sort(key=lambda card: card.last_ts, reverse=True)
    return _cim_cards(board) + cards


def _stopped_cards(board: Board) -> list[Attention]:
    """One card per provider for the messages CIM did not let through."""
    stopped: dict[str, list[FrameAlert]] = {}
    for alert in reversed(board.alerts):
        if alert.code == BLOCKED_CODE and not alert.settled:
            stopped.setdefault(alert.server_id, []).append(alert)
    cards = []
    for server, alerts in stopped.items():
        waits = any(alert.reason in HELD_REASONS for alert in alerts)
        reasons = {alert.reason for alert in alerts}
        advice = []
        if waits:
            advice.append(
                "If you did not expect an update, leave it stopped. If you did, ask the person "
                "who set up CIM to check the new version and approve it."
            )
        if SEND_REASON in reasons:
            advice.append(_START_AFRESH)
        if reasons & RULE_REASONS:
            advice.append(_ASK_FOR_RULE)
        if any(alert.step for alert in alerts):
            advice.insert(0, _ANSWER_ONCE)
        if not advice:
            advice.append(
                "You don’t have to undo anything. If it keeps happening, ask the person who set "
                "up this provider to check it."
            )
        cards.append(
            Attention(
                key=f"stopped-{server}",
                kind="tool",
                title=f"CIM stopped something from the provider {quoted(server)}"
                if all(alert.direction != "client_to_server" for alert in alerts)
                else f"CIM stopped messages with the provider {quoted(server)}",
                where="Tool provider",
                last_ts=alerts[-1].ts,
                happened=_unique(
                    [_STOPPED.get(a.reason, "A message that CIM did not allow.") for a in alerts]
                ),
                meaning="What CIM stopped did not get through. It can be a fault or an update "
                "nobody has approved yet, or an attempt to mislead your assistant.",
                advice=" ".join(advice),
                technical=[
                    *(f"{a.ts}  {a.reason}  {a.detail}" for a in alerts),
                    *([f"See what waits: cim mcp-approve {clean(server)}"] if waits else []),
                ],
            )
        )
    return cards


def _start_cards(board: Board) -> list[Attention]:
    """One card per provider that CIM would not start."""
    failed: dict[str, list[FrameAlert]] = {}
    for alert in reversed(board.alerts):
        if alert.code == NOT_STARTED_CODE and not alert.settled:
            failed.setdefault(alert.server_id, []).append(alert)
    cards = []
    for server, alerts in failed.items():
        advice = (
            "Ask the person who set up CIM to solve this. Don’t start the provider without CIM."
        )
        if alerts[-1].reason == "not_approved":
            advice = (
                "If you want to use it, open a terminal yourself, type cim mcp-version and the "
                "provider’s name, and look at what you approve. If you don’t know this provider, "
                "ask the person who set up CIM first."
            )
        cards.append(
            Attention(
                key=f"start-{server}",
                kind="tool",
                title=f"CIM did not start the provider {quoted(server)}",
                where="Tool provider",
                last_ts=alerts[-1].ts,
                happened=_unique(
                    [_NOT_STARTED.get(a.reason, _NOT_STARTED["failed"]) for a in alerts]
                ),
                meaning="Your assistant can’t use this provider’s tools until this is solved. CIM "
                "does not run a provider that it can’t check or keep closed off.",
                advice=advice,
                technical=[f"{a.ts}  {a.reason}  {a.detail}" for a in alerts],
            )
        )
    return cards


def _agent_card(board: Board) -> list[Attention]:
    """One card for the assistant's own steps, such as opening a file or running a command."""
    alerts = [a for a in reversed(board.alerts) if a.code == HELD_STEP_CODE and not a.settled]
    if not alerts:
        return []
    happened = [
        f"{'Not stopped' if a.happened else 'Stopped'}: {_step(a.tool)}, because "
        f"{_STEP_HELD.get(a.reason, 'CIM did not allow it')}."
        for a in alerts
    ]
    reasons = {alert.reason for alert in alerts}
    watched = all(alert.happened for alert in alerts)
    meaning = "Your assistant may have needed this for what you asked. It can also mean that "
    meaning += "something misled it."
    if any(alert.happened for alert in alerts):
        meaning += (
            " CIM was only set to watch, so what is marked “Not stopped” was not held back by it."
        )
    advice = []
    if "protected" in reasons:
        advice.append(
            "If you did not ask your assistant to change CIM, close that chat and tell the person "
            "who set up CIM."
        )
    if SEND_REASON in reasons:
        advice.append(_START_AFRESH)
    if reasons & STEP_REASONS:
        advice.append(_ASK_FOR_RULE)
    if any(alert.step for alert in alerts):
        advice.insert(0, _ANSWER_ONCE)
    if not advice:
        advice.append("If it keeps happening, ask the person who set up CIM to look at it.")
    number = "a step" if len(alerts) == 1 else f"{len(alerts)} steps"
    return [
        Attention(
            key="agent",
            kind="agent",
            title=f"CIM would have stopped {number} of your assistant"
            if watched
            else f"CIM stopped {number} of your assistant",
            where="Your assistant",
            last_ts=alerts[-1].ts,
            happened=_unique(happened),
            meaning=meaning,
            advice=" ".join(advice),
            technical=[f"{a.ts}  {clean(a.tool)}  {a.reason}" for a in alerts],
        )
    ]


def _step(tool: str) -> str:
    if not tool:
        return "a step"
    kind = tool_kind(tool)
    return f"using {quoted(tool)}" if kind in ("other", "own") else wording.AGENT_STEPS[kind]


def _tool_cards(board: Board) -> list[Attention]:
    changes: dict[tuple[str, str], list[SchemaChange]] = {}
    for change in reversed(board.changes):
        if change.settled:
            continue
        changes.setdefault((change.server_id, change.tool), []).append(change)
    alerts: dict[tuple[str, str], list[FrameAlert]] = {}
    for alert in reversed(board.alerts):
        if alert.code not in _NOT_ABOUT_ONE_TOOL:
            alerts.setdefault((alert.server_id, alert.tool), []).append(alert)
    cards = []
    for key in dict.fromkeys([*changes, *alerts]):
        server, tool = key
        changed, unusual = changes.get(key, []), alerts.get(key, [])
        happened = [tool_change(item) for item in changed]
        for alert in unusual:
            if alert.code == "mcp_behaviour_drift":
                happened.extend(_behaviour(alert.features))
            else:
                happened.append(f"CIM raised an alert: {clean(alert.detail, TEXT_LIMIT)}")
        entries: list[SchemaChange | FrameAlert] = [*changed, *unusual]
        gone = bool(changed) and changed[-1].detail.endswith(": tool removed")
        if tool:
            title = _title("tool", tool, bool(changed), bool(unusual), gone)
        else:
            title = f"Something about the provider {quoted(server)} needs a look"
        cards.append(
            Attention(
                key=f"tool-{server}-{tool}",
                kind="tool",
                title=title,
                where=f"Tool from {quoted(server)}" if server else "Tool",
                last_ts=max(item.ts for item in entries),
                happened=_unique(happened),
                meaning=_meaning("tool", bool(changed), bool(unusual)),
                advice=_advice("tool", bool(changed), bool(unusual)),
                technical=[f"{item.ts}  {item.detail}" for item in entries]
                + [line for alert in unusual for line in _scores(alert.ts, alert.features)],
                about=("tool", server, tool) if tool else None,
            )
        )
    return cards


def _meaning(kind: str, changed: bool, unusual: bool) -> str:
    if changed and unusual:
        return (
            "A change followed by unusual behaviour is worth taking seriously. A harmful update "
            "often looks like this."
        )
    if not changed:
        return _USE_MEANING
    return (
        f"This is often a normal update. It can also be a trick: a {kind} that was safe when you "
        "started using it can be changed later to collect or send your information."
    )


def _skill_cards(board: Board) -> list[Attention]:
    if board.skills is None:
        return []
    cards = []
    for row in board.skills.skills:
        if row.state != "warning":
            continue
        changes = [c for c in reversed(board.skills.changes) if c.skill_id == row.skill_id]
        alerts = [
            a
            for a in reversed(board.skills.alerts)
            if a.skill_id == row.skill_id and a.code not in MISSED_CODES
        ]
        gone = row.integrity == "removed"
        changed = row.integrity != "unchanged"
        # The lists hold the newest records only; the row counts all of them.
        missed = sum(
            1 for a in board.skills.alerts if a.skill_id == row.skill_id and a.code in MISSED_CODES
        )
        unusual = row.alert_count > missed
        if not changed and not unusual:
            continue  # only runs that could not be judged: told on CIM's own card
        happened = ["All of its files are gone."] if gone else [skill_change(c) for c in changes]
        for alert in alerts:
            happened.extend(_behaviour(board.skill_features.get(alert.record_id, ())))
        cards.append(
            Attention(
                key=f"skill-{row.skill_id}",
                kind="skill",
                title=_title("skill", row.name or row.skill_id, changed, unusual, gone),
                where="Skill",
                last_ts=max([row.last_change_ts, *(a.ts for a in alerts)]),
                happened=_unique(happened) or ["Details are in the technical part below."],
                meaning=(
                    "If you deleted this skill yourself, all is well."
                    if gone and not unusual
                    else _meaning("skill", changed, unusual)
                ),
                advice=(
                    "If you did not delete it, ask who else uses this computer."
                    if gone and not unusual
                    else _advice("skill", changed, unusual)
                ),
                technical=[f"{c.ts}  {c.change} {c.path}" for c in changes]
                + [f"{a.ts}  {a.detail or a.code}" for a in alerts]
                + [
                    line
                    for a in alerts
                    for line in _scores(a.ts, board.skill_features.get(a.record_id, ()))
                ],
                about=("skill", "", row.skill_id),
            )
        )
    return cards


def _cim_cards(board: Board) -> list[Attention]:
    cards = []
    monitor = board.monitor
    if monitor.stopped and not monitor.watching:
        cards.append(
            Attention(
                key="cim-stopped",
                kind="cim",
                title="CIM is not watching right now",
                where="CIM itself",
                last_ts="",
                happened=["CIM was watching this computer earlier and has stopped since."],
                meaning="Anything that happens while CIM is off may be missing from this page.",
                advice="Start CIM again, or ask the person who set it up to start it.",
                technical=["cim watch is not running for this store. Start it with: cim watch"],
            )
        )
    elif monitor.parts_down:
        parts = joined([_part(name) for name in monitor.parts_down])
        cards.append(
            Attention(
                key="cim-part",
                kind="cim",
                title="Part of CIM is not working",
                where="CIM itself",
                last_ts="",
                happened=[f"Not running right now: {parts}."],
                meaning="CIM may be missing some of what your tools and skills do.",
                advice="CIM tries to restart it by itself. If this message stays for more than a "
                "few minutes, ask the person who set up CIM.",
                technical=[f"cim watch: {name} is not running" for name in monitor.parts_down],
            )
        )
    rules = board.rules
    if rules.problem:
        cards.append(
            Attention(
                key="cim-rules",
                kind="cim",
                title="CIM can’t trust your rules right now",
                where="CIM itself",
                last_ts="",
                happened=["The file with your rules, or your saved answers, can’t be used."],
                meaning="It can be a typing mistake in the file. Someone may also have changed it.",
                advice="Ask the person who set up CIM to look at it. Until then, don’t count on "
                "your rules.",
                technical=[rules.problem],
            )
        )
    if rules.useless_paths:
        cards.append(
            Attention(
                key="cim-unprotected",
                kind="cim",
                title="Some files you wanted to keep private are not protected",
                where="CIM itself",
                last_ts="",
                happened=[
                    f"No file on any computer fits {quoted(path)}." for path in rules.useless_paths
                ],
                meaning="This was written in your rules to keep files private, but it protects "
                "nothing the way it is written. Your assistant can read those files like any "
                "other.",
                advice="Ask the person who set up CIM to write the full place of the folder. "
                "Until then, don’t count on these files being private.",
                technical=[
                    *(f"private_paths: {path}" for path in rules.useless_paths),
                    wording.USELESS_PATH,
                ],
            )
        )
    if rules.refused:
        cards.append(
            Attention(
                key="cim-refused",
                kind="cim",
                title="CIM ignored an approval that did not come from you",
                where="CIM itself",
                last_ts="",
                happened=[
                    f"{count(rules.refused, 'saved approval')} did not carry the mark of your "
                    "passphrase."
                ],
                meaning="A program may have tried to approve something in your name. CIM does not "
                "use such an approval.",
                advice="Ask someone you trust with computers to find out what wrote it.",
                technical=["Details: cim rules show"],
            )
        )
    skill_alerts = board.skills.alerts if board.skills is not None else ()
    gaps: list[FrameAlert | SkillAlert] = [
        *(a for a in board.alerts if a.code in MONITOR_CODES | MISSED_CODES),
        *(a for a in skill_alerts if a.code in MISSED_CODES),
    ]
    if gaps:
        gaps.sort(key=lambda a: a.ts)
        happened = []
        for gap in gaps:
            if isinstance(gap, FrameAlert) and gap.code in MONITOR_CODES:
                end = (
                    "and could not be restarted"
                    if gap.code == "collector_failed"
                    else ("for a short time and was restarted")
                )
                happened.append(f"CIM stopped running {_part(gap.component)} {end}.")
            elif gap.code == "proxy_malformed_frame":
                happened.append("A message between your assistant and a tool could not be read.")
            elif gap.code == "skill_score_failed":
                happened.append(f"One use of the skill {quoted(_skill_id(gap))} was not checked.")
            else:
                happened.append("Something a tool did could not be saved.")
        cards.append(
            Attention(
                key="cim-missed",
                kind="cim",
                title="CIM may have missed something",
                where="CIM itself",
                last_ts=gaps[-1].ts,
                happened=_unique(happened),
                meaning="Most often this is a small fault. Someone could also cause it on purpose "
                "to hide what they do.",
                advice="If it keeps happening, ask the person who set up CIM to look at it.",
                technical=[f"{gap.ts}  {gap.code}  {gap.detail}".rstrip() for gap in gaps],
            )
        )
    return cards


def _skill_id(gap: FrameAlert | SkillAlert) -> str:
    return gap.skill_id if isinstance(gap, SkillAlert) else ""


def _part(name: str) -> str:
    return _PARTS.get(name, quoted(name))


def _unique(lines: list[str]) -> list[str]:
    """Each sentence once, with how often it happened."""
    times: dict[str, int] = {}
    for line in lines:
        times[line] = times.get(line, 0) + 1
    return [line if n == 1 else f"{line} ({n} times)" for line, n in times.items()]


def _uses_note(uses: int) -> str:
    if uses == 0:
        return "Not used yet, so CIM can’t judge its behaviour."
    times = "once" if uses == 1 else f"{uses} times"
    return f"Used {times}. CIM can judge its behaviour after {WARMUP}."


def providers(board: Board) -> list[Provider]:
    """The connected tools, by provider. The ones that need a look come first."""
    changed = {(c.server_id, c.tool) for c in board.changes if not c.settled}
    approved = {(c.server_id, c.tool) for c in board.changes if c.settled}
    flagged = changed | {
        (a.server_id, a.tool) for a in board.alerts if a.code not in MONITOR_CODES | MISSED_CODES
    }
    found = []
    for server in board.servers:
        things = []
        for tool in board.tools:
            if tool.server_id != server:
                continue
            uses = board.seen.get((server, tool.name), 0)
            state: State = "learning"
            note = _uses_note(uses)
            if (server, tool.name) in flagged:
                state, note = "attention", "See “What needs a look” above."
            elif uses >= WARMUP:
                state, note = "normal", "It is the same as when you first used it."
                if (server, tool.name) in approved:
                    note = "It is the same as the version that was approved."
            key: Key = ("tool", server, tool.name)
            same = "Its description and the information it asks for are "
            if (server, tool.name) in changed:
                same = "Its description or the information it asks for was changed."
            elif (server, tool.name) in approved:
                same += "the same as in the version that was approved."
            else:
                same += "the same as when CIM first saw them."
            about = _description(tool.schema)
            things.append(Thing(tool.name, about, state, note, uses, key, same))
        found.append(Provider(server, tuple(_flagged_first(things))))
    return found


def skills(board: Board) -> list[Thing]:
    rows = board.skills.skills if board.skills is not None else ()
    return _flagged_first([_skill_thing(row) for row in rows])


def _skill_thing(row: SkillRow) -> Thing:
    uses = row.profile.observations if row.profile is not None else 0
    state: State = "learning"
    note = f"Its files are unchanged. {_uses_note(uses)}"
    if row.state == "warning":
        state, note = "attention", "See “What needs a look” above."
    elif row.state == "healthy":
        state, note = "normal", "Its files and its behaviour are the same as before."
    about = clean(row.description, TEXT_LIMIT)
    if row.baseline_record_id is None:
        same = "CIM did not record its files, so it can’t tell whether they changed."
    elif row.integrity == "removed":
        same = "All of its files are gone."
    elif row.integrity == "changed":
        same = f"Changed since CIM first saw it: {count(len(row.changed_paths), 'file')}."
    else:
        same = f"Its files are the same as when CIM first saw them ({row.baseline_files} in total)."
    key: Key = ("skill", "", row.skill_id)
    return Thing(row.name or row.skill_id, about, state, note, uses, key, same)


def _flagged_first(things: list[Thing]) -> list[Thing]:
    return sorted(things, key=lambda thing: thing.state != "attention")


def _description(schema: str) -> str:
    try:
        value = json.loads(schema).get("description") if schema else ""
    except (ValueError, AttributeError):
        return ""
    return clean(value, TEXT_LIMIT) if isinstance(value, str) else ""


def summary(board: Board, cards: list[Attention]) -> Summary:
    """The first thing on the page: one answer to "is everything all right?"."""
    waiting = len(board.rules.waiting)
    if board.empty and not cards and not waiting:
        return Summary(
            "empty",
            "Nothing to show yet",
            "CIM has not recorded any tools or skills. They appear here by themselves once CIM "
            "is connected to your assistant.",
        )
    if not board.chain_ok:
        return Summary(
            "broken",
            "Don’t rely on this page right now",
            "CIM’s own history was changed or damaged, so what this page shows may be wrong or "
            "incomplete. Someone may have tried to hide something. Ask the person who set up CIM "
            "to check it before you go on using your tools.",
        )
    if cards:
        verb = "needs" if len(cards) == 1 else "need"
        also = (
            f", and {count(waiting, 'rule')} {_waits(waiting)} for your decision" if waiting else ""
        )
        return Summary(
            "attention",
            f"{count(len(cards), 'thing')} {verb} a look{also}",
            "This does not have to mean something is wrong. Read what happened and check "
            "whether you expected it.",
        )
    if waiting:
        return Summary(
            "attention",
            f"{count(waiting, 'rule')} {_waits(waiting)} for your decision",
            "Nothing else needs a look. A rule says what a tool or skill may do, and it only "
            "counts after you approve it.",
        )
    things = [thing for item in providers(board) for thing in item.tools] + skills(board)
    learning = sum(1 for thing in things if thing.state == "learning")
    if learning:
        return Summary(
            "learning",
            "Nothing unusual so far",
            f"CIM is still getting to know {learning} of your {len(things)} tools and skills. "
            f"It needs to see each one used {WARMUP} times before it can judge its behaviour."
            + _internet(board),
        )
    return Summary(
        "normal",
        "Everything is the same as before",
        "Your tools and skills are unchanged and do what they usually do. CIM compares each one "
        f"only with its own past.{_internet(board)}",
    )


def _internet(board: Board) -> str:
    """A skill that sends data out in every use never differs from its own past, so name it."""
    rows = board.skills.skills if board.skills is not None else ()
    names = []
    for row in rows:
        evidence = board.evidence.get(("skill", "", row.skill_id))
        if evidence is not None and evidence.places()["internet"]:
            names.append(quoted(row.name or row.skill_id))
    if not names:
        return ""
    shown = names[:3] + ([f"{len(names) - 3} more"] if len(names) > 3 else [])
    verb = "contacts" if len(names) == 1 else "contact"
    return (
        f" {count(len(names), 'skill')} {verb} the internet: {joined(shown)}. Check under Skills "
        "whether that fits the job."
    )


def _waits(number: int) -> str:
    return "waits" if number == 1 else "wait"


_APPROVED = {
    "offer": "A new version of the provider {} was approved.",
    "files": "You approved the program files of the provider {}.",
    "rolled_back": "You went back to an earlier version of the provider {}.",
}
_DECIDED = {
    "approve": "You approved a rule",
    "block": "You said no to a rule",
    "withdraw": "You took back a rule",
    "approve_step": "You said yes, once, to a step that was waiting",
    "block_step": "You said no to a step that was waiting",
}


def happenings(board: Board) -> list[Happening]:
    """Recent activity from both sides, newest first, with repeats in a row counted."""
    lines: list[tuple[str, str, Literal["plain", "attention"]]] = []
    lines += [(call.ts, _call(call), "plain") for call in board.calls]
    lines += [
        (c.ts, f"Tool {quoted(c.tool or c.server_id)}: {tool_change(c)}", "attention")
        for c in board.changes
    ]
    lines += [
        (a.ts, _APPROVED[a.kind].format(quoted(a.server_id)), "plain") for a in board.approvals
    ]
    lines += [
        (
            d.ts,
            f"{_DECIDED.get(d.answer, 'You answered about a rule')}"
            f"{': ' if d.title else ''}{d.title}.",
            "plain",
        )
        for d in board.decisions
    ]
    for alert in board.alerts:
        if alert.code in MONITOR_CODES | MISSED_CODES:
            lines.append((alert.ts, "CIM may have missed something.", "attention"))
        elif alert.code == UPDATE_CODE:
            text = f"An update is ready for the provider {quoted(alert.server_id)}."
            lines.append((alert.ts, text, "plain"))
        elif alert.code == PRIVATE_READ_CODE:
            text = "Your assistant read private data, so CIM became careful about sending."
            lines.append((alert.ts, text, "plain"))
        elif alert.code == HELD_STEP_CODE:
            verb = "would have stopped" if alert.happened else "stopped"
            lines.append(
                (alert.ts, f"CIM {verb} your assistant: {_step(alert.tool)}.", "attention")
            )
        elif alert.code == NOT_STARTED_CODE:
            text = f"CIM did not start the provider {quoted(alert.server_id)}."
            lines.append((alert.ts, text, "attention"))
        elif alert.code == BLOCKED_CODE:
            text = f"CIM stopped a message with the provider {quoted(alert.server_id)}."
            lines.append((alert.ts, text, "attention"))
        else:
            text = f"Tool {quoted(alert.tool or alert.server_id)} behaved unusually."
            lines.append((alert.ts, text, "attention"))
    if board.skills is not None:
        lines += [(run.ts, _run(run), "plain") for run in board.skills.runs]
        lines += [
            (c.ts, f"Skill {quoted(c.skill_id)}: {skill_change(c)}", "attention")
            for c in board.skills.changes
        ]
        lines += [
            (
                a.ts,
                f"One use of the skill {quoted(a.skill_id)} was not checked."
                if a.code in MISSED_CODES
                else f"Skill {quoted(a.skill_id)} behaved unusually.",
                "attention",
            )
            for a in board.skills.alerts
        ]
    lines.sort(key=lambda line: line[0], reverse=True)
    found: list[Happening] = []
    for ts, text, tone in lines:
        if found and found[-1].text == text:
            last = found[-1]
            found[-1] = Happening(last.ts, last.text, last.tone, last.times + 1)
        else:
            found.append(Happening(ts, text, tone))
    return found


def _call(call: ToolCall) -> str:
    end = {
        "ok": "It worked.",
        "error": "It reported an error.",
        "timeout": "It did not answer in time.",
    }.get(call.outcome, "")
    return f"Tool {quoted(call.tool)} was used. {end}".rstrip()


def _run(run: SkillRun) -> str:
    return f"Skill {quoted(run.skill_id)} was used."
