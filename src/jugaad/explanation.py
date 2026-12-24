"""Evidence-bound natural-language surfaces.

Everything in this module is deterministic and derived only from the IR, the
solver witness or the execution receipt. No LLM is involved. A later voice
layer can *verbalize* these strings, but must not invent numbers or entities:
the "no-evidence, no-claim" rule. The clarification question templates are
scoped to the prototype's shopkeeper domain (balance, name, day) and fall back
to a plain-English witness question for other shapes.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Any, Mapping

from .ir import And, Atom, Const, Formula, Not, Or, Program, Rule
from .runtime import Receipt
from .verifier import BehavioralDiff, Conflict, resolve_conflict

SUPPORTED_LANGS = ("hi-Latn", "hi-IN", "mr-IN", "ta-IN", "en-IN")

DAY_LOCAL = {
    "sunday": {
        "hi-Latn": "Sunday",
        "hi-IN": "रविवार",
        "mr-IN": "रविवार",
        "ta-IN": "Sunday",
        "en-IN": "Sunday",
    }
}


class ClarificationError(ValueError):
    """A clarification answer could not be mapped to one of the conflicting rules."""


def render_formula(formula: Formula) -> str:
    if isinstance(formula, Const):
        return "true" if formula.value else "false"
    if isinstance(formula, Atom):
        if formula.op in ("in", "not_in"):
            values = ", ".join(repr(v) for v in formula.value)
            return f"{formula.field} {'in' if formula.op == 'in' else 'not in'} [{values}]"
        return f"{formula.field} {formula.op} {formula.value!r}" if isinstance(formula.value, str) else f"{formula.field} {formula.op} {formula.value}"
    if isinstance(formula, Not):
        return f"not ({render_formula(formula.part)})"
    joiner = " and " if isinstance(formula, And) else " or "
    return "(" + joiner.join(render_formula(part) for part in formula.parts) + ")"


def render_action(rule: Rule) -> str:
    return rule.action.describe()


def render_state(state: Mapping[str, Mapping[str, Any]]) -> str:
    parts: list[str] = []
    for entity in sorted(state):
        for field_name in sorted(state[entity]):
            value = state[entity][field_name]
            parts.append(f"{entity}.{field_name}={value!r}" if isinstance(value, str) else f"{entity}.{field_name}={value}")
    return ", ".join(parts)


def render_state_human(state: Mapping[str, Mapping[str, Any]]) -> str:
    """Like render_state, but money-like integer fields use ₹ and thousands separators."""
    parts: list[str] = []
    for entity in sorted(state):
        for field_name in sorted(state[entity]):
            value = state[entity][field_name]
            if isinstance(value, str):
                parts.append(f"{entity}.{field_name}={value!r}")
            elif type(value) is int and field_name in ("balance", "amount", "price", "total"):
                parts.append(f"{entity}.{field_name}=₹{value:,}")
            else:
                parts.append(f"{entity}.{field_name}={value}")
    return ", ".join(parts)


def effect_outcome(effect_key: str, value: Any) -> str:
    if effect_key.startswith("notify_"):
        target = effect_key.split("_", 1)[1]
        return f"notify({target})" if value else f"suppress_notify({target})"
    if effect_key.startswith("tag_"):
        tag = effect_key.split("_", 1)[1]
        return f"add_tag({tag})" if value else f"no tag {tag}"
    return f"{effect_key}={value!r}"


def explain_conflict(program: Program, conflict: Conflict) -> str:
    a = program.rule(conflict.rule_a)
    b = program.rule(conflict.rule_b)
    return (
        f"Conflict on event {conflict.event}: {conflict.rule_a} vs {conflict.rule_b} both claim "
        f"{conflict.effect_key} at the same priority, but {conflict.rule_a} gives "
        f"{effect_outcome(conflict.effect_key, conflict.value_a)} while {conflict.rule_b} gives "
        f"{effect_outcome(conflict.effect_key, conflict.value_b)}. "
        f"Boundary witness: {render_state(conflict.witness)}. "
        f"At this state {conflict.rule_a} guard ({render_formula(a.guard)}) is true and "
        f"{conflict.rule_b} guard ({render_formula(b.guard)}) is true."
    )


def clarification_question(program: Program, conflict: Conflict, lang: str = "hi-Latn") -> str:
    """Turn the solver's boundary witness into one question in the user's language."""
    witness = conflict.witness
    days = witness.get("context", {}).get("day")
    names = witness.get("customer", {}).get("name")
    balances = witness.get("customer", {}).get("balance")
    wanted = lang if lang in SUPPORTED_LANGS else "en-IN"
    if isinstance(days, str) and isinstance(names, str) and type(balances) is int:
        day = DAY_LOCAL.get(days, {}).get(wanted, days)
        if wanted == "hi-Latn":
            return f"Agar {day} ho aur {names} ji ka udhaar ₹{balances:,} ho, toh kya aapko notification chahiye?"
        if wanted == "hi-IN":
            return f"अगर {day} हो और {names} जी का उधार ₹{balances:,} हो, तो क्या आपको सूचना चाहिए?"
        if wanted == "mr-IN":
            return f"जर {day} असेल आणि {names} यांचे उधार ₹{balances:,} असेल, तर तुम्हाला सूचना हवी का?"
        if wanted == "ta-IN":
            return f"{day} annaikku {names}-oda udhaar ₹{balances:,} irundha, ungalukku notification venuma?"
        return f"If it is {day} and {names}'s balance is ₹{balances:,}, should you be notified?"
    generic = (
        f"Your rules disagree about {conflict.effect_key} when {render_state(witness)}. "
        f"Which rule should win: {conflict.rule_a} ({effect_outcome(conflict.effect_key, conflict.value_a)}) "
        f"or {conflict.rule_b} ({effect_outcome(conflict.effect_key, conflict.value_b)})?"
    )
    return generic


_NEGATIVE_PATTERNS = [re.compile(p) for p in (
    r"(?<![a-z])nahi[n]?(?![a-z])",
    r"(?<![a-z])nako(?![a-z])",
    r"(?<![a-z])mat\s*bhej",
    r"(?<![a-z])venaam(?![a-z])",
    r"(?<![a-z])vendam(?![a-z])",
    r"(?<![a-z])don'?t(?![a-z])",
    r"(?<![a-z])do\s+not(?![a-z])",
    r"(?<![a-z])no\s+need(?![a-z])",
    r"^\s*no(?![a-z])",
    r"(?<![a-z])suppress(?![a-z])",
    r"(?<![a-z])not(?![a-z])",
    r"(?<![a-z])never(?![a-z])",
    r"नहीं",
    r"नको",
    r"मत\s*भेज",
    r"न\s*भेज",
    r"वेनाम",
    r"வேண்டாம்",
    r"बंद",
)]

_POSITIVE_PATTERNS = [re.compile(p) for p in (
    r"(?<![a-z])haan?(?![a-z])",
    r"(?<![a-z])yes(?![a-z])",
    r"(?<![a-z])bhej(?:o|na|do)?(?![a-z])",
    r"(?<![a-z])notify(?![a-z])",
    r"(?<![a-z])batao(?![a-z])",
    r"बता\s*दो",
    r"बता\s*देना",
    r"(?<![a-z])chahiye(?![a-z])",
    r"(?<![a-z])send(?![a-z])",
    r"चाहिए",
    r"भेज",
    r"बताओ",
    r"सूचना",
    r"हवी",
    r"हवे",
    r"पाठवा",
    r"(?<![a-z])venum(?![a-z])",
    r"(?<![a-z])vaenum(?![a-z])",
    r"வேண்டும்",
    r"(?<![a-z])pannunga(?![a-z])",
    r"(?<![a-z])anuppunga(?![a-z])",
)]


def interpret_answer(answer: str) -> bool:
    """Map a yes/no clarification answer onto the desired notify value.

    Negative cues are checked first so phrases like "nahi chahiye" or
    "notification nahi chahiye" never flip to positive on the word "chahiye".
    """
    if not isinstance(answer, str) or not answer.strip():
        raise ClarificationError("empty clarification answer")
    text = " ".join(unicodedata.normalize("NFC", answer).casefold().split())
    negative = any(pattern.search(text) for pattern in _NEGATIVE_PATTERNS)
    positive = any(pattern.search(text) for pattern in _POSITIVE_PATTERNS)
    if negative:
        return False
    if positive:
        return True
    raise ClarificationError(
        "could not interpret the answer as a choice between notify and suppress; ask again"
    )


def resolve_from_answer(program: Program, conflict: Conflict, answer: str) -> tuple[Program, str]:
    """Answer -> precedence -> rewritten, exception-carrying program.

    Returns (resolved_program, preferred_rule_id). Caller should re-run
    ``analyze`` on the result; the demo and tests do.
    """
    desired = interpret_answer(answer)
    matches = []
    for rule_id, value in ((conflict.rule_a, conflict.value_a), (conflict.rule_b, conflict.value_b)):
        if isinstance(value, bool) and value == desired:
            matches.append(rule_id)
    if len(matches) != 1:
        raise ClarificationError(
            f"answer {answer!r} does not select exactly one of {conflict.rule_a}/{conflict.rule_b} "
            f"(values {conflict.value_a!r}/{conflict.value_b!r}); only notify/suppress conflicts are supported"
        )
    prefer = matches[0]
    other = conflict.rule_b if prefer == conflict.rule_a else conflict.rule_a
    return resolve_conflict(program, prefer_rule_id=prefer, other_rule_id=other), prefer


def explain_receipt(program: Program, receipt: Receipt) -> str:
    """Deterministic narrative bound to a receipt; safe to verbalize verbatim."""
    lines: list[str] = []
    if receipt.replayed:
        lines.append(f"Idempotent replay of receipt {receipt.receipt_id}: no side effect was dispatched again.")
    lines.append(f"Event {receipt.event} with {render_state(receipt.state)}.")
    if receipt.fired_rules:
        fired_bits = []
        for rule_id in receipt.fired_rules:
            rule = program.rule(rule_id)
            fired_bits.append(f"{rule_id} ({render_formula(rule.guard)})")
        lines.append("Active guards: " + "; ".join(fired_bits) + ".")
    else:
        lines.append("No rule guard held, so nothing happened.")
    if not receipt.effects:
        lines.append("No effect was produced.")
    else:
        outcome_bits = []
        for effect_key in sorted(receipt.effects):
            value = receipt.effects[effect_key]
            winner_id = receipt.winners[effect_key]
            winner = program.rule(winner_id)
            outcome_bits.append(
                f"{effect_outcome(effect_key, value)} because {winner_id} won {effect_key} "
                f"at priority {winner.priority} with {render_action(winner)}"
            )
        lines.append("Outcome: " + "; ".join(outcome_bits) + ".")
    if receipt.actions:
        rendered = ", ".join(
            f"{action.get('kind')}({action.get('target') or action.get('tag')})" for action in receipt.actions
        )
        lines.append(("Planned actions (dry run): " if receipt.dry_run else "Delivered actions: ") + rendered + ".")
    else:
        lines.append("No side effect is planned." if receipt.dry_run else "No side effect was delivered.")
    lines.append(f"Receipt {receipt.receipt_id}.")
    return " ".join(lines)


def explain_diff(diff: BehavioralDiff) -> str:
    return (
        f"Behaviour differs on {diff.event} for {diff.effect_key}: old gives "
        f"{effect_outcome(diff.effect_key, diff.old_value) if diff.old_value is not None else 'no effect'}, "
        f"new gives {effect_outcome(diff.effect_key, diff.new_value) if diff.new_value is not None else 'no effect'}. "
        f"Smallest witness: {render_state_human(diff.witness)}."
    )
