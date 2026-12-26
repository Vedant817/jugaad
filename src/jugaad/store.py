"""Durable SQL store (SQLite default, optional PostgreSQL) for JUGAAD.

Execution inserts the receipt and idempotency key in one transaction *before*
dispatch (outbox-style seam), and every dispatch attempt is audited so a crash
between insert and dispatch is visible instead of silently lost or doubled.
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


_BASE_SCHEMA = """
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
    id {pk_type},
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


def _dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


class _SQLStore:
    """Shared CRUD contract over SQLite and PostgreSQL DB-API connections."""

    _ph: str = "?"
    _insert_program_sql: str = ""
    _insert_dispatch_sql: str = ""
    _dispatch_returning: bool = False

    def _run(self, sql: str, params: tuple[Any, ...] = (), *, fetch: str | None = None, commit: bool = False) -> Any:
        raise NotImplementedError

    def _sql(self, template: str) -> str:
        return template.format(p=self._ph)

    def put_program(self, fingerprint: str, schema: dict[str, Any], program: dict[str, Any]) -> None:
        self._run(self._insert_program_sql, (fingerprint, _dumps(schema), _dumps(program), _now()), commit=True)

    def get_program(self, fingerprint: str) -> tuple[dict[str, Any], dict[str, Any]] | None:
        row = self._run(self._sql("SELECT schema_json, program_json FROM programs WHERE fingerprint = {p}"), (fingerprint,), fetch="one")
        return (json.loads(row[0]), json.loads(row[1])) if row is not None else None

    def put_receipt(self, receipt: dict[str, Any], idempotency_key: str | None) -> None:
        self._run(
            self._sql(
                "INSERT INTO receipts (receipt_id, fingerprint, idempotency_key, receipt_json, created_at)"
                " VALUES ({p}, {p}, {p}, {p}, {p})"
            ),
            (receipt["receipt_id"], receipt["program_fingerprint"], idempotency_key, _dumps(receipt), _now()),
            commit=True,
        )

    def get_receipt(self, receipt_id: str) -> dict[str, Any] | None:
        row = self._run(self._sql("SELECT receipt_json FROM receipts WHERE receipt_id = {p}"), (receipt_id,), fetch="one")
        return json.loads(row[0]) if row else None

    def get_receipt_by_idempotency(self, key: str) -> dict[str, Any] | None:
        row = self._run(self._sql("SELECT receipt_json FROM receipts WHERE idempotency_key = {p}"), (key,), fetch="one")
        return json.loads(row[0]) if row else None

    def list_receipts(self, limit: int = 50) -> list[dict[str, Any]]:
        rows = self._run(
            self._sql("SELECT receipt_json FROM receipts ORDER BY created_at DESC, receipt_id DESC LIMIT {p}"),
            (limit,),
            fetch="all",
        )
        return [json.loads(r[0]) for r in rows]

    def record_dispatch(self, receipt_id: str, action: dict[str, Any], status: str, error: str | None = None) -> int:
        res = self._run(
            self._insert_dispatch_sql,
            (receipt_id, _dumps(action), status, error, _now()),
            fetch="one" if self._dispatch_returning else "lastrowid",
            commit=True,
        )
        return int(res[0] if self._dispatch_returning else res)

    def update_dispatch(self, attempt_id: int, status: str, error: str | None = None) -> None:
        self._run(
            self._sql("UPDATE dispatch_attempts SET status = {p}, error = {p} WHERE id = {p}"),
            (status, error, attempt_id),
            commit=True,
        )

    def list_dispatch_attempts(self, receipt_id: str) -> list[dict[str, Any]]:
        rows = self._run(
            self._sql(
                "SELECT action_json, status, error, created_at FROM dispatch_attempts"
                " WHERE receipt_id = {p} ORDER BY id"
            ),
            (receipt_id,),
            fetch="all",
        )
        return [
            {"action": json.loads(r[0]), "status": r[1], "error": r[2], "created_at": r[3]}
            for r in rows
        ]

    def counts(self) -> dict[str, int]:
        programs = int(self._run("SELECT COUNT(*) FROM programs", fetch="one")[0])
        receipts = int(self._run("SELECT COUNT(*) FROM receipts", fetch="one")[0])
        return {"programs": programs, "receipts": receipts}


class Store(_SQLStore):
    """SQLite-backed durable store with non-blocking OS single-writer lock."""

    _ph = "?"
    _insert_program_sql = (
        "INSERT OR IGNORE INTO programs (fingerprint, schema_json, program_json, created_at)"
        " VALUES (?, ?, ?, ?)"
    )
    _insert_dispatch_sql = (
        "INSERT INTO dispatch_attempts (receipt_id, action_json, status, error, created_at)"
        " VALUES (?, ?, ?, ?, ?)"
    )

    def __init__(self, path: str | Path = ":memory:", *, enforce_single_writer: bool = True):
        self.path = str(path)
        self._lock = threading.RLock()
        self._lock_fh: Any | None = None
        if enforce_single_writer and self.path != ":memory:":
            self._acquire_writer_lock()
        try:
            self._conn = sqlite3.connect(self.path, check_same_thread=False)
            with self._lock, self._conn:
                if self.path != ":memory:":
                    self._conn.execute("PRAGMA journal_mode=WAL")
                    self._conn.execute("PRAGMA busy_timeout=5000")
                self._conn.executescript(_BASE_SCHEMA.format(pk_type="INTEGER PRIMARY KEY AUTOINCREMENT"))
        except Exception:
            self._release_writer_lock()
            raise

    def _run(self, sql: str, params: tuple[Any, ...] = (), *, fetch: str | None = None, commit: bool = False) -> Any:
        with self._lock:
            if commit:
                with self._conn:
                    cur = self._conn.execute(sql, params)
            else:
                cur = self._conn.execute(sql, params)
            if fetch == "one":
                return cur.fetchone()
            if fetch == "all":
                return cur.fetchall()
            if fetch == "lastrowid":
                return cur.lastrowid
            return None

    def _acquire_writer_lock(self) -> None:
        lock_path = Path(f"{self.path}.lock")
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        fh = open(lock_path, "a+b")
        try:
            if os.name == "nt":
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


class PostgresStore(_SQLStore):
    """PostgreSQL store selected by ``open_store()`` via ``JUGAAD_DATABASE_URL``."""

    _ph = "%s"
    _insert_program_sql = (
        "INSERT INTO programs (fingerprint, schema_json, program_json, created_at)"
        " VALUES (%s, %s, %s, %s) ON CONFLICT (fingerprint) DO NOTHING"
    )
    _insert_dispatch_sql = (
        "INSERT INTO dispatch_attempts (receipt_id, action_json, status, error, created_at)"
        " VALUES (%s, %s, %s, %s, %s) RETURNING id"
    )
    _dispatch_returning = True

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
                for stmt in _BASE_SCHEMA.format(pk_type="BIGSERIAL PRIMARY KEY").strip().split(";"):
                    if stmt.strip():
                        cur.execute(stmt.strip())
                self._conn.commit()
            finally:
                cur.close()

    def _run(self, sql: str, params: tuple[Any, ...] = (), *, fetch: str | None = None, commit: bool = False) -> Any:
        with self._lock:
            cur = self._conn.cursor()
            try:
                cur.execute(sql, params)
                out = cur.fetchone() if fetch == "one" else cur.fetchall() if fetch == "all" else None
                # Psycopg starts a transaction even for SELECT. Each call owns
                # the connection only until this lock is released.
                self._conn.commit()
                return out
            except Exception as exc:
                self._conn.rollback()
                if commit and exc.__class__.__name__ in ("UniqueViolation", "IntegrityError"):
                    raise DuplicateKeyError(str(exc)) from exc
                raise
            finally:
                cur.close()

    def close(self) -> None:
        with self._lock:
            self._conn.close()


def open_store(
    db_path: str | Path | None = None,
    *,
    database_url: str | None = None,
    pg_connect: Any | None = None,
) -> Store | PostgresStore:
    """Select PostgreSQL via ``JUGAAD_DATABASE_URL`` or default to SQLite."""
    url = (database_url if database_url is not None else (os.environ.get("JUGAAD_DATABASE_URL") or "")).strip()
    if url:
        if url.startswith(("postgres://", "postgresql://")):
            return PostgresStore(url, connect=pg_connect)
        if url.startswith("sqlite:///"):
            return Store(url[len("sqlite:///"):])
        raise ValueError("unsupported JUGAAD_DATABASE_URL scheme")
    return Store(db_path or os.environ.get("JUGAAD_DB") or "jugaad.db")
