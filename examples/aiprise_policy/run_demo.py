"""End-to-end KYB compliance policy verification demo using JUGAAD (P1-4)."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from jugaad.compiler import compile_program
from jugaad.explanation import clarification_question, explain_conflict, explain_receipt
from jugaad.ir import Schema, semantic_fingerprint
from jugaad.runtime import AmbiguousProgramError, Executor
from jugaad.verifier import analyze, resolve_conflict

HERE = Path(__file__).resolve().parent


def run_aiprise_demo() -> dict[str, Any]:
    schema = Schema.from_dict(json.loads((HERE / "schema.json").read_text(encoding="utf-8")))
    policy = json.loads((HERE / "policy.json").read_text(encoding="utf-8"))
    program = compile_program(policy, schema)

    initial = analyze(program)
    if len(initial.conflicts) != 1:
        raise RuntimeError(f"expected 1 KYB conflict, found {len(initial.conflicts)}")
    conflict = initial.conflicts[0]
    question = clarification_question(program, conflict, lang="en-IN")
    conflict_explanation = explain_conflict(program, conflict)

    # Fail-closed check: conflicted policy must never execute.
    blocked = False
    try:
        Executor().execute(
            program,
            "kyb_submitted",
            {"business": {"ubo_ownership_pct": 30, "industry": "crypto", "annual_revenue_usd": 2000000, "domain_age_days": 800}},
        )
    except AmbiguousProgramError:
        blocked = True

    # Compliance officer chooses R1 (escalation beats fast-track suppression).
    resolved = resolve_conflict(program, prefer_rule_id="R1", other_rule_id="R2")
    recheck = analyze(resolved)
    if not recheck.ok:
        raise RuntimeError("resolved KYB policy failed re-verification")

    dispatched: list[tuple[dict[str, Any], dict[str, Any]]] = []
    executor = Executor(dispatcher=lambda action, ctx: dispatched.append((dict(action), dict(ctx))))

    cases = [
        ("crypto_high_rev_escalated", {"business": {"ubo_ownership_pct": 30, "industry": "crypto", "annual_revenue_usd": 2000000, "domain_age_days": 800}}, "kyb-case-1"),
        ("crypto_high_rev_replayed", {"business": {"ubo_ownership_pct": 30, "industry": "crypto", "annual_revenue_usd": 2000000, "domain_age_days": 800}}, "kyb-case-1"),
        ("saas_established_suppressed", {"business": {"ubo_ownership_pct": 10, "industry": "saas", "annual_revenue_usd": 2000000, "domain_age_days": 800}}, "kyb-case-2"),
        ("retail_small_noop", {"business": {"ubo_ownership_pct": 15, "industry": "retail", "annual_revenue_usd": 100000, "domain_age_days": 120}}, "kyb-case-3"),
    ]
    executions = []
    for label, state, key in cases:
        receipt = executor.execute(resolved, "kyb_submitted", state, idempotency_key=key)
        executions.append({
            "case": label,
            "receipt": receipt.to_dict(),
            "explanation": explain_receipt(resolved, receipt),
        })

    return {
        "baseline_fingerprint": semantic_fingerprint(program),
        "resolved_fingerprint": semantic_fingerprint(resolved),
        "conflict": conflict.to_dict(),
        "conflict_explanation": conflict_explanation,
        "witness_question": question,
        "conflicted_execution_blocked": blocked,
        "resolved_ok": recheck.ok,
        "executions": executions,
        "delivered_count": len(dispatched),
    }


def main() -> int:
    print(json.dumps(run_aiprise_demo(), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
