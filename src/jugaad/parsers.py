"""Spoken utterance -> candidate rules -> typed IR.

Two parsers share one pipeline:

* ``FixtureParser`` is deterministic and offline. It looks up utterances in
  ``fixtures/sessions`` so tests and the demo run without any API key. It is an
  *oracle for test inputs*, not a general natural-language parser.
* ``SarvamParser`` (in ``sarvam.py``) calls Sarvam 105B with JSON-schema
  structured outputs. The model only proposes candidate rules.

``compile_program`` validates, canonicalises and fingerprints candidates, so a
bad extraction fails closed in the compiler. The compiler is the trust boundary.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any, Protocol

from .compiler import compile_program
from .fixtures import iter_sessions, load_schema, normalize_utterance, utterance_texts
from .ir import Program, Schema


class ParseError(ValueError):
    """Parser could not map an utterance onto schema-valid candidates."""


@dataclass(frozen=True)
class ParseResult:
    utterance: str
    lang: str
    parser: str
    rules: tuple[dict[str, Any], ...]


class UtteranceParser(Protocol):
    name: str

    def parse(self, utterance: str, schema: Schema, lang_hint: str | None = None) -> list[dict[str, Any]]:
        ...


class FixtureParser:
    """Offline lookup parser backed by utterances declared in fixture sessions."""

    name = "fixture"

    def __init__(self, sessions: list[str] | None = None):
        self._entries: list[dict[str, Any]] | None = None
        self._allowed = set(sessions) if sessions is not None else None

    def _load(self) -> list[dict[str, Any]]:
        if self._entries is None:
            entries: list[dict[str, Any]] = []
            for session in iter_sessions():
                if self._allowed is not None and session["name"] not in self._allowed:
                    continue
                by_id = {rule["id"]: rule for rule in session["rules"]}
                for item in session["utterances"]:
                    entries.append(
                        {
                            "key": normalize_utterance(item["text"]),
                            "text": item["text"],
                            "lang": session["language"],
                            "session": session["name"],
                            "rules": [copy.deepcopy(by_id[rule_id]) for rule_id in item["rule_ids"]],
                        }
                    )
            self._entries = entries
        return self._entries

    def parse(self, utterance: str, schema: Schema, lang_hint: str | None = None) -> list[dict[str, Any]]:
        key = normalize_utterance(utterance)
        entries = [entry for entry in self._load() if entry["key"] == key]
        if lang_hint:
            narrowed = [entry for entry in entries if entry["lang"] == lang_hint]
            if narrowed:
                entries = narrowed
        if not entries:
            raise ParseError(
                "utterance is not in the offline fixture set; "
                "provide SARVAM_API_KEY and use SarvamParser for live parsing"
            )
        entry = entries[0]
        out: list[dict[str, Any]] = []
        for raw in entry["rules"]:
            rule = copy.deepcopy(raw)
            rule["source"] = {
                "utterance": entry["text"],
                "lang": entry["lang"],
                "parser": self.name,
                "confidence": 1.0,
            }
            out.append(rule)
        return out


@dataclass
class Compilation:
    program: Program
    parse_results: tuple[ParseResult, ...] = field(default_factory=tuple)


def compile_utterances(
    utterances: list[str] | tuple[str, ...],
    schema: Schema,
    parser: UtteranceParser | None = None,
    lang_hint: str | None = None,
) -> Compilation:
    """Parse each utterance and compile the combined rules into canonical IR.

    Raises ParseError if an utterance yields no rules, and CompileError if any
    candidate rule fails schema validation. Rule IDs must be unique across the
    whole session; use distinct IDs per utterance (R1, R2, ...).
    """
    active = parser or FixtureParser()
    results: list[ParseResult] = []
    combined: list[dict[str, Any]] = []
    for utterance in utterances:
        raw_rules = active.parse(utterance, schema, lang_hint=lang_hint)
        if not raw_rules:
            raise ParseError("parser returned no rules for utterance")
        first_source = raw_rules[0].get("source", {})
        lang = first_source.get("lang") or lang_hint or "unknown"
        parser_name = first_source.get("parser") or active.name
        for raw in raw_rules:
            combined.append(copy.deepcopy(dict(raw)))
        results.append(ParseResult(utterance, lang, parser_name, tuple(copy.deepcopy(raw_rules))))
    program = compile_program({"rules": combined}, schema)
    return Compilation(program=program, parse_results=tuple(results))


def compile_session(name: str, schema: Schema | None = None) -> Compilation:
    """Compile a named fixture session through the same utterance pipeline."""
    from .fixtures import load_session

    active_schema = schema or load_schema()
    session = load_session(name)
    parser = FixtureParser(sessions=[name])
    return compile_utterances(
        utterance_texts(session), active_schema, parser=parser, lang_hint=session["language"]
    )
