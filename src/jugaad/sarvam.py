"""Sarvam AI integration: extraction (chat model) and voice (Saaras v4, Bulbul v4 Flash).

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
import gzip
import json
import mimetypes
import os
import re
import time
import unicodedata
import uuid
from pathlib import Path
from typing import Any, Mapping
from urllib import error, request

from .ir import FieldSpec, Schema

DEFAULT_BASE_URL = "https://api.sarvam.ai"
# Interactive default: the conversations model answered in <2s live while the
# standard 105B chat model timed out. Callers can still override per call
# (model=... on parse_rules / SarvamParser, --model in scripts).
DEFAULT_CHAT_MODEL = "sarvam-105b-conversations"
DEFAULT_VOICE_CHAT_MODEL = "sarvam-105b-conversations"
DEFAULT_STT_MODEL = "saaras:v4"
DEFAULT_TTS_MODEL = "bulbul:v4-flash"
DEFAULT_TTS_FALLBACK_MODEL = "bulbul:v3"
# Bulbul v4 Pro: expressive recorded-content model on the same endpoint
# (docs.sarvam.ai bulbul-v4-pro guide). Limited access — the API returns 422
# when it is not enabled for the account. Flash stays the interactive default.
DEFAULT_TTS_PRO_MODEL = "bulbul:v4-pro"
PRO_TTS_TEXT_LIMIT = 500  # characters per request, tags included (API-enforced)
PRO_EMOTION_TAGS = ("happy", "sad", "angry", "fear", "confused", "lust", "whisper", "shout")
PRO_SOUND_TAGS = ("[LAUGH]", "[CRY]", "[SIGH]", "[COUGH]")
DEFAULT_TRANSLATE_MODEL = "mayura:v1"
DEFAULT_PRISM_MODEL = "sarvam-prism"
DEFAULT_TOKEN_FACTORY_MODEL = "gemma4"
DEFAULT_EMBEDDINGS_MODEL = "embeddinggemma-2"
DEFAULT_DICTATE_MODEL = "dictate-v1"
DEFAULT_DOC_AI_MODEL = "sarvam-vision-v1"

# Persona ids valid for bulbul:v4-flash (docs.sarvam.ai text-to-speech reference).
DEFAULT_SPEAKERS = {
    "hi-IN": "kavya_hi_conversational",
    "mr-IN": "ishita_mr_conversational",
    "ta-IN": "thenmozhi_ta_customer",
    "en-IN": "simran_en_customer",
}

# Verified short-name speakers for bulbul:v3 (docs.sarvam.ai/api/api-guides-tutorials/
# text-to-speech/bulbul-v3-best-practices) covering all 11 supported languages.
DEFAULT_V3_SPEAKERS = {
    "en-IN": "ishita",
    "hi-IN": "priya",
    "bn-IN": "roopa",
    "gu-IN": "priya",
    "kn-IN": "neha",
    "ml-IN": "pooja",
    "mr-IN": "priya",
    "od-IN": "ritu",
    "pa-IN": "roopa",
    "ta-IN": "ishita",
    "te-IN": "priya",
}

# Honest catalog of the 10 documented Sarvam products wired in this repo.
SARVAM_PRODUCTS: tuple[dict[str, str], ...] = (
    {
        "id": "sarvam_105b",
        "name": "Sarvam 105B",
        "endpoint": "POST /v2/chat/completions",
        "model": DEFAULT_CHAT_MODEL,
        "role": "Primary structured rule extraction (untrusted candidate JSON)",
    },
    {
        "id": "saaras",
        "name": "Saaras v4",
        "endpoint": "POST /speech-to-text",
        "model": DEFAULT_STT_MODEL,
        "role": "Code-mixed Indian-language speech-to-text for spoken rules & answers",
    },
    {
        "id": "bulbul",
        "name": "Bulbul TTS",
        "endpoint": "POST /text-to-speech",
        "model": f"{DEFAULT_TTS_MODEL} / {DEFAULT_TTS_FALLBACK_MODEL} / {DEFAULT_TTS_PRO_MODEL}",
        "role": "Speak conflict questions and receipt explanations across 10 Indian languages + en-IN; v4-pro (limited access) for recorded narration with emotion/sound tags",
    },
    {
        "id": "mayura_translate",
        "name": "Mayura / Sarvam Translate",
        "endpoint": "POST /translate",
        "model": DEFAULT_TRANSLATE_MODEL,
        "role": "Placeholder-locked translation preserving ₹ amounts, names, and receipt IDs verbatim",
    },
    {
        "id": "sarvam_prism",
        "name": "Sarvam Prism",
        "endpoint": "POST /v2/systemone",
        "model": DEFAULT_PRISM_MODEL,
        "role": "Calibrated probability gate for clarification intent & in-scope utterance check (fail-closed)",
    },
    {
        "id": "token_factory",
        "name": "Token Factory",
        "endpoint": "POST /v2/chat/completions, POST /v2/embeddings",
        "model": f"{DEFAULT_TOKEN_FACTORY_MODEL}, {DEFAULT_EMBEDDINGS_MODEL}",
        "role": "Cross-model rule consensus via Z3 semantic_diff + duplicate utterance embeddings",
    },
    {
        "id": "dictate",
        "name": "Dictate",
        "endpoint": "POST /v2/dictate",
        "model": DEFAULT_DICTATE_MODEL,
        "role": "Clean formatted dictation for multi-rule spoken policy notes (removes fillers)",
    },
    {
        "id": "document_ai",
        "name": "Document AI",
        "endpoint": "POST /doc-ai/v1/job/parse",
        "model": DEFAULT_DOC_AI_MODEL,
        "role": "Parse printed or handwritten shop policy notices into rules for Z3 verification",
    },
    {
        "id": "voice_agents",
        "name": "Voice Agents (Samvaad)",
        "endpoint": "GET /agent/openapi.json, POST /agent/tools/*, POST /agent/hooks/*",
        "model": "samvaad-openapi-tools",
        "role": "OpenAPI 3.1 tool adapter, HMAC-SHA256 lifecycle hooks (on_start/on_end), blueprint & redacted trace simulator",
    },
    {
        "id": "content_studio",
        "name": "Content Studio (Dubbing)",
        "endpoint": "POST /dubbing/jobs",
        "model": "content-studio-dubbing",
        "role": "Dub rule-briefing videos and walkthroughs into 10 Indian languages (+ en-IN, as-IN) with voice cloning",
    },
)

DOC_AI_TERMINAL_STATES = frozenset({"completed", "partially_completed", "failed", "rejected"})
DUBBING_TERMINAL_STATES = frozenset({"completed", "partial_failure", "failed", "deleted"})
DUBBING_TARGET_LANGS = frozenset({
    "en-IN", "hi-IN", "bn-IN", "gu-IN", "kn-IN", "ml-IN",
    "mr-IN", "or-IN", "pa-IN", "ta-IN", "te-IN", "as-IN",
})
DUBBING_EXPORT_OPTIONS = frozenset({"video", "audio", "audio_vocals", "srt", "vtt"})
TRANSLATE_SUPPORTED_LANGS = frozenset(DEFAULT_V3_SPEAKERS.keys())


def dubbing_language_code(language_code: str, *, allow_auto: bool = False) -> str:
    """Map REST BCP-47 codes to Content Studio Dubbing codes (Odia -> or-IN)."""
    code = (language_code or "").strip()
    if allow_auto and (not code or code in ("unknown", "auto", "hi-Latn")):
        return "auto"
    if code == "od-IN":
        return "or-IN"
    return code


def dictate_language_code(language_code: str) -> str:
    """Map REST BCP-47 language codes to Dictate's accepted code enum.

    Per docs.sarvam.ai/api/getting-started/supported-languages, Odia is ``od-IN``
    on REST STT/TTS/Translate/DocAI but ``or-IN`` on Dictate/Realtime STT, and
    auto-detection uses ``auto`` rather than ``unknown``.
    """
    code = (language_code or "").strip()
    if not code or code in ("unknown", "auto", "hi-Latn"):
        return "auto"
    if code == "od-IN":
        return "or-IN"
    return code


def extract_doc_ai_text_blocks(results: Mapping[str, Any]) -> list[str]:
    """Flatten Document AI JSON parse results in (page_num, reading_order) order."""
    blocks: list[str] = []
    documents = results.get("documents")
    if not isinstance(documents, list):
        return blocks
    for doc in documents:
        if not isinstance(doc, Mapping):
            continue
        pages = doc.get("pages")
        if not isinstance(pages, list):
            continue
        for page in sorted(
            (p for p in pages if isinstance(p, Mapping)),
            key=lambda p: p.get("page_num", 0),
        ):
            raw_blocks = page.get("blocks")
            if not isinstance(raw_blocks, list):
                continue
            for block in sorted(
                (b for b in raw_blocks if isinstance(b, Mapping)),
                key=lambda b: b.get("reading_order", 0),
            ):
                text = block.get("text")
                if isinstance(text, str) and text.strip():
                    blocks.append(text.strip())
    return blocks

SYSTEM_PROMPT = """You translate ONE spoken utterance in an Indian language (possibly code-mixed or romanized) into Jugaad rule candidates.

Jugaad rule language:
- Each rule has: on (event), priority (integer, default 0), when (guard formula), then (action).
- Guard formula is one of:
  {"all": [formula, ...]}  {"any": [formula, ...]}  {"not": formula}  {"const": true|false}
  or an atom {"field": <one exact ALLOWED FIELDS path>, "op": <operator>, "value": <scalar or array>} built exactly as ALLOWED FIELDS describes for that field.
- Actions: {"kind": "notify", "target": "owner"|"customer"}, {"kind": "suppress_notify", "target": "owner"|"customer"}, {"kind": "add_tag", "tag": "snake_case"}.
- Copy every "field" string verbatim from ALLOWED FIELDS below. A field is exactly the listed path: never add a prefix, never add an extra segment, and never invent a field. Copy every "on" string verbatim from ALLOWED EVENTS.
- Use only the operators listed for that field. Ordering operators (>, >=, <, <=) are only for int fields. "in" and "not_in" always take a JSON array value; every other operator takes a scalar value.
- Values must match the field type exactly: int fields take JSON integers (never strings or booleans) within the listed range; str fields take JSON strings; bool fields take JSON true/false; enum fields take one of the exact listed values with the exact spelling and case.
- Indic strict comparisons: "X se zyada/adhik/upar" (including Devanagari "X से ज़्यादा") is strictly greater than X (">"); never weaken it to ">=". Inclusive ">=" is only for explicit "X ya zyada / ya usse zyada / at least X / X or more". Strict "X se kam" is "<"; inclusive "X ya kam / at most X" is "<=". Copy the amount exactly as spoken.
- Event choice: an unqualified notification rule (notify/suppress with no explicit event cue) uses "balance_updated" whenever ALLOWED EVENTS lists it; a day, name or balance mention alone does not change the event. Use "payment_received" only when the utterance explicitly says a payment was received; never use it merely because a rule concerns notifications or money in general.
- "mujhe bata dena" / "notify me" / "kaluva" -> notify(owner); "notification nahi chahiye" / "suchna nahi" -> suppress_notify(owner).
- An exception that names a person is an additional "!=" conjunct on "customer.name" in the same rule, only when the utterance actually names that exception and the field is listed in ALLOWED FIELDS. It never replaces the main condition.
- If the utterance has two clauses joined by "lekin/aana/pan/but", emit the exception as part of the same rule, not a separate rule, unless it states a separate independent policy.
- Independent suppression vs restriction: a restriction inside the same instruction ("Sunday ko chhod ke bata dena") restricts that rule with a conjunct. A standalone suppression ("Sunday ko notification nahi chahiye") is its own suppress_notify rule with only its stated guard: never fold it into another rule, never add complementary guards to make it disjoint from a notify rule, and never silently resolve an overlap by restricting either rule unless the utterance itself states that restriction. Leave overlaps for downstream verification.
- NEVER invent fields, guards or values. Downstream determinism checks will reject invalid rules.
- Output only the JSON object {"rules": [...]} matching the response schema. Do not add an id field.

Pattern examples (copy the pattern only; names, numbers and operators must come from the utterance, never from these examples):
- "agar udhaar 7,500 se zyada ho jaye toh mujhe bata dena" -> {"on": "balance_updated", "when": {"field": "customer.balance", "op": ">", "value": 7500}, "then": {"kind": "notify", "target": "owner"}}. "se zyada" is strict: the threshold itself is excluded. Likewise "se kam" is "<".
- "agar udhaar 7,500 ya usse zyada ho jaye toh mujhe bata dena" -> the same rule with "op": ">=". "ya zyada" / "or more" / "at least" is inclusive: the threshold itself is included. Likewise "ya kam" is "<=".
- "Ravi ji ko chhod kar, jab bhi udhaar 9,000 se zyada ho toh mujhe bata dena" -> when {"all": [{"field": "customer.balance", "op": ">", "value": 9000}, {"field": "customer.name", "op": "!=", "value": "Ravi"}]}, then notify(owner). The exception is one more conjunct in the same rule; the main condition is unchanged.
- "Tuesday ko kisi ke liye message mat bhejo" -> {"on": "balance_updated", "when": {"field": "context.day", "op": "==", "value": "tuesday"}, "then": {"kind": "suppress_notify", "target": "owner"}}. A rule stated for everyone carries only the guard the utterance states: never add a name, balance, day or hour conjunct the utterance did not state. As an unqualified notification rule it uses the default event balance_updated.
- "payment mil jaye toh mujhe bata dena" -> {"on": "payment_received", "when": {"const": true}, "then": {"kind": "notify", "target": "owner"}}. payment_received is only for an explicitly stated payment receipt.
- "Sunday ko chhod ke, jab bhi udhaar 9,000 se zyada ho toh bata dena" -> one notify(owner) rule whose "all" guard adds {"field": "context.day", "op": "!=", "value": "sunday"}; a standalone "Sunday ko notification nahi chahiye" instead stays a separate suppress_notify(owner) rule with only day=="sunday". Do not merge these patterns or invent guards to avoid their overlap.
- "subah 9 se 12 tak mujhe bata dena" -> when {"all": [{"field": "context.hour", "op": ">=", "value": 9}, {"field": "context.hour", "op": "<", "value": 12}]}, then notify(owner). Clock ranges are half-open [start, end): the end hour is excluded. Likewise "9 se pehle" is hour < 9, "9 ke baad" is hour > 9, and "9 se" (from 9) is hour >= 9.
- A name may be spoken in Devanagari or another script; the "customer.name" value is always its Latin record spelling with capitalised words and no honorific (spoken "वर्मा जी" -> "Verma"; never output Devanagari characters in a value).
- Never silently drop a stated restriction. If a stated condition, exception or limit cannot be expressed exactly with the allowed fields, operators and values, emit no rule for that clause instead of a broader rule without the restriction.

Allowed events:
<<ALLOWED_EVENTS>>

Allowed fields:
<<ALLOWED_FIELDS>>

Schema:
<<SCHEMA_JSON>>
"""


class SarvamError(RuntimeError):
    """Sarvam API call failed."""


class MissingAPIKeyError(SarvamError):
    """SARVAM_API_KEY is absent."""


class SarvamTimeoutError(SarvamError):
    """A Sarvam API call timed out. The message never carries credentials."""


def _scalar_ops_for(spec: FieldSpec) -> tuple[str, ...]:
    """Scalar operators the compiler permits for this field type."""
    if spec.type == "int":
        return ("==", "!=", ">", ">=", "<", "<=")
    return ("==", "!=")


_SET_OPS = ("in", "not_in")


def _field_value_schema(spec: FieldSpec) -> dict[str, Any]:
    """JSON Schema for one scalar value of ``spec`` (exact vocabulary for enums)."""
    if spec.type == "int":
        out: dict[str, Any] = {"type": "integer"}
        if spec.minimum is not None:
            out["minimum"] = spec.minimum
        if spec.maximum is not None:
            out["maximum"] = spec.maximum
        return out
    if spec.type == "bool":
        return {"type": "boolean"}
    if spec.type == "enum":
        first = spec.values[0]
        value_type = "boolean" if type(first) is bool else "integer" if type(first) is int else "string"
        return {"type": value_type, "enum": list(spec.values)}
    return {"type": "string"}


def _atom_schemas(schema: Schema) -> list[dict[str, Any]]:
    """One discriminated JSON-schema branch per (field, scalar/set operator kind).

    Each branch pins ``field`` to a single exact schema path and restricts
    ``op`` and ``value`` to what that field supports, so a strict structured
    output cannot carry an invented path (for example a prefixed path), an
    ordering operator on a non-int field, a scalar where ``in``/``not_in``
    needs an array, or an enum value outside the schema. This constrains
    generation only; compiler.compile_program remains the strict authority.
    """
    branches: list[dict[str, Any]] = []
    for qualified, spec in schema.iter_fields():
        branches.append(
            {
                "type": "object",
                "additionalProperties": False,
                "required": ["field", "op", "value"],
                "properties": {
                    "field": {"type": "string", "enum": [qualified]},
                    "op": {"type": "string", "enum": list(_scalar_ops_for(spec))},
                    "value": _field_value_schema(spec),
                },
            }
        )
        branches.append(
            {
                "type": "object",
                "additionalProperties": False,
                "required": ["field", "op", "value"],
                "properties": {
                    "field": {"type": "string", "enum": [qualified]},
                    "op": {"type": "string", "enum": list(_SET_OPS)},
                    "value": {"type": "array", "items": _field_value_schema(spec)},
                },
            }
        )
    return branches


def _allowed_fields_text(schema: Schema) -> str:
    """Prompt rendering of the same per-field vocabulary the JSON schema enforces."""
    lines: list[str] = []
    for qualified, spec in schema.iter_fields():
        ops = ", ".join((*_scalar_ops_for(spec), *_SET_OPS))
        if spec.type == "int":
            bounds = []
            if spec.minimum is not None:
                bounds.append(f"minimum {spec.minimum}")
            if spec.maximum is not None:
                bounds.append(f"maximum {spec.maximum}")
            detail = "int" + (f" ({', '.join(bounds)})" if bounds else "")
            value_note = "scalar JSON integer, or array of JSON integers for in/not_in"
        elif spec.type == "enum":
            detail = f"enum, exact values {json.dumps(list(spec.values), ensure_ascii=False)}"
            value_note = "scalar exact enum value, or array of exact enum values for in/not_in"
        elif spec.type == "bool":
            detail = "bool"
            value_note = "scalar JSON boolean, or array of JSON booleans for in/not_in"
        else:
            detail = "str"
            value_note = "scalar JSON string, or array of JSON strings for in/not_in"
        lines.append(f'- "{qualified}": {detail}; ops: {ops}; value: {value_note}')
    return "\n".join(lines)


# --- Narrow fail-closed check for unmistakable single balance thresholds ---
# Live extraction occasionally weakened a strict "se zyada" (>) to ">=".
# This detector abstains (returns None) on anything complex or ambiguous:
# several numbers, negations, time contexts, no balance cue near the amount,
# or no recognised comparison phrasing in Roman Hindi, Devanagari or English.

_DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
_THRESHOLD_NEGATIONS = {"nahi", "nahin", "mat", "bina", "not", "never", "no", "dont", "don't", "ना"}
_THRESHOLD_TIME_WORDS = {"baje", "bajey", "hour", "hours", "ghante", "ghanta", "am", "pm", "बजे", "घंटे", "घंटा"}
_BALANCE_CUES = {
    "balance", "udhaar", "udhar", "amount", "rakam", "rashi", "dues",
    "उधार", "उद्धार", "बैलेंस", "बेलेंस", "रकम", "राशि", "बकाया",
}
# Word-number amounts (P2-11): Roman Hinglish units 1-10, English one..twenty,
# and a single scale multiplier. Multi-scale compounds are unsupported: they
# scan as a standalone scale or as two amounts, and the guard abstains.
_WORD_NUMBER_UNITS = {
    "ek": 1, "do": 2, "teen": 3, "chaar": 4, "paanch": 5,
    "chhah": 6, "saat": 7, "aath": 8, "nau": 9, "das": 10,
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14,
    "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18,
    "nineteen": 19, "twenty": 20,
}
_WORD_NUMBER_SCALES = {
    "sau": 100, "hundred": 100,
    "hazar": 1000, "hazaar": 1000, "thousand": 1000,
    "lakh": 100000,
}


def _threshold_tokens(text: str) -> list[str]:
    # NFKD + nukta removal normalises spellings like ज़्यादा -> ज्यादा.
    normalized = unicodedata.normalize("NFKD", text).replace("\u093c", "")
    normalized = unicodedata.normalize("NFC", normalized)
    normalized = normalized.translate(_DEVANAGARI_DIGITS).casefold()
    normalized = re.sub(r"(?<=\d),(?=\d)", "", normalized)
    normalized = re.sub(r"(>=|<=|>|<|≥|≤)", r" \1 ", normalized)
    tokens: list[str] = []
    for raw in normalized.split():
        token = raw.strip("₹$।.,!?;:()[]{}\"'`")
        if token:
            tokens.append(token)
    return tokens


def _word_number_amounts(tokens: list[str]) -> tuple[list[tuple[int, int, int]], bool]:
    """(start, end, value) word-number spans, plus a standalone-scale flag.

    A scale not consumed by a preceding unit (bare "hazaar", or the second
    scale in "ek hazaar paanch sau") is unsupported phrasing: the caller
    abstains rather than guessing.
    """
    amounts: list[tuple[int, int, int]] = []
    standalone_scale = False
    i = 0
    while i < len(tokens):
        token = tokens[i]
        if token in _WORD_NUMBER_UNITS:
            unit = _WORD_NUMBER_UNITS[token]
            if i + 1 < len(tokens) and tokens[i + 1] in _WORD_NUMBER_SCALES:
                amounts.append((i, i + 2, unit * _WORD_NUMBER_SCALES[tokens[i + 1]]))
                i += 2
            else:
                amounts.append((i, i + 1, unit))
                i += 1
        elif token in _WORD_NUMBER_SCALES:
            standalone_scale = True
            i += 1
        else:
            i += 1
    return amounts, standalone_scale


def _unambiguous_balance_threshold(utterance: str) -> tuple[int, str] | None:
    """(amount, operator) for one explicit balance threshold, or None to abstain."""
    tokens = _threshold_tokens(utterance)
    digit_positions = [i for i, token in enumerate(tokens) if token.isdigit()]
    word_amounts, standalone_scale = _word_number_amounts(tokens)
    if standalone_scale or len(digit_positions) + len(word_amounts) != 1:
        return None
    if any(token in _THRESHOLD_NEGATIONS or token in _THRESHOLD_TIME_WORDS for token in tokens):
        return None
    if digit_positions:
        start = digit_positions[0]
        end = start + 1
        amount = int(tokens[start])
    else:
        start, end, amount = word_amounts[0]
    window = tokens[max(0, start - 6) : end + 6]
    if not any(token in _BALANCE_CUES for token in window):
        return None

    def after(*pattern: str) -> bool:
        return tokens[end : end + len(pattern)] == list(pattern)

    def before(*pattern: str) -> bool:
        return start >= len(pattern) and tokens[start - len(pattern) : start] == list(pattern)

    ops: set[str] = set()
    if after(">=") or before(">=") or after("≥") or before("≥"):
        ops.add(">=")
    for pattern in (
        ("ya", "zyada"), ("ya", "ziyada"), ("ya", "usse", "zyada"), ("ya", "usse", "ziyada"),
        ("ya", "adhik"), ("ya", "usse", "adhik"), ("ya", "upar"),
        ("या", "ज्यादा"), ("या", "उससे", "ज्यादा"), ("या", "अधिक"), ("या", "ऊपर"),
    ):
        if after(*pattern):
            ops.add(">=")
    for pattern in (("at", "least"), ("or", "more"), ("or", "above"), ("and", "above")):
        if before(*pattern):
            ops.add(">=")
    if after("<=") or before("<=") or after("≤") or before("≤"):
        ops.add("<=")
    for pattern in (("ya", "kam"), ("ya", "usse", "kam"), ("या", "कम")):
        if after(*pattern):
            ops.add("<=")
    for pattern in (("at", "most"), ("or", "less"), ("up", "to")):
        if before(*pattern):
            ops.add("<=")
    if after(">") or before(">"):
        ops.add(">")
    for pattern in (
        ("se", "zyada"), ("se", "ziyada"), ("se", "zyaada"), ("se", "adhik"), ("se", "upar"),
        ("se", "bada"), ("ke", "upar"),
        ("से", "ज्यादा"), ("से", "अधिक"), ("से", "ऊपर"), ("से", "बडा"),
    ):
        if after(*pattern):
            ops.add(">")
    for pattern in (("more", "than"), ("greater", "than"), ("over",), ("above",), ("exceeds",), ("exceeding",)):
        if before(*pattern):
            ops.add(">")
    if after("<") or before("<"):
        ops.add("<")
    for pattern in (("se", "kam"), ("से", "कम")):
        if after(*pattern):
            ops.add("<")
    for pattern in (("less", "than"), ("below",), ("under",)):
        if before(*pattern):
            ops.add("<")
    if len(ops) != 1:
        return None
    return amount, next(iter(ops))


def _check_unambiguous_balance_threshold(utterance: str, schema: Schema, rules: Any) -> None:
    """Reject candidates contradicting one explicit balance threshold.

    Never rewrites model output: a mismatch (wrong operator, wrong amount,
    or no balance threshold at all) fails closed with a rephrase hint.
    Semantically equivalent reformulations (for example ">= amount+1")
    are also rejected by this intentionally narrow check.
    """
    detected = _unambiguous_balance_threshold(utterance)
    if detected is None:
        return
    amount, expected_op = detected
    balance_fields = {
        qualified for qualified, _spec in schema.iter_fields()
        if qualified.rsplit(".", 1)[-1] == "balance"
    }
    if not balance_fields:
        return
    atoms: list[tuple[str, int]] = []

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            if (
                node.get("field") in balance_fields
                and node.get("op") in (">", ">=", "<", "<=")
                and type(node.get("value")) is int
            ):
                atoms.append((node["op"], node["value"]))
            for value in node.values():
                walk(value)
        elif isinstance(node, (list, tuple)):
            for item in node:
                walk(item)

    walk(rules)
    rephrase = "rephrase with one clear amount and comparison (for example 'se zyada' for strict >, 'ya zyada' for inclusive >=) and retry"
    if not atoms:
        raise SarvamError(
            f"balance threshold mismatch: utterance states one explicit "
            f"'{expected_op} {amount}' comparison but candidate has no balance "
            f"threshold; {rephrase}"
        )
    for op, value in atoms:
        if op != expected_op or value != amount:
            raise SarvamError(
                f"balance threshold mismatch: utterance states '{expected_op} {amount}' "
                f"but candidate uses '{op} {value}'; {rephrase}"
            )


def candidate_json_schema(schema: Schema) -> dict[str, Any]:
    """JSON Schema for structured outputs with per-field discriminated atoms.

    Generation is constrained to exact schema field paths, operators and
    values; compiler.compile_program still validates every candidate and
    remains the strict authority on legality. ``rules`` may be empty so a
    clause whose restriction cannot be expressed exactly yields no rule
    (downstream parsing then fails closed) instead of a broader rule that
    silently drops the restriction.
    """
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["rules"],
        "properties": {
            "rules": {
                "type": "array",
                "minItems": 0,
                "items": {"$ref": "#/$defs/rule"},
            }
        },
        "$defs": {
            "formula": {
                "anyOf": [
                    *_atom_schemas(schema),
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
    allowed_events = "\n".join(f'- "{event}"' for event in schema.events)
    system = (
        SYSTEM_PROMPT.replace("<<ALLOWED_EVENTS>>", allowed_events)
        .replace("<<ALLOWED_FIELDS>>", _allowed_fields_text(schema))
        .replace("<<SCHEMA_JSON>>", json.dumps(schema.to_dict(), ensure_ascii=False, sort_keys=True))
    )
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

    def _request_raw(
        self,
        method: str,
        path: str,
        *,
        data: bytes | None = None,
        content_type: str | None = None,
        accept: str = "application/json",
        extra_headers: Mapping[str, str] | None = None,
    ) -> bytes:
        headers: dict[str, str] = {
            "api-subscription-key": self._api_key,
            "Accept": accept,
        }
        if content_type:
            headers["Content-Type"] = content_type
        if extra_headers:
            headers.update(extra_headers)
        req = request.Request(
            f"{self._base_url}{path}",
            data=data,
            method=method,
            headers=headers,
        )
        try:
            with request.urlopen(req, timeout=self._timeout) as response:
                raw = response.read()
                encoding = (response.headers.get("Content-Encoding") or "").lower()
                if encoding == "gzip" or raw[:2] == b"\x1f\x8b":
                    try:
                        return gzip.decompress(raw)
                    except OSError:
                        return raw
                return raw
        except error.HTTPError as exc:
            try:
                detail = exc.read().decode("utf-8", errors="replace")[:500]
            except Exception:
                detail = ""
            raise SarvamError(f"{method} {path} failed with HTTP {exc.code}: {detail}") from exc
        except TimeoutError as exc:
            # urllib surfaces a read/connect timeout as a bare TimeoutError
            # (socket.timeout is an alias since Python 3.10). Report only the
            # path and budget: never the request, headers or API key.
            raise SarvamTimeoutError(
                f"{method} {path} timed out after {self._timeout:g} seconds"
            ) from exc
        except error.URLError as exc:
            if isinstance(exc.reason, TimeoutError):
                raise SarvamTimeoutError(
                    f"{method} {path} timed out after {self._timeout:g} seconds"
                ) from exc
            raise SarvamError(f"{method} {path} failed: {exc.reason}") from exc

    def _request(self, path: str, *, data: bytes, content_type: str, accept: str = "application/json") -> bytes:
        return self._request_raw("POST", path, data=data, content_type=content_type, accept=accept)

    def _decode_json(self, raw: bytes, label: str) -> dict[str, Any]:
        try:
            parsed = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise SarvamError(f"{label} returned non-JSON response") from exc
        if not isinstance(parsed, dict):
            raise SarvamError(f"{label} response must be a JSON object")
        return parsed

    def _get_json(self, path: str) -> dict[str, Any]:
        return self._decode_json(self._request_raw("GET", path, accept="application/json"), f"GET {path}")

    def _post_json(self, path: str, payload: Mapping[str, Any]) -> dict[str, Any]:
        raw = self._request(
            path,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            content_type="application/json",
        )
        return self._decode_json(raw, f"POST {path}")

    def _post_file_json(
        self,
        path: str,
        file_path: str | os.PathLike[str],
        fields: Mapping[str, str],
        label: str,
        *,
        extra_headers: Mapping[str, str] | None = None,
    ) -> dict[str, Any]:
        p = Path(file_path)
        content_type = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
        body, multipart_type = _multipart(fields, {"file": (p.name, p.read_bytes(), content_type)})
        if extra_headers:
            raw = self._request_raw("POST", path, data=body, content_type=multipart_type, extra_headers=extra_headers)
        else:
            raw = self._request(path, data=body, content_type=multipart_type)
        return self._decode_json(raw, label)

    def parse_rules(
        self,
        utterance: str,
        schema: Schema,
        lang_hint: str | None = None,
        model: str = DEFAULT_CHAT_MODEL,
    ) -> list[dict[str, Any]]:
        """Ask the chat model for candidate rule templates (untrusted)."""
        payload = {
            "model": model,
            # Deterministic extraction; standard chat-completions parameter.
            "temperature": 0,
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
        _check_unambiguous_balance_threshold(utterance, schema, parsed["rules"])
        return parsed["rules"]

    def transcribe(
        self,
        audio_path: str | os.PathLike[str],
        language_code: str = "unknown",
        mode: str = "codemix",
        model: str = DEFAULT_STT_MODEL,
    ) -> dict[str, Any]:
        """Speech -> text via Saaras v4 (default mode keeps Indic/English codemix)."""
        return self._post_file_json(
            "/speech-to-text",
            audio_path,
            {"model": model, "mode": mode, "language_code": language_code},
            "speech-to-text",
        )

    def synthesize(
        self,
        text: str,
        language_code: str = "hi-IN",
        speaker: str | None = None,
        model: str | None = None,
        *,
        enable_preprocessing: bool = False,
    ) -> bytes:
        """Text -> WAV bytes via Bulbul v4 Flash (or verified v3 speaker for added Indic langs).

        Pass model=DEFAULT_TTS_PRO_MODEL for recorded narration: same endpoint,
        500-char limit (tags included), emotion/sound tags in text, ~90s client
        timeout (the client default), limited access (422 if not enabled).
        """
        if model is None:
            if speaker or language_code in DEFAULT_SPEAKERS:
                chosen_model = DEFAULT_TTS_MODEL
                chosen_speaker = speaker or DEFAULT_SPEAKERS.get(language_code)
            elif language_code in DEFAULT_V3_SPEAKERS:
                chosen_model = DEFAULT_TTS_FALLBACK_MODEL
                chosen_speaker = DEFAULT_V3_SPEAKERS[language_code]
            else:
                raise ValueError(f"no default speaker for {language_code!r}; pass speaker= explicitly")
        else:
            chosen_model = model
            if speaker:
                chosen_speaker = speaker
            elif chosen_model == DEFAULT_TTS_FALLBACK_MODEL:
                chosen_speaker = DEFAULT_V3_SPEAKERS.get(language_code)
            else:
                chosen_speaker = DEFAULT_SPEAKERS.get(language_code)
        if not chosen_speaker:
            raise ValueError(f"no default speaker for {language_code!r}; pass speaker= explicitly")
        if chosen_model == DEFAULT_TTS_PRO_MODEL and len(text) > PRO_TTS_TEXT_LIMIT:
            raise ValueError(
                f"{DEFAULT_TTS_PRO_MODEL} accepts at most {PRO_TTS_TEXT_LIMIT} characters per request "
                f"(tags included); split at sentence boundaries and repeat the emotion tag per part — got {len(text)}"
            )
        payload: dict[str, Any] = {
            "model": chosen_model,
            "text": text,
            "language_code": language_code,
            "speaker": chosen_speaker,
        }
        if enable_preprocessing:
            payload["enable_preprocessing"] = True
        response = self._post_json("/text-to-speech", payload)
        audios = response.get("audios")
        if not isinstance(audios, list) or not audios:
            raise SarvamError("text-to-speech response has no audios")
        try:
            return base64.b64decode(audios[0])
        except (ValueError, TypeError) as exc:
            raise SarvamError("text-to-speech returned invalid base64 audio") from exc

    # -- Product 4: Mayura / Sarvam Translate (POST /translate) --------------

    def translate(
        self,
        text: str,
        source_language_code: str = "en-IN",
        target_language_code: str = "hi-IN",
        *,
        model: str = DEFAULT_TRANSLATE_MODEL,
        mode: str = "modern-colloquial",
        numerals_format: str = "international",
        output_script: str | None = None,
    ) -> dict[str, Any]:
        """Translate short text using Mayura or Sarvam-Translate."""
        if not text or not text.strip():
            raise ValueError("text must be non-empty")
        max_len = 1000 if model == "mayura:v1" else 2000
        if len(text) > max_len:
            raise ValueError(f"text exceeds {max_len} characters for {model}")
        if model == "mayura:v1" and target_language_code not in TRANSLATE_SUPPORTED_LANGS:
            raise ValueError(f"unsupported mayura:v1 target_language_code {target_language_code!r}")
        payload: dict[str, Any] = {
            "input": text,
            "source_language_code": source_language_code,
            "target_language_code": target_language_code,
            "model": model,
            "numerals_format": numerals_format,
        }
        if model == "mayura:v1":
            payload["mode"] = mode
            if output_script is not None:
                payload["output_script"] = output_script
        response = self._post_json("/translate", payload)
        translated = response.get("translated_text")
        if not isinstance(translated, str) or not translated.strip():
            raise SarvamError("translate response has no translated_text")
        return response

    def translate_locked(
        self,
        text: str,
        *,
        protected_values: list[str] | tuple[str, ...] = (),
        source_language_code: str = "en-IN",
        target_language_code: str = "hi-IN",
        model: str = DEFAULT_TRANSLATE_MODEL,
        mode: str = "modern-colloquial",
        output_script: str | None = None,
    ) -> dict[str, Any]:
        """Translate text while locking deterministic tokens (amounts, names, IDs).

        Every protected literal is replaced with a unique sentinel before the
        API call and restored afterwards only if every sentinel survives
        exactly once. Otherwise raises SarvamError (fail-closed).
        """
        auto_tokens = re.findall(r"(?:₹[\d,]+|rcpt_[a-f0-9]+|\bR\d+\b)", text)
        candidates = list(dict.fromkeys([*(v for v in protected_values if v), *auto_tokens]))
        # Replace longest first so overlapping tokens do not partially mask each other.
        candidates.sort(key=len, reverse=True)
        masked = text
        mapping: list[tuple[str, str]] = []
        for token in candidates:
            if token not in masked:
                continue
            sentinel = f"[[JG{len(mapping)}]]"
            masked = masked.replace(token, sentinel)
            mapping.append((sentinel, token))

        response = self.translate(
            masked,
            source_language_code=source_language_code,
            target_language_code=target_language_code,
            model=model,
            mode=mode,
            numerals_format="international",
            output_script=output_script,
        )
        out = response["translated_text"]
        for sentinel, token in mapping:
            count = out.count(sentinel)
            if count != 1:
                raise SarvamError(
                    f"translation integrity check failed: locked token {token!r} "
                    f"(sentinel {sentinel}) appeared {count} times instead of 1"
                )
        for sentinel, token in mapping:
            out = out.replace(sentinel, token)
        return {
            "translated_text": out,
            "source_language_code": response.get("source_language_code", source_language_code),
            "target_language_code": target_language_code,
            "model": model,
            "locked_tokens": [tok for _, tok in mapping],
            "request_id": response.get("request_id"),
        }

    # -- Product 5: Sarvam Prism Decisions API (POST /v2/systemone) ----------

    def decide(
        self,
        state: Any,
        questions: Mapping[str, Mapping[str, Any]],
        model: str = DEFAULT_PRISM_MODEL,
    ) -> dict[str, Any]:
        """Call Sarvam Prism / Clef Decisions API for calibrated probabilities."""
        if state is None:
            raise ValueError("state must not be None")
        if not questions:
            raise ValueError("questions must be non-empty")
        response = self._post_json(
            "/v2/systemone",
            {"model": model, "state": state, "questions": dict(questions)},
        )
        answers = response.get("answers")
        if not isinstance(answers, Mapping):
            raise SarvamError("decisions API response has no answers object")
        return response

    def classify_clarification_answer(
        self,
        question: str,
        answer: str,
        *,
        threshold: float = 0.80,
        model: str = DEFAULT_PRISM_MODEL,
    ) -> dict[str, Any]:
        """Classify a clarification reply with calibrated probability (fail-closed)."""
        response = self.decide(
            state={"question": question, "reply": answer},
            questions={
                "intent": {
                    "type": "choice",
                    "instructions": (
                        "Did the shopkeeper say to SEND/NOTIFY or to SUPPRESS/NOT SEND "
                        "the notification in this scenario, or is the reply ambiguous?"
                    ),
                    "criteria": {
                        "notify": "The user clearly wants to receive/send the notification.",
                        "suppress": "The user clearly wants to suppress/skip/stop the notification.",
                        "ambiguous": "The reply is unclear, conditional, sarcastic, mixed, or off-topic.",
                    },
                }
            },
            model=model,
        )
        ans = response["answers"].get("intent")
        if not isinstance(ans, Mapping) or ans.get("type") != "choice":
            raise SarvamError("decisions API missing valid choice answer for intent")
        choice = ans.get("choice")
        probs = ans.get("probabilities") or {}
        top_prob = probs.get(choice) if isinstance(probs, Mapping) else None
        if not isinstance(top_prob, (int, float)):
            raise SarvamError("decisions API missing probability for selected choice")
        above = choice in ("notify", "suppress") and top_prob >= threshold
        decision: bool | None = (choice == "notify") if above else None
        return {
            "decision": decision,
            "choice": choice,
            "probability": float(top_prob),
            "confidence": ans.get("confidence"),
            "probabilities": dict(probs),
            "threshold": threshold,
            "above_threshold": above,
            "model": response.get("model", model),
            "usage": response.get("usage"),
        }

    def gate_rule_utterance(
        self,
        utterance: str,
        *,
        threshold: float = 0.70,
        model: str = DEFAULT_PRISM_MODEL,
    ) -> dict[str, Any]:
        """Binary in-scope gate for whether an utterance states an enforceable rule."""
        response = self.decide(
            state=utterance,
            questions={
                "is_rule": {
                    "type": "noul",
                    "instructions": (
                        "Does this utterance state an enforceable shopkeeper rule about "
                        "sending or suppressing notifications or tagging customers based on "
                        "balance, name, day, hour, or payment received?"
                    ),
                    "criteria": {
                        "true": "States a condition and a notification/suppression/tag action.",
                        "false": "Greeting, question, chit-chat, or unrelated request.",
                    },
                }
            },
            model=model,
        )
        ans = response["answers"].get("is_rule")
        if not isinstance(ans, Mapping) or not isinstance(ans.get("noul"), (int, float)):
            raise SarvamError("decisions API missing valid noul answer for is_rule")
        prob = float(ans["noul"])
        return {
            "in_scope": prob >= threshold,
            "probability": prob,
            "threshold": threshold,
            "model": response.get("model", model),
            "usage": response.get("usage"),
        }

    # -- Product 6: Token Factory Embeddings (POST /v2/embeddings) -----------

    def embed(
        self,
        texts: list[str] | tuple[str, ...],
        *,
        task_prefix: str = "task: sentence similarity | query:",
        model: str = DEFAULT_EMBEDDINGS_MODEL,
    ) -> list[list[float]]:
        """Embed texts via EmbeddingGemma 2 (returns normalized 768-d vectors)."""
        if not texts or not all(isinstance(t, str) and t.strip() for t in texts):
            raise ValueError("texts must be a non-empty list of non-empty strings")
        prefixed = [f"{task_prefix} {t}" if task_prefix else t for t in texts]
        response = self._post_json("/v2/embeddings", {"model": model, "input": prefixed})
        data = response.get("data")
        if not isinstance(data, list) or len(data) != len(texts):
            raise SarvamError("embeddings response length does not match input")
        ordered = sorted(data, key=lambda item: item.get("index", 0))
        vectors: list[list[float]] = []
        for item in ordered:
            vec = item.get("embedding")
            if not isinstance(vec, list) or not vec:
                raise SarvamError("embeddings response missing embedding vector")
            vectors.append([float(x) for x in vec])
        return vectors

    # -- Product 7: Dictate (POST /v2/dictate) -------------------------------

    def dictate(
        self,
        audio_path: str | os.PathLike[str],
        *,
        language_code: str = "auto",
        model: str = DEFAULT_DICTATE_MODEL,
    ) -> dict[str, Any]:
        """Convert audio note into clean, punctuated text via Sarvam Dictate."""
        return self._post_file_json(
            "/v2/dictate",
            audio_path,
            {"model": model, "language_code": dictate_language_code(language_code)},
            "dictate",
        )

    # -- Product 8: Document AI (POST /doc-ai/v1/job/parse) ------------------

    def submit_doc_parse(
        self,
        file_path: str | os.PathLike[str],
        *,
        language: str = "hi-IN",
        output_format: str = "md",
        content_type: str = "printed",
        model: str = DEFAULT_DOC_AI_MODEL,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        """Submit an async Document AI Parse job for a policy sheet PDF/image."""
        if output_format not in ("html", "md", "json"):
            raise ValueError("output_format must be one of 'html', 'md', 'json'")
        if content_type not in ("printed", "handwritten", "mixed"):
            raise ValueError("content_type must be one of 'printed', 'handwritten', 'mixed'")
        headers = {"Idempotency-Key": idempotency_key} if idempotency_key else None
        parsed = self._post_file_json(
            "/doc-ai/v1/job/parse",
            file_path,
            {"language": language, "output_format": output_format, "content_type": content_type, "model": model},
            "doc-ai parse",
            extra_headers=headers,
        )
        if not parsed.get("job_id"):
            raise SarvamError("doc-ai parse response missing job_id")
        return parsed

    def get_doc_status(self, job_id: str) -> dict[str, Any]:
        return self._get_json(f"/doc-ai/v1/job/{job_id}/status")

    def get_doc_results(self, job_id: str) -> dict[str, Any]:
        return self._get_json(f"/doc-ai/v1/job/{job_id}/results")

    def parse_document_text(
        self,
        file_path: str | os.PathLike[str],
        *,
        language: str = "hi-IN",
        content_type: str = "printed",
        poll_interval: float = 2.0,
        max_wait: float = 60.0,
    ) -> dict[str, Any]:
        """Submit, poll until terminal state, and return ordered text blocks."""
        job = self.submit_doc_parse(file_path, language=language, content_type=content_type)
        job_id = job["job_id"]
        deadline = time.monotonic() + max_wait
        status_doc = job
        while status_doc.get("status") not in DOC_AI_TERMINAL_STATES:
            if time.monotonic() >= deadline:
                raise SarvamTimeoutError(f"doc-ai job {job_id} did not finish within {max_wait:g}s")
            time.sleep(poll_interval)
            status_doc = self.get_doc_status(job_id)
        if status_doc.get("status") not in ("completed", "partially_completed"):
            raise SarvamError(f"doc-ai job {job_id} ended with status {status_doc.get('status')!r}")
        results = self.get_doc_results(job_id)
        return {
            "job_id": job_id,
            "status": status_doc.get("status"),
            "blocks": extract_doc_ai_text_blocks(results),
            "usage": status_doc.get("usage"),
        }

    # -- Product 10: Content Studio Dubbing (POST /dubbing/jobs) -------------

    def create_dubbing_job(
        self,
        source_language_code: str,
        target_language_codes: list[str] | tuple[str, ...],
        *,
        export_options: list[str] | tuple[str, ...] = ("video", "srt"),
        voice_cloning: bool = True,
        voice_id: str | None = None,
        num_speakers: int = 1,
        disable_watermark: bool = False,
        register: str | None = None,
        editor_flow: bool = False,
        job_name: str | None = None,
    ) -> dict[str, Any]:
        """Create a Content Studio dubbing job (API default editor_flow=False)."""
        src = dubbing_language_code(source_language_code, allow_auto=True)
        if not target_language_codes:
            raise ValueError("target_language_codes must be non-empty")
        targets = list(dict.fromkeys(dubbing_language_code(c) for c in target_language_codes))
        bad_targets = [c for c in targets if c not in DUBBING_TARGET_LANGS]
        if bad_targets:
            raise ValueError(f"unsupported dubbing target language(s): {bad_targets}")
        if src != "auto" and src in targets:
            raise ValueError(f"source language {src!r} must not appear in target_language_codes")
        bad_exports = [opt for opt in export_options if opt not in DUBBING_EXPORT_OPTIONS]
        if not export_options or bad_exports:
            raise ValueError(f"invalid export_options: {list(export_options)!r}")
        if type(num_speakers) is not int or num_speakers < 1:
            raise ValueError("num_speakers must be a positive integer")
        payload: dict[str, Any] = {
            "src_lang": src,
            "target_langs": targets,
            "export_options": list(export_options),
            "voice_cloning": bool(voice_cloning),
            "num_speakers": num_speakers,
            "disable_watermark": bool(disable_watermark),
            "editor_flow": bool(editor_flow),
        }
        if voice_id is not None:
            payload["voice_id"] = voice_id
        if register is not None:
            payload["register"] = register
        if job_name is not None:
            payload["job_name"] = job_name
        response = self._post_json("/dubbing/jobs", payload)
        data = response.get("data")
        if not isinstance(data, Mapping) or not data.get("job_id") or not data.get("upload_url"):
            raise SarvamError("dubbing create response missing data.job_id or data.upload_url")
        return response

    def upload_dubbing_media(self, upload_url: str, file_path: str | os.PathLike[str]) -> None:
        """PUT raw media to the signed upload_url WITHOUT sending api-subscription-key."""
        if not upload_url.startswith("https://"):
            raise ValueError("dubbing upload_url must be https://")
        path = Path(file_path)
        mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        req = request.Request(
            upload_url,
            data=path.read_bytes(),
            method="PUT",
            headers={"Content-Type": mime, "x-ms-blob-type": "BlockBlob"},
        )
        try:
            with request.urlopen(req, timeout=self._timeout):
                return
        except error.HTTPError as exc:
            raise SarvamError(f"dubbing media upload failed with HTTP {exc.code}") from exc
        except error.URLError as exc:
            raise SarvamError(f"dubbing media upload failed: {exc.reason}") from exc

    def start_dubbing_job(self, job_id: str) -> dict[str, Any]:
        return self._post_json(f"/dubbing/jobs/{job_id}/start", {})

    def get_dubbing_status(self, job_id: str) -> dict[str, Any]:
        return self._get_json(f"/dubbing/jobs/{job_id}/live-status")

    def get_dubbing_exports(self, job_id: str, *, limit: int = 100) -> dict[str, Any]:
        if type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError("limit must be an integer in [1, 100]")
        return self._get_json(f"/dubbing/jobs/{job_id}/export-status?limit={limit}")


def cross_check_extraction(
    client: SarvamClient,
    utterance: str,
    schema: Schema,
    *,
    lang_hint: str | None = None,
    primary_model: str = DEFAULT_CHAT_MODEL,
    secondary_model: str = DEFAULT_TOKEN_FACTORY_MODEL,
) -> dict[str, Any]:
    """Cross-model consensus check: Sarvam 105B vs a Token Factory model via Z3 diff.

    Compiles both untrusted candidate lists through the strict compiler and
    proves whether they agree behaviorally. On disagreement, returns Z3's
    concrete counterexample instead of silently trusting either LLM.
    """
    from .compiler import CompileError, compile_program
    from .ir import semantic_fingerprint
    from .verifier import analyze, semantic_diff

    def _compile_with(model: str):
        parser = SarvamParser(client, model=model)
        raw_rules = parser.parse(utterance, schema, lang_hint=lang_hint)
        program = compile_program({"rules": raw_rules}, schema)
        return program, semantic_fingerprint(program), analyze(program)

    primary_prog, primary_fp, primary_analysis = _compile_with(primary_model)
    try:
        secondary_prog, secondary_fp, secondary_analysis = _compile_with(secondary_model)
    except (SarvamError, CompileError) as exc:
        return {
            "agreed": False,
            "status": "secondary_failed",
            "primary_model": primary_model,
            "secondary_model": secondary_model,
            "primary_fingerprint": primary_fp,
            "primary_program": primary_prog.to_dict(),
            "secondary_error": str(exc),
            "differences": [],
        }

    if primary_fp == secondary_fp:
        status = "exact_match"
        agreed = True
        diffs: list[dict[str, Any]] = []
    elif primary_analysis.conflicts or secondary_analysis.conflicts:
        status = "conflicted"
        agreed = False
        diffs = []
    else:
        report = semantic_diff(primary_prog, secondary_prog)
        agreed = report.equivalent
        status = "behavioral_equiv" if agreed else "disagreement"
        diffs = [d.to_dict() for d in report.differences]

    return {
        "agreed": agreed,
        "status": status,
        "primary_model": primary_model,
        "secondary_model": secondary_model,
        "primary_fingerprint": primary_fp,
        "secondary_fingerprint": secondary_fp,
        "primary_program": primary_prog.to_dict(),
        "secondary_program": secondary_prog.to_dict(),
        "differences": diffs,
    }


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
        if not raw_rules:
            # The JSON schema permits an empty rules list so an inexpressible
            # clause yields no rule; fail loudly here instead of letting a
            # direct caller (or a multi-utterance loop) silently omit it.
            raise SarvamError(
                "model returned no rules for an utterance; "
                "refusing to silently omit it (unsupported or ambiguous clause)"
            )
        _check_unambiguous_balance_threshold(utterance, schema, raw_rules)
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
