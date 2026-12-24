import io
import json
import subprocess
import sys
import unittest
from contextlib import redirect_stdout

from jugaad.cli import main
from jugaad.demo import render_demo, run_demo


class DemoReportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = run_demo()

    def test_language_equivalence(self):
        self.assertTrue(self.report["equivalent_across_languages"])
        fingerprints = {item["fingerprint"] for item in self.report["languages"]}
        self.assertEqual(len(fingerprints), 1)
        self.assertEqual(len(self.report["languages"]), 4)

    def test_conflict_and_clarification(self):
        conflict = self.report["conflict"]
        self.assertEqual(set(conflict["rules"]), {"R1", "R2"})
        self.assertEqual(
            conflict["witness"],
            {"customer": {"balance": 5001, "name": "Kumar"}, "context": {"day": "sunday", "hour": 0}},
        )
        for question in self.report["clarification_questions"].values():
            self.assertIn("5,001", question)
            self.assertIn("Kumar", question)
        clar = self.report["clarification"]
        self.assertEqual(clar["answer"], "Sunday ko bhi bhej do")
        self.assertEqual(clar["preferred_rule"], "R1")
        self.assertTrue(clar["reanalyzed"]["ok"])
        self.assertTrue(clar["matches_resolved_fixture"])
        self.assertTrue(clar["alternative_prefer_suppress_ok"])

    def test_execution_scenarios(self):
        scenarios = {item["scenario"]: item["receipt"] for item in self.report["executions"]}
        dry = scenarios["sunday_kumar_6000_dry_run"]
        real = scenarios["sunday_kumar_6000_executed"]
        replay = scenarios["sunday_kumar_6000_replayed_same_idempotency_key"]
        self.assertTrue(dry["dry_run"])
        self.assertEqual(dry["effects"], {"notify_owner": True})
        self.assertFalse(real["dry_run"])
        self.assertEqual(real["actions"], [{"kind": "notify", "target": "owner"}])
        self.assertEqual(real["fired_rules"], ["R1"])
        self.assertTrue(replay["replayed"])
        self.assertEqual(replay["receipt_id"], real["receipt_id"])
        self.assertNotEqual(dry["receipt_id"], real["receipt_id"])
        self.assertEqual(scenarios["monday_kumar_5001_boundary"]["effects"], {"notify_owner": True})
        self.assertEqual(scenarios["monday_kumar_5000_not_above"]["effects"], {})
        self.assertEqual(scenarios["monday_kumar_5000_not_above"]["actions"], [])
        sunday_sharma = scenarios["sunday_sharma_6000_excluded"]
        self.assertEqual(sunday_sharma["effects"], {"notify_owner": False})
        self.assertEqual(sunday_sharma["actions"], [])
        self.assertEqual(len(self.report["delivered_actions"]), 2)
        self.assertEqual(self.report["audit_log_length"], 4)
        self.assertEqual(
            {item["action"]["kind"] for item in self.report["delivered_actions"]},
            {"notify"},
        )

    def test_semantic_diff_section(self):
        section = self.report["semantic_diff"]
        self.assertFalse(section["report"]["equivalent"])
        self.assertEqual(len(section["report"]["differences"]), 1)
        diff = section["report"]["differences"][0]
        self.assertEqual(
            diff["witness"],
            {"customer": {"balance": 5001, "name": "Kumar"}, "context": {"day": "monday", "hour": 0}},
        )
        self.assertIs(diff["old_value"], True)
        self.assertIsNone(diff["new_value"])
        self.assertIn("5,001", section["explanations"][0])

    def test_rendered_text_contains_evidence(self):
        text = render_demo(self.report)
        for needle in (
            "identical semantic fingerprint: True",
            "5,001",
            "Sunday ko bhi bhej do",
            "matches hand-resolved fixture semantic hash: True",
            "replayed=True",
            "delivered side effects (2)",
            "equivalent=False",
        ):
            self.assertIn(needle, text)
        self.assertIn("अगर रविवार हो", text)
        self.assertIn("जर रविवार असेल", text)
        self.assertIn("Sunday annaikku", text)


class CliTests(unittest.TestCase):
    def test_cli_demo_json(self):
        completed = subprocess.run(
            [sys.executable, "-m", "jugaad.cli", "demo", "--json"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=120,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        report = json.loads(completed.stdout)
        self.assertTrue(report["equivalent_across_languages"])
        self.assertEqual(report["clarification"]["preferred_rule"], "R1")

    def run_cli(self, argv):
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            code = main(argv)
        return code, buffer.getvalue()

    def test_cli_sessions_ir_analyze_diff(self):
        code, output = self.run_cli(["sessions"])
        self.assertEqual(code, 0)
        self.assertIn("hinglish_session", output)

        code, output = self.run_cli(["ir", "hindi_session"])
        self.assertEqual(code, 0)
        payload = json.loads(output)
        self.assertEqual(payload["session"], "hindi_session")
        self.assertEqual(len(payload["rules"]), 2)
        self.assertIn("customer.balance > 5000", payload["rules"][0]["guard_text"])

        code, output = self.run_cli(["analyze", "hinglish_session"])
        self.assertEqual(code, 0)
        payload = json.loads(output)
        self.assertFalse(payload["analysis"]["ok"])
        self.assertEqual(len(payload["analysis"]["conflicts"]), 1)

        code, output = self.run_cli(["analyze", "hinglish_resolved_5000"])
        self.assertEqual(code, 0)
        self.assertTrue(json.loads(output)["analysis"]["ok"])

        code, output = self.run_cli(["diff", "hinglish_resolved_5000", "marathi_edit_resolved_8000"])
        self.assertEqual(code, 0)
        payload = json.loads(output)
        self.assertFalse(payload["report"]["equivalent"])
        self.assertIn("5,001", payload["explanations"][0])


if __name__ == "__main__":
    unittest.main()
