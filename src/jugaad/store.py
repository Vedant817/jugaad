"""Durable SQLite store for JUGAAD programs, receipts and dispatch attempts.

The prototype runtime keeps idempotency keys and the audit log in memory only.
This store makes them durable: execution inserts the receipt and idempotency
key in one transaction *before* dispatch (an outbox-style seam), and every
dispatch attempt is recorded so a crash between insert and dispatch is
visible instead of silently lost or doubled.

Single-connection design guarded by a lock: correct for the hackathon scale
(one process, ThreadingHTTPServer). Swap for per-call connections / Postgres
before multi-process deployment.
"""
from __future__ import annotations

import json
import os
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

if os.name == "nt":
    import msvcrt
else:
    import fcntl


class StoreLockError(RuntimeError):
    """Raised when another writer already holds the SQLite store lock."""


class DuplicateKeyError(RuntimeError):
    """Raised on unique-constraint collision (receipt_id or idempotency_key)."""

_SCHEMA = """
CREATE TABLE IF NOT EXISTS programs (
    fingerprint TEXT PRIMARY KEY,
    schema_json TEXT NOT NULL,
    program_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS receipts (
    receipt_id TEXT PRIMARY KEY,
    fingerprint TEXT NOT NULL,
    idempotency_key TEXT UNIQUE,
    receipt_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS dispatch_attempts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    receipt_id TEXT NOT NULL,
    action_json TEXT NOT NULL,
    status TEXT NOT NULL,
    error TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_receipts_fp ON receipts(fingerprint);
CREATE INDEX IF NOT EXISTS idx_dispatch_receipt ON dispatch_attempts(receipt_id);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class Store:
    """SQLite-backed durable store. ``path=":memory:"`` works for tests.

    File-backed stores acquire a non-blocking OS-level single-writer lock
    (``<path>.lock``) for the lifetime of the store so a second writer process
    fails closed with :class:`StoreLockError` instead of racing on SQLite.
    """

    def __init__(self, path: str | Path = ":memory:", *, enforce_single_writer: bool = True):
        self.path = str(path)
        self._lock = threading.RLock()
        self._lock_fh: Any | None = None
        if enforce_single_writer and self.path != ":memory:":
            self._acquire_writer_lock()
        try:
            self._conn = sqlite3.connect(self.path, check_same_thread=False)
            self._conn.row_factory = sqlite3.Row
            with self._lock, self._conn:
                if self.path != ":memory:":
                    self._conn.execute("PRAGMA journal_mode=WAL")
                    self._conn.execute("PRAGMA busy_timeout=5000")
                self._conn.executescript(_SCHEMA)
        except Exception:
            self._release_writer_lock()
            raise

    def _acquire_writer_lock(self) -> None:
        lock_path = Path(f"{self.path}.lock")
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        fh = open(lock_path, "a+b")
        try:
            if os.name == "nt":
                fh.seek(0)
                if fh.seek(0, os.SEEK_END) == 0:
                    fh.write(b"1")
                    fh.flush()
                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            fh.close()
            raise StoreLockError(f"SQLite store {self.path!r} is already locked by another writer") from exc
        self._lock_fh = fh

    def _release_writer_lock(self) -> None:
        fh = self._lock_fh
        self._lock_fh = None
        if fh is None:
            return
        try:
            if os.name == "nt":
                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
        except OSError:
            pass
        finally:
            fh.close()

    def close(self) -> None:
        with self._lock:
            try:
                self._conn.close()
            finally:
                self._release_writer_lock()

    # -- programs -----------------------------------------------------------

    def put_program(self, fingerprint: str, schema: dict[str, Any], program: dict[str, Any]) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT OR IGNORE INTO programs (fingerprint, schema_json, program_json, created_at)"
                " VALUES (?, ?, ?, ?)",
                (fingerprint, json.dumps(schema, ensure_ascii=False), json.dumps(program, ensure_ascii=False), _now()),
            )

    def get_program(self, fingerprint: str) -> tuple[dict[str, Any], dict[str, Any]] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT schema_json, program_json FROM programs WHERE fingerprint = ?", (fingerprint,)
            ).fetchone()
        if row is None:
            return None
        return json.loads(row["schema_json"]), json.loads(row["program_json"])

    # -- receipts -----------------------------------------------------------

    def put_receipt(self, receipt: dict[str, Any], idempotency_key: str | None) -> None:
        """Insert receipt (+ idempotency key) atomically. Raises IntegrityError on key clash."""
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO receipts (receipt_id, fingerprint, idempotency_key, receipt_json, created_at)"
                " VALUES (?, ?, ?, ?, ?)",
                (
                    receipt["receipt_id"],
                    receipt["program_fingerprint"],
                    idempotency_key,
                    json.dumps(receipt, ensure_ascii=False),
                    _now(),
                ),
            )

    def get_receipt(self, receipt_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT receipt_json FROM receipts WHERE receipt_id = ?", (receipt_id,)
            ).fetchone()
        return json.loads(row["receipt_json"]) if row else None

    def get_receipt_by_idempotency(self, key: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT receipt_json FROM receipts WHERE idempotency_key = ?", (key,)
            ).fetchone()
        return json.loads(row["receipt_json"]) if row else None

    def list_receipts(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT receipt_json FROM receipts ORDER BY created_at DESC, receipt_id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [json.loads(r["receipt_json"]) for r in rows]

    # -- dispatch attempts --------------------------------------------------

    def record_dispatch(self, receipt_id: str, action: dict[str, Any], status: str, error: str | None = None) -> int:
        with self._lock, self._conn:
            cur = self._conn.execute(
                "INSERT INTO dispatch_attempts (receipt_id, action_json, status, error, created_at)"
                " VALUES (?, ?, ?, ?, ?)",
                (receipt_id, json.dumps(action, ensure_ascii=False), status, error, _now()),
            )
            return int(cur.lastrowid)

    def update_dispatch(self, attempt_id: int, status: str, error: str | None = None) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "UPDATE dispatch_attempts SET status = ?, error = ? WHERE id = ?",
                (status, error, attempt_id),
            )

    def list_dispatch_attempts(self, receipt_id: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT action_json, status, error, created_at FROM dispatch_attempts"
                " WHERE receipt_id = ? ORDER BY id",
                (receipt_id,),
            ).fetchall()
        return [
            {
                "action": json.loads(r["action_json"]),
                "status": r["status"],
                "error": r["error"],
                "created_at": r["created_at"],
            }
            for r in rows
        ]

    def counts(self) -> dict[str, int]:
        with self._lock:
            programs = self._conn.execute("SELECT COUNT(*) c FROM programs").fetchone()["c"]
            receipts = self._conn.execute("SELECT COUNT(*) c FROM receipts").fetchone()["c"]
        return {"programs": programs, "receipts": receipts}


_PG_SCHEMA = """
CREATE TABLE IF NOT EXISTS programs (
    fingerprint TEXT PRIMARY KEY,
    schema_json TEXT NOT NULL,
    program_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS receipts (
    receipt_id TEXT PRIMARY KEY,
    fingerprint TEXT NOT NULL,
    idempotency_key TEXT UNIQUE,
    receipt_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS dispatch_attempts (
    id BIGSERIAL PRIMARY KEY,
    receipt_id TEXT NOT NULL,
    action_json TEXT NOT NULL,
    status TEXT NOT NULL,
    error TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_receipts_fp ON receipts(fingerprint);
CREATE INDEX IF NOT EXISTS idx_dispatch_receipt ON dispatch_attempts(receipt_id);
"""


class PostgresStore:
    """PostgreSQL store implementing the same contract as :class:`Store`.

    Selected automatically by :func:`open_store` when ``JUGAAD_DATABASE_URL``
    starts with ``postgres://`` or ``postgresql://``. Requires optional
    dependency ``psycopg`` (``pip install 'jugaad[postgres]'``).
    """

    def __init__(self, database_url: str, *, connect: Any | None = None):
        self.database_url = database_url
        self._lock = threading.RLock()
        if connect is None:
            try:
                import psycopg  # type: ignore[import-not-found]
            except ImportError as exc:
                raise RuntimeError(
                    "PostgreSQL backend requires psycopg; install with: pip install 'jugaad[postgres]'"
                ) from exc
            connect = psycopg.connect
        self._conn = connect(database_url)
        with self._lock:
            cur = self._conn.cursor()
            try:
                for stmt in _PG_SCHEMA.strip().split(";"):
                    s = stmt.strip()
                    if s:
                        cur.execute(s)
                self._conn.commit()
            finally:
                cur.close()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def put_program(self, fingerprint: str, schema: dict[str, Any], program: dict[str, Any]) -> None:
        with self._lock:
            cur = self._conn.cursor()
            try:
                cur.execute(
                    "INSERT INTO programs (fingerprint, schema_json, program_json, created_at)"
                    " VALUES (%s, %s, %s, %s) ON CONFLICT (fingerprint) DO NOTHING",
                    (fingerprint, json.dumps(schema, ensure_ascii=False), json.dumps(program, ensure_ascii=False), _now()),
                )
                self._conn.commit()
            finally:
                cur.close()

    def get_program(self, fingerprint: str) -> tuple[dict[str, Any], dict[str, Any]] | None:
        with self._lock:
            cur = self._conn.cursor()
            try:
                cur.execute("SELECT schema_json, program_json FROM programs WHERE fingerprint = %s", (fingerprint,))
                row = cur.fetchone()
            finally:
                cur.close()
        if row is None:
            return None
        return json.loads(row[0]), json.loads(row[1])

    def put_receipt(self, receipt: dict[str, Any], idempotency_key: str | None) -> None:
        with self._lock:
            cur = self._conn.cursor()
            try:
                cur.execute(
                    "INSERT INTO receipts (receipt_id, fingerprint, idempotency_key, receipt_json, created_at)"
                    " VALUES (%s, %s, %s, %s, %s)",
                    (
                        receipt["receipt_id"],
                        receipt["program_fingerprint"],
                        idempotency_key,
                        json.dumps(receipt, ensure_ascii=False),
                        _now(),
                    ),
                )
                self._conn.commit()
            except Exception as exc:
                self._conn.rollback()
                if exc.__class__.__name__ in ("UniqueViolation", "IntegrityError"):
                    raise DuplicateKeyError(str(exc)) from exc
                raise
            finally:
                cur.close()

    def get_receipt(self, receipt_id: str) -> dict[str, Any] | None:
        with self._lock:
            cur = self._conn.cursor()
            try:
                cur.execute("SELECT receipt_json FROM receipts WHERE receipt_id = %s", (receipt_id,))
                row = cur.fetchone()
            finally:
                cur.close()
        return json.loads(row[0]) if row else None

    def get_receipt_by_idempotency(self, key: str) -> dict[str, Any] | None:
        with self._lock:
            cur = self._conn.cursor()
            try:
                cur.execute("SELECT receipt_json FROM receipts WHERE idempotency_key = %s", (key,))
                row = cur.fetchone()
            finally:
                cur.close()
        return json.loads(row[0]) if row else None

    def list_receipts(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock:
            cur = self._conn.cursor()
            try:
                cur.execute(
                    "SELECT receipt_json FROM receipts ORDER BY created_at DESC, receipt_id DESC LIMIT %s",
                    (limit,),
                )
                rows = cur.fetchall()
            finally:
                cur.close()
        return [json.loads(r[0]) for r in rows]

    def record_dispatch(self, receipt_id: str, action: dict[str, Any], status: str, error: str | None = None) -> int:
        with self._lock:
            cur = self._conn.cursor()
            try:
                cur.execute(
                    "INSERT INTO dispatch_attempts (receipt_id, action_json, status, error, created_at)"
                    " VALUES (%s, %s, %s, %s, %s) RETURNING id",
                    (receipt_id, json.dumps(action, ensure_ascii=False), status, error, _now()),
                )
                row = cur.fetchone()
                self._conn.commit()
                return int(row[0])
            finally:
                cur.close()

    def update_dispatch(self, attempt_id: int, status: str, error: str | None = None) -> None:
        with self._lock:
            cur = self._conn.cursor()
            try:
                cur.execute(
                    "UPDATE dispatch_attempts SET status = %s, error = %s WHERE id = %s",
                    (status, error, attempt_id),
                )
                self._conn.commit()
            finally:
                cur.close()

    def list_dispatch_attempts(self, receipt_id: str) -> list[dict[str, Any]]:
        with self._lock:
            cur = self._conn.cursor()
            try:
                cur.execute(
                    "SELECT action_json, status, error, created_at FROM dispatch_attempts"
                    " WHERE receipt_id = %s ORDER BY id",
                    (receipt_id,),
                )
                rows = cur.fetchall()
            finally:
                cur.close()
        return [
            {
                "action": json.loads(r[0]),
                "status": r[1],
                "error": r[2],
                "created_at": r[3],
            }
            for r in rows
        ]

    def counts(self) -> dict[str, int]:
        with self._lock:
            cur = self._conn.cursor()
            try:
                cur.execute("SELECT COUNT(*) FROM programs")
                programs = int(cur.fetchone()[0])
                cur.execute("SELECT COUNT(*) FROM receipts")
                receipts = int(cur.fetchone()[0])
            finally:
                cur.close()
        return {"programs": programs, "receipts": receipts}


def open_store(
    db_path: str | Path | None = None,
    *,
    database_url: str | None = None,
    pg_connect: Any | None = None,
) -> Store | PostgresStore:
    """Select PostgreSQL via ``JUGAAD_DATABASE_URL`` or default to SQLite."""
    url = database_url if database_url is not None else (os.environ.get("JUGAAD_DATABASE_URL") or "")
    url = url.strip()
    if url:
        if url.startswith(("postgres://", "postgresql://")):
            return PostgresStore(url, connect=pg_connect)
        if url.startswith("sqlite:///"):
            return Store(url[len("sqlite:///"):])
        raise ValueError(f"unsupported JUGAAD_DATABASE_URL scheme: {url!r}")
    return Store(db_path or os.environ.get("JUGAAD_DB") or "jugaad.db")
