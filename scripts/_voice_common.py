"""Shared secret redaction and call-budget proxy for voice QA scripts."""
from __future__ import annotations

import os
import re
from typing import Any, Callable

from jugaad.ir import Schema
from jugaad.sarvam import DEFAULT_CHAT_MODEL, DEFAULT_STT_MODEL, DEFAULT_TTS_MODEL

_HEADER_SECRET_RE = re.compile(
    r"(?i)(api-subscription-key|authorization)\s*[:=]\s*([^\s,;'\"]+)"
)


def redact_secret(text: str, secret: str | None = None, *, limit: int = 600) -> str:
    cleaned = text.replace(secret, "[REDACTED]") if secret else text
    return _HEADER_SECRET_RE.sub(r"\1=[REDACTED]", cleaned)[:limit]


def compute_call_budget(rule_count: int, rules_synthetic: bool, answer_synthetic: bool) -> dict[str, int]:
    tts = (rule_count if rules_synthetic else 0) + 1 + (1 if answer_synthetic else 0)
    stt = rule_count + 1
    chat = rule_count
    return {"tts": tts, "stt": stt, "chat": chat, "total": tts + stt + chat}


class BudgetedSarvamClient:
    """Proxy around SarvamClient that counts calls and forbids retries/overruns."""

    def __init__(
        self,
        inner: Any,
        budget: dict[str, int],
        *,
        error_cls: type[Exception] = AssertionError,
        budget_error_cls: type[Exception] = AssertionError,
        on_tts: Callable[[int, bytes], None] | None = None,
    ):
        self._inner = inner
        self._budget = dict(budget)
        self._error_cls = error_cls
        self._budget_error_cls = budget_error_cls
        self._on_tts = on_tts
        self.counts = {"tts": 0, "stt": 0, "chat": 0}

    def _consume(self, kind: str) -> None:
        if self.counts[kind] >= self._budget[kind]:
            raise self._budget_error_cls(
                f"{kind} call budget exceeded ({self.counts[kind]}/{self._budget[kind]}); retries are disabled"
            )
        self.counts[kind] += 1

    def synthesize(
        self,
        text: str,
        language_code: str = "hi-IN",
        speaker: str | None = None,
        model: str = DEFAULT_TTS_MODEL,
    ) -> bytes:
        self._consume("tts")
        audio = self._inner.synthesize(text, language_code=language_code, speaker=speaker, model=model)
        if not isinstance(audio, (bytes, bytearray)) or not audio:
            raise self._error_cls("Bulbul TTS returned empty audio bytes")
        data = bytes(audio)
        if self._on_tts is not None:
            self._on_tts(self.counts["tts"], data)
        return data

    def transcribe(
        self,
        audio_path: str | os.PathLike[str],
        language_code: str = "unknown",
        mode: str = "codemix",
        model: str = DEFAULT_STT_MODEL,
    ) -> dict[str, Any]:
        self._consume("stt")
        resp = self._inner.transcribe(audio_path, language_code=language_code, mode=mode, model=model)
        if not isinstance(resp, dict):
            raise self._error_cls("Saaras STT returned non-object response")
        return resp

    def parse_rules(
        self,
        utterance: str,
        schema: Schema,
        lang_hint: str | None = None,
        model: str = DEFAULT_CHAT_MODEL,
    ) -> list[dict[str, Any]]:
        self._consume("chat")
        return self._inner.parse_rules(utterance, schema, lang_hint=lang_hint, model=model)

    def used(self) -> dict[str, int]:
        return {**self.counts, "total": sum(self.counts.values())}
