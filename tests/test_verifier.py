import unittest

from jugaad.compiler import compile_program
from jugaad.explanation import explain_diff, render_formula
from jugaad.fixtures import load_schema
from jugaad.ir import And, Atom, Not, Schema, semantic_fingerprint
from jugaad.parsers import compile_session
from jugaad.runtime import run
from jugaad.verifier import (
    ConflictedProgramError,
    ResolutionError,
    SchemaMismatchError,
    analyze,
    resolve_conflict,
    semantic_diff,
)

BASELINE_WITNESS = {
    "customer": {"balance": 5001, "name": "Kumar"},
    "context": {"day": "sunday", "hour": 0},
}
DIFF_WITNESS = {
    "customer": {"balance": 5001, "name": "Kumar"},
    "context": {"day": "monday", "hour": 0},
}


def program_from_rules(rules, schema=None):
    return compile_program({"rules": rules}, schema or load_schema())


def raw_rule(rule_id, when, *, on="balance_updated", priority=0, then=None):
    return {
        "id": rule_id,
        "on": on,
        "priority": priority,
        "when": when,
        "then": then or {"kind": "notify", "target": "owner"},
    }


class ConflictAnalysisTests(unittest.TestCase):
    def test_baseline_has_exactly_one_conflict_with_boundary_witness(self):
        program = compile_session("hinglish_session").program
        report = analyze(program)
        self.assertFalse(report.ok)
        self.assertEqual(len(report.conflicts), 1)
        self.assertEqual(report.dead_rules, ())
        self.assertEqual(report.overridden_rules, ())
        conflict = report.conflicts[0]
        self.assertEqual({conflict.rule_a, conflict.rule_b}, {"R1", "R2"})
        self.assertEqual(conflict.event, "balance_updated")
        self.assertEqual(conflict.effect_key, "notify_owner")
        self.assertEqual((conflict.value_a, conflict.value_b), (True, False))
        self.assertEqual(conflict.witness, BASELINE_WITNESS)
        self.assertEqual(report.to_dict()["conflicts"][0]["kind"], "conflict")

    def test_no_conflict_for_different_priority_effect_or_event(self):
        program = program_from_rules(
            [
                raw_rule("R1", {"field": "customer.balance", "op": ">", "value": 5000}),
                raw_rule("R2", {"field": "customer.balance", "op": ">", "value": 5000}, priority=10, then={"kind": "suppress_notify", "target": "owner"}),
                raw_rule("R3", {"field": "customer.balance", "op": ">", "value": 5000}, then={"kind": "notify", "target": "customer"}),
                raw_rule("R4", {"field": "customer.balance", "op": ">", "value": 5000}, on="payment_received", then={"kind": "suppress_notify", "target": "owner"}),
                raw_rule("R5", {"field": "context.hour", "op": "==", "value": 10}, then={"kind": "notify", "target": "owner"}),
            ]
        )
        report = analyze(program)
        # R1/R2 differ in priority, R3/R4 differ in effect key or event, and R5 agrees
        # with R1 on notify_owner=True. Only R1 is silently overridden by R2.
        self.assertEqual(report.conflicts, ())
        self.assertEqual(report.dead_rules, ())
        self.assertEqual([o.rule_id for o in report.overridden_rules], ["R1"])

    def test_disjoint_guards_do_not_conflict(self):
        program = program_from_rules(
            [
                raw_rule("R1", {"all": [
                    {"field": "customer.balance", "op": ">", "value": 5000},
                    {"field": "context.day", "op": "==", "value": "monday"},
                ]}),
                raw_rule("R2", {"field": "context.day", "op": "==", "value": "sunday"}, then={"kind": "suppress_notify", "target": "owner"}),
            ]
        )
        self.assertTrue(analyze(program).ok)

    def test_enums_in_and_not_in_are_respected_by_solver(self):
        program = program_from_rules(
            [
                raw_rule("R1", {"field": "context.day", "op": "in", "value": ["saturday", "sunday"]}),
                raw_rule("R2", {"field": "context.day", "op": "not_in", "value": ["monday", "tuesday", "wednesday", "thursday", "friday"]}, then={"kind": "suppress_notify", "target": "owner"}),
            ]
        )
        report = analyze(program)
        self.assertEqual(len(report.conflicts), 1)
        # Boundary witness picks the first enum value in schema order inside the overlap.
        self.assertEqual(report.conflicts[0].witness["context"]["day"], "saturday")

    def test_correlated_non_numeric_choices_yield_a_real_witness(self):
        schema = Schema.from_dict(
            {
                "entities": {
                    "customer": {"name": {"type": "enum", "values": ["Kumar", "Sharma"]}},
                    "context": {"day": {"type": "enum", "values": ["monday", "sunday"]}},
                },
                "events": ["balance_updated"],
            }
        )
        guard = {
            "any": [
                {
                    "all": [
                        {"field": "context.day", "op": "==", "value": "monday"},
                        {"field": "customer.name", "op": "==", "value": "Sharma"},
                    ]
                },
                {
                    "all": [
                        {"field": "context.day", "op": "==", "value": "sunday"},
                        {"field": "customer.name", "op": "==", "value": "Kumar"},
                    ]
                },
            ]
        }
        program = program_from_rules(
            [
                raw_rule("R1", guard),
                raw_rule("R2", {"const": True}, then={"kind": "suppress_notify", "target": "owner"}),
            ],
            schema=schema,
        )
        witness = analyze(program).conflicts[0].witness
        self.assertEqual(witness, {"customer": {"name": "Kumar"}, "context": {"day": "sunday"}})

    def test_string_witness_falls_back_when_all_preferred_probes_are_banned(self):
        banned = ["Kumar", "Verma", "Gupta", "Sharma", "Priya", "guest", "other"] + [f"value_{i}" for i in range(24)]
        guard = {
            "all": [
                {"field": "context.day", "op": "==", "value": "sunday"},
                {"field": "customer.name", "op": "not_in", "value": banned},
            ]
        }
        program = program_from_rules(
            [
                raw_rule("R1", guard),
                raw_rule("R2", {"const": True}, then={"kind": "suppress_notify", "target": "owner"}),
            ]
        )
        witness = analyze(program).conflicts[0].witness
        self.assertEqual(witness["context"]["day"], "sunday")
        self.assertNotIn(witness["customer"]["name"], banned)
        self.assertIsInstance(witness["customer"]["name"], str)

    def test_empty_in_set_is_unsat_atom(self):
        program = program_from_rules(
            [
                raw_rule("R1", {"field": "context.day", "op": "in", "value": []}),
                raw_rule("R2", {"field": "context.day", "op": "==", "value": "sunday"}, then={"kind": "suppress_notify", "target": "owner"}),
            ]
        )
        report = analyze(program)
        self.assertEqual(report.conflicts, ())
        self.assertEqual([d.rule_id for d in report.dead_rules], ["R1"])
        self.assertEqual(report.dead_rules[0].unsat_core, ("context.day in []",))


class ResolutionTests(unittest.TestCase):
    def test_prefer_notify_matches_resolved_fixture(self):
        baseline = compile_session("hinglish_session").program
        resolved = resolve_conflict(baseline, prefer_rule_id="R1", other_rule_id="R2")
        report = analyze(resolved)
        self.assertTrue(report.ok)
        self.assertEqual(report.conflicts, ())
        self.assertEqual(report.dead_rules, ())
        self.assertEqual(resolved.rule("R1").guard, baseline.rule("R1").guard)
        expected_r2 = And(
            (
                Atom("context.day", "==", "sunday"),
                Not(And((Atom("customer.balance", ">", 5000), Atom("customer.name", "!=", "Sharma")))),
            )
        )
        self.assertEqual(resolved.rule("R2").guard, expected_r2)
        fixture = compile_session("hinglish_resolved_5000").program
        self.assertEqual(semantic_fingerprint(resolved), semantic_fingerprint(fixture))

    def test_prefer_suppress_rewrites_loser_rule(self):
        baseline = compile_session("hinglish_session").program
        resolved = resolve_conflict(baseline, prefer_rule_id="R2", other_rule_id="R1")
        self.assertTrue(analyze(resolved).ok)
        expected_r1 = And(
            (
                Atom("customer.balance", ">", 5000),
                Atom("customer.name", "!=", "Sharma"),
                Not(Atom("context.day", "==", "sunday")),
            )
        )
        self.assertEqual(resolved.rule("R1").guard, expected_r1)
        self.assertNotEqual(
            semantic_fingerprint(resolved),
            semantic_fingerprint(compile_session("hinglish_resolved_5000").program),
        )

    def test_resolution_preserves_provenance(self):
        baseline = compile_session("hinglish_session").program
        resolved = resolve_conflict(baseline, prefer_rule_id="R1", other_rule_id="R2")
        self.assertEqual(resolved.rule("R2").source, baseline.rule("R2").source)
        self.assertEqual(resolved.rule("R2").priority, baseline.rule("R2").priority)

    def test_loser_that_becomes_unreachable_is_pruned(self):
        program = program_from_rules(
            [
                raw_rule("R1", {"const": True}),
                raw_rule("R2", {"const": True}, then={"kind": "suppress_notify", "target": "owner"}),
            ]
        )
        conflict = analyze(program).conflicts[0]
        prefer = "R1" if conflict.value_a is True else "R2"
        other = "R2" if prefer == "R1" else "R1"
        resolved = resolve_conflict(program, prefer_rule_id=prefer, other_rule_id=other)
        self.assertEqual([r.id for r in resolved.rules], ["R1"])
        self.assertTrue(analyze(resolved).ok)

    def test_resolution_errors(self):
        baseline = compile_session("hinglish_session").program
        with self.assertRaises(ResolutionError):
            resolve_conflict(baseline, "R1", "R1")
        with self.assertRaises(ResolutionError):
            resolve_conflict(baseline, "R1", "R404")
        already = compile_session("hinglish_resolved_5000").program
        with self.assertRaises(ResolutionError):
            resolve_conflict(already, "R1", "R2")


class DeadAndOverriddenTests(unittest.TestCase):
    def test_dead_rule_gets_deletion_minimal_unsat_core(self):
        program = program_from_rules(
            [
                raw_rule(
                    "R1",
                    {
                        "all": [
                            {"field": "customer.balance", "op": ">", "value": 5000},
                            {"field": "customer.balance", "op": "<=", "value": 3000},
                            {"field": "customer.name", "op": "!=", "value": "Sharma"},
                        ]
                    },
                ),
                raw_rule("R2", {"field": "context.day", "op": "==", "value": "sunday"}, then={"kind": "suppress_notify", "target": "owner"}),
            ]
        )
        report = analyze(program)
        self.assertEqual(len(report.dead_rules), 1)
        dead = report.dead_rules[0]
        self.assertEqual(dead.rule_id, "R1")
        self.assertEqual(len(dead.unsat_core), 2)
        self.assertEqual(set(dead.unsat_core), {"customer.balance > 5000", "customer.balance <= 3000"})
        self.assertFalse(report.ok)
        self.assertEqual(report.to_dict()["dead_rules"][0]["reason"], "unsatisfiable_guard")

    def test_constant_false_guard_is_dead(self):
        program = program_from_rules(
            [
                raw_rule("R1", {"const": False}),
                raw_rule("R2", {"field": "context.day", "op": "==", "value": "sunday"}, then={"kind": "suppress_notify", "target": "owner"}),
            ]
        )
        dead = analyze(program).dead_rules
        self.assertEqual([(d.rule_id, d.unsat_core) for d in dead], [("R1", ("false",))])

    def test_schema_bounds_make_guards_dead(self):
        program = program_from_rules(
            [
                raw_rule("R1", {"all": [
                    {"field": "customer.balance", "op": ">", "value": 2000000},
                    {"field": "context.hour", "op": "==", "value": 10},
                ]}),
                raw_rule("R2", {"field": "context.day", "op": "==", "value": "sunday"}, then={"kind": "suppress_notify", "target": "owner"}),
            ]
        )
        dead = analyze(program).dead_rules
        self.assertEqual(len(dead), 1)
        self.assertEqual(dead[0].unsat_core, ("customer.balance > 2000000",))

    def test_rule_always_overridden_by_higher_priority_is_reported(self):
        program = program_from_rules(
            [
                raw_rule("R1", {"field": "customer.balance", "op": ">", "value": 5000}),
                raw_rule("R2", {"field": "customer.balance", "op": ">", "value": 3000}, priority=10, then={"kind": "suppress_notify", "target": "owner"}),
            ]
        )
        report = analyze(program)
        self.assertEqual(report.conflicts, ())
        self.assertTrue(report.ok)  # overridden rules are a warning, not ambiguity
        self.assertEqual(len(report.overridden_rules), 1)
        overridden = report.overridden_rules[0]
        self.assertEqual(overridden.rule_id, "R1")
        self.assertEqual(overridden.effect_key, "notify_owner")
        self.assertEqual(overridden.overridden_by, ("R2",))

    def test_partially_overridden_rule_is_not_reported(self):
        program = program_from_rules(
            [
                raw_rule("R1", {"all": [
                    {"field": "customer.balance", "op": ">", "value": 5000},
                    {"field": "customer.name", "op": "!=", "value": "Sharma"},
                ]}),
                raw_rule("R2", {"field": "context.day", "op": "==", "value": "sunday"}, priority=10, then={"kind": "suppress_notify", "target": "owner"}),
            ]
        )
        self.assertEqual(analyze(program).overridden_rules, ())


class SemanticDiffTests(unittest.TestCase):
    def test_equivalence_across_languages_for_resolved_versions(self):
        hinglish = resolve_conflict(compile_session("hinglish_session").program, "R1", "R2")
        hindi = resolve_conflict(compile_session("hindi_session").program, "R1", "R2")
        marathi = resolve_conflict(compile_session("marathi_session").program, "R1", "R2")
        for other in (hindi, marathi):
            report = semantic_diff(hinglish, other)
            self.assertTrue(report.equivalent)
            self.assertEqual(report.differences, ())
            self.assertEqual(report.to_dict(), {"equivalent": True, "differences": []})

    def test_threshold_edit_has_smallest_counterexample(self):
        old = compile_session("hinglish_resolved_5000").program
        new = compile_session("marathi_edit_resolved_8000").program
        report = semantic_diff(old, new)
        self.assertFalse(report.equivalent)
        self.assertEqual(len(report.differences), 1)
        diff = report.differences[0]
        self.assertEqual(diff.event, "balance_updated")
        self.assertEqual(diff.effect_key, "notify_owner")
        self.assertIs(diff.old_value, True)
        self.assertIsNone(diff.new_value)
        self.assertEqual(diff.witness, DIFF_WITNESS)
        # Independent replay through the deterministic runtime agrees with the solver.
        self.assertIs(run(old, diff.event, diff.witness).effects.get("notify_owner"), True)
        self.assertIsNone(run(new, diff.event, diff.witness).effects.get("notify_owner"))
        text = explain_diff(diff)
        self.assertIn("₹", text)
        self.assertIn("customer.balance=₹5,001", text)
        self.assertIn("context.day='monday'", text)

    def test_diff_preconditions(self):
        old = compile_session("hinglish_resolved_5000").program
        with self.assertRaises(ConflictedProgramError):
            semantic_diff(compile_session("hinglish_session").program, old)
        with self.assertRaises(ConflictedProgramError):
            semantic_diff(old, compile_session("hinglish_session").program)
        other_schema = Schema.from_dict(
            {"entities": {"customer": {"balance": {"type": "int", "min": 0, "max": 999}}}, "events": ["balance_updated"]}
        )
        with self.assertRaises(SchemaMismatchError):
            semantic_diff(old, program_from_rules([raw_rule("R1", {"const": True})], schema=other_schema))

    def test_semantic_diff_ignores_rule_ids(self):
        old = compile_session("hinglish_resolved_5000").program
        renamed_rules = []
        for index, rule in enumerate(old.rules, start=1):
            renamed_rules.append(
                {
                    "id": f"X{index}",
                    "on": rule.event,
                    "priority": rule.priority,
                    "when": rule.guard.to_dict(),
                    "then": rule.action.to_dict(),
                }
            )
        renamed = program_from_rules(renamed_rules)
        self.assertTrue(semantic_diff(old, renamed).equivalent)


class SolverTimeoutTests(unittest.TestCase):
    def test_timeout_unknown_fails_closed_never_silent_pass(self):
        import os
        from unittest import mock
        from z3 import unknown as z3_unknown
        from jugaad.service import JugaadService, ServiceError
        from jugaad.store import Store
        from jugaad.verifier import VerificationTimeoutError, resolve_solver_timeout_ms

        program = compile_session("hinglish_resolved_5000").program
        with mock.patch.dict(os.environ, {"JUGAAD_Z3_TIMEOUT_MS": "2500"}):
            self.assertEqual(resolve_solver_timeout_ms(None), 2500)
        self.assertEqual(resolve_solver_timeout_ms(750), 750)
        with self.assertRaises(ValueError):
            analyze(program, timeout_ms=0)
        with self.assertRaises(ValueError):
            analyze(program, timeout_ms=-5)

        # Simulate Z3 returning `unknown` (timeout): analyze() MUST raise VerificationTimeoutError.
        with mock.patch("jugaad.verifier.Solver.check", return_value=z3_unknown), \
             mock.patch("jugaad.verifier.Solver.reason_unknown", return_value="timeout"):
            with self.assertRaises(VerificationTimeoutError):
                analyze(program, timeout_ms=10, backend="z3")

        # Default backend="auto" must also fail closed when a complex guard falls back to Z3.
        wide_guard = {
            "any": [
                {"all": [
                    {"field": "customer.balance", "op": "==", "value": i},
                    {"field": "context.hour", "op": "==", "value": i % 24},
                ]}
                for i in range(70)
            ]
        }
        wide_prog = program_from_rules([raw_rule("W1", wide_guard)])
        with mock.patch("jugaad.verifier.Solver.check", return_value=z3_unknown), \
             mock.patch("jugaad.verifier.Solver.reason_unknown", return_value="timeout"):
            with self.assertRaises(VerificationTimeoutError):
                analyze(wide_prog, timeout_ms=10)

        # Service /execute must fail closed (409) with zero dispatches on solver timeout.
        svc = JugaadService(store=Store(":memory:"))
        try:
            with mock.patch("jugaad.service.analyze", side_effect=VerificationTimeoutError("timeout")):
                with self.assertRaises(ServiceError) as ctx:
                    svc.execute({
                        "session": "hinglish_resolved_5000",
                        "event": "balance_updated",
                        "state": {"customer": {"balance": 6000, "name": "Kumar"}, "context": {"day": "sunday", "hour": 11}},
                    })
                self.assertEqual(ctx.exception.status, 409)
                self.assertEqual(ctx.exception.error_type, "VerificationTimeout")
                self.assertEqual(svc.dispatched, [])
        finally:
            svc.store.close()


if __name__ == "__main__":
    unittest.main()
