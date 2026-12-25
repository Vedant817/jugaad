import json
import unittest
from collections import Counter
from pathlib import Path

from jugaad.compiler import compile_program
from jugaad.fixtures import load_schema
from jugaad.ir import semantic_fingerprint

EVAL_FILE = Path(__file__).resolve().parents[1] / "eval" / "utterances.jsonl"

EXPECTED_LANGS = {"hi-Latn": 10, "hi-IN": 8, "mr-IN": 8, "ta-IN": 7, "en-IN": 7}
BASELINE_LANGS = {"hi-Latn", "hi-IN", "mr-IN", "ta-IN"}


def load_entries():
    lines = EVAL_FILE.read_text(encoding="utf-8").splitlines()
    lines = [line for line in lines if line.strip()]
    return lines, [json.loads(line) for line in lines]


def atoms(formula):
    """Yield every atom dict in a candidate guard formula."""
    if isinstance(formula, dict):
        if set(formula) == {"field", "op", "value"}:
            yield formula
        for value in formula.values():
            if isinstance(value, list):
                for item in value:
                    yield from atoms(item)
            elif isinstance(value, dict):
                yield from atoms(value)


class EvalSetShapeTests(unittest.TestCase):
    def setUp(self):
        self.lines, self.entries = load_entries()

    def test_forty_lines_with_unique_sequential_ids(self):
        self.assertEqual(len(self.lines), 40)
        ids = [entry["id"] for entry in self.entries]
        self.assertEqual(len(set(ids)), 40)
        self.assertEqual(set(ids), {f"ev-{i:02d}" for i in range(1, 41)})

    def test_lang_split_and_scope_distribution(self):
        self.assertEqual(Counter(e["lang"] for e in self.entries), EXPECTED_LANGS)
        self.assertEqual(Counter(e["split"] for e in self.entries), {"dev": 20, "heldout": 20})
        self.assertEqual(Counter(e["in_scope"] for e in self.entries), {True: 34, False: 6})

    def test_entry_fields(self):
        for entry in self.entries:
            with self.subTest(id=entry["id"]):
                self.assertTrue(entry["utterance"].strip())
                self.assertTrue(entry["notes"].strip())
                if entry["in_scope"]:
                    self.assertNotIn("out_of_scope_reason", entry)
                    self.assertIsNotNone(entry["expected"])
                else:
                    self.assertIsNone(entry["expected"])
                    self.assertTrue(entry["out_of_scope_reason"].strip())


class EvalSetGoldenTests(unittest.TestCase):
    def setUp(self):
        self.schema = load_schema()
        _, self.entries = load_entries()
        self.in_scope = [e for e in self.entries if e["in_scope"]]

    def test_every_golden_compiles(self):
        for entry in self.in_scope:
            with self.subTest(id=entry["id"]):
                program = compile_program(entry["expected"], self.schema)
                self.assertEqual(len(program.rules), len(entry["expected"]["rules"]))
                for rule in entry["expected"]["rules"]:
                    self.assertNotIn("source", rule)

    def test_rule_ids_are_r1_r2(self):
        for entry in self.in_scope:
            ids = [rule["id"] for rule in entry["expected"]["rules"]]
            self.assertEqual(ids, [f"R{i + 1}" for i in range(len(ids))], entry["id"])

    def test_baseline_group_shares_one_fingerprint_across_four_languages(self):
        baseline = [e for e in self.in_scope if "group:baseline" in e["notes"]]
        self.assertGreaterEqual(len(baseline), 4)
        self.assertEqual({e["lang"] for e in baseline}, BASELINE_LANGS)
        fingerprints = {
            semantic_fingerprint(compile_program(e["expected"], self.schema)) for e in baseline
        }
        self.assertEqual(len(fingerprints), 1, fingerprints)

    def test_at_least_three_entries_have_two_golden_rules(self):
        two_rule = [e for e in self.in_scope if len(e["expected"]["rules"]) == 2]
        self.assertGreaterEqual(len(two_rule), 3)

    def test_coverage_markers(self):
        rules = [rule for e in self.in_scope for rule in e["expected"]["rules"]]
        all_atoms = [atom for rule in rules for atom in atoms(rule["when"])]

        def has(field=None, op=None, value=None):
            return any(
                (field is None or a["field"] == field)
                and (op is None or a["op"] == op)
                and (value is None or a["value"] == value)
                for a in all_atoms
            )

        self.assertTrue(has(field="customer.balance", op=">"), "balance > threshold")
        self.assertTrue(has(field="customer.balance", op=">="), "balance >= threshold")
        self.assertTrue(has(field="customer.name", op="!="), "name exception")
        self.assertTrue(has(field="context.day", op="==", value="sunday"), "Sunday guard")
        self.assertTrue(has(field="context.day", op="in", value=["saturday", "sunday"]), "weekend in-list")
        self.assertTrue(has(field="context.hour", op="<"), "hour < condition")
        self.assertTrue(has(field="context.hour", op=">="), "hour >= condition")
        self.assertTrue(
            any(r["then"] == {"kind": "notify", "target": "customer"} for r in rules),
            "notify(customer)",
        )
        self.assertTrue(
            any(r["then"].get("kind") == "add_tag" for r in rules), "add_tag rule"
        )
        self.assertTrue(
            any(r["on"] == "payment_received" for r in rules), "payment_received rule"
        )
        self.assertTrue(
            any(
                r["priority"] == 10 for r in rules
            ),
            "priority-10 rule",
        )
        self.assertGreaterEqual(
            sum(1 for r in rules if r["priority"] == 10), 2, "at least two priority cases"
        )
        # combined balance+day in a single guard
        self.assertTrue(
            any(
                {"customer.balance", "context.day"}
                <= {a["field"] for a in atoms(r["when"])}
                for r in rules
            ),
            "combined balance+day guard",
        )
        # high-balance add_tag
        self.assertTrue(
            any(
                r["then"].get("kind") == "add_tag"
                and any(a["field"] == "customer.balance" and a["op"] == ">" for a in atoms(r["when"]))
                for r in rules
            ),
            "add_tag for high balance",
        )


if __name__ == "__main__":
    unittest.main()
