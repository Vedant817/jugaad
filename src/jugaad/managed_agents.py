"""Sarvam Managed Agents (Cowork platform) REST API client and draft-only builders.

Follows docs.sarvam.ai Managed Agents REST specification (verified 2026-12-27):
- Base URL: ``https://chat.sarvamclaw.sarvam.ai``
- Required headers:
    ``Authorization: Bearer <SARVAM_API_KEY>``
    ``X-Panja-Origin: managed_agents``
    ``Content-Type: application/json`` (for request bodies)
- Root fields use ``camelCase``; nested ``settings`` keys use ``snake_case``.
- Agents: ``POST /v2/agents``, ``GET /v2/agents`` (offset paging: ``limit``/``offset``)
- Schedules (crons): ``POST /v2/crons``, ``GET /v2/crons``,
  ``GET/PATCH/DELETE /v2/crons/{cronId}``,
  ``POST /v1/crons/{cronId}/{pause|resume|trigger}``

Status honesty: this module is contract-tested offline with fake HTTP transports.
Live execution requires a Sarvam account and ``SARVAM_API_KEY`` and is UNVERIFIED
until exercised against ``chat.sarvamclaw.sarvam.ai``.

Safety invariants enforced locally before any HTTP request:
- Schedules must use ``overlapPolicy == "skip"`` so slow runs cannot stack duplicates.
- ``maxRuntimeSec`` must be an integer in ``[10, 3600]``.
- ``promptTemplate`` must require dry-run / draft-only behavior and forbid sending.
- The morning-review agent blueprint enables ``clarify`` and ``schedules`` only —
  never arbitrary ``sandbox`` / ``code_mode`` execution or send-capable tools.
"""
from __future__ import annotations

import json
import os
import re
from typing import Any, Callable, Mapping
from urllib import error, parse, request

DEFAULT_MANAGED_AGENTS_BASE_URL = "https://chat.sarvamclaw.sarvam.ai"
PANJA_ORIGIN_HEADER = "managed_agents"
DEFAULT_AGENT_MODEL = "deepseekv4.1-flash-1017"
MIN_RUNTIME_SEC = 10
MAX_RUNTIME_SEC = 3600
MAX_PROMPT_CHARS = 2000

_CRON_5_FIELD_RE = re.compile(r"[\d\*,\-/]+(?:\s+[\d\*,\-/]+){4}")
_DRAFT_REQUIRED_SUBSTRINGS = (
    "dry",
    "never send",
    "owner approval required before any send",
)


class ManagedAgentsError(RuntimeError):
    """Base error for Managed Agents REST calls or safety validation."""


class MissingManagedAgentsKeyError(ManagedAgentsError):
    """Raised when SARVAM_API_KEY is missing and a live call is attempted."""


class ManagedAgentsSafetyError(ManagedAgentsError):
    """Raised when an agent or schedule payload violates local safety invariants."""


def validate_schedule_safety(payload: Mapping[str, Any]) -> None:
    """Fail closed if a schedule payload could stack, run unbounded, or send."""
    for required in ("agentId", "channelId", "scheduleSpec", "promptTemplate", "overlapPolicy", "maxRuntimeSec"):
        if required not in payload:
            raise ManagedAgentsSafetyError(f"missing required schedule field {required!r}")

    spec = payload.get("scheduleSpec")
    if not isinstance(spec, str) or _CRON_5_FIELD_RE.fullmatch(spec.strip()) is None:
        raise ManagedAgentsSafetyError(f"scheduleSpec must be a 5-field cron expression, got {spec!r}")

    if payload.get("overlapPolicy") != "skip":
        raise ManagedAgentsSafetyError(
            f"overlapPolicy must be 'skip' to prevent duplicate morning drafts, got {payload.get('overlapPolicy')!r}"
        )

    runtime = payload.get("maxRuntimeSec")
    if isinstance(runtime, bool) or not isinstance(runtime, int) or not (MIN_RUNTIME_SEC <= runtime <= MAX_RUNTIME_SEC):
        raise ManagedAgentsSafetyError(
            f"maxRuntimeSec must be an int in [{MIN_RUNTIME_SEC}, {MAX_RUNTIME_SEC}], got {runtime!r}"
        )

    prompt = payload.get("promptTemplate")
    if not isinstance(prompt, str) or not prompt.strip():
        raise ManagedAgentsSafetyError("promptTemplate must be a non-empty string")
    if len(prompt) >= MAX_PROMPT_CHARS:
        raise ManagedAgentsSafetyError(f"promptTemplate must be under {MAX_PROMPT_CHARS} chars")
    lowered = prompt.lower()
    for token in _DRAFT_REQUIRED_SUBSTRINGS:
        if token not in lowered:
            raise ManagedAgentsSafetyError(f"promptTemplate missing safety invariant {token!r}")


def build_jugaad_managed_agent_payload(
    *,
    name: str = "jugaad-morning-ledger-review",
    jugaad_base_url: str = "https://jugaad-eight.vercel.app",
    model: str = DEFAULT_AGENT_MODEL,
) -> dict[str, Any]:
    """Build the ``POST /v2/agents`` payload for a draft-only morning-review agent.

    Root keys are ``camelCase`` and ``settings`` keys are ``snake_case`` per
    Sarvam Managed Agents REST conventions.
    """
    clean_base = jugaad_base_url.rstrip("/")
    return {
        "name": name,
        "instructions": (
            "You are JUGAAD's unattended morning credit-ledger review assistant. "
            f"Use only the read/dry-run HTTPS tools hosted at {clean_base} "
            "(jugaad_compile_and_verify and jugaad_execute_policy with dry_run=true ONLY). "
            "Never decide rule conflicts yourself, never run dry_run=false, and never send "
            "any message to customers. Group results into Notify / Suppress / No-match with "
            "one-line reasons citing balance, day, and threshold. End every draft with: "
            "Draft only — owner approval required before any send."
        ),
        "model": model,
        "settings": {
            "version": 1,
            "temperature": 0.2,
            "max_output_tokens": 2048,
            "builtin_tools": {
                "web_search": False,
                "sandbox": False,
                "code_mode": False,
                "todo": True,
                "schedules": True,
                "clarify": True,
                "subagents": False,
            },
        },
    }


def _safe_id(value: str, label: str) -> str:
    if not value or not isinstance(value, str) or "/" in value or ".." in value or value.strip() != value:
        raise ManagedAgentsError(f"invalid {label}: {value!r}")
    return parse.quote(value, safe="")


TransportFn = Callable[[str, str, Mapping[str, str], bytes | None, float], tuple[int, bytes]]


def _urllib_transport(
    method: str,
    url: str,
    headers: Mapping[str, str],
    body: bytes | None,
    timeout: float,
) -> tuple[int, bytes]:
    req = request.Request(url, data=body, headers=dict(headers), method=method)
    try:
        with request.urlopen(req, timeout=timeout) as resp:
            return int(resp.status), resp.read()
    except error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:400]
        raise ManagedAgentsError(f"Managed Agents HTTP {exc.code}: {detail}") from exc
    except error.URLError as exc:
        raise ManagedAgentsError(f"Managed Agents network error: {exc.reason}") from exc


class ManagedAgentsClient:
    """Stdlib REST client for Sarvam Managed Agents (``chat.sarvamclaw.sarvam.ai``)."""

    def __init__(
        self,
        api_key: str | None = None,
        *,
        base_url: str = DEFAULT_MANAGED_AGENTS_BASE_URL,
        timeout: float = 30.0,
        transport: TransportFn | None = None,
    ):
        resolved = api_key if api_key is not None else os.environ.get("SARVAM_API_KEY", "")
        if not resolved or not resolved.strip():
            raise MissingManagedAgentsKeyError(
                "SARVAM_API_KEY is not set; Managed Agents calls require a key"
            )
        self._api_key = resolved.strip()
        self.base_url = base_url.rstrip("/")
        self.timeout = float(timeout)
        self._transport: TransportFn = transport or _urllib_transport

    def _headers(self, *, has_body: bool) -> dict[str, str]:
        hdrs = {
            "Authorization": f"Bearer {self._api_key}",
            "X-Panja-Origin": PANJA_ORIGIN_HEADER,
            "Accept": "application/json",
        }
        if has_body:
            hdrs["Content-Type"] = "application/json"
        return hdrs

    def _request_json(
        self,
        method: str,
        path: str,
        payload: Mapping[str, Any] | None = None,
        query: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        url = f"{self.base_url}{path}"
        if query:
            filtered = {k: str(v) for k, v in query.items() if v is not None}
            if filtered:
                url = f"{url}?{parse.urlencode(filtered)}"
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
        status, raw = self._transport(method, url, self._headers(has_body=body is not None), body, self.timeout)
        if not (200 <= status < 300):
            raise ManagedAgentsError(f"Managed Agents HTTP {status} for {method} {path}")
        if not raw:
            return {"ok": True, "status": status}
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ManagedAgentsError(f"invalid JSON from {method} {path}: {exc}") from exc
        if not isinstance(data, dict):
            return {"data": data}
        return data

    # -- Agents (/v2/agents) ------------------------------------------------

    def list_agents(self, *, limit: int = 20, offset: int = 0) -> dict[str, Any]:
        return self._request_json("GET", "/v2/agents", query={"limit": int(limit), "offset": int(offset)})

    def create_agent(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        if not isinstance(payload.get("name"), str) or not payload["name"].strip():
            raise ManagedAgentsSafetyError("agent payload requires non-empty 'name'")
        if not isinstance(payload.get("instructions"), str) or not payload["instructions"].strip():
            raise ManagedAgentsSafetyError("agent payload requires non-empty 'instructions'")
        settings = payload.get("settings")
        if isinstance(settings, Mapping):
            tools = settings.get("builtin_tools")
            if isinstance(tools, Mapping) and (tools.get("sandbox") or tools.get("code_mode")):
                raise ManagedAgentsSafetyError(
                    "morning-review agent must not enable sandbox or code_mode"
                )
        return self._request_json("POST", "/v2/agents", payload=payload)

    # -- Schedules / Crons (/v2/crons & /v1/crons/{id}/*) -------------------

    def list_schedules(self, *, limit: int = 20, offset: int = 0) -> dict[str, Any]:
        return self._request_json("GET", "/v2/crons", query={"limit": int(limit), "offset": int(offset)})

    def get_schedule(self, cron_id: str) -> dict[str, Any]:
        return self._request_json("GET", f"/v2/crons/{_safe_id(cron_id, 'cron_id')}")

    def create_schedule(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        validate_schedule_safety(payload)
        return self._request_json("POST", "/v2/crons", payload=payload)

    def update_schedule(self, cron_id: str, patch: Mapping[str, Any]) -> dict[str, Any]:
        if "overlapPolicy" in patch and patch["overlapPolicy"] != "skip":
            raise ManagedAgentsSafetyError("cannot change overlapPolicy away from 'skip'")
        if "maxRuntimeSec" in patch:
            rt = patch["maxRuntimeSec"]
            if isinstance(rt, bool) or not isinstance(rt, int) or not (MIN_RUNTIME_SEC <= rt <= MAX_RUNTIME_SEC):
                raise ManagedAgentsSafetyError(f"maxRuntimeSec must be in [{MIN_RUNTIME_SEC}, {MAX_RUNTIME_SEC}]")
        if "promptTemplate" in patch:
            lowered = str(patch["promptTemplate"]).lower()
            for token in _DRAFT_REQUIRED_SUBSTRINGS:
                if token not in lowered:
                    raise ManagedAgentsSafetyError(f"promptTemplate missing safety invariant {token!r}")
        return self._request_json("PATCH", f"/v2/crons/{_safe_id(cron_id, 'cron_id')}", payload=patch)

    def delete_schedule(self, cron_id: str) -> dict[str, Any]:
        return self._request_json("DELETE", f"/v2/crons/{_safe_id(cron_id, 'cron_id')}")

    def pause_schedule(self, cron_id: str) -> dict[str, Any]:
        return self._request_json("POST", f"/v1/crons/{_safe_id(cron_id, 'cron_id')}/pause")

    def resume_schedule(self, cron_id: str) -> dict[str, Any]:
        return self._request_json("POST", f"/v1/crons/{_safe_id(cron_id, 'cron_id')}/resume")

    def trigger_schedule(self, cron_id: str) -> dict[str, Any]:
        return self._request_json("POST", f"/v1/crons/{_safe_id(cron_id, 'cron_id')}/trigger")
