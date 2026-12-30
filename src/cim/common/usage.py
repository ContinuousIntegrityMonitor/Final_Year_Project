"""Which approved permissions were ever used (T-24, three-way check).

Only for the offer to remove an unused permission. It keeps items of the rules file and counts,
never a website, folder or value that the rules do not already name. It is not evidence, so it
stays outside the hash chain, in `<store>.run/usage.sqlite`.

It never decides whether an action may happen. If it is lost or damaged, CIM makes no offers.
A use that cannot be saved at once is kept in memory and saved with a later one. If the program
ends before that, the use is not counted, so an offer says what CIM has seen, not what is true.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from pathlib import Path

from cim.common.runtime import run_dir
from cim.common.schema.policy import Rule
from cim.common.threeway import Abilities, Ability

WAIT_S = 1.0  # for reading
ADD_WAIT_S = 0.25  # every call waits for this, and nothing is lost when it is not enough
_DDL = (
    "CREATE TABLE IF NOT EXISTS uses (rule TEXT PRIMARY KEY, n INTEGER NOT NULL)",
    "CREATE TABLE IF NOT EXISTS used (rule TEXT, kind TEXT, item TEXT,"
    " PRIMARY KEY (rule, kind, item))",
)


@dataclass(frozen=True)
class Used:
    uses: int = 0
    items: Abilities = frozenset()


def usage_path(store: Path) -> Path:
    return run_dir(store) / "usage.sqlite"


class Usage:
    def __init__(self, store: Path) -> None:
        self._path = usage_path(store)
        self._missed: dict[str, Used] = {}  # not saved yet, by rule
        self._guard = threading.Lock()  # the gateway counts from several threads

    def add(self, rule: Rule, items: Abilities) -> bool:
        """Count one use that went ahead. False when it has to wait for a later one."""
        self._keep({_key(rule): Used(1, items)})
        with self._guard:
            uses, self._missed = self._missed, {}
        if self._save(uses):
            return True
        self._keep(uses)
        return False

    def _keep(self, uses: dict[str, Used]) -> None:
        with self._guard:
            for key, new in uses.items():
                old = self._missed.get(key, Used())
                self._missed[key] = Used(old.uses + new.uses, old.items | new.items)

    def _save(self, uses: dict[str, Used]) -> bool:
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            with self._open(ADD_WAIT_S) as db:
                db.execute("BEGIN IMMEDIATE")
                for statement in _DDL:
                    db.execute(statement)
                for key, used in uses.items():
                    db.execute(
                        "INSERT INTO uses VALUES (?, ?)"
                        " ON CONFLICT (rule) DO UPDATE SET n = n + excluded.n",
                        (key, used.uses),
                    )
                    db.executemany(
                        "INSERT OR IGNORE INTO used VALUES (?, ?, ?)",
                        [(key, item.kind, item.target) for item in used.items],
                    )
                db.execute("COMMIT")
        except (sqlite3.Error, OSError):
            return False
        return True

    def read(self, rule: Rule) -> Used:
        """What is known about this rule and this approved version. Nothing, if unreadable."""
        if not self._path.exists():
            return Used()
        key = _key(rule)
        try:
            with self._open(WAIT_S) as db:
                db.execute("BEGIN")
                row = db.execute("SELECT n FROM uses WHERE rule = ?", (key,)).fetchone()
                items = db.execute("SELECT kind, item FROM used WHERE rule = ?", (key,)).fetchall()
                return Used(row[0] if row else 0, frozenset(Ability(*item) for item in items))
        except (sqlite3.Error, OSError):
            return Used()

    @contextmanager
    def _open(self, wait: float) -> Iterator[sqlite3.Connection]:
        with closing(sqlite3.connect(self._path, timeout=wait, isolation_level=None)) as db:
            # Losing the last counts in a power cut is harmless, and every call waits for this.
            db.execute("PRAGMA synchronous = OFF")
            yield db


def _key(rule: Rule) -> str:
    # The websites and the rest are left out: a rule made wider keeps its history, and the new
    # item then needs its own time before it is offered for removal.
    return json.dumps([rule.kind, rule.name, rule.tool, rule.version])
