# JUGAAD Research Dossier

Cut-off: **2026-12-24**. Prepared before the Sarvam AI Year-End Hackathon (25–30 December 2026) to answer three questions honestly:

1. Does something like JUGAAD already exist?
2. What exactly is the gap, if any?
3. Which claims can we defend to judges, and which can we not?

## Bottom line

- **Every individual ingredient has prior art.** Controlled natural languages, LLM→DSL business-rule authoring, LLM+SMT verification of business rules (SIRNA), SMT policy analysis at industrial scale (AWS Zelkova / "A billion SMT queries a day"), IoT trigger-action conflict detection (AutoIoT, IoT conflict-detection survey, LLM-vs-static-analysis benchmark), verified NL→LTL translation (NL2LTL/VLTL-Bench, NeuroNL2LTL), code-mixed Indic NLP datasets (HinGE, COMI-LINGUA, CST5), regional-language coding/education tools (BhashaCode, BhashaX, Hindawi, GUVI), Indic voice agents and platforms (Sarvam Voice Agents; Bolna, SquadStack, Ringg, Vomyra).
- **Closest neighbours:** **SIRNA** (2026; LLM translates natural-language business-rule documentation to candidate SMT, checks translation validity, compares against implementation, with explainability; tax cost-calculation case study) and **AutoIoT** (2024; LLM device-info extraction + LLM rule generation + conflict detection and avoidance for smart-home automation rules).
- **What we did not find (as of 2026-12-24):** an existing product or paper that closes the complete loop for **spoken, code-mixed Indic everyday rules**:
  `code-mixed speech → candidate rules → schema-pinned typed IR + language-invariant semantic fingerprint → SMT conflict/witness + dead-rule MUS + overrides → one witness-grounded clarification question in the user's language → answer compiles to an explicit exception and re-verifies → conflict-gated deterministic runtime with receipts/idempotency/audit → evidence-bound deterministic explanations → counterexample-carrying semantic diff`.
- **This is a literature/landscape finding, not a legal novelty guarantee.** No patent search was performed; search tooling was partly blocked; commercial platforms were reviewed only via landing pages and docs. Treat "novel" as "we found no exact existing system, and here is the specific integration gap", not "world-first" or "patentable".

## The claim ladder (use these words)

| Level | Claim | Status |
|---|---|---|
| C1 — defensible now | "We found no existing system that combines spoken code-mixed Indic rule authoring, schema-pinned canonical IR + semantic fingerprint, SMT witness/MUS analysis, witness-guided one-question clarification, conflict-gated deterministic runtime with receipts, and evidence-bound explanations in one loop." | Supported by this desk search; state the cut-off and method. |
| C1 — defensible now | "Each component has prior art; our contribution is the closed loop and specific mechanisms (language-invariant semantic identity, counterexample-guided clarification rewrite, deterministic evidence-bound explanations)." | Supported by citations. |
| C2 — demonstrated offline | "We built an offline prototype with these properties and 105 passing tests." | Reproducible in this repo; class A evidence. |
| C3 — not yet demonstrated | Live Sarvam extraction/STT/TTS accuracy and latency; generalization to unseen phrasing; real user value; production security/durability; legal novelty/patentability. | Must be measured in the hackathon week; see [docs/EVALUATION.md](../docs/EVALUATION.md) and [docs/HACKATHON_PLAN.md](../docs/HACKATHON_PLAN.md). |

**Do not say:** "world's first", "patentable", "nobody has done this before", "works in any Indian language", "understands natural language generally", or "the live Sarvam pipeline works" (until it has been run).

---

## Files

| File | What it contains |
|---|---|
| [README.md](README.md) | This overview: bottom line, claim ladder, method, cut-off, limits |
| [prior-art.md](prior-art.md) | Landscape by seven clusters, accurate source summaries, a comparison matrix, and closest-neighbour analysis |
| [gap-and-novelty.md](gap-and-novelty.md) | Step-by-step coverage of the JUGAAD loop, each differentiator with closest prior art and falsifiers, moat/defensibility, how we could be wrong, next validation steps |
| [sources.md](sources.md) | 36 numbered sources [S1]–[S36] with links, authors, dates, confidence labels and access/verification notes |
| [RESEARCH_NOTES.md](RESEARCH_NOTES.md) | Dated working log: search paths, dead ends, observations that changed the design, open questions |

Related project docs: [SPEC.md](../docs/SPEC.md), [ARCHITECTURE.md](../docs/ARCHITECTURE.md), [EVALUATION.md](../docs/EVALUATION.md), [HACKATHON_PLAN.md](../docs/HACKATHON_PLAN.md).

Recommended reading order for judges: this file → [gap-and-novelty.md](gap-and-novelty.md) → [prior-art.md](prior-art.md) → [sources.md](sources.md) for citations.

---

## Method

**What was done**

- Queried the **arXiv API** (`export.arxiv.org/api/query`) for the specific papers found during search; fetched titles, authors, submission dates and abstracts directly. All 17 arXiv sources are labelled **[A]** in [sources.md](sources.md).
- Checked **ACL Anthology** for the Kuhn 2014 CNL survey (`J14-1005`).
- Read/fetched **Sarvam documentation** pages for chat completions v2, speech-to-text, text-to-speech, voice agents and the docs `llms.txt` index; transcribed the request contracts into `src/jugaad/sarvam.py`.
- Reviewed **landing pages and titles/descriptions** of commercial Indian voice-agent platforms, Microsoft Power Automate Copilot, AWS policy-validation docs, Amazon Science publication pages, BhashaCode GitHub metadata, BhashaX, GUVI and the Hindawi Programming System Wikipedia page.
- HTTP status-checked every cited URL on 2026-12-24 with a browser-like User-Agent. Results and exceptions (DOI 403, BhashaX UA sensitivity, thinnest.ai unreachable) are recorded in [sources.md](sources.md).

**What was not done / limitations**

- The built-in `websearch` tool failed with **HTTP 402**; DuckDuckGo HTML was bot-blocked. Sources were found through direct knowledge and targeted direct fetches, not a reproducible keyword-search log. **Discovery recall is therefore the biggest weakness** of this review: relevant papers/products using different terminology (e.g. "trigger-action programming", "policy analysis", "voice-form filling", "conversational rule authoring", "rule engine NL interface", "speech-to-SQL", "low-code voice") may have been missed.
- **No patent database search** (Google Patents, WIPO, USPTO, Indian patent office) was performed. No legal opinion.
- **No systematic full-text review**: claims for arXiv sources rely on titles and abstracts fetched via the API; ACL, vendor and product sources rely on pages/docs as noted. No IEEE Xplore, ACM DL, Springer, Elsevier or regional-language literature search.
- **Commercial platforms were not audited**: landing pages describe voice-agent/telephony features; we did not run demos, inspect pricing, or test whether any undocumented formal verification exists internally. "Not documented" ≠ "does not exist".
- **English-language search only.** Prior art in Hindi, Marathi, Tamil or other Indian languages, or in non-English publications, is likely underrepresented.
- **Recency:** several sources are 2026 preprints (SIRNA Aug 2026; NeuroNL2LTL May 2026; the IoT LLM static-analysis benchmark Jan 2026). They are recent, may not be peer-reviewed, and related work may exist unpublished or in industry systems. The cut-off is 2026-12-24.
- **No user/market research** was conducted.

**Evidence classes used across the repo**

- **A — Repository/runtime evidence:** reproducible code/tests in this repo (105 passing tests; offline demo).
- **B — External-service evidence:** real Sarvam API calls — **none yet**.
- **C — Voice/device evidence:** real STT/TTS/mic/telephony runs — **none yet**.
- **D — Research evidence:** this dossier (desk research).
- **E — User/market evidence:** none yet.

See [docs/EVALUATION.md](../docs/EVALUATION.md) for the full separation of claims.

---

## Why this dossier changed the design

1. **We stopped positioning JUGAAD as "another voice agent".** Voice-agent platforms already own conversation, telephony and tool orchestration; competing there would be weak. JUGAAD is the **verification and deterministic execution layer** those agents call. See SIRNA and AutoIoT for why "LLM extracts rules" alone is not a differentiator.
2. **"LLM proposes, solver decides" is now backed by evidence, not taste.** The 2026 IoT benchmark ([S13]) finds LLM accuracy degrades on threats needing cross-rule structural reasoning; NeuroNL2LTL ([S15]) shows verifier-in-the-loop checks and repair; SIRNA ([S5]) validates LLM→SMT translations before comparing. JUGAAD's compiler/solver trust boundary is the same lesson applied to everyday spoken rules.
3. **We highlight mechanisms, not the wrapper.** Language-invariant semantic fingerprints, witness-grounded clarification that rewrites IR, evidence-bound deterministic explanations, deletion-minimal unsat cores and counterexample-carrying semantic diff are the defensible ideas; the prompt is not.
4. **We added an independent runtime replay in semantic diff** so every counterexample is checked by both the symbolic encoding and the concrete evaluator (an engineering response to verification tooling risk).
5. **We commit to honest labels in the repo:** the fixture parser is an oracle; live Sarvam calls are unverified; novelty is a search finding.

For the full reasoning trail, see [RESEARCH_NOTES.md](RESEARCH_NOTES.md).
