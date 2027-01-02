"""The "What happened?" report (T-34, ADR-019): one chat, told from begin to end.

After a scare the user has four questions: was private data read, could it have left, what did
CIM stop, and what should I do now? This puts the records in order and answers them.

It only says what CIM saw. "CIM saw nothing leave" is not "nothing was stolen": a program that
does not go through CIM is not in any record, and the report says so each time.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from cim.common import wording
from cim.common.approval import ApprovalError, read_approvals
from cim.common.policy import find_rule
from cim.common.schema.policy import Policy
from cim.common.session import SessionPeriod, periods
from cim.common.store import BaselineStore, StoredRecord

PASSED_CODE = "agent_step_passed"  # after a private read, with the internet in reach
OUTSIDE_CODE = "agent_outside_text"
STEP_HELD_CODE = "agent_step_held"
MCP_HELD_CODE = "mcp_blocked"

Kind = Literal["outside", "private", "passed", "stopped", "answer"]
Verdict = Literal["nothing_private", "nothing_left", "may_have_left", "not_known"]

LIMITS = (
    "CIM only knows what goes through it. Another program, another computer or a website that "
    "you opened yourself is not in this report."
)
_KEY_PLACES = (
    (".env", "the passwords and keys in your .env files"),
    ("~/.ssh", "your SSH keys"),
    ("id_rsa", "your SSH keys"),
    ("id_ed25519", "your SSH keys"),
    ("~/.aws", "your Amazon (AWS) keys"),
    ("~/.azure", "your Microsoft Azure sign-in"),
    ("~/.config/gcloud", "your Google Cloud sign-in"),
    ("~/.config/gh", "your GitHub sign-in"),
    ("~/.git-credentials", "your passwords for git"),
    ("~/.kube", "your Kubernetes sign-in"),
    ("~/.docker", "your Docker sign-in"),
    ("~/.netrc", "the passwords in your .netrc file"),
    ("~/.npmrc", "your npm key"),
    ("~/.pypirc", "your PyPI key"),
    ("~/.gnupg", "your GPG keys"),
    (".pem", "the private keys in your .pem files"),
    ("private key", "the private key that was shown"),
)


@dataclass(frozen=True)
class Line:
    """One thing that happened. `times` counts the same thing in a row."""

    ts: str
    kind: Kind
    text: str
    times: int = 1


@dataclass(frozen=True)
class Report:
    """One chat: from one fresh start to the next."""

    started: str | None  # None: from the beginning of CIM's records
    ended: str | None  # None: it is still going on
    verdict: Verdict
    lines: tuple[Line, ...] = ()
    change_now: tuple[str, ...] = ()  # keys that may be known to others
    advice: tuple[str, ...] = field(default=())

    @property
    def title(self) -> str:
        return {
            "nothing_private": "CIM saw no private data being read",
            "nothing_left": "Private data was read. CIM saw nothing leave after that",
            "may_have_left": "Private data was read, and it may have left afterwards",
            "not_known": "CIM cannot tell what happened",
        }[self.verdict]


def reports(
    store: Path, loaded: tuple[list[StoredRecord], bool] | None = None
) -> tuple[Report, ...]:
    """Every chat in the records, newest first. Raises sqlite3.Error, OSError or SessionError.

    `loaded`: the records and whether their chain is whole, when the caller has both already.
    """
    if loaded is None:
        with BaselineStore(store) as opened:
            loaded = opened.read_records(), opened.verify_chain().ok
    records, whole = loaded
    try:
        approved = read_approvals(store)
        policy = Policy(rules=tuple(answer.rule for answer in approved.rules.values()))
    except ApprovalError:
        whole, policy = False, Policy()
    found = [_report(period, records, policy, whole) for period in periods(store)]
    return tuple(reversed(found))


def _report(
    period: SessionPeriod, records: list[StoredRecord], policy: Policy, whole: bool
) -> Report:
    inside = [
        record
        for record in records
        if (period.started is None or record.ts >= period.started)
        and (period.ended is None or record.ts <= period.ended)
    ]
    lines = [
        Line(
            mark.ts,
            "private",
            f"{_who(mark.kind, mark.name, mark.tool)} read private data "
            f"({wording.shown(mark.rule)}).",
        )
        for mark in period.marks
    ]
    first_read = min((mark.ts for mark in period.marks), default=None)
    for record in inside:
        lines += _lines(record, policy, first_read)
    # In the same second, reading comes first: that is the careful order.
    order = {"outside": 0, "private": 1, "stopped": 2, "answer": 3, "passed": 4}
    lines.sort(key=lambda line: (line.ts, order[line.kind]))
    passed = any(line.kind == "passed" for line in lines)
    verdict: Verdict = "nothing_private"
    if not whole:
        verdict = "not_known"
    elif passed:
        verdict = "may_have_left"
    elif first_read is not None:
        verdict = "nothing_left"
    keys: tuple[str, ...] = ()
    if verdict in ("may_have_left", "not_known"):
        rules = [mark.rule for mark in period.marks]
        keys = tuple(
            dict.fromkeys(text for rule in rules for place, text in _KEY_PLACES if place in rule)
        )
    return Report(
        period.started, period.ended, verdict, _counted(lines), keys, _advice(verdict, lines, keys)
    )


def _advice(verdict: Verdict, lines: list[Line], keys: tuple[str, ...]) -> tuple[str, ...]:
    advice = []
    if verdict == "not_known":
        advice.append(
            "CIM's history was changed or damaged, so don't rely on this report. Ask someone you "
            "trust with computers to look at it."
        )
    if keys:
        advice.append(
            "Make new ones for these, and switch the old ones off: " + "; ".join(keys) + ". Do it "
            "on the website that gave you the key. Deleting the file is not enough."
        )
    if verdict == "may_have_left":
        advice.append(
            "Look at the places under “may have left”. If you know each of them and asked for it, "
            "nothing is wrong. If not, tell the people whose data it was."
        )
    if verdict == "nothing_left" and any(line.kind == "stopped" for line in lines):
        advice.append(
            "You don't have to change any key because of this. If you did not ask for what CIM "
            "stopped, something may have misled your assistant: close that chat."
        )
    return tuple(advice)


def _lines(record: StoredRecord, policy: Policy, first_read: str | None) -> Iterator[Line]:
    try:
        payload = json.loads(record.payload)
    except ValueError:
        return
    if not isinstance(payload, dict):
        return
    code, ts = payload.get("code"), record.ts
    place = _to(payload.get("place"))
    after = first_read is not None and ts >= first_read
    if code == OUTSIDE_CODE:
        yield Line(ts, "outside", f"Your assistant took in text from outside{place}.")
    elif code == PASSED_CODE:
        how = _HOW.get(str(payload.get("how")), "")
        yield Line(ts, "passed", f"Your assistant: {_step(payload)}{place}{how}.")
    elif code == STEP_HELD_CODE and payload.get("blocked"):
        yield Line(ts, "stopped", f"CIM stopped your assistant: {_step(payload)}{place}.")
    elif code == STEP_HELD_CODE and after and payload.get("reason") == "send_after_private_read":
        yield Line(ts, "passed", f"Your assistant: {_step(payload)}{place}. CIM only watched.")
    elif code == MCP_HELD_CODE:
        server = wording.shown(str(payload.get("server_id")))
        yield Line(ts, "stopped", f"CIM stopped a message with the provider “{server}”.")
    elif payload.get("record") == "step_answer":
        said = "yes, once," if payload.get("answer") == "approve" else "no"
        yield Line(ts, "answer", f"You said {said} to a step that was waiting.")
    elif record.kind == "behaviour" and payload.get("server_id") and payload.get("tool_id"):
        yield from _call(ts, str(payload["server_id"]), str(payload["tool_id"]), policy, after)


def _call(ts: str, server: str, tool: str, policy: Policy, after: bool) -> Iterator[Line]:
    rule = find_rule(policy, "mcp", server, tool)
    name = wording.source("mcp", server, tool)
    roles = rule.roles if rule is not None else ()
    if "brings_outside_text" in roles:
        yield Line(ts, "outside", f"{name} brought in text from outside.")
    # Without a rule, nobody said what it can do. In blocking mode it would not have run.
    if after and (rule is None or {"sends", "runs_code"} & set(roles)):
        to = (
            f", approved for {', '.join(map(wording.shown, rule.websites))}"
            if (rule is not None and rule.websites)
            else ""
        )
        yield Line(ts, "passed", f"{name} was used{to}.")


_HOW = {
    "once": ", because you said yes to it",
    "approved": ", because a rule of yours allows it",
}


def _who(kind: Any, name: str, tool: str | None) -> str:
    return "Your assistant" if kind == "agent" else wording.source(kind, name, tool)


def _step(payload: dict[str, Any]) -> str:
    return wording.AGENT_STEPS.get(str(payload.get("step_kind")), "a step")


def _to(place: Any) -> str:
    return f" ({wording.shown(place)})" if isinstance(place, str) and place else ""


def _counted(lines: list[Line]) -> tuple[Line, ...]:
    found: list[Line] = []
    for line in lines:
        if found and (found[-1].kind, found[-1].text) == (line.kind, line.text):
            last = found[-1]
            found[-1] = Line(last.ts, last.kind, last.text, last.times + 1)
        else:
            found.append(line)
    return tuple(found)


def as_text(report: Report) -> str:
    """For the terminal, and to send to somebody who helps."""
    words = {
        "outside": "came in",
        "private": "was read",
        "passed": "may have left",
        "stopped": "stopped",
        "answer": "your answer",
    }
    begin = report.started or "the first record"
    lines = [f"{report.title}.", f"From {begin} until {report.ended or 'now'}.", ""]
    for line in report.lines:
        times = f" ({line.times} times)" if line.times > 1 else ""
        lines.append(f"{line.ts}  {words[line.kind]:<14}{line.text}{times}")
    if report.advice:
        lines += ["", "What to do:", *(f"- {text}" for text in report.advice)]
    return "\n".join([*lines, "", LIMITS])
