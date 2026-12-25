"""SMT-backed analysis of Jugaad programs.

Z3 is the source of truth for:
* satisfiable conflict witnesses (with a boundary-minimal numeric witness),
* dead rules and a minimal unsatisfiable subset of their guard,
* shadowed/overridden rules,
* behavioural equivalence and counterexamples ("semantic diff").

The LLM is never consulted for correctness.
"""
from __future__ import annotations

from collections import OrderedDict
import os
import threading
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
MAX_FAST_BRANCHES = 64
MAX_FAST_CELLS = 256
_ANALYSIS_CACHE_MAX = 256
_ANALYSIS_CACHE: "OrderedDict[tuple[str, str], Analysis]" = OrderedDict()
_ANALYSIS_CACHE_LOCK = threading.Lock()
# Serializes Z3 native C++ calls/teardown on Windows (z3-solver 5.5.0 can hang
# inside Py_FinalizeEx / Z3_del_context after concurrent Context() churn).
# The pure-Python monadic fast path never acquires this lock.
_Z3_LOCK = threading.RLock()


def clear_analysis_cache() -> None:
    """Clear the bounded in-process memoization cache for analyze()."""
    with _ANALYSIS_CACHE_LOCK:
        _ANALYSIS_CACHE.clear()


def _analysis_cache_key(program: Program) -> tuple[str, str]:
    from .ir import canonical_json

    rules_key = [
        [r.id, r.event, r.priority, r.guard.to_dict(), r.effect_key, r.effect_value]
        for r in program.rules
    ]
    return (canonical_json(program.schema.to_dict()), canonical_json(rules_key))


def _validate_backend(backend: str) -> None:
    if backend not in ("auto", "z3"):
        raise ValueError(f"backend must be 'auto' or 'z3', got {backend!r}")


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
        # Dedicated Z3 context per analysis/diff call, used and released under
        # _Z3_LOCK so native teardown never races at interpreter exit.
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

    def close(self) -> None:
        self.vars.clear()
        self.specs.clear()
        self.domains.clear()
        self.ctx = None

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


# ---------------------------------------------------------------------------
# Monadic 1D-domain fast-path solver (exact; falls back to Z3 on explosion)
# ---------------------------------------------------------------------------
# Every Atom in JUGAAD IR is unary (field op constant), so each conjunction
# branch factors into independent per-field domains with zero cross-field
# coupling. Results match Z3 exactly (verified against Z3 oracle in
# scripts/prove_invariants.py).

_OP_NEGATE = {
    "==": "!=",
    "!=": "==",
    ">": "<=",
    ">=": "<",
    "<": ">=",
    "<=": ">",
    "in": "not_in",
    "not_in": "in",
}


@dataclass(frozen=True)
class _IntDom:
    lo: int | None
    hi: int | None
    neq: frozenset[int] = frozenset()

    def tighten(self) -> "_IntDom | None":
        lo, hi, neq = self.lo, self.hi, self.neq
        if neq:
            while lo is not None and lo in neq:
                lo += 1
            while hi is not None and hi in neq:
                hi -= 1
            if lo is not None and hi is not None and lo > hi:
                return None
            neq = frozenset(
                v for v in neq
                if (lo is None or v > lo) and (hi is None or v < hi)
            )
        if lo is not None and hi is not None and lo > hi:
            return None
        return _IntDom(lo, hi, neq)

    def intersect(self, other: "_IntDom") -> "_IntDom | None":
        lo = self.lo if other.lo is None else (other.lo if self.lo is None else max(self.lo, other.lo))
        hi = self.hi if other.hi is None else (other.hi if self.hi is None else min(self.hi, other.hi))
        return _IntDom(lo, hi, self.neq | other.neq).tighten()

    def apply(self, op: str, value: int) -> "_IntDom | None":
        lo, hi, neq = self.lo, self.hi, self.neq
        if op == "==":
            return self.intersect(_IntDom(value, value))
        if op == "!=":
            if (lo is not None and value < lo) or (hi is not None and value > hi):
                return self
            return _IntDom(lo, hi, neq | {value}).tighten()
        if op == ">":
            return self.intersect(_IntDom(value + 1, None))
        if op == ">=":
            return self.intersect(_IntDom(value, None))
        if op == "<":
            return self.intersect(_IntDom(None, value - 1))
        if op == "<=":
            return self.intersect(_IntDom(None, value))
        raise VerificationError(f"unsupported operator {op!r}")

    def pick(self) -> int:
        if self.lo is not None:
            return self.lo
        candidate = 0 if (self.hi is None or 0 <= self.hi) else self.hi
        while candidate in self.neq:
            candidate -= 1
        return candidate


@dataclass(frozen=True)
class _BoolDom:
    mask: int = 3  # bit 0 = False, bit 1 = True

    def intersect(self, other: "_BoolDom") -> "_BoolDom | None":
        m = self.mask & other.mask
        return _BoolDom(m) if m else None

    def pick(self) -> bool:
        return False if (self.mask & 1) else True


@dataclass(frozen=True)
class _EnumDom:
    allowed: frozenset[Any]

    def intersect(self, other: "_EnumDom") -> "_EnumDom | None":
        a = self.allowed & other.allowed
        return _EnumDom(a) if a else None

    def pick(self, spec: Any) -> Any:
        for val in spec.values:
            if val in self.allowed:
                return val
        raise VerificationError("empty enum domain")


@dataclass(frozen=True)
class _StrDom:
    eq: str | None = None
    banned: frozenset[str] = frozenset()

    def intersect(self, other: "_StrDom") -> "_StrDom | None":
        if self.eq is not None and other.eq is not None:
            if self.eq != other.eq:
                return None
            eq = self.eq
        else:
            eq = self.eq if self.eq is not None else other.eq
        banned = self.banned | other.banned
        if eq is not None:
            return None if eq in banned else _StrDom(eq, frozenset())
        return _StrDom(None, banned)

    def pick(self) -> str:
        if self.eq is not None:
            return self.eq
        for cand in PREFERRED_STRINGS:
            if cand not in self.banned:
                return cand
        index = 0
        while True:
            cand = f"value_{index}"
            if cand not in self.banned:
                return cand
            index += 1


_Branch = tuple[tuple[str, Any], ...]  # sorted (qualified_field, _Dom) pairs
_EMPTY_BRANCH: _Branch = ()


def _spec_domain(spec: Any) -> Any:
    if spec.type == "int":
        return _IntDom(spec.minimum, spec.maximum)
    if spec.type == "bool":
        return _BoolDom(3)
    if spec.type == "enum":
        return _EnumDom(frozenset(spec.values))
    return _StrDom()


def _intersect_branch(a: _Branch, b: _Branch) -> _Branch | None:
    if not a:
        return b
    if not b:
        return a
    out: dict[str, Any] = dict(a)
    for field, dom in b:
        prev = out.get(field)
        if prev is None:
            out[field] = dom
        else:
            merged = prev.intersect(dom)
            if merged is None:
                return None
            out[field] = merged
    return tuple(sorted(out.items()))


def _intersect_sets(
    left: tuple[_Branch, ...],
    right: tuple[_Branch, ...],
    limit: int = MAX_FAST_BRANCHES,
) -> tuple[_Branch, ...] | None:
    if not left or not right:
        return ()
    seen: dict[_Branch, None] = {}
    for a in left:
        for b in right:
            merged = _intersect_branch(a, b)
            if merged is not None:
                seen[merged] = None
                if len(seen) > limit:
                    return None
    return tuple(seen)


def _union_sets(
    groups: Sequence[tuple[_Branch, ...]],
    limit: int = MAX_FAST_BRANCHES,
) -> tuple[_Branch, ...] | None:
    seen: dict[_Branch, None] = {}
    for group in groups:
        for branch in group:
            if branch == _EMPTY_BRANCH:
                return (_EMPTY_BRANCH,)
            seen[branch] = None
            if len(seen) > limit:
                return None
    return tuple(seen)


def _singleton(field: str, dom: Any) -> tuple[_Branch, ...]:
    return (((field, dom),),) if dom is not None else ()


def _atom_to_branches(
    field: str,
    op: str,
    value: Any,
    specs: Mapping[str, Any],
    base_domains: Mapping[str, Any],
    limit: int,
) -> tuple[_Branch, ...] | None:
    spec = specs[field]
    base = base_domains[field]
    if op in ("in", "not_in"):
        if not value:
            return (_EMPTY_BRANCH,) if op == "not_in" else ()
        if spec.type == "enum":
            vals = frozenset(value)
            dom = base.intersect(_EnumDom(vals if op == "in" else (base.allowed - vals)))
            return _singleton(field, dom)
        if spec.type == "bool":
            mask = (1 if False in value else 0) | (2 if True in value else 0)
            if op == "not_in":
                mask = 3 & ~mask
            dom = base.intersect(_BoolDom(mask))
            return _singleton(field, dom)
        if op == "not_in":
            cur = base
            for item in value:
                cur = cur.apply("!=", item) if spec.type == "int" else cur.intersect(_StrDom(None, frozenset({item})))
                if cur is None:
                    return ()
            return _singleton(field, cur)
        # `in` for int / str -> union of equality branches (bounded)
        seen: dict[_Branch, None] = {}
        for item in value:
            dom = base.apply("==", item) if spec.type == "int" else base.intersect(_StrDom(item))
            if dom is not None:
                seen[((field, dom),)] = None
                if len(seen) > limit:
                    return None
        return tuple(seen)

    if spec.type == "int":
        dom = base.apply(op, value)
    elif spec.type == "bool":
        mask = (2 if value else 1) if op == "==" else (1 if value else 2)
        dom = base.intersect(_BoolDom(mask))
    elif spec.type == "enum":
        if op == "==":
            dom = base.intersect(_EnumDom(frozenset({value})))
        else:
            dom = base.intersect(_EnumDom(base.allowed - {value}))
    else:
        dom = base.intersect(_StrDom(value) if op == "==" else _StrDom(None, frozenset({value})))
    return _singleton(field, dom)


def _formula_to_branches(
    formula: Formula,
    specs: Mapping[str, Any],
    base_domains: Mapping[str, Any],
    *,
    negated: bool = False,
    limit: int = MAX_FAST_BRANCHES,
) -> tuple[_Branch, ...] | None:
    if isinstance(formula, Const):
        truth = (not formula.value) if negated else formula.value
        return (_EMPTY_BRANCH,) if truth else ()
    if isinstance(formula, Not):
        return _formula_to_branches(formula.part, specs, base_domains, negated=not negated, limit=limit)
    if isinstance(formula, Atom):
        op = _OP_NEGATE[formula.op] if negated else formula.op
        return _atom_to_branches(formula.field, op, formula.value, specs, base_domains, limit)
    if isinstance(formula, And):
        if negated:
            # De Morgan: NOT (AND parts) == OR (NOT parts)
            groups: list[tuple[_Branch, ...]] = []
            for part in formula.parts:
                sub = _formula_to_branches(part, specs, base_domains, negated=True, limit=limit)
                if sub is None:
                    return None
                groups.append(sub)
            return _union_sets(groups, limit=limit)
        acc: tuple[_Branch, ...] = (_EMPTY_BRANCH,)
        for part in formula.parts:
            sub = _formula_to_branches(part, specs, base_domains, negated=False, limit=limit)
            if sub is None:
                return None
            acc = _intersect_sets(acc, sub, limit=limit)  # type: ignore[assignment]
            if acc is None:
                return None
            if not acc:
                return ()
        return acc
    if isinstance(formula, Or):
        if negated:
            # De Morgan: NOT (OR parts) == AND (NOT parts)
            acc = (_EMPTY_BRANCH,)
            for part in formula.parts:
                sub = _formula_to_branches(part, specs, base_domains, negated=True, limit=limit)
                if sub is None:
                    return None
                acc = _intersect_sets(acc, sub, limit=limit)  # type: ignore[assignment]
                if acc is None:
                    return None
                if not acc:
                    return ()
            return acc
        groups = []
        for part in formula.parts:
            sub = _formula_to_branches(part, specs, base_domains, negated=False, limit=limit)
            if sub is None:
                return None
            groups.append(sub)
        return _union_sets(groups, limit=limit)
    raise TypeError(f"unsupported formula node {type(formula).__name__}")


def _str_rank(value: str) -> tuple[int, int | str]:
    try:
        return (0, PREFERRED_STRINGS.index(value))
    except ValueError:
        pass
    if value.startswith("value_") and value[6:].isdigit():
        return (1, int(value[6:]))
    return (2, value)


def _branch_witness(
    branch: _Branch,
    schema: Schema,
    specs: Mapping[str, Any],
    base_domains: Mapping[str, Any],
    int_order: Sequence[str],
) -> tuple[tuple[Any, ...], dict[str, dict[str, Any]]]:
    dom_map = dict(branch)
    state: dict[str, dict[str, Any]] = {entity: {} for entity in schema.entities}
    int_values: dict[str, int] = {}
    non_int_ranks: list[Any] = []
    for qualified, spec in specs.items():
        dom = dom_map.get(qualified, base_domains[qualified])
        entity, field_name = qualified.split(".", 1)
        if spec.type == "int":
            val = dom.pick()
            int_values[qualified] = val
            state[entity][field_name] = val
        elif spec.type == "bool":
            val = dom.pick()
            state[entity][field_name] = val
            non_int_ranks.append(1 if val else 0)
        elif spec.type == "enum":
            val = dom.pick(spec)
            state[entity][field_name] = val
            non_int_ranks.append(spec.values.index(val))
        else:
            val = dom.pick()
            state[entity][field_name] = val
            non_int_ranks.append(_str_rank(val))
    key = tuple(int_values[q] for q in int_order) + tuple(non_int_ranks)
    return key, state


def _best_witness(
    branches: Sequence[_Branch],
    schema: Schema,
    specs: Mapping[str, Any],
    base_domains: Mapping[str, Any],
    int_order: Sequence[str],
) -> dict[str, dict[str, Any]] | None:
    if not branches:
        return None
    best_key: tuple[Any, ...] | None = None
    best_state: dict[str, dict[str, Any]] | None = None
    for branch in branches:
        key, state = _branch_witness(branch, schema, specs, base_domains, int_order)
        if best_key is None or key < best_key:
            best_key = key
            best_state = state
    return best_state


def _schema_tables(schema: Schema) -> tuple[dict[str, Any], dict[str, Any], tuple[str, ...]]:
    specs = dict(schema.iter_fields())
    base_domains = {q: _spec_domain(s) for q, s in specs.items()}
    int_order = tuple(sorted(q for q, s in specs.items() if s.type == "int"))
    return specs, base_domains, int_order


def _fast_unsat_conjuncts(conjuncts: Sequence[tuple[_Branch, ...] | None]) -> bool | None:
    acc: tuple[_Branch, ...] = (_EMPTY_BRANCH,)
    for sub in conjuncts:
        if sub is None:
            return None
        nxt = _intersect_sets(acc, sub)
        if nxt is None:
            return None
        if not nxt:
            return True
        acc = nxt
    return False


def _analyze_core(program: Program, *, timeout_ms: int | None, backend: str) -> Analysis:
    rules = program.rules
    specs, base_domains, int_order = _schema_tables(program.schema)
    use_fast = backend == "auto"
    pos_branches: dict[str, tuple[_Branch, ...] | None] = {}
    neg_branches: dict[str, tuple[_Branch, ...] | None] = {}
    if use_fast:
        for rule in rules:
            pos_branches[rule.id] = _formula_to_branches(rule.guard, specs, base_domains, negated=False)
            neg_branches[rule.id] = _formula_to_branches(rule.guard, specs, base_domains, negated=True)

    z3_ctx: _SolverContext | None = None
    z3_encoded: dict[str, Any] = {}
    z3_locked = False

    def get_z3() -> _SolverContext:
        nonlocal z3_ctx, z3_locked
        if not z3_locked:
            _Z3_LOCK.acquire()
            z3_locked = True
        if z3_ctx is None:
            z3_ctx = _SolverContext(program.schema, timeout_ms=timeout_ms)
            for r in rules:
                z3_encoded[r.id] = z3_ctx.encode(r.guard)
        return z3_ctx

    # 1. Dead rules and a deletion-minimal unsat core.
    try:
        dead: list[DeadRule] = []
        for rule in rules:
            conjuncts = list(flatten_and(rule.guard))
            fast_c: list[tuple[_Branch, ...] | None] | None = None
            unsat_flag: bool | None = None
            if use_fast:
                fast_c = [
                    _formula_to_branches(c, specs, base_domains, negated=False)
                    for c in conjuncts
                ]
                unsat_flag = _fast_unsat_conjuncts(fast_c)
            if unsat_flag is None:
                ctx = get_z3()
                z3_c = [ctx.encode(c) for c in conjuncts]
                if not ctx.is_unsat(z3_c):
                    continue
                core_idx = list(range(len(conjuncts)))
                idx = 0
                while idx < len(core_idx) and len(core_idx) > 1:
                    trial = core_idx[:idx] + core_idx[idx + 1 :]
                    if ctx.is_unsat([z3_c[k] for k in trial]):
                        core_idx = trial
                    else:
                        idx += 1
                dead.append(DeadRule(rule.id, tuple(_render_formula(conjuncts[k]) for k in core_idx)))
                continue
            if not unsat_flag:
                continue
            assert fast_c is not None
            core_idx = list(range(len(conjuncts)))
            idx = 0
            while idx < len(core_idx) and len(core_idx) > 1:
                trial = core_idx[:idx] + core_idx[idx + 1 :]
                sub_unsat = _fast_unsat_conjuncts([fast_c[k] for k in trial])
                if sub_unsat is None:
                    ctx = get_z3()
                    sub_unsat = ctx.is_unsat([ctx.encode(conjuncts[k]) for k in trial])
                if sub_unsat:
                    core_idx = trial
                else:
                    idx += 1
            dead.append(DeadRule(rule.id, tuple(_render_formula(conjuncts[k]) for k in core_idx)))

        # 2. Same-priority, same-effect, different-value conflicts (grouped to avoid O(n^2) scans).
        by_pri_group: dict[tuple[str, str, int], list[tuple[int, Rule]]] = {}
        by_eff_group: dict[tuple[str, str], list[Rule]] = {}
        for pos, rule in enumerate(rules):
            by_pri_group.setdefault((rule.event, rule.effect_key, rule.priority), []).append((pos, rule))
            by_eff_group.setdefault((rule.event, rule.effect_key), []).append(rule)

        conflict_entries: list[tuple[int, int, Conflict]] = []
        for bucket in by_pri_group.values():
            if len(bucket) < 2:
                continue
            for bi in range(len(bucket)):
                pos_a, a = bucket[bi]
                for bj in range(bi + 1, len(bucket)):
                    pos_b, b = bucket[bj]
                    if _same_value(a.effect_value, b.effect_value):
                        continue
                    witness: dict[str, dict[str, Any]] | None = None
                    resolved = False
                    if use_fast:
                        ba = pos_branches[a.id]
                        bb = pos_branches[b.id]
                        if ba is not None and bb is not None:
                            overlap = _intersect_sets(ba, bb)
                            if overlap is not None:
                                resolved = True
                                if overlap:
                                    witness = _best_witness(overlap, program.schema, specs, base_domains, int_order)
                    if not resolved:
                        ctx = get_z3()
                        if not ctx.is_unsat([z3_encoded[a.id], z3_encoded[b.id]]):
                            witness = ctx.extract_witness([z3_encoded[a.id], z3_encoded[b.id]])
                            if witness is None:
                                raise VerificationError("conflicting guards were SAT but witness extraction found UNSAT")
                    if witness is not None:
                        conflict_entries.append((
                            pos_a,
                            pos_b,
                            Conflict(
                                rule_a=a.id,
                                rule_b=b.id,
                                event=a.event,
                                effect_key=a.effect_key,
                                value_a=a.effect_value,
                                value_b=b.effect_value,
                                witness=witness,
                            ),
                        ))
        conflict_entries.sort(key=lambda item: (item[0], item[1]))
        conflicts = [entry[2] for entry in conflict_entries]

        # 3. Rules whose effect is always overridden by strictly higher priorities.
        overridden: list[OverriddenRule] = []
        for rule in rules:
            higher = [
                other
                for other in by_eff_group[(rule.event, rule.effect_key)]
                if other.priority > rule.priority
                and not _same_value(other.effect_value, rule.effect_value)
            ]
            if not higher:
                continue
            is_overridden: bool | None = None
            if use_fast:
                is_overridden = _fast_unsat_conjuncts(
                    [pos_branches[rule.id], *(neg_branches[other.id] for other in higher)]
                )
            if is_overridden is None:
                ctx = get_z3()
                forms = [z3_encoded[rule.id]] + [Z3Not(z3_encoded[other.id], ctx=ctx.ctx) for other in higher]
                is_overridden = ctx.is_unsat(forms)
            if is_overridden:
                overridden.append(
                    OverriddenRule(rule.id, rule.effect_key, tuple(other.id for other in higher))
                )

        return Analysis(tuple(conflicts), tuple(dead), tuple(overridden))
    finally:
        if z3_ctx is not None:
            z3_encoded.clear()
            z3_ctx.close()
        if z3_locked:
            _Z3_LOCK.release()


def analyze(
    program: Program,
    *,
    timeout_ms: int | None = None,
    backend: str = "auto",
) -> Analysis:
    """Run dead-rule, conflict and override analyses over a program.

    ``backend="auto"`` uses the exact monadic 1D-domain solver with automatic
    fallback to isolated Z3 when disjunction expansion exceeds budget, plus a
    bounded thread-safe cache when ``timeout_ms`` is None. Pass ``backend="z3"``
    to invoke Z3 directly.
    """
    _validate_backend(backend)
    if timeout_ms is not None:
        resolve_solver_timeout_ms(timeout_ms)
    use_cache = backend == "auto" and timeout_ms is None
    cache_key: tuple[str, str] | None = None
    if use_cache:
        cache_key = _analysis_cache_key(program)
        with _ANALYSIS_CACHE_LOCK:
            hit = _ANALYSIS_CACHE.get(cache_key)
            if hit is not None:
                _ANALYSIS_CACHE.move_to_end(cache_key)
                return hit
    result = _analyze_core(program, timeout_ms=timeout_ms, backend=backend)
    if use_cache and cache_key is not None:
        with _ANALYSIS_CACHE_LOCK:
            _ANALYSIS_CACHE[cache_key] = result
            _ANALYSIS_CACHE.move_to_end(cache_key)
            while len(_ANALYSIS_CACHE) > _ANALYSIS_CACHE_MAX:
                _ANALYSIS_CACHE.popitem(last=False)
    return result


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
        rewritten = Rule(
            id=rule.id,
            event=rule.event,
            priority=rule.priority,
            guard=new_guard,
            action=rule.action,
            source=rule.source,
        )
        if analyze(Program(schema=program.schema, rules=(rewritten,))).dead_rules:
            continue  # loser is semantically unreachable (e.g. balance>5000 and not balance>3000)
        new_rules.append(rewritten)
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


def _fast_effect_partition(
    rules: Sequence[Rule],
    codes: Mapping[tuple[str, Any], int],
    specs: Mapping[str, Any],
    base_domains: Mapping[str, Any],
) -> list[tuple[tuple[_Branch, ...], int]] | None:
    """Partition state space into disjoint (branches, value_code) regions."""
    by_priority: dict[int, dict[tuple[str, Any], list[Rule]]] = {}
    for rule in rules:
        by_priority.setdefault(rule.priority, {}).setdefault(_typed_key(rule.effect_value), []).append(rule)
    remaining: tuple[_Branch, ...] = (_EMPTY_BRANCH,)
    regions: list[tuple[tuple[_Branch, ...], int]] = []
    for priority in sorted(by_priority, reverse=True):
        if not remaining:
            break
        claims: list[tuple[int, tuple[_Branch, ...], tuple[_Branch, ...]]] = []
        for value_key, group in by_priority[priority].items():
            pos_groups: list[tuple[_Branch, ...]] = []
            neg_acc: tuple[_Branch, ...] = (_EMPTY_BRANCH,)
            for r in group:
                pb = _formula_to_branches(r.guard, specs, base_domains, negated=False)
                nb = _formula_to_branches(r.guard, specs, base_domains, negated=True)
                if pb is None or nb is None:
                    return None
                pos_groups.append(pb)
                nxt_neg = _intersect_sets(neg_acc, nb)
                if nxt_neg is None:
                    return None
                neg_acc = nxt_neg
            pos = _union_sets(pos_groups)
            if pos is None:
                return None
            claims.append((codes[value_key], pos, neg_acc))
        next_remaining = remaining
        for code, pos, neg in claims:
            region = _intersect_sets(remaining, pos)
            if region is None:
                return None
            if region:
                regions.append((region, code))
            nxt_rem = _intersect_sets(next_remaining, neg)
            if nxt_rem is None:
                return None
            next_remaining = nxt_rem
        if len(regions) > MAX_FAST_CELLS:
            return None
        remaining = next_remaining
    if remaining:
        regions.append((remaining, 0))
    return regions


def _fast_diff_witness(
    old_rules: Sequence[Rule],
    new_rules: Sequence[Rule],
    codes: Mapping[tuple[str, Any], int],
    schema: Schema,
    specs: Mapping[str, Any],
    base_domains: Mapping[str, Any],
    int_order: Sequence[str],
) -> tuple[bool, dict[str, dict[str, Any]] | None]:
    """Return (resolved, witness) for one (event, effect_key); witness=None means equivalent."""
    old_sig = sorted((r.priority, r.guard.key(), _typed_key(r.effect_value)) for r in old_rules)
    new_sig = sorted((r.priority, r.guard.key(), _typed_key(r.effect_value)) for r in new_rules)
    if old_sig == new_sig:
        return True, None
    old_part = _fast_effect_partition(old_rules, codes, specs, base_domains)
    new_part = _fast_effect_partition(new_rules, codes, specs, base_domains)
    if old_part is None or new_part is None:
        return False, None
    if len(old_part) * len(new_part) > MAX_FAST_CELLS * 4:
        return False, None
    diff_branches: list[_Branch] = []
    for o_reg, o_code in old_part:
        for n_reg, n_code in new_part:
            if o_code == n_code:
                continue
            overlap = _intersect_sets(o_reg, n_reg)
            if overlap is None:
                return False, None
            diff_branches.extend(overlap)
    if not diff_branches:
        return True, None
    return True, _best_witness(diff_branches, schema, specs, base_domains, int_order)


def semantic_diff(
    old: Program,
    new: Program,
    *,
    timeout_ms: int | None = None,
    backend: str = "auto",
) -> DiffReport:
    """Prove behavioural equivalence or return concrete counterexamples.

    Both programs must share a schema and be conflict-free. For each event and
    effect key, uses the exact monadic partition diff (with Z3 fallback when
    branch/cell budgets are exceeded) and replays any witness through the
    deterministic runtime as an independent check.
    """
    _validate_backend(backend)
    if old.schema.to_dict() != new.schema.to_dict():
        raise SchemaMismatchError("semantic diff needs identical schemas")
    if (
        analyze(old, timeout_ms=timeout_ms, backend=backend).conflicts
        or analyze(new, timeout_ms=timeout_ms, backend=backend).conflicts
    ):
        raise ConflictedProgramError("resolve conflicts in both programs before semantic diff")

    specs, base_domains, int_order = _schema_tables(old.schema)
    old_by_key: dict[tuple[str, str], list[Rule]] = {}
    new_by_key: dict[tuple[str, str], list[Rule]] = {}
    for r in old.rules:
        old_by_key.setdefault((r.event, r.effect_key), []).append(r)
    for r in new.rules:
        new_by_key.setdefault((r.event, r.effect_key), []).append(r)
    keys = sorted(set(old_by_key) | set(new_by_key))
    ctx: _SolverContext | None = None
    z3_locked = False
    differences: list[BehavioralDiff] = []
    from .runtime import run

    try:
        for event, effect_key in keys:
            o_rules = old_by_key.get((event, effect_key), [])
            n_rules = new_by_key.get((event, effect_key), [])
            values = [r.effect_value for r in (*o_rules, *n_rules)]
            typed_values = sorted({_typed_key(v) for v in values}, key=lambda kv: (kv[0], str(kv[1])))
            codes = {key: index + 1 for index, key in enumerate(typed_values)}
            resolved = False
            witness: dict[str, dict[str, Any]] | None = None
            if backend == "auto":
                resolved, witness = _fast_diff_witness(
                    o_rules, n_rules, codes, old.schema, specs, base_domains, int_order
                )
            if not resolved:
                if not z3_locked:
                    _Z3_LOCK.acquire()
                    z3_locked = True
                if ctx is None:
                    ctx = _SolverContext(old.schema, timeout_ms=timeout_ms)
                old_expr = _effect_expr(old, ctx, event, effect_key, codes)
                new_expr = _effect_expr(new, ctx, event, effect_key, codes)
                witness = ctx.extract_witness([old_expr != new_expr])
            if witness is None:
                continue
            old_value = run(old, event, witness).effects.get(effect_key)
            new_value = run(new, event, witness).effects.get(effect_key)
            differences.append(BehavioralDiff(event, effect_key, old_value, new_value, witness))
        return DiffReport(not differences, tuple(differences))
    finally:
        if ctx is not None:
            ctx.close()
        if z3_locked:
            _Z3_LOCK.release()
