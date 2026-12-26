# JUGAAD | Track 05 judging and build plan

Research snapshot, 26 December 2026. This is a proposal. Only the observations and existing evidence below describe current behavior.

## The decision

Make one everyday job complete. A shopkeeper has put off checking the credit ledger. They want to know whom to follow up with today, without disturbing a protected customer or sending anything twice. Let a judge change a rule and see exactly whose outcome changes before approving the owner's follow-up list.

The [official competition page](https://www.sarvam.ai/year-end-hackathon) awards one winner per track. The [FAQ](https://www.sarvam.ai/year-end-hackathon/faq) gives the leaderboard 10% of the final result and judging 90%. I found no public-vote multiplier. The five project-score questions below are a useful review checklist. The organizers do not publish a formula that makes those five answers the whole final judging rubric.

## Board arithmetic

The [board](https://www.sarvam.ai/year-end-hackathon/api/board) snapshot at 13:58:08 IST placed Vedant Mahajan 35th among 1,190 ranked entries. Three entries scored 230. The first three each had 249. Eight of the top ten had 70 product points and the other two had 65. Their project scores ranged from 41 to 44. Every top-ten entry was still Building.

| Component | JUGAAD | Third | Opportunity |
|---|---:|---:|---|
| Progress | 30 | 30 | Final submission with setup and working link or video moves Building to Shipped, worth 20 more |
| Product use | 60 | 70 | Voice Agents and Cowork are absent from our credited list. Each additional approved product is worth 5 |
| Project review | 35 | 44 | No public breakdown. Improve evidence on all five criteria |
| Posts | 40 | 40 | Five approved per day at four points each, reset at midnight IST |
| Commit days | 10 | 10 | Five per credited day and a 15-point bonus for all five days |
| Feedback | 10 | 10 | Already credited once |
| Languages, URL, video, README | 45 | 45 | Already at the published cap |

Common subtotal 135. Two more products and 44/50 yield 249, a tie subject to the earliest first update or post. Two more products and 45/50 yield 250. One more product needs 50/50 for 250. With no new products even 50/50 reaches only 245 if common components remain equal. Shipped alone reaches 250 against a static board, but rivals can ship too. Do not count unreviewed posts or projected approvals as points.

## What a judge can verify now

- The [public health check](https://jugaad-eight.vercel.app/health) returned fixture parsing, Sarvam disabled and execution authentication disabled. The [entrypoint](../api/index.py) defaults to temporary SQLite. Treat public receipts as demo data. Do not put real customer information into this deployment.
- The [homepage](https://jugaad-eight.vercel.app) contains 41 button elements across all states, including hidden controls. The headline leads with Z3. The guided demo answers its own question. For a panel, use the manual flow so the judge actually decides.
- [Evaluation §3.16](EVALUATION.md) records 18/18 in-scope heldout compilations but only 13/18 behavioral matches. A valid program can describe the wrong policy. The solver checks the encoded rules within the schema. Human review of the extracted meaning remains essential.
- [Safety clip](evidence/teach-back.mp4) shows typed answers, a refusal and undo. [Samvaad bundle](../examples/samvaad/) proves there is a tool contract. Neither establishes a completed platform call. A local dispatcher receipt is not a WhatsApp delivery confirmation.

## Competitive evidence and the design response

These examples are product comparisons, not assignments of projects to leaderboard names. Public posts are creator claims collected in the [research log](X_RESEARCH_LOG.md). Only Docket's public landing copy was inspected directly in this review.

| Reference | What a judge understands fast | JUGAAD response |
|---|---|---|
| [Docket](https://www.mydocket.store/demo) | You are a customer placing a print order. No login and the simulation boundary is explicit | Start with a shop, a ledger and one decision. Put advanced controls behind an inspector |
| [Baaki](https://x.com/Anubhaw19444982/status/2136727854176162038) | A ledger that looks settled still has 12 repairs worth ₹180 awaiting approval | Show the one missed or incorrect reminder in a list the judge can inspect |
| [Bareeki](https://x.com/iShree45/status/2136741138442989575) | The creator reports that a second model hurt accuracy and was given a narrower job | Demonstrate the Prism disagreement regression with a labelled mock. Show a real trace separately if obtained |
| [VERIDONE](https://x.com/AdenijiEt90931/status/2136724523231973498) | A refused action makes a safety claim observable | Show an unclear answer leaving the conflict open, then let the judge recover |
| [RepBolo](https://x.com/anurag_s00/status/2136737179128983584) | A real input artifact anchors the demo | Begin with a synthetic ledger and a spoken exception. Add photo import only after row and amount confirmation work |
| [AWS policy checks](https://docs.aws.amazon.com/IAM/latest/UserGuide/access-analyzer-checks-validating-policies.html) | Automated reasoning about changes has established precedents | Claim the combination of Indian-language clarification, a concrete counterexample and a shopkeeper's reversible decision. Avoid a world-first claim |

## Build order and acceptance gates

1. **Usefulness — an owner inbox.** Start with a deterministic sample ledger. Compute every row through the existing runtime in dry-run mode. Separate notify, suppress and no matching rule. Show why each row landed there. Require confirmation before saving an owner task. Test replay with a stable key and reject changed payloads under the same key. A second run must create zero duplicate tasks. Keep the action local until authenticated per-shop storage exists.
2. **Does it work — let the judge change the outcome.** Show a plain-language read-back of threshold, strictness, excluded name, day and recipient alongside the source. Require explicit confirmation. Bind approval to the program fingerprint and ledger revision. Editing either invalidates approval. On ambiguous input, timeout or disagreement, show the unresolved question and create zero tasks. Undo restores the draft, never claims to retract delivered messages.
3. **Originality — show two kinds of evidence.** On an edit from ₹5,000 to ₹8,000 show the smallest distinguishing example generated by the solver and separately the actual rows that change in the sample ledger. Label generated examples. A ledger may contain no changed rows even when the two policies differ. Include that case in tests.
4. **Sarvam depth — trace a real conversation.** Use Saaras for speech, 105B for proposed rules and Bulbul for the generated question. Import the existing tools in Voice Agents, run one successful and one refused conversation and capture a redacted [tool trace](https://docs.sarvam.ai/voice-agents/monitor/agent-analytics/tools). Record stage latency and exactly what the person confirmed. Run the fresh heldout and 20 synthetic round trips once with the key, retain failures, and distinguish synthetic from human results. Never expose a provider key on the public fixture app.
5. **Polish — two levels of detail.** Lead with “Who needs a follow-up today?” Show one primary action per state, the decision and its consequence. Put formulas, provider timings, fingerprints and receipts behind “How do you know?” Check at 390px and laptop widths, keyboard-only and with sound off. A first-time judge should reach a meaningful decision in 30 seconds without coaching. Measure this with the [study protocol](USER_STUDY_PROTOCOL.md).
6. **Only after the core flow — scheduled review.** Ask organizers whether the leaderboard's Cowork maps to [Managed Agents](https://docs.sarvam.ai/managed-agents/features/tools-overview). The [schedules guide](https://docs.sarvam.ai/managed-agents/features/schedules) supports timed runs. If confirmed and available, prepare a morning review draft from synthetic data, with no sending permission. Demonstrate pause, rerun, deduplication and a stale approval refusal. Claim the product only after real execution and public code evidence.

### Acceptance data for the proposed inbox

These results use the existing prepared pair, `hinglish_resolved_5000` and `marathi_edit_resolved_8000`. Each row represents a separate balance update at 10:00. The lower threshold allows a qualifying Sunday reminder. Below the higher threshold, Sunday suppression applies.

| Customer and day | Balance | Above ₹5,000 | Above ₹8,000 |
|---|---:|---|---|
| Kumar, Monday | ₹5,000 | No match | No match |
| Kumar, Monday | ₹5,001 | Notify | No match |
| Sharma, Monday | ₹9,000 | No match | No match |
| Kumar, Sunday | ₹6,000 | Notify | Suppress |
| Meera, Monday | ₹8,000 | Notify | No match |
| Ravi, Monday | ₹8,001 | Notify | Notify |

Local dry runs returned four notify decisions before the edit and one after it. Three rows changed. Two became no-match and one became an explicit suppression. The amount owed did not change. No inbox tasks were created. If the judge chooses a different Sunday decision, recompute the table rather than narrating a fixed result.

## A 90-second panel run using today's features

- **0–12 seconds.** “I keep putting off checking customer credit. Tell me when someone owes more than ₹5,000. Except Sharma. And keep Sundays quiet.” Show the Hinglish sample. Tell the panel whether input is a fixture or live speech.
- **12–28.** “Kumar owes ₹5,001 on Sunday. Should my phone buzz?” Show the generated witness. Ask a judge to choose. Let them see the two rules that disagree.
- **28–43.** First try “shayad kal”. Show the refusal. Apply the judge's clear choice and read it back. If they ask to change it, use Undo.
- **43–60.** Dry-run their Sunday choice. Try Monday ₹5,000 and ₹5,001. Ask the panel to predict the difference. Explain the recipient is the owner.
- **60–76.** Open the separate Marathi comparison preset. State that this is a prepared policy pair. Show the boundary where the old and new outcomes differ. Avoid implying it edited the judge's custom choice.
- **76–90.** Show the local receipt and replay evidence. “You can see the first case where your words disagree, decide what should happen, and check the change before anything leaves the shop.” Keep the AiPrise KYB example for questions about generality.

If the network fails, use the local fixture flow and the safety clip. If asked about accuracy, lead with 13/18 and explain the difference between extraction and verification. No claims of recovered revenue, a production customer, human study results or a guaranteed ranking.

## Submission checklist

Keep the public project page focused on the owner workflow, one direct demo link, setup, honest limitations and a short evidence table. Use distinct progress posts for the judge challenge, regression, boundary comparison, provider trace and a measured operator session only when each exists. Follow the [official update and social instructions](https://www.sarvam.ai/year-end-hackathon#update). Check Discord for final submission instructions. A leaderboard update is not proof of final submission. Recheck the credited row after review, including the actual stage and project score.
