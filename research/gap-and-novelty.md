# Gap and Novelty Analysis

Cut-off: **2026-12-24**. Companion to [prior-art.md](prior-art.md) (sources, abstracts, comparison matrix) and [sources.md](sources.md) (links and verification labels). Read the claim ladder below before quoting any conclusion.

**One-line thesis:** the ingredients of JUGAAD exist across several literatures; what we did not find is a system that closes the loop from **spoken code-mixed Indic rule** to **verified, clarified, receipted execution** without an LLM in the correctness path.

---

## 1. The loop, step by step

| Step | What JUGAAD does | Closest prior art (what it covers) | What the prior art does not cover (as reviewed) |
|---|---|---|---|
| 1. Spoken code-mixed input | Saaras v4 `codemix` STT (live path written, unverified) + Sarvam 105B extraction (live path written, unverified); offline fixtures in hi-Latn, hi-IN, mr-IN, ta-IN | Convo `[S18]` (voice/text conversational programming study); CodeVaani `[S19]` (Indic speech for code learning); CST5 `[S22]`/COMI-LINGUA `[S21]` (code-mixed semantic parsing/NLP); Bolna/SquadStack/Ringg/Vomyra `[S33]`–`[S36]` (Indic voice agents) | Spoken code-mixed **everyday automation rules** as input to a verifiable compiler. Convo studies input modes for programming; CodeVaani explains code; CST5 parses Hinglish commands, not verified rules; voice agents orchestrate conversation |
| 2. Candidate rules, not trusted code | LLM returns JSON-schema-constrained candidate rules; compiler validates every field/operator/type and rejects partial programs | NL→DSL business automation `[S4]`, DSL Assistant `[S6]`, SIRNA `[S5]`, AutoIoT `[S11]`, Power Automate Copilot `[S7]` | SIRNA and AutoIoT are closest; neither positions a schema-pinned typed ECA rule compiler with fail-closed diagnostics as the trust boundary for *spoken Indic* everyday rules |
| 3. Canonical typed IR + language-invariant semantic fingerprint | Guard canonicalisation (flatten/dedupe/sort/fold constants); fingerprint over event, priority, canonical guard, effect key/value; excludes IDs, order, provenance, language, parser, schema | Linguine `[S3]` (typed IR for controlled English); RuleCNL `[S2]` (SBVR/FOL mapping); SIRNA `[S5]` (SMT formulas) | A semantic identity hash whose invariance across **four spoken languages/scripts** is the design goal and tested property. Linguine targets controlled English and Python execution; RuleCNL maps CNL to SBVR; neither offers a cross-language semantic fingerprint |
| 4. Solver-backed analysis with concrete evidence | Z3: pairwise conflicts + minimised boundary witness; dead rules + deletion-minimal unsat core; overridden-rule warning; semantic diff + witness + independent runtime replay | Zelkova `[S8]`, billion SMT queries `[S9]`, IAM Access Analyzer `[S10]` (policy reasoning at scale); SIRNA `[S5]` (LLM→SMT consistency checks); AutoIoT `[S11]` (formal conflict detection/avoidance); IoT survey `[S12]`; TAC benchmark `[S13]`; VLTL-Bench `[S16]`, NeuroNL2LTL `[S15]` (verified IR/LTL) | SMT-backed analysis is not new; the witness-guided **user clarification that rewrites the policy** and the **counterexample diff replayed through the concrete runtime** are the specific additions. TAC/access-policy work does not involve spoken Indic users or clarification dialogue |
| 5. One witness-grounded clarification question, answer compiles to an exception | Solver witness → one question in the user's language (templates for the demo witness shape, five languages; English fallback otherwise) → negative-first answer interpretation → loser guard becomes `loser_guard AND NOT(winner_guard)` → prune if unreachable → re-verify | SIRNA `[S5]` reports explainable findings; NeuroNL2LTL `[S15]` has minimal-edit repair and verifier-in-the-loop RL; AutoIoT `[S11]` targets conflict avoidance/generation; Voice agents `[S28]`–`[S36]` can ask follow-up questions conversationally | Turning a **boundary witness** into **one concrete yes/no question in the user's own language**, then compiling the answer into a semantic guard rewrite and re-proving the result. Repair in NeuroNL2LTL is automated model repair, not end-user clarification of intent |
| 6. Conflict-gated deterministic runtime with receipts | `Executor` re-runs `analyze` and refuses conflicted programs; state validation; priority resolution; dry-run; content-addressed receipt; in-memory idempotency replay; audit log; injected dispatcher | Rule engine execution behind NL→DSL `[S4]`; voice-agent tool calls `[S29]`; Zelkova/IAM validation `[S8]`–`[S10]` | A runtime that gates on **global conflict analysis** and emits a deterministic, content-addressed receipt with replay semantics + audit log. We found no reviewed system that ties witness-resolved policy revision to receipted execution |
| 7. Evidence-bound deterministic explanations (and diff) | Conflict, question, receipt and diff text generated only from IR/witness/receipt values ("no evidence, no claim"); diff explanation quotes smallest witness and planned vs delivered actions | SIRNA `[S5]` offers explainability for its findings; LLM-powered assistants/voice agents explain via generation | Deterministic explanations with **no LLM in the loop**, bound 1:1 to solver witness or runtime receipt, including a semantic diff explanation backed by independent runtime replay |

**What the table shows:** each row has real prior art. The gap is in the **hand-offs between rows** — specifically steps 3 → 5 → 6 → 7 across a spoken Indic interface.

---

## 2. Differentiators, their closest prior art, and their falsifiers

### D1. Language-invariant semantic identity (fingerprint)

- **Mechanism:** canonical typed ECA IR; `semantic_fingerprint = SHA-256(sorted([event, priority, canonical_guard, effect_key, effect_value]))`, excluding IDs, order, provenance, language, parser and schema. Four fixture languages produce `77fd09e2…`; the invocation edit from Hindi to Marathi + resolution produces identical resolved semantics.
- **What is new:** not canonicalisation or hashes — the **use of a language- and provenance-excluded semantic identity for spoken-authored policies**, making "write in Hindi, edit in Marathi, run in Tamil" a testable invariant. The resolution of the baseline in either direction produces a new stable fingerprint (`cce67e2b…` when notify wins); a Marathi edit raising the threshold to 8000 yields a third fingerprint (`348edb9e…`) and a proven semantic difference rather than silent drift.
- **Closest prior art:** Linguistic/IR canonicalisation in Linguine `[S3]`, SBVR mapping in RuleCNL `[S2]`, SMT formula equivalence in SIRNA `[S5]` (consistency, not cross-language hashes).
- **Evidence today:** class A tests only (hand-authored fixtures, offline). **Falsifier:** show that live extraction from the same policy in four languages yields different fingerprints more often than a competitor; or show an existing voice-rule product that fingerprints rule semantics independent of language.
- **How to strengthen:** live four-language extraction evaluation on the same 20 policies; report fingerprint agreement rate and diagnose mismatches.

### D2. Counterexample-guided clarification that rewrites the IR

- **Mechanism:** extract a **minimal boundary witness** (integers minimised, non-integers deterministically chosen and jointly SAT-checked) → render one concrete question from the witness values in the user's language (five templates for demo shape) → interpret the answer negative-first → rewrite the losing rule to `loser_guard AND NOT(winner_guard)` (or prune) → re-verify. Either answer verifies; the notify-wins result is hash-identical to the hand-resolved fixture.
- **What is new:** using a **solver witness as the grounding of a single end-user clarification question**, with the **answer compiled into a semantic exception** and re-verified — a closed loop between formal analysis, dialogue and IR. This is the sharpest mechanism contribution.
- **Closest prior art:** SIRNA's explainability and SMT checks `[S5]`; AutoIoT's conflict detection and avoidance `[S11]`; NeuroNL2LTL's satisfiability checks and minimal-edit repair `[S15]`; voice agents' conversational follow-ups `[S28]`–`[S36]`.
- **Honest limits:** clarification questions are deterministic localized templates only for the shopkeeper witness shape (`context.day`/`customer.name`/`customer.balance`), with an English generic fallback; answer interpretation is regex cues; only boolean notify/suppress conflicts resolve. Do **not** call this general localized NLG or general clarification.
- **Falsifier:** an existing system that turns rule conflicts into user-language witness questions and applies the answer as a verified guard rewrite. Or evidence that users find the solver witness question confusing/irrelevant compared with a generic conflict question (usability test).
- **How to strengthen:** add a second witness shape and language; run native-speaker comprehension tests; measure questions-per-policy and user accuracy in a small study.

### D3. Compiler as the trust boundary ("LLM proposes, compiler/solver/runtime decide")

- **Mechanism:** strict schema, candidate validation with aggregated diagnostics, fixed IR, solver analyses, conflict-gated executor; no model-authored text in explanations.
- **What is new:** the *architecture applied to spoken Indic everyday rules*; the philosophy is validated by recent evidence: LLMs degrade on cross-rule structural threats `[S13]`; SIRNA validates LLM→SMT translations `[S5]`; NeuroNL2LTL adds verifier feedback `[S15]`; NL business automation `[S4]` used constrained decoding only for syntax.
- **Closest prior art:** `[S4]`, `[S5]`, `[S11]`, `[S13]`, `[S15]`; Linguine's static checks `[S3]`.
- **Falsifier:** evidence that LLM extraction + self-checking is reliable enough in this narrow rule domain without a compiler/solver, making the trust boundary economically irrelevant. Even then it is safer, but the novelty/value would shrink.
- **Why it matters for judges:** protects against hallucinated fields, invalid operators, silent conflict resolution and invented explanations. Failure becomes a compile error or a blocked execution, not a wrong side effect.

### D4. Deterministic, receipeted runtime with dry-run and idempotency

- **Mechanism:** deterministic evaluation; highest priority wins with explicit same-priority ambiguity rejection; `Executor` conflict gate; content-addressed receipt over full payload; dry-run no side effects/audit/idempotency; idempotent replay returns stored receipt with `replayed=True`; audit log; injected dispatcher.
- **What is new:** in combination with a spoken-rule compiler and witness-resolved semantics. Dry-run, receipts, idempotency and audit logs are established engineering patterns; we do **not** claim them as inventions.
- **Closest prior art:** business-rule-engine execution `[S4]`; agent tool calling `[S29]`; no reviewed product combines solver verification + receipted execution for user-spoken rules.
- **Honest limits:** in-memory only; no durability across crashes, no concurrency/locking, no auth/multi-tenancy, no PII redaction, dispatcher is an injected callback. "Exactly-once" must **not** be claimed.
- **How to strengthen:** SQLite/Postgres outbox with `UNIQUE(idempotency_key)`, crash tests, real notification sink, redaction.

### D5. Evidence-bound deterministic explanations ("no evidence, no claim")

- **Mechanism:** `explain_conflict`, `clarification_question`, `explain_receipt`, `explain_diff` generated only from IR/witness/receipt values. Money-like fields (`balance`, `amount`, `price`, `total`) formatted with ₹ and thousands separators; other integers plain.
- **What is new:** the hard constraint that **no LLM text is mixed into correctness explanations**, coupled to witness/receipt provenance. SIRNA `[S5]` offers explainability but via its framework; conversational assistants/voice agents produce explanatory prose, usually LLM-generated.
- **Honest limits:** narrow templates; diff narrative uses formatted money, conflict explanation uses plain numbers; quality is functional clarity, not multilingual eloquence. Template naturalness is not evaluated with native speakers yet.
- **Falsifier:** showing that an LLM-generated explanation, grounded on the same receipt/witness, matches the deterministic output's accuracy and clarity at lower cost — the property would still be safer deterministically, but less differentiating.

### D6. Analysis beyond pairwise conflict: dead-rule deletion-minimal unsat core, overridden rules, semantic diff with replay

- **Mechanism:**
  - **Dead rules:** guard UNSAT under schema domains → deletion-minimal subset of top-level conjuncts needed for unsatisfiability.
  - **Overridden rules:** warning when strictly higher-priority opposite-effect rules cover a rule's guard (all-or-nothing; partial override not reported).
  - **Semantic diff:** with identical schemas and conflict-free programs, encode per-`(event, effect_key)` effective value as Z3 if-expressions over priorities; ask for difference; extract witness; **independently replay the witness through the concrete planner** in both programs to label old/new outcomes.
- **What is new:** the **combination** — particularly semantic diff with independent runtime replay — applied to spoken everyday policies. Minimal unsat cores and symbolic diff are established techniques; overridden-rule warnings are a lightweight custom analysis.
- **Closest prior art:** SIRNA consistency comparison `[S5]`; IoT conflict taxonomy/survey `[S12]`; NL2LTL verifiability `[S16]`, NeuroNL2LTL `[S15]`; business rule engines `[S4]`.
- **Honest limits:** pairwise conflicts only, no temporal/multi-action/aggregates; override analysis is all-or-nothing; no solver cross-check against brute force yet.
- **How to strengthen:** independent brute-force cross-check on small domains; seeded rule-set benchmark; visual/diff UX.

### D7. Indic spoken-language front end via Sarvam

- **Mechanism:** `SarvamClient` + `SarvamParser` use `sarvam-105b` JSON-schema structured output, `saaras:v4` `codemix` STT, `bulbul:v4-flash` TTS with per-language speakers; `scripts/live_smoke.py` for day-1 verification.
- **What is new for JUGAAD:** it uses Sarvam as load-bearing infrastructure in a formal verification loop; using Sarvam APIs for Indic voice is itself not novel (Sarvam offers it; Bolna et al. build on it).
- **Closest prior art:** Sarvam docs `[S25]`–`[S30]`; Indic voice-agent platforms `[S33]`–`[S36]`; CodeVaani `[S19]`.
- **Honest status:** **unverified live** as of 2026-12-24 (no API key). Tests stub the transport. Do not claim live accuracy/latency.
- **Falsifier for usefulness (not novelty):** if 105B extraction performs poorly on shopkeeper code-mixed speech even with prompt/schema tuning, the product needs a different front end (fine-tune/template UI/fallback). That is an empirical risk, not a prior-art hit.

---

## 3. What is explicitly NOT novel

We should list this proactively so judges see we know the field:

- Controlled natural languages / NL-shaped formal languages — Kuhn 2014 `[S1]`, RuleCNL `[S2]`, Linguine `[S3]`.
- LLM translating natural-language business rules to a DSL or SMT — `[S4]`, `[S5]`, `[S6]`, `[S11]`.
- SMT-based policy analysis at scale — Zelkova `[S8]`, billion SMT queries `[S9]`, IAM policy validation `[S10]`.
- IoT/TAP rule conflict detection and avoidance — `[S11]`, `[S12]`, `[S13]`.
- LLM + formal verification for NL→LTL with repair/checking — `[S15]`, `[S16]`, `[S14]`.
- Indic ASR/TTS/chat APIs and voice-agent orchestration — `[S25]`–`[S36]`.
- Code-mixed Indic datasets/semantic parsing — `[S20]`, `[S21]`, `[S22]`.
- Native-script coding/learning tools — `[S23]`, `[S24]`, `[S31]`, `[S32]`.
- Engineering patterns: canonical hashing, unsat cores, dry-run, idempotency keys, content-addressed receipts, audit logs, semantic diff. These are standard tools.
- The idea of asking a user to resolve an ambiguity. The specific **solver-witness → one user-language question → guard-rewrite → re-verification** loop is the contribution, not "asking a clarifying question".

---

## 4. Claim ladder (what we can defend)

| Claim | Evidence class | Wording to use | Wording to avoid |
|---|---|---|---|
| **C1 — Landscape** | D (desk research, cut-off 2026-12-24) | "In the literature and vendor documentation we reviewed, every ingredient has prior art; we found no existing system closing the complete spoken-code-mixed-Indic rule → verified IR → witness-guided clarification → receipted execution loop." | "World-first", "nobody has done this", "patentable", "invented SMT rule verification" |
| **C2 — Mechanism** | D + A for implementation | "Closest neighbours are SIRNA (LLM+SMT business rule consistency, tax docs vs implementation) and AutoIoT (LLM rule generation + formal conflict detection/avoidance for smart-home TAC rules). We combine and extend the mechanisms differently: language-invariant fingerprints, witness-grounded clarification that rewrites the rule, conflict-gated receipted runtime, evidence-bound explanations, counterexample diff replayed by the runtime." | "SIRNA/AutoIoT don't do verification" (false), "we're the first LLM + formal methods rule system" (false) |
| **C2 — Artifact** | A (offline repo) | "An offline prototype demonstrates these properties with 105 passing tests, no network or key required." | "The live Sarvam pipeline works" (not yet run) |
| **C2 — Limitation** | A | "Four-language fingerprint equivalence is demonstrated on hand-authored fixtures through the real compiler/verifier, not live ASR/LLM extraction." | "Works in any Indian language", "understands natural language" |
| **C3 — Open** | Remaining | "Live Sarvam extraction/STT/TTS quality and latency, generalization, user value, durable production runtime and legal novelty are unproven; here is the experiment plan and next step." | "Production-ready", "accurate in 4 languages", "exactly-once" |

---

## 5. Defensibility / moat (post-hackathon)

If the hackathon demo validates the loop, the durable assets would be:

1. **Semantics + scope of the IR and verification suite** — a well-chosen rule fragment where all analyses are decidable, deterministic and explainable, with a growing library of tricky rule patterns, witness shapes and golden expectations. Easy to copy superficially, hard to make bug-free and trusted.
2. **Evaluation set and benchmark** — spoken Indic rule utterances across languages/scripts/noise with golden IR, conflict/dead-rule/equivalence labels. First-party data with consent; compounds with user feedback. Could become a published benchmark, which also earns research credibility.
3. **Clarification UX loop** — witness selection that humans find relevant, question templates checked by native speakers across languages, answer-robustness. This is user-validated craft, not a prompt.
4. **Integration trust layer** — receipts, audit logs, redaction/compliance posture for SMB/enterprise voice agents. Sold as a verification/execution tool inside Sarvam Voice Agents and other platforms, with switching costs from integration + audit history.
5. **Not a moat:** the extraction prompt, JSON schema, using Z3, the choice of Python, or the idea of speaking to a rule engine.

---

## 6. How we could be wrong (and what would reduce the gap)

- **Hidden prior art under different terminology.** We searched direct known terms, not a reproducible search engine. Candidate areas missed: trigger-action programming (TAP) end-user studies, "conversational rule authoring", "speech-to-SQL / voice form filling", "natural language policy authoring", "example-driven rule disambiguation", "programming by voice for business rules", "multilingual controlled natural languages", "SMT-based firewall/access rule clarification", "conflict explanation in feature models" (witness computation and minimal correction sets are well-studied in configuration/feature models). Any may contain a witness-based question-and-rewrite loop.
- **An undocumented commercial system.** Power Automate Copilot, voice-agent platforms, or telephony bots may internally check rule conflicts or ask a concrete clarifying question. We did not trial them. If one does, JUGAAD's novelty narrows to spoken Indic identity/fingerprint + deterministic explanations/diff or to evaluation.
- **Recent/unpublished work.** SIRNA (Aug 2026), NeuroNL2LTL (May 2026) and the IoT benchmark (Jan 2026) show the space is moving quickly; a paper between those dates and the hackathon or an industry system may cover the loop. We should recheck before making public novelty claims.
- **Non-English prior art** in Indian languages, or Indian startups without English docs, is underrepresented.
- **User value instead of novelty.** Users might not care about formal guarantees for simple rules; they might prefer an LLM agent that simply asks a generic "what should happen on Sunday?" question. JUGAAD's bet is that for money/notifications/audits, verified determinism is worth it. That must be tested (D3 falsifier), not assumed.
- **Narrow rule language.** Our IR has one guard → one action, no state mutation/timers/aggregates. Real shopkeeper policies may need richer semantics; expanding risks undecidability/complexity. Scope must be validated with users.

---

## 7. Concrete next validation steps

### Next 24–72 hours (research integrity)

1. **Patent search (professional or at least systematic):** Google Patents, WIPO PATENTSCOPE, USPTO, Indian Patent Office. Queries: "conflict resolution natural language rules SMT", "spoken language rule compiler verification", "trigger action conflict clarification", "code-mixed natural language automation", "counterexample guided user clarification policy". Record results in this folder; this review did **not** cover patents.
2. **Reproducible scholarly search:** Semantic Scholar API, OpenAlex, DBLP, Google Scholar or Bing (search tools were blocked on 2026-12-24). Terms above plus "end-user programming trigger-action conflict resolution", "conversational programming rule verification", "voice rule authoring".
3. **Product scan:** try Power Automate Copilot, Sarvam Voice Agents, Bolna, SquadStack, Ringg, Vomyra demos or public docs; look for conflict detection/clarification/receipts; note what is documented.
4. **Native-speaker review:** show the four clarification questions and diff text to at least one speaker of each language; record naturalness and comprehension, fix templates.

### Hackathon week (empirical validation)

5. **Live Sarvam smoke** (`scripts/live_smoke.py --verbose`) and record actual latency, validity, errors.
6. **Extraction evaluation** (40 utterances, 5 language categories, golden IR, held-out split; see [docs/HACKATHON_PLAN.md](../docs/HACKATHON_PLAN.md) and [docs/EVALUATION.md](../docs/EVALUATION.md)).
7. **Independent solver cross-check** by brute-force enumeration on small schemas/domains for conflict/dead/override/diff.
8. **Witness question vs generic question** small user test if consenting users are available: does showing the boundary witness (`Sunday`, `₹5,001`, `Kumar`) help them answer correctly and trust the system more?

### After the hackathon

9. Publish the benchmark/evaluation (if dataset licenses allow), with failures included.
10. Formal IP review only if the evaluation shows a defensible product; the current document is not legal advice.

---

## 8. How to position JUGAAD to judges in one paragraph

> "Every piece of JUGAAD has prior art — controlled natural languages, LLM-to-DSL business rules, SIRNA's LLM+SMT consistency checks, AutoIoT's LLM rule generation with formal conflict detection, AWS's SMT policy analysis, and Indic voice platforms. Our contribution is closing the loop those pieces leave open for everyday spoken rules: speech in Hinglish, Hindi, Marathi or Tamil compiles to a language-invariant semantic fingerprint; Z3 proves a conflict and extracts the boundary case; JUGAAD asks one concrete question about that case in the user's language, compiles the answer into an exception and re-verifies; then it executes deterministically with a receipt. Offline, 105 tests pass; live Sarvam verification is our day-one task. We have not found this complete loop in the literature or products we reviewed as of 24 December 2026, and we are explicit that this is a landscape finding, not a legal novelty claim."
