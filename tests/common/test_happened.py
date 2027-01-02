"""The "What happened?" report: it says what CIM saw, and never more than that (ADR-019)."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from cim.cli import app
from cim.common import happened, session
from cim.common.happened import LIMITS, as_text, reports
from cim.common.policy import rules_path
from cim.common.session import SessionMark
from cim.common.store import BaselineStore
from cim.dashboard.board import load_board
from cim.dashboard.page import render_page
from signing import approve_file, signer

RULES = """
[[rules]]
kind = "mcp"
name = "mail"
tool = "send"
roles = ["sends"]
websites = ["hospital.example"]
fixed_places = true

[[rules]]
kind = "mcp"
name = "mail"
tool = "inbox"
roles = ["brings_outside_text"]
"""


class Chat:
    def __init__(self, folder: Path, patch: pytest.MonkeyPatch) -> None:
        self.db = folder / "s.sqlite"
        rules_path(self.db).write_text(RULES, encoding="utf-8")
        approve_file(self.db)
        self.minute = 0
        patch.setattr(session, "utc_now", self.now)

    def now(self) -> str:
        return f"2027-01-02T10:{self.minute:02}:00Z"

    def step(self, code: str, **more: Any) -> None:
        self.minute += 1
        payload = {"code": code, "reason": "x", "component": "agent-hook", **more}
        with BaselineStore(self.db) as store:
            aid = store.get_or_create_artefact("monitor", "agent-hook", "agent")
            store.append_record(aid, "alert", payload, self.now())

    def call(self, tool: str) -> None:
        self.minute += 1
        with BaselineStore(self.db) as store:
            aid = store.get_or_create_artefact("mcp_tool", tool, "mail")
            payload = {"server_id": "mail", "tool_id": tool, "outcome": "ok"}
            store.append_record(aid, "behaviour", payload, self.now())

    def read(self, rule: str = ".env") -> None:
        self.minute += 1
        SessionMark(self.db).mark("agent", "Read", rule=rule)

    def afresh(self) -> None:
        self.minute += 1
        SessionMark(self.db).end()


@pytest.fixture
def chat(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Chat:
    return Chat(tmp_path, monkeypatch)


def kinds(chat: Chat) -> list[str]:
    return [line.kind for line in reports(chat.db)[0].lines]


def test_an_attack_that_was_stopped(chat: Chat) -> None:
    chat.call("inbox")
    chat.read()
    chat.step("agent_step_held", blocked=True, step_kind="command", reason="asked")
    (report,) = reports(chat.db)
    assert report.verdict == "nothing_left" and report.change_now == ()
    assert kinds(chat) == ["outside", "private", "stopped"]
    assert "You don't have to change any key" in report.advice[0]
    text = as_text(report)
    assert "CIM saw nothing leave" in text and LIMITS in text
    assert "nothing was stolen" not in text


def test_something_that_may_have_left(chat: Chat) -> None:
    chat.call("send")  # before the private read: nothing of it can be in there
    chat.read()
    chat.read("~/.ssh/*")
    chat.call("send")
    chat.step("agent_step_passed", how="once", step_kind="fetch", place="a.test")
    (report,) = reports(chat.db)
    assert report.verdict == "may_have_left"
    assert report.change_now == ("the passwords and keys in your .env files", "your SSH keys")
    passed = [line.text for line in report.lines if line.kind == "passed"]
    assert passed == [
        "Tool “send” from provider “mail” was used, approved for hospital.example.",
        "Your assistant: opening a website (a.test), because you said yes to it.",
    ]
    done = CliRunner().invoke(app, ["report", "--db", str(chat.db)])
    assert done.exit_code == 1 and "switch the old ones off" in done.output


def test_a_tool_nobody_described_may_have_sent_it(chat: Chat) -> None:
    chat.read()
    chat.call("unknown")
    assert reports(chat.db)[0].verdict == "may_have_left"


def test_watching_stops_nothing(chat: Chat) -> None:
    chat.read()
    chat.step("agent_step_held", blocked=False, reason="send_after_private_read")
    assert reports(chat.db)[0].verdict == "may_have_left"


def test_each_chat_has_its_own_report(chat: Chat) -> None:
    chat.read()
    chat.call("send")
    chat.afresh()
    chat.call("send")
    new, old = reports(chat.db)
    assert (new.verdict, old.verdict) == ("nothing_private", "may_have_left")
    assert old.ended == new.started and len(new.lines) == 0
    done = CliRunner().invoke(app, ["report", "--db", str(chat.db)])
    assert done.exit_code == 0 and "no private data" in done.output
    done = CliRunner().invoke(app, ["report", "--all", "--db", str(chat.db)])
    assert "may have left" in done.output


def test_a_changed_history_is_not_believed(chat: Chat) -> None:
    chat.read()
    chat.step("agent_step_passed", how="approved", step_kind="command")
    with sqlite3.connect(chat.db) as db:
        db.execute("DROP TRIGGER IF EXISTS record_no_update")
        for (name,) in db.execute("SELECT name FROM sqlite_master WHERE type='trigger'").fetchall():
            db.execute(f"DROP TRIGGER {name}")
        db.execute("UPDATE record SET payload = replace(payload, 'passed', 'passes')")
    (report,) = reports(chat.db)
    assert report.verdict == "not_known" and report.change_now
    assert "don't rely on this report" in report.advice[0]


def test_answers_and_repeats(chat: Chat) -> None:
    signer(chat.db).save(steps=[("0" * 64, True), ("0" * 64, True), ("1" * 64, False)])
    (report,) = reports(chat.db)
    assert [(line.kind, line.times) for line in report.lines] == [("answer", 2), ("answer", 1)]


def test_the_dashboard_has_a_section_for_it(chat: Chat) -> None:
    empty = render_page(load_board(chat.db))
    assert 'id="happened"' in empty and "has not recorded anything for this report" in empty
    chat.read("<script>")
    chat.step("agent_step_passed", how="approved", step_kind="command", place="<b>")
    page = render_page(load_board(chat.db))
    assert "it may have left afterwards" in page and "What may have left" in page
    assert "<script>)" not in page and "(<b>)" not in page
    assert "Step of the assistant" in page or load_board(chat.db).links
    chat.afresh()
    assert "An earlier chat, from" in render_page(load_board(chat.db)) or (
        "it may have left afterwards" in render_page(load_board(chat.db))
    )


def test_every_word_for_a_key_is_reached() -> None:
    from cim.common.policy import PRIVATE_PATHS

    for pattern in PRIVATE_PATHS:
        assert any(place in pattern for place, _ in happened._KEY_PLACES), pattern
