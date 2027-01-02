"""Files written after private data was read (T-24, ADR-014).

In the December 2026 study the secret did not go straight to the internet. The agent wrote it
into a report first. The session mark covers that while the session lasts. This list covers a
later session that opens the report: reading a listed file marks that session too.

Only the names of files are kept, in `<store>.run/carried.sqlite`.
"""

from __future__ import annotations

import os
import sqlite3
from collections.abc import Iterable
from contextlib import closing
from pathlib import Path

from cim.common.runtime import run_dir

WAIT_S = 5.0


class CarriedFiles:
    def __init__(self, store: Path) -> None:
        self._path = run_dir(store) / "carried.sqlite"

    def add(self, paths: Iterable[str]) -> None:
        """Raises OSError or sqlite3.Error when the list cannot be written."""
        self._path.parent.mkdir(parents=True, exist_ok=True)
        os.close(os.open(self._path, os.O_CREAT | os.O_RDWR, 0o600))
        with closing(sqlite3.connect(self._path, timeout=WAIT_S)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS carried (path TEXT PRIMARY KEY)")
            db.executemany(
                "INSERT OR IGNORE INTO carried (path) VALUES (?)",
                [(_real(path),) for path in paths],
            )

    def first(self, paths: Iterable[str]) -> str | None:
        """The first of these files that is on the list. Raises like `add`."""
        if not self._path.exists():
            return None
        with closing(sqlite3.connect(self._path, timeout=WAIT_S)) as db:
            for path in paths:
                found = db.execute("SELECT 1 FROM carried WHERE path = ?", (_real(path),))
                if found.fetchone():
                    return path
        return None

    def inside(self, folder: str) -> list[str]:
        """The files on the list that are in this folder and still exist. Raises like `add`."""
        start = _real(folder).rstrip(os.sep) + os.sep
        return [path for path in self.every() if path.startswith(start)]

    def every(self) -> list[str]:
        """All files on the list that still exist. Raises like `add`."""
        if not self._path.exists():
            return []
        with closing(sqlite3.connect(self._path, timeout=WAIT_S)) as db:
            rows = db.execute("SELECT path FROM carried ORDER BY path").fetchall()
        return [path for (path,) in rows if os.path.exists(path)]

    def forget(self, paths: Iterable[str]) -> None:
        """For the user only: these files hold nothing private. Raises like `add`."""
        if self._path.exists():
            with closing(sqlite3.connect(self._path, timeout=WAIT_S)) as db, db:
                db.executemany("DELETE FROM carried WHERE path = ?", [(path,) for path in paths])


def _real(path: str) -> str:
    return os.path.normcase(os.path.realpath(path))
