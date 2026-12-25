"""Tightly scoped offline tests for scripts/browser_voice_check.py."""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from jugaad.sarvam import DEFAULT_CHAT_MODEL, DEFAULT_STT_MODEL, DEFAULT_TTS_MODEL, MissingAPIKeyError, SarvamError

SCRIPT_PATH = Path(__file__).resolve().parents[1] / "scripts" / "browser_voice_check.py"


def _load_script():
    spec = importlib.util.spec_from_file_location("browser_voice_check", SCRIPT_PATH)
    module = importlib.util.module_from_spec(spec)
    assert spec is not None and spec.loader is not None
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


bvc = _load_script()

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


class _FakeBrowserSarvamClient:
    def __init__(self, *, fail_tts_question: bool = False, secret: str = "sk-browser-test-secret-999"):
        self._api_key = secret
        self.fail_tts_question = fail_tts_question
        self.tts_calls: list[dict] = []
        self.stt_calls: list[dict] = []
        self.chat_calls: list[dict] = []
        self._stt_idx = 0
        self._chat_idx = 0

    def synthesize(self, text, language_code="hi-IN", speaker=None, model=DEFAULT_TTS_MODEL):
        self.tts_calls.append({"text": text, "language_code": language_code, "model": model})
        if self.fail_tts_question and len(self.tts_calls) == 3:
            raise SarvamError(f"TTS failed api-subscription-key={self._api_key}")
        # Minimal valid RIFF/WAV header so browser <audio> treats it as audio/wav
        return b"RIFF\x24\x00\x00\x00WAVEfmt \x10\x00\x00\x00\x01\x00\x01\x00\x40\x1f\x00\x00\x80\x3e\x00\x00\x02\x00\x10\x00data\x00\x00\x00\x00"

    def transcribe(self, audio_path, language_code="unknown", mode="codemix", model=DEFAULT_STT_MODEL):
        self.stt_calls.append({"name": Path(audio_path).name, "language_code": language_code, "mode": mode})
        self._stt_idx += 1
        transcripts = [
            "Jab bhi kisi customer ka udhaar 5000 se zyada ho jaye toh mujhe bata dena lekin Sharma ji ko exclude kar dena",
            "Sunday ko kisi ke liye notification nahi chahiye",
            "Sunday ko bhi bhej do",
        ]
        return {"transcript": transcripts[self._stt_idx - 1], "language_code": "hi-IN", "request_id": f"req_{self._stt_idx}"}

    def parse_rules(self, utterance, schema, lang_hint=None, model=DEFAULT_CHAT_MODEL):
        self.chat_calls.append({"utterance": utterance, "lang_hint": lang_hint})
        self._chat_idx += 1
        return [RULE_1] if self._chat_idx == 1 else [RULE_2]


def _run_main(argv: list[str], client_factory=None) -> tuple[int, dict, str]:
    stdout = io.StringIO()
    stderr = io.StringIO()
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        code = bvc.main(argv, client_factory=client_factory) if client_factory else bvc.main(argv)
    raw = stdout.getvalue().strip()
    return code, (json.loads(raw) if raw else {}), stderr.getvalue()


class BrowserVoiceCheckUnitTests(unittest.TestCase):
    def test_budget_calculation_and_secret_redaction(self):
        self.assertEqual(bvc._compute_call_budget(2, True, True), {"tts": 4, "stt": 3, "chat": 2, "total": 9})
        self.assertEqual(bvc._compute_call_budget(2, False, False), {"tts": 0 + 1 + 0, "stt": 3, "chat": 2, "total": 6})
        redacted = bvc._redact("error api-subscription-key: sk-secret-123 sk-secret-123", "sk-secret-123")
        self.assertNotIn("sk-secret-123", redacted)
        self.assertIn("[REDACTED]", redacted)

    def test_live_mode_missing_key_skips_with_exit_2(self):
        def missing():
            raise MissingAPIKeyError("SARVAM_API_KEY is not set")

        with mock.patch.dict(os.environ, {}, clear=True):
            code, _, stderr = _run_main(["--mode", "live"], client_factory=missing)
        self.assertEqual(code, 2)
        self.assertIn("SKIPPED:", stderr)

    def test_missing_audio_file_fails_nonzero_before_live_calls(self):
        called = False

        def factory():
            nonlocal called
            called = True
            return _FakeBrowserSarvamClient()

        code, report, stderr = _run_main(["--mode", "live", "--rule-audio", "missing_rule.wav"], client_factory=factory)
        self.assertEqual(code, 1)
        self.assertFalse(called)
        self.assertEqual(report["failed_stage"], "input_validation")
        self.assertIn("FAILED [input_validation]", stderr)

    def test_start_browser_omits_no_sandbox_and_strips_api_key(self):
        captured = {}

        def fake_popen(cmd, **kwargs):
            captured["cmd"] = cmd
            captured["kwargs"] = kwargs
            return mock.MagicMock(pid=4242)

        with tempfile.TemporaryDirectory() as tmp:
            profile = Path(tmp) / "prof"
            with mock.patch.dict(os.environ, {"SARVAM_API_KEY": "sk-secret", "KEEP_ME": "1"}), \
                 mock.patch.object(bvc.subprocess, "Popen", side_effect=fake_popen):
                proc = bvc._start_browser_process("chrome.exe", profile)
        self.assertEqual(proc.pid, 4242)
        self.assertNotIn("--no-sandbox", captured["cmd"])
        self.assertIn(f"--user-data-dir={profile}", captured["cmd"])
        self.assertNotIn("SARVAM_API_KEY", captured["kwargs"]["env"])
        self.assertEqual(captured["kwargs"]["env"]["KEEP_ME"], "1")
        self.assertIs(captured["kwargs"]["stderr"], subprocess.DEVNULL)

    def test_devtools_active_port_parsing_and_graceful_close_reporting(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "DevToolsActivePort"
            self.assertIsNone(bvc._read_devtools_active_port(p))
            p.write_text("45123\n", encoding="utf-8")
            self.assertIsNone(bvc._read_devtools_active_port(p))
            p.write_text("45123\n/devtools/browser/abc\n", encoding="utf-8")
            self.assertEqual(bvc._read_devtools_active_port(p), (45123, "/devtools/browser/abc"))

            # Graceful close: Browser.close succeeds, never calls terminate/kill
            proc = mock.MagicMock(pid=5151)
            proc.poll.side_effect = [None, 0]
            cdp = mock.MagicMock()
            info = bvc._close_browser_gracefully(proc, cdp, Path(tmp))
            cdp.call.assert_called_once_with("Browser.close")
            cdp.close.assert_called_once()
            proc.terminate.assert_not_called()
            proc.kill.assert_not_called()
            self.assertEqual(info, {"browser_pid": 5151, "graceful_close": True, "surviving_pid": None})

            # Timeout on graceful close: reports surviving PID without force-kill
            stuck = mock.MagicMock(pid=6262)
            stuck.poll.side_effect = [None, None]
            stuck.wait.side_effect = subprocess.TimeoutExpired("chrome", 8.0)
            cdp2 = mock.MagicMock()
            info2 = bvc._close_browser_gracefully(stuck, cdp2, Path(tmp))
            stuck.terminate.assert_not_called()
            stuck.kill.assert_not_called()
            self.assertEqual(info2["browser_pid"], 6262)
            self.assertFalse(info2["graceful_close"])
            self.assertEqual(info2["surviving_pid"], 6262)


@unittest.skipUnless(bvc.find_browser() is not None, "no headless Chromium/Chrome/Edge installed")
class BrowserVoiceCheckIntegrationTests(unittest.TestCase):
    def test_offline_browser_workflow_runs_with_zero_live_calls(self):
        code, report, stderr = _run_main(["--mode", "offline"])
        self.assertEqual(code, 0, stderr)
        self.assertTrue(report["ok"])
        self.assertEqual(report["mode"], "offline")
        self.assertFalse(report["synthetic_audio_used"])
        self.assertEqual(report["call_budget"]["used"], {"tts": 0, "stt": 0, "chat": 0, "total": 0})
        stages = {s["name"]: s for s in report["stages"]}
        self.assertTrue(stages["browser_conflict_and_resolve"]["details"]["reask_verified"])
        self.assertEqual(stages["browser_dry_run_execute_replay"]["details"]["dispatched_count"], 1)
        self.assertEqual(stages["browser_dry_run_execute_replay"]["details"]["stored_receipts"], 1)
        self.assertEqual(stages["browser_dry_run_execute_replay"]["details"]["js_exceptions"], 0)
        self.assertTrue(report["browser_cleanup"]["graceful_close"])
        self.assertIsNone(report["browser_cleanup"]["surviving_pid"])

    def test_live_mode_end_to_end_with_stubbed_sarvam_client(self):
        client = _FakeBrowserSarvamClient()
        code, report, stderr = _run_main(["--mode", "live"], client_factory=lambda: client)
        self.assertEqual(code, 0, stderr)
        self.assertTrue(report["ok"])
        self.assertEqual(report["mode"], "live")
        self.assertTrue(report["synthetic_audio_used"])
        self.assertEqual(report["call_budget"]["planned"], {"tts": 4, "stt": 3, "chat": 2, "total": 9})
        self.assertEqual(report["call_budget"]["used"], {"tts": 4, "stt": 3, "chat": 2, "total": 9})
        self.assertEqual(report["call_budget"]["retries"], 0)
        stages = {s["name"]: s for s in report["stages"]}
        self.assertEqual(stages["browser_speak_question"]["details"]["audio_src_scheme"], "blob")
        self.assertEqual(stages["browser_dry_run_execute_replay"]["details"]["dispatched_count"], 1)
        self.assertEqual(stages["browser_dry_run_execute_replay"]["details"]["js_exceptions"], 0)
        self.assertTrue(report["browser_cleanup"]["graceful_close"])
        self.assertIsNone(report["browser_cleanup"]["surviving_pid"])

    def test_live_mode_failure_redacts_secret_and_does_not_retry(self):
        secret = "sk-browser-test-secret-999"
        client = _FakeBrowserSarvamClient(fail_tts_question=True, secret=secret)
        code, report, stderr = _run_main(["--mode", "live"], client_factory=lambda: client)
        self.assertEqual(code, 1)
        self.assertEqual(report["failed_stage"], "browser_speak_question")
        self.assertNotIn(secret, json.dumps(report))
        self.assertNotIn(secret, stderr)
        self.assertEqual(len(client.tts_calls), 3)
        self.assertEqual(report["call_budget"]["retries"], 0)


if __name__ == "__main__":
    unittest.main()
