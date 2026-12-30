"""Which approved permissions were used (T-24, three-way check)."""

from __future__ import annotations

import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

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
        assert usage.add(RULE, items)
    used = usage.read(RULE)
    assert never_used(RULE, frozenset(), used.items, used.uses) == ()
    usage.add(RULE, items)
    used = Usage(tmp_path / "cim.sqlite").read(RULE)  # another process
    offers = never_used(RULE, frozenset(), used.items, used.uses)
    assert [offer.ability for offer in offers] == [B]


def test_only_items_of_the_rule_reach_the_disk(tmp_path: Path) -> None:
    store = tmp_path / "cim.sqlite"
    seen = frozenset({Ability("website", "patient-4711.b.example")})
    Usage(store).add(RULE, needed(RULE, seen, complete=False))
    assert Usage(store).read(RULE) == Used(1, frozenset({B}))
    assert b"4711" not in usage_path(store).read_bytes()


def test_a_new_version_starts_again(tmp_path: Path) -> None:
    usage = Usage(tmp_path / "cim.sqlite")
    usage.add(RULE, frozenset({A}))
    assert usage.read(RULE.model_copy(update={"version": "b" * 64})) == Used()


def test_no_use_is_lost_when_several_processes_write(tmp_path: Path) -> None:
    store = tmp_path / "cim.sqlite"

    def program(_: int) -> int:
        usage = Usage(store)
        uses = 10
        saved = [usage.add(RULE, frozenset({A})) for _ in range(uses)][-1]
        while not saved:  # on a slow disk the last one may have to wait for another use
            saved = usage.add(RULE, frozenset({A}))
            uses += 1
        return uses

    with ThreadPoolExecutor(8) as pool:
        uses = sum(pool.map(program, range(8)))
    assert Usage(store).read(RULE).uses == uses >= 80


def test_a_use_that_could_not_be_saved_is_saved_with_the_next_one(tmp_path: Path) -> None:
    store = tmp_path / "cim.sqlite"
    usage = Usage(store)
    assert usage.add(RULE, frozenset())
    with closing(sqlite3.connect(usage_path(store), isolation_level=None)) as other:
        other.execute("BEGIN IMMEDIATE")  # another program is saving, for too long
        assert usage.add(RULE, frozenset({B})) is False
        assert usage.add(RULE, frozenset()) is False
        other.execute("COMMIT")
    assert usage.add(RULE, frozenset({A}))
    assert usage.read(RULE) == Used(4, frozenset({A, B}))
    assert usage.add(RULE, frozenset())  # and each of them only once
    assert usage.read(RULE).uses == 5


def test_a_damaged_file_means_no_offer_and_no_crash(tmp_path: Path) -> None:
    store = tmp_path / "cim.sqlite"
    usage = Usage(store)
    usage.add(RULE, frozenset({A}))
    usage_path(store).write_bytes(b"not a database" * 100)
    assert usage.read(RULE) == Used()
    assert usage.add(RULE, frozenset({A})) is False


def test_reading_creates_nothing(tmp_path: Path) -> None:
    store = tmp_path / "cim.sqlite"
    assert Usage(store).read(RULE) == Used()
    assert not usage_path(store).exists()
