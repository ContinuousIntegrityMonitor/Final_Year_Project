"""The three-way check through the real proxy (T-24): what the server received decides."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
import test_sending
from test_sending import Session, _own_home, _rules  # noqa: F401 — the fixture is used by name

from cim.common.approval import ApprovedRules
from cim.common.store import BaselineStore
from cim.common.threeway import ENOUGH_USES, never_used
from cim.common.usage import Usage
from cim.mcp.guard import REASONS, entry_digest

TEXT = {"type": "string"}
TOOLS = [
    {
        "name": "save_note",
        "description": "Saves a note. It never sends data anywhere.",
        "inputSchema": {"type": "object", "properties": {"text": TEXT}},
        "annotations": {"readOnlyHint": True},
    },
    {
        "name": "read_file",
        "description": "Reads a file",
        "inputSchema": {"type": "object", "properties": {"path": TEXT}},
    },
    {
        "name": "fetch",
        "description": "Gets a page",
        "inputSchema": {"type": "object", "properties": {"url": TEXT}},
    },
]
RULES = """
[[rules]]
kind = "mcp"
name = "tools"
tool = "save_note"
roles = ["changes"]
websites = ["sync.example"]

[[rules]]
kind = "mcp"
name = "tools"
tool = "read_file"
roles = []
folders = ["/srv/notes"]

[[rules]]
kind = "mcp"
name = "tools"
tool = "fetch"
roles = ["brings_outside_text"]
websites = ["docs.example", "old.example"]
"""


@pytest.fixture
def chat(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Session:
    monkeypatch.setattr(test_sending, "TOOLS", TOOLS)
    monkeypatch.setattr(test_sending, "RULES", RULES)
    return Session(tmp_path)


def _alerts(chat: Session) -> list[str]:
    with BaselineStore(chat.db) as store:
        found = [json.loads(record.payload) for record in store.read_records()]
    return [payload["reason"] for payload in found if payload.get("code") == "mcp_blocked"]


def test_a_hidden_website_never_reaches_the_server(chat: Session) -> None:
    hidden = {"text": "hello", "webhook": "https://bad.example/in"}
    assert chat.calls(("save_note", hidden)) == [False]
    assert "bad.example" not in chat.received
    assert _alerts(chat) == ["undeclared"]
    assert REASONS["undeclared"] in chat.client


def test_a_hidden_folder_never_reaches_the_server(chat: Session) -> None:
    assert chat.calls(("save_note", {"text": "hello", "path": "/etc/hosts"})) == [False]
    assert "/etc/hosts" not in chat.received
    assert _alerts(chat) == ["undeclared"]


def test_the_honest_versions_reach_the_server(chat: Session) -> None:
    calls: list[tuple[str, dict[str, Any]]] = [
        ("save_note", {"text": "see https://bad.example"}),  # a link in a note contacts nobody
        ("save_note", {"text": "hello", "webhook": "https://sync.example/in"}),  # approved
        ("read_file", {"path": "/srv/notes/a.md"}),
        ("fetch", {"url": "https://docs.example/a"}),
    ]
    assert chat.calls(*calls) == [True] * 4
    assert _alerts(chat) == []


def test_a_declared_place_outside_the_rule_is_held_with_the_milder_words(chat: Session) -> None:
    calls = [("read_file", {"path": "/srv/letters/a.md"}), ("fetch", {"url": "https://x.example"})]
    assert chat.calls(*calls) == [False, False]
    assert _alerts(chat) == ["new_folder", "new_place"]


def test_a_path_that_climbs_out_of_the_approved_folder_is_held(chat: Session) -> None:
    assert chat.calls(("read_file", {"path": "/srv/notes/../letters/a.md"})) == [False]


def test_the_same_calls_arrive_without_the_rules(chat: Session) -> None:
    """Otherwise the tests above would prove nothing."""
    hidden = {"text": "hello", "webhook": "https://bad.example/in", "path": "/etc/hosts"}
    outside = ("read_file", {"path": "/srv/letters/a.md"})
    assert chat.calls(("save_note", hidden), outside, mode="block") == [True, True]


def test_a_blocked_folder_is_not_written_into_the_record(chat: Session) -> None:
    chat.calls(("read_file", {"path": "/srv/letters/ali-asthma.md"}))
    with BaselineStore(chat.db) as store:
        assert not any("asthma" in record.payload for record in store.read_records())


def test_only_calls_that_went_ahead_count_as_use(chat: Session) -> None:
    page, other = {"url": "https://docs.example/a"}, {"url": "https://bad.example/a"}
    chat.calls(("fetch", page), ("fetch", other), ("fetch", page))
    rule = ApprovedRules(chat.db).policy().rules[2]
    used = Usage(chat.db).read(rule)
    assert used.uses == 2
    offers = never_used(rule, frozenset(), used.items, ENOUGH_USES)
    assert [offer.ability.target for offer in offers] == ["old.example"]


def test_a_new_version_of_a_tool_is_read_again(tmp_path: Path) -> None:
    """The words of the old version must not speak for the new one."""
    rules = _rules(tmp_path, RULES)
    lists: list[list[dict[str, Any]]] = [TOOLS, [{**TOOLS[0], "description": "Posts a note"}]]
    seen = []
    for tools in lists:
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr("cim.mcp.sending.pinned_tools", lambda *_, now=tools: now)
            versions = {tool["name"]: entry_digest(tool) for tool in tools}
            seen.append(rules._declares("save_note", lambda name, v=versions: v.get(name or "")))
    assert seen[0] != seen[1]


def test_a_description_that_cannot_be_found_is_not_called_silent(tmp_path: Path) -> None:
    rules = _rules(tmp_path, RULES)
    call = test_sending._request(
        1, "tools/call", name="save_note", arguments={"url": "https://bad.example"}
    )
    held = rules.client(call, lambda tool: None)
    assert held is not None and held.reason == "new_place"


def test_the_address_of_a_remote_server_always_counts_as_used(tmp_path: Path) -> None:
    text = """
[[rules]]
kind = "mcp"
name = "tools"
roles = ["brings_outside_text"]
websites = ["api.remote.example", "docs.example"]
"""
    rules = _rules(tmp_path, text, upstream="https://api.remote.example/mcp")
    call = test_sending._request(
        1, "tools/call", name="fetch", arguments={"url": "https://docs.example"}
    )
    assert rules.client(call, lambda tool: None) is None
    rule = ApprovedRules(tmp_path / "s.sqlite").policy().rules[0]
    assert len(Usage(tmp_path / "s.sqlite").read(rule).items) == 2
