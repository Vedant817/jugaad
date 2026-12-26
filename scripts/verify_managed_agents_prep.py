"""Verify the Managed Agents morning-review prep bundle (offline, stdlib only).

Loads ``examples/managed-agents/schedule.morning-review.json`` and checks the
REST ``/v2/crons`` payload template is internally consistent and safe to
submit later: required fields present, cron sanity (5 fields), timezone,
overlap policy, runtime bound, documented placeholders still in place, and
the draft-only prompt invariants. No network is used and nothing is created
or run; a prep-valid bundle still prints ``EXECUTION: UNVERIFIED``.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SCHEDULE_PATH = REPO_ROOT / "examples" / "managed-agents" / "schedule.morning-review.json"

REQUIRED_FIELDS = (
    "name",
    "agentId",
    "channelId",
    "scheduleSpec",
    "timezone",
    "promptTemplate",
    "deliveryTarget",
    "overlapPolicy",
    "maxRuntimeSec",
)

EXPECTED_NAME = "JUGAAD morning ledger review"
EXPECTED_SCHEDULE_SPEC = "0 9 * * 1-5"
EXPECTED_TIMEZONE = "Asia/Kolkata"
EXPECTED_OVERLAP_POLICY = "skip"
EXPECTED_DELIVERY_TARGET = {"channel": "web", "address": "default"}
AGENT_ID_PLACEHOLDER = "<AGENT_ID>"
CHANNEL_ID_PLACEHOLDER = "<CHANNEL_ID>"
MIN_RUNTIME_SEC = 10
MAX_RUNTIME_SEC = 3600
MAX_PROMPT_CHARS = 2000

# Five cron fields; each field may only use digits and cron operators.
CRON_RE = re.compile(r"[\d\*,\-/]+(?:\s+[\d\*,\-/]+){4}")

# Substrings (matched case-insensitively) the prompt must keep: dry-run only,
# never non-dry / never send, and the owner-approval stop line.
PROMPT_INVARIANTS = (
    "dry",
    "never",
    "compile-and-verify",
    "never send",
    "cannot ask for approval",
    "owner approval required before any send",
)


def load_schedule(path: str | Path | None = None) -> dict[str, Any]:
    """Load the schedule payload template from JSON."""
    target = Path(path) if path is not None else DEFAULT_SCHEDULE_PATH
    data = json.loads(target.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("schedule payload must be a JSON object")
    return data


def validate_schedule(schedule: Any) -> list[str]:
    """Return a list of prep violations in a schedule payload (empty when valid)."""
    errors: list[str] = []
    if not isinstance(schedule, dict):
        return ["schedule payload must be a JSON object"]

    for field in REQUIRED_FIELDS:
        if field not in schedule:
            errors.append(f"missing required field {field!r}")

    if schedule.get("name") != EXPECTED_NAME:
        errors.append(f"name must be {EXPECTED_NAME!r}, got {schedule.get('name')!r}")

    if schedule.get("agentId") != AGENT_ID_PLACEHOLDER:
        errors.append(
            f"agentId must be the documented placeholder {AGENT_ID_PLACEHOLDER!r}, "
            f"got {schedule.get('agentId')!r}"
        )
    if schedule.get("channelId") != CHANNEL_ID_PLACEHOLDER:
        errors.append(
            f"channelId must be the documented placeholder {CHANNEL_ID_PLACEHOLDER!r}, "
            f"got {schedule.get('channelId')!r}"
        )

    spec_text = schedule.get("scheduleSpec")
    if not isinstance(spec_text, str) or CRON_RE.fullmatch(spec_text.strip()) is None:
        errors.append(f"scheduleSpec must be a 5-field cron expression, got {spec_text!r}")
    elif spec_text != EXPECTED_SCHEDULE_SPEC:
        errors.append(f"scheduleSpec must be {EXPECTED_SCHEDULE_SPEC!r}, got {spec_text!r}")

    if schedule.get("timezone") != EXPECTED_TIMEZONE:
        errors.append(f"timezone must be {EXPECTED_TIMEZONE!r}, got {schedule.get('timezone')!r}")

    if schedule.get("overlapPolicy") != EXPECTED_OVERLAP_POLICY:
        errors.append(
            f"overlapPolicy must be {EXPECTED_OVERLAP_POLICY!r}, got {schedule.get('overlapPolicy')!r}"
        )

    runtime = schedule.get("maxRuntimeSec")
    if isinstance(runtime, bool) or not isinstance(runtime, int):
        errors.append(f"maxRuntimeSec must be an integer, got {runtime!r}")
    elif not (MIN_RUNTIME_SEC <= runtime <= MAX_RUNTIME_SEC):
        errors.append(
            f"maxRuntimeSec must be between {MIN_RUNTIME_SEC} and {MAX_RUNTIME_SEC}, got {runtime!r}"
        )

    if schedule.get("deliveryTarget") != EXPECTED_DELIVERY_TARGET:
        errors.append(
            f"deliveryTarget must be {EXPECTED_DELIVERY_TARGET!r}, got {schedule.get('deliveryTarget')!r}"
        )

    prompt = schedule.get("promptTemplate")
    if not isinstance(prompt, str) or not prompt.strip():
        errors.append("promptTemplate must be a non-empty string")
    else:
        if len(prompt) >= MAX_PROMPT_CHARS:
            errors.append(
                f"promptTemplate must be under {MAX_PROMPT_CHARS} chars, got {len(prompt)}"
            )
        lowered = prompt.lower()
        for invariant in PROMPT_INVARIANTS:
            if invariant not in lowered:
                errors.append(f"promptTemplate is missing safety invariant {invariant!r}")
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--schedule",
        default=None,
        help="schedule JSON path (default: examples/managed-agents/schedule.morning-review.json)",
    )
    args = parser.parse_args(argv)

    try:
        schedule = load_schedule(args.schedule)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        summary: dict[str, Any] = {"ok": False, "errors": [f"could not load schedule: {exc}"]}
        print(json.dumps(summary, ensure_ascii=False))
        print("EXECUTION: UNVERIFIED — prep validation only; no schedule was created or run")
        return 1

    errors = validate_schedule(schedule)
    summary = {
        "ok": not errors,
        "errors": errors,
        "schedule": {
            "name": schedule.get("name"),
            "scheduleSpec": schedule.get("scheduleSpec"),
            "timezone": schedule.get("timezone"),
            "overlapPolicy": schedule.get("overlapPolicy"),
            "maxRuntimeSec": schedule.get("maxRuntimeSec"),
            "agentId": schedule.get("agentId"),
            "channelId": schedule.get("channelId"),
            "promptTemplateChars": len(schedule.get("promptTemplate") or ""),
        },
    }
    print(json.dumps(summary, ensure_ascii=False))
    print("EXECUTION: UNVERIFIED — prep validation only; no schedule was created or run")
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
