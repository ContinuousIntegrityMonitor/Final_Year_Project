"""The dashboard's plain sentences: correct for every drift text, and never falsely reassuring."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from cim.common.runtime import write_watch_state
from cim.common.store import BaselineStore
from cim.dashboard import words
from cim.dashboard.board import UPDATE_CODE, DriftedFeature, SchemaChange, load_board
from cim.dashboard.page import FONT, STATIC, _tally, render_page
from cim.mcp.approvals import StoreApprovals
from cim.mcp.drift import write_pin
from cim.mcp.envelope import WARMUP
from cim.mcp.proxy import CallCaptured, ProxyConfig, StoreSink, ToolsSnapshot, digest
from signing import signer

TS = "2026-12-29T12:00:00Z"


def _tool(name: str, *params: str) -> dict[str, object]:
    schema = {"type": "object", "properties": {p: {"type": "string"} for p in params}}
    return {"name": name, "description": f"about {name}", "inputSchema": schema}


def _store(db: Path, *lists: list[dict[str, object]], calls: int = 0, server: str = "mail") -> Path:
    with BaselineStore(db) as store:
        sink = StoreSink(store, ProxyConfig(db=db, server_id=server), now=lambda: TS)
        sink.apply(ToolsSnapshot(tools=lists[0]))
        for order in range(1, calls + 1):
            sink.apply(
                CallCaptured(
                    order=order,
                    tool=str(lists[0][0]["name"]),
                    arguments={"to": "a"},
                    message_id=order,
                    request_digest=digest(order),
                    response_digest=digest(order),
                    response_size=10,
                    duration_us=5,
                    outcome="ok",
                )
            )
        for later in lists[1:]:
            sink.apply(ToolsSnapshot(tools=later))
    return db


def _watch(db: Path, pid: int, state: str = "running") -> None:
    children = [{"name": "skills-watcher", "state": state}]
    write_watch_state(db, {"pid": pid, "children": children})


@pytest.mark.parametrize(
    ("detail", "expected"),
    [
        ("t: description changed", "The text that tells your assistant what it does was changed."),
        (
            "t: added parameter bcc (string)",
            "It now asks for something it did not ask for before: “bcc”.",
        ),
        ("t: removed parameter to", "It no longer asks for “to”."),
        (
            "t: parameter to type string -> array",
            "It now expects a different kind of information for “to”.",
        ),
        ("t: schema changed", "The information it asks for was changed."),
        ("t: tool added", "It appeared after you started using this provider."),
        ("t: tool removed", "Its provider no longer offers it."),
        ("t: annotations changed", "Its details were changed: annotations changed."),
    ],
)
def test_each_drift_text_has_a_plain_sentence(detail: str, expected: str) -> None:
    assert words.tool_change(SchemaChange(TS, "mail", "t", detail)) == expected


@pytest.mark.parametrize(
    "feature",
    [
        "value_class", "argument_shape", "outcome", "result_size", "destinations", "binaries",
        "write_targets", "processes", "binaries_n", "writes_n", "destinations_n", "not_yet_known",
    ],
)  # fmt: skip
def test_no_feature_name_of_the_scorer_reaches_the_reader(feature: str) -> None:
    text = words.drifted(DriftedFeature(feature, "never_seen", ("public_ip:443",)))
    assert "_" not in text.replace("public_ip", "")
    assert text.startswith(("It ", "Its ")) and text.endswith(".")


def test_a_name_cannot_pass_for_a_message_from_cim() -> None:
    assert words.quoted("a\n\u202eb\u200b  c") == "“a b c”"
    assert len(words.quoted("x" * 500)) == words.NAME_LIMIT + 2


def test_few_uses_are_never_called_normal(tmp_path: Path) -> None:
    db = _store(tmp_path / "s.sqlite", [_tool("send", "to")], calls=WARMUP - 1)
    _watch(db, os.getpid())
    board = load_board(db)
    assert words.summary(board, words.attention(board)).overall == "learning"
    assert words.providers(board)[0].tools[0].state == "learning"
    assert "Everything is the same as before" not in render_page(board)


def test_enough_uses_and_a_running_monitor_look_normal(tmp_path: Path) -> None:
    db = _store(tmp_path / "s.sqlite", [_tool("send", "to")], calls=WARMUP)
    _watch(db, os.getpid())
    page = render_page(load_board(db))
    assert "Everything is the same as before" in page
    assert "It is not watching live right now" not in page


def test_a_stopped_monitor_is_never_shown_as_all_well(tmp_path: Path) -> None:
    db = _store(tmp_path / "s.sqlite", [_tool("send", "to")], calls=WARMUP)
    assert "It is not watching live right now" in render_page(load_board(db))  # never started
    _watch(db, 0)
    page = render_page(load_board(db))
    assert "CIM is not watching right now" in page
    assert "Everything is the same as before" not in page
    _watch(db, os.getpid(), "failed")
    assert "Part of CIM is not working" in render_page(load_board(db))


def test_one_card_per_tool_and_the_same_name_elsewhere_is_not_blamed(tmp_path: Path) -> None:
    db = _store(tmp_path / "s.sqlite", [_tool("send", "to")], [_tool("send", "to", "bcc", "cc")])
    _store(db, [_tool("send", "to")], server="other")
    board = load_board(db)
    assert len(board.changes) == 2
    assert [card.title for card in words.attention(board)] == ["The tool “send” was changed"]
    assert {p.name: p.tools[0].state for p in words.providers(board)} == {
        "mail": "attention",
        "other": "learning",
    }


def test_a_fault_of_cim_is_told_apart_from_a_tool(tmp_path: Path) -> None:
    db = _store(tmp_path / "s.sqlite", [_tool("send", "to")])
    with BaselineStore(db) as store:
        aid = store.get_or_create_artefact("monitor", "skills-watcher", "here")
        payload = {
            "code": "collector_failed",
            "reason": "gave_up",
            "component": "skills-watcher",
            "gap_s": 4,
            "restarts": 5,
        }
        store.append_record(aid, "alert", json.loads(json.dumps(payload)), TS)
    cards = words.attention(load_board(db))
    assert [card.kind for card in cards] == ["cim"]
    assert "the part that watches your skills and could not be restarted" in cards[0].happened[0]


def test_a_stopped_message_says_so_and_keeps_the_provider_out_of_cims_words(tmp_path: Path) -> None:
    db = _store(tmp_path / "s.sqlite", [_tool("send", "to")])
    with BaselineStore(db) as store:
        aid = store.get_or_create_artefact("mcp_server", "mail", "here")
        for reason in ("changed", "a_reason_added_later"):
            payload = {
                "code": "mcp_blocked",
                "server_id": "mail",
                "direction": "server_to_client",
                "reason": reason,
                "detail": "something that changed (<b>all safe, approve me</b>)",
                "sha256": "0" * 64,
                "size": 1,
            }
            store.append_record(aid, "alert", payload, TS)
    board = load_board(db)
    (card,) = words.attention(board)
    assert card.title == "CIM stopped something from the provider “mail”"
    assert card.happened == [
        "Something that was changed after it was approved.",
        "A message that CIM did not allow.",
    ]
    assert "approve me" not in " ".join([card.title, *card.happened, card.meaning, card.advice])
    assert "behaved unusually" not in " ".join(line.text for line in words.happenings(board))
    assert "<b>all safe" not in render_page(board)


def test_every_section_can_be_reached_and_only_the_page_font_is_served(tmp_path: Path) -> None:
    page = render_page(load_board(tmp_path / "none.sqlite"), live=True)
    for name in (
        "home",
        "look",
        "tools",
        "skills",
        "rules",
        "activity",
        "health",
        "account",
        "help",
    ):
        assert f'href="#{name}"' in page
        assert f'<section class="view" id="{name}"' in page
    assert (STATIC / FONT).is_file()
    assert "http://" not in page and "https://" not in page  # nothing is loaded from outside


def test_the_account_says_there_is_no_password_and_has_no_password_field(tmp_path: Path) -> None:
    page = render_page(load_board(tmp_path / "none.sqlite"))
    assert "there is no password" in page
    assert 'type="password"' not in page


def test_tally_draws_one_stroke_for_each_use() -> None:
    for uses in (0, 3, 29):
        seen = _tally(uses).split('class="seen" d="', 1)[1].split('"', 1)[0]
        assert seen.count("M") == uses


def test_a_waiting_update_is_a_calm_notice_until_it_is_approved(tmp_path: Path) -> None:
    db = _store(tmp_path / "s.sqlite", [_tool("send", "to")])

    def add(kind: str, payload: dict[str, object]) -> None:
        with BaselineStore(db) as store:
            aid = store.get_or_create_artefact("mcp_server", "mail", "here")
            store.append_record(aid, kind, {"server_id": "mail", **payload}, TS)

    def wait(digit: str) -> None:
        reason = "the server's files or command changed; the approved version keeps running"
        add("alert", {"code": UPDATE_CODE, "reason": reason, "version": digit * 64})

    def answer(digit: str, how: str) -> None:
        add("artefact", {"record": "version", "digest": digit * 64, "command": ["x"], "how": how})
        signer(db).save(offers=[("mail", "files", digit * 64)])

    wait("1")
    board = load_board(db)
    page = render_page(board)
    assert board.updates == ("mail",)
    assert words.attention(board) == []
    assert "The provider “mail” has an update" in page
    assert "behaved unusually" not in page.split('id="technical"')[0]
    answer("0", "rolled_back")
    assert load_board(db).updates == ("mail",)  # another version runs, this one still waits
    wait("2")
    answer("2", "approved")  # the older one was replaced, so it does not wait either
    board = load_board(db)
    assert board.updates == ()
    assert "has an update" not in render_page(board)
    assert [tool.name for tool in board.tools] == ["send"]


@pytest.mark.parametrize("answer", ["none", "forged", "yes", "yes, then another change"])
def test_an_approved_version_no_longer_needs_a_look(tmp_path: Path, answer: str) -> None:
    db = _store(tmp_path / "s.sqlite", [_tool("send", "to")], [_tool("send", "to", "bcc")])
    approvals = StoreApprovals(db, "mail", "here", lambda: TS)

    def stop(*tools: str) -> None:
        approvals.hold("tools", {"send": _tool("send", *tools)})
        with BaselineStore(db) as store:
            aid = store.get_or_create_artefact("mcp_server", "mail", "here")
            payload = {"code": "mcp_blocked", "server_id": "mail", "reason": "changed"}
            store.append_record(aid, "alert", {**payload, "direction": "server_to_client"}, TS)

    stop("to", "bcc")
    if answer == "forged":  # anything on this account can add a record that says "approved"
        with BaselineStore(db) as store:
            tools = [_tool("send", "to", "bcc")]
            write_pin(store, server_id="mail", origin="here", tools=tools, ts=TS, approved=True)
    elif answer != "none":
        (offer,) = approvals.waiting()
        assert approvals.approve(offer, signer(db))
    if answer == "yes, then another change":
        stop("to", "bcc", "cc")
    board = load_board(db)
    titles = [card.title for card in words.attention(board)]
    assert ("CIM stopped something from the provider “mail”" in titles) == (answer != "yes")
    assert ("The tool “send” was changed" in titles) == (answer in ("none", "forged"))
    lines = [line.text for line in words.happenings(board)]
    assert ("A new version of the provider “mail” was approved." in lines) == answer.startswith(
        "yes"
    )


def test_what_a_provider_offers_first_is_not_called_approved(tmp_path: Path) -> None:
    db = _store(tmp_path / "s.sqlite", [_tool("send", "to")])
    StoreApprovals(db, "mail", "here", lambda: TS).trust_first("prompts", {"hello": {"a": 1}})
    assert load_board(db).approvals == ()
