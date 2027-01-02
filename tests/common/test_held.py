"""The list of steps that wait for the user: a yes counts once, for exactly that step (ADR-019)."""

from __future__ import annotations

import os
import sqlite3
import sys
import threading
from pathlib import Path

import pytest

from cim.common import held
from cim.common.approval import read_approvals
from cim.common.held import HeldList, fingerprint
from cim.common.runtime import run_dir
from cim.common.schema.session import Mark
from signing import signer

STEP = fingerprint("mcp", "mail", {"to": "a"})
MARK = Mark(ts="2027-01-02T10:05:00Z", kind="agent", name="Read", rule=".env")


@pytest.fixture
def store(tmp_path: Path) -> Path:
    path = tmp_path / "s.sqlite"
    signer(path)
    return path


def add(store: Path, step: str = STEP, *, text: str = "hello", reason: str = "new_place") -> int:
    number = HeldList(store).add(
        "mcp", "mail", "send", reason=reason, text=text, places=["a.test"], marks=[MARK],
        fingerprint=step,
    )  # fmt: skip
    assert number is not None
    return number


def say(store: Path, yes: bool, step: str = STEP) -> None:
    waits = HeldList(store)
    signer(store).save(steps=[(step, yes)])
    shown = [item for item in waits.waiting() if item.fingerprint == step]
    waits.answered(shown, "approve" if yes else "block")


def may(store: Path, step: str = STEP) -> bool:
    return HeldList(store).use(step, lambda: read_approvals(store).steps.get(step))


def test_a_yes_counts_once(store: Path) -> None:
    assert not may(store)
    assert add(store) == 1
    assert add(store) == 1  # the same step again is the same line
    (item,) = HeldList(store).waiting()
    assert (item.text, item.places, item.marks) == ("hello", ("a.test",), (MARK,))
    assert not may(store)
    say(store, True)
    assert HeldList(store).waiting() == ()
    assert not may(store, fingerprint("mcp", "mail", {"to": "b"}))
    assert may(store)
    assert not may(store)


def test_a_second_yes_counts_again(store: Path) -> None:
    for _ in range(2):
        add(store)
        say(store, True)
        assert may(store)
        assert not may(store)


def test_a_no_is_a_no(store: Path) -> None:
    add(store)
    say(store, False)
    assert not may(store)
    add(store)
    say(store, True)
    add(store)
    say(store, False)  # the newest answer counts
    assert not may(store)


def test_writing_in_the_list_approves_nothing(store: Path) -> None:
    add(store)
    with sqlite3.connect(run_dir(store) / "held.sqlite") as db:
        db.execute("UPDATE held SET answer = 'approve', answered_at = 9e9")
    assert not may(store)


def test_a_yes_is_too_old_after_a_day(store: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    add(store)
    say(store, True)
    now = held.time.time()
    monkeypatch.setattr(held.time, "time", lambda: now + held.VALID_S + 1)
    assert not may(store)


def test_only_one_of_many_gets_the_yes(store: Path) -> None:
    add(store)
    say(store, True)
    answers: list[bool] = []
    threads = [threading.Thread(target=lambda: answers.append(may(store))) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(answers) == [False] * 7 + [True]


def test_what_cannot_be_approved_is_not_listed(store: Path) -> None:
    waits = HeldList(store)
    for reason, text in (("known_secret", "x"), ("new_place", "x" * (held.MOST_TEXT + 1))):
        assert waits.add(
            "mcp", "mail", "send", reason=reason, text=text, places=[], marks=[], fingerprint=STEP
        ) is None  # fmt: skip
    assert waits.waiting() == ()


def test_texts_are_gone_after_an_answer_and_after_a_fresh_start(store: Path) -> None:
    file = run_dir(store) / "held.sqlite"
    add(store, text="secret-words-one")
    assert b"secret-words-one" in file.read_bytes()
    say(store, False)
    add(store, fingerprint("other"), text="secret-words-two")
    HeldList(store).start_afresh()
    assert b"secret-words" not in file.read_bytes()
    assert HeldList(store).waiting() == ()
    if sys.platform != "win32":
        assert os.stat(file).st_mode & 0o077 == 0


def test_a_flood_stops(store: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(held, "MOST_WAITING", 3)
    numbers = [
        HeldList(store).add(
            "mcp", "m", None, reason="new_place", text="", places=[], marks=[],
            fingerprint=fingerprint(n),
        )
        for n in range(5)
    ]  # fmt: skip
    assert numbers == [1, 2, 3, None, None]


def test_records_add_up_in_a_chat(store: Path) -> None:
    waits = HeldList(store)
    assert waits.count_records("mail", 6, 10)
    assert not waits.count_records("mail", 6, 10)
    assert waits.count_records("mail", 4, 10)
    assert waits.count_records("other", 6, 10)
    waits.start_afresh()
    assert waits.count_records("mail", 10, 10)
