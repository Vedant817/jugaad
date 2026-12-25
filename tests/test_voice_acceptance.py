"""Offline mocked tests for scripts/voice_acceptance.py."""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from jugaad.sarvam import DEFAULT_CHAT_MODEL, DEFAULT_STT_MODEL, DEFAULT_TTS_MODEL, MissingAPIKeyError, SarvamError

SCRIPT_PATH = Path(__file__).resolve().parents[1] / "scripts" / "voice_acceptance.py"


def _load_script():
    spec = importlib.util.spec_from_file_location("voice_acceptance", SCRIPT_PATH)
    module = importlib.util.module_from_spec(spec)
    assert spec is not None and spec.loader is not None
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


va = _load_script()

RULE_1 = {
    "on": "balance_updated",
    "when": {
        "all": [
            {"field": "customer.balance", "op": ">", "value": 5000},
            {"field": "customer.name", "op": "!=", "value": "Sharma"},
        ]
    },
    "then": {"kind": "notify", "target": "owner"},
}
RULE_2 = {
    "on": "balance_updated",
    "when": {"field": "context.day", "op": "==", "value": "sunday"},
    "then": {"kind": "suppress_notify", "target": "owner"},
}


class FakeVoiceSarvamClient:
    """Offline mock implementing only the SarvamClient surface used by the script."""

    def __init__(
        self,
        *,
        rule_transcripts: list[str] | None = None,
        answer_transcript: str = "Sunday ko bhi bhej do",
        parsed_rules: list[list[dict]] | None = None,
        fail_on: tuple[str, int] | None = None,
        error: Exception | None = None,
        api_key: str = "sk-super-secret-value-12345",
    ):
        self._api_key = api_key
        self.rule_transcripts = rule_transcripts if rule_transcripts is not None else [
            "Jab bhi kisi customer ka udhaar 5000 se zyada ho jaye toh mujhe bata dena lekin Sharma ji ko exclude kar dena",
            "Sunday ko kisi ke liye notification nahi chahiye",
        ]
        self.answer_transcript = answer_transcript
        self.parsed_rules = parsed_rules if parsed_rules is not None else [[RULE_1], [RULE_2]]
        self.fail_on = fail_on
        self.error = error
        self.tts_calls: list[dict] = []
        self.stt_calls: list[dict] = []
        self.chat_calls: list[dict] = []
        self.seen_audio_paths: list[Path] = []
        self._stt_idx = 0
        self._chat_idx = 0

    def _maybe_fail(self, kind: str, call_num: int) -> None:
        if self.fail_on == (kind, call_num):
            raise self.error or SarvamError(f"boom {kind} #{call_num} key={self._api_key}")

    def synthesize(self, text, language_code="hi-IN", speaker=None, model=DEFAULT_TTS_MODEL):
        self.tts_calls.append({"text": text, "language_code": language_code, "speaker": speaker, "model": model})
        self._maybe_fail("tts", len(self.tts_calls))
        return f"RIFF-SYNTH-{len(self.tts_calls)}".encode("ascii")

    def transcribe(self, audio_path, language_code="unknown", mode="codemix", model=DEFAULT_STT_MODEL):
        path = Path(audio_path)
        self.seen_audio_paths.append(path)
        self.stt_calls.append({"name": path.name, "language_code": language_code, "mode": mode, "model": model})
        self._maybe_fail("stt", len(self.stt_calls))
        if self._stt_idx < len(self.rule_transcripts):
            text = self.rule_transcripts[self._stt_idx]
        else:
            text = self.answer_transcript
        self._stt_idx += 1
        return {"transcript": text, "language_code": "hi-IN", "request_id": f"req_{self._stt_idx}"}

    def parse_rules(self, utterance, schema, lang_hint=None, model=DEFAULT_CHAT_MODEL):
        self.chat_calls.append({"utterance": utterance, "lang_hint": lang_hint, "model": model})
        self._maybe_fail("chat", len(self.chat_calls))
        rules = self.parsed_rules[self._chat_idx]
        self._chat_idx += 1
        return rules


def _run_main(argv: list[str], client_factory) -> tuple[int, dict, str]:
    stdout = io.StringIO()
    stderr = io.StringIO()
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        code = va.main(argv, client_factory=client_factory)
    raw_out = stdout.getvalue().strip()
    payload = json.loads(raw_out) if raw_out else {}
    return code, payload, stderr.getvalue()


class VoiceAcceptanceTests(unittest.TestCase):
    def test_synthetic_happy_path_notify_and_temp_cleanup(self):
        client = FakeVoiceSarvamClient()
        code, report, stderr = _run_main([], lambda: client)
        self.assertEqual(code, 0, stderr)
        self.assertEqual(stderr, "")
        self.assertTrue(report["ok"])
        self.assertEqual(report["audio_mode"], "synthetic_only")
        self.assertTrue(report["synthetic_audio_used"])
        self.assertEqual(report["audio_sources"]["rules"], "synthetic_bulbul")
        self.assertEqual(report["audio_sources"]["clarification"], "synthetic_bulbul")
        self.assertEqual(report["audio_sources"]["answer"], "synthetic_bulbul")
        self.assertIn("warning", report)

        # Exact call budget: 4 TTS (2 rules + 1 clarification + 1 answer), 3 STT, 2 chat = 9 calls, 0 retries.
        expected_budget = {"tts": 4, "stt": 3, "chat": 2, "total": 9}
        self.assertEqual(report["call_budget"]["planned"], expected_budget)
        self.assertEqual(report["call_budget"]["used"], expected_budget)
        self.assertEqual(report["call_budget"]["retries"], 0)
        self.assertEqual(len(client.tts_calls), 4)
        self.assertEqual(len(client.stt_calls), 3)
        self.assertEqual(len(client.chat_calls), 2)

        # Temporary synthetic audio must be cleaned up after exit.
        for path in client.seen_audio_paths:
            self.assertFalse(path.exists(), f"temp file leaked: {path}")

        # Clarification text includes solver witness details.
        self.assertIn("Sunday", client.tts_calls[2]["text"])
        self.assertIn("₹5,001", client.tts_calls[2]["text"])

        # Every stage records elapsed time.
        stages = {s["name"]: s for s in report["stages"]}
        self.assertEqual(stages["verify_conflict"]["status"], "ok")
        self.assertEqual(stages["verify_conflict"]["details"]["conflict"]["witness"]["context"]["day"], "sunday")
        self.assertEqual(stages["verify_conflict"]["details"]["conflict"]["witness"]["customer"]["balance"], 5001)
        self.assertTrue(stages["verify_conflict"]["details"]["sharma_exception_verified"])
        self.assertEqual(stages["interpret_and_resolve"]["details"]["preferred_rule"], "R1")
        self.assertTrue(stages["reverify"]["details"]["ok"])
        self.assertGreaterEqual(report["total_elapsed_ms"], 0.0)
        for stage in report["stages"]:
            self.assertGreaterEqual(stage["elapsed_ms"], 0.0)

        dry = {item["scenario"]: item for item in stages["dry_run"]["details"]["scenarios"]}
        self.assertIs(dry["sunday_kumar_5001"]["notify_owner"], True)
        self.assertIs(dry["sunday_kumar_6000"]["notify_owner"], True)
        self.assertIs(dry["monday_kumar_5001"]["notify_owner"], True)
        self.assertIsNone(dry["monday_kumar_5000"]["notify_owner"])
        self.assertIs(dry["sunday_sharma_6000"]["notify_owner"], False)
        self.assertIsNone(dry["monday_sharma_6000"]["notify_owner"])

    def test_user_supplied_audio_inputs_skip_rule_and_answer_tts(self):
        client = FakeVoiceSarvamClient(answer_transcript="Sunday ko mat bhejo")
        with tempfile.TemporaryDirectory() as tmp:
            rule1 = Path(tmp) / "supplied_r1.wav"
            rule2 = Path(tmp) / "supplied_r2.wav"
            ans = Path(tmp) / "supplied_ans.wav"
            for p in (rule1, rule2, ans):
                p.write_bytes(b"RIFFsupplied")
            code, report, stderr = _run_main(
                [
                    "--rule-audio", str(rule1),
                    "--rule-audio", str(rule2),
                    "--answer-audio", str(ans),
                    "--expected-outcome", "suppress",
                ],
                lambda: client,
            )
            self.assertEqual(code, 0, stderr)
            # User-supplied files must remain untouched.
            for p in (rule1, rule2, ans):
                self.assertTrue(p.exists())

        self.assertEqual(report["audio_mode"], "user_supplied_rules_and_answer")
        self.assertEqual(report["audio_sources"]["rules"], "user_supplied_file")
        self.assertEqual(report["audio_sources"]["clarification"], "synthetic_bulbul")
        self.assertEqual(report["audio_sources"]["answer"], "user_supplied_file")
        self.assertNotIn("real_human", json.dumps(report))
        self.assertNotIn("warning", report)
        self.assertIn("provenance_note", report)
        self.assertIn("unverified", report["provenance_note"])

        expected_budget = {"tts": 1, "stt": 3, "chat": 2, "total": 6}
        self.assertEqual(report["call_budget"]["planned"], expected_budget)
        self.assertEqual(report["call_budget"]["used"], expected_budget)
        self.assertEqual([s["status"] for s in report["stages"] if s["name"] in ("tts_rules", "tts_answer")], ["skipped", "skipped"])

        stages = {s["name"]: s for s in report["stages"]}
        self.assertTrue(all(item["source"] == "user_supplied_file" for item in stages["stt_rules"]["details"]["items"]))
        self.assertEqual(stages["stt_answer"]["details"]["source"], "user_supplied_file")
        self.assertEqual(stages["interpret_and_resolve"]["details"]["preferred_rule"], "R2")
        dry = {item["scenario"]: item for item in stages["dry_run"]["details"]["scenarios"]}
        self.assertIs(dry["sunday_kumar_5001"]["notify_owner"], False)
        self.assertIs(dry["sunday_kumar_6000"]["notify_owner"], False)
        self.assertIs(dry["monday_kumar_5001"]["notify_owner"], True)
        self.assertIs(dry["sunday_sharma_6000"]["notify_owner"], False)

    def test_missing_sharma_exception_fails_nonzero(self):
        no_sharma = {
            "on": "balance_updated",
            "when": {"field": "customer.balance", "op": ">", "value": 5000},
            "then": {"kind": "notify", "target": "owner"},
        }
        client = FakeVoiceSarvamClient(parsed_rules=[[no_sharma], [RULE_2]])
        code, report, stderr = _run_main([], lambda: client)
        self.assertEqual(code, 1)
        self.assertFalse(report["ok"])
        self.assertEqual(report["failed_stage"], "verify_conflict")
        self.assertIn("Sharma", report["error"])
        self.assertIn("FAILED [verify_conflict]", stderr)
        # Stopped before clarification TTS and answer STT.
        self.assertEqual(report["call_budget"]["used"], {"tts": 2, "stt": 2, "chat": 2, "total": 6})

    def test_wrong_threshold_rejected_by_parser_guard(self):
        wrong_threshold = {
            "on": "balance_updated",
            "when": {
                "all": [
                    {"field": "customer.balance", "op": ">", "value": 6000},
                    {"field": "customer.name", "op": "!=", "value": "Sharma"},
                ]
            },
            "then": {"kind": "notify", "target": "owner"},
        }
        client = FakeVoiceSarvamClient(parsed_rules=[[wrong_threshold], [RULE_2]])
        code, report, stderr = _run_main([], lambda: client)
        self.assertEqual(code, 1)
        self.assertFalse(report["ok"])
        self.assertEqual(report["failed_stage"], "extract_and_compile")
        self.assertIn("SarvamError", report["error"])
        self.assertIn("balance threshold mismatch", report["error"])
        self.assertIn("'> 5000'", report["error"])
        self.assertIn("'> 6000'", report["error"])
        self.assertIn("FAILED [extract_and_compile]", stderr)
        # Fail closed on utterance 1: no second chat call, clarification TTS, or answer calls.
        self.assertEqual(report["call_budget"]["used"], {"tts": 2, "stt": 2, "chat": 1, "total": 5})
        self.assertEqual(len(client.tts_calls), 2)
        self.assertEqual(len(client.stt_calls), 2)
        self.assertEqual(len(client.chat_calls), 1)

    def test_wrong_threshold_fails_boundary_witness_check(self):
        wrong_threshold = {
            "on": "balance_updated",
            "when": {
                "all": [
                    {"field": "customer.balance", "op": ">", "value": 6000},
                    {"field": "customer.name", "op": "!=", "value": "Sharma"},
                ]
            },
            "then": {"kind": "notify", "target": "owner"},
        }
        # Unsupported multi-scale word amount lets the parser's threshold guard
        # abstain so the verifier boundary-witness assertion is exercised independently.
        client = FakeVoiceSarvamClient(
            rule_transcripts=[
                "Jab bhi kisi customer ka udhaar paanch hazaar paanch sau se zyada ho jaye toh mujhe bata dena lekin Sharma ji ko exclude kar dena",
                "Sunday ko kisi ke liye notification nahi chahiye",
            ],
            parsed_rules=[[wrong_threshold], [RULE_2]],
        )
        code, report, stderr = _run_main([], lambda: client)
        self.assertEqual(code, 1)
        self.assertFalse(report["ok"])
        self.assertEqual(report["failed_stage"], "verify_conflict")
        self.assertIn("5001", report["error"])
        self.assertIn("6001", report["error"])
        self.assertIn("FAILED [verify_conflict]", stderr)
        # Stopped before clarification TTS and answer TTS/STT.
        self.assertEqual(report["call_budget"]["used"], {"tts": 2, "stt": 2, "chat": 2, "total": 6})

    def test_wrong_transcribed_answer_fails_nonzero(self):
        client = FakeVoiceSarvamClient(answer_transcript="Sunday ko mat bhejo")
        code, report, stderr = _run_main(["--expected-outcome", "notify"], lambda: client)
        self.assertEqual(code, 1)
        self.assertEqual(report["failed_stage"], "interpret_and_resolve")
        self.assertIn("expected notify=True", report["error"])
        self.assertIn("FAILED [interpret_and_resolve]", stderr)

    def test_sarvam_error_redacts_secret_and_does_not_retry(self):
        secret = "sk-do-not-leak-987654321"
        client = FakeVoiceSarvamClient(
            api_key=secret,
            fail_on=("stt", 1),
            error=SarvamError(f"POST /speech-to-text failed api-subscription-key: {secret} raw={secret}"),
        )
        code, report, stderr = _run_main([], lambda: client)
        self.assertEqual(code, 1)
        self.assertEqual(report["failed_stage"], "stt_rules")
        self.assertNotIn(secret, json.dumps(report))
        self.assertNotIn(secret, stderr)
        self.assertIn("[REDACTED]", report["error"])
        # Exactly one STT attempt: no retry loop.
        self.assertEqual(len(client.stt_calls), 1)
        self.assertEqual(report["call_budget"]["retries"], 0)
        for path in client.seen_audio_paths:
            self.assertFalse(path.exists())

    def test_missing_user_supplied_audio_file_fails_before_api_calls(self):
        called = False

        def factory():
            nonlocal called
            called = True
            return FakeVoiceSarvamClient()

        code, report, stderr = _run_main(["--rule-audio", "does_not_exist.wav"], factory)
        self.assertEqual(code, 1)
        self.assertFalse(called)
        self.assertEqual(report["failed_stage"], "input_validation")
        self.assertIn("FAILED [input_validation]", stderr)

    def test_single_user_supplied_rule_file_hybrid_budget(self):
        client = FakeVoiceSarvamClient(
            rule_transcripts=["Udhaar 5000 se zyada Sharma chhod ke aur Sunday ko mat bhejo"],
            parsed_rules=[[RULE_1, RULE_2]],
        )
        with tempfile.TemporaryDirectory() as tmp:
            combined = Path(tmp) / "combined.wav"
            combined.write_bytes(b"RIFFcombined")
            code, report, stderr = _run_main(["--rule-audio", str(combined)], lambda: client)
        self.assertEqual(code, 0, stderr)
        self.assertEqual(report["audio_mode"], "hybrid")
        self.assertEqual(report["audio_sources"]["rules"], "user_supplied_file")
        self.assertEqual(report["audio_sources"]["answer"], "synthetic_bulbul")
        self.assertNotIn("real_human", json.dumps(report))
        self.assertIn("warning", report)
        self.assertIn("provenance_note", report)
        # 2 TTS (clarification + synthetic answer), 2 STT (1 combined rule + 1 answer), 1 chat = 5 total.
        expected_budget = {"tts": 2, "stt": 2, "chat": 1, "total": 5}
        self.assertEqual(report["call_budget"]["planned"], expected_budget)
        self.assertEqual(report["call_budget"]["used"], expected_budget)

    def test_missing_api_key_skips_with_exit_2(self):
        def factory():
            raise MissingAPIKeyError("SARVAM_API_KEY is not set")

        stdout = io.StringIO()
        stderr = io.StringIO()
        with mock.patch.dict(os.environ, {}, clear=True):
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                code = va.main([], client_factory=factory)
        self.assertEqual(code, 2)
        self.assertIn("SKIPPED:", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
