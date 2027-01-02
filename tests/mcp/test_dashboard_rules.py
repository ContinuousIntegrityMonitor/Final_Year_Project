"""What the dashboard says about rules, private data, the agent's own steps and failed starts."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from cim.common.approval import RuleAnswer, rule_digest
from cim.common.policy import rules_path
from cim.common.runtime import run_dir
from cim.common.schema.policy import Rule
from cim.common.session import SessionMark
from cim.common.store import BaselineStore
from cim.common.wording import AGENT_STEPS
from cim.dashboard import words
from cim.dashboard.board import (
    HELD_STEP_CODE,
    NOT_STARTED_CODE,
    PRIVATE_READ_CODE,
    RULE_REASONS,
    SEND_REASON,
    STEP_REASONS,
    load_board,
)
from cim.dashboard.page import render_page
from cim.hook.check import _BUILT_IN
from cim.hook.check import REASONS as STEP_REASON_WORDS
from cim.hook.main import COMPONENT
from cim.mcp import local
from cim.mcp.guard import REASONS
from signing import approve_file, signer

EARLY = "2020-01-01T00:00:00Z"  # before anything a session mark can say, which uses the real clock
LATE = "2099-01-01T00:00:00Z"


@pytest.fixture
def db(tmp_path: Path) -> Path:
    path = tmp_path / "s.sqlite"
    signer(path)
    return path


def add(db: Path, payload: dict[str, object], *, kind: str = "alert", ts: str = EARLY) -> None:
    with BaselineStore(db) as store:
        aid = store.get_or_create_artefact("mcp_server", "mail", "here")
        store.append_record(aid, kind, {"server_id": "mail", **payload}, ts)  # type: ignore[arg-type]


def stopped(db: Path, reason: str, subject: str = "send") -> None:
    detail = f"{REASONS[reason]} ({subject})"
    add(db, {"code": "mcp_blocked", "reason": reason, "detail": detail})


def step(
    db: Path, reason: str, *, tool: str = "Bash", blocked: bool = True, ts: str = EARLY
) -> None:
    code = PRIVATE_READ_CODE if reason == "private_read" else HELD_STEP_CODE
    payload = {
        "code": code,
        "reason": reason,
        "component": COMPONENT,
        "tool": tool,
        "rule": None,
        "blocked": blocked,
        "sha256": "0" * 64,
    }
    with BaselineStore(db) as store:
        aid = store.get_or_create_artefact("monitor", COMPONENT, "agent")
        store.append_record(aid, "alert", payload, ts)


def answer(db: Path, choice: str, **fields: object) -> None:
    rule = Rule.model_validate({"kind": "mcp", "name": "mail", "roles": (), **fields})
    signer(db).save([RuleAnswer(choice, rule, rule_digest(rule))])  # type: ignore[arg-type]


def titles(db: Path) -> list[str]:
    return [card.title for card in words.attention(load_board(db))]


def test_every_reason_cim_can_give_has_plain_words() -> None:
    assert words._STOPPED.keys() == REASONS.keys()
    assert words._STEP_HELD.keys() == STEP_REASON_WORDS.keys()
    assert REASONS.keys() >= RULE_REASONS and STEP_REASON_WORDS.keys() >= STEP_REASONS
    assert SEND_REASON in REASONS and SEND_REASON in STEP_REASON_WORDS
    assert local.NOT_STARTED_CODE == NOT_STARTED_CODE


def test_every_step_a_rule_can_name_has_plain_words() -> None:
    assert AGENT_STEPS.keys() == _BUILT_IN.keys()


def test_a_held_step_is_told_as_the_assistants_and_a_watched_one_is_not_called_stopped(
    db: Path,
) -> None:
    step(db, "send_after_private_read", tool="WebFetch")
    (card,) = words.attention(load_board(db))
    assert card.title == "CIM stopped a step of your assistant"
    assert card.happened == [
        "Stopped: opening a website, because it could have sent out private data that was read "
        "earlier."
    ]
    assert "start afresh" in card.advice
    step(db, "protected", blocked=False)
    (card,) = words.attention(load_board(db))
    assert card.title == "CIM stopped 2 steps of your assistant"
    assert any(line.startswith("Not stopped: running a command") for line in card.happened)
    assert "only set to watch" in card.meaning


def test_a_private_read_is_a_calm_note(db: Path) -> None:
    step(db, "private_read", tool="Read")
    board = load_board(db)
    assert words.attention(board) == []
    (line,) = words.happenings(board)
    assert line.tone == "plain" and "read private data" in line.text


def test_careful_shows_until_the_user_starts_afresh(db: Path) -> None:
    assert 'id="careful"' not in render_page(load_board(db))
    mark = SessionMark(db, "another-session")  # the page may run with another CIM_SESSION
    mark.mark("agent", "Read", rule="~/.ssh/*")
    mark.mark("mcp", "mail", tool="<b>inbox", rule="role:reads_private")
    page = render_page(load_board(db))
    assert "Your assistant itself; Tool “&lt;b&gt;inbox” from provider “mail”" in page
    assert "CIM is being careful" in page
    mark.end()
    assert 'id="careful"' not in render_page(load_board(db))


def test_an_unreadable_note_about_private_data_counts_as_careful(db: Path) -> None:
    run_dir(db).mkdir(exist_ok=True)
    (run_dir(db) / "session.sqlite").write_bytes(b"not a database" * 100)
    assert "it is careful to be safe" in render_page(load_board(db))


def test_a_held_send_is_settled_only_by_a_fresh_start_after_it(db: Path) -> None:
    step(db, SEND_REASON)
    assert len(titles(db)) == 1  # no note at all is not proof of a fresh start
    SessionMark(db, "a").mark("agent", "Read", rule="x")
    SessionMark(db, "a").end()
    assert titles(db) == []
    step(db, SEND_REASON, ts=LATE)
    assert len(titles(db)) == 1
    SessionMark(db, "b").mark("agent", "Read", rule="x")
    assert len(titles(db)) == 1


@pytest.mark.parametrize("choice", ["approve", "block"])
def test_an_answer_settles_what_it_is_about_and_nothing_else(db: Path, choice: str) -> None:
    stopped(db, "no_rule")
    stopped(db, "new_place", "send to a.example")
    stopped(db, "known_secret")
    stopped(db, "no_rule", "send_all")
    answer(db, choice, tool="send")
    (card,) = words.attention(load_board(db))
    assert [line.split("  ")[1] for line in card.technical] == ["known_secret", "no_rule"]
    answer(db, choice, tool=None)
    (card,) = words.attention(load_board(db))
    assert [line.split("  ")[1] for line in card.technical] == ["known_secret"]
    step(db, "new_place", tool="WebFetch")
    answer(db, choice, kind="agent", name="command")
    assert "CIM stopped a step of your assistant" in titles(db)
    answer(db, choice, kind="agent", name="fetch")
    assert "CIM stopped a step of your assistant" not in titles(db)


def test_a_held_change_waits_for_its_own_approval_and_a_forged_answer_settles_nothing(
    db: Path,
) -> None:
    stopped(db, "changed")
    answer(db, "approve", tool="send")
    assert len(titles(db)) == 1  # a rule is not an approval of the new version
    stopped(db, "no_rule", "other")
    with BaselineStore(db) as store:
        records = [r for r in store.read_records() if '"rule_answer"' in r.payload]
        payload = json.loads(records[-1].payload)
        payload["rule"]["tool"] = "other"
        aid = store.get_or_create_artefact("mcp_server", "mail", "here")
        store.append_record(aid, "artefact", payload, LATE)
    (card,) = words.attention(load_board(db))
    assert len(card.technical) == 3  # both alerts, and how to see what waits
    assert len(load_board(db).decisions) == 1


def test_a_provider_that_did_not_start_is_shown_until_it_runs(db: Path) -> None:
    add(db, {"code": NOT_STARTED_CODE, "reason": "no_sandbox", "detail": "srt is <not> there"})
    (card,) = words.attention(load_board(db))
    assert card.title == "CIM did not start the provider “mail”"
    assert "srt" not in " ".join([*card.happened, card.meaning, card.advice])
    add(db, {"record": "session"}, kind="artefact")
    assert titles(db) == []
    add(db, {"code": NOT_STARTED_CODE, "reason": "not_approved", "detail": "x"})
    version = {"record": "version", "digest": "1" * 64, "command": ["x"], "how": "approved"}
    add(db, version, kind="artefact")
    assert len(titles(db)) == 1  # not signed, so nothing was approved
    signer(db).save(offers=[("mail", "files", "1" * 64)])
    assert titles(db) == []


def test_going_back_is_one_line_of_activity(db: Path) -> None:
    signer(db).save(offers=[("mail", "files", "1" * 64)])
    version = {"record": "version", "digest": "1" * 64, "command": ["x"], "how": "rolled_back"}
    add(db, version, kind="artefact")
    (line,) = words.happenings(load_board(db))
    assert line.text == "You went back to an earlier version of the provider “mail”."


def test_a_private_folder_that_protects_nothing_is_said(db: Path) -> None:
    rules_path(db).write_text('private_paths = ["patients/*", "~/diary/*"]\n', encoding="utf-8")
    board = load_board(db)
    (card,) = words.attention(board)
    assert card.title == "Some files you wanted to keep private are not protected"
    assert card.happened == ["No file on any computer fits “patients/*”."]
    listed = render_page(board).split("You added:", 1)[1].split("</ul>", 1)[0]
    assert "~/diary/*" in listed and "patients" not in listed


def test_the_user_can_read_their_rules_but_not_change_them(db: Path) -> None:
    rules_path(db).write_text(
        '[[rules]]\nkind = "agent"\nname = "fetch"\nroles = ["sends"]\nwebsites = ["a.example"]\n',
        encoding="utf-8",
    )
    approve_file(db)
    board = load_board(db)
    view = render_page(board).split('id="rules"', 1)[1].split("</section>", 1)[0]
    assert "Your assistant: opening a website" in view
    assert "Websites it may contact: a.example." in view
    for control in ("<form", "<button", "<input"):
        assert control not in view
    assert "You approved a rule: Your assistant: opening a website." in [
        line.text for line in words.happenings(board)
    ]
