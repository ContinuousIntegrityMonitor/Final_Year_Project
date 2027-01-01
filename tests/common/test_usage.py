"""Which approved permissions were used (T-24, three-way check)."""

from __future__ import annotations

import sqlite3
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

import pytest

from cim.common.schema.policy import Rule
from cim.common.threeway import ENOUGH_USES, Ability, needed, never_used
from cim.common.usage import Usage, Used, usage_path

RULE = Rule(
    kind="mcp", name="notes", roles=(), websites=("a.example", "*.b.example"), version="a" * 64
)
A, B = Ability("website", "a.example"), Ability("website", "*.b.example")


def test_an_offer_appears_after_enough_uses(tmp_path: Path) -> None:
    usage = Usage(tmp_path / "cim.sqlite")
    items = needed(RULE, frozenset({A}), complete=False)
    for _ in range(ENOUGH_USES - 1):
        usage.add(RULE, items)
    assert usage.save()
    used = usage.read(RULE)
    assert never_used(RULE, frozenset(), used.items, used.uses) == ()
    usage.add(RULE, items)
    assert usage.save()
    used = Usage(tmp_path / "cim.sqlite").read(RULE)  # another process
    offers = never_used(RULE, frozenset(), used.items, used.uses)
    assert [offer.ability for offer in offers] == [B]


def test_only_items_of_the_rule_reach_the_disk(tmp_path: Path) -> None:
    store = tmp_path / "cim.sqlite"
    seen = frozenset({Ability("website", "patient-4711.b.example")})
    usage = Usage(store)
    usage.add(RULE, needed(RULE, seen, complete=False))
    usage.close()
    assert Usage(store).read(RULE) == Used(1, frozenset({B}))
    assert b"4711" not in usage_path(store).read_bytes()


def test_a_new_version_starts_again(tmp_path: Path) -> None:
    usage = Usage(tmp_path / "cim.sqlite")
    usage.add(RULE, frozenset({A}))
    assert usage.save()
    assert usage.read(RULE.model_copy(update={"version": "b" * 64})) == Used()


def test_no_use_is_lost_when_several_processes_write(tmp_path: Path) -> None:
    store = tmp_path / "cim.sqlite"

    def program(_: int) -> None:
        usage = Usage(store)
        for _ in range(10):
            usage.add(RULE, frozenset({A}))
            usage.save()
        while not usage.save():  # on a slow disk the last one may have to be tried again
            pass

    with ThreadPoolExecutor(8) as pool:
        list(pool.map(program, range(8)))
    assert Usage(store).read(RULE).uses == 80


def test_a_use_that_could_not_be_saved_is_saved_later(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("cim.common.usage.WAIT_S", 0.1)
    store = tmp_path / "cim.sqlite"
    usage = Usage(store)
    usage.add(RULE, frozenset())
    assert usage.save()
    with closing(sqlite3.connect(usage_path(store), isolation_level=None)) as other:
        other.execute("BEGIN IMMEDIATE")  # another program is saving, for too long
        usage.add(RULE, frozenset({B}))
        assert usage.save() is False
        usage.add(RULE, frozenset())
        assert usage.save() is False
        other.execute("COMMIT")
    usage.add(RULE, frozenset({A}))
    assert usage.save()
    assert usage.read(RULE) == Used(4, frozenset({A, B}))
    usage.add(RULE, frozenset())
    assert usage.save()  # and each of them only once
    assert usage.read(RULE).uses == 5


def test_uses_are_saved_without_another_use_or_a_close(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("cim.common.usage.SAVE_AFTER_S", 0.05)
    monkeypatch.setattr("cim.common.usage.WAIT_S", 0.05)
    store = tmp_path / "cim.sqlite"
    usage = Usage(store)
    for uses in (1, 2):  # the second time with a new thread, after a try that failed
        if uses == 2:
            with closing(sqlite3.connect(usage_path(store), isolation_level=None)) as other:
                other.execute("BEGIN IMMEDIATE")
                usage.add(RULE, frozenset({A}))
                time.sleep(0.3)
                other.execute("COMMIT")
        else:
            usage.add(RULE, frozenset({A}))
        deadline = time.monotonic() + 20
        while Usage(store).read(RULE).uses < uses and time.monotonic() < deadline:
            time.sleep(0.01)
        assert Usage(store).read(RULE).uses == uses


def test_closing_waits_for_a_save_that_is_under_way(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("cim.common.usage.SAVE_AFTER_S", 0.0)
    store = tmp_path / "cim.sqlite"
    started, go_on = threading.Event(), threading.Event()
    save = Usage._save

    def slow(self: Usage, uses: dict[str, Used]) -> bool:
        started.set()
        assert go_on.wait(20)
        return save(self, uses)

    monkeypatch.setattr(Usage, "_save", slow)
    usage = Usage(store)
    usage.add(RULE, frozenset({A}))
    assert started.wait(20)
    usage.add(RULE, frozenset({B}))  # while the first one is being saved
    threading.Timer(0.1, go_on.set).start()
    usage.close()
    assert Usage(store).read(RULE) == Used(2, frozenset({A, B}))


def test_a_damaged_file_means_no_offer_and_no_crash(tmp_path: Path) -> None:
    store = tmp_path / "cim.sqlite"
    usage = Usage(store)
    usage.add(RULE, frozenset({A}))
    assert usage.save()
    usage_path(store).write_bytes(b"not a database" * 100)
    assert usage.read(RULE) == Used()
    usage.add(RULE, frozenset({A}))
    assert usage.save() is False


def test_reading_creates_nothing(tmp_path: Path) -> None:
    store = tmp_path / "cim.sqlite"
    assert Usage(store).read(RULE) == Used()
    assert not usage_path(store).exists()
