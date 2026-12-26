"""Seeded benchmark (P2-10): conflict-detection accuracy vs brute force + solver scaling.

Generates a fixed-seed set of multi-rule programs at 10, 25 and 50 rules
(10 + 9 + 8 = 27 programs). For the 10-rule programs, verifier conflict
verdicts are compared pair-by-pair against exhaustive enumeration over the
588-state grid defined in ``scripts/bench_bruteforce.py`` (imported here, so
the grid/oracle semantics are exactly the test oracle's; the grid is complete
for the generated atom vocabulary -- see that script's docstring). The 10-rule
accuracy programs share one event/priority/effect (balance_updated /
priority 0 / notify_owner true-vs-false actions) over that same atom
vocabulary, so most pairs pass the verifier's conflict pre-filter and the
accuracy denominator is substantive; the 25/50-rule timing programs use
``bench_bruteforce.random_program`` unchanged. For all sizes, ``analyze()``
is timed with ``time.perf_counter`` over >=5 repetitions per program (the
in-process analysis cache is cleared before every rep so timing measures
solver work, not memo hits); reported per size as the median of per-program
medians plus p95/min/max of those medians.

Exit 1 on any accuracy mismatch (conflict or dead-rule disagreement).
Run: PYTHONIOENCODING=utf-8 PYTHONPATH=src .venv/Scripts/python.exe scripts/bench_seeded.py [--seed N] [--reps N]
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import math
import platform
import random
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, "src")

_SCRIPT = Path(__file__).resolve().parent / "bench_bruteforce.py"
_spec = importlib.util.spec_from_file_location("bench_bruteforce", _SCRIPT)
assert _spec is not None and _spec.loader is not None
bench = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bench)

from jugaad.compiler import compile_program  # noqa: E402
from jugaad.verifier import analyze, clear_analysis_cache  # noqa: E402

PLAN = {10: 10, 25: 9, 50: 8}  # size -> program count (27 total)
CONCENTRATED_ACTIONS = [
    {"kind": "notify", "target": "owner"},
    {"kind": "suppress_notify", "target": "owner"},
]


def concentrated_program(rng: random.Random, n_rules: int, prefix: str):
    """Same atom vocabulary/guards as bench_bruteforce, one shared effect bucket."""
    rules = []
    for i in range(n_rules):
        rules.append({
            "id": f"{prefix}R{i + 1}",
            "on": "balance_updated",
            "priority": 0,
            "when": bench.random_guard(rng),
            "then": rng.choice(CONCENTRATED_ACTIONS),
        })
    return compile_program({"rules": rules}, bench.SCHEMA)


def _p95(values: list[float]) -> float:
    ordered = sorted(values)
    rank = max(1, math.ceil(0.95 * len(ordered)))
    return ordered[rank - 1]


def eligible_pairs(program) -> set[frozenset]:
    out = set()
    rules = list(program.rules)
    for i, a in enumerate(rules):
        for b in rules[i + 1:]:
            if a.event != b.event or a.effect_key != b.effect_key or a.priority != b.priority:
                continue
            if type(a.effect_value) is type(b.effect_value) and a.effect_value == b.effect_value:
                continue
            out.add(frozenset((a.id, b.id)))
    return out


def timed_medians(programs, reps: int) -> list[float]:
    medians = []
    for program in programs:
        samples = []
        for _ in range(reps):
            clear_analysis_cache()
            started = time.perf_counter()
            analyze(program)
            samples.append((time.perf_counter() - started) * 1000.0)
        medians.append(round(statistics.median(samples), 1))
    return medians


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Seeded benchmark vs brute-force oracle (P2-10).")
    ap.add_argument("--seed", type=int, default=20261226)
    ap.add_argument("--reps", type=int, default=5)
    args = ap.parse_args(argv)
    if args.reps < 5:
        ap.error("--reps must be >= 5 (benchmark protocol)")
    started = time.perf_counter()
    rng = random.Random(args.seed)
    programs_by_size = {
        10: [concentrated_program(rng, 10, f"S10P{p}") for p in range(PLAN[10])],
        25: [bench.random_program(rng, 25, prefix=f"S25P{p}") for p in range(PLAN[25])],
        50: [bench.random_program(rng, 50, prefix=f"S50P{p}") for p in range(PLAN[50])],
    }

    # Accuracy on <=10-rule programs: pairwise confusion over eligible pairs.
    tp = fp = fn = tn = 0
    dead_mismatches: list[str] = []
    mismatch_programs: list[dict] = []
    for idx, program in enumerate(programs_by_size[10]):
        report = analyze(program)
        z3_conf = {frozenset((c.rule_a, c.rule_b)) for c in report.conflicts}
        brute_conf = bench.brute_conflicts(program)
        elig = eligible_pairs(program)
        tp += len(z3_conf & brute_conf)
        fp += len(z3_conf - brute_conf)
        fn += len(brute_conf - z3_conf)
        tn += len(elig - z3_conf - brute_conf)
        if z3_conf != brute_conf:
            mismatch_programs.append({
                "program_index": idx,
                "z3_only": sorted(map(sorted, z3_conf - brute_conf)),
                "brute_only": sorted(map(sorted, brute_conf - z3_conf)),
            })
        z3_dead = {d.rule_id for d in report.dead_rules}
        if z3_dead != bench.brute_dead(program):
            dead_mismatches.append(
                f"program {idx}: dead z3={sorted(z3_dead)} brute={sorted(bench.brute_dead(program))}"
            )

    timing = {}
    for n, programs in programs_by_size.items():
        medians = timed_medians(programs, args.reps)
        timing[str(n)] = {
            "programs": len(programs),
            "reps_per_program": args.reps,
            "per_program_medians_ms": medians,
            "median_ms": round(statistics.median(medians), 1),
            "p95_ms": round(_p95(medians), 1),
            "min_ms": min(medians),
            "max_ms": max(medians),
        }

    result = {
        "seed": args.seed,
        "plan": {str(n): c for n, c in PLAN.items()},
        "total_programs": sum(PLAN.values()),
        "grid_states": len(bench.STATES),
        "oracle": "scripts/bench_bruteforce.py STATES + brute_conflicts/brute_dead (imported)",
        "accuracy_10_rules": {
            "programs": PLAN[10],
            "eligible_pairs": tp + fp + fn + tn,
            "tp": tp, "fp": fp, "fn": fn, "tn": tn,
            "precision": round(tp / (tp + fp), 4) if (tp + fp) else None,
            "recall": round(tp / (tp + fn), 4) if (tp + fn) else None,
            "mismatch_programs": mismatch_programs,
            "dead_mismatches": dead_mismatches,
        },
        "timing_ms": timing,
        "python": platform.python_version(),
        "platform": platform.platform(),
        "elapsed_s": round(time.perf_counter() - started, 2),
    }
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 1 if (fp or fn or dead_mismatches) else 0


if __name__ == "__main__":
    raise SystemExit(main())
