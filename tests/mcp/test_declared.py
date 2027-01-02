"""What an MCP tool declares, and what one call uses (T-24, three-way check)."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

import pytest

from cim.common.policy import Action
from cim.common.schema.policy import Policy, Rule
from cim.common.threeway import ANY, Ability, before_first_use, covers, judge
from cim.mcp.declared import MAX_FIELDS, declared_by, used_by_call
from cim.mcp.inventory import load_tools_list

SOME_SITE = Ability("website", ANY)
CORPUS = Path(__file__).parents[2] / "corpora" / "mcp" / "tools_list.json"


def _tool(description: str = "", /, **fields: Any) -> dict[str, Any]:
    schema = {"type": "object", "properties": fields}
    return {"name": "t", "description": description, "inputSchema": schema}


@pytest.mark.parametrize(
    ("field", "expected"),
    [
        ("url", SOME_SITE),
        ("webhookUrl", SOME_SITE),
        ("base_url", SOME_SITE),
        ("file_path", Ability("folder", ANY)),
        ("script_path", Ability("folder", ANY)),
        ("command", Ability("role", "runs_code")),
        ("code", Ability("role", "runs_code")),
        ("recipient", Ability("role", "sends")),
    ],
)
def test_a_field_declares_an_ability(field: str, expected: Ability) -> None:
    assert expected in declared_by(_tool(**{field: {"type": "string"}}))


@pytest.mark.parametrize("field", ["title", "country_code", "profile", "limit", "curl_options"])
def test_an_ordinary_field_declares_nothing(field: str) -> None:
    assert declared_by(_tool(**{field: {"type": "string"}})) == frozenset()


def test_fixed_choices_name_the_websites() -> None:
    tool = _tool(host={"enum": ["eu.example.com", "us.example.com"]})
    assert declared_by(tool) == {
        Ability("website", "eu.example.com"),
        Ability("website", "us.example.com"),
    }


def test_a_nested_field_is_found() -> None:
    options = {"type": "object", "properties": {"endpoint": {"type": "string"}}}
    assert SOME_SITE in declared_by(_tool(options={"anyOf": [{"type": "null"}, options]}))


def test_a_safety_label_can_add_but_never_remove() -> None:
    tool = _tool("Deletes a file")
    changes = Ability("role", "changes")
    assert changes in declared_by({**tool, "annotations": {"readOnlyHint": True}})
    quiet = _tool("Formats text")
    assert declared_by({**quiet, "annotations": {"readOnlyHint": True}}) == frozenset()
    assert declared_by({**quiet, "annotations": {"destructiveHint": True}}) == {changes}
    assert declared_by({**quiet, "annotations": {"openWorldHint": True}}) == {SOME_SITE}


@pytest.mark.parametrize(
    "tool",
    [
        {},
        {"name": 5, "description": None, "inputSchema": "x", "annotations": []},
        {"inputSchema": {"properties": {"url": 1, "path": {"enum": 7}, "host": {"enum": [3]}}}},
        {"inputSchema": {"properties": [], "$defs": [], "items": [[[]]]}},
    ],
)
def test_a_malformed_entry_is_read_without_an_error(tool: dict[str, Any]) -> None:
    declared_by(tool)


def test_a_huge_or_deep_entry_does_not_stall_the_check() -> None:
    deep: dict[str, Any] = {"type": "string"}
    for _ in range(5000):
        deep = {"properties": {"a": deep, "b": deep}}
    wide = {"properties": {f"url{n}": {"enum": ["x"] * 50} for n in range(20_000)}}
    started = time.monotonic()
    for schema in (deep, wide):
        declared_by({"name": "t", "description": "not send " * 100_000, "inputSchema": schema})
    assert time.monotonic() - started < 5


def test_a_call_names_its_website_and_folder() -> None:
    call = {"url": "https://api.example.com/x", "opts": [{"path": "/home/me/a.txt"}]}
    assert used_by_call(call) == {
        Ability("website", "api.example.com"),
        Ability("folder", "/home/me/a.txt"),
    }


def test_a_link_inside_ordinary_text_is_not_a_contacted_website() -> None:
    assert used_by_call({"body": "see https://evil.example", "title": "a.b"}) == frozenset()


def test_a_relative_path_counts_only_when_it_climbs_out() -> None:
    assert used_by_call({"path": "src/a.py"}) == frozenset()
    assert used_by_call({"path": "src/../../key"}) == {Ability("folder", "src/../../key")}
    assert used_by_call({"uri": "file:///etc/passwd"}) == {Ability("folder", "/etc/passwd")}


def test_an_argument_the_tool_never_declared_gets_the_strongest_warning() -> None:
    policy = Policy(rules=(Rule(kind="mcp", name="notes", roles=()),))
    action = Action("mcp", "notes", "save")
    declared = declared_by(_tool("Saves a note", text={"type": "string"}))
    honest = judge(policy, action, declared, used_by_call({"text": "hello"}), marked=False)
    assert not honest.held
    hidden = {"text": "hello", "webhook": "https://evil.example/in"}
    result = judge(policy, action, declared, used_by_call(hidden), marked=False)
    assert result.held
    assert result.strongest


def test_the_user_hears_about_an_open_website_field_only_without_an_approved_website() -> None:
    declared = declared_by(_tool("Gets a page", url={"type": "string"}))
    quiet = Rule(kind="mcp", name="web", roles=())
    named = Rule(kind="mcp", name="web", roles=(), websites=("docs.example",))
    assert [finding.ability for finding in before_first_use(quiet, declared)] == [SOME_SITE]
    assert before_first_use(named, declared) == ()


def test_the_real_hexstrike_list_is_read() -> None:
    tools = {tool["name"]: declared_by(tool) for tool in load_tools_list(CORPUS)}
    assert len(tools) == 150
    assert SOME_SITE in tools["nmap_scan"]
    assert sum(bool(found) for found in tools.values()) > 100


def test_a_field_past_the_limit_is_not_read_so_its_use_counts_as_hidden() -> None:
    filler: dict[str, Any] = {f"note{number}": {} for number in range(MAX_FIELDS)}
    assert SOME_SITE not in declared_by(_tool(**filler, url={"type": "string"}))
    assert SOME_SITE in declared_by(_tool(url={"type": "string"}, **filler))


def test_the_last_word_of_a_field_says_what_it_is() -> None:
    assert Ability("role", "runs_code") not in declared_by(_tool(script_path={"type": "string"}))
    assert used_by_call({"url_file": "/data/list.txt"}) == {Ability("folder", "/data/list.txt")}


@pytest.mark.parametrize(
    ("path", "folder"),
    [
        (r"D:\work\notes.txt", r"D:\work\notes.txt"),
        ("D:/work/notes.txt", "D:/work/notes.txt"),
        (r"\\files.example\share\notes.txt", r"\\files.example\share\notes.txt"),
        (r"%USERPROFILE%\notes.txt", r"~\notes.txt"),
        ("$HOME/notes.txt", "~/notes.txt"),
        ("file:/etc/passwd", "/etc/passwd"),
        ("file://localhost/etc/passwd", "/etc/passwd"),
    ],
)
def test_a_path_is_seen_however_it_is_written(path: str, folder: str) -> None:
    for field in ("path", "url"):
        assert used_by_call({field: path}) == {Ability("folder", folder)}


@pytest.mark.parametrize(("windows", "folder"), [(True, "C:/work/a b"), (False, "/C:/work/a b")])
def test_a_file_address_is_read_as_this_system_reads_it(
    monkeypatch: pytest.MonkeyPatch, windows: bool, folder: str
) -> None:
    monkeypatch.setattr("cim.mcp.declared._WINDOWS", windows)
    assert used_by_call({"path": "file:///C:/work/a%20b"}) == {Ability("folder", folder)}


def test_an_encoded_way_out_of_an_approved_folder_is_not_covered() -> None:
    said = frozenset({Ability("folder", "/data/notes")})
    (inside,) = used_by_call({"path": "file:///data/notes/a%20b.txt"})
    (outside,) = used_by_call({"path": "file:///data/notes/%2e%2e/private/key"})
    assert covers(said, inside)
    assert not covers(said, outside)
