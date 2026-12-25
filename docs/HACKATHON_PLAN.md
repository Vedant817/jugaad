# Hackathon Plan — Sarvam AI Year-End Hackathon (Dec 25–30, 2026)

Track: **Resolution 05 — Stop Procrastinating** ("Build an agent that gets everyday tasks done for you").  
Dates: **Friday 25 December – Wednesday 30 December 2026** (six working days; today is 24 December 2026, the day before kickoff).  
Scoring context: **90% judge review + 10% leaderboard**; minimum **one Sarvam product** required.  
Status of this document: a plan, not a report of completed work. Confirm the exact submission deadline, rules, allowed team size, and required artifacts on the official hackathon page on day 1; nothing here overrides the official rules.

Related: [JUDGE_BRIEF.md](JUDGE_BRIEF.md) (pitch & walkthrough), [EVALUATION.md](EVALUATION.md) (what already works), [DEMO_SCRIPT.md](DEMO_SCRIPT.md), [ARCHITECTURE.md](ARCHITECTURE.md), [research/gap-and-novelty.md](../research/gap-and-novelty.md).

---

## 1. Why this fits Track 05

"Stop procrastinating" is about closing the gap between *intending* a task and *having it done reliably*. The current prototype attacks the two reasons everyday rules do not get automated:

1. **Authoring friction** — people think in Hinglish/Tamil/English-mixed speech, not in rule engines. JUGAAD takes spoken code-mixed utterances from Sarvam models.
2. **Trust gap** — people (and small businesses) will not let an LLM silently notify customers, tag accounts or trigger actions when it might guess. JUGAAD compiles rules to a typed IR, proves conflicts with Z3, asks one concrete question when a conflict exists, and executes deterministically with receipts and idempotency.

The agent does the everyday task: it takes a shopkeeper's/operator's spoken policy, turns it into verified automation, resolves the one ambiguity that matters with a single concrete question, then runs the task with an auditable receipt.

**Sarvam products used (three, exceeding the minimum):**

| Sarvam product | Role | Status |
|---|---|---|
| Sarvam chat (`sarvam-105b-conversations` default) | Speech/text → candidate rules via JSON-schema structured output | Frozen live dev + first heldout in [EVALUATION.md §3.16](EVALUATION.md#316-frozen-live-dev--first-heldout-evidence-2026-12-25) (prior §3.15); narrow digit-based threshold guard |
| Saaras v4 STT (`saaras:v4`, `codemix` mode) | Audio → code-mixed transcript | 3/3 synthetic dry-run passes in [EVALUATION.md §3.16](EVALUATION.md#316-frozen-live-dev--first-heldout-evidence-2026-12-25) (prior 2/3 in §3.15); human audio pending |
| Bulbul v4 Flash TTS (`bulbul:v4-flash`) | Speak clarification question / receipt narrative verbatim | 3/3 synthetic dry-run passes in [EVALUATION.md §3.16](EVALUATION.md#316-frozen-live-dev--first-heldout-evidence-2026-12-25) (prior 2/3 in §3.15); human review pending |
| Sarvam Voice Agents (optional) | Orchestrate calls, invoke JUGAAD HTTP tools | Docs reviewed for production topology; not built |

---

## 2. Definition of done (by end of 30 December)

A judge can open the submission and:

1. Read a 2-minute pitch and watch a 2–3 minute video showing a **real live voice flow**: spoken Hinglish rule → Saaras transcript → 105B candidate rules → compile → Z3 conflict → spoken clarification question (Bulbul) → user answer → re-verify → deterministic execution with receipt → spoken/deterministic explanation.
2. Reproduce the offline demo and 100+ tests with two commands, no API key.
3. See an honest evaluation table on a small curated live set with measured extraction/compile results and latency.
4. Inspect a deployed or locally runnable service/UI (even minimal) plus a durable receipt/idempotency store, or a recorded fallback if hosting breaks.
5. See clear prior-art positioning and limits.

Minimum bar (must ship even if stretch items slip): **live smoke works**, **a 3–5 utterance live voice demo is recorded**, **offline demo + tests still pass**, **submission form/video/repo submitted before the deadline with buffer**.

---

## 3. Scope guardrails

### Must have (P0)

- Live verification of `scripts/live_smoke.py` for 105B structured output, Saaras v4 `codemix` STT, Bulbul v4 Flash TTS; record raw failures and fix prompt/JSON schema as needed.
- A small curated evaluation set (start 20, grow to 40 utterances): Hinglish + Hindi + Marathi + Tamil + English, with golden IR rules and expected analysis outcomes. Measure structured-output validity, compile pass rate, semantic exact-match / field accuracy, and per-call latency.
- HTTP service with at least `/health`, `/compile`, `/analyze`, `/clarify`, `/execute`, and (if time) `/explain`, plus SQLite-backed receipts, idempotency keys and audit log.
- A thin UI or CLI-backed voice loop: record/upload audio → transcript → IR preview → question (text + TTS) → text/voice answer → resolved IR → dry-run/execute buttons → receipt view. A minimal web page or Streamlit-like local app is enough; no design system needed.
- Sarvam Voice Agents or direct-pipeline live demo recorded (3 successful consecutive runs).
- Updated README, demo script, evaluation table with **real numbers** (including failures), architecture diagram, submission write-up, and video.

### Should have (P1)

- Broader clarification templates: at least one non-shopkeeper witness shape (for example a tag conflict or `payment_received`-based rule) in 2–3 languages, clearly labeled template-based.
- More robust answer handling for common ASR variants; explicit re-ask flow after `ClarificationError`.
- Better IR coverage if cheap: `in`/`not_in` prompt examples; multiple rules from one utterance; priorities.
- Deployed public URL (Render/Vercel/etc. as allowed by hackathon rules) with recorded local fallback.
- `sarvam-105b-conversations` latency comparison for the realtime path.

### Won't have (P2 — explicitly cut)

- General localized NLG from arbitrary witnesses; new solver theory; temporal logic; multi-agent planner; payments; real WhatsApp/telephony production integrations; multi-tenant auth/SSO; fine-tuning; native mobile app; patent filing.

**Scope-change rule:** anything new must replace a P0 item or wait until P0 is recorded end-to-end. No new IR features after 28 December 18:00.

---

## 4. Day-by-day plan

Assumes one focused builder (a team can parallelise the workstreams; solo order is given). Keep a dated log in `research/RESEARCH_NOTES.md` or a fresh `docs/BUILD_LOG.md` during the hackathon.

### Day 1 — Friday 25 December: live truth + evaluation set

**Goal:** replace assumptions about Sarvam with measured facts.

- [ ] 09:00 Kickoff: confirm official deadline, submission fields, team rules, and API key/quota. Store key only in env/secret manager; never in repo or screenshots.
- [ ] 09:30 Run `scripts/live_smoke.py --verbose` with `SARVAM_API_KEY`. Record: raw content, parse success/failure, compile diagnostics, latency, HTTP errors. Expect friction with strict JSON schema or prompt; fix `candidate_json_schema`/`SYSTEM_PROMPT` minimally and log every change.
- [ ] 11:30 If structured output is unstable: test fallback strategies in this order — simplify JSON schema (`anyOf` nesting may be the issue), switch to strict tool/function-call mode if documented, or plain JSON mode with a strict "JSON only" instruction plus a single repair retry. Keep the compiler as the gate.
- [x] 13:00 Build `eval/utterances.jsonl` (40 entries done 2026-12-25: 5 languages, 20 dev / 20 heldout, 34 in-scope + 6 out-of-scope with reasons).
- [x] 15:00 Hand-author golden candidate rules for each in-scope utterance (frozen in the eval set). `scripts/eval_extraction.py` written (golden/recordings/live modes; exact fingerprint + behavioral equivalence metrics, compile pass rate, diagnostic codes, latency p50/p95). Frozen live dev + first heldout reports in [EVALUATION.md §3.16](EVALUATION.md#316-frozen-live-dev--first-heldout-evidence-2026-12-25) ([dev](evidence/2026-12-25-dev.json), [heldout](evidence/2026-12-25-heldout.json)); prior §3.15 preserved.
- [ ] 17:30 Test Saaras v4 `codemix` on 3–5 recorded Hinglish/Hindi/Marathi/Tamil audio clips; note transcript accuracy and language_code behaviour.
- [ ] 18:30 End-of-day gate: at least one successful live 105B extraction that compiles, and one live reachable STT/TTS call each. Write results into the new evaluation doc. If an API is blocked, report it immediately and pivot to a recorded/simulated voice demo with explicit labeling (not presented as live).

**Output:** live latency + validity numbers, `eval/` folder, updated prompt/schema, recorded raw outputs.

### Day 2 — Saturday 26 December: service, durability, minimal UI

**Goal:** turn the library into a callable agent backend with durable receipts.

- [x] Build the service (done 2026-12-25 as `src/jugaad/service.py` + `store.py`, stdlib `http.server`, `jugaad serve`) exposing:
  - `POST /compile`: `{utterances, lang_hint?}` → `SarvamParser` → `compile_program` → IR + fingerprint + diagnostics (structured errors, no stack traces to clients).
  - `POST /analyze`: IR/candidate → analysis.
  - `POST /clarify`: program + conflict + answer → rewritten program + re-analysis + preferred rule.
  - `POST /execute`: program (or stored program id/fingerprint) + event + state + `idempotency_key` + `dry_run` → receipt; SQLite tables `receipts`, `idempotency(key PRIMARY KEY, receipt_id)`, `programs(fingerprint, ir_json)`, `dispatch_attempts`.
  - `GET /receipts/{id}`, `POST /explain` (deterministic text from stored receipt), `GET /health`.
- [ ] Enforce limits: request size, max utterances/rules, solver timeout wrapper if feasible, no key in responses/logs. CORS only if needed.
- [ ] Transactional execution: in SQLite, insert idempotency key and receipt in one transaction before dispatch; record dispatch attempts. Keep dispatcher pluggable: a "mock" sink (records notification) and optionally a real one (email/webhook) if time.
- [x] Thin UI: one page at `/` with utterances, voice record/upload + TTS playback controls, compile+analyze, conflict question + answer, state form (day, hour, balance, name), dry-run / execute / replay buttons, receipt + explanation output (done 2026-12-25; real human audio evaluation still pending).
- [x] Tests for service endpoints and idempotent replay (SQLite temp file) — `tests/test_service.py`, incl. restart-persistence and a real HTTP round-trip.
- [x] End-of-day gate: compile → analyze → clarify → execute → replay round trip verified over HTTP and across a store restart (2026-12-25).

**Output:** runnable service + UI locally, SQLite receipt store, endpoint tests.

### Day 3 — Sunday 27 December: live voice loop

**Goal:** the demo a judge can feel — speak a rule, hear the question, answer, see the receipt.

- [ ] Wire the direct pipeline: browser/CLI records/upload audio → `POST /transcribe` (Saaras v4 `codemix`, language hint optional) → `/compile` → `/analyze`. If conflict: show question text + play TTS audio from Bulbul v4 Flash (`/speak` or direct) using the user's language speaker.
- [ ] Accept the answer as text or audio (if audio: Saaras → answer string); call `/clarify`; re-analyze; if another conflict remains, loop (bounded at e.g. 3 questions) before execution.
- [ ] Execute via `/execute` with dry-run preview then real run; show receipt and explanation; speak a short receipt summary via Bulbul (verbalise `explain_receipt` output verbatim or a deterministic shortened version; never let an LLM invent numbers).
- [ ] Add latency instrumentation to every stage (STT, extraction, compile/analyze, TTS, total) and show a small timing strip in the UI/logs.
- [ ] Optional: connect a Sarvam Voice Agent with JUGAAD HTTP tools; if that consumes too much time, keep the direct pipeline and document the agent topology as the production path.
- [ ] Handle errors visibly in UI: no key, STT failure, empty transcript, compile error (show diagnostics), unreadable answer (re-ask), execution blocked by conflicts.
- [ ] End-of-day gate: one complete voice run (audio in → audio question → answer → receipt) succeeds three times in a row.

**Output:** live voice loop, timing numbers, recorded raw runs.

### Day 4 — Monday 28 December: evaluation breadth + robustness

**Goal:** evidence that isn't just the golden path, and a tighter clarification story.

- [ ] Expand evaluation set toward 40 utterances; rerun extraction eval and record results (successes and failures). Tune prompt only against a dev split; keep a small held-out split for an honest number.
- [ ] Add a second witness-shape template if cheap (e.g. `payment_received` or `customer.customer` notify target, or tag conflict with explicit limitation) — label as template-based, with tests. Only resolve boolean notify/suppress conflicts unless tags are properly designed.
- [ ] Add ASR-answer robustness: collect 10–15 spoken/Hinglish answer variants for the demo question; test `interpret_answer`; fix real misses without making the cue lists dangerously broad (keep fail-closed tests).
- [x] Seeded conflict benchmark: `scripts/bench_bruteforce.py` compares `analyze`/`semantic_diff` against brute-force enumeration (588-state grid) on seeded random programs — 0 mismatches on 2026-12-25 runs (see [EVALUATION.md](EVALUATION.md) §3.12).
- [x] Performance sanity: `analyze` timed at 10/25/50 rules (≈0.09 s / 0.26 s / 0.73 s on the build machine); no grouping/caching needed at demo scale.
- [ ] **Code freeze on IR and solver features at 18:00.** After this, only bug fixes and evidence/demo polish.

**Output:** updated [docs/EVALUATION.md](EVALUATION.md) with real measured numbers and failure analysis.

### Day 5 — Tuesday 29 December: packaging, video, dry runs

- [ ] Freeze demo script. Record a 2–3 minute video (screen + voice-over) with the live voice loop, the four-language fingerprint, a conflict question + answer, runtime/replay, and semantic diff. Have a second recording of the offline-only flow as fallback.
- [ ] Prepare a 5–8 slide deck: problem → live demo → how it works (trust boundary diagram) → evidence (tests, live results, latency) → prior art/gap → limits & roadmap.
- [ ] Update README top section with hackathon status, live results, screenshots, and a one-command quickstart for both offline and server modes. Ensure no secrets, no personal data in fixtures/recordings.
- [ ] Deployment (if allowed/available): deploy service + UI with env var `SARVAM_API_KEY` set in the platform secret store; verify with curl; record a backup video of the same demo locally. If deployment is not possible, document local run instructions clearly.
- [ ] Rehearse the 90-second and 4-minute scripts twice with a timer; prepare Q&A answers from [DEMO_SCRIPT.md](DEMO_SCRIPT.md).
- [ ] Fresh-clone test: clone repo into a temp directory, follow README from scratch, run tests + demo + server. Fix anything missing (e.g. untracked files).
- [ ] End-of-day gate: submission artifacts complete; demo works 3/3; offline tests green.

### Day 6 — Wednesday 30 December: submit early, buffer, stretch only after

- [ ] Morning: final full run (offline tests, live smoke, live voice demo, video check). Double-check submission checklist (section 6).
- [ ] Submit at least 4–6 hours before the official deadline (or earlier if the platform allows edits). Save confirmation screenshot/receipt.
- [ ] Only after submission: small allowed fixes or extra polish for the live link if rules permit; monitor the hackathon channel for clarifications.
- [ ] Write a short post-hackathon handoff: what worked, measured results, what to do next.

---

## 5. Workstreams and ownership (for teams)

| Workstream | Owns | Depends on |
|---|---|---|
| Sarvam live integration + eval | `sarvam.py` prompt/schema, `eval/`, extraction/STT/TTS metrics | API key, official docs |
| Service + durable store | `service/`, SQLite receipts/idempotency, endpoint tests | IR/verifier/runtime API (stable) |
| Frontend/voice UX | thin UI, mic/upload, audio playback, receipt/IR views | service endpoints |
| Demo/pitch/submission | video, slides, README, prior-art/gap narrative, Q&A | live smoke + UI |

A solo builder should follow the day plan sequentially and ruthlessly cut P1 items if a day slips. The demo narrative and evidence matter more than extra features: **90% of the score is judge review**.

---

## 6. Submission checklist

- [ ] Official submission form fields complete; track **Resolution 05 — Stop Procrastinating** selected; team details correct.
- [ ] Repository link accessible to judges (public or as required) with all source, fixtures, tests, docs, research and scripts committed; **no `.env`, API keys, audio of real customers, or personal data**.
- [ ] README top section: one-line pitch, 30-second example, live URL/instructions, quickstart (offline + live), Sarvam products used, test/demo evidence, honest limits.
- [ ] 2–3 minute demo video (live voice flow; fallback offline segment) + link.
- [ ] Slide deck (PDF) with architecture/trust-boundary diagram and measured results.
- [ ] Live demo URL and/or local run instructions; judge walkthrough with sample state values.
- [ ] Evaluation table with real live numbers, including failures and sample size; distinguish offline fixture evidence from live evidence.
- [ ] Prior-art/gap summary (short version of `research/gap-and-novelty.md`) and citations.
- [ ] Test command and output recorded; offline demo reproducible without a key.
- [ ] Third-party dependencies/licences noted (z3-solver, Python stdlib, Sarvam APIs under their terms).
- [ ] Final fresh-clone run completed; submission confirmation saved.

---

## 7. Proposed targets and how they will be measured

These are **targets for hackathon week**, not current results. Current results are in [EVALUATION.md](EVALUATION.md) (offline only). Record all live measurements with sample size, model IDs, date and prompt version.

| Metric | Proposed target | How measured |
|---|---|---|
| Structured-output validity (105B) | ≥ 98% of calls return parseable `{"rules":[...]}` | `eval_extraction.py` over the live set |
| Compile pass rate on in-scope utterances | ≥ 90% after model output; 100% fail-closed on malformed candidates | compiler diagnostics per utterance; unit tests for invalid inputs |
| Semantic exact match vs golden IR | ≥ 75% on curated evaluation set (report per language and overall) | fingerprint of compiled program vs golden fingerprint; error analysis by field/operator |
| Boundary-case correctness on seeded rule sets | 100% agreement with brute-force on conflict/dead/override/equivalence for bounded small domains | seeded benchmark script |
| Unsafe execution prevention | 0 conflicted programs executed by `Executor` | existing tests + endpoint tests |
| Live latency (text extraction call) | p50 < 3 s, p95 < 8 s (measure; adjust expectations with real numbers) | instrumentation in `SarvamParser` / eval script |
| Live latency (voice turn: STT + extract + analyze + TTS) | < 12 s p95 for a demo utterance | UI timing strip / logs |
| Demo reliability | 3/3 consecutive live end-to-end runs before recording | recorded runs |
| Offline regression safety | 100% of committed tests pass with no network | `python -m unittest discover -s tests` |

If targets are missed, report the measured value and the failure analysis instead of hiding it. Honest measured numbers are stronger than unverified claims.

---

## 8. Risks and mitigations

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| No/limited API key or quota | Medium | High | Confirm key at kickoff; keep offline demo as primary evidence; log every live call; cache recorded outputs for eval; never expose key |
| 105B structured output refuses `anyOf`-heavy schema or emits invalid fields | Medium | Medium | Simplify JSON schema, test function-calling/JSON-mode fallback, single repair retry, compiler rejects bad candidates; keep prompt versioned |
| Low extraction accuracy on code-mixed speech | Medium–High | High | Start with constrained in-scope utterance templates; test Hinglish + Hindi first, then Marathi/Tamil; show accuracy honestly; add simple post-processing only if general and tested |
| ASR errors in the live demo (numbers, names, days) | Medium | Medium | Show transcript to user before compiling; allow quick text correction in UI; record demo beforehand; keep deterministic paths |
| Voice round-trip latency too high for live demo | Medium | Medium | Pre-record audio or use text answer for part; play TTS in parallel with UI update; measure and report real numbers |
| Scope creep (new IR features, tags, NLP) | High | High | Freeze scope/P0 list; code freeze 28 Dec 18:00; feature must replace a P0 or wait |
| Deployment/platform outage during judging | Medium | High | Recorded video + local run instructions + offline demo; submit live URL only if verified |
| Z3 slow on larger synthetic rule sets | Low (demo scale) | Medium | Demo has 2–4 rules; benchmark up to 50 rules; add timeouts; don't let untrusted rule counts explode |
| Confusion with prior art (SIRNA/AutoIoT) | Medium | Medium | State closest neighbours and the closed-loop difference upfront; cite prior art; don't overclaim novelty |
| Live Sarvam docs/endpoints differ from what we coded | Low–Medium | Medium | Docs fetched 2026-12-24; first task Day 1 is live smoke; fix requests immediately; keep endpoint constants in one module |
| Secrets leaked in repo/video/logs | Low | High | Keys only from env/secret store; check git diff and video frames before submission; `.env` ignored |
| Windows terminal can't render Devanagari/Tamil | Low | Low | Use UTF-8 terminal/VS Code; text output fallback in recording; CLI already reconfigures encoding |
| Team member unavailable | Medium | Medium | P0 list is small; solo-viable plan; daily end-of-day gates to catch slips early |

---

## 9. Leaderboard (10%) and judge-review (90%) levers

- **Judge review (primary):** clarity of problem, live "wow" moment (one concrete question in the user's language from a solver witness), depth of engineering (compiler/solver/deterministic runtime), honesty about limits, evidence (tests and measured live results), quality of demo/video/README.
- **Leaderboard (secondary):** if it rewards usage/metrics, the live service and Sarvam call volume can contribute; keep a simple counter and latency dashboard. Do not sacrifice correctness or evidence for leaderboard stunts.
- Make sure at least one Sarvam product is visibly load-bearing in the live demo: 105B extraction, Saaras codemix STT, and Bulbul TTS all appear in the flow.

---

## 10. Post-hackathon roadmap (if the project continues)

- **Weeks 1–2:** durable idempotency/outbox; auth/tenancy; PII redaction; structured logging; solver timeouts; endpoint hardening; extraction evaluation on 200+ real shopkeeper utterances with consent.
- **Month 1:** general localized clarification generation with verifier-checked evidence binding; broader rule language (multi-action, templates, arithmetic/aggregates); WhatsApp/voice-agent pilot with 3–5 SMBs; measure time saved and dispute rate.
- **Months 2–3:** integration with Sarvam Voice Agents as the default orchestration layer; publishing an Indic rule-verification benchmark; formal prior-art/patent review before any IP claims; pricing experiments.
