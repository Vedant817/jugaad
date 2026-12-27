"""Create (or dry-run validate) JUGAAD's Managed Agents morning-review agent + schedule.

Requires ``SARVAM_API_KEY`` for live mode; exits 2 with ZERO network calls when unset.
Defaults to ``--dry-run`` (prints validated payloads, never mutates remote state).
Use ``--apply`` only when intentionally provisioning against ``chat.sarvamclaw.sarvam.ai``.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from jugaad.managed_agents import (
    DEFAULT_MANAGED_AGENTS_BASE_URL,
    ManagedAgentsClient,
    ManagedAgentsError,
    MissingManagedAgentsKeyError,
    build_jugaad_managed_agent_payload,
    validate_schedule_safety,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SCHEDULE_PATH = REPO_ROOT / "examples" / "managed-agents" / "schedule.morning-review.json"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base-url", default=DEFAULT_MANAGED_AGENTS_BASE_URL)
    parser.add_argument("--jugaad-url", default="https://jugaad-eight.vercel.app")
    parser.add_argument("--schedule", default=str(DEFAULT_SCHEDULE_PATH))
    parser.add_argument("--agent-id", default=None, help="Existing agent ID to attach schedule to")
    parser.add_argument("--channel-id", default=None, help="Web channel ID for deliveryTarget")
    parser.add_argument("--pause-after-create", action="store_true", help="Immediately pause newly created schedule")
    parser.add_argument("--apply", action="store_true", help="Send live POST requests (requires SARVAM_API_KEY)")
    args = parser.parse_args(argv)

    agent_payload = build_jugaad_managed_agent_payload(jugaad_base_url=args.jugaad_url)
    schedule_payload = json.loads(Path(args.schedule).read_text(encoding="utf-8"))
    if args.agent_id:
        schedule_payload["agentId"] = args.agent_id
    if args.channel_id:
        schedule_payload["channelId"] = args.channel_id
    validate_schedule_safety(schedule_payload)

    if not args.apply:
        print(json.dumps({
            "mode": "dry_run",
            "base_url": args.base_url,
            "agent_payload": agent_payload,
            "schedule_payload": schedule_payload,
            "status": "UNVERIFIED — dry-run only; pass --apply with SARVAM_API_KEY to provision",
        }, indent=2, ensure_ascii=False))
        return 0

    if not os.environ.get("SARVAM_API_KEY"):
        print(json.dumps({"ok": False, "error": "SARVAM_API_KEY is unset; no network calls made"}), file=sys.stderr)
        return 2

    try:
        client = ManagedAgentsClient(base_url=args.base_url)
        created_agent = None
        agent_id = args.agent_id
        if not agent_id:
            created_agent = client.create_agent(agent_payload)
            agent_id = created_agent.get("id") or created_agent.get("agentId")
        if not agent_id or not args.channel_id:
            print(json.dumps({
                "ok": True,
                "created_agent": created_agent,
                "note": "Provide --agent-id and --channel-id to create the schedule.",
            }, indent=2, ensure_ascii=False))
            return 0
        schedule_payload["agentId"] = agent_id
        schedule_payload["channelId"] = args.channel_id
        created_schedule = client.create_schedule(schedule_payload)
        paused = None
        cron_id = created_schedule.get("id") or created_schedule.get("cronId")
        if args.pause_after_create and cron_id:
            paused = client.pause_schedule(str(cron_id))
        print(json.dumps({
            "ok": True,
            "created_agent": created_agent,
            "created_schedule": created_schedule,
            "paused": paused,
        }, indent=2, ensure_ascii=False))
        return 0
    except MissingManagedAgentsKeyError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}), file=sys.stderr)
        return 2
    except ManagedAgentsError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
