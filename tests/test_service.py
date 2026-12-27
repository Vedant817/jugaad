"""Service + durable store: compile -> analyze -> clarify -> execute -> replay."""
from __future__ import annotations

import json
import tempfile
import threading
import unittest
from unittest.mock import patch
import urllib.error
import urllib.request
from pathlib import Path

from jugaad.fixtures import load_schema
from jugaad.parsers import compile_session
from jugaad.service import JugaadService, ServiceError, create_server
from jugaad.store import Store

STATE = {
    "customer": {"balance": 6000, "name": "Kumar"},
    "context": {"day": "sunday", "hour": 11},
}
BASELINE_FP = "77fd09e2e794ae6ebd7645dc2be8f00ff6d9384ab4a42b065d155fd2a4e796e9"
RESOLVED_FP = "cce67e2b7e1cf42a03692757ea9244802a6d43477d0cdb35d80a15bcf13df505"


def hinglish_utterances() -> list[str]:
    from jugaad.fixtures import load_session, utterance_texts

    return utterance_texts(load_session("hinglish_session"))


class ServiceFlowTests(unittest.TestCase):
    def setUp(self):
        self.store = Store(":memory:")
        self.svc = JugaadService(store=self.store)

    def tearDown(self):
        self.store.close()

    def _compile(self):
        return self.svc.compile({"utterances": hinglish_utterances(), "parser": "fixture", "lang_hint": "hi-Latn"})

    def test_prism_cannot_override_explicit_refusal(self):
        fp = self._compile()["fingerprint"]
        with patch.object(self.svc, "sarvam_configured", return_value=True), patch.object(self.svc, "_sarvam") as client:
            client.return_value.classify_clarification_answer.return_value = {
                "above_threshold": True, "decision": True, "choice": "notify",
            }
            with self.assertRaises(ServiceError) as failure:
                self.svc.clarify({"fingerprint": fp, "answer": "ਨਾ ਭੇਜੋ", "use_prism": True})
            self.assertEqual(failure.exception.status, 422)
        self.assertEqual(len(self.svc.analyze({"fingerprint": fp})["analysis"]["conflicts"]), 1)

    def test_compile_analyze_clarify_execute_replay(self):
        compiled = self._compile()
        self.assertEqual(compiled["fingerprint"], BASELINE_FP)

        analysis = self.svc.analyze({"fingerprint": compiled["fingerprint"]})
        self.assertEqual(len(analysis["analysis"]["conflicts"]), 1)
        self.assertEqual(len(analysis["questions"]), 1)
        self.assertIn("₹5,001", analysis["questions"][0])

        # Conflicted program fails closed.
        with self.assertRaises(ServiceError) as ctx:
            self.svc.execute({"fingerprint": compiled["fingerprint"], "event": "balance_updated", "state": STATE})
        self.assertEqual(ctx.exception.status, 409)

        clarified = self.svc.clarify(
            {"fingerprint": compiled["fingerprint"], "answer": "Sunday ko bhi bhej do", "lang": "hi-Latn"}
        )
        self.assertEqual(clarified["preferred_rule"], "R1")
        self.assertEqual(clarified["fingerprint"], RESOLVED_FP)
        self.assertTrue(clarified["analysis"]["ok"])

        dry = self.svc.execute(
            {"fingerprint": clarified["fingerprint"], "event": "balance_updated", "state": STATE, "dry_run": True}
        )
        self.assertTrue(dry["receipt"]["dry_run"])
        self.assertEqual(self.store.counts()["receipts"], 0)
        self.assertEqual(self.svc.dispatched, [])

        real = self.svc.execute(
            {"fingerprint": clarified["fingerprint"], "event": "balance_updated", "state": STATE,
             "idempotency_key": "svc-test-1"}
        )
        self.assertFalse(real["receipt"]["replayed"])
        self.assertEqual(len(self.svc.dispatched), 1)
        self.assertEqual(real["dispatch_attempts"][0]["status"], "ok")

        replay = self.svc.execute(
            {"fingerprint": clarified["fingerprint"], "event": "balance_updated", "state": STATE,
             "idempotency_key": "svc-test-1"}
        )
        self.assertTrue(replay["receipt"]["replayed"])
        self.assertEqual(replay["receipt"]["receipt_id"], real["receipt"]["receipt_id"])
        self.assertEqual(len(self.svc.dispatched), 1)  # not dispatched twice
        self.assertIn(real["receipt"]["receipt_id"], replay["explanation"] if replay["receipt"]["replayed"] else "")

        explained = self.svc.explain({"receipt_id": real["receipt"]["receipt_id"]})
        self.assertIn(real["receipt"]["receipt_id"], explained["explanation"])

    def test_unreadable_answer_leaves_program_unchanged(self):
        compiled = self._compile()
        with self.assertRaises(ServiceError) as ctx:
            self.svc.clarify({"fingerprint": compiled["fingerprint"], "answer": "shayad kal dekhenge"})
        self.assertEqual(ctx.exception.status, 422)
        # Original fingerprint still resolves to the conflicted program.
        again = self.svc.analyze({"fingerprint": compiled["fingerprint"]})
        self.assertEqual(len(again["analysis"]["conflicts"]), 1)

    def test_diff_endpoint(self):
        base = self.svc.resolve_program({"session": "hinglish_resolved_5000"})
        self.assertEqual(__import__("jugaad.ir", fromlist=["semantic_fingerprint"]).semantic_fingerprint(base), RESOLVED_FP)
        result = self.svc.diff({"old": {"session": "hinglish_resolved_5000"}, "new": {"session": "marathi_edit_resolved_8000"}})
        self.assertFalse(result["report"]["equivalent"])
        self.assertEqual(len(result["report"]["differences"]), 1)
        same = self.svc.diff({"old": {"session": "hinglish_resolved_5000"}, "new": {"session": "hinglish_resolved_5000"}})
        self.assertTrue(same["report"]["equivalent"])

    def test_errors(self):
        with self.assertRaises(ServiceError) as ctx:
            self.svc.analyze({"fingerprint": "0" * 64})
        self.assertEqual(ctx.exception.status, 404)
        with self.assertRaises(ServiceError) as ctx:
            self.svc.compile({"utterances": ["kuch aisa jo fixture mein nahi hai xyz"], "parser": "fixture"})
        self.assertEqual(ctx.exception.status, 422)
        with self.assertRaises(ServiceError) as ctx:
            self.svc.compile({"utterances": ["x"] * 21, "parser": "fixture"})
        self.assertEqual(ctx.exception.status, 400)
        with self.assertRaises(ServiceError) as ctx:
            self.svc.execute({"session": "hinglish_resolved_5000", "event": "balance_updated",
                              "state": {"customer": {"balance": -1, "name": "Kumar"},
                                        "context": {"day": "monday", "hour": 1}}})
        self.assertEqual(ctx.exception.status, 422)

    def test_inline_program_and_health(self):
        program = compile_session("hinglish_session").program
        result = self.svc.analyze({"program": program.to_dict()})
        self.assertEqual(result["fingerprint"], BASELINE_FP)
        health = self.svc.health()
        self.assertTrue(health["ok"])
        self.assertIn("hinglish_session", health["sessions"])

    def test_idempotency_conflict_and_canonical_replay_guards(self):
        real = self.svc.execute(
            {"session": "hinglish_resolved_5000", "event": "balance_updated",
             "state": STATE, "idempotency_key": "guard-1"}
        )
        rid = real["receipt"]["receipt_id"]
        self.assertEqual(len(self.svc.dispatched), 1)

        # Identical canonical request with reordered keys and renamed/reordered inline rules replays cleanly.
        reordered_state = {
            "context": {"hour": 11, "day": "sunday"},
            "customer": {"name": "Kumar", "balance": 6000},
        }
        inline = compile_session("hinglish_resolved_5000").program.to_dict()
        inline["rules"] = list(reversed(inline["rules"]))
        for idx, rule in enumerate(inline["rules"], start=10):
            rule["id"] = f"R{idx}"
        replay = self.svc.execute(
            {"program": inline, "event": "balance_updated",
             "state": reordered_state, "idempotency_key": "guard-1"}
        )
        self.assertTrue(replay["receipt"]["replayed"])
        self.assertEqual(replay["receipt"]["receipt_id"], rid)
        self.assertIn(rid, replay["explanation"])
        self.assertEqual(len(self.svc.dispatched), 1)

        # Conflicted program fails closed BEFORE cached idempotency lookup.
        with self.assertRaises(ServiceError) as ctx:
            self.svc.execute(
                {"session": "hinglish_session", "event": "balance_updated",
                 "state": STATE, "idempotency_key": "guard-1"}
            )
        self.assertEqual(ctx.exception.status, 409)
        self.assertEqual(ctx.exception.error_type, "AmbiguousProgramError")
        self.assertEqual(len(self.svc.dispatched), 1)

        # Invalid state fails validation BEFORE cached idempotency lookup.
        with self.assertRaises(ServiceError) as ctx:
            self.svc.execute(
                {"session": "hinglish_resolved_5000", "event": "balance_updated",
                 "state": {"customer": {"balance": -5, "name": "Kumar"},
                           "context": {"day": "sunday", "hour": 11}},
                 "idempotency_key": "guard-1"}
            )
        self.assertEqual(ctx.exception.status, 422)
        self.assertEqual(ctx.exception.error_type, "StateError")

        # Different clean program (including renamed rule IDs) -> 409 IdempotencyConflict, no crash, no dispatch.
        changed_prog = compile_session("marathi_edit_resolved_8000").program.to_dict()
        changed_prog["rules"][0]["id"] = "R99"
        for source in (
            {"session": "marathi_edit_resolved_8000", "event": "balance_updated", "state": STATE},
            {"program": changed_prog, "event": "balance_updated", "state": STATE},
            {"session": "hinglish_resolved_5000", "event": "payment_received", "state": STATE},
            {"session": "hinglish_resolved_5000", "event": "balance_updated",
             "state": {"customer": {"balance": 7000, "name": "Kumar"},
                       "context": {"day": "sunday", "hour": 11}}},
        ):
            with self.subTest(source=source):
                with self.assertRaises(ServiceError) as ctx:
                    self.svc.execute({**source, "idempotency_key": "guard-1"})
                self.assertEqual(ctx.exception.status, 409)
                self.assertEqual(ctx.exception.error_type, "IdempotencyConflict")
                self.assertEqual(len(self.svc.dispatched), 1)

    def test_idempotency_race_branch_replays_matching_and_rejects_mismatched(self):
        class _RacyStore(Store):
            def __init__(self):
                super().__init__(":memory:")
                self.hide_once = False

            def get_receipt_by_idempotency(self, key: str):
                if self.hide_once:
                    self.hide_once = False
                    return None
                return super().get_receipt_by_idempotency(key)

        racy_store = _RacyStore()
        svc = JugaadService(store=racy_store)
        try:
            first = svc.execute(
                {"session": "hinglish_resolved_5000", "event": "balance_updated",
                 "state": STATE, "idempotency_key": "race-1"}
            )
            self.assertEqual(len(svc.dispatched), 1)

            # Simulate lost race where initial lookup saw None, then put_receipt hits IntegrityError.
            racy_store.hide_once = True
            race_replay = svc.execute(
                {"session": "hinglish_resolved_5000", "event": "balance_updated",
                 "state": STATE, "idempotency_key": "race-1"}
            )
            self.assertTrue(race_replay["receipt"]["replayed"])
            self.assertEqual(race_replay["receipt"]["receipt_id"], first["receipt"]["receipt_id"])
            self.assertEqual(len(svc.dispatched), 1)

            # Simulate lost race with different canonical request -> explicit 409, no dispatch.
            racy_store.hide_once = True
            with self.assertRaises(ServiceError) as ctx:
                svc.execute(
                    {"session": "marathi_edit_resolved_8000", "event": "balance_updated",
                     "state": STATE, "idempotency_key": "race-1"}
                )
            self.assertEqual(ctx.exception.status, 409)
            self.assertEqual(ctx.exception.error_type, "IdempotencyConflict")
            self.assertEqual(len(svc.dispatched), 1)
        finally:
            racy_store.close()

    def test_dry_run_does_not_claim_or_collide_with_idempotency_keys(self):
        dry1 = self.svc.execute(
            {"session": "hinglish_resolved_5000", "event": "balance_updated",
             "state": STATE, "dry_run": True, "idempotency_key": "dry-k1"}
        )
        self.assertTrue(dry1["receipt"]["dry_run"])
        self.assertEqual(self.store.counts()["receipts"], 0)
        self.assertEqual(self.svc.dispatched, [])

        # Real execution with the same key succeeds (was not reserved by dry run).
        real = self.svc.execute(
            {"session": "hinglish_resolved_5000", "event": "balance_updated",
             "state": STATE, "dry_run": False, "idempotency_key": "dry-k1"}
        )
        self.assertFalse(real["receipt"]["replayed"])
        self.assertEqual(len(self.svc.dispatched), 1)

        # Subsequent dry run reusing the key with different state stays safe (no 409, no dispatch, no mutation).
        dry2 = self.svc.execute(
            {"session": "hinglish_resolved_5000", "event": "payment_received",
             "state": {"customer": {"balance": 9000, "name": "Kumar"},
                       "context": {"day": "monday", "hour": 9}},
             "dry_run": True, "idempotency_key": "dry-k1"}
        )
        self.assertTrue(dry2["receipt"]["dry_run"])
        self.assertEqual(self.store.counts()["receipts"], 1)
        self.assertEqual(len(self.svc.dispatched), 1)


class DurabilityTests(unittest.TestCase):
    def test_receipt_and_idempotency_survive_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "jugaad.db"
            svc1 = JugaadService(store=Store(db))
            compiled = svc1.compile({"utterances": hinglish_utterances(), "parser": "fixture"})
            clarified = svc1.clarify({"fingerprint": compiled["fingerprint"], "answer": "haan bhej do"})
            real = svc1.execute({"fingerprint": clarified["fingerprint"], "event": "balance_updated",
                                 "state": STATE, "idempotency_key": "restart-1"})
            receipt_id = real["receipt"]["receipt_id"]
            svc1.store.close()

            svc2 = JugaadService(store=Store(db))
            try:
                stored = svc2.store.get_receipt(receipt_id)
                self.assertIsNotNone(stored)
                replay = svc2.execute({"fingerprint": clarified["fingerprint"], "event": "balance_updated",
                                       "state": STATE, "idempotency_key": "restart-1"})
                self.assertTrue(replay["receipt"]["replayed"])
                self.assertEqual(replay["receipt"]["receipt_id"], receipt_id)
                self.assertEqual(svc2.dispatched, [])  # nothing re-dispatched after restart
                attempts = svc2.store.list_dispatch_attempts(receipt_id)
                self.assertEqual(len(attempts), 1)
                self.assertEqual(attempts[0]["status"], "ok")

                # Changed request or conflicted program using persisted key must return 409 with no dispatch.
                with self.assertRaises(ServiceError) as ctx:
                    svc2.execute({"session": "hinglish_session", "event": "balance_updated",
                                  "state": STATE, "idempotency_key": "restart-1"})
                self.assertEqual(ctx.exception.status, 409)
                self.assertEqual(ctx.exception.error_type, "AmbiguousProgramError")

                for changed in (
                    {"session": "marathi_edit_resolved_8000", "event": "balance_updated", "state": STATE},
                    {"fingerprint": clarified["fingerprint"], "event": "payment_received", "state": STATE},
                    {"fingerprint": clarified["fingerprint"], "event": "balance_updated",
                     "state": {"customer": {"balance": 6500, "name": "Kumar"},
                               "context": {"day": "sunday", "hour": 11}}},
                ):
                    with self.assertRaises(ServiceError) as ctx:
                        svc2.execute({**changed, "idempotency_key": "restart-1"})
                    self.assertEqual(ctx.exception.status, 409)
                    self.assertEqual(ctx.exception.error_type, "IdempotencyConflict")
                self.assertEqual(svc2.dispatched, [])
            finally:
                svc2.store.close()


class HttpRoundTripTests(unittest.TestCase):
    def setUp(self):
        self.store = Store(":memory:")
        self.svc = JugaadService(store=self.store)
        self.server = create_server(self.svc, "127.0.0.1", 0)
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.store.close()

    def _get(self, path):
        with urllib.request.urlopen(self.base + path, timeout=10) as resp:
            return resp.status, resp.read().decode("utf-8")

    def _post(self, path, payload):
        req = urllib.request.Request(
            self.base + path, data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"}, method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read().decode("utf-8"))

    def test_http_round_trip(self):
        status, body = self._get("/health")
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(body)["ok"])

        status, html = self._get("/")
        self.assertEqual(status, 200)
        self.assertIn("JUGAAD", html)

        status, compiled = self._post("/compile", {"utterances": hinglish_utterances(), "parser": "fixture"})
        self.assertEqual(status, 200)
        fp = compiled["fingerprint"]

        status, analysis = self._post("/analyze", {"fingerprint": fp})
        self.assertEqual(status, 200)
        self.assertEqual(len(analysis["analysis"]["conflicts"]), 1)

        status, clarified = self._post("/clarify", {"fingerprint": fp, "answer": "Sunday ko bhi bhej do"})
        self.assertEqual(status, 200)
        self.assertEqual(clarified["fingerprint"], RESOLVED_FP)

        status, real = self._post("/execute", {"fingerprint": clarified["fingerprint"], "event": "balance_updated",
                                               "state": STATE, "idempotency_key": "http-1"})
        self.assertEqual(status, 200)
        receipt_id = real["receipt"]["receipt_id"]

        status, replay = self._post("/execute", {"fingerprint": clarified["fingerprint"], "event": "balance_updated",
                                                 "state": STATE, "idempotency_key": "http-1"})
        self.assertEqual(status, 200)
        self.assertTrue(replay["receipt"]["replayed"])
        self.assertEqual(len(self.svc.dispatched), 1)

        status, conflict_err = self._post("/execute", {"fingerprint": clarified["fingerprint"], "event": "payment_received",
                                                       "state": STATE, "idempotency_key": "http-1"})
        self.assertEqual(status, 409)
        self.assertEqual(conflict_err["error"]["type"], "IdempotencyConflict")
        self.assertEqual(len(self.svc.dispatched), 1)

        status, fetched = self._get(f"/receipts/{receipt_id}")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(fetched)["receipt"]["receipt_id"], receipt_id)

        status, err = self._post("/analyze", {"fingerprint": "f" * 64})
        self.assertEqual(status, 404)
        self.assertIn("error", err)

    def test_malformed_or_negative_content_length_returns_400(self):
        import http.client

        for bad_len in ("abc", "-5"):
            conn = http.client.HTTPConnection("127.0.0.1", self.server.server_address[1], timeout=5)
            try:
                conn.putrequest("POST", "/analyze")
                conn.putheader("Content-Type", "application/json")
                conn.putheader("Content-Length", bad_len)
                conn.endheaders()
                resp = conn.getresponse()
                body = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(resp.status, 400, (bad_len, resp.status, body))
                self.assertEqual(body["error"]["type"], "BadRequest")
            finally:
                conn.close()


if __name__ == "__main__":
    unittest.main()
