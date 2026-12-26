# JUGAAD Demo Script

Choose the short safety walkthrough, the **90-second pitch** or the **4-minute technical demo**. Check CLI examples against [demo-output.txt](../examples/demo-output.txt) and [demo-output.json](../examples/demo-output.json) when the code changes.

## 30-second safety walkthrough

[Play the edited browser captures](evidence/teach-back.mp4). This silent clip uses fixture mode and typed answers. To repeat it, choose **Things to try → Teach it back**.

1. **0–5 s** Show the two Hinglish rules about balances over ₹5,000, the Sharma exception and Sunday silence.
2. **5–10 s** Show the Sunday conflict for Kumar at ₹5,001.
3. **10–15 s** Type `shayad kal` (“maybe tomorrow”) and select **Apply Answer**. The app asks again. The conflict remains.
4. **15–20 s** Type `mat, bhejo` (“do not send”). Leave the words visible so the viewer can check the comma.
5. **20–25 s** Apply the answer. Read the decision aloud and point to the quoted input.
6. **25–30 s** Choose **Undo**. The original question returns. No notification was sent.

Read [JUDGE_BRIEF.md](JUDGE_BRIEF.md) (concise pitch & 90-second walkthrough) and [EVALUATION.md](EVALUATION.md) before presenting so claims stay inside the evidence.

---

## 1. Pre-flight (do this 15 minutes before presenting)

```bash
# from the repo root, offline-safe
./.venv/Scripts/python -m unittest discover -s tests        # run for current count (123-test snapshot prior to later test files)
./.venv/Scripts/python -m jugaad.cli serve --port 8000        # optional: HTTP service + UI at http://127.0.0.1:8000/
./.venv/Scripts/python -m jugaad.cli demo                    # expect: full narrative, exit 0
./.venv/Scripts/python -m jugaad.cli demo --json > /tmp/jugaad-demo.json
./.venv/Scripts/python -m jugaad.cli diff hinglish_resolved_5000 marathi_edit_resolved_8000
```

- [ ] Terminal font shows Devanagari and Tamil correctly (no tofu boxes) and UTF-8 is enabled. `jugaad.cli` reconfigures stdout/stderr to UTF-8, but the terminal itself must render the scripts.
- [ ] Window is large enough for lines up to ~170 characters, or use the `--json`/file output and a readable view.
- [ ] No API key is needed for the offline demo. If you will show the live path, set `SARVAM_API_KEY` in the shell only (never in slides, repo, or terminal history on screen), run `scripts/live_smoke.py --verbose` once beforehand, and have the recorded offline demo ready as fallback if the network/API fails. See [EVALUATION.md §3.16](EVALUATION.md#316-frozen-live-dev--first-heldout-evidence-2026-12-25) for frozen live dev/heldout and 3/3 synthetic voice passes (prior snapshot in §3.15).
- [ ] Know the three honest limits (section 6) and say them before judges ask.

---

## 2. 90-second pitch

**[0:00–0:15] The problem**

> "A shopkeeper says: *'Jab customer ka udhaar 5000 se zyada ho jaye toh mujhe bata dena, lekin Sharma ji ko chhod ke; aur Sunday ko notification nahi chahiye.'* Today's voice agents will happily 'understand' this — and then guess. When the two rules overlap on Sunday at ₹5,001, the agent improvises. If it's wrong, there's no proof, and you can't see why."

**[0:15–0:40] What JUGAAD is**

> "JUGAAD is a spoken-language compiler and verifier for everyday rules. Sarvam's models turn speech into candidate rules. JUGAAD does three things an LLM can't: it compiles those rules into a typed, canonical IR and fingerprints their meaning; it uses the Z3 SMT solver to *prove* where rules conflict, with the exact boundary case; and it executes only verified rules deterministically, with a receipt. The model proposes; the compiler and solver decide."

**[0:40–1:05] The magic moment**

> "Here is the same policy spoken in Hinglish, Hindi, Marathi and Tamil — four different utterances, one semantic fingerprint: `77fd09e2…`. Now we verify the Hinglish pair. Z3 finds the conflict: Sunday, Kumar, balance ₹5,001. JUGAAD doesn't dump logic — it asks one question in the user's language: *'Agar Sunday ho aur Kumar ji ka udhaar ₹5,001 ho, toh kya aapko notification chahiye?'* The shopkeeper says *'Sunday ko bhi bhej do.'* JUGAAD rewrites R2 into an exception, re-verifies, and the result is hash-identical to the hand-resolved policy. At runtime, Sunday + Kumar + ₹6,000 notifies once with a receipt; replaying the same key does nothing; Sunday + Sharma is suppressed; Monday + ₹5,000 does nothing."

**[1:05–1:20] The proof and the close**

> "Then we edit the resolved policy in Marathi to raise the limit to ₹8,000. The semantic diff doesn't just say 'changed' — it produces the smallest counterexample: Monday, Kumar, ₹5,001. Old notifies, new does nothing. Every word, number and receipt comes from the IR, the solver or the runtime — no LLM in the explanation loop. Offline checks run with zero keys, and frozen live dev/heldout plus synthetic voice runs are recorded in the repo. JUGAAD is how voice agents stop guessing."

---

## 3. Four-minute technical demo

Run `python -m jugaad.cli demo` and walk the six sections. Keep the demo terminal output open in [examples/demo-output.txt](../examples/demo-output.txt) as backup.

### 0:00–0:35 — Frame the trust problem

- Show [README.md](../README.md) or the top of [SPEC.md](SPEC.md): spoken input → **untrusted proposal** → compiler trust boundary → solver truth → deterministic runtime → evidence-bound explanation.
- One line to land: *"An LLM can extract rules; it cannot prove them. JUGAAD is the proof and execution layer."*

### 0:35–1:05 — Section 1: four languages, one fingerprint

Point at:

```text
hinglish_session   hi-Latn  77fd09e2e794ae6e…
hindi_session      hi-IN    77fd09e2e794ae6e…
marathi_session    mr-IN    77fd09e2e794ae6e…
tamil_session      ta-IN    77fd09e2e794ae6e…
identical semantic fingerprint: True
```

Say: IDs, ordering, provenance, language and parser are excluded from the hash. The fingerprint covers event, priority, canonical guard, effect key and effect value. **Be honest:** these four sessions are hand-authored fixtures that exercise the full compile → verify path offline; the live Sarvam extractor is wired and stub-tested, and generalizing to unseen phrasing is the day-1 evaluation. (Do not claim "it works in any Indian language"; claim "the IR and verifier are language-invariant by construction, demonstrated on four fixture languages".)

### 1:05–1:50 — Sections 2 & 3: conflict + one question, four languages

Point at the baseline finding:

```text
Conflict on event balance_updated: R1 vs R2 both claim notify_owner at the same priority,
but R1 gives notify(owner) while R2 gives suppress_notify(owner).
Boundary witness: context.day='sunday', context.hour=0, customer.balance=5001, customer.name='Kumar'.
```

Then the four questions:

- hi-Latn: *Agar Sunday ho aur Kumar ji ka udhaar ₹5,001 ho, toh kya aapko notification chahiye?*
- hi-IN: *अगर रविवार हो और Kumar जी का उधार ₹5,001 हो, तो क्या आपको सूचना चाहिए?*
- mr-IN: *जर रविवार असेल आणि Kumar यांचे उधार ₹5,001 असेल, तर तुम्हाला सूचना हवी का?*
- ta-IN: *Sunday annaikku Kumar-oda udhaar ₹5,001 irundha, ungalukku notification venuma?*

Explain the mechanics in one breath: `extract_witness` minimises the integer fields so the question asks about **₹5,001**, not ₹6,000; the user answers *"Sunday ko bhi bhej do"* → prefer R1 → `R2.guard := R2.guard AND NOT(R1.guard)` → re-verify: `ok=True (conflicts=0, dead=0, overridden=0)` → matches hand-resolved fixture hash: `True`. Alternative answer (*"Sunday ko notification nahi chahiye"*, or any negative cue) keeps R2 and rewrites R1's guard; also verifies.

If asked "where does the question come from?": deterministic templates for the demo witness shape (`customer.balance`, `customer.name`, `context.day`) in five languages; other shapes fall back to an English witness question. It is **not** general localized NLG. Answer interpretation is a negative-first regex cue list; unreadable answers fail closed with `ClarificationError` and re-ask.

### 1:50–2:15 — Section 4: the IR rewrite is real

Show the two resolved rules:

```text
R1 on balance_updated priority 0: when (customer.balance > 5000 and customer.name != 'Sharma') -> notify(owner)
R2 on balance_updated priority 0: when (context.day == 'sunday' and not ((customer.balance > 5000 and customer.name != 'Sharma'))) -> suppress_notify(owner)
```

Say: R2 is not deleted or silently reordered. It keeps its ID, priority, action and provenance, and gains a machine-checkable exception. Re-verification confirms no conflicts and no dead rules.

### 2:15–3:00 — Section 5: deterministic runtime, dry-run, idempotency, receipts

Walk the six scenarios quickly:

| Scenario | Result | Evidence |
|---|---|---|
| Sunday, Kumar, ₹6,000, dry-run | plans `notify(owner)`, `dry_run=True`, nothing dispatched/audited | `rcpt_0a8b60a44b63a4e…` |
| Sunday, Kumar, ₹6,000, execute | delivers `notify(owner)` once | `rcpt_8e8f8a8baf8fb22…` |
| Same idempotency key again | `replayed=True`, same receipt id, no second dispatch | same `rcpt_8e8f8a8baf8fb22…` |
| Monday, Kumar, ₹5,001 | delivers `notify(owner)` (boundary inclusive of `> 5000`) | `rcpt_02752f080e55c0a…` |
| Monday, Kumar, ₹5,000 | no rule fires, empty effects/actions | `rcpt_05ef7098870bd0c…` |
| Sunday, Sharma, ₹6,000 | R2 fires, effect `notify_owner=False`, no side effect | `rcpt_29428485618dacc…` |

Result line: `delivered side effects (2)`, `audit log entries: 4 (dry-run is excluded from the audit log)`.

Say: the receipt id is `rcpt_` + SHA-256 of the canonical payload (fingerprint, event, state, fired rules, winners, effects, actions, dry_run, idempotency key); `explain_receipt` is generated from that receipt, not by an LLM. `Executor` refuses to run any program with unresolved conflicts (`AmbiguousProgramError`). Explain that the library `Executor` is in-memory, while the HTTP service persists receipts/idempotency in SQLite (receipt commits before dispatch; attempts recorded) — single-process only, no auth yet.

### 3:00–3:30 — Section 6: semantic diff after a Marathi edit

Show:

```text
hinglish_resolved_5000 vs marathi_edit_resolved_8000: equivalent=False
counterexample: Behaviour differs on balance_updated for notify_owner: old gives notify(owner), new gives no effect.
Smallest witness: context.day='monday', context.hour=0, customer.balance=₹5,001, customer.name='Kumar'.
```

Say: the diff is not textual. It encodes each version's effective outcome per `(event, effect_key)` as a Z3 expression over priorities and guards, asks whether they can disagree, extracts the smallest witness, and **independently replays both programs through the runtime** to confirm old = notify, new = no effect. That independent replay is a nice detail for technical judges.

### 3:30–4:00 — What is proven, what is next, ask

- Proven today: compiler, canonical IR/fingerprint, Z3 conflicts + witness, dead rules + MUS, overrides, semantic diff, clarification rewrite, deterministic runtime/receipts/idempotency, HTTP service with voice UI controls and durable SQLite receipts (offline suite; 123-test snapshot in [BUILD_LOG.md](BUILD_LOG.md) prior to later test additions). Frozen live dev + first heldout and 3/3 synthetic voice dry-run passes: [EVALUATION.md §3.16](EVALUATION.md#316-frozen-live-dev--first-heldout-evidence-2026-12-25) (prior §3.15).
- Not yet proven: real human-speech/microphone accuracy, native-speaker TTS review, demo video, broader clarification shapes, external notification sinks, and multi-tenant durability.
- Close: *"Voice agents shouldn't guess. JUGAAD compiles, proves, asks one precise question, and then executes — with a receipt."*

Optional 30-second add-on if time allows: `python -m jugaad.cli analyze hinglish_session` or `diff` live, or `scripts/live_smoke.py --verbose` if (and only if) it was validated beforehand and the network is reliable.

---

## 4. Judges' Q&A (short answers)

| Question | Answer |
|---|---|
| "Isn't this just a prompt wrapper over Sarvam 105B?" | The LLM only proposes candidate JSON. The compiler rejects unknown fields/operators/types and aggregates diagnostics; the solver proves conflicts, dead rules and diffs; the runtime executes only canonical IR and refuses conflicted programs. Replace the LLM with anything and the proof/execution stack is unchanged. |
| "What happens if the LLM hallucinates?" | At worst a wrong-but-schema-valid candidate enters the compiler. If it contains invalid fields/types it fails closed (`CompileError`). If it is valid, the solver and user-facing evidence expose the semantics; conflicting rules are blocked from execution until clarified. |
| "Isn't this SIRNA / AutoIoT?" | Those are the closest prior systems and we cite them. SIRNA checks NL docs against an SMT formalization of an existing implementation in the tax domain. AutoIoT uses LLM + formal verification for smart-home trigger-action rules. Neither combines spoken code-mixed Indic input, a compiler trust boundary, witness-guided one-question clarification in the user's language, language-invariant semantic fingerprints, a deterministic receipted runtime and counterexample-carrying semantic diff in one loop. See [research/gap-and-novelty.md](../research/gap-and-novelty.md). |
| "How is this different from Sarvam Voice Agents / Bolna?" | Voice agents are excellent at conversation and tool orchestration. JUGAAD is the formal verification and deterministic execution layer you call as a tool: voice agent → JUGAAD `/analyze`, `/execute`, `/explain`. We plan to integrate with Sarvam Voice Agents rather than compete with them. |
| "Is the Indian-language question real NLG?" | No, and we don't claim it is. For the demo witness shape it is deterministic templates in five languages, wired to the exact witness values; other shapes fall back to an English question. That keeps the "no-evidence, no-claim" property. General localized generation from arbitrary witnesses is future work. |
| "How accurate is extraction?" | Frozen live results in [EVALUATION.md §3.16](EVALUATION.md#316-frozen-live-dev--first-heldout-evidence-2026-12-25) ([dev](evidence/2026-12-25-dev.json), [heldout](evidence/2026-12-25-heldout.json); prior snapshot in §3.15). Dev: `14/16` exact / `15/16` behavioral equiv; first heldout (no tuning): `11/18` exact / `13/18` behavioral equiv, `4` mismatches, `1` indeterminate. Human speech accuracy is not measured yet; the threshold guard is narrow (digits + simple word-numbers; abstains otherwise). |
| "What if the user answers vaguely or ASR mishears?" | Negative cues are checked before positive ones (`"nahi chahiye"` does not flip on `"chahiye"`), and unrecognized answers raise `ClarificationError` without changing the program → re-ask. Mixed or ambiguous answers are intentionally rejected. |
| "Why Z3?" | Rules are finite Boolean combinations of bounded typed comparisons; SMT gives exact conflict satisfiability, boundary witnesses, deletion-minimal unsat cores and equivalence checks with counterexamples. A bounded exhaustive scan was rejected because real schemas include unbounded strings and large int ranges; Z3 handles symbolic thresholds directly. |
| "Does it scale?" | Current analysis is O(n²) pair checks with pre-filters and re-solves on each `Executor` call; fine for tens to low hundreds of rules, not benchmarked beyond fixtures. Production needs grouping by `(event, effect_key, priority)`, caching by fingerprint, solver timeouts. |
| "Can it do more than notifications?" | The IR has `notify`, `suppress_notify`, `add_tag`; `add_tag` conflicts are detected by the same verifier (same effect key `tag_x`, value differing) but the clarification answer interpreter only resolves boolean notify/suppress conflicts today. Multi-action, timers and state updates are out of scope for v0.1. |
| "What about two rules with different priorities?" | Higher priority explicitly wins; that's the explicit override mechanism. Overridden-rule detection warns when a rule can never win. Same-priority overlap with different values is a conflict — never a silent "last one wins". |
| "Is this novel / patentable?" | We did a literature and landscape search (cut-off 2026-12-24): every ingredient has prior art, and we found no existing system closing the complete loop. That's a search finding, not a legal novelty opinion; no patent search was done. The defensible asset is the reliability stack + evaluation set, not the prompt. |
| "What if the API goes down during the demo?" | The offline demo, local fixture UI, and unit test suite need no network. Live scripts exit cleanly with code 2 if `SARVAM_API_KEY` is missing. Use the recorded outputs in `examples/`. |
| "What's the business model?" | Start with Indian SMBs and voice-agent platforms needing trustworthy automation (collection follow-ups, booking/reminder policies, ops runbooks). Sell/verify as a tool behind voice agents and as a compliance/audit layer (proof of why an action fired). Pricing/validation are post-hackathon experiments. |

---

## 5. Objection handling: things not to say

- Don't say "we invented controlled natural languages / SMT policy verification / Indic NLU" — cite prior art and position on the closed loop.
- Don't say "works with any Indian language or any rule" — say "the IR is language-invariant; four fixture languages are demonstrated; live extraction generalization is being measured."
- Don't say "production-ready, durable, exactly-once" — say "deterministic prototype with single-process SQLite receipt/idempotency persistence and a local recording dispatcher; real sinks and multi-process durability are next."
- Don't claim human voice accuracy, demo video evidence, or external notification delivery — cite only frozen text/synthetic evidence in [EVALUATION.md §3.16](EVALUATION.md#316-frozen-live-dev--first-heldout-evidence-2026-12-25) (prior §3.15).
- Don't present fixtures as real user data or real speech recognition.

---

## 6. Known limits to state proactively

1. **Live voice evidence is synthetic only.** See [EVALUATION.md §3.16](EVALUATION.md#316-frozen-live-dev--first-heldout-evidence-2026-12-25) (prior §3.15); human speech accuracy, demo video, and external notification delivery remain unproven, and the parser threshold guard is narrow (digits + simple word-numbers; abstains otherwise).
2. **Offline parser is a fixture lookup oracle**, not general NL understanding. Four-language equivalence uses hand-authored fixture sessions.
3. **Clarification coverage is narrow:** one witness shape in five question templates, regex answer cues, boolean notify/suppress conflicts only.
4. **Durability is single-process:** the service's SQLite store survives restarts, but there is no auth, multi-process safety, retry worker or real sinks yet.
5. **Novelty is a landscape finding, not a legal guarantee.**
