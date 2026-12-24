"""Deterministic runtime for Jugaad IR.

The runtime never calls an LLM. It:

1. validates the incoming state against the typed schema,
2. evaluates guards against that state,
3. resolves same-effect rules by priority (fail-closed on an unresolved
   same-priority ambiguity),
4. plans side effects, dry-run style, with a content-addressed receipt,
5. dispatches side effects only for a non-dry-run through an injected sink,
6. makes repeated executions idempotent via an idempotency key.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from hashlib import sha256
from typing import Any, Callable, Mapping

from .ir import (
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
    canonical_json,
    semantic_fingerprint,
)


class StateError(ValueError):
    """Incoming state does not match the program's typed schema."""


class AmbiguousExecutionError(ValueError):
    """Two active rules at the same priority demand conflicting effects."""

    def __init__(self, effect_key: str, rule_ids: tuple[str, ...]):
        self.effect_key = effect_key
        self.rule_ids = rule_ids
        super().__init__(
            f"ambiguous execution for {effect_key}: rules {', '.join(rule_ids)} "
            "are active at the same priority with different effects"
        )


class AmbiguousProgramError(ValueError):
    """Executor refuses to run a program whose conflicts were not resolved."""

    def __init__(self, conflicts: Any):
        self.conflicts = conflicts
        pairs = ", ".join(f"{c.rule_a}/{c.rule_b}" for c in conflicts)
        super().__init__(f"program has unresolved conflicts: {pairs}; clarify before executing")


def validate_state(schema: Schema, state: Any) -> dict[str, dict[str, Any]]:
    """Return a plain-dict copy of `state`, or raise StateError with all problems."""
    if not isinstance(state, Mapping):
        raise StateError("state must be an object keyed by entity name")
    problems: list[str] = []
    extra_entities = set(state) - set(schema.entities)
    missing_entities = set(schema.entities) - set(state)
    if extra_entities:
        problems.append(f"unknown entities: {sorted(extra_entities)}")
    if missing_entities:
        problems.append(f"missing entities: {sorted(missing_entities)}")
    clean: dict[str, dict[str, Any]] = {}
    for entity, fields in schema.entities.items():
        raw = state.get(entity)
        if not isinstance(raw, Mapping):
            if entity in state:
                problems.append(f"{entity} must be an object")
            continue
        extra_fields = set(raw) - set(fields)
        missing_fields = set(fields) - set(raw)
        if extra_fields:
            problems.append(f"{entity}: unknown field(s) {sorted(extra_fields)}")
        if missing_fields:
            problems.append(f"{entity}: missing field(s) {sorted(missing_fields)}")
        clean_fields: dict[str, Any] = {}
        for field_name, spec in fields.items():
            if field_name not in raw:
                continue
            value = raw[field_name]
            where = f"{entity}.{field_name}"
            if spec.type == "int":
                if type(value) is not int:
                    problems.append(f"{where}: expected int, got {type(value).__name__}")
                else:
                    if spec.minimum is not None and value < spec.minimum:
                        problems.append(f"{where}: {value} is below minimum {spec.minimum}")
                    if spec.maximum is not None and value > spec.maximum:
                        problems.append(f"{where}: {value} is above maximum {spec.maximum}")
                    clean_fields[field_name] = value
            elif spec.type == "bool":
                if type(value) is not bool:
                    problems.append(f"{where}: expected bool, got {type(value).__name__}")
                else:
                    clean_fields[field_name] = value
            elif spec.type == "str":
                if not isinstance(value, str):
                    problems.append(f"{where}: expected str, got {type(value).__name__}")
                else:
                    clean_fields[field_name] = value
            elif spec.type == "enum":
                if not any(type(value) is type(option) and value == option for option in spec.values):
                    problems.append(f"{where}: {value!r} is not one of {list(spec.values)}")
                else:
                    clean_fields[field_name] = value
        clean[entity] = clean_fields
    if problems:
        raise StateError("; ".join(problems))
    return clean


def evaluate(formula: Formula, state: Mapping[str, Mapping[str, Any]]) -> bool:
    """Evaluate a guard against an already validated state."""
    if isinstance(formula, Const):
        return formula.value
    if isinstance(formula, Atom):
        entity, field_name = formula.field.split(".", 1)
        actual = state[entity][field_name]
        expected = formula.value
        if formula.op == "==":
            return type(actual) is type(expected) and actual == expected
        if formula.op == "!=":
            return not (type(actual) is type(expected) and actual == expected)
        if formula.op == ">":
            return actual > expected
        if formula.op == ">=":
            return actual >= expected
        if formula.op == "<":
            return actual < expected
        if formula.op == "<=":
            return actual <= expected
        if formula.op == "in":
            return any(type(actual) is type(v) and actual == v for v in expected)
        if formula.op == "not_in":
            return not any(type(actual) is type(v) and actual == v for v in expected)
        raise ValueError(f"unsupported operator {formula.op!r}")
    if isinstance(formula, Not):
        return not evaluate(formula.part, state)
    if isinstance(formula, And):
        return all(evaluate(part, state) for part in formula.parts)
    if isinstance(formula, Or):
        return any(evaluate(part, state) for part in formula.parts)
    raise TypeError(f"unsupported formula node {type(formula).__name__}")


@dataclass(frozen=True)
class Receipt:
    receipt_id: str
    program_fingerprint: str
    event: str
    state: Mapping[str, Mapping[str, Any]]
    fired_rules: tuple[str, ...]
    winners: Mapping[str, str]
    effects: Mapping[str, Any]
    actions: tuple[Mapping[str, Any], ...]
    dry_run: bool
    idempotency_key: str | None = None
    replayed: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "receipt_id": self.receipt_id,
            "program_fingerprint": self.program_fingerprint,
            "event": self.event,
            "state": {entity: dict(values) for entity, values in self.state.items()},
            "fired_rules": list(self.fired_rules),
            "winners": dict(self.winners),
            "effects": dict(self.effects),
            "actions": [dict(action) for action in self.actions],
            "dry_run": self.dry_run,
            "idempotency_key": self.idempotency_key,
            "replayed": self.replayed,
        }


def _action_to_dict(action: Action) -> dict[str, Any]:
    payload = action.to_dict()
    return payload


def plan_execution(
    program: Program,
    event: str,
    state: Mapping[str, Any],
    *,
    dry_run: bool = False,
    idempotency_key: str | None = None,
) -> Receipt:
    """Evaluate guards and plan a deterministic execution. No side effects."""
    if event not in program.schema.events:
        raise StateError(f"unknown event {event!r}; expected one of {list(program.schema.events)}")
    clean_state = validate_state(program.schema, state)

    firing: list[Rule] = [
        rule
        for rule in program.rules
        if rule.event == event and evaluate(rule.guard, clean_state)
    ]

    by_effect: dict[str, list[Rule]] = {}
    for rule in firing:
        by_effect.setdefault(rule.effect_key, []).append(rule)

    winners: dict[str, str] = {}
    effects: dict[str, Any] = {}
    actions: list[Mapping[str, Any]] = []
    for effect_key in sorted(by_effect):
        candidates = by_effect[effect_key]
        top_priority = max(rule.priority for rule in candidates)
        top = [rule for rule in candidates if rule.priority == top_priority]
        distinct_values: list[Any] = []
        for rule in top:
            value = rule.effect_value
            if not any(type(value) is type(v) and value == v for v in distinct_values):
                distinct_values.append(value)
        if len(distinct_values) > 1:
            raise AmbiguousExecutionError(effect_key, tuple(sorted(rule.id for rule in top)))
        winner = sorted(top, key=lambda rule: rule.id)[0]
        winners[effect_key] = winner.id
        effects[effect_key] = winner.effect_value
        if winner.action.kind in ("notify", "add_tag"):
            actions.append(_action_to_dict(winner.action))

    payload = {
        "program_fingerprint": semantic_fingerprint(program),
        "event": event,
        "state": clean_state,
        "fired_rules": [rule.id for rule in firing],
        "winners": winners,
        "effects": effects,
        "actions": [dict(a) for a in actions],
        "dry_run": dry_run,
        "idempotency_key": idempotency_key,
    }
    digest = sha256(canonical_json(payload).encode("utf-8")).hexdigest()
    receipt = Receipt(
        receipt_id=f"rcpt_{digest}",
        program_fingerprint=payload["program_fingerprint"],
        event=event,
        state=clean_state,
        fired_rules=tuple(rule.id for rule in firing),
        winners=winners,
        effects=effects,
        actions=tuple(actions),
        dry_run=dry_run,
        idempotency_key=idempotency_key,
    )
    return receipt


def run(
    program: Program,
    event: str,
    state: Mapping[str, Any],
    *,
    dry_run: bool = False,
    idempotency_key: str | None = None,
) -> Receipt:
    """Plan a single execution without checking global conflicts.

    For production use prefer Executor, which fails closed on programs that
    have not passed conflict verification.
    """
    return plan_execution(program, event, state, dry_run=dry_run, idempotency_key=idempotency_key)


Dispatcher = Callable[[Mapping[str, Any], Mapping[str, Any]], None]


class Executor:
    """Stateful executor: conflict gate, dry-run, audit log and idempotency."""

    def __init__(self, dispatcher: Dispatcher | None = None, *, check_conflicts: bool = True):
        self.dispatcher = dispatcher
        self.check_conflicts = check_conflicts
        self.audit_log: list[Receipt] = []
        self._idempotency: dict[str, Receipt] = {}

    def execute(
        self,
        program: Program,
        event: str,
        state: Mapping[str, Any],
        *,
        dry_run: bool = False,
        idempotency_key: str | None = None,
    ) -> Receipt:
        if self.check_conflicts:
            from .verifier import analyze

            report = analyze(program)
            if report.conflicts:
                raise AmbiguousProgramError(report.conflicts)

        if idempotency_key is not None and not dry_run and idempotency_key in self._idempotency:
            return replace(self._idempotency[idempotency_key], replayed=True)

        receipt = plan_execution(
            program, event, state, dry_run=dry_run, idempotency_key=idempotency_key
        )
        if not dry_run:
            context = {
                "event": event,
                "receipt_id": receipt.receipt_id,
                "state": receipt.state,
            }
            for action in receipt.actions:
                if self.dispatcher is not None:
                    self.dispatcher(action, context)
            self.audit_log.append(receipt)
            if idempotency_key is not None:
                self._idempotency[idempotency_key] = receipt
        return receipt
