# JUGAAD Evaluation and Evidence (v0.1 prototype)

Last updated: 2026-12-26 (added seeded benchmark — accuracy vs brute-force oracle + solver scaling — in §3.19, P2-10; measured line coverage over the fast suite in §3.18, P2-13; frozen live dev + first heldout JSON evidence and 3/3 synthetic voice acceptance passes in §3.16; earlier intermediate snapshot preserved in §3.15).

Scope: the offline prototype, earlier intermediate dev snapshot (§3.15), and frozen live dev + first heldout snapshot (§3.16). **No human-speech benchmark, demo video, or external notification delivery proof exists.** This file separates what is proven from what is merely designed or claimed.

Related: [JUDGE_BRIEF.md](JUDGE_BRIEF.md) (pitch & walkthrough), [SPEC.md](SPEC.md) (requirements), [ARCHITECTURE.md](ARCHITECTURE.md) (mechanisms), [HACKATHON_PLAN.md](HACKATHON_PLAN.md) (what to measure next).

---

## 1. Evidence classes

| Class | Meaning | Status in this repo |
|---|---|---|
| A. Repository / runtime evidence | Reproducible locally with code and tests in this repo, no network | **Present and passing**: dated 123-test snapshot in [BUILD_LOG.md](BUILD_LOG.md) prior to `test_eval_metrics.py`, `test_ui.py`, and `test_voice_acceptance.py` (run `discover -s tests` for current total); CLI demo; fixture IR/analysis/diff; eval-set golden self-check |
| B. External-service evidence | Real calls to Sarvam APIs (`sarvam-105b-conversations`, Saaras v4, Bulbul v4 Flash) | **Present (synthetic dev + first heldout, 2026-12-25)**: see §3.16 (frozen JSON in `docs/evidence/`; prior intermediate snapshot preserved in §3.15). Threshold guard is narrow (digits + simple word-numbers; abstains otherwise) |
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

Recorded test snapshot (2026-12-25, prior to adding `test_eval_metrics.py`, `test_ui.py`, and `test_voice_acceptance.py`):

```text
$ ./.venv/Scripts/python -m unittest discover -s tests
----------------------------------------------------------------------
Ran 123 tests

OK
```

(Run time depends on machine load; the count and result are the gate. `tests/test_sarvam.py` uses stubbed transports and makes no network calls; `tests/test_service.py` binds a loopback-only ephemeral port.)

Additional offline gates (2026-12-25):

```bash
./.venv/Scripts/python scripts/bench_bruteforce.py --programs 40   # 0 mismatches vs enumeration; analyze timings
./.venv/Scripts/python scripts/eval_extraction.py --mode golden    # oracle self-check: 34/34 exact (by construction)
./.venv/Scripts/python -m jugaad.cli serve --port 8000             # HTTP round-trip verified incl. restart persistence (tests)
```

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

**These are class A tests against a stub — not class B evidence.** For dated class B live dev/synthetic compatibility evidence using `sarvam-105b-conversations`, see §3.15. (Prior contract check against docs.sarvam.ai on 2026-12-25 confirmed the `/v2/chat/completions` endpoint, `api-subscription-key` header, and `response_format` json_schema shape; default model in `sarvam.py` is now `sarvam-105b-conversations`.)

### 3.11 HTTP service + durable store (added 2026-12-25)

**Claim:** the library pipeline is exposed as an HTTP service (`/compile`, `/analyze`, `/clarify`, `/execute`, `/explain`, `/diff`, `/transcribe`, `/speak`, `/health`, `/receipts/{id}`, demo UI at `/`) with programs stored by fingerprint and receipts/idempotency/dispatch attempts durable in SQLite; execution fails closed on conflicts and a receipt commits before dispatch.

**Evidence:** `tests/test_service.py` (7 tests): full compile→analyze→clarify→execute→replay flow at service level (fingerprints match the known baseline/resolved hashes), unreadable answer leaves the program unchanged (422), diff endpoint, error mapping (404/400/422), inline-program + health; a **restart test** (execute, close store, reopen on the same SQLite file, idempotent replay returns the stored receipt with `replayed=True` and dispatches nothing new); and a real HTTP round-trip test against `ThreadingHTTPServer` on an ephemeral loopback port. Separately verified by hand on 2026-12-25: `jugaad serve --port 8791` + client script — health 200, compile fingerprint `77fd09e2…`, one conflict with the ₹5,001 hi-Latn question, clarify → `ok:true`, execute → `notify(owner)`, replay `replayed:true`, `GET /receipts/{id}` dispatch status `ok`, `/speak` without a key → 503, diff counterexample, UI 200.

**Caveats:** single-process SQLite (one lock-guarded connection); no auth/tenancy/rate-limiting; dispatcher is an in-process recording callback (`_record_dispatch`, no external notifications); dispatcher failures are recorded per attempt with no retry worker or exactly-once guarantee against a crashing sink; `/transcribe` + `/speak` pass through to `SarvamClient` (dev/synthetic calls only in §3.15, no human audio evaluation yet).

### 3.12 Independent brute-force cross-check (added 2026-12-25)

**Claim:** Z3 `analyze`/`semantic_diff` results agree with exhaustive enumeration on generated small programs.

**Evidence:** `scripts/bench_bruteforce.py` enumerates a 588-state grid that is complete for its generated atom vocabulary (thresholds 5000/8000 under all comparison/set ops, grid names, all 7 days, boundary hours) and compares dead-rule sets, conflict pairs and old/new equivalence (via concrete `run()` effects) against Z3 on seeded random programs. `tests/test_bruteforce.py` (3 tests) runs two seeds × 20 programs; a direct 40-program run on 2026-12-25 reported `"mismatches": []`. Reported `analyze()` timings on a 40-program run: 10 rules ≈ 94 ms, 25 rules ≈ 256 ms, 50 rules ≈ 726 ms (single Windows laptop; an earlier run under load measured ≈292/575/1,606 ms — indicative only).

**Caveat:** the grid-completeness argument holds for the generated atom vocabulary, not arbitrary formulas (e.g. a guard satisfiable only at `balance=5002, name="Zed"` would differ) — by design; see the script docstring.

### 3.13 Extraction eval set (added 2026-12-25)

**Claim (limited):** a 40-utterance hand-labelled set exists with golden rules, ready to score live extraction; the scoring pipeline works end-to-end offline.

**Evidence:** `eval/utterances.jsonl` (hi-Latn 10, hi-IN 8, mr-IN 8, ta-IN 7, en-IN 7; 20 dev / 20 heldout; 34 in-scope / 6 out-of-scope; baseline policy expressed in 4 languages sharing one fingerprint), `tests/test_eval_set.py` (8 tests: shape/distributions, every golden compiles, baseline fingerprint equality, coverage markers), and `scripts/eval_extraction.py`. Golden (oracle) mode on 2026-12-25: `n_in_scope=34, exact_match=34, compile_pass_rate=1.0` — **by construction**, since candidates are the golden rules. Recordings mode was spot-checked with hand-made candidate files (exact match, `fingerprint_mismatch`, `compile_failure` with `unknown_field`, missing-file parse failures all classified correctly).

**Caveat (important):** golden mode is **not** live accuracy. See §3.15 (prior intermediate dev snapshot) and §3.16 (frozen live dev + first heldout evidence).

### 3.14 Clarification answer robustness (extended 2026-12-25)

19 additional spoken-style variants were probed against `interpret_answer`: 18 matched on first run; `theek hai bata dena` missed (romanized `bata dena` was not a cue). Fixed narrowly (added `bata dena/bata denge`; added negative `mat bata…` after finding `mat bata dena` scored **positive** — a wrong-rule selection, the dangerous failure class). All variants now classify correctly, with **zero false positives** in the probed set, and regression cases added to `tests/test_explanation.py`. Vague answers (`shayad kal`) still fail closed.

### 3.15 Dated live development evidence (2026-12-25, intermediate `sarvam-105b-conversations` parser)

Snapshot recorded **before the next prompt change** (superseded by §3.16; retained as historical evidence). Class B **dev-only** evidence; uses **synthetic** Bulbul TTS audio for the voice acceptance runs. No heldout score, human speech accuracy, or external notification delivery is claimed.

| Check | Result | Details |
|---|---|---|
| `scripts/eval_extraction.py --mode live --split dev` | Exit `0` | `20` rows, `4` skipped out-of-scope, `16/16` compiled, `11` exact fingerprint matches, `13` behaviorally equivalent, `2` mismatches (`ev-21` extra suppression, `ev-36` inclusive end), `1` indeterminate (`ev-19` collapsed conflict); latency `p50 388.678 ms`, `p95 926.187 ms` |
| `scripts/live_smoke.py` | Exit `0` | Semantically equivalent after suppress resolution |
| Synthetic `scripts/voice_acceptance.py` (3 runs, `24` voice calls total) | `2/3` passed | Passed in `7355.8 ms` and `6996.1 ms`; middle run (`--answer-text "Nahi, mat bhejo" --expected-outcome suppress`) failed before answer at `5036.8 ms` due to wrong event `payment_received` in the second rule |

### 3.16 Frozen live dev & first heldout evidence (2026-12-25)

Frozen without rerun or tuning against:
- Parser `src/jugaad/sarvam.py` SHA-256: `00900339992BD2AD13C0871706E4311AD6F70976811B81EAB8AC2EDD512FEA76`
- Dataset `eval/utterances.jsonl` SHA-256: `1DD79B047ED9501E2AE30729D8E3B9FCA60AA75367BD1FE86231FCF5F8529ABF`
- Frozen JSON reports: [2026-12-25-dev.json](evidence/2026-12-25-dev.json), [2026-12-25-heldout.json](evidence/2026-12-25-heldout.json)

| Check | Exit | Result |
|---|---|---|
| `python scripts/eval_extraction.py --mode live --split dev` | `0` | `20` total / `16` in-scope / `4` skipped out-of-scope; `16/16` compiled (`1.0`); `14` exact (`0.875`); `15` behaviorally equivalent (`0.9375`); `1` mismatch (`ev-21` extra suppression); `0` indeterminate; `ev-23` equivalent via `semantic_diff`; latency `p50 362.192 ms`, `p95 489.121 ms`, `max 489.121 ms` |
| `python scripts/eval_extraction.py --mode live --split heldout` *(first run)* | `0` | `20` total / `18` in-scope / `2` skipped out-of-scope; `18/18` compiled (`1.0`); `11` exact (`0.6111`); `13` behaviorally equivalent (`0.7222`); `4` mismatches (`ev-03`, `ev-18`, `ev-28`, `ev-39`); `1` indeterminate (`ev-16`, `conflicted_golden`); `ev-04`/`ev-35` equivalent via `semantic_diff`; latency `p50 345.778 ms`, `p95 513.864 ms`, `max 513.864 ms` |
| Synthetic `scripts/voice_acceptance.py` (3 consecutive dry-run passes, `9` calls each, `0` retries) | `0` all | `--answer-text "Nahi, mat bhejo" --expected-outcome suppress` (`6712.2 ms`); default notify (`7602.7 ms`); explicit `--expected-outcome notify` (`7415.6 ms`) |

Per-language frozen extraction counts (`exact` / `behavioral_equiv` of `in_scope`, `compile_ok = in_scope` for all):
- **Dev:** `hi-Latn` 5/5 & 5/5, `hi-IN` 3/3 & 3/3, `mr-IN` 1/3 & 2/3 (`1` mismatch), `ta-IN` 3/3 & 3/3, `en-IN` 2/2 & 2/2.
- **Heldout:** `hi-Latn` 2/4 & 3/4 (`1` mismatch), `hi-IN` 2/4 & 2/4 (`1` mismatch, `1` indeterminate), `mr-IN` 4/4 & 4/4, `ta-IN` 2/3 & 2/3 (`1` mismatch), `en-IN` 1/3 & 2/3 (`1` mismatch).

**Limits of §3.16:** voice runs used **synthetic Bulbul TTS audio** and **dry-run execution** only (no human speech, video, or external notification delivery proof). The parser's threshold guard (`_check_unambiguous_balance_threshold`) is **narrow** (digit and simple word-number amounts only; abstains on ambiguous/unsupported amounts, negations, time words, or multiple numbers). Heldout mismatches (`ev-03` flipped `hour` comparison, `ev-18` flipped `name ==/!=`, `ev-28` strict `>` vs `>=`, `ev-39` extra `balance_updated` rule) are preserved verbatim in the frozen JSON without tuning.

### 3.17 Live-evidence refresh (2026-12-25, P1-8)

**UNVERIFIED (no key).** `SARVAM_API_KEY` is not set in this environment (`SARVAM_API_KEY_SET=False`), and `.venv\Scripts\python scripts\live_smoke.py` exited with code `2` (`SKIPPED: SARVAM_API_KEY is not set. Use FixtureParser offline or export a key for live calls.`) without making any network calls. Frozen §3.16 evidence files (`docs/evidence/2026-12-25-{dev,heldout}.json`) remain untouched. Fresh-heldout evaluation, live calls for the 6 newly wired Sarvam APIs (`translate`, `prism`, `token_factory`, `dictate`, `document_ai`, live Samvaad), and a 10–20 clip voice round-trip latency eval require exporting `SARVAM_API_KEY`.

### 3.18 Measured line coverage over the fast suite (2026-12-26, P2-13)

**Measurement only — no threshold is set or gated on.** `coverage.py` is not installed in this repo's `.venv` (`.venv/Scripts/python.exe -c "import coverage; print(coverage.__version__)"` → exit 1, `ModuleNotFoundError: No module named 'coverage'`), and no dependency was added, so the stdlib `trace` module (Python 3.14.10) was used as the fallback. Suite scope is the CI fast suite: the 21 modules from `scripts/run_tests.py --suite fast` (all `tests/test_*.py` except the slow `test_browser_voice_check` and `test_record_demo`), run in one process instead of CI's per-module subprocesses — same modules and tests, different grouping. Stdlib/venv directories were `--ignore-dir`-excluded so only repo code was traced:

```bash
MSYS_NO_PATHCONV=1 PYTHONIOENCODING=utf-8 PYTHONPATH=src timeout 290 .venv/Scripts/python.exe -m trace --count --summary --missing --module --ignore-dir 'C:\Python314\Lib' --ignore-dir 'C:\Users\vedan\Documents\Resources\Code\jugaad\.venv\Lib' --coverdir=C:/Users/vedan/AppData/Local/Temp/opencode/p213-cover unittest tests.test_aiprise_policy tests.test_auth_logging tests.test_bruteforce tests.test_compiler tests.test_demo tests.test_durability tests.test_eval_metrics tests.test_eval_set tests.test_explanation tests.test_invariants tests.test_ir tests.test_multilingual_stack tests.test_parsers tests.test_postgres_store tests.test_properties tests.test_runtime tests.test_sarvam tests.test_service tests.test_ui tests.test_verifier tests.test_voice_acceptance
# exit 0 (trace catches SystemExit, so the verdict is the stderr line:) Ran 214 tests in 48.892s — OK
```

`src/jugaad` only (trace-executable lines; hit counts cross-checked exactly against the generated `.cover` files):

| Module | Lines | Covered | Cov% |
|---|---:|---:|---:|
| `jugaad.agent_tools` | 88 | 88 | 100.0% |
| `jugaad.cli` | 98 | 87 | 88.8% |
| `jugaad.compiler` | 233 | 210 | 90.1% |
| `jugaad.demo` | 187 | 183 | 97.9% |
| `jugaad.explanation` | 220 | 197 | 89.5% |
| `jugaad.fixtures` | 82 | 77 | 93.9% |
| `jugaad.ir` | 299 | 293 | 98.0% |
| `jugaad.parsers` | 96 | 90 | 93.8% |
| `jugaad.runtime` | 237 | 221 | 93.2% |
| `jugaad.sarvam` | 997 | 866 | 86.9% |
| `jugaad.service` | 816 | 613 | 75.1% |
| `jugaad.store` | 209 | 191 | 91.4% |
| `jugaad.verifier` | 995 | 888 | 89.2% |
| **Total** | **4,557** | **4,004** | **87.9%** |

`jugaad/__init__.py` and `jugaad/__main__.py` produced no trace rows (the latter runs only via `python -m jugaad` subprocesses, which `trace` does not follow) and are excluded from the denominator. By the same token, any code executed only in test-spawned subprocesses (CLI/`serve`/hard-kill durability child processes) is untraced and understates `cli.py`/`service.py` entrypoints. `trace`'s executable-line definition also differs from `coverage.py`'s, so read 87.9% as this measured number, not a coverage.py figure.

**What remains uncovered:** concentrated in `service.py` (203 missed lines — several endpoint validation/error paths, the sessions-listing handler, and the `serve()` entrypoint), `sarvam.py` (131 — gzip/`Content-Encoding` and HTTP-error handling in the request plumbing and the consensus error path), and `verifier.py` (107 — Z3-backend solver-construction branches the monadic fast path usually bypasses); `agent_tools.py` is fully covered and every other module is at 88% or above.

### 3.19 Seeded benchmark: conflict accuracy vs brute-force oracle + solver scaling (2026-12-26, P2-10)

**Benchmark only — synthetic generated programs, this-machine timings.** `scripts/bench_seeded.py` (new; `scripts/bench_bruteforce.py` left untouched) imports that script's 588-state grid, guard generator and `brute_conflicts`/`brute_dead` oracle verbatim. Fixed seed `20261226`; 27 programs total (10×10-rule, 9×25-rule, 8×50-rule), deterministic from the seed. The 10-rule accuracy programs share one event/priority/effect (`balance_updated` / priority 0 / `notify_owner` true-vs-false) over the same atom vocabulary so most pairs pass the verifier's conflict pre-filter; the 25/50-rule timing programs use `bench_bruteforce.random_program` unchanged. Timing protocol: `time.perf_counter`, 5 reps per program, analysis cache cleared before every rep (measures solver work, not memo hits); per-size figures are the median of per-program medians (p95 = nearest-rank over those medians):

```bash
MSYS_NO_PATHCONV=1 PYTHONIOENCODING=utf-8 PYTHONPATH=src .venv/Scripts/python.exe scripts/bench_seeded.py
# exit 0, stderr empty; elapsed_s 0.39 (Python 3.14.10, Windows-11-10.0.26300-SP0, this dev box)
```

Conflict-detection accuracy vs the brute-force oracle on the 10-rule programs (pairwise over the 225 pairs passing the same event/effect/priority/different-value pre-filter the verifier uses; 10/10 programs exact, `mismatch_programs: []`, `dead_mismatches: []`; accuracy block byte-identical on an immediate rerun — timings are run-specific, accuracy is deterministic):

| TP | FP | FN | TN | Precision | Recall |
|---:|---:|---:|---:|---:|---:|
| 154 | 0 | 0 | 71 | 1.0 | 1.0 |

`analyze()` timing (ms; median/p95 over per-program medians of 5 reps):

| Rules | Programs | Median | p95 | Min | Max |
|---:|---:|---:|---:|---:|---:|
| 10 | 10 | 0.7 | 0.9 | 0.5 | 0.9 |
| 25 | 9 | 0.8 | 1.3 | 0.6 | 1.3 |
| 50 | 8 | 2.2 | 2.7 | 2.0 | 2.7 |

**Caveats:** (1) Synthetic generated programs only; accuracy is scoped to the generated atom vocabulary for which the 588-state grid is complete (§3.12) — a guard satisfiable only off-grid (e.g. `balance=5002, name="Zed"`) would differ by design. (2) The 10-rule programs are deliberately concentrated in one effect bucket; they measure conflict-pair verdicts, not mixed-policy behaviour (the 25/50-rule timing programs are mixed-effect). (3) Timings are single-process on this dev box (Windows 11, Python 3.14.10, z3-solver via the current `auto` backend) — no cross-machine claims. They run ~100× below §3.12's 94/256/726 ms figures, which predate the monadic fast path; a same-day `scripts/bench_bruteforce.py --programs 40` single-run corroborates the current scale (0.5/0.9/2.1 ms, exit 0, `"mismatches": []`). (4) No caps or truncation were needed: total runtime 0.39 s, far under the ~3-minute budget.

---

### 3.20 Clarification safety and fresh evaluation inputs (2026-12-26)

Run from the repository root with the project virtual environment active.

- `python scripts/eval_clarification.py` scored **20/20 authored text probes** across ten Indian languages. One positive and one negative answer per language yielded 0 mistaken sends in 10 negative cases, 0 mistaken suppressions and 0 rejections. These probes exercise the local interpreter. They cannot establish speech accuracy or population error rates.
- `python scripts/eval_clarification.py --live` requests 20 Bulbul syntheses and 20 Saaras transcriptions. It records per-language decisions, exact transcript mismatches after NFC normalization and trimming, and median elapsed time from synthesis through interpretation. Empty transcriptions count as rejections. A provider failure aborts the report. **UNVERIFIED (missing SARVAM_API_KEY)**.
- `python scripts/eval_extraction.py --eval-file eval/fresh-heldout.jsonl --split heldout --mode golden` compiled and self-matched 10/10 new reference programs. These cover five balance thresholds and five weekday exceptions, one utterance per language. Native-speaker review is pending. Reserve the set for evaluation. The first model run with `--mode live` remains **UNVERIFIED (missing SARVAM_API_KEY)**. The original frozen reports are unchanged.
- The AiPrise fixture tests compare the resolved program against an independent decision table at 135 combinations of ownership, industry, annual revenue and domain age. These are illustrative rules, with no external compliance service involved.

### 3.21 Live Day-4 verification: fresh 10-language heldout, 20-clip voice clarification, and full API matrix (2026-12-28)

Executed live against `api.sarvam.ai` and `chat.sarvamclaw.sarvam.ai` using a user-supplied `SARVAM_API_KEY` (never printed or committed; secret scan across all evidence files = `0` hits). Raw outputs: [2026-12-28-fresh-heldout.json](evidence/2026-12-28-fresh-heldout.json), [2026-12-28-clarification-live.json](evidence/2026-12-28-clarification-live.json), [2026-12-28-live-api-matrix.json](evidence/2026-12-28-live-api-matrix.json).

- **`scripts/live_smoke.py --verbose`:** exit `0`, live fingerprint `77fd09e2e794ae6ebd7645dc2be8f00ff6d9384ab4a42b065d155fd2a4e796e9`, `semantic_equivalent_to_hinglish_fixture: true`.
- **`scripts/eval_extraction.py --eval-file eval/fresh-heldout.jsonl --split heldout --mode live`:** exit `0`, **`10/10` compiled (`1.0`)**, **`10/10` exact match (`1.0`)**, **`10/10` behaviorally equivalent (`1.0`)**, `0` mismatches, `0` indeterminate, **`p50 320.039 ms`**, `p95 772.863 ms` (first live run on the reserved 10-language set; no tuning).
- **`scripts/eval_clarification.py --live` (20 Bulbul syntheses + 20 Saaras transcriptions across 10 Indian languages, synthetic audio):** **`16/20` correct**, **`4/20` fail-closed rejected** (`bn-IN`: 1, `kn-IN`: 2, `ml-IN`: 1), **`0` false positives (0 mistaken sends in 10 negative cases)**, **`0` false negatives**, `median_roundtrip_ms: 828.1`, `transcript_mismatches: 20` (exact NFC string mismatch vs authored prompt — mostly script/transliteration differences; safety-relevant decisions still 16/20 correct and 4/20 safely rejected!).
- **Live API matrix (every previously unverified Sarvam integration):**
  - **Mayura Translate (`translate_locked`):** `ok: true` — `"अगर Sunday है और Kumar को ₹5,001, का payment करना है, तो क्या मैं आपको notify करूँ?"` (`₹5,001` & `Kumar` preserved verbatim).
  - **Sarvam Prism (`sarvam-prism`):** `ok: true` — negative reply `suppress = 0.939` (`output_tokens: 0`), positive reply `notify = 0.941` (`output_tokens: 0`).
  - **Token Factory:** `embed` (`embeddinggemma-2`) `ok: true` (`2` vectors × `768`-d); `cross_check_extraction` (`sarvam-105b-conversations` vs `gemma4`) `ok: true`.
  - **Dictate (`dictate-v1`):** `ok: true` (`"संडे को नोटिफिकेशन नहीं चाहिए।"`).
  - **Bulbul v4 Flash + Saaras v4 (`codemix`):** `ok: true` (`88,244` bytes WAV → `"Sunday को notification नहीं चाहिए।"`).
  - **Document AI (`sarvam-vision-v1`):** `ok: true` on generated PDF policy sheet (`3` ordered blocks extracted cleanly).
  - **Content Studio (Dubbing):** `ok: true` (`create_dubbing_job` returned `status: "success"`).
  - **Managed Agents / Cowork platform (`https://chat.sarvamclaw.sarvam.ai`):** `ok: true` — `list_agents` HTTP `200`, created draft-only agent `jugaad-morning-ledger-review` (`id: 01MAY38K6W1FCF0AW775JHJSAR`, `sandbox`/`code_mode` off, `schedules`/`clarify` on). *Still honest:* no unattended schedule run executed and no live Samvaad telephony/console voice call recorded yet; human microphone WER remains unmeasured.

## 4. Test inventory (123-test snapshot, 2026-12-25)

*Snapshot recorded before `tests/test_eval_metrics.py`, `tests/test_ui.py`, and `tests/test_voice_acceptance.py` were added (14 test files total now; run `python -m unittest discover -s tests` for the current count).*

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
| `tests/test_service.py` | 7 | Service flow, conflict gate, clarify, durable receipts/idempotency across restart, HTTP round-trip |
| `tests/test_bruteforce.py` | 3 | Z3 vs exhaustive enumeration (dead/conflict/equivalence), two seeds |
| `tests/test_eval_set.py` | 8 | Eval-set shape/distributions, golden compilation, cross-language baseline fingerprint, coverage |
| **Total** | **123** | |

---

## 5. What is NOT proven (and must not be claimed)

| Unproven claim | Why it is unproven | Earliest experiment |
|---|---|---|
| Live `sarvam-105b-conversations` extraction accuracy on unseen utterances/domains | First heldout snapshot exists in §3.16 (`11/18` exact, `13/18` behavioral equiv, `4` mismatches, `1` indeterminate; synthetic text only, no tuning after heldout) | Expand evaluation set; fix error classes on dev only |
| Saaras v4 codemix STT accuracy on real human shopkeeper utterances | §3.15 and §3.16 used synthetic Bulbul audio only; no human audio eval set | Record human clips; compare transcripts |
| Bulbul v4 Flash intelligibility/naturalness for native speakers | Exercised synthetically in §3.15; no human listening review | Native-speaker review of playback samples |
| Generalization to unseen phrasing or new domains | `FixtureParser` is an oracle; only 6 hand-authored session files; no live-derived rules in fixture set | Live evaluation on dev/held-out utterances |
| The question template works beyond the demo witness shape or languages beyond four + English | Code explicitly limits templates and cue lists; generic fallback is English | Add witness shapes + tests; evaluate with users |
| Clarification answers survive real ASR noise/mixing | ~45 text answer cases from a hand-written cue list (19 extra variants probed 2026-12-25, incl. one dangerous false positive found and fixed); no spoken/ASR variants yet | Spoken-answer variants through STT |
| Performance at scale / latency | `analyze()` timed offline at 10/25/50 rules (≈94/256/726 ms on the build machine, §3.12); configurable per-check Z3 timeout added 2026-12-25 (P0-3, fails closed with `VerificationTimeoutError` / HTTP 409 on `/execute`); no live API timings for the 6 newer APIs | Larger synthetic timings; live timing instrumentation |
| Durable, concurrent, exactly-once execution | Service SQLite store commits receipt + idempotency + `pending` dispatch attempt before dispatch, enforces OS single-writer lock (`StoreLockError`), and hard-kill (`os._exit(9)`) replay test proves 0 double-notifications (`tests/test_durability.py`). `PostgresStore` (`JUGAAD_DATABASE_URL`) + `docker-compose.yml` added in P1-6 and contract-tested offline (`tests/test_postgres_store.py`); live Postgres compose boot is **UNVERIFIED (Docker Desktop daemon not running, `psycopg` not installed)**. | Start Docker Desktop, install `jugaad[postgres]`, run `docker compose up` + live PG durability test |
| Security/privacy fitness for real customer data | Opt-in constant-time bearer auth on `/execute` & `/agent/tools/*` (`JUGAAD_EXECUTE_TOKEN` / `JUGAAD_AGENT_TOKEN`) + structured JSON request logging with `X-Request-Id` and no body/secret logging added in P1-7 (`tests/test_auth_logging.py`); multi-tenancy/PII redaction/encryption at rest remain unbuilt | Threat model + tenancy + PII redaction + review |
| Market demand / user value | No user study or pilot | 5–10 shopkeeper interviews + task-time measurements |
| Legal novelty or freedom to operate | Desk literature search only; no patent search or legal review | Professional prior-art/patent search |

**Oracle warning:** the four-language fingerprint and the resolved-fixture hash equality are strong tests of the compiler, canonicaliser, solver rewrite and runtime pipeline *given hand-authored candidate rules*. They are not evidence about natural-language understanding. The demo script and README must state this distinction.

---

## 6. Threats to validity in the current tests

- **Construct validity:** `FixtureParser` entries share the same candidate rule shapes used elsewhere; tests may over-fit the shopkeeper schema and witness shape. Mitigation: `test_ir`/`test_compiler`/`test_runtime`/`test_verifier` add synthetic schemas, enums, bools and integer-enum cases.
- **Solver oracle risk:** verification tests compare against expected values hand-computed by the author, not against an independent second solver. Planned mitigation: brute-force enumeration agreement on small bounded domains (see next experiments).
- **Determinism tied to Z3 version:** witness tests pin values produced with z3-solver 5.5.0; other versions could pick a different optimal integer or model. The algorithm remains deterministic in shape, but pinned expectations may need review on upgrade. (Per-call `z3.Context()` isolation added 2026-12-25 in P0-1 to remove shared global-context thread/teardown risk.)
- **Coverage is measured, not gated:** line coverage over the fast suite is recorded in §3.18 (87.9% by stdlib `trace`, not `coverage.py`); error paths are tested by curated cases, and property coverage is seeded/curated rather than fuzzed.
- **Template tests** assert substrings (`₹5,001`, `Kumar`, localized Sunday) not full sentence quality or native-speaker naturalness.
- **Runtime tests** cover single-threaded in-memory semantics only; no crash/concurrency simulation.
- **Demo tests** assert the exact narrative used for presentation; they ensure consistency of evidence, not external correctness.

---

## 7. Next experiments (prioritised)

1. **Live smoke (done; rerun after prompt changes):** initial snapshot in §3.15 passed; current frozen dev/heldout and 3/3 synthetic voice passes are in §3.16.
2. **Extraction evaluation (first heldout frozen in §3.16):** `eval/utterances.jsonl` has 40 utterances (20 dev / 20 held-out, 6 out-of-scope); frozen reports sit in `docs/evidence/2026-12-25-{dev,heldout}.json`. Further tuning should use a fresh heldout split rather than overfitting these 20 heldout items.
3. **Independent solver cross-check (done 2026-12-25, §3.12):** `scripts/bench_bruteforce.py` compares `analyze`/`semantic_diff` against brute-force enumeration on a complete grid for the generated vocabulary; 0 mismatches on seeded runs. Remaining: property-test over wider vocabularies/schemas.
4. **Clarification robustness (partially done 2026-12-25, §3.14):** 19 extra spoken-style variants probed; one dangerous false positive (`mat bata dena`) found and fixed. Remaining: spoken/ASR variants per language through STT; keep tracking false positives separately from rejections.
5. **Voice round trip:** measure STT WER-type errors on 10–20 clips and end-to-end latency (STT → extraction → compile → analyze → TTS); record Bulbul voice samples for naturalness review by native speakers.
6. **Seeded rule-set benchmark (done 2026-12-26, §3.19):** `scripts/bench_seeded.py` — 27 seeded programs at 10/25/50 rules; conflict accuracy vs brute-force oracle on the 10-rule programs (TP 154/FP 0/FN 0/TN 71 over eligible pairs) and median-of-5 `analyze()` timings per size on this dev box.
7. **Durability crash tests:** service SQLite store added 2026-12-25 (restart persistence proven); remaining: kill between receipt insert and dispatch; verify replay/recovery does not double-notify; multi-process safety.
8. **User study:** 5–10 shopkeepers/operators speak 3 rules each; measure task completion, number of clarification questions, trust rating, and time vs manual setup. Consent and PII handling required.

---

## 8. Bottom line

For v0.1 we can defend these statements:

- A working, tested **offline** spoken-rule compiler/verifier/runtime pipeline exists and is reproducible from this repo.
- It demonstrates, with deterministic evidence, language-invariant semantic hashing, SMT conflict witnesses, witness-driven clarification rewriting, deterministic execution with receipts/idempotency, and counterexample-carrying semantic diff.
- Every individual engineering mechanism is exercised by at least one test, the end-to-end narrative is asserted by `tests/test_demo.py`, and `.github/workflows/ci.yml` gates the fast suite on push/PR (local-only until pushed).
- The pipeline is exposed over HTTP with a durable SQLite receipt/idempotency store that survives restarts and hard-kills during dispatch (service + HTTP + durability tests, §3.11, P0-2), Z3 contexts are isolated per call with a fail-closed timeout guard (P0-1, P0-3), the verifier agrees with exhaustive enumeration on generated programs (§3.12), and the same flow runs on a KYB compliance policy bridge (`examples/aiprise_policy/`, P1-4).

We cannot yet defend statements about human-speech/microphone accuracy, demo video evidence, external notification delivery, general natural-language coverage, production durability/security, user demand, or legal novelty. Live results in §3.16 (and the prior intermediate snapshot in §3.15) cover synthetic text/TTS calls and dry-run voice acceptance only; the threshold guard is narrow (digits + simple word-numbers; abstains otherwise). The named remedy for the user-demand gap is the pre-written protocol in [USER_STUDY_PROTOCOL.md](USER_STUDY_PROTOCOL.md) (consent/PII, tasks, measures — protocol only, no study run and no results claimed).
