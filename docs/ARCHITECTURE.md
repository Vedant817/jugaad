# JUGAAD Architecture (v0.1 prototype)

Status: reflects the code in `src/jugaad/` as of 2026-12-24. Offline behaviour is verified by 105 tests. The Sarvam client is written to documented contracts but has **never been called live** in this repository (no API key). The "production topology" section is a design proposal, not built.

Related: [SPEC.md](SPEC.md) (requirements and formal semantics), [IR.md](IR.md) (format), [EVALUATION.md](EVALUATION.md) (evidence).

---

## 1. Design in one sentence

JUGAAD puts a **typed compiler, an SMT solver and a deterministic runtime** between a probabilistic speech/LLM front end and any real side effect, so everyday spoken rules can be verified, clarified with a concrete counterexample, and executed with evidence.

### Trust boundaries

```text
 UNTRUSTED / PROBABILISTIC                    TRUSTED / DETERMINISTIC
 ─────────────────────────                    ─────────────────────────────────────────────
 mic / audio                                  ┌─────────────────────────────────────────┐
   │ Saaras v4 (STT, codemix)                 │  COMPILER  (compiler.py + ir.py)        │
   ▼                                          │  • schema-pinned types, operators, IDs  │
 utterance text ──► Sarvam 105B (JSON schema) │  • aggregate diagnostics, fail closed   │
   │ structured candidate rules               │  • canonicalise + fingerprint           │
   ▼                                          └───────────────────┬─────────────────────┘
 candidate JSON  ─────────────────────────────►  typed, canonical IR │
                                              ┌───────────────────▼─────────────────────┐
                                              │  VERIFIER  (verifier.py, Z3)            │
                                              │  conflicts + boundary witness           │
                                              │  dead rules + deletion-minimal core     │
                                              │  overrides, semantic diff               │
                                              └───────────────────┬─────────────────────┘
                                                                  │ clean or resolved
                                              ┌───────────────────▼─────────────────────┐
                                              │  RUNTIME  (runtime.py)                  │
                                              │  conflict gate, state validation        │
                                              │  priority resolution, dry-run, receipt  │
                                              │  idempotency, audit log, dispatcher     │
                                              └───────────────────┬─────────────────────┘
                                                                  ▼
                                                          side effects (injected sink)

 EXPLANATIONS (explanation.py): deterministic text derived only from IR + witness / receipt.
 Voice output (Bulbul v4 Flash, optional): verbalises those exact strings; invents nothing.
```

| Boundary | Rule |
|---|---|
| Speech/LLM → compiler | Never trusted. Candidate rules are data, not instructions. Anything malformed or schema-invalid raises `CompileError`; nothing partial enters the IR. |
| Compiler → verifier | The IR is typed and canonical, so Z3 encodings cannot encounter unknown fields or operators. |
| Verifier → runtime | `Executor.execute` re-runs `analyze` and refuses to execute a program with any conflict (`AmbiguousProgramError`). `plan_execution`/`run` do not apply this global gate and are lower-level building blocks. |
| Runtime → world | Side effects happen only through an injected `dispatcher`, only on non-dry-run executions, and only after the receipt is computed. |
| Evidence → language | `explain_conflict`, `clarification_question`, `explain_receipt`, `explain_diff` contain only values from the IR, solver witness or receipt. No LLM text is mixed into them. |

---

## 2. Module map

| File | Responsibility | Key symbols |
|---|---|---|
| `src/jugaad/ir.py` | Schema, formula AST, action/effect mapping, canonicalisation, semantic fingerprint | `Schema`, `FieldSpec`, `Atom`, `And`, `Or`, `Not`, `Const`, `Action`, `Rule`, `Program`, `simplify`, `semantic_fingerprint` |
| `src/jugaad/compiler.py` | Candidate JSON → typed IR with aggregated diagnostics | `compile_program`, `CompileError`, `Diagnostic`, `conjunct_texts` |
| `src/jugaad/verifier.py` | Z3 encodings and analyses | `analyze`, `Conflict`, `DeadRule`, `OverriddenRule`, `resolve_conflict`, `semantic_diff`, `BehavioralDiff` |
| `src/jugaad/runtime.py` | Deterministic evaluation and execution | `validate_state`, `evaluate`, `plan_execution`, `run`, `Executor`, `Receipt` |
| `src/jugaad/explanation.py` | Evidence-bound text surfaces and clarification | `explain_conflict`, `clarification_question`, `interpret_answer`, `resolve_from_answer`, `explain_receipt`, `explain_diff` |
| `src/jugaad/fixtures.py` | Fixture loading and validation | `load_schema`, `load_session`, `iter_sessions`, `normalize_utterance` |
| `src/jugaad/parsers.py` | Utterance → candidate rules → program | `FixtureParser`, `SarvamParser` (in `sarvam.py`), `compile_utterances`, `compile_session` |
| `src/jugaad/sarvam.py` | Sarvam HTTP client (chat, STT, TTS) + `SarvamParser` | `SarvamClient`, `SarvamError`, `MissingAPIKeyError`, `candidate_json_schema`, `SYSTEM_PROMPT` |
| `src/jugaad/demo.py` | End-to-end narrative and text renderer | `run_demo`, `render_demo` |
| `src/jugaad/cli.py` | CLI entry point (`jugaad` / `python -m jugaad.cli`) | `demo`, `sessions`, `ir`, `analyze`, `diff` |
| `fixtures/` | Prototype schema and six sessions | `schema.json`, `sessions/*.json` |
| `scripts/live_smoke.py` | Explicit live smoke script for key-holders | `--audio`, `--tts`, `--model`, `--out-dir`, `--verbose` |

Import layering: `ir` imports nothing internal; `compiler` imports `ir`; `parsers` imports `compiler`, `fixtures`, `ir`; `sarvam` imports `ir`; `verifier` and `runtime` import `ir` (and lazily import each other inside `semantic_diff` / `Executor.execute`); `explanation` imports `ir`, `runtime`, `verifier`; `demo` and `cli` sit on top. The only third-party runtime dependency is `z3-solver`.

---

## 3. End-to-end data flow

1. **Capture/parse.** Offline: `FixtureParser` normalises the utterance (NFC, collapsed whitespace, casefold) and looks up the hand-authored fixture entry, attaching `source` with `parser="fixture"` and `confidence=1.0`. Live: `SarvamParser.parse` calls `SarvamClient.parse_rules` (Sarvam 105B, JSON-schema structured output), assigns sequential IDs `R1…`, defaults priority to 0 and attaches `source` with `parser="sarvam:<model>"`, `lang=<hint or auto>`.
2. **Compile.** `compile_utterances` concatenates candidates from all utterances and calls `compile_program({"rules": combined}, schema)`. IDs must be unique across the whole session.
3. **Analyse.** `analyze(program)` returns `Analysis(conflicts, dead_rules, overridden_rules)`. `Analysis.ok` is true iff there are no conflicts and no dead rules; overridden rules are warnings.
4. **Clarify (if conflicted).** `clarification_question` turns the conflict's witness into one question. `resolve_from_answer` interprets the reply, picks the matching rule as winner and rewrites the loser guard. Caller reruns `analyze`.
5. **Execute.** `Executor.execute(program, event, state, dry_run=…, idempotency_key=…)` gates on `analyze`, plans a receipt, optionally dispatches and audits, and replays stored receipts for repeated keys.
6. **Explain.** `explain_*` functions render deterministic narratives from the same objects.

`compile_session(name)` wires steps 1–2 for a fixture session and is what the CLI commands and demo use.

---

## 4. Compiler

- Single pass over candidates, collecting diagnostics rather than stopping at the first error. Each rule is compiled independently; a rule is appended only if it introduced no new diagnostics.
- `_compile_formula` recurses with a depth counter; exceeding `MAX_FORMULA_DEPTH = 48` records `formula_too_deep` and returns `Const(False)` so the rest of the document can still be checked for diagnostics.
- Literal checks are exact: `type(value) is int` for ints (booleans rejected), `type(value) is bool` for bools, `isinstance(value, str)` for strings, and `type(value) is type(declared) and value == declared` for enum values.
- Any error raises `CompileError` with all diagnostics; no partial program escapes. See [IR.md](IR.md) §6 for the full code list.

---

## 5. Verifier internals (`verifier.py`)

### 5.1 Solver context

`_SolverContext(schema)` creates one Z3 variable per schema field, named `entity__field`:

| Schema type | Z3 sort | Domain constraints |
|---|---|---|
| `int` | `Int` | `var >= min` (if given), `var <= max` (if given) |
| `bool` | `Bool` | none |
| `str` | `String` | none |
| `enum` | `Int` for integer enums, `String` for string enums | `Or(var == v1, var == v2, …)` (or a single equality) |

`encode(formula)` maps `Const`, `Atom`, `Not`, `And`, `Or` directly. `in` becomes `Or` of equalities (empty → `False`); `not_in` is its negation (empty → `True`). All rules in a program share the same context and variables, so guards are compared over the same incoming state. `is_unsat` adds domains plus formulas to a fresh `Solver`.

Note: because strings are unbounded Z3 `String`s, formulas combining string (dis)equalities only are decidable in the supported fragment, and the code treats any solver result other than `sat`/`unsat` as `VerificationError` where a model is expected. `is_unsat` returns `True` only for `unsat` (an `unknown` is treated as "not unsatisfiable" — a conservative behavior for dead-rule/core checks, and results are covered by tests only for the supported fragment).

### 5.2 Witness extraction (`extract_witness`)

Given constraints that are SAT, `extract_witness` returns a concrete state dict for **every** schema field:

1. **Integers:** solve with Z3 `Optimize`, minimising each integer variable (added in sorted qualified-name order), after adding the domains and constraints. If `Optimize` returns something other than `sat`/`unsat` (e.g. `unknown`), fall back to a plain `Solver`; if that is also not `sat`, raise `VerificationError`. Fix every integer to its model value.
2. **Non-integers (bool, enum, string):** in schema declaration order, try candidates one at a time, each on a fresh `Solver` with the domains, original formulas and all previously fixed values:
   - bool: `False`, then `True`
   - enum: declared values in order
   - string: `PREFERRED_STRINGS = ("Kumar", "Verma", "Gupta", "Sharma", "Priya", "guest", "other")`, then probes `value_0 … value_23`, then any concrete model value as a last resort.
3. Each accepted candidate is fixed (`var == value`) before the next field is chosen, so the final state satisfies the conjunction of all original constraints — no independently chosen values that cannot coexist.

Why this shape: minimised integers put the witness on the boundary (`balance = 5001`, `hour = 0`), and preferred strings make explanations stable and readable (`Kumar`, `Sharma`). Tests cover the baseline witness, enum/`in`/`not_in`, correlated enum choices (`monday+Sharma` vs `sunday+Kumar`), and a string field whose preferred and probe values are all banned.

### 5.3 Dead rules and deletion-minimal unsat cores

For each rule, take the top-level conjuncts of the simplified guard (a single node if the guard is not an `And`). If `domains ∧ conjuncts` is UNSAT, run deletion-based minimisation:

```text
core = all conjuncts
i = 0
while i < len(core) and len(core) > 1:
    trial = core without core[i]
    if UNSAT(trial): core = trial        # conjunct i was unnecessary
    else: i += 1                          # conjunct i is needed
```

The result is a deletion-minimal unsatisfiable subset: every remaining conjunct is necessary (removing any one makes the set satisfiable). For a disjunctive guard, the "core" is the whole guard rendered as one item. Reported via `DeadRule(rule_id, unsat_core)`.

### 5.4 Conflicts

Pairwise over rules `(i < j)` with cheap pre-filters: same `event`, same `effect_key`, same `priority`, different typed effect value (`type` and `==`). Then SAT-check `domains ∧ guard_i ∧ guard_j`; if SAT, extract the witness and record `Conflict(rule_a, rule_b, event, effect_key, value_a, value_b, witness)`. Complexity is O(n²) solver calls in the worst case, with most pairs skipped by the pre-filter.

### 5.5 Overridden rules

For rule `r`, let `H` be all rules with the same event and effect key, strictly higher priority, and a different typed effect value. If `H` is non-empty and `domains ∧ r.guard ∧ ⋀_{h∈H} ¬h.guard` is UNSAT, then `r` can never win its effect: report `OverriddenRule(r.id, effect_key, tuple(h.id for h in H))`. This is all-or-nothing: partially overridden rules are not reported. Overrides are warnings and do not make `Analysis.ok` false.

### 5.6 Resolution (`resolve_conflict`)

1. Re-run `analyze(program)`; the pair `{prefer, other}` must be a currently detected conflict, otherwise `ResolutionError`.
2. `winner = program.rule(prefer_rule_id)`, `loser = program.rule(other_rule_id)`.
3. `new_guard = simplify(And((loser.guard, Not(winner.guard))))`.
4. Replace the loser with a rule having the new guard (same id, event, priority, action, source), unless the new guard simplified to `false`, in which case prune the loser. All other rules are unchanged.
5. Return a new `Program`; the caller must re-analyse because the rewrite can interact with other rules.

### 5.7 Semantic diff (`semantic_diff`)

Preconditions: identical `schema.to_dict()` and no conflicts in either program (`SchemaMismatchError`, `ConflictedProgramError`).

For each `(event, effect_key)` present in either program:

1. Collect distinct typed effect values across both programs and assign integer codes `1..k` (`0` means "no effect").
2. Encode each program's effective value as a Z3 `Int` expression: start at `0`; iterate priorities in ascending order; within a priority, group rules by typed effect value and let the group condition be `Or` of their guards; wrap with `If(group_cond, code(value), expr)`. Because both programs are conflict-free, same-priority overlapping rules always agree on value.
3. Ask for a witness to `old_expr != new_expr`. If UNSAT, behaviours agree for this pair. If SAT, extract a witness with the same deterministic `extract_witness`.
4. Independently replay the witness through `runtime.plan_execution` on both programs to fill `old_value` / `new_value` in the `BehavioralDiff` (`None` means no effect). This double-checks the symbolic encoding against the concrete evaluator.

`DiffReport.equivalent` is true iff no pair had a difference.

---

## 6. Runtime internals (`runtime.py`)

### 6.1 State validation and evaluation

`validate_state` enforces exact entity and field sets and exact types/ranges/enum membership, aggregating all problems into one `StateError`. `evaluate` implements the IR operators with type-exact equality.

### 6.2 Planning (`plan_execution`)

1. Reject unknown events (`StateError`); validate state.
2. `firing = [rule for rule in program.rules if rule.event == event and evaluate(rule.guard, clean_state)]` in program order.
3. Group firing rules by `effect_key`. For each effect key (iterated in sorted order):
   - `top_priority = max(priority)` among the group;
   - if the top-priority rules contain more than one distinct typed value → `AmbiguousExecutionError(effect_key, sorted rule ids)`;
   - else the winner is the top-priority rule with the lexicographically smallest `id` (same value, so choice is semantically irrelevant);
   - record `winners[effect_key]`, `effects[effect_key]` (including `False` for `suppress_notify`), and append an action for `notify` / `add_tag` winners only. `suppress_notify` produces no dispatcher action.
4. Build the receipt payload:

```json
{
  "program_fingerprint": "...",
  "event": "balance_updated",
  "state": {"customer": {"balance": 6000, "name": "Kumar"}, "context": {"day": "sunday", "hour": 11}},
  "fired_rules": ["R1"],
  "winners": {"notify_owner": "R1"},
  "effects": {"notify_owner": true},
  "actions": [{"kind": "notify", "target": "owner"}],
  "dry_run": false,
  "idempotency_key": "balance_updated:customer-42:2026-12-27T11:00"
}
```

`receipt_id = "rcpt_" + sha256(canonical_json(payload))`. The same payload always yields the same receipt id; `dry_run` and `idempotency_key` are part of the payload, so a dry run and a real run of the same state have different ids.

### 6.3 `Executor`

- **Conflict gate:** if `check_conflicts` (default), runs `analyze(program)` and raises `AmbiguousProgramError` if any conflict exists — before idempotency lookup, state validation or any dispatch. (Note: dead rules and overridden warnings do not block execution; only conflicts do.)
- **Idempotent replay:** if `idempotency_key` is not None, `not dry_run`, and the key was stored, immediately returns the stored receipt with `replayed=True`; no dispatch, no audit, no re-evaluation. Dry runs never consult or populate the idempotency store.
- **Real run:** computes the receipt, calls `dispatcher(action, {"event", "receipt_id", "state"})` for each action (if a dispatcher was provided), appends the receipt to `self.audit_log`, and stores it under the idempotency key if given.
- **Dry run:** computes and returns the receipt; no dispatcher call, no audit entry, no idempotency storage.
- **State:** the audit log and idempotency map are in-memory only. There is no persistence, locking, retry or outbox; a crash between dispatcher calls can lose/duplicate effects. `Executor` is a prototype seam, not a production workflow engine.
- **`run()` / `plan_execution()`:** pure planning helpers without the global conflict gate. `semantic_diff` uses `run()` for replay; tests use `Executor(check_conflicts=False)` only to exercise priority resolution on a program that would otherwise fail the gate.

---

## 7. Clarification surface (`explanation.py`)

- `clarification_question(program, conflict, lang)`:
  - If the witness has `context.day` (str), `customer.name` (str) and `customer.balance` (int), render one yes/no question using those exact values with `₹` and thousands separators, with localized "Sunday" for `hi-Latn`, `hi-IN`, `mr-IN`, `ta-IN`, `en-IN`; any unsupported `lang` falls back to `en-IN`. Non-Sunday days are rendered as the raw day string.
  - Otherwise return a generic English question naming both rules, the effect key and the witness state (`Which rule should win: R1 (...) or R2 (...)?`). This fallback is not localized and is not a substitute for a general question generator.
- `interpret_answer(answer)`:
  - Normalise with NFC, `casefold()`, collapse whitespace.
  - Negative patterns (`nahi`/`nahin`, `nako`, `mat bhej`, `venaam`/`vendam`, `don't`, `do not`, `no need`, leading `no`, `suppress`, `not`, `never`, Devanagari/Tamil negatives etc.) are checked **before** positive patterns, so phrases such as `"notification nahi chahiye"` do not flip to positive on `chahiye`.
  - Positive patterns include `haan`/`ha`, `yes`, `bhej`/`bhejo`/`bhejna`/`bhej do`, `notify`, `batao`, `chahiye`, `send`, `venum`, `vaenum`, `pannunga`, `anuppunga` and Devanagari/Tamil equivalents.
  - If nothing matches, raise `ClarificationError`; the program is unchanged and the caller should re-ask.
- `resolve_from_answer(program, conflict, answer)`:
  - Interpret desired notify value; among the two conflict rules, select those whose `value` is a `bool` equal to the desired value. Exactly one must match (v0.1 only resolves `notify` vs `suppress_notify` conflicts). Call `resolve_conflict` with that rule as winner; return `(new_program, preferred_rule_id)`.
- Other explainers: `explain_conflict` (rules, guards, witness), `explain_receipt` (event/state, active guards, winners/outcomes, planned vs delivered actions, receipt id, replay note), `explain_diff` (event/effect key, old/new outcome, smallest witness with ₹ formatting for money-like int fields `balance`, `amount`, `price`, `total`).
- `render_state_human` differs from `render_state` only in money formatting; conflict explanations use `render_state` (plain integers) while the demo's diff narrative uses `render_state_human`.

---

## 8. Sarvam integration (`sarvam.py`)

Derived from `docs.sarvam.ai` pages fetched 2026-12-24 (sources `[S25]`–`[S29]`). **No live call has been made.**

| Function | Endpoint | Model | Request essentials |
|---|---|---|---|
| `parse_rules` | `POST {base}/v2/chat/completions` | `sarvam-105b` (default) | `messages=[system, user]`; `response_format={"type":"json_schema","json_schema":{"name":"jugaad_rules","description":…,"strict":true,"schema":candidate_json_schema(schema)}}` |
| `transcribe` | `POST {base}/speech-to-text` | `saaras:v4` (default) | multipart: fields `model`, `mode` (default `codemix`), `language_code` (default `unknown`), file part `file` with guessed MIME type |
| `synthesize` | `POST {base}/text-to-speech` | `bulbul:v4-flash` (default) | JSON `model`, `text`, `language_code`, `speaker`; decodes `audios[0]` from base64 to bytes |

Details:

- **Auth:** `api-subscription-key: <key>` header on every request; key resolved from the constructor argument or `SARVAM_API_KEY`; missing key raises `MissingAPIKeyError` before any network call.
- **Base URL:** `https://api.sarvam.ai` by default; `SarvamClient(api_key=…, base_url=…, timeout=90.0)`.
- **System prompt:** built by `SYSTEM_PROMPT.replace("<<SCHEMA_JSON>>", json.dumps(schema.to_dict(), …))` — `.replace` is used deliberately because JSON braces are not format placeholders. It gives the model the schema, the rule grammar, default interpretations (e.g. "mujhe bata dena" → `notify(owner)`; exception → `customer.name != "Sharma"`; default event `balance_updated`) and instructs it to omit anything it cannot express. The JSON schema shape-validates output; the compiler validates semantics.
- **Structured output:** `candidate_json_schema(schema)` is a JSON Schema with `additionalProperties: false`, `$defs` for `formula`, `action`, `rule`; events enum from schema. It constrains shape and operators but intentionally leaves fields as strings — field existence and typing are enforced by the compiler, not the prompt.
- **Response handling:** requires `choices[0].message.content` to be a string, parses it as JSON, requires `{"rules": [...]}` and returns the list. Any violation raises `SarvamError`. HTTP errors include status and up to 500 characters of detail; URL errors are wrapped in `SarvamError`. There are no retries or rate-limit handling in the client.
- **`SarvamParser`:** wraps the client; `name = "sarvam:<model>"`; assigns `R1, R2, …` sequentially across calls on the same parser instance, defaults `priority` to 0, sets `source = {utterance, lang: lang_hint or "auto", parser: self.name}`. It raises `SarvamError` if a raw rule is not a dict.
- **Speakers:** defaults per language in `DEFAULT_SPEAKERS`: `hi-IN → kavya_hi_conversational`, `mr-IN → ishita_mr_conversational`, `ta-IN → thenmozhi_ta_customer`, `en-IN → simran_en_customer`; unknown languages without an explicit `speaker` raise `ValueError`.
- **Tested with stubs:** request shape, schema shape, prompt rendering, malformed output failure, sequential IDs/provenance, multipart layout, base64 decode, missing key, speaker handling (`tests/test_sarvam.py`). **Not tested:** any real network behavior, actual structured-output adherence, accuracy, latency, limits or audio quality.

`scripts/live_smoke.py` makes the live check explicit on day 1: it requires `SARVAM_API_KEY`, calls `SarvamParser` on two Hinglish utterances, compiles and analyses, optionally transcribes `--audio` and synthesizes a short summary WAV with `--tts`. Without a key it prints `SKIPPED` and exits 2 without network calls.

---

## 9. Params, determinism and error model

- **No randomness, no clock reads, no hidden global state** on the offline path. Dict/set iteration that affects output is sorted (effects by key, winners by rule id, formulas by canonical JSON, entities/fields by schema or sorted name).
- **Z3 determinism:** witnesses depend on Z3 `Optimize`/`Solver` model choices; integers are minimised and then fixed, and non-integers are chosen deterministically via ordered SAT probes, so the human-readable witness is stable on the test environment. Stability across Z3 versions is not guaranteed; tests pin expected witnesses for the shipped fixtures.
- **Errors are exceptions, not silent defaults:** `SchemaError`, `FormulaSyntaxError`, `CompileError`, `ParseError`, `MissingAPIKeyError`, `SarvamError`, `ClarificationError`, `ResolutionError`, `StateError`, `AmbiguousExecutionError`, `AmbiguousProgramError`, `SchemaMismatchError`, `ConflictedProgramError`, `VerificationError`.

---

## 10. Design decisions and trade-offs

| Decision | Why | Cost / limit |
|---|---|---|
| Small typed ECA IR instead of open-ended workflow JSON | Makes SMT encodings exact, compiler simple, runtime deterministic, witnesses meaningful | Cannot express multi-action rules, timers, loops, aggregates yet |
| Same priority + overlapping guards + different values = conflict, never implicit "last rule wins" | Silent ambiguity is the failure mode we exist to remove; priorities are the explicit override mechanism | Users/models must assign priorities for intended precedence; the baseline deliberately conflicts to demonstrate clarification |
| LLM proposes, compiler decides, solver proves, runtime executes | LLM failure becomes a compile error or an untrusted-but-checked candidate, never an unchecked side effect | Extraction recall depends on model/prompt; compiler rejects unsupported phrasing |
| Fingerprint excludes IDs, order, provenance, language, parser | "Write in Hindi, edit in Marathi, run in Tamil" is a first-class property | Fingerprint is not a complete program identity (schema excluded; two different schemas could share a rule hash) |
| Deterministic witness selection with boundary ints and preferred strings | Explanations are concrete, readable and testable; boundary values make questions obviously relevant | One witness per conflict; if it is not the most natural example for the user, the question is still valid but may feel arbitrary. No alternate witness selection yet |
| Clarification templates only for the demo witness shape, English generic fallback | Keeps v0.1 honest; no ML NLG claim | Not general localized NLG; non-demo shapes are English-only |
| Negative-first regex cues for answers | Avoids the common "nahi chahiye" → positive bug; deterministic and inspectable | Narrow vocabulary; mixed/ambiguous answers fail closed and require re-asking |
| Receipt computed before dispatch, content-addressed over full payload | Reproducible audit evidence; testable idempotence | Payload includes full state, which may contain PII; idempotency is in-memory only |
| `Executor` gates on `analyze` every call | Fail-closed even if a caller skipped verification earlier | Re-solves on every execution; acceptable for prototype sizes, needs caching/incremental analysis in production |
| Stdlib `urllib` client instead of SDK | Zero extra dependency for the prototype; transparent request shapes | Manual multipart/retry/rate-limit handling; not production-hardened |

---

## 11. Security, privacy and safety notes

**Implemented in the prototype**

- No secrets in code, fixtures or logs; API key only from `SARVAM_API_KEY` or constructor; `.env` is git-ignored.
- Strict candidate validation: unknown keys rejected at candidate, rule, action, source, formula and action levels; bounded rule IDs/tags; formula depth limit; no code evaluation, `eval`, templates from model output or dynamic dispatch.
- State validation and event whitelist before any evaluation; conflict gate before any execution.
- Side effects only via injected dispatcher; dry-run never dispatches; replay never re-dispatches.
- Explanations contain only structured values (no model-authored prose).

**Not implemented — required before handling real customer data**

- **PII:** receipts and audit logs store the full state and witness strings; witness names are synthetic preferred strings (not real customer names), but real states may contain PII. Needs minimisation, redaction, retention limits, encryption at rest and access control.
- **Prompt injection:** the utterance is embedded in a user message and the model output is constrained by JSON schema + compiler, so an injected "ignore schema" instruction can at worst produce candidates that fail compile. However, indirect prompt injection via retrieved context is out of scope because there is no retrieval; this must be revisited if knowledge/RAG is added.
- **Auth/tenancy:** no authentication, tenant isolation, rate limiting, quotas or request signing. Idempotency keys are caller-scoped by convention only.
- **Transport/retries:** no retry/backoff/circuit breaker for Sarvam calls; secrets are sent in a header over HTTPS to the configured base URL (base URL can be overridden for testing; keep it trusted).
- **Solver DoS:** formula depth is bounded, but rule count and string operations are not; untrusted large programs need size limits and solver timeouts in a service.
- **Concurrency/durability:** in-memory idempotency and audit are not safe across threads/processes or restarts.

---

## 12. Performance characteristics (not benchmarked)

- **Compile/fingerprint:** linear in rule size; microseconds-to-milliseconds for demo fixtures.
- **Analyze:** dead-rule check per rule (1 + up to #conjuncts SAT calls), conflicts O(n²) with pre-filters (SAT + witness only on candidate pairs), overrides O(n²) lookups. With a few rules this is negligible; with hundreds of rules, pairwise SAT queries and witness extraction would need grouping by `(event, effect_key, priority)` and incremental caching.
- **Semantic diff:** one SAT + witness + two concrete replays per `(event, effect_key)` pair.
- **No benchmarks or load tests have been run**, and no latency numbers for Sarvam APIs are known (never called live). Day-1 live smoke should measure and record them.

---

## 13. Production topology (proposal — not built)

```text
 phone / WhatsApp / web mic
        │ audio
        ▼
 Sarvam Voice Agent (or direct Saaras v4 STT)
        │ transcript + language hint            tools / webhooks
        ▼                                         │
 Sarvam 105B (extract candidates)  ───────────────┘  (agent calls JUGAAD HTTP tools)
        │ candidate JSON
        ▼
 ┌──────────────────────────── JUGAAD service ────────────────────────────┐
 │ POST /compile   utterance(s) → SarvamParser → compile → IR + diagnostics│
 │ POST /analyze   program → Z3 analysis (timeouts, caching by fingerprint)│
 │ POST /clarify   program + conflict + answer → rewrite → re-analyze      │
 │ POST /execute   fingerprint + event + state + idempotency key           │
 │                 → durable idempotency store (unique key constraint)     │
 │                 → transaction/outbox → dispatcher workers → sinks       │
 │                 → durable receipt + audit log                           │
 │ POST /explain   receipt id → deterministic explanation (no LLM)         │
 └────────────────────────────────────────────────────────────────────────┘
        │ deterministic strings
        ▼
 Bulbul v4 Flash TTS (speak the question / receipt narrative verbatim)
```

Recommended production steps, in order:

1. **Durable store** (e.g. SQLite for a hackathon demo; Postgres in production) with `UNIQUE(idempotency_key)` and an outbox so dispatch and audit commit atomically. Record dispatcher attempts and outcomes.
2. **HTTP service** with strict request limits, per-tenant auth, request ids, structured logs (no keys, PII-redacted), solver timeouts, and cached analysis keyed by `semantic_fingerprint`.
3. **Voice loop:** Sarvam Voice Agent tools (`/verify`, `/execute`, `/explain`) or a direct pipeline: Saaras v4 `codemix` → 105B extraction → compile/analyze → clarify with TTS → re-verify → execute → TTS receipt. Keep the agent as orchestrator only; it must never execute rules itself.
4. **Real sinks:** notification service, WhatsApp/SMS/email adapters, tags in a CRM/store; each sink idempotent by `(receipt_id, action index)`.
5. **Evaluation + telemetry:** extraction accuracy per language, compile-failure reasons, clarification selection accuracy, live latency, solver time, dispatch failures.
6. **Language coverage:** broaden localized question generation beyond the shopkeeper witness shape (templates or constrained generation verified against the witness), validate ASR-noisy answers, and consider `sarvam-105b-conversations` for lower-latency dialogue.

---

## 14. Known architectural limits (summary)

- Offline `FixtureParser` is an oracle lookup table, not an NL parser; all four-language equivalence evidence uses hand-authored fixtures.
- The prototype's question shape is tied to `customer.balance`, `customer.name`, `context.day`; other witnesses get English fallback.
- Clarification answers are regex-interpreted; only boolean notify/suppress conflicts are resolvable.
- Pairwise conflicts only; no multi-rule interaction analysis beyond overrides/dead rules; no temporal properties.
- In-memory runtime state; no durable receipts/outbox; no auth.
- The live Sarvam path is unexecuted.
- This document describes v0.1; every future change to semantics should update [SPEC.md](SPEC.md) and [EVALUATION.md](EVALUATION.md).
