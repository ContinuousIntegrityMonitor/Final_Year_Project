"""A queue for the writers of one store: whoever waits next holds the turn.

SQLite hands its write lock to whoever asks at the right moment. A program that has just saved
can ask again at once, so another one that only looks now and then may wait for many turns.
With a second lock on a small file beside the store (`<store>.turn`), only one waiting program
at a time asks SQLite for the lock. One that has just saved must first get the turn, and so
cannot jump ahead of the program that has it.

The file is empty and is never deleted. The system releases the lock when a program ends, so
a killed program does not block the others. If the file cannot be used (a read-only folder,
another owner, a file system without locks), writers wait as they did without it.
"""

from __future__ import annotations

import errno
import os
import random
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

_HELD = (errno.EACCES, errno.EAGAIN, errno.EDEADLK)  # how systems say "somebody has it"

if sys.platform == "win32":
    import msvcrt

    def _lock(fd: int) -> None:
        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)

    def _unlock(fd: int) -> None:
        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
else:
    import fcntl

    def _lock(fd: int) -> None:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)

    def _unlock(fd: int) -> None:
        fcntl.flock(fd, fcntl.LOCK_UN)


def turn_path(store: Path) -> Path:
    return store.with_name(store.name + ".turn")


def pause() -> None:
    """Between two looks: often, and at irregular moments."""
    time.sleep(random.uniform(0.0005, 0.002))


@contextmanager
def turn(store: Path, deadline: float) -> Iterator[bool]:
    """Hold the turn for the block. Yields False when it could not be had.

    `deadline` is a `time.monotonic()` value. After it the block runs without the turn, so the
    caller's own last attempt decides what happens.
    """
    try:
        # A new descriptor each time: threads of one program then wait for each other too.
        fd = os.open(turn_path(store), os.O_RDWR | os.O_CREAT, 0o666)
    except OSError:
        yield False
        return
    try:
        held = _wait(fd, deadline)
        try:
            yield held
        finally:
            if held:
                _unlock(fd)
    finally:
        os.close(fd)


def _wait(fd: int, deadline: float) -> bool:
    while True:
        try:
            _lock(fd)
            return True
        except OSError as exc:
            if exc.errno not in _HELD:
                return False  # this file system has no such locks
        if time.monotonic() >= deadline:
            return False
        pause()
