"""Crash-during-dispatch durability and single-writer SQLite lock tests (P0-2)."""
from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from jugaad.service import JugaadService
from jugaad.store import Store, StoreLockError

STATE = {
    "customer": {"balance": 6000, "name": "Kumar"},
    "context": {"day": "sunday", "hour": 11},
}

_CRASH_SCRIPT = r"""
import os, sys
from jugaad.service import JugaadService
from jugaad.store import Store

db_path, key = sys.argv[1], sys.argv[2]
state = {"customer": {"balance": 6000, "name": "Kumar"}, "context": {"day": "sunday", "hour": 11}}

def crash_dispatcher(action, context):
    # Simulate hard process crash right between durable receipt commit and dispatch completion.
    os._exit(9)

svc = JugaadService(store=Store(db_path), dispatcher=crash_dispatcher)
svc.execute({
    "session": "hinglish_resolved_5000",
    "event": "balance_updated",
    "state": state,
    "idempotency_key": key,
})
"""


class CrashDuringDispatchTests(unittest.TestCase):
    def test_hard_kill_between_receipt_and_dispatch_leaves_pending_audit_and_never_double_notifies(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "crash.db"
            key = "crash-key-1"
            proc = subprocess.run(
                [sys.executable, "-c", _CRASH_SCRIPT, str(db), key],
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertEqual(proc.returncode, 9, proc.stderr)

            # Restart fresh service on the same DB file; dispatcher must NOT run on replay.
            restarted_calls: list[tuple[dict, dict]] = []
            svc = JugaadService(
                store=Store(db),
                dispatcher=lambda action, context: restarted_calls.append((dict(action), dict(context))),
            )
            try:
                stored = svc.store.get_receipt_by_idempotency(key)
                self.assertIsNotNone(stored)
                rid = stored["receipt_id"]
                attempts = svc.store.list_dispatch_attempts(rid)
                self.assertEqual(len(attempts), 1)
                self.assertEqual(attempts[0]["status"], "pending")
                self.assertEqual(attempts[0]["action"], {"kind": "notify", "target": "owner"})

                replay = svc.execute({
                    "session": "hinglish_resolved_5000",
                    "event": "balance_updated",
                    "state": STATE,
                    "idempotency_key": key,
                })
                self.assertTrue(replay["receipt"]["replayed"])
                self.assertEqual(replay["receipt"]["receipt_id"], rid)
                self.assertEqual(restarted_calls, [])
                self.assertEqual(len(replay["dispatch_attempts"]), 1)
                self.assertEqual(replay["dispatch_attempts"][0]["status"], "pending")
            finally:
                svc.store.close()

    def test_failed_dispatch_is_audit_logged_and_replay_never_retries(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "fail.db"
            calls: list[dict] = []

            def failing_dispatch(action, context):
                calls.append(dict(action))
                raise RuntimeError("sink timeout")

            svc1 = JugaadService(store=Store(db), dispatcher=failing_dispatch)
            first = svc1.execute({
                "session": "hinglish_resolved_5000",
                "event": "balance_updated",
                "state": STATE,
                "idempotency_key": "fail-key-1",
            })
            rid = first["receipt"]["receipt_id"]
            self.assertEqual(len(calls), 1)
            self.assertEqual(first["dispatch_attempts"][0]["status"], "failed")
            self.assertIn("sink timeout", first["dispatch_attempts"][0]["error"])
            svc1.store.close()

            svc2 = JugaadService(store=Store(db), dispatcher=failing_dispatch)
            try:
                replay = svc2.execute({
                    "session": "hinglish_resolved_5000",
                    "event": "balance_updated",
                    "state": STATE,
                    "idempotency_key": "fail-key-1",
                })
                self.assertTrue(replay["receipt"]["replayed"])
                self.assertEqual(replay["receipt"]["receipt_id"], rid)
                self.assertEqual(len(calls), 1)
                self.assertEqual(svc2.store.list_dispatch_attempts(rid)[0]["status"], "failed")
            finally:
                svc2.store.close()

    def test_single_writer_lock_blocks_second_writer_until_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "locked.db"
            s1 = Store(db)
            try:
                with self.assertRaises(StoreLockError):
                    Store(db)
            finally:
                s1.close()
            # Re-opening succeeds once the first writer releases the lock.
            s2 = Store(db)
            s2.close()


if __name__ == "__main__":
    unittest.main()
