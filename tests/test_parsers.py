import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from jugaad.compiler import CompileError
from jugaad.fixtures import (
    fixtures_dir,
    list_sessions,
    load_schema,
    load_session,
    normalize_utterance,
    utterance_texts,
)
from jugaad.ir import semantic_fingerprint
from jugaad.parsers import FixtureParser, ParseError, compile_session, compile_utterances
from jugaad.verifier import analyze

HINGLISH_UTT1 = "Jab bhi kisi customer ka udhaar 5000 se zyada ho jaye, toh mujhe bata dena. Lekin Sharma ji ko exclude kar dena."
HINGLISH_UTT2 = "Sunday ko kisi ke liye notification nahi chahiye."


class FixtureLoadingTests(unittest.TestCase):
    def test_expected_sessions_exist(self):
        sessions = list_sessions()
        for name in (
            "hinglish_session",
            "hindi_session",
            "marathi_session",
            "tamil_session",
            "hinglish_resolved_5000",
            "marathi_edit_resolved_8000",
        ):
            self.assertIn(name, sessions)

    def test_session_integrity_and_errors(self):
        session = load_session("hinglish_session")
        self.assertEqual(session["language"], "hi-Latn")
        self.assertEqual(len(session["utterances"]), 2)
        self.assertEqual(set(session["utterances"][0]), {"text", "rule_ids"})
        self.assertEqual(utterance_texts(session), [HINGLISH_UTT1, HINGLISH_UTT2])
        for bad in ("", "../schema", "a/b", "a\\b", "nope"):
            with self.subTest(bad=bad):
                with self.assertRaises((ValueError, FileNotFoundError)):
                    load_session(bad)

    def test_loader_rejects_malformed_sessions(self):
        valid_schema = {"entities": {"customer": {"balance": {"type": "int"}}}, "events": ["balance_updated"]}
        base_rule = {"id": "R1", "on": "balance_updated", "when": {"const": True}, "then": {"kind": "notify", "target": "owner"}}

        def session_doc(**overrides):
            doc = {
                "name": "broken",
                "language": "hi-IN",
                "utterances": [{"text": "hello", "rule_ids": ["R1"]}],
                "rules": [dict(base_rule)],
            }
            doc.update(overrides)
            return doc

        broken_docs = [
            session_doc(name="other"),
            session_doc(utterances=[]),
            session_doc(utterances=["plain string"]),
            session_doc(utterances=[{"text": "hello", "rule_ids": ["R404"]}]),
            session_doc(utterances=[{"text": "hello", "rule_ids": []}]),
            session_doc(utterances=[{"text": "  ", "rule_ids": ["R1"]}]),
            session_doc(rules=[{**base_rule, "source": {"utterance": "x", "lang": "hi-IN", "parser": "fixture"}}]),
            session_doc(utterances=[{"text": "a", "rule_ids": ["R1"]}, {"text": "b", "rule_ids": ["R1"]}]),
            session_doc(utterances=[{"text": "a", "rule_ids": ["R1"]}], rules=[dict(base_rule), {**base_rule, "id": "R2"}]),
            session_doc(rules="nope"),
        ]
        missing_language = session_doc()
        missing_language.pop("language")
        broken_docs.append(missing_language)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "sessions").mkdir()
            (root / "schema.json").write_text(json.dumps(valid_schema), encoding="utf-8")
            with mock.patch.dict(os.environ, {"JUGAAD_FIXTURES": tmp}):
                self.assertEqual(fixtures_dir(), root)
                for index, doc in enumerate(broken_docs):
                    path = root / "sessions" / "broken.json"
                    path.write_text(json.dumps(doc), encoding="utf-8")
                    with self.subTest(index=index, doc=doc):
                        with self.assertRaises(ValueError):
                            load_session("broken")
                (root / "sessions" / "broken.json").write_text(json.dumps(session_doc()), encoding="utf-8")
                self.assertEqual(load_session("broken")["name"], "broken")
                loaded_schema = load_schema()
                self.assertEqual(loaded_schema.events, ("balance_updated",))

    def test_utterance_normalization(self):
        self.assertEqual(
            normalize_utterance("  Sunday   ko\n kisi ke liye notification nahi chahiye. "),
            normalize_utterance(HINGLISH_UTT2),
        )
        self.assertEqual(normalize_utterance("ABC"), "abc")


class FixtureParserTests(unittest.TestCase):
    def setUp(self):
        self.schema = load_schema()

    def test_parse_maps_utterance_to_rule_with_provenance(self):
        parser = FixtureParser(sessions=["hinglish_session"])
        rules = parser.parse("  " + HINGLISH_UTT2.replace(" ", "   ") + "  ", self.schema)
        self.assertEqual(len(rules), 1)
        self.assertEqual(rules[0]["id"], "R2")
        self.assertEqual(rules[0]["source"], {
            "utterance": HINGLISH_UTT2,
            "lang": "hi-Latn",
            "parser": "fixture",
            "confidence": 1.0,
        })
        first = parser.parse(HINGLISH_UTT1, self.schema)
        self.assertEqual(first[0]["id"], "R1")
        self.assertEqual(first[0]["source"]["utterance"], HINGLISH_UTT1)

    def test_language_hint_narrows_but_does_not_block(self):
        parser = FixtureParser(sessions=["hinglish_session"])
        rules = parser.parse(HINGLISH_UTT2, self.schema, lang_hint="hi-Latn")
        self.assertEqual(rules[0]["id"], "R2")
        fallback = parser.parse(HINGLISH_UTT2, self.schema, lang_hint="ta-IN")
        self.assertEqual(fallback[0]["id"], "R2")

    def test_unknown_utterance_fails_with_actionable_error(self):
        parser = FixtureParser(sessions=["hinglish_session"])
        with self.assertRaises(ParseError) as ctx:
            parser.parse("Kuch aisa jo fixture mein nahi hai", self.schema)
        self.assertIn("SARVAM_API_KEY", str(ctx.exception))

    def test_compile_utterances_composes_and_catches_duplicates(self):
        parser = FixtureParser(sessions=["hinglish_session"])
        single = compile_utterances([HINGLISH_UTT1], self.schema, parser=parser)
        self.assertEqual([r.id for r in single.program.rules], ["R1"])
        self.assertTrue(analyze(single.program).ok)
        with self.assertRaises(CompileError) as ctx:
            compile_utterances([HINGLISH_UTT1, HINGLISH_UTT1], self.schema, parser=parser)
        self.assertIn("duplicate_rule_id", [d.code for d in ctx.exception.diagnostics])

    def test_parser_returning_no_rules_is_an_error(self):
        class EmptyParser:
            name = "empty"

            def parse(self, utterance, schema, lang_hint=None):
                return []

        with self.assertRaises(ParseError):
            compile_utterances(["anything"], self.schema, parser=EmptyParser())


class SessionCompilationTests(unittest.TestCase):
    def setUp(self):
        self.schema = load_schema()

    def test_four_language_sessions_share_one_semantic_fingerprint(self):
        fingerprints = {}
        for name in ("hinglish_session", "hindi_session", "marathi_session", "tamil_session"):
            compilation = compile_session(name, self.schema)
            fingerprints[name] = semantic_fingerprint(compilation.program)
            self.assertEqual(len(compilation.parse_results), 2)
            session = load_session(name)
            self.assertEqual([r.utterance for r in compilation.parse_results], utterance_texts(session))
            for rule in compilation.program.rules:
                self.assertEqual(rule.source.parser, "fixture")
                self.assertEqual(rule.source.lang, session["language"])
                self.assertEqual(rule.source.confidence, 1.0)
        self.assertEqual(len(set(fingerprints.values())), 1, fingerprints)

    def test_sources_preserve_original_utterances(self):
        compilation = compile_session("tamil_session", self.schema)
        session = load_session("tamil_session")
        self.assertEqual(compilation.program.rule("R1").source.utterance, session["utterances"][0]["text"])
        self.assertEqual(compilation.program.rule("R2").source.utterance, session["utterances"][1]["text"])
        self.assertEqual(compilation.program.rule("R1").source.lang, "ta-IN")

    def test_resolved_fixtures_are_conflict_free_but_baseline_is_not(self):
        self.assertFalse(analyze(compile_session("hinglish_session", self.schema).program).ok)
        self.assertTrue(analyze(compile_session("hinglish_resolved_5000", self.schema).program).ok)
        self.assertTrue(analyze(compile_session("marathi_edit_resolved_8000", self.schema).program).ok)

    def test_fixture_schema_override_is_loaded_fresh(self):
        first = load_schema()
        second = load_schema()
        self.assertEqual(first, second)
        self.assertIsNot(first, second)


if __name__ == "__main__":
    unittest.main()
