import unittest

from jugaad.compiler import compile_program
from jugaad.fixtures import load_schema
from jugaad.ir import And, Atom, Const, Not, Or
from jugaad.parsers import compile_session
from jugaad.runtime import (
    AmbiguousExecutionError,
    AmbiguousProgramError,
    Executor,
    StateError,
    evaluate,
    plan_execution,
    run,
    validate_state,
)


def state(day="monday", balance=6000, name="Kumar", hour=11):
    return {"customer": {"balance": balance, "name": name}, "context": {"day": day, "hour": hour}}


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


class StateValidationTests(unittest.TestCase):
    def setUp(self):
        self.schema = load_schema()

    def test_valid_state_is_returned_as_plain_dict(self):
        clean = validate_state(self.schema, state())
        self.assertEqual(clean, state())
        self.assertIsNot(clean, state())

    def test_invalid_states_report_problems(self):
        bad_states = [
            "not-a-dict",
            {},
            {**state(), "extra": {}},
            {k: v for k, v in state().items() if k != "context"},
            {"customer": {"balance": 6000}, "context": {"day": "monday", "hour": 11}},
            {"customer": {"balance": 6000, "name": "Kumar", "tier": "x"}, "context": {"day": "monday", "hour": 11}},
            state(balance="6000"),
            state(balance=True),
            state(balance=-1),
            state(balance=1000001),
            state(hour=24),
            state(hour=False),
            state(day="funday"),
            state(name=5),
        ]
        for bad in bad_states:
            with self.subTest(bad=bad):
                with self.assertRaises(StateError):
                    validate_state(self.schema, bad)

    def test_multiple_problems_are_aggregated(self):
        bad = state(balance=-5, hour=99, day="funday")
        with self.assertRaises(StateError) as ctx:
            validate_state(self.schema, bad)
        message = str(ctx.exception)
        for fragment in ("customer.balance", "context.hour", "context.day"):
            self.assertIn(fragment, message)


class EvaluateTests(unittest.TestCase):
    def test_all_operators_and_connectives(self):
        s = state(day="sunday", balance=5001, name="Kumar", hour=11)
        cases = [
            (Atom("customer.balance", ">", 5000), True),
            (Atom("customer.balance", ">", 5001), False),
            (Atom("customer.balance", ">=", 5001), True),
            (Atom("customer.balance", "<", 5002), True),
            (Atom("customer.balance", "<=", 5000), False),
            (Atom("customer.name", "==", "Kumar"), True),
            (Atom("customer.name", "!=", "Sharma"), True),
            (Atom("customer.name", "!=", "Kumar"), False),
            (Atom("context.day", "in", ("saturday", "sunday")), True),
            (Atom("context.day", "not_in", ("monday", "tuesday")), True),
            (Atom("context.day", "in", ()), False),
            (Atom("context.day", "not_in", ()), True),
            (Not(Atom("context.day", "==", "sunday")), False),
            (And((Atom("customer.balance", ">", 5000), Atom("customer.name", "!=", "Sharma"))), True),
            (And((Atom("customer.balance", ">", 5000), Atom("customer.name", "!=", "Kumar"))), False),
            (Or((Atom("context.day", "==", "sunday"), Atom("context.day", "==", "monday"))), True),
            (Or((Atom("context.day", "==", "monday"), Atom("context.day", "==", "tuesday"))), False),
            (Const(True), True),
            (Const(False), False),
        ]
        for formula, expected in cases:
            with self.subTest(formula=formula):
                self.assertIs(evaluate(formula, s), expected)


class PlanningTests(unittest.TestCase):
    def setUp(self):
        self.resolved = compile_session("hinglish_resolved_5000").program
        self.baseline = compile_session("hinglish_session").program

    def test_sunday_notifies_after_resolution(self):
        receipt = plan_execution(self.resolved, "balance_updated", state(day="sunday", balance=6000, name="Kumar"))
        self.assertEqual(receipt.fired_rules, ("R1",))
        self.assertEqual(dict(receipt.winners), {"notify_owner": "R1"})
        self.assertEqual(dict(receipt.effects), {"notify_owner": True})
        self.assertEqual(receipt.actions, ({"kind": "notify", "target": "owner"},))
        self.assertTrue(receipt.receipt_id.startswith("rcpt_"))
        self.assertEqual(len(receipt.receipt_id), 5 + 64)
        self.assertFalse(receipt.dry_run)
        self.assertFalse(receipt.replayed)
        payload = receipt.to_dict()
        self.assertEqual(payload["effects"], {"notify_owner": True})
        self.assertEqual(payload["state"]["customer"]["balance"], 6000)

    def test_sunday_sharma_is_suppressed(self):
        receipt = plan_execution(self.resolved, "balance_updated", state(day="sunday", balance=6000, name="Sharma"))
        self.assertEqual(receipt.fired_rules, ("R2",))
        self.assertEqual(dict(receipt.effects), {"notify_owner": False})
        self.assertEqual(receipt.actions, ())

    def test_boundary_values(self):
        above = plan_execution(self.resolved, "balance_updated", state(day="monday", balance=5001))
        self.assertEqual(dict(above.effects), {"notify_owner": True})
        at = plan_execution(self.resolved, "balance_updated", state(day="monday", balance=5000))
        self.assertEqual(at.fired_rules, ())
        self.assertEqual(dict(at.effects), {})
        self.assertEqual(at.actions, ())

    def test_unresolved_conflict_is_ambiguous_at_plan_time(self):
        with self.assertRaises(AmbiguousExecutionError) as ctx:
            plan_execution(self.baseline, "balance_updated", state(day="sunday", balance=6000, name="Kumar"))
        self.assertEqual(ctx.exception.effect_key, "notify_owner")
        self.assertEqual(ctx.exception.rule_ids, ("R1", "R2"))

    def test_unknown_event_is_rejected(self):
        with self.assertRaises(StateError):
            plan_execution(self.resolved, "customer_deleted", state())

    def test_receipt_id_is_content_addressed(self):
        first = plan_execution(self.resolved, "balance_updated", state())
        second = plan_execution(self.resolved, "balance_updated", state())
        self.assertEqual(first.receipt_id, second.receipt_id)
        dry = plan_execution(self.resolved, "balance_updated", state(), dry_run=True)
        self.assertNotEqual(first.receipt_id, dry.receipt_id)
        keyed = plan_execution(self.resolved, "balance_updated", state(), idempotency_key="k1")
        self.assertNotEqual(first.receipt_id, keyed.receipt_id)
        other_state = plan_execution(self.resolved, "balance_updated", state(balance=6001))
        self.assertNotEqual(first.receipt_id, other_state.receipt_id)

    def test_run_helper_does_not_check_conflicts(self):
        receipt = run(self.resolved, "balance_updated", state(day="sunday"))
        self.assertEqual(dict(receipt.effects), {"notify_owner": True})


class ExecutorTests(unittest.TestCase):
    def setUp(self):
        self.resolved = compile_session("hinglish_resolved_5000").program
        self.baseline = compile_session("hinglish_session").program
        self.dispatched = []
        self.events = []

        def dispatcher(action, context):
            self.dispatched.append(dict(action))
            self.events.append(dict(context))

        self.executor = Executor(dispatcher=dispatcher)

    def test_executor_refuses_conflicted_program(self):
        with self.assertRaises(AmbiguousProgramError):
            self.executor.execute(self.baseline, "balance_updated", state(day="sunday"))
        self.assertEqual(self.dispatched, [])
        self.assertEqual(self.executor.audit_log, [])

    def test_dry_run_plans_without_side_effects(self):
        receipt = self.executor.execute(self.resolved, "balance_updated", state(day="sunday"), dry_run=True)
        self.assertTrue(receipt.dry_run)
        self.assertEqual(receipt.actions, ({"kind": "notify", "target": "owner"},))
        self.assertEqual(self.dispatched, [])
        self.assertEqual(self.executor.audit_log, [])
        self.assertEqual(self.executor._idempotency, {})

    def test_real_execution_dispatches_and_audits(self):
        receipt = self.executor.execute(self.resolved, "balance_updated", state(day="sunday"), idempotency_key="k-1")
        self.assertEqual(self.dispatched, [{"kind": "notify", "target": "owner"}])
        self.assertEqual(len(self.executor.audit_log), 1)
        self.assertEqual(self.events[0]["event"], "balance_updated")
        self.assertEqual(self.events[0]["receipt_id"], receipt.receipt_id)
        self.assertEqual(self.events[0]["state"]["customer"]["name"], "Kumar")

    def test_idempotent_replay_is_not_dispatched_twice(self):
        first = self.executor.execute(self.resolved, "balance_updated", state(day="sunday"), idempotency_key="k-1")
        second = self.executor.execute(self.resolved, "balance_updated", state(day="sunday"), idempotency_key="k-1")
        self.assertTrue(second.replayed)
        self.assertFalse(first.replayed)
        self.assertEqual(first.receipt_id, second.receipt_id)
        self.assertEqual(len(self.dispatched), 1)
        self.assertEqual(len(self.executor.audit_log), 1)
        third = self.executor.execute(self.resolved, "balance_updated", state(day="sunday"), idempotency_key="k-2")
        self.assertFalse(third.replayed)
        self.assertEqual(len(self.dispatched), 2)
        self.assertEqual(len(self.executor.audit_log), 2)

    def test_suppressed_rule_dispatches_nothing(self):
        receipt = self.executor.execute(self.resolved, "balance_updated", state(day="sunday", name="Sharma"))
        self.assertEqual(dict(receipt.effects), {"notify_owner": False})
        self.assertEqual(self.dispatched, [])
        self.assertEqual(len(self.executor.audit_log), 1)

    def test_add_tag_action_and_notify_customer(self):
        program = program_from_rules(
            [
                raw_rule("T1", {"field": "customer.name", "op": "==", "value": "Sharma"}, on="payment_received", then={"kind": "add_tag", "tag": "vip"}),
                raw_rule("T2", {"field": "customer.balance", "op": ">", "value": 5000}, on="payment_received", then={"kind": "notify", "target": "customer"}),
            ]
        )
        receipt = self.executor.execute(program, "payment_received", state(balance=7000, name="Sharma"))
        self.assertEqual(dict(receipt.effects), {"notify_customer": True, "tag_vip": True})
        self.assertEqual(
            self.dispatched,
            [{"kind": "notify", "target": "customer"}, {"kind": "add_tag", "tag": "vip"}],
        )

    def test_priority_resolves_different_effect_values(self):
        program = program_from_rules(
            [
                raw_rule("LOW", {"field": "customer.balance", "op": ">", "value": 5000}),
                raw_rule("HIGH", {"field": "customer.balance", "op": ">", "value": 3000}, priority=10, then={"kind": "suppress_notify", "target": "owner"}),
            ]
        )
        receipt = self.executor.execute(program, "balance_updated", state(balance=6000))
        self.assertEqual(receipt.fired_rules, ("LOW", "HIGH"))
        self.assertEqual(dict(receipt.winners), {"notify_owner": "HIGH"})
        self.assertEqual(dict(receipt.effects), {"notify_owner": False})
        self.assertEqual(self.dispatched, [])

    def test_executor_can_disable_conflict_gate_for_testing_priority_resolution(self):
        permissive = Executor(dispatcher=None, check_conflicts=False)
        program = program_from_rules(
            [
                raw_rule("R1", {"const": True}),
                raw_rule("R2", {"const": True}, then={"kind": "suppress_notify", "target": "owner"}),
            ]
        )
        with self.assertRaises(AmbiguousExecutionError):
            permissive.execute(program, "balance_updated", state())


if __name__ == "__main__":
    unittest.main()
