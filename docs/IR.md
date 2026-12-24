# JUGAAD IR and Candidate Format (v0.1)

Status: implemented and tested (`src/jugaad/ir.py`, `src/jugaad/compiler.py`, `tests/test_ir.py`, `tests/test_compiler.py`).  
Applies to package version `0.1.0`. There is no separate `ir_version` field yet; breaking IR changes must bump the package version.

This document is the reference for:

1. the typed schema (`fixtures/schema.json`),
2. the candidate JSON an extractor (Sarvam 105B or a fixture) may propose,
3. the compiled, canonical IR,
4. canonicalisation and the semantic fingerprint,
5. compiler diagnostics and fail-closed rules.

For semantics (conflicts, witnesses, resolution, runtime, diff), see [SPEC.md](SPEC.md). For the solver and runtime internals, see [ARCHITECTURE.md](ARCHITECTURE.md).

---

## 1. Schema

A schema is the shared typed vocabulary for the compiler, verifier and runtime. It is **not** part of the semantic fingerprint; `semantic_diff` compares schemas separately and requires equality.

```json
{
  "entities": {
    "customer": {
      "balance": {"type": "int", "min": 0, "max": 1000000},
      "name": {"type": "str"}
    },
    "context": {
      "day": {
        "type": "enum",
        "values": ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
      },
      "hour": {"type": "int", "min": 0, "max": 23}
    }
  },
  "events": ["balance_updated", "payment_received"]
}
```

Structural rules (`Schema.from_dict`, raises `SchemaError`):

| Element | Rule |
|---|---|
| Top level | Object with only `entities` and `events` (unknown keys rejected). |
| Entity names / event names / field names | `^[a-z][a-z0-9_]*$`. |
| `entities` | Non-empty object; every entity needs at least one field. |
| `events` | Non-empty list of unique snake_case strings. |
| Field spec | Object with `type` ∈ `int`, `str`, `bool`, `enum`. Keys are restricted per type: `int` accepts `min`/`max`; `enum` accepts `values`; `bool`/`str` accept only `type`. |
| `int` | `min`/`max` optional; when present must be JSON integers (booleans rejected); `min ≤ max` if both present. |
| `enum` | `values` must be a non-empty, duplicate-free list of all strings **or** all integers (not mixed, no booleans). |
| `str` | Unbounded string; equality/inequality and set membership only. |
| `bool` | No range/values allowed. |

Field references are always qualified: `entity.field` (for example `customer.balance`).

Prototype vocabulary (`fixtures/schema.json`):

| Field | Type | Domain |
|---|---|---|
| `customer.balance` | `int` | 0 … 1,000,000 |
| `customer.name` | `str` | any string |
| `context.day` | `enum` | `monday` … `sunday` |
| `context.hour` | `int` | 0 … 23 |
| events | — | `balance_updated`, `payment_received` |

---

## 2. Candidate JSON (untrusted input to the compiler)

Extractors propose **candidate** rules. The compiler accepts only this shape (`compiler.compile_program(candidate, schema)`):

```json
{
  "rules": [
    {
      "id": "R1",
      "on": "balance_updated",
      "priority": 0,
      "when": {
        "all": [
          {"field": "customer.balance", "op": ">", "value": 5000},
          {"field": "customer.name", "op": "!=", "value": "Sharma"}
        ]
      },
      "then": {"kind": "notify", "target": "owner"},
      "source": {
        "utterance": "Jab bhi kisi customer ka udhaar 5000 se zyada ho jaye, toh mujhe bata dena. Lekin Sharma ji ko exclude kar dena.",
        "lang": "hi-Latn",
        "parser": "fixture",
        "confidence": 1.0
      }
    }
  ]
}
```

### 2.1 Candidate top level

- Must be an object.
- Only key `rules` is allowed.
- `rules` must be a non-empty list.

### 2.2 Rule object

| Key | Required | Constraint |
|---|---|---|
| `id` | yes | String matching `^[A-Za-z][A-Za-z0-9_-]{0,31}$`; unique within the program. `SarvamParser` generates `R1`, `R2`, … automatically; `FixtureParser` uses fixture IDs. |
| `on` | yes | Must be one of `schema.events`. |
| `priority` | no | JSON integer, default `0`. Booleans and floats are rejected. Higher number wins. |
| `when` | yes | Guard formula (section 2.3). Missing key is `missing_guard`. |
| `then` | yes | Action object (section 2.4). |
| `source` | no | Provenance object (section 2.5). |
| anything else | — | `unknown_key`. |

### 2.3 Guard formula grammar

A formula node is a JSON object that matches exactly one of:

| Shape | Meaning |
|---|---|
| `{"field": "entity.field", "op": "...", "value": ...}` | Typed atom. |
| `{"all": [formula, ...]}` | Conjunction. Empty `all` is `true`. |
| `{"any": [formula, ...]}` | Disjunction. Empty `any` is `false`. |
| `{"not": formula}` | Negation. |
| `{"const": true}` / `{"const": false}` | Boolean constant (must be a JSON boolean). |

Atom rules:

| Operator | Allowed field type | Value shape |
|---|---|---|
| `==`, `!=` | `int`, `str`, `bool`, `enum` | One literal of that exact type (`int` means JSON integer, not boolean; enum must be one of its declared values with the same JSON type). |
| `>`, `>=`, `<`, `<=` | `int` only | One JSON integer. |
| `in`, `not_in` | `int`, `str`, `bool`, `enum` | JSON list whose every element is a literal of that exact type. Empty lists are allowed: `in []` is always false; `not_in []` is always true. |

Additional limits:

- Atom objects must have exactly keys `field`, `op`, `value`.
- Formula nesting deeper than `MAX_FORMULA_DEPTH = 48` fails with `formula_too_deep` (the root is depth 0).
- A node that matches none of the shapes is `bad_formula`.

### 2.4 Actions and derived effects

| `then` object | Derived `effect_key` | Derived `effect_value` |
|---|---|---|
| `{"kind": "notify", "target": "owner"}` | `notify_owner` | `true` |
| `{"kind": "notify", "target": "customer"}` | `notify_customer` | `true` |
| `{"kind": "suppress_notify", "target": "owner"}` | `notify_owner` | `false` |
| `{"kind": "suppress_notify", "target": "customer"}` | `notify_customer` | `false` |
| `{"kind": "add_tag", "tag": "vip"}` | `tag_vip` | `true` |

- `target` must be `owner` or `customer`.
- `tag` must match `^[a-z][a-z0-9_]{0,23}$` (lowercase start, up to 24 characters total).
- Unexpected keys on an action are rejected (`unknown_key`).
- Supported kinds only: `notify`, `suppress_notify`, `add_tag`; anything else is `unknown_action`.

The "effect" abstraction is what the verifier reasons about. Note that `notify(owner)` and `suppress_notify(owner)` share `effect_key = notify_owner` and differ only in the boolean `effect_value`; that is why they conflict when guards overlap at the same priority.

### 2.5 Source / provenance

When present, `source` must be an object with allowed keys `utterance`, `lang`, `parser`, `confidence`:

- `utterance`, `lang`, `parser`: non-empty strings (required on `source`).
- `confidence` (optional): number in `[0, 1]` (booleans rejected); stored as a float.

Provenance is carried in the compiled IR and receipts/explanations can use it, but it is **excluded** from the semantic fingerprint.

---

## 3. Compiled IR

After `compile_program` succeeds, it returns an immutable `Program`:

```text
Program(schema: Schema, rules: tuple[Rule, ...])
Rule(id, event, priority, guard: Formula, action: Action, source: Source | None)
Formula = Const | Atom | Not | And | Or   (frozen dataclasses)
```

Properties:

- `Rule.effect_key` and `Rule.effect_value` are derived from `Action.effect()` as in section 2.4.
- `Rule.to_dict()` serialises back to `{id, on, priority, when, then, source?}` with canonical formula structure.
- `Program.to_dict()` returns `{"rules": [...]}`.
- Rule order is preserved from the candidate list. Order does not affect the fingerprint or analysis results (runtime winner tie-breaks by rule id), but it is what the demo prints.
- `Program.rule(rule_id)` looks up a rule or raises `KeyError`.

In-memory formula nodes:

| Node | `to_dict()` |
|---|---|
| `Const(value)` | `{"const": value}` |
| `Atom(field, op, value)` | `{"field": field, "op": op, "value": value}` (`tuple` values for `in`/`not_in` are emitted as lists) |
| `Not(part)` | `{"not": ...}` |
| `And(parts)` | `{"all": [...]}` |
| `Or(parts)` | `{"any": [...]}` |

---

## 4. Canonicalisation (`simplify`)

Every compiled guard has passed through `ir.simplify`. Canonicalisation is purely syntactic and deterministic; it does not call Z3.

1. **Atoms**: for `in` / `not_in`, values are de-duplicated and sorted by their compact canonical JSON representation (`_stable_sort`). Other atoms are unchanged.
2. **`not`**: simplify the child; `not (const b)` folds to `const (not b)`; double negation `not (not x)` collapses to `x`.
3. **`all` / `any`**:
   - simplify children and flatten nested nodes of the same kind;
   - `all` containing `const false` → `const false`; other `const` conjuncts are dropped;
   - `any` containing `const true` → `const true`; other `const` disjuncts are dropped;
   - remove duplicate children by their canonical JSON key;
   - sort remaining children by canonical JSON key;
   - empty result → `const true` for `all`, `const false` for `any`;
   - a single child collapses to that child.

Consequences:

- `all`/`any` are n-ary and have no nesting of the same kind.
- Equivalent guards written with different orderings, duplicates, nested same-kind connectives or neutral constants canonicalise to the same tree, and therefore the same fingerprint.
- Canonicalisation does **not** perform semantic simplification such as De Morgan rewriting, arithmetic reasoning, or subsumption.

---

## 5. Semantic fingerprint

For a compiled rule:

```text
semantic_rule_key(r) = [r.event, r.priority, r.guard.to_dict(), r.effect_key, r.effect_value]
```

For a program:

```text
items   = sort_by_json([semantic_rule_key(r) for r in program.rules])
payload = json.dumps(items, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
semantic_fingerprint = sha256(payload.encode("utf-8")).hexdigest()
```

**Included:** event, priority, canonical guard, derived effect key, derived effect value.  
**Excluded:** rule IDs, rule ordering, `source` (utterance, language, parser, confidence), schema, parser/model identity, and any runtime state.

Recorded fixture hashes (full SHA-256, verified by the demo/tests):

| Session(s) | Language(s) | Fingerprint |
|---|---|---|
| `hinglish_session`, `hindi_session`, `marathi_session`, `tamil_session` | `hi-Latn`, `hi-IN`, `mr-IN`, `ta-IN` | `77fd09e2e794ae6ebd7645dc2be8f00ff6d9384ab4a42b065d155fd2a4e796e9` |
| `hinglish_resolved_5000` | `hi-Latn` | `cce67e2b7e1cf42a03692757ea9244802a6d43477d0cdb35d80a15bcf13df505` |
| `marathi_edit_resolved_8000` | `mr-IN` | `348edb9ec0f84ebea626e07094edc499a7b729fce6f1a4156dc6ddd13a7cf287` |

The conflict-resolution rewrite (`R2.guard' = R2.guard AND NOT R1.guard`) applied to `hinglish_session` yields a program whose fingerprint equals `hinglish_resolved_5000`; the resolution tests assert this.

Interpretation: the fingerprint is a **semantic identity checksum** for this IR, not a cryptographic commitment to schema or provenance and not a proof of correctness by itself. Two different schemas can produce the same hash only if the rule structures and literal values coincide; `semantic_diff` still rejects schema mismatches before proving equivalence.

---

## 6. Compiler diagnostics and fail-closed behaviour

On any error, `compile_program` raises `CompileError` carrying the complete list of `Diagnostic(code, path, message)` objects and returns **no partial program**. Paths use JSONPath-like notation (`$.rules[0].when.all[1]`). Multiple errors are aggregated across all rules and fields.

| Code | Trigger |
|---|---|
| `bad_candidate` | Candidate is not an object. |
| `unknown_key` | Unexpected key at candidate top level, rule, action or source. |
| `bad_rules` | `rules` is missing or not a list. |
| `empty_rules` | `rules` is an empty list. |
| `bad_rule` | A rule entry is not an object. |
| `invalid_rule_id` | `id` missing or fails `^[A-Za-z][A-Za-z0-9_-]{0,31}$`. |
| `duplicate_rule_id` | Two rules share the same valid `id`. |
| `unknown_event` | `on` missing or not in `schema.events`. |
| `bad_priority` | `priority` is present and is not a JSON integer (booleans rejected). |
| `missing_guard` | Rule has no `when`. |
| `formula_too_deep` | Formula nesting exceeds 48. |
| `bad_formula` | Node is not an object or does not match an allowed shape; `all`/`any` not a list. |
| `bad_atom` | Atom keys are not exactly `field`, `op`, `value`. |
| `bad_field` | Atom `field` is not a string. |
| `unknown_field` | `field` is not `entity.field` in the schema. |
| `unknown_operator` | `op` not in `==, !=, >, >=, <, <=, in, not_in`. |
| `type_mismatch` | Ordering on a non-int field; list expected for `in`/`not_in`; literal type/value invalid; non-boolean `const`. |
| `bad_action` | `then` is not an object, or `kind` is missing/not a string. |
| `unknown_action` | `kind` is not `notify`, `suppress_notify` or `add_tag`. |
| `bad_target` | `notify`/`suppress_notify` target is not `owner` or `customer`. |
| `bad_tag` | `add_tag` tag fails `^[a-z][a-z0-9_]{0,23}$`. |
| `bad_source` | `source` is not an object; `utterance`/`lang`/`parser` empty or non-string; `confidence` outside `[0,1]` or not a number. |

Separate exception types outside the compiler:

- `SchemaError` — malformed schema (`Schema.from_dict`).
- `FormulaSyntaxError` — malformed programmatic formula passed directly to `simplify` (for example set operator with a non-list value).
- `CompileError` — one or more diagnostics above.

Trust rule: LLM or fixture candidates are **never** accepted without passing through `compile_program`; no `source` or `confidence` value affects validation or fingerprint.

---

## 7. Serialisation notes and examples

`python -m jugaad.cli ir hinglish_session` prints (actual first rule; whitespace condensed for readability — the command pretty-prints with 2-space indentation):

```json
{
  "session": "hinglish_session",
  "fingerprint": "77fd09e2e794ae6ebd7645dc2be8f00ff6d9384ab4a42b065d155fd2a4e796e9",
  "rules": [
    {
      "id": "R1",
      "on": "balance_updated",
      "priority": 0,
      "when": {
        "all": [
          {"field": "customer.balance", "op": ">", "value": 5000},
          {"field": "customer.name", "op": "!=", "value": "Sharma"}
        ]
      },
      "then": {"kind": "notify", "target": "owner"},
      "source": {
        "utterance": "Jab bhi kisi customer ka udhaar 5000 se zyada ho jaye, toh mujhe bata dena. Lekin Sharma ji ko exclude kar dena.",
        "lang": "hi-Latn",
        "parser": "fixture",
        "confidence": 1.0
      },
      "guard_text": "(customer.balance > 5000 and customer.name != 'Sharma')"
    }
  ]
}
```

(The `R2` entry follows in the same shape: `on: balance_updated`, `priority: 0`, `when: {"field": "context.day", "op": "==", "value": "sunday"}`, `then: {"kind": "suppress_notify", "target": "owner"}`, with its own `source` and `guard_text`.)

`compile_program` output (`Program.to_dict()`) does not include `guard_text` or the top-level `session`/`fingerprint`; those are added by the CLI command.

After resolution in the demo (`resolve_from_answer` with *"Sunday ko bhi bhej do"*):

```text
R1: (customer.balance > 5000 and customer.name != 'Sharma')
    -> notify(owner)
R2: (context.day == 'sunday' and not ((customer.balance > 5000 and customer.name != 'Sharma')))
    -> suppress_notify(owner)
```

After the alternative answer (suppress wins), `R1` becomes:

```text
customer.balance > 5000 and customer.name != 'Sharma' and not (context.day == 'sunday')
```

`R2` is unchanged.

---

## 8. Compatibility and known limits of the IR

- No explicit version field yet; package version is `0.1.0`.
- One guard → one action per rule; no multi-action rules, state updates, quantifiers, aggregates, timers or temporal operators.
- `str` fields have no length/pattern constraints in the schema; witnesses for free strings use a preferred candidate list plus fallback probes (see [SPEC.md](SPEC.md) §5.4).
- `enum` values must be all strings or all integers; mixed enums are rejected.
- Set atoms are canonicalised by JSON text sort (so e.g. integers sort lexicographically, not numerically: `10` before `2`). This is deterministic but only stable within the same JSON encoding.
- `simplify` is deliberately shallow (flatten/dedupe/sort/fold constants/double negation only) so the printed IR stays close to the spoken rule.
