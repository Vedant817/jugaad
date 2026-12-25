"""Focused synthetic offline tests for scripts/eval_extraction.py metrics."""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from jugaad.verifier import VerificationError

SCRIPT_PATH = Path(__file__).resolve().parents[1] / "scripts" / "eval_extraction.py"


def _load_script():
    spec = importlib.util.spec_from_file_location("eval_extraction", SCRIPT_PATH)
    module = importlib.util.module_from_spec(spec)
    assert spec is not None and spec.loader is not None
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


ee = _load_script()


def _rule(rule_id: str, when: dict, action: dict | None = None, priority: int = 0) -> dict:
    return {
        "id": rule_id,
        "on": "balance_updated",
        "priority": priority,
        "when": when,
        "then": action or {"kind": "notify", "target": "owner"},
    }


def _run_eval(entries: list[dict], recordings: dict[str, dict] | None = None, extra_args: list[str] | None = None) -> tuple[int, dict]:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        eval_file = root / "synthetic.jsonl"
        eval_file.write_text(
            "\n".join(json.dumps(item, ensure_ascii=False) for item in entries) + "\n",
            encoding="utf-8",
        )
        argv = ["--eval-file", str(eval_file)]
        if recordings is not None:
            rec_dir = root / "recordings"
            rec_dir.mkdir()
            for entry_id, payload in recordings.items():
                (rec_dir / f"{entry_id}.json").write_text(
                    json.dumps(payload, ensure_ascii=False),
                    encoding="utf-8",
                )
            argv.extend(["--mode", "recordings", "--recordings-dir", str(rec_dir)])
        if extra_args:
            argv.extend(extra_args)

        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            code = ee.main(argv)
        return code, json.loads(stdout.getvalue())


class EvalMetricsTests(unittest.TestCase):
    def test_exact_behavioral_mismatch_indeterminate_and_out_of_scope(self):
        notify = {"kind": "notify", "target": "owner"}
        suppress = {"kind": "suppress_notify", "target": "owner"}

        entries = [
            # 1. Exact fingerprint match (conflict-free).
            {
                "id": "s1_exact",
                "split": "dev",
                "lang": "hi-Latn",
                "in_scope": True,
                "utterance": "balance > 5000 notify",
                "expected": {"rules": [_rule("R1", {"field": "customer.balance", "op": ">", "value": 5000}, notify)]},
            },
            # 2. Fingerprint mismatch, PROVEN behaviorally equivalent (int: > 5000 === >= 5001).
            {
                "id": "s2_equiv",
                "split": "dev",
                "lang": "hi-Latn",
                "in_scope": True,
                "utterance": "balance above 5000 notify",
                "expected": {"rules": [_rule("R1", {"field": "customer.balance", "op": ">", "value": 5000}, notify)]},
            },
            # 3. Fingerprint mismatch AND behavioral mismatch (missing Sharma exception).
            {
                "id": "s3_mismatch",
                "split": "dev",
                "lang": "en-IN",
                "in_scope": True,
                "utterance": "balance > 5000 except Sharma notify",
                "expected": {
                    "rules": [
                        _rule(
                            "R1",
                            {
                                "all": [
                                    {"field": "customer.balance", "op": ">", "value": 5000},
                                    {"field": "customer.name", "op": "!=", "value": "Sharma"},
                                ]
                            },
                            notify,
                        )
                    ]
                },
            },
            # 4. Non-identical conflicted candidate -> MUST be marked indeterminate, never equivalent.
            {
                "id": "s4_conflicted",
                "split": "dev",
                "lang": "hi-Latn",
                "in_scope": True,
                "utterance": "sunday conflict case",
                "expected": {
                    "rules": [
                        _rule("R1", {"field": "customer.balance", "op": ">", "value": 5000}, notify),
                        _rule("R2", {"field": "context.day", "op": "==", "value": "sunday"}, suppress),
                    ]
                },
            },
            # 5. Out-of-scope entry -> explicitly counted as skipped, never scored.
            {
                "id": "s5_oos",
                "split": "dev",
                "lang": "en-IN",
                "in_scope": False,
                "utterance": "what is the weather",
                "expected": None,
            },
        ]

        recordings = {
            "s1_exact": {
                "rules": [_rule("X9", {"field": "customer.balance", "op": ">", "value": 5000}, notify)]
            },
            "s2_equiv": {
                "rules": [_rule("R1", {"field": "customer.balance", "op": ">=", "value": 5001}, notify)]
            },
            "s3_mismatch": {
                "rules": [_rule("R1", {"field": "customer.balance", "op": ">", "value": 5000}, notify)]
            },
            "s4_conflicted": {
                "rules": [
                    _rule("R1", {"field": "customer.balance", "op": ">", "value": 6000}, notify),
                    _rule("R2", {"field": "context.day", "op": "==", "value": "sunday"}, suppress),
                ]
            },
            # s5_oos deliberately has no recording file; must still be skipped cleanly.
        }

        code, summary = _run_eval(entries, recordings)
        self.assertEqual(code, 0)

        self.assertEqual(summary["n_total"], 5)
        self.assertEqual(summary["n_in_scope"], 4)
        self.assertEqual(summary["n_skipped_out_of_scope"], 1)
        self.assertEqual(summary["parse_ok"], 4)
        self.assertEqual(summary["compile_ok"], 4)
        self.assertEqual(summary["exact_match"], 1)
        self.assertEqual(summary["exact_match_rate"], 0.25)
        self.assertEqual(summary["behavioral_equiv"], 2)  # s1_exact + s2_equiv
        self.assertEqual(summary["behavioral_mismatch"], 1)  # s3_mismatch
        self.assertEqual(summary["behavioral_indeterminate"], 1)  # s4_conflicted
        self.assertEqual(summary["behavioral_equiv_rate"], 0.5)

        # Per-language metrics include skipped out-of-scope and behavioral counts.
        hi = summary["per_lang"]["hi-Latn"]
        self.assertEqual(hi["n_total"], 3)
        self.assertEqual(hi["n_in_scope"], 3)
        self.assertEqual(hi["n_skipped_out_of_scope"], 0)
        self.assertEqual(hi["exact_match"], 1)
        self.assertEqual(hi["behavioral_equiv"], 2)
        self.assertEqual(hi["behavioral_mismatch"], 0)
        self.assertEqual(hi["behavioral_indeterminate"], 1)
        self.assertEqual(hi["behavioral_equiv_rate"], round(2 / 3, 4))

        en = summary["per_lang"]["en-IN"]
        self.assertEqual(en["n_total"], 2)
        self.assertEqual(en["n_in_scope"], 1)
        self.assertEqual(en["n_skipped_out_of_scope"], 1)
        self.assertEqual(en["exact_match"], 0)
        self.assertEqual(en["behavioral_equiv"], 0)
        self.assertEqual(en["behavioral_mismatch"], 1)
        self.assertEqual(en["behavioral_indeterminate"], 0)
        self.assertEqual(en["behavioral_equiv_rate"], 0.0)

        by_id = {item["id"]: item for item in summary["failures"]}
        self.assertEqual(set(by_id), {"s2_equiv", "s3_mismatch", "s4_conflicted"})

        # s2_equiv: fingerprint_mismatch but proven equivalent via semantic_diff.
        f2 = by_id["s2_equiv"]
        self.assertEqual(f2["reason"], "fingerprint_mismatch")
        self.assertEqual(f2["behavioral_status"], "equivalent")
        self.assertEqual(f2["behavioral_basis"], "semantic_diff")
        self.assertIsNone(f2["counterexample"])
        self.assertEqual(f2["expected_rules"][0]["guard"], "customer.balance > 5000")
        self.assertEqual(f2["actual_rules"][0]["guard"], "customer.balance >= 5001")
        self.assertEqual(f2["expected_rules"][0]["action"], "notify(owner)")

        # s3_mismatch: behavioral mismatch with concrete Sharma counterexample.
        f3 = by_id["s3_mismatch"]
        self.assertEqual(f3["reason"], "fingerprint_mismatch")
        self.assertEqual(f3["behavioral_status"], "mismatch")
        self.assertEqual(f3["behavioral_basis"], "semantic_diff")
        self.assertEqual(f3["diff_count"], 1)
        ce = f3["counterexample"]
        self.assertIsNotNone(ce)
        self.assertEqual(ce["event"], "balance_updated")
        self.assertEqual(ce["effect_key"], "notify_owner")
        self.assertIsNone(ce["old_value"])
        self.assertIs(ce["new_value"], True)
        self.assertEqual(ce["witness"]["customer"]["name"], "Sharma")
        self.assertEqual(ce["witness"]["customer"]["balance"], 5001)
        self.assertIn("Sharma", f3["expected_rules"][0]["guard"])
        self.assertNotIn("Sharma", f3["actual_rules"][0]["guard"])

        # s4_conflicted: explicitly indeterminate with conflict summaries.
        f4 = by_id["s4_conflicted"]
        self.assertEqual(f4["reason"], "fingerprint_mismatch")
        self.assertEqual(f4["behavioral_status"], "indeterminate")
        self.assertEqual(f4["behavioral_basis"], "conflicted_both")
        self.assertIsNone(f4["counterexample"])
        self.assertEqual(len(f4["conflicts"]["expected"]), 1)
        self.assertEqual(len(f4["conflicts"]["actual"]), 1)

    def test_identical_conflicted_golden_counts_as_soundly_equivalent(self):
        notify = {"kind": "notify", "target": "owner"}
        suppress = {"kind": "suppress_notify", "target": "owner"}
        entries = [
            {
                "id": "g1_conflict",
                "split": "dev",
                "lang": "hi-Latn",
                "in_scope": True,
                "utterance": "conflicted golden",
                "expected": {
                    "rules": [
                        _rule("R1", {"field": "customer.balance", "op": ">", "value": 5000}, notify),
                        _rule("R2", {"field": "context.day", "op": "==", "value": "sunday"}, suppress),
                    ]
                },
            }
        ]
        code, summary = _run_eval(entries)
        self.assertEqual(code, 0)
        self.assertEqual(summary["exact_match"], 1)
        self.assertEqual(summary["behavioral_equiv"], 1)
        self.assertEqual(summary["behavioral_indeterminate"], 0)
        self.assertEqual(summary["behavioral_equiv_rate"], 1.0)
        self.assertEqual(summary["failures"], [])

    def test_solver_unknown_is_marked_indeterminate_not_equivalent(self):
        notify = {"kind": "notify", "target": "owner"}
        entries = [
            {
                "id": "u1_unknown",
                "split": "dev",
                "lang": "en-IN",
                "in_scope": True,
                "utterance": "threshold check",
                "expected": {"rules": [_rule("R1", {"field": "customer.balance", "op": ">", "value": 5000}, notify)]},
            }
        ]
        recordings = {
            "u1_unknown": {"rules": [_rule("R1", {"field": "customer.balance", "op": ">=", "value": 5001}, notify)]}
        }
        with mock.patch.object(ee, "semantic_diff", side_effect=VerificationError("solver returned unknown")):
            code, summary = _run_eval(entries, recordings)
        self.assertEqual(code, 0)
        self.assertEqual(summary["exact_match"], 0)
        self.assertEqual(summary["behavioral_equiv"], 0)
        self.assertEqual(summary["behavioral_mismatch"], 0)
        self.assertEqual(summary["behavioral_indeterminate"], 1)
        self.assertEqual(summary["behavioral_equiv_rate"], 0.0)
        f = summary["failures"][0]
        self.assertEqual(f["behavioral_status"], "indeterminate")
        self.assertEqual(f["behavioral_basis"], "verification_error")
        self.assertIn("solver returned unknown", f["error"])

    def test_action_difference_reported_in_compact_diagnostics(self):
        entries = [
            {
                "id": "a1_action_diff",
                "split": "dev",
                "lang": "en-IN",
                "in_scope": True,
                "utterance": "notify owner vs customer",
                "expected": {
                    "rules": [
                        _rule("R1", {"field": "customer.balance", "op": ">", "value": 5000}, {"kind": "notify", "target": "owner"})
                    ]
                },
            }
        ]
        recordings = {
            "a1_action_diff": {
                "rules": [
                    _rule("R1", {"field": "customer.balance", "op": ">", "value": 5000}, {"kind": "notify", "target": "customer"})
                ]
            }
        }
        code, summary = _run_eval(entries, recordings)
        self.assertEqual(code, 0)
        f = summary["failures"][0]
        self.assertEqual(f["behavioral_status"], "mismatch")
        self.assertEqual(f["expected_rules"][0]["action"], "notify(owner)")
        self.assertEqual(f["actual_rules"][0]["action"], "notify(customer)")
        self.assertIsNotNone(f["counterexample"])


if __name__ == "__main__":
    unittest.main()
