"""What CIM saw but has not saved yet, kept on disk (T-09, ADR-011).

The proxy forwards a call at once and saves it a moment later. If CIM is stopped in between,
the call would be forgotten. So every event is first written here, one JSON line each, and the
file is deleted once everything in it is in the store. A file that is still there when no
running session owns it holds records that were never saved; the next session saves them.

This module only knows files. It never sees an argument value: the caller hands it events that
hold shapes and digests, the same things the store keeps.

Layout, beside the store (``<store>.run/journal/``), three files per session:

- ``<id>.jsonl`` the events, only ever added to
- ``<id>.done``  the number of the last event that is safely in the store
- ``<id>.lock``  locked for as long as the session lives; the system drops the lock when the
  process dies, however it dies, so no process number has to be trusted
"""

from __future__ import annotations

import json
import os
import sys
import threading
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from types import TracebackType
from typing import Any, Self

from cim.mcp.runtime import run_dir

_BINARY = getattr(os, "O_BINARY", 0)  # Windows would otherwise turn \n into \r\n

if sys.platform == "win32":
    import msvcrt

    def _lock(fd: int) -> None:
        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
else:
    import fcntl

    def _lock(fd: int) -> None:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)


def journal_dir(store: Path) -> Path:
    return run_dir(store) / "journal"


@dataclass(frozen=True)
class Entry:
    """One event as it was written."""

    number: int
    ts: str
    source: dict[str, str]
    session: str
    kind: str
    event: dict[str, Any]
    call: int | None  # the call's number in its session, for a call
    open: bool  # True: the call was sent, and no reply had been seen yet


class _FileLock:
    def __init__(self, path: Path) -> None:
        self._path = path
        self._fd: int | None = None

    def acquire(self) -> bool:
        """Take the lock without waiting. False when another session holds it."""
        fd = os.open(self._path, os.O_CREAT | os.O_RDWR | _BINARY, 0o600)
        try:
            _lock(fd)
        except OSError:
            os.close(fd)
            return False
        self._fd = fd
        return True

    def release(self) -> None:
        if self._fd is not None:
            os.close(self._fd)  # closing the file drops the lock
            self._fd = None


class Journal:
    """The file of one running session. Safe to use from several threads."""

    def __init__(self, store: Path) -> None:
        folder = journal_dir(store)
        folder.mkdir(parents=True, exist_ok=True)
        self._path = folder / f"{uuid.uuid4().hex}.jsonl"
        self._guard = threading.Lock()
        self._number = 0
        self._torn = False  # the last line was cut short, so the next must start a new one
        # The lock comes first: a file without a lock would look like a dead session's.
        self._owner = _FileLock(self._path.with_suffix(".lock"))
        if not self._owner.acquire():
            raise OSError(f"cannot lock {self._path}")
        flags = os.O_CREAT | os.O_WRONLY | _BINARY
        self._events = os.open(self._path, flags | os.O_APPEND | os.O_EXCL, 0o600)
        self._done = os.open(self._path.with_suffix(".done"), flags, 0o600)

    def append(
        self,
        *,
        ts: str,
        source: dict[str, str],
        session: str,
        kind: str,
        event: dict[str, Any],
        call: int | None = None,
        open: bool = False,  # noqa: A002 — the word the file format uses
    ) -> int:
        """Write one event and return its number. Raises OSError when it cannot be written."""
        with self._guard:
            number = self._number + 1
            entry = {
                "n": number,
                "ts": ts,
                "source": source,
                "session": session,
                "kind": kind,
                "call": call,
                "open": open,
                "event": event,
            }
            line = (json.dumps(entry, separators=(",", ":")) + "\n").encode("ascii")
            # Straight to the system in one piece: nothing waits in this process's memory,
            # so nothing is lost when the process is killed.
            if self._torn:
                line = b"\n" + line
            self._torn = os.write(self._events, line) != len(line)
            if self._torn:
                raise OSError("the journal line was cut short")
            self._number = number
            return number

    def mark_saved(self, number: int) -> None:
        """Everything up to this number is in the store."""
        with self._guard:
            os.lseek(self._done, 0, os.SEEK_SET)
            os.write(self._done, b"%020d" % number)

    def close(self, *, keep: bool) -> None:
        """End the session. ``keep`` leaves the file for the next one to save."""
        with self._guard:
            os.close(self._events)
            os.close(self._done)
            if not keep:
                _remove(self._path)
            self._owner.release()
            if not keep:
                self._path.with_suffix(".lock").unlink(missing_ok=True)


class Leftover:
    """The file of a session that ended without saving everything. Use it in a ``with``."""

    def __init__(self, path: Path, owner: _FileLock) -> None:
        self._path = path
        self._owner = owner
        self.unreadable = 0  # lines that are not a whole event, such as a torn last line
        self._entries = self._read()

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        trace: TracebackType | None,
    ) -> None:
        self._owner.release()

    def unsaved(self) -> list[Entry]:
        """What the store may not have, oldest first.

        A call that was sent counts only when its finished form was never written: then no
        reply had been seen when CIM stopped.
        """
        try:
            done = int(self._path.with_suffix(".done").read_bytes() or b"0")
        except (OSError, ValueError):
            done = 0  # unknown: offer everything, the caller skips calls it already has
        finished = {(e.session, e.call) for e in self._entries if e.call is not None and not e.open}
        return [
            entry
            for entry in self._entries
            if ((entry.session, entry.call) not in finished if entry.open else entry.number > done)
        ]

    def remove(self) -> None:
        _remove(self._path)
        self._owner.release()
        self._path.with_suffix(".lock").unlink(missing_ok=True)

    def _read(self) -> list[Entry]:
        entries: list[Entry] = []
        for line in self._path.read_bytes().splitlines():
            try:
                raw = json.loads(line)
                entries.append(
                    Entry(
                        number=int(raw["n"]),
                        ts=str(raw["ts"]),
                        source={str(k): str(v) for k, v in raw["source"].items()},
                        session=str(raw["session"]),
                        kind=str(raw["kind"]),
                        event=dict(raw["event"]),
                        call=None if raw["call"] is None else int(raw["call"]),
                        open=bool(raw["open"]),
                    )
                )
            except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
                self.unreadable += 1
        return entries


def leftovers(store: Path) -> Iterator[Leftover]:
    """Each file that no running session owns. Close one before asking for the next."""
    folder = journal_dir(store)
    if not folder.is_dir():
        return
    for path in sorted(folder.glob("*.jsonl"), key=_age):
        owner = _FileLock(path.with_suffix(".lock"))
        if not owner.acquire():
            continue
        if not path.exists():  # another session saved and removed it a moment ago
            owner.release()
            path.with_suffix(".lock").unlink(missing_ok=True)
            continue
        try:
            leftover = Leftover(path, owner)
        except OSError:
            owner.release()
            continue
        yield leftover


def waiting(store: Path) -> int:
    """How many records are still waiting to be saved. Changes nothing."""
    count = 0
    try:
        for leftover in leftovers(store):
            with leftover:
                count += len(leftover.unsaved()) + leftover.unreadable
    except OSError:
        return count  # a folder we may not write to: nothing more can be said
    return count


def _age(path: Path) -> tuple[int, str]:
    try:
        return (path.stat().st_mtime_ns, path.name)
    except OSError:
        return (0, path.name)


def _remove(path: Path) -> None:
    # The events go first: without them the other two files mean nothing.
    path.unlink(missing_ok=True)
    path.with_suffix(".done").unlink(missing_ok=True)
