"""SQLite WAL baseline store. Append-only API; historical rows are never rewritten (T-06).

Several processes may append to one store (the MCP proxy, the skills watcher, a CLI sweep).
Every append therefore runs inside a write transaction that is opened with BEGIN IMMEDIATE,
and the chain tip is read inside that transaction. A second writer waits its turn instead of
chaining from a tip that is no longer the last record.

Hash version (ADR-006): new stores write ``store_meta.hash_version = 2``. Stores without
that key are version 1 — ``verify_chain`` still works; ``append_record`` refuses so one
chain never mixes formulas. No migration.

A store that has some of its tables but not all has been damaged. Opening it raises
``sqlite3.DatabaseError`` instead of quietly making a new, empty table (ADR-011).
"""

from __future__ import annotations

import re
import sqlite3
import time
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Self

from cim.common.chain import (
    GENESIS_HASH,
    HASH_V1,
    HASH_V2,
    compute_record_hash,
    compute_record_hash_v1,
)
from cim.common.schema.canonical import canonical_json
from cim.common.store.turn import pause, turn

_TS = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
_TS_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
BUSY_TIMEOUT_S = 30.0  # how long one writer waits for another before giving up
_TABLES = frozenset({"artefact", "record", "store_meta"})
_ALWAYS = ("artefact", "record")  # store_meta came with hash v2, so an old store may lack it
_KINDS = frozenset({"artefact", "integrity", "behaviour", "alert"})

_DDL = (
    """
    CREATE TABLE IF NOT EXISTS artefact (
        id INTEGER PRIMARY KEY,
        type TEXT NOT NULL,
        name TEXT NOT NULL,
        origin TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS record (
        id INTEGER PRIMARY KEY,
        artefact_id INTEGER NOT NULL,
        kind TEXT NOT NULL,
        payload TEXT NOT NULL,
        prev_hash TEXT NOT NULL,
        record_hash TEXT NOT NULL,
        ts TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS store_meta (
        key TEXT PRIMARY KEY,
        value TEXT NOT NULL
    )
    """,
)


@dataclass(frozen=True)
class StoredRecord:
    """One row of the log, in chain order. Read-only view; rows are never updated."""

    id: int
    artefact_id: int
    kind: str
    payload: str
    ts: str


@dataclass(frozen=True)
class StoredArtefact:
    """One artefact row. Under hash v2 the chain covers it (ADR-006)."""

    id: int
    type: str
    name: str
    origin: str


@dataclass(frozen=True)
class ChainStatus:
    """Result of recomputing the hash chain from stored rows."""

    ok: bool
    count: int
    broken_at: int | None
    reason: str
    tip: str = GENESIS_HASH  # hash of the last record that verified; genesis if none did
    hash_version: int = HASH_V2


class BaselineStore:
    """Append-only artefact and event log with a hash-chained record table."""

    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)
        # isolation_level=None: transactions are opened and closed here, explicitly, so that
        # reading the tip and inserting the next record are one locked step.
        self._conn = sqlite3.connect(self.path, timeout=BUSY_TIMEOUT_S, isolation_level=None)
        self._conn.row_factory = sqlite3.Row
        self._tip: str | None = None  # only trusted while this handle holds the write lock
        try:
            self._use_wal()
            self._open_tables()
            self._hash_version = self._bootstrap_hash_version()
        except BaseException:
            self._conn.close()  # nobody else has this handle, so nobody else could close it
            raise

    @property
    def hash_version(self) -> int:
        """1 = legacy formula (verify-only); 2 = ADR-006 (append allowed)."""
        return self._hash_version

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    @contextmanager
    def transaction(self) -> Iterator[None]:
        """Group several appends into one commit. Still append-only.

        The write lock is held for the whole block, so other writers wait until it ends.
        Nested blocks join the outer one. An exception rolls everything in the block back.
        """
        if self._conn.in_transaction:
            yield  # joined: the outermost block commits or rolls back
            return
        self._begin()
        self._tip = None
        try:
            yield
            self._conn.commit()
        except BaseException:
            # Also after a failed commit: a block left open would take in every later save.
            self._conn.rollback()
            raise
        finally:
            self._tip = None

    @property
    def in_transaction(self) -> bool:
        """False inside ``transaction()`` when SQLite undid the block itself (a full disk)."""
        return self._conn.in_transaction

    def _begin(self) -> None:
        """Take the write lock, waiting for other writers for up to ``BUSY_TIMEOUT_S``.

        SQLite's own waiting looks only every 0.1 s and serves nobody in turn, so a writer
        could miss every gap between others that never pause. Whoever waits next therefore
        holds the turn (see ``turn``): a writer that has just saved cannot jump ahead of it.
        The turn is given back as soon as the write lock is taken.
        """
        deadline = time.monotonic() + BUSY_TIMEOUT_S
        self._conn.execute("PRAGMA busy_timeout = 0")
        try:
            with turn(self.path, deadline):
                while True:
                    try:
                        self._conn.execute("BEGIN IMMEDIATE")
                        return
                    except sqlite3.OperationalError as exc:
                        if exc.sqlite_errorcode & 0xFF != sqlite3.SQLITE_BUSY:
                            raise
                        if time.monotonic() >= deadline:
                            raise
                    pause()
        finally:
            self._conn.execute(f"PRAGMA busy_timeout = {int(BUSY_TIMEOUT_S * 1000)}")

    def write_derived(self, sql: str, values: Sequence[str | int] = ()) -> None:
        """Write to a table of derived data beside the chain, inside ``transaction()``."""
        if not self._conn.in_transaction:
            raise RuntimeError("derived data is written inside a transaction")
        self._conn.execute(sql, values)

    def append_artefact(self, artefact_type: str, name: str, origin: str) -> int:
        """Insert one artefact row and return its id."""
        if not artefact_type or not name or not origin:
            raise ValueError("artefact type, name, and origin must be non-empty")
        with self.transaction():
            cursor = self._conn.execute(
                "INSERT INTO artefact (type, name, origin) VALUES (?, ?, ?)",
                (artefact_type, name, origin),
            )
        if cursor.lastrowid is None:
            raise RuntimeError("SQLite did not assign an artefact id")
        return int(cursor.lastrowid)

    def find_artefact(self, artefact_type: str, name: str, origin: str) -> int | None:
        """Id of the first artefact row with this type, name and origin, or None."""
        row = self._conn.execute(
            """
            SELECT id FROM artefact
            WHERE type = ? AND name = ? AND origin = ? ORDER BY id LIMIT 1
            """,
            (artefact_type, name, origin),
        ).fetchone()
        return None if row is None else int(row["id"])

    def get_or_create_artefact(self, artefact_type: str, name: str, origin: str) -> int:
        """Return the existing artefact row for this type, name and origin, or insert one.

        Lets a collector that restarts keep writing under the same artefact instead of
        adding a new row per session. Nothing existing is changed.
        """
        with self.transaction():  # look-up and insert are one locked step
            found = self.find_artefact(artefact_type, name, origin)
            if found is not None:
                return found
            return self.append_artefact(artefact_type, name, origin)

    def append_record(
        self,
        artefact_id: int,
        kind: str,
        payload: dict[str, Any],
        ts: str,
    ) -> int:
        """Append one hash-chained record. Payload is stored as canonical JSON."""
        if self._hash_version != HASH_V2:
            raise ValueError(
                "this store uses hash v1 (ts and artefacts not covered); "
                "create a new store to append (ADR-006)"
            )
        if kind not in _KINDS:
            raise ValueError(f"unknown record kind: {kind}")
        if _TS.fullmatch(ts) is None:
            raise ValueError(f"timestamp must be UTC Zulu seconds: {ts}")
        try:
            datetime.strptime(ts, _TS_FORMAT)
        except ValueError:
            raise ValueError(f"timestamp is not a real date and time: {ts}") from None
        encoded = canonical_json(payload)
        with self.transaction():
            artefact = self._conn.execute(
                "SELECT type, name, origin FROM artefact WHERE id = ?",
                (artefact_id,),
            ).fetchone()
            if artefact is None:
                raise ValueError(f"unknown artefact id: {artefact_id}")
            prev_hash = self._tip_hash()
            record_hash = compute_record_hash(
                prev_hash,
                kind,
                encoded,
                artefact_id=artefact_id,
                artefact_type=str(artefact["type"]),
                artefact_name=str(artefact["name"]),
                artefact_origin=str(artefact["origin"]),
                ts=ts,
            )
            cursor = self._conn.execute(
                """
                INSERT INTO record (artefact_id, kind, payload, prev_hash, record_hash, ts)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (artefact_id, kind, encoded, prev_hash, record_hash, ts),
            )
            self._tip = record_hash
        if cursor.lastrowid is None:
            raise RuntimeError("SQLite did not assign a record id")
        return int(cursor.lastrowid)

    def verify_chain(self) -> ChainStatus:
        """Recompute every record hash. An edited or deleted historical row fails."""
        verify = self._verify_v1 if self._hash_version == HASH_V1 else self._verify_v2
        if self._conn.in_transaction:
            return verify()
        # One read transaction: the rows and their count come from the same moment, even
        # while another process is appending.
        self._conn.execute("BEGIN")
        try:
            return verify()
        finally:
            self._conn.rollback()

    def read_artefacts(self) -> list[StoredArtefact]:
        """Return every artefact row by id. Does not modify the store."""
        rows = self._conn.execute("SELECT id, type, name, origin FROM artefact ORDER BY id")
        return [
            StoredArtefact(
                id=int(row["id"]),
                type=str(row["type"]),
                name=str(row["name"]),
                origin=str(row["origin"]),
            )
            for row in rows.fetchall()
        ]

    def read_records(self, *, containing: Sequence[str] = ()) -> list[StoredRecord]:
        """Return every record in chain order. Does not modify the store.

        `containing`: only records whose payload has all of these texts, which is much faster
        in a long store than reading each payload. The caller still checks what it gets.
        """
        only = " AND ".join("instr(payload, ?) > 0" for _ in containing)
        rows = self._conn.execute(
            "SELECT id, artefact_id, kind, payload, ts FROM record"
            + (f" WHERE {only}" if only else "")
            + " ORDER BY id",
            tuple(containing),
        ).fetchall()
        return [
            StoredRecord(
                id=int(row["id"]),
                artefact_id=int(row["artefact_id"]),
                kind=str(row["kind"]),
                payload=str(row["payload"]),
                ts=str(row["ts"]),
            )
            for row in rows
        ]

    def _use_wal(self) -> None:
        """Switch to WAL. SQLite does not wait its turn for this one, so we do."""
        deadline = time.monotonic() + BUSY_TIMEOUT_S
        while True:
            try:
                mode = self._conn.execute("PRAGMA journal_mode=WAL").fetchone()
                break
            except sqlite3.OperationalError as exc:
                if "locked" not in str(exc) or time.monotonic() > deadline:
                    raise
                time.sleep(0.01)
        if mode is None or str(mode[0]).lower() != "wal":
            raise RuntimeError("SQLite refused WAL mode")

    def _tables(self) -> frozenset[str]:
        rows = self._conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        return _TABLES & {str(row["name"]) for row in rows}

    def _open_tables(self) -> None:
        """Make the tables of a new store. Refuse a store that has lost one of them."""
        if self._tables() == _TABLES:
            return
        # One locked step: whoever comes second finds a whole store, never a half-made one.
        with self.transaction():
            have = self._tables()
            missing = [name for name in _ALWAYS if name not in have]
            if have and missing:
                raise sqlite3.DatabaseError(f"table is missing: {', '.join(missing)}")
            for statement in _DDL:
                self._conn.execute(statement)
            self._bootstrap_hash_version()

    def _bootstrap_hash_version(self) -> int:
        """New empty stores become v2; stores with records and no meta stay v1."""
        row = self._conn.execute(
            "SELECT value FROM store_meta WHERE key = 'hash_version'"
        ).fetchone()
        if row is not None:
            return int(row["value"])
        count_row = self._conn.execute("SELECT COUNT(*) AS n FROM record").fetchone()
        count = 0 if count_row is None else int(count_row["n"])
        if count == 0:
            with self.transaction():
                self._conn.execute(
                    "INSERT OR IGNORE INTO store_meta (key, value) VALUES ('hash_version', ?)",
                    (str(HASH_V2),),
                )
            return HASH_V2
        return HASH_V1

    def _tip_hash(self) -> str:
        """Hash of the last record. Call only while holding the write lock."""
        if self._tip is None:
            row = self._conn.execute(
                "SELECT record_hash FROM record ORDER BY id DESC LIMIT 1"
            ).fetchone()
            self._tip = GENESIS_HASH if row is None else str(row["record_hash"])
        return self._tip

    def _verify_v1(self) -> ChainStatus:
        rows = self._conn.execute(
            "SELECT id, kind, payload, prev_hash, record_hash FROM record ORDER BY id"
        ).fetchall()
        prev = GENESIS_HASH
        expected_id = 1
        for row in rows:
            record_id = int(row["id"])
            if record_id != expected_id:
                return ChainStatus(
                    ok=False,
                    count=len(rows),
                    broken_at=record_id,
                    reason=f"missing record id {expected_id}",
                    tip=prev,
                    hash_version=HASH_V1,
                )
            kind = str(row["kind"])
            payload = str(row["payload"])
            stored_prev = str(row["prev_hash"])
            stored_hash = str(row["record_hash"])
            if stored_prev != prev:
                return ChainStatus(
                    ok=False,
                    count=len(rows),
                    broken_at=record_id,
                    reason="prev_hash does not match the previous record",
                    tip=prev,
                    hash_version=HASH_V1,
                )
            expected = compute_record_hash_v1(prev, kind, payload)
            if stored_hash != expected:
                return ChainStatus(
                    ok=False,
                    count=len(rows),
                    broken_at=record_id,
                    reason="record_hash does not match the stored payload",
                    tip=prev,
                    hash_version=HASH_V1,
                )
            prev = stored_hash
            expected_id += 1
        return ChainStatus(
            ok=True,
            count=len(rows),
            broken_at=None,
            reason="ok (hash v1: ts and artefacts not covered)",
            tip=prev,
            hash_version=HASH_V1,
        )

    def _verify_v2(self) -> ChainStatus:
        rows = self._conn.execute(
            """
            SELECT r.id, r.artefact_id, r.kind, r.payload, r.prev_hash, r.record_hash, r.ts,
                   a.type AS artefact_type, a.name AS artefact_name, a.origin AS artefact_origin
            FROM record AS r
            JOIN artefact AS a ON a.id = r.artefact_id
            ORDER BY r.id
            """
        ).fetchall()
        # Count without join so a missing artefact still surfaces as a break.
        total = self._conn.execute("SELECT COUNT(*) AS n FROM record").fetchone()
        total_n = 0 if total is None else int(total["n"])
        if total_n != len(rows):
            return ChainStatus(
                ok=False,
                count=total_n,
                broken_at=None,
                reason="record references a missing artefact row",
                tip=GENESIS_HASH,
                hash_version=HASH_V2,
            )
        prev = GENESIS_HASH
        expected_id = 1
        for row in rows:
            record_id = int(row["id"])
            if record_id != expected_id:
                return ChainStatus(
                    ok=False,
                    count=len(rows),
                    broken_at=record_id,
                    reason=f"missing record id {expected_id}",
                    tip=prev,
                    hash_version=HASH_V2,
                )
            kind = str(row["kind"])
            payload = str(row["payload"])
            stored_prev = str(row["prev_hash"])
            stored_hash = str(row["record_hash"])
            if stored_prev != prev:
                return ChainStatus(
                    ok=False,
                    count=len(rows),
                    broken_at=record_id,
                    reason="prev_hash does not match the previous record",
                    tip=prev,
                    hash_version=HASH_V2,
                )
            expected = compute_record_hash(
                prev,
                kind,
                payload,
                artefact_id=int(row["artefact_id"]),
                artefact_type=str(row["artefact_type"]),
                artefact_name=str(row["artefact_name"]),
                artefact_origin=str(row["artefact_origin"]),
                ts=str(row["ts"]),
            )
            if stored_hash != expected:
                return ChainStatus(
                    ok=False,
                    count=len(rows),
                    broken_at=record_id,
                    reason="record_hash does not match the stored payload",
                    tip=prev,
                    hash_version=HASH_V2,
                )
            prev = stored_hash
            expected_id += 1
        return ChainStatus(
            ok=True,
            count=len(rows),
            broken_at=None,
            reason="ok",
            tip=prev,
            hash_version=HASH_V2,
        )
