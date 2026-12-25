"""Live Sarvam smoke test for JUGAAD. Requires SARVAM_API_KEY (not run in CI).

What it does
------------
1. Calls the chat model (default sarvam-105b-conversations; override with
   --model) twice with JSON-schema structured outputs to turn two Hinglish
   utterances into candidate rules via ``SarvamParser``.
2. Compiles the candidates through the typed IR compiler and runs the Z3
   verifier. Expects exactly one Sunday conflict (balance_updated /
   notify_owner, opposing notify/suppress values, witness context.day
   "sunday"); exits nonzero when that conflict is absent or different,
   even though parsing succeeded.
3. Additionally requires the parsed program to be semantically equivalent
   to the hinglish_session fixture (semantic diff after resolving the
   Sunday conflict the same way in both programs); exits nonzero on any
   behavioural difference such as a dropped exclusion, an inclusive
   boundary, or a fabricated guard.
4. With ``--audio FILE``: transcribes one audio file with Saaras v4 (codemix).
5. With ``--tts``: synthesizes a short spoken summary with Bulbul v4 Flash and
   writes ``live_smoke_summary.wav``.

This script exists so the unverified-in-repo live path can be checked on day 1
of the hackathon. It is deliberately explicit about every network call and
prints raw model candidates so failures are debuggable.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Mapping

from jugaad.compiler import compile_program
from jugaad.explanation import clarification_question, explain_conflict
from jugaad.fixtures import load_schema, load_session
from jugaad.ir import semantic_fingerprint
from jugaad.parsers import compile_utterances
from jugaad.sarvam import (
    DEFAULT_CHAT_MODEL,
    DEFAULT_TTS_MODEL,
    MissingAPIKeyError,
    SarvamClient,
    SarvamError,
    SarvamParser,
    SarvamTimeoutError,
)
from jugaad.verifier import analyze, resolve_conflict, semantic_diff

UTTERANCES = (
    "Jab bhi kisi customer ka udhaar 5000 se zyada ho jaye, toh mujhe bata dena. Lekin Sharma ji ko exclude kar dena.",
    "Sunday ko kisi ke liye notification nahi chahiye.",
)

# The two utterances above are intended to produce exactly this conflict:
# the balance rule notifies the owner, the Sunday rule suppresses that
# notification, and both guards hold together only on a Sunday witness.
EXPECTED_CONFLICT_EVENT = "balance_updated"
EXPECTED_CONFLICT_EFFECT = "notify_owner"
EXPECTED_CONFLICT_DAY = "sunday"


def _is_intended_sunday_conflict(conflict: object) -> bool:
    witness = getattr(conflict, "witness", None)
    if not isinstance(witness, Mapping):
        return False
    context = witness.get("context")
    if not isinstance(context, Mapping):
        return False
    values = {getattr(conflict, "value_a", None), getattr(conflict, "value_b", None)}
    return (
        getattr(conflict, "event", None) == EXPECTED_CONFLICT_EVENT
        and getattr(conflict, "effect_key", None) == EXPECTED_CONFLICT_EFFECT
        and values == {True, False}
        and context.get("day") == EXPECTED_CONFLICT_DAY
    )


def has_intended_sunday_conflict(report: object) -> bool:
    """True only when the analysis holds exactly the one intended Sunday conflict."""
    conflicts = getattr(report, "conflicts", None) or ()
    return len(conflicts) == 1 and _is_intended_sunday_conflict(conflicts[0])


def _expected_fixture_program(schema):
    session = load_session("hinglish_session")
    return compile_program({"rules": session["rules"]}, schema)


def _resolve_sunday_suppress_wins(program, report):
    """Resolve the intended Sunday conflict with suppression winning."""
    conflict = next((c for c in report.conflicts if _is_intended_sunday_conflict(c)), None)
    if conflict is None:
        raise ValueError("no intended Sunday conflict to resolve")
    winner = conflict.rule_a if conflict.value_a is False else conflict.rule_b
    loser = conflict.rule_b if winner == conflict.rule_a else conflict.rule_a
    return resolve_conflict(program, winner, loser)


def matches_expected_fixture_semantics(program, report, schema) -> tuple[bool, dict | None]:
    """Semantic equivalence of ``program`` to the hinglish_session fixture.

    Both programs carry the intended Sunday conflict, which semantic_diff
    refuses, so resolve that conflict the same way (Sunday suppression
    wins) in both first. This catches behavioural drift a Sunday-witness
    check alone misses: a dropped name exclusion, ">=" instead of ">", or
    a fabricated guard on the universal Sunday rule. Any failure to
    resolve or diff counts as not equivalent.
    """
    try:
        expected = _expected_fixture_program(schema)
        resolved_program = _resolve_sunday_suppress_wins(program, report)
        resolved_expected = _resolve_sunday_suppress_wins(expected, analyze(expected))
        diff = semantic_diff(resolved_program, resolved_expected)
    except (ValueError, TypeError, KeyError, RuntimeError, OSError):
        return False, None
    return diff.equivalent, diff.to_dict()


def _print_json(payload: object) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Live Sarvam smoke test for JUGAAD (needs SARVAM_API_KEY).")
    parser.add_argument("--audio", help="optional audio file to transcribe with Saaras v4")
    parser.add_argument("--tts", action="store_true", help="synthesize a short Hinglish summary WAV")
    parser.add_argument("--model", default=None, help=f"override the chat model (default: {DEFAULT_CHAT_MODEL})")
    parser.add_argument("--out-dir", default=".", help="where to write TTS output (default: current directory)")
    parser.add_argument("--verbose", action="store_true", help="print raw candidates before compiling")
    args = parser.parse_args(argv)

    try:
        client = SarvamClient()
    except MissingAPIKeyError as exc:
        print(f"SKIPPED: {exc}", file=sys.stderr)
        return 2

    schema = load_schema()
    parser_impl = SarvamParser(client, model=args.model) if args.model else SarvamParser(client)
    summary: dict[str, object] = {"parser": parser_impl.name, "utterances": list(UTTERANCES)}

    try:
        if args.audio:
            stt = client.transcribe(args.audio)
            summary["transcript"] = {
                "transcript": stt.get("transcript"),
                "language_code": stt.get("language_code"),
                "request_id": stt.get("request_id"),
            }

        compilation = compile_utterances(list(UTTERANCES), schema, parser=parser_impl, lang_hint="hi-Latn")
        program = compilation.program
        report = analyze(program)
        summary["rules"] = [rule.to_dict() for rule in program.rules]
        summary["fingerprint"] = semantic_fingerprint(program)
        summary["analysis"] = report.to_dict()
        if report.conflicts:
            conflict = report.conflicts[0]
            summary["first_conflict_explanation"] = explain_conflict(program, conflict)
            summary["clarification_hi_latn"] = clarification_question(program, conflict, "hi-Latn")
        equivalent, diff = matches_expected_fixture_semantics(program, report, schema)
        summary["semantic_equivalent_to_hinglish_fixture"] = equivalent
        if diff is not None:
            summary["semantic_diff_vs_hinglish_fixture"] = diff
        if args.verbose:
            summary["raw_candidates"] = [
                {"utterance": item.utterance, "rules": list(item.rules)} for item in compilation.parse_results
            ]
    except SarvamTimeoutError as exc:
        print(f"FAILED: {exc}", file=sys.stderr)
        return 1
    except TimeoutError:
        # A bare urllib timeout that escaped client wrapping: report no
        # exception text, so nothing request- or credential-shaped can leak.
        print("FAILED: Sarvam request timed out", file=sys.stderr)
        return 1
    except (SarvamError, ValueError) as exc:
        print(f"FAILED: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1

    _print_json(summary)

    if not has_intended_sunday_conflict(report):
        print(
            "FAILED: expected exactly one Sunday conflict "
            f"({EXPECTED_CONFLICT_EVENT} / {EXPECTED_CONFLICT_EFFECT}, "
            f"witness context.day='{EXPECTED_CONFLICT_DAY}'); "
            "absent or different conflict found",
            file=sys.stderr,
        )
        return 1

    if not summary.get("semantic_equivalent_to_hinglish_fixture"):
        print(
            "FAILED: parsed rules are not semantically equivalent to the "
            "hinglish_session fixture (see semantic_diff_vs_hinglish_fixture)",
            file=sys.stderr,
        )
        return 1

    if args.tts:
        text = "Namaste. JUGAAD ne aapke niyam compile aur verify kar liye hain."
        try:
            audio = client.synthesize(text, language_code="hi-IN")
        except SarvamTimeoutError as exc:
            print(f"TTS FAILED: {exc}", file=sys.stderr)
            return 1
        except TimeoutError:
            print("TTS FAILED: Sarvam request timed out", file=sys.stderr)
            return 1
        except (SarvamError, ValueError) as exc:
            print(f"TTS FAILED: {type(exc).__name__}: {exc}", file=sys.stderr)
            return 1
        out_path = Path(args.out_dir) / "live_smoke_summary.wav"
        out_path.write_bytes(audio)
        print(f"Wrote {len(audio)} bytes to {out_path}", file=sys.stderr)

    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main())
