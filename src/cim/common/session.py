"""The session mark: private data was read, so sending needs care (T-24, ADR-013).

An agent uses several CIM processes at once: a proxy per server, the gateway, the agent hook,
the skill runner. When one of them sees private data, all of them must know. The mark is in
`<store>.run/session.sqlite`, and nothing is kept back in memory. Two rules make it work:

- `mark` returns before the private data is handed to the agent;
- `read` is called for every action that may send, just before it goes out.

The agent cannot send what it has not received, so any send that carries the data starts after
the mark is on disk.

**When it ends:** only when `end` is called. It does not end by itself when the processes stop,
because an agent can restart its servers and still remember what it read.

**When it cannot be read:** the session counts as marked.

**Which session:** `CIM_SESSION`, or "default". An MCP client does not tell its servers which
chat they belong to, so without that variable everything on one store shares one session.
"""

from __future__ import annotations

import os
import re
import sqlite3
import threading
import uuid
from collections.abc import Iterator, Mapping
from contextlib import closing, contextmanager
from dataclasses import dataclass
from pathlib import Path

from cim.common.runtime import run_dir, utc_now
from cim.common.schema.policy import SubjectKind
from cim.common.schema.session import Mark

SESSION_ENV = "CIM_SESSION"
DEFAULT_SESSION = "default"
WAIT_S = 5.0  # how long to wait for another process that is writing

_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")
_DDL = """
CREATE TABLE IF NOT EXISTS event (
    n INTEGER PRIMARY KEY AUTOINCREMENT,
    id TEXT NOT NULL,
    session TEXT NOT NULL,
    ended INTEGER NOT NULL,
    ts TEXT NOT NULL,
    kind TEXT,
    name TEXT,
    tool TEXT,
    rule TEXT
)
"""
# A source is listed once, however often it reads. This note changes each time, so that a
# second read after the user looked at the page is not wiped out by "start afresh".
_DDL_LATEST = "CREATE TABLE IF NOT EXISTS latest (session TEXT PRIMARY KEY, id TEXT NOT NULL)"


class SessionError(RuntimeError):
    """The mark could not be written. The caller must not hand over the private data."""


@dataclass(frozen=True)
class SessionState:
    """What is known about the session at one moment."""

    marks: tuple[Mark, ...] = ()
    problem: str | None = None  # why the mark could not be trusted
    latest: str | None = None  # a new random name at each private read

    @property
    def marked(self) -> bool:
        return bool(self.marks) or self.problem is not None


@dataclass(frozen=True)
class SessionView:
    """One session on this store, for a page that only shows it."""

    marks: tuple[Mark, ...]  # since it last started afresh
    ended: str | None  # when it last started afresh


@dataclass(frozen=True)
class SessionPeriod:
    """One chat of a session: what was read between two fresh starts."""

    marks: tuple[Mark, ...]
    started: str | None  # None: nobody had started afresh before it
    ended: str | None  # None: it is the current one


def session_name(env: Mapping[str, str] | None = None) -> str:
    name = (os.environ if env is None else env).get(SESSION_ENV, "").strip() or DEFAULT_SESSION
    if _NAME.fullmatch(name) is None:
        raise ValueError(f"{SESSION_ENV}: use letters, digits, '.', '_' and '-' only")
    return name


def marks_path(store: Path) -> Path:
    return run_dir(store) / "session.sqlite"


def every_session(store: Path) -> tuple[SessionView, ...]:
    """All sessions of this store, whatever CIM_SESSION says here. Changes nothing.

    Raises SessionError when the marks cannot be read.
    """
    path = marks_path(store)
    if not path.is_file():
        return ()
    marks: dict[str, list[Mark]] = {}
    ended: dict[str, str] = {}
    try:
        uri = f"{path.absolute().as_uri()}?mode=ro"
        with closing(sqlite3.connect(uri, uri=True, timeout=WAIT_S)) as db:
            if db.execute("SELECT count(*) FROM sqlite_master").fetchone()[0] == 0:
                return ()  # another process has created the file but not yet the table
            rows = db.execute(
                "SELECT session, ended, ts, kind, name, tool, rule FROM event ORDER BY n"
            ).fetchall()
        for session, end, ts, kind, name, tool, rule in rows:
            if end:
                marks[session], ended[session] = [], ts
            else:
                mark = Mark(ts=ts, kind=kind, name=name, tool=tool, rule=rule)
                marks.setdefault(session, []).append(mark)
    except (sqlite3.Error, OSError, ValueError) as exc:
        raise SessionError(f"cannot read the session marks: {exc}") from exc
    return tuple(SessionView(tuple(found), ended.get(name)) for name, found in marks.items())


def periods(store: Path, session: str | None = None) -> tuple[SessionPeriod, ...]:
    """Every chat of this session, oldest first. The last one is the current one.

    Raises SessionError when the marks cannot be read.
    """
    name = session if session is not None else session_name()
    path = marks_path(store)
    if not path.is_file():
        return (SessionPeriod((), None, None),)
    found: list[SessionPeriod] = []
    marks: list[Mark] = []
    started: str | None = None
    try:
        with closing(sqlite3.connect(path, timeout=WAIT_S)) as db:
            rows = db.execute(
                "SELECT ended, ts, kind, name, tool, rule FROM event WHERE session = ? ORDER BY n",
                (name,),
            ).fetchall()
        for end, ts, kind, source, tool, rule in rows:
            if end:
                found.append(SessionPeriod(tuple(marks), started, ts))
                marks, started = [], ts
            else:
                marks.append(Mark(ts=ts, kind=kind, name=source, tool=tool, rule=rule))
    except (sqlite3.Error, ValueError) as exc:
        raise SessionError(f"cannot read the session marks: {exc}") from exc
    return (*found, SessionPeriod(tuple(marks), started, None))


class SessionMark:
    """One process's view of the shared mark. Safe to use from several threads."""

    def __init__(self, store: Path, session: str | None = None) -> None:
        self.session = session_name({SESSION_ENV: session} if session is not None else None)
        self._path = marks_path(store)
        self._guard = threading.Lock()
        self._was_marked = False
        self._last_end: str | None = None  # the last ending known when it was marked

    def mark(self, kind: SubjectKind, name: str, *, rule: str, tool: str | None = None) -> None:
        """Mark the session. `rule` names what noticed it, never the data itself.

        Raises SessionError when the mark is not safely written.
        """
        mark = Mark(ts=utc_now(), kind=kind, name=name, tool=tool, rule=rule)
        with self._guard:
            try:
                with self._writing() as db:
                    last_end, marks = self._current(db)
                    known = any(_source(mark) == _source(old) for old in marks)
                    if not known:
                        self._add(db, mark)
                        self._note_latest(db)
                if known:
                    # The mark is on disk already, so this need not wait for the disk.
                    with self._writing(wait_for_disk=False) as db:
                        self._note_latest(db)
            except (sqlite3.Error, OSError, ValueError) as exc:
                raise SessionError(f"cannot mark the session: {exc}") from exc
            self._was_marked = True
            self._last_end = last_end

    def read(self) -> SessionState:
        """The mark as it is now, from disk. Never raises."""
        with self._guard:
            try:
                last_end, marks, latest = self._look()
            except (sqlite3.Error, OSError, ValueError) as exc:
                return SessionState(problem=f"cannot read the session mark: {exc}")
            if marks:
                self._was_marked = True
                self._last_end = last_end
            elif self._was_marked:
                if last_end == self._last_end:
                    return SessionState(problem="the session mark disappeared")
                self._was_marked = False
            return SessionState(marks, latest=latest)

    def end(self, seen: SessionState | None = None) -> None:
        """Start afresh. For the user or the start of a new chat, never for a tool's request.

        `seen` is what the user was shown. When private data was read since then, nothing ends
        and SessionError is raised. Both happen in one step, so no read can slip in between.
        """
        with self._guard:
            try:
                with self._writing() as db:
                    if seen is not None and seen.problem is None:
                        now = SessionState(self._current(db)[1], latest=self._latest(db))
                        if now != seen:
                            raise SessionError("more private data was read in the meantime")
                    self._add(db, None)
            except (sqlite3.Error, OSError, ValueError) as exc:
                raise SessionError(f"cannot end the session: {exc}") from exc
            self._was_marked = False

    def _look(self) -> tuple[str | None, tuple[Mark, ...], str | None]:
        # A new connection each time: a kept one would go on reading a file that was replaced.
        try:
            self._path.stat()
        except FileNotFoundError:
            return None, (), None  # nothing on this store was ever marked
        uri = f"{self._path.absolute().as_uri()}?mode=ro"
        with closing(sqlite3.connect(uri, uri=True, timeout=WAIT_S)) as db:
            latest = self._latest(db)  # first: a read in between then only looks newer
            return *self._current(db), latest

    def _latest(self, db: sqlite3.Connection) -> str | None:
        try:
            row = db.execute("SELECT id FROM latest WHERE session = ?", (self.session,)).fetchone()
        except sqlite3.OperationalError:
            named = "SELECT count(*) FROM sqlite_master WHERE name = 'latest'"
            if db.execute(named).fetchone()[0] == 0:
                return None  # written by an older CIM
            raise
        return row[0] if row else None

    def _note_latest(self, db: sqlite3.Connection) -> None:
        db.execute(
            "INSERT OR REPLACE INTO latest (session, id) VALUES (?, ?)",
            (self.session, uuid.uuid4().hex),
        )

    @contextmanager
    def _writing(self, *, wait_for_disk: bool = True) -> Iterator[sqlite3.Connection]:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        # Created here first, so that only this user can read it.
        os.close(os.open(self._path, os.O_CREAT | os.O_RDWR, 0o600))
        with closing(sqlite3.connect(self._path, timeout=WAIT_S, isolation_level=None)) as db:
            if not wait_for_disk:
                db.execute("PRAGMA synchronous = OFF")
            db.execute("BEGIN IMMEDIATE")
            db.execute(_DDL)
            db.execute(_DDL_LATEST)
            yield db
            db.execute("COMMIT")  # not reached after an error; closing then undoes it all

    def _current(self, db: sqlite3.Connection) -> tuple[str | None, tuple[Mark, ...]]:
        """The last ending, and every mark after it. One statement, so one moment in time."""
        try:
            rows = db.execute(
                "SELECT id, ended, ts, kind, name, tool, rule FROM event WHERE session = :session"
                " AND n >= (SELECT coalesce(max(n), 0) FROM event"
                " WHERE session = :session AND ended)"
                " ORDER BY n",
                {"session": self.session},
            ).fetchall()
        except sqlite3.OperationalError:
            if db.execute("SELECT count(*) FROM sqlite_master").fetchone()[0] == 0:
                return None, ()  # another process has created the file but not yet the table
            raise
        last_end = rows.pop(0)[0] if rows and rows[0][1] else None
        return last_end, tuple(
            Mark(ts=ts, kind=kind, name=name, tool=tool, rule=rule)
            for _, _, ts, kind, name, tool, rule in rows
        )

    def _add(self, db: sqlite3.Connection, mark: Mark | None) -> None:
        source = (None,) * 4 if mark is None else _source(mark)
        db.execute(
            "INSERT INTO event (id, session, ended, ts, kind, name, tool, rule)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (uuid.uuid4().hex, self.session, mark is None, utc_now(), *source),
        )


def _source(mark: Mark) -> tuple[str, str, str | None, str]:
    return (mark.kind, mark.name, mark.tool, mark.rule)
