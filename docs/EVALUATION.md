# JUGAAD Evaluation and Evidence (v0.1 prototype)

Last updated: 2026-12-24.  
Scope: the offline prototype in this repository. **No live Sarvam API call has been made and no audio device/telephony path has been exercised.** This file separates what is proven from what is merely designed or claimed.

Related: [SPEC.md](SPEC.md) (requirements), [ARCHITECTURE.md](ARCHITECTURE.md) (mechanisms), [HACKATHON_PLAN.md](HACKATHON_PLAN.md) (what to measure next).

---

## 1. Evidence classes

| Class | Meaning | Status in this repo |
|---|---|---|
| A. Repository / runtime evidence | Reproducible locally with code and tests in this repo, no network | **Present and passing**: 105 unit/integration tests; CLI demo; fixture IR/analysis/diff |
| B. External-service evidence | Real calls to Sarvam APIs (105B, Saaras v4, Bulbul v4 Flash) | **Absent**: no `SARVAM_API_KEY` in the build environment; live path is stub-tested only |
| C. Physical-device / voice evidence | Real microphone, speakers, telephony, Voice Agent calls | **Absent**: not started |
| D. Research evidence | Literature and vendor documentation search as of 2026-12-24 | **Present**: see [research/](../research/README.md); desk research, not a legal novelty search |
| E. User / market evidence | Real shopkeepers/operators using it | **Absent**: no user study yet |

Every claim below should be read against its class. In particular, "all tests pass" is class A only.

---

## 2. How to reproduce the measurement

Prerequisites: Python ≥ 3.10 with `z3-solver>=4.13` installed (this build used Python 3.14.10 and z3-solver 5.5.0 on Windows, via `./.venv`). No API key, no network.

```bash
# from the repo root
./.venv/Scripts/python -m unittest discover -s tests
./.venv/Scripts/python -m unittest discover -s tests -v      # per-test names
./.venv/Scripts/python -m jugaad.cli demo                   # text narrative
./.venv/Scripts/python -m jugaad.cli demo --json            # structured report
./.venv/Scripts/python -m jugaad.cli analyze hinglish_session
./.venv/Scripts/python -m jugaad.cli diff hinglish_resolved_5000 marathi_edit_resolved_8000
```

Recorded output of the demo at this revision: [examples/demo-output.txt](../examples/demo-output.txt) and [examples/demo-output.json](../examples/demo-output.json). (`examples/` is generated, not hand-written; regenerate after code changes.)

Latest recorded test result:

```text
$ ./.venv/Scripts/python -m unittest discover -s tests
.........................................................................................................
----------------------------------------------------------------------
Ran 105 tests in 3.461s

OK
```

(Run time depends on machine load; the count and result are the gate. `tests/test_sarvam.py` uses stubbed transports and makes no network calls.)

---

## 3. What is verified (class A) — claim → evidence matrix

### 3.1 Language-invariant semantic identity

**Claim:** the same rule set compiled from four language sessions (Hinglish, Hindi, Marathi, Tamil-English mix) yields one semantic fingerprint; IDs, order, provenance, language and parser are excluded.

**Evidence:** `tests/test_parsers.py` (`SessionCompilationTests.test_four_language_sessions_share_one_semantic_fingerprint`), `tests/test_ir.py` (`ActionAndProgramTests.test_fingerprint_ignores_ids_order_and_provenance`), demo §1, `examples/demo-output.json` → `languages`.

| Session | Language | Fingerprint |
|---|---|---|
| `hinglish_session` | `hi-Latn` | `77fd09e2e794ae6ebd7645dc2be8f00ff6d9384ab4a42b065d155fd2a4e796e9` |
| `hindi_session` | `hi-IN` | `77fd09e2e794ae6ebd7645dc2be8f00ff6d9384ab4a42b065d155fd2a4e796e9` |
| `marathi_session` | `mr-IN` | `77fd09e2e794ae6ebd7645dc2be8f00ff6d9384ab4a42b065d155fd2a4e796e9` |
| `tamil_session` | `ta-IN` | `77fd09e2e794ae6ebd7645dc2be8f00ff6d9384ab4a42b065d155fd2a4e796e9` |

**Caveat (important):** all four sessions are **hand-authored fixtures** parsed by `FixtureParser`, which is a lookup oracle. This proves the IR/canonicalisation/fingerprint pipeline is language-invariant on these inputs. It does **not** prove that live Sarvam 105B extraction generalizes across phrasing, dialects or accents. See section 5.

### 3.2 Schema validation and fail-closed compilation

**Claim:** malformed schemas and candidate rules are rejected with aggregated diagnostics and no partial program is returned.

**Evidence:** `tests/test_ir.py` (schema errors, field lookup, canonicalisation, fingerprint, actions) and `tests/test_compiler.py` (candidate structure, rule IDs/events/priorities, formulas, depth limit, actions, source, diagnostic aggregation, no partial rules). Representative enforced checks: unknown top-level/rule/action/source keys; type-exact literals (bool is not int); ordering operators only on int; enum membership; action/target/tag whitelist; required `when`; unique rule IDs; formula depth ≤ 48.

### 3.3 Conflict detection with a concrete boundary witness

**Claim:** for the baseline Hinglish policy, `analyze` finds exactly one conflict (R1 vs R2 on `balance_updated`/`notify_owner`, same priority 0, values `true` vs `false`) and a satisfiable boundary witness:

```text
customer = {balance: 5001, name: "Kumar"}
context  = {day: "sunday", hour: 0}
```

**Evidence:** `tests/test_verifier.py::test_baseline_has_exactly_one_conflict_with_boundary_witness`, plus tests that different priority/effect/event, disjoint guards and enum restrictions do not create false conflicts; tests for correlated non-numeric witness choices (making sure the witness is a real joint model) and string fallback when preferred/probe strings are all banned; empty `in` set UNSAT handling.

**Boundary:** minimised integer fields make the witness lie on the boundary (`5001`, `hour=0`). Non-integer choices use deterministic preferred candidates in schema order, each checked for SAT with previously fixed values.

### 3.4 Dead rules with a deletion-minimal unsat core; overridden rules

**Claim:** a rule whose guard is unsatisfiable under schema domains is reported with a deletion-minimal subset of its top-level conjuncts; a rule that can never win against strictly higher-priority rules is reported as a warning.

**Evidence:** `tests/test_verifier.py::test_dead_rule_gets_deletion_minimal_unsat_core`, `test_constant_false_guard_is_dead`, `test_schema_bounds_make_guards_dead`, `test_rule_always_overridden_by_higher_priority_is_reported`, `test_partially_overridden_rule_is_not_reported`.

### 3.5 Conflict resolution by IR rewrite

**Claim:** choosing a winner rewrites the loser's guard to `loser_guard AND NOT(winner_guard)`, preserves id/priority/action/source, prunes the loser if unreachable, and removes the conflict; choosing either side verifies.

**Evidence:** `tests/test_verifier.py::ResolutionTests`: prefer-notify matches the hand-resolved fixture fingerprint `cce67e2b7e1cf42a03692757ea9244802a6d43477d0cdb35d80a15bcf13df505`; prefer-suppress rewrites R1 to `(customer.balance > 5000 and customer.name != 'Sharma' and not (context.day == 'sunday'))`; pruning when the loser becomes unreachable; error for non-conflict pairs; provenance preserved. Demo §3–4 shows `reanalyzed: {ok: true, conflicts: [], dead_rules: [], overridden_rules: []}`, `matches_resolved_fixture: true`, `alternative_prefer_suppress_ok: true`.

### 3.6 Counterexample-guided clarification surfaces

**Claim:** the solver witness is turned into one question in hi-Latn, hi-IN, mr-IN, ta-IN (and en-IN via fallback/English template); answers are interpreted negative-first; unreadable answers fail without modifying the program.

**Evidence:** `tests/test_explanation.py` (positive, negative and unreadable answer cases in Hinglish/Hindi/Marathi/Tamil-English/English, including negative-cue precedence; localized questions contain `₹5,001`, `Kumar`, localized Sunday; unsupported language falls back to English; yes → notify rule, no → suppress rule; unreadable answer leaves the program unchanged). Recorded questions:

| Language | Question |
|---|---|
| `hi-Latn` | Agar Sunday ho aur Kumar ji ka udhaar ₹5,001 ho, toh kya aapko notification chahiye? |
| `hi-IN` | अगर रविवार हो और Kumar जी का उधार ₹5,001 हो, तो क्या आपको सूचना चाहिए? |
| `mr-IN` | जर रविवार असेल आणि Kumar यांचे उधार ₹5,001 असेल, तर तुम्हाला सूचना हवी का? |
| `ta-IN` | Sunday annaikku Kumar-oda udhaar ₹5,001 irundha, ungalukku notification venuma? |

**Caveats:** templates cover only the witness shape `context.day` (str), `customer.name` (str), `customer.balance` (int); other shapes return a plain English generic question. Answer interpretation is a regex cue list, not general NLU; only boolean notify/suppress conflicts are resolvable (`ClarificationError` otherwise). Only Sunday is localized among day names.

### 3.7 Deterministic execution, dry-run, idempotency, receipts

**Claim:** execution is deterministic over validated states with priority resolution; `Executor` fails closed on conflicted programs; dry-run has no side effects or audit; replay with the same idempotency key returns the stored receipt marked `replayed=True` without dispatching again; receipts are content-addressed.

**Evidence:** `tests/test_runtime.py` (validation errors aggregated; all operators/connectives; closed/open boundaries at 5000/5001; ambiguous plan-time error; unknown event; content-addressed receipt; `Executor` refuses conflicted program; dry-run plans without effects; real execution dispatches and audits; idempotent replay not dispatched twice; suppressed rule dispatches nothing; `add_tag` and `notify(customer)`; priority resolves different values; `run()` bypasses the conflict gate).

Recorded demo execution summary (`examples/demo-output.json`):

| Scenario | Receipt | `dry_run` | `replayed` | `fired_rules` | `effects` | `actions` |
|---|---|---|---|---|---|---|
| Sunday, Kumar, 6000, dry-run | `rcpt_0a8b60a44b63a4ec92265da162a858a22deee6fe528fe45cec01b52af1871335` | true | false | R1 | `notify_owner: true` | `notify(owner)` |
| Sunday, Kumar, 6000, execute | `rcpt_8e8f8a8baf8fb221d66b8d0cba07379665f3b1e4efb17eaf0a39dc99b1e9979a` | false | false | R1 | `notify_owner: true` | `notify(owner)` |
| same idempotency key again | same `rcpt_8e8f…` | false | **true** | R1 | `notify_owner: true` | `notify(owner)` (not re-dispatched) |
| Monday, Kumar, 5001 | `rcpt_02752f080e55c0a5399cc0e3c128e3e247bfa19b5638c2e253a34680091d86fd` | false | false | R1 | `notify_owner: true` | `notify(owner)` |
| Monday, Kumar, 5000 | `rcpt_05ef7098870bd0c4a6457040533509343130d71562267cc5b0f39f38f41b493e` | false | false | — | none | none |
| Sunday, Sharma, 6000 | `rcpt_29428485618dacc2afa31452a9f9c141acc2ca7cfed2d3f7847da99554e93c25` | false | false | R2 | `notify_owner: false` | none |

Delivered side effects: **2** (Sunday/Kumar/6000 and Monday/Kumar/5001). Audit log entries: **4** (dry-run excluded; replay does not add an entry). The 5th real execution (Sunday/Sharma) fires R2 but its `suppress_notify` winner adds no dispatcher action.

**Caveats:** state, audit log and idempotency map are in-memory only; dispatcher is an injected callback; no concurrency/durability/exactly-once guarantees across crashes; `suppress_notify` produces effect `false` with no action.

### 3.8 Semantic diff with counterexample and runtime replay

**Claim:** two conflict-free programs with the same schema are proven equivalent or a smallest counterexample is produced per differing `(event, effect_key)` and replayed through the runtime.

**Evidence:** `tests/test_verifier.py::SemanticDiffTests`: resolved policies across languages are equivalent; raising the threshold 5000 → 8000 in a Marathi edit produces exactly one difference with witness `{customer: {balance: 5001, name: "Kumar"}, context: {day: "monday", hour: 0}}`, old value `true` (`notify(owner)`), new value `null`/no effect; mismatched schemas raise `SchemaMismatchError`; conflicted programs raise `ConflictedProgramError`; diff ignores rule IDs. Demo §6 explanation:

```text
Behaviour differs on balance_updated for notify_owner: old gives notify(owner), new gives no effect.
Smallest witness: context.day='monday', context.hour=0, customer.balance=₹5,001, customer.name='Kumar'.
```

### 3.9 CLI, demo and error surfaces

**Evidence:** `tests/test_demo.py` (all six sections of the demo report and rendered text evidence; `cli demo --json`; CLI `sessions`, `ir`, `analyze`, `diff` via subprocess). `tests/test_parsers.py` (session discovery/integrity/error handling; normalization; provenance; unknown utterance fails actionably; parser-level composition/duplicate IDs; fixture overrides). End-to-end report is covered; the CLI was also run manually to generate `examples/demo-output.{txt,json}`.

### 3.10 Sarvam client contract (stubbed only)

**Claim (limited):** the client builds the documented request shapes, fails cleanly without a key, rejects malformed model output, assigns sequential IDs/provenance, creates the multipart STT body, and decodes base64 TTS audio.

**Evidence:** `tests/test_sarvam.py` (10 tests, stubbed transport): JSON schema shape, prompt message rendering, missing key raises, explicit key overrides env, chat request shape/parsing, malformed outputs fail closed, sequential IDs + sources + validation, TTS request + decode, speaker handling/errors, STT multipart contract. `scripts/live_smoke.py --help` and the no-key path (exit 2, `SKIPPED: SARVAM_API_KEY is not set…`, no network) were executed.

**These are class A tests against a stub — not class B evidence.** Live request/response compatibility is unverified.

---

## 4. Test inventory (105 tests)

| File | Tests | Primary coverage |
|---|---:|---|
| `tests/test_ir.py` | 10 | Schema parsing/errors, field lookup, canonicalisation, formula keys, actions/effects, fingerprint ignores IDs/order/provenance, program lookup/serialisation |
| `tests/test_compiler.py` | 10 | Fixture compile, candidate/rule/formula/action/source validation, aggregated diagnostics, no partial rules |
| `tests/test_verifier.py` | 21 | Baseline conflict + witness, non-conflicts, enums/sets, correlated witness choices, string fallback, conflict resolution (both directions, prune, errors, provenance), dead rules + minimal cores, overrides, semantic diff equivalence/counterexample/preconditions |
| `tests/test_runtime.py` | 19 | State validation, operators, boundary values, plan-time ambiguity, receipt content addressing, Executor conflict gate, dry-run, dispatch/audit, idempotency replay, tag/target actions, priority resolution |
| `tests/test_explanation.py` | 15 | Positive/negative/unreadable answers, negative-first precedence, localized questions with witness numbers, English fallback, resolve-from-answer both ways, error leaves program unchanged, formula/state renderers, conflict/receipt/diff narratives |
| `tests/test_parsers.py` | 13 | Session discovery/integrity, loader validation, normalisation, fixture parse + provenance, language-hint narrowing, unknown-utterance error, composition/duplicates, empty parser output, four-language fingerprint, resolved vs baseline |
| `tests/test_sarvam.py` | 10 | Stubbed client contracts: JSON schema, messages, key handling, chat request/parse, malformed output, sequential IDs/provenance, TTS, STT multipart |
| `tests/test_demo.py` | 7 | Demo report sections (languages, conflict/clarification, execution scenarios, diff), rendered text evidence, CLI JSON and subcommands |
| **Total** | **105** | |

---

## 5. What is NOT proven (and must not be claimed)

| Unproven claim | Why it is unproven | Earliest experiment |
|---|---|---|
| Live Sarvam 105B produces schema-valid, semantically correct candidates | Client never called live; no real structured-output adherence, accuracy or latency data | `scripts/live_smoke.py --verbose`; Day 1 extraction evaluation |
| Saaras v4 codemix STT accurately transcribes Hinglish/Hindi/Marathi/Tamil shopkeeper utterances | Never called live; no audio eval set | Record 10–20 clips; compare transcripts |
| Bulbul v4 Flash speaks natural, intelligible localized questions with the chosen speakers | Never called live; speakers only from docs; no listening test | `scripts/live_smoke.py --tts`, then browser playback |
| Generalization to unseen phrasing or new domains | `FixtureParser` is an oracle; only 6 hand-authored session files; no live-derived rules in fixture set | Live evaluation on dev/held-out utterances |
| The question template works beyond the demo witness shape or languages beyond four + English | Code explicitly limits templates and cue lists; generic fallback is English | Add witness shapes + tests; evaluate with users |
| Clarification answers survive real ASR noise/mixing | Only 26 text answer cases from a hand-written cue list | Spoken-answer variants through STT |
| Performance at scale / latency | No benchmarks beyond fixture runs; no live API timings | Synthetic rule-count timings; live timing instrumentation |
| Durable, concurrent, exactly-once execution | In-memory idempotency/audit; no DB, locks, outbox, retries | SQLite/Postgres outbox + crash tests |
| Security/privacy fitness for real customer data | No auth/tenancy/PII redaction; receipts store full state | Threat model + auth + redaction + review |
| Market demand / user value | No user study or pilot | 5–10 shopkeeper interviews + task-time measurements |
| Legal novelty or freedom to operate | Desk literature search only; no patent search or legal review | Professional prior-art/patent search |

**Oracle warning:** the four-language fingerprint and the resolved-fixture hash equality are strong tests of the compiler, canonicaliser, solver rewrite and runtime pipeline *given hand-authored candidate rules*. They are not evidence about natural-language understanding. The demo script and README must state this distinction.

---

## 6. Threats to validity in the current tests

- **Construct validity:** `FixtureParser` entries share the same candidate rule shapes used elsewhere; tests may over-fit the shopkeeper schema and witness shape. Mitigation: `test_ir`/`test_compiler`/`test_runtime`/`test_verifier` add synthetic schemas, enums, bools and integer-enum cases.
- **Solver oracle risk:** verification tests compare against expected values hand-computed by the author, not against an independent second solver. Planned mitigation: brute-force enumeration agreement on small bounded domains (see next experiments).
- **Determinism tied to Z3 version:** witness tests pin values produced with z3-solver 5.5.0; other versions could pick a different optimal integer or model. The algorithm remains deterministic in shape, but pinned expectations may need review on upgrade.
- **No property-based/fuzz tests** yet; no coverage measurement yet; error paths are tested by curated cases.
- **Template tests** assert substrings (`₹5,001`, `Kumar`, localized Sunday) not full sentence quality or native-speaker naturalness.
- **Runtime tests** cover single-threaded in-memory semantics only; no crash/concurrency simulation.
- **Demo tests** assert the exact narrative used for presentation; they ensure consistency of evidence, not external correctness.

---

## 7. Next experiments (prioritised)

1. **Live smoke (Day 1, blocking):** run `scripts/live_smoke.py --verbose` with a real key; record raw candidates, compile diagnostics, HTTP errors and latency. Do not modify fixtures to make live outputs pass — keep them as held-out inputs.
2. **Extraction evaluation:** 40 utterances across Hinglish, Hindi, Marathi, Tamil-English and English (20 dev / 20 held-out, including 5 deliberately out-of-scope). Metrics: JSON parse success, compile pass rate, semantic-set match vs golden IR (fingerprint), per-field accuracy, diagnostic histogram, latency p50/p95. Publish per-language and overall numbers, including failures.
3. **Independent solver cross-check:** for small schemas/domains, compare `analyze`/`semantic_diff`/dead-rule results against brute-force enumeration of all states; property-test random rule sets for conflict/dead-rule/diff agreement. This would catch encoding bugs and witness inconsistencies.
4. **Clarification robustness:** generate 20+ paraphrase/spoken-style answers per language for the demo question; test `interpret_answer` and `resolve_from_answer`; track false positives (dangerous: selecting the wrong rule) separately from rejections (safe: re-ask). Prefer rejection over guessing.
5. **Voice round trip:** measure STT WER-type errors on 10–20 clips and end-to-end latency (STT → extraction → compile → analyze → TTS); record Bulbul voice samples for naturalness review by native speakers.
6. **Seeded rule-set benchmark:** 20–30 curated multi-rule programs with known conflicts/dead rules/overrides/equivalences; measure detection accuracy and solver time at 10/25/50 rules.
7. **Durability and crash tests** once SQLite outbox is added: kill between receipt insert and dispatch; verify replay/recovery does not double-notify.
8. **User study:** 5–10 shopkeepers/operators speak 3 rules each; measure task completion, number of clarification questions, trust rating, and time vs manual setup. Consent and PII handling required.

---

## 8. Bottom line

For v0.1 we can defend these statements:

- A working, tested **offline** spoken-rule compiler/verifier/runtime pipeline exists and is reproducible from this repo.
- It demonstrates, with deterministic evidence, language-invariant semantic hashing, SMT conflict witnesses, witness-driven clarification rewriting, deterministic execution with receipts/idempotency, and counterexample-carrying semantic diff.
- Every individual engineering mechanism is exercised by at least one test, and the end-to-end narrative is asserted by `tests/test_demo.py`.

We cannot yet defend statements about live Sarvam accuracy/latency, general natural-language coverage, production durability/security, user demand, or legal novelty. Those are the explicit work items above.
