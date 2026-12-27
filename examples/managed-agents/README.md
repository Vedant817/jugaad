# Sarvam Managed Agents — scheduled morning-review prep bundle

This directory holds a ready-to-submit schedule payload template for a
weekday 09:00 (Asia/Kolkata) morning ledger review, in the Managed Agents
schedules API shape ([schedules guide](https://docs.sarvam.ai/managed-agents/features/schedules),
[tools overview](https://docs.sarvam.ai/managed-agents/features/tools-overview)):

| File | What it is |
|---|---|
| `agent.morning-review.json` | `POST /v2/agents` draft-only agent template (`camelCase` root, `snake_case` `settings`; `sandbox`/`code_mode` disabled, `clarify` & `schedules` enabled). |
| `schedule.morning-review.json` | `POST /v2/crons` payload template. `<AGENT_ID>` / `<CHANNEL_ID>` are placeholders to replace with real IDs before submitting. |

REST client & provisioner: `src/jugaad/managed_agents.py` (covers `/v2/agents`,
`/v2/crons`, and `/v1/crons/{id}/{pause,resume,trigger}` with `X-Panja-Origin: managed_agents`)
and `scripts/deploy_managed_agent.py` (defaults to `--dry-run`; exits 2 with zero
network calls if `SARVAM_API_KEY` is unset). Tests: `tests/test_managed_agents_client.py`.

> **Status — PREP ONLY:** this bundle has **not been executed**. No schedule
> was created, no run happened, and **no Managed Agents / Cowork product
> credit is claimed**. Whether Managed Agents maps to the hackathon form's
> "Cowork" product is **UNCONFIRMED in public docs as of 2026-12-26** — ask
> the organizers before claiming anything (see
> [`docs/TRACK_05_STRATEGY.md`](../../docs/TRACK_05_STRATEGY.md) build order 6).
> Execution needs a Sarvam account and API key, which this environment does
> not have. What *is* verified is the payload template itself — see
> [Verification](#verification) below.

## What the schedule does, step by step

Each weekday run (cron `0 9 * * 1-5`, timezone `Asia/Kolkata`) is instructed
by `promptTemplate` to:

1. Call JUGAAD **compile-and-verify**, then **dry-run execute only**
   (`dry_run: true`). Never a non-dry execute; never send any customer
   message.
2. Read the six synthetic sample-ledger acceptance rows (Kumar / Sharma /
   Meera / Ravi across the ₹5,000 and ₹8,000 thresholds — see "Acceptance
   data" in `TRACK_05_STRATEGY.md`).
3. Produce a **draft** follow-up list grouped **Notify / Suppress /
   No-match**, with a one-line reason per row (balance, day, threshold).
4. Stop at the draft and end with exactly: *"Draft only — owner approval
   required before any send"*. Scheduled runs are unattended and cannot
   ask for approval mid-run, so the run must never proceed past the draft.

## Prerequisites (before anyone submits this)

- A Sarvam account and API key, supplied via a secure environment variable
  only (`SARVAM_API_KEY`) — never committed to the repo, never pasted into
  the payload, this README, or chat.
- A Managed Agent ID to put in `agentId` and a web channel ID for
  `channelId` (the committed `<AGENT_ID>` / `<CHANNEL_ID>` placeholders).
- JUGAAD attached to the agent as **Custom API / function tools**. Per the
  Managed Agents docs, Custom APIs are your own HTTP host endpoints with
  login details; the agent calls them from its sandbox, and the model never
  sees the keys. This README invents no console click-path beyond that
  docs description. Attach only the compile-and-verify and dry-run execute
  tools — no send-capable tool (see [Safety invariants](#safety-invariants)).

## Create the schedule (exact curl, placeholders marked)

First replace `<AGENT_ID>` and `<CHANNEL_ID>` in
`schedule.morning-review.json` with the real IDs, then submit:

```bash
curl -X POST "https://chat.sarvamclaw.sarvam.ai/v2/crons" \
  -H "Authorization: Bearer $SARVAM_API_KEY" \
  -H "X-Panja-Origin: managed_agents" \
  -H "Content-Type: application/json" \
  -d @examples/managed-agents/schedule.morning-review.json
```

(`$SARVAM_API_KEY` comes from your secure shell environment. The JSON file
is the payload: name `JUGAAD morning ledger review`, `scheduleSpec`
`0 9 * * 1-5`, `timezone` `Asia/Kolkata`, `overlapPolicy` `skip`,
`maxRuntimeSec` 300, `deliveryTarget` web/default.)

## Safety invariants

- **Draft-only:** every run ends at a draft list. No customer message is
  ever sent by a scheduled run.
- **Dry-run only:** the prompt requires compile-and-verify plus
  `dry_run: true` execute, and says *never* non-dry execute.
- **No send tools enabled:** unattended scheduled runs cannot wait for
  human approval of tool calls, so no non-dry/send tool may be attached to
  the agent used by this schedule.
- **`overlapPolicy: skip`:** an overlapping run is skipped rather than
  queued or run concurrently, so a slow morning cannot stack duplicate
  drafts.
- **Bounded runtime:** `maxRuntimeSec: 300` (API range 10–3600) caps each
  run.

## Verification

```bash
PYTHONIOENCODING=utf-8 PYTHONPATH=src .venv/Scripts/python.exe scripts/verify_managed_agents_prep.py
```

Offline only (no network): the validator loads the JSON and asserts the
required fields, 5-field cron sanity, `Asia/Kolkata` timezone,
`overlapPolicy: skip`, 10 ≤ `maxRuntimeSec` ≤ 3600, the documented
placeholders, and the prompt invariants (dry-run, never-send, owner
approval). A prep-valid run exits 0 and prints an `EXECUTION: UNVERIFIED`
line — prep validation only, no schedule created or run.

| Claim | Status |
|---|---|
| Payload template is internally consistent and safe-shaped | Verified offline (`scripts/verify_managed_agents_prep.py`, `tests/test_managed_agents_prep.py`) |
| Schedule created via `POST /v2/crons` | **UNVERIFIED** — prep only; no key/account, nothing submitted |
| Scheduled morning run executed | **UNVERIFIED** — same reason |
| Managed Agents == the form's "Cowork" product / credit | **UNCONFIRMED** in public docs as of 2026-12-26 — no credit claimed anywhere |
