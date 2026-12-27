"""Offline contract tests for Managed Agents (Cowork platform) REST client."""
from __future__ import annotations

import contextlib
import copy
import importlib.util
import io
import json
import os
import unittest
from pathlib import Path
from unittest import mock

from jugaad.managed_agents import (
    DEFAULT_MANAGED_AGENTS_BASE_URL,
    PANJA_ORIGIN_HEADER,
    ManagedAgentsClient,
    ManagedAgentsError,
    ManagedAgentsSafetyError,
    MissingManagedAgentsKeyError,
    build_jugaad_managed_agent_payload,
    validate_schedule_safety,
)

ROOT = Path(__file__).resolve().parents[1]


def _load_deploy_script():
    path = ROOT / "scripts" / "deploy_managed_agent.py"
    spec = importlib.util.spec_from_file_location("deploy_managed_agent_under_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class FakeTransport:
    def __init__(self, status: int = 200, body: dict | None = None):
        self.calls: list[dict] = []
        self.status = status
        self.body = body if body is not None else {"ok": True, "id": "obj_123"}

    def __call__(self, method, url, headers, body, timeout):
        self.calls.append({
            "method": method,
            "url": url,
            "headers": dict(headers),
            "body": json.loads(body.decode("utf-8")) if body else None,
            "timeout": timeout,
        })
        return self.status, json.dumps(self.body).encode("utf-8")


class ManagedAgentsClientTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.schedule_template = json.loads(
            (ROOT / "examples" / "managed-agents" / "schedule.morning-review.json").read_text(encoding="utf-8")
        )
        cls.agent_template = json.loads(
            (ROOT / "examples" / "managed-agents" / "agent.morning-review.json").read_text(encoding="utf-8")
        )

    def test_missing_key_fails_closed(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(MissingManagedAgentsKeyError):
                ManagedAgentsClient()

    def test_agent_template_matches_builder(self):
        self.assertEqual(self.agent_template, build_jugaad_managed_agent_payload())
        tools = self.agent_template["settings"]["builtin_tools"]
        self.assertFalse(tools["sandbox"])
        self.assertFalse(tools["code_mode"])
        self.assertTrue(tools["clarify"])
        self.assertTrue(tools["schedules"])

    def test_create_agent_and_list_agents_contract(self):
        tx = FakeTransport(body={"id": "ag_test_1"})
        client = ManagedAgentsClient("sk_test_dummy", transport=tx)
        res = client.create_agent(self.agent_template)
        self.assertEqual(res["id"], "ag_test_1")
        call = tx.calls[0]
        self.assertEqual(call["method"], "POST")
        self.assertEqual(call["url"], f"{DEFAULT_MANAGED_AGENTS_BASE_URL}/v2/agents")
        self.assertEqual(call["headers"]["Authorization"], "Bearer sk_test_dummy")
        self.assertEqual(call["headers"]["X-Panja-Origin"], PANJA_ORIGIN_HEADER)
        self.assertEqual(call["headers"]["Content-Type"], "application/json")
        self.assertEqual(call["body"]["name"], "jugaad-morning-ledger-review")

        client.list_agents(limit=10, offset=5)
        self.assertEqual(tx.calls[1]["method"], "GET")
        self.assertEqual(tx.calls[1]["url"], f"{DEFAULT_MANAGED_AGENTS_BASE_URL}/v2/agents?limit=10&offset=5")
        self.assertNotIn("Content-Type", tx.calls[1]["headers"])

    def test_create_agent_rejects_sandbox_and_code_mode(self):
        tx = FakeTransport()
        client = ManagedAgentsClient("sk_test_dummy", transport=tx)
        bad = copy.deepcopy(self.agent_template)
        bad["settings"]["builtin_tools"]["sandbox"] = True
        with self.assertRaises(ManagedAgentsSafetyError):
            client.create_agent(bad)
        bad2 = copy.deepcopy(self.agent_template)
        bad2["settings"]["builtin_tools"]["code_mode"] = True
        with self.assertRaises(ManagedAgentsSafetyError):
            client.create_agent(bad2)
        self.assertEqual(tx.calls, [])

    def test_schedule_crud_and_lifecycle_paths(self):
        tx = FakeTransport(body={"id": "cron_abc"})
        client = ManagedAgentsClient("sk_test_dummy", transport=tx)
        sched = copy.deepcopy(self.schedule_template)
        sched["agentId"] = "ag_1"
        sched["channelId"] = "ch_1"

        client.create_schedule(sched)
        client.list_schedules(limit=5, offset=0)
        client.get_schedule("cron_abc")
        client.update_schedule("cron_abc", {"overlapPolicy": "skip", "maxRuntimeSec": 120})
        client.pause_schedule("cron_abc")
        client.resume_schedule("cron_abc")
        client.trigger_schedule("cron_abc")
        client.delete_schedule("cron_abc")

        methods_urls = [(c["method"], c["url"]) for c in tx.calls]
        base = DEFAULT_MANAGED_AGENTS_BASE_URL
        self.assertEqual(methods_urls, [
            ("POST", f"{base}/v2/crons"),
            ("GET", f"{base}/v2/crons?limit=5&offset=0"),
            ("GET", f"{base}/v2/crons/cron_abc"),
            ("PATCH", f"{base}/v2/crons/cron_abc"),
            ("POST", f"{base}/v1/crons/cron_abc/pause"),
            ("POST", f"{base}/v1/crons/cron_abc/resume"),
            ("POST", f"{base}/v1/crons/cron_abc/trigger"),
            ("DELETE", f"{base}/v2/crons/cron_abc"),
        ])

    def test_schedule_safety_rejects_unsafe_payloads(self):
        bad_overlap = copy.deepcopy(self.schedule_template)
        bad_overlap["overlapPolicy"] = "allow"
        with self.assertRaises(ManagedAgentsSafetyError):
            validate_schedule_safety(bad_overlap)

        bad_rt = copy.deepcopy(self.schedule_template)
        bad_rt["maxRuntimeSec"] = 9999
        with self.assertRaises(ManagedAgentsSafetyError):
            validate_schedule_safety(bad_rt)

        bad_prompt = copy.deepcopy(self.schedule_template)
        bad_prompt["promptTemplate"] = "Send reminders to every customer immediately."
        with self.assertRaises(ManagedAgentsSafetyError):
            validate_schedule_safety(bad_prompt)

    def test_invalid_cron_id_rejected(self):
        tx = FakeTransport()
        client = ManagedAgentsClient("sk_test_dummy", transport=tx)
        with self.assertRaises(ManagedAgentsError):
            client.pause_schedule("../evil")
        self.assertEqual(tx.calls, [])

    def test_deploy_script_dry_run_and_no_key_exit_2(self):
        mod = _load_deploy_script()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = mod.main([])
        self.assertEqual(code, 0)
        parsed = json.loads(out.getvalue())
        self.assertEqual(parsed["mode"], "dry_run")
        self.assertIn("UNVERIFIED", parsed["status"])

        err = io.StringIO()
        with mock.patch.dict(os.environ, {}, clear=True):
            with contextlib.redirect_stderr(err):
                code2 = mod.main(["--apply"])
        self.assertEqual(code2, 2)
        self.assertIn("no network calls made", err.getvalue())


if __name__ == "__main__":
    unittest.main()
