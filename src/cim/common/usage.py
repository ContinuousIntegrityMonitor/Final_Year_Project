"""Which approved permissions were ever used (T-24, three-way check).

Only for the offer to remove an unused permission. It keeps items of the rules file and counts,
never a website, folder or value that the rules do not already name. It is not evidence, so it
stays outside the hash chain, in `<store>.run/usage.sqlite`.

It never decides whether an action may happen. If it is lost or damaged, CIM makes no offers.
Uses are kept in memory first and saved a moment later on a thread of their own, so that no
message waits for the disk. What cannot be saved is tried again. If the program is stopped before
that, its last uses are not counted, so an offer says what CIM has seen, not what is true.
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

WAIT_S = 1.0  # for another program that has the file
SAVE_AFTER_S = 0.5  # the uses of this time are saved in one step
_LONGEST_PAUSE_S = 30.0  # between two tries, while the file cannot be used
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
        self._guard = threading.Lock()  # for the two fields around it; never held while saving
        self._working = False
        self._saving = threading.Lock()  # one save at a time, so that closing waits for it
        self._closed = threading.Event()

    def add(self, rule: Rule, items: Abilities) -> None:
        """Count one use that went ahead. Does not wait for the disk."""
        self._keep({_key(rule): Used(1, items)})
        with self._guard:
            if self._working or self._closed.is_set():
                return
            self._working = True
        threading.Thread(target=self._work, name="cim-usage", daemon=True).start()

    def save(self) -> bool:
        """Save what is in memory now. False when it has to be tried again."""
        with self._saving:
            with self._guard:
                uses, self._missed = self._missed, {}
            if not uses or self._save(uses):
                return True
            self._keep(uses)
            return False

    def close(self) -> None:
        """At the end of a session: save the rest."""
        self._closed.set()
        self.save()

    def _work(self) -> None:
        """Until nothing is left. The next use then starts a new thread."""
        pause = SAVE_AFTER_S
        while not self._closed.wait(pause):
            pause = SAVE_AFTER_S if self.save() else min(pause * 2, _LONGEST_PAUSE_S)
            with self._guard:
                if not self._missed:
                    self._working = False
                    return

    def _keep(self, uses: dict[str, Used]) -> None:
        with self._guard:
            for key, new in uses.items():
                old = self._missed.get(key, Used())
                self._missed[key] = Used(old.uses + new.uses, old.items | new.items)

    def _save(self, uses: dict[str, Used]) -> bool:
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            with self._open() as db:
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
            with self._open() as db:
                db.execute("BEGIN")
                row = db.execute("SELECT n FROM uses WHERE rule = ?", (key,)).fetchone()
                items = db.execute("SELECT kind, item FROM used WHERE rule = ?", (key,)).fetchall()
                return Used(row[0] if row else 0, frozenset(Ability(*item) for item in items))
        except (sqlite3.Error, OSError):
            return Used()

    @contextmanager
    def _open(self) -> Iterator[sqlite3.Connection]:
        with closing(sqlite3.connect(self._path, timeout=WAIT_S, isolation_level=None)) as db:
            # Losing the last counts in a power cut is harmless.
            db.execute("PRAGMA synchronous = OFF")
            yield db


def _key(rule: Rule) -> str:
    # The websites and the rest are left out: a rule made wider keeps its history, and the new
    # item then needs its own time before it is offered for removal.
    return json.dumps([rule.kind, rule.name, rule.tool, rule.version])
