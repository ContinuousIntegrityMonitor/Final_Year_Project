"""What Cursor and Claude Code tell a hook, turned into one form (T-24, ADR-014).

The two agents use different names for the same things. Nothing after this module knows
which agent it was. A message that is not understood raises PayloadError, and the caller
refuses the action: a hook that guesses would let an unknown action through.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, replace
from typing import Any, Literal

Agent = Literal["claude", "cursor"]
When = Literal["before", "after", "prompt"]
# "own" is a tool that only touches the agent itself, such as its to-do list.
Tool = Literal["read", "search", "write", "command", "fetch", "web_search", "mcp", "own", "other"]

_TOOLS: dict[str, Tool] = {
    "read": "read",
    "notebookread": "read",
    "grep": "search",
    "glob": "search",
    "write": "write",
    "edit": "write",
    "multiedit": "write",
    "notebookedit": "write",
    "delete": "write",
    "bash": "command",
    "powershell": "command",
    "shell": "command",
    "webfetch": "fetch",
    "websearch": "web_search",
    # A subagent's own actions reach the hook one by one, so starting one is harmless.
    "agent": "own",
    "task": "own",
    "todowrite": "own",
    "taskcreate": "own",
    "taskget": "own",
    "tasklist": "own",
    "taskupdate": "own",
    "askuserquestion": "own",
    "enterplanmode": "own",
    "exitplanmode": "own",
    "toolsearch": "own",
    "listagents": "own",
    "reportfindings": "own",
    # Loading a skill only gives the agent text. Its scripts arrive as commands of their own,
    # and so do the commands inside that text (PreSkillShellCommand).
    "skill": "own",
}
_PATH_KEYS = ("file_path", "notebook_path", "path", "target_file", "filePath")
_CLAUDE_WHEN: dict[str, When] = {
    "PreToolUse": "before",
    "PreSkillShellCommand": "before",  # a command that runs while a skill is being loaded
    "PostToolUse": "after",
    "PostToolUseFailure": "after",
    "UserPromptSubmit": "prompt",
}
_CURSOR_WHEN: dict[str, When] = {
    "preToolUse": "before",
    "beforeShellExecution": "before",
    "beforeReadFile": "before",
    "beforeMCPExecution": "before",
    "postToolUse": "after",
    "afterShellExecution": "after",
    "beforeSubmitPrompt": "prompt",
}
_REMARKS = frozenset({"description", "timeout", "run_in_background", "is_background"})
_MENTION = re.compile(r"(?:^|\s)@(\"[^\"]+\"|\S+)")


def tool_kind(name: str) -> Tool:
    """What the agent's own tool does, by the agent's word for it."""
    return _TOOLS.get(name.lower(), "other")


class PayloadError(ValueError):
    """The agent sent something this module does not understand."""


@dataclass(frozen=True)
class Step:
    """One thing the agent is about to do, or has just done."""

    when: When
    tool: Tool
    name: str  # the agent's own word for the tool
    cwd: str
    paths: tuple[str, ...] = ()
    command: str = ""
    url: str = ""
    output: str = ""  # only after the step
    text: str = ""  # everything the agent wrote for this step, to look for known keys
    given: str = ""  # the step without the agent's remarks about it, to recognise a repeat
    call: str = ""  # the agent's own number for this step, the same before and after
    can_change: bool = False  # the agent lets a hook put another command in its place


def parse(raw: bytes, agent: Agent) -> Step:
    try:
        body = json.loads(raw.decode("utf-8-sig"))  # PowerShell may add a byte order mark
    except (UnicodeDecodeError, ValueError, RecursionError) as exc:
        raise PayloadError(f"not a JSON message: {type(exc).__name__}") from None
    if not isinstance(body, dict):
        raise PayloadError("not a JSON object")
    event = body.get("hook_event_name")
    when = (_CLAUDE_WHEN if agent == "claude" else _CURSOR_WHEN).get(str(event))
    if when is None:
        raise PayloadError(f"unknown event: {str(event)[:60]}")
    cwd = _text(body.get("cwd")) or _first_root(body)
    if when == "prompt":
        said = _text(body.get("prompt"))
        return Step(when, "own", "prompt", cwd, paths=tuple(_mentioned(body)), text=said)
    if event in ("beforeShellExecution", "afterShellExecution"):
        command = _required(body, "command")
        output = _flat(body, "output")
        return Step(when, "command", "Shell", cwd, command=command, output=output, text=command)
    if event == "beforeReadFile":
        # `content` is the file itself. It is not looked at or kept.
        return Step(when, "read", "Read", cwd, paths=(_required(body, "file_path"),))
    name = _required(body, "tool_name")
    if event == "beforeMCPExecution":
        return Step(when, "mcp", name, cwd)
    given = body.get("tool_input")
    if not isinstance(given, Mapping):
        raise PayloadError(f"{name[:60]}: no tool_input")
    output = _flat(body, "tool_response", "tool_output", "error")
    step = _tool_step(when, name, cwd, given, output)
    kept = {key: value for key, value in given.items() if key not in _REMARKS}
    return replace(
        step,
        text=_flat(body, "tool_input"),
        given=json.dumps(kept, sort_keys=True),
        call=_text(body.get("tool_use_id")),
        can_change=event in ("PreToolUse", "preToolUse") and name != "Monitor",
    )


def _tool_step(when: When, name: str, cwd: str, given: Mapping[str, Any], output: str) -> Step:
    if name.startswith(("mcp__", "MCP:")):
        return Step(when, "mcp", name, cwd, output=output)
    tool = tool_kind(name)
    if name == "Monitor" and "command" in given:
        tool = "command"  # it runs in the background, but it is a command like any other
    paths = tuple(_text(given[key]) for key in _PATH_KEYS if _text(given.get(key)))
    if tool in ("read", "write") and not paths:
        raise PayloadError(f"{name[:60]}: no file path")
    if tool == "search":
        paths = tuple(_searched(given, paths))
    command = _required(given, "command") if tool == "command" else ""
    url = _required(given, "url") if tool == "fetch" else ""
    return Step(when, tool, name, cwd, paths=paths, command=command, url=url, output=output)


def _searched(given: Mapping[str, Any], paths: tuple[str, ...]) -> Iterator[str]:
    """Where a search looks. Only glob patterns name files; `pattern` can also be text."""
    base = paths[0] if paths else "."
    yield base
    for key in ("glob", "glob_pattern"):
        if _text(given.get(key)):
            yield f"{base}/{given[key]}"
    pattern = _text(given.get("pattern"))
    if pattern and "/" in pattern:
        yield pattern if pattern.startswith(("/", "~")) else f"{base}/{pattern}"


def _mentioned(body: Mapping[str, Any]) -> Iterator[str]:
    """Files the user adds with @. The agent gets them without a read the hook could see."""
    for found in _MENTION.finditer(_text(body.get("prompt"))):
        yield found.group(1).strip('"').rstrip(".,;:!?)")
    attached = body.get("attachments")
    for item in attached if isinstance(attached, list) else ():
        if isinstance(item, Mapping):
            yield from (_text(item[key]) for key in _PATH_KEYS if _text(item.get(key)))


def _first_root(body: Mapping[str, Any]) -> str:
    roots = body.get("workspace_roots")
    return _text(roots[0]) if isinstance(roots, list) and roots else ""


def _text(value: object) -> str:
    return value if isinstance(value, str) else ""


def _required(body: Mapping[str, Any], key: str) -> str:
    value = _text(body.get(key))
    if not value:
        raise PayloadError(f"no {key}")
    return value


def _flat(body: Mapping[str, Any], *keys: str) -> str:
    """Every piece of text in a result, one per line, whatever its shape."""
    found: list[str] = []
    todo: list[object] = [body[key] for key in reversed(keys) if key in body]
    while todo:
        item = todo.pop()
        if isinstance(item, str):
            found.append(item)
        elif isinstance(item, Mapping):
            todo.extend(reversed(list(item.values())))
        elif isinstance(item, list):
            todo.extend(reversed(item))
    return "\n".join(found)
