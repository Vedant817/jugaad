"""Timed test runner splitting fast offline unit tests from slow browser/video suites.

Each test module runs in its own isolated subprocess with a hard timeout so a
single hung browser or Z3 call fails fast instead of stalling the whole suite,
and native Z3 context teardown is verified clean (exit code 0, no crash).
"""
from __future__ import annotations

import argparse
import pathlib
import subprocess
import sys
import time

# Modules that spawn headless Chromium / ffmpeg and belong to the slow suite.
SLOW_MODULES = frozenset({
    "test_browser_voice_check",
    "test_record_demo",
})


def discover_modules(suite: str) -> list[str]:
    tests_dir = pathlib.Path(__file__).resolve().parents[1] / "tests"
    all_stems = sorted(p.stem for p in tests_dir.glob("test_*.py"))
    if suite == "fast":
        return [f"tests.{s}" for s in all_stems if s not in SLOW_MODULES]
    if suite == "slow":
        return [f"tests.{s}" for s in all_stems if s in SLOW_MODULES]
    return [f"tests.{s}" for s in all_stems]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run JUGAAD tests with per-file timeouts and timings.")
    parser.add_argument("--suite", choices=("fast", "slow", "all"), default="fast")
    parser.add_argument("--timeout", type=float, default=None, help="per-module timeout in seconds")
    args = parser.parse_args(argv)

    timeout = args.timeout if args.timeout is not None else (60.0 if args.suite == "fast" else 120.0)
    modules = discover_modules(args.suite)
    if not modules:
        print(f"No test modules found for suite={args.suite!r}", file=sys.stderr)
        return 2

    started = time.perf_counter()
    failures: list[str] = []
    for mod in modules:
        t0 = time.perf_counter()
        try:
            proc = subprocess.run(
                [sys.executable, "-m", "unittest", mod],
                capture_output=True,
                text=True,
                timeout=timeout,
            )
            dt = time.perf_counter() - t0
            lines = [line for line in (proc.stderr or "").splitlines() if line.strip()]
            summary = lines[-1] if lines else ""
            status = "OK" if proc.returncode == 0 else f"FAIL(exit={proc.returncode})"
            print(f"{mod:<32} {status:<16} {dt:6.2f}s  {summary}")
            if proc.returncode != 0:
                failures.append(mod)
                for line in lines[-25:]:
                    print(f"  {line}", file=sys.stderr)
        except subprocess.TimeoutExpired:
            dt = time.perf_counter() - t0
            print(f"{mod:<32} TIMEOUT          {dt:6.2f}s  exceeded {timeout:g}s")
            failures.append(mod)

    elapsed = time.perf_counter() - started
    print(f"SUITE {args.suite}: {len(modules) - len(failures)}/{len(modules)} modules passed in {elapsed:.2f}s")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
