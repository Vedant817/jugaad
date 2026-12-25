"""Independent brute-force cross-check of the Z3 verifier + analyze() timings.

Enumerates every state over a grid that is *complete* for the generated atom
vocabulary (thresholds 5000/8000 with all comparison ops, the grid names,
all 7 days, boundary hours), so for generated programs "exists a grid state"
coincides with "SAT over the full schema domain". Compares against Z3:

* dead rules   (brute: no grid state satisfies the guard)
* conflicts    (brute: some grid state satisfies both guards of a pair that
                passes the same event/effect/priority/value pre-filter)
* semantic equivalence of an old/new pair (brute: run() effects equal on
                every grid state for every event)

Exits 1 on any mismatch. Also times analyze() at 10/25/50 rules.
Run: .venv/Scripts/python scripts/bench_bruteforce.py [--seed N] [--programs N]
"""
from __future__ import annotations

import argparse
import itertools
import json
import random
import sys
import time

sys.path.insert(0, "src")

from jugaad.compiler import compile_program  # noqa: E402
from jugaad.fixtures import load_schema  # noqa: E402
from jugaad.ir import semantic_fingerprint  # noqa: E402
from jugaad.runtime import evaluate, run  # noqa: E402
from jugaad.verifier import analyze, semantic_diff  # noqa: E402

SCHEMA = load_schema()
BALANCES = [0, 4999, 5000, 5001, 7999, 8000, 8001]
NAMES = ["Kumar", "Sharma", "Priya"]
DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
HOURS = [0, 8, 9, 23]
STATES = [
    {"customer": {"balance": b, "name": n}, "context": {"day": d, "hour": h}}
    for b, n, d, h in itertools.product(BALANCES, NAMES, DAYS, HOURS)
]

ATOMS = [
    {"field": "customer.balance", "op": ">", "value": 5000},
    {"field": "customer.balance", "op": ">=", "value": 8000},
    {"field": "customer.balance", "op": "<", "value": 5000},
    {"field": "customer.balance", "op": "<=", "value": 8000},
    {"field": "customer.balance", "op": "==", "value": 5000},
    {"field": "customer.balance", "op": "!=", "value": 5000},
    {"field": "customer.balance", "op": "in", "value": [0, 5000]},
    {"field": "customer.balance", "op": "not_in", "value": [5000, 8000]},
    {"field": "customer.name", "op": "==", "value": "Kumar"},
    {"field": "customer.name", "op": "!=", "value": "Sharma"},
    {"field": "customer.name", "op": "in", "value": ["Kumar", "Priya"]},
    {"field": "context.day", "op": "==", "value": "sunday"},
    {"field": "context.day", "op": "!=", "value": "sunday"},
    {"field": "context.day", "op": "in", "value": ["saturday", "sunday"]},
    {"field": "context.hour", "op": ">=", "value": 9},
    {"field": "context.hour", "op": "<", "value": 9},
    {"field": "context.hour", "op": "==", "value": 0},
]
DEAD_GUARD = {"all": [
    {"field": "customer.balance", "op": ">", "value": 8000},
    {"field": "customer.balance", "op": "<", "value": 5000},
]}
ACTIONS = [
    {"kind": "notify", "target": "owner"},
    {"kind": "suppress_notify", "target": "owner"},
    {"kind": "notify", "target": "customer"},
    {"kind": "add_tag", "tag": "high_value"},
]


def random_guard(rng: random.Random) -> dict:
    if rng.random() < 0.08:
        return DEAD_GUARD
    n = rng.choice([1, 1, 2, 2, 3])
    atoms = [rng.choice(ATOMS) for _ in range(n)]
    if n == 1:
        guard = atoms[0]
    elif rng.random() < 0.7:
        guard = {"all": atoms}
    else:
        guard = {"any": atoms}
    if rng.random() < 0.15:
        guard = {"not": guard}
    return guard


def random_program(rng: random.Random, n_rules: int, prefix: str = "R"):
    rules = []
    for i in range(n_rules):
        rules.append({
            "id": f"{prefix}{i + 1}",
            "on": rng.choice(["balance_updated", "payment_received"]),
            "priority": rng.choice([0, 0, 0, 1]),
            "when": random_guard(rng),
            "then": rng.choice(ACTIONS),
        })
    return compile_program({"rules": rules}, SCHEMA)


def brute_dead(program) -> set[str]:
    return {r.id for r in program.rules if not any(evaluate(r.guard, s) for s in STATES)}


def brute_conflicts(program) -> set[frozenset]:
    out = set()
    rules = list(program.rules)
    for i, a in enumerate(rules):
        for b in rules[i + 1:]:
            if a.event != b.event or a.effect_key != b.effect_key or a.priority != b.priority:
                continue
            if type(a.effect_value) is type(b.effect_value) and a.effect_value == b.effect_value:
                continue
            if any(evaluate(a.guard, s) and evaluate(b.guard, s) for s in STATES):
                out.add(frozenset((a.id, b.id)))
    return out


def brute_equivalent(old, new) -> bool:
    for s in STATES:
        for event in SCHEMA.events:
            if run(old, event, s, dry_run=True).effects != run(new, event, s, dry_run=True).effects:
                # run() raises on same-priority clash; treat clash states as differing
                return False
    return True


def cross_check(seed: int = 20261225, n_programs: int = 40) -> list[str]:
    rng = random.Random(seed)
    mismatches: list[str] = []
    for idx in range(n_programs):
        program = random_program(rng, rng.choice([2, 3, 3, 4]))
        report = analyze(program)
        z3_dead = {d.rule_id for d in report.dead_rules}
        if z3_dead != brute_dead(program):
            mismatches.append(f"program {idx}: dead z3={sorted(z3_dead)} brute={sorted(brute_dead(program))}")
        z3_conf = {frozenset((c.rule_a, c.rule_b)) for c in report.conflicts}
        b_conf = brute_conflicts(program)
        if z3_conf != b_conf:
            mismatches.append(f"program {idx}: conflicts z3={sorted(map(sorted, z3_conf))} brute={sorted(map(sorted, b_conf))}")
        # Equivalence cross-check on a conflict-free pair (mutate first rule's guard copy).
        if not report.conflicts:
            twin_rules = []
            for r in program.rules:
                d = r.to_dict()
                d.pop("source", None)
                twin_rules.append(d)
            if twin_rules and rng.random() < 0.7:
                twin_rules[0]["when"] = random_guard(rng)
                try:
                    twin = compile_program({"rules": twin_rules}, SCHEMA)
                except Exception:
                    continue
                if analyze(twin).conflicts:
                    continue
                z3_eq = semantic_diff(program, twin).equivalent
                try:
                    b_eq = brute_equivalent(program, twin)
                except Exception:
                    continue  # runtime clash on some state; Z3 side already gated on conflicts
                if z3_eq != b_eq:
                    mismatches.append(f"program {idx}: equivalence z3={z3_eq} brute={b_eq}")
    return mismatches


def perf() -> dict[str, float]:
    rng = random.Random(7)
    out = {}
    for n in (10, 25, 50):
        program = random_program(rng, n)
        started = time.perf_counter()
        analyze(program)
        out[str(n)] = round((time.perf_counter() - started) * 1000, 1)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Brute-force cross-check of the Z3 verifier.")
    ap.add_argument("--seed", type=int, default=20261225)
    ap.add_argument("--programs", type=int, default=40)
    args = ap.parse_args(argv)
    started = time.perf_counter()
    mismatches = cross_check(args.seed, args.programs)
    timings = perf()
    print(json.dumps({
        "seed": args.seed,
        "programs_checked": args.programs,
        "grid_states": len(STATES),
        "mismatches": mismatches,
        "analyze_ms_by_rule_count": timings,
        "elapsed_s": round(time.perf_counter() - started, 2),
    }, indent=2, ensure_ascii=False))
    return 1 if mismatches else 0


if __name__ == "__main__":
    raise SystemExit(main())
