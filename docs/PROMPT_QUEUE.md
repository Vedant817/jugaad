# JUGAAD — Competitor-Inspired Improvement Prompt Queue

Derived 2026-12-25 evening from the Sarvam hackathon wall corpus (120 submitted
posts, 82 handles) plus live X search (`#SarvamYearEndHackathon`) and direct
inspection of competitor demos. A continuous agent works this queue top-down:
implement the smallest version of the highest-priority unchecked prompt, run the
focused tests, commit, tick the box, repeat. **Guardrails:** never submit
hackathon forms/posts, never change Sarvam default models/endpoints, keep the
offline fixture path working with no key, every change verified by a test run.

## Evidence (source posts/demos)

| Entry | Pattern worth stealing |
| --- | --- |
| [Suno](https://suno-voice.vercel.app/) (@shareefsheik34 ×5 wall posts) | One widget, emotional H1 ("Your words, their language."), Speak/Text toggle, one CTA; Roman-script input ("type Telugu in Roman letters, no Telugu keyboard needed"); consent guardrail marketed as a feature |
| [Docket demo](https://www.mydocket.store/demo) (@QubitSuperposed) | Single "Start the demo" CTA, reassurance line ("No login… Nothing is sent… closes after 24 hours"), **"Things to try" checklist** of scripted scenarios |
| APNA (@rupakbera21) | "Calm, Apple-inspired" polish: frosted nav, refined type/spacing, micro-interactions, clean cards; palette/logo locked first; named screens (Ghar, Record, Review, Radio) make it feel complete |
| KARYA (@aadivsaaho) | Credibility numbers in the post: "31 tests, mobile/desktop and live verification passed" |
| Saath / Trunk Call | One-line outcome pitch ("You speak your language. Nani hears hers, in your voice." / "The whole internet, one phone call away") + GIF + live/repo link in every post |
| KoshAI / Sankalp Saathi | Approval pattern ("Nothing is saved until you say yes"); honest Live/Demo status badges in UI |

Wall corpus stats: 105B mentioned in 18 posts, Bulbul 16, Saaras 11, Prism 7;
54/120 posts carry a media/demo link. Most Day-1 posts are announcements —
the polished, single-CTA live demos above are the exception and read as
"fully functional products" (240+ quality-point projects look like this).

## Queue (priority order)

- [x] **P1 — Guided demo mode ("Start the demo")**: one hero CTA auto-runs the
  Hinglish sample end-to-end (compile → witness → suggested answer → verified
  clean → receipt) with step highlighting; cancel anytime; works in fixture
  mode with no key. *Why:* Docket pattern; judges see the whole product in <30s
  without reading anything. *Acceptance:* fresh visitor reaches a receipt with
  ≤2 clicks; existing manual flow untouched; UI tests cover the guided path.
- [x] **P2 — "Things to try" checklist card**: five scripted one-click
  scenarios (Sunday·Kumar witness, Sharma exception, Monday ₹5,001 boundary,
  Marathi ₹5,000→₹8,000 diff, speak/type Tamil rule), each auto-filling the
  workspace. *Acceptance:* each card drives the existing flows; no new backend.
- [x] **P3 — Hero outcome copy + trust chips**: H1 outcome-first ("Speak your
  shop rules. Z3 proves them before they run."), subline naming 10 languages +
  Hinglish, chips: 10 Sarvam products · works offline, no key · deterministic
  receipts. Single primary CTA scrolls to Step 1. *Acceptance:* above-the-fold
  on mobile viewport; copy matches verified claims only.
- [x] **P4 — Credibility strip**: live-verified numbers near the hero/sidebar:
  217 tests green · frozen live dev 16/16 compiled, 15/16 equivalent ·
  heldout 18/18, 13/18 · ~350ms p50 · fingerprint `77fd09e2…`. *Acceptance:*
  numbers traceable to `docs/EVALUATION.md §3.16`; no new claims.
- [x] **P5 — Roman/Hinglish-first onboarding copy**: sample area leads with
  "Type or speak Hinglish — no Hindi keyboard needed" (Suno pattern); keep
  native-script samples one tap away. *Acceptance:* copy-only + sample order.
- [x] **P6 — Safety/consent line at Execute**: "Nothing leaves this browser /
  server until you press Execute; receipts are stored locally; replay is
  idempotent" microcopy by the Execute button + README limits alignment.
  *Acceptance:* copy matches actual service behavior (verify in `service.py`).
- [x] **P7 — Step progress rail + success micro-interactions**: Steps 1–4 get
  persistent progress indicators and a subtle success state on "Verified
  clean" (APNA pattern). CSS/JS only. *Acceptance:* no layout shift on mobile;
  existing UI tests green.
- [x] **P8 — Chaptered demo video**: re-record the live walkthrough with
  the guided demo's step highlighting/progress rail as the chapter visuals
  (Witness → One question → Receipt), added as new release asset
  `jugaad-guided-demo.mp4` (existing assets kept). *Acceptance:* mp4 ≤5MB, plays in GitHub release.
- [x] **P9 — Credibility before/after + named limitation**: extend the P4
  credibility strip with one concrete before/after and one named limitation
  (X-research 2026-12-26 takeaway #2: verifiable claims and honest bug notes
  beat adjectives). *Why:* the strip already carries frozen §3.16 numbers;
  adding the guard-fix delta (strict `se zyada` `>` weakened to `>=`, dev
  equivalence 13/16 → 15/16 in §3.15 → §3.16) and the guard's stated limits
  makes the claim checkable instead of adjectival. *Acceptance:* strip
  contains `13/16→15/16 after guard fix (strict > weakened to >=)` exactly
  once and `guard abstains on ambiguous amounts (multiple/negated/time)`
  exactly once (accurate to the guard in `sarvam.py`: it abstains on
  multiple amounts, negations, time words, and otherwise ambiguous
  amounts); no unverified numbers added; strip stays one compact wrapping
  row; numbers traceable to `docs/EVALUATION.md` §3.15/§3.16; UI tests pass.
- [x] **P10 — Teach-back step in "Things to try"**. Script one messy-input scenario ending in an undoable
  confirmation + an explain-back prompt at the end of the demo checklist
  (source: X-research 2026-12-26 takeaway #3 — approval/undo and teach-back
  patterns, e.g. Kissa preview → approve/discard → undo, Samjhe?/Samjhao
  explain-back with gap-only re-explanation). *Why:* lets a judge go from
  messy spoken-style input to a confirm/discard moment they control, then
  restate the compiled rule in their own words before executing.
  *Acceptance criteria* include one additional final "Things to try"
  card loads a single messy input and drives only existing flows; it stops
  before Execute so the user can edit/discard the result (the undo path);
  an explain-back prompt (e.g. "In your own words, who gets notified and
  when?") appears at the end of the scenario; no auto-execute and no new
  backend unless separately specced; UI tests cover card presence/order
  and the no-auto-execute stop.

- [x] **P11 — Show a refusal, read-back and undo.** The 13:11 and 14:03 research
  entries suggested showing the original input and these transitions. The [30-second demo](evidence/teach-back.mp4)
  uses local browser captures and typed answers. It stops before execution.

## Track 05 strategy builds

- [x] **T1 — Owner inbox ("Who needs a follow-up today?")**: synthetic sample ledger
  (`sample-ledger-v1`) computed live against the selected policy through the existing
  compile → analyze → dry-run execute path; notify/suppress/no-match rows sorted
  Notify-first with winner reasons, and owner follow-up tasks saved only on this
  device (browser storage, deduped by fingerprint+revision+row key). Per
  `TRACK_05_STRATEGY.md` build order 1.
- [x] **T2 — Threshold compare + approve/undo**: compare the sample ledger under
  both ₹5,000 and ₹8,000 resolved policies (notify counts and changed rows),
  approve the ₹8,000 list as the inbox policy or undo back to ₹5,000; any switch
  invalidates the prior approval (stale — prepare again) and approval alone
  creates no tasks. Per `TRACK_05_STRATEGY.md` build order 2.
- [x] **T3 — Generated vs ledger evidence**: show the Z3 semantic-diff smallest
  counterexample labelled "Generated example (not a ledger row)" separately from
  the dry-run changed-rows list, which stays authoritative for ledger rows even
  when no rows change. Per `TRACK_05_STRATEGY.md` build order 3.
- [x] **T4 — Try to fool it (adversarial scenario)**: seventh "Things to try"
  card scripts three answers through the existing answer input +
  clarification flow before any confirm: an unclear answer and an
  instruction-injection answer both stop fail-closed (error shown, conflict
  still open, no rules changed), then a clear answer resolves to
  verified-clean with a teach-back restatement and Undo restoring the
  original rules; stops before Execute. Source: X-research 2026-12-26 15:11
  takeaway #1 (adversarial/clarifying beats are the demo: "Try to fool it",
  on-camera clarification before confirm). Backend prerequisite: the
  instruction-style acceptance bug found by the Step-0 probe was fixed in
  `8faed78` (`interpret_answer()` rejects override/broadcast phrasing
  fail-closed); probe after the fix: unclear rejected 422, injection
  rejected 422 with fingerprint unchanged and conflict remaining, clear
  answer accepted (R1, conflicts=0).
- [x] **T5 — Zero dead-ends handoff packet (no-match rows)**: every inbox row
  classified "No match" gets a per-row "Copy handoff packet" button that builds
  a plain-text packet (customer, balance, day, outcome, why, policy read-back,
  short fingerprint, `sample-ledger-v1`, source utterances joined with ` | `)
  and copies it via `navigator.clipboard.writeText` with a textarea fallback;
  clipboard failure shows the packet in a readonly textarea instead of erroring
  silently, and a one-line status confirms nothing was sent. Source:
  X-research 2026-12-26 18:03 takeaway #1 (zero dead-ends ends in a usable
  handoff packet, not an error toast).
- [x] **T6 — One-sentence pipeline arrow-line (hero)**: one compact, visually
  secondary `.pipeline-line` directly under the hero trust chips —
  "Saaras hears → 105B proposes → Z3 proves → Bulbul asks → receipt confirms"
  (aria-label same text); H1/subline/chips/strip wording otherwise unchanged.
  Source: X-research 2026-12-26 19:11 takeaway #1 (the pipeline is now told
  as one sentence; JUGAAD's demo should carry one arrow-line).

- [x] **T7 — Per-reply language label + translate-once cache**: the witness
  question carries a "Reply language: <Label> (<code>)" chip derived from the
  current `#lang` selection used for analysis (all 12 options labelled),
  hidden with the question area on clean/no-question states; `translateQuestionLocked()`
  checks an in-memory `Map` keyed `${lang}|${questionText}` before the
  `/translate` call and caches only on success, so a repeated line in the
  same language is served without a second bill. Source: X-research
  2026-12-26 19:11 takeaway #2 (replies labelled by language;
  translate-once-per-language as a cost/onboarding claim). No credibility-strip
  or backend changes.

- [x] **T8 — Managed Agents morning-review prep bundle (draft-only, unverified)**:
  ready-to-submit `POST /v2/crons` payload template
  (`examples/managed-agents/schedule.morning-review.json`: weekday 09:00
  `Asia/Kolkata`, `overlapPolicy: skip`, 300s cap, `<AGENT_ID>`/`<CHANNEL_ID>`
  placeholders) whose `promptTemplate` requires JUGAAD compile-and-verify +
  dry-run-only execute, never sends any customer message, and stops at a
  Notify/Suppress/No-match draft ending "Draft only — owner approval required
  before any send"; offline validator (`scripts/verify_managed_agents_prep.py`)
  + tests. Per `TRACK_05_STRATEGY.md` build order 6; docs:
  https://docs.sarvam.ai/managed-agents/features/schedules and
  https://docs.sarvam.ai/managed-agents/features/tools-overview. **Execution
  UNVERIFIED** (no Sarvam key/account; nothing submitted or run) and Managed
  Agents == the form's "Cowork" product is **UNCONFIRMED** publicly as of
  2026-12-26 — no product credit claimed.

- [x] **T9 — Synthetic-audio labelling + Saaras 30s limit in credibility strip**:
  static muted labels at both Bulbul TTS speak controls — Step-2 full label
  under Listen (Bulbul TTS)/`questionAudio` ("Synthetic voice (Bulbul TTS) —
  computer-generated, not a recording of a person.") and receipt short label
  at Speak receipt/`receiptAudio` ("Synthetic voice (Bulbul TTS)") — plus one
  appended credibility-strip segment ("Saaras REST ≤30s/clip → split or Batch
  (≤2h)"); frontend copy only, no audio/backend behaviour changes. Source:
  X-research 2026-12-26 17:10 takeaway #1 (anti-impersonation labelling:
  Ghar FM plays the real recording before a clearly separate Bulbul
  translation; Suno markets its consent guardrail) + takeaway #2 (published
  limits with denominators and a workaround). Saaras limits per
  https://docs.sarvam.ai/api/api-guides-tutorials/speech-to-text/overview
  ("Limits": REST `POST /speech-to-text` max 30 seconds per request; Batch
  up to 2 hours/file, 20 files/job).

- [x] **T10 — Prism disagreement demotion segment in credibility strip**: one
  appended credibility-strip segment ("Prism disagreement → 422, conflict stays
  open") after the Saaras segment; frontend copy only, no backend behaviour
  changes. Source: X-research 2026-12-26 20:04 takeaway #1 (guardrails
  published as demotions with numbers — Spiik/Antakshri pattern). Wording
  verified by `docs/BUILD_LOG.md` P2-12 ("Disagreement between Prism and a
  recognized local answer returns 422 and leaves the conflict open") and
  `tests.test_service::test_prism_cannot_override_explicit_refusal`. Context
  only (not a strip claim): parent-verified 390px overflow = 0
  (`scrollWidth == innerWidth` at 390px, 2026-12-26).

- [x] **T11 — Judge-ready 5-step click path + shot list in Judge Brief**: compact
  "Judge click-path (under a minute, no tutorial)" subsection directly after
  the Watch-first block in `docs/JUDGE_BRIEF.md` (live link → Start the demo /
  Compile & Verify → Z3 Boundary Witness Sunday · Kumar · ₹5,001 → All clear /
  Teach it back / Undo → owner inbox Prepare/Compare ₹5,000 → ₹8,000/Save on
  this device), plus a one-line-per-video shot list using only verified
  release/local assets (guided demo ~10s, checkpoint2-polished 15s captioned,
  offline CLI 73s, `docs/evidence/teach-back.mp4` ~30s, stops before
  execution); UI labels matched to `src/jugaad/ui/index.html` exactly
  ("Save follow-up tasks on this device", "Teach it back",
  "Undo — restore original rules"). Docs only. Source: X-research
  2026-12-27 01:12 takeaway #1 ("a judge should not need a tutorial":
  five-step README click path plus a shot list).

## Daily external actions (not agent-autonomous)

- Day-2..5 posts from `docs/SUBMISSION_PACK.md` (agent prepares; posting needs
  the owner's logged-in X via Browse — see scheduled Day-2 task).
- Final Shipped submission before Dec 30 from `docs/SUBMISSION_PACK.md` §5.

## Checkpoint 3 (Stranger Test) & 2026-12-27 16:04 IST research queue

- [x] **T12 — Stranger-friendly mode banner**: collapse the developer-endpoint
  text (`/transcribe`, `/speak`, `SQLite`, `SARVAM_API_KEY`) inside a native
  `<details>` inside `#modeNotice`, leading with a calm one-line status
  (`Demo mode — sample shop data, nothing is sent anywhere.`) so `Start the demo`
  sits comfortably above the fold on 390px phones. `#serverModePill` keeps the
  exact `Offline Fixture Mode (no SARVAM_API_KEY)` label. Source: 2026-12-27
  Checkpoint 3 first-fold audit (`stranger_390.png`, `stranger_1280.png`).
- [x] **T13 — Calm collapsible hero stats (`Proof & limits`)**: wrap the dense
  7-line `<p class="credibility-strip">` inside a collapsed `<details
  class="credibility-details">` with a one-line summary (`269 tests · 10 Indian
  langs · ₹0 sent · Proof & limits`) so non-technical testers see one clear
  action before the stats wall while judges keep every verified number one tap
  away. Source: Checkpoint 3 first-fold audit.
- [x] **T14 — Plain-language demo cue & top-3 numbered path**: add one short
  line beside/under `Start the demo` (*"Tap once to watch two clashing shop
  rules get fixed — 5 seconds, no login."*) and keep `Things to try` readable
  with numbered `1`–`3` badges on the first three scenarios (no jargon rename
  breaking existing tests). Source: Checkpoint 3 audit + X-research 2026-12-27
  16:04 takeaway #3.
- [x] **T15 — Borrowed-Margins "Limits → Fixes" table in README & Submission Pack**:
  add a crisp 5-row **Limit → Fix → Verified result** table grounded strictly
  in repo evidence (`EVALUATION.md §3.15–3.20`, `BUILD_LOG.md`, `tests/test_sarvam.py`):
  strict `>` vs `>=` (`13/16 → 15/16`), word-number guard, monadic speedup
  (`0.7 / 0.8 / 2.2 ms`), Odia `od-IN` → `or-IN` split, and negative-first/Prism
  `422` refusal (`20/20` probes, `0` mistaken sends). Source: X-research
  2026-12-27 16:04 takeaway #1.

## Day 4 queue (2026-12-28 X-research & race-safety pass)

- [x] **T16 — Inspectable & individually deletable saved tasks (`localStorage` memory inspector)**:
  collapsible `<details id="inboxSavedListDetails">` in Owner Inbox listing every
  `jugaad-inbox-task:*` entry (customer, day, balance, short fingerprint, policy
  status) with a per-row **Remove** button, kept in sync on load, Save, Clear,
  and Remove. Source: X-research 2026-12-27 22:04 takeaway #1 (Dost pattern).
- [x] **T17 — Mid-rewrite race-safety guard (`compileAndAnalyze` + `applyClarification`)**:
  only reset `compiling`/`compileBtn.disabled` for the latest `compileSeq`, and
  guard `applyClarification()` against stale responses if the user edits rules,
  switches preset, or re-compiles while `/clarify` is in flight (never overwrite
  newer edits). Source: X-research 2026-12-28 15:49 takeaway #2 (Awaaz Relay
  delayed-response test).
- [x] **T18 — Live Engine Inspector (model, lang, HTTP status, latency ms)**:
  collapsible `<details id="engineInspectorDetails">` in the right rail logging
  every real `apiJson` call (endpoint, parser/model, language code, status incl.
  `422`/`409`, measured ms, max 30 entries, Clear button — zero secrets/PII).
  Source: X-research 2026-12-28 15:49 takeaway #1 (GranthaPulse pattern).
- [x] **T19 — Source-rule tag badges (`R1`/`R2`/`Boundary`) in Owner Inbox rows**:
  show which compiled rule drove each Notify / Suppress / No-match decision right
  inside the row's reason cell (Red Pen numbered source-tied checks). Source:
  X-research 2026-12-28 15:49 takeaway #2.
- [x] **T20 — Refresh Day-4 X drafts & Swap-and-Cheer tester checklist for 10/11 credited products**:
  update `docs/SUBMISSION_PACK.md` §7 to reflect **`Voice Agents` now credited
  (10/11, `prods=65`, `dp=20`, `265` pts)**, Engine Inspector, per-task delete,
  race guard, `JUGAAD-one-rupee.mp4`, and a 3-check tester card (`<=280` chars &
  all 3 tags verified). Source: 2026-12-28 live board + 15:49 takeaway #3.

## Day 5 final-day queue (2026-12-29 X-research & OffScript Swap-and-Cheer follow-through)

- [x] **T21 — Summing test breakdown & separate voice-eval denominators (`#proofBreakdown`)**:
  fix stale `271 → 273` test counts in `index.html`, `README.md`, `tests/test_ui.py`,
  and `docs/EVALUATION.md` (`14 → 27` test files), and publish exact summing
  test breakdown (`120+76+39+33+5=273`) plus separate §3.21 denominators
  (`10/10` heldout, `16/20` right / `4/20` rejected / `0` FP-FN / `20/20` NFC diffs /
  `Human ear: pending`). Source: Checkpoint 4 (OffScript) + X-research 2026-12-29 08:04 takeaway #2.
- [x] **T22 — Clue + source-rule ladder on blocked `422` clarification answers**:
  when `/clarify` rejects an unclear or injection answer (`422`), append the
  conflicting rule IDs (`rule_a vs rule_b`) and active witness question to reread
  before example replies — keeping the user's codemix input intact. Source:
  X-research 2026-12-29 12:04 takeaway #1 (Padhao clue ladder).
- [x] **T23 — Explicit `Left blank for you` chip on no-match rows & `Remembered:` task prefix**:
  mark `No match` Owner Inbox rows with `.inbox-held-chip` (`Left blank for you`),
  distinct from `Notify` and `Suppress`, and label saved `localStorage` rows with
  `Remembered:` + revision + short fingerprint. Source: X-research 2026-12-29 08:04 #1 (GODFIN) + 11:11 #3 (Dolphin).
- [x] **T24 — Day-5 final-day X drafts (`docs/SUBMISSION_PACK.md` §8)**:
  write 5 verified `<=280` X-weighted-char posts carrying all 3 tags, live URL,
  counted proof (`273` tests, `qp=46` tied `#1`, `10/10` heldout, `16/20` synthetic
  voice `0` FP/FN, OffScript cheer), and zero confidential preview info.
