import base64
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from jugaad.compiler import CompileError
from jugaad.fixtures import load_schema
from jugaad.parsers import compile_utterances
from jugaad.sarvam import (
    DEFAULT_CHAT_MODEL,
    DEFAULT_TTS_MODEL,
    MissingAPIKeyError,
    SarvamClient,
    SarvamError,
    SarvamParser,
    build_parse_messages,
    candidate_json_schema,
)


def good_rule():
    return {
        "on": "balance_updated",
        "when": {"all": [
            {"field": "customer.balance", "op": ">", "value": 5000},
            {"field": "customer.name", "op": "!=", "value": "Sharma"},
        ]},
        "then": {"kind": "notify", "target": "owner"},
    }


class StubJsonClient(SarvamClient):
    def __init__(self, response):
        super().__init__(api_key="test-key", base_url="https://example.invalid")
        self.response = response
        self.calls = []

    def _post_json(self, path, payload):
        self.calls.append((path, payload))
        return self.response


class StubRawClient(SarvamClient):
    def __init__(self, body: bytes):
        super().__init__(api_key="test-key", base_url="https://example.invalid")
        self.body = body
        self.calls = []

    def _request(self, path, *, data, content_type, accept="application/json"):
        self.calls.append({"path": path, "data": data, "content_type": content_type})
        return self.body


class SchemaAndPromptTests(unittest.TestCase):
    def test_candidate_json_schema(self):
        schema = load_schema()
        doc = candidate_json_schema(schema)
        self.assertEqual(doc["required"], ["rules"])
        self.assertFalse(doc["additionalProperties"])
        self.assertEqual(doc["properties"]["rules"]["items"], {"$ref": "#/$defs/rule"})
        self.assertEqual(set(doc["$defs"]), {"formula", "action", "rule"})
        rule = doc["$defs"]["rule"]
        self.assertEqual(rule["required"], ["on", "when", "then"])
        self.assertEqual(rule["properties"]["on"]["enum"], list(schema.events))
        self.assertFalse(rule["additionalProperties"])
        for branch in doc["$defs"]["formula"]["anyOf"] + doc["$defs"]["action"]["anyOf"]:
            self.assertFalse(branch["additionalProperties"])
        json.dumps(doc)  # must be serialisable

    def test_build_parse_messages(self):
        schema = load_schema()
        messages = build_parse_messages("Sunday ko notify nahi", schema, "hi-Latn")
        self.assertEqual([m["role"] for m in messages], ["system", "user"])
        self.assertIn("balance_updated", messages[0]["content"])
        self.assertIn('"customer"', messages[0]["content"])
        self.assertIn('"balance"', messages[0]["content"])
        self.assertIn("payment_received", messages[0]["content"])
        self.assertIn("Sunday ko notify nahi", messages[1]["content"])
        self.assertIn("hi-Latn", messages[1]["content"])
        self.assertIn("auto-detect", build_parse_messages("x", schema, None)[1]["content"])


class ClientConstructionTests(unittest.TestCase):
    def test_missing_key_raises(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(MissingAPIKeyError):
                SarvamClient()
        with mock.patch.dict(os.environ, {"SARVAM_API_KEY": "from-env"}, clear=True):
            client = SarvamClient()
            self.assertEqual(client._api_key, "from-env")

    def test_explicit_key_overrides_environment(self):
        with mock.patch.dict(os.environ, {"SARVAM_API_KEY": "from-env"}, clear=True):
            self.assertEqual(SarvamClient(api_key="explicit")._api_key, "explicit")


class ParseRulesContractTests(unittest.TestCase):
    def test_request_shape_and_parsing(self):
        schema = load_schema()
        content = json.dumps({"rules": [good_rule()]})
        client = StubJsonClient({"choices": [{"message": {"content": content}}]})
        rules = client.parse_rules("Jab udhaar 5000 se zyada ho...", schema, lang_hint="hi-Latn")
        self.assertEqual(rules, [good_rule()])
        path, payload = client.calls[0]
        self.assertEqual(path, "/v2/chat/completions")
        self.assertEqual(payload["model"], DEFAULT_CHAT_MODEL)
        self.assertEqual(payload["response_format"]["type"], "json_schema")
        definition = payload["response_format"]["json_schema"]
        self.assertEqual(definition["name"], "jugaad_rules")
        self.assertTrue(definition["strict"])
        self.assertEqual(definition["schema"], candidate_json_schema(schema))
        self.assertEqual(len(payload["messages"]), 2)

    def test_malformed_model_output_fails_closed(self):
        schema = load_schema()
        responses = [
            {"choices": [{"message": {"content": "not json at all"}}]},
            {"choices": [{"message": {"content": json.dumps(["a list"])}}]},
            {"choices": [{"message": {"content": json.dumps({"wrong": []})}}]},
            {"choices": [{"message": {"content": None}}]},
            {"choices": []},
            {"unexpected": True},
        ]
        for response in responses:
            with self.subTest(response=response):
                client = StubJsonClient(response)
                with self.assertRaises(SarvamError):
                    client.parse_rules("utterance", schema)


class SarvamParserTests(unittest.TestCase):
    def test_sequential_ids_sources_and_validation(self):
        class FakeClient:
            def __init__(self):
                self.returned = []

            def parse_rules(self, utterance, schema, lang_hint=None, model=DEFAULT_CHAT_MODEL):
                if "bad" in utterance:
                    return [{"on": "balance_updated", "when": {"field": "customer.salary", "op": ">", "value": 1}, "then": {"kind": "notify", "target": "owner"}}]
                return [good_rule(), {"on": "balance_updated", "when": {"field": "context.day", "op": "==", "value": "sunday"}, "then": {"kind": "suppress_notify", "target": "owner"}}]

        schema = load_schema()
        parser = SarvamParser(FakeClient())
        compilation = compile_utterances(["pehli baat", "doosri baat"], schema, parser=parser, lang_hint="hi-Latn")
        self.assertEqual([rule.id for rule in compilation.program.rules], ["R1", "R2", "R3", "R4"])
        self.assertEqual(compilation.program.rule("R1").source.lang, "hi-Latn")
        self.assertEqual(compilation.program.rule("R1").source.parser, "sarvam:sarvam-105b")
        self.assertEqual(compilation.program.rule("R1").source.utterance, "pehli baat")
        self.assertEqual(compilation.program.rule("R1").priority, 0)
        self.assertEqual(compilation.parse_results[0].parser, "sarvam:sarvam-105b")

        bad_parser = SarvamParser(FakeClient())
        with self.assertRaises(CompileError) as ctx:
            compile_utterances(["bad utterance"], schema, parser=bad_parser)
        self.assertIn("unknown_field", [d.code for d in ctx.exception.diagnostics])

        auto_parser = SarvamParser(FakeClient())
        auto_parser.parse("hello", schema)
        self.assertEqual(auto_parser._next_id, 3)


class VoiceContractTests(unittest.TestCase):
    def test_synthesize_request_and_decode(self):
        audio = b"RIFFfake-wave-bytes"
        client = StubJsonClient({"audios": [base64.b64encode(audio).decode()]})
        result = client.synthesize("नमस्ते, सूचना भेजें", "hi-IN")
        self.assertEqual(result, audio)
        path, payload = client.calls[0]
        self.assertEqual(path, "/text-to-speech")
        self.assertEqual(payload["model"], DEFAULT_TTS_MODEL)
        self.assertEqual(payload["speaker"], "kavya_hi_conversational")
        self.assertEqual(payload["language_code"], "hi-IN")
        self.assertEqual(payload["text"], "नमस्ते, सूचना भेजें")

    def test_synthesize_speaker_handling_and_errors(self):
        client = StubJsonClient({"audios": [base64.b64encode(b"x").decode()]})
        client.synthesize("hello", "mr-IN")
        self.assertEqual(client.calls[0][1]["speaker"], "ishita_mr_conversational")
        with self.assertRaises(ValueError):
            client.synthesize("hello", "bn-IN")
        with self.assertRaises(SarvamError):
            StubJsonClient({"audios": []}).synthesize("hello", "hi-IN")
        with self.assertRaises(SarvamError):
            StubJsonClient({"audios": ["!!!not-base64"]}).synthesize("hello", "hi-IN")

    def test_transcribe_multipart_contract(self):
        body = json.dumps({"transcript": "Sunday ko mat bhejo", "language_code": "hi-IN"}).encode("utf-8")
        client = StubRawClient(body)
        with tempfile.TemporaryDirectory() as tmp:
            audio = Path(tmp) / "note.wav"
            audio.write_bytes(b"RIFF1234WAVEfmt")
            result = client.transcribe(audio, language_code="hi-IN", mode="codemix")
        self.assertEqual(result["transcript"], "Sunday ko mat bhejo")
        call = client.calls[0]
        self.assertEqual(call["path"], "/speech-to-text")
        self.assertTrue(call["content_type"].startswith("multipart/form-data; boundary="))
        boundary = call["content_type"].split("boundary=", 1)[1].encode()
        payload = call["data"]
        self.assertIn(b'name="model"', payload)
        self.assertIn(b"saaras:v4", payload)
        self.assertIn(b'name="mode"', payload)
        self.assertIn(b"codemix", payload)
        self.assertIn(b'name="language_code"', payload)
        self.assertIn(b"hi-IN", payload)
        self.assertIn(b'name="file"; filename="note.wav"', payload)
        self.assertIn(b"RIFF1234WAVEfmt", payload)
        self.assertTrue(payload.startswith(b"--" + boundary))
        self.assertTrue(payload.endswith(b"--" + boundary + b"--\r\n"))


if __name__ == "__main__":
    unittest.main()
