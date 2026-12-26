"""Tests for the Samvaad import bundle and scripts/verify_samvaad_bundle.py."""
from __future__ import annotations

import contextlib
import copy
import importlib.util
import io
import json
import unittest
from pathlib import Path

from jugaad.agent_tools import build_agent_openapi_spec, build_voice_agent_blueprint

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


if __name__ == "__main__":
    unittest.main()
