"""Sarvam Voice Agents (Samvaad) HTTPS API tool schema and blueprint."""
from __future__ import annotations

from typing import Any

OPENAPI_VERSION = "3.1.0"


def build_agent_openapi_spec(base_url: str = "http://127.0.0.1:8000") -> dict[str, Any]:
    """OpenAPI 3.1 spec describing JUGAAD's deterministic tools for Samvaad Voice Agents."""
    clean_base = base_url.rstrip("/")
    return {
        "openapi": OPENAPI_VERSION,
        "info": {
            "title": "JUGAAD Deterministic Policy Tools",
            "version": "0.1.0",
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
    }
