"""Jugaad IR: a small, typed, canonical intermediate representation for rules.

Design goals
------------
* Spoken utterances in any language compile to the *same* IR.
* Provenance (utterance, language, parser) is carried but excluded from the
  semantic fingerprint, so equivalent rule sets in different languages hash
  identically.
* Canonicalisation (flattening, sorting, de-duplicating) makes structural
  comparison and hashing deterministic.
* The runtime evaluates this IR directly. The LLM never executes user logic.
"""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import json
import re
from typing import Any, Iterator, Mapping

SCHEMA_NAME_RE = re.compile(r"^[a-z][a-z0-9_]*$")
ALLOWED_TYPES = ("int", "str", "bool", "enum")
OPS = ("==", "!=", ">", ">=", "<", "<=", "in", "not_in")
ORDERING_OPS = (">", ">=", "<", "<=")
SET_OPS = ("in", "not_in")


class SchemaError(ValueError):
    """Raised when a schema document is structurally invalid."""


class FormulaSyntaxError(ValueError):
    """Raised when a serialized formula is malformed."""


def canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


@dataclass(frozen=True)
class FieldSpec:
    type: str
    minimum: int | None = None
    maximum: int | None = None
    values: tuple[Any, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"type": self.type}
        if self.minimum is not None:
            out["min"] = self.minimum
        if self.maximum is not None:
            out["max"] = self.maximum
        if self.values:
            out["values"] = list(self.values)
        return out


@dataclass(frozen=True)
class Schema:
    """Typed vocabulary shared by the compiler, verifier and runtime."""

    entities: Mapping[str, Mapping[str, FieldSpec]]
    events: tuple[str, ...]

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "Schema":
        if not isinstance(data, Mapping):
            raise SchemaError("schema must be a JSON object")
        extra_top = set(data) - {"entities", "events"}
        if extra_top:
            raise SchemaError(f"schema has unknown top-level key(s): {sorted(extra_top)}")
        raw_entities = data.get("entities")
        raw_events = data.get("events")
        if not isinstance(raw_entities, Mapping) or not raw_entities:
            raise SchemaError("schema.entities must be a non-empty object")
        if not isinstance(raw_events, list) or not raw_events:
            raise SchemaError("schema.events must be a non-empty list")
        if any(not isinstance(e, str) or not SCHEMA_NAME_RE.match(e) for e in raw_events):
            raise SchemaError("schema.events must contain snake_case identifiers")
        if len(set(raw_events)) != len(raw_events):
            raise SchemaError("schema.events contains duplicates")

        entities: dict[str, dict[str, FieldSpec]] = {}
        for entity_name, raw_fields in raw_entities.items():
            if not isinstance(entity_name, str) or not SCHEMA_NAME_RE.match(entity_name):
                raise SchemaError(f"invalid entity name: {entity_name!r}")
            if not isinstance(raw_fields, Mapping) or not raw_fields:
                raise SchemaError(f"entity {entity_name!r} needs fields")
            fields: dict[str, FieldSpec] = {}
            for field_name, raw_spec in raw_fields.items():
                if not isinstance(field_name, str) or not SCHEMA_NAME_RE.match(field_name):
                    raise SchemaError(f"invalid field name {entity_name}.{field_name}")
                if not isinstance(raw_spec, Mapping):
                    raise SchemaError(f"field {entity_name}.{field_name} must be an object")
                ftype = raw_spec.get("type")
                if ftype not in ALLOWED_TYPES:
                    raise SchemaError(f"field {entity_name}.{field_name} has invalid type {ftype!r}")
                allowed_keys = {
                    "int": {"type", "min", "max"},
                    "enum": {"type", "values"},
                    "bool": {"type"},
                    "str": {"type"},
                }[ftype]
                extra_keys = set(raw_spec) - allowed_keys
                if extra_keys:
                    raise SchemaError(
                        f"field {entity_name}.{field_name}: keys {sorted(extra_keys)} do not apply to type {ftype!r}"
                    )
                minimum = raw_spec.get("min")
                maximum = raw_spec.get("max")
                values = raw_spec.get("values", [])
                if ftype == "int":
                    for label, n in (("min", minimum), ("max", maximum)):
                        if n is not None and (not isinstance(n, int) or isinstance(n, bool)):
                            raise SchemaError(f"field {entity_name}.{field_name}: {label} must be an integer")
                    if minimum is not None and maximum is not None and minimum > maximum:
                        raise SchemaError(f"field {entity_name}.{field_name}: min > max")
                    fields[field_name] = FieldSpec("int", minimum, maximum)
                elif ftype == "enum":
                    if not isinstance(values, list) or not values:
                        raise SchemaError(f"enum field {entity_name}.{field_name} needs values")
                    if any(not isinstance(v, (str, int)) or isinstance(v, bool) for v in values):
                        raise SchemaError(f"enum field {entity_name}.{field_name}: values must be strings or integers")
                    if not (all(isinstance(v, str) for v in values) or all(type(v) is int for v in values)):
                        raise SchemaError(f"enum field {entity_name}.{field_name}: values must all have the same type")
                    if len(set(values)) != len(values):
                        raise SchemaError(f"enum field {entity_name}.{field_name}: duplicate values")
                    fields[field_name] = FieldSpec("enum", values=tuple(values))
                else:
                    if minimum is not None or maximum is not None or values:
                        raise SchemaError(f"field {entity_name}.{field_name}: range/values only apply to int/enum")
                    fields[field_name] = FieldSpec(ftype)
            entities[entity_name] = fields
        return cls(entities=entities, events=tuple(raw_events))

    def to_dict(self) -> dict[str, Any]:
        return {
            "entities": {
                entity: {name: spec.to_dict() for name, spec in fields.items()}
                for entity, fields in self.entities.items()
            },
            "events": list(self.events),
        }

    def field(self, qualified: str) -> FieldSpec:
        if not isinstance(qualified, str) or "." not in qualified:
            raise SchemaError(f"field reference must be entity.field, got {qualified!r}")
        entity, field_name = qualified.split(".", 1)
        try:
            return self.entities[entity][field_name]
        except KeyError as exc:
            raise SchemaError(f"unknown field {qualified!r}") from exc

    def iter_fields(self) -> Iterator[tuple[str, FieldSpec]]:
        for entity, fields in self.entities.items():
            for field_name, spec in fields.items():
                yield f"{entity}.{field_name}", spec


# ---------------------------------------------------------------------------
# Formula AST
# ---------------------------------------------------------------------------

class Formula:
    def to_dict(self) -> dict[str, Any]:  # pragma: no cover - interface
        raise NotImplementedError

    def key(self) -> str:
        return canonical_json(self.to_dict())


@dataclass(frozen=True)
class Const(Formula):
    value: bool

    def to_dict(self) -> dict[str, Any]:
        return {"const": self.value}


@dataclass(frozen=True)
class Atom(Formula):
    field: str
    op: str
    value: Any

    def to_dict(self) -> dict[str, Any]:
        value = list(self.value) if isinstance(self.value, tuple) else self.value
        return {"field": self.field, "op": self.op, "value": value}


@dataclass(frozen=True)
class Not(Formula):
    part: Formula

    def to_dict(self) -> dict[str, Any]:
        return {"not": self.part.to_dict()}


@dataclass(frozen=True)
class And(Formula):
    parts: tuple[Formula, ...]

    def to_dict(self) -> dict[str, Any]:
        return {"all": [p.to_dict() for p in self.parts]}


@dataclass(frozen=True)
class Or(Formula):
    parts: tuple[Formula, ...]

    def to_dict(self) -> dict[str, Any]:
        return {"any": [p.to_dict() for p in self.parts]}


def _stable_sort(values: Any) -> tuple[Any, ...]:
    unique: dict[str, Any] = {}
    for value in values:
        unique.setdefault(canonical_json(value), value)
    return tuple(unique[k] for k in sorted(unique))


def simplify(formula: Formula) -> Formula:
    """Canonicalise a formula: flatten, de-duplicate, sort and fold constants."""
    if isinstance(formula, Const):
        return formula
    if isinstance(formula, Atom):
        if formula.op in SET_OPS:
            if not isinstance(formula.value, (tuple, list)):
                raise FormulaSyntaxError(f"{formula.op} expects a list of values")
            return Atom(formula.field, formula.op, _stable_sort(formula.value))
        return formula
    if isinstance(formula, Not):
        part = simplify(formula.part)
        if isinstance(part, Const):
            return Const(not part.value)
        if isinstance(part, Not):
            return part.part
        return Not(part)
    if isinstance(formula, (And, Or)):
        flat: list[Formula] = []
        for raw in formula.parts:
            part = simplify(raw)
            if isinstance(formula, And) and isinstance(part, And):
                flat.extend(part.parts)
            elif isinstance(formula, Or) and isinstance(part, Or):
                flat.extend(part.parts)
            else:
                flat.append(part)

        if isinstance(formula, And):
            if any(isinstance(p, Const) and not p.value for p in flat):
                return Const(False)
            flat = [p for p in flat if not isinstance(p, Const)]
            unique = {p.key(): p for p in flat}
            ordered = tuple(unique[k] for k in sorted(unique))
            if not ordered:
                return Const(True)
            if len(ordered) == 1:
                return ordered[0]
            return And(ordered)

        if any(isinstance(p, Const) and p.value for p in flat):
            return Const(True)
        flat = [p for p in flat if not isinstance(p, Const)]
        unique = {p.key(): p for p in flat}
        ordered = tuple(unique[k] for k in sorted(unique))
        if not ordered:
            return Const(False)
        if len(ordered) == 1:
            return ordered[0]
        return Or(ordered)

    raise TypeError(f"unsupported formula node {type(formula).__name__}")


def flatten_and(formula: Formula) -> tuple[Formula, ...]:
    """Return top-level conjuncts of an already-simplified formula."""
    if isinstance(formula, And):
        return formula.parts
    return (formula,)


# ---------------------------------------------------------------------------
# Actions, rules, programs
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Action:
    kind: str
    target: str | None = None
    tag: str | None = None

    def effect(self) -> tuple[str, Any]:
        if self.kind == "notify":
            return (f"notify_{self.target}", True)
        if self.kind == "suppress_notify":
            return (f"notify_{self.target}", False)
        if self.kind == "add_tag":
            return (f"tag_{self.tag}", True)
        raise ValueError(f"unsupported action {self.kind!r}")

    def describe(self) -> str:
        if self.kind in ("notify", "suppress_notify"):
            return f"{self.kind}({self.target})"
        if self.kind == "add_tag":
            return f"add_tag({self.tag})"
        return self.kind

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"kind": self.kind}
        if self.target is not None:
            out["target"] = self.target
        if self.tag is not None:
            out["tag"] = self.tag
        return out


@dataclass(frozen=True)
class Source:
    utterance: str
    lang: str
    parser: str
    confidence: float | None = None

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "utterance": self.utterance,
            "lang": self.lang,
            "parser": self.parser,
        }
        if self.confidence is not None:
            out["confidence"] = self.confidence
        return out


@dataclass(frozen=True)
class Rule:
    id: str
    event: str
    priority: int
    guard: Formula
    action: Action
    source: Source | None = None

    @property
    def effect_key(self) -> str:
        return self.action.effect()[0]

    @property
    def effect_value(self) -> Any:
        return self.action.effect()[1]

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "id": self.id,
            "on": self.event,
            "priority": self.priority,
            "when": self.guard.to_dict(),
            "then": self.action.to_dict(),
        }
        if self.source is not None:
            out["source"] = self.source.to_dict()
        return out


@dataclass(frozen=True)
class Program:
    schema: Schema
    rules: tuple[Rule, ...]

    def rule(self, rule_id: str) -> Rule:
        for rule in self.rules:
            if rule.id == rule_id:
                return rule
        raise KeyError(rule_id)

    def to_dict(self) -> dict[str, Any]:
        return {"rules": [rule.to_dict() for rule in self.rules]}


def semantic_rule_key(rule: Rule) -> list[Any]:
    """Language- and provenance-independent semantic identity of a rule."""
    return [
        rule.event,
        rule.priority,
        rule.guard.to_dict(),
        rule.effect_key,
        rule.effect_value,
    ]


def semantic_fingerprint(program: Program) -> str:
    """SHA-256 of the rule set's semantics, ignoring IDs, ordering and provenance."""
    items = [semantic_rule_key(rule) for rule in program.rules]
    items.sort(key=lambda item: json.dumps(item, ensure_ascii=False, sort_keys=True))
    payload = json.dumps(items, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return sha256(payload.encode("utf-8")).hexdigest()
