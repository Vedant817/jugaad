"""Contract tests for PostgreSQL store backend and JUGAAD_DATABASE_URL selection (P1-6)."""
from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from jugaad.service import JugaadService
from jugaad.store import DuplicateKeyError, PostgresStore, Store, open_store


class UniqueViolation(Exception):
    pass


class _FakePgCursor:
    def __init__(self, db):
        self._db = db
        self._rows = []

    def execute(self, sql, params=None):
        q = " ".join(sql.split())
        self._rows = []
        if q.startswith(("CREATE TABLE", "CREATE INDEX")):
            return
        if q.startswith("INSERT INTO programs"):
            fp, schema_json, prog_json, ts = params
            self._db["programs"].setdefault(fp, (schema_json, prog_json, ts))
        elif q.startswith("SELECT schema_json, program_json FROM programs"):
            row = self._db["programs"].get(params[0])
            if row:
                self._rows = [(row[0], row[1])]
        elif q.startswith("INSERT INTO receipts"):
            rid, fp, key, rjson, ts = params
            if rid in self._db["receipts"]:
                raise UniqueViolation("duplicate receipt_id")
            if key is not None and any(v[1] == key for v in self._db["receipts"].values()):
                raise UniqueViolation("duplicate idempotency_key")
            self._db["receipts"][rid] = (fp, key, rjson, ts)
        elif q.startswith("SELECT receipt_json FROM receipts WHERE receipt_id"):
            row = self._db["receipts"].get(params[0])
            if row:
                self._rows = [(row[2],)]
        elif q.startswith("SELECT receipt_json FROM receipts WHERE idempotency_key"):
            for row in self._db["receipts"].values():
                if row[1] == params[0]:
                    self._rows = [(row[2],)]
                    break
        elif q.startswith("SELECT receipt_json FROM receipts ORDER BY"):
            ordered = sorted(self._db["receipts"].items(), key=lambda kv: (kv[1][3], kv[0]), reverse=True)
            self._rows = [(kv[1][2],) for kv in ordered[: params[0]]]
        elif q.startswith("INSERT INTO dispatch_attempts"):
            self._db["next_id"] += 1
            aid = self._db["next_id"]
            self._db["attempts"].append([aid, params[0], params[1], params[2], params[3], params[4]])
            self._rows = [(aid,)]
        elif q.startswith("UPDATE dispatch_attempts SET status"):
            status, error, aid = params
            for row in self._db["attempts"]:
                if row[0] == aid:
                    row[3] = status
                    row[4] = error
        elif q.startswith("SELECT action_json, status, error, created_at FROM dispatch_attempts"):
            self._rows = [(r[2], r[3], r[4], r[5]) for r in self._db["attempts"] if r[1] == params[0]]
        elif q == "SELECT COUNT(*) FROM programs":
            self._rows = [(len(self._db["programs"]),)]
        elif q == "SELECT COUNT(*) FROM receipts":
            self._rows = [(len(self._db["receipts"]),)]
        else:
            raise AssertionError(f"unexpected SQL: {q}")

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def fetchall(self):
        return list(self._rows)

    def close(self):
        pass


class _FakePgConn:
    def __init__(self, db):
        self._db = db
        self.commits = 0
        self.rollbacks = 0
        self.closed = False

    def cursor(self):
        return _FakePgCursor(self._db)

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1

    def close(self):
        self.closed = True


def _make_fake_connect():
    shared = {"programs": {}, "receipts": {}, "attempts": [], "next_id": 0}
    return lambda url: _FakePgConn(shared)


class PostgresStoreTests(unittest.TestCase):
    def test_read_transactions_end_even_on_failure(self):
        conn = _make_fake_connect()("unused")
        store = PostgresStore("unused", connect=lambda _: conn)
        self.addCleanup(store.close)
        before = conn.commits
        store.counts()
        self.assertGreater(conn.commits, before)
        with mock.patch.object(_FakePgCursor, "execute", side_effect=RuntimeError("read failed")):
            with self.assertRaisesRegex(RuntimeError, "read failed"):
                store.counts()
        self.assertEqual(conn.rollbacks, 1)
        store.counts()

    def test_open_store_selection_and_validation(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "a.db"
            with mock.patch.dict(os.environ, {}, clear=False):
                os.environ.pop("JUGAAD_DATABASE_URL", None)
                s = open_store(db)
                try:
                    self.assertIsInstance(s, Store)
                finally:
                    s.close()

            s_uri = open_store(database_url=f"sqlite:///{db}")
            try:
                self.assertIsInstance(s_uri, Store)
            finally:
                s_uri.close()

        pg = open_store(database_url="postgresql://u:p@localhost/jugaad", pg_connect=_make_fake_connect())
        self.assertIsInstance(pg, PostgresStore)
        pg.close()

        with self.assertRaises(ValueError) as error:
            open_store(database_url="mysql://u:p@localhost/jugaad")
        self.assertNotIn("u:p@", str(error.exception))

    def test_startup_does_not_print_database_url(self):
        from jugaad.service import serve
        with mock.patch("jugaad.service.open_store") as factory, mock.patch(
            "jugaad.service.create_server"
        ) as server, mock.patch("sys.stderr") as stderr:
            factory.return_value.database_url = "postgresql://u:p@localhost/jugaad"
            server.return_value.server_address = ("127.0.0.1", 8000)
            serve()
            output = "".join(call.args[0] for call in stderr.write.call_args_list)
            self.assertIn("PostgreSQL", output)
            self.assertNotIn("u:p@", output)

    def test_postgres_missing_psycopg_raises_actionable_error(self):
        with mock.patch.dict("sys.modules", {"psycopg": None}):
            with self.assertRaises(RuntimeError) as ctx:
                PostgresStore("postgresql://u:p@localhost/jugaad")
            self.assertIn("psycopg", str(ctx.exception))

    def test_postgres_store_full_round_trip_and_duplicate_key(self):
        store = PostgresStore("postgresql://u:p@localhost/jugaad", connect=_make_fake_connect())
        svc = JugaadService(store=store)
        try:
            compiled = svc.compile({
                "utterances": [
                    "Jab bhi kisi customer ka udhaar 5000 se zyada ho jaye, toh mujhe bata dena. Lekin Sharma ji ko exclude kar dena.",
                    "Sunday ko kisi ke liye notification nahi chahiye.",
                ],
                "parser": "fixture",
            })
            clar = svc.clarify({"fingerprint": compiled["fingerprint"], "answer": "Sunday ko bhi bhej do"})
            real = svc.execute({
                "fingerprint": clar["fingerprint"],
                "event": "balance_updated",
                "state": {"customer": {"balance": 6000, "name": "Kumar"}, "context": {"day": "sunday", "hour": 11}},
                "idempotency_key": "pg-1",
            })
            rid = real["receipt"]["receipt_id"]
            self.assertEqual(store.counts()["receipts"], 1)
            self.assertEqual(store.list_dispatch_attempts(rid)[0]["status"], "ok")

            # Duplicate idempotency key raises DuplicateKeyError at store layer.
            with self.assertRaises(DuplicateKeyError):
                store.put_receipt({**real["receipt"], "receipt_id": "rcpt_other"}, "pg-1")

            # Replay never double-dispatches.
            replay = svc.execute({
                "fingerprint": clar["fingerprint"],
                "event": "balance_updated",
                "state": {"customer": {"balance": 6000, "name": "Kumar"}, "context": {"day": "sunday", "hour": 11}},
                "idempotency_key": "pg-1",
            })
            self.assertTrue(replay["receipt"]["replayed"])
            self.assertEqual(len(svc.dispatched), 1)
        finally:
            store.close()


if __name__ == "__main__":
    unittest.main()
