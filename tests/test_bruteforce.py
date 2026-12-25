"""Z3 verifier vs exhaustive enumeration over a complete state grid.

Lives outside the 105-test baseline: this is the independent-oracle check
called for in docs/EVALUATION.md (experiment 3). Logic lives in
scripts/bench_bruteforce.py so humans can run the larger version.
"""
from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

_SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "bench_bruteforce.py"
_spec = importlib.util.spec_from_file_location("bench_bruteforce", _SCRIPT)
bench = importlib.util.module_from_spec(_spec)
assert _spec.loader is not None
_spec.loader.exec_module(bench)


class BruteForceCrossCheckTests(unittest.TestCase):
    def test_grid_is_substantial(self):
        self.assertGreaterEqual(len(bench.STATES), 500)

    def test_dead_conflicts_and_equivalence_agree_with_brute_force(self):
        mismatches = bench.cross_check(seed=20261225, n_programs=20)
        self.assertEqual(mismatches, [])

    def test_second_seed(self):
        mismatches = bench.cross_check(seed=42, n_programs=20)
        self.assertEqual(mismatches, [])


if __name__ == "__main__":
    unittest.main()
