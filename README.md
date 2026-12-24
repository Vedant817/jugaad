# JUGAAD

**Spoken-language compiler and verifier for everyday rules.**  
Speak a rule in the language you think in. JUGAAD turns it into canonical typed IR, proves whether it disagrees with your other rules, asks **one specific question** about the conflict, rewrites the rule, and then executes it — deterministically, with a receipt.

> Hackathon track: **Resolution 05 — Stop Procrastinating** ("Build an agent that gets everyday tasks done for you"), Sarvam AI Year-End Hackathon, Dec 25–30, 2026.
> Status: **offline prototype verified (105 tests passing); live Sarvam API path written against docs.sarvam.ai but not yet exercised live (no `SARVAM_API_KEY` in the build environment).** See [Limits](#limits--honest-status).

---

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

An archived run of the demo output is in [examples/demo-output.txt](examples/demo-output.txt) (text) and [examples/demo-output.json](examples/demo-output.json) (machine-readable report).

### Live Sarvam path (requires a key; not yet verified live here)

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
| Deterministic runtime: state validation, evaluation, priority resolution, dry-run, receipts, idempotency, audit log, injected dispatcher | Working, tested (in-memory state only) | `src/jugaad/runtime.py`, `tests/test_runtime.py` |
| Offline fixture pipeline (`FixtureParser`, six sessions) | Working, tested | `src/jugaad/parsers.py`, `src/jugaad/fixtures.py`, `tests/test_parsers.py` |
| End-to-end demo + CLI | Working, tested | `src/jugaad/demo.py`, `tests/test_demo.py` |
| Sarvam client: 105B structured extraction, Saaras v4 STT, Bulbul v4 Flash TTS, `SarvamParser` | Implemented against docs.sarvam.ai, **stub-tested only, never called live** | `src/jugaad/sarvam.py`, `tests/test_sarvam.py` |
| Live smoke script | Written, `--help` and no-key exit path checked, **never run live** | `scripts/live_smoke.py` |
| Web/voice UI, persistent store, telephony, auth | Not started | — |

Test suite at time of writing: **105 tests, all passing** (`python -m unittest discover -s tests`). Full evidence matrix and gaps: [docs/EVALUATION.md](docs/EVALUATION.md).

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
│  ├─ demo.py, cli.py, __main__.py
├─ fixtures/
│  ├─ schema.json                customer{balance:int 0..1000000, name:str}, context{day:enum, hour:int 0..23}
│  └─ sessions/*.json            hinglish/hindi/marathi/tamil baselines + resolved 5000 + Marathi edit 8000
├─ tests/                        8 unittest files, 105 tests, no network
├─ scripts/live_smoke.py         live Sarvam verification once a key exists
├─ examples/demo-output.txt      recorded CLI demo output
├─ examples/demo-output.json     recorded CLI demo report (machine-readable)
├─ docs/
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

## Sarvam integration

All endpoints and model IDs below come from `docs.sarvam.ai` pages fetched on 2026-12-24 (see [research/sources.md](research/sources.md) `[S25]`–`[S29]`):

| Purpose | Model | Endpoint in `sarvam.py` | Request notes |
|---|---|---|---|
| Candidate extraction | `sarvam-105b` (`DEFAULT_CHAT_MODEL`); `sarvam-105b-conversations` available for realtime voice | `POST /v2/chat/completions` | `api-subscription-key` header; `response_format: {"type":"json_schema","json_schema":{"name":"jugaad_rules","strict":true,"schema":…}}`; output is untrusted and compiled afterwards |
| Speech → text | `saaras:v4` | `POST /speech-to-text` | multipart `file`, `model`, `mode` (default `codemix`), `language_code` (default `unknown`) |
| Text → speech | `bulbul:v4-flash` | `POST /text-to-speech` | JSON `text`, `language_code`, `speaker`, `model`; decodes `audios[0]` base64 to WAV bytes |

Default speakers in code are from the current Bulbul v4 Flash voice list: `kavya_hi_conversational` (hi-IN), `ishita_mr_conversational` (mr-IN), `thenmozhi_ta_customer` (ta-IN), `simran_en_customer` (en-IN).

**What is verified:** request shapes, schema shape, fail-closed parsing of malformed model output, sequential rule IDs, provenance attachment, multipart layout and base64 decoding — all with stubbed transports in `tests/test_sarvam.py`.

**What is NOT verified:** any live call. Real structured-output adherence, extraction accuracy on code-mixed speech, latency, rate limits and voice quality are unknown until `scripts/live_smoke.py` is run with a real key. The first action on day 1 is to run it.

Sarvam Voice Agents expose HTTP API tools callable mid-call ([S29]); the natural production topology is Voice Agent → JUGAAD `/verify` + `/execute` endpoints → deterministic executor, so the agent only orchestrates and JUGAAD stays the trust boundary. That server is not built yet.

---

## Limits & honest status

- **No live Sarvam validation yet.** No `SARVAM_API_KEY` existed in the build environment. The Sarvam code is a documented integration surface, not proven production behavior.
- **`FixtureParser` is not an NL parser.** It normalizes Unicode/case/whitespace and looks up the hand-authored utterances in `fixtures/sessions/`. All four language sessions are hand-authored fixtures that compile to the same semantics. Generalization to unseen phrasing is untested.
- **Clarification is intentionally narrow.** Question templates handle the demo witness shape (`customer.balance`, `customer.name`, `context.day`); anything else falls back to an English witness question. Answer interpretation is a negative-first regex cue list for romanized Hinglish, Hindi, Marathi, Tamil and English; arbitrary or mixed answers fail closed with `ClarificationError` and should trigger a re-ask. This is not general NLU.
- **Prototype rule language is small.** One guard → one action, bounded typed fields, no quantifiers, no temporal operators, no state updates, no multi-action rules. An `in`/`not_in` set is canonicalised and finite; strings are unbounded.
- **Conflict definition is pairwise** (same event, same effect key, same priority, different effect values, jointly satisfiable guards). Priority resolution and dead rules cover common cases; richer interaction analyses are future work.
- **Runtime state is in-memory.** Idempotency keys and audit log live only in the `Executor` instance; there is no database, concurrency control, authentication or durable outbox yet. Dispatcher is an injected callback.
- **Witness names are synthetic.** `Kumar`, `Sharma`, etc. are deterministic candidate strings so explanations are stable. Real deployments must not leak customer PII through witnesses; see [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).
- **Novelty is a search finding, not legal advice.** No patent search; web search tooling was partially blocked; see [research/README.md](research/README.md).

---

## Where to go next

1. **Run `scripts/live_smoke.py`** with a key; record raw candidates, failures and a small accuracy set.
2. Build the **HTTP service** (`/compile`, `/analyze`, `/clarify`, `/execute`) plus a durable idempotency/receipt store.
3. Replace regex clarification interpretation with a **constrained localizer/generator** where the witness and rule choice stay solver-derived; keep deterministic fallbacks.
4. Expand the rule language and evaluation set (see [docs/EVALUATION.md](docs/EVALUATION.md) and [docs/HACKATHON_PLAN.md](docs/HACKATHON_PLAN.md)).

License: MIT — see [LICENSE](LICENSE).  
Docs index: [SPEC](docs/SPEC.md) · [IR](docs/IR.md) · [ARCHITECTURE](docs/ARCHITECTURE.md) · [DEMO_SCRIPT](docs/DEMO_SCRIPT.md) · [HACKATHON_PLAN](docs/HACKATHON_PLAN.md) · [EVALUATION](docs/EVALUATION.md) · [Research](research/README.md)
