# Prior Art Landscape

Cut-off: **2026-12-24**. Citation IDs `[S#]` refer to [sources.md](sources.md), where links, authors, confidence labels and access notes live.

How to read this: every paper claim below is based on the abstract/metadata fetched on 2026-12-24 (label **[A]** in sources). Vendor/product claims are based on documentation or landing-page titles/descriptions only; no product was trialled. The final section states what is *not* claimed.

---

## 1. Seven clusters

### Cluster 1 — Controlled natural languages and natural-language programming

**Sources:** Kuhn 2014 `[S1]`; RuleCNL `[S2]`; Linguine `[S3]`.

- **Kuhn (2014)** surveys and classifies controlled natural languages (CNLs): natural-looking languages restricted in vocabulary/grammar so they remain precise and machine-processable. It establishes the decades-old trade-off between naturalness and formal precision that any "write rules in your language" system inherits. (Page/title verified; full text not re-read in this pass.)
- **RuleCNL (2014)** `[S2]` is a CNL for business-rule specifications whose core feature is aligning rule definitions with the business vocabulary for traceability and consistency; it provides editors and automatic mapping into SBVR (Semantics of Business Vocabulary and Business Rules), which is grounded in first-order logic. It establishes CNL + business vocabulary + logical grounding.
- **Linguine (2025)** `[S3]` is a natural-language-inspired programming language in a controlled subset of English with formal semantics and a complete compiler pipeline (lexing, parsing, clause graph, desugaring into a typed IR, Hindley–Milner-style type inference, abstract interpretation, Python backend). It statically resolves pronouns and guarantees they are unambiguous and well-typed. It establishes that an NL-shaped surface can compile through a typed IR with static checks.

**What this means for JUGAAD:** we are not inventing "natural language with formal semantics". The novelty must be in the end-to-end loop, the spoken code-mixed Indic input, and the specific verification/clarification/runtime mechanisms — not in the idea of a CNL or an NL-to-typed-IR compiler.

**What these do not cover:** Indic code-mixed speech, LLM extraction as an untrusted front end, SMT conflict/witness/MUS analysis of event-condition-action rules, witness-guided user clarification, deterministic receipts, semantic diff with counterexamples.

### Cluster 2 — LLM → DSL / business rules and SMT verification

**Sources:** NL business automations `[S4]`; SIRNA `[S5]`; DSL Assistant `[S6]`; Microsoft Power Automate Copilot `[S7]`; related AI-assisted DSL design appears in `[S6]`.

- **No-code/low-code NL business automation (2022)** `[S4]` applies a large language model to translate natural-language business rules/automations into a domain-specific language interpretable by a business rule engine. It compares language-model configurations across target domains and explores constrained decoding to ensure syntactically correct DSL output. This is direct prior art for "LLM extracts a business rule DSL for an engine"; its verification focus is syntactic correctness of generated DSL.
- **SIRNA — "Verifiable Checks for Business Rule Consistency" (Aug 2026)** `[S5]` is the **closest neighbour on the verification side**. It is a tool/framework for checking consistency between natural-language documentation of business rules and their evolving implementations using SMT solvers. In a tax cost-calculation case study, it (1) uses LLMs to translate NL documentation into candidate SMT formulas, (2) runs checks to validate the translations, and (3) converts corresponding business rules into equivalent SMT representations and validates them against the NL formalizations. It reports significantly fewer false positives/negatives than baselines and offers explainability for findings. It is a recent arXiv preprint.
- **DSL Assistant (2024)** `[S6]` uses GPT-4o to generate DSL grammars and example instances, with multiple interaction modes for evolving DSL design and automatic error repair. It targets DSL *development*, not runtime verification of user rules.
- **Microsoft Power Automate Copilot** `[S7]` is a mainstream commercial feature for creating automations/cloud flows with natural language (landing/documentation page only). It demonstrates market demand for NL-driven automation authoring.

**Closest-neighbour comparison (SIRNA vs JUGAAD):**

| Dimension | SIRNA `[S5]` | JUGAAD (v0.1) |
|---|---|---|
| Problem | Docs vs implementation consistency for business rules (tax cost calculations) | Authoring spoken everyday automation rules and executing them safely |
| Input | Natural-language documentation (presumably English; not stated as Indic/code-mixed) | Spoken code-mixed Indic/English utterances (fixtures offline; Sarvam live path unverified) |
| Role of LLM | Translate NL docs to candidate SMT formulas, then validate translations | Propose candidate typed rules in a fixed JSON grammar; compiler rejects invalid ones |
| Role of SMT | Check consistency between NL formalization and implementation | Find conflict witnesses, dead-rule unsat cores, overrides; prove equivalence/diff; rewrite must preserve prior semantics |
| End-user clarification | Findings + explainability reported; no witness-grounded question → IR rewrite loop described in abstract | Solver witness → one question in user's language → answer rewrites loser guard to `guard AND NOT(winner)` → re-verify |
| Runtime | Consistency checking, not executing the rules | Conflict-gated deterministic executor, dry-run, content-addressed receipts, idempotency, audit log |
| Language-invariance | Not a described goal | Fingerprint excludes language/IDs/order/provenance; four fixture languages share one hash |
| Semantic diff with runtime replay | Not described | Z3 difference + concrete runtime replay of the counterexample |

**What this cluster does not cover:** spoken code-mixed Indic input, multi-language semantic identity, real-time ECA execution with receipts, witness-guided natural-language clarification that edits the policy, and deterministic evidence-bound explanations of individual executions.

### Cluster 3 — SMT policy analysis at industrial scale

**Sources:** AWS Zelkova `[S8]`; "A billion SMT queries a day" `[S9]`; AWS IAM Access Analyzer policy validation docs `[S10]`.

- **Zelkova (2018)** `[S8]` applies SMT-based automated reasoning to AWS access policies: semantic analysis of policy semantics rather than purely syntactic checks. It established SMT as practical for cloud security policy analysis inside a major cloud provider.
- **"A billion SMT queries a day" (2022)** `[S9]` reports on running SMT-based automated reasoning at AWS scale (a billion queries per day), establishing feasibility and engineering patterns for production SMT services.
- **IAM Access Analyzer policy validation** `[S10]` documents productised policy validation in AWS IAM (checks and findings for policies).

**What this means for JUGAAD:** SMT-backed policy analysis at scale is real, proven engineering and a strong justification for using Z3. It also means "we use SMT" is not novel by itself.

**What this cluster does not cover:** end-user spoken Indic rules, an ECA rule language for everyday notifications/tags, witness-grounded clarification dialogue, evidence-bound runtime receipts, semantic diff of spoken policies. Access policies are structured JSON/DSL artifacts authored by cloud users, not code-mixed speech.

### Cluster 4 — IoT trigger-action rule conflict detection and LLM reasoning limits

**Sources:** AutoIoT `[S11]`; IoT conflict-detection survey `[S12]`; LLM vs static analysis for IoT rules `[S13]`.

- **AutoIoT (Nov 2024)** `[S11]` is the **closest neighbour on the generation + conflict side**. It proposes an automated IoT platform based on LLMs and formal verification techniques for end-to-end automation: device information extraction, LLM-based rule generation, conflict detection, and conflict avoidance. It aims to help users generate conflict-free automation rules and help developers generate code in smart-home platforms. (Abstract-level information only.)
- **Survey on Conflict Detection in IoT-based Smart Homes (2023)** `[S12]` introduces a conflict taxonomy with formal definitions, an advanced conflict model, and a systematic review of conflict-detection approaches in smart homes. This establishes a mature research field around trigger-action rule conflicts.
- **"Cracking IoT Security: Can LLMs Outsmart Static Analysis Tools?" (Jan 2026)** `[S13]` evaluates several LLMs across a multi-category interaction-threat taxonomy for openHAB trigger-action-condition (TAC) rules, compared with static-analysis ground truth (oHIT) on original and mutated datasets. Finding highlighted in the abstract: LLMs show promising semantic understanding on some action/condition threats, but accuracy degrades significantly for threats requiring cross-rule structural reasoning. This directly supports JUGAAD's trust boundary: LLMs can help author/extract, but correctness analysis should be symbolic.

| Dimension | AutoIoT `[S11]` | JUGAAD (v0.1) |
|---|---|---|
| Domain | Smart-home IoT device automation | Shopkeeper/operator everyday business rules (notifications, tags) |
| Input | Natural language (not described as Indic code-mixed) | Spoken code-mixed Indic/English (offline fixtures now; live unverified) |
| LLM role | Device info extraction + rule generation | Candidate rule extraction only (strict JSON schema, Sarvam 105B) |
| Verification | Formal verification techniques integrated for conflict detection/avoidance | Z3: conflicts + boundary witness, dead rules + deletion-minimal unsat core, overrides, semantic diff + replay |
| Trust boundary | LLM + formal verification integration | Compiler as explicit trust boundary; typed IR; fingerprint excludes provenance |
| User clarification | Not described as a witness-based question that rewrites the policy; avoidance/generation aimed at conflict-free rules | One question built from solver boundary witness in user's language (five languages for demo shape) → answer compiles to `guard AND NOT(winner)` → re-verify |
| Runtime & audit | Rule generation + conflict avoidance; no receipted deterministic execution described | Conflict-gated executor, dry-run, receipts, idempotency, audit log |
| Language identity | Not a focus | One semantic fingerprint across Hinglish/Hindi/Marathi/Tamil fixtures |

**Honest read:** AutoIoT already combines LLM rule generation with formal conflict detection for TAC rules. JUGAAD's distinction cannot be "LLM + conflict detection for rules"; it must be the full loop and the specific mechanisms (spoken Indic code-mix, compiler trust boundary, witness-driven clarification in the user's language, deterministic runtime evidence, semantic fingerprint, counterexample diff). The survey and benchmark support the importance of the problem and the "keep the LLM out of correctness" design.

### Cluster 5 — Verified NL → formal logic, intent automation, conversational/voice programming

**Sources:** NetIntent `[S14]`; NeuroNL2LTL `[S15]`; NL2LTL / VLTL-Bench `[S16]`; voice-controllable APIs `[S17]`; Convo `[S18]`; CodeVaani `[S19]`.

- **VLTL-Bench / NL2LTL benchmark (2025)** `[S16]`: argues existing NL→temporal-logic benchmarks measure translation accuracy without testing whether atomic propositions can be grounded in a concrete state space, and introduces a benchmark with state spaces, NL specifications, formal specifications and sample traces to measure verification and verifiability. Establishes that "verifiable NL→formal translation" is an active benchmarked problem.
- **NeuroNL2LTL (May 2026)** `[S15]`: a neurosymbolic architecture routing NL translation through an intermediate representation whose mapping to LTL is structure-preserving; generated specifications get satisfiability and non-triviality checks; a minimal-edit repair fixes near-miss outputs; verifier-in-the-loop training uses verification outcomes as RL rewards. On 200k+ requirements it reports 28% semantic equivalence with references and 86% verified-satisfiable. This is close in spirit on the *verified IR* theme, but for temporal logic requirements rather than executable everyday ECA rules, without Indic speech or a witness-based user clarification loop.
- **NetIntent (2025)** `[S14]`: intent-based SDN automation with IBNBench datasets covering intent translation and flow-conflict detection across ODL/ONOS controllers, benchmarking 33 open-source LLMs. Establishes LLM-based intent translation + conflict detection in networking; not everyday spoken Indic policies, and not a clarification-and-execution loop.
- **Designing Voice-Controllable APIs (2020)** `[S17]`: proposes patterns and annotations so API developers can map sentences to API calls at design time. Adjacent to voice→API mapping, not rule verification.
- **Convo (2020)** `[S18]`: user study (n=45) of a conversational programming system comparing voice, text and voice-or-text input. Found users appreciated voice efficiency and text precision; novices were more optimistic about voice programming; recommends tailoring to experience and allowing preferred input modes, visualisations, and custom NLU/ASR for programming. Motivates JUGAAD's voice-first-plus-visible-IR design (and a text fallback), not a verification technique.
- **CodeVaani (2025)** `[S19]`: a multilingual, speech-driven assistant for *understanding code* in learners' native languages inside IIT Bombay's Bodhitree LMS; integrates Indic ASR, code-aware transcription refinement and a code model with text+audio answers; reports 75% response accuracy in a 28-beginner study with >80% positive rating. It is the closest Indic-voice + code system found, but its task is code explanation/learning, not authoring and formally verifying automation rules.

### Cluster 6 — Code-mixed Indic NLP and regional-language coding tools

**Sources:** HinGE `[S20]`; COMI-LINGUA `[S21]`; CST5 `[S22]`; BhashaCode `[S23]`; Hindawi `[S24]`; BhashaX `[S31]`; GUVI `[S32]`.

- **HinGE (2021)** `[S20]`: a corpus for generation and evaluation of code-mixed Hinglish text (human-generated and rule-based from parallel Hindi–English sentences), and shows widely used metrics are ineffective on code-mixed data. Establishes that code-mixed Indic text is a first-class NLP problem with its own evaluation pitfalls.
- **COMI-LINGUA (2025)** `[S21]`: 125K+ manually annotated Hindi–English code-mixed instances across five tasks (matrix language ID, token-level language ID, POS, NER, MT), 376K+ expert annotations, both Devanagari and Roman scripts; zero-shot LLMs outperform traditional tools; fine-tuning reaches up to 95.25 F1 NER and 98.77 F1 MLI. Establishes mature datasets/models for Hinglish NLP.
- **CST5 (2022)** `[S22]`: data augmentation for code-switched semantic parsing by fine-tuning a T5 model on ~100 seed utterances to generate code-switched utterances from English ones; releases Hinglish-TOP (10k human-annotated Hinglish utterances) and 170K+ generated utterances; achieves same semantic parsing performance with up to 20× less labelled data. Establishes code-switched **semantic parsing** as a viable task.
- **BhashaCode** `[S23]`: GitHub repository described as "A multi-lingual system programming language engine allowing native coding in Hindi, Tamil, Telugu, and other Indian scripts simultaneously" (metadata only; low activity/0 stars, not audited). **Hindawi Programming System** `[S24]`: long-standing Indian-language programming system (Wikipedia-level background). **BhashaX** `[S31]`: landing page title "BhashaX — Code in Your Mother Tongue" (not audited). **GUVI** `[S32]`: HCL GUVI learning platform advertising coding/data-science courses in learners' native languages (education, not verification).

**What this means for JUGAAD:** code-mixed semantic parsing (CST5 especially) shows language understanding for code-mixed commands has prior work, and native-script coding/learning tools exist. None of these found sources compile everyday spoken rules to a verified IR with conflict analysis, clarification, deterministic receipts, or semantic diff. For extraction, JUGAAD relies on Sarvam 105B rather than training a parser; CST5/COMI-LINGUA would be relevant if we later fine-tune.

### Cluster 7 — Sarvam and Indian voice-agent platforms

**Sources:** Sarvam docs `[S25]`–`[S30]`; Bolna `[S33]`; SquadStack `[S34]`; Ringg `[S35]`; Vomyra `[S36]`.

- **Sarvam AI docs** provide the building blocks JUGAAD uses: chat completions v2 with `sarvam-105b` (flagship chat model) and `sarvam-105b-conversations` (tuned for realtime dialogue/voice agents, 32k context), response-format JSON schema structured outputs `[S25]`; Saaras v4 speech-to-text with `codemix` mode and `language_code` `[S26]`; Bulbul v4 Flash text-to-speech with a speaker list and base64 `audios` response `[S27]`; and Voice Agents with a tool-calling harness (instructions, variables, tools, hooks, knowledge base, agentic loop) `[S28]` `[S29]`. The `llms.txt` index `[S30]` documents auth via `api-subscription-key` and the `SARVAM_API_KEY` convention.
- **Indian voice-agent platforms** all sell adjacent capabilities: Bolna markets natural phone conversations in Hindi, English, Tamil and more `[S33]`; SquadStack markets voice AI agents for sales in India with 9 Indian languages `[S34]`; Ringg markets multilingual agents across calls, chat, WhatsApp and web `[S35]`; Vomyra markets no-code voice agents with Indian phone numbers `[S36]`. Landing pages only; not trialled.

**What this means for JUGAAD:** Sarvam makes the spoken-language side buildable with three APIs; commercial platforms are potential distribution/integration partners, not direct prior art for the verification loop. In the sources reviewed, we found **no public documentation** of an SMT/formal-verification layer that proves conflicts among user-authored rules, asks a witness-based clarification question and executes with receipts. That is a "not documented in what we reviewed" statement, not proof of absence.

---

## 2. Comparison matrix

Legend: **✓** present/described; **◐** partial, limited or planned; **—** not present / not described in the source we reviewed. For commercial systems this reflects public landing-page/documentation only. "Indic speech?" means handling spoken code-mixed Indic languages, not merely having an Indian-language UI.

| System / source | Year | Input | Formal target / IR | Automated verification | End-user clarification loop | Indic speech? | Deterministic runtime + receipts |
|---|---:|---|---|---|---|---|---|
| SIRNA `[S5]` | 2026 | NL docs + implementation | SMT formulas | ✓ LLM→SMT translation checks, consistency vs implementation | — (explainability of findings) | — (not described) | — (checking tool) |
| AutoIoT `[S11]` | 2024 | NL + device info | IoT automation rules | ✓ conflict detection/avoidance | — (not described as witness question) | — (not described) | — (rule generation/avoidance) |
| IoT conflict survey `[S12]` | 2023 | Research review | Formal conflict taxonomy | ◐ reviews detection approaches | — | — | — |
| LLM vs static analysis `[S13]` | 2026 | TAC rules (openHAB) | Interaction-threat taxonomy | ✓ benchmark of LLM vs static analysis | — | — | — |
| NL2LTL / VLTL-Bench `[S16]` | 2025 | NL specifications | LTL + state spaces/traces | ✓ benchmark/verifiability | — | — | — |
| NeuroNL2LTL `[S15]` | 2026 | NL requirements | IR → LTL | ✓ satisfiability, non-triviality, repair | — | — | — |
| NetIntent `[S14]` | 2025 | Network intents | SDN flows / configs | ◐ LLM benchmark incl. conflict datasets | — | — | — |
| NL business automations `[S4]` | 2022 | NL business rules | DSL for a rule engine | ◐ constrained decoding (syntax) | — | — | ◐ rule engine execution; no receipts described |
| Linguine `[S3]` | 2025 | Controlled English | Typed IR → Python | ✓ type inference, abstract interpretation | — | — | ◐ compiles/executes Python; no receipts |
| RuleCNL `[S2]` | 2014 | CNL business rules | SBVR (FOL-grounded) | ◐ vocabulary alignment, editors | — | — | — |
| Convo `[S18]` | 2020 | Voice/text conversational programming | System under study | — | — (study of input modes) | — | — |
| CodeVaani `[S19]` | 2025 | Spoken Indic languages (for code learning) | — | — | — | ✓ | — (code answers, not rule execution) |
| BhashaCode / BhashaX / Hindawi / GUVI `[S23]` `[S24]` `[S31]` `[S32]` | various | Native-script coding / courses | Source code | — | — | — (script coding/education, not speech) | ◐ code execution/learning, no receipts |
| Sarvam Voice Agents `[S28]` `[S29]` | current | Speech + text | LLM agent with tools/variables | — (agent harness) | ◐ conversational agent can ask follow-ups (not solver-witness grounded) | ✓ | ◐ tool calls / orchestration; not a verified rule runtime |
| Bolna / SquadStack / Ringg / Vomyra `[S33]`–`[S36]` | current | Speech | LLM voice agents | — (not documented) | ◐ conversational agents | ✓ | ◐ integrations/telephony; not documented as formal rule receipts |
| **JUGAAD v0.1 (this repo)** | 2026 | Spoken code-mixed Indic/English | Typed ECA IR + semantic fingerprint | ✓ Z3: conflicts + boundary witness, dead-rule deletion-minimal core, overrides, semantic diff + runtime replay | ✓ witness → one question (demo shape, 5 languages) → boolean answer → loser gets `guard AND NOT(winner)` → re-verify | ◐ fixtures for hi-Latn/hi-IN/mr-IN/ta-IN; live Sarvam path written but **unverified** | ✓ deterministic executor, conflict gate, dry-run, content-addressed receipts, in-memory idempotency/audit; explanations deterministic |

Footnotes:

- The JUGAAD row describes the intended whole system; offline evidence is class A, live voice evidence is absent. See [docs/EVALUATION.md](../docs/EVALUATION.md).

---

## 3. Closest neighbours: what to say and what not to say

1. **SIRNA (2026)** — *closest verification-side neighbour.* It shares LLM-generated SMT formalizations, validation of those translations, explainability and a business-rule case study. We must cite it and say: "SIRNA checks NL docs against implementations using SMT; JUGAAD turns spoken code-mixed rules into an executable ECA IR, uses SMT to find a boundary conflict, asks the user one question about that witness, compiles the answer into an exception, and then executes deterministically with receipts; it also proves semantic differences with runtime-replayed counterexamples." Do not say "no one has combined LLMs and SMT for business rules".
2. **AutoIoT (2024)** — *closest generation+conflict neighbour.* It already combines LLM rule generation with formal conflict detection/avoidance for IoT automation rules. We must say: "AutoIoT does conflict detection and avoidance for smart-home TAC rules; JUGAAD differs in domain (spoken everyday business rules), language (code-mixed Indic), the explicit compiler/fingerprint layer, witness-grounded clarification that rewrites the policy in the user's language, a conflict-gated deterministic runtime with receipts/idempotency, and evidence-bound explanations + semantic diff." Do not claim "first to combine LLM rule generation with formal conflict detection".
3. **NeuroNL2LTL / VLTL-Bench (2025–2026)** — share the "verified intermediate representation" idea. They target LTL requirements and translation verifiability; not spoken Indic rules, not ECA execution, not user clarification. Cite them as evidence that verified IRs are an active research direction.
4. **AWS Zelkova / billion SMT queries** — establish SMT policy analysis as real at scale; cite as justification for Z3, not as a competing feature claim.
5. **Sarvam Voice Agents / Bolna / SquadStack / Ringg / Vomyra** — complementary orchestration/voice platforms. JUGAAD should be positioned as a verification/execution tool these agents can call, not as a competing voice-agent platform.
6. **CodeVaani / BhashaCode / Hindawi / BhashaX / GUVI** — establish Indic-language voice+code and native-script coding/learning demand; none provides formal rule verification or spoken everyday-rule automation.

---

## 4. Novelty statement (defensible wording)

> "Prior art covers every ingredient separately — controlled natural languages, LLM-to-DSL business rules, LLM+SMT verification (SIRNA), IoT trigger-action conflict detection and avoidance (AutoIoT and the IoT conflict-detection literature), verified NL-to-LTL translation (NL2LTL, NeuroNL2LTL), SMT policy analysis at scale (AWS Zelkova), code-mixed Indic semantic parsing datasets, regional-language coding/education tools, and Indic voice-agent platforms. In the literature and documentation we reviewed up to 24 December 2026, we did not find an existing product or paper that closes the full loop for spoken code-mixed Indic everyday rules: speech → compiler-verified typed IR with language-invariant semantic identity → SMT conflict witness / dead-rule core / override / semantic diff → one witness-grounded clarification question in the user's language whose answer compiles to an exception and re-verifies → conflict-gated deterministic execution with receipts/idempotency/audit → deterministic evidence-bound explanations. This is a literature/landscape finding, not a legal novelty opinion."

**Immediate caveats to say in the same breath:** no patent search; search-tool limits; commercial platforms not audited; 2026 preprints may be unrefereed; related work under other terminology may exist; live Sarvam pipeline not yet exercised.

---

## 5. What would change this conclusion

- A paper or product that (a) accepts spoken code-mixed Indian languages, (b) compiles to a formal rule representation, (c) checks semantic conflicts with a solver, (d) asks the user about a concrete counterexample and revises the rules, and (e) executes deterministically with receipts. If found, JUGAAD's contribution narrows to specific mechanisms/evaluation; we would cite it and reposition honestly.
- A commercial voice-agent platform with an undocumented formal rule verifier (would require demo/trial/docs access to verify).
- A patent or published application covering witness-guided clarification rewriting for rule sets. None searched yet.
- Evidence that LLM extraction without a compiler is reliable enough that the trust-boundary value proposition is weak — the IoT benchmark `[S13]` and SIRNA `[S5]` suggest the opposite, but evidence in this exact domain is needed.

See [gap-and-novelty.md](gap-and-novelty.md) for the differentiator-by-differentiator analysis and falsifiers.
