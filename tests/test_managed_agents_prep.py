"""Tests for the Managed Agents morning-review prep bundle and its validator."""
from __future__ import annotations

import contextlib
import copy
import importlib.util
import io
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load_verifier():
    path = ROOT / "scripts" / "verify_managed_agents_prep.py"
    spec = importlib.util.spec_from_file_location("verify_managed_agents_prep_under_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class ManagedAgentsPrepTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.verifier = load_verifier()
        cls.schedule = cls.verifier.load_schedule()

    def test_valid_bundle_passes_validation(self):
        self.assertEqual(self.verifier.validate_schedule(self.schedule), [])
        self.assertEqual(self.schedule["scheduleSpec"], "0 9 * * 1-5")
        self.assertEqual(self.schedule["timezone"], "Asia/Kolkata")
        self.assertEqual(self.schedule["overlapPolicy"], "skip")
        self.assertEqual(self.schedule["maxRuntimeSec"], 300)
        self.assertLess(len(self.schedule["promptTemplate"]), 2000)

    def test_main_succeeds_and_marks_execution_unverified(self):
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            code = self.verifier.main([])
        self.assertEqual(code, 0)
        output = stdout.getvalue()
        self.assertIn("EXECUTION: UNVERIFIED", output)
        summary = json.loads(output.splitlines()[0])
        self.assertTrue(summary["ok"])
        self.assertEqual(summary["errors"], [])
        self.assertEqual(summary["schedule"]["timezone"], "Asia/Kolkata")

    def test_wrong_timezone_fails_validation(self):
        schedule = copy.deepcopy(self.schedule)
        schedule["timezone"] = "UTC"
        errors = self.verifier.validate_schedule(schedule)
        self.assertTrue(errors)
        self.assertTrue(any("timezone" in e for e in errors), errors)

    def test_overlap_allow_fails_validation(self):
        schedule = copy.deepcopy(self.schedule)
        schedule["overlapPolicy"] = "allow"
        errors = self.verifier.validate_schedule(schedule)
        self.assertTrue(errors)
        self.assertTrue(any("overlapPolicy" in e for e in errors), errors)

    def test_missing_dry_run_invariant_fails_validation(self):
        schedule = copy.deepcopy(self.schedule)
        schedule["promptTemplate"] = schedule["promptTemplate"].replace("dry", "wet")
        errors = self.verifier.validate_schedule(schedule)
        self.assertTrue(errors)
        self.assertTrue(any("dry" in e for e in errors), errors)

    def test_bad_cron_fails_validation(self):
        schedule = copy.deepcopy(self.schedule)
        schedule["scheduleSpec"] = "0 9 * *"
        errors = self.verifier.validate_schedule(schedule)
        self.assertTrue(errors)
        self.assertTrue(any("scheduleSpec" in e for e in errors), errors)


if __name__ == "__main__":
    unittest.main()
