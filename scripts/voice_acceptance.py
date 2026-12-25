"""Voice round-trip acceptance check for JUGAAD (requires SARVAM_API_KEY).

Exercises the committed JUGAAD core pipeline end-to-end without depending on
any web service layer:

1. Obtain rule audio: either user-supplied file(s) via ``--rule-audio`` (provenance
   unverified; may be human or synthetic) or **synthetic** WAVs generated with
   Sarvam Bulbul TTS into a temp directory.
2. Transcribe rule audio with Sarvam Saaras STT (codemix).
3. Extract untrusted rule candidates with Sarvam 105B and compile into
   canonical IR against ``fixtures/schema.json``.
4. Formally verify with Z3: expect one Sunday ₹5,001 conflict and confirm the
   Sharma exception holds.
5. Synthesize the deterministic clarification question via Bulbul (always
   labeled synthetic).
6. Obtain clarification answer audio: either a user-supplied file via
   ``--answer-audio`` (provenance unverified; may be human or synthetic) or a
   **synthetic** WAV via Bulbul, then transcribe it with Saaras.
7. Interpret the transcribed answer, rewrite the IR, and re-verify with Z3.
8. Dry-run Sunday, Monday, boundary (₹5,000 / ₹5,001), and Sharma exception
   scenarios through ``Executor`` and assert every outcome (zero side effects).

Synthetic TTS audio verifies API plumbing and pipeline wiring only; it is not
a substitute for verified human speech testing. File paths alone never prove
human provenance for user-supplied audio. No retries are performed, temporary
audio is removed automatically, and API keys are redacted from all outputs.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Sequence

from jugaad.explanation import (
    ClarificationError,
    clarification_question,
    explain_conflict,
    explain_receipt,
    interpret_answer,
    render_formula,
    resolve_from_answer,
)
from jugaad.fixtures import load_schema
from jugaad.ir import Program, Schema, semantic_fingerprint
from jugaad.parsers import compile_utterances
from jugaad.runtime import Executor, evaluate
from jugaad.sarvam import (
    DEFAULT_CHAT_MODEL,
    DEFAULT_STT_MODEL,
    DEFAULT_TTS_MODEL,
    MissingAPIKeyError,
    SarvamClient,
    SarvamError,
    SarvamParser,
)
from jugaad.verifier import Analysis, Conflict, analyze

DEFAULT_RULE_UTTERANCES = (
    "Jab bhi kisi customer ka udhaar 5000 se zyada ho jaye, toh mujhe bata dena. Lekin Sharma ji ko exclude kar dena.",
    "Sunday ko kisi ke liye notification nahi chahiye.",
)
DEFAULT_ANSWER_TEXT = "Sunday ko bhi bhej do"

_HEADER_SECRET_RE = re.compile(
    r"(?i)(api-subscription-key|authorization)\s*[:=]\s*([^\s,;'\"]+)"
)


class AcceptanceError(AssertionError):
    """Raised when an acceptance check assertion or input validation fails."""


class CallBudgetError(AcceptanceError):
    """Raised before issuing a call that would exceed the planned budget."""


def _state(day: str, balance: int, name: str, hour: int = 11) -> dict[str, Any]:
    return {"customer": {"balance": balance, "name": name}, "context": {"day": day, "hour": hour}}


def _redact(text: str, secret: str | None = None) -> str:
    cleaned = text
    if secret:
        cleaned = cleaned.replace(secret, "[REDACTED]")
    cleaned = _HEADER_SECRET_RE.sub(r"\1=[REDACTED]", cleaned)
    return cleaned[:500]


def _audio_mode(rules_synthetic: bool, answer_synthetic: bool) -> str:
    if rules_synthetic and answer_synthetic:
        return "synthetic_only"
    if not rules_synthetic and not answer_synthetic:
        return "user_supplied_rules_and_answer"
    return "hybrid"


def _compute_call_budget(rule_count: int, rules_synthetic: bool, answer_synthetic: bool) -> dict[str, int]:
    tts = (rule_count if rules_synthetic else 0) + 1 + (1 if answer_synthetic else 0)
    stt = rule_count + 1
    chat = rule_count
    return {"tts": tts, "stt": stt, "chat": chat, "total": tts + stt + chat}


class _BudgetedClient:
    """Thin proxy that counts Sarvam calls and forbids retries/overruns."""

    def __init__(self, inner: Any, budget: dict[str, int]):
        self._inner = inner
        self._budget = dict(budget)
        self.counts = {"tts": 0, "stt": 0, "chat": 0}

    def _consume(self, kind: str) -> None:
        if self.counts[kind] >= self._budget[kind]:
            raise CallBudgetError(
                f"{kind} call budget exceeded ({self.counts[kind]}/{self._budget[kind]}); retries are disabled"
            )
        self.counts[kind] += 1

    def synthesize(
        self,
        text: str,
        language_code: str = "hi-IN",
        speaker: str | None = None,
        model: str = DEFAULT_TTS_MODEL,
    ) -> bytes:
        self._consume("tts")
        audio = self._inner.synthesize(text, language_code=language_code, speaker=speaker, model=model)
        if not isinstance(audio, (bytes, bytearray)) or not audio:
            raise AcceptanceError("Bulbul TTS returned empty audio bytes")
        return bytes(audio)

    def transcribe(
        self,
        audio_path: str | os.PathLike[str],
        language_code: str = "unknown",
        mode: str = "codemix",
        model: str = DEFAULT_STT_MODEL,
    ) -> dict[str, Any]:
        self._consume("stt")
        result = self._inner.transcribe(
            audio_path, language_code=language_code, mode=mode, model=model
        )
        if not isinstance(result, dict):
            raise AcceptanceError("Saaras STT returned non-object response")
        return result

    def parse_rules(
        self,
        utterance: str,
        schema: Schema,
        lang_hint: str | None = None,
        model: str = DEFAULT_CHAT_MODEL,
    ) -> list[dict[str, Any]]:
        self._consume("chat")
        return self._inner.parse_rules(utterance, schema, lang_hint=lang_hint, model=model)

    def used(self) -> dict[str, int]:
        return {**self.counts, "total": sum(self.counts.values())}


@dataclass(frozen=True)
class DryRunExpectation:
    scenario: str
    state: dict[str, Any]
    expected_notify: bool | None
    expected_actions: list[dict[str, Any]]


def _expected_scenarios(expected_outcome: str) -> list[DryRunExpectation]:
    want_sunday_notify = expected_outcome == "notify"
    sunday_actions = [{"kind": "notify", "target": "owner"}] if want_sunday_notify else []
    return [
        DryRunExpectation(
            "sunday_kumar_5001",
            _state("sunday", 5001, "Kumar", hour=11),
            want_sunday_notify,
            sunday_actions,
        ),
        DryRunExpectation(
            "sunday_kumar_6000",
            _state("sunday", 6000, "Kumar", hour=11),
            want_sunday_notify,
            sunday_actions,
        ),
        DryRunExpectation(
            "monday_kumar_5001",
            _state("monday", 5001, "Kumar", hour=9),
            True,
            [{"kind": "notify", "target": "owner"}],
        ),
        DryRunExpectation(
            "monday_kumar_5000",
            _state("monday", 5000, "Kumar", hour=9),
            None,
            [],
        ),
        DryRunExpectation(
            "sunday_sharma_6000",
            _state("sunday", 6000, "Sharma", hour=12),
            False,
            [],
        ),
        DryRunExpectation(
            "monday_sharma_6000",
            _state("monday", 6000, "Sharma", hour=12),
            None,
            [],
        ),
    ]


def _verify_baseline(program: Program, analysis: Analysis) -> Conflict:
    if analysis.dead_rules:
        ids = [d.rule_id for d in analysis.dead_rules]
        raise AcceptanceError(f"baseline program contains dead rule(s): {ids}")
    if len(analysis.conflicts) != 1:
        raise AcceptanceError(
            f"expected exactly 1 baseline conflict, got {len(analysis.conflicts)}"
        )
    conflict = analysis.conflicts[0]
    if conflict.event != "balance_updated" or conflict.effect_key != "notify_owner":
        raise AcceptanceError(
            f"unexpected conflict target: event={conflict.event!r}, effect_key={conflict.effect_key!r}"
        )
    if {conflict.value_a, conflict.value_b} != {True, False}:
        raise AcceptanceError(
            f"expected boolean notify/suppress conflict, got {conflict.value_a!r} vs {conflict.value_b!r}"
        )
    witness = conflict.witness
    day = witness.get("context", {}).get("day")
    balance = witness.get("customer", {}).get("balance")
    name = witness.get("customer", {}).get("name")
    if day != "sunday" or balance != 5001:
        raise AcceptanceError(
            f"expected Sunday ₹5001 boundary witness, got day={day!r}, balance={balance!r}, name={name!r}"
        )
    if name == "Sharma":
        raise AcceptanceError("Sharma appeared in conflict witness; Sharma exception is missing")

    notify_rules = [
        rule
        for rule in program.rules
        if rule.event == "balance_updated" and rule.effect_key == "notify_owner" and rule.effect_value is True
    ]
    if not notify_rules:
        raise AcceptanceError("baseline program has no notify(owner) rule")
    for label, sample_state in (
        ("monday_sharma_6000", _state("monday", 6000, "Sharma", hour=12)),
        ("sunday_sharma_6000", _state("sunday", 6000, "Sharma", hour=12)),
    ):
        for rule in notify_rules:
            if evaluate(rule.guard, sample_state):
                raise AcceptanceError(
                    f"Sharma exception failed: rule {rule.id} fired notify(owner) on {label}"
                )
    return conflict


def _require_transcript(result: dict[str, Any], label: str) -> str:
    text = result.get("transcript")
    if not isinstance(text, str) or not text.strip():
        raise AcceptanceError(f"empty transcript from Saaras STT for {label}")
    return text.strip()


def _validate_input_paths(rule_audio: Sequence[str], answer_audio: str | None) -> tuple[list[Path], Path | None]:
    rule_paths: list[Path] = []
    for raw in rule_audio:
        path = Path(raw)
        if not path.is_file():
            raise AcceptanceError(f"rule audio file not found: {path}")
        rule_paths.append(path)
    answer_path: Path | None = None
    if answer_audio is not None:
        answer_path = Path(answer_audio)
        if not answer_path.is_file():
            raise AcceptanceError(f"answer audio file not found: {answer_path}")
    return rule_paths, answer_path


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Voice round-trip acceptance check for JUGAAD (needs SARVAM_API_KEY)."
    )
    parser.add_argument(
        "--rule-audio",
        action="append",
        default=[],
        help="user-supplied audio file for a spoken rule (repeatable; omits Bulbul rule synthesis; provenance unverified)",
    )
    parser.add_argument(
        "--answer-audio",
        default=None,
        help="user-supplied audio file for the clarification answer (omits Bulbul answer synthesis; provenance unverified)",
    )
    parser.add_argument(
        "--rule-text",
        action="append",
        default=[],
        help="override synthetic rule text to synthesize (repeatable; ignored with --rule-audio)",
    )
    parser.add_argument(
        "--answer-text",
        default=DEFAULT_ANSWER_TEXT,
        help=f"synthetic clarification answer text (default: {DEFAULT_ANSWER_TEXT!r})",
    )
    parser.add_argument(
        "--expected-outcome",
        choices=("notify", "suppress"),
        default="notify",
        help="expected Sunday >₹5000 non-Sharma outcome after clarification (default: notify)",
    )
    parser.add_argument("--lang", default="hi-Latn", help="extraction & clarification language hint")
    parser.add_argument("--tts-lang", default="hi-IN", help="Bulbul TTS language code (default: hi-IN)")
    parser.add_argument("--stt-lang", default="unknown", help="Saaras STT language code (default: unknown)")
    parser.add_argument("--stt-mode", default="codemix", help="Saaras STT mode (default: codemix)")
    parser.add_argument("--speaker", default=None, help="optional Bulbul speaker override")
    parser.add_argument("--model", default=DEFAULT_CHAT_MODEL, help=f"chat model (default: {DEFAULT_CHAT_MODEL})")
    parser.add_argument("--stt-model", default=DEFAULT_STT_MODEL, help=f"STT model (default: {DEFAULT_STT_MODEL})")
    parser.add_argument("--tts-model", default=DEFAULT_TTS_MODEL, help=f"TTS model (default: {DEFAULT_TTS_MODEL})")
    return parser


def run_acceptance(
    args: argparse.Namespace,
    *,
    client: Any,
    secret_to_redact: str | None = None,
) -> tuple[int, dict[str, Any]]:
    started_all = time.perf_counter()
    rule_paths, answer_path = _validate_input_paths(args.rule_audio, args.answer_audio)
    rules_synthetic = not rule_paths
    answer_synthetic = answer_path is None
    rule_texts = tuple(args.rule_text) if args.rule_text else DEFAULT_RULE_UTTERANCES
    rule_count = len(rule_texts) if rules_synthetic else len(rule_paths)

    planned_budget = _compute_call_budget(rule_count, rules_synthetic, answer_synthetic)
    tracker = _BudgetedClient(client, planned_budget)
    stages: list[dict[str, Any]] = []
    mode = _audio_mode(rules_synthetic, answer_synthetic)

    report: dict[str, Any] = {
        "ok": False,
        "audio_mode": mode,
        "synthetic_audio_used": True,  # clarification TTS is always synthetic
        "audio_sources": {
            "rules": "synthetic_bulbul" if rules_synthetic else "user_supplied_file",
            "clarification": "synthetic_bulbul",
            "answer": "synthetic_bulbul" if answer_synthetic else "user_supplied_file",
        },
        "models": {
            "tts": args.tts_model,
            "stt": args.stt_model,
            "chat": args.model,
        },
        "expected_outcome": args.expected_outcome,
        "call_budget": {
            "planned": planned_budget,
            "used": tracker.used(),
            "retries": 0,
        },
        "stages": stages,
        "failed_stage": None,
        "error": None,
        "total_elapsed_ms": 0.0,
    }
    if rules_synthetic or answer_synthetic:
        report["warning"] = (
            "Contains synthetic Bulbul TTS audio; validates API/pipeline wiring, not verified human speech accuracy."
        )
    if not rules_synthetic or not answer_synthetic:
        report["provenance_note"] = (
            "User-supplied audio file provenance is unverified from file paths alone; supplied files may be human or synthetic."
        )

    secret = secret_to_redact or getattr(client, "_api_key", None)

    def run_stage(name: str, fn: Callable[[], Any]) -> Any:
        t0 = time.perf_counter()
        try:
            value = fn()
        except Exception as exc:
            elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
            msg = _redact(f"{type(exc).__name__}: {exc}", secret)
            stages.append({"name": name, "status": "failed", "elapsed_ms": elapsed_ms, "error": msg})
            report["failed_stage"] = name
            report["error"] = msg
            raise
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
        stages.append({"name": name, "status": "ok", "elapsed_ms": elapsed_ms})
        return value

    def skip_stage(name: str, reason: str) -> None:
        stages.append({"name": name, "status": "skipped", "elapsed_ms": 0.0, "reason": reason})

    schema = load_schema()

    try:
        with tempfile.TemporaryDirectory(prefix="jugaad-voice-accept-") as tmp_dir:
            tmp = Path(tmp_dir)

            # 1. Rule audio (synthetic Bulbul or user-supplied files).
            active_rule_audio: list[Path] = []
            if rules_synthetic:
                def _tts_rules() -> list[dict[str, Any]]:
                    items: list[dict[str, Any]] = []
                    for idx, text in enumerate(rule_texts, start=1):
                        wav = tracker.synthesize(
                            text,
                            language_code=args.tts_lang,
                            speaker=args.speaker,
                            model=args.tts_model,
                        )
                        out = tmp / f"synthetic_rule_{idx}.wav"
                        out.write_bytes(wav)
                        active_rule_audio.append(out)
                        items.append({"index": idx, "source": "synthetic_bulbul", "bytes": len(wav)})
                    return items

                tts_rule_info = run_stage("tts_rules", _tts_rules)
                stages[-1]["details"] = {"items": tts_rule_info}
            else:
                active_rule_audio = list(rule_paths)
                skip_stage("tts_rules", f"using {len(active_rule_audio)} user-supplied audio file(s)")

            # 2. Transcribe rule audio via Saaras.
            def _stt_rules() -> list[dict[str, Any]]:
                out: list[dict[str, Any]] = []
                for idx, audio_file in enumerate(active_rule_audio, start=1):
                    resp = tracker.transcribe(
                        audio_file,
                        language_code=args.stt_lang,
                        mode=args.stt_mode,
                        model=args.stt_model,
                    )
                    transcript = _require_transcript(resp, f"rule_{idx}")
                    out.append(
                        {
                            "index": idx,
                            "source": "synthetic_bulbul" if rules_synthetic else "user_supplied_file",
                            "transcript": transcript,
                            "language_code": resp.get("language_code"),
                            "request_id": resp.get("request_id"),
                        }
                    )
                return out

            rule_transcripts_info = run_stage("stt_rules", _stt_rules)
            stages[-1]["details"] = {"items": rule_transcripts_info}
            utterances = [item["transcript"] for item in rule_transcripts_info]

            # 3. Extract via 105B and compile into typed IR.
            def _extract_compile() -> Any:
                parser_impl = SarvamParser(tracker, model=args.model)
                return compile_utterances(utterances, schema, parser=parser_impl, lang_hint=args.lang)

            compilation = run_stage("extract_and_compile", _extract_compile)
            program = compilation.program
            stages[-1]["details"] = {
                "rule_count": len(program.rules),
                "fingerprint": semantic_fingerprint(program),
                "rules": [
                    {
                        "id": r.id,
                        "on": r.event,
                        "priority": r.priority,
                        "guard": render_formula(r.guard),
                        "then": r.action.describe(),
                    }
                    for r in program.rules
                ],
            }

            # 4. Verify Sunday ₹5001 conflict and Sharma exception.
            def _verify_conflict() -> tuple[Analysis, Conflict]:
                analysis = analyze(program)
                conflict = _verify_baseline(program, analysis)
                return analysis, conflict

            baseline_analysis, conflict = run_stage("verify_conflict", _verify_conflict)
            stages[-1]["details"] = {
                "conflict": conflict.to_dict(),
                "explanation": explain_conflict(program, conflict),
                "sharma_exception_verified": True,
                "dead_rules": len(baseline_analysis.dead_rules),
            }

            # 5. Synthesize clarification question (always synthetic Bulbul).
            question = clarification_question(program, conflict, args.lang)

            def _tts_clarification() -> int:
                wav = tracker.synthesize(
                    question,
                    language_code=args.tts_lang,
                    speaker=args.speaker,
                    model=args.tts_model,
                )
                out = tmp / "synthetic_clarification.wav"
                out.write_bytes(wav)
                return len(wav)

            clar_bytes = run_stage("tts_clarification", _tts_clarification)
            stages[-1]["details"] = {
                "source": "synthetic_bulbul",
                "text": question,
                "bytes": clar_bytes,
            }

            # 6. Answer audio (synthetic Bulbul or user-supplied file).
            if answer_synthetic:
                def _tts_answer() -> int:
                    wav = tracker.synthesize(
                        args.answer_text,
                        language_code=args.tts_lang,
                        speaker=args.speaker,
                        model=args.tts_model,
                    )
                    out = tmp / "synthetic_answer.wav"
                    out.write_bytes(wav)
                    return len(wav)

                answer_bytes = run_stage("tts_answer", _tts_answer)
                active_answer_audio = tmp / "synthetic_answer.wav"
                stages[-1]["details"] = {"source": "synthetic_bulbul", "bytes": answer_bytes}
            else:
                active_answer_audio = answer_path  # type: ignore[assignment]
                skip_stage("tts_answer", "using user-supplied answer audio file")

            # 7. Transcribe clarification answer via Saaras.
            def _stt_answer() -> dict[str, Any]:
                resp = tracker.transcribe(
                    active_answer_audio,
                    language_code=args.stt_lang,
                    mode=args.stt_mode,
                    model=args.stt_model,
                )
                transcript = _require_transcript(resp, "answer")
                return {
                    "source": "synthetic_bulbul" if answer_synthetic else "user_supplied_file",
                    "transcript": transcript,
                    "language_code": resp.get("language_code"),
                    "request_id": resp.get("request_id"),
                }

            answer_info = run_stage("stt_answer", _stt_answer)
            stages[-1]["details"] = answer_info
            answer_transcript = answer_info["transcript"]

            # 8. Interpret transcribed answer and resolve conflict.
            def _interpret_resolve() -> tuple[Program, str, bool]:
                want_notify = interpret_answer(answer_transcript)
                expected_bool = args.expected_outcome == "notify"
                if want_notify is not expected_bool:
                    raise AcceptanceError(
                        f"interpreted answer {answer_transcript!r} as notify={want_notify}, "
                        f"expected notify={expected_bool} ({args.expected_outcome})"
                    )
                resolved_prog, preferred = resolve_from_answer(program, conflict, answer_transcript)
                return resolved_prog, preferred, want_notify

            resolved, preferred_rule, want_notify = run_stage("interpret_and_resolve", _interpret_resolve)
            stages[-1]["details"] = {
                "interpreted_notify": want_notify,
                "preferred_rule": preferred_rule,
                "resolved_fingerprint": semantic_fingerprint(resolved),
            }

            # 9. Re-verify resolved program.
            def _reverify() -> Analysis:
                res_analysis = analyze(resolved)
                if not res_analysis.ok:
                    raise AcceptanceError(
                        f"resolved program failed verification: "
                        f"conflicts={len(res_analysis.conflicts)}, dead={len(res_analysis.dead_rules)}"
                    )
                return res_analysis

            resolved_analysis = run_stage("reverify", _reverify)
            stages[-1]["details"] = {
                "ok": resolved_analysis.ok,
                "conflicts": len(resolved_analysis.conflicts),
                "dead_rules": len(resolved_analysis.dead_rules),
                "overridden_rules": len(resolved_analysis.overridden_rules),
            }

            # 10. Dry-run outcome assertions (zero side effects).
            def _dry_run() -> list[dict[str, Any]]:
                executor = Executor(dispatcher=None, check_conflicts=True)
                outcomes: list[dict[str, Any]] = []
                for spec in _expected_scenarios(args.expected_outcome):
                    receipt = executor.execute(
                        resolved,
                        "balance_updated",
                        spec.state,
                        dry_run=True,
                    )
                    if not receipt.dry_run:
                        raise AcceptanceError(f"{spec.scenario}: receipt did not record dry_run=True")
                    actual_notify = receipt.effects.get("notify_owner")
                    actual_actions = [dict(a) for a in receipt.actions]
                    if actual_notify is not spec.expected_notify:
                        raise AcceptanceError(
                            f"{spec.scenario}: expected notify_owner={spec.expected_notify!r}, got {actual_notify!r}"
                        )
                    if actual_actions != spec.expected_actions:
                        raise AcceptanceError(
                            f"{spec.scenario}: expected actions={spec.expected_actions!r}, got {actual_actions!r}"
                        )
                    outcomes.append(
                        {
                            "scenario": spec.scenario,
                            "notify_owner": actual_notify,
                            "actions": actual_actions,
                            "receipt_id": receipt.receipt_id,
                            "explanation": explain_receipt(resolved, receipt),
                        }
                    )
                if executor.audit_log:
                    raise AcceptanceError("dry run unexpectedly appended to Executor.audit_log")
                return outcomes

            dry_run_outcomes = run_stage("dry_run", _dry_run)
            stages[-1]["details"] = {"scenarios": dry_run_outcomes}

        report["ok"] = True
        return 0, report
    except (SarvamError, ClarificationError, AcceptanceError, ValueError, OSError) as exc:
        if report["failed_stage"] is None:
            report["failed_stage"] = "setup"
            report["error"] = _redact(f"{type(exc).__name__}: {exc}", secret)
        return 1, report
    finally:
        report["call_budget"]["used"] = tracker.used()
        report["total_elapsed_ms"] = round((time.perf_counter() - started_all) * 1000.0, 1)


def main(
    argv: list[str] | None = None,
    *,
    client_factory: Callable[[], Any] = SarvamClient,
) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except (ValueError, OSError):
                pass

    parser = build_parser()
    args = parser.parse_args(argv)

    # Validate any user-supplied input paths before checking API keys or making calls.
    try:
        _validate_input_paths(args.rule_audio, args.answer_audio)
    except AcceptanceError as exc:
        msg = _redact(f"{type(exc).__name__}: {exc}", os.environ.get("SARVAM_API_KEY"))
        print(f"FAILED [input_validation]: {msg}", file=sys.stderr)
        print(
            json.dumps(
                {
                    "ok": False,
                    "failed_stage": "input_validation",
                    "error": msg,
                    "stages": [],
                    "call_budget": {"planned": None, "used": {"tts": 0, "stt": 0, "chat": 0, "total": 0}, "retries": 0},
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 1

    try:
        client = client_factory()
    except MissingAPIKeyError as exc:
        print(f"SKIPPED: {_redact(str(exc), os.environ.get('SARVAM_API_KEY'))}", file=sys.stderr)
        return 2

    secret = os.environ.get("SARVAM_API_KEY") or getattr(client, "_api_key", None)
    code, report = run_acceptance(args, client=client, secret_to_redact=secret)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if code != 0:
        print(
            f"FAILED [{report['failed_stage']}]: {report['error']}",
            file=sys.stderr,
        )
    return code


if __name__ == "__main__":
    raise SystemExit(main())
