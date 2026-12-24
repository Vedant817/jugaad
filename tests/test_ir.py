import unittest

from jugaad.fixtures import load_schema
from jugaad.ir import (
    Action,
    And,
    Atom,
    Const,
    FormulaSyntaxError,
    Not,
    Or,
    Program,
    Rule,
    Schema,
    SchemaError,
    Source,
    canonical_json,
    flatten_and,
    semantic_fingerprint,
    simplify,
)


def make_rule(rule_id="R1", **overrides):
    payload = dict(
        id=rule_id,
        event="balance_updated",
        priority=0,
        guard=Atom("customer.balance", ">", 5000),
        action=Action("notify", target="owner"),
    )
    payload.update(overrides)
    return Rule(**payload)


class SchemaTests(unittest.TestCase):
    def test_schema_roundtrip(self):
        schema = load_schema()
        again = Schema.from_dict(schema.to_dict())
        self.assertEqual(again.to_dict(), schema.to_dict())
        self.assertEqual(again, schema)
        spec = schema.field("customer.balance")
        self.assertEqual((spec.type, spec.minimum, spec.maximum), ("int", 0, 1000000))
        self.assertEqual(schema.field("context.day").values[-1], "sunday")
        self.assertEqual(len(list(schema.iter_fields())), 4)

    def test_schema_errors(self):
        valid = {
            "entities": {"customer": {"balance": {"type": "int", "min": 0, "max": 10}}},
            "events": ["balance_updated"],
        }
        self.assertEqual(Schema.from_dict(valid).to_dict()["events"], ["balance_updated"])
        bad_inputs = [
            [],
            {"entities": {}, "events": ["e"]},
            {"entities": {"customer": {"x": {"type": "int"}}}, "events": ["e"], "extra": True},
            {"entities": {"customer": {"x": {"type": "int", "values": [1]}}}, "events": ["e"]},
            {"entities": {"customer": {"x": {"type": "enum", "values": ["a"], "min": 0}}}, "events": ["e"]},
            {"entities": {"customer": {"x": {"type": "bool", "max": 1}}}, "events": ["e"]},
            {"entities": {"customer": {"x": {"type": "int"}}}, "events": []},
            {"entities": {"customer": {"x": {"type": "int"}}}, "events": ["Bad-Event"]},
            {"entities": {"customer": {"x": {"type": "int"}}}, "events": ["e", "e"]},
            {"entities": {"Bad-Name": {"x": {"type": "int"}}}, "events": ["e"]},
            {"entities": {"customer": {}}, "events": ["e"]},
            {"entities": {"customer": {"x": {"type": "float"}}}, "events": ["e"]},
            {"entities": {"customer": {"x": {"type": "int", "min": 5, "max": 2}}}, "events": ["e"]},
            {"entities": {"customer": {"x": {"type": "int", "min": True}}}, "events": ["e"]},
            {"entities": {"customer": {"x": {"type": "enum", "values": []}}}, "events": ["e"]},
            {"entities": {"customer": {"x": {"type": "enum", "values": ["a", 1]}}}, "events": ["e"]},
            {"entities": {"customer": {"x": {"type": "enum", "values": ["a", "a"]}}}, "events": ["e"]},
            {"entities": {"customer": {"x": {"type": "enum", "values": [True]}}}, "events": ["e"]},
            {"entities": {"customer": {"x": {"type": "str", "min": 1}}}, "events": ["e"]},
            {"entities": {"customer": {"x": {"type": "str", "values": ["a"]}}}, "events": ["e"]},
        ]
        for raw in bad_inputs:
            with self.subTest(raw=raw):
                with self.assertRaises(SchemaError):
                    Schema.from_dict(raw)

    def test_field_lookup_errors(self):
        schema = load_schema()
        for ref in ("balance", "customer.unknown", "unknown.balance", "customer.balance.extra", 7):
            with self.subTest(ref=ref):
                with self.assertRaises(SchemaError):
                    schema.field(ref)

    def test_enum_accepts_int_values_and_bool_field(self):
        schema = Schema.from_dict(
            {
                "entities": {"order": {"level": {"type": "enum", "values": [1, 2]}, "paid": {"type": "bool"}}},
                "events": ["order_created"],
            }
        )
        self.assertEqual(schema.field("order.level").values, (1, 2))


class SimplifyTests(unittest.TestCase):
    def test_flatten_dedupe_sort_and_fold(self):
        a = Atom("customer.balance", ">", 5000)
        b = Atom("customer.name", "!=", "Sharma")
        nested = And((b, And((a, b))))
        result = simplify(nested)
        self.assertIsInstance(result, And)
        # canonical keys: {"field":"customer.balance",...} sorts before {"field":"customer.name",...}
        self.assertEqual(result.parts, (a, b))
        self.assertEqual(simplify(And((a, Const(True)))), a)
        self.assertEqual(simplify(And((a, Const(False)))), Const(False))
        self.assertEqual(simplify(And(())), Const(True))
        self.assertEqual(simplify(Or((a, Const(True)))), Const(True))
        self.assertEqual(simplify(Or((a, Const(False)))), a)
        self.assertEqual(simplify(Or(())), Const(False))
        self.assertEqual(simplify(Not(Not(a))), a)
        self.assertEqual(simplify(Not(Const(True))), Const(False))
        self.assertEqual(simplify(And((a,))), a)
        self.assertEqual(flatten_and(result), (a, b))
        self.assertEqual(flatten_and(a), (a,))

    def test_set_atoms_are_canonical(self):
        atom = simplify(Atom("context.day", "in", ("sunday", "monday", "sunday")))
        self.assertEqual(atom.value, ("monday", "sunday"))
        self.assertEqual(atom.to_dict(), {"field": "context.day", "op": "in", "value": ["monday", "sunday"]})
        with self.assertRaises(FormulaSyntaxError):
            simplify(Atom("context.day", "in", "sunday"))

    def test_formula_keys_are_stable(self):
        self.assertEqual(Atom("customer.name", "!=", "Sharma").key(), '{"field":"customer.name","op":"!=","value":"Sharma"}')
        self.assertEqual(Const(True).key(), '{"const":true}')


class ActionAndProgramTests(unittest.TestCase):
    def test_action_effects_and_descriptions(self):
        self.assertEqual(Action("notify", target="owner").effect(), ("notify_owner", True))
        self.assertEqual(Action("suppress_notify", target="owner").effect(), ("notify_owner", False))
        self.assertEqual(Action("add_tag", tag="vip").effect(), ("tag_vip", True))
        self.assertEqual(Action("notify", target="customer").describe(), "notify(customer)")
        self.assertEqual(Action("add_tag", tag="vip").describe(), "add_tag(vip)")
        with self.assertRaises(ValueError):
            Action("delete_database").effect()

    def test_fingerprint_ignores_ids_order_and_provenance(self):
        rule_a = make_rule("R1", guard=And((Atom("customer.balance", ">", 5000), Atom("customer.name", "!=", "Sharma"))))
        rule_b = make_rule("R2", guard=Atom("context.day", "==", "sunday"), action=Action("suppress_notify", target="owner"))
        baseline = Program(schema=load_schema(), rules=(rule_a, rule_b))

        renamed = Program(
            schema=load_schema(),
            rules=(
                Rule(
                    id="totally_different_id",
                    event=rule_b.event,
                    priority=rule_b.priority,
                    guard=rule_b.guard,
                    action=rule_b.action,
                    source=Source("रविवारी सूचना नको.", "mr-IN", "sarvam:test", 0.8),
                ),
                Rule(
                    id="another_id",
                    event=rule_a.event,
                    priority=rule_a.priority,
                    guard=rule_a.guard,
                    action=rule_a.action,
                    source=Source("some utterance", "ta-IN", "fixture", 1.0),
                ),
            ),
        )
        self.assertEqual(semantic_fingerprint(baseline), semantic_fingerprint(renamed))

        changed = Program(
            schema=load_schema(),
            rules=(make_rule("R1", priority=1, guard=rule_a.guard), rule_b),
        )
        self.assertNotEqual(semantic_fingerprint(baseline), semantic_fingerprint(changed))

    def test_program_lookup_and_serialization(self):
        rule = make_rule(source=Source("u", "hi-IN", "fixture", 0.5))
        program = Program(schema=load_schema(), rules=(rule,))
        self.assertIs(program.rule("R1"), rule)
        with self.assertRaises(KeyError):
            program.rule("missing")
        payload = program.to_dict()
        self.assertEqual(payload["rules"][0]["source"]["lang"], "hi-IN")
        self.assertIn("R1", canonical_json(payload))


if __name__ == "__main__":
    unittest.main()
