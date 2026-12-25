import base64
import contextlib
import importlib.util
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from urllib import error as urllib_error

from jugaad.verifier import Analysis, Conflict

from jugaad.compiler import CompileError
from jugaad.fixtures import load_schema
from jugaad.parsers import compile_utterances
from jugaad.sarvam import (
    DEFAULT_CHAT_MODEL,
    DEFAULT_TTS_MODEL,
    DEFAULT_TTS_PRO_MODEL,
    MissingAPIKeyError,
    SarvamClient,
    SarvamError,
    SarvamParser,
    SarvamTimeoutError,
    build_parse_messages,
    candidate_json_schema,
)


def load_live_smoke():
    path = Path(__file__).resolve().parents[1] / "scripts" / "live_smoke.py"
    spec = importlib.util.spec_from_file_location("live_smoke_under_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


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

    def test_json_schema_constrains_field_paths_and_values(self):
        schema = load_schema()
        doc = candidate_json_schema(schema)
        branches = doc["$defs"]["formula"]["anyOf"]
        atoms = [b for b in branches if "field" in b.get("properties", {})]

        # Every atom pins field to one exact schema path (scalar + set branch
        # per field); no free-form or prefixed path is generatable.
        expected_fields = [name for name, _spec in schema.iter_fields()]
        pinned = [b["properties"]["field"]["enum"] for b in atoms]
        self.assertEqual(pinned, [[name] for name in expected_fields for _ in (0, 1)])
        for enum in pinned:
            self.assertEqual(len(enum[0].split(".")), 2)
            self.assertNotIn("entity", enum[0])

        def branch(field, ops):
            for candidate in atoms:
                if candidate["properties"]["field"]["enum"] == [field] and candidate["properties"]["op"]["enum"] == ops:
                    return candidate
            self.fail(f"no atom branch for {field} ops={ops}")

        days = list(schema.field("context.day").values)
        day_scalar = branch("context.day", ["==", "!="])
        self.assertEqual(day_scalar["properties"]["value"], {"type": "string", "enum": days})
        day_set = branch("context.day", ["in", "not_in"])
        self.assertEqual(
            day_set["properties"]["value"],
            {"type": "array", "items": {"type": "string", "enum": days}},
        )
        balance_scalar = branch("customer.balance", ["==", "!=", ">", ">=", "<", "<="])
        self.assertEqual(
            balance_scalar["properties"]["value"],
            {"type": "integer", "minimum": 0, "maximum": 1000000},
        )
        name_scalar = branch("customer.name", ["==", "!="])
        self.assertEqual(name_scalar["properties"]["value"], {"type": "string"})
        for atom in atoms:
            self.assertFalse(atom["additionalProperties"])
        # Empty rules allowed so an inexpressible restriction yields no rule
        # (fails closed downstream) instead of a broader fabricated rule.
        self.assertEqual(doc["properties"]["rules"]["minItems"], 0)

    def test_prompt_lists_exact_allowed_fields_without_placeholder(self):
        schema = load_schema()
        content = build_parse_messages("Sunday ko notify nahi", schema, "hi-Latn")[0]["content"]
        for qualified, _spec in schema.iter_fields():
            self.assertIn(f'"{qualified}"', content)
        self.assertIn('"sunday"', content)
        self.assertIn("never add a prefix", content)
        # Regression: the old generic placeholder invited the model to copy
        # a literal prefixed path that the compiler then rejected.
        self.assertNotIn("entity.field", content)
        self.assertNotIn("entity.customer", content)

    def test_prompt_contrasting_examples_and_semantics(self):
        schema = load_schema()
        content = build_parse_messages("koi bhi baat", schema, "hi-Latn")[0]["content"]
        # Strict vs inclusive thresholds, taught with non-fixture numbers.
        self.assertIn('"op": ">", "value": 7500', content)
        self.assertIn('"op": ">="', content)
        self.assertIn("strict: the threshold itself is excluded", content)
        self.assertIn("inclusive: the threshold itself is included", content)
        # Exclusion is an added conjunct in the same rule, with a non-fixture name.
        self.assertIn('"value": "Ravi"', content)
        self.assertIn("never replaces the main condition", content)
        # Universal rules carry no fabricated guards.
        self.assertIn("never add a name, balance, day or hour conjunct", content)
        # Latin record spelling for names spoken in another script.
        self.assertIn("Latin record spelling", content)
        self.assertIn('"Verma"', content)
        # Unsupported restrictions are not dropped silently.
        self.assertIn("Never silently drop a stated restriction", content)
        self.assertIn("emit no rule for that clause", content)
        # Examples must not teach fixture literals (5000/Sharma) as defaults.
        self.assertNotIn("Sharma", content)
        self.assertNotIn('"value": 5000', content)
        # Unqualified notification rules default to balance_updated; the
        # payment_received event is reserved for explicit payment receipts.
        self.assertIn("unqualified notification rule", content)
        self.assertIn(
            '"on": "balance_updated", "when": {"field": "context.day", "op": "==", "value": "tuesday"}',
            content,
        )
        self.assertIn("payment_received is only for an explicitly stated payment receipt", content)
        # Independent suppression stays separate; overlaps are not silently resolved.
        self.assertIn("Independent suppression vs restriction", content)
        self.assertIn("never silently resolve an overlap", content)
        self.assertIn("never add complementary guards", content)
        # Clock ranges are half-open [start, end).
        self.assertIn("Clock ranges are half-open [start, end)", content)
        self.assertIn('"op": "<", "value": 12', content)
        # Indic strict comparisons must not be weakened to inclusive.
        self.assertIn("Indic strict comparisons", content)
        self.assertIn("never weaken it to", content)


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
        self.assertEqual(payload["temperature"], 0)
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

    def test_empty_rules_list_is_wellformed_at_client_level(self):
        # minItems is 0 so an inexpressible clause can yield no rule; the
        # parser (not the client) is responsible for failing closed on it.
        schema = load_schema()
        client = StubJsonClient({"choices": [{"message": {"content": json.dumps({"rules": []})}}]})
        self.assertEqual(client.parse_rules("utterance", schema), [])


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
        self.assertEqual(compilation.program.rule("R1").source.parser, f"sarvam:{DEFAULT_CHAT_MODEL}")
        self.assertEqual(compilation.program.rule("R1").source.utterance, "pehli baat")
        self.assertEqual(compilation.program.rule("R1").priority, 0)
        self.assertEqual(compilation.parse_results[0].parser, f"sarvam:{DEFAULT_CHAT_MODEL}")
        # Interactive default is the conversations model (override preserved).
        self.assertEqual(DEFAULT_CHAT_MODEL, "sarvam-105b-conversations")
        self.assertEqual(parser.model, DEFAULT_CHAT_MODEL)


        override_parser = SarvamParser(FakeClient(), model="sarvam-105b")
        self.assertEqual(override_parser.model, "sarvam-105b")
        self.assertEqual(override_parser.name, "sarvam:sarvam-105b")

        bad_parser = SarvamParser(FakeClient())
        with self.assertRaises(CompileError) as ctx:
            compile_utterances(["bad utterance"], schema, parser=bad_parser)
        self.assertIn("unknown_field", [d.code for d in ctx.exception.diagnostics])

        auto_parser = SarvamParser(FakeClient())
        auto_parser.parse("hello", schema)
        self.assertEqual(auto_parser._next_id, 3)

    def test_empty_model_output_is_not_silently_omitted(self):
        schema = load_schema()

        class EmptyClient:
            def parse_rules(self, utterance, schema_, lang_hint=None, model=DEFAULT_CHAT_MODEL):
                return []

        with self.assertRaises(SarvamError):
            SarvamParser(EmptyClient()).parse("kuch ajeeb baat", schema)

        # Multi-utterance: a later utterance with no rules must fail the
        # whole parse loudly, not vanish from the compiled program.
        class FirstGoodThenEmptyClient:
            def __init__(self):
                self.calls = 0

            def parse_rules(self, utterance, schema_, lang_hint=None, model=DEFAULT_CHAT_MODEL):
                self.calls += 1
                return [good_rule()] if self.calls == 1 else []

        with self.assertRaises(SarvamError):
            compile_utterances(
                ["pehli baat", "doosri baat"], schema, parser=SarvamParser(FirstGoodThenEmptyClient())
            )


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
            client.synthesize("hello", "fr-FR")
        with self.assertRaises(SarvamError):
            StubJsonClient({"audios": []}).synthesize("hello", "hi-IN")
        with self.assertRaises(SarvamError):
            StubJsonClient({"audios": ["!!!not-base64"]}).synthesize("hello", "hi-IN")

    def test_synthesize_bulbul_v4_pro_contract(self):
        client = StubJsonClient({"audios": [base64.b64encode(b"RIFFpro").decode()]})
        result = client.synthesize("<happy>Notice sent [LAUGH]</happy>", "hi-IN", model=DEFAULT_TTS_PRO_MODEL)
        self.assertEqual(result, b"RIFFpro")
        path, payload = client.calls[0]
        self.assertEqual(path, "/text-to-speech")
        self.assertEqual(payload["model"], DEFAULT_TTS_PRO_MODEL)
        self.assertEqual(payload["speaker"], "kavya_hi_conversational")
        with self.assertRaises(ValueError):
            client.synthesize("x" * 501, "hi-IN", model=DEFAULT_TTS_PRO_MODEL)
        self.assertEqual(len(client.calls), 1)  # over-limit text never reaches the API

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


class TimeoutHandlingTests(unittest.TestCase):
    def _client(self):
        return SarvamClient(api_key="test-secret-key", base_url="https://example.invalid", timeout=3.5)

    def _assert_clean_timeout(self, cm):
        self.assertIsInstance(cm.exception, SarvamTimeoutError)
        self.assertIsInstance(cm.exception, SarvamError)
        self.assertIn("timed out after 3.5 seconds", str(cm.exception))
        self.assertNotIn("test-secret-key", str(cm.exception))

    def test_bare_timeout_error_from_urlopen(self):
        client = self._client()
        with mock.patch("jugaad.sarvam.request.urlopen", side_effect=TimeoutError("timed out")):
            with self.assertRaises(SarvamTimeoutError) as cm:
                client._request("/v2/chat/completions", data=b"{}", content_type="application/json")
        self._assert_clean_timeout(cm)

    def test_url_error_wrapping_timeout_reason(self):
        client = self._client()
        wrapped = urllib_error.URLError(TimeoutError("timed out"))
        with mock.patch("jugaad.sarvam.request.urlopen", side_effect=wrapped):
            with self.assertRaises(SarvamTimeoutError) as cm:
                client._request("/v2/chat/completions", data=b"{}", content_type="application/json")
        self._assert_clean_timeout(cm)

    def test_timeout_during_response_read(self):
        client = self._client()
        response = mock.Mock()
        response.read.side_effect = TimeoutError("timed out")
        opened = mock.MagicMock()
        opened.__enter__.return_value = response
        with mock.patch("jugaad.sarvam.request.urlopen", return_value=opened):
            with self.assertRaises(SarvamTimeoutError) as cm:
                client._request("/v2/chat/completions", data=b"{}", content_type="application/json")
        self._assert_clean_timeout(cm)


def _conflict(day="sunday", event="balance_updated", effect_key="notify_owner", values=(True, False)):
    return Conflict(
        rule_a="R1",
        rule_b="R2",
        event=event,
        effect_key=effect_key,
        value_a=values[0],
        value_b=values[1],
        witness={"context": {"day": day, "hour": 0}, "customer": {"balance": 5001, "name": "Kumar"}},
    )


class LiveSmokeTests(unittest.TestCase):
    def _run_main(self, fake_client):
        live_smoke = load_live_smoke()
        stdout = io.StringIO()
        stderr = io.StringIO()
        with mock.patch.object(live_smoke, "SarvamClient", return_value=fake_client):
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                code = live_smoke.main([])
        return code, stdout.getvalue(), stderr.getvalue()

    def _fake_client(self, sunday_rule, balance_rule=None):
        first_rule = balance_rule if balance_rule is not None else good_rule()
        calls = []

        class FakeClient:
            def parse_rules(self, utterance, schema, lang_hint=None, model=DEFAULT_CHAT_MODEL):
                calls.append(utterance)
                if len(calls) == 1:
                    return [first_rule]
                return [sunday_rule]

        return FakeClient()

    def test_intended_sunday_conflict_helper(self):
        live_smoke = load_live_smoke()
        good = Analysis(conflicts=(_conflict(),), dead_rules=(), overridden_rules=())
        self.assertTrue(live_smoke.has_intended_sunday_conflict(good))
        wrong_cases = [
            Analysis(conflicts=(), dead_rules=(), overridden_rules=()),
            Analysis(conflicts=(_conflict(day="monday"),), dead_rules=(), overridden_rules=()),
            Analysis(conflicts=(_conflict(event="payment_received"),), dead_rules=(), overridden_rules=()),
            Analysis(conflicts=(_conflict(effect_key="notify_customer"),), dead_rules=(), overridden_rules=()),
            Analysis(conflicts=(_conflict(values=(True, True)),), dead_rules=(), overridden_rules=()),
            Analysis(conflicts=(_conflict(), _conflict(day="monday")), dead_rules=(), overridden_rules=()),
        ]
        for report in wrong_cases:
            with self.subTest(report=report):
                self.assertFalse(live_smoke.has_intended_sunday_conflict(report))

    def test_smoke_passes_with_intended_sunday_conflict(self):
        sunday_rule = {
            "on": "balance_updated",
            "when": {"field": "context.day", "op": "==", "value": "sunday"},
            "then": {"kind": "suppress_notify", "target": "owner"},
        }
        code, stdout, stderr = self._run_main(self._fake_client(sunday_rule))
        self.assertEqual(code, 0, stderr)
        self.assertIn('"notify_owner"', stdout)

    def test_smoke_fails_nonzero_on_wrong_day_conflict(self):
        monday_rule = {
            "on": "balance_updated",
            "when": {"field": "context.day", "op": "==", "value": "monday"},
            "then": {"kind": "suppress_notify", "target": "owner"},
        }
        code, stdout, stderr = self._run_main(self._fake_client(monday_rule))
        self.assertEqual(code, 1)
        self.assertIn("expected exactly one Sunday conflict", stderr)
        self.assertIn('"notify_owner"', stdout)  # parse succeeded and was printed

    def test_smoke_fails_nonzero_when_sunday_conflict_absent(self):
        other_event_rule = {
            "on": "payment_received",
            "when": {"field": "context.day", "op": "==", "value": "sunday"},
            "then": {"kind": "suppress_notify", "target": "owner"},
        }
        code, _stdout, stderr = self._run_main(self._fake_client(other_event_rule))
        self.assertEqual(code, 1)
        self.assertIn("expected exactly one Sunday conflict", stderr)

    def test_smoke_fails_on_fabricated_guard_despite_sunday_conflict(self):
        # Live-observed drift: universal Sunday suppression carrying an
        # invented customer.name != '' conjunct. The Sunday witness check
        # alone passes; semantic equivalence to the fixture must fail.
        sunday_rule = {
            "on": "balance_updated",
            "when": {"all": [
                {"field": "context.day", "op": "==", "value": "sunday"},
                {"field": "customer.name", "op": "!=", "value": ""},
            ]},
            "then": {"kind": "suppress_notify", "target": "owner"},
        }
        code, stdout, stderr = self._run_main(self._fake_client(sunday_rule))
        self.assertEqual(code, 1)
        self.assertIn("not semantically equivalent", stderr)
        self.assertIn('"semantic_equivalent_to_hinglish_fixture": false', stdout)
        self.assertIn("semantic_diff_vs_hinglish_fixture", stdout)

    def test_smoke_fails_on_inclusive_boundary_and_dropped_exclusion(self):
        # Live synthetic-speech drift: ">=" at the threshold and no Sharma
        # exclusion. The narrow threshold check now rejects this at
        # extraction time (utterance states a strict > 5000), before the
        # semantic-fixture comparison is even reached.
        balance_rule = {
            "on": "balance_updated",
            "when": {"field": "customer.balance", "op": ">=", "value": 5000},
            "then": {"kind": "notify", "target": "owner"},
        }
        sunday_rule = {
            "on": "balance_updated",
            "when": {"field": "context.day", "op": "==", "value": "sunday"},
            "then": {"kind": "suppress_notify", "target": "owner"},
        }
        code, stdout, stderr = self._run_main(self._fake_client(sunday_rule, balance_rule))
        self.assertEqual(code, 1)
        self.assertIn("balance threshold mismatch", stderr)
        self.assertIn("'> 5000'", stderr)
        self.assertEqual(stdout, "")

    def test_smoke_handles_timeout_cleanly_without_secrets(self):
        class TimingOutClient:
            def parse_rules(self, utterance, schema, lang_hint=None, model=DEFAULT_CHAT_MODEL):
                raise TimeoutError("timed out; api-subscription-key=do-not-print")

        code, stdout, stderr = self._run_main(TimingOutClient())
        self.assertEqual(code, 1)
        self.assertIn("timed out", stderr)
        self.assertNotIn("do-not-print", stderr)
        self.assertNotIn("Traceback", stderr)
        self.assertEqual(stdout, "")


def _threshold_rule(op, value):
    return {
        "on": "balance_updated",
        "when": {"field": "customer.balance", "op": op, "value": value},
        "then": {"kind": "notify", "target": "owner"},
    }


class ThresholdCheckTests(unittest.TestCase):
    """Narrow fail-closed check: reject only unmistakable single thresholds."""

    def _parse(self, utterance, rules):
        class FakeClient:
            def parse_rules(self, utterance_, schema_, lang_hint=None, model=DEFAULT_CHAT_MODEL):
                return rules

        return SarvamParser(FakeClient()).parse(utterance, load_schema())

    def test_devanagari_strict_threshold_live_case(self):
        utterance = (
            "जब भी किसी customer का उद्धार 5000 से ज़्यादा हो जाए, तो मुझे बता देने, "
            "लेकिन Sharma जी को exclude कर देने।"
        )
        with self.assertRaises(SarvamError) as ctx:
            self._parse(utterance, [_threshold_rule(">=", 5000)])
        self.assertIn("balance threshold mismatch", str(ctx.exception))
        self.assertIn("'> 5000'", str(ctx.exception))
        self.assertIn("rephrase", str(ctx.exception))
        # The correct strict operator passes untouched (never rewritten).
        parsed = self._parse(utterance, [_threshold_rule(">", 5000)])
        self.assertEqual(parsed[0]["when"]["op"], ">")

    def test_varied_amounts_and_languages(self):
        cases = [
            # (utterance, correct op, correct amount, wrong op, wrong amount)
            ("agar udhaar 7500 se zyada ho toh bata dena", ">", 7500, ">=", 7500),
            ("udhaar 12000 ya zyada ho toh bata dena", ">=", 12000, ">", 12000),
            ("notify me if balance is more than 8500", ">", 8500, ">=", 8500),
            ("notify me if balance is at least 3000", ">=", 3000, ">", 3000),
            ("udhaar 4000 se kam ho toh bata dena", "<", 4000, "<=", 4000),
            ("balance 4000 ya kam ho toh bata dena", "<=", 4000, "<", 4000),
            ("उधार ७५०० या ज़्यादा हो तो बता देना", ">=", 7500, ">", 7500),
            ("उधार ९००० से ज़्यादा हो तो बता देना", ">", 9000, ">=", 9000),
            ("agar balance 6000 se adhik ho toh bata dena", ">", 6000, ">=", 6000),
        ]
        for utterance, good_op, amount, bad_op, bad_amount in cases:
            with self.subTest(utterance=utterance):
                self.assertEqual(len(self._parse(utterance, [_threshold_rule(good_op, amount)])), 1)
                with self.assertRaises(SarvamError):
                    self._parse(utterance, [_threshold_rule(bad_op, bad_amount)])
                # Wrong amount with the right operator is still a mismatch.
                with self.assertRaises(SarvamError):
                    self._parse(utterance, [_threshold_rule(good_op, amount + 1)])

    def test_missing_threshold_is_rejected(self):
        no_threshold = {
            "on": "balance_updated",
            "when": {"const": True},
            "then": {"kind": "notify", "target": "owner"},
        }
        with self.assertRaises(SarvamError) as ctx:
            self._parse("agar udhaar 5000 se zyada ho toh bata dena", [no_threshold])
        self.assertIn("no balance threshold", str(ctx.exception))

    def test_checker_abstains_on_complex_or_unrelated_contexts(self):
        abstaining = [
            # Multiple numbers: a range, not one threshold.
            "udhaar 5000 se zyada aur 9000 se kam ho toh bata dena",
            # Negation flips the comparison; do not guess.
            "udhaar 5000 se zyada nahi ho toh bata dena",
            # Time wording, not a balance amount.
            "subah 9 baje tak udhaar check karna, zyada ho toh bata dena",
            # No balance cue near the number (unrelated salary context).
            "uski salary 5000 se zyada hai, bata dena",
            # Approximate / ambiguous phrasing with no comparison cue.
            "udhaar lagbhag 5000 ke aas-paas ho toh bata dena",
            "udhaar 5000 tak ho toh bata dena",
            # Multi-scale word amount: two word amounts, not one threshold.
            "agar udhaar paanch hazaar paanch sau se zyada ho toh bata dena",
        ]
        for utterance in abstaining:
            with self.subTest(utterance=utterance):
                # Even a "wrong-looking" operator passes: the check abstains
                # rather than guessing on ambiguous language.
                parsed = self._parse(utterance, [_threshold_rule(">=", 9999)])
                self.assertEqual(len(parsed), 1)

    def test_client_level_check_and_temperature(self):
        schema = load_schema()
        content = json.dumps({"rules": [_threshold_rule(">=", 5000)]})
        client = StubJsonClient({"choices": [{"message": {"content": content}}]})
        with self.assertRaises(SarvamError) as ctx:
            client.parse_rules("agar udhaar 5000 se zyada ho toh bata dena", schema)
        self.assertIn("balance threshold mismatch", str(ctx.exception))
        _path, payload = client.calls[0]
        self.assertEqual(payload["temperature"], 0)


if __name__ == "__main__":
    unittest.main()
