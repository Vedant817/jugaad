"""Focused tests for the JUGAAD shopkeeper demo UI and packaged static assets."""
from __future__ import annotations

import base64
import json
import os
import threading
import tomllib
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

from jugaad.service import UI_DIR, UI_HTML, JugaadService, create_server
from jugaad.store import Store


class _StubSarvamClient:
    def transcribe(self, audio_path, language_code="unknown", mode="codemix"):
        assert Path(audio_path).read_bytes() == b"RIFFfakewav"
        return {
            "transcript": "Sunday ko bhi bhej do",
            "language_code": language_code,
            "request_id": "req_stub_1",
        }

    def synthesize(self, text, language_code="hi-IN", speaker=None):
        assert text
        assert language_code in ("hi-IN", "mr-IN", "ta-IN", "en-IN")
        return b"RIFF\x00\x00\x00\x00WAVE"


class UiAssetAndServingTests(unittest.TestCase):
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

    def _request(self, path: str, method: str = "GET"):
        req = urllib.request.Request(self.base + path, method=method)
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                return resp.status, dict(resp.headers), resp.read()
        except urllib.error.HTTPError as exc:
            body = exc.read()
            exc.close()
            return exc.code, dict(exc.headers), body

    def test_packaged_ui_assets_and_pyproject_data(self):
        for name in ("index.html", "styles.css", "app.js"):
            self.assertTrue((UI_DIR / name).is_file(), f"missing UI asset {name}")
        self.assertEqual(UI_HTML, (UI_DIR / "index.html").read_text(encoding="utf-8"))

        pyproject = tomllib.loads(Path(__file__).resolve().parents[1].joinpath("pyproject.toml").read_text("utf-8"))
        pkg_data = pyproject.get("tool", {}).get("setuptools", {}).get("package-data", {})
        self.assertIn("ui/*", pkg_data.get("jugaad", []))

    def test_serves_html_css_js_and_head(self):
        status, headers, body = self._request("/")
        self.assertEqual(status, 200)
        self.assertIn("text/html", headers["Content-Type"])
        html = body.decode("utf-8")
        for required_id in (
            "serverModePill",
            "startDemoBtn",
            "cancelDemoBtn",
            "demoProgress",
            "demoStatus",
            "step1Card",
            "step2Card",
            "step3Card",
            "receiptRailCard",
            "ruleRecordBtn",
            "ruleUploadInput",
            "utterances",
            "autoCompileToggle",
            "compileBtn",
            "conflictCard",
            "witnessGrid",
            "speakBtn",
            "reaskBtn",
            "answerRecordBtn",
            "answerUploadInput",
            "answer",
            "clarifyBtn",
            "dryBtn",
            "execBtn",
            "replayBtn",
            "receiptCard",
            "speakReceiptBtn",
            "historyList",
        ):
            self.assertIn(f'id="{required_id}"', html)

        status, headers, css = self._request("/ui/styles.css")
        self.assertEqual(status, 200)
        self.assertIn("text/css", headers["Content-Type"])
        self.assertIn("--paper", css.decode("utf-8"))

        status, headers, js = self._request("/ui/app.js")
        self.assertEqual(status, 200)
        self.assertIn("javascript", headers["Content-Type"])
        self.assertIn("/transcribe", js.decode("utf-8"))
        self.assertIn("/speak", js.decode("utf-8"))

        status, headers, head_body = self._request("/", method="HEAD")
        self.assertEqual(status, 200)
        self.assertEqual(head_body, b"")

    def test_guided_demo_cta_sequence_and_cancel_wiring(self):
        status, _, body = self._request("/")
        self.assertEqual(status, 200)
        html = body.decode("utf-8")
        js = (UI_DIR / "app.js").read_text(encoding="utf-8")
        css = (UI_DIR / "styles.css").read_text(encoding="utf-8")

        # Hero CTA + cancel control present in the served page.
        self.assertIn('id="startDemoBtn"', html)
        self.assertIn(">Start the demo</button>", html)
        self.assertIn('id="cancelDemoBtn"', html)
        self.assertIn(">Cancel demo</button>", html)
        self.assertIn('id="demoProgress"', html)
        for step in ("compile", "witness", "answer", "verified", "execute"):
            self.assertIn(f'data-demo-step="{step}"', html)
        self.assertIn("Sunday · Kumar · ₹5,001", html)
        self.assertIn("Skip Sunday", html)

        # Guided sequence reuses the existing handlers, in order, offline fixture.
        start = js.index("async function runGuidedDemo()")
        end = js.index("async function speakText", start)
        demo_js = js[start:end]
        self.assertIn("PRESETS.hinglish_session", demo_js)
        self.assertIn('"fixture"', demo_js)
        self.assertIn("Sunday ko notification nahi chahiye", demo_js)
        self.assertLess(
            demo_js.index("await compileAndAnalyze()"),
            demo_js.index("await applyClarification()"),
        )
        self.assertLess(
            demo_js.index("await applyClarification()"),
            demo_js.index("await runExecute(false)"),
        )
        # Same endpoints the manual buttons use, via the shared functions.
        for endpoint in ("/compile", "/analyze", "/clarify", "/execute"):
            self.assertIn(endpoint, js)

        # Start/cancel wiring and visible step highlighting.
        self.assertIn('$("startDemoBtn").addEventListener("click", runGuidedDemo)', js)
        self.assertIn('$("cancelDemoBtn").addEventListener("click"', js)
        self.assertIn("state.demoCancelled = true", js)
        self.assertIn("setDemoStep", demo_js)
        self.assertIn(".is-demo-active", css)
        self.assertIn(".demo-progress li.is-active", css)
        self.assertIn(".btn-hero", css)

    def test_rejects_unknown_or_traversal_ui_paths(self):
        for bad_path in ("/ui/missing.js", "/ui/../service.py", "/ui/index.html"):
            status, _, body = self._request(bad_path)
            self.assertEqual(status, 404, bad_path)
            payload = json.loads(body.decode("utf-8"))
            self.assertEqual(payload["error"]["type"], "NotFound")

    def test_offline_voice_endpoints_fail_honestly_without_key(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("SARVAM_API_KEY", None)
            health = self.svc.health()
            self.assertFalse(health["sarvam_configured"])
            self.assertEqual(health["default_parser"], "fixture")

            req = urllib.request.Request(
                self.base + "/transcribe",
                data=json.dumps({
                    "audio_base64": base64.b64encode(b"RIFFfakewav").decode("ascii"),
                    "filename": "rule.wav",
                    "language_code": "unknown",
                    "mode": "codemix",
                }).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(req, timeout=10)
            self.assertEqual(ctx.exception.code, 503)
            err = json.loads(ctx.exception.read().decode("utf-8"))
            ctx.exception.close()
            self.assertEqual(err["error"]["type"], "SarvamUnavailable")


class UiVoiceContractWithStubTests(unittest.TestCase):
    def setUp(self):
        self.store = Store(":memory:")
        self.svc = JugaadService(store=self.store, sarvam_client=_StubSarvamClient())
        self.server = create_server(self.svc, "127.0.0.1", 0)
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.store.close()

    def test_transcribe_and_speak_round_trip_with_stub(self):
        req = urllib.request.Request(
            self.base + "/transcribe",
            data=json.dumps({
                "audio_base64": base64.b64encode(b"RIFFfakewav").decode("ascii"),
                "filename": "answer.wav",
                "language_code": "unknown",
                "mode": "codemix",
            }).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            self.assertEqual(resp.status, 200)
            payload = json.loads(resp.read().decode("utf-8"))
            self.assertEqual(payload["transcript"], "Sunday ko bhi bhej do")

        speak_req = urllib.request.Request(
            self.base + "/speak",
            data=json.dumps({"text": "Agar Sunday ho aur Kumar ji ka udhaar ₹5,001 ho", "language_code": "hi-IN"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(speak_req, timeout=10) as resp:
            self.assertEqual(resp.status, 200)
            self.assertEqual(resp.headers["Content-Type"], "audio/wav")
            self.assertTrue(resp.read().startswith(b"RIFF"))


if __name__ == "__main__":
    unittest.main()
