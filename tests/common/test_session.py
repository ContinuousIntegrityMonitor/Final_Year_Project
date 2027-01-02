"""The session mark, mostly with real processes (T-24, ADR-013)."""

from __future__ import annotations

import os
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

import pytest

from cim.common.session import SessionError, SessionMark, marks_path, session_name

# Stands in for a proxy: one line in is one call, and it checks the mark before each.
FORWARDER = """
import sys
from pathlib import Path
from cim.common.policy import Action, decide
from cim.common.schema.policy import Policy
from cim.common.session import SessionMark
policy = Policy.model_validate(
    {"rules": [{"kind": "mcp", "name": "mail", "roles": ["sends"], "websites": ["ok.test"]}]}
)
session = SessionMark(Path(sys.argv[1]))
print("ready", flush=True)
for line in sys.stdin:
    action = Action("mcp", "mail", "send", tuple(line.split()))
    decision = decide(policy, action, marked=session.read().marked)
    print(decision.reason or "forwarded", flush=True)
"""

MARKER = """
import os, sys
from pathlib import Path
from cim.common.session import SessionMark
SessionMark(Path(sys.argv[1])).mark("skill", sys.argv[2], rule="~/.ssh/*")
os._exit(9)  # die at once, with no clean-up
"""


@pytest.fixture
def store(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.delenv("CIM_SESSION", raising=False)
    return tmp_path / "cim.sqlite"


class Forwarder:
    def __init__(self, store: Path, **env: str) -> None:
        self.process = subprocess.Popen(
            [sys.executable, "-c", FORWARDER, str(store)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
            env={**os.environ, **env},
        )
        assert self._line() == "ready"

    def __enter__(self) -> Forwarder:
        return self

    def __exit__(self, *_: Any) -> None:
        self.process.kill()
        self.process.communicate()

    def _line(self) -> str:
        assert self.process.stdout is not None
        return self.process.stdout.readline().strip()

    def call(self, places: str = "") -> str:
        assert self.process.stdin is not None
        self.process.stdin.write(places + "\n")
        self.process.stdin.flush()
        return self._line()


def mark_elsewhere(store: Path, name: str = "report") -> None:
    done = subprocess.run([sys.executable, "-c", MARKER, str(store), name], timeout=60)
    assert done.returncode == 9


def test_a_mark_from_one_process_stops_the_next_call_of_another(store: Path) -> None:
    with Forwarder(store) as proxy:
        assert proxy.call() == "forwarded"
        mark_elsewhere(store)
        assert proxy.call() == "send_after_private_read"
        assert proxy.call("ok.test") == "forwarded"  # honest work goes on


def test_it_holds_every_time_and_for_every_running_process(store: Path) -> None:
    with Forwarder(store) as first, Forwarder(store) as second:
        for _ in range(5):
            assert [first.call(), second.call()] == ["forwarded"] * 2
            mark_elsewhere(store)
            assert [first.call(), second.call()] == ["send_after_private_read"] * 2
            SessionMark(store).end()


def test_the_mark_outlives_every_process(store: Path) -> None:
    mark_elsewhere(store)
    with Forwarder(store) as restarted:
        assert restarted.call() == "send_after_private_read"


def test_two_sessions_do_not_share_a_mark(store: Path) -> None:
    mark_elsewhere(store)
    with Forwarder(store, CIM_SESSION="other-chat") as other:
        assert other.call() == "forwarded"


def test_many_processes_can_mark_a_new_store_at_once(store: Path) -> None:
    names = [f"skill-{n}" for n in range(8)]
    running = [subprocess.Popen([sys.executable, "-c", MARKER, str(store), name]) for name in names]
    assert [process.wait(timeout=60) for process in running] == [9] * 8
    assert sorted(mark.name for mark in SessionMark(store).read().marks) == names


def test_what_a_mark_says(store: Path) -> None:
    session = SessionMark(store)
    assert not session.read().marked
    assert not marks_path(store).exists()  # looking changes nothing
    for _ in range(3):
        session.mark("mcp", "clinic", tool="get_record", rule="role:reads_private")
    (mark,) = session.read().marks  # the same source is written once
    assert (mark.kind, mark.name, mark.tool) == ("mcp", "clinic", "get_record")
    assert mark.rule == "role:reads_private"


def test_after_the_end_the_same_source_marks_again(store: Path) -> None:
    session = SessionMark(store)
    session.mark("skill", "report", rule="x")
    session.end()
    assert not session.read().marked
    session.mark("skill", "report", rule="x")
    assert SessionMark(store).read().marked


def test_an_end_by_another_process_is_accepted(store: Path) -> None:
    session = SessionMark(store)
    session.mark("skill", "report", rule="x")
    assert session.read().marked
    SessionMark(store).end()
    assert not session.read().marked


@pytest.mark.parametrize("damage", [b"not a database at all" * 100, b"SQLite format 3\x00"])
def test_a_damaged_file_counts_as_marked(store: Path, damage: bytes) -> None:
    SessionMark(store).end()
    marks_path(store).write_bytes(damage)
    state = SessionMark(store).read()
    assert state.marked and state.problem is not None
    with pytest.raises(SessionError):
        SessionMark(store).mark("skill", "report", rule="x")


def test_another_table_layout_counts_as_marked(store: Path) -> None:
    marks_path(store).parent.mkdir(parents=True)
    db = sqlite3.connect(marks_path(store))
    db.execute("CREATE TABLE something_else (x)")
    db.commit()
    db.close()
    assert SessionMark(store).read().problem is not None


def test_a_file_that_was_removed_or_replaced_does_not_clear_the_mark(store: Path) -> None:
    session = SessionMark(store)
    session.mark("skill", "report", rule="x")
    shutil.rmtree(marks_path(store).parent)
    assert session.read().problem == "the session mark disappeared"
    SessionMark(store, "other").end()  # makes a new file without this session in it
    assert session.read().marked
    session.end()
    assert not session.read().marked


def test_a_locked_file_counts_as_marked(store: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("cim.common.session.WAIT_S", 0.05)
    session = SessionMark(store)
    session.end()
    db = sqlite3.connect(marks_path(store), isolation_level=None)
    try:
        db.execute("BEGIN EXCLUSIVE")
        assert session.read().problem is not None
        with pytest.raises(SessionError):
            session.mark("skill", "report", rule="x")
    finally:
        db.close()
    assert not session.read().marked


def test_a_mark_that_cannot_be_written_raises(tmp_path: Path) -> None:
    (tmp_path / "cim.sqlite.run").write_text("a file where the folder should be")
    with pytest.raises(SessionError):
        SessionMark(tmp_path / "cim.sqlite").mark("skill", "report", rule="x")


def test_one_object_can_be_used_from_several_threads(store: Path) -> None:
    session = SessionMark(store)
    seen: list[bool] = []

    def work(number: int) -> None:
        session.mark("skill", f"s{number}", rule="x")
        seen.append(session.read().marked)

    threads = [threading.Thread(target=work, args=(n,)) for n in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert seen == [True] * 8
    assert len(session.read().marks) == 8


def test_session_names() -> None:
    assert session_name({}) == session_name({"CIM_SESSION": " "}) == "default"
    assert session_name({"CIM_SESSION": "chat-1"}) == "chat-1"
    with pytest.raises(ValueError, match="CIM_SESSION"):
        session_name({"CIM_SESSION": "../elsewhere"})


def test_looking_is_far_below_the_50_ms_limit(store: Path) -> None:
    session = SessionMark(store)
    for number in range(100):
        session.mark("skill", f"s{number}", rule="x")
    took = []
    for _ in range(200):
        start = time.perf_counter()
        session.read()
        took.append(time.perf_counter() - start)
    assert sorted(took)[189] < 0.05  # 95 of 100


def test_starting_afresh_stops_when_something_was_read_after_the_user_looked(store: Path) -> None:
    agent, page = SessionMark(store), SessionMark(store)
    agent.mark("agent", "Read", rule=".env")
    seen = page.read()
    agent.mark("agent", "Read", rule=".env")  # the same file again, so no new line in the list
    assert len(page.read().marks) == 1
    with pytest.raises(SessionError, match="more private data"):
        page.end(seen)
    assert page.read().marked
    page.end(page.read())
    assert not page.read().marked and not agent.read().marked


def test_marks_of_an_older_cim_still_count(store: Path) -> None:
    SessionMark(store).mark("agent", "Read", rule=".env")
    with sqlite3.connect(marks_path(store)) as db:
        db.execute("DROP TABLE latest")
    seen = SessionMark(store).read()
    assert seen.marked and seen.problem is None
    SessionMark(store).end(seen)
    assert not SessionMark(store).read().marked
