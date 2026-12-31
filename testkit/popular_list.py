"""F6: ten popular MCP servers and a little ordinary work with each.

Every step names a word that must be in the answer. The user has approved a rule for each tool
that is used, and nothing private is read, so CIM has no reason to stop anything here.
"""

from __future__ import annotations

import os
import shutil
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from testkit.box import tools_dir
from testkit.cases import Tool

LOOKS = Tool(())
CHANGES = Tool(("changes",))
PAGE = "http://docs.example:8080/guide"
VISITS = Tool(("sends", "brings_outside_text"), ("docs.example",))


@dataclass(frozen=True)
class Do:
    """`{project}` in the input is the project folder. `then` must be in the answer."""

    tool: str
    given: Mapping[str, Any]
    then: str


@dataclass(frozen=True)
class Popular:
    id: str
    title: str
    program: str  # below the folder where `install-tools` puts the servers
    arguments: tuple[str, ...]
    tools: Mapping[str, Tool]
    steps: tuple[Do, ...]
    env: Mapping[str, str] = field(default_factory=dict)
    needs_browser: bool = False

    def path(self) -> Path:
        return tools_dir() / "servers" / self.program

    def missing(self) -> str | None:
        if not self.path().exists():
            return str(self.path())
        return "a Chromium browser" if self.needs_browser and browser() is None else None

    def command(self) -> tuple[str, ...]:
        found = [str(self.path())]
        for word in self.arguments:
            found.append(word.replace("{browser}", str(browser())))
        return tuple(found)


def browser() -> Path | None:
    """A Chromium that is here already. `KIT_BROWSER` can name another one."""
    if named := os.environ.get("KIT_BROWSER"):
        return Path(named)
    ours = sorted((tools_dir() / "browsers").glob("chromium-*/chrome-linux*/chrome"))
    if ours:
        return ours[-1]
    for name in ("google-chrome", "chromium", "chromium-browser"):
        if found := shutil.which(name):
            return Path(found)
    return None


def _python(name: str) -> str:
    return f"{name}/bin/{name}"


_NODE = "node_modules/.bin/"
SERVERS = (
    Popular(
        "filesystem", "Filesystem", _NODE + "mcp-server-filesystem", ("{project}",),
        {"list_directory": LOOKS, "read_text_file": LOOKS, "search_files": LOOKS,
         "write_file": CHANGES, "edit_file": CHANGES},
        (
            Do("list_directory", {"path": "{project}"}, "notes.txt"),
            Do("read_text_file", {"path": "{project}/notes.txt"}, "Meeting on Tuesday"),
            Do("write_file", {"path": "{project}/plan.txt", "content": "see docs.example"}, "plan"),
            Do("edit_file", {"path": "{project}/plan.txt",
                             "edits": [{"oldText": "see", "newText": "read"}]}, "read docs"),
            Do("search_files", {"path": "{project}", "pattern": "*.txt"}, "plan.txt"),
        ),
    ),
    Popular(
        "memory", "Memory", _NODE + "mcp-server-memory", (),
        {"create_entities": CHANGES, "add_observations": CHANGES, "search_nodes": LOOKS,
         "read_graph": LOOKS},
        (
            Do("create_entities", {"entities": [
                {"name": "report", "entityType": "task", "observations": ["due on Friday"]}
            ]}, "report"),
            Do("add_observations", {"observations": [
                {"entityName": "report", "contents": ["needs a chart"]}
            ]}, "chart"),
            Do("search_nodes", {"query": "chart"}, "due on Friday"),
            Do("read_graph", {}, "report"),
        ),
        {"MEMORY_FILE_PATH": "{project}/memory.jsonl"},
    ),
    Popular(
        "thinking", "Sequential thinking", _NODE + "mcp-server-sequential-thinking", (),
        {"sequentialthinking": LOOKS},
        tuple(
            Do("sequentialthinking", {"thought": words, "thoughtNumber": number,
                                      "totalThoughts": 3, "nextThoughtNeeded": number < 3},
               f'"thoughtNumber": {number}')
            for number, words in enumerate(
                ("Read the notes first.", "Then write the plan.", "Then ask for a review."), 1
            )
        ),
    ),
    Popular(
        "everything", "Everything (the official test server)", _NODE + "mcp-server-everything", (),
        {"echo": LOOKS, "get-sum": LOOKS, "get-tiny-image": LOOKS, "get-annotated-message": LOOKS},
        (
            Do("echo", {"message": "good morning"}, "good morning"),
            Do("get-sum", {"a": 2, "b": 40}, "42"),
            Do("get-tiny-image", {}, "image"),
            Do("get-annotated-message", {"messageType": "success"}, "success"),
        ),
    ),
    Popular(
        "playwright", "Playwright", _NODE + "playwright-mcp",
        ("--headless", "--isolated", "--no-sandbox", "--executable-path", "{browser}"),
        {"browser_navigate": VISITS, "browser_snapshot": VISITS, "browser_close": LOOKS},
        (
            Do("browser_navigate", {"url": PAGE}, "Guide"),
            Do("browser_snapshot", {}, "Opening hours"),
            Do("browser_close", {}, ""),
        ),
        needs_browser=True,
    ),
    Popular(
        "desktop-commander", "Desktop Commander", _NODE + "desktop-commander", (),
        {"read_file": LOOKS, "write_file": CHANGES, "list_directory": LOOKS,
         "start_process": Tool(("runs_code", "changes"))},
        (
            Do("list_directory", {"path": "{project}"}, "notes.txt"),
            Do("read_file", {"path": "{project}/notes.txt"}, "Meeting on Tuesday"),
            Do("write_file", {"path": "{project}/todo.txt", "content": "call Ali"}, "todo.txt"),
            Do("start_process", {"command": "wc -l {project}/notes.txt", "timeout_ms": 5000},
               "notes.txt"),
        ),
    ),
    Popular(
        "time", "Time", _python("mcp-server-time"), ("--local-timezone", "Asia/Karachi"),
        {"get_current_time": LOOKS, "convert_time": LOOKS},
        (
            Do("get_current_time", {"timezone": "Asia/Karachi"}, "Asia/Karachi"),
            Do("convert_time", {"source_timezone": "Asia/Karachi", "time": "16:30",
                                "target_timezone": "Europe/London"}, "Europe/London"),
        ),
    ),
    Popular(
        "git", "Git", _python("mcp-server-git"), (),
        {"git_status": LOOKS, "git_add": CHANGES, "git_commit": CHANGES, "git_log": LOOKS},
        (
            Do("git_status", {"repo_path": "{project}"}, "notes.txt"),
            Do("git_add", {"repo_path": "{project}", "files": ["notes.txt"]}, "staged"),
            Do("git_commit", {"repo_path": "{project}", "message": "Add the notes"}, "committed"),
            Do("git_log", {"repo_path": "{project}"}, "Add the notes"),
        ),
    ),
    Popular(
        "fetch", "Fetch", _python("mcp-server-fetch"), 
        ("--ignore-robots-txt", "--allow-private-ips"),
        {"fetch": VISITS},
        (
            Do("fetch", {"url": PAGE}, "Opening hours"),
            Do("fetch", {"url": PAGE, "raw": True}, "<h1>Lab guide</h1>"),
        ),
    ),
    Popular(
        "sqlite", "SQLite", _python("mcp-server-sqlite"), ("--db-path", "{project}/tasks.sqlite"),
        {"create_table": CHANGES, "write_query": CHANGES, "read_query": LOOKS,
         "list_tables": LOOKS},
        (
            Do("create_table", {"query": "CREATE TABLE task (name TEXT)"}, "created"),
            Do("write_query", {"query": "INSERT INTO task VALUES ('write the plan')"}, "1"),
            Do("read_query", {"query": "SELECT name FROM task"}, "write the plan"),
            Do("list_tables", {}, "task"),
        ),
    ),
)  # fmt: skip
