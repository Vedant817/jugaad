"""Command-line entry point: ``python -m jugaad.cli`` / ``jugaad``."""
from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from .demo import render_demo, run_demo
from .explanation import explain_diff, render_formula
from .fixtures import list_sessions, load_schema, load_session
from .ir import semantic_fingerprint
from .parsers import compile_session
from .verifier import analyze, semantic_diff


def _print_json(payload: Any) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def cmd_demo(args: argparse.Namespace) -> int:
    report = run_demo()
    if args.json:
        _print_json(report)
    else:
        print(render_demo(report))
    return 0


def cmd_sessions(args: argparse.Namespace) -> int:
    for name in list_sessions():
        session = load_session(name)
        print(f"{name:<28} {session['language']:<8} {session.get('description', '')}")
    return 0


def cmd_ir(args: argparse.Namespace) -> int:
    program = compile_session(args.session).program
    payload = {
        "session": args.session,
        "fingerprint": semantic_fingerprint(program),
        "rules": [
            {
                **rule.to_dict(),
                "guard_text": render_formula(rule.guard),
            }
            for rule in program.rules
        ],
    }
    _print_json(payload)
    return 0


def cmd_analyze(args: argparse.Namespace) -> int:
    program = compile_session(args.session).program
    report = analyze(program)
    payload = {
        "session": args.session,
        "fingerprint": semantic_fingerprint(program),
        "analysis": report.to_dict(),
    }
    _print_json(payload)
    return 0


def cmd_diff(args: argparse.Namespace) -> int:
    schema = load_schema()
    old = compile_session(args.old, schema).program
    new = compile_session(args.new, schema).program
    report = semantic_diff(old, new)
    payload = {
        "old": args.old,
        "new": args.new,
        "report": report.to_dict(),
        "explanations": [explain_diff(item) for item in report.differences],
    }
    _print_json(payload)
    return 0


def cmd_serve(args: argparse.Namespace) -> int:
    from .service import serve

    serve(host=args.host, port=args.port, db_path=args.db)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="jugaad", description="Spoken-language compiler and verifier for everyday rules.")
    sub = parser.add_subparsers(dest="command", required=True)

    demo = sub.add_parser("demo", help="run the full end-to-end demo")
    demo.add_argument("--json", action="store_true", help="emit the structured report as JSON")
    demo.set_defaults(func=cmd_demo)

    sessions = sub.add_parser("sessions", help="list fixture sessions")
    sessions.set_defaults(func=cmd_sessions)

    ir = sub.add_parser("ir", help="compile a fixture session and print its canonical IR")
    ir.add_argument("session")
    ir.set_defaults(func=cmd_ir)

    analyze_cmd = sub.add_parser("analyze", help="compile and formally analyze a fixture session")
    analyze_cmd.add_argument("session")
    analyze_cmd.set_defaults(func=cmd_analyze)

    diff = sub.add_parser("diff", help="prove behavioural equivalence or produce a counterexample")
    diff.add_argument("old")
    diff.add_argument("new")
    diff.set_defaults(func=cmd_diff)

    serve_cmd = sub.add_parser("serve", help="start the HTTP service + demo UI (SQLite-backed)")
    serve_cmd.add_argument("--host", default="127.0.0.1")
    serve_cmd.add_argument("--port", type=int, default=8000)
    serve_cmd.add_argument("--db", default=None, help="SQLite path (default: $JUGAAD_DB or jugaad.db)")
    serve_cmd.set_defaults(func=cmd_serve)
    return parser


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except (ValueError, OSError):
                pass
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
