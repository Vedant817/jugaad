# JUGAAD

[![CI](https://github.com/Vedant817/jugaad/actions/workflows/ci.yml/badge.svg)](https://github.com/Vedant817/jugaad/actions/workflows/ci.yml)

**Spoken-language compiler and verifier for everyday rules.**  
Speak a rule in the language you think in. JUGAAD turns it into canonical typed IR, proves whether it disagrees with your other rules, asks **one specific question** about the conflict, rewrites the rule, and then executes it — deterministically, with a receipt.

> Hackathon track: **Resolution 05 — Stop Procrastinating** ("Build an agent that gets everyday tasks done for you"), Sarvam AI Year-End Hackathon, Dec 25–30, 2026.
>
> **Live demo:** https://jugaad-eight.vercel.app · **GitHub:** https://github.com/Vedant817/jugaad · **Demo videos:** [**Final judging demo, 1:53 (new)**](https://github.com/Vedant817/jugaad/releases/download/v0.1.0/JUGAAD-final-demo-2min.mp4) · [₹1 threshold challenge, 25s](https://github.com/Vedant817/jugaad/releases/download/v0.1.0/JUGAAD-one-rupee.mp4) · [guided demo, 10s](https://github.com/Vedant817/jugaad/releases/download/v0.1.0/jugaad-guided-demo.mp4) · [live UI walkthrough, 13s](https://github.com/Vedant817/jugaad/releases/download/v0.1.0/jugaad-live-walkthrough.mp4) · [offline CLI walkthrough, 73s](https://github.com/Vedant817/jugaad/releases/download/v0.1.0/jugaad-offline-walkthrough.mp4) · **Pitch deck (8 slides):** [docs/JUGAAD_PITCH_DECK.pdf](docs/JUGAAD_PITCH_DECK.pdf)
>
> **Start here (judges):** [docs/JUDGE_BRIEF.md](docs/JUDGE_BRIEF.md) — Track 05 pitch, 90-second reproducible walkthrough, verified CLI commands, and limits.
> **Submission pack:** [docs/SUBMISSION_PACK.md](docs/SUBMISSION_PACK.md) — Track 05 write-up, Sarvam product catalog (10 API-backed products, 10 Indian languages), feedback notes, and demo checklist.
>
> Status: **live on Vercel (`https://jugaad-eight.vercel.app`, serverless `/tmp` SQLite is ephemeral across cold starts; local `jugaad serve` uses durable SQLite or PostgreSQL via `JUGAAD_DATABASE_URL`) + Owner Inbox with interactive ₹1 balance probe & inspectable/removable saved tasks + Engine Inspector + mid-rewrite `/clarify` race guard + Samvaad OpenAPI 3.1 tools & HMAC-SHA256 webhooks (`on_start`/`on_end`) + Managed Agents (`chat.sarvamclaw.sarvam.ai`) REST client (live agent created `01MAY38K6W1FCF0AW775JHJSAR`) + 10-product Sarvam API layer + 10 Indian languages. Latest checks: `273` offline tests green (`120` core/Z3 + `76` Sarvam/eval + `39` UI/service + `33` durability/agents + `5` tooling), `87.9%` line coverage ([EVALUATION §3.18](docs/EVALUATION.md#318-measured-line-coverage-over-the-fast-suite-2026-12-26-p2-13)), seeded benchmark `225` pairs (`TP 154 / FP 0 / FN 0`, [§3.19](docs/EVALUATION.md#319-seeded-benchmark-conflict-accuracy-vs-brute-force-oracle--solver-scaling-2026-12-26-p2-10)). Live Sarvam verification ([§3.16](docs/EVALUATION.md#316-frozen-live-dev--first-heldout-evidence-2026-12-25) + [§3.21](docs/EVALUATION.md#321-live-day-4-verification-fresh-10-language-heldout-20-clip-voice-clarification-and-full-api-matrix-2026-12-28)): fresh 10-language heldout **`10/10` exact & behavioral (`320 ms p50`)**, live 20-clip synthetic clarification across 10 languages **`16/20` correct, `4/20` fail-closed rejected, `0` false positives, `0` false negatives (`828 ms` median)**, and live API checks `OK` across Mayura, Prism, Token Factory (`gemma4` + `768`-d embeddings), Dictate, Bulbul, Saaras, Document AI, Content Studio, and Managed Agents. Still unverified: real human microphone WER, native-speaker review of 7 added language fixtures, live Samvaad console call, and external WhatsApp/SMS delivery.** See [Limits](#limits--honest-status).

---

## The live UI in 3 beats

Captured from the deployed app ([jugaad-eight.vercel.app](https://jugaad-eight.vercel.app), offline fixture mode — no key needed to try it):

| 1–2 · Z3 finds the witness, asks one question | 3 · Resolved, then executed with a receipt |
| --- | --- |
| ![Z3 boundary witness Sunday Kumar ₹5,001 with one Hinglish question and quick replies](docs/assets/live-witness.png) | ![Verified clean after preferring R2, with deterministic execution receipt](docs/assets/live-executed.png) |

1. **Compile & Verify** — two Hinglish rules compile to typed IR (fingerprint `77fd09e2…`); Z3 reports **1 conflict** and the boundary witness **Sunday · Kumar · ₹5,001 · 00:00**.
2. **One question** — *"Agar Sunday ho aur Kumar ji ka udhaar ₹5,001 ho, toh kya aapko notification chahiye?"* with quick replies (the same question can be re-asked via Mayura translate / Bulbul TTS).
3. **Resolve → execute** — the answer compiles into an exception, Z3 re-proves **Verified clean**, and execution produces a deterministic receipt (`rcpt_ac853f…`) instead of an LLM guess. Full gallery: `docs/assets/live-hero.png`, `docs/assets/live-clarified.png`.

### Owner Inbox & interactive ₹1 threshold challenge (live, 2026-12-27)

Captured from [jugaad-eight.vercel.app](https://jugaad-eight.vercel.app) — compare ₹5,000 → ₹8,000 across the synthetic 6-row credit ledger (`4 → 1` reminders, `3` changed rows), test any balance with the **₹1 probe**, and save/clear tasks locally in `localStorage` with zero dispatches:

![Live Owner Inbox showing ₹5,000 to ₹8,000 comparison, interactive ₹1 balance probe at ₹8,001, and plain-language table rows](docs/assets/live-owner-inbox.png)

## Why this exists

LLM voice agents can understand "Sunday ko kisi ke liye notification nahi chahiye", but they cannot prove what happens when that rule collides with "udhaar 5000 se zyada ho toh notify karo", and they should not be trusted to execute the result.

JUGAAD separates **understanding** from **correctness**:

| Stage | Who does it | Trust level |
|---|---|---|
| Hear speech, extract candidate rules | Sarvam Saaras v4 → Sarvam 105B (JSON-schema structured output) | Untrusted proposal |
| Validate, type-check, canonicalise | `compiler.py` + `ir.py` | Trust boundary |
| Detect conflicts, dead rules, overrides, semantic differences | Z3 via `verifier.py` | Source of truth |
| Ask one witness-based question, compile the answer into an exception | `explanation.py` + `verifier.resolve_conflict` | Deterministic |
| Execute, dry-run, replay idempotently, explain | `runtime.py` + `explanation.py` | Deterministic, no LLM |

**Zero AI where trust matters:** `compiler.py`, `verifier.py` (Z3 / monadic solver), the Owner Inbox `₹1` balance probe, `422` refusal gates, `Undo`, and idempotent receipt execution run **100% pure deterministic code — no AI in the loop.**

### The 30-second example

Two rules, spoken in Hinglish, both priority 0:

- **R1**: `balance > 5000 AND name != 'Sharma'` → `notify(owner)`
- **R2**: `day == 'sunday'` → `suppress_notify(owner)`

Z3 finds a **boundary witness**: `customer.balance=5001, customer.name='Kumar', context.day='sunday', context.hour=0`.  
JUGAAD turns that witness into one question:

> **hi-Latn:** Agar Sunday ho aur Kumar ji ka udhaar ₹5,001 ho, toh kya aapko notification chahiye?  
> **hi-IN:** अगर रविवार हो और Kumar जी का उधार ₹5,001 हो, तो क्या आपको सूचना चाहिए?  
> **mr-IN:** जर रविवार असेल आणि Kumar यांचे उधार ₹5,001 असेल, तर तुम्हाला सूचना हवी का?  
> **ta-IN:** Sunday annaikku Kumar-oda udhaar ₹5,001 irundha, ungalukku notification venuma?

User: *"Sunday ko bhi bhej do"* → R1 wins → R2's guard becomes `day == 'sunday' AND NOT(balance > 5000 AND name != 'Sharma')` → re-verification passes → the result has the **same semantic fingerprint as the hand-resolved fixture**. Runtime: Sunday + Kumar + ₹6,000 → `notify(owner)` delivered once, receipt `rcpt_8e8f8a8b…`; replay with the same idempotency key → `replayed=True`, nothing dispatched again; Sunday + Sharma → suppressed; Monday + ₹5,000 → nothing.

---

## What is genuinely different

1. **Language-invariant semantic identity.** The same policy authored in Hinglish, Hindi, Marathi and Tamil compiles to one canonical IR and one semantic fingerprint (`77fd09e2…`). IDs, rule order, provenance, language and parser are excluded from the hash.
2. **Counterexample-guided clarification.** Instead of saying "these rules conflict" or asking the user to read logic, JUGAAD asks about the **solver's concrete boundary witness** in the user's language. The answer compiles to precedence: the loser gets `loser_guard AND NOT(winner_guard)`.
3. **LLM proposes, compiler decides, runtime executes.** The model never executes anything. Invalid or hallucinated fields fail closed at compile time; unresolved conflicts fail closed at execution time.
4. **Evidence-bound explanations.** Questions, conflict explanations and receipt narratives are generated deterministically from the IR, witness or receipt. No LLM is in the loop — "no evidence, no claim".
5. **Dead rules with a deletion-minimal unsat core; overridden rules with priorities.**
6. **Semantic diff with a smallest counterexample.** "Edit in Marathi, change threshold 5000 → 8000" is proven non-equivalent with witness `balance=5001, Monday, Kumar`: old notifies, new does nothing.
7. **Side effects you can audit.** Dry-run, content-addressed receipt, idempotency key, injected dispatcher, audit log.

> **Novelty, honestly:** every individual ingredient has prior art (controlled natural languages, LLM→DSL business rules, SMT policy analysis, IoT trigger-action conflict detection, code-mixed Indic datasets and voice-agent platforms). As of **2026-12-24**, we did not find an existing product or paper that closes the complete loop for spoken code-mixed Indic everyday rules. This is a literature/landscape finding, **not** a legal novelty guarantee; no patent search was performed. Details, closest systems and falsification criteria: [research/gap-and-novelty.md](research/gap-and-novelty.md) and [research/prior-art.md](research/prior-art.md).

---

## Quickstart

Requirements: Python ≥ 3.10 (built and tested here on Python 3.14.10) and `z3-solver` (5.5.0 in this environment).

```powershell
# Windows PowerShell, from the project root
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\python -m pip install -e .
.\.venv\Scripts\python -m unittest discover -s tests -v
.\.venv\Scripts\python -m jugaad.cli demo
```

```bash
# Git Bash / Unix-like shell, from the project root
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt
.venv/Scripts/python -m pip install -e .
.venv/Scripts/python -m unittest discover -s tests -v
.venv/Scripts/python -m jugaad.cli demo
```

No API key is needed for the offline demo or tests. `FixtureParser` is an **oracle lookup table of the utterances declared in `fixtures/sessions/`** so the demo and tests exercise the real compiler, verifier, clarification and runtime without the network. It is not a general natural-language parser.

### CLI

| Command | What it does |
|---|---|
| `python -m jugaad.cli demo` | Full end-to-end narrative (same report the tests assert on) |
| `python -m jugaad.cli demo --json` | Machine-readable report |
| `python -m jugaad.cli sessions` | List fixture sessions |
| `python -m jugaad.cli ir SESSION` | Compile a session and print canonical IR + fingerprint |
| `python -m jugaad.cli analyze SESSION` | Run dead-rule / conflict / override analysis |
| `python -m jugaad.cli diff OLD NEW` | Prove equivalence or print counterexample explanations |
| `python -m jugaad.cli serve --port 8000` | HTTP service + demo UI at `http://127.0.0.1:8000/` (SQLite DB `jugaad.db`, override with `--db`/`$JUGAAD_DB`) |

### HTTP service

`POST /compile` `{utterances, lang_hint?, parser?: "fixture"|"sarvam"}` → IR + fingerprint (stored) ·
`POST /analyze` `{fingerprint|session|program, lang?}` → analysis + explanations + witness questions ·
`POST /clarify` `{…, answer, lang?}` → rewritten program + re-analysis ·
`POST /execute` `{…, event, state, idempotency_key?, dry_run?}` → durable receipt (receipt + idempotency key commit **before** dispatch; every dispatch attempt recorded; conflicted programs → 409, never executed) ·
`POST /explain`, `POST /diff`, `GET /receipts/{id}`, `GET /health`, `POST /transcribe`, `POST /speak` (Sarvam; 503 without a key).
Program sources: a stored `fingerprint`, a fixture `session` name, or an inline `program` (`{"rules": […]}`) with optional `schema`. Errors are a JSON envelope `{"error": {"type", "message", "diagnostics?"}}` — no stack traces to clients.

An archived run of the demo output is in [examples/demo-output.txt](examples/demo-output.txt) (text) and [examples/demo-output.json](examples/demo-output.json) (machine-readable report).

### Live Sarvam path (requires a key; frozen results in [EVALUATION.md §3.16](docs/EVALUATION.md#316-frozen-live-dev--first-heldout-evidence-2026-12-25))

```powershell
$env:SARVAM_API_KEY = "..."   # never commit this
.\.venv\Scripts\python scripts\live_smoke.py --verbose
# optional:
.\.venv\Scripts\python scripts\live_smoke.py --audio .\sample.wav --tts --out-dir .\tmp
```

`scripts/live_smoke.py` makes the live calls explicit: two structured-output chat completions → compile → Z3 analysis, optional Saaras v4 transcription and Bulbul v4 Flash synthesis. Without a key it exits with code 2 and makes **no network call**. See [Sarvam integration](#sarvam-integration) for the exact documented contract.

---

## What works today

| Area | Status | Evidence |
|---|---|---|
| Typed IR, schema validation, canonicalisation, semantic fingerprint | Working, tested | `src/jugaad/ir.py`, `tests/test_ir.py` |
| Candidate → typed IR compiler with aggregated diagnostics | Working, tested | `src/jugaad/compiler.py`, `tests/test_compiler.py` |
| Z3 analysis: conflicts + boundary witnesses, dead rules + MUS, overrides, semantic diff | Working, tested | `src/jugaad/verifier.py`, `tests/test_verifier.py` |
| Clarification questions (hi-Latn, hi-IN, mr-IN, ta-IN, en-IN), answer interpretation, IR rewrite, re-verification | Working, tested (shopkeeper witness shape; fallback English) | `src/jugaad/explanation.py`, `tests/test_explanation.py` |
| Deterministic runtime: state validation, evaluation, priority resolution, dry-run, receipts, idempotency, audit log, injected dispatcher | Working, tested (library `Executor` is in-memory; the service layer below adds durability) | `src/jugaad/runtime.py`, `tests/test_runtime.py` |
| Offline fixture pipeline (`FixtureParser`, six sessions) | Working, tested | `src/jugaad/parsers.py`, `src/jugaad/fixtures.py`, `tests/test_parsers.py` |
| End-to-end demo + CLI | Working, tested | `src/jugaad/demo.py`, `tests/test_demo.py` |
| HTTP service (`/compile /analyze /clarify /execute /explain /diff /transcribe /speak`, `/health`, `/receipts`) + demo UI | Working, tested incl. real HTTP round-trip and restart-persistence | `src/jugaad/service.py`, `tests/test_service.py` |
| Durable SQLite store: programs by fingerprint, receipts, idempotency keys, dispatch attempts (receipt commits before dispatch) | Working, tested (single-process) | `src/jugaad/store.py` |
| Extraction eval set: 40 utterances (5 languages, dev/heldout, 34 in-scope with golden rules) + `eval_extraction.py` (golden/recordings/live modes, exact + behavioral metrics) | Frozen live dev + first heldout reports in [EVALUATION.md §3.16](docs/EVALUATION.md#316-frozen-live-dev--first-heldout-evidence-2026-12-25) ([dev](docs/evidence/2026-12-25-dev.json), [heldout](docs/evidence/2026-12-25-heldout.json)); prior snapshot in §3.15 | `eval/`, `scripts/eval_extraction.py`, `tests/test_eval_set.py`, `tests/test_eval_metrics.py` |
| Brute-force cross-check of verifier vs exhaustive enumeration (588-state grid), `analyze()` timings at 10/25/50 rules | 0 mismatches on seeded runs; see EVALUATION | `scripts/bench_bruteforce.py`, `tests/test_bruteforce.py` |
| Sarvam client: `sarvam-105b-conversations` structured extraction, Saaras v4 STT, Bulbul v4 Flash TTS, `SarvamParser` | Stub-tested contracts + frozen live dev/heldout & 3/3 synthetic voice passes in [EVALUATION.md §3.16](docs/EVALUATION.md#316-frozen-live-dev--first-heldout-evidence-2026-12-25) (prior §3.15); narrow fail-closed threshold guard (digits + simple word-numbers); no human speech proof | `src/jugaad/sarvam.py`, `tests/test_sarvam.py` |
| Live smoke & voice acceptance scripts | 3/3 consecutive synthetic dry-run passes recorded in [EVALUATION.md §3.16](docs/EVALUATION.md#316-frozen-live-dev--first-heldout-evidence-2026-12-25) (prior 2/3 in §3.15); no-key exit path is code 2 | `scripts/live_smoke.py`, `scripts/voice_acceptance.py`, `tests/test_voice_acceptance.py` |
| Live deployment, optional bearer auth (`/execute`, `/agent/tools/*`), Samvaad HMAC-SHA256 webhooks, PostgreSQL backend (`JUGAAD_DATABASE_URL`), GitHub Actions CI | Working, tested | `vercel.json`, `api/index.py`, `src/jugaad/agent_tools.py`, `src/jugaad/store.py`, `.github/workflows/ci.yml` |
| Owner Inbox + interactive ₹1 balance probe + clear-local-tasks privacy control + simulated Samvaad contract trace inspector | Working, tested | `src/jugaad/ui/`, `tests/test_ui.py` |
| Managed Agents (`chat.sarvamclaw.sarvam.ai` — Cowork platform) draft-only REST client & morning-review schedule bundle | Live draft-only agent created (`01MAY38K6W1FCF0AW775JHJSAR`, [§3.21](docs/EVALUATION.md#321-live-day-4-verification-fresh-10-language-heldout-20-clip-voice-clarification-and-full-api-matrix-2026-12-28)); unattended cron & Cowork credit unconfirmed | `src/jugaad/managed_agents.py`, `examples/managed-agents/`, `tests/test_managed_agents_client.py` |
| Telephony / external WhatsApp or SMS delivery / multi-tenant production auth | Not started (local recording dispatcher only) | — |

Test suite: **273 offline tests** passing across 27 unittest files (`120` core/Z3 + `76` Sarvam/eval + `39` UI/service + `33` durability/agents + `5` tooling; run `python -m unittest discover -s tests` to reproduce), **87.9% line coverage** over the fast suite ([EVALUATION.md §3.18](docs/EVALUATION.md#318-measured-line-coverage-over-the-fast-suite-2026-12-26-p2-13)), and **225 seeded conflict pairs** (`TP 154 / FP 0 / FN 0`, [§3.19](docs/EVALUATION.md#319-seeded-benchmark-conflict-accuracy-vs-brute-force-oracle--solver-scaling-2026-12-26-p2-10)). Full evidence matrix and gaps: [docs/EVALUATION.md](docs/EVALUATION.md).

---

## Repository map

```text
jugaad/
├─ README.md                     you are here
├─ LICENSE                       MIT
├─ pyproject.toml, requirements.txt
├─ src/jugaad/
│  ├─ ir.py                      schema, formula AST, actions, canonicalisation, fingerprint
│  ├─ compiler.py                candidate JSON → typed IR; diagnostics
│  ├─ verifier.py                Z3: dead rules/MUS, conflicts/witness, overrides, resolve, semantic diff
│  ├─ runtime.py                 deterministic executor, receipts, dry-run, idempotency, audit log
│  ├─ explanation.py             evidence-bound text, clarification questions, answer → IR rewrite
│  ├─ fixtures.py, parsers.py    fixture loading, FixtureParser, compile_utterances/compile_session
│  ├─ sarvam.py                  Sarvam 105B / Saaras v4 / Bulbul v4 Flash client + SarvamParser
│  ├─ store.py                   SQLite programs/receipts/idempotency/dispatch store
│  ├─ service.py                 HTTP API + demo UI (ThreadingHTTPServer, stdlib only)
│  ├─ demo.py, cli.py, __main__.py
├─ fixtures/
│  ├─ schema.json                customer{balance:int 0..1000000, name:str}, context{day:enum, hour:int 0..23}
│  └─ sessions/*.json            hinglish/hindi/marathi/tamil baselines + resolved 5000 + Marathi edit 8000
├─ tests/                        27 unittest files, no network
├─ eval/                         40-utterance extraction eval set + README (golden rules, dev/heldout)
├─ scripts/live_smoke.py         live Sarvam smoke check
├─ scripts/voice_acceptance.py   voice round-trip acceptance check (synthetic or user-supplied audio)
├─ scripts/eval_extraction.py    golden/recordings/live extraction scoring (exact + behavioral metrics)
├─ scripts/bench_bruteforce.py   verifier vs exhaustive enumeration + analyze() timings
├─ examples/demo-output.txt      recorded CLI demo output
├─ examples/demo-output.json     recorded CLI demo report (machine-readable)
├─ docs/
│  ├─ JUDGE_BRIEF.md             Track 05 pitch, 90-second walkthrough, verified CLI commands
│  ├─ evidence/                  frozen live dev/heldout (2026-12-25), Day-4 matrix & evals (2026-12-28), demo videos
│  ├─ SPEC.md                    requirements, formal semantics, acceptance criteria
│  ├─ IR.md                      IR and candidate JSON reference, diagnostics
│  ├─ ARCHITECTURE.md            components, trust boundaries, algorithms, production path
│  ├─ DEMO_SCRIPT.md             90-second and 4-minute demo scripts, Q&A, preflight
│  ├─ HACKATHON_PLAN.md          track fit, Dec 25–30 plan, scope, risks, submission checklist
│  └─ EVALUATION.md              claim → evidence matrix, what is not proven, next experiments
└─ research/
   ├─ README.md                  research index, method, cut-off, limits
   ├─ prior-art.md               landscape by cluster and comparison
   ├─ gap-and-novelty.md         gap thesis, differentiators, claims ladder, falsifiers
   ├─ sources.md                 cited sources with URLs and verification status
   └─ RESEARCH_NOTES.md          dated working log, dead ends, open questions
```

---

### Sarvam integration (10 documented products, 10 Indian languages)

All endpoints and model IDs below come from `docs.sarvam.ai` pages (verified 2026-12-24 / 2026-12-25):

| # | Sarvam product | Model | Endpoint in `jugaad` | Role | Verification status |
|---|---|---|---|---|---|
| 1 | **Sarvam 105B** | `sarvam-105b-conversations` | `POST /v2/chat/completions` | Structured candidate rule extraction (untrusted) | Live dev/heldout (§3.16) + **10/10 fresh heldout (§3.21, 320 ms p50)** |
| 2 | **Saaras v4** | `saaras:v4` (`codemix`) | `POST /speech-to-text` | Speech → code-mixed transcript | 3/3 synthetic (§3.16) + **20-clip 10-lang check (§3.21: 16/20, 4 rejected, 0 FP/FN)** |
| 3 | **Bulbul TTS** | `bulbul:v4-flash` / `bulbul:v3` | `POST /text-to-speech` | Speak questions & receipts across 10 Indian langs + `en-IN` | 3/3 synthetic (§3.16) + **20-clip 10-lang check (§3.21)** |
| 4 | **Mayura / Translate** | `mayura:v1` | `POST /translate` | Placeholder-locked translation (`₹5,001`, names, `rcpt_...` immutable) | **Live verified (§3.21)** (`₹5,001` & `Kumar` preserved) |
| 5 | **Sarvam Prism** | `sarvam-prism` | `POST /v2/systemone` | Calibrated probability gate for clarification answers & in-scope check | **Live verified (§3.21)** (`suppress=0.939`, `notify=0.941`, `0` output tokens) |
| 6 | **Token Factory** | `gemma4`, `embeddinggemma-2` | `POST /v2/chat/completions`, `POST /v2/embeddings` | Cross-model consensus check via Z3 `semantic_diff` + duplicate embeddings | **Live verified (§3.21)** (`gemma4` consensus + `2×768`-d embeddings) |
| 7 | **Dictate** | `dictate-v1` | `POST /v2/dictate` | Clean formatted multi-rule dictation (maps Odia `od-IN` → `or-IN`) | **Live verified (§3.21)** |
| 8 | **Document AI** | `sarvam-vision-v1` | `POST /doc-ai/v1/job/parse` | Parse printed/handwritten shop policy sheets into ordered blocks | **Live verified (§3.21)** (`3` blocks parsed from PDF policy sheet) |
| 9 | **Voice Agents (Samvaad)** | HTTPS API tools + HMAC webhooks | `GET /agent/openapi.json`, `GET /agent/blueprint`, `POST /agent/tools/*`, `POST /agent/hooks/on-{start,end}`, `POST /agent/simulate-trace` | OpenAPI 3.1 `paths` (3 `run` tools) + `webhooks` (`on_start`/`on_end`) with HMAC-SHA256 verification + trace simulator; `examples/samvaad/` | Live HTTPS contract verified + **credited on board (`10/11`)** (actual console call pending) |
| 10 | **Content Studio (Dubbing)** | Dubbing API | `POST /dubbing/jobs`, `GET /dubbing/jobs/{id}` | Dub rule-briefing videos & walkthroughs into 10 Indian langs (`+ en-IN, as-IN`, `od-IN → or-IN`, `editor_flow=false`) | **Live verified (§3.21)** (`create_dubbing_job` HTTP 200 success) |

*(**Managed Agents / Cowork platform** wired via `src/jugaad/managed_agents.py` and `examples/managed-agents/` targeting `https://chat.sarvamclaw.sarvam.ai` (`X-Panja-Origin: managed_agents`). **Live verified (§3.21):** created draft-only agent `jugaad-morning-ledger-review` (`id: 01MAY38K6W1FCF0AW775JHJSAR`, `sandbox`/`code_mode` off). Unattended schedule execution and hackathon `Cowork` credit remain unconfirmed.)*

**10 Indian languages supported:** Hindi (`hi-IN`), Bengali (`bn-IN`), Gujarati (`gu-IN`), Kannada (`kn-IN`), Malayalam (`ml-IN`), Marathi (`mr-IN`), Odia (`od-IN` / Dictate `or-IN`), Punjabi (`pa-IN`), Tamil (`ta-IN`), Telugu (`te-IN`) — plus Hinglish (`hi-Latn`) and English (`en-IN`). All 10 Indian-language sample sessions share the canonical semantic fingerprint `77fd09e2e794ae6ebd7645dc2be8f00ff6d9384ab4a42b065d155fd2a4e796e9`. Note: the 7 languages added on 2026-12-25 (`bn`, `gu`, `kn`, `ml`, `od`, `pa`, `te`) use translated fixture sessions and template-based clarification prompts pending native-speaker review.

**What is verified:** request shapes, schema shape, fail-closed parsing of malformed model output, sequential rule IDs, provenance attachment, multipart layout, base64 decoding, placeholder-locked translation integrity, Prism threshold gating, cross-model Z3 disagreement counterexamples, Dictate Odia code mapping, Document AI polling/reading order, and Samvaad OpenAPI/auth — all offline-tested. Frozen live dev + first heldout results and 3/3 synthetic voice dry-run passes (Sarvam 105B, Saaras v4, Bulbul v4 Flash) are recorded in [docs/EVALUATION.md §3.16](docs/EVALUATION.md#316-frozen-live-dev--first-heldout-evidence-2026-12-25) (prior intermediate snapshot in §3.15).

**What is NOT verified:** real human speech/microphone accuracy, native-speaker review of the 7 newly added languages, live Samvaad console/telephony voice call, unattended Managed Agents cron run, external notification delivery, rate limits, live Postgres boot (`docker compose up`), and production reliability. The threshold guard is narrow: it covers digit and simple word-number amounts, and abstains on ambiguous/multiple amounts. (All 10+1 Sarvam REST integrations now have dated live API smoke evidence in [docs/EVALUATION.md §3.21](docs/EVALUATION.md#321-live-day-4-verification-fresh-10-language-heldout-20-clip-voice-clarification-and-full-api-matrix-2026-12-28).)

### Architecture (trust boundary)

```mermaid
flowchart LR
  U["Shopkeeper (Voice / Text / Policy Sheet)"] --> STT["Saaras v4 / Dictate / Doc AI"]
  STT --> P1["Sarvam 105B (+ Token Factory cross-check)"]
  P1 --> C["compiler.py (typed IR trust boundary)"]
  C --> Z["verifier.py (Z3 conflicts, MUS, diff)"]
  Z -->|Conflict| Q["Witness question (10 Indian langs + Mayura locked)"]
  Q --> TTS["Bulbul TTS"]
  Q --> A["Reply (regex cues / Sarvam Prism gate)"]
  A --> Z
  Z -->|Clean| R["runtime.py + SQLite store (receipt before dispatch)"]
  R --> E["Deterministic receipt & explanation"]
  VA["Samvaad Voice Agent"] -.->|OpenAPI tools| C
```

### Walkthrough videos

- **₹1 threshold challenge (25s, captioned — Owner Inbox ₹5,000 → ₹8,000):** [JUGAAD-one-rupee.mp4](https://github.com/Vedant817/jugaad/releases/download/v0.1.0/JUGAAD-one-rupee.mp4) (also at [docs/evidence/JUGAAD-one-rupee.mp4](docs/evidence/JUGAAD-one-rupee.mp4)).
- **Guided demo (10s, “Start the demo”):** [jugaad-guided-demo.mp4](https://github.com/Vedant817/jugaad/releases/download/v0.1.0/jugaad-guided-demo.mp4).
- **Live UI walkthrough (13s, recorded on the deployed site):** [jugaad-live-walkthrough.mp4](https://github.com/Vedant817/jugaad/releases/download/v0.1.0/jugaad-live-walkthrough.mp4) — Compile & Verify → Z3 witness (Sunday · Kumar · ₹5,001) → answer "Skip Sunday" → Verified clean → execution receipt.
- **Teach-back safety clip (~30s):** [docs/evidence/teach-back.mp4](docs/evidence/teach-back.mp4) — ambiguous/injection refusal + read-back + undo; stops before execute.
- **Offline CLI walkthrough (73s, 1080p):** [docs/evidence/jugaad-offline-walkthrough.mp4](docs/evidence/jugaad-offline-walkthrough.mp4).

---

## Limits & honest status

### Engineering limits → fixes (verified)

| Limit we hit | Fix shipped | Verified result |
|---|---|---|
| Strict `>` weakened to `>=` on Hinglish thresholds (`5000 se zyada`) | Contrasting prompt examples + narrow fail-closed guard | Dev equivalence `13/16 → 15/16` (`EVALUATION.md §3.15–3.16`) |
| Word-numbers (`ek hazar se zyada`) slipped past digit-only guard | Hinglish + English word-number parser with fail-closed abstention on ambiguity | Regression-tested in `tests/test_sarvam.py` |
| Z3 solver latency (`94 / 256 / 726 ms` at 10/25/50 rules) | Monadic fast verifier with Z3 fallback + timeout guard | `0.7 / 0.8 / 2.2 ms` median (`85×–1,001×` faster; 225 seeded pairs `TP154/FP0/FN0`, `§3.19`) |
| Odia language code split (`od-IN` vs `or-IN`) across Sarvam APIs | Canonical mapping helpers (`dictate_language_code`, `dubbing_language_code`) | Offline contract-tested across Dictate & Dubbing |
| Unclear / injection replies (`mat bata dena`, override phrasing) | Negative-first cues + Prism disagreement `422` gate | `20/20` probes across 10 languages, `0` mistaken sends (`§3.20`) |

- **Live Sarvam evidence uses synthetic audio and dry-run voice acceptance.** See [docs/EVALUATION.md §3.16](docs/EVALUATION.md#316-frozen-live-dev--first-heldout-evidence-2026-12-25) (prior §3.15); human speech accuracy, demo video, and external notification delivery remain unproven, and the parser's threshold guard is narrow (digits + simple word-numbers; abstains otherwise).
- **`FixtureParser` is not an NL parser.** It normalizes Unicode/case/whitespace and looks up the hand-authored utterances in `fixtures/sessions/`. All four language sessions are hand-authored fixtures that compile to the same semantics. Generalization to unseen phrasing is untested.
- **Clarification is intentionally narrow.** Question templates handle the demo witness shape (`customer.balance`, `customer.name`, `context.day`); anything else falls back to an English witness question. Answer interpretation is a negative-first regex cue list for romanized Hinglish, Hindi, Marathi, Tamil and English; arbitrary or mixed answers fail closed with `ClarificationError` and should trigger a re-ask. This is not general NLU.
- **Prototype rule language is small.** One guard → one action, bounded typed fields, no quantifiers, no temporal operators, no state updates, no multi-action rules. An `in`/`not_in` set is canonicalised and finite; strings are unbounded.
- **Conflict definition is pairwise** (same event, same effect key, same priority, different effect values, jointly satisfiable guards). Priority resolution and dead rules cover common cases; richer interaction analyses are future work.
- **Durability is service-single-process.** The library `Executor` is still in-memory; the HTTP service persists programs/receipts/idempotency/dispatch attempts in SQLite (receipt commits before dispatch) and survives restarts — verified by test. There is no multi-process/multi-tenant deployment, authentication, or exactly-once guarantee against a crashing dispatcher yet; dispatch attempts are recorded for recovery instead. The default service dispatcher only records actions in-process (no WhatsApp/SMS or other external send), and replaying a stored idempotency key returns the stored receipt without dispatching again.
- **Witness names are synthetic.** `Kumar`, `Sharma`, etc. are deterministic candidate strings so explanations are stable. Real deployments must not leak customer PII through witnesses; see [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).
- **Novelty is a search finding, not legal advice.** No patent search; web search tooling was partially blocked; see [research/README.md](research/README.md).

---

## Applied: verifying compliance policy before execution

The same compiler → Z3 verifier → witness question → rewrite → receipt pipeline applies directly to KYB/compliance policies. See [examples/aiprise_policy/](examples/aiprise_policy/) for a standalone policy encoding UBO ownership threshold (`>= 25%`), prohibited industries (`crypto`, `gambling`), and an established-merchant fast-track suppression rule (`>= $1M` revenue, `>= 365` domain age, excluding `gambling`).

```powershell
.\.venv\Scripts\python examples\aiprise_policy\run_demo.py
```

Z3 detects the overlap between escalation (`R1`) and fast-track suppression (`R2`), blocks execution while conflicted, asks one witness-based question, rewrites `R2` once compliance chooses `R1` to win, re-verifies clean, and emits content-addressed, idempotent receipts for escalated, suppressed, and no-op KYB submissions (`tests/test_aiprise_policy.py`).

## Where to go next

1. **Run `scripts/live_smoke.py`** with a key; record raw candidates, failures, then score the 40-utterance eval set live (`scripts/eval_extraction.py --mode live`) and replay recordings offline.
2. Harden the service for deployment: auth/tenancy, solver timeouts, structured logging, real notification sinks; optionally wire Sarvam Voice Agents as the orchestrator calling `/analyze` + `/execute` + `/explain`.
3. Replace regex clarification interpretation with a **constrained localizer/generator** where the witness and rule choice stay solver-derived; keep deterministic fallbacks.
4. Expand the rule language and evaluation set (see [docs/EVALUATION.md](docs/EVALUATION.md) and [docs/HACKATHON_PLAN.md](docs/HACKATHON_PLAN.md)).

License: MIT — see [LICENSE](LICENSE).  
Docs index: [JUDGE_BRIEF](docs/JUDGE_BRIEF.md) · [SPEC](docs/SPEC.md) · [IR](docs/IR.md) · [ARCHITECTURE](docs/ARCHITECTURE.md) · [DEMO_SCRIPT](docs/DEMO_SCRIPT.md) · [HACKATHON_PLAN](docs/HACKATHON_PLAN.md) · [EVALUATION](docs/EVALUATION.md) · [Research](research/README.md)
