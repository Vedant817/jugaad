"""Fixture tests for the AiPrise KYB compliance policy bridge (P1-4)."""
from __future__ import annotations

import importlib.util
import itertools
import json
import unittest
from pathlib import Path

from jugaad.compiler import compile_program
from jugaad.ir import Schema
from jugaad.runtime import plan_execution
from jugaad.verifier import resolve_conflict

DEMO_PATH = Path(__file__).resolve().parents[1] / "examples" / "aiprise_policy" / "run_demo.py"


def _load_demo():
    spec = importlib.util.spec_from_file_location("aiprise_policy_demo", DEMO_PATH)
    module = importlib.util.module_from_spec(spec)
    assert spec is not None and spec.loader is not None
    spec.loader.exec_module(module)
    return module


class AiprisePolicyBridgeTests(unittest.TestCase):
    def test_escalation_wins_across_kyb_boundaries(self):
        schema = Schema.from_dict(json.loads(DEMO_PATH.with_name("schema.json").read_text()))
        policy = json.loads(DEMO_PATH.with_name("policy.json").read_text())
        resolved = resolve_conflict(compile_program(policy, schema), "R1", "R2")
        for pct, industry, revenue, age in itertools.product(
            (24, 25, 26), ("saas", "retail", "crypto", "gambling", "healthcare"),
            (999999, 1000000, 1000001), (364, 365, 366),
        ):
            state = {"business": {"ubo_ownership_pct": pct, "industry": industry,
                                  "annual_revenue_usd": revenue, "domain_age_days": age}}
            with self.subTest(state=state):
                expected = {}
                if industry in ("crypto", "gambling") or pct >= 25:
                    expected = {"notify_owner": True}
                elif revenue >= 1000000 and age >= 365:
                    expected = {"notify_owner": False}
                self.assertEqual(plan_execution(resolved, "kyb_submitted", state).effects, expected)

    def test_end_to_end_kyb_conflict_resolution_and_receipts(self):
        report = _load_demo().run_aiprise_demo()
        self.assertTrue(report["conflicted_execution_blocked"])
        self.assertTrue(report["resolved_ok"])
        self.assertNotEqual(report["baseline_fingerprint"], report["resolved_fingerprint"])

        witness = report["conflict"]["witness"]["business"]
        # Witness must trigger BOTH R1 (UBO>=25 or crypto/gambling) and R2 (rev>=1M, age>=365, !=gambling).
        self.assertTrue(witness["ubo_ownership_pct"] >= 25 or witness["industry"] in ("crypto", "gambling"))
        self.assertGreaterEqual(witness["annual_revenue_usd"], 1000000)
        self.assertGreaterEqual(witness["domain_age_days"], 365)
        self.assertNotEqual(witness["industry"], "gambling")
        self.assertIn("R1", report["witness_question"])
        self.assertIn("R2", report["witness_question"])

        by_case = {item["case"]: item["receipt"] for item in report["executions"]}
        self.assertEqual(by_case["crypto_high_rev_escalated"]["effects"], {"notify_owner": True})
        self.assertFalse(by_case["crypto_high_rev_escalated"]["replayed"])
        self.assertTrue(by_case["crypto_high_rev_replayed"]["replayed"])
        self.assertEqual(
            by_case["crypto_high_rev_replayed"]["receipt_id"],
            by_case["crypto_high_rev_escalated"]["receipt_id"],
        )
        self.assertEqual(by_case["saas_established_suppressed"]["effects"], {"notify_owner": False})
        self.assertEqual(by_case["retail_small_noop"]["effects"], {})
        self.assertEqual(report["delivered_count"], 1)


if __name__ == "__main__":
    unittest.main()
