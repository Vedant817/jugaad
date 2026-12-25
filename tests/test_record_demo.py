"""Focused offline tests for scripts/record_demo.py."""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import math
import os
import shutil
import struct
import sys
import tempfile
import unittest
import wave
from pathlib import Path
from unittest import mock

from jugaad.sarvam import DEFAULT_CHAT_MODEL, DEFAULT_STT_MODEL, DEFAULT_TTS_MODEL, MissingAPIKeyError, SarvamError

SCRIPT_PATH = Path(__file__).resolve().parents[1] / "scripts" / "record_demo.py"


def _load_script():
    spec = importlib.util.spec_from_file_location("record_demo", SCRIPT_PATH)
    module = importlib.util.module_from_spec(spec)
    assert spec is not None and spec.loader is not None
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


rd = _load_script()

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


def _make_pcm_wav(duration_s: float = 0.8, freq_hz: float = 440.0, sample_rate: int = 16000) -> bytes:
    buf = io.BytesIO()
    n_frames = int(duration_s * sample_rate)
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        frames = bytearray()
        for i in range(n_frames):
            val = int(8000 * math.sin(2.0 * math.pi * freq_hz * i / sample_rate))
            frames.extend(struct.pack("<h", val))
        wf.writeframes(bytes(frames))
    return buf.getvalue()


class _FakeDemoSarvamClient:
    def __init__(self, *, fail_tts_question: bool = False, secret: str = "sk-demo-rec-secret-777"):
        self._api_key = secret
        self.fail_tts_question = fail_tts_question
        self.tts_count = 0
        self.stt_count = 0
        self.chat_count = 0

    def synthesize(self, text, language_code="hi-IN", speaker=None, model=DEFAULT_TTS_MODEL):
        self.tts_count += 1
        if self.fail_tts_question and self.tts_count == 3:
            raise SarvamError(f"TTS error api-subscription-key={self._api_key}")
        # Vary tone/duration per synthetic clip
        return _make_pcm_wav(duration_s=0.6 + 0.1 * self.tts_count, freq_hz=330.0 + 60.0 * self.tts_count)

    def transcribe(self, audio_path, language_code="unknown", mode="codemix", model=DEFAULT_STT_MODEL):
        self.stt_count += 1
        transcripts = [
            "Jab bhi kisi customer ka udhaar 5000 se zyada ho jaye toh mujhe bata dena lekin Sharma ji ko exclude kar dena",
            "Sunday ko kisi ke liye notification nahi chahiye",
            "Sunday ko bhi bhej do",
        ]
        return {
            "transcript": transcripts[self.stt_count - 1],
            "language_code": "hi-IN",
            "request_id": f"req_demo_{self.stt_count}",
        }

    def parse_rules(self, utterance, schema, lang_hint=None, model=DEFAULT_CHAT_MODEL):
        self.chat_count += 1
        return [RULE_1] if self.chat_count == 1 else [RULE_2]


def _run_main(argv: list[str], client_factory=None) -> tuple[int, dict, str]:
    stdout = io.StringIO()
    stderr = io.StringIO()
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        code = rd.main(argv, client_factory=client_factory) if client_factory else rd.main(argv)
    raw = stdout.getvalue().strip()
    return code, (json.loads(raw) if raw else {}), stderr.getvalue()


class RecordDemoUnitTests(unittest.TestCase):
    def test_missing_api_key_skips_exit_2_without_output_file(self):
        def missing():
            raise MissingAPIKeyError("SARVAM_API_KEY is not set")

        with tempfile.TemporaryDirectory() as tmp:
            out_mp4 = Path(tmp) / "should_not_exist.mp4"
            with mock.patch.dict(os.environ, {}, clear=True):
                code, _, stderr = _run_main(["--out", str(out_mp4)], client_factory=missing)
            self.assertEqual(code, 2)
            self.assertIn("SKIPPED:", stderr)
            self.assertFalse(out_mp4.exists())

    def test_synthetic_only_restriction_rejects_external_audio_flags(self):
        with self.assertRaises(SystemExit) as ctx:
            rd.build_parser().parse_args(["--rule-audio", "foo.wav"])
        self.assertNotEqual(ctx.exception.code, 0)
        with self.assertRaises(SystemExit) as ctx:
            rd.build_parser().parse_args(["--answer-audio", "bar.wav"])
        self.assertNotEqual(ctx.exception.code, 0)

    def test_ffmpeg_subprocess_env_strips_sarvam_api_key(self):
        captured = {}

        def fake_run(cmd, **kwargs):
            captured["env"] = kwargs.get("env")
            return mock.MagicMock(returncode=0, stdout="ok", stderr="")

        with mock.patch.dict(os.environ, {"SARVAM_API_KEY": "sk-must-not-leak", "PATH": os.environ.get("PATH", "")}), \
             mock.patch.object(rd.subprocess, "run", side_effect=fake_run):
            out = rd._run_tool(["ffprobe", "-version"], label="ffprobe")
        self.assertEqual(out, "ok")
        self.assertNotIn("SARVAM_API_KEY", captured["env"])
        self.assertIn("PATH", captured["env"])


@unittest.skipUnless(
    rd.bvc.find_browser() is not None and shutil.which("ffmpeg") and shutil.which("ffprobe"),
    "requires headless Chromium/Chrome/Edge + ffmpeg + ffprobe",
)
class RecordDemoIntegrationTests(unittest.TestCase):
    def test_stubbed_live_generates_verified_1080p_mp4_with_exact_budget(self):
        client = _FakeDemoSarvamClient()
        with tempfile.TemporaryDirectory() as tmp:
            out_mp4 = Path(tmp) / "walkthrough.mp4"
            code, report, stderr = _run_main(["--mode", "live", "--out", str(out_mp4)], client_factory=lambda: client)
            self.assertEqual(code, 0, stderr)
            self.assertTrue(report["ok"])
            self.assertTrue(report["published"])
            self.assertEqual(report["walkthrough_kind"], "edited_stage_walkthrough")
            self.assertTrue(report["synthetic_audio_used"])
            self.assertTrue(report["local_in_memory_dispatcher"])
            self.assertEqual(report["call_budget"]["planned"], {"tts": 4, "stt": 3, "chat": 2, "total": 9})
            self.assertEqual(report["call_budget"]["used"], {"tts": 4, "stt": 3, "chat": 2, "total": 9})
            self.assertEqual(report["call_budget"]["retries"], 0)
            self.assertTrue(report["browser_cleanup"]["graceful_close"])
            self.assertIsNone(report["browser_cleanup"]["surviving_pid"])
            self.assertTrue(out_mp4.is_file())
            self.assertGreater(out_mp4.stat().st_size, 10000)

            probed = rd.probe_media(shutil.which("ffprobe"), out_mp4)
            streams = {s["codec_type"]: s for s in probed["streams"]}
            self.assertIn("video", streams)
            self.assertIn("audio", streams)
            self.assertEqual(streams["video"]["width"], 1920)
            self.assertEqual(streams["video"]["height"], 1080)
            dur = float(probed["format"]["duration"])
            self.assertGreater(dur, 80.0)
            self.assertLess(dur, 130.0)

            stage_audio = {s["key"]: s["audio"] for s in report["video"]["stages"]}
            self.assertEqual(stage_audio["02_rule1"], "tts_1")
            self.assertEqual(stage_audio["03_rule2"], "tts_2")
            self.assertEqual(stage_audio["06_speak_question"], "tts_3")
            self.assertEqual(stage_audio["07_answer_upload"], "tts_4")

    def test_failed_assertion_does_not_publish_mp4_and_redacts_secret(self):
        secret = "sk-demo-rec-secret-777"
        client = _FakeDemoSarvamClient(fail_tts_question=True, secret=secret)
        with tempfile.TemporaryDirectory() as tmp:
            out_mp4 = Path(tmp) / "must_not_publish.mp4"
            code, report, stderr = _run_main(["--mode", "live", "--out", str(out_mp4)], client_factory=lambda: client)
            self.assertEqual(code, 1)
            self.assertFalse(report["ok"])
            self.assertFalse(report["published"])
            self.assertEqual(report["failed_stage"], "browser_speak_question")
            self.assertNotIn(secret, json.dumps(report))
            self.assertNotIn(secret, stderr)
            self.assertFalse(out_mp4.exists())


if __name__ == "__main__":
    unittest.main()
