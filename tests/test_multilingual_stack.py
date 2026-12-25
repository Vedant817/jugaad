"""Tests for 10 Indian languages, 9-product Sarvam integrations, and agent tools."""
from __future__ import annotations

import base64
import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

from jugaad.explanation import (
    DAY_LOCAL,
    INDIAN_LANGS,
    LANGUAGE_METADATA,
    ClarificationError,
    clarification_question,
    interpret_answer,
)
from jugaad.fixtures import load_schema
from jugaad.ir import semantic_fingerprint
from jugaad.parsers import compile_session
from jugaad.sarvam import (
    DEFAULT_SPEAKERS,
    DEFAULT_TTS_FALLBACK_MODEL,
    DEFAULT_TTS_MODEL,
    DEFAULT_V3_SPEAKERS,
    SARVAM_PRODUCTS,
    SarvamClient,
    SarvamError,
    cross_check_extraction,
    dictate_language_code,
    extract_doc_ai_text_blocks,
)
from jugaad.service import JugaadService, ServiceError, create_server
from jugaad.store import Store
from jugaad.verifier import analyze

BASELINE_FP = "77fd09e2e794ae6ebd7645dc2be8f00ff6d9384ab4a42b065d155fd2a4e796e9"


class _StubJsonClient(SarvamClient):
    def __init__(self, handler):
        super().__init__(api_key="test-key", base_url="https://example.invalid")
        self._handler = handler
        self.calls = []

    def _post_json(self, path, payload):
        self.calls.append(("POST", path, payload))
        return self._handler("POST", path, payload)

    def _get_json(self, path):
        self.calls.append(("GET", path, None))
        return self._handler("GET", path, None)


class _StubRawClient(SarvamClient):
    def __init__(self, body_fn):
        super().__init__(api_key="test-key", base_url="https://example.invalid")
        self._body_fn = body_fn
        self.calls = []

    def _request_raw(self, method, path, *, data=None, content_type=None, accept="application/json", extra_headers=None):
        self.calls.append({"method": method, "path": path, "data": data, "content_type": content_type, "headers": extra_headers})
        return self._body_fn(method, path, data, content_type, extra_headers)


class TenIndianLanguagesTests(unittest.TestCase):
    def test_all_ten_indian_languages_share_canonical_fingerprint(self):
        self.assertEqual(len(INDIAN_LANGS), 10)
        schema = load_schema()
        fps = {}
        for lang in INDIAN_LANGS:
            session_name = LANGUAGE_METADATA[lang]["sample_session"]
            self.assertIsNotNone(session_name, lang)
            compiled = compile_session(session_name, schema)
            fps[lang] = semantic_fingerprint(compiled.program)
            self.assertEqual(fps[lang], BASELINE_FP, f"{lang} ({session_name})")
        self.assertEqual(set(fps.values()), {BASELINE_FP})

    def test_clarification_questions_cover_all_ten_indian_languages(self):
        baseline = compile_session("hinglish_session").program
        conflict = analyze(baseline).conflicts[0]
        for lang in INDIAN_LANGS:
            q = clarification_question(baseline, conflict, lang)
            with self.subTest(lang=lang):
                self.assertIn("₹5,001", q)
                self.assertIn("Kumar", q)
                self.assertIn(DAY_LOCAL["sunday"][lang], q)
                self.assertTrue(q.endswith("?"))

    def test_native_script_answer_cues_and_fail_closed(self):
        positives = [
            "চাই",
            "পাঠান",
            "જોઈએ",
            "મોકલો",
            "ಬೇಕು",
            "ಕಳುಹಿಸಿ",
            "വേണം",
            "അയക്കൂ",
            "ଦରକାର",
            "ପଠାନ୍ତୁ",
            "ਚਾਹੀਦੀ",
            "ਭੇਜੋ",
            "కావాలి",
            "పంపండి",
        ]
        negatives = [
            "চাই না",
            "જોઈએ નથી",
            "ನೋಟಿಫಿಕೇಶನ್ ಬೇಡ",
            "അറിയിപ്പ് വേണ്ട",
            "ଦରକାର ନାହିଁ",
            "ਸੂਚਨਾ ਨਹੀਂ ਚਾਹੀਦੀ",
            "నోటిఫికేషన్ వద్దు",
        ]
        for text in positives:
            with self.subTest(positive=text):
                self.assertIs(interpret_answer(text), True)
        for text in negatives:
            with self.subTest(negative=text):
                self.assertIs(interpret_answer(text), False)
        for text in ("...", "maybe", "12345"):
            with self.subTest(ambiguous=text):
                with self.assertRaises(ClarificationError):
                    interpret_answer(text)

    def test_bulbul_covers_all_ten_indian_languages(self):
        audio_b64 = base64.b64encode(b"RIFFwave").decode()
        client = _StubJsonClient(lambda m, p, payload: {"audios": [audio_b64]})
        for lang in INDIAN_LANGS:
            out = client.synthesize("test", lang)
            self.assertEqual(out, b"RIFFwave")
            sent = client.calls[-1][2]
            if lang in DEFAULT_SPEAKERS:
                self.assertEqual(sent["model"], DEFAULT_TTS_MODEL)
                self.assertEqual(sent["speaker"], DEFAULT_SPEAKERS[lang])
            else:
                self.assertEqual(sent["model"], DEFAULT_TTS_FALLBACK_MODEL)
                self.assertEqual(sent["speaker"], DEFAULT_V3_SPEAKERS[lang])
        with self.assertRaises(ValueError):
            client.synthesize("test", "fr-FR")


class NewSarvamProductsTests(unittest.TestCase):
    def test_catalog_has_ten_documented_products(self):
        self.assertEqual(len(SARVAM_PRODUCTS), 10)
        self.assertEqual(len({p["id"] for p in SARVAM_PRODUCTS}), 10)
        self.assertIn("content_studio", {p["id"] for p in SARVAM_PRODUCTS})

    def test_content_studio_dubbing_contract(self):
        import tempfile
        from unittest import mock

        def handler(method, path, payload):
            if method == "POST" and path == "/dubbing/jobs":
                self.assertEqual(payload["src_lang"], "en-IN")
                self.assertEqual(payload["target_langs"], ["hi-IN", "or-IN"])
                self.assertFalse(payload["editor_flow"])
                self.assertEqual(payload["export_options"], ["video", "srt"])
                return {"status": "success", "data": {"job_id": "dub_123", "upload_url": "https://blob.example/up?sig=x"}}
            if method == "POST" and path == "/dubbing/jobs/dub_123/start":
                return {"status": "success", "data": {"job_id": "dub_123", "status": "queued"}}
            if method == "GET" and path == "/dubbing/jobs/dub_123/live-status":
                return {"data": {"job_id": "dub_123", "status": "in_progress", "progress": 50}}
            if method == "GET" and path == "/dubbing/jobs/dub_123/export-status?limit=100":
                return {"data": {"exports": [{"target_language": "hi-IN", "export_type": "video", "status": "completed"}]}}
            raise AssertionError(f"unexpected call: {method} {path}")

        client = _StubJsonClient(handler)
        created = client.create_dubbing_job("en-IN", ["hi-IN", "od-IN"], job_name="walkthrough.mp4")
        self.assertEqual(created["data"]["job_id"], "dub_123")
        with self.assertRaises(ValueError):
            client.create_dubbing_job("en-IN", ["en-IN", "hi-IN"])
        with self.assertRaises(ValueError):
            client.create_dubbing_job("en-IN", ["xx-YY"])
        with self.assertRaises(ValueError):
            client.create_dubbing_job("en-IN", ["hi-IN"], export_options=["bogus"])
        with tempfile.NamedTemporaryFile(suffix=".mp4", delete=False) as fh:
            fh.write(b"fake-mp4")
            tmp_path = fh.name
        try:
            captured = {}

            def fake_urlopen(req, timeout=None):
                captured["method"] = req.get_method()
                captured["headers"] = {k.lower(): v for k, v in req.header_items()}
                cm = mock.MagicMock()
                cm.__enter__.return_value = cm
                return cm

            with mock.patch("jugaad.sarvam.request.urlopen", side_effect=fake_urlopen):
                client.upload_dubbing_media("https://blob.example/up?sig=x", tmp_path)
            self.assertEqual(captured["method"], "PUT")
            self.assertEqual(captured["headers"]["x-ms-blob-type"], "BlockBlob")
            self.assertNotIn("api-subscription-key", captured["headers"])
            with self.assertRaises(ValueError):
                client.upload_dubbing_media("http://insecure.example/up", tmp_path)
        finally:
            Path(tmp_path).unlink(missing_ok=True)
        self.assertEqual(client.start_dubbing_job("dub_123")["data"]["status"], "queued")
        self.assertEqual(client.get_dubbing_status("dub_123")["data"]["progress"], 50)
        self.assertEqual(client.get_dubbing_exports("dub_123")["data"]["exports"][0]["status"], "completed")
        svc = JugaadService(store=Store(":memory:"), sarvam_client=client)
        try:
            self.assertEqual(svc.health()["sarvam_products_count"], 10)
            res = svc.dubbing_create({"src_lang": "en-IN", "target_langs": ["hi-IN", "od-IN"], "job_name": "walkthrough.mp4"})
            self.assertEqual(res["data"]["job_id"], "dub_123")
            st = svc.dubbing_status("dub_123")
            self.assertEqual(st["live_status"]["data"]["progress"], 50)
            self.assertEqual(len(st["export_status"]["data"]["exports"]), 1)
        finally:
            svc.store.close()

    def test_translate_locked_preserves_tokens_and_fails_closed(self):
        def echo_handler(method, path, payload):
            self.assertEqual(path, "/translate")
            self.assertEqual(payload["model"], "mayura:v1")
            return {"translated_text": f"Translated: {payload['input']}", "source_language_code": "en-IN"}

        ok_client = _StubJsonClient(echo_handler)
        res = ok_client.translate_locked(
            "If Kumar owes ₹5,001 on R1 receipt rcpt_deadbeef, notify?",
            protected_values=["Kumar"],
            target_language_code="hi-IN",
        )
        self.assertIn("Kumar", res["translated_text"])
        self.assertIn("₹5,001", res["translated_text"])
        self.assertIn("R1", res["translated_text"])
        self.assertIn("rcpt_deadbeef", res["translated_text"])
        self.assertNotIn("[[JG", res["translated_text"])

        # Corrupting a sentinel must raise SarvamError instead of returning altered numbers.
        bad_client = _StubJsonClient(lambda m, p, payload: {"translated_text": "Translated without tokens"})
        with self.assertRaises(SarvamError):
            bad_client.translate_locked(
                "If Kumar owes ₹5,001, notify?",
                protected_values=["Kumar"],
                target_language_code="bn-IN",
            )

    def test_prism_classify_and_gate(self):
        def prism_handler(method, path, payload):
            self.assertEqual(path, "/v2/systemone")
            self.assertEqual(payload["model"], "sarvam-prism")
            if "intent" in payload["questions"]:
                reply = payload["state"]["reply"]
                if reply == "yes":
                    return {"model": "sarvam-prism", "answers": {"intent": {"type": "choice", "choice": "notify", "confidence": 0.9, "probabilities": {"notify": 0.94, "suppress": 0.04, "ambiguous": 0.02}}}}
                if reply == "no":
                    return {"model": "sarvam-prism", "answers": {"intent": {"type": "choice", "choice": "suppress", "confidence": 0.85, "probabilities": {"notify": 0.05, "suppress": 0.91, "ambiguous": 0.04}}}}
                return {"model": "sarvam-prism", "answers": {"intent": {"type": "choice", "choice": "notify", "confidence": 0.3, "probabilities": {"notify": 0.55, "suppress": 0.25, "ambiguous": 0.20}}}}
            return {"model": "sarvam-prism", "answers": {"is_rule": {"type": "noul", "noul": 0.88}}}

        client = _StubJsonClient(prism_handler)
        self.assertIs(client.classify_clarification_answer("q?", "yes")["decision"], True)
        self.assertIs(client.classify_clarification_answer("q?", "no")["decision"], False)
        low = client.classify_clarification_answer("q?", "maybe")
        self.assertIsNone(low["decision"])
        self.assertFalse(low["above_threshold"])
        gate = client.gate_rule_utterance("udhaar 5000 se zyada ho toh bata dena")
        self.assertTrue(gate["in_scope"])

    def test_token_factory_cross_check_and_embeddings(self):
        schema = load_schema()
        r_gt = {"on": "balance_updated", "when": {"field": "customer.balance", "op": ">", "value": 5000}, "then": {"kind": "notify", "target": "owner"}}
        r_ge = {"on": "balance_updated", "when": {"field": "customer.balance", "op": ">=", "value": 5000}, "then": {"kind": "notify", "target": "owner"}}

        def agree_handler(m, p, payload):
            if p == "/v2/embeddings":
                return {"data": [{"index": 1, "embedding": [0.0, 1.0]}, {"index": 0, "embedding": [1.0, 0.0]}]}
            return {"choices": [{"message": {"content": json.dumps({"rules": [r_gt]})}}]}

        agree = cross_check_extraction(_StubJsonClient(agree_handler), "udhaar > 5000", schema)
        self.assertTrue(agree["agreed"])
        self.assertEqual(agree["status"], "exact_match")

        vecs = _StubJsonClient(agree_handler).embed(["a", "b"])
        self.assertEqual(vecs, [[1.0, 0.0], [0.0, 1.0]])

        def disagree_handler(m, p, payload):
            chosen = r_gt if payload["model"] == "sarvam-105b-conversations" else r_ge
            return {"choices": [{"message": {"content": json.dumps({"rules": [chosen]})}}]}

        disagree = cross_check_extraction(_StubJsonClient(disagree_handler), "udhaar 5000", schema)
        self.assertFalse(disagree["agreed"])
        self.assertEqual(disagree["status"], "disagreement")
        self.assertEqual(len(disagree["differences"]), 1)
        self.assertEqual(disagree["differences"][0]["witness"]["customer"]["balance"], 5000)

    def test_dictate_language_mapping_and_multipart(self):
        self.assertEqual(dictate_language_code("od-IN"), "or-IN")
        self.assertEqual(dictate_language_code("unknown"), "auto")
        self.assertEqual(dictate_language_code("hi-Latn"), "auto")
        self.assertEqual(dictate_language_code("hi-IN"), "hi-IN")

        client = _StubRawClient(lambda m, p, d, ct, h: json.dumps({"text": "Clean rule.", "transcript": "uh clean rule"}).encode())
        with tempfile.TemporaryDirectory() as tmp:
            audio = Path(tmp) / "note.wav"
            audio.write_bytes(b"RIFF1234")
            res = client.dictate(audio, language_code="od-IN")
        self.assertEqual(res["text"], "Clean rule.")
        call = client.calls[0]
        self.assertEqual(call["path"], "/v2/dictate")
        self.assertIn(b"dictate-v1", call["data"])
        self.assertIn(b"or-IN", call["data"])

    def test_doc_ai_parse_poll_and_reading_order(self):
        blocks = extract_doc_ai_text_blocks({
            "documents": [{
                "pages": [
                    {"page_num": 2, "blocks": [{"reading_order": 1, "text": "Page 2 line"}]},
                    {"page_num": 1, "blocks": [{"reading_order": 2, "text": "Second"}, {"reading_order": 1, "text": "First"}]},
                ]
            }]
        })
        self.assertEqual(blocks, ["First", "Second", "Page 2 line"])

        def raw_handler(method, path, data, ct, headers):
            if path == "/doc-ai/v1/job/parse":
                return json.dumps({"job_id": "job_1", "status": "pending"}).encode()
            if path == "/doc-ai/v1/job/job_1/status":
                return json.dumps({"job_id": "job_1", "status": "completed", "usage": {"pages_total": 1}}).encode()
            if path == "/doc-ai/v1/job/job_1/results":
                return json.dumps({"documents": [{"pages": [{"page_num": 1, "blocks": [{"reading_order": 1, "text": "Rule text"}]}]}]}).encode()
            raise AssertionError(path)

        client = _StubRawClient(raw_handler)
        with tempfile.TemporaryDirectory() as tmp:
            pdf = Path(tmp) / "policy.pdf"
            pdf.write_bytes(b"%PDF-1.4")
            out = client.parse_document_text(pdf, language="hi-IN", poll_interval=0.0)
        self.assertEqual(out["blocks"], ["Rule text"])
        self.assertEqual(out["status"], "completed")


class ServiceNewEndpointsAndAgentToolsTests(unittest.TestCase):
    def setUp(self):
        self.store = Store(":memory:")
        self.svc = JugaadService(store=self.store)
        self.server = create_server(self.svc, "127.0.0.1", 0)
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.store.close()

    def _req(self, path, method="GET", body=None, headers=None):
        data = json.dumps(body).encode("utf-8") if body is not None else None
        hdrs = dict(headers or {})
        if data is not None:
            hdrs.setdefault("Content-Type", "application/json")
        req = urllib.request.Request(self.base + path, data=data, headers=hdrs, method=method)
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                return resp.status, dict(resp.headers), resp.read()
        except urllib.error.HTTPError as exc:
            raw = exc.read()
            exc.close()
            return exc.code, dict(exc.headers), raw

    def test_languages_products_security_headers_and_agent_endpoints(self):
        status, headers, raw = self._req("/health", method="HEAD")
        self.assertEqual(status, 200)
        self.assertEqual(headers.get("X-Content-Type-Options"), "nosniff")
        self.assertEqual(headers.get("X-Frame-Options"), "DENY")
        self.assertEqual(raw, b"")

        status, _, raw = self._req("/languages")
        self.assertEqual(status, 200)
        langs = json.loads(raw)
        self.assertEqual(langs["indian_languages_count"], 10)

        status, _, raw = self._req("/sarvam/products")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(raw)["count"], 10)

        status, _, raw = self._req("/agent/openapi.json")
        self.assertEqual(status, 200)
        spec = json.loads(raw)
        self.assertEqual(spec["openapi"], "3.1.0")
        self.assertIn("/agent/tools/compile-and-verify", spec["paths"])

        status, _, raw = self._req("/agent/blueprint")
        self.assertEqual(status, 200)
        self.assertEqual(len(json.loads(raw)["tools"]), 3)

        # Agent tool auth check when JUGAAD_AGENT_TOKEN is configured.
        with mock.patch.dict(os.environ, {"JUGAAD_AGENT_TOKEN": "tok-123"}):
            st_unauth, _, _ = self._req(
                "/agent/tools/compile-and-verify",
                method="POST",
                body={"utterances": ["Sunday ko kisi ke liye notification nahi chahiye."], "parser": "fixture"},
            )
            self.assertEqual(st_unauth, 401)
            st_ok, _, raw_ok = self._req(
                "/agent/tools/compile-and-verify",
                method="POST",
                body={"utterances": ["Sunday ko kisi ke liye notification nahi chahiye."], "parser": "fixture"},
                headers={"Authorization": "Bearer tok-123"},
            )
            self.assertEqual(st_ok, 200)
            self.assertTrue(json.loads(raw_ok)["ok"])

    def test_new_sarvam_routes_fail_honestly_503_without_key(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("SARVAM_API_KEY", None)
            cases = [
                ("/translate", {"text": "hello", "target_language_code": "hi-IN"}),
                ("/prism/classify", {"mode": "clarify", "question": "q?", "answer": "yes"}),
                ("/consensus", {"utterance": "udhaar 5000 se zyada"}),
                ("/embeddings/similarity", {"texts": ["a", "b"]}),
                ("/dictate", {"audio_base64": base64.b64encode(b"x").decode()}),
                ("/document/parse", {"file_base64": base64.b64encode(b"%PDF").decode()}),
            ]
            for path, body in cases:
                with self.subTest(path=path):
                    with self.assertRaises(ServiceError) as ctx:
                        getattr(self.svc, {
                            "/translate": "translate",
                            "/prism/classify": "prism_classify",
                            "/consensus": "consensus",
                            "/embeddings/similarity": "embeddings_similarity",
                            "/dictate": "dictate",
                            "/document/parse": "document_parse",
                        }[path])(body)
                    self.assertEqual(ctx.exception.status, 503)


if __name__ == "__main__":
    unittest.main()
