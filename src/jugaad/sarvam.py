"""Sarvam AI integration: extraction (105B) and voice (Saaras v4, Bulbul v4 Flash).

Endpoints, model ids and request shapes follow docs.sarvam.ai as fetched on
2026-12-24 (see research/sources.md). This module is written to the documented
contract but has NOT been exercised live in this repository because no
SARVAM_API_KEY was available in the build environment. Treat it as the
integration surface, not as verified production code.

Nothing here is trusted for correctness: ``parse_rules`` returns untrusted
candidates that must pass ``compile_program`` and ``verifier.analyze``.
"""
from __future__ import annotations

import base64
import json
import mimetypes
import os
import uuid
from pathlib import Path
from typing import Any, Mapping
from urllib import error, request

from .ir import Schema

DEFAULT_BASE_URL = "https://api.sarvam.ai"
DEFAULT_CHAT_MODEL = "sarvam-105b"
DEFAULT_VOICE_CHAT_MODEL = "sarvam-105b-conversations"
DEFAULT_STT_MODEL = "saaras:v4"
DEFAULT_TTS_MODEL = "bulbul:v4-flash"

# Persona ids valid for bulbul:v4-flash (docs.sarvam.ai text-to-speech reference).
DEFAULT_SPEAKERS = {
    "hi-IN": "kavya_hi_conversational",
    "mr-IN": "ishita_mr_conversational",
    "ta-IN": "thenmozhi_ta_customer",
    "en-IN": "simran_en_customer",
}

SYSTEM_PROMPT = """You translate ONE spoken utterance in an Indian language (possibly code-mixed or romanized) into Jugaad rule candidates.

Jugaad rule language:
- Each rule has: on (event), priority (integer, default 0), when (guard formula), then (action).
- Guard formula is one of:
  {"field": "entity.field", "op": "==|!=|>|>=|<|<=|in|not_in", "value": <literal or list>}
  {"all": [formula, ...]}  {"any": [formula, ...]}  {"not": formula}  {"const": true|false}
- Actions: {"kind": "notify", "target": "owner"|"customer"}, {"kind": "suppress_notify", "target": "owner"|"customer"}, {"kind": "add_tag", "tag": "snake_case"}.
- Use ONLY the events, entities, fields and types in the schema below. Numeric comparisons only on int fields. Enum values must be exact.
- Default event for balance/udhaar instructions is "balance_updated".
- "mujhe bata dena" / "notify me" / "kaluva" -> notify(owner); "notification nahi chahiye" / "suchna nahi" -> suppress_notify(owner).
- An exception ("Sharma ji ko chhod ke" / "except Sharma") is a guard conjunct customer.name != "Sharma".
- If the utterance has two clauses joined by "lekin/aana/pan/but", emit the exception as part of the same rule, not a separate rule, unless it states a separate independent policy.
- If a part is ambiguous or cannot be expressed, omit it. NEVER invent fields or values. Downstream determinism checks will reject invalid rules.
- Output only the JSON object {"rules": [...]} matching the response schema. Do not add an id field.

Schema:
<<SCHEMA_JSON>>
"""


class SarvamError(RuntimeError):
    """Sarvam API call failed."""


class MissingAPIKeyError(SarvamError):
    """SARVAM_API_KEY is absent."""


def candidate_json_schema(schema: Schema) -> dict[str, Any]:
    """JSON Schema for structured outputs; validates shape, not semantics.

    Field/enum/type legality is enforced afterwards by compiler.compile_program.
    """
    literal = {
        "anyOf": [
            {"type": "integer"},
            {"type": "string"},
            {"type": "boolean"},
            {"type": "array", "items": {"anyOf": [{"type": "integer"}, {"type": "string"}]}},
        ]
    }
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["rules"],
        "properties": {
            "rules": {
                "type": "array",
                "minItems": 1,
                "items": {"$ref": "#/$defs/rule"},
            }
        },
        "$defs": {
            "formula": {
                "anyOf": [
                    {
                        "type": "object",
                        "additionalProperties": False,
                        "required": ["field", "op", "value"],
                        "properties": {
                            "field": {"type": "string"},
                            "op": {"type": "string", "enum": ["==", "!=", ">", ">=", "<", "<=", "in", "not_in"]},
                            "value": literal,
                        },
                    },
                    {
                        "type": "object",
                        "additionalProperties": False,
                        "required": ["all"],
                        "properties": {"all": {"type": "array", "items": {"$ref": "#/$defs/formula"}}},
                    },
                    {
                        "type": "object",
                        "additionalProperties": False,
                        "required": ["any"],
                        "properties": {"any": {"type": "array", "items": {"$ref": "#/$defs/formula"}}},
                    },
                    {
                        "type": "object",
                        "additionalProperties": False,
                        "required": ["not"],
                        "properties": {"not": {"$ref": "#/$defs/formula"}},
                    },
                    {
                        "type": "object",
                        "additionalProperties": False,
                        "required": ["const"],
                        "properties": {"const": {"type": "boolean"}},
                    },
                ]
            },
            "action": {
                "anyOf": [
                    {
                        "type": "object",
                        "additionalProperties": False,
                        "required": ["kind", "target"],
                        "properties": {
                            "kind": {"type": "string", "enum": ["notify", "suppress_notify"]},
                            "target": {"type": "string", "enum": ["owner", "customer"]},
                        },
                    },
                    {
                        "type": "object",
                        "additionalProperties": False,
                        "required": ["kind", "tag"],
                        "properties": {
                            "kind": {"type": "string", "enum": ["add_tag"]},
                            "tag": {"type": "string"},
                        },
                    },
                ]
            },
            "rule": {
                "type": "object",
                "additionalProperties": False,
                "required": ["on", "when", "then"],
                "properties": {
                    "on": {"type": "string", "enum": list(schema.events)},
                    "priority": {"type": "integer"},
                    "when": {"$ref": "#/$defs/formula"},
                    "then": {"$ref": "#/$defs/action"},
                },
            },
        },
    }


def build_parse_messages(utterance: str, schema: Schema, lang_hint: str | None) -> list[dict[str, str]]:
    system = SYSTEM_PROMPT.replace("<<SCHEMA_JSON>>", json.dumps(schema.to_dict(), ensure_ascii=False, sort_keys=True))
    user = f"Language hint: {lang_hint or 'auto-detect'}\nUtterance: {utterance}"
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def _multipart(fields: Mapping[str, str], files: Mapping[str, tuple[str, bytes, str]]) -> tuple[bytes, str]:
    boundary = f"----jugaad{uuid.uuid4().hex}"
    chunks: list[bytes] = []
    for name, value in fields.items():
        chunks.append(f"--{boundary}\r\n".encode())
        chunks.append(f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode())
        chunks.append(value.encode("utf-8") + b"\r\n")
    for name, (filename, data, content_type) in files.items():
        chunks.append(f"--{boundary}\r\n".encode())
        chunks.append(
            f'Content-Disposition: form-data; name="{name}"; filename="{filename}"\r\n'.encode()
        )
        chunks.append(f"Content-Type: {content_type}\r\n\r\n".encode())
        chunks.append(data + b"\r\n")
    chunks.append(f"--{boundary}--\r\n".encode())
    return b"".join(chunks), f"multipart/form-data; boundary={boundary}"


class SarvamClient:
    """Minimal stdlib HTTP client for the Sarvam endpoints JUGAAD needs."""

    def __init__(self, api_key: str | None = None, base_url: str = DEFAULT_BASE_URL, timeout: float = 90.0):
        resolved = api_key if api_key is not None else os.environ.get("SARVAM_API_KEY")
        if not resolved:
            raise MissingAPIKeyError(
                "SARVAM_API_KEY is not set. Use FixtureParser offline or export a key for live calls."
            )
        self._api_key = resolved
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout

    def _request(self, path: str, *, data: bytes, content_type: str, accept: str = "application/json") -> bytes:
        req = request.Request(
            f"{self._base_url}{path}",
            data=data,
            method="POST",
            headers={
                "api-subscription-key": self._api_key,
                "Content-Type": content_type,
                "Accept": accept,
            },
        )
        try:
            with request.urlopen(req, timeout=self._timeout) as response:
                return response.read()
        except error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:500]
            raise SarvamError(f"POST {path} failed with HTTP {exc.code}: {detail}") from exc
        except error.URLError as exc:
            raise SarvamError(f"POST {path} failed: {exc.reason}") from exc

    def _post_json(self, path: str, payload: Mapping[str, Any]) -> dict[str, Any]:
        raw = self._request(
            path,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            content_type="application/json",
        )
        try:
            return json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise SarvamError(f"POST {path} returned non-JSON response") from exc

    def parse_rules(
        self,
        utterance: str,
        schema: Schema,
        lang_hint: str | None = None,
        model: str = DEFAULT_CHAT_MODEL,
    ) -> list[dict[str, Any]]:
        """Ask Sarvam 105B for candidate rule templates (untrusted)."""
        payload = {
            "model": model,
            "messages": build_parse_messages(utterance, schema, lang_hint),
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": "jugaad_rules",
                    "description": "Candidate Jugaad rules extracted from one spoken utterance",
                    "strict": True,
                    "schema": candidate_json_schema(schema),
                },
            },
        }
        response = self._post_json("/v2/chat/completions", payload)
        try:
            content = response["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise SarvamError("chat completion response has no choices[0].message.content") from exc
        if not isinstance(content, str):
            raise SarvamError("chat completion content is empty")
        try:
            parsed = json.loads(content)
        except json.JSONDecodeError as exc:
            raise SarvamError("model content was not valid JSON despite structured outputs") from exc
        if not isinstance(parsed, dict) or not isinstance(parsed.get("rules"), list):
            raise SarvamError("model JSON must be an object with a rules list")
        return parsed["rules"]

    def transcribe(
        self,
        audio_path: str | os.PathLike[str],
        language_code: str = "unknown",
        mode: str = "codemix",
        model: str = DEFAULT_STT_MODEL,
    ) -> dict[str, Any]:
        """Speech -> text via Saaras v4 (default mode keeps Indic/English codemix)."""
        path = Path(audio_path)
        data = path.read_bytes()
        content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        body, multipart_type = _multipart(
            {"model": model, "mode": mode, "language_code": language_code},
            {"file": (path.name, data, content_type)},
        )
        raw = self._request("/speech-to-text", data=body, content_type=multipart_type)
        try:
            return json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise SarvamError("speech-to-text returned non-JSON response") from exc

    def synthesize(
        self,
        text: str,
        language_code: str = "hi-IN",
        speaker: str | None = None,
        model: str = DEFAULT_TTS_MODEL,
    ) -> bytes:
        """Text -> WAV bytes via Bulbul v4 Flash (or v3 if explicitly selected)."""
        chosen = speaker or DEFAULT_SPEAKERS.get(language_code)
        if not chosen:
            raise ValueError(f"no default speaker for {language_code!r}; pass speaker= explicitly")
        payload: dict[str, Any] = {
            "model": model,
            "text": text,
            "language_code": language_code,
            "speaker": chosen,
        }
        response = self._post_json("/text-to-speech", payload)
        audios = response.get("audios")
        if not isinstance(audios, list) or not audios:
            raise SarvamError("text-to-speech response has no audios")
        try:
            return base64.b64decode(audios[0])
        except (ValueError, TypeError) as exc:
            raise SarvamError("text-to-speech returned invalid base64 audio") from exc


class SarvamParser:
    """UtteranceParser backed by SarvamClient.parse_rules.

    Generates deterministic sequential rule ids (R1, R2, ...) across calls so
    that multi-utterance sessions never collide on model-chosen ids.
    """

    def __init__(self, client: SarvamClient, model: str = DEFAULT_CHAT_MODEL):
        self.client = client
        self.model = model
        self.name = f"sarvam:{model}"
        self._next_id = 1

    def parse(self, utterance: str, schema: Schema, lang_hint: str | None = None) -> list[dict[str, Any]]:
        raw_rules = self.client.parse_rules(utterance, schema, lang_hint=lang_hint, model=self.model)
        out: list[dict[str, Any]] = []
        for raw in raw_rules:
            if not isinstance(raw, dict):
                raise SarvamError("candidate rule must be an object")
            rule = dict(raw)
            rule["id"] = f"R{self._next_id}"
            self._next_id += 1
            rule.setdefault("priority", 0)
            rule["source"] = {
                "utterance": utterance,
                "lang": lang_hint or "auto",
                "parser": self.name,
            }
            out.append(rule)
        return out
