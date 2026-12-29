# JUGAAD — Judge Brief (Track 05)

**Hackathon:** Sarvam AI Year-End Hackathon — **Resolution 05: Stop Procrastinating** ("Build an agent that gets everyday tasks done for you")  
**Official page:** https://www.sarvam.ai/year-end-hackathon  
**Scope of this brief:** Concise judge pitch, reproducible 90-second walkthrough, verified CLI commands, evaluation metrics, and explicit limits.

**Watch first (under 2 minutes):**
- 🎬 [**Final judging demo, 1:53 (captioned, 10 live scenes)**](https://github.com/Vedant817/jugaad/releases/download/v0.1.0/JUGAAD-final-demo-2min.mp4) — problem → live app → Proof & limits → Z3 ₹5,001 witness → 422 clue ladder → 3-axis fool-it scorecard → receipt & replay → Owner Inbox ₹5,000→₹8,000 & ₹1 probe → inspectable memory & Engine Inspector → 10-product Sarvam architecture.
- 🎬 [Live UI walkthrough, 13s](https://github.com/Vedant817/jugaad/releases/download/v0.1.0/jugaad-live-walkthrough.mp4) — quick cut of Compile & Verify → witness → one question → receipt.
- 🖼️ [Screenshot gallery](../README.md#the-live-ui-in-3-beats) in the README (same flow, stills).
- 🌐 [Try it live](https://jugaad-eight.vercel.app) — works with no key in offline fixture mode; pick the Hinglish sample and press **Compile & Verify**.
- 🎞️ [Offline CLI walkthrough, 73s](https://github.com/Vedant817/jugaad/releases/download/v0.1.0/jugaad-offline-walkthrough.mp4) — full terminal flow.

### Judge click-path (under a minute, no tutorial)

1. Open the [live link](https://jugaad-eight.vercel.app) above (already in Watch first).
2. Press **Start the demo** (guided mode) — or use the manual flow: leave the Hinglish sample selected and press **Compile & Verify**.
3. Read the **Z3 Boundary Witness** (Sunday · Kumar · ₹5,001) and answer its one question in your own words (or a quick reply), then **Apply Answer**.
4. See **All clear — no ambiguity found** / **Verified clean** + the plain-language restatement; try **Teach it back** or **Undo — restore original rules** if you want the conflict back.
5. Open **Who needs a follow-up today?** (owner inbox): press **Prepare today's follow-ups**, **Compare ₹5,000 → ₹8,000**, then **Save follow-up tasks on this device** (nothing is sent anywhere).

**Shot list (what each video shows)**

| Video | Shows |
|---|---|
| [₹1 threshold challenge (25s, captioned)](https://github.com/Vedant817/jugaad/releases/download/v0.1.0/JUGAAD-one-rupee.mp4) | Owner inbox: 6 ledger entries → ₹5,000 (4 follow-ups) vs ₹8,000 (1 follow-up), duplicate-free dry-run preview. |
| [Guided demo (~10s)](https://github.com/Vedant817/jugaad/releases/download/v0.1.0/jugaad-guided-demo.mp4) | Start the demo: witness → answer → verified → receipt. |
| [Checkpoint 2 polished (15s, captioned)](https://github.com/Vedant817/jugaad/releases/download/v0.1.0/jugaad-checkpoint2-polished.mp4) | Collide → witness ₹5,001 → one question → verified → receipt. |
| [Offline CLI walkthrough (73s)](https://github.com/Vedant817/jugaad/releases/download/v0.1.0/jugaad-offline-walkthrough.mp4) | Full terminal flow. |
| [Teach-back safety clip (~30s)](evidence/teach-back.mp4) | Unclear/injection answers stop fail-closed + undo; stops before execution. |

---

## 1. Track 05 Pitch: Why a shopkeeper needs this

Shopkeepers postpone automating everyday reminders because they do not think in rule engines — and they do not trust a voice agent that guesses on money or customer messages.

JUGAAD lets a shopkeeper speak policies in the language they use, then checks the compiled rules **before** any notification runs:

- **One concrete boundary conflict caught:** Two priority-0 rules collide —
  - `R1`: `customer.balance > 5000 AND customer.name != 'Sharma'` → `notify(owner)`
  - `R2`: `context.day == 'sunday'` → `suppress_notify(owner)`  
  Z3 finds the smallest overlap: **Sunday, Kumar, ₹5,001** (`context.day='sunday', context.hour=0, customer.balance=5001, customer.name='Kumar'`).
- **Sharma exception preserved:** Sharma is explicitly excluded from `R1`, so **Sunday · Sharma · ₹6,000** is suppressed and **Monday · Sharma · ₹6,000** produces no action.
- **Change one decision, not a spreadsheet:** Instead of dumping logic, JUGAAD asks one concrete question in the user's language (`hi-Latn`, `hi-IN`, `mr-IN`, `ta-IN`, or English fallback):  
  *"Agar Sunday ho aur Kumar ji ka udhaar ₹5,001 ho, toh kya aapko notification chahiye?"*  
  Answering *"Sunday ko bhi bhej do"* rewrites `R2` with an explicit exception (`NOT R1`) and re-verifies clean. Answering *"Sunday ko notification nahi chahiye"* keeps Sunday silent and also verifies clean.
- **Preview, local recorded dispatch, and replay:** Dry Run previews the receipt with zero side effects and no persistence. Execute commits the receipt and idempotency key in SQLite **before** calling the local in-process recording dispatcher (`_record_dispatch` — not real WhatsApp/SMS), and records dispatch attempts. Replaying the same idempotency key returns the stored receipt with `replayed=true` and **0 new dispatches**.

**Trust split:** Sarvam models propose transcripts/candidate rules (untrusted) → `compiler.py` enforces typed schema rules (trust boundary) → Z3 in `verifier.py` proves conflicts, dead rules, overrides, and semantic diffs → `runtime.py` executes only conflict-free canonical IR with content-addressed receipts.

---

## 2. Reproducible 90-Second Walkthrough (Offline, No API Key)

Prerequisites: Python ≥ 3.10 with `z3-solver>=4.13` installed in `.venv` (see [README.md](../README.md)). No `SARVAM_API_KEY` or network access is required for the steps below.

### Option A — Local Web UI (`jugaad serve`)

```powershell
.\.venv\Scripts\python -m jugaad.cli serve --port 8000
```

Open `http://127.0.0.1:8000/` (server defaults: `--host 127.0.0.1`, `--port 8000`, `--db` defaults to `$JUGAAD_DB` or `jugaad.db`).

1. **Step 1 — Speak or write your rules:** Leave the **Hinglish** sample policy selected with parser **Fixture (offline, no key)** and click **Compile & Verify**. Note the top bar shows `Offline Fixture Mode (no SARVAM_API_KEY)`. (Switching between **Hinglish**, **Hindi**, **Marathi**, and **Tamil** fixture presets yields the same semantic fingerprint: `77fd09e2e794ae6ebd7645dc2be8f00ff6d9384ab4a42b065d155fd2a4e796e9`.)
2. **Step 2 — Check & resolve conflict:** Inspect the **Z3 Boundary Witness** card (**Sunday · Kumar · ₹5,001**) and the one-line question. Click **Send on Sunday too** (or type `Sunday ko bhi bhej do`), then click **Apply Answer**. Z3 re-verifies the rewritten program as **Verified clean**. (Trying an ambiguous reply fails closed without changing the policy.)
3. **Step 3 — Test & run safely:**
   - Click **Sunday · Kumar · ₹6,000** → **Dry Run (Preview)** (`DRY RUN (PREVIEW)`, not dispatched, not persisted).
   - Click **Execute & Save Receipt** (`COMMITTED`, local recording dispatcher logs the action in SQLite).
   - Click **Replay Same Key** (`IDEMPOTENT REPLAY`, same receipt ID, `0 new dispatches`).
   - Click **Sunday · Sharma · ₹6,000** → **Dry Run (Preview)** (Sharma exception: `suppress_notify`, no side effect).
   - Click **Monday · ₹5,001** vs **Monday · ₹5,000** → **Dry Run (Preview)** (boundary notifies at ₹5,001, no rule fires at ₹5,000).
4. **Refresh** **Saved receipts (SQLite)** in the right rail to inspect persisted receipts.

### Option B — Single-Command CLI Narrative (`jugaad demo`)

```powershell
.\.venv\Scripts\python -m jugaad.cli demo
.\.venv\Scripts\python -m jugaad.cli demo --json
```

This runs the exact four-language fingerprint check, baseline Sunday ₹5,001 conflict, localized questions, conflict resolution, six execution/dry-run/replay/Sharma/boundary scenarios, and the Marathi threshold-edit semantic diff (`5000 → 8000`, smallest counterexample: Monday, Kumar, ₹5,001).

Other offline CLI subcommands (verified via `--help`):

```powershell
.\.venv\Scripts\python -m jugaad.cli sessions
.\.venv\Scripts\python -m jugaad.cli ir hinglish_session
.\.venv\Scripts\python -m jugaad.cli analyze hinglish_session
.\.venv\Scripts\python -m jugaad.cli diff hinglish_resolved_5000 marathi_edit_resolved_8000
.\.venv\Scripts\python -m unittest discover -s tests
```

---

## 3. Verified Commands for Live Voice Acceptance & Dev Evaluation

All options below were verified offline with `--help`. Scripts that call Sarvam exit with code `2` and make **no network calls** when `SARVAM_API_KEY` is unset. Never commit or paste API keys into files or screenshots.

### Live smoke check (`scripts/live_smoke.py`)

```powershell
.\.venv\Scripts\python scripts\live_smoke.py --verbose
# optional audio/TTS flags: --audio FILE --tts --model MODEL --out-dir DIR
```

Verified default from `--help`: `--model sarvam-105b-conversations`.

### Voice round-trip acceptance (`scripts/voice_acceptance.py`)

Synthesizes rule/answer audio (or accepts user-supplied files), transcribes with Saaras, extracts with Sarvam chat model, compiles, verifies the Sunday ₹5,001 conflict and Sharma exception, synthesizes the clarification question, interprets the transcribed answer, resolves, re-verifies, and asserts all six dry-run outcomes with zero retries and redacted error output.

```powershell
# Default synthetic round-trip (Bulbul rules + clarification + answer -> Saaras -> Sarvam chat -> Z3 -> dry-run)
.\.venv\Scripts\python scripts\voice_acceptance.py

# User-supplied audio files (skips rule/answer TTS; clarification TTS remains synthetic)
.\.venv\Scripts\python scripts\voice_acceptance.py --rule-audio rule1.wav --rule-audio rule2.wav --answer-audio answer.wav --expected-outcome notify
```

Verified defaults from `--help`: `--answer-text 'Sunday ko bhi bhej do'`, `--expected-outcome notify`, `--lang hi-Latn`, `--tts-lang hi-IN`, `--stt-lang unknown`, `--stt-mode codemix`, `--model sarvam-105b-conversations`, `--stt-model saaras:v4`, `--tts-model bulbul:v4-flash`.

Report provenance labels distinguish:
- `synthetic_bulbul` — generated by Bulbul TTS (tests API/pipeline wiring only, not human speech accuracy).
- `user_supplied_file` — passed via `--rule-audio` / `--answer-audio` with an explicit `provenance_note` because file paths alone never establish human provenance.

### Extraction evaluation (`scripts/eval_extraction.py`)

```powershell
# Offline oracle self-check (golden rules scored against themselves; NOT live accuracy)
.\.venv\Scripts\python scripts\eval_extraction.py --mode golden --split dev

# Offline replay of saved candidate JSON files (<DIR>/<id>.json)
.\.venv\Scripts\python scripts\eval_extraction.py --mode recordings --recordings-dir .\recordings --split dev

# Live Sarvam evaluation on dev split (requires SARVAM_API_KEY)
.\.venv\Scripts\python scripts\eval_extraction.py --mode live --split dev
```

Verified options from `--help`: `--mode {golden,recordings,live}` (default `golden`), `--recordings-dir DIR`, `--split {dev,heldout,all}` (default `all`), `--eval-file PATH` (default `eval\utterances.jsonl`), `--model MODEL` (default `sarvam-105b-conversations`).

---

## 4. Behavioral vs Fingerprint Metrics (`eval_extraction.py`)

`eval_extraction.py` reports **exact** and **behavioral** metrics separately (both overall and per language), and always separates out-of-scope entries in `n_skipped_out_of_scope` (never parsed or scored):

| Metric | What it measures | Why both matter |
|---|---|---|
| `compile_ok` / `compile_pass_rate` | Candidates accepted by `compile_program` against the typed schema | Checks structural/type safety at the compiler trust boundary |
| `exact_match` / `exact_match_rate` | Equal canonical `semantic_fingerprint` (ignores rule IDs, rule order, provenance, language, parser) | Strict AST-level identity after canonicalisation |
| `behavioral_equiv` / `behavioral_equiv_rate` | Equal fingerprints (soundly equivalent even if conflicted) **plus** non-identical conflict-free pairs proven equivalent by `verifier.semantic_diff` | Credits semantically identical rewrites that differ in syntax (e.g., `balance > 5000` vs `balance >= 5001`) |
| `behavioral_mismatch` | Non-identical conflict-free pairs where `semantic_diff` found a concrete differing state | Emits first `counterexample` plus compact `expected_rules` / `actual_rules` (`guard`, `action`) diagnostics |
| `behavioral_indeterminate` | Non-identical pairs where either side has conflicts, or where the solver raised an error | Explicitly **never counted as equivalent**; denominator for `behavioral_equiv_rate` remains `n_in_scope` |

---

## 5. Offline vs Live and Synthetic vs Human Evidence

Keep these categories strictly separated when reviewing results:

| Category | What belongs here | Status in repo docs |
|---|---|---|
| **Offline + deterministic** | `FixtureParser` sessions, `jugaad demo`, Offline Fixture Mode UI, SQLite service tests, `eval_extraction.py --mode golden`, `scripts/bench_bruteforce.py` | Present and reproducible without a key (see [EVALUATION.md](EVALUATION.md) and [BUILD_LOG.md](BUILD_LOG.md)) |
| **Offline + mocked** | `tests/test_sarvam.py`, `tests/test_voice_acceptance.py`, `tests/test_eval_metrics.py` | Verify request contracts, provenance labels, call budgets, redaction, and metric math — not live model quality |
| **Live + synthetic audio** | `scripts/voice_acceptance.py` using Bulbul TTS rules/answer | Exercises live Sarvam endpoints; explicitly tagged `synthetic_bulbul` and carries a `warning` |
| **Live + user-supplied audio** | `scripts/voice_acceptance.py --rule-audio ... --answer-audio ...` | Tagged `user_supplied_file` with `provenance_note` — unverified provenance from path alone |
| **Live + verified human voice / user study** | Recorded human speech evaluation and real shopkeeper study | Not yet recorded in this repository |

### Frozen live evidence (2026-12-25, `sarvam-105b-conversations`)

Full breakdown and SHA-256 provenance: [EVALUATION.md §3.16](EVALUATION.md#316-frozen-live-dev--first-heldout-evidence-2026-12-25). Frozen reports: [2026-12-25-dev.json](evidence/2026-12-25-dev.json), [2026-12-25-heldout.json](evidence/2026-12-25-heldout.json).

- **Dev (`--mode live --split dev`, exit `0`):** `16/16` compiled, `14/16` exact (`0.875`), `15/16` behaviorally equivalent (`0.9375`), `1` mismatch (`ev-21`), `0` indeterminate, `4` skipped out-of-scope (`p50 362.192 ms`, `p95 489.121 ms`).
- **Heldout (`--mode live --split heldout`, exit `0`, first run, no tuning):** `18/18` compiled, `11/18` exact (`0.6111`), `13/18` behaviorally equivalent (`0.7222`), `4` mismatches (`ev-03`, `ev-18`, `ev-28`, `ev-39`), `1` indeterminate (`ev-16`, `conflicted_golden`), `2` skipped out-of-scope (`p50 345.778 ms`, `p95 513.864 ms`).
- **Synthetic `scripts/voice_acceptance.py` (`3/3` consecutive dry-run passes, exit `0`, `9` calls each, `0` retries):** suppress (`6712.2 ms`), default notify (`7602.7 ms`), explicit notify (`7415.6 ms`).

Prior intermediate snapshot (before the prompt update and narrow threshold guard; `2/3` synthetic voice passes) is preserved in [EVALUATION.md §3.15](EVALUATION.md#315-dated-live-development-evidence-2026-12-25-intermediate-sarvam-105b-conversations-parser). No human speech or external notification delivery proof exists; the threshold guard is narrow (digits + simple word-numbers; abstains on ambiguous/multiple amounts).

### Live Day-4 verification (2026-12-28, §3.21)

- **Fresh 10-language heldout** ([2026-12-28-fresh-heldout.json](evidence/2026-12-28-fresh-heldout.json)): **`10/10` compiled, `10/10` exact match, `10/10` behaviorally equivalent, `0` mismatches (`p50 320.039 ms`, `p95 772.863 ms`)**.
- **20-clip synthetic Bulbul + Saaras clarification check across 10 languages** ([2026-12-28-clarification-live.json](evidence/2026-12-28-clarification-live.json)): **`16/20` correct, `4/20` fail-closed rejected, `0` false positives, `0` false negatives (`median 828.1 ms`)**. Synthetic audio only — not human microphone WER.
- **Full live API matrix** ([2026-12-28-live-api-matrix.json](evidence/2026-12-28-live-api-matrix.json)): `OK` across Mayura, Prism (`0.939`/`0.941`), Token Factory (`gemma4` + `768`-d embeddings), Dictate, Bulbul, Saaras, Document AI (`3` blocks from PDF), Content Studio Dubbing, and Managed Agents draft-only agent `jugaad-morning-ledger-review` (`01MAY38K6W1FCF0AW775JHJSAR`, `schedules_total: 0`).

### What the solver cannot prove about speech

Z3 proves mathematical properties of the **compiled IR** — conflict satisfiability, boundary witnesses, dead rules with minimal unsat cores, overrides, clean post-rewrite programs, and semantic diffs with replayed counterexamples.

Z3 **cannot** prove:
- That Saaras STT accurately heard the shopkeeper's number, customer name, or day.
- That the Sarvam chat model extracted the policy the speaker actually meant (a wrong-but-schema-valid rule still compiles).
- That regex-based clarification answer cues understood noisy, sarcastic, or ambiguous spoken replies.
- That the business rule itself is fair or desired — only whether rules agree and what they do on concrete inputs.

That is why the UI exposes editable transcripts, plain-language compiled rules, the concrete witness question, Dry Run preview, and fail-closed execution on unresolved conflicts.

---

## 6. Explicit Limits & Non-Claims

- **Local recorded dispatch only:** `jugaad serve` uses an in-process recording dispatcher (`_record_dispatch`) plus SQLite persistence. There is no real WhatsApp, SMS, email, or telephony delivery.
- **Single-process durability:** SQLite commits receipts and idempotency keys before dispatch and survives restarts, but there is no multi-process/multi-tenant concurrency hardening, retry worker, or auth/PII redaction.
- **Oracle fixture parser:** `FixtureParser` is a lookup table for `fixtures/sessions/` and does not measure general natural-language understanding.
- **Narrow clarification scope:** Templates cover the shopkeeper witness shape (`context.day`, `customer.name`, `customer.balance`) with English fallback for other shapes; answer interpretation uses a negative-first regex cue list for boolean notify/suppress conflicts only.
- **No production/adoption claims:** No user study, deployment SLA, human voice benchmark, or external notification delivery is claimed; frozen dev/heldout and synthetic voice snapshots are in [EVALUATION.md §3.16](EVALUATION.md#316-frozen-live-dev--first-heldout-evidence-2026-12-25) and Day-4 live verification in §3.21 (with prior intermediate failures preserved in §3.15). The parser threshold guard is narrow (digits + simple word-numbers; abstains on ambiguous/multiple amounts).
- **Prior art:** Individual ingredients have prior art (see [research/gap-and-novelty.md](../research/gap-and-novelty.md)); this is a desk literature search, not a legal novelty or patent opinion.
