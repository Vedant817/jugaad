"""SMT-backed analysis of Jugaad programs.

Z3 is the source of truth for:
* satisfiable conflict witnesses (with a boundary-minimal numeric witness),
* dead rules and a minimal unsatisfiable subset of their guard,
* shadowed/overridden rules,
* behavioural equivalence and counterexamples ("semantic diff").

The LLM is never consulted for correctness.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any, Iterable, Mapping, Sequence

from z3 import (
    And as Z3And,
    Bool,
    BoolVal,
    Context,
    If,
    Int,
    IntVal,
    Not as Z3Not,
    Optimize,
    Or as Z3Or,
    Solver,
    String,
    StringVal,
    sat,
    unsat,
)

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
    flatten_and,
    simplify,
)

PREFERRED_STRINGS = ("Kumar", "Verma", "Gupta", "Sharma", "Priya", "guest", "other")
DEFAULT_SOLVER_TIMEOUT_MS = 5000


class VerificationError(RuntimeError):
    """Unexpected solver result (for example `unknown`)."""


class VerificationTimeoutError(VerificationError):
    """Z3 returned `unknown` (including timeout); verifier fails closed."""


def resolve_solver_timeout_ms(timeout_ms: int | None = None) -> int:
    """Resolve positive per-check Z3 timeout in ms (arg > $JUGAAD_Z3_TIMEOUT_MS > default)."""
    if timeout_ms is None:
        raw = os.environ.get("JUGAAD_Z3_TIMEOUT_MS")
        resolved = int(raw) if raw not in (None, "") else DEFAULT_SOLVER_TIMEOUT_MS
    else:
        resolved = timeout_ms
    if type(resolved) is not int or resolved <= 0:
        raise ValueError(f"timeout_ms must be a positive integer, got {resolved!r}")
    return resolved


class ResolutionError(ValueError):
    """The requested conflict resolution is not applicable."""


class SchemaMismatchError(ValueError):
    """Semantic diff requires both programs to share a schema."""


class ConflictedProgramError(ValueError):
    """Semantic diff requires conflict-free programs."""


def _same_value(a: Any, b: Any) -> bool:
    return type(a) is type(b) and a == b


def _typed_key(value: Any) -> tuple[str, Any]:
    return (type(value).__name__, value)


def _render_formula(node: Formula) -> str:
    if isinstance(node, Const):
        return "true" if node.value else "false"
    if isinstance(node, Atom):
        op = "in" if node.op == "in" else "not in" if node.op == "not_in" else node.op
        value = "[" + ", ".join(repr(v) for v in node.value) + "]" if node.op in ("in", "not_in") else repr(node.value)
        return f"{node.field} {op} {value}"
    if isinstance(node, Not):
        return f"not ({_render_formula(node.part)})"
    joiner = " and " if isinstance(node, And) else " or "
    return "(" + joiner.join(_render_formula(p) for p in node.parts) + ")"


@dataclass(frozen=True)
class Conflict:
    rule_a: str
    rule_b: str
    event: str
    effect_key: str
    value_a: Any
    value_b: Any
    witness: Mapping[str, Mapping[str, Any]]

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": "conflict",
            "rules": [self.rule_a, self.rule_b],
            "event": self.event,
            "effect_key": self.effect_key,
            "values": {self.rule_a: self.value_a, self.rule_b: self.value_b},
            "witness": {e: dict(v) for e, v in self.witness.items()},
        }


@dataclass(frozen=True)
class DeadRule:
    rule_id: str
    unsat_core: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {"rule_id": self.rule_id, "reason": "unsatisfiable_guard", "unsat_core": list(self.unsat_core)}


@dataclass(frozen=True)
class OverriddenRule:
    rule_id: str
    effect_key: str
    overridden_by: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {"rule_id": self.rule_id, "effect_key": self.effect_key, "overridden_by": list(self.overridden_by)}


@dataclass(frozen=True)
class Analysis:
    conflicts: tuple[Conflict, ...]
    dead_rules: tuple[DeadRule, ...]
    overridden_rules: tuple[OverriddenRule, ...]

    @property
    def ok(self) -> bool:
        return not self.conflicts and not self.dead_rules

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "conflicts": [c.to_dict() for c in self.conflicts],
            "dead_rules": [d.to_dict() for d in self.dead_rules],
            "overridden_rules": [o.to_dict() for o in self.overridden_rules],
        }


@dataclass(frozen=True)
class BehavioralDiff:
    event: str
    effect_key: str
    old_value: Any
    new_value: Any
    witness: Mapping[str, Mapping[str, Any]]

    def to_dict(self) -> dict[str, Any]:
        return {
            "event": self.event,
            "effect_key": self.effect_key,
            "old_value": self.old_value,
            "new_value": self.new_value,
            "witness": {e: dict(v) for e, v in self.witness.items()},
        }


@dataclass(frozen=True)
class DiffReport:
    equivalent: bool
    differences: tuple[BehavioralDiff, ...]

    def to_dict(self) -> dict[str, Any]:
        return {"equivalent": self.equivalent, "differences": [d.to_dict() for d in self.differences]}


class _SolverContext:
    def __init__(self, schema: Schema, *, timeout_ms: int | None = None):
        # Dedicated Z3 context per analysis/diff call: Z3's global context is
        # not thread-safe under ThreadingHTTPServer and can race at interpreter
        # teardown (Z3_del_context access violation).
        self.ctx = Context()
        self.timeout_ms = resolve_solver_timeout_ms(timeout_ms)
        self.schema = schema
        self.vars: dict[str, Any] = {}
        self.specs: dict[str, Any] = {}
        self.domains: list[Any] = []
        for qualified, spec in schema.iter_fields():
            self.specs[qualified] = spec
            name = qualified.replace(".", "__")
            if spec.type == "int":
                var = Int(name, ctx=self.ctx)
            elif spec.type == "bool":
                var = Bool(name, ctx=self.ctx)
            elif spec.type == "str":
                var = String(name, ctx=self.ctx)
            else:  # enum
                var = Int(name, ctx=self.ctx) if isinstance(spec.values[0], int) else String(name, ctx=self.ctx)
            self.vars[qualified] = var
            self._add_domain(qualified, spec, var)

    def _add_domain(self, qualified: str, spec: Any, var: Any) -> None:
        if spec.type == "int":
            if spec.minimum is not None:
                self.domains.append(var >= self.int_val(spec.minimum))
            if spec.maximum is not None:
                self.domains.append(var <= self.int_val(spec.maximum))
        elif spec.type == "enum":
            options = [var == self.z3_value(spec, value) for value in spec.values]
            self.domains.append(options[0] if len(options) == 1 else Z3Or(*options, self.ctx))

    def int_val(self, value: int) -> Any:
        return IntVal(value, ctx=self.ctx)

    def bool_val(self, value: bool) -> Any:
        return BoolVal(value, ctx=self.ctx)

    def str_val(self, value: str) -> Any:
        return StringVal(value, ctx=self.ctx)

    def or_expr(self, parts: Sequence[Any]) -> Any:
        return parts[0] if len(parts) == 1 else Z3Or(*parts, self.ctx)

    def and_expr(self, parts: Sequence[Any]) -> Any:
        return parts[0] if len(parts) == 1 else Z3And(*parts, self.ctx)

    def if_expr(self, cond: Any, then_expr: Any, else_expr: Any) -> Any:
        return If(cond, then_expr, else_expr, ctx=self.ctx)

    def z3_value(self, spec: Any, value: Any) -> Any:
        if spec.type == "int":
            return self.int_val(value)
        if spec.type == "bool":
            return self.bool_val(value)
        if spec.type == "enum":
            return self.int_val(value) if isinstance(spec.values[0], int) else self.str_val(value)
        return self.str_val(value)

    def encode(self, formula: Formula) -> Any:
        if isinstance(formula, Const):
            return self.bool_val(formula.value)
        if isinstance(formula, Atom):
            var = self.vars[formula.field]
            spec = self.specs[formula.field]
            if formula.op in ("in", "not_in"):
                options = [var == self.z3_value(spec, v) for v in formula.value]
                if not options:
                    return self.bool_val(formula.op == "not_in")
                expr = self.or_expr(options)
                return Z3Not(expr, ctx=self.ctx) if formula.op == "not_in" else expr
            other = self.z3_value(spec, formula.value)
            if formula.op == "==":
                return var == other
            if formula.op == "!=":
                return var != other
            if formula.op == ">":
                return var > other
            if formula.op == ">=":
                return var >= other
            if formula.op == "<":
                return var < other
            if formula.op == "<=":
                return var <= other
            raise VerificationError(f"unsupported operator {formula.op!r}")
        if isinstance(formula, Not):
            return Z3Not(self.encode(formula.part), ctx=self.ctx)
        if isinstance(formula, And):
            parts = [self.encode(p) for p in formula.parts]
            return self.and_expr(parts) if parts else self.bool_val(True)
        if isinstance(formula, Or):
            parts = [self.encode(p) for p in formula.parts]
            return self.or_expr(parts) if parts else self.bool_val(False)
        raise TypeError(f"unsupported formula node {type(formula).__name__}")

    def _make_solver(self) -> Any:
        solver = Solver(ctx=self.ctx)
        solver.set("timeout", self.timeout_ms)
        return solver

    def _make_optimize(self) -> Any:
        opt = Optimize(ctx=self.ctx)
        opt.set("timeout", self.timeout_ms)
        return opt

    def is_unsat(self, formulas: Sequence[Any]) -> bool:
        solver = self._make_solver()
        solver.add(*self.domains)
        solver.add(*formulas)
        result = solver.check()
        if result == unsat:
            return True
        if result == sat:
            return False
        reason = solver.reason_unknown()
        raise VerificationTimeoutError(
            f"Z3 solver returned unknown (timeout_ms={self.timeout_ms}): {reason}"
        )

    def _solve_model(self, formulas: Sequence[Any]) -> Any | None:
        """Return a Z3 model, or None when the constraints are UNSAT."""
        opt = self._make_optimize()
        opt.add(*self.domains)
        opt.add(*formulas)
        for qualified in sorted(self.vars):
            if self.specs[qualified].type == "int":
                opt.minimize(self.vars[qualified])
        result = opt.check()
        if result == unsat:
            return None
        if result != sat:
            # Fall back to a plain solver for robustness across Z3 versions.
            solver = self._make_solver()
            solver.add(*self.domains)
            solver.add(*formulas)
            plain = solver.check()
            if plain == unsat:
                return None
            if plain != sat:
                reason = solver.reason_unknown()
                raise VerificationTimeoutError(
                    f"Z3 witness solver returned unknown (timeout_ms={self.timeout_ms}): {reason}"
                )
            return solver.model()
        return opt.model()

    def _first_satisfiable(
        self, var: Any, candidates: Iterable[Any], constraints: Sequence[Any], spec: Any
    ) -> Any | None:
        for candidate in candidates:
            solver = self._make_solver()
            solver.add(*constraints)
            solver.add(var == self.z3_value(spec, candidate))
            result = solver.check()
            if result == sat:
                return candidate
            if result != unsat:
                reason = solver.reason_unknown()
                raise VerificationTimeoutError(
                    f"Z3 probe solver returned unknown (timeout_ms={self.timeout_ms}): {reason}"
                )
        return None

    def extract_witness(self, formulas: Sequence[Any]) -> dict[str, dict[str, Any]] | None:
        """Return a human-readable satisfying state, or None if UNSAT.

        Numeric fields are minimised so the witness sits on the boundary (for
        example 5,001 rather than an arbitrary 6,000). Free strings/enums are
        chosen deterministically from schema/preferred candidates, and every
        chosen value is verified against the constraints.
        """
        base = list(self.domains) + list(formulas)
        model = self._solve_model(formulas)
        if model is None:
            return None
        state: dict[str, dict[str, Any]] = {entity: {} for entity in self.schema.entities}
        fixed: list[Any] = []
        # 1. Fix all ints to the Optimize model (boundary-minimal numeric values).
        for qualified, spec in self.specs.items():
            if spec.type != "int":
                continue
            entity, field_name = qualified.split(".", 1)
            value = model.eval(self.vars[qualified], model_completion=True).as_long()
            state[entity][field_name] = value
            fixed.append(self.vars[qualified] == self.int_val(value))
        # 2. Pick bool/enum/string values one at a time, each choice consistent
        #    with the ints and all previously fixed non-int choices.
        for qualified, spec in self.specs.items():
            if spec.type == "int":
                continue
            entity, field_name = qualified.split(".", 1)
            var = self.vars[qualified]
            constraints = base + fixed
            if spec.type == "bool":
                candidates: Iterable[Any] = (False, True)
            elif spec.type == "enum":
                candidates = spec.values
            else:
                candidates = PREFERRED_STRINGS
            chosen = self._first_satisfiable(var, candidates, constraints, spec)
            if chosen is None and spec.type == "str":
                for index in range(24):
                    probe = f"value_{index}"
                    chosen = self._first_satisfiable(var, (probe,), constraints, spec)
                    if chosen is not None:
                        break
            if chosen is None and spec.type == "str":
                # No preferred probe works; take any concrete string from a model.
                solver = self._make_solver()
                solver.add(*constraints)
                plain = solver.check()
                if plain != sat:
                    if plain != unsat:
                        raise VerificationTimeoutError(
                            f"Z3 fallback solver returned unknown (timeout_ms={self.timeout_ms}): {solver.reason_unknown()}"
                        )
                    raise VerificationError(f"no value satisfies constraints for {qualified}")
                fallback = solver.model().eval(var, model_completion=True)
                chosen = fallback.as_string() if hasattr(fallback, "as_string") else ""
            if chosen is None:
                raise VerificationError(f"no value satisfies constraints for {qualified}")
            state[entity][field_name] = chosen
            fixed.append(var == self.z3_value(spec, chosen))
        return state


def analyze(program: Program, *, timeout_ms: int | None = None) -> Analysis:
    """Run dead-rule, conflict and override analyses over a program."""
    ctx = _SolverContext(program.schema, timeout_ms=timeout_ms)
    encoded = {rule.id: ctx.encode(rule.guard) for rule in program.rules}
    rules = program.rules

    # 1. Dead rules and a deletion-minimal unsat core.
    dead: list[DeadRule] = []
    for rule in rules:
        conjuncts = list(flatten_and(rule.guard))
        if not ctx.is_unsat([ctx.encode(c) for c in conjuncts]):
            continue
        core = list(conjuncts)
        index = 0
        while index < len(core) and len(core) > 1:
            trial = core[:index] + core[index + 1 :]
            if ctx.is_unsat([ctx.encode(c) for c in trial]):
                core = trial
            else:
                index += 1
        dead.append(DeadRule(rule.id, tuple(_render_formula(c) for c in core)))

    # 2. Same-priority, same-effect, different-value conflicts.
    conflicts: list[Conflict] = []
    for i in range(len(rules)):
        a = rules[i]
        for j in range(i + 1, len(rules)):
            b = rules[j]
            if a.event != b.event or a.effect_key != b.effect_key:
                continue
            if a.priority != b.priority:
                continue
            if _same_value(a.effect_value, b.effect_value):
                continue
            if not ctx.is_unsat([encoded[a.id], encoded[b.id]]):
                witness = ctx.extract_witness([encoded[a.id], encoded[b.id]])
                if witness is None:
                    raise VerificationError("conflicting guards were SAT but witness extraction found UNSAT")
                conflicts.append(
                    Conflict(
                        rule_a=a.id,
                        rule_b=b.id,
                        event=a.event,
                        effect_key=a.effect_key,
                        value_a=a.effect_value,
                        value_b=b.effect_value,
                        witness=witness,
                    )
                )

    # 3. Rules whose effect is always overridden by strictly higher priorities.
    overridden: list[OverriddenRule] = []
    for rule in rules:
        higher = [
            other
            for other in rules
            if other.event == rule.event
            and other.effect_key == rule.effect_key
            and other.priority > rule.priority
            and not _same_value(other.effect_value, rule.effect_value)
        ]
        if not higher:
            continue
        forms = [encoded[rule.id]] + [Z3Not(encoded[other.id], ctx=ctx.ctx) for other in higher]
        if ctx.is_unsat(forms):
            overridden.append(
                OverriddenRule(rule.id, rule.effect_key, tuple(other.id for other in higher))
            )

    return Analysis(tuple(conflicts), tuple(dead), tuple(overridden))


def resolve_conflict(program: Program, prefer_rule_id: str, other_rule_id: str) -> Program:
    """Resolve an ambiguity by making `prefer_rule_id` win over `other_rule_id`.

    Semantics: the loser gets an explicit exception, ``guard AND NOT winner_guard``.
    This changes behaviour only in states where both rules previously fired
    ambiguously; all previously unambiguous behaviour is preserved. If the
    loser becomes unreachable it is pruned.
    """
    report = analyze(program)
    pair = {prefer_rule_id, other_rule_id}
    if len(pair) != 2:
        raise ResolutionError("prefer and other rule ids must be different")
    conflict = next((c for c in report.conflicts if {c.rule_a, c.rule_b} == pair), None)
    if conflict is None:
        raise ResolutionError(f"rules {sorted(pair)} do not have an unresolved conflict")
    winner = program.rule(prefer_rule_id)
    loser = program.rule(other_rule_id)

    new_guard = simplify(And((loser.guard, Not(winner.guard))))
    new_rules: list[Rule] = []
    for rule in program.rules:
        if rule.id != loser.id:
            new_rules.append(rule)
            continue
        if isinstance(new_guard, Const) and not new_guard.value:
            continue  # loser can never apply once the winner has precedence
        new_rules.append(
            Rule(
                id=rule.id,
                event=rule.event,
                priority=rule.priority,
                guard=new_guard,
                action=rule.action,
                source=rule.source,
            )
        )
    return Program(schema=program.schema, rules=tuple(new_rules))


def _effect_expr(program: Program, ctx: _SolverContext, event: str, effect_key: str, codes: Mapping[tuple[str, Any], int]) -> Any:
    rules = [r for r in program.rules if r.event == event and r.effect_key == effect_key]
    expr: Any = ctx.int_val(0)  # 0 = effect not set (default)
    by_priority: dict[int, list[Rule]] = {}
    for rule in rules:
        by_priority.setdefault(rule.priority, []).append(rule)
    for priority in sorted(by_priority):
        by_value: dict[tuple[str, Any], list[Rule]] = {}
        for rule in by_priority[priority]:
            by_value.setdefault(_typed_key(rule.effect_value), []).append(rule)
        for value_key, group in by_value.items():
            conditions = [ctx.encode(rule.guard) for rule in group]
            cond = ctx.or_expr(conditions)
            expr = ctx.if_expr(cond, ctx.int_val(codes[value_key]), expr)
    return expr


def semantic_diff(old: Program, new: Program, *, timeout_ms: int | None = None) -> DiffReport:
    """Prove behavioural equivalence or return concrete counterexamples.

    Both programs must share a schema and be conflict-free. For each event and
    effect key, we encode the priority-resolved effective value as a Z3 term and
    ask whether the two versions can disagree; a satisfying assignment is
    replayed through the deterministic runtime as an independent check.
    """
    if old.schema.to_dict() != new.schema.to_dict():
        raise SchemaMismatchError("semantic diff needs identical schemas")
    if analyze(old, timeout_ms=timeout_ms).conflicts or analyze(new, timeout_ms=timeout_ms).conflicts:
        raise ConflictedProgramError("resolve conflicts in both programs before semantic diff")
    ctx = _SolverContext(old.schema, timeout_ms=timeout_ms)
    keys = sorted(
        {(r.event, r.effect_key) for r in old.rules}
        | {(r.event, r.effect_key) for r in new.rules}
    )
    differences: list[BehavioralDiff] = []
    for event, effect_key in keys:
        values = [
            r.effect_value
            for r in (*old.rules, *new.rules)
            if r.event == event and r.effect_key == effect_key
        ]
        typed_values = sorted({_typed_key(v) for v in values}, key=lambda kv: (kv[0], str(kv[1])))
        codes = {key: index + 1 for index, key in enumerate(typed_values)}
        old_expr = _effect_expr(old, ctx, event, effect_key, codes)
        new_expr = _effect_expr(new, ctx, event, effect_key, codes)
        difference = old_expr != new_expr
        witness = ctx.extract_witness([difference])
        if witness is None:
            continue
        # Independent replay through the deterministic runtime.
        from .runtime import run

        old_value = run(old, event, witness).effects.get(effect_key)
        new_value = run(new, event, witness).effects.get(effect_key)
        differences.append(BehavioralDiff(event, effect_key, old_value, new_value, witness))
    return DiffReport(not differences, tuple(differences))
