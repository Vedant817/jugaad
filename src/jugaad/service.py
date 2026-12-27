"""HTTP service for JUGAAD: /compile /analyze /clarify /execute /explain /diff.

Trust boundary (unchanged from the library): the LLM/Sarvam front end only
proposes candidate rules; everything here goes through ``compile_program``,
``verifier.analyze`` and the deterministic runtime. Execution is fail-closed
on unresolved conflicts, dry-run never dispatches or persists, and real runs
are durable via :class:`jugaad.store.Store` (receipt + idempotency key commit
before dispatch; every dispatch attempt is recorded).

Stdlib only (``http.server``) so the service runs anywhere the library does.
"""
from __future__ import annotations

import base64
import copy
import hmac
import json
import os
import sqlite3
import sys
import tempfile
import threading
import time
import uuid
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable, Mapping
from urllib.parse import urlparse

from .compiler import CompileError, compile_program
from .explanation import (
    INDIAN_LANGS,
    LANGUAGE_METADATA,
    SUPPORTED_LANGS,
    ClarificationError,
    clarification_question,
    explain_conflict,
    explain_diff,
    explain_receipt,
    interpret_answer,
    localize_with_sarvam,
    resolve_from_answer,
)
from .agent_tools import (
    SAMVAAD_SIGNATURE_HEADER,
    SAMVAAD_TIMESTAMP_HEADER,
    build_agent_openapi_spec,
    build_voice_agent_blueprint,
    compute_samvaad_signature,
    verify_samvaad_signature,
)
from .fixtures import list_sessions, load_schema
from .ir import Program, Schema, canonical_json, semantic_fingerprint
from .parsers import FixtureParser, ParseError, compile_session, compile_utterances
from .runtime import AmbiguousProgramError, StateError, plan_execution
from .store import DuplicateKeyError, Store, open_store
from .verifier import (
    ConflictedProgramError,
    ResolutionError,
    SchemaMismatchError,
    VerificationError,
    VerificationTimeoutError,
    analyze,
    semantic_diff,
)

MAX_BODY_BYTES = 2 * 1024 * 1024
MAX_TRANSCRIBE_BODY_BYTES = 16 * 1024 * 1024
MAX_UTTERANCES = 20
MAX_RULES = 200


class ServiceError(Exception):
    def __init__(self, status: int, error_type: str, message: str, diagnostics: list | None = None):
        super().__init__(message)
        self.status = status
        self.error_type = error_type
        self.message = message
        self.diagnostics = diagnostics

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"error": {"type": self.error_type, "message": self.message}}
        if self.diagnostics is not None:
            out["error"]["diagnostics"] = self.diagnostics
        return out


def _diag_dicts(exc: CompileError) -> list[dict[str, Any]]:
    return [{"code": d.code, "path": d.path, "message": d.message} for d in exc.diagnostics]


Dispatcher = Callable[[Mapping[str, Any], Mapping[str, Any]], None]


class JugaadService:
    """Application logic, independent of HTTP (directly unit-testable)."""

    def __init__(
        self,
        store: Store | None = None,
        *,
        schema: Schema | None = None,
        sarvam_client: Any | None = None,
        dispatcher: Dispatcher | None = None,
    ):
        self.store = store or Store(":memory:")
        self.schema = schema or load_schema()
        self._sarvam_client = sarvam_client
        self.dispatched: list[tuple[dict[str, Any], dict[str, Any]]] = []
        self.call_events: list[dict[str, Any]] = []
        self._dispatcher: Dispatcher = dispatcher or self._record_dispatch

    # -- helpers ------------------------------------------------------------

    def _record_dispatch(self, action: Mapping[str, Any], context: Mapping[str, Any]) -> None:
        self.dispatched.append((dict(action), dict(context)))

    def sarvam_configured(self) -> bool:
        return self._sarvam_client is not None or bool(os.environ.get("SARVAM_API_KEY"))

    def _sarvam(self):
        if self._sarvam_client is None:
            from .sarvam import SarvamClient

            try:
                self._sarvam_client = SarvamClient()
            except Exception as exc:  # MissingAPIKeyError
                raise ServiceError(503, "SarvamUnavailable", str(exc)) from exc
        return self._sarvam_client

    def _schema_from(self, payload: Mapping[str, Any]) -> Schema:
        raw = payload.get("schema")
        if raw is None:
            return self.schema
        try:
            return Schema.from_dict(raw)
        except Exception as exc:
            raise ServiceError(400, "SchemaError", str(exc)) from exc

    def _store_program(self, program: Program) -> str:
        fp = semantic_fingerprint(program)
        self.store.put_program(fp, program.schema.to_dict(), program.to_dict())
        return fp

    def resolve_program(self, payload: Mapping[str, Any]) -> Program:
        """Accept exactly one program source: fingerprint | session | inline program."""
        sources = [k for k in ("fingerprint", "session", "program") if payload.get(k) is not None]
        if len(sources) != 1:
            raise ServiceError(
                400, "BadRequest",
                "provide exactly one of: fingerprint, session, program",
            )
        if "fingerprint" in sources:
            found = self.store.get_program(str(payload["fingerprint"]))
            if found is None:
                raise ServiceError(404, "NotFound", f"unknown program fingerprint {payload['fingerprint']!r}")
            schema_dict, program_dict = found
            try:
                return compile_program(program_dict, Schema.from_dict(schema_dict))
            except CompileError as exc:
                raise ServiceError(422, "CompileError", str(exc), _diag_dicts(exc)) from exc
        if "session" in sources:
            try:
                return compile_session(str(payload["session"]), self._schema_from(payload)).program
            except FileNotFoundError as exc:
                raise ServiceError(404, "NotFound", str(exc)) from exc
            except CompileError as exc:
                raise ServiceError(422, "CompileError", str(exc), _diag_dicts(exc)) from exc
        raw = payload["program"]
        if not isinstance(raw, Mapping) or not isinstance(raw.get("rules"), list):
            raise ServiceError(400, "BadRequest", "program must be an object with a rules list")
        if len(raw["rules"]) > MAX_RULES:
            raise ServiceError(400, "BadRequest", f"at most {MAX_RULES} rules per program")
        try:
            return compile_program(raw, self._schema_from(payload))
        except CompileError as exc:
            raise ServiceError(422, "CompileError", str(exc), _diag_dicts(exc)) from exc

    # -- endpoints ----------------------------------------------------------

    def health(self) -> dict[str, Any]:
        from .sarvam import SARVAM_PRODUCTS

        return {
            "ok": True,
            "service": "jugaad",
            "sarvam_configured": self.sarvam_configured(),
            "default_parser": "sarvam" if self.sarvam_configured() else "fixture",
            "sessions": list_sessions(),
            "indian_languages_count": len(INDIAN_LANGS),
            "supported_languages": list(SUPPORTED_LANGS),
            "sarvam_products_count": len(SARVAM_PRODUCTS),
            "execute_auth_required": bool(os.environ.get("JUGAAD_EXECUTE_TOKEN") or os.environ.get("JUGAAD_AGENT_TOKEN")),
            "samvaad_webhook_auth_required": bool(os.environ.get("JUGAAD_SAMVAAD_WEBHOOK_SECRET")),
            "managed_agents_client_available": True,
            "counts": self.store.counts(),
        }

    def languages(self) -> dict[str, Any]:
        from .sarvam import DEFAULT_SPEAKERS, DEFAULT_TTS_FALLBACK_MODEL, DEFAULT_TTS_MODEL, DEFAULT_V3_SPEAKERS

        items: list[dict[str, Any]] = []
        for code in SUPPORTED_LANGS:
            meta = dict(LANGUAGE_METADATA[code])
            tts_lang = meta["tts_lang"]
            if tts_lang in DEFAULT_SPEAKERS:
                tts_model = DEFAULT_TTS_MODEL
                tts_speaker = DEFAULT_SPEAKERS[tts_lang]
            else:
                tts_model = DEFAULT_TTS_FALLBACK_MODEL
                tts_speaker = DEFAULT_V3_SPEAKERS.get(tts_lang)
            items.append({"code": code, **meta, "tts_model": tts_model, "tts_speaker": tts_speaker})
        return {"indian_languages_count": len(INDIAN_LANGS), "languages": items}

    def sarvam_products(self) -> dict[str, Any]:
        from .sarvam import SARVAM_PRODUCTS

        return {
            "sarvam_configured": self.sarvam_configured(),
            "count": len(SARVAM_PRODUCTS),
            "products": [dict(p) for p in SARVAM_PRODUCTS],
        }

    def compile(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        utterances = payload.get("utterances")
        if not isinstance(utterances, list) or not utterances or not all(isinstance(u, str) and u.strip() for u in utterances):
            raise ServiceError(400, "BadRequest", "utterances must be a non-empty list of strings")
        if len(utterances) > MAX_UTTERANCES:
            raise ServiceError(400, "BadRequest", f"at most {MAX_UTTERANCES} utterances per request")
        parser_name = str(payload.get("parser") or ("sarvam" if self.sarvam_configured() else "fixture"))
        if parser_name == "sarvam":
            from .sarvam import SarvamParser

            parser = SarvamParser(self._sarvam())
        elif parser_name == "fixture":
            parser = FixtureParser()
        else:
            raise ServiceError(400, "BadRequest", f"unknown parser {parser_name!r}; use 'fixture' or 'sarvam'")
        started = time.perf_counter()
        try:
            compilation = compile_utterances(
                utterances, self._schema_from(payload), parser=parser,
                lang_hint=payload.get("lang_hint") or None,
            )
        except ParseError as exc:
            raise ServiceError(422, "ParseError", str(exc)) from exc
        except CompileError as exc:
            raise ServiceError(422, "CompileError", str(exc), _diag_dicts(exc)) from exc
        except Exception as exc:  # SarvamError and friends
            from .sarvam import SarvamError

            if isinstance(exc, SarvamError):
                raise ServiceError(502, "SarvamError", str(exc)) from exc
            raise
        program = compilation.program
        fp = self._store_program(program)
        return {
            "fingerprint": fp,
            "schema": program.schema.to_dict(),
            "program": program.to_dict(),
            "parser": parser.name,
            "parse_results": [
                {"utterance": r.utterance, "lang": r.lang, "parser": r.parser, "rule_count": len(r.rules)}
                for r in compilation.parse_results
            ],
            "latency_ms": round((time.perf_counter() - started) * 1000, 2),
        }

    def analyze(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        program = self.resolve_program(payload)
        fp = self._store_program(program)
        started = time.perf_counter()
        try:
            report = analyze(program)
        except VerificationTimeoutError as exc:
            raise ServiceError(503, "VerificationTimeout", str(exc)) from exc
        except VerificationError as exc:
            raise ServiceError(502, "VerificationError", str(exc)) from exc
        lang = str(payload.get("lang") or "hi-Latn")
        return {
            "fingerprint": fp,
            "analysis": report.to_dict(),
            "explanations": [explain_conflict(program, c) for c in report.conflicts],
            "questions": [clarification_question(program, c, lang) for c in report.conflicts],
            "latency_ms": round((time.perf_counter() - started) * 1000, 2),
        }

    def clarify(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        program = self.resolve_program(payload)
        answer = payload.get("answer")
        if not isinstance(answer, str) or not answer.strip():
            raise ServiceError(400, "BadRequest", "answer must be a non-empty string")
        lang = str(payload.get("lang") or "hi-Latn")
        report = analyze(program)
        if not report.conflicts:
            raise ServiceError(409, "NoConflict", "program has no unresolved conflict to clarify")
        conflict = None
        wanted = payload.get("rules")
        if isinstance(wanted, list) and len(wanted) == 2:
            pair = set(str(x) for x in wanted)
            conflict = next((c for c in report.conflicts if {c.rule_a, c.rule_b} == pair), None)
            if conflict is None:
                raise ServiceError(404, "NotFound", f"no conflict between rules {wanted}")
        else:
            index = payload.get("conflict_index", 0)
            if type(index) is not int or not 0 <= index < len(report.conflicts):
                raise ServiceError(400, "BadRequest", f"conflict_index must be in [0, {len(report.conflicts)})")
            conflict = report.conflicts[index]
        question = clarification_question(program, conflict, lang)
        explanation = explain_conflict(program, conflict)
        prism_info: dict[str, Any] | None = None
        if payload.get("use_prism") is True and self.sarvam_configured():
            from .sarvam import SarvamError

            try:
                prism_info = self._sarvam().classify_clarification_answer(question, answer)
            except SarvamError as exc:
                raise ServiceError(502, "SarvamError", str(exc)) from exc
            if not prism_info["above_threshold"]:
                raise ServiceError(
                    422,
                    "ClarificationError",
                    f"Sarvam Prism judged reply as {prism_info['choice']!r} "
                    f"(p={prism_info['probability']:.2f} < {prism_info['threshold']:.2f}); please answer clearly",
                )
        try:
            if prism_info is not None and prism_info["decision"] is not None:
                from .verifier import resolve_conflict

                desired = prism_info["decision"]
                try:
                    local_choice = interpret_answer(answer)
                except ClarificationError:
                    # Prism can still handle speech outside the local cue list.
                    local_choice = None
                if local_choice is not None and local_choice != desired:
                    raise ClarificationError("Prism and the local answer disagree. Please clarify again.")
                matches = [
                    rid
                    for rid, val in ((conflict.rule_a, conflict.value_a), (conflict.rule_b, conflict.value_b))
                    if isinstance(val, bool) and val == desired
                ]
                if len(matches) != 1:
                    raise ClarificationError(
                        f"Prism decision {desired!r} does not select exactly one of {conflict.rule_a}/{conflict.rule_b}"
                    )
                preferred = matches[0]
                other = conflict.rule_b if preferred == conflict.rule_a else conflict.rule_a
                resolved = resolve_conflict(program, prefer_rule_id=preferred, other_rule_id=other)
            else:
                resolved, preferred = resolve_from_answer(program, conflict, answer)
        except ClarificationError as exc:
            raise ServiceError(422, "ClarificationError", str(exc)) from exc
        except ResolutionError as exc:
            raise ServiceError(409, "ResolutionError", str(exc)) from exc
        fp = self._store_program(resolved)
        out: dict[str, Any] = {
            "question": question,
            "conflict_explanation": explanation,
            "preferred_rule": preferred,
            "fingerprint": fp,
            "program": resolved.to_dict(),
            "analysis": analyze(resolved).to_dict(),
        }
        if prism_info is not None:
            out["prism"] = prism_info
        return out

    def _idempotent_replay_or_conflict(
        self,
        key: str,
        fingerprint: str,
        event: str,
        clean_state: Mapping[str, Any],
        fallback_program: Program,
    ) -> dict[str, Any]:
        stored = self.store.get_receipt_by_idempotency(key)
        if stored is None:
            raise ServiceError(409, "IdempotencyConflict", "receipt id collision")
        if not _same_canonical_request(stored, fingerprint, event, clean_state):
            raise ServiceError(
                409,
                "IdempotencyConflict",
                f"idempotency_key {key!r} was already used for a different program, event, or state",
            )
        replay = dict(stored)
        replay["replayed"] = True
        try:
            stored_program = self.resolve_program({"fingerprint": stored["program_fingerprint"]})
        except ServiceError:
            stored_program = fallback_program
        return {
            "receipt": replay,
            "explanation": explain_receipt(stored_program, _receipt_obj(replay, stored_program)),
            "dispatch_attempts": self.store.list_dispatch_attempts(stored["receipt_id"]),
        }

    def execute(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        program = self.resolve_program(payload)
        fp = self._store_program(program)
        event = payload.get("event")
        state = payload.get("state")
        if not isinstance(event, str) or not isinstance(state, Mapping):
            raise ServiceError(400, "BadRequest", "event (string) and state (object) are required")
        dry_run = bool(payload.get("dry_run", False))
        key = payload.get("idempotency_key")
        if key is not None and not isinstance(key, str):
            raise ServiceError(400, "BadRequest", "idempotency_key must be a string")
        if key == "":
            key = None

        try:
            report = analyze(program)
        except VerificationTimeoutError as exc:
            raise ServiceError(409, "VerificationTimeout", str(exc)) from exc
        except VerificationError as exc:
            raise ServiceError(502, "VerificationError", str(exc)) from exc
        if report.conflicts:
            raise ServiceError(409, "AmbiguousProgramError",
                               str(AmbiguousProgramError(report.conflicts)))

        try:
            receipt = plan_execution(program, event, state, dry_run=dry_run, idempotency_key=key)
        except StateError as exc:
            raise ServiceError(422, "StateError", str(exc)) from exc
        receipt_dict = receipt.to_dict()

        if not dry_run and key and self.store.get_receipt_by_idempotency(key) is not None:
            return self._idempotent_replay_or_conflict(key, fp, event, receipt.state, program)

        attempts: list[dict[str, Any]] = []
        if not dry_run:
            try:
                self.store.put_receipt(receipt_dict, key)
            except (sqlite3.IntegrityError, DuplicateKeyError):
                # Lost a race on the idempotency key: replay only if canonical request matches.
                if key:
                    return self._idempotent_replay_or_conflict(key, fp, event, receipt.state, program)
                raise ServiceError(409, "IdempotencyConflict", "receipt id collision") from None
            context = {"event": event, "receipt_id": receipt.receipt_id, "state": receipt.state}
            for action in receipt.actions:
                attempt_id = self.store.record_dispatch(receipt.receipt_id, dict(action), "pending")
                try:
                    self._dispatcher(action, context)
                    self.store.update_dispatch(attempt_id, "ok")
                    attempts.append({"action": dict(action), "status": "ok", "error": None})
                except Exception as exc:  # dispatcher failure is recorded, receipt stays durable
                    self.store.update_dispatch(attempt_id, "failed", str(exc))
                    attempts.append({"action": dict(action), "status": "failed", "error": str(exc)})
        return {"receipt": receipt_dict, "explanation": explain_receipt(program, receipt), "dispatch_attempts": attempts}

    def explain(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        receipt_id = payload.get("receipt_id")
        if receipt_id:
            stored = self.store.get_receipt(str(receipt_id))
            if stored is None:
                raise ServiceError(404, "NotFound", f"unknown receipt {receipt_id!r}")
            program = self.resolve_program({"fingerprint": stored["program_fingerprint"]})
            return {"receipt": stored, "explanation": explain_receipt(program, _receipt_obj(stored, program))}
        receipt_raw = payload.get("receipt")
        if not isinstance(receipt_raw, Mapping):
            raise ServiceError(400, "BadRequest", "provide receipt_id or receipt")
        program = self.resolve_program(payload)
        receipt = _receipt_obj(dict(receipt_raw), program)
        return {"receipt": receipt.to_dict(), "explanation": explain_receipt(program, receipt)}

    def diff(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        old_raw, new_raw = payload.get("old"), payload.get("new")
        if not isinstance(old_raw, Mapping) or not isinstance(new_raw, Mapping):
            raise ServiceError(400, "BadRequest", "old and new program sources are required")
        old = self.resolve_program(old_raw)
        new = self.resolve_program(new_raw)
        try:
            report = semantic_diff(old, new)
        except SchemaMismatchError as exc:
            raise ServiceError(409, "SchemaMismatchError", str(exc)) from exc
        except ConflictedProgramError as exc:
            raise ServiceError(409, "ConflictedProgramError", str(exc)) from exc
        except VerificationTimeoutError as exc:
            raise ServiceError(503, "VerificationTimeout", str(exc)) from exc
        except VerificationError as exc:
            raise ServiceError(502, "VerificationError", str(exc)) from exc
        return {"report": report.to_dict(), "explanations": [explain_diff(d) for d in report.differences]}

    def _call_sarvam(self, fn: Callable[[], Any]) -> Any:
        from .sarvam import SarvamError

        try:
            return fn()
        except SarvamError as exc:
            raise ServiceError(502, "SarvamError", str(exc)) from exc
        except ValueError as exc:
            raise ServiceError(400, "BadRequest", str(exc)) from exc

    def _with_temp_upload(
        self,
        payload: Mapping[str, Any],
        key: str,
        default_name: str,
        fn: Callable[[str], Any],
    ) -> Any:
        encoded = payload.get(key)
        if not isinstance(encoded, str) or not encoded:
            raise ServiceError(400, "BadRequest", f"{key} (string) is required")
        try:
            data = base64.b64decode(encoded, validate=True)
        except Exception as exc:
            raise ServiceError(400, "BadRequest", f"{key} is not valid base64") from exc
        filename = Path(str(payload.get("filename") or default_name)).name
        suffix = Path(filename).suffix or Path(default_name).suffix
        tmp = None
        try:
            with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as fh:
                fh.write(data)
                tmp = fh.name
            return self._call_sarvam(lambda: fn(tmp))
        finally:
            if tmp:
                Path(tmp).unlink(missing_ok=True)

    def transcribe(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        result = self._with_temp_upload(
            payload,
            "audio_base64",
            "audio.wav",
            lambda tmp: self._sarvam().transcribe(
                tmp,
                language_code=str(payload.get("language_code") or "unknown"),
                mode=str(payload.get("mode") or "codemix"),
            ),
        )
        return {
            "transcript": result.get("transcript", ""),
            "language_code": result.get("language_code"),
            "request_id": result.get("request_id"),
            "raw_keys": sorted(result.keys()),
        }

    def speak(self, payload: Mapping[str, Any]) -> bytes:
        text = payload.get("text")
        if not isinstance(text, str) or not text.strip():
            raise ServiceError(400, "BadRequest", "text must be a non-empty string")
        kwargs: dict[str, Any] = {
            "language_code": str(payload.get("language_code") or "hi-IN"),
            "speaker": payload.get("speaker") or None,
        }
        if payload.get("model"):
            kwargs["model"] = str(payload["model"])
        return self._call_sarvam(lambda: self._sarvam().synthesize(text, **kwargs))

    def translate(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        text = payload.get("text")
        if not isinstance(text, str) or not text.strip():
            raise ServiceError(400, "BadRequest", "text must be a non-empty string")
        target = str(payload.get("target_language_code") or "hi-IN")
        protected = payload.get("protected_values")
        protected_list = [str(v) for v in protected] if isinstance(protected, list) else []
        return self._call_sarvam(lambda: localize_with_sarvam(text, target, protected_list, self._sarvam()))

    def prism_classify(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        mode = str(payload.get("mode") or "clarify")
        threshold = payload.get("threshold")
        if mode == "gate":
            utterance = payload.get("utterance")
            if not isinstance(utterance, str) or not utterance.strip():
                raise ServiceError(400, "BadRequest", "utterance must be a non-empty string")
            return self._call_sarvam(
                lambda: self._sarvam().gate_rule_utterance(
                    utterance, threshold=float(threshold) if threshold is not None else 0.70
                )
            )
        if mode == "clarify":
            question = payload.get("question")
            answer = payload.get("answer")
            if not isinstance(question, str) or not isinstance(answer, str) or not answer.strip():
                raise ServiceError(400, "BadRequest", "question and answer strings are required")
            return self._call_sarvam(
                lambda: self._sarvam().classify_clarification_answer(
                    question, answer, threshold=float(threshold) if threshold is not None else 0.80
                )
            )
        raise ServiceError(400, "BadRequest", "mode must be 'clarify' or 'gate'")

    def consensus(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        from .sarvam import DEFAULT_CHAT_MODEL, DEFAULT_TOKEN_FACTORY_MODEL, cross_check_extraction

        utterance = payload.get("utterance")
        if not isinstance(utterance, str) or not utterance.strip():
            raise ServiceError(400, "BadRequest", "utterance must be a non-empty string")
        try:
            return self._call_sarvam(
                lambda: cross_check_extraction(
                    self._sarvam(),
                    utterance,
                    self._schema_from(payload),
                    lang_hint=payload.get("lang_hint") or None,
                    primary_model=str(payload.get("primary_model") or DEFAULT_CHAT_MODEL),
                    secondary_model=str(payload.get("secondary_model") or DEFAULT_TOKEN_FACTORY_MODEL),
                )
            )
        except CompileError as exc:
            raise ServiceError(422, "CompileError", str(exc), _diag_dicts(exc)) from exc

    def embeddings_similarity(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        texts = payload.get("texts")
        if not isinstance(texts, list) or len(texts) < 2 or not all(isinstance(t, str) and t.strip() for t in texts):
            raise ServiceError(400, "BadRequest", "texts must be a list of at least 2 non-empty strings")
        if len(texts) > MAX_UTTERANCES:
            raise ServiceError(400, "BadRequest", f"at most {MAX_UTTERANCES} texts per request")
        vectors = self._call_sarvam(lambda: self._sarvam().embed(texts))
        pairs = [
            {"i": i, "j": j, "cosine_similarity": round(sum(a * b for a, b in zip(vectors[i], vectors[j])), 4)}
            for i in range(len(vectors))
            for j in range(i + 1, len(vectors))
        ]
        pairs.sort(key=lambda item: item["cosine_similarity"], reverse=True)
        return {"count": len(texts), "dimension": len(vectors[0]), "pairs": pairs}

    def dictate(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        result = self._with_temp_upload(
            payload,
            "audio_base64",
            "note.wav",
            lambda tmp: self._sarvam().dictate(tmp, language_code=str(payload.get("language_code") or "auto")),
        )
        return {
            "text": result.get("text", ""),
            "transcript": result.get("transcript", ""),
            "request_id": result.get("request_id"),
        }

    def document_parse(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        wait = bool(payload.get("wait", True))
        language = str(payload.get("language") or "hi-IN")
        content_type = str(payload.get("content_type") or "printed")
        return self._with_temp_upload(
            payload,
            "file_base64",
            "policy.pdf",
            lambda tmp: (
                self._sarvam().parse_document_text(
                    tmp,
                    language=language,
                    content_type=content_type,
                    max_wait=min(float(payload.get("max_wait", 45.0)), 60.0),
                )
                if wait
                else self._sarvam().submit_doc_parse(tmp, language=language, content_type=content_type)
            ),
        )

    def dubbing_create(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        src = str(payload.get("source_language_code") or payload.get("src_lang") or "en-IN")
        targets = payload.get("target_language_codes") or payload.get("target_langs")
        if not isinstance(targets, list) or not all(isinstance(t, str) and t.strip() for t in targets):
            raise ServiceError(400, "BadRequest", "target_language_codes must be a non-empty list of strings")
        exports = payload.get("export_options") or ["video", "srt"]
        if not isinstance(exports, list) or not all(isinstance(e, str) for e in exports):
            raise ServiceError(400, "BadRequest", "export_options must be a list of strings")
        return self._call_sarvam(
            lambda: self._sarvam().create_dubbing_job(
                src,
                targets,
                export_options=exports,
                voice_cloning=bool(payload.get("voice_cloning", True)),
                voice_id=payload.get("voice_id") or None,
                num_speakers=int(payload.get("num_speakers", 1)),
                disable_watermark=bool(payload.get("disable_watermark", False)),
                register=payload.get("register") or None,
                editor_flow=False,
                job_name=payload.get("job_name") or None,
            )
        )

    def dubbing_status(self, job_id: str) -> dict[str, Any]:
        if not job_id or "/" in job_id or ".." in job_id:
            raise ServiceError(400, "BadRequest", "invalid dubbing job_id")
        return self._call_sarvam(
            lambda: {
                "live_status": self._sarvam().get_dubbing_status(job_id),
                "export_status": self._sarvam().get_dubbing_exports(job_id, limit=100),
            }
        )

    def agent_compile_and_verify(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        compiled = self.compile(
            {
                "utterances": payload.get("utterances"),
                "lang_hint": payload.get("lang") or payload.get("lang_hint"),
                "parser": payload.get("parser"),
            }
        )
        analyzed = self.analyze(
            {"fingerprint": compiled["fingerprint"], "lang": payload.get("lang") or "hi-Latn"}
        )
        return {
            "fingerprint": compiled["fingerprint"],
            "parser": compiled["parser"],
            "ok": analyzed["analysis"]["ok"],
            "conflicts": analyzed["analysis"]["conflicts"],
            "questions": analyzed["questions"],
            "explanations": analyzed["explanations"],
        }

    def agent_clarify(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        return self.clarify(payload)

    def agent_execute(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        return self.execute(
            {
                **payload,
                "dry_run": payload.get("dry_run", True),
            }
        )

    def _record_call_event(self, event: Mapping[str, Any]) -> None:
        self.call_events.append(dict(event))
        if len(self.call_events) > 50:
            del self.call_events[:-50]

    def agent_on_start(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        """Samvaad ``on_start`` lifecycle webhook: initialize safe call defaults."""
        call_id = str(payload.get("call_id") or uuid.uuid4().hex[:12])[:64]
        lang = str(payload.get("lang") or "hi-IN")
        if lang not in SUPPORTED_LANGS:
            lang = "hi-IN"
        record = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "hook": "on_start",
            "call_id": call_id,
            "lang": lang,
            "dry_run_default": True,
        }
        self._record_call_event(record)
        bp = build_voice_agent_blueprint()
        return {
            "ok": True,
            "hook": "on_start",
            "call_id": call_id,
            "starting_language": lang,
            "greeting": bp["greeting"],
            "dry_run_default": True,
            "note": "No customer PII or audio is stored by this hook.",
        }

    def agent_on_end(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        """Samvaad ``on_end`` lifecycle webhook: store redacted call summary only."""
        call_id = str(payload.get("call_id") or "unknown")[:64]
        fp = payload.get("fingerprint")
        fp_prefix = str(fp)[:16] if isinstance(fp, str) and fp else None
        raw_resolved = payload.get("conflicts_resolved", 0)
        resolved = raw_resolved if isinstance(raw_resolved, int) and not isinstance(raw_resolved, bool) and raw_resolved >= 0 else 0
        record = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "hook": "on_end",
            "call_id": call_id,
            "fingerprint_prefix": fp_prefix,
            "conflicts_resolved": resolved,
            "dry_run_only": bool(payload.get("dry_run_only", True)),
        }
        self._record_call_event(record)
        return {
            "ok": True,
            "hook": "on_end",
            "recorded": True,
            "summary": record,
        }

    def agent_simulate_trace(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        """Run a deterministic, dry-run-only local Samvaad contract trace.

        Exercises ``on_start`` -> ``compile-and-verify`` -> ambiguous ``clarify``
        refusal (422) -> clear ``clarify`` -> ``execute(dry_run=True)`` -> ``on_end``
        with a real HMAC-SHA256 webhook signature check using an ephemeral secret.
        Explicitly labelled simulated (NOT a live Samvaad platform call).
        """
        lang = str(payload.get("lang") or "hi-Latn")
        if lang not in SUPPORTED_LANGS:
            lang = "hi-Latn"
        ephemeral_secret = f"whsec_sim_{uuid.uuid4().hex}"
        ts_str = str(int(time.time()))
        call_id = f"sim_{uuid.uuid4().hex[:8]}"
        trace: list[dict[str, Any]] = []

        def _timed_hmac_check(step_payload: Mapping[str, Any]) -> bool:
            raw = json.dumps(step_payload, ensure_ascii=False).encode("utf-8")
            sig = compute_samvaad_signature(raw, ts_str, ephemeral_secret)
            ok, _ = verify_samvaad_signature(raw, ts_str, sig, ephemeral_secret, now=float(ts_str))
            return ok

        t0 = time.perf_counter()
        on_start_body = {"call_id": call_id, "lang": "hi-IN"}
        start_sig_ok = _timed_hmac_check(on_start_body)
        start_res = self.agent_on_start(on_start_body)
        trace.append({
            "step": "on_start",
            "lifecycle": "on_start",
            "status": 200,
            "hmac_verified": start_sig_ok,
            "latency_ms": round((time.perf_counter() - t0) * 1000, 2),
            "summary": f"call_id={start_res['call_id']}, dry_run_default=true",
        })

        t1 = time.perf_counter()
        utterances = [
            "Jab bhi kisi customer ka udhaar 5000 se zyada ho jaye, toh mujhe bata dena. Lekin Sharma ji ko exclude kar dena.",
            "Sunday ko kisi ke liye notification nahi chahiye.",
        ]
        compiled = self.agent_compile_and_verify({"utterances": utterances, "parser": "fixture", "lang": lang})
        trace.append({
            "step": "jugaad_compile_and_verify",
            "lifecycle": "run",
            "status": 200,
            "latency_ms": round((time.perf_counter() - t1) * 1000, 2),
            "summary": f"fp={compiled['fingerprint'][:12]}..., conflicts={len(compiled['conflicts'])}, question={compiled['questions'][0] if compiled['questions'] else 'none'}",
        })

        t2 = time.perf_counter()
        refused_status = 200
        refused_msg = "unexpectedly accepted"
        try:
            self.agent_clarify({"fingerprint": compiled["fingerprint"], "answer": "shayad kal dekh lenge", "lang": lang})
        except ServiceError as exc:
            refused_status = exc.status
            refused_msg = exc.error_type
        trace.append({
            "step": "jugaad_clarify_conflict (ambiguous probe)",
            "lifecycle": "run",
            "status": refused_status,
            "latency_ms": round((time.perf_counter() - t2) * 1000, 2),
            "summary": f"fail-closed {refused_msg} — conflict stayed open",
        })

        t3 = time.perf_counter()
        clarified = self.agent_clarify({"fingerprint": compiled["fingerprint"], "answer": "Sunday ko notification nahi chahiye", "lang": lang})
        trace.append({
            "step": "jugaad_clarify_conflict (clear answer)",
            "lifecycle": "run",
            "status": 200,
            "latency_ms": round((time.perf_counter() - t3) * 1000, 2),
            "summary": f"fp={clarified['fingerprint'][:12]}..., ok={clarified['analysis']['ok']}, conflicts={len(clarified['analysis']['conflicts'])}",
        })

        t4 = time.perf_counter()
        executed = self.agent_execute({
            "fingerprint": clarified["fingerprint"],
            "event": "balance_updated",
            "state": {"customer": {"name": "Kumar", "balance": 6000}, "context": {"day": "sunday", "hour": 10}},
            "dry_run": True,
        })
        trace.append({
            "step": "jugaad_execute_policy (dry_run=true)",
            "lifecycle": "run",
            "status": 200,
            "latency_ms": round((time.perf_counter() - t4) * 1000, 2),
            "summary": f"receipt={executed['receipt']['receipt_id'][:16]}..., effects={executed['receipt']['effects']}, dispatched=false",
        })

        t5 = time.perf_counter()
        on_end_body = {
            "call_id": call_id,
            "fingerprint": clarified["fingerprint"],
            "conflicts_resolved": 1,
            "dry_run_only": True,
        }
        end_sig_ok = _timed_hmac_check(on_end_body)
        self.agent_on_end(on_end_body)
        trace.append({
            "step": "on_end",
            "lifecycle": "on_end",
            "status": 200,
            "hmac_verified": end_sig_ok,
            "latency_ms": round((time.perf_counter() - t5) * 1000, 2),
            "summary": f"redacted summary recorded (dry_run_only=true, no PII/audio)",
        })

        return {
            "ok": True,
            "mode": "simulated_local_contract",
            "live_samvaad_call": False,
            "note": (
                "Simulated local HTTPS tool + HMAC-SHA256 webhook contract trace using offline "
                "fixtures. NOT a live Samvaad console call; dry_run=true, zero messages sent."
            ),
            "call_id": call_id,
            "trace": trace,
        }


def _same_canonical_request(
    stored: Mapping[str, Any],
    fingerprint: str,
    event: str,
    clean_state: Mapping[str, Any],
) -> bool:
    return (
        stored.get("program_fingerprint") == fingerprint
        and stored.get("event") == event
        and canonical_json(stored.get("state")) == canonical_json(clean_state)
    )


def _receipt_obj(receipt_dict: dict[str, Any], program: Program):
    from .runtime import Receipt

    return Receipt(
        receipt_id=receipt_dict["receipt_id"],
        program_fingerprint=receipt_dict["program_fingerprint"],
        event=receipt_dict["event"],
        state=receipt_dict["state"],
        fired_rules=tuple(receipt_dict.get("fired_rules") or ()),
        winners=dict(receipt_dict.get("winners") or {}),
        effects=dict(receipt_dict.get("effects") or {}),
        actions=tuple(receipt_dict.get("actions") or ()),
        dry_run=bool(receipt_dict.get("dry_run", False)),
        idempotency_key=receipt_dict.get("idempotency_key"),
        replayed=bool(receipt_dict.get("replayed", False)),
    )


# ---------------------------------------------------------------------------
# HTTP layer
# ---------------------------------------------------------------------------

_ROUTES_POST = {
    "/compile": "compile",
    "/analyze": "analyze",
    "/clarify": "clarify",
    "/execute": "execute",
    "/explain": "explain",
    "/diff": "diff",
    "/transcribe": "transcribe",
    "/translate": "translate",
    "/prism/classify": "prism_classify",
    "/consensus": "consensus",
    "/embeddings/similarity": "embeddings_similarity",
    "/dictate": "dictate",
    "/document/parse": "document_parse",
    "/dubbing/jobs": "dubbing_create",
    "/agent/tools/compile-and-verify": "agent_compile_and_verify",
    "/agent/tools/clarify": "agent_clarify",
    "/agent/tools/execute": "agent_execute",
    "/agent/hooks/on-start": "agent_on_start",
    "/agent/hooks/on-end": "agent_on_end",
    "/agent/simulate-trace": "agent_simulate_trace",
}


def make_handler(service: JugaadService):
    class Handler(BaseHTTPRequestHandler):
        server_version = "JUGAAD/0.2"
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt: str, *args: Any) -> None:
            # Suppress default unstructured access log; _emit_request_log writes JSON.
            return

        def _emit_request_log(
            self,
            *,
            request_id: str,
            path: str,
            status: int,
            started: float,
            error_type: str | None = None,
        ) -> None:
            record: dict[str, Any] = {
                "ts": datetime.now(timezone.utc).isoformat(),
                "request_id": request_id,
                "method": self.command,
                "path": path,
                "status": status,
                "latency_ms": round((time.perf_counter() - started) * 1000, 2),
                "client_ip": self.address_string(),
            }
            if error_type:
                record["error_type"] = error_type
            sys.stderr.write(json.dumps(record, ensure_ascii=False) + "\n")

        def _security_headers(self) -> None:
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")
            req_id = getattr(self, "_request_id", None)
            if req_id:
                self.send_header("X-Request-Id", req_id)

        def _check_bearer_token(self, expected: str, scope: str) -> None:
            header = self.headers.get("Authorization") or ""
            wanted = f"Bearer {expected}"
            if not hmac.compare_digest(header, wanted):
                raise ServiceError(401, "Unauthorized", f"invalid or missing bearer token for {scope}")

        def _check_agent_auth(self) -> None:
            expected = os.environ.get("JUGAAD_AGENT_TOKEN")
            if expected:
                self._check_bearer_token(expected, "agent tool endpoint")

        def _check_execute_auth(self) -> None:
            expected = os.environ.get("JUGAAD_EXECUTE_TOKEN") or os.environ.get("JUGAAD_AGENT_TOKEN")
            if expected:
                self._check_bearer_token(expected, "execute endpoint")

        def _send_json(self, status: int, payload: Mapping[str, Any]) -> None:
            self._last_status = status
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self._security_headers()
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def _send_bytes(
            self,
            status: int,
            body: bytes,
            content_type: str,
            *,
            cache_control: str | None = None,
        ) -> None:
            self._last_status = status
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self._security_headers()
            if cache_control:
                self.send_header("Cache-Control", cache_control)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def _read_json(self, limit: int, *, verify_samvaad_webhook: bool = False) -> dict[str, Any]:
            self._body_consumed = True
            raw_len = self.headers.get("Content-Length")
            try:
                length = int(raw_len) if raw_len is not None and raw_len.strip() else 0
            except ValueError as exc:
                raise ServiceError(400, "BadRequest", "Content-Length must be a non-negative integer") from exc
            if length < 0:
                raise ServiceError(400, "BadRequest", "Content-Length must be a non-negative integer")
            if length > limit:
                raise ServiceError(413, "TooLarge", f"request body exceeds {limit} bytes")
            raw = self.rfile.read(length) if length else b""
            if verify_samvaad_webhook:
                secret = os.environ.get("JUGAAD_SAMVAAD_WEBHOOK_SECRET")
                if secret:
                    ok, reason = verify_samvaad_signature(
                        raw,
                        self.headers.get(SAMVAAD_TIMESTAMP_HEADER),
                        self.headers.get(SAMVAAD_SIGNATURE_HEADER),
                        secret,
                    )
                    if not ok:
                        raise ServiceError(401, "Unauthorized", f"webhook signature rejected: {reason}")
            if not raw:
                return {}
            try:
                parsed = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise ServiceError(400, "BadRequest", "request body must be valid JSON") from exc
            if not isinstance(parsed, dict):
                raise ServiceError(400, "BadRequest", "request body must be a JSON object")
            return parsed

        def _drain_small_body(self) -> None:
            if self.command != "POST" or getattr(self, "_body_consumed", False):
                return
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                return
            if 0 < length <= 65536:
                self.rfile.read(length)
            elif length > 65536:
                self.close_connection = True

        def _dispatch(self) -> None:
            started = time.perf_counter()
            self._request_id = uuid.uuid4().hex[:16]
            self._last_status = 500
            self._body_consumed = False
            error_type: str | None = None
            path = urlparse(self.path).path.rstrip("/") or "/"
            try:
                if self.command in ("GET", "HEAD") and path == "/":
                    self._send_bytes(
                        200,
                        _read_ui_asset("index.html"),
                        "text/html; charset=utf-8",
                        cache_control="no-store",
                    )
                    return
                if self.command in ("GET", "HEAD") and path.startswith("/ui/"):
                    asset_name = path[len("/ui/"):]
                    content_type = _UI_ASSETS.get(asset_name)
                    if content_type is None:
                        raise ServiceError(404, "NotFound", f"unknown UI asset {asset_name!r}")
                    self._send_bytes(
                        200,
                        _read_ui_asset(asset_name),
                        content_type,
                        cache_control="no-store",
                    )
                    return
                if self.command in ("GET", "HEAD") and path == "/health":
                    self._send_json(200, service.health())
                    return
                if self.command == "GET" and path == "/languages":
                    self._send_json(200, service.languages())
                    return
                if self.command == "GET" and path == "/sarvam/products":
                    self._send_json(200, service.sarvam_products())
                    return
                if self.command == "GET" and path == "/agent/openapi.json":
                    host = self.headers.get("Host") or "127.0.0.1:8000"
                    scheme = self.headers.get("X-Forwarded-Proto") or "http"
                    self._send_json(200, build_agent_openapi_spec(f"{scheme}://{host}"))
                    return
                if self.command == "GET" and path == "/agent/blueprint":
                    host = self.headers.get("Host") or "127.0.0.1:8000"
                    scheme = self.headers.get("X-Forwarded-Proto") or "http"
                    self._send_json(200, build_voice_agent_blueprint(f"{scheme}://{host}"))
                    return
                if self.command == "GET" and path == "/sessions":
                    self._send_json(200, {"sessions": [
                        {"name": n} for n in list_sessions()]})
                    return
                if self.command == "GET" and path.startswith("/dubbing/jobs/"):
                    job_id = path[len("/dubbing/jobs/"):]
                    self._send_json(200, service.dubbing_status(job_id))
                    return
                if self.command == "GET" and path == "/receipts":
                    self._send_json(200, {"receipts": service.store.list_receipts(50)})
                    return
                if self.command == "GET" and path.startswith("/receipts/"):
                    receipt_id = path[len("/receipts/"):]
                    stored = service.store.get_receipt(receipt_id)
                    if stored is None:
                        raise ServiceError(404, "NotFound", f"unknown receipt {receipt_id!r}")
                    self._send_json(200, {"receipt": stored,
                                          "dispatch_attempts": service.store.list_dispatch_attempts(receipt_id)})
                    return
                if self.command == "POST" and path == "/speak":
                    audio = service.speak(self._read_json(MAX_BODY_BYTES))
                    self._send_bytes(200, audio, "audio/wav")
                    return
                if self.command == "POST" and path in _ROUTES_POST:
                    if path.startswith("/agent/tools/"):
                        self._check_agent_auth()
                    if path in ("/execute", "/agent/tools/execute"):
                        self._check_execute_auth()
                    limit = MAX_TRANSCRIBE_BODY_BYTES if path in ("/transcribe", "/dictate", "/document/parse") else MAX_BODY_BYTES
                    is_hook = path.startswith("/agent/hooks/")
                    result = getattr(service, _ROUTES_POST[path])(
                        self._read_json(limit, verify_samvaad_webhook=is_hook)
                    )
                    self._send_json(200, result)
                    return
                raise ServiceError(404, "NotFound", f"no route for {self.command} {path}")
            except ServiceError as exc:
                error_type = exc.error_type
                self._drain_small_body()
                self._send_json(exc.status, exc.to_dict())
            except BrokenPipeError:
                pass
            except Exception as exc:  # never leak stack traces to clients
                error_type = "InternalError"
                self._send_json(500, {"error": {"type": "InternalError", "message": str(exc)}})
            finally:
                self._emit_request_log(
                    request_id=self._request_id,
                    path=path,
                    status=self._last_status,
                    started=started,
                    error_type=error_type,
                )

        do_GET = _dispatch
        do_POST = _dispatch
        do_HEAD = _dispatch

    return Handler


def create_server(service: JugaadService, host: str = "127.0.0.1", port: int = 8000) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer((host, port), make_handler(service))
    server.daemon_threads = True
    return server


def serve(host: str = "127.0.0.1", port: int = 8000, db_path: str | None = None) -> None:
    store = open_store(db_path)
    target = "PostgreSQL" if getattr(store, "database_url", None) else store.path
    service = JugaadService(store=store)
    server = create_server(service, host, port)
    print(f"JUGAAD service on http://{host}:{server.server_address[1]}  (store: {target})", file=sys.stderr)
    print("demo UI: http://%s:%d/" % (host, server.server_address[1]), file=sys.stderr)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.shutdown()
    finally:
        service.store.close()


UI_DIR = Path(__file__).resolve().parent / "ui"
_UI_ASSETS = {
    "styles.css": "text/css; charset=utf-8",
    "app.js": "application/javascript; charset=utf-8",
}


def _read_ui_asset(name: str) -> bytes:
    path = UI_DIR / name
    if not path.is_file():
        raise ServiceError(404, "NotFound", f"UI asset missing: {name}")
    return path.read_bytes()


UI_HTML = (UI_DIR / "index.html").read_text(encoding="utf-8")
