"""The one list of steps that wait for the user (T-29, ADR-019).

A held step does not stop the work. The agent goes on with the rest, and at the end the user
sees everything that waits on the approval page and answers once. A yes lets the same step
through **one time**: the same tool, the same text, the same files. Anything else is a new step.

The list is in `<store>.run/held.sqlite`, which only this user can read. It is not evidence, so
it can forget: a text is deleted when it is answered, when the user starts afresh, and after a
week. The yes itself is a signed record in the evidence store (`cim.common.approval`), so a
program that writes in this list approves nothing.
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import time
from collections.abc import Callable, Iterator, Sequence
from contextlib import closing, contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from cim.common.runtime import run_dir, utc_now
from cim.common.schema.canonical import canonical_json
from cim.common.schema.policy import SubjectKind
from cim.common.schema.session import Mark
from cim.common.session import session_name

WAIT_S = 5.0
KEPT_S = 7 * 24 * 3600
VALID_S = 24 * 3600  # how long a yes can be used
MOST_TEXT = 100_000  # a longer text cannot be read by a person, so it cannot be approved
MOST_WAITING = 200  # a program that floods the list must not fill the disk
# The reasons a person can judge. A known key, a changed tool or a fault is never one of them.
CAN_BE_APPROVED = frozenset(
    "new_place send_after_private_read undeclared new_folder git_settings asked "
    "too_many_records".split()
)
_DDL = """
CREATE TABLE IF NOT EXISTS held (
    n INTEGER PRIMARY KEY AUTOINCREMENT,
    session TEXT NOT NULL, at REAL NOT NULL, ts TEXT NOT NULL,
    kind TEXT NOT NULL, name TEXT NOT NULL, tool TEXT,
    reason TEXT NOT NULL, places TEXT NOT NULL, text TEXT NOT NULL, marks TEXT NOT NULL,
    fingerprint TEXT NOT NULL, answer TEXT, answered_at REAL
);
CREATE TABLE IF NOT EXISTS used (serial INTEGER PRIMARY KEY);
CREATE TABLE IF NOT EXISTS records (
    session TEXT NOT NULL, source TEXT NOT NULL, total INTEGER NOT NULL,
    PRIMARY KEY (session, source)
);
"""


@dataclass(frozen=True)
class HeldStep:
    """One step that waits, as the user will see it."""

    number: int
    ts: str
    kind: SubjectKind
    name: str
    tool: str | None
    reason: str
    places: tuple[str, ...]
    text: str  # exactly what would be sent or run
    marks: tuple[Mark, ...]  # the private data that was read before it
    fingerprint: str


def _step(
    number: int,
    ts: str,
    kind: SubjectKind,
    name: str,
    tool: str | None,
    reason: str,
    places: str,
    text: str,
    marks: str,
    fingerprint: str,
) -> HeldStep:
    seen = tuple(Mark(**mark) for mark in json.loads(marks))
    to = tuple(json.loads(places))
    return HeldStep(number, ts, kind, name, tool, reason, to, text, seen, fingerprint)


def fingerprint(*parts: Any) -> str:
    return hashlib.sha256(canonical_json(list(parts)).encode()).hexdigest()


class HeldList:
    """Safe to use from several processes. Every method can raise sqlite3.Error or OSError."""

    def __init__(self, store: Path, session: str | None = None) -> None:
        self._session = session if session is not None else session_name()
        self._path = run_dir(store) / "held.sqlite"

    def add(
        self,
        kind: SubjectKind,
        name: str,
        tool: str | None,
        *,
        reason: str,
        text: str,
        places: Sequence[str],
        marks: Sequence[Mark],
        fingerprint: str,
    ) -> int | None:
        """Its number in the list, or None when it cannot be approved there."""
        if reason not in CAN_BE_APPROVED or len(text) > MOST_TEXT:
            return None
        now = time.time()
        with self._writing() as db:
            db.execute("DELETE FROM held WHERE at < ?", (now - KEPT_S,))
            same = db.execute(
                "SELECT n FROM held WHERE fingerprint = ? AND session = ? AND answer IS NULL",
                (fingerprint, self._session),
            ).fetchone()
            if same:
                return int(same[0])
            waiting = db.execute("SELECT count(*) FROM held WHERE answer IS NULL").fetchone()[0]
            if waiting >= MOST_WAITING:
                return None
            seen = json.dumps([mark.model_dump() for mark in marks])
            row = (self._session, now, utc_now(), kind, name, tool, reason)
            added = db.execute(
                "INSERT INTO held (session, at, ts, kind, name, tool, reason, places, text, marks,"
                " fingerprint) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (*row, json.dumps(list(places)), text, seen, fingerprint),
            )
            return added.lastrowid

    def waiting(self) -> tuple[HeldStep, ...]:
        """Everything that waits, of every session: the user reads one list."""
        if not self._path.exists():
            return ()
        with closing(sqlite3.connect(self._path, timeout=WAIT_S)) as db:
            db.executescript(_DDL)
            rows = db.execute(
                "SELECT n, ts, kind, name, tool, reason, places, text, marks, fingerprint"
                " FROM held WHERE answer IS NULL AND at >= ? ORDER BY n",
                (time.time() - KEPT_S,),
            ).fetchall()
        return tuple(_step(*row) for row in rows)

    def answered(self, steps: Sequence[HeldStep], answer: str) -> None:
        """Take these out of the list. After "approve" the signed record is what counts."""
        with self._writing() as db:
            db.executemany(
                "UPDATE held SET answer = ?, answered_at = ?, text = '', marks = '[]' WHERE n = ?",
                [(answer, time.time(), step.number) for step in steps],
            )

    def use(self, fingerprint: str, approved: Callable[[], int | None]) -> bool:
        """May this step go ahead now? A yes is used up by this.

        `approved` gives the number of the newest signed yes for this step, or None.
        """
        if not self._path.exists():
            return False
        with self._writing() as db:
            fresh = db.execute(
                "SELECT 1 FROM held WHERE fingerprint = ? AND answer = 'approve'"
                " AND answered_at >= ?",
                (fingerprint, time.time() - VALID_S),
            ).fetchone()
            serial = approved() if fresh else None
            if serial is None:
                return False
            used = db.execute("INSERT OR IGNORE INTO used (serial) VALUES (?)", (serial,))
            return used.rowcount == 1

    def count_records(self, source: str, number: int, most: int) -> bool:
        """Add to what this source gave out in this session. False, and not added, above `most`."""
        with self._writing() as db:
            row = db.execute(
                "SELECT total FROM records WHERE session = ? AND source = ?",
                (self._session, source),
            ).fetchone()
            total = (row[0] if row else 0) + number
            if total > most:
                return False
            db.execute(
                "INSERT OR REPLACE INTO records (session, source, total) VALUES (?, ?, ?)",
                (self._session, source, total),
            )
            return True

    def start_afresh(self) -> None:
        """A new chat: what waited belongs to the old one."""
        if self._path.exists():
            with self._writing() as db:
                db.execute("DELETE FROM held WHERE session = ?", (self._session,))
                db.execute("DELETE FROM records WHERE session = ?", (self._session,))

    @contextmanager
    def _writing(self) -> Iterator[sqlite3.Connection]:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        os.close(os.open(self._path, os.O_CREAT | os.O_RDWR, 0o600))
        with closing(sqlite3.connect(self._path, timeout=WAIT_S, isolation_level=None)) as db:
            db.execute("PRAGMA secure_delete = ON")  # a deleted text is also gone from the file
            if not db.execute("SELECT 1 FROM sqlite_master WHERE name = 'records'").fetchone():
                db.executescript(_DDL)
            db.execute("BEGIN IMMEDIATE")
            yield db
            db.execute("COMMIT")
