# Paste this as your /goal prompt in T3 Code (jugaad session)

```
/goal Work in C:\Users\vedan\Documents\Resources\Code\jugaad (git main, clean tree — verify with
git status first; if dirty, stop and report). Read first, in order:
docs/JUGAAD_FULL_AUDIT.md (in this repo),
then docs/EVALUATION.md §7–8, docs/BUILD_LOG.md, docs/ARCHITECTURE.md. Use the repo .venv python
(.venv\Scripts\python) — system python cannot import jugaad.

OBJECTIVE: Take JUGAAD from hackathon v0.1 to hire-grade, targeting the AiPrise Software Engineer I
(Bangalore) bar: Python backend, REST APIs, PostgreSQL, Docker/CI, well-tested, fail-closed systems.
Implement the audit's P0 then P1 items IN ORDER, one verified commit per item:

P0-1 Fix red suite + Z3 crash: audit full run was FAILED (failures=7, errors=68) plus Z3_del_context
access violation at teardown, despite BUILD_LOG recording 190 OK. Bisect per test file with timing;
separate env/import errors vs real failures vs Z3 Context lifetime (scope contexts per-analyze, never
share across tests); add timeouts; split fast vs slow (browser/voice) suites. Gate: fast suite green
in <120s, clean interpreter exit, timed output shown.
P0-2 Crash-during-dispatch durability test: kill service between receipt insert and dispatch, restart,
prove replay never double-notifies and every attempt is audit-logged; enforce/document single-writer safety.
P0-3 Z3 timeout guard: configurable solver timeout in analyze(); timeout must fail closed (never silent
PASS) with regression test.

P1-4 AiPrise bridge: examples/aiprise_policy/ encoding a KYB policy (UBO threshold, prohibited
industries) as JUGAAD rules with two conflicting rules → witness question → rewrite → receipt, plus
fixture tests and a README section "Applied: verifying compliance policy before execution".
P1-5 GitHub Actions CI running the fast suite on push/PR; README badge.
P1-6 Postgres store backend selected by JUGAAD_DATABASE_URL (SQLite stays default) + docker-compose.yml.
P1-7 Bearer-token auth on /execute + dispatch endpoints; structured JSON request logging.
P1-8 Live refresh ONLY if SARVAM_API_KEY is set: live_smoke, fresh-heldout eval, 10–20 clip voice
round-trip with latency numbers into EVALUATION §3.17. If no key, write UNVERIFIED (no key) and continue.

VERIFIED LOOP (every item, no exceptions): (1) write/run the focused test first and show it fail or pass
as appropriate; (2) run the smallest focused test; (3) run the full fast suite timed; (4) check
`python -m jugaad.cli demo` output stays byte-identical to examples/demo-output.txt unless the item
intentionally changes it (then regenerate + say so); (5) update docs/BUILD_LOG.md and docs/EVALUATION.md
in the same commit; (6) git commit locally with a message naming the item. NEVER claim done/fixed/works
without naming the exact command run, its exit result, and one line of output. Never retry an unchanged
failing command — state the changed hypothesis. After two failed attempts at one approach, stop that
item, record the blocker in BUILD_LOG, and move to the next P-item. Do NOT push, deploy, create remotes,
or edit the frozen heldout set (docs/evidence/2026-12-25-{dev,heldout}.json) without my explicit approval.
Smallest change that fully satisfies each item; no unrelated refactors; no new docs beyond BUILD_LOG/
EVALUATION/README updates named above.

DONE MEANS: all P0+P1 items committed locally, fast suite green <120s (output pasted), demo byte-check
shown, CI workflow present, Postgres compose boots, AiPrise bridge demo runs end-to-end — plus a final
report listing per item: command run, exit result, output line, commit SHA, and anything still
UNVERIFIED with the exact missing requirement named.

Also, If needed use your own subagents or ember 1.1 free via opencode and subQ Savant 1.4 free via opencode or gemini hydrogen or helium via antigravity all in t3 code.
```
