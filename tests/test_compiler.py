import copy
import unittest

from jugaad.compiler import CompileError, compile_program
from jugaad.fixtures import load_schema
from jugaad.ir import Const
from jugaad.parsers import compile_session


def rule(rule_id="R1", **overrides):
    base = {
        "id": rule_id,
        "on": "balance_updated",
        "priority": 0,
        "when": {"all": [{"field": "customer.balance", "op": ">", "value": 5000}]},
        "then": {"kind": "notify", "target": "owner"},
        "source": {"utterance": "test", "lang": "hi-Latn", "parser": "fixture", "confidence": 0.9},
    }
    base.update(overrides)
    return base


def codes(exc: CompileError) -> list[str]:
    return [diag.code for diag in exc.diagnostics]


class CompilerTests(unittest.TestCase):
    def setUp(self):
        self.schema = load_schema()

    def compile(self, rules):
        return compile_program({"rules": rules}, self.schema)

    def assert_error(self, candidate, expected_code):
        with self.assertRaises(CompileError) as ctx:
            compile_program(candidate, self.schema)
        self.assertIn(expected_code, codes(ctx.exception), msg=[str(d) for d in ctx.exception.diagnostics])
        return ctx.exception

    def test_compile_fixture_session(self):
        program = compile_session("hinglish_session", self.schema).program
        self.assertEqual([r.id for r in program.rules], ["R1", "R2"])
        self.assertEqual(program.rule("R1").source.lang, "hi-Latn")
        self.assertEqual(program.rule("R1").source.confidence, 1.0)
        self.assertEqual(program.rule("R2").action.kind, "suppress_notify")

    def test_candidate_structure_errors(self):
        self.assert_error([], "bad_candidate")
        self.assert_error({"rules": [], "extra": 1}, "unknown_key")
        self.assert_error({"rules": []}, "empty_rules")
        self.assert_error({"rules": "nope"}, "bad_rules")
        self.assert_error({"rules": ["nope"]}, "bad_rule")
        self.assert_error({"rules": [rule(extra="x")]}, "unknown_key")

    def test_rule_id_event_priority_errors(self):
        self.assert_error({"rules": [rule("1bad")]}, "invalid_rule_id")
        self.assert_error({"rules": [rule("R1"), rule("R1")]}, "duplicate_rule_id")
        self.assert_error({"rules": [rule(on="unknown_event")]}, "unknown_event")
        self.assert_error({"rules": [rule(priority=True)]}, "bad_priority")
        self.assert_error({"rules": [rule(priority="0")]}, "bad_priority")
        self.assert_error({"rules": [{k: v for k, v in rule().items() if k != "when"}]}, "missing_guard")

    def test_valid_variants(self):
        program = self.compile(
            [
                rule(
                    "A",
                    priority=5,
                    when={
                        "any": [
                            {"field": "customer.balance", "op": "in", "value": [6000, 7000]},
                            {"field": "customer.name", "op": "not_in", "value": ["Sharma", "Verma"]},
                        ]
                    },
                ),
                rule("B", when={"not": {"field": "context.day", "op": "==", "value": "sunday"}}, then={"kind": "add_tag", "tag": "follow_up"}),
                rule("C", on="payment_received", when={"field": "context.hour", "op": ">=", "value": 9}, then={"kind": "notify", "target": "customer"}),
                rule("D", priority=2, when={"const": False}),
                rule("E", when={"const": True}),
            ]
        )
        self.assertEqual([r.id for r in program.rules], ["A", "B", "C", "D", "E"])
        self.assertEqual(program.rule("A").priority, 5)
        self.assertEqual(program.rule("A").guard.parts[0].value, (6000, 7000))
        self.assertEqual(program.rule("A").guard.parts[1].op, "not_in")
        self.assertEqual(program.rule("D").guard, Const(False))
        self.assertEqual(program.rule("E").guard, Const(True))
        self.assertIsNone(compile_program({"rules": [{k: v for k, v in rule().items() if k != "source"}]}, self.schema).rule("R1").source)

    def test_formula_errors(self):
        bad_formulas = [
            ("bad_formula", "not-an-object"),
            ("bad_formula", {"field": "customer.balance", "op": ">"}),
            ("bad_formula", {"all": "not-a-list"}),
            ("bad_formula", {"any": {}}),
            ("bad_formula", {"unknown": []}),
            ("unknown_field", {"field": "customer.salary", "op": ">", "value": 1}),
            ("unknown_field", {"field": "balance", "op": ">", "value": 1}),
            ("unknown_operator", {"field": "customer.balance", "op": "=~", "value": 1}),
            ("type_mismatch", {"field": "customer.name", "op": ">", "value": "x"}),
            ("type_mismatch", {"field": "customer.balance", "op": "==", "value": "5000"}),
            ("type_mismatch", {"field": "customer.balance", "op": "==", "value": True}),
            ("type_mismatch", {"field": "customer.balance", "op": "in", "value": 5000}),
            ("type_mismatch", {"field": "customer.balance", "op": "in", "value": [5000, "5001"]}),
            ("type_mismatch", {"field": "context.day", "op": "==", "value": "funday"}),
            ("type_mismatch", {"const": 1}),
        ]
        for expected, formula in bad_formulas:
            with self.subTest(formula=formula):
                exc = self.assert_error({"rules": [rule(when=formula)]}, expected)
                self.assertEqual(len(exc.diagnostics), 1)

    def test_formula_depth_limit(self):
        formula = {"field": "customer.balance", "op": ">", "value": 5000}
        for _ in range(55):
            formula = {"not": formula}
        exc = self.assert_error({"rules": [rule(when=formula)]}, "formula_too_deep")
        self.assertTrue(any(d.code == "formula_too_deep" for d in exc.diagnostics))

    def test_action_errors(self):
        bad = [
            ("bad_action", None),
            ("bad_action", []),
            ("bad_action", {}),
            ("unknown_action", {"kind": "delete_all"}),
            ("bad_target", {"kind": "notify"}),
            ("bad_target", {"kind": "suppress_notify", "target": "everyone"}),
            ("unknown_key", {"kind": "notify", "target": "owner", "extra": 1}),
            ("unknown_key", {"kind": "add_tag", "tag": "vip", "extra": 1}),
            ("bad_tag", {"kind": "add_tag", "tag": "VIP"}),
            ("bad_tag", {"kind": "add_tag"}),
            ("bad_tag", {"kind": "add_tag", "tag": "has space"}),
        ]
        for expected, action in bad:
            with self.subTest(action=action):
                self.assert_error({"rules": [rule(then=action)]}, expected)

    def test_source_errors(self):
        bad = [
            ("bad_source", "text"),
            ("bad_source", {"utterance": "u", "lang": "hi-IN"}),
            ("bad_source", {"utterance": "", "lang": "hi-IN", "parser": "fixture"}),
            ("bad_source", {"utterance": "u", "lang": "hi-IN", "parser": "fixture", "confidence": 1.5}),
            ("bad_source", {"utterance": "u", "lang": "hi-IN", "parser": "fixture", "confidence": True}),
            ("unknown_key", {"utterance": "u", "lang": "hi-IN", "parser": "fixture", "extra": 1}),
        ]
        for expected, source in bad:
            with self.subTest(source=source):
                self.assert_error({"rules": [rule(source=source)]}, expected)

    def test_multiple_diagnostics_are_aggregated(self):
        first = rule("1bad")
        second = rule("R2", when={"field": "customer.unknown", "op": ">", "value": 1}, then={"kind": "delete_all"})
        exc = self.assert_error({"rules": [first, second]}, "invalid_rule_id")
        found = set(codes(exc))
        self.assertTrue({"invalid_rule_id", "unknown_field", "unknown_action"} <= found, found)
        self.assertIn("compile error(s)", str(exc))

    def test_diagnostics_do_not_leak_partial_rules(self):
        candidate = {"rules": [rule("R1"), rule("R2", then={"kind": "delete_all"})]}
        with self.assertRaises(CompileError) as ctx:
            compile_program(copy.deepcopy(candidate), self.schema)
        self.assertEqual([d.path for d in ctx.exception.diagnostics], ["$.rules[1].then.kind"])


if __name__ == "__main__":
    unittest.main()
