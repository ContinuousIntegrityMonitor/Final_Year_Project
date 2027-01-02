"""Why the dashboard calls a tool or skill unusual or the same as before (`reasons.py`)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from cim.common.schema.skills import Egress, SkillBehaviourPayload
from cim.common.store import BaselineStore
from cim.dashboard import reasons, words
from cim.dashboard.board import Board, load_board
from cim.dashboard.evidence import Collector, Evidence, Key
from cim.dashboard.page import render_page
from cim.mcp.envelope import WARMUP
from cim.mcp.proxy import CallCaptured, ProxyConfig, StoreSink, ToolsSnapshot, digest
from cim.skills.alert import record_score_failure, score_run
from cim.skills.inventory import append_event, take_inventory, write_baselines

TS = "2027-01-02T12:00:00Z"
SKILL: Key = ("skill", "", "word-count")
TOOL: Key = ("tool", "mail", "send")
BASH, CURL = "/usr/bin/bash", "/usr/bin/curl"


class Skill:
    """A store with one installed skill, and runs of it scored as `cim skills exec` scores them."""

    def __init__(self, tmp_path: Path) -> None:
        self.db = tmp_path / "s.sqlite"
        folder = tmp_path / "skills" / "word-count"
        folder.mkdir(parents=True)
        text = "---\nname: word-count\ndescription: Counts words\n---\nCount.\n"
        (folder / "SKILL.md").write_text(text, encoding="utf-8")
        with BaselineStore(self.db) as store:
            write_baselines(store, take_inventory([folder.parent]), ts=TS)
            self.artefact = store.read_artefacts()[0].id

    def run(self, *programs: str, to: tuple[str, ...] = (), times: int = 1, n: int = 2) -> None:
        with BaselineStore(self.db) as store:
            for _ in range(times):
                payload = SkillBehaviourPayload(
                    skill_id="word-count",
                    invocation_id="i",
                    cgroup_id="c",
                    binaries_executed=list(programs),
                    file_write_targets=["/tmp"],
                    egress=[Egress.model_validate({"dest_class": k, "port": 443}) for k in to],
                    process_count=n,
                    duration_us=5,
                )
                append_event(store, self.artefact, "behaviour", payload, TS)
                score_run(
                    store,
                    artefact_id=self.artefact,
                    skill_id="word-count",
                    record_id=store.read_records()[-1].id,
                    ts=TS,
                )

    def board(self) -> Board:
        return load_board(self.db)


def _mail(db: Path, *calls: tuple[object, str]) -> Board:
    schema = {"type": "object", "properties": {"to": {"type": "string"}}}
    with BaselineStore(db) as store:
        sink = StoreSink(store, ProxyConfig(db=db, server_id="mail"), now=lambda: TS)
        sink.apply(
            ToolsSnapshot(tools=[{"name": "send", "description": "Sends", "inputSchema": schema}])
        )
        for order, (arguments, outcome) in enumerate(calls, start=1):
            sink.apply(
                CallCaptured(
                    order=order,
                    tool="send",
                    arguments=arguments,
                    message_id=order,
                    request_digest=digest(order),
                    response_digest=digest(order),
                    response_size=100,
                    duration_us=5,
                    outcome=outcome,
                )
            )
    return load_board(db)


def _unusual(evidence: Evidence) -> set[str]:
    return {row.name for row in reasons.rows(evidence) if row.unusual}


def test_a_skill_that_always_sends_is_not_called_normal_in_silence(tmp_path: Path) -> None:
    """Known miss K2: no alert, because it never differs from its own past. The page says so."""
    skill = Skill(tmp_path)
    skill.run(BASH, CURL, to=("public_ip",), times=WARMUP + 1)
    board = skill.board()
    page = render_page(board)
    assert words.attention(board) == [] or all(c.kind == "cim" for c in words.attention(board))
    assert words.skills(board)[0].state == "normal"
    assert "It contacted the internet in 31 of 31 uses. Does it need that for its job?" in page
    assert "1 skill contacts the internet: “word-count”" in page
    assert "Nothing was new in this use" in page
    for claim in ("Looks normal", "behaves as usual", "Everything looks normal"):
        assert claim not in page


def test_an_alert_shows_what_is_usual_and_which_measures_decided(tmp_path: Path) -> None:
    skill = Skill(tmp_path)
    skill.run(BASH, times=WARMUP)
    skill.run(BASH, "/tmp/x/curl", to=("public_ip",), n=9)
    skill.run(BASH)  # a calm use afterwards does not hide the one that raised the alert
    board = skill.board()
    evidence = board.evidence[SKILL]
    assert evidence.alerted
    assert evidence.left_out == 1
    assert _unusual(evidence) == {
        "Which programs it started",
        "Which addresses it contacted",
        "How many programs it started",
    }
    programs = reasons.rows(evidence)[0]
    assert (programs.usual, programs.score) == (BASH, "10.0")
    assert "/tmp/x/curl" in programs.seen  # with its place: a program can carry any name
    assert reasons.facts(SKILL, evidence) == [
        "CIM did not see it contact the internet.",
        "It started “bash” in 31 of 31 uses.",
        "It saved files in “/tmp” in 31 of 31 uses.",
    ]
    (card,) = [card for card in words.attention(board) if card.kind == "skill"]
    assert any("binaries: score 10.0, limit 4.0" in line for line in card.technical)
    look = render_page(board).split('id="look"')[1].split('id="tools"')[0]
    assert "What is usual for it" in look


def test_a_score_worked_out_again_is_the_score_that_was_recorded(tmp_path: Path) -> None:
    skill = Skill(tmp_path)
    for number in range(WARMUP):
        skill.run(BASH, n=2 + number % 3)
    skill.run(BASH, CURL, n=12)
    board = skill.board()
    recorded = board.evidence[SKILL]
    again = Collector()
    with BaselineStore(skill.db) as store:
        for record in store.read_records():
            payload = json.loads(record.payload)
            if record.kind == "behaviour":
                again.use(record.id, record.ts, payload)
            elif record.kind == "alert":
                again.alert(payload, {})  # without the stored scores
    assert recorded.alerted
    assert again.evidence()[SKILL].measures == recorded.measures


@pytest.mark.parametrize(
    ("uses", "said"),
    [
        (12, "had 11 earlier uses to compare with"),
        (WARMUP, "It judges every use from the next on"),
        (WARMUP + 1, "Nothing was new in this use"),
    ],
)
def test_cim_says_whether_it_judged_the_use_at_all(tmp_path: Path, uses: int, said: str) -> None:
    skill = Skill(tmp_path)
    skill.run(BASH, times=uses)
    evidence = skill.board().evidence[SKILL]
    assert said in reasons.verdict(evidence)
    judged = {row.result for row in reasons.rows(evidence)}
    assert (judged == {"Not judged yet"}) == (uses <= WARMUP)


def test_a_use_that_could_not_be_checked_is_not_shown_as_judged(tmp_path: Path) -> None:
    skill = Skill(tmp_path)
    skill.run(BASH, times=WARMUP + 1)
    with BaselineStore(skill.db) as store:
        store_run = SkillBehaviourPayload(
            skill_id="word-count",
            invocation_id="i",
            cgroup_id="c",
            binaries_executed=[CURL],
            file_write_targets=[],
            egress=[],
            process_count=1,
            duration_us=5,
        )
        append_event(store, skill.artefact, "behaviour", store_run, TS)
        record_score_failure(
            store,
            artefact_id=skill.artefact,
            skill_id="word-count",
            record_id=store.read_records()[-1].id,
            error=ValueError("x"),
            ts=TS,
        )
    evidence = skill.board().evidence[SKILL]
    assert evidence.judged is not None
    assert evidence.judged.categorical["binaries"] == {BASH}
    assert "1 use could not be checked." in reasons.notes(SKILL, evidence)


def test_a_tool_names_its_measures_and_what_cim_cannot_see(tmp_path: Path) -> None:
    calm = [({"to": "Ana"}, "ok")] * (WARMUP + 1)
    board = _mail(tmp_path / "s.sqlite", *calm, ({"to": "10.1.1.1"}, "ok"))
    evidence = board.evidence[TOOL]
    assert _unusual(evidence) == {"What that information looked like"}
    assert reasons.facts(TOOL, evidence) == [
        "It was given plain text in 31 of 31 uses.",
        "It worked in 31 of 31 uses.",
    ]
    assert reasons.TOOL_LIMIT in reasons.notes(TOOL, evidence)


def test_a_tool_that_only_failed_once_keeps_that_use_as_usual(tmp_path: Path) -> None:
    """Finding 2: the scorer lets such a use join the window, so the page counts it too."""
    calm = [({"to": "Ana"}, "ok")] * (WARMUP + 1)
    evidence = _mail(tmp_path / "s.sqlite", *calm, ({"to": "Ana"}, "error")).evidence[TOOL]
    assert evidence.alerted
    assert evidence.left_out == 0
    assert "It ended with an error in 1 of 32 uses." in reasons.facts(TOOL, evidence)


def test_names_in_the_reasons_are_cleaned_and_escaped(tmp_path: Path) -> None:
    skill = Skill(tmp_path)
    skill.run("/x/<b>safe</b>\u202e", times=3)
    page = render_page(skill.board())
    assert "<b>safe" not in page
    assert "\u202e" not in page


def test_an_unused_tool_still_says_what_was_compared(tmp_path: Path) -> None:
    page = render_page(_mail(tmp_path / "s.sqlite"))
    assert "Its description and the information it asks for are the same" in page
    assert "CIM has no use that it can compare yet." in page
