# JUGAAD extraction eval set

A small, hand-labelled set of spoken-style shopkeeper utterances for measuring
candidate-rule extraction. It is the accuracy yardstick for the Sarvam path:
golden rules are written by hand against `fixtures/schema.json`, and a parser
scores only by producing candidates whose compiled semantic fingerprint equals
the golden fingerprint.

## Format

`utterances.jsonl` — exactly 40 lines, one JSON object per line:

```json
{"id": "ev-01", "lang": "hi-Latn", "split": "dev", "in_scope": true,
 "utterance": "...", "notes": "...",
 "expected": {"rules": [/* candidate rules WITHOUT source, ids R1, R2, ... */]}}
```

Out-of-scope lines (`in_scope: false`) carry `"expected": null` and an
`out_of_scope_reason` instead (temporal/recurrence, unknown field, ambiguous
threshold with no number, message content JUGAAD cannot express, aggregation
over multiple customers). They are counted in `n_total` but never scored.

Distribution: `hi-Latn` 10, `hi-IN` 8, `mr-IN` 8, `ta-IN` 7, `en-IN` 7;
20 `dev` + 20 `heldout`; 34 in-scope + 6 out-of-scope. Four entries tagged
`group:baseline` in `notes` (hi-Latn/hi-IN/mr-IN/ta-IN) express the same
policy — `balance > 5000 AND name != "Sharma" → notify(owner)`, plus a Sunday
suppress — and must share one semantic fingerprint.

## Running

From the repo root, with the package installed (`python -m pip install -e .`):

```bash
# Oracle self-check (no network, no key): candidates ARE the golden rules.
.venv/Scripts/python scripts/eval_extraction.py                 # --mode golden (default)
.venv/Scripts/python scripts/eval_extraction.py --mode golden --split heldout

# Replay saved candidates (e.g. captured from a live run).
.venv/Scripts/python scripts/eval_extraction.py --mode recordings --recordings-dir <dir>

# Live Sarvam extraction (needs SARVAM_API_KEY; exits 2 without one).
.venv/Scripts/python scripts/eval_extraction.py --mode live
```

`--split dev|heldout|all` filters scoring. Output is one JSON summary on
stdout: `mode`, `split`, `n_total`, `n_in_scope`, `parse_ok`, `compile_ok`,
`exact_match`, `compile_pass_rate`, `exact_match_rate`, `latency_ms`
(p50/p95/max), `per_lang` rates, and `failures` with compiler diagnostic codes.
Exit code is 0 whenever the run completes (live without a key: 2).

> **Caveat:** `--mode golden` is an oracle self-check of the metric pipeline,
> not live accuracy — by construction it scores 100% because the candidate is
> the golden answer. Only `--mode live` (or recordings captured from live runs)
> measures extraction quality.

## Adding recordings from a live run

Recordings are plain candidates saved per entry id. After a live run, save each
entry's candidate rules (without `source` is fine) as `<id>.json`:

```json
{"rules": [{"id": "R1", "on": "balance_updated", "priority": 0,
            "when": {"field": "customer.balance", "op": ">", "value": 5000},
            "then": {"kind": "notify", "target": "owner"}}]}
```

Then replay offline with `--mode recordings --recordings-dir <dir>`; a missing
or malformed `<id>.json` counts as a parse failure for that entry, so partial
captures still score honestly. To capture fresh recordings, run the live mode
logic (SarvamParser per entry) and dump each entry's raw candidate list.

## Tests

```bash
.venv/Scripts/python -m unittest tests.test_eval_set
```

Asserts the 40-line shape, distributions, that every in-scope golden compiles
against `fixtures/schema.json`, out-of-scope shape, the shared baseline
fingerprint across languages, and the coverage markers (two-rule entries,
priority cases, weekend `in`, hour `<`/`>=`, `notify(customer)`, `add_tag`,
`payment_received`).
