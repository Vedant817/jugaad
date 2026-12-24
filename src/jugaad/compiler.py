"""Candidate JSON -> validated, canonical Jugaad IR.

The LLM only proposes a candidate parse. Everything downstream trusts this
compiler, not the model: field names, types, operators, actions and rule IDs are
checked against the typed schema before a rule can enter the IR.
"""
from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any, Mapping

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
    SchemaError,
    Source,
    flatten_and,
    simplify,
)

RULE_ID_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{0,31}$")
TAG_RE = re.compile(r"^[a-z][a-z0-9_]{0,23}$")
TARGETS = ("owner", "customer")
MAX_FORMULA_DEPTH = 48


@dataclass(frozen=True)
class Diagnostic:
    code: str
    path: str
    message: str

    def __str__(self) -> str:
        return f"{self.path}: {self.message} [{self.code}]"


class CompileError(ValueError):
    """Raised with the complete list of diagnostics from a failed compile."""

    def __init__(self, diagnostics: list[Diagnostic]):
        self.diagnostics = list(diagnostics)
        preview = "; ".join(str(d) for d in self.diagnostics[:3])
        more = f" (+{len(self.diagnostics) - 3} more)" if len(self.diagnostics) > 3 else ""
        super().__init__(f"{len(self.diagnostics)} compile error(s): {preview}{more}")


class _FormulaFailure(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _fail(errors: list[Diagnostic], code: str, path: str, message: str) -> None:
    errors.append(Diagnostic(code, path, message))


def _literal_valid(spec_type: str, spec_values: tuple[Any, ...], value: Any) -> bool:
    if spec_type == "int":
        return type(value) is int
    if spec_type == "bool":
        return type(value) is bool
    if spec_type == "str":
        return isinstance(value, str)
    if spec_type == "enum":
        return any(type(value) is type(v) and value == v for v in spec_values)
    return False


def _compile_atom(node: Mapping[str, Any], schema: Schema, path: str, errors: list[Diagnostic]) -> Formula:
    if set(node) != {"field", "op", "value"}:
        raise _FormulaFailure(
            "bad_atom",
            "atom must have exactly field, op and value",
        )
    field_name = node["field"]
    op = node["op"]
    raw_value = node["value"]
    if not isinstance(field_name, str):
        raise _FormulaFailure("bad_field", "field must be a string like customer.balance")
    try:
        spec = schema.field(field_name)
    except SchemaError as exc:
        raise _FormulaFailure("unknown_field", str(exc)) from exc
    if not isinstance(op, str) or op not in ("==", "!=", ">", ">=", "<", "<=", "in", "not_in"):
        raise _FormulaFailure("unknown_operator", f"unsupported operator {op!r}")
    if op in (">", ">=", "<", "<=") and spec.type != "int":
        raise _FormulaFailure("type_mismatch", f"operator {op!r} needs an int field, {field_name} is {spec.type}")
    if op in ("in", "not_in"):
        if not isinstance(raw_value, list):
            raise _FormulaFailure("type_mismatch", f"operator {op!r} needs a list value")
        if any(not _literal_valid(spec.type, spec.values, item) for item in raw_value):
            raise _FormulaFailure("type_mismatch", f"every value in {op!r} must match {field_name}:{spec.type}")
        return simplify(Atom(field_name, op, tuple(raw_value)))
    if not _literal_valid(spec.type, spec.values, raw_value):
        raise _FormulaFailure(
            "type_mismatch",
            f"value {raw_value!r} is not valid for {field_name}:{spec.type}",
        )
    return simplify(Atom(field_name, op, raw_value))


def _compile_formula(
    node: Any,
    schema: Schema,
    path: str,
    errors: list[Diagnostic],
    depth: int = 0,
) -> Formula:
    if depth > MAX_FORMULA_DEPTH:
        _fail(errors, "formula_too_deep", path, "formula nesting exceeds the limit")
        return Const(False)
    if not isinstance(node, Mapping):
        _fail(errors, "bad_formula", path, "formula node must be an object")
        return Const(False)
    keys = set(node)
    try:
        if keys == {"const"}:
            if type(node["const"]) is not bool:
                raise _FormulaFailure("type_mismatch", "const must be true or false")
            return Const(node["const"])
        if keys == {"all"}:
            items = node["all"]
            if not isinstance(items, list):
                raise _FormulaFailure("bad_formula", "'all' must be a list")
            parts = [_compile_formula(item, schema, f"{path}.all[{i}]", errors, depth + 1) for i, item in enumerate(items)]
            return simplify(And(tuple(parts)))
        if keys == {"any"}:
            items = node["any"]
            if not isinstance(items, list):
                raise _FormulaFailure("bad_formula", "'any' must be a list")
            parts = [_compile_formula(item, schema, f"{path}.any[{i}]", errors, depth + 1) for i, item in enumerate(items)]
            return simplify(Or(tuple(parts)))
        if keys == {"not"}:
            part = _compile_formula(node["not"], schema, f"{path}.not", errors, depth + 1)
            return simplify(Not(part))
        if keys == {"field", "op", "value"}:
            return _compile_atom(node, schema, path, errors)
        raise _FormulaFailure(
            "bad_formula",
            "expected {field, op, value}, {all: [...]}, {any: [...]}, {not: ...} or {const: true|false}",
        )
    except _FormulaFailure as exc:
        _fail(errors, exc.code, path, str(exc))
        return Const(False)


def _compile_action(node: Any, path: str, errors: list[Diagnostic]) -> Action | None:
    if not isinstance(node, Mapping):
        _fail(errors, "bad_action", path, "action must be an object with a kind")
        return None
    kind = node.get("kind")
    before = len(errors)
    if not isinstance(kind, str):
        _fail(errors, "bad_action", path, "action.kind must be a string")
        return None
    if kind in ("notify", "suppress_notify"):
        allowed = {"kind", "target"}
        if set(node) - allowed:
            _fail(errors, "unknown_key", path, f"unexpected action key(s): {sorted(set(node) - allowed)}")
        target = node.get("target")
        if target not in TARGETS:
            _fail(errors, "bad_target", f"{path}.target", f"target must be one of {TARGETS}")
        if len(errors) == before:
            return Action(kind=kind, target=target)
        return None
    if kind == "add_tag":
        allowed = {"kind", "tag"}
        if set(node) - allowed:
            _fail(errors, "unknown_key", path, f"unexpected action key(s): {sorted(set(node) - allowed)}")
        tag = node.get("tag")
        if not isinstance(tag, str) or not TAG_RE.match(tag):
            _fail(errors, "bad_tag", f"{path}.tag", "tag must match ^[a-z][a-z0-9_]{0,23}$")
        if len(errors) == before:
            return Action(kind="add_tag", tag=tag)
        return None
    _fail(errors, "unknown_action", f"{path}.kind", f"unsupported action kind {kind!r}")
    return None


def _compile_source(node: Any, path: str, errors: list[Diagnostic]) -> Source | None:
    if node is None:
        return None
    if not isinstance(node, Mapping):
        _fail(errors, "bad_source", path, "source must be an object when present")
        return None
    before = len(errors)
    allowed = {"utterance", "lang", "parser", "confidence"}
    if set(node) - allowed:
        _fail(errors, "unknown_key", path, f"unexpected source key(s): {sorted(set(node) - allowed)}")
    values: dict[str, Any] = {}
    for key in ("utterance", "lang", "parser"):
        value = node.get(key)
        if not isinstance(value, str) or not value.strip():
            _fail(errors, "bad_source", f"{path}.{key}", f"{key} must be a non-empty string")
        else:
            values[key] = value
    confidence = node.get("confidence")
    if confidence is not None:
        if isinstance(confidence, bool) or not isinstance(confidence, (int, float)) or not 0 <= confidence <= 1:
            _fail(errors, "bad_source", f"{path}.confidence", "confidence must be a number between 0 and 1")
    if len(errors) != before:
        return None
    return Source(confidence=float(confidence) if confidence is not None else None, **values)


def compile_program(candidate: Any, schema: Schema) -> Program:
    """Validate a candidate rule set against `schema` and return the canonical IR."""
    errors: list[Diagnostic] = []
    if not isinstance(candidate, Mapping):
        raise CompileError([Diagnostic("bad_candidate", "$", "candidate must be an object with a 'rules' list")])
    extra = set(candidate) - {"rules"}
    if extra:
        _fail(errors, "unknown_key", "$", f"unexpected top-level key(s): {sorted(extra)}")
    raw_rules = candidate.get("rules")
    if not isinstance(raw_rules, list):
        _fail(errors, "bad_rules", "$.rules", "rules must be a list")
        raw_rules = []
    elif not raw_rules:
        _fail(errors, "empty_rules", "$.rules", "at least one rule is required")

    rules: list[Rule] = []
    seen_ids: set[str] = set()
    known_rule_keys = {"id", "on", "priority", "when", "then", "source"}

    for index, raw in enumerate(raw_rules):
        path = f"$.rules[{index}]"
        before = len(errors)
        if not isinstance(raw, Mapping):
            _fail(errors, "bad_rule", path, "rule must be an object")
            continue
        extra = set(raw) - known_rule_keys
        if extra:
            _fail(errors, "unknown_key", path, f"unexpected rule key(s): {sorted(extra)}")
        rule_id = raw.get("id")
        if not isinstance(rule_id, str) or not RULE_ID_RE.match(rule_id):
            _fail(errors, "invalid_rule_id", f"{path}.id", "id must match ^[A-Za-z][A-Za-z0-9_-]{0,31}$")
        elif rule_id in seen_ids:
            _fail(errors, "duplicate_rule_id", f"{path}.id", f"duplicate rule id {rule_id!r}")
        else:
            seen_ids.add(rule_id)

        event = raw.get("on")
        if not isinstance(event, str) or event not in schema.events:
            _fail(errors, "unknown_event", f"{path}.on", f"event must be one of {list(schema.events)}")

        priority = raw.get("priority", 0)
        if type(priority) is not int:
            _fail(errors, "bad_priority", f"{path}.priority", "priority must be an integer")

        if "when" not in raw:
            _fail(errors, "missing_guard", f"{path}.when", "rule needs a 'when' formula")
            guard: Formula = Const(False)
        else:
            guard = _compile_formula(raw["when"], schema, f"{path}.when", errors)

        action = _compile_action(raw.get("then"), f"{path}.then", errors)
        source = _compile_source(raw.get("source"), f"{path}.source", errors)

        if len(errors) == before and action is not None:
            rules.append(
                Rule(
                    id=rule_id,
                    event=event,
                    priority=priority,
                    guard=simplify(guard),
                    action=action,
                    source=source,
                )
            )

    if errors:
        raise CompileError(errors)
    return Program(schema=schema, rules=tuple(rules))


def conjunct_texts(formula: Formula) -> list[str]:
    """Human-readable top-level conjuncts (used in unsat-core diagnostics)."""
    def render(node: Formula) -> str:
        if isinstance(node, Atom):
            op = "in" if node.op == "in" else "not in" if node.op == "not_in" else node.op
            value = ", ".join(repr(v) for v in node.value) if node.op in ("in", "not_in") else repr(node.value)
            return f"{node.field} {op} {value}"
        if isinstance(node, Const):
            return "true" if node.value else "false"
        if isinstance(node, Not):
            return f"not ({render(node.part)})"
        joiner = " and " if isinstance(node, And) else " or "
        return "(" + joiner.join(render(p) for p in node.parts) + ")"

    return [render(part) for part in flatten_and(simplify(formula))]
