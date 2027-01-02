"""`cim-hook claude|cursor`: one check, started by the agent for each step (T-24, ADR-014).

The agent waits for this program every time, so it loads as little as it can. That is why it
is not part of `cim`, whose start-up takes longer than the check.

**Answer.** Exit code 2 refuses the step for both agents, and the words for the agent go to
stderr. Cursor also gets them as JSON. Any other failure must not end in "allowed", so in
blocking mode every error ends in exit code 2.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path
from typing import Any

MODE_ENV = "CIM_MCP_MODE"  # the MCP side's switch; "block" and "enforce" are one here
COMPONENT = "agent-hook"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="cim-hook", description=__doc__.split("\n")[0])
    parser.add_argument("agent", choices=["claude", "cursor"])
    parser.add_argument("--db", type=Path, required=True, help="the store, as a full path")
    parser.add_argument("--mode", choices=["watch", "block", "enforce"], default=None)
    parser.add_argument(
        "--room", action="store_true", help="run scripts in a closed-off space (Linux)"
    )
    given = parser.parse_args(argv)
    mode = given.mode or os.environ.get(MODE_ENV, "").strip() or "watch"
    raw = sys.stdin.buffer.read()
    when, number, command = "before", None, None
    about: dict[str, str] = {}
    try:
        from cim.hook.check import check
        from cim.hook.payload import parse

        step = parse(raw, "claude" if given.agent == "claude" else "cursor")
        tool, when = step.name, step.when
        watching = mode == "watch"
        answer = check(step, given.db, rooms=given.room and not watching, watching=watching)
        reason, marked_by = answer.reason, answer.marked_by
        number, command = answer.number, answer.command
        about = {"step_kind": step.tool}
        if answer.places and reason is None:  # a place that was refused can hold a secret
            about["place"] = ", ".join(answer.places)[:200]
        if answer.step:
            about["step"] = answer.step
        if answer.passed is not None:
            _note_passed(given.db, answer.passed, tool, about)
    except Exception as exc:  # noqa: BLE001 - whatever went wrong, the step was not checked
        print(f"cim-hook: {type(exc).__name__}: {str(exc)[:200]}", file=sys.stderr)
        reason = "not_understood" if type(exc).__name__ == "PayloadError" else "check_failed"
        marked_by, tool = None, "unknown"
    if reason is not None or marked_by is not None:
        _record(given.db, mode, reason, marked_by, tool, raw, about)
    if reason is None and command is not None:
        _change(given.agent, raw, command)
    if reason is None or mode == "watch":
        return 0
    return _refuse(given.agent, reason, when, number)


def _change(agent: str, raw: bytes, command: str) -> None:
    """Tell the agent to run this command instead. The user's own permission settings still count:
    the answer says nothing about those."""
    given = {**json.loads(raw.decode("utf-8-sig"))["tool_input"], "command": command}
    if agent == "cursor":
        print(json.dumps({"permission": "allow", "updated_input": given}))
    else:
        change = {"hookEventName": "PreToolUse", "updatedInput": given}
        print(json.dumps({"hookSpecificOutput": change}))


def _refuse(agent: str, reason: str, when: str, number: int | None) -> int:
    from cim.common.wording import held_text
    from cim.hook.check import REASONS

    text = held_text(REASONS[reason], number)
    if when == "after" and agent == "claude":
        # The step is already done. The agent must not go on with a result CIM could not note.
        print(json.dumps({"continue": False, "stopReason": text}))
        return 0
    if agent == "cursor":
        print(json.dumps({"permission": "deny", "user_message": text, "agent_message": text}))
    print(text, file=sys.stderr)
    return 2


def _record(
    db: Path,
    mode: str,
    reason: str | None,
    marked_by: str | None,
    tool: str,
    raw: bytes,
    about: dict[str, str],
) -> None:
    """Leave an alert in the store. Never the command or a path: they can hold a secret."""
    _save(
        db,
        {
            "code": "agent_step_held" if reason else "agent_private_read",
            "reason": reason or "private_read",
            "component": COMPONENT,
            "tool": tool[:200],
            "rule": marked_by,
            "blocked": bool(reason) and mode != "watch",
            "sha256": hashlib.sha256(raw).hexdigest(),
            **about,
        },
    )


def _note_passed(db: Path, how: str, tool: str, about: dict[str, str]) -> None:
    """For the "What happened?" report: what came in, and what could have left."""
    code = "agent_outside_text" if how == "outside" else "agent_step_passed"
    _save(
        db,
        {
            "code": code,
            "reason": how,
            "how": how,
            "component": COMPONENT,
            "tool": tool[:200],
            **about,
        },
    )


def _save(db: Path, payload: dict[str, Any]) -> None:
    try:
        from cim.common.runtime import utc_now
        from cim.common.schema.envelope import Artefact, Event
        from cim.common.store import BaselineStore

        ts = utc_now()
        Event(
            ts=ts,
            artefact=Artefact(type="monitor", component=COMPONENT),
            kind="alert",
            payload=payload,
        )
        db.parent.mkdir(parents=True, exist_ok=True)
        with BaselineStore(db) as store:
            artefact = store.get_or_create_artefact("monitor", COMPONENT, "agent")
            store.append_record(artefact, "alert", payload, ts)
    except Exception as exc:  # noqa: BLE001 - the decision stands without its record
        print(f"cim-hook: not recorded: {type(exc).__name__}", file=sys.stderr)


if __name__ == "__main__":
    raise SystemExit(main())
