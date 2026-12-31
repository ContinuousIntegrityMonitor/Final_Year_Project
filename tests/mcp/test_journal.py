"""No lost records (T-09, ADR-011): the journal and what happens after CIM is stopped."""

from __future__ import annotations

import io
import json
import sqlite3
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from cim.cli import app
from cim.common.store import BaselineStore
from cim.mcp import http_gateway, proxy
from cim.mcp import journal as journal_module
from cim.mcp.journal import Journal, journal_dir, leftovers, waiting
from cim.mcp.proxy import ProxyConfig, Recorder, StoreSink, run_proxy

HERE = Path(__file__).resolve().parent
FAKE = [sys.executable, str(HERE / "fake_line_server.py")]
SECRET = "hunter2-do-not-write-me"


def _request(message_id: int, method: str, params: dict[str, Any] | None = None) -> bytes:
    body = {"jsonrpc": "2.0", "id": message_id, "method": method, "params": params or {}}
    return (json.dumps(body) + "\n").encode()


def _call(message_id: int, text: str = "x") -> bytes:
    return _request(
        message_id, "tools/call", {"name": "echo", "arguments": {"text": text, "n": message_id}}
    )


def _session(db: Path, lines: list[bytes]) -> list[dict[str, Any]]:
    config = ProxyConfig(db=db, server_id="fake")
    assert run_proxy(FAKE, config, io.BytesIO(b"".join(lines)), io.BytesIO()) == 0
    return _calls(db)


def _payloads(db: Path, kind: str) -> list[dict[str, Any]]:
    with BaselineStore(db) as store:
        assert store.verify_chain().ok
        return [json.loads(r.payload) for r in store.read_records() if r.kind == kind]


def _calls(db: Path) -> list[dict[str, Any]]:
    return _payloads(db, "behaviour")


def _files(db: Path) -> list[Path]:
    folder = journal_dir(db)
    return sorted(folder.iterdir()) if folder.is_dir() else []


def test_a_normal_session_leaves_no_journal_behind(tmp_path: Path) -> None:
    db = tmp_path / "store.sqlite"
    assert len(_session(db, [_call(n) for n in range(1, 6)])) == 5
    assert _files(db) == []
    assert waiting(db) == 0


def test_a_killed_proxy_loses_no_call(tmp_path: Path) -> None:
    """A real proxy process with a slow store, killed as soon as the last reply is back."""
    db = tmp_path / "store.sqlite"
    driver = (
        "import sys, time\n"
        "from pathlib import Path\n"
        "from cim.mcp import proxy\n"
        "real = proxy.StoreSink.apply\n"
        "def slow(self, *a, **k):\n"
        "    time.sleep(0.3)\n"
        "    return real(self, *a, **k)\n"
        "proxy.StoreSink.apply = slow\n"
        "config = proxy.ProxyConfig(db=Path(sys.argv[1]), server_id='fake')\n"
        "proxy.run_proxy(sys.argv[2:], config, sys.stdin.buffer, sys.stdout.buffer)\n"
    )
    total = 12
    child = subprocess.Popen(
        [sys.executable, "-c", driver, str(db), *FAKE],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
    )
    assert child.stdin is not None and child.stdout is not None
    for n in range(1, total + 1):
        child.stdin.write(_call(n))
        child.stdin.flush()
        assert json.loads(child.stdout.readline())["id"] == n
    child.kill()
    child.wait(timeout=10)
    child.stdin.close()
    child.stdout.close()

    before = _calls(db) if db.exists() else []
    assert len(before) < total  # the store really was behind when the proxy died
    assert waiting(db) == total - len(before)

    after = _session(db, [_call(1)])  # the next session saves what was left
    dead = [p for p in after if p["session_id"] != after[-1]["session_id"]]
    assert sorted(p["seq"] for p in dead) == list(range(1, total + 1))
    assert {p["outcome"] for p in dead} == {"ok"}
    assert len({p["invocation_id"] for p in after}) == len(after) == total + 1
    assert waiting(db) == 0 and _files(db) == []


def test_a_call_without_a_reply_when_killed_is_kept_as_timeout(tmp_path: Path) -> None:
    db = tmp_path / "store.sqlite"
    recorder = _crashed(db, [_call(1), _call(2)], replies=[1])
    assert waiting(db) == 2
    calls = _session(db, [])
    assert sorted((p["seq"], p["outcome"]) for p in calls) == [(1, "ok"), (2, "timeout")]
    assert recorder.queue.qsize() == 1  # only the answered call had reached the queue


def _crashed(db: Path, requests: list[bytes], replies: list[int]) -> Recorder:
    """A session that wrote its journal and then died before anything reached the store."""
    config = ProxyConfig(db=db, server_id="fake")
    recorder = Recorder(db)
    capture = proxy.Capture()
    for raw in requests:
        recorder.observe_client(capture, config, "dead-session", raw)
    for message_id in replies:
        body = {"jsonrpc": "2.0", "id": message_id, "result": {"content": []}}
        recorder.observe_server(capture, config, "dead-session", json.dumps(body).encode())
    recorder.abandon()  # what the operating system does when a process dies: drop the lock
    return recorder


def test_status_says_that_records_are_waiting(tmp_path: Path) -> None:
    db = tmp_path / "store.sqlite"
    _session(db, [])
    status = ["status", "--db", str(db)]
    clean = CliRunner().invoke(app, status)
    assert clean.exit_code == 0 and "unsaved" not in clean.output
    _crashed(db, [_call(1)], replies=[1])
    result = CliRunner().invoke(app, status)
    assert result.exit_code == 1  # an alert may be among them, so this is not "all clear"
    assert "unsaved    1 MCP record of a session that was stopped early" in result.output
    _session(db, [])
    assert "unsaved" not in CliRunner().invoke(app, status).output


def test_a_stopped_gateway_loses_no_call(tmp_path: Path) -> None:
    db = tmp_path / "store.sqlite"
    route = http_gateway.GatewayRoute(id="web", upstream="http://127.0.0.1:9/mcp")
    session = http_gateway._RouteSession(route, db)
    writer = http_gateway._StoreWriter(db)  # never started: the store thread got nowhere
    for client in ("one", "two"):  # two clients that use the same message number
        http_gateway._capture_client(
            writer, session, [json.loads(_call(1))], capture_session=client
        )
    reply = {"jsonrpc": "2.0", "id": 1, "result": {"content": []}}
    http_gateway._capture_server(writer, session, [reply], capture_session="two")
    writer.recorder.abandon()
    calls = _session(db, [])
    assert sorted((p["server_id"], p["seq"], p["outcome"]) for p in calls) == [
        ("web", 1, "timeout"),
        ("web", 2, "ok"),
    ]


def test_no_argument_value_is_written_to_the_journal(tmp_path: Path) -> None:
    db = tmp_path / "store.sqlite"
    _crashed(db, [_call(1, SECRET)], replies=[1])
    text = "".join(p.read_text(encoding="utf-8") for p in _files(db) if p.suffix == ".jsonl")
    assert '"tools_call"' in text
    assert SECRET not in text


def test_leftovers_keep_their_time_and_session(tmp_path: Path) -> None:
    db = tmp_path / "store.sqlite"
    _crashed(db, [_call(1)], replies=[1])
    path = next(p for p in _files(db) if p.suffix == ".jsonl")
    old = "2026-12-01T08:00:00Z"
    lines = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    path.write_text("".join(json.dumps({**e, "ts": old}) + "\n" for e in lines), encoding="utf-8")
    _session(db, [])
    with BaselineStore(db) as store:
        (row,) = [r for r in store.read_records() if r.kind == "behaviour"]
    assert row.ts == old
    assert json.loads(row.payload)["invocation_id"] == "dead-session:1"


def test_a_call_already_saved_is_not_saved_again(tmp_path: Path) -> None:
    # Killed between saving the call and noting that it was saved.
    db = tmp_path / "store.sqlite"
    recorder = _crashed(db, [_call(1), _call(2)], replies=[1, 2])
    first = recorder.queue.get_nowait()
    assert first is not None
    with BaselineStore(db) as store:
        StoreSink(store, first.source, session_id=first.session).apply(first.event, ts=first.ts)
    assert [p["seq"] for p in _session(db, [])] == [1, 2]


def test_a_journal_in_use_is_left_alone(tmp_path: Path) -> None:
    db = tmp_path / "store.sqlite"
    live = Journal(db)
    live.append(ts="2026-12-29T00:00:00Z", source={}, session="s", kind="tools_call", event={})
    assert waiting(db) == 0  # it belongs to a running session
    assert list(leftovers(db)) == []
    assert _session(db, []) == []
    assert len([p for p in _files(db) if p.suffix == ".jsonl"]) == 1
    live.close(keep=False)
    assert _files(db) == []


def test_a_torn_line_is_reported_and_the_rest_is_saved(tmp_path: Path) -> None:
    db = tmp_path / "store.sqlite"
    _crashed(db, [_call(1)], replies=[1])
    path = next(p for p in _files(db) if p.suffix == ".jsonl")
    with path.open("ab") as handle:
        handle.write(b'{"n": 3, "ts": "2026-')  # the power went out half-way through a line
    assert [p["seq"] for p in _session(db, [])] == [1]
    (alert,) = _payloads(db, "alert")
    assert (alert["code"], alert["reason"]) == ("proxy_capture_failed", "journal_line_unreadable")


def test_a_line_cut_short_by_a_full_disk_costs_only_itself(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = tmp_path / "store.sqlite"
    journal = Journal(db)
    real = journal_module.os.write
    entry: dict[str, Any] = {"ts": "2026-12-29T00:00:00Z", "source": {}, "session": "s"}
    with monkeypatch.context() as patch:
        patch.setattr(journal_module.os, "write", lambda fd, data: real(fd, data[:10]))
        with pytest.raises(OSError, match="cut short"):
            journal.append(**entry, kind="tools_call", event={}, call=1)
    journal.append(**entry, kind="tools_call", event={}, call=2)  # there is room again
    journal.close(keep=True)
    (left,) = leftovers(db)
    with left:
        assert [e.call for e in left.unsaved()] == [2]
        assert left.unreadable == 1


def test_a_store_that_cannot_be_opened_keeps_the_journal(tmp_path: Path) -> None:
    db = tmp_path / "store.sqlite"
    db.write_bytes(b"this is not a database" * 100)
    config = ProxyConfig(db=db, server_id="fake")
    out = io.BytesIO()
    assert run_proxy(FAKE, config, io.BytesIO(_call(1)), out) == 0
    assert json.loads(out.getvalue())["id"] == 1  # still forwarded (ADR-004)
    assert waiting(db) == 1
    db.unlink()  # the operator moves the broken file away
    assert [p["seq"] for p in _session(db, [])] == [1]


def test_forwarding_goes_on_when_the_journal_cannot_be_written(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
) -> None:
    def full(self: Journal, **_fields: Any) -> int:
        raise OSError("No space left on device")

    monkeypatch.setattr(Journal, "append", full)
    db = tmp_path / "store.sqlite"
    assert len(_session(db, [_call(1), _call(2)])) == 2
    alerts = _payloads(db, "alert")
    assert [a["reason"] for a in alerts] == ["journal_unavailable"]  # said once, not per call
    assert "No space left on device" in capfd.readouterr().err


def test_the_request_is_on_disk_before_the_server_gets_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = tmp_path / "store.sqlite"
    order: list[str] = []
    real = Journal.append

    def noting(self: Journal, **fields: Any) -> int:
        order.append("journal:" + str(fields["kind"]) + (":sent" if fields.get("open") else ""))
        return real(self, **fields)

    class Out(io.BytesIO):
        def write(self, data: Any) -> int:
            order.append("reply forwarded")
            return super().write(data)

    monkeypatch.setattr(Journal, "append", noting)
    config = ProxyConfig(db=db, server_id="fake")
    assert run_proxy(FAKE, config, io.BytesIO(_call(1)), Out()) == 0
    assert order == ["journal:tools_call:sent", "journal:tools_call", "reply forwarded"]


def test_journal_cost_per_call_is_small(tmp_path: Path) -> None:
    journal = Journal(tmp_path / "store.sqlite")
    costs = []
    for n in range(300):
        started = time.perf_counter()
        journal.append(
            ts="2026-12-29T00:00:00Z", source={}, session="s", kind="tools_call", event={"n": n}
        )
        costs.append(time.perf_counter() - started)
    journal.close(keep=False)
    assert sorted(costs)[int(len(costs) * 0.95)] < 0.01  # 10 ms of the 50 ms budget


def _save_at_once(db: Path, lines: list[bytes], monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """Everything waits in the queue before the store thread starts. Returns the steps used."""
    config = ProxyConfig(db=db, server_id="fake")
    capture = proxy.Capture(time.monotonic_ns)
    recorder = Recorder(db)
    for line in lines:
        recorder.observe_client(capture, config, "one", line)
    recorder.drain(capture, config, "one")
    recorder.queue.put(None)
    steps: list[int] = []
    begin = BaselineStore._begin

    def counted(store: BaselineStore) -> None:
        steps.append(1)
        begin(store)

    monkeypatch.setattr(BaselineStore, "_begin", counted)
    proxy.save_events(recorder)
    assert recorder.queue.unfinished_tasks == 0
    return steps


def test_waiting_events_are_saved_in_one_step(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A client that closes gives CIM two seconds, and on a slow disk each step takes long."""
    db = tmp_path / "s.db"
    steps = _save_at_once(db, [_call(n) for n in range(20)], monkeypatch)
    assert [call["seq"] for call in _calls(db)] == sorted(call["seq"] for call in _calls(db))
    assert len(_calls(db)) == 20
    assert len(steps) <= 10  # one at a time they need more than 40
    assert _files(db) == []


def test_one_bad_event_does_not_cost_the_others(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = tmp_path / "s.db"
    apply = StoreSink._apply

    def third_fails(sink: StoreSink, event: proxy.CaptureEvent) -> None:
        apply(sink, event)
        if isinstance(event, proxy.CallFeatures) and event.order == 3:
            raise ValueError("made to fail")

    monkeypatch.setattr(StoreSink, "_apply", third_fails)
    _save_at_once(db, [_call(n) for n in range(6)], monkeypatch)
    calls = [call["seq"] for call in _calls(db)]
    assert len(calls) == len(set(calls)) == 6  # nothing twice after the first try was undone
    failed = [a for a in _payloads(db, "alert") if a["code"] == "proxy_capture_failed"]
    assert len(failed) == 1
    assert _files(db) == []


def test_a_long_queue_leaves_room_for_other_programs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = tmp_path / "s.db"
    steps = _save_at_once(db, [_call(n) for n in range(120)], monkeypatch)
    assert len(_calls(db)) == 120
    assert len(steps) >= 3


def test_a_step_ends_in_time_for_other_programs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = tmp_path / "s.db"
    monkeypatch.setattr(proxy, "STEP_S", 0.0)
    steps = _save_at_once(db, [_call(n) for n in range(10)], monkeypatch)
    assert len(_calls(db)) == 10
    assert len(steps) >= 10


def test_nothing_is_lost_when_the_store_undoes_a_step(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """SQLite does this itself on a full disk. A failed score is otherwise passed over."""
    db = tmp_path / "s.db"
    left = [4]

    def fails_once(store: BaselineStore, **_: object) -> list[str]:
        left[0] -= 1
        if left[0] == 0:
            store._conn.rollback()
            raise sqlite3.OperationalError("database or disk is full")
        return []

    _save_at_once(db, [_call(0)], monkeypatch)  # the server and the tool are known from here on
    monkeypatch.setattr(proxy, "score_latest", fails_once)
    _save_at_once(db, [_call(n) for n in range(8)], monkeypatch)
    assert sorted(call["seq"] for call in _calls(db)) == [1, *range(1, 9)]
