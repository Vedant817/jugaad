# JUGAAD — Sarvam Year-End Hackathon Submission Pack

**Track:** Resolution 05 — Stop Procrastinating ("Build an agent that gets everyday tasks done for you")  
**GitHub repo:** https://github.com/Vedant817/jugaad  
**Demo videos:** https://github.com/Vedant817/jugaad/releases/tag/v0.1.0 — assets: `JUGAAD-one-rupee.mp4` (25s captioned Owner Inbox ₹5,000 → ₹8,000 challenge), `jugaad-guided-demo.mp4` (10s guided flow), `jugaad-live-walkthrough.mp4` (13s live UI walkthrough), `jugaad-offline-walkthrough.mp4` (73s offline CLI), plus `docs/evidence/teach-back.mp4` (~30s refusal/undo safety clip)

**Live link:** https://jugaad-eight.vercel.app (verified 2026-12-27: `/`, `/health`, `/languages`, `/sarvam/products`, `/agent/openapi.json`, `/agent/blueprint`, `/agent/simulate-trace`, all 11-language `/analyze` sessions identical fingerprint `77fd09e2…`)

---

## 1. Leaderboard Update Form (`https://www.sarvam.ai/year-end-hackathon#update`) — **SUBMITTED (2026-12-25)**

Confirmation received: *"We've got your update. Review takes about 3 hours, with no reviews from 12 AM to 8 AM IST. Once it's approved, your points will show on the leaderboard."*

- **Registered email:** `vedantmahajan271@gmail.com` (verified on official leaderboard as `Vedant Mahajan`, `veda•••271@gmail.com`)
- **Name:** Vedant Mahajan
- **GitHub repo (public):** `https://github.com/Vedant817/jugaad`
- **Live link:** `https://jugaad-eight.vercel.app`
- **Demo video:** `https://github.com/Vedant817/jugaad/releases/tag/v0.1.0`
- **Pitch deck:** `docs/JUGAAD_PITCH_DECK.pdf` (8-slide PDF, refreshed 2026-12-27 and re-uploaded to release `v0.1.0`)
- **Sarvam products selected (10 wired & pushed on `main` — all documented endpoints):**
  - Sarvam 105B (`POST /v2/chat/completions`, `sarvam-105b-conversations`) — live dev/heldout evaluated (§3.16)
  - Saaras (`POST /speech-to-text`, `saaras:v4`, `codemix`) — 3/3 synthetic voice passes (§3.16)
  - Bulbul (`POST /text-to-speech`, `bulbul:v4-flash` / `bulbul:v3` / `bulbul:v4-pro`) — 3/3 synthetic voice passes (§3.16)
  - Mayura / Sarvam Translate (`POST /translate`, `mayura:v1`) — placeholder-locked translation
  - Sarvam Prism (`POST /v2/systemone`, `sarvam-prism`) — calibrated confidence gate
  - Token Factory (`POST /v2/chat/completions` `gemma4`, `POST /v2/embeddings` `embeddinggemma-2`) — cross-model Z3 consensus + similarity
  - Dictate (`POST /v2/dictate`, `dictate-v1`) — clean multi-rule dictation (Odia `or-IN` mapping)
  - Document AI (`POST /doc-ai/v1/job/parse`, `sarvam-vision-v1`) — policy sheet OCR into compiler
  - Voice Agents (`GET /agent/openapi.json`, `GET /agent/blueprint`, `POST /agent/tools/*`, `POST /agent/hooks/on-{start,end}`, `POST /agent/simulate-trace`) — Samvaad OpenAPI 3.1 tools + HMAC-SHA256 webhooks (actual Samvaad console call pending account/key)
  - Content Studio Dubbing (`POST /dubbing/jobs`, `GET /dubbing/jobs/{id}`) — dub walkthroughs into 10 Indian langs (`+ en-IN, as-IN`, `od-IN → or-IN`, `editor_flow=false`)

*(Honesty note on `Cowork`: Sarvam's Managed Agents REST API (`https://chat.sarvamclaw.sarvam.ai`, `X-Panja-Origin: managed_agents`) is live-verified with draft-only agent `jugaad-morning-ledger-review` (`01MAY38K6W1FCF0AW775JHJSAR`, `schedules_total: 0`, 2026-12-28). Do NOT claim `Cowork` credit until organizers confirm Managed Agents maps to `Cowork`.)*

---

## 2. Sarvam Product Feedback Form Draft (`https://tally.so/r/EqK2bo`, +10 pts)

Real developer friction and concrete wins observed directly while building JUGAAD from `docs.sarvam.ai` and running live evals (2026-12-25):

1. **Odia language code split (`od-IN` vs `or-IN`):** REST STT/TTS/Translate/DocAI validate `od-IN`, while Dictate, Realtime STT, Dubbing, and Document Translation require `or-IN` — and Bulbul v4 speaker IDs use `_or_`. Easy bug to hit when building one multilingual app; a single canonical alias or clearer SDK validation helper would save hours.
2. **Strict comparison semantics in `sarvam-105b-conversations`:** On Hinglish/Indic thresholds, `sarvam-105b-conversations` occasionally weakened strict `"5000 se zyada"` (`>`) to `>=`. Explicit contrasting prompt examples + a narrow fail-closed guard moved dev behavioral equivalence from `13/16` to `15/16` (`13/18` on heldout).
3. **Interactive latency vs standard 105B:** `sarvam-105b-conversations` responded in **~346–362 ms p50** live on our extraction eval, whereas standard `sarvam-105b` timed out on interactive turns. Clear latency guidance comparing both models on the Quickstart page would help hackathon builders immediately.
4. **OpenAPI / machine-readable spec accessibility:** Automated clients trying to fetch `https://docs.sarvam.ai/openapi/apis.json` received HTTP 403, and the `bulbul:v4-flash` voices page only exposes a few personas statically without a simple JSON endpoint/table for all 11 languages. A static JSON roster per language would make multi-language speaker selection much safer.
5. **Document AI `output_format="md"` vs `"markdown"` & gzip on `/results`:** Documenting clearly that `/results` returns gzip even without `Accept-Encoding: gzip` is great (we handled it in our stdlib client), and synchronous small-image parsing (<3 pages) would be super convenient for interactive apps.
6. **What worked brilliantly:** `POST /v2/systemone` (Sarvam Prism calibrated probabilities with `output_tokens: 0` at ₹4/1M!) is an awesome primitive for fail-closed agent guardrails, and `sarvam-105b-conversations` JSON-schema structured outputs compiled `16/16` dev and `18/18` heldout!

---

## 3. Day 1 Social Post Drafts (up to 5/day on X, +4 pts each)

Tag `@SarvamAI` and `@SarvamForDevs` and include `#SarvamYearEndHackathon`. Review before posting — every number matches our verified repo evidence.

**Post 1 (Problem & Pitch):**
> Shopkeepers don't automate reminders because they don't trust an LLM to guess on money.
> Day 1 of #SarvamYearEndHackathon (Track 05): building JUGAAD — speak rules in your Indian language, Z3 proves conflicts before anything runs, asks 1 concrete question, executes with a receipt.
> @SarvamAI @SarvamForDevs

**Post 2 (The ₹5,001 Witness Wow Moment):**
> Two spoken Hinglish rules collide:
> R1: balance > ₹5,000 (except Sharma) → notify
> R2: Sunday → suppress
> Instead of guessing, JUGAAD uses Z3 to find the smallest witness (Sunday, Kumar, ₹5,001) and asks ONE question in Hindi/Tamil/Marathi/10 Indian langs before running.
> @SarvamAI @SarvamForDevs #SarvamYearEndHackathon

**Post 3 (Language-Invariant Semantic Fingerprint):**
> Speak the exact same shop policy in 10 Indian languages (हिन्दी, বাংলা, ગુજરાતી, ಕನ್ನಡ, മലയാളം, मराठी, ଓଡ଼ିଆ, ਪੰਜਾਬੀ, தமிழ், తెలుగు) + Hinglish: JUGAAD compiles all 11 to the exact same canonical IR & semantic fingerprint (`77fd09e2…`).
> One policy identity, verified with Z3.
> @SarvamAI @SarvamForDevs #SarvamYearEndHackathon

**Post 4 (Real Live Eval Numbers + Honesty):**
> Measured our live extraction with `sarvam-105b-conversations` (~350ms p50!):
> • Dev: 16/16 compiled, 15/16 behaviorally equivalent
> • Heldout (first run, no tuning): 18/18 compiled, 13/18 behaviorally equivalent
> • Synthetic voice loop: 3/3 passes with Saaras v4 + Bulbul v4 Flash
> Failure modes surfaced by Z3, not hidden! @SarvamAI @SarvamForDevs #SarvamYearEndHackathon

**Post 5 (10 Sarvam Products, Neuro-Symbolic Safety):**
> Wired 10 @SarvamAI products into JUGAAD's trust-bounded pipeline:
> Sarvam 105B, Saaras v4, Bulbul TTS, Mayura Translate (locked tokens), Sarvam Prism (fail-closed gate), Token Factory (`gemma4` Z3 consensus + `embeddinggemma-2`), Dictate, Document AI, Samvaad OpenAPI tools, and Content Studio Dubbing.
> @SarvamForDevs #SarvamYearEndHackathon

---

## 4. Day 2 Post Drafts (post next morning, +4 pts each, ≤280 chars verified)

**D2-1:** > Day 2 of #SarvamYearEndHackathon: JUGAAD's 5 Day-1 posts are in review. Today: hardening the live demo — new 13s UI walkthrough (witness → 1 question → receipt) on the release page. https://jugaad-eight.vercel.app @SarvamAI @SarvamForDevs

**D2-2:** > Same policy, 11 languages, 1 fingerprint. JUGAAD compiles Hindi, Tamil, Marathi, Bengali + 6 more (and Hinglish) to the identical canonical IR — proof language shouldn't change what your rules mean. @SarvamAI #SarvamYearEndHackathon

**D2-3:** > What's the smallest change that breaks your shop rule? JUGAAD's semantic diff proves old vs new policy with Z3 and returns the minimum counterexample — e.g. ₹5,000 → ₹8,000 edit, checked before it runs. @SarvamAI @SarvamForDevs #SarvamYearEndHackathon

**D2-4:** > Sarvam Prism as a fail-closed gate + Token Factory cross-model Z3 consensus: JUGAAD only executes what two independent checks allow. Untrusted LLM proposes, Z3 disposes. @SarvamAI @SarvamForDevs #SarvamYearEndHackathon

**D2-5:** > Honest eng log: sarvam-105b-conversations ~350ms p50 live, but strict > occasionally weakened to >= on Hinglish thresholds. A narrow guard fixed dev equivalence 13/16 → 15/16. Failure modes published, not hidden. @SarvamAI #SarvamYearEndHackathon

**Posted 2026-12-26 (all 5 wall-submitted HTTP 200, review pending):**
- D2-1 (text updated: "Day-1 posts approved…guided demo mode is live"): https://x.com/Vedant817/status/2136548640172953816
- D2-2: https://x.com/Vedant817/status/2136548704916214120
- D2-3: https://x.com/Vedant817/status/2136548763863015805
- D2-4: https://x.com/Vedant817/status/2136548951017099672
- D2-5: https://x.com/Vedant817/status/2136549008277655970
- Fresh 10-product leaderboard update also submitted 2026-12-26 (video = live walkthrough mp4).

---

## 5. Final Submission Checklist (`https://tally.so/r/GeLR4p`) — **SUBMITTED (2026-12-29)**

Confirmation received: *"Form submitted — Your project is in. Thank you for building with us. We can't wait to try it."*

- [x] Registered email: `vedantmahajan271@gmail.com` · Name: Vedant Mahajan · Solo (no team)
- [x] Track: Resolution 05 — Stop Procrastinating
- [x] Repo (public, HTTP 200, 0 secrets / 0 preview leaks across 135 tracked files): https://github.com/Vedant817/jugaad
- [x] Live demo (HTTP 200, no login): https://jugaad-eight.vercel.app
- [x] Demo video (`1:53`, `1280×720` H.264 `yuv420p`, `2.04 MB`, HTTP 200): https://github.com/Vedant817/jugaad/releases/download/v0.1.0/JUGAAD-final-demo-2min.mp4
- [x] Best 2 social posts: https://x.com/Vedant817/status/2137497882915930384 (`D4-1`, `JUGAAD-one-rupee.mp4`) · https://x.com/Vedant817/status/2137805209862832340 (`D5-2`, `teach-back.mp4`)
- [x] Pitch deck (8 slides, HTTP 200): https://github.com/Vedant817/jugaad/releases/download/v0.1.0/JUGAAD_PITCH_DECK.pdf · Judge entry: `docs/JUDGE_BRIEF.md`
- [x] Products (10 official names; `Cowork` NOT claimed even though draft-only Managed Agents agent `01MAY38K6W1FCF0AW775JHJSAR` is live-verified): Sarvam 105B · Token Factory · Sarvam Prism · Saaras · Bulbul · Dictate · Mayura / Sarvam Translate · Document AI · Voice Agents · Content Studio
- [x] Languages: 10 Indian + Hinglish + en-IN (see `/languages`)
- [x] Evidence: `273` offline tests green (`120+76+39+33+5`), `87.9%` line cov, `225` seeded pairs (`TP 154 / FP 0 / FN 0`), §3.16 frozen dev/heldout + §3.21 Day-4 live verification (`10/10` fresh heldout `320 ms p50`, `16/20` synthetic voice `4/20` rejected `0` FP/FN)
- [x] Public-access confirmation checked (`I confirm`); TTS feedback form marked `No` honestly (`https://tally.so/r/jex4QY` remains optional if you submit it separately with your own audio link & ratings)

---

## 6. Day 3 Post Drafts (fire Dec 27 morning, ≤280 chars verified)

**D3-1:** > Day 3 of #SarvamYearEndHackathon: guided demo + teach-back shipped. One click: sample rules → Z3 witness → answer in your own words → verified clean → receipt. Try it live: https://jugaad-eight.vercel.app @SarvamAI @SarvamForDevs

**D3-2:** > Loophole fixed: our guard only understood digits — 'ek hazar se zyada' slipped through. Now Hinglish + English word-numbers join the fail-closed check; ambiguous amounts abstain. Live: https://jugaad-eight.vercel.app @SarvamAI #SarvamYearEndHackathon

**D3-3:** > 255 tests green · 87.9% line coverage measured · seeded benchmark: 225 pairs, TP154/FP0/FN0 vs brute-force oracle. Receipts before polish. Numbers in EVALUATION §3.18–3.19. Live: https://jugaad-eight.vercel.app @SarvamAI @SarvamForDevs #SarvamYearEndHackathon

**D3-4:** > Bulbul v4 Pro vs Flash, wired right: Flash for live replies, Pro (limited access) for recorded narration with emotion tags — same endpoint, 500-char guard in code. Live: https://jugaad-eight.vercel.app @SarvamAI @SarvamForDevs #SarvamYearEndHackathon

**D3-5:** > Honest limits, published: guard abstains on ambiguous amounts · live voice needs a key · human-speech accuracy unmeasured. Protocol written, results not invented. Trust is the product. Live: https://jugaad-eight.vercel.app @SarvamAI #SarvamYearEndHackathon

**Fire checklist (Day 3):** post all 5 via Browse on Brave (X logged in; serialize, verify "Your post was sent" toast per post, capture URLs) → POST each URL to `/api/post` → one fresh `/api/submit` update (same 10 products, video = guided-demo mp4) → record URLs here with date.

**Posted 2026-12-27 (all 5 wall-submitted HTTP 200, review pending; D3-3 test count corrected to verified 255 before firing):**
- D3-1: https://x.com/Vedant817/status/2137084591257293008
- D3-2: https://x.com/Vedant817/status/2137084735147167773
- D3-3: https://x.com/Vedant817/status/2137084883092869201
- D3-4: https://x.com/Vedant817/status/2137085312660898233
- D3-5: https://x.com/Vedant817/status/2137085378574377024
- Fresh 10-product leaderboard update also submitted 2026-12-27 (video = guided-demo mp4).

---

## 7. Day 4 Post Drafts (fire Dec 28 after 00:00 IST, ≤280 chars & all 3 tags verified)

**Borrowed-Margins style limit → fix summary (ground truth for posts & judging):**

| Limit | Fix | Verified result |
|---|---|---|
| Strict `>` weakened to `>=` | Contrasting examples + threshold guard | Dev equiv `13/16 → 15/16` |
| Word-numbers skipped digit guard | Hinglish/English word-number check + abstention | `tests/test_sarvam.py` green |
| Z3 latency `94/256/726 ms` | Monadic fast verifier + Z3 fallback | `0.7 / 0.8 / 2.2 ms` (`TP154/FP0/FN0`) |
| Odia `od-IN` vs `or-IN` split | Canonical mapper helpers | Contract-tested offline |
| Unclear / injection replies | Negative-first cues + Prism `422` | `20/20` probes, `0` mistaken sends |

**D4-1 (attach `JUGAAD-one-rupee.mp4` from release `v0.1.0`):**
> Change one number — ₹5,000 → ₹8,000 — and which shop reminders vanish? Try the ₹1 probe live on JUGAAD: 6 ledger rows, 4→1 follow-ups, 0 duplicates, nothing sent. https://jugaad-eight.vercel.app @SarvamAI @SarvamForDevs #SarvamYearEndHackathon

**D4-2 (10/11 products credited + live-tested matrix + Managed Agents agent created):**
> 10/11 @SarvamAI products credited (Voice Agents approved) — and LIVE-tested today: Mayura, Prism (0.94 conf), Token Factory (768-d), Dictate, Doc AI, Dubbing + Managed Agents agent created! https://jugaad-eight.vercel.app @SarvamForDevs #SarvamYearEndHackathon

**D4-3 (Fresh 10-language live evals — heldout 10/10 + 20 synthetic voice clips):**
> Fresh 10-lang live evals on @SarvamAI: heldout 10/10 exact & behavioral (320ms p50); 20 synthetic Bulbul+Saaras clips: 16/20 right, 4/20 safely rejected, 0 mistaken sends! https://jugaad-eight.vercel.app @SarvamForDevs #SarvamYearEndHackathon

**D4-4 (271 tests + Engine Inspector + stale `/clarify` race guard + per-task delete):**
> 271 offline tests green · 87.9% line cov · 225 seeded pairs (TP154/FP0/FN0) · live Engine Inspector + stale /clarify race guard + per-task delete shipped. https://jugaad-eight.vercel.app @SarvamAI @SarvamForDevs #SarvamYearEndHackathon

**D4-5 (Swap-and-Cheer 30s try-it checklist):**
> Try-it challenge (no login, 30s): 1) Tap Start the demo 2) Try ₹8,000 vs ₹8,001 in the ₹1 probe 3) Check Engine Inspector — reply with your count or where it broke! https://jugaad-eight.vercel.app @SarvamAI @SarvamForDevs #SarvamYearEndHackathon

**Posted 2026-12-28 (all 5 wall-submitted to `/api/post`, review pending; D4-1 carries native `JUGAAD-one-rupee.mp4` video):**
- D4-1: https://x.com/Vedant817/status/2137497882915930384 (HTTP 200)
- D4-2: https://x.com/Vedant817/status/2137498065905045697 (HTTP 200)
- D4-3: https://x.com/Vedant817/status/2137498332515926487 (HTTP 200)
- D4-4: https://x.com/Vedant817/status/2137498505166119095 (first POST returned HTTP 503 after accepting; immediate retry confirmed HTTP 409 `"You already added this post."`)
- D4-5: https://x.com/Vedant817/status/2137498709969817672 (HTTP 200)
- Fresh 10-product `#update` submitted 2026-12-28 16:10:37 +05:30 (`POST /api/submit` HTTP 200, video = `https://github.com/Vedant817/jugaad/releases/download/v0.1.0/JUGAAD-one-rupee.mp4`, `Cowork` omitted pending organizer confirmation on Managed Agents).

**Day 4 status (2026-12-28 17:09 IST board post-review):** **Rank #87, 296 pts** (`#221 / 265 → #87 / 296`!) — `pts=80` (`20/20` posts credited), `qp=46` (up from `35`, tied with `#1`), `prods=65` (`10/11`), `dp=20` (`4/4` days), `cp=10`, `xp=45`, `st=30`. Only **5 pts** behind `#1` (`301` pts) — the single remaining gap is **`Cowork`** (`10/11 → 11/11`). Do **not** claim `Cowork` (+5) until organizers confirm Managed Agents counts as `Cowork`.

### Checkpoint 4: Swap and Cheer (`https://tally.so/r/jexAq4`) — **SUBMITTED (2026-12-28)**

- **Peer project tried:** **OffScript** (`https://sunilsk17.github.io/OffScript/`) by `sunilsk17` (`@SunilSK_3125` on X) — ran the Tamil payment-reminders Wild limits Pyodide simulation (`305` clips, caught planted second-speaker repeat bug `17/24`, shrunk to `"என வழங்கப்பட்டுள்ளது."`, honestly showed `"Cause still unknown"` / `"Prediction failed"` / `"Not heard by people yet"` on misses).
- **X cheer (not sent to `/api/post` — Day-4 5/5 cap already credited):** https://x.com/Vedant817/status/2137524286932107732
- **Tally confirmation:** *"Form submitted — Your Checkpoint 4 is in. You just made another builder's day. See you tomorrow for the final checkpoint."*

---

## 8. Day 5 Final-Day Post Drafts (Dec 29, before Dec 30 12:00 AM IST, ≤280 chars & all 3 tags verified)

**Board baseline (2026-12-29 10:45 IST):** **Rank `#160`, `296` pts** (`qp=46` tied `#1`, `pts=80` [20/20], `dp=20` [4 days], `prods=65` [10/11]). Posting all 5 Day-5 tweets below + `/api/post` unlocks **`+40` pts** (`pts: 80→100`, `dp: 20→40` streak → **`336` pts**); `Cowork` (+5 → `341` `#1` tie) requires user confirmation. *(Zero mention of any confidential TTS preview model or private audio.)*

**D5-1 (attach `jugaad-checkpoint2-polished.mp4` or `JUGAAD-one-rupee.mp4` — final-day pitch + counted proof):**
> Final day! JUGAAD turns spoken Indian-language shop rules into Z3-verified IR before anything runs. 273 tests (120+76+39+33+5), qp=46 tied #1, 0 sent. Try free, no login: https://jugaad-eight.vercel.app @SarvamAI @SarvamForDevs #SarvamYearEndHackathon

**D5-2 (AI vs Pure Code + deliberate stop):**
> Our favorite beat is when JUGAAD stops: unclear or injection reply → 422 clue ladder naming the conflicting rules (R1 vs R2), and no-match rows stay "Left blank for you." Pure code, zero AI in proofs. https://jugaad-eight.vercel.app @SarvamAI @SarvamForDevs #SarvamYearEndHackathon

**D5-3 (10/11 @SarvamAI live matrix + honest denominators):**
> Live @SarvamAI proof (10 Indian langs): fresh heldout 10/10 exact (320ms p50); 20 synthetic Bulbul+Saaras clips 16/20 right, 4/20 safely rejected, 0 FP/FN, human ear pending. https://jugaad-eight.vercel.app @SarvamForDevs #SarvamYearEndHackathon

**D5-4 (3-axis fool-it scorecard + mobile-first):**
> Try breaking JUGAAD on your phone (320px+, 0 overflow): Tap "Try to fool it" — Accuracy, Clarity & No-bluff badges stop "shayad kal" & injection at 422, then Undo restores rules cleanly. https://jugaad-eight.vercel.app @SarvamAI @SarvamForDevs #SarvamYearEndHackathon

**D5-5 (What we learned from Swap & Cheer + honest limits):**
> Shoutout to @SunilSK_3125's OffScript (Checkpoint 4): inspired us to publish exact test sums & keep machine verdicts, NFC diffs, and human-ear checks separate in JUGAAD's Proof & limits! https://jugaad-eight.vercel.app @SarvamAI @SarvamForDevs #SarvamYearEndHackathon

**Posted 2026-12-29 (all 5 wall-submitted to `/api/post` HTTP 200, review pending; `D5-2` carries native `teach-back.mp4` video):**
- D5-1: https://x.com/Vedant817/status/2137804994938307055 (HTTP 200)
- D5-2 (native `teach-back.mp4`, 30s): https://x.com/Vedant817/status/2137805209862832340 (HTTP 200)
- D5-3: https://x.com/Vedant817/status/2137805395645325334 (HTTP 200)
- D5-4: https://x.com/Vedant817/status/2137805574733774885 (HTTP 200)
- D5-5: https://x.com/Vedant817/status/2137805772595892638 (HTTP 200)
- Fresh 10-product `#update` submitted 2026-12-29 12:30:21 +05:30 (`POST /api/submit` HTTP 200, video = `https://github.com/Vedant817/jugaad/releases/download/v0.1.0/JUGAAD-one-rupee.mp4`, `Cowork` omitted pending organizer confirmation on Managed Agents).
