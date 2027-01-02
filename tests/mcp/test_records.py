"""How many records an answer holds, and the limit on them (T-29, ADR-019)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from cim.common.approval import is_narrower, read_approvals, rule_digest
from cim.common.held import HeldList
from cim.common.known import KnownSecrets
from cim.common.policy import rules_path
from cim.common.schema.policy import Rule
from cim.common.session import SessionMark
from cim.mcp.guard import Guard
from cim.mcp.records import count_records, in_text, in_value
from cim.mcp.sending import SendRules
from signing import approve_file, signer

PATIENT = {"name": "Ali Raza", "bed": 4, "allergies": ["nuts", "milk"]}
RULES = """
[[rules]]
kind = "mcp"
name = "clinic"
tool = "get_record"
roles = ["reads_private"]
most_records = 5
most_records_in_chat = 12
"""


@pytest.mark.parametrize(
    ("text", "number"),
    [
        ("", 0),
        ("Ali Raza, bed 4, has asthma. He sleeps well, eats little, and reads.", 1),
        ("Name: Ali Raza\nBed: 4\nIllness: asthma", 1),
        (json.dumps(PATIENT), 2),  # two allergies: the biggest list counts
        (json.dumps([PATIENT] * 7), 14),
        (json.dumps([{"name": "x"}] * 7), 7),
        (json.dumps({"patients": [{"name": "x"}] * 7, "next": None}), 7),
        (json.dumps({f"P-{n}": {"name": "x"} for n in range(7)}), 7),
        ("\n".join([json.dumps({"name": "x"})] * 7), 7),
        ("name,bed,illness\n" + "Ali,4,asthma\n" * 7, 7),
        ("name\tbed\n" + "Ali\t4\n" * 7, 7),
        ("| name | bed |\n|---|---|\n" + "| Ali | 4 |\n" * 7, 7),
        ("Name: Ali\nBed: 4\n\n" * 7, 7),
        ("- Ali, asthma\n" * 7, 7),
        ("1. Ali\n2. Sara\n3. Omar", 3),
    ],
)
def test_counting_in_a_text(text: str, number: int) -> None:
    assert in_text(text) == number


def test_counting_in_a_whole_answer() -> None:
    rows = [{"name": "x"}] * 7
    text = {"type": "text", "text": json.dumps({"rows": rows})}
    assert count_records({"content": [text], "structuredContent": {"rows": rows}}) == 7
    assert count_records({"content": [text, text]}) == 14
    assert count_records({"contents": [{"uri": "x", "text": "a\n"}]}) == 1
    assert count_records({"content": []}) == 0
    assert in_value({"wards": [{"patients": rows}, {"patients": rows}]}) == 14


def test_a_very_deep_or_strange_answer_does_not_fail() -> None:
    assert count_records({"content": "x", "structuredContent": 5}) == 1
    assert in_text("[" * 100_000) == 1


class Clinic:
    """An agent, CIM and a server that hands over as many patients as it is told."""

    def __init__(self, folder: Path) -> None:
        self.db = folder / "s.sqlite"
        rules_path(self.db).write_text(RULES, encoding="utf-8")
        approve_file(self.db)
        self.number = 0
        self.restart()

    def restart(self) -> None:
        rules = SendRules(self.db, "clinic", known=KnownSecrets([]))
        self.guard = Guard(_Memory(), rules)  # type: ignore[arg-type]
        self.send({"method": "tools/list"}, {"tools": [{"name": "get_record"}]})

    def send(self, asked: dict[str, Any], result: dict[str, Any]) -> dict[str, Any]:
        self.number += 1
        ids = {"jsonrpc": "2.0", "id": self.number}
        assert self.guard.client(json.dumps({**ids, **asked}).encode()).forward is not None
        verdict = self.guard.server(json.dumps({**ids, "result": result}).encode())
        assert verdict.forward is not None
        return dict(json.loads(verdict.forward))

    def patients(self, number: int, ward: str = "a") -> str | None:
        """None when the answer came, or else what the agent was told."""
        text = json.dumps([{"name": f"patient {n}"} for n in range(number)])
        params = {"name": "get_record", "arguments": {"ward": ward}}
        answer = self.send(
            {"method": "tools/call", "params": params},
            {"content": [{"type": "text", "text": text}]},
        )
        if "error" in answer:
            assert "patient 0" not in json.dumps(answer)
            return str(answer["error"]["message"])
        return None


class _Memory:
    def __init__(self) -> None:
        self.parts: dict[str, dict[str, str]] = {}

    def load(self, part: str) -> dict[str, str] | None:
        return self.parts.get(part)

    def trust_first(self, part: str, entries: dict[str, Any]) -> None:
        from cim.mcp.inventory import entry_digest

        self.parts[part] = {name: entry_digest(entry) for name, entry in entries.items()}

    def hold(self, part: str, entries: dict[str, Any]) -> None:
        raise AssertionError(part)


@pytest.fixture
def clinic(tmp_path: Path) -> Clinic:
    return Clinic(tmp_path)


def test_five_patients_pass_and_five_hundred_do_not(clinic: Clinic) -> None:
    assert clinic.patients(5) is None
    told = clinic.patients(500)
    assert told is not None and "more private records" in told and "number 1" in told
    (step,) = HeldList(clinic.db).waiting()
    assert "500 records" in step.text and "ward: a" in step.text and "patient 0" not in step.text


def test_small_answers_add_up(clinic: Clinic) -> None:
    assert clinic.patients(5) is None and clinic.patients(5) is None
    clinic.restart()  # a new process does not start counting again
    assert clinic.patients(5) is not None
    assert clinic.patients(2) is None
    SessionMark(clinic.db).end()
    HeldList(clinic.db).start_afresh()
    assert clinic.patients(5) is None


def test_the_user_can_allow_one_big_answer(clinic: Clinic) -> None:
    assert clinic.patients(500) is not None
    waits = HeldList(clinic.db)
    signer(clinic.db).save(steps=[(step.fingerprint, True) for step in waits.waiting()])
    waits.answered(waits.waiting(), "approve")
    assert clinic.patients(500, ward="b") is not None
    assert clinic.patients(500) is None
    assert clinic.patients(500) is not None


def test_a_rule_without_numbers_keeps_its_digest_and_has_a_limit() -> None:
    old = Rule(kind="mcp", name="clinic", roles=("reads_private",))
    assert "most_records" not in old.model_dump() and "most_records" not in old.model_dump_json()
    assert old.records_at_once == 100 and old.records_in_chat == 500
    more = old.model_copy(update={"most_records": 1000})
    less = old.model_copy(update={"most_records": 10})
    assert more.records_in_chat == 1000
    assert rule_digest(more) != rule_digest(old)
    assert is_narrower(less, old) and not is_narrower(more, old)


def test_rules_signed_with_numbers_are_read_back(clinic: Clinic) -> None:
    state = read_approvals(clinic.db)
    (rule,) = (answer.rule for answer in state.rules.values())
    assert (rule.most_records, state.refused) == (5, ())
