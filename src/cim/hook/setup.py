"""The settings that make Cursor or Claude Code call the hook (T-24, ADR-014).

Both agents let a step through when a hook crashes or is missing, unless they are told not to.
In blocking mode these settings say so. Claude Code needs version 2.1.332 or newer: older
ones do not report the commands that run while a skill is loaded, and before 2.1.295 they
ignore what to do when a hook fails.

`python -m cim.hook.setup claude --db <store>` prints them. It changes no file, because the
user may already have hooks of their own there.
"""

from __future__ import annotations

import argparse
import json
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Any, Literal

TIMEOUT_S = 30
_CURSOR_EVENTS = (
    "beforeShellExecution",
    "beforeReadFile",
    "preToolUse",
    "postToolUse",
    "afterShellExecution",
    "beforeSubmitPrompt",
)


def hook_command(agent: str, store: Path, mode: str) -> list[str]:
    # The interpreter by its full path: the agent may not have CIM's environment on PATH.
    return [
        sys.executable,
        "-m",
        "cim.hook.main",
        agent,
        "--db",
        str(store.absolute()),
        "--mode",
        mode,
    ]


def settings(
    agent: Literal["claude", "cursor"], store: Path, mode: Literal["watch", "block", "enforce"]
) -> dict[str, Any]:
    """What goes in `.claude/settings.json` or `.cursor/hooks.json`."""
    words = hook_command(agent, store, mode)
    block = mode != "watch"
    if agent == "claude":
        hook: dict[str, Any] = {
            "type": "command",
            "command": words[0],
            "args": words[1:],
            "timeout": TIMEOUT_S,
            "onFailure": "block" if block else "continue",
        }
        entry = [{"hooks": [hook]}]
        events = ("PreToolUse", "PostToolUse", "PostToolUseFailure", "UserPromptSubmit")
        in_skills = [{"matcher": "Bash|PowerShell", "hooks": [hook]}]
        return {"hooks": {**dict.fromkeys(events, entry), "PreSkillShellCommand": in_skills}}
    line = subprocess.list2cmdline(words) if sys.platform == "win32" else shlex.join(words)
    if sys.platform == "win32":
        line = f"& {line}"  # Cursor starts it with PowerShell
    item = {"command": line, "timeout": TIMEOUT_S, "failClosed": block}
    return {"version": 1, "hooks": {event: [item] for event in _CURSOR_EVENTS}}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m cim.hook.setup")
    parser.add_argument("agent", choices=["claude", "cursor"])
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--mode", choices=["watch", "block", "enforce"], default="watch")
    given = parser.parse_args(argv)
    print(json.dumps(settings(given.agent, given.db, given.mode), indent=2))
    if given.agent == "claude":
        print("Needs Claude Code 2.1.332 or newer. Check with: claude --version", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
