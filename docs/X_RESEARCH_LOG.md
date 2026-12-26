# X Research Log — Sarvam Year-End Hackathon competitor watch

Append-only log maintained by the scheduled X-research agent (every ~2h) and
ad-hoc research. Dedupe by post URL. Newest entries at the bottom of each run
section. Patterns here feed `docs/PROMPT_QUEUE.md`.

## Seed — 2026-12-25 22:5x IST (manual research session)

Corpus: Sarvam wall API (120 posts, 82 handles; sites X 100 / LinkedIn 17 /
Threads 2 / Medium 1) + X search `#SarvamYearEndHackathon` (Top) + live demo
inspection via Browse. Product mentions on wall: 105B ×18, Bulbul ×16,
Saaras ×11, Prism ×7, Document AI ×5, Mayura ×4, Voice Agents ×3.

- **Suno** (@shareefsheik34, 5 posts) — https://suno-voice.vercel.app/ — one
  widget, Speak/Text toggle, Roman-script input ("type Telugu in Roman
  letters, no Telugu keyboard needed"), consent guardrail as a marketed
  feature, live+repo links in every post.
- **Docket** (@QubitSuperposed) — https://www.mydocket.store/demo — single
  "Start the demo" CTA, reassurance line ("No login… Nothing is sent to
  WhatsApp… closes after 24 hours"), "Things to try" scripted checklist.
  (→ implemented as JUGAAD P1 guided demo + P2 checklist.)
- **APNA** (@rupakbera21) — "calm, Apple-inspired" UI refinement post:
  frosted nav, refined type/spacing, micro-interactions, named screens.
  (→ PROMPT_QUEUE P7.)
- **KARYA** (@aadivsaaho) — credibility numbers in post ("31 tests,
  mobile/desktop and live verification passed"). (→ P4 credibility strip.)
- **Saath** (@Blackmamba0517) — https://saath.llm-atlas.workers.dev/ — voice
  translation with one-line outcome pitch.
- **Trunk Call** (@khushii0801, X Top) — phone-call web agent, GIF-led post.
- **TagCheck / voice benchmarks** (@DeeExchang17812, @Gourav_R_Shetty,
  @ayushneekhar) — adversarial TTS testing as content (67 cases, 148 clips).
- **KoshAI** (@web3_5oham8anrg) — "Nothing is saved until you say yes"
  approval framing. **Sankalp Saathi** — honest Live/Demo status + EN/Hindi UI.

Takeaway: most Day-1 posts are announcements; the polished single-CTA live
demos read as complete products and correlate with top quality scores.

## Run — 2026-12-26 12:01 IST (scheduled X-research agent)

Sources: Browse (Brave, @Vedant817 session) X search
`#SarvamYearEndHackathon` Latest tab, 3 scroll screens = 15 unique posts,
plus wall API `https://www.sarvam.ai/year-end-hackathon/api/wall` = 120 posts,
newest 2026-12-25 10:09 IST — identical count/newest to the seed corpus, i.e.
no post-seed wall submissions. Wall entries below are substantive projects in
that corpus the seed section never logged (dedupe by post URL); X entries are
Day-2 posts since the seed. Skipped: builder-ID/ticket/`I'm building`
announcements, no-text LinkedIn/Threads/Medium wall posts, seed-logged
projects (Suno, Docket, APNA, KARYA, Saath, voice-benchmark series, KoshAI,
Sankalp Saathi — incl. @ayushneekhar's Day-2 benchmark updates),
@mr_sinhaaaa unnamed teaser, @VivekGoudAdula unnamed half-squat clip,
@JanaUtsav `orbit` coming-soon post, @mj06_nft Sarvam-docs review post.

### New on X Latest (2026-12-26)

- **Taxshila** (@jhahimanshu653) — https://x.com/jhahimanshu653/status/2136710851721863453
  — students ask tax in plain English; live at taxshila-lab.vercel.app.
  Products: Sarvam 105B. Pattern: interactive invite in post ("double the bill
  and watch ₹270 become ₹540"); live-domain card attached.
- **Akhada Live** (@ArnabhSinha) — https://x.com/ArnabhSinha/status/2136710093593042954
  — talk-to coach plus live 1v1 battles, tournament running; live at
  akhada-live.onrender.com. Products: unstated in post. Pattern: playable-now
  multiplayer hook instead of an announcement.
- **CodeOtter** (@dharmeshgurnani) — https://x.com/dharmeshgurnani/status/2136709744983425528
  — code reviews in 10 Indian languages, v0.17.0. Products: Sarvam Translate,
  Document AI (PDF coding standards → AGENTS.md), one Sarvam key for the whole
  review; open-source/self-hosted on GitHub. Pattern: existing product keeps
  versioning through the hackathon; one-key setup.
- **Kissa** (@ShivamSinghMer) — https://x.com/ShivamSinghMer/status/2136708148409090551
  — practice room where two tabs compare a preview, approve/discard, then undo;
  failed-save + retry tested. Products: unstated in post; GitHub linked.
  Pattern: approval + undo as the headline feature; a named failure test.
- **Interview coach** (unnamed, @limb404) — https://x.com/limb404/status/2136707467396669472
  — bug-fix post: the coach praised an answer nobody gave (call had ended on a
  question); now it only sees questions that were answered. Products: unstated.
  Pattern: public failure → fix narrative as credibility.
- **Gupshup FM** (@a_akshay_p) — https://x.com/a_akshay_p/status/2136706629869633675
  — three family voice notes in, one funny radio show out; real quotes in each
  person's own words, host reacts. Products: Sarvam latest TTS. Pattern:
  finished media artefact (episode-1 YouTube demo) instead of screenshots.
- **BolDo** (@jindal10_jindal) — https://x.com/jindal10_jindal/status/2136706329511412111
  — first Sarvam call live at bol-do-one.vercel.app: 5-second clip → clean
  punctuated text, 1-minute Hindi note, drops the "umm", spells the project
  name right. Products: Sarvam voice (Dictate-style STT). Pattern: concrete
  before/after claims in the post itself.
- **Nisrit** (@sakracodes) — https://x.com/sakracodes/status/2136705518416900348
  — Read More Books: 5-step Vedic active-recall loop; backend wires 105B,
  Bulbul v4, Saaras v4, Mayura, Vision 2.1, Dictate, Prism; "production-ready
  from day one" framing, GitHub linked. Pattern: stack-breadth + prod-ready
  claim in one post.

### Wall backlog (newest wall posts, not in seed section)

- **AATHMIYA** (@ChandanaMu84801) — https://x.com/ChandanaMu84801/status/2136320831500505160
  — multilingual family history / evidence-grounded memory; conflicting
  memories → auditable timelines, not hallucinations. Products: Saaras v4
  (Telugu STT), 105B (claims & questions), Mayura (Te↔En), Bulbul v4 Flash
  (Telugu TTS). Pattern: post maps each Sarvam product to one module.
- **Ink n Lens** (@krhrishabh14) — https://x.com/krhrishabh14/status/2136317041204486285
  — books & essays → narrated visuals (Read More Books). Products: Document
  AI, 105B, Bulbul TTS (FastAPI + React). Pattern: demo/media link in post.
- **Speaking-clarity drill** (unnamed, @haapu404) — https://x.com/haapu404/status/2136315345669693860
  — interviewees ramble 15 seconds before reaching their point; drill for
  speaking clarity. Products: Saaras, Voice Cloning, Bulbul v4. Pattern: one
  specific failure moment as the hook.
- **Thamo** (@SamD3tta) — https://x.com/SamD3tta/status/2136310668836175991
  — family scam shield for parents: practise a fake "digital arrest" call
  (fake police ID, one-hour deadline). Products: unstated in post. Pattern:
  rehearsal/simulation for elders; fear-scenario framing.
- **Sarvam Tutor** (@DjBh71983363) — https://x.com/DjBh71983363/status/2136307957159928169
  — paste a link and ask doubts in Bengali, face a viva out loud, sit a timed
  mock paper with negative marking, watch a lesson made from your page; 11
  languages. Products: Sarvam models (unspecified). Pattern: numbered
  capability checklist in the post.
- **Ask My Wallet** (@rajeshkmoorthy) — https://x.com/rajeshkmoorthy/status/2136303671210357107
  — the family budget you can talk to: one messy utterance ("Auto 120, kaaikari
  300, romba tired") → two expense cards in the right baskets. Products:
  Saaras + 105B (Tamil/Hindi/English). Pattern: the quoted messy input *is*
  the demo.
- **Asset Saathi** (@kamaljaiswal) — https://x.com/kamaljaiswal/status/2136275964560830964
  — repairs get forgotten; send one message, say yes, and the vendor is told
  (Stop Procrastinating). Products: unstated. Pattern: one message → confirm
  → done approval loop (cf. KoshAI).
- **Days Retold** (@Amuyo046) — https://x.com/Amuyo046/status/2136244783337390225
  — everyday memories retold as continuing fantasy or dry comedy, original
  words preserved. Products: unstated. Pattern: first-look prototype link.
- **Indus Voice Tutor** (@sarfarazit08) — https://x.com/sarfarazit08/status/2136229562329792998
  — multilingual AI voice & text tutor across 11 Indian languages, BYOK, inline
  voice & translation; live + GitHub linked. Pattern: BYOK removes key setup
  friction at onboarding.
- **Read and Recall** (@azizsaya) — https://x.com/azizsaya/status/2136217638800073202
  — photos of book pages → text with Sarvam Vision; next: explaining it back.
  Pattern: honest shipped-one-step status ("now… next:").
- **Samjhao** (@Kshitij15004931) — https://x.com/Kshitij15004931/status/2136179980967272764
  — stays on call while you study, then asks you to explain the topic back
  (Hinglish/Hindi/English). Products: unstated. Pattern: teach-back loop.
- **Skill Compiler** (@AbhimanyuRB2) — https://x.com/AbhimanyuRB2/status/2136179166471180350
  — spoken expertise → multilingual, testable instructions; identifies what's
  missing. Products: unstated. Pattern: teach-back applied to experts.
- **Kural** (@NishantESudby) — https://x.com/NishantESudby/status/2136178147095941326
  — speak English, your Paati hears Tamil; she replies, you hear English;
  GitHub repo linked. Pattern: honest mistranslation test note in post
  ("Only my knee is paining a bit" → "have a lovely Sunday with your aunt").
- **NextSet** (@sranswal) — https://x.com/sranswal/status/2136177065326198914
  — AI workout companion that speaks your language and keeps you consistent
  after day-3 motivation fades. Products: unstated. Pattern: names the
  day-3 drop-off as the problem.
- **Samjhe?** (@Ginzer23) — https://x.com/Ginzer23/status/2136172075295674838
  — patients say their medicine instructions back in Hindi; the app re-explains
  only what they missed. Pattern: teach-back with gap-only re-explanation.
- **Sarvam PanelCoach** (@venkatesh0326) — https://x.com/venkatesh0326/status/2136170572711448600
  — live multi-panel AI voice interview & skill-gap tutor with real-time
  panelist hot-swaps. Products: Saaras v4, 105B, Bulbul v4 Flash, Document AI.
  Pattern: full stack named in one line.
- **SMRITI** (@paramssandhu) — https://x.com/paramssandhu/status/2136170511789105161
  — stories become worlds made of Indian letters: say what you remember, in
  your own language, and the world comes back; concept art in post. Products:
  unstated. Pattern: poetic one-line hook, art-led post.
- **Construction voice line** (unnamed, @RahulMahad11980) — https://x.com/RahulMahad11980/status/2136153734891909352
  — keypad-phone workers call and speak to mark attendance, ask about dues, or
  report a problem; everything is recorded. Pattern: onboarding for the
  lowest-end device (keypad + voice, no app).

Takeaways for JUGAAD:

1. **Live link + finished media in the post wins the scroll.** Day-2 posts put
   the live domain (Taxshila, Akhada Live, BolDo) or a finished artefact
   (Gupshup FM episode 1) in the tweet itself. JUGAAD's launch post should
   carry the live URL and a ≤30s demo video, with the repo second.
2. **Verifiable claims and honest bug notes beat adjectives.** "Dropped the
   umm, spelled my project name right" (BolDo), "227 tests / one-click
   markdown bug reports" (@ayushneekhar's seed-logged benchmark, Day-2
   update), Kural's published mistranslation, @limb404's hallucinated-praise
   fix. JUGAAD's credibility strip should include one concrete before/after
   and one named limitation + fix.
3. **Approval/undo and teach-back are the recurring interaction patterns.**
   Kissa (preview → approve/discard → undo, failed-save retry), Asset
   Saathi/KoshAI ("say yes"), Samjhe?/Samjhao/Skill Compiler (explain back,
   re-explain only the gap). JUGAAD onboarding should script one messy-input
   example that lands in an undoable confirmation, and its demo checklist
   should end with an explain-back step.

## Run — 2026-12-26 12:03 IST (scheduled X-research agent)

Sources: Browse (Brave, @Vedant817 session) X search
`#SarvamYearEndHackathon` Latest tab, 3 scroll screens = 21 unique posts,
plus wall API = 120 posts, newest 2026-12-25 10:09 IST — unchanged since the
12:01 IST run.

- No new relevant posts since the 12:01 IST run. The only URLs beyond it were
  a kudos reply with no project (@RahulKumaresan), the previously-skipped
  unnamed teaser (@mr_sinhaaaa), half-squat clip (@VivekGoudAdula) and
  Sarvam-docs review (@mj06_nft), and updates to already-logged projects
  (Skill Compiler now live at skill-compiler.vercel.app with a release-gate
  for missing cues; @ayushneekhar voice-lab benchmark updates; BolDo Day-1
  post). No ads, giveaways, or @Vedant817 posts logged.
