"""Tests for the Samvaad import bundle and scripts/verify_samvaad_bundle.py."""
from __future__ import annotations

import contextlib
import copy
import importlib.util
import io
import json
import os
import threading
import time
import unittest
from pathlib import Path
from unittest import mock
from urllib import error, request

from jugaad.agent_tools import (
    SAMVAAD_SIGNATURE_HEADER,
    SAMVAAD_TIMESTAMP_HEADER,
    build_agent_openapi_spec,
    build_voice_agent_blueprint,
    compute_samvaad_signature,
    verify_samvaad_signature,
)
from jugaad.service import JugaadService, make_handler
from http.server import ThreadingHTTPServer

ROOT = Path(__file__).resolve().parents[1]
PRODUCTION_BASE_URL = "https://jugaad-eight.vercel.app"


def load_verifier():
    path = ROOT / "scripts" / "verify_samvaad_bundle.py"
    spec = importlib.util.spec_from_file_location("verify_samvaad_bundle_under_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class SamvaadBundleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.verifier = load_verifier()
        cls.spec, cls.blueprint = cls.verifier.load_bundle()

    def test_offline_validation_passes_on_committed_bundle(self):
        self.assertEqual(self.verifier.validate_bundle(self.spec, self.blueprint), [])
        self.assertEqual(self.spec["openapi"], "3.1.0")
        self.assertEqual(self.spec["servers"][0]["url"], PRODUCTION_BASE_URL)
        self.assertEqual(
            self.blueprint["openapi_url"],
            f"{PRODUCTION_BASE_URL}/agent/openapi.json",
        )

    def test_builder_output_matches_bundle_for_production_base(self):
        self.assertEqual(
            self.spec, build_agent_openapi_spec(PRODUCTION_BASE_URL)
        )
        self.assertEqual(
            self.blueprint, build_voice_agent_blueprint(PRODUCTION_BASE_URL)
        )
        self.assertEqual(len(self.verifier.extract_operation_ids(self.spec)), 3)

    def test_main_offline_succeeds_and_prints_json_summary(self):
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            code = self.verifier.main([])
        self.assertEqual(code, 0)
        summary = json.loads(stdout.getvalue())
        self.assertTrue(summary["ok"])
        self.assertEqual(summary["errors"], [])
        self.assertEqual(summary["bundle"]["server"], PRODUCTION_BASE_URL)

    def test_wrong_server_fails_validation(self):
        spec = copy.deepcopy(self.spec)
        spec["servers"][0]["url"] = "http://127.0.0.1:8000"
        errors = self.verifier.validate_bundle(spec, self.blueprint)
        self.assertTrue(errors)
        self.assertTrue(any("server" in e for e in errors), errors)

    def test_missing_operation_id_fails_validation(self):
        spec = copy.deepcopy(self.spec)
        del spec["paths"]["/agent/tools/clarify"]["post"]["operationId"]
        errors = self.verifier.validate_bundle(spec, self.blueprint)
        self.assertTrue(errors)
        self.assertTrue(any("operationId" in e for e in errors), errors)

    def test_missing_path_fails_validation(self):
        spec = copy.deepcopy(self.spec)
        del spec["paths"]["/agent/tools/execute"]
        errors = self.verifier.validate_bundle(spec, self.blueprint)
        self.assertTrue(errors)

    def test_tools_mismatch_fails_validation(self):
        blueprint = copy.deepcopy(self.blueprint)
        blueprint["tools"] = blueprint["tools"][:2]
        errors = self.verifier.validate_bundle(self.spec, blueprint)
        self.assertTrue(errors)
        self.assertTrue(any("tools" in e for e in errors), errors)

    def test_prompt_invariant_tamper_fails_validation(self):
        blueprint = copy.deepcopy(self.blueprint)
        blueprint["system_prompt"] = blueprint["system_prompt"].replace(
            "verbatim", "exactly"
        )
        errors = self.verifier.validate_bundle(self.spec, blueprint)
        self.assertTrue(errors)
        self.assertTrue(any("verbatim" in e for e in errors), errors)

    def test_openapi_webhooks_and_blueprint_security_metadata(self):
        webhooks = self.spec.get("webhooks") or {}
        self.assertEqual(set(webhooks.keys()), {"jugaad_call_on_start", "jugaad_call_on_end"})
        self.assertEqual(
            self.blueprint["lifecycle_hooks"]["on_start"],
            f"{PRODUCTION_BASE_URL}/agent/hooks/on-start",
        )
        self.assertEqual(
            self.blueprint["webhook_security"]["scheme"],
            "HMAC-SHA256",
        )

    def test_hmac_signature_verification_and_replay_protection(self):
        secret = "whsec_unit_test_secret"
        raw = b'{"call_id":"c1","lang":"hi-IN"}'
        now = 1_700_000_000.0
        ts = str(int(now))
        sig = compute_samvaad_signature(raw, ts, secret)

        ok, reason = verify_samvaad_signature(raw, ts, sig, secret, now=now)
        self.assertTrue(ok, reason)

        ok_prefixed, _ = verify_samvaad_signature(raw, ts, f"sha256={sig}", secret, now=now)
        self.assertTrue(ok_prefixed)

        ok_bad_body, _ = verify_samvaad_signature(b'{"call_id":"tampered"}', ts, sig, secret, now=now)
        self.assertFalse(ok_bad_body)

        ok_stale, stale_reason = verify_samvaad_signature(raw, ts, sig, secret, now=now + 900)
        self.assertFalse(ok_stale)
        self.assertIn("replay", stale_reason)

        ok_missing, _ = verify_samvaad_signature(raw, None, sig, secret, now=now)
        self.assertFalse(ok_missing)

    def test_hooks_hmac_enforcement_and_simulate_trace_http(self):
        svc = JugaadService()
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(svc))
        port = httpd.server_address[1]
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        try:
            def _post(path, body, extra_headers=None):
                data = json.dumps(body).encode("utf-8")
                hdrs = {"Content-Type": "application/json", **(extra_headers or {})}
                req = request.Request(f"http://127.0.0.1:{port}{path}", data=data, headers=hdrs, method="POST")
                try:
                    with request.urlopen(req, timeout=10) as resp:
                        return resp.status, json.loads(resp.read().decode("utf-8"))
                except error.HTTPError as exc:
                    return exc.code, json.loads(exc.read().decode("utf-8"))

            secret = "whsec_http_test"
            with mock.patch.dict(os.environ, {"JUGAAD_SAMVAAD_WEBHOOK_SECRET": secret}):
                # Missing signature -> 401 fail-closed
                code, _ = _post("/agent/hooks/on-start", {"call_id": "call_1", "lang": "hi-IN"})
                self.assertEqual(code, 401)

                # Valid signature -> 200
                payload = {"call_id": "call_1", "lang": "hi-IN"}
                raw = json.dumps(payload).encode("utf-8")
                ts = str(int(time.time()))
                sig = compute_samvaad_signature(raw, ts, secret)
                req = request.Request(
                    f"http://127.0.0.1:{port}/agent/hooks/on-start",
                    data=raw,
                    headers={
                        "Content-Type": "application/json",
                        SAMVAAD_TIMESTAMP_HEADER: ts,
                        SAMVAAD_SIGNATURE_HEADER: sig,
                    },
                    method="POST",
                )
                with request.urlopen(req, timeout=10) as resp:
                    self.assertEqual(resp.status, 200)
                    started = json.loads(resp.read().decode("utf-8"))
                self.assertTrue(started["dry_run_default"])

                # Simulate contract trace endpoint
                t_code, t_body = _post("/agent/simulate-trace", {"lang": "hi-Latn"})
                self.assertEqual(t_code, 200)
                self.assertEqual(t_body["mode"], "simulated_local_contract")
                self.assertFalse(t_body["live_samvaad_call"])
                self.assertEqual(len(t_body["trace"]), 6)
                self.assertTrue(t_body["trace"][0]["hmac_verified"])
                self.assertEqual(t_body["trace"][2]["status"], 422)
                self.assertTrue(t_body["trace"][5]["hmac_verified"])
                self.assertEqual(svc.dispatched, [])
        finally:
            httpd.shutdown()
            httpd.server_close()
            thread.join(timeout=5)


if __name__ == "__main__":
    unittest.main()
