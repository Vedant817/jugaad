# JUGAAD — full audit: what is being built, evidence, limits, and the exceptional extras still required

Audited locally 2026-12-25 at `C:\Users\vedan\Documents\Resources\Code\jugaad`
(git: `main` @ `ee02671`, clean tree, remote `github.com/Vedant817/jugaad`).
T3 worktrees exist at `C:\Users\vedan\.t3\worktrees\jugaad\*`; the canonical checkout above is the
one to work in. Companion file: [GOAL_PROMPT.md](GOAL_PROMPT.md) — paste-ready `/goal` for the next agent.

> **Live-test disclosure (this audit, corrected after background completion):** the full suite was
> run with the repo `.venv` (`.venv/Scripts/python -m unittest discover -s tests`, shell
> `sh_2ace41b05001ry4NCVZ5T4104p`) and finished **FAILED (failures=7, errors=68)**, plus a teardown
> crash: `Context.__del__` → `Z3_del_context` → `OSError: access violation` (native Z3 context
> lifetime bug — likely contexts outliving their solver/test scope). This contradicts
> `docs/BUILD_LOG.md`'s recorded "190 tests OK (59.152s)" on 2026-12-25: HEAD is **RED** in this
> environment until bisected. System Python also fails (`ModuleNotFoundError: No module named
> 'jugaad'` — use `.venv`). Finding #1 below is therefore P0 and first: bisect by file, fix the
> 68 errors + 7 failures + Z3 context lifetime, then re-record a trustworthy baseline. Do not cite
> the 190-OK figure externally until reproduced.

---

## 1. What JUGAAD is (one paragraph)
A **spoken-language rule compiler + Z3 verifier + deterministic runtime** for everyday Indian-language
rules (Sarvam AI Year-End Hackathon, Track 05, 25–30 Dec 2026). You speak a rule in the language you
think in (Hinglish/Hindi/Marathi/Tamil/etc.); JUGAAD compiles it to a canonical typed IR, **proves**
whether it conflicts with your other rules using Z3, asks *one* witness-based clarification question,
rewrites the losing rule, re-verifies, and executes deterministically with an auditable receipt.
Core thesis: **separates understanding from correctness** — the LLM only *proposes* candidate rules;
the compiler/verifier is the trust boundary; the runtime never calls an LLM.

## 2. Architecture (src/jugaad/, ~5,064 LOC core; ~12,790 LOC incl. scripts/tests)
| Module | Role |
|---|---|
| `parsers.py` / `fixtures.py` | Utterance → candidate rules. `FixtureParser` = offline oracle over hand-authored fixtures (NOT a general NL parser — stated honestly) |
| `sarvam.py` (1,230 LOC) | Sarvam clients: 105B structured extraction, Saaras v4 STT, Bulbul TTS, Mayura translate (sentinel-locked), Prism gate, Token Factory consensus, Dictate, Document AI, Samvaad agent tools |
| `compiler.py` | Candidate JSON → typed IR; schema validation, aggregated diagnostics, **fail-closed** on hallucinated/bad fields |
| `ir.py` | Formula AST, canonicalisation, **semantic fingerprint** (language/order/provenance-invariant hash) |
| `verifier.py` (515 LOC) | Z3: conflict detection with boundary witnesses, dead rules (deletion-minimal unsat core), overrides/priorities, semantic diff with smallest counterexample, `resolve_conflict` rewrite |
| `explanation.py` | Evidence-bound witness questions in 10 Indian languages + clarification-answer interpretation (negative-first cues; vague answers fail closed) |
| `runtime.py` | Deterministic executor: dry-run, idempotency keys, content-addressed receipts, injected dispatcher, audit log. Conflicted programs → never executed (409 at service layer) |
| `store.py` | Durable SQLite: programs by fingerprint, receipts + idempotency commit **before** dispatch, every dispatch attempt recorded |
| `service.py` (929 LOC) | Stdlib `ThreadingHTTPServer` HTTP API + demo UI: `/compile /analyze /clarify /execute /explain /diff /transcribe /speak /receipts/{id} /health /languages /sarvam/products /agent/*` |
| `agent_tools.py` | Samvaad Voice Agents OpenAPI adapter (+ optional bearer token) delegating correctness to Z3 |

Pipeline: `speech/text → (untrusted LLM extraction) → compiler [trust boundary] → Z3 verifier →
witness question → rewrite + re-verify → runtime/store → receipt`.

## 3. What is built and verified (repo's own evidence, docs/EVALUATION.md + BUILD_LOG.md)
- **Offline core (Class A):** typed IR, compiler diagnostics, Z3 analysis (conflicts/dead/overrides/diff),
  clarification rewrite + re-verification, deterministic runtime, HTTP round-trip + restart-persistence
  test, brute-force cross-check vs exhaustive enumeration (588-state grid, **0 mismatches**),
  answer-variant probe suite (19 spoken variants, dangerous `mat bata dena` false-positive found & fixed).
- **Test count at last recorded full run:** 190 tests OK in 59.152 s (BUILD_LOG 2026-12-25 afternoon);
  end-to-end narrative asserted by `tests/test_demo.py`; `jugaad demo` output byte-identical to
  `examples/demo-output.{txt,json}`.
- **Live service (Class B, synthetic):** frozen Sarvam dev/heldout extraction reports (§3.16,
  `docs/evidence/2026-12-25-{dev,heldout}.json`), 3/3 synthetic-voice dry-run passes, live Vercel
  deployment `https://jugaad-eight.vercel.app` smoke-passed 2026-12-25. 9 Sarvam products + 10 Indian
  languages contract-tested offline; 6 newer APIs' live calls pending a fresh `SARVAM_API_KEY`.
- **Release:** GitHub `v0.1.0` with 73 s offline walkthrough MP4; 7-slide pitch deck PDF.

## 4. Honest limits (from EVALUATION.md §8 + README — do not oversell past these)
1. **No human-speech evidence:** voice used synthetic Bulbul TTS + dry-run only. No mic/WER/latency proof,
   no native-speaker review of 7 translated language fixtures.
2. **Parser is an oracle:** `FixtureParser` looks up declared fixture utterances; generalisation to unseen
   phrasing untested. Threshold guard is **narrow, digit-based only** (abstains on word-numbers/negations).
3. **Small rule language:** one guard → one action, bounded typed fields, no quantifiers/temporal/state-updates.
   Conflicts defined pairwise only.
4. **Durability is single-process:** crash-between-receipt-and-dispatch untested; no multi-process safety,
   auth/tenancy, or exactly-once guarantee. Vercel `/tmp` SQLite is ephemeral (local `serve` is durable).
5. **Explanation quality:** template tests assert substrings, not sentence quality/naturalness.
6. **No property/fuzz tests, no coverage measurement, no CI** (`.github/workflows` absent — verified this audit).
7. Heldout mismatches are preserved unfixed (correctly): `ev-03` hour flip, `ev-18` name ==/!= flip,
   `ev-28` `>` vs `>=`, `ev-39` extra rule — fresh heldout needed, don't overfit these 20.

## 5. The exceptional extras required — prioritised (this is the build list for the /goal prompt)
### P0 — credibility blockers (do first, in order)
1. **Fix the red suite + Z3 teardown crash.** This audit's full run: **FAILED (7 failures, 68 errors)**
   + `Z3_del_context` access violation at interpreter teardown. Bisect by test file with per-file timing;
   separate (a) environment/import errors, (b) real assertion failures, (c) Z3 Context lifetime
   (contexts must be freed before solver/context GC races — scope contexts per-analyze, don't share
   module-level contexts across tests). Add per-test timeouts, split `fast` (offline unit) vs `slow`
   (browser/voice) suites. Gate: full offline suite green **and <120 s**, timed output pasted, clean
   interpreter exit (no access violation).
2. **Crash-during-dispatch durability proof.** Kill the service between receipt-insert and dispatch;
   restart; prove replay/recovery never double-notifies; assert every attempt is in the audit log.
   Add multi-process SQLite safety test (or document + enforce single-writer lock).
3. **Z3 solver timeout guard.** `analyze()` currently has no stated per-call timeout (50 rules ≈0.73 s
   laptop). Add configurable Z3 timeout; on timeout the verifier must **fail closed** (REVIEW/409-style
   result, never silent PASS) with a regression test.

### P1 — exceptional differentiators (what makes this hire-grade, incl. for AiPrise SWE-I)
4. **AiPrise bridge demo** `examples/aiprise_policy/`: encode a real KYB policy as JUGAAD rules
   (UBO threshold, prohibited industries, revenue-vs-domain-age), seed two conflicting compliance rules,
   show Z3 witness question → rewrite → receipt. One directory + fixtures + a README section
   "Applied: verifying compliance policy before execution." This converts a hackathon project into
   direct evidence for the target role (policy-as-code, fail-closed, audit receipts = Athena's thesis).
5. **CI gate:** GitHub Actions workflow running the fast suite on push/PR with the timed result;
   README badge. (Repo currently has no CI.)
6. **Postgres path:** `store.py` backend selectable by `JUGAAD_DATABASE_URL` (SQLite default,
   PostgreSQL via psycopg when set) + `docker-compose.yml` (service + Postgres). The AiPrise JD
   must-have is literally "PostgreSQL/MySQL and data modeling" — today it's SQLite-only.
7. **Auth on `/execute`:** require the existing agent bearer-token pattern for execute/dispatch
   endpoints (compile/analyze stay open for demo), + structured JSON request logging. Small, testable.
8. **Live-evidence refresh (needs key — agent must stop & ask if absent):** `live_smoke.py --verbose`,
   fresh-heldout extraction eval, and a 10–20 clip human/synthetic voice round-trip measuring
   STT errors + end-to-end latency. Record numbers in EVALUATION §3.17; never tune on the frozen heldout.

### P2 — depth/polish (only after P0/P1 gates pass)
9. Property-based tests (Hypothesis) over wider vocabularies/schemas vs brute-force oracle.
10. Seeded benchmark: 20–30 multi-rule programs, detection accuracy + solver time at 10/25/50 rules → table.
11. Widen threshold guard: localized word-numbers ("ek hazar", "aayiram") with abstention tests.
12. Clarification robustness through real STT variants per language; false-positive rate tracked separately.
13. Coverage report published in EVALUATION (no threshold theatre — just measure and state it).
14. User-study protocol doc (consent/PII) for 5–10 operators — protocol only, no fabricated results.

## 6. Verified loop (applies to every item above)
Focused test for the change → full fast suite (timed) → `jugaad demo` byte-check vs `examples/` →
update `docs/BUILD_LOG.md` + `docs/EVALUATION.md` in the same commit → commit locally per item.
No push/deploy/release without explicit approval. **No claim without the exact command + exit result
+ one output line.** Missing `SARVAM_API_KEY` ⇒ mark live items `UNVERIFIED (no key)` and continue offline work.
