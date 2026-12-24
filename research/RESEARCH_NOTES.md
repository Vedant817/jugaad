# Research Notes — Working Log (2026-12-24)

This is a dated working log, not a polished report. It records how the prior-art review was done, what failed, what changed in the design, and what remains open. The stable outputs are [README.md](README.md), [prior-art.md](prior-art.md), [gap-and-novelty.md](gap-and-novelty.md) and [sources.md](sources.md).

---

## 1. Questions we started with

1. Is there already a product or paper that turns spoken Hinglish/Indic everyday rules into verified automation?
2. Is "LLM + rules + conflict detection" already done? If so, what exactly is left?
3. Which parts can we honestly call mechanisms vs standard engineering?
4. What can be proven offline without a Sarvam API key before the hackathon starts on 25 December 2026?

---

## 2. Search path and tool limits

- **`websearch` tool:** returned **HTTP 402** on use. Not usable for this review.
- **DuckDuckGo HTML endpoint:** returned bot-blocked pages; not usable.
- **Direct fetching worked:** `webfetch` and `curl` could retrieve direct URLs when the URL was known. Some sites rejected default User-Agent / non-browser requests:
  - `https://doi.org/10.1162/COLI_a_00168` → HTTP 403 on 2026-12-24 (ACL Anthology `J14-1005` was 200).
  - `https://bhashax.org` → HTTP 406 with a default curl UA, HTTP 200 with a browser-like UA.
  - `https://www.thinnest.ai` → no response (curl code 000, timeout); omitted from sources.
- **arXiv API:** `https://export.arxiv.org/api/query?id_list=...` returned Atom XML with titles, authors, publication dates and abstracts. All 17 arXiv sources were fetched this way; `arxiv.org/abs/...` pages were separately status-checked (200 on 2026-12-24).
- **Sarvam docs:** `docs.sarvam.ai` pages and `llms.txt` were reachable (200) and used to write the client contract. The docs tree is discoverable via `llms.txt`.
- **Commercial landing pages:** fetched titles/descriptions for Bolna, SquadStack, Ringg, Vomyra, BhashaX, GUVI, BhashaCode and Power Automate Copilot. Not trialled.

**Consequence:** source discovery relied on prior knowledge of the literature plus targeted direct fetches and the arXiv API for known IDs. It is **not** a reproducible keyword-search sweep. Discovery recall is the main weakness; see [README.md](README.md) §Method and [gap-and-novelty.md](gap-and-novelty.md) §6.

---

## 3. Sources that shifted the thinking

- **SIRNA (arXiv:2608.00396, 2026-08-01)** — closest verification-side neighbour. Abstract: LLM translates NL documentation to candidate SMT formulas, checks validate the translations, then business rules are converted to equivalent SMT and validated against the NL formalizations; tax cost-calculation case study; explainable findings; fewer false positives/negatives than baselines.
  - *Effect:* can't claim "first LLM+SMT business rule consistency". Must position JUGAAD's different loop: spoken code-mixed input → ECA typed IR → boundary witness → user-language question → guard rewrite → receipted deterministic execution.
- **AutoIoT (arXiv:2411.10665, 2024-11-16)** — closest generation+conflict neighbour. Abstract: LLM+formal-verification IoT platform doing device-information extraction, LLM-based rule generation, conflict detection and avoidance.
  - *Effect:* can't claim "first LLM rule generation + conflict detection". Must differentiate on domain (everyday business rules not smart-home TAP), Indic code-mixed speech, compiler trust boundary, witness-grounded clarification, deterministic receipts and diff.
- **"Cracking IoT Security: Can LLMs Outsmart Static Analysis Tools?" (arXiv:2601.00559, 2026-01-02)** — abstract: benchmarks LLMs on openHAB TAC interaction threats vs `oHIT` static-analysis ground truth; LLMs promising on some semantic threats but accuracy degrades significantly on threats requiring cross-rule structural reasoning.
  - *Effect:* direct empirical support for "LLM proposes, solver decides"; use in pitch and design rationale.
- **NeuroNL2LTL (arXiv:2605.22874, 2026-05-20)** — abstract: structure-preserving intermediate representation to LTL, satisfiability/non-triviality checks, minimal-edit repair, verifier-in-the-loop RL; 28% semantic equivalence and 86% verified satisfiable on 200k+ requirements.
  - *Effect:* verified IRs and repair are an active research direction; our repair is specifically user clarification of a solver witness, not automated model repair. Also a reminder to report honest success rates (e.g. 28% semantic equivalence shows NL→formal is hard).
- **VLTL-Bench (arXiv:2507.00877, 2025-07-01)** — benchmark for verifiability of NL→LTL with state spaces/traces; translation accuracy alone is insufficient.
  - *Effect:* supports treating verification as the product, not extraction.
- **NetIntent (arXiv:2507.14398, 2025-07-18)** — IBNBench includes FlowConflict datasets and benchmarks 33 LLMs on intent translation and conflict detection in SDN.
  - *Effect:* LLM conflict detection is studied in networking; not spoken Indic everyday rules; reinforces need for symbolic analysis.
- **CST5 (arXiv:2211.07514, 2022-11-14)** and **COMI-LINGUA (arXiv:2503.21670, 2025-03-27)** and **HinGE (arXiv:2107.03760, 2021-07-08)** — code-mixed Hinglish data/semantic parsing exist at scale (Hinglish-TOP 10k human-annotated + 170k generated; COMI-LINGUA 125K+ instances across 5 tasks).
  - *Effect:* "Indic code-mixing" is not an unexplored NLP gap; our gap must be the rule-verification loop. If 105B extraction underperforms, these datasets are fine-tuning options.
- **Convo (arXiv:2003.01318, 2020-03-03)** — n=45 study of voice vs text vs both for conversational programming; voice efficiency vs text precision; novices more optimistic.
  - *Effect:* motivated showing the IR/transcript and allowing text input as well as voice; don't assume voice-only is always preferred.
- **CodeVaani (arXiv:2511.20654, 2025-10-08)** — IIT Bombay Bodhitree Indic speech-driven code-learning assistant, 75% response accuracy in n=28 beginners.
  - *Effect:* closest Indic-voice + code system; task is code explanation/learning, not rule compilation/verification. Useful related work.
- **RuleCNL (arXiv:1406.2096, 2014-06-09)** and **Linguine (arXiv:2506.08396, 2025-06-10)** — CNL + business vocabulary → SBVR/FOL, and controlled English with typed IR/static checks/Python backend.
  - *Effect:* NL-shaped formal languages and typed IRs have deep prior art; don't claim them.
- **AWS Zelkova (2018)** / **A billion SMT queries a day (2022)** — SMT policy reasoning is proven at scale.
  - *Effect:* justifies Z3 engineering; "we use SMT" is not novel.
- **Sarvam docs** — `sarvam-105b` structured outputs with `response_format` `json_schema`; `saaras:v4` with `mode=codemix`; `bulbul:v4-flash` with speaker IDs; Voice Agents tools/harness; `api-subscription-key` auth.
  - *Effect:* shaped `sarvam.py`, `SarvamParser`, `scripts/live_smoke.py` and the production topology proposal.

---

## 4. Design decisions that came out of the research

1. **Positioning shift: verification/execution layer, not a voice agent.** Voice-agent platforms own conversation/telephony; LLMs cannot guarantee cross-rule structural correctness. JUGAAD is the tool those agents call.
2. **IR restricted to a decidable, typed ECA fragment** (one guard → one action; `notify`, `suppress_notify`, `add_tag`; priority; events). Chosen so Z3 encodings are exact and the compiler + runtime stay understandable. Trade-off: cannot yet express timers, state updates, aggregates, multi-action rules.
3. **Language-invariant fingerprint excludes IDs, ordering, provenance, language, parser and schema.** Enables cross-language semantic identity claims and tests; caveat: two different schemas could share a rule hash, so `semantic_diff` requires schema equality and the fingerprint is a semantic checksum, not a full program identity.
4. **Same priority + same event + same effect key + different value + overlapping guards = conflict.** Never silent "last rule wins". Higher priority is the explicit override mechanism; overridden-rule warnings flag rules that can never win.
5. **Clarification from the solver's witness, not from the LLM.** Integers minimised to boundary values (`5001`, hour `0`); non-integers chosen deterministically with joint SAT checks; templates only for the demo witness shape, English fallback; negative-first answer cues; unresolvable answers fail without modifying the program.
6. **Deterministic explanations only.** "No evidence, no claim": texts are rendered from IR/witness/receipt values, never from model output.
7. **Offline demo honesty.** Since no `SARVAM_API_KEY` existed, the demo path uses `FixtureParser` — explicitly a lookup oracle for six hand-authored sessions, not a general NL parser. The README, demo and docs repeat this caveat. All sarvan request-shape tests are stubbed and labelled as such.
8. **Semantic diff with independent replay.** After Z3 finds a differing witness, the concrete planner is run on both programs to confirm old/new outcomes. Guards against encoding bugs and makes explanations verifiable by the runtime itself.

---

## 5. Engineering findings during the build (offline)

- **Witness extraction bug caught by adding correlated-constraint tests:** choosing non-numeric witness values independently could produce a state that satisfies each field's local check but violates the joint guard. Rewritten to fix each chosen value and SAT-check remaining fields with all prior choices pinned; added `test_correlated_non_numeric_choices_yield_a_real_witness`. Also added a fallback test where all preferred/probe strings are banned (`test_string_witness_falls_back_when_all_preferred_probes_are_banned`).
- **Schema strictness:** `Schema.from_dict` now rejects unknown top-level keys and type-inapplicable field keys (`min`/`max` only on int, `values` only on enum) — added tests.
- **Money formatting bug risk:** `context.hour` must not print as `₹0`; `render_state_human` formats only fields named `balance`, `amount`, `price` or `total` as ₹; test asserts `hour=₹` never appears.
- **Test count is 105 across 8 files** (offline, no network): ir 10, compiler 10, verifier 21, runtime 19, explanation 15, parsers 13, sarvam 10, demo 7.
- **CLI `ir` output** includes derived `guard_text` plus a top-level `session` and `fingerprint`; those are not in `Program.to_dict()`.

---

## 6. Open questions / things we could not verify

**Research**
- [ ] Do any patents cover witness/counterexample-guided clarification of rule conflicts? No patent database searched.
- [ ] Do any commercial voice-agent products internally verify rule conflicts or produce receipts? Not trialled.
- [ ] Are there papers under "trigger-action programming", "feature-model conflict explanation", "conversational rule authoring", "voice authoring of business rules", or Indian-language sources? Not searched systematically due to search-tool limits.
- [ ] None of the 2026 preprints (SIRNA, NeuroNL2LTL, IoT benchmark) has been checked for peer-review status or later revisions.
- [ ] Native-speaker judgement of the four localized clarification questions and diff narrative: not collected. Templates are authored but not validated with speakers.
- [ ] "Thinnest.ai" could not be reached; only a candidate name from prior awareness, not included.

**Engineering / validation**
- [ ] Live Sarvam 105B structured output: does the `json_schema` response format with nested `$defs`/`anyOf` work as assumed, or does it need simplification? Unknown until run.
- [ ] Live Saaras v4 transcription quality on code-mixed shopkeeper speech and on names/numbers/days. Unknown.
- [ ] Bulbul v4 Flash speaker behaviour and pronunciation of the four templates. Unknown.
- [ ] Extraction accuracy and latency across 4 languages: no live data; plan is in [docs/HACKATHON_PLAN.md](../docs/HACKATHON_PLAN.md).
- [ ] Solver independence: `analyze`/`semantic_diff`/dead-rule results have not been cross-checked against brute-force enumeration. Proposed.
- [ ] Durability/concurrency: in-memory idempotency/audit only. No crash tests.
- [ ] Privacy: receipts/explanations can contain customer state; no redaction or retention policy implemented.
- [ ] Performance on more than a few rules: not benchmarked.
- [x] T3 Code project registration and initial commit: done at the end of the 2026-12-24 build session (see the session handoff for the project ID and commit SHA).

---

## 7. First actions on Day 1 (25 December 2026)

1. Set `SARVAM_API_KEY` in the environment and run `.venv/Scripts/python scripts/live_smoke.py --verbose`; record raw output, errors and latency (without leaking the key).
2. Fix `candidate_json_schema`/`SYSTEM_PROMPT` minimally if structured output is rejected or malformed; keep changes versioned in the log.
3. Start `eval/utterances.jsonl` (20 utterances, growing to 40) with golden rules and language labels.
4. Run the clause-by-clause official rules check (deadline, submission artifacts, allowed dependencies/deployment).
