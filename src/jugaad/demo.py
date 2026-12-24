"""End-to-end JUGAAD demo, importable from tests and runnable via the CLI."""
from __future__ import annotations

from typing import Any

from .explanation import (
    clarification_question,
    explain_conflict,
    explain_diff,
    explain_receipt,
    render_formula,
    resolve_from_answer,
)
from .fixtures import load_schema
from .ir import semantic_fingerprint
from .parsers import compile_session
from .runtime import Executor
from .verifier import analyze, resolve_conflict, semantic_diff

LANGUAGE_SESSIONS = (
    ("hinglish_session", "hi-Latn"),
    ("hindi_session", "hi-IN"),
    ("marathi_session", "mr-IN"),
    ("tamil_session", "ta-IN"),
)
CLARIFICATION_ANSWER = "Sunday ko bhi bhej do"


def _state(day: str, balance: int, name: str, hour: int = 11) -> dict[str, Any]:
    return {"customer": {"balance": balance, "name": name}, "context": {"day": day, "hour": hour}}


def run_demo() -> dict[str, Any]:
    """Run the whole narrative and return a JSON-serialisable report."""
    schema = load_schema()

    # 1. Same policy spoken in four language mixes -> one semantic fingerprint.
    languages: list[dict[str, Any]] = []
    programs = {}
    for session, lang in LANGUAGE_SESSIONS:
        compilation = compile_session(session, schema)
        programs[session] = compilation.program
        languages.append(
            {
                "session": session,
                "lang": lang,
                "fingerprint": semantic_fingerprint(compilation.program),
                "utterances": [str(result.utterance) for result in compilation.parse_results],
                "rule_ids": [rule.id for rule in compilation.program.rules],
            }
        )
    fingerprints = {item["fingerprint"] for item in languages}
    equivalent = len(fingerprints) == 1

    # 2. Baseline Hinglish program: detect the conflict and its boundary witness.
    baseline = programs["hinglish_session"]
    baseline_report = analyze(baseline)
    if len(baseline_report.conflicts) != 1:
        raise AssertionError(f"demo expects exactly one baseline conflict, got {baseline_report.to_dict()}")
    conflict = baseline_report.conflicts[0]

    questions = {
        lang: clarification_question(baseline, conflict, lang)
        for lang in ("hi-Latn", "hi-IN", "mr-IN", "ta-IN")
    }

    # 3. One answer -> precedence -> exception in IR -> re-verify.
    resolved, preferred = resolve_from_answer(baseline, conflict, CLARIFICATION_ANSWER)
    resolved_report = analyze(resolved)
    if not resolved_report.ok:
        raise AssertionError(f"resolved program still has findings: {resolved_report.to_dict()}")
    resolved_fixture = compile_session("hinglish_resolved_5000", schema).program
    matches_fixture = semantic_fingerprint(resolved) == semantic_fingerprint(resolved_fixture)

    # Alternative answer ("no notifications on Sunday") must also resolve cleanly.
    alt_resolved = resolve_conflict(baseline, prefer_rule_id="R2", other_rule_id="R1")
    alt_report = analyze(alt_resolved)

    # 4. Deterministic execution after resolution.
    delivered: list[dict[str, Any]] = []

    def dispatcher(action: dict[str, Any], context: dict[str, Any]) -> None:
        delivered.append(
            {
                "action": dict(action),
                "event": context["event"],
                "receipt_id": context["receipt_id"],
            }
        )

    executor = Executor(dispatcher=dispatcher)

    sunday_kumar = _state("sunday", 6000, "Kumar")
    dry = executor.execute(resolved, "balance_updated", sunday_kumar, dry_run=True)
    first = executor.execute(
        resolved,
        "balance_updated",
        sunday_kumar,
        idempotency_key="balance_updated:customer-42:2026-12-27T11:00",
    )
    replay = executor.execute(
        resolved,
        "balance_updated",
        sunday_kumar,
        idempotency_key="balance_updated:customer-42:2026-12-27T11:00",
    )
    boundary = executor.execute(
        resolved, "balance_updated", _state("monday", 5001, "Kumar", hour=9), idempotency_key="boundary-5001"
    )
    at_threshold = executor.execute(
        resolved, "balance_updated", _state("monday", 5000, "Kumar", hour=9), idempotency_key="threshold-5000"
    )
    sunday_sharma = executor.execute(
        resolved, "balance_updated", _state("sunday", 6000, "Sharma", hour=12), idempotency_key="sunday-sharma"
    )

    executions = [
        {
            "scenario": "sunday_kumar_6000_dry_run",
            "receipt": dry.to_dict(),
            "explanation": explain_receipt(resolved, dry),
        },
        {
            "scenario": "sunday_kumar_6000_executed",
            "receipt": first.to_dict(),
            "explanation": explain_receipt(resolved, first),
        },
        {
            "scenario": "sunday_kumar_6000_replayed_same_idempotency_key",
            "receipt": replay.to_dict(),
            "explanation": explain_receipt(resolved, replay),
        },
        {
            "scenario": "monday_kumar_5001_boundary",
            "receipt": boundary.to_dict(),
            "explanation": explain_receipt(resolved, boundary),
        },
        {
            "scenario": "monday_kumar_5000_not_above",
            "receipt": at_threshold.to_dict(),
            "explanation": explain_receipt(resolved, at_threshold),
        },
        {
            "scenario": "sunday_sharma_6000_excluded",
            "receipt": sunday_sharma.to_dict(),
            "explanation": explain_receipt(resolved, sunday_sharma),
        },
    ]

    # 5. "Edit in Marathi" raises the threshold: prove the behaviour change.
    old = resolved_fixture
    new = compile_session("marathi_edit_resolved_8000", schema).program
    diff = semantic_diff(old, new)

    return {
        "schema": schema.to_dict(),
        "languages": languages,
        "equivalent_across_languages": equivalent,
        "baseline_analysis": baseline_report.to_dict(),
        "conflict": conflict.to_dict(),
        "conflict_explanation": explain_conflict(baseline, conflict),
        "clarification_questions": questions,
        "clarification": {
            "answer": CLARIFICATION_ANSWER,
            "preferred_rule": preferred,
            "reanalyzed": resolved_report.to_dict(),
            "matches_resolved_fixture": matches_fixture,
            "alternative_prefer_suppress_ok": alt_report.ok,
            "alternative_r1_guard": render_formula(alt_resolved.rule("R1").guard),
        },
        "resolved_ir": resolved.to_dict(),
        "executions": executions,
        "delivered_actions": delivered,
        "audit_log_length": len(executor.audit_log),
        "semantic_diff": {
            "old_session": "hinglish_resolved_5000",
            "new_session": "marathi_edit_resolved_8000",
            "report": diff.to_dict(),
            "explanations": [explain_diff(item) for item in diff.differences],
        },
    }


def render_demo(report: dict[str, Any]) -> str:
    lines: list[str] = []
    add = lines.append
    add("=" * 78)
    add("JUGAAD — spoken-language compiler and verifier for everyday rules")
    add("=" * 78)
    add("")
    add("1) ONE POLICY, FOUR LANGUAGES -> ONE SEMANTIC FINGERPRINT")
    for item in report["languages"]:
        add(f"   {item['session']:<18} {item['lang']:<8} {item['fingerprint'][:16]}…")
    add(f"   identical semantic fingerprint: {report['equivalent_across_languages']}")
    add("   (IDs, ordering, provenance, language and parser are excluded from the hash)")
    add("")
    add("2) VERIFY THE BASELINE HINGLISH POLICY")
    conflict = report["conflict"]
    add(f"   finding: conflict between {conflict['rules'][0]} and {conflict['rules'][1]} on {conflict['event']}")
    add(f"   {report['conflict_explanation']}")
    add("")
    add("3) COUNTEREXAMPLE-GUIDED CLARIFICATION (solver witness -> one question)")
    for lang, question in report["clarification_questions"].items():
        add(f"   [{lang}] {question}")
    clar = report["clarification"]
    add(f"   user answers: \"{clar['answer']}\"  -> preferred rule: {clar['preferred_rule']}")
    add(f"   re-verification after rewriting IR: ok={clar['reanalyzed']['ok']} "
        f"(conflicts={len(clar['reanalyzed']['conflicts'])}, dead={len(clar['reanalyzed']['dead_rules'])}, "
        f"overridden={len(clar['reanalyzed']['overridden_rules'])})")
    add(f"   matches hand-resolved fixture semantic hash: {clar['matches_resolved_fixture']}")
    add(f"   alternative answer (keep Sunday silent) also verifies: {clar['alternative_prefer_suppress_ok']}")
    add(f"   alternative R1 guard: {clar['alternative_r1_guard']}")
    add("")
    add("4) RESOLVED IR")
    for rule in report["resolved_ir"]["rules"]:
        add(f"   {rule['id']} on {rule['on']} priority {rule['priority']}: when {render_formula(_formula_from_dict(rule['when']))} -> {rule['then']}")
    add("")
    add("5) DETERMINISTIC EXECUTION, DRY-RUN, IDEMPOTENCY, RECEIPTS")
    for item in report["executions"]:
        receipt = item["receipt"]
        add(f"   - {item['scenario']}")
        add(f"     receipt {receipt['receipt_id'][:20]}… dry_run={receipt['dry_run']} replayed={receipt['replayed']} "
            f"effects={receipt['effects']} actions={receipt['actions']}")
        add(f"     why: {item['explanation']}")
    add(f"   delivered side effects ({len(report['delivered_actions'])}): {report['delivered_actions']}")
    add(f"   audit log entries: {report['audit_log_length']} (dry-run is excluded from the audit log)")
    add("")
    add("6) SEMANTIC DIFF AFTER A MARATHI EDIT (threshold 5000 -> 8000)")
    diff = report["semantic_diff"]
    add(f"   {diff['old_session']} vs {diff['new_session']}: equivalent={diff['report']['equivalent']}")
    for explanation in diff["explanations"]:
        add(f"   counterexample: {explanation}")
    add("")
    add("All numbers, rules and witnesses above come from the IR, Z3 or the runtime receipts. No LLM in the loop.")
    return "\n".join(lines)


def _formula_from_dict(data: dict[str, Any]) -> Any:
    """Tiny renderer helper so the CLI text does not need to rebuild IR first."""
    from .ir import And, Atom, Const, Not, Or

    if "const" in data:
        return Const(data["const"])
    if "all" in data:
        return And(tuple(_formula_from_dict(item) for item in data["all"]))
    if "any" in data:
        return Or(tuple(_formula_from_dict(item) for item in data["any"]))
    if "not" in data:
        return Not(_formula_from_dict(data["not"]))
    value = data["value"]
    return Atom(data["field"], data["op"], tuple(value) if isinstance(value, list) else value)
