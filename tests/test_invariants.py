"""Fast invariant regression tests (incl. Z3-proved properties & INV-2 fix)."""
from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

from jugaad.compiler import compile_program
from jugaad.fixtures import load_schema
from jugaad.verifier import analyze, resolve_conflict

_SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "prove_invariants.py"
_SPEC = importlib.util.spec_from_file_location("prove_invariants", _SCRIPT)
_MOD = importlib.util.module_from_spec(_SPEC)
assert _SPEC and _SPEC.loader
import sys
sys.modules.setdefault("prove_invariants", _MOD)
_SPEC.loader.exec_module(_MOD)


class InvariantTests(unittest.TestCase):
    def test_subsumed_loser_is_pruned_instead_of_dead_rule(self):
        schema = load_schema()
        prog = compile_program({
            "rules": [
                {"id": "R1", "on": "balance_updated", "priority": 0, "when": {"field": "customer.balance", "op": ">", "value": 3000}, "then": {"kind": "notify", "target": "owner"}},
                {"id": "R2", "on": "balance_updated", "priority": 0, "when": {"field": "customer.balance", "op": ">", "value": 5000}, "then": {"kind": "suppress_notify", "target": "owner"}},
            ]
        }, schema)
        resolved = resolve_conflict(prog, "R1", "R2")
        self.assertEqual([r.id for r in resolved.rules], ["R1"])
        rep = analyze(resolved, backend="z3")
        self.assertTrue(rep.ok)
        self.assertEqual(rep.dead_rules, ())
        self.assertEqual(rep.conflicts, ())

    def test_prove_invariants_suite_has_only_documented_pairwise_and_order_notes(self):
        results = {r.inv_id: r for r in _MOD.check_all()}
        for inv_id in ("INV-1", "INV-3", "INV-4", "INV-6", "INV-7", "INV-8", "INV-9", "INV-10", "INV-11", "INV-12"):
            self.assertIn(results[inv_id].status, ("PROVED", "PASS_BOUNDED"), f"{inv_id}: {results[inv_id]}")
        self.assertNotIn("DEAD_RULE_LEFT_BEHIND", results["INV-2"].detail)
        self.assertNotIn("PRESERVATION_FAILURES", results["INV-2"].detail)


if __name__ == "__main__":
    unittest.main()
