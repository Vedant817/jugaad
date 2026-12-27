"""Tests for /execute bearer auth and structured JSON request logging (P1-7)."""
from __future__ import annotations

import io
import json
import os
import threading
import time
import unittest
import urllib.error
import urllib.request
from contextlib import redirect_stderr
from unittest import mock

from jugaad.service import JugaadService, create_server
from jugaad.store import Store

STATE = {
    "customer": {"balance": 6000, "name": "Kumar"},
    "context": {"day": "sunday", "hour": 11},
}


class ExecuteAuthAndJsonLoggingTests(unittest.TestCase):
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

    def _req(self, path: str, method: str = "GET", body=None, headers=None):
        data = json.dumps(body).encode("utf-8") if body is not None else None
        hdrs = dict(headers or {})
        if data is not None:
            hdrs.setdefault("Content-Type", "application/json")
        req = urllib.request.Request(self.base + path, data=data, headers=hdrs, method=method)
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                return resp.status, dict(resp.headers), json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            payload = json.loads(exc.read().decode("utf-8"))
            hdr = dict(exc.headers)
            exc.close()
            return exc.code, hdr, payload

    def _wait_for_lines(self, buf: io.StringIO, expected: int, timeout: float = 2.0) -> list[str]:
        deadline = time.monotonic() + timeout
        while True:
            lines = [line for line in buf.getvalue().splitlines() if line.strip()]
            if len(lines) >= expected or time.monotonic() >= deadline:
                return lines
            time.sleep(0.01)

    def test_execute_bearer_auth_and_demo_routes_stay_open(self):
        secret = "exec-secret-xyz-987"
        buf = io.StringIO()
        with mock.patch.dict(os.environ, {"JUGAAD_EXECUTE_TOKEN": secret}, clear=False):
            os.environ.pop("JUGAAD_AGENT_TOKEN", None)
            with redirect_stderr(buf):
                st_h, hdr_h, health = self._req("/health")
                self.assertEqual(st_h, 200)
                self.assertTrue(health["execute_auth_required"])
                self.assertTrue(hdr_h.get("X-Request-Id"))

                # Compile & analyze remain open for demo even when execute auth is enabled.
                st_c, _, compiled = self._req("/compile", "POST", {
                    "utterances": ["Sunday ko kisi ke liye notification nahi chahiye."],
                    "parser": "fixture",
                })
                self.assertEqual(st_c, 200)
                st_a, _, _ = self._req("/analyze", "POST", {"fingerprint": compiled["fingerprint"]})
                self.assertEqual(st_a, 200)

                # /execute without or with wrong token -> 401, zero dispatches.
                exec_body = {
                    "session": "hinglish_resolved_5000",
                    "event": "balance_updated",
                    "state": STATE,
                    "idempotency_key": "auth-1",
                }
                st_missing, _, err1 = self._req("/execute", "POST", exec_body)
                self.assertEqual(st_missing, 401)
                self.assertEqual(err1["error"]["type"], "Unauthorized")
                st_bad, _, _ = self._req("/execute", "POST", exec_body, {"Authorization": "Bearer wrong"})
                self.assertEqual(st_bad, 401)
                self.assertEqual(self.svc.dispatched, [])

                # Valid token succeeds.
                st_ok, hdr_ok, res = self._req("/execute", "POST", exec_body, {"Authorization": f"Bearer {secret}"})
                self.assertEqual(st_ok, 200)
                self.assertTrue(hdr_ok.get("X-Request-Id"))
                self.assertEqual(len(self.svc.dispatched), 1)
                self.assertIn("receipt", res)
                lines = self._wait_for_lines(buf, 6)

        # Every emitted log line must be valid JSON and MUST NOT leak secrets or request bodies.
        raw_log = buf.getvalue()
        self.assertNotIn(secret, raw_log)
        self.assertNotIn("Kumar", raw_log)
        self.assertEqual(len(lines), 6)
        parsed = [json.loads(line) for line in lines]
        for rec in parsed:
            for key in ("ts", "request_id", "method", "path", "status", "latency_ms", "client_ip"):
                self.assertIn(key, rec)
        self.assertEqual(parsed[3]["status"], 401)
        self.assertEqual(parsed[3]["error_type"], "Unauthorized")
        self.assertEqual(parsed[5]["status"], 200)

    def test_agent_token_also_protects_execute(self):
        with mock.patch.dict(os.environ, {"JUGAAD_AGENT_TOKEN": "agent-tok-555"}, clear=False):
            os.environ.pop("JUGAAD_EXECUTE_TOKEN", None)
            buf = io.StringIO()
            with redirect_stderr(buf):
                st_unauth, _, _ = self._req("/execute", "POST", {
                    "session": "hinglish_resolved_5000", "event": "balance_updated", "state": STATE,
                })
                self.assertEqual(st_unauth, 401)
                st_ok, _, _ = self._req(
                    "/execute",
                    "POST",
                    {"session": "hinglish_resolved_5000", "event": "balance_updated", "state": STATE, "dry_run": True},
                    {"Authorization": "Bearer agent-tok-555"},
                )
                self.assertEqual(st_ok, 200)
                self._wait_for_lines(buf, 2)
            self.assertNotIn("agent-tok-555", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
