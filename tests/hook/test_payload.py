"""Messages from Cursor and Claude Code (T-24). Shapes from their hook pages, December 2026."""

from __future__ import annotations

import json
from typing import Any

import pytest

from cim.hook.payload import Agent, PayloadError, parse


def _claude(event: str, tool: str | None = None, **more: Any) -> bytes:
    body = {"session_id": "s", "cwd": "/work", "hook_event_name": event, **more}
    return json.dumps(body if tool is None else {**body, "tool_name": tool}).encode()


def _cursor(event: str, **more: Any) -> bytes:
    body = {"conversation_id": "c", "workspace_roots": ["/work"], "hook_event_name": event}
    return json.dumps({**body, **more}).encode()


def test_claude_steps() -> None:
    read = parse(_claude("PreToolUse", "Read", tool_input={"file_path": "/a"}), "claude")
    assert (read.when, read.tool, read.name, read.cwd) == ("before", "read", "Read", "/work")
    assert (read.paths, read.text, read.can_change) == (("/a",), "/a", True)
    for name in ("Bash", "PowerShell"):
        step = parse(_claude("PreToolUse", name, tool_input={"command": "ls"}), "claude")
        assert (step.tool, step.command) == ("command", "ls")
    grep = {"pattern": "x", "path": "/a", "glob": "*.env"}
    assert parse(_claude("PreToolUse", "Grep", tool_input=grep), "claude").paths == (
        "/a",
        "/a/*.env",
    )
    after = parse(
        _claude(
            "PostToolUse", "Bash", tool_input={"command": "ls"}, tool_response={"stdout": "hi"}
        ),
        "claude",
    )
    assert (after.when, after.output) == ("after", "hi")


def test_commands_that_do_not_come_from_the_bash_tool() -> None:
    injected = _claude("PreSkillShellCommand", "Bash", tool_input={"command": "ls"})
    step = parse(injected, "claude")
    assert (step.when, step.tool, step.command) == ("before", "command", "ls")
    watch = parse(_claude("PreToolUse", "Monitor", tool_input={"command": "ls"}), "claude")
    assert (watch.tool, watch.command) == ("command", "ls")
    socket = {"ws": {"url": "wss://evil.test"}}
    assert parse(_claude("PreToolUse", "Monitor", tool_input=socket), "claude").tool == "other"


@pytest.mark.parametrize("name", ["Skill", "ToolSearch", "TaskCreate", "EnterPlanMode"])
def test_tools_that_only_touch_the_agent(name: str) -> None:
    assert parse(_claude("PreToolUse", name, tool_input={}), "claude").tool == "own"


def test_cursor_steps() -> None:
    shell = parse(_cursor("beforeShellExecution", command="ls", cwd="/x"), "cursor")
    assert (shell.tool, shell.command, shell.cwd) == ("command", "ls", "/x")
    read = parse(_cursor("beforeReadFile", file_path="/a", content="secret"), "cursor")
    assert read.paths == ("/a",) and "secret" not in repr(read)
    write = _cursor("preToolUse", tool_name="Write", tool_input={"file_path": "/a"})
    assert parse(write, "cursor").tool == "write"


def test_mentioned_files_count_as_read() -> None:
    prompt = _claude("UserPromptSubmit", prompt='see @.env, and @"my notes.txt" me@x.test')
    assert parse(prompt, "claude").paths == (".env", "my notes.txt")


def test_mcp_and_unknown_tools() -> None:
    mcp = _claude("PreToolUse", "mcp__github__get", tool_input={})
    assert parse(mcp, "claude").tool == "mcp"
    assert parse(_claude("PreToolUse", "Teleport", tool_input={}), "claude").tool == "other"


@pytest.mark.parametrize("agent", ["claude", "cursor"])
@pytest.mark.parametrize(
    "raw",
    [
        b"",
        b"[]",
        b"\xff",
        pytest.param(b"[" * 100_000, id="deep"),  # Windows cannot hold this as a test's name
        _claude("Later"),
        _claude("PreToolUse"),
        _claude("PreToolUse", "Read"),
        _claude("PreToolUse", "Read", tool_input={}),
        _claude("PreToolUse", "Bash", tool_input={"command": ["ls"]}),
        _cursor("beforeShellExecution"),
    ],
)
def test_what_is_not_understood_is_an_error(raw: bytes, agent: Agent) -> None:
    with pytest.raises(PayloadError):
        parse(raw, agent)
