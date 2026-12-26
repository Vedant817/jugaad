# JUGAAD user-study protocol — consent, PII, tasks, and measures

> **Status: PROTOCOL ONLY — no study run, no results.** No participants have been
> recruited, no sessions have been held, and there are no findings, scores, or
> quotes to report from this document. It exists so that, if a study is ever run,
> its consent, success criteria, and analysis plan were fixed **before** the first
> session — and so that [EVALUATION.md](EVALUATION.md) §8's open human-evidence gap
> (class E: user/market evidence, currently **Absent**) has a named remedy.
> Do not cite this protocol as evidence that any person understood, trusted, or
> could use JUGAAD.

Audit item P2-14 (`docs/JUGAAD_FULL_AUDIT.md` §5, item 14). Scope: a small
formative study of 5–10 shop operators/small-business users, protocol only.

## 1. Aim and research questions

JUGAAD as it stands is an offline-fixture pipeline with a live-UI guided demo:
compile → Z3 verify → one witness-based clarification question → rewrite →
re-verify → execute with a receipt (`README.md`, "Limits & honest status").
Templates and answer cues cover hi-Latn (Hinglish), hi-IN (Hindi), mr-IN
(Marathi), and ta-IN (Tamil-English mix), with en-IN fallback; other fixtures
are pending native-speaker review and are **out of scope** for this protocol's
language claims.

Research questions (formative, not confirmatory):

- **RQ1 — Witness comprehension.** Does the participant understand the concrete
  witness question (who / how much / which day) as a question about *their*
  rules, in their own language?
- **RQ2 — Teach-back correctness.** Can the participant restate the conflict and
  their chosen resolution in their own words, correctly?
- **RQ3 — Trust at the execute step.** When the participant presses Execute and
  sees a receipt, can they say what ran, what did not run, and what the receipt
  proves — and do they report trusting that step, and why or why not?
- **RQ4 — Language comfort.** Is the participant comfortable speaking/typing and
  being questioned in Hinglish/Hindi/Tamil/Marathi as available, or does the
  language of the interface itself become a barrier?

## 2. Participants

- **N:** 5–10 participants. Small-n formative study; see §6.
- **Population:** Indian-language shop operators / small-business users who set
  or follow everyday shop rules themselves (e.g. credit reminders, closing-day
  exceptions) in Hinglish, Hindi, Marathi, or Tamil.
- **Inclusion:** age 18 or older; runs or works in a shop/small business and
  makes day-to-day decisions there; uses at least one of the four languages
  above for work; able to give informed consent in a language they understand
  (consent script read aloud, §3).
- **Exclusion:** under 18; a contributor to, or supervised by someone building,
  JUGAAD (conflict of interest / demand characteristics); unable to consent;
  recruited through their own employer in a way that makes refusal costly.
- **No coercion of vulnerable populations:** recruitment is by direct invitation
  with time to decide; nobody's employment, credit, services, or relationship
  with the study team depends on taking part; declining or stopping carries no
  penalty and needs no reason.
- **Compensation:** a flat amount for time/travel, decided and stated in the
  invitation **before** consent, paid in full **not contingent on completion** —
  a participant who withdraws at minute two is paid the same as one who
  finishes. The amount is recorded in the study log, never in the shared dataset.

## 3. Consent and PII

### 3.1 Plain-language consent script outline

The facilitator reads this aloud in the participant's chosen language before any
task; a printed copy in that language is left with the participant. Short
sentences; no jargon ("verify", "IR", "receipt" are explained by what they do).

1. **Purpose:** "We are testing a new way for shop owners to give rules to a
   computer by speaking or typing. We want to learn whether the questions it
   asks make sense. We are testing the software, not you."
2. **Voluntary:** "Taking part is your choice. You may skip any question, take a
   break, or stop at any time."
3. **Withdraw anytime:** "If you stop, nothing bad happens, your payment is
   unchanged, and — if you ask — we delete your notes and any recording."
4. **Audio is separate and optional:** "Participation never requires audio.
   Audio recording is a separate choice: only if you say yes to recording do we
   record, and you can say yes to the study and no to recording. We can also
   type your words instead of recording your voice."
5. **Synthetic data only:** "Please use the sample shop we give you. Do not use
   real customer names, real balances, or phone numbers."
6. **What the outputs are:** "Nothing you do here sends a real message to any
   real customer. This is a test system with sample data."
7. **Questions:** "You can ask us anything before or during the session, in your
   own language."

Consent is confirmed by a teach-back check ("So that I know I explained well:
what happens if you want to stop halfway?"), and verbal consent is noted with a
pseudonym (§3.4). Any doubt about understanding = do not start; reschedule or stop.

### 3.2 What is / is not recorded

| Recorded (with consent) | NOT recorded, ever |
|---|---|
| Task outcomes vs the pre-fixed criteria in §4, timings, assist/error counts | Real customer names, real balances/outstanding amounts, phone numbers |
| The participant's own rule wordings and teach-back answers (in their language) | Photos or copies of account books, khata/ledger pages, payment apps |
| Comprehension-probe answers and qualitative notes (§5) | Contact details stored together with study data |
| SUS responses (§5) | Audio, unless the separate opt-in in §3.1(4) was given |
| Which mode was used (offline fixture vs live UI, typed vs spoken) | Anything identifying the participant's shop, locality, or family |

Rules used in tasks are the synthetic shopkeeper rules already in the repo
(fixtures use invented names such as "Kumar"/"Sharma" and invented amounts).
If a participant starts to give a real name or amount, the facilitator pauses,
reminds them to use the sample, and redacts that segment from notes (§7).

### 3.3 Storage and deletion timeline

- Data live **only on the study machine** (the facilitator's local machine):
  no cloud sync, no emailing transcripts, no committing raw data to this repo.
- Audio (only if opted in) is stored encrypted at rest, in a folder named by
  pseudonym, and **deleted within 30 days** of the session (sooner once
  transcripts/notes are checked). If encryption at rest is unavailable on the
  study machine, audio is not recorded at all.
- Pseudonymised notes and task sheets are kept only until the study write-up is
  folded into `EVALUATION.md` §8, then deleted; the destruction date is logged.
- Any scheduling/contact list is kept separately from study data and destroyed
  once compensation is settled and the study closes.
- The study SQLite/UI state used during sessions is a throwaway local database
  with synthetic data only, deleted with the session files.

### 3.4 Anonymisation

- Each participant gets a pseudonym (`P01`, `P02`, …); notes, timings, and SUS
  sheets carry only the pseudonym. **No contact details are stored with the data.**
- Language, mode (typed/spoken, fixture/live-UI), and broad role ("shop
  operator") may be recorded per pseudonym because RQ1–RQ4 need them; shop name,
  locality, age, and gender are not collected unless a participant volunteers
  them, and never in a form that could re-identify them in a sample this small.
- Any future write-up quotes only pseudonymised, synthetic-data task content —
  and only from real sessions. This protocol contains no quotes.

## 4. Tasks (~20 minutes, scripted)

Setup (not timed): offline fixture mode + live-UI guided demo, participant's
chosen language for facilitator speech; tasks use the repo's synthetic Hinglish
baseline policy (R1 `balance > 5000 AND name != 'Sharma'` → notify; R2 Sunday →
suppress) unless the participant's own rules in Task 1 replace it. Two modes are
allowed and recorded per participant: **typed/dictated** (participant types, or
the facilitator types their spoken words verbatim) and **spoken** (live STT, only
if that path is the one under test). Mode is a property of the session, never
blended in analysis: in fixture mode, unseen phrasing may fail to compile because
`FixtureParser` is a lookup oracle — that is a **system outcome to record**, not
a participant failure.

**All success criteria below are fixed before the first session. They must not
be edited after seeing any participant's data; changes require a dated protocol
amendment written before the next session.**

| # | Task (facilitator script, abridged) | Pre-fixed success criteria |
|---|---|---|
| 1 | "Tell the computer two rules for your shop, in your own language — speak or type. Use the sample names/amounts on this card." Facilitator does not reword their rules. | **Produced:** two intelligible shop rules in the participant's own words, entered as spoken/typed. **System outcome recorded separately:** compiled / failed closed (quote the diagnostic). Producing rules counts as task success even if fixture mode cannot parse them. |
| 2 | Facilitator shows the witness question for their compiled/sample rules (e.g. Sunday · Kumar · ₹5,001 — "should you be notified?"). "Tell me in your own words: what is it asking, and what happens in each case?" (teach-back) | Restates ≥2 of the 3 witness elements (Sunday; Kumar; ₹5,001) **and** correctly states that the answer picks which rule wins. Scored per rubric before the session, not negotiated after. |
| 3 | "Answer the question your way — yes, no, or your own words." Then: "Now press Undo. What do you expect to happen?" then press it. | Participant answers without the facilitator operating the UI; **predicts** the conflict returns on undo; after undo, confirms the original conflict/question is back (or says what differs). Assist count recorded. |
| 4 | "Now press Execute yourself." After the receipt: "In your own words: what ran, for whom, and what does this receipt tell you? Did anything go to a real customer?" | Correctly states the action taken (notify / no action) for the synthetic case shown, names the synthetic customer/day it applied to, and states that **no real-world message was sent**. Scored on content, not on trusting the system (RQ3 trust rating is collected separately, §5). |
| 5 | Transfer: facilitator loads the Marathi-edited variant with the threshold changed **₹5,000 → ₹8,000** and shows the semantic-diff result. "Something changed. What is different now, and for whom?" | Participant identifies that the change is the threshold (not the day/name) and gives a correct concrete consequence: e.g. Kumar at ₹5,001 on a Monday was notified before and is **not** notified now (amounts ₹5,001–₹8,000 fall in the gap). Spot-check only; exact wording not required. |

Timing per task (start/stop by facilitator clock), assists (facilitator help
given), and errors (mis-taps, misunderstood prompts) are logged per task. Tasks
may be skipped at the participant's request; a skipped task is recorded as
skipped, never scored as failed silently.

## 5. Measures

- **Task success / time:** per-task binary outcome against §4 criteria, seconds
  per task, assist and error counts, and the system outcome from Task 1.
- **Comprehension probes (scripted, asked after Tasks 2–5):**
  1. "The question mentioned a person, an amount, and a day. What were they?"
  2. "If you had answered the other way, what would change for that person?"
  3. "After you pressed Execute, how do you know what happened?" (RQ3)
  4. "Was there any word or sentence you would say differently in your language?"
- **Usability scale:** the **System Usability Scale (SUS)** — 10 items, standard
  SUS administration and scoring — administered post-session in the participant's
  language (validated translation if available; otherwise facilitator read-aloud
  translation, flagged as a limitation). SUS is named here as the instrument; no
  SUS scores exist yet and none are asserted by this protocol.
- **Trust probe (RQ3):** one post-execute question — "How much do you trust that
  receipt? Why?" — recorded verbatim in the participant's language.
- **Qualitative notes template** (one row per participant × task):

  ```text
  Pseudonym: ____  Language: ____  Mode (typed/spoken, fixture/live-UI): ____
  Task #: ____  Start/stop: ____  Success (per §4): Y / N / skipped
  Assists: ____  Errors: ____  System outcome (diagnostic if failed): ____
  Participant's own words (verbatim, original language): ____
  Facilitator observations (observable behaviour only, no interpretation): ____
  Follow-up probe needed: ____
  ```

## 6. Analysis plan

- **Descriptive only.** With n = 5–10 there is no basis for significance claims,
  population estimates, or comparisons between languages/modes beyond reporting
  the counts observed.
- Report per task: n succeeded / n attempted (skips shown separately), median and
  range of time, assist/error tallies; per probe: which elements were restated.
- SUS (if collected): individual scores and median/range, labelled with the
  administration language; no benchmarking against published norms as a pass/fail.
- Qualitative notes: short thematic summary (e.g. where wording confused, where
  the witness helped), each theme traceable to pseudonymised task rows.
- Report failures of the system (compile failures, unanswered clarifications,
  diff misreadings) at face value; never reclassify a system failure as a
  participant error after the fact.
- Any write-up is labelled formative/small-n in its first paragraph.

## 7. Risks and mitigations

| Risk | Mitigation |
|---|---|
| Misunderstood consent (participant agrees without grasping voluntariness/recording choice) | Read-aloud plain-language script (§3.1) in the participant's language; consent teach-back check; separate audio opt-in; do not start on doubt; withdraw-anytime + flat pay make stopping costless. |
| Language embarrassment (speaking/dialect judged, fear of "wrong" language) | Own-language and typed options are first-class (§4); facilitator never corrects dialect or wording; Task 1 success ≠ system compiles; participant may skip speaking tasks without penalty; "we are testing the software, not you" is in the script. |
| Accidental real-data disclosure (real names/balances spoken or shown) | Synthetic-data card presented before Task 1; verbal reminder in §3.1(5); facilitator pauses and redacts any real-data segment from notes immediately; no account books/phones in scope; storage rules in §3.3. |
| Shop interruption / fatigue | ~20-minute cap, break offered, session can be stopped and resumed once or abandoned with full pay. |
| False expectations (participant believes a real reminder service will follow) | Script states plainly that nothing is sent to real customers and this is a test system; no deployment, rollout, or follow-on service is promised. |
| Facilitator leading / demand effects | Scripted prompts (§4–§5); teach-back scored against the pre-fixed rubric; contributor/supervisor exclusion (§2); modes and assists logged so help is visible in the data. |

## 8. Ethics note and status of findings

- This protocol is **protocol only**: no study run, no results, no deployment
  claim. Running it requires only the consent/PII handling above; it does not
  authorise collecting real customer data, sending real notifications, or
  deploying JUGAAD for any participant's business.
- Findings, if a real study is ever run, feed `EVALUATION.md` §8 updates **only
  when real data exists** — i.e. §8 keeps listing user/market evidence as absent
  until sessions have actually been held under this protocol (or a dated
  amendment of it), at which point the §8 text should record what was run, with
  n, mode, and language, descriptively per §6.
- Until then, the honest status remains as in `EVALUATION.md` §1 (class E:
  **Absent**) and §5 (market demand / user value: no user study or pilot).
