"""Live Sarvam smoke test for JUGAAD. Requires SARVAM_API_KEY (not run in CI).

What it does
------------
1. Calls Sarvam 105B twice with JSON-schema structured outputs to turn two
   Hinglish utterances into candidate rules via ``SarvamParser``.
2. Compiles the candidates through the typed IR compiler and runs the Z3
   verifier (expects one Sunday conflict with a boundary witness).
3. With ``--audio FILE``: transcribes one audio file with Saaras v4 (codemix).
4. With ``--tts``: synthesizes a short spoken summary with Bulbul v4 Flash and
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

from jugaad.explanation import clarification_question, explain_conflict
from jugaad.fixtures import load_schema
from jugaad.ir import semantic_fingerprint
from jugaad.parsers import compile_utterances
from jugaad.sarvam import (
    DEFAULT_TTS_MODEL,
    MissingAPIKeyError,
    SarvamClient,
    SarvamError,
    SarvamParser,
)
from jugaad.verifier import analyze

UTTERANCES = (
    "Jab bhi kisi customer ka udhaar 5000 se zyada ho jaye, toh mujhe bata dena. Lekin Sharma ji ko exclude kar dena.",
    "Sunday ko kisi ke liye notification nahi chahiye.",
)


def _print_json(payload: object) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Live Sarvam smoke test for JUGAAD (needs SARVAM_API_KEY).")
    parser.add_argument("--audio", help="optional audio file to transcribe with Saaras v4")
    parser.add_argument("--tts", action="store_true", help="synthesize a short Hinglish summary WAV")
    parser.add_argument("--model", default=None, help="override the chat model (default: sarvam-105b)")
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
        if args.verbose:
            summary["raw_candidates"] = [
                {"utterance": item.utterance, "rules": list(item.rules)} for item in compilation.parse_results
            ]
    except (SarvamError, ValueError) as exc:
        print(f"FAILED: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1

    _print_json(summary)

    if args.tts:
        text = "Namaste. JUGAAD ne aapke niyam compile aur verify kar liye hain."
        try:
            audio = client.synthesize(text, language_code="hi-IN")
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
