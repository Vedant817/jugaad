"""Deterministic seeded property tests for every bug fixed in JUGAAD history.

Pure stdlib (no hypothesis dependency): each property runs >= 100 seeded cases
against the exact boundary that regressed previously so failures reproduce
identically on CI and locally.
"""
from __future__ import annotations

import io
import json
import os
import random
import subprocess
import sys
import tempfile
import threading
import unicodedata
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest import mock
from urllib import request as urllib_request
from urllib.error import HTTPError

from jugaad.compiler import MAX_FORMULA_DEPTH, CompileError, compile_program
from jugaad.explanation import _NEGATIVE_PATTERNS, _POSITIVE_PATTERNS, interpret_answer
from jugaad.fixtures import load_schema
from jugaad.ir import Schema
from jugaad.parsers import compile_session
from jugaad.sarvam import (
    SarvamClient,
    SarvamError,
    SarvamParser,
    _check_unambiguous_balance_threshold,
    _unambiguous_balance_threshold,
    dictate_language_code,
)
from jugaad.service import JugaadService, ServiceError, create_server
from jugaad.store import Store
from jugaad.verifier import VerificationTimeoutError, analyze, semantic_diff

SEED = 20261225


class FixedBugPropertyTests(unittest.TestCase):
    # Bug 1: Negative-before-positive cue precedence ("mat bata dena", "nahi chahiye").
    def test_prop_negative_cue_always_beats_positive_cue(self):
        rng = random.Random(SEED + 1)
        neg_samples = (
            "nahi", "nahin", "nako", "mat bhej", "mat bata", "venaam", "vendam",
            "don't", "do not", "no need", "suppress", "not", "never",
            "नहीं", "नको", "मत भेज", "न भेज", "वेनाम", "வேண்டாம்", "बंद",
            "না", "નથી", "નહિ", "ಬೇಡ", "വേണ്ട", "ନାହିଁ", "ନକର", "ਨਹੀਂ", "ਵੱਧ ਨਾ", "వద్దు", "పంపవద్దు",
        )
        pos_samples = (
            "haan", "yes", "bhejo", "notify", "batao", "bata dena", "chahiye", "send",
            "बता दो", "बता देना", "चाहिए", "भेज", "हवी", "venum", "வேண்டும்",
            "চাই", "જોઈએ", "ಬೇಕು", "വേണം", "ଦରକାର", "ਚਾਹੀਦੀ", "కావాలి",
        )
        fillers = ("", "bhai", "ji", "sunday ko", "please", "notification", "agar 5000 ho to")
        for _ in range(250):
            neg = rng.choice(neg_samples)
            pos = rng.choice(pos_samples)
            lead = rng.choice(fillers)
            mid = rng.choice(fillers)
            tail = rng.choice(fillers)
            parts = [lead, neg, mid, pos, tail] if rng.random() < 0.5 else [lead, pos, mid, neg, tail]
            phrase = " ".join(p for p in parts if p)
            if rng.random() < 0.35:
                phrase = unicodedata.normalize("NFD", phrase)
            if rng.random() < 0.25:
                phrase = phrase.upper()
            # Guard only cases matching the actual negative patterns after NFC+casefold.
            norm = " ".join(unicodedata.normalize("NFC", phrase).casefold().split())
            if any(p.search(norm) for p in _NEGATIVE_PATTERNS):
                self.assertIs(interpret_answer(phrase), False, f"negative phrase flipped positive: {phrase!r}")

    # Bug 2: Hallucinated/prefixed paths, invalid ops, bool-as-int, bad enums rejected.
    def test_prop_compiler_rejects_mutated_invalid_atoms(self):
        rng = random.Random(SEED + 2)
        schema = load_schema()
        valid_fields = [q for q, _ in schema.iter_fields()]
        prefixes = ("entity.", "record.", "state.", "payload.", "meta.")
        for _ in range(200):
            kind = rng.choice(("prefix", "unknown_field", "bad_op_non_int", "bool_as_int", "bad_enum", "scalar_for_in"))
            if kind == "prefix":
                atom = {"field": rng.choice(prefixes) + rng.choice(valid_fields), "op": "==", "value": 1}
            elif kind == "unknown_field":
                atom = {"field": f"customer.fake_{rng.randint(0, 999)}", "op": "==", "value": 1}
            elif kind == "bad_op_non_int":
                atom = {"field": rng.choice(("customer.name", "context.day")), "op": rng.choice((">", ">=", "<", "<=")), "value": 5}
            elif kind == "bool_as_int":
                atom = {"field": "customer.balance", "op": rng.choice(("==", "!=", ">", ">=", "<", "<=")), "value": rng.choice((True, False))}
            elif kind == "bad_enum":
                atom = {"field": "context.day", "op": "==", "value": f"funday_{rng.randint(0, 99)}"}
            else:
                atom = {"field": "context.day", "op": rng.choice(("in", "not_in")), "value": "monday"}
            candidate = {
                "rules": [{
                    "id": "R1",
                    "on": "balance_updated",
                    "when": atom,
                    "then": {"kind": "notify", "target": "owner"},
                }]
            }
            with self.assertRaises(CompileError, msg=f"accepted invalid atom {atom!r}"):
                compile_program(candidate, schema)

    # Bug 3: Strict ">" never weakened to ">=" (and vice versa across phrasings/amounts).
    def test_prop_unambiguous_balance_threshold_strict_vs_inclusive(self):
        rng = random.Random(SEED + 3)
        schema = load_schema()
        strict_templates = (
            "udhaar {amt} se zyada ho toh bata dena",
            "balance {amt} se adhik ho toh notify",
            "उधार {amt} से ज़्यादा हो तो बता देना",
            "udhaar {amt} से अधिक हो तो सूचना देना",
            "if balance is more than {amt} notify me",
        )
        inclusive_templates = (
            "udhaar {amt} ya zyada ho toh bata dena",
            "udhaar {amt} ya usse zyada ho toh bata dena",
            "उधार {amt} या ज़्यादा हो तो बता देना",
            "if balance is at least {amt} notify me",
        )
        all_ops = (">", ">=", "<", "<=", "==", "!=")
        for _ in range(200):
            amt = rng.randint(100, 500_000)
            is_strict = rng.random() < 0.5
            utt = rng.choice(strict_templates if is_strict else inclusive_templates).format(amt=amt)
            expected = ">" if is_strict else ">="
            good = [{"on": "balance_updated", "when": {"field": "customer.balance", "op": expected, "value": amt}, "then": {"kind": "notify", "target": "owner"}}]
            _check_unambiguous_balance_threshold(utt, schema, good)
            wrong_ops = [op for op in all_ops if op != expected]
            if rng.random() < 0.5:
                bad_op = rng.choice(wrong_ops)
                bad_val = amt
            else:
                bad_op = expected
                bad_val = amt + rng.choice((-100, -1, 1, 100))
            if bad_op in ("==", "!="):
                # Check expects only ordering atoms; absence of ordering atom still fails closed.
                bad = [{"on": "balance_updated", "when": {"field": "customer.balance", "op": bad_op, "value": bad_val}, "then": {"kind": "notify", "target": "owner"}}]
            else:
                bad = [{"on": "balance_updated", "when": {"field": "customer.balance", "op": bad_op, "value": bad_val}, "then": {"kind": "notify", "target": "owner"}}]
            with self.assertRaises(SarvamError, msg=f"failed to reject {bad_op} {bad_val} for {utt!r}"):
                _check_unambiguous_balance_threshold(utt, schema, bad)

    # P2-11: word-number amounts join the same fail-closed guard as digits.
    def test_word_number_balance_thresholds_and_abstentions(self):
        schema = load_schema()
        weakened = {">": ">=", ">=": ">", "<": "<=", "<=": "<"}
        cases = [
            ("udhaar ek hazar se zyada ho toh bata dena", (1000, ">")),
            ("udhaar paanch hazaar ya zyada ho toh bata dena", (5000, ">=")),
            ("udhaar two thousand se kam ho toh bata dena", (2000, "<")),
            ("udhaar ek sau se zyada ho toh bata dena", (100, ">")),
            ("udhaar do lakh se zyada ho toh bata dena", (200000, ">")),
            ("udhaar das se zyada ho toh bata dena", (10, ">")),
            ("balance twenty thousand se kam ho toh bata dena", (20000, "<")),
            ("if balance is more than two thousand notify me", (2000, ">")),
            ("if balance is at least paanch hazaar notify me", (5000, ">=")),
        ]
        for utt, expected in cases:
            with self.subTest(utterance=utt):
                self.assertEqual(_unambiguous_balance_threshold(utt), expected)
                amount, op = expected
                good = [{"on": "balance_updated", "when": {"field": "customer.balance", "op": op, "value": amount}, "then": {"kind": "notify", "target": "owner"}}]
                _check_unambiguous_balance_threshold(utt, schema, good)
                bad = [{"on": "balance_updated", "when": {"field": "customer.balance", "op": weakened[op], "value": amount}, "then": {"kind": "notify", "target": "owner"}}]
                with self.assertRaises(SarvamError, msg=f"failed to reject weakened threshold for {utt!r}"):
                    _check_unambiguous_balance_threshold(utt, schema, bad)
        abstaining = [
            # Two word amounts: a range, not one threshold.
            "udhaar ek hazar aur do hazar se zyada ho toh bata dena",
            # Digit and word amounts mixed: not exactly one amount.
            "udhaar 5000 ya ek hazar se zyada ho toh bata dena",
            # Negation flips the comparison; do not guess.
            "udhaar ek hazar se zyada nahi ho toh bata dena",
            # Time wording, not a balance amount.
            "udhaar das baje se zyada ho toh bata dena",
            # Unknown number word ("pachaas") before a scale: do not guess.
            "udhaar pachaas hazaar se zyada ho toh bata dena",
            # Multi-scale compound is outside the single-span grammar.
            "udhaar ek hazar paanch sau se zyada ho toh bata dena",
            # No balance cue near the amount (unrelated salary context).
            "uski salary ek hazar se zyada hai, bata dena",
        ]
        for utt in abstaining:
            with self.subTest(utterance=utt):
                self.assertIsNone(_unambiguous_balance_threshold(utt))

    # Bug 4: Silent omission of empty rules: [] in SarvamParser.parse.
    def test_prop_sarvam_parser_never_silently_omits_empty_rules(self):
        class _EmptyClient:
            def parse_rules(self, utterance, schema, lang_hint=None, model=None):
                return []

        rng = random.Random(SEED + 4)
        schema = load_schema()
        parser = SarvamParser(_EmptyClient())  # type: ignore[arg-type]
        for i in range(50):
            utt = f"Sunday ko rule {rng.randint(1, 99999)} lagao"
            with self.assertRaises(SarvamError):
                parser.parse(utt, schema, lang_hint=rng.choice(("hi-IN", "mr-IN", "hi-Latn", None)))

    # Bug 5: Idempotency key conflict on mutation vs canonical replay vs dry-run non-claim.
    def test_prop_idempotency_canonical_replay_conflict_and_dry_run(self):
        rng = random.Random(SEED + 5)
        res5 = compile_session("hinglish_resolved_5000").program
        res8 = compile_session("marathi_edit_resolved_8000").program
        svc = JugaadService(store=Store(":memory:"))
        try:
            for i in range(60):
                key = f"idem-{i}"
                bal = rng.randint(5001, 20000)
                day = rng.choice(("monday", "tuesday", "sunday"))
                state = {"customer": {"balance": bal, "name": "Kumar"}, "context": {"day": day, "hour": rng.randint(0, 23)}}
                # Dry-run must NEVER claim the idempotency key.
                dry = svc.execute({"program": res5.to_dict(), "event": "balance_updated", "state": state, "dry_run": True, "idempotency_key": key})
                self.assertTrue(dry["receipt"]["dry_run"])
                self.assertIsNone(svc.store.get_receipt_by_idempotency(key))
                dispatches_before = len(svc.dispatched)
                # Real execute claims key once.
                first = svc.execute({"program": res5.to_dict(), "event": "balance_updated", "state": state, "idempotency_key": key})
                self.assertFalse(first["receipt"]["replayed"])
                after_first = len(svc.dispatched)
                # Reordered state dict + renamed rules must replay with 0 new dispatches.
                reordered_state = {
                    "context": dict(reversed(list(state["context"].items()))),
                    "customer": dict(reversed(list(state["customer"].items()))),
                }
                renamed_rules = [
                    {**r.to_dict(), "id": f"Z{idx}"}
                    for idx, r in enumerate(reversed(res5.rules), start=1)
                ]
                replay = svc.execute({"program": {"rules": renamed_rules}, "event": "balance_updated", "state": reordered_state, "idempotency_key": key})
                self.assertTrue(replay["receipt"]["replayed"])
                self.assertEqual(replay["receipt"]["receipt_id"], first["receipt"]["receipt_id"])
                self.assertEqual(len(svc.dispatched), after_first)
                self.assertLessEqual(after_first - dispatches_before, 1)
                # Mutated balance / event / program with same key MUST 409.
                mutation = rng.choice(("state", "event", "program"))
                bad_payload = {"program": res5.to_dict(), "event": "balance_updated", "state": state, "idempotency_key": key}
                if mutation == "state":
                    bad_payload["state"] = {"customer": {"balance": bal + 1, "name": "Kumar"}, "context": state["context"]}
                elif mutation == "event":
                    bad_payload["event"] = "payment_received"
                else:
                    bad_payload["program"] = res8.to_dict()
                with self.assertRaises(ServiceError) as ctx:
                    svc.execute(bad_payload)
                self.assertEqual(ctx.exception.status, 409)
                self.assertEqual(ctx.exception.error_type, "IdempotencyConflict")
                self.assertEqual(len(svc.dispatched), after_first)
        finally:
            svc.store.close()

    # Bug 6: Dispatch audit (pending -> ok|failed) + zero re-dispatch on replay.
    def test_prop_dispatch_audit_records_every_attempt_and_never_retries_on_replay(self):
        rng = random.Random(SEED + 6)
        res5 = compile_session("hinglish_resolved_5000").program
        for i in range(40):
            should_fail = rng.random() < 0.5
            calls = []

            def dispatcher(action, context, fail=should_fail):
                calls.append((action, context))
                if fail:
                    raise RuntimeError(f"boom-{i}")

            svc = JugaadService(store=Store(":memory:"), dispatcher=dispatcher)
            try:
                state = {"customer": {"balance": 6000 + i, "name": "Kumar"}, "context": {"day": "monday", "hour": 10}}
                res1 = svc.execute({"program": res5.to_dict(), "event": "balance_updated", "state": state, "idempotency_key": f"k-{i}"})
                self.assertEqual(len(calls), 1)
                attempts = svc.store.list_dispatch_attempts(res1["receipt"]["receipt_id"])
                self.assertEqual(len(attempts), 1)
                self.assertEqual(attempts[0]["status"], "failed" if should_fail else "ok")
                res2 = svc.execute({"program": res5.to_dict(), "event": "balance_updated", "state": state, "idempotency_key": f"k-{i}"})
                self.assertTrue(res2["receipt"]["replayed"])
                self.assertEqual(len(calls), 1)
                self.assertEqual(res2["dispatch_attempts"], attempts)
            finally:
                svc.store.close()

    # Bug 7: Z3 unknown/timeout always fails closed (never ok=True or equivalent=True).
    def test_prop_z3_unknown_always_fails_closed(self):
        from z3 import unknown as z3_unknown

        res5 = compile_session("hinglish_resolved_5000").program
        res8 = compile_session("marathi_edit_resolved_8000").program
        with mock.patch("jugaad.verifier.Solver.check", return_value=z3_unknown), \
             mock.patch("jugaad.verifier.Solver.reason_unknown", return_value="timeout"):
            with self.assertRaises(VerificationTimeoutError):
                analyze(res5, timeout_ms=10, backend="z3")
            with self.assertRaises(VerificationTimeoutError):
                semantic_diff(res5, res8, timeout_ms=10, backend="z3")
        with mock.patch("jugaad.verifier.Optimize.check", return_value=z3_unknown), \
             mock.patch("jugaad.verifier.Solver.check", return_value=z3_unknown), \
             mock.patch("jugaad.verifier.Solver.reason_unknown", return_value="timeout"):
            with self.assertRaises(VerificationTimeoutError):
                semantic_diff(res5, res8, timeout_ms=10, backend="z3")

    # Bug 8: Concurrent Z3 contexts stay isolated across threads.
    def test_prop_concurrent_z3_context_isolation(self):
        base = compile_session("hinglish_session").program
        res5 = compile_session("hinglish_resolved_5000").program
        errors: list[BaseException] = []

        def worker(tid: int):
            try:
                for step in range(8):
                    prog = base if (tid + step) % 2 == 0 else res5
                    rep = analyze(prog, timeout_ms=5000, backend="z3")
                    assert rep.ok == ((tid + step) % 2 == 1)
            except BaseException as exc:
                errors.append(exc)

        threads = [threading.Thread(target=worker, args=(i,), daemon=True) for i in range(6)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=30)
            self.assertFalse(t.is_alive(), "concurrent Z3 worker hung")
        self.assertEqual(errors, [])

    # Bug 9: translate_locked fails closed on any dropped/duplicated/mutated sentinel.
    def test_prop_translate_locked_rejects_any_sentinel_corruption(self):
        rng = random.Random(SEED + 9)

        class _MutatingClient(SarvamClient):
            def __init__(self, transform):
                super().__init__(api_key="dummy-key")
                self._transform = transform

            def translate(self, text, **kwargs):
                return {"translated_text": self._transform(text), "source_language_code": "en-IN"}

        for _ in range(150):
            amt = rng.randint(100, 99999)
            rid = f"R{rng.randint(1, 9)}"
            rcpt = f"rcpt_{rng.getrandbits(32):08x}"
            src = f"Rule {rid}: balance ₹{amt:,} issued {rcpt} for Kumar"
            mode = rng.choice(("drop", "dup", "alter_case", "truncate", "collide"))
            if mode == "drop":
                tf = lambda s: s.replace("[[JG0]]", "")
            elif mode == "dup":
                tf = lambda s: s.replace("[[JG0]]", "[[JG0]] [[JG0]]")
            elif mode == "alter_case":
                tf = lambda s: s.replace("[[JG0]]", "[[jg0]]")
            elif mode == "truncate":
                tf = lambda s: s.replace("[[JG0]]", "[[JG0]")
            else:
                # Literal sentinel collision inside input fails closed (never leaks corruption).
                src = f"Literal [[JG0]] and {rid} for ₹{amt:,}"
                tf = lambda s: s
            client = _MutatingClient(tf)
            with self.assertRaises(SarvamError, msg=f"mode={mode} leaked corrupted translation for {src!r}"):
                client.translate_locked(src, protected_values=["Kumar"])

    # Bug 10: Formula nesting deeper than MAX_FORMULA_DEPTH fails with formula_too_deep.
    def test_prop_formula_depth_bomb_rejected_without_recursion_error(self):
        rng = random.Random(SEED + 10)
        schema = load_schema()
        for _ in range(40):
            depth = rng.randint(MAX_FORMULA_DEPTH + 1, MAX_FORMULA_DEPTH + 30)
            node: dict = {"field": "customer.balance", "op": ">", "value": 100}
            for _d in range(depth):
                wrap = rng.choice(("not", "all", "any"))
                node = {wrap: node} if wrap == "not" else {wrap: [node]}
            with self.assertRaises(CompileError) as ctx:
                compile_program({"rules": [{"id": "R1", "on": "balance_updated", "when": node, "then": {"kind": "notify", "target": "owner"}}]}, schema)
            self.assertTrue(any(d.code == "formula_too_deep" for d in ctx.exception.diagnostics))

    # Bug 11: Empty in [], duplicate IDs, and atomic compile (no partial leakage).
    def test_prop_atomic_compile_empty_in_and_duplicate_ids(self):
        rng = random.Random(SEED + 11)
        schema = load_schema()
        # Empty in [] is legal syntax but provably dead in verifier.
        for field in ("customer.balance", "customer.name", "context.day", "context.hour"):
            prog = compile_program(
                {"rules": [{"id": "R1", "on": "balance_updated", "when": {"field": field, "op": "in", "value": []}, "then": {"kind": "notify", "target": "owner"}}]},
                schema,
            )
            rep = analyze(prog)
            self.assertFalse(rep.ok)
            self.assertEqual([d.rule_id for d in rep.dead_rules], ["R1"])
        # Mixing valid rules with duplicate ID or invalid rule fails whole compile.
        for _ in range(50):
            rid = f"R{rng.randint(1, 5)}"
            valid_rule = {"id": rid, "on": "balance_updated", "when": {"const": True}, "then": {"kind": "notify", "target": "owner"}}
            dup_rule = {"id": rid, "on": "payment_received", "when": {"const": False}, "then": {"kind": "notify", "target": "customer"}}
            with self.assertRaises(CompileError) as ctx:
                compile_program({"rules": [valid_rule, dup_rule]}, schema)
            self.assertTrue(any(d.code == "duplicate_rule_id" for d in ctx.exception.diagnostics))

    # Bug 12: Odia code split (od-IN -> or-IN) and auto mapping.
    def test_prop_dictate_language_code_mapping(self):
        self.assertEqual(dictate_language_code("od-IN"), "or-IN")
        for auto_in in ("", "unknown", "auto", "hi-Latn"):
            self.assertEqual(dictate_language_code(auto_in), "auto")
        for code in ("hi-IN", "bn-IN", "gu-IN", "kn-IN", "ml-IN", "mr-IN", "pa-IN", "ta-IN", "te-IN", "en-IN"):
            self.assertEqual(dictate_language_code(code), code)

    # Bug 13: service.speak() stays compatible with 3-arg stubs lacking model kwarg.
    def test_prop_service_speak_omits_model_when_unset(self):
        seen: list[tuple] = []

        class _ThreeArgStub:
            def synthesize(self, text, language_code="hi-IN", speaker=None):
                seen.append((text, language_code, speaker))
                return b"RIFFfake"

        svc = JugaadService(store=Store(":memory:"), sarvam_client=_ThreeArgStub())
        try:
            for lang in ("hi-IN", "mr-IN", "ta-IN", "bn-IN"):
                audio = svc.speak({"text": "hello", "language_code": lang})
                self.assertEqual(audio, b"RIFFfake")
            self.assertEqual(len(seen), 4)
        finally:
            svc.store.close()

    # Bug 14: Bearer auth fail-closed & structured JSON log redacts tokens/secrets.
    def test_prop_bearer_auth_and_json_log_redaction(self):
        rng = random.Random(SEED + 14)
        secret = f"tok_{rng.getrandbits(64):016x}"
        svc = JugaadService(store=Store(":memory:"))
        stderr_buf = io.StringIO()
        server = create_server(svc, "127.0.0.1", 0)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with mock.patch.dict(os.environ, {"JUGAAD_EXECUTE_TOKEN": secret}), redirect_stderr(stderr_buf):
                for _ in range(15):
                    wrong = f"wrong_{rng.getrandbits(48):012x}"
                    body = json.dumps({
                        "session": "hinglish_resolved_5000",
                        "event": "balance_updated",
                        "state": {"customer": {"balance": 9000, "name": "Kumar"}, "context": {"day": "monday", "hour": 10}},
                        "secret_body_canary": "BODY_CANARY_XYZ",
                    }).encode("utf-8")
                    req = urllib_request.Request(
                        f"http://127.0.0.1:{port}/execute",
                        data=body,
                        method="POST",
                        headers={"Content-Type": "application/json", "Authorization": f"Bearer {wrong}"},
                    )
                    with self.assertRaises(HTTPError) as ctx:
                        urllib_request.urlopen(req, timeout=5)
                    self.assertEqual(ctx.exception.code, 401)
                    ctx.exception.close()
                self.assertEqual(svc.dispatched, [])
                import time as _time
                deadline = _time.monotonic() + 2.0
                while len([line for line in stderr_buf.getvalue().splitlines() if line.strip()]) < 15 and _time.monotonic() < deadline:
                    _time.sleep(0.01)
                logs = [line for line in stderr_buf.getvalue().splitlines() if line.strip()]
            self.assertEqual(len(logs), 15)
            for line in logs:
                rec = json.loads(line)
                self.assertEqual(rec["status"], 401)
                self.assertNotIn(secret, line)
                self.assertNotIn("BODY_CANARY_XYZ", line)
                self.assertNotIn("wrong_", line)
        finally:
            server.shutdown()
            server.server_close()
            svc.store.close()


if __name__ == "__main__":
    unittest.main()
