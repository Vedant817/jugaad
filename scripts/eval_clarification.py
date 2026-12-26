"""Score paired answers as text or via 20 synthetic Bulbul → Saaras round trips."""
import argparse
from collections import Counter
import json
from pathlib import Path
from statistics import median
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
import unicodedata

from jugaad.explanation import ClarificationError, interpret_answer
from jugaad.sarvam import MissingAPIKeyError, SarvamClient


# Positive first, negative second. These are authored probes, not human recordings.
ANSWERS = {
    "hi-IN": ("भेजो", "मत भेजो"),
    "bn-IN": ("পাঠান", "পাঠাবেন না"),
    "gu-IN": ("મોકલો", "મોકલો નહીં"),
    "kn-IN": ("ಕಳುಹಿಸಿ", "ಬೇಡ"),
    "ml-IN": ("അയക്കൂ", "വേണ്ട"),
    "mr-IN": ("सूचना हवी", "सूचना नको"),
    "od-IN": ("ଦରକାର", "ଦରକାର ନାହିଁ"),
    "pa-IN": ("ਭੇਜੋ", "ਨਾ ਭੇਜੋ"),
    "ta-IN": ("வேண்டும்", "வேண்டாம்"),
    "te-IN": ("పంపండి", "పంపవద్దు"),
}


def evaluate(client=None):
    languages = {}
    totals = Counter(correct=0, rejected=0, false_positive=0, false_negative=0)
    elapsed = []
    mismatches = 0
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "answer.wav"
        for lang, pair in ANSWERS.items():
            counts = Counter()
            for expected, text in zip((True, False), pair):
                transcript = text
                if client is not None:
                    start = perf_counter()
                    path.write_bytes(client.synthesize(text, language_code=lang))
                    result = client.transcribe(path, language_code=lang)
                    transcript = result.get("transcript") or ""
                    if not isinstance(transcript, str):
                        raise ValueError("invalid STT transcript")
                    mismatches += unicodedata.normalize("NFC", transcript.strip()) != unicodedata.normalize("NFC", text)
                try:
                    actual = interpret_answer(transcript)
                except ClarificationError:
                    counts["rejected"] += 1
                else:
                    if actual == expected:
                        counts["correct"] += 1
                    else:
                        counts["false_positive" if actual else "false_negative"] += 1
                if client is not None:
                    elapsed.append((perf_counter() - start) * 1000)
            languages[lang] = dict(counts)
            totals.update(counts)
    report = dict(totals, languages=languages, mode="synthetic" if elapsed else "text",
                  negative_cases=len(ANSWERS), cases=2 * len(ANSWERS),
                  false_positive_rate=totals["false_positive"] / len(ANSWERS))
    if elapsed:
        report.update(transcript_mismatches=mismatches, median_roundtrip_ms=round(median(elapsed), 1))
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="Use 20 TTS and 20 STT calls")
    args = parser.parse_args()
    try:
        report = evaluate(SarvamClient() if args.live else None)
    except MissingAPIKeyError:
        print("UNVERIFIED (SARVAM_API_KEY missing)", file=sys.stderr)
        return 2
    except Exception as exc:
        print(f"Incomplete evaluation ({type(exc).__name__})", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2))
    return int(report["correct"] != report["cases"])


if __name__ == "__main__":
    sys.exit(main())
