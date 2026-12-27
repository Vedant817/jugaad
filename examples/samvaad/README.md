# Samvaad Voice Agents — import-ready bundle (production base URL)

This directory holds the two artifacts needed to register JUGAAD as HTTPS API
tools for a Sarvam Voice Agent (Samvaad), generated from
`src/jugaad/agent_tools.py` (`build_agent_openapi_spec` /
`build_voice_agent_blueprint`) with base URL `https://jugaad-eight.vercel.app`:

| File | What it is |
|---|---|
| `openapi.production.json` | OpenAPI 3.1.0 spec. `servers[0].url` is `https://jugaad-eight.vercel.app`; `paths` holds strictly the three LLM-callable POST `run` tools (`jugaad_compile_and_verify`, `jugaad_clarify_conflict`, `jugaad_execute_policy`), while top-level OpenAPI 3.1 `webhooks` documents the `on_start` / `on_end` lifecycle hooks (`POST /agent/hooks/on-start`, `POST /agent/hooks/on-end`). |
| `blueprint.production.json` | Voice-agent blueprint: starting/allowed languages, recommended LLM/STT/TTS, greeting, safety system prompt, `tools` (must match the three `run` operationIds), `lifecycle_hooks`, `webhook_security` (HMAC-SHA256 `{timestamp}.{raw_body}` via `Sarvam-Timestamp` + `Sarvam-Signature`), and `openapi_url` = `https://jugaad-eight.vercel.app/agent/openapi.json`. |

> **Status — read this first:** an actual Samvaad import and a live voice call
> through Samvaad are **UNVERIFIED**. No `SARVAM_API_KEY`/Samvaad account is
> available in this environment (and none was provided), so nothing here
> claims an import or a call happened. What *is* verified is the live HTTPS
> tool contract behind the bundle — see [Verification](#verification) below.

## Import / use steps

Exact console clicks depend on the Samvaad workspace UI, which is not
described or guessed here; the artifacts above are the source to import:

1. Create a Voice Agent in Samvaad and apply `blueprint.production.json`:
   agent name, greeting, system prompt, starting language (`hi-IN`), allowed
   languages, and the recommended models (`sarvam-105b-conversations`,
   `saaras:v4`, `bulbul:v4-flash`) unless you deliberately change them.
2. Register HTTPS API tools from `openapi.production.json` (equivalently,
   point the tool import at the hosted
   `https://jugaad-eight.vercel.app/agent/openapi.json`, which the verifier
   below proves identical in contract). Confirm the registered tool list is
   exactly the three `jugaad_*` operationIds — no more, no fewer.
3. Run the verifier (below) once against the production URL before testing a
   call, and again after any redeploy.

## Intended call sequence

The voice agent orchestrates conversation only; JUGAAD decides correctness.

1. **Collect rules, then compile-and-verify.** Pass the caller's utterances to
   `jugaad_compile_and_verify`, e.g.
   `{"utterances": ["..."], "lang": "hi-Latn", "parser": "fixture"}` (`parser`
   is `"fixture"` only for the known demo fixtures; omit it or use `"sarvam"`
   for live speech when the server has a key). The response
   carries a server-side `fingerprint`, `ok`, `conflicts`, and one localized
   witness `questions[]` entry per conflict.
2. **Ask the witness question verbatim.** If conflicts exist, read
   `questions[0]` to the caller **exactly as returned** — do not alter
   numbers, names, or wording — and wait for the answer.
3. **Clarify.** Pass the caller's reply **verbatim** to
   `jugaad_clarify_conflict` with the step-1 `fingerprint`, e.g.
   `{"fingerprint": "...", "answer": "...", "lang": "hi-Latn"}`. On a 422
   (ambiguous/unreadable answer), re-ask the same question politely; do not
   guess. A successful clarify returns a *new* `fingerprint` and an `analysis`
   that must show `ok: true` with zero conflicts.
4. **Dry-run first.** Only once verified clean, call `jugaad_execute_policy`
   with the clarify fingerprint and **`dry_run: true`** to preview, e.g.
   `{"fingerprint": "...", "event": "balance_updated", "state": {...}, "dry_run": true}`.
   Read the receipt explanation to the caller and ask for confirmation.
5. **Execute only after confirmation.** Repeat step 4 with `dry_run: false`
   (include an `idempotency_key` so a retry replays instead of re-dispatching),
   and report the result from the returned receipt.

Chain fingerprints within one call flow: each step uses the fingerprint the
previous step returned. (The public Vercel demo stores programs in ephemeral
serverless `/tmp` SQLite across cold starts; a durable deployment uses
SQLite/PostgreSQL.)

## Safety invariants (also encoded in the blueprint system prompt)

- The agent **never decides conflicts itself** — only
  `jugaad_compile_and_verify` / Z3 decide, and only `jugaad_clarify_conflict`
  resolves them. Never invent a precedence.
- Witness questions and receipt explanations are read **verbatim**; numbers
  and names are never altered by the agent.
- The agent **never claims an action was sent without a `receipt_id`** from
  `jugaad_execute_policy`. No receipt, no "sent" claim.
- Always dry-run (`dry_run: true`) and get confirmation before any
  `dry_run: false` call. Conflicted programs fail closed (409) — never work
  around them by editing rules on the agent side.

## Auth note

`JUGAAD_AGENT_TOKEN` is **optional**. When unset (the current public demo),
the `/agent/tools/*` endpoints accept unauthenticated calls; when set, they
require `Authorization: Bearer <token>` (and `/agent/tools/execute` also
accepts `JUGAAD_EXECUTE_TOKEN`). If a token is configured later, Samvaad must
send that bearer header through its supported custom-header/secret mechanism
for the registered tools — this README does not invent a specific Samvaad UI
path for that, and the token must never be placed in the blueprint, system
prompt, or these files.

For lifecycle webhooks (`POST /agent/hooks/on-start`, `POST /agent/hooks/on-end`),
setting `JUGAAD_SAMVAAD_WEBHOOK_SECRET` (the `whsec_...` signing secret returned
once by Samvaad) enables fail-closed HMAC-SHA256 verification over
`{timestamp}.{raw_body}` using the `Sarvam-Timestamp` and `Sarvam-Signature`
headers (timing-safe compare + 300s replay window). A local, clearly labelled
dry-run simulator is available at `POST /agent/simulate-trace` (NOT a live
Samvaad platform call).

## Verification

```bash
PYTHONIOENCODING=utf-8 PYTHONPATH=src .venv/Scripts/python.exe scripts/verify_samvaad_bundle.py
PYTHONIOENCODING=utf-8 PYTHONPATH=src .venv/Scripts/python.exe scripts/verify_samvaad_bundle.py --live https://jugaad-eight.vercel.app
```

(The first command is offline-only: no network. The second additionally
GETs the live `/agent/openapi.json` + `/agent/blueprint` and runs the safe
compile → clarify → **dry-run-only** execute sequence; it never sends
`dry_run: false` and never sends an auth header.)

| Claim | Status |
|---|---|
| Bundle files match the builders for the production base URL | Verified offline (`tests/test_samvaad_bundle.py`, builder-vs-bundle equality) |
| Live HTTPS tool contract (OpenAPI/blueprint equality + compile/clarify/dry-run) | Verified by `--live` run above; exact output recorded in `docs/BUILD_LOG.md` |
| Actual Samvaad import of these artifacts | **UNVERIFIED** — no key/account in this environment |
| Live voice call through Samvaad (STT → tools → TTS) | **UNVERIFIED** — same reason |
| Human speech / microphone accuracy, external notification delivery | **UNVERIFIED** — not claimed anywhere |

Regenerate the bundle after changing `agent_tools.py` by calling the two
builders with `base_url="https://jugaad-eight.vercel.app"` and writing the
results to these filenames; `tests/test_samvaad_bundle.py` fails if the
committed files drift from builder output.
