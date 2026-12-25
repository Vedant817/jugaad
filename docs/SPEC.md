# JUGAAD Specification (v0.1 prototype)

Status: implemented and offline-verified (123-test snapshot in [BUILD_LOG.md](BUILD_LOG.md) prior to later test additions). Frozen live dev + first heldout and 3/3 synthetic voice dry-run passes: [EVALUATION.md §3.16](EVALUATION.md#316-frozen-live-dev--first-heldout-evidence-2026-12-25) (prior §3.15); human speech, video, and external delivery remain unproven.

Date: 2026-12-24 (updated 2026-12-25).

Companion documents: [JUDGE_BRIEF.md](JUDGE_BRIEF.md), [IR.md](IR.md), [ARCHITECTURE.md](ARCHITECTURE.md), [EVALUATION.md](EVALUATION.md).

---

## 1. Problem and goal

A shopkeeper, small-team operator or any non-programmer wants everyday rules to run automatically:

> "Whenever a customer's credit balance goes above ₹5,000, tell me — except Sharma ji. And on Sundays I don't want notifications."

They speak this as code-mixed, spoken-language text (for example Hinglish: `Jab bhi kisi customer ka udhaar 5000 se zyada ho jaye, toh mujhe bata dena. Lekin Sharma ji ko exclude kar dena.`). Existing LLM agents can appear to understand it, but:

- they may silently choose a winner when two rules disagree;
- they cannot prove that all conflicting cases were found;
- they may take a side effect that no rule authorised;
- their explanations are generated, not grounded in a verifiable witness or receipt.

**Goal:** an agent pipeline that turns spoken everyday rules into verified, deterministic automation:

1. Extract candidate rules from spoken Indic/code-mixed utterances using Sarvam models.
2. Compile them into a canonical typed IR, failing closed on anything malformed.
3. Formally analyse the rule set: dead rules, conflicts, overridden rules, semantic differences.
4. When rules conflict, ask **one** witness-grounded question in the user's language, translate the answer into an explicit exception in the IR, and re-verify.
5. Execute deterministically with dry-run, receipts, idempotency and an audit log — never letting the LLM execute logic.
6. Explain outcomes using only the IR, solver witness or receipt.

### 1.1 Non-goals for v0.1

- General-purpose natural-language programming, Turing-complete workflows, loops, quantifiers, temporal logic.
- Arbitrary third-party action execution or real payment/notification integrations.
- Multi-tenant auth, production deployment, telephony, or external notification integrations (a single-process SQLite HTTP service and local voice-capable UI now exist via `jugaad serve`).
- Replacing the LLM with a grammar for open-domain speech. JUGAAD constrains and verifies the LLM; it does not assume the LLM is truthful.

---

## 2. Users and primary flows

| Actor | Need |
|---|---|
| Rule author (shopkeeper / operator) | Speak rules in a familiar language mix; answer one concrete question instead of debugging logic |
| Verifier/auditor | See why a rule set is safe, ambiguous or changed; replay receipts |
| Developer / judge | Inspect canonical IR, diagnostics, solver witnesses and tests |

### Flow A — Author and verify a policy

1. Author speaks/states utterances; they are transcribed (Saaras v4 in the live path) or provided as text.
2. Candidate extraction (Sarvam chat model, default `sarvam-105b-conversations`, structured output) yields `{"rules":[...]}` proposals.
3. `compile_program` validates every candidate against the typed schema.
4. `analyze` reports conflicts, dead rules and overridden rules.
5. If clean, `Executor.execute` runs on an event/state.

### Flow B — Resolve a conflict through one question

1. `analyze` finds a conflict and a satisfiable boundary witness `s`.
2. `clarification_question` renders **one** question in the author's language describing `s` and the two rule outcomes.
3. The author's answer is interpreted as a choice of effect value (notify/suppress).
4. `resolve_from_answer` selects the matching rule as winner, rewrites the loser guard to `loser_guard AND NOT(winner_guard)`, prunes the loser if it becomes unsatisfiable, and returns the new program.
5. Caller re-runs `analyze`; no unresolved conflict should remain for the resolved pair.

### Flow C — Execute and explain

1. `Executor.execute(program, event, state, dry_run=..., idempotency_key=...)` checks global conflicts (fail closed) unless constructed with `check_conflicts=False` for tests.
2. State is validated against the schema; guards are evaluated; effects are resolved by priority; actions are planned.
3. A content-addressed receipt is returned; on a real run, actions are dispatched to the injected sink and the receipt is appended to the in-memory audit log.
4. `explain_receipt` produces an evidence-bound narrative.

### Flow D — Edit in another language and diff

1. A policy is authored in one language; an edited version is authored in another.
2. `semantic_diff(old, new)` requires identical schemas and conflict-free programs.
3. It returns `equivalent=True`, or one counterexample per differing `(event, effect_key)` pair with concrete witness values and old/new outcomes replayed through the runtime.

---

## 3. Functional requirements and acceptance

| ID | Requirement | Acceptance in repo |
|---|---|---|
| FR-1 | A schema defines entities, typed fields (int/str/bool/enum with bounds/values) and events. Malformed schemas are rejected. | `ir.Schema`, `tests/test_ir.py` |
| FR-2 | Candidate rules are validated against the schema: known keys/events/fields, typed operators/literals, whitelisted actions/targets/tags, rule-id format and uniqueness, bounded formula depth, provenance shape. All diagnostics are aggregated; nothing partial is returned. | `compiler.compile_program`, `tests/test_compiler.py` |
| FR-3 | Compiled IR is canonical: formulas flatten/dedupe/sort/fold constants; set-valued atoms sort/dedupe values. | `ir.simplify`, `tests/test_ir.py` |
| FR-4 | A semantic fingerprint identifies a rule set independent of rule IDs, rule order, provenance, language and parser. Semantic edits change it. | `ir.semantic_fingerprint`, `tests/test_ir.py`, `tests/test_parsers.py` |
| FR-5 | Same policy authored in four language sessions compiles to one fingerprint. | `tests/test_parsers.py::test_four_language_sessions_share_one_semantic_fingerprint`, demo §1 |
| FR-6 | A dead rule (unsatisfiable guard under schema domains) is reported with a deletion-minimal unsat core of top-level conjuncts. | `verifier.analyze`, `tests/test_verifier.py::DeadAndOverriddenTests` |
| FR-7 | A conflict (same event, same effect key, same priority, different effect values, jointly satisfiable guards) is reported with a concrete satisfiable boundary witness. | `verifier.analyze`, `tests/test_verifier.py::ConflictAnalysisTests` |
| FR-8 | A rule whose guard cannot avoid being overridden by strictly higher-priority rules with a different value gets a non-fatal warning. | `verifier.analyze`, `tests/test_verifier.py` |
| FR-9 | Resolving a conflict with a chosen winner rewrites the loser to `loser_guard AND NOT(winner_guard)`, prunes it if unreachable, preserves provenance/priority, and removes that conflict. | `verifier.resolve_conflict`, `tests/test_verifier.py::ResolutionTests` |
| FR-10 | A clarification question is rendered from the solver witness in hi-Latn, hi-IN, mr-IN, ta-IN or en-IN; unsupported languages fall back to en-IN. | `explanation.clarification_question`, `tests/test_explanation.py` |
| FR-11 | A yes/no answer maps to the rule whose effect value matches; negative cues take precedence over positive cues; unreadable or non-selecting answers raise `ClarificationError` without changing the program. | `explanation.interpret_answer`, `resolve_from_answer`, `tests/test_explanation.py` |
| FR-12 | Runtime rejects invalid state/events with aggregated errors; evaluates guards deterministically; resolves effects by priority; raises `AmbiguousExecutionError` on an unresolved same-priority value clash; returns `AmbiguousProgramError` before execution when the program has conflicts. | `runtime.validate_state`, `plan_execution`, `Executor`, `tests/test_runtime.py` |
| FR-13 | Receipts are content-addressed, include fingerprint/event/state/fired rules/winners/effects/actions/flags; dry-run dispatches and audits nothing; replay with the same idempotency key returns the stored receipt with `replayed=True` and dispatches/audits nothing. | `runtime.Receipt`, `Executor`, `tests/test_runtime.py` |
| FR-14 | Explanations for conflicts, receipts and diffs contain only evidence from the IR, witness or receipt. Diff explanations format money-like ints with ₹ and thousands separators. | `explanation.explain_*`, `tests/test_explanation.py`, `tests/test_verifier.py` |
| FR-15 | Semantic diff proves equivalence or produces per-effect counterexamples with old/new values replayed through the runtime; rejects mismatched schemas and conflicted programs. | `verifier.semantic_diff`, `tests/test_verifier.py::SemanticDiffTests` |
| FR-16 | The Sarvam client implements documented request contracts for chat structured outputs, STT and TTS; malformed model output fails closed; no key → `MissingAPIKeyError`; the parser assigns sequential IDs and provenance. | `sarvam.py`, `tests/test_sarvam.py` (stub transport); frozen live dev/heldout & synthetic voice evidence in [EVALUATION.md §3.16](EVALUATION.md#316-frozen-live-dev--first-heldout-evidence-2026-12-25) (prior §3.15; threshold guard is narrow digit-based only) |

---

## 4. Domain model (prototype schema)

`fixtures/schema.json`:

| Entity.field | Type | Domain |
|---|---|---|
| `customer.balance` | `int` | 0 … 1,000,000 |
| `customer.name` | `str` | unbounded string (equality/inequality only) |
| `context.day` | `enum` | `monday` … `sunday` |
| `context.hour` | `int` | 0 … 23 |
| events | — | `balance_updated`, `payment_received` |

A **state** assigns a value to every field of every entity; extra/missing entities or fields are errors. Types are exact: booleans are not integers, enum literals must match declared values.

---

## 5. Formal semantics

### 5.1 Rules and guards

A rule is `r = (id, event, priority, guard, action, source?)`.

- `event` ∈ schema events; `priority` ∈ ℤ (default 0).
- `guard` is a Boolean formula over typed atoms:
  - `{field, op, value}` where ordering operators (`>`, `>=`, `<`, `<=`) apply only to `int` fields; `in`/`not_in` require a list of literals of the field's type; `==`/`!=` require one literal of the field's type.
  - `{all: [...]}`, `{any: [...]}`, `{not: ...}`, `{const: true|false}`. Empty `all` is `true`; empty `any` is `false`.
- Each action induces one **effect** `(effect_key, effect_value)`:
  - `notify(target)` → `("notify_<target>", true)`
  - `suppress_notify(target)` → `("notify_<target>", false)`
  - `add_tag(tag)` → `("tag_<tag>", true)`
  - `target ∈ {owner, customer}`.

### 5.2 Canonical form and semantic fingerprint

`simplify(guard)` flattens nested `all`/`any`, removes duplicates, sorts parts by canonical JSON, drops neutral constants, folds absorbing constants and double negation, and sorts/dedupes `in`/`not_in` value sets.

For a program `P` with rules `r`:

```text
semantic_rule_key(r) = [r.event, r.priority, r.guard.to_dict(), r.effect_key, r.effect_value]
semantic_fingerprint(P) = SHA-256( canonical_json( sort_by_canonical_json( [semantic_rule_key(r) for r in P.rules] ) ) )
```

Excluded: rule IDs, rule ordering, source utterance/language/parser/confidence, schema (the schema is the shared vocabulary, not part of rule semantics). Consequence: same semantics, different language/provenance ⇒ same hash; any change to event, priority, canonical guard, effect key or effect value ⇒ different hash.

### 5.3 Solver encoding

The verifier creates one Z3 variable per schema field, constrains it to the schema domain (int bounds; enum membership), and encodes guards over these shared variables. Integers are Z3 `Int`; strings Z3 `String`; enums are Z3 `Int` (integer enums) or `String` (string enums); booleans Z3 `Bool`. All analysis is over the shared state, i.e. two guards are compared/combined for the same incoming state.

### 5.4 Satisfiability and witnesses

A guard is **dead** iff `domains ∧ guard` is UNSAT. The reported **unsat core** is a deletion-minimal subset of the guard's top-level conjuncts (after canonical simplification): removing any single conjunct makes the remainder satisfiable. For a non-conjunctive dead guard the core may be the entire guard.

A **conflict** exists for an unordered pair of rules `(a, b)` iff:

```text
a.event == b.event
a.effect_key == b.effect_key
a.priority == b.priority
typed(a.effect_value) != typed(b.effect_value)
SAT(domains ∧ a.guard ∧ b.guard)
```

The **witness** of a satisfiable formula `φ(x)` is built deterministically:

1. Numeric (`int`) fields are minimised simultaneously with Z3 `Optimize` (lexicographic over sorted field names) and then fixed, so thresholds land on boundary values (e.g. `5001`, not an arbitrary larger number).
2. Remaining fields (bools, enums, strings) are chosen one at a time in schema order. Bools try `False, True`; enums try declared values in order; strings try `PREFERRED_STRINGS = ("Kumar","Verma","Gupta","Sharma","Priya","guest","other")`, then `value_0 … value_23`, then any concrete model value. Each candidate is checked for satisfiability together with the already-fixed choices, so the final state satisfies `φ` and all domains (no "mixing and matching" incompatible choices).

The witness is a real state, not a pretty-printed approximation. Tests cover boundary values, finite enum overlaps, empty `in` sets, correlated enum choices and the string-fallback path.

An **overridden rule** `r` gets a warning when, for some higher-priority rules `h` with the same event/effect key and a different effect value, `domains ∧ r.guard ∧ ⋀_h ¬h.guard` is UNSAT. This means `r`'s value can never win. It does not make `Analysis.ok` false; only conflicts and dead rules do. Partially overridden rules are not reported.

### 5.5 Conflict resolution

Given an existing conflict between distinct rules `W` (preferred winner) and `L` (loser):

```text
L.guard' = simplify(L.guard ∧ ¬W.guard)
```

- `L`'s event, priority, action and provenance are unchanged. `W` is unchanged.
- If `L.guard'` simplifies to `false`, `L` is pruned from the rule list.
- No other rule is modified. Other conflicts may remain and require further resolution.

**Behavioural property.** In any state where both `L.guard` and `W.guard` held before, `L.guard'` is false, so `L` no longer fires. In any state where only `L.guard` held, `L.guard'` still holds. In any state where only `W.guard` held, nothing changes. Thus the state→effect relation is preserved everywhere the pair was previously unambiguous, and is made deterministic where it was ambiguous. Resolution is only permitted for a currently detected conflict pair (otherwise `ResolutionError`).

After resolution the caller must re-run `analyze` (the demo and tests do) because the rewritten guard may interact with other rules, and pruned rules change the program.

### 5.6 Clarification protocol

Input: a conflicted program, a detected conflict, an answer string, and optional language for the question.

1. `clarification_question(program, conflict, lang)`:
   - If the witness contains `context.day: str`, `customer.name: str`, `customer.balance: int`, render one yes/no question from those values with ₹ thousands separators and a localized day for Sunday where available (`DayLocal[day][lang]`). Templates exist for `hi-Latn`, `hi-IN`, `mr-IN`, `ta-IN`, `en-IN`; any other language uses `en-IN`. Non-Sunday day names are not localized in v0.1.
   - Otherwise return a generic English question naming the conflicting rules, effect key and witness. (This fallback is intentionally plain; it is not localized.)
2. `interpret_answer(answer)`:
   - Normalize (NFC, casefold, collapse whitespace).
   - If any negative cue matches → `False` (desired outcome = no notification). Negative cues are checked **first**, so `"notification nahi chahiye"` and `"नहीं चाहिए"` do not flip on the positive word `chahiye`.
   - Else if any positive cue matches → `True`.
   - Else raise `ClarificationError`.
   - Cue lists are regex-based and scoped to the five demo languages; they are not a general semantic parser.
3. `resolve_from_answer`:
   - Keep the conflicting rule whose effect value is a `bool` equal to the interpreted desired value. Exactly one must match; otherwise `ClarificationError` (v0.1 only resolves notify/suppress conflicts, not tag conflicts).
   - Make that rule the preferred winner and call `resolve_conflict`.

### 5.7 Deterministic execution

For program `P`, event `e`, validated state `s`:

1. **Gate:** `Executor` runs `analyze(P)`; any conflict raises `AmbiguousProgramError` before any state evaluation or side effect. (`runtime.run` and `plan_execution` do not perform this global gate; `Executor(check_conflicts=False)` exists only for focused tests.)
2. **Firing:** rules with `rule.event == e` and `evaluate(rule.guard, s) == True`, in program order.
3. **Per effect key:** group firing rules. Take the maximum priority among them. If rules at that top priority have more than one distinct typed effect value → `AmbiguousExecutionError`. Otherwise the winner is the lexicographically smallest rule id among the top-priority rules; `winners[effect_key] = winner.id`; `effects[effect_key] = winner.effect_value`.
4. **Actions:** for each effect key in sorted order, if the winning action kind is `notify` or `add_tag`, append its action dict; `suppress_notify` adds no side-effect action. `notify` and `add_tag` winners on different effect keys can both dispatch.
5. **Receipt:** payload = `{program_fingerprint, event, state, fired_rules, winners, effects, actions, dry_run, idempotency_key}`; `receipt_id = "rcpt_" + SHA-256(canonical_json(payload))`. Same inputs ⇒ same id.
6. **Side effects:** in `Executor`, if `dry_run` is false: call `dispatcher(action, {event, receipt_id, state})` for each planned action, append receipt to `audit_log`, and remember the receipt under `idempotency_key` if provided. If `dry_run` is true: no dispatcher call, no audit entry, no idempotency storage.
7. **Replay:** for a non-dry-run with an already-stored `idempotency_key`, return the stored receipt with `replayed=True` immediately — no dispatch, no audit, no re-evaluation. Keys are caller-scoped: include tenant/entity/event/occurrence in the key; reusing a key for a different logical operation returns the original receipt.

Note: a `suppress_notify` winner still produces `effects[effect_key] = False`; that is how receipts record an explicit suppression distinct from "no rule fired" (`effects` absent).

### 5.8 Semantic diff

Preconditions: identical schemas (`SchemaMismatchError`) and no detected conflicts in either program (`ConflictedProgramError`). For each `(event, effect_key)` pair appearing in either program:

- Let values be all typed effect values for that pair in both programs; assign integer codes `1..k` to distinct typed values and `0` for "no effect".
- Encode each program's effective value as a nested `If` over priorities from lowest to highest; within a priority, rules with the same effect value are combined by `Or` of their guards; a higher priority overrides lower ones when its condition holds. (No conflicts means same-priority overlapping rules agree on value.)
- Check satisfiability of `old_expr ≠ new_expr`. If UNSAT, behaviours agree for that pair. If SAT, extract a witness with the same deterministic witness builder, then independently replay `old` and `new` through `plan_execution` on that witness to obtain `old_value` and `new_value`.
- Report one `BehavioralDiff` per differing pair. `DiffReport.equivalent` is true iff there are no differences.

---

## 6. Errors and fail-closed behaviour

| Situation | Exception | Effect |
|---|---|---|
| Invalid schema | `SchemaError` | No program constructed |
| Malformed candidate / rule / formula / action / source | `CompileError` with `diagnostics` | No partial program returned |
| Unknown/empty offline utterance, parser returns no rules | `ParseError` | No program compiled |
| Missing API key | `MissingAPIKeyError` | No network call |
| Sarvam HTTP/JSON/shape error | `SarvamError` | No candidate enters compiler |
| Answer not interpretable | `ClarificationError` | Program unchanged; re-ask |
| Resolution requested for non-conflict pair | `ResolutionError` | Program unchanged |
| Invalid state or unknown event | `StateError` | No receipt, no dispatch |
| Same-priority unresolved value clash at runtime | `AmbiguousExecutionError` | No receipt, no dispatch |
| Conflict in program passed to `Executor` | `AmbiguousProgramError` | No evaluation, no dispatch, no audit |
| Diff with different schemas / conflicted program | `SchemaMismatchError` / `ConflictedProgramError` | No diff report |
| Solver returns `unknown` when model expected | `VerificationError` | Analysis aborts |

---

## 7. Non-functional requirements for the prototype

- **Determinism:** identical inputs yield identical canonical IR, fingerprints, witnesses, receipts and explanations. (No randomness, no clock reads; integer witnesses are minimised lexicographically in sorted field order via Z3 `Optimize`, then fixed; Z3's choice among optimal ties is deterministic on the tested environment and pinned by tests, though not guaranteed across solver versions. Non-integer witness values are selected by ordered SAT probes.)
- **Offline testability:** all unit and demo tests run without network or API key.
- **No secrets in code or logs:** API key read from `SARVAM_API_KEY` or explicit argument; sent only in the `api-subscription-key` header.
- **Boundary preservation:** numeric witnesses prefer the smallest values; money-like fields in diff narratives are rendered as `₹5,001`.
- **Scoped language surfaces:** clarification templates and answer cues exist only for hi-Latn, hi-IN, mr-IN, ta-IN and en-IN; anything else falls back to English or fails closed.

---

## 8. Out of scope / future specification work

- Multi-action rules, state updates, time windows/recurrence, quantifiers over entities, aggregates (sum/overdue count), temporal properties.
- Conflict explanation for non-boolean effects (`add_tag` conflicts) and tag precedence clarification.
- Durable receipts/idempotency, concurrency and exactly-once dispatch to real sinks.
- Language-agnostic clarification generation from arbitrary witness shapes; localized day names beyond Sunday; alternative phrasings and ASR-noisy answers.
- Model confidence thresholds and human review policies.
- Authentication/authorization, tenant isolation, PII minimization in witnesses, rate limiting.
