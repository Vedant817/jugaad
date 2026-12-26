import unittest

from scripts.eval_clarification import evaluate


class ClarificationEvalTests(unittest.TestCase):
    def test_text_baseline(self):
        report = evaluate()
        self.assertEqual(report["mode"], "text")
        self.assertEqual(len(report["languages"]), 10)
        self.assertEqual(report["correct"], 20)
        self.assertEqual(report["false_positive_rate"], 0)

    def test_wrong_send_and_abstention_are_separate(self):
        class Client:
            def synthesize(self, text, language_code):
                return text.encode()

            def transcribe(self, path, language_code):
                self_text = path.read_bytes().decode()
                if language_code == "pa-IN":
                    return {"transcript": "ਭੇਜੋ"}
                if language_code == "hi-IN":
                    return {"transcript": ""}
                return {"transcript": self_text}

        report = evaluate(Client())
        self.assertEqual(report["false_positive_rate"], 0.1)
        self.assertEqual(report["languages"]["pa-IN"]["false_positive"], 1)
        self.assertEqual(report["rejected"], 2)
        self.assertEqual(report["transcript_mismatches"], 3)
        self.assertEqual(report["correct"], 17)
        self.assertIn("median_roundtrip_ms", report)
