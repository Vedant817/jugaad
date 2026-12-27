"""Sarvam Voice Agents (Samvaad) HTTPS API tool schema, webhook auth, and blueprint."""
from __future__ import annotations

import hashlib
import hmac
import time
from typing import Any

OPENAPI_VERSION = "3.1.0"
SAMVAAD_SIGNATURE_HEADER = "Sarvam-Signature"
SAMVAAD_TIMESTAMP_HEADER = "Sarvam-Timestamp"
DEFAULT_MAX_SIGNATURE_SKEW_SEC = 300


def compute_samvaad_signature(raw_body: bytes | str, timestamp: str, secret: str) -> str:
    """Compute Sarvam Voice Agents HMAC-SHA256 webhook signature.

    Per docs.sarvam.ai webhook verification guide: HMAC-SHA256 over
    ``{timestamp}.{raw_body}`` keyed by the ``whsec_`` signing secret.
    """
    body_text = raw_body.decode("utf-8") if isinstance(raw_body, (bytes, bytearray)) else str(raw_body)
    signed = f"{timestamp}.{body_text}".encode("utf-8")
    return hmac.new(secret.encode("utf-8"), signed, hashlib.sha256).hexdigest()


def verify_samvaad_signature(
    raw_body: bytes | str,
    timestamp: str | None,
    signature: str | None,
    secret: str,
    *,
    now: float | None = None,
    max_skew_seconds: int = DEFAULT_MAX_SIGNATURE_SKEW_SEC,
) -> tuple[bool, str]:
    """Verify ``Sarvam-Signature`` + ``Sarvam-Timestamp`` fail-closed.

    Returns ``(ok, reason)``. Accepts raw hex or ``sha256=<hex>`` header formats.
    """
    if not secret:
        return False, "webhook secret not configured"
    if not timestamp or not signature:
        return False, "missing Sarvam-Signature or Sarvam-Timestamp header"
    ts_clean = timestamp.strip()
    try:
        ts_val = float(ts_clean)
    except ValueError:
        return False, "invalid Sarvam-Timestamp header"
    current = time.time() if now is None else float(now)
    if max_skew_seconds > 0 and abs(current - ts_val) > max_skew_seconds:
        return False, "Sarvam-Timestamp outside allowed replay window"
    provided = signature.strip()
    if provided.lower().startswith("sha256="):
        provided = provided[7:].strip()
    expected = compute_samvaad_signature(raw_body, ts_clean, secret)
    if not hmac.compare_digest(provided.lower(), expected.lower()):
        return False, "invalid Sarvam-Signature digest"
    return True, "ok"


def build_agent_openapi_spec(base_url: str = "http://127.0.0.1:8000") -> dict[str, Any]:
    """OpenAPI 3.1 spec describing JUGAAD's deterministic tools for Samvaad Voice Agents.

    ``paths`` contains strictly the 3 LLM-callable ``run`` tools; OpenAPI 3.1
    ``webhooks`` documents the ``on_start`` / ``on_end`` lifecycle hooks separately
    so tool import stays exact (3 operationIds).
    """
    clean_base = base_url.rstrip("/")
    return {
        "openapi": OPENAPI_VERSION,
        "info": {
            "title": "JUGAAD Deterministic Policy Tools",
            "version": "0.2.0",
            "description": (
                "HTTPS API tools for Sarvam Voice Agents (Samvaad). The agent orchestrates "
                "conversation only; JUGAAD compiles, proves conflicts with Z3, asks witness-based "
                "clarifications, and executes conflict-free policies with durable receipts."
            ),
        },
        "servers": [{"url": clean_base}],
        "paths": {
            "/agent/tools/compile-and-verify": {
                "post": {
                    "operationId": "jugaad_compile_and_verify",
                    "summary": "Compile spoken rules and formally verify conflicts with Z3",
                    "requestBody": {
                        "required": True,
                        "content": {
                            "application/json": {
                                "schema": {
                                    "type": "object",
                                    "required": ["utterances"],
                                    "properties": {
                                        "utterances": {"type": "array", "items": {"type": "string"}, "minItems": 1},
                                        "lang": {"type": "string", "default": "hi-Latn"},
                                        "parser": {"type": "string", "enum": ["fixture", "sarvam"]},
                                    },
                                }
                            }
                        },
                    },
                    "responses": {
                        "200": {"description": "Compiled fingerprint, Z3 analysis, and localized witness question(s)"},
                        "422": {"description": "Parse or schema compile failure (fail-closed)"},
                    },
                }
            },
            "/agent/tools/clarify": {
                "post": {
                    "operationId": "jugaad_clarify_conflict",
                    "summary": "Apply user's yes/no answer to the boundary witness conflict and re-verify",
                    "requestBody": {
                        "required": True,
                        "content": {
                            "application/json": {
                                "schema": {
                                    "type": "object",
                                    "required": ["fingerprint", "answer"],
                                    "properties": {
                                        "fingerprint": {"type": "string"},
                                        "answer": {"type": "string"},
                                        "lang": {"type": "string", "default": "hi-Latn"},
                                        "use_prism": {"type": "boolean", "default": True},
                                    },
                                }
                            }
                        },
                    },
                    "responses": {
                        "200": {"description": "Rewritten conflict-free program fingerprint and re-analysis"},
                        "422": {"description": "Ambiguous or unreadable answer (re-ask user)"},
                    },
                }
            },
            "/agent/tools/execute": {
                "post": {
                    "operationId": "jugaad_execute_policy",
                    "summary": "Dry-run or execute a conflict-free policy with an idempotent receipt",
                    "requestBody": {
                        "required": True,
                        "content": {
                            "application/json": {
                                "schema": {
                                    "type": "object",
                                    "required": ["fingerprint", "event", "state"],
                                    "properties": {
                                        "fingerprint": {"type": "string"},
                                        "event": {"type": "string"},
                                        "state": {"type": "object"},
                                        "dry_run": {"type": "boolean", "default": True},
                                        "idempotency_key": {"type": "string"},
                                    },
                                }
                            }
                        },
                    },
                    "responses": {
                        "200": {"description": "Deterministic receipt and verbatim explanation"},
                        "409": {"description": "Blocked because program still has unresolved conflicts"},
                    },
                }
            },
        },
        "webhooks": {
            "jugaad_call_on_start": {
                "post": {
                    "operationId": "jugaad_call_on_start",
                    "summary": "Lifecycle hook (on_start): initialize redacted session defaults (dry_run=true)",
                    "x-sarvam-lifecycle": "on_start",
                    "x-endpoint": f"{clean_base}/agent/hooks/on-start",
                    "parameters": [
                        {"name": SAMVAAD_TIMESTAMP_HEADER, "in": "header", "required": False, "schema": {"type": "string"}},
                        {"name": SAMVAAD_SIGNATURE_HEADER, "in": "header", "required": False, "schema": {"type": "string"}},
                    ],
                    "responses": {
                        "200": {"description": "Session greeting, language defaults, and dry-run safety policy"},
                        "401": {"description": "Invalid or stale HMAC-SHA256 webhook signature"},
                    },
                }
            },
            "jugaad_call_on_end": {
                "post": {
                    "operationId": "jugaad_call_on_end",
                    "summary": "Lifecycle hook (on_end): record redacted call summary (no PII/audio)",
                    "x-sarvam-lifecycle": "on_end",
                    "x-endpoint": f"{clean_base}/agent/hooks/on-end",
                    "parameters": [
                        {"name": SAMVAAD_TIMESTAMP_HEADER, "in": "header", "required": False, "schema": {"type": "string"}},
                        {"name": SAMVAAD_SIGNATURE_HEADER, "in": "header", "required": False, "schema": {"type": "string"}},
                    ],
                    "responses": {
                        "200": {"description": "Redacted call audit acknowledgment"},
                        "401": {"description": "Invalid or stale HMAC-SHA256 webhook signature"},
                    },
                }
            },
        },
    }


def build_voice_agent_blueprint(base_url: str = "http://127.0.0.1:8000") -> dict[str, Any]:
    """Portable blueprint configuration for registering a Samvaad Voice Agent."""
    return {
        "name": "JUGAAD Shopkeeper Policy Verifier",
        "track": "Resolution 05 - Stop Procrastinating",
        "starting_language": "hi-IN",
        "allowed_languages": [
            "hi-IN", "bn-IN", "gu-IN", "kn-IN", "ml-IN",
            "mr-IN", "od-IN", "pa-IN", "ta-IN", "te-IN", "en-IN",
        ],
        "switch_language_during_call": True,
        "recommended_llm": "sarvam-105b-conversations",
        "recommended_stt": "saaras:v4",
        "recommended_tts": "bulbul:v4-flash",
        "greeting": (
            "Namaste! Apne dukan ke udhaar ya notification rules batayein. "
            "Main unhe Z3 se check karke hi chalaunga."
        ),
        "system_prompt": (
            "You collect everyday shopkeeper notification rules in the caller's language. "
            "NEVER decide whether rules conflict yourself and NEVER claim an action was sent "
            "without a receipt_id from jugaad_execute_policy. "
            "Always call jugaad_compile_and_verify first. If it returns a conflict question, "
            "read that exact question verbatim (do not alter numbers or names). "
            "Pass the caller's reply verbatim to jugaad_clarify_conflict. "
            "If it asks to re-ask, ask again politely. Once verified clean, call "
            "jugaad_execute_policy with dry_run=true to preview before asking confirmation "
            "for dry_run=false. Read the receipt explanation verbatim."
        ),
        "openapi_url": f"{base_url.rstrip('/')}/agent/openapi.json",
        "tools": [
            "jugaad_compile_and_verify",
            "jugaad_clarify_conflict",
            "jugaad_execute_policy",
        ],
        "lifecycle_hooks": {
            "on_start": f"{base_url.rstrip('/')}/agent/hooks/on-start",
            "on_end": f"{base_url.rstrip('/')}/agent/hooks/on-end",
        },
        "webhook_security": {
            "scheme": "HMAC-SHA256",
            "signed_payload": "{timestamp}.{raw_body}",
            "headers": [SAMVAAD_TIMESTAMP_HEADER, SAMVAAD_SIGNATURE_HEADER],
            "secret_env": "JUGAAD_SAMVAAD_WEBHOOK_SECRET",
            "max_skew_seconds": DEFAULT_MAX_SIGNATURE_SKEW_SEC,
        },
    }
