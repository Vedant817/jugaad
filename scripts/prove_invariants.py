"""Formal Z3 proof checker and counterexample finder for JUGAAD implicit invariants.

Runs 12 implicit invariants against Z3 (UNSAT of negated property = proved for
that program/formula) and reports exact counts plus any REAL counterexamples.
"""
from __future__ import annotations

import json
import random
from dataclasses import dataclass
from typing import Any

from z3 import Not as Z3Not

from jugaad.compiler import compile_program
from jugaad.fixtures import load_schema
from jugaad.ir import (
    Action,
    And,
    Atom,
    Const,
    Formula,
    Not,
    Or,
    Program,
    Rule,
    Schema,
    Source,
    canonical_json,
    flatten_and,
    semantic_fingerprint,
    simplify,
)
from jugaad.runtime import evaluate, run, validate_state
from jugaad.verifier import (
    PREFERRED_STRINGS,
    _SolverContext,
    _effect_expr,
    _typed_key,
    analyze,
    clear_analysis_cache,
    resolve_conflict,
    semantic_diff,
)

SEED = 20261225


def _rich_schemas() -> list[Schema]:
    base = load_schema()
    rich = Schema.from_dict({
        "entities": {
            "customer": {
                "balance": {"type": "int", "min": 0, "max": 20},
                "vip": {"type": "bool"},
                "tier": {"type": "enum", "values": [20, 10, 30]},  # unsorted int-enum!
                "name": {"type": "str"},
            },
            "context": {
                "day": {"type": "enum", "values": ["mon", "tue", "sun"]},
                "hour": {"type": "int", "min": 0, "max": 23},
            },
        },
        "events": ["ev_a", "ev_b"],
    })
    unbounded = Schema.from_dict({
        "entities": {
            "item": {
                "score": {"type": "int"},  # no min / max!
                "flag": {"type": "bool"},
                "label": {"type": "str"},
            }
        },
        "events": ["ev"],
    })
    return [base, rich, unbounded]


def _rand_state(rng: random.Random, schema: Schema) -> dict[str, dict[str, Any]]:
    state: dict[str, dict[str, Any]] = {}
    for entity, fields in schema.entities.items():
        ef: dict[str, Any] = {}
        for name, spec in fields.items():
            if spec.type == "int":
                lo = spec.minimum if spec.minimum is not None else -50
                hi = spec.maximum if spec.maximum is not None else 50
                ef[name] = rng.randint(lo, hi)
            elif spec.type == "bool":
                ef[name] = rng.choice((False, True))
            elif spec.type == "enum":
                ef[name] = rng.choice(spec.values)
            else:
                ef[name] = rng.choice((*PREFERRED_STRINGS, "value_0", "Zara", "Asha"))
        state[entity] = ef
    return state


def _rand_atom(rng: random.Random, schema: Schema) -> Atom:
    qualified, spec = rng.choice(list(schema.iter_fields()))
    if spec.type == "int":
        lo = spec.minimum if spec.minimum is not None else -10
        hi = spec.maximum if spec.maximum is not None else 10
        op = rng.choice(("==", "!=", ">", ">=", "<", "<=", "in", "not_in"))
        if op in ("in", "not_in"):
            vals = tuple(rng.randint(lo, hi) for _ in range(rng.randint(0, 3)))
            return Atom(qualified, op, vals)
        # occasionally push outside bounds to trigger dead rules
        val = rng.randint(lo - 2, hi + 2)
        return Atom(qualified, op, val)
    if spec.type == "bool":
        op = rng.choice(("==", "!=", "in", "not_in"))
        if op in ("in", "not_in"):
            vals = tuple(rng.choice((False, True)) for _ in range(rng.randint(0, 2)))
            return Atom(qualified, op, vals)
        return Atom(qualified, op, rng.choice((False, True)))
    if spec.type == "enum":
        op = rng.choice(("==", "!=", "in", "not_in"))
        if op in ("in", "not_in"):
            vals = tuple(rng.choice(spec.values) for _ in range(rng.randint(0, len(spec.values))))
            return Atom(qualified, op, vals)
        return Atom(qualified, op, rng.choice(spec.values))
    # str
    pool = ("Kumar", "Sharma", "Verma", "Gupta", "Priya", "guest", "other", "Zara")
    op = rng.choice(("==", "!=", "in", "not_in"))
    if op in ("in", "not_in"):
        vals = tuple(rng.choice(pool) for _ in range(rng.randint(0, 3)))
        return Atom(qualified, op, vals)
    return Atom(qualified, op, rng.choice(pool))


def _rand_formula(rng: random.Random, schema: Schema, depth: int = 0) -> Formula:
    if depth >= 3:
        return Const(rng.choice((False, True))) if rng.random() < 0.15 else _rand_atom(rng, schema)
    choice = rng.random()
    if choice < 0.45:
        return _rand_atom(rng, schema)
    if choice < 0.55:
        return Const(rng.choice((False, True)))
    if choice < 0.70:
        return Not(_rand_formula(rng, schema, depth + 1))
    cls = And if choice < 0.85 else Or
    n = rng.randint(0, 3)
    return cls(tuple(_rand_formula(rng, schema, depth + 1) for _ in range(n)))


def _rand_action(rng: random.Random) -> Action:
    return rng.choice((
        Action("notify", target="owner"),
        Action("suppress_notify", target="owner"),
        Action("notify", target="customer"),
        Action("add_tag", tag="vip"),
    ))


def _rand_program(rng: random.Random, schema: Schema, *, max_rules: int = 6, simplify_guards: bool = True) -> Program:
    n = rng.randint(1, max_rules)
    rules: list[Rule] = []
    for i in range(n):
        g = _rand_formula(rng, schema)
        if simplify_guards:
            g = simplify(g)
        rules.append(
            Rule(
                id=f"R{i+1}",
                event=rng.choice(schema.events),
                priority=rng.choice((0, 0, 1, 2)),
                guard=g,
                action=_rand_action(rng),
                source=Source("u", "hi-Latn", "gen"),
            )
        )
    return Program(schema=schema, rules=tuple(rules))


@dataclass
class InvariantResult:
    inv_id: str
    title: str
    method: str
    checked: int
    status: str  # "PROVED" | "PASS_BOUNDED" | "COUNTEREXAMPLE"
    detail: str


def check_all() -> list[InvariantResult]:
    rng = random.Random(SEED)
    schemas = _rich_schemas()
    results: list[InvariantResult] = []

    # INV-1: semantic_fingerprint invariance (rename, reorder, provenance, And/Or/in perms & dups)
    inv1_ok = True
    inv1_detail = "0 violations"
    for _ in range(100):
        schema = schemas[rng.randrange(2)]
        prog = _rand_program(rng, schema)
        fp1 = semantic_fingerprint(prog)
        shuffled = list(prog.rules)
        rng.shuffle(shuffled)
        renamed = []
        for idx, r in enumerate(shuffled, start=1):
            g = r.guard
            if isinstance(g, (And, Or)) and len(g.parts) >= 2:
                parts = list(g.parts)
                rng.shuffle(parts)
                parts.append(parts[0])  # duplicate conjunct/disjunct
                g = simplify(type(g)(tuple(parts)))
            elif isinstance(g, Atom) and g.op in ("in", "not_in") and len(g.value) >= 1:
                vals = list(g.value)
                rng.shuffle(vals)
                vals.append(vals[0])
                g = simplify(Atom(g.field, g.op, tuple(vals)))
            renamed.append(
                Rule(f"X{idx}", r.event, r.priority, g, r.action, Source(f"alt-{idx}", "ta-IN", "other"))
            )
        fp2 = semantic_fingerprint(Program(schema=schema, rules=tuple(renamed)))
        if fp1 != fp2:
            inv1_ok = False
            inv1_detail = f"fingerprint drift: {fp1} != {fp2}"
            break
    results.append(InvariantResult("INV-1", "semantic_fingerprint invariance", "bounded property (100)", 100, "PASS_BOUNDED" if inv1_ok else "COUNTEREXAMPLE", inv1_detail))

    # INV-2: resolve_conflict(P, A, B) preservation + dead-rule & 3-way tie check (Z3 formal!)
    inv2_cex: list[str] = []
    inv2_checked = 0
    # 2a. Explicit subsumption dead-rule test: R1 (balance > 3000) vs R2 (balance > 5000)
    sub_prog = compile_program({
        "rules": [
            {"id": "R1", "on": "balance_updated", "priority": 0, "when": {"field": "customer.balance", "op": ">", "value": 3000}, "then": {"kind": "notify", "target": "owner"}},
            {"id": "R2", "on": "balance_updated", "priority": 0, "when": {"field": "customer.balance", "op": ">", "value": 5000}, "then": {"kind": "suppress_notify", "target": "owner"}},
        ]
    }, schemas[0])
    sub_res = resolve_conflict(sub_prog, "R1", "R2")
    sub_rep = analyze(sub_res, backend="z3")
    if sub_rep.dead_rules:
        inv2_cex.append(
            f"DEAD_RULE_LEFT_BEHIND: R1(balance>3000) beats R2(balance>5000) leaves {sub_rep.dead_rules[0].rule_id} "
            f"as dead rule with core {sub_rep.dead_rules[0].unsat_core} (ok={sub_rep.ok})"
        )
    # 2b. Explicit 3-way same-priority tie: R1=True, R2=False, R3=True
    tri_prog = compile_program({
        "rules": [
            {"id": "R1", "on": "balance_updated", "priority": 0, "when": {"field": "customer.balance", "op": ">", "value": 5000}, "then": {"kind": "notify", "target": "owner"}},
            {"id": "R2", "on": "balance_updated", "priority": 0, "when": {"field": "context.day", "op": "==", "value": "sunday"}, "then": {"kind": "suppress_notify", "target": "owner"}},
            {"id": "R3", "on": "balance_updated", "priority": 0, "when": {"field": "customer.name", "op": "==", "value": "Kumar"}, "then": {"kind": "notify", "target": "owner"}},
        ]
    }, schemas[0])
    tri_res = resolve_conflict(tri_prog, "R1", "R2")
    tri_rep = analyze(tri_res, backend="z3")
    if tri_rep.conflicts:
        inv2_cex.append(
            f"THREE_WAY_PARTIAL: resolve_conflict(R1,R2) leaves conflict ({tri_rep.conflicts[0].rule_a},{tri_rep.conflicts[0].rule_b}) (expected pairwise scope)"
        )
    # 2c. Formal Z3 check on 50 conflicted 2-rule programs (semantic preservation)
    pres_failures = 0
    for _ in range(50):
        schema = schemas[1]
        r1 = Rule("R1", "ev_a", 0, simplify(_rand_formula(rng, schema)), Action("notify", target="owner"))
        r2 = Rule("R2", "ev_a", 0, simplify(_rand_formula(rng, schema)), Action("suppress_notify", target="owner"))
        prog = Program(schema=schema, rules=(r1, r2))
        rep = analyze(prog, backend="z3")
        if not rep.conflicts:
            continue
        inv2_checked += 1
        res = resolve_conflict(prog, "R1", "R2")
        ctx = _SolverContext(schema)
        codes = {("bool", False): 1, ("bool", True): 2}
        old_e = _effect_expr(prog, ctx, "ev_a", "notify_owner", codes)
        new_e = _effect_expr(res, ctx, "ev_a", "notify_owner", codes)
        both = ctx.and_expr([ctx.encode(r1.guard), ctx.encode(r2.guard)])
        # Where NOT both fire, old == new must hold everywhere.
        if not ctx.is_unsat([Z3Not(both, ctx=ctx.ctx), old_e != new_e]):
            pres_failures += 1
        # Where both fire, new must equal R1's value (code 2).
        if not ctx.is_unsat([both, new_e != ctx.int_val(codes[("bool", True)])]):
            pres_failures += 1
        if analyze(res, backend="z3").conflicts:
            pres_failures += 1
    if pres_failures:
        inv2_cex.append(f"PRESERVATION_FAILURES={pres_failures}")
    results.append(InvariantResult(
        "INV-2",
        "resolve_conflict preservation & postcondition",
        f"Z3 UNSAT ({inv2_checked} random + 2 edge cases)",
        inv2_checked + 2,
        "COUNTEREXAMPLE" if inv2_cex else "PROVED",
        "; ".join(inv2_cex) if inv2_cex else "0 preservation failures",
    ))

    # INV-3: DeadRule soundness & deletion-minimality (Z3 formal!)
    inv3_checked = 0
    inv3_fail = ""
    for _ in range(150):
        schema = schemas[rng.randrange(3)]
        prog = _rand_program(rng, schema)
        rep = analyze(prog)
        ctx = _SolverContext(schema)
        for d in rep.dead_rules:
            inv3_checked += 1
            rule = prog.rule(d.rule_id)
            conjuncts = list(flatten_and(rule.guard))
            if not ctx.is_unsat([ctx.encode(rule.guard)]):
                inv3_fail = f"unsound dead rule {d.rule_id}"
                break
            # Check minimality on the rendered strings matching conjuncts
            rendered = []
            from jugaad.verifier import _render_formula
            rmap: dict[str, list[Formula]] = {}
            for c in conjuncts:
                rmap.setdefault(_render_formula(c), []).append(c)
            core_forms = []
            for txt in d.unsat_core:
                core_forms.append(rmap[txt].pop(0))
            if not ctx.is_unsat([ctx.encode(c) for c in core_forms]):
                inv3_fail = f"core not unsat for {d.rule_id}: {d.unsat_core}"
                break
            if len(core_forms) > 1:
                for i in range(len(core_forms)):
                    trial = core_forms[:i] + core_forms[i + 1 :]
                    if ctx.is_unsat([ctx.encode(c) for c in trial]):
                        inv3_fail = f"core not minimal for {d.rule_id}: {d.unsat_core}"
                        break
            if inv3_fail:
                break
        if inv3_fail:
            break
    results.append(InvariantResult("INV-3", "DeadRule soundness + deletion-minimality", "Z3 UNSAT", inv3_checked, "COUNTEREXAMPLE" if inv3_fail else "PROVED", inv3_fail or "all dead rules & cores verified"))

    # INV-4: OverriddenRule soundness (Z3 formal!)
    inv4_checked = 0
    inv4_fail = ""
    for _ in range(150):
        schema = schemas[rng.randrange(3)]
        prog = _rand_program(rng, schema)
        rep = analyze(prog)
        ctx = _SolverContext(schema)
        for o in rep.overridden_rules:
            inv4_checked += 1
            r = prog.rule(o.rule_id)
            forms = [ctx.encode(r.guard)] + [Z3Not(ctx.encode(prog.rule(hid).guard), ctx=ctx.ctx) for hid in o.overridden_by]
            if not ctx.is_unsat(forms):
                inv4_fail = f"unsound override {o}"
                break
        if inv4_fail:
            break
    results.append(InvariantResult("INV-4", "OverriddenRule soundness", "Z3 UNSAT", inv4_checked, "COUNTEREXAMPLE" if inv4_fail else "PROVED", inv4_fail or "all overrides verified"))

    # INV-5: Conflict-free rule-order independence (effects/winners/actions vs fired_rules/receipt_id)
    inv5_effects_ok = True
    inv5_fired_cex = ""
    inv5_checked = 0
    for _ in range(100):
        schema = schemas[rng.randrange(2)]
        prog = _rand_program(rng, schema, max_rules=5)
        if analyze(prog).conflicts:
            continue
        inv5_checked += 1
        st = _rand_state(rng, schema)
        ev = rng.choice(schema.events)
        rev_prog = Program(schema=schema, rules=tuple(reversed(prog.rules)))
        rc1 = run(prog, ev, st)
        rc2 = run(rev_prog, ev, st)
        if rc1.effects != rc2.effects or rc1.winners != rc2.winners or rc1.actions != rc2.actions:
            inv5_effects_ok = False
            break
        if not inv5_fired_cex and (rc1.fired_rules != rc2.fired_rules or rc1.receipt_id != rc2.receipt_id):
            inv5_fired_cex = (
                f"effects/winners/actions invariant, BUT fired_rules {rc1.fired_rules} != {rc2.fired_rules} "
                f"-> receipt_id differs ({rc1.receipt_id[:16]} vs {rc2.receipt_id[:16]})"
            )
    inv5_status = "COUNTEREXAMPLE" if (not inv5_effects_ok or inv5_fired_cex) else "PASS_BOUNDED"
    results.append(InvariantResult("INV-5", "Conflict-free permutation independence", "bounded property", inv5_checked, inv5_status, inv5_fired_cex or ("effects changed!" if not inv5_effects_ok else "0 violations")))

    # INV-6: Fast monadic solver == Z3 oracle (analyze + semantic_diff!)
    inv6_checked = 0
    inv6_fail = ""
    for i in range(150):
        schema = schemas[rng.randrange(3)]
        bounded = all(spec.minimum is not None for _q, spec in schema.iter_fields() if spec.type == "int")
        prog = _rand_program(rng, schema, max_rules=5)
        clear_analysis_cache()
        fast = analyze(prog, backend="auto")
        z3r = analyze(prog, backend="z3")
        inv6_checked += 1
        if fast.ok != z3r.ok or fast.dead_rules != z3r.dead_rules or fast.overridden_rules != z3r.overridden_rules:
            inv6_fail = f"analyze mismatch on case {i}: fast={fast} vs z3={z3r}"
            break
        if len(fast.conflicts) != len(z3r.conflicts):
            inv6_fail = f"conflict count mismatch on case {i}"
            break
        for fc, zc in zip(fast.conflicts, z3r.conflicts):
            if (fc.rule_a, fc.rule_b, fc.event, fc.effect_key, fc.value_a, fc.value_b) != (zc.rule_a, zc.rule_b, zc.event, zc.effect_key, zc.value_a, zc.value_b):
                inv6_fail = f"conflict tuple mismatch on case {i}"
                break
            validate_state(schema, fc.witness)
            if not (evaluate(prog.rule(fc.rule_a).guard, fc.witness) and evaluate(prog.rule(fc.rule_b).guard, fc.witness)):
                inv6_fail = f"fast conflict witness invalid on case {i}: {fc.witness}"
                break
            if bounded and fc.witness != zc.witness:
                inv6_fail = f"bounded witness mismatch on case {i}: fast={fc.witness} vs z3={zc.witness}"
                break
        if inv6_fail:
            break
        if not fast.conflicts and i % 2 == 0:
            other = _rand_program(rng, schema, max_rules=4)
            if not analyze(other, backend="auto").conflicts:
                clear_analysis_cache()
                df = semantic_diff(prog, other, backend="auto")
                dz = semantic_diff(prog, other, backend="z3")
                inv6_checked += 1
                if df.equivalent != dz.equivalent or len(df.differences) != len(dz.differences):
                    inv6_fail = f"diff mismatch on case {i}: fast={df} vs z3={dz}"
                    break
                for d_f, d_z in zip(df.differences, dz.differences):
                    validate_state(schema, d_f.witness)
                    if bounded and d_f.witness != d_z.witness:
                        inv6_fail = f"diff bounded witness mismatch on case {i}: fast={d_f.witness} vs z3={d_z.witness}"
                        break
                    if run(prog, d_f.event, d_f.witness).effects.get(d_f.effect_key) == run(other, d_f.event, d_f.witness).effects.get(d_f.effect_key):
                        inv6_fail = f"diff witness does not disagree on case {i}: {d_f}"
                        break
        if inv6_fail:
            break
    results.append(InvariantResult("INV-6", "Fast monadic solver ≡ Z3 oracle", "differential oracle vs Z3", inv6_checked, "COUNTEREXAMPLE" if inv6_fail else "PASS_BOUNDED", inv6_fail or "100% agreement (incl. exact bounded witnesses)"))

    # INV-7: semantic_diff reflexivity, symmetry, counterexample soundness
    inv7_checked = 0
    inv7_fail = ""
    for _ in range(80):
        schema = schemas[rng.randrange(3)]
        p = _rand_program(rng, schema, max_rules=4)
        q = _rand_program(rng, schema, max_rules=4)
        if analyze(p).conflicts or analyze(q).conflicts:
            continue
        inv7_checked += 1
        if not semantic_diff(p, p).equivalent:
            inv7_fail = "reflexivity failed"
            break
        dpq = semantic_diff(p, q)
        dqp = semantic_diff(q, p)
        if dpq.equivalent != dqp.equivalent:
            inv7_fail = "symmetry failed"
            break
        for d in dpq.differences:
            if run(p, d.event, d.witness).effects.get(d.effect_key) == run(q, d.event, d.witness).effects.get(d.effect_key):
                inv7_fail = f"counterexample does not separate: {d}"
                break
        if inv7_fail:
            break
    results.append(InvariantResult("INV-7", "semantic_diff reflexivity/symmetry/soundness", "bounded property", inv7_checked, "COUNTEREXAMPLE" if inv7_fail else "PASS_BOUNDED", inv7_fail or "0 violations"))

    # INV-8: simplify(F) ≡ F (Z3 formal proof!)
    inv8_fail = ""
    for i in range(300):
        schema = schemas[rng.randrange(3)]
        raw = _rand_formula(rng, schema)
        simp = simplify(raw)
        ctx = _SolverContext(schema)
        if not ctx.is_unsat([ctx.encode(raw) != ctx.encode(simp)]):
            inv8_fail = f"case {i}: {raw} != {simp}"
            break
    results.append(InvariantResult("INV-8", "simplify(F) ≡ F", "Z3 UNSAT", 300, "COUNTEREXAMPLE" if inv8_fail else "PROVED", inv8_fail or "300/300 formally proved equivalent"))

    # INV-9: canonical_json & semantic_fingerprint type injectivity (True vs 1, False vs 0)
    inv9_ok = (
        canonical_json(True) != canonical_json(1)
        and canonical_json(False) != canonical_json(0)
        and canonical_json({"b": 2, "a": 1}) == canonical_json({"a": 1, "b": 2})
    )
    results.append(InvariantResult("INV-9", "canonical_json type injectivity (bool vs int)", "exact check", 3, "PROVED" if inv9_ok else "COUNTEREXAMPLE", "true!='1', false!='0', key-order invariant" if inv9_ok else "collision detected"))

    # INV-10: compile_program(P.to_dict(), P.schema) round-trip
    inv10_checked = 0
    inv10_fail = ""
    for _ in range(100):
        schema = schemas[rng.randrange(3)]
        prog = _rand_program(rng, schema, max_rules=5)
        rt = compile_program(prog.to_dict(), schema)
        inv10_checked += 1
        if semantic_fingerprint(prog) != semantic_fingerprint(rt) or analyze(prog) != analyze(rt):
            inv10_fail = "round-trip drift"
            break
    results.append(InvariantResult("INV-10", "compile_program(P.to_dict()) round-trip", "bounded property", inv10_checked, "COUNTEREXAMPLE" if inv10_fail else "PASS_BOUNDED", inv10_fail or "100/100 exact fingerprint & analysis match"))

    # INV-11: All solver witnesses pass runtime.validate_state
    inv11_checked = 0
    inv11_fail = ""
    for _ in range(100):
        schema = schemas[rng.randrange(3)]
        prog = _rand_program(rng, schema, max_rules=5)
        for c in analyze(prog).conflicts:
            inv11_checked += 1
            try:
                validate_state(schema, c.witness)
            except Exception as exc:
                inv11_fail = f"invalid witness {c.witness}: {exc}"
                break
        if inv11_fail:
            break
    results.append(InvariantResult("INV-11", "solver witnesses pass validate_state", "bounded property", inv11_checked, "COUNTEREXAMPLE" if inv11_fail else "PASS_BOUNDED", inv11_fail or "all witnesses schema-valid"))

    # INV-12: runtime.evaluate(F, state) == Z3 satisfiability on fixed state
    inv12_fail = ""
    for i in range(250):
        schema = schemas[rng.randrange(3)]
        f = simplify(_rand_formula(rng, schema))
        st = _rand_state(rng, schema)
        py_val = evaluate(f, st)
        ctx = _SolverContext(schema)
        eqs = [ctx.vars[q] == ctx.z3_value(s, st[q.split(".", 1)[0]][q.split(".", 1)[1]]) for q, s in schema.iter_fields()]
        z3_val = not ctx.is_unsat(eqs + [ctx.encode(f)])
        if py_val != z3_val:
            inv12_fail = f"case {i}: evaluate={py_val} vs z3={z3_val} for {f} on {st}"
            break
    results.append(InvariantResult("INV-12", "runtime.evaluate ≡ Z3 semantics", "Z3 cross-check", 250, "COUNTEREXAMPLE" if inv12_fail else "PROVED", inv12_fail or "250/250 exact agreement"))

    return results


def main() -> int:
    results = check_all()
    print(f"{'ID':<7} {'STATUS':<15} {'N':>4}  {'INVARIANT':<46} DETAIL")
    print("-" * 120)
    for r in results:
        print(f"{r.inv_id:<7} {r.status:<15} {r.checked:>4}  {r.title:<46} {r.detail}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
