"""Evaluate candidate-rule extraction against ``eval/utterances.jsonl``.

Modes
-----
golden (default, oracle)
    Candidate rules are the golden ``expected.rules`` themselves, compiled
    per entry with ``compile_program``. This proves the metric pipeline
    end to end; it is NOT a measure of live extraction accuracy.
recordings
    Candidate rules are read from ``--recordings-dir/<id>.json`` files
    shaped ``{"rules": [...]}`` (candidate rules without ``source``).
    A missing or malformed file counts as a parse failure for that entry.
live
    Candidate rules come from ``SarvamParser`` (needs ``SARVAM_API_KEY``;
    exits 2 with no network call when the key is absent, mirroring
    ``scripts/live_smoke.py``).

Per in-scope entry the candidate is compiled, its semantic fingerprint is
compared with the golden fingerprint (exact match = equal fingerprints), and a
separate behavioral equivalence check runs:

* Equal semantic fingerprints are soundly equivalent (exact match).
* For non-identical, conflict-free programs, ``verifier.semantic_diff`` checks
  behavioral equivalence and records the first counterexample on mismatch.
* For non-identical programs where either side has conflicts (or if the solver
  cannot decide), behavioral equivalence is marked ``indeterminate`` and is
  never counted as equivalent.

Out-of-scope entries are counted in ``n_total`` and ``n_skipped_out_of_scope``
and are never parsed or scored: their ``expected`` is null by design.

Prints one JSON summary to stdout and exits 0 whenever the run completes
(live mode without a key exits 2 instead).
"""
from __future__ import annotations

import argparse
import copy
import json
import math
import sys
import time
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
try:
    import jugaad  # noqa: F401
except ImportError:  # pragma: no cover - exercised only without an install
    sys.path.insert(0, str(REPO_ROOT / "src"))

from jugaad.compiler import CompileError, compile_program
from jugaad.explanation import render_formula
from jugaad.fixtures import load_schema
from jugaad.ir import Program, semantic_fingerprint
from jugaad.sarvam import DEFAULT_CHAT_MODEL
from jugaad.verifier import (
    Analysis,
    ConflictedProgramError,
    SchemaMismatchError,
    VerificationError,
    analyze,
    semantic_diff,
)

DEFAULT_EVAL_FILE = REPO_ROOT / "eval" / "utterances.jsonl"


class GoldenParser:
    """Oracle parser returning one entry's golden rules (ids already set)."""

    name = "golden"

    def __init__(self, rules: list[dict[str, Any]]):
        self._rules = copy.deepcopy(rules)

    def parse(self, utterance: str, schema=None, lang_hint: str | None = None) -> list[dict[str, Any]]:
        return copy.deepcopy(self._rules)


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    rank = max(1, math.ceil(pct / 100.0 * len(ordered)))
    return round(ordered[min(rank, len(ordered)) - 1], 3)


def _load_entries(eval_file: Path) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    for line in eval_file.read_text(encoding="utf-8").splitlines():
        if line.strip():
            entries.append(json.loads(line))
    return entries


def _summarize_rules(program: Program) -> list[dict[str, Any]]:
    return [
        {
            "id": rule.id,
            "on": rule.event,
            "priority": rule.priority,
            "guard": render_formula(rule.guard),
            "action": rule.action.describe(),
        }
        for rule in program.rules
    ]


def _summarize_conflicts(analysis: Analysis) -> list[dict[str, Any]]:
    return [
        {
            "rules": [c.rule_a, c.rule_b],
            "event": c.event,
            "effect_key": c.effect_key,
        }
        for c in analysis.conflicts
    ]


def _evaluate_behavioral(golden_program: Program, candidate_program: Program) -> dict[str, Any]:
    """Classify non-exact-match pair as equivalent, mismatch, or indeterminate."""
    try:
        golden_analysis = analyze(golden_program)
        candidate_analysis = analyze(candidate_program)
    except VerificationError as exc:
        return {
            "behavioral_status": "indeterminate",
            "behavioral_basis": "verification_error",
            "counterexample": None,
            "error": str(exc),
        }

    if golden_analysis.conflicts or candidate_analysis.conflicts:
        if golden_analysis.conflicts and candidate_analysis.conflicts:
            basis = "conflicted_both"
        elif golden_analysis.conflicts:
            basis = "conflicted_golden"
        else:
            basis = "conflicted_candidate"
        return {
            "behavioral_status": "indeterminate",
            "behavioral_basis": basis,
            "counterexample": None,
            "conflicts": {
                "expected": _summarize_conflicts(golden_analysis),
                "actual": _summarize_conflicts(candidate_analysis),
            },
        }

    try:
        diff = semantic_diff(golden_program, candidate_program)
    except (ConflictedProgramError, SchemaMismatchError, VerificationError) as exc:
        basis = "schema_mismatch" if isinstance(exc, SchemaMismatchError) else "verification_error"
        return {
            "behavioral_status": "indeterminate",
            "behavioral_basis": basis,
            "counterexample": None,
            "error": str(exc),
        }

    if diff.equivalent:
        return {
            "behavioral_status": "equivalent",
            "behavioral_basis": "semantic_diff",
            "counterexample": None,
            "diff_count": 0,
        }

    return {
        "behavioral_status": "mismatch",
        "behavioral_basis": "semantic_diff",
        "counterexample": diff.differences[0].to_dict(),
        "diff_count": len(diff.differences),
    }


def _new_lang_stats() -> dict[str, Any]:
    return {
        "n_total": 0,
        "n_in_scope": 0,
        "n_skipped_out_of_scope": 0,
        "parse_ok": 0,
        "compile_ok": 0,
        "exact_match": 0,
        "behavioral_equiv": 0,
        "behavioral_mismatch": 0,
        "behavioral_indeterminate": 0,
    }


def _candidate_for(entry: dict[str, Any], mode: str, recordings_dir: Path | None, live_parser, schema) -> list[dict[str, Any]]:
    """Return candidate rules for one entry; raise on parse failure."""
    if mode == "golden":
        parser = GoldenParser(entry["expected"]["rules"])
        return parser.parse(entry["utterance"], lang_hint=entry.get("lang"))
    if mode == "recordings":
        assert recordings_dir is not None  # checked in main()
        path = recordings_dir / f"{entry['id']}.json"
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError as exc:
            raise ValueError(f"missing recording file: {path}") from exc
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError(f"unreadable recording {path}: {exc}") from exc
        if not isinstance(payload, dict) or not isinstance(payload.get("rules"), list):
            raise ValueError(f"recording {path} must be an object with a 'rules' list")
        return payload["rules"]
    # live
    return live_parser.parse(entry["utterance"], schema, lang_hint=entry.get("lang"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Score rule extraction against eval/utterances.jsonl.")
    parser.add_argument("--mode", choices=("golden", "recordings", "live"), default="golden",
                        help="golden (default): oracle self-check; recordings: DIR/<id>.json candidates; live: SarvamParser")
    parser.add_argument("--recordings-dir", type=Path, default=None,
                        help="directory of <id>.json recordings (required for --mode recordings)")
    parser.add_argument("--split", choices=("dev", "heldout", "all"), default="all",
                        help="restrict scoring to one split (default: all)")
    parser.add_argument("--eval-file", type=Path, default=DEFAULT_EVAL_FILE,
                        help=f"eval JSONL file (default: {DEFAULT_EVAL_FILE})")
    parser.add_argument("--model", default=None,
                        help=f"live mode: override chat model (default: {DEFAULT_CHAT_MODEL})")
    args = parser.parse_args(argv)

    if args.mode == "recordings" and args.recordings_dir is None:
        parser.error("--recordings-dir is required for --mode recordings")

    live_parser = None
    if args.mode == "live":
        from jugaad.sarvam import MissingAPIKeyError, SarvamClient, SarvamParser

        try:
            client = SarvamClient()
        except MissingAPIKeyError as exc:
            print(f"SKIPPED: {exc}", file=sys.stderr)
            return 2
        live_parser = SarvamParser(client, model=args.model) if args.model else SarvamParser(client)

    schema = load_schema()
    entries = _load_entries(args.eval_file)
    if args.split != "all":
        entries = [entry for entry in entries if entry.get("split") == args.split]

    parse_ok = 0
    compile_ok = 0
    exact_match = 0
    behavioral_equiv = 0
    behavioral_mismatch = 0
    behavioral_indeterminate = 0
    n_in_scope = 0
    n_skipped_out_of_scope = 0
    latencies: list[float] = []
    failures: list[dict[str, Any]] = []
    per_lang: dict[str, dict[str, Any]] = {}

    for entry in entries:
        lang = entry.get("lang", "unknown")
        stats = per_lang.setdefault(lang, _new_lang_stats())
        stats["n_total"] += 1
        if not entry.get("in_scope"):
            stats["n_skipped_out_of_scope"] += 1
            n_skipped_out_of_scope += 1
            continue
        stats["n_in_scope"] += 1
        n_in_scope += 1

        start = time.perf_counter()
        try:
            candidate_rules = _candidate_for(entry, args.mode, args.recordings_dir, live_parser, schema)
        except Exception as exc:  # parse failure: missing/bad recording, Sarvam error, ...
            latencies.append((time.perf_counter() - start) * 1000.0)
            failures.append({"id": entry["id"], "lang": lang,
                             "reason": f"parse_failure: {exc}", "diagnostic_codes": []})
            continue
        parse_ok += 1
        stats["parse_ok"] += 1

        try:
            golden_program = compile_program({"rules": copy.deepcopy(entry["expected"]["rules"])}, schema)
        except CompileError as exc:
            latencies.append((time.perf_counter() - start) * 1000.0)
            failures.append({"id": entry["id"], "lang": lang,
                             "reason": "golden_compile_failure",
                             "diagnostic_codes": [d.code for d in exc.diagnostics]})
            continue

        try:
            candidate_program = compile_program({"rules": candidate_rules}, schema)
        except CompileError as exc:
            latencies.append((time.perf_counter() - start) * 1000.0)
            failures.append({"id": entry["id"], "lang": lang,
                             "reason": "compile_failure",
                             "diagnostic_codes": [d.code for d in exc.diagnostics]})
            continue
        latencies.append((time.perf_counter() - start) * 1000.0)
        compile_ok += 1
        stats["compile_ok"] += 1

        if semantic_fingerprint(candidate_program) == semantic_fingerprint(golden_program):
            exact_match += 1
            stats["exact_match"] += 1
            behavioral_equiv += 1
            stats["behavioral_equiv"] += 1
        else:
            behavioral = _evaluate_behavioral(golden_program, candidate_program)
            status = behavioral["behavioral_status"]
            if status == "equivalent":
                behavioral_equiv += 1
                stats["behavioral_equiv"] += 1
            elif status == "mismatch":
                behavioral_mismatch += 1
                stats["behavioral_mismatch"] += 1
            else:
                behavioral_indeterminate += 1
                stats["behavioral_indeterminate"] += 1

            failure_entry: dict[str, Any] = {
                "id": entry["id"],
                "lang": lang,
                "reason": "fingerprint_mismatch",
                "diagnostic_codes": [],
                "behavioral_status": status,
                "behavioral_basis": behavioral["behavioral_basis"],
                "expected_rules": _summarize_rules(golden_program),
                "actual_rules": _summarize_rules(candidate_program),
                "counterexample": behavioral["counterexample"],
            }
            for extra_key in ("diff_count", "conflicts", "error"):
                if extra_key in behavioral:
                    failure_entry[extra_key] = behavioral[extra_key]
            failures.append(failure_entry)

    for stats in per_lang.values():
        denom = stats["n_in_scope"]
        stats["compile_pass_rate"] = round(stats["compile_ok"] / denom, 4) if denom else 0.0
        stats["exact_match_rate"] = round(stats["exact_match"] / denom, 4) if denom else 0.0
        stats["behavioral_equiv_rate"] = round(stats["behavioral_equiv"] / denom, 4) if denom else 0.0

    summary = {
        "mode": args.mode,
        "split": args.split,
        "n_total": len(entries),
        "n_in_scope": n_in_scope,
        "n_skipped_out_of_scope": n_skipped_out_of_scope,
        "parse_ok": parse_ok,
        "compile_ok": compile_ok,
        "exact_match": exact_match,
        "behavioral_equiv": behavioral_equiv,
        "behavioral_mismatch": behavioral_mismatch,
        "behavioral_indeterminate": behavioral_indeterminate,
        "compile_pass_rate": round(compile_ok / n_in_scope, 4) if n_in_scope else 0.0,
        "exact_match_rate": round(exact_match / n_in_scope, 4) if n_in_scope else 0.0,
        "behavioral_equiv_rate": round(behavioral_equiv / n_in_scope, 4) if n_in_scope else 0.0,
        "latency_ms": {
            "p50": _percentile(latencies, 50),
            "p95": _percentile(latencies, 95),
            "max": round(max(latencies), 3) if latencies else 0.0,
        },
        "per_lang": per_lang,
        "failures": failures,
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main())
