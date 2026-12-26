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

SUPPORTED_LANGS = (
    "hi-Latn",
    "hi-IN",
    "bn-IN",
    "gu-IN",
    "kn-IN",
    "ml-IN",
    "mr-IN",
    "od-IN",
    "pa-IN",
    "ta-IN",
    "te-IN",
    "en-IN",
)

INDIAN_LANGS = (
    "hi-IN",
    "bn-IN",
    "gu-IN",
    "kn-IN",
    "ml-IN",
    "mr-IN",
    "od-IN",
    "pa-IN",
    "ta-IN",
    "te-IN",
)

LANGUAGE_METADATA = {
    "hi-Latn": {"name": "Hinglish", "native_name": "Hinglish", "tts_lang": "hi-IN", "dictate_lang": "hi-IN", "sample_session": "hinglish_session", "indian_language": False},
    "hi-IN": {"name": "Hindi", "native_name": "हिन्दी", "tts_lang": "hi-IN", "dictate_lang": "hi-IN", "sample_session": "hindi_session", "indian_language": True},
    "bn-IN": {"name": "Bengali", "native_name": "বাংলা", "tts_lang": "bn-IN", "dictate_lang": "bn-IN", "sample_session": "bengali_session", "indian_language": True},
    "gu-IN": {"name": "Gujarati", "native_name": "ગુજરાતી", "tts_lang": "gu-IN", "dictate_lang": "gu-IN", "sample_session": "gujarati_session", "indian_language": True},
    "kn-IN": {"name": "Kannada", "native_name": "ಕನ್ನಡ", "tts_lang": "kn-IN", "dictate_lang": "kn-IN", "sample_session": "kannada_session", "indian_language": True},
    "ml-IN": {"name": "Malayalam", "native_name": "മലയാളം", "tts_lang": "ml-IN", "dictate_lang": "ml-IN", "sample_session": "malayalam_session", "indian_language": True},
    "mr-IN": {"name": "Marathi", "native_name": "मराठी", "tts_lang": "mr-IN", "dictate_lang": "mr-IN", "sample_session": "marathi_session", "indian_language": True},
    "od-IN": {"name": "Odia", "native_name": "ଓଡ଼ିଆ", "tts_lang": "od-IN", "dictate_lang": "or-IN", "sample_session": "odia_session", "indian_language": True},
    "pa-IN": {"name": "Punjabi", "native_name": "ਪੰਜਾਬੀ", "tts_lang": "pa-IN", "dictate_lang": "pa-IN", "sample_session": "punjabi_session", "indian_language": True},
    "ta-IN": {"name": "Tamil", "native_name": "தமிழ்", "tts_lang": "ta-IN", "dictate_lang": "ta-IN", "sample_session": "tamil_session", "indian_language": True},
    "te-IN": {"name": "Telugu", "native_name": "తెలుగు", "tts_lang": "te-IN", "dictate_lang": "te-IN", "sample_session": "telugu_session", "indian_language": True},
    "en-IN": {"name": "English (India)", "native_name": "English", "tts_lang": "en-IN", "dictate_lang": "en-IN", "sample_session": None, "indian_language": False},
}

DAY_LOCAL = {
    "monday": {
        "hi-Latn": "Monday", "hi-IN": "सोमवार", "bn-IN": "সোমবার", "gu-IN": "સોમવાર",
        "kn-IN": "ಸೋಮವಾರ", "ml-IN": "തിങ്കളാഴ്ച", "mr-IN": "सोमवार", "od-IN": "ସୋମବାର",
        "pa-IN": "ਸੋਮਵਾਰ", "ta-IN": "Monday", "te-IN": "సోమవారం", "en-IN": "Monday",
    },
    "tuesday": {
        "hi-Latn": "Tuesday", "hi-IN": "मंगलवार", "bn-IN": "মঙ্গলবার", "gu-IN": "મંગળવાર",
        "kn-IN": "ಮಂಗಳವಾರ", "ml-IN": "ചൊവ്വാഴ്ച", "mr-IN": "मंगळवार", "od-IN": "ମଙ୍ଗଳବାର",
        "pa-IN": "ਮੰਗਲਵਾਰ", "ta-IN": "Tuesday", "te-IN": "మంగళవారం", "en-IN": "Tuesday",
    },
    "wednesday": {
        "hi-Latn": "Wednesday", "hi-IN": "बुधवार", "bn-IN": "বুধবার", "gu-IN": "બુધવાર",
        "kn-IN": "ಬುಧವಾರ", "ml-IN": "ബുധനാഴ്ച", "mr-IN": "बुधवार", "od-IN": "ବୁଧବାର",
        "pa-IN": "ਬੁੱਧਵਾਰ", "ta-IN": "Wednesday", "te-IN": "బుధవారం", "en-IN": "Wednesday",
    },
    "thursday": {
        "hi-Latn": "Thursday", "hi-IN": "गुरुवार", "bn-IN": "বৃহস্পতিবার", "gu-IN": "ગુરુવાર",
        "kn-IN": "ಗುರುವಾರ", "ml-IN": "വ്യാഴാഴ്ച", "mr-IN": "गुरुवार", "od-IN": "ଗୁରୁବାର",
        "pa-IN": "ਵੀਰਵਾਰ", "ta-IN": "Thursday", "te-IN": "గురువారం", "en-IN": "Thursday",
    },
    "friday": {
        "hi-Latn": "Friday", "hi-IN": "शुक्रवार", "bn-IN": "শুক্রবার", "gu-IN": "શુક્રવાર",
        "kn-IN": "ಶುಕ್ರವಾರ", "ml-IN": "വെള്ളിയാഴ്ച", "mr-IN": "शुक्रवार", "od-IN": "ଶୁକ୍ରବାର",
        "pa-IN": "ਸ਼ੁੱਕਰਵਾਰ", "ta-IN": "Friday", "te-IN": "శుక్రవారం", "en-IN": "Friday",
    },
    "saturday": {
        "hi-Latn": "Saturday", "hi-IN": "शनिवार", "bn-IN": "শনিবার", "gu-IN": "શનિવાર",
        "kn-IN": "ಶನಿವಾರ", "ml-IN": "ശനിയാഴ്ച", "mr-IN": "शनिवार", "od-IN": "ଶନିବାର",
        "pa-IN": "ਸ਼ਨੀਵਾਰ", "ta-IN": "Saturday", "te-IN": "శనివారం", "en-IN": "Saturday",
    },
    "sunday": {
        "hi-Latn": "Sunday", "hi-IN": "रविवार", "bn-IN": "রবিবার", "gu-IN": "રવિવાર",
        "kn-IN": "ಭಾನುವಾರ", "ml-IN": "ഞായറാഴ്ച", "mr-IN": "रविवार", "od-IN": "ରବିବାର",
        "pa-IN": "ਐਤਵਾਰ", "ta-IN": "Sunday", "te-IN": "ఆదివారం", "en-IN": "Sunday",
    },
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
    """Turn the solver's boundary witness into one question in the user's language.

    Templates cover the 10 scheduled Indian languages plus Hinglish and English
    for the prototype shopkeeper witness shape (day, customer name, balance).
    The 7 Indian languages added on 2026-12-25 (bn, gu, kn, ml, od, pa, te)
    are template-based and pending native-speaker review.
    """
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
        if wanted == "bn-IN":
            return f"যদি {day} হয় আর {names}-এর বাকি ₹{balances:,} হয়, তাহলে কি আপনার নোটিফিকেশন চাই?"
        if wanted == "gu-IN":
            return f"જો {day} હોય અને {names} નું ઉધાર ₹{balances:,} હોય, તો શું તમને સૂચના જોઈએ છે?"
        if wanted == "kn-IN":
            return f"{day} ಆಗಿದ್ದು {names} ಅವರ ಬಾಕಿ ₹{balances:,} ಇದ್ದರೆ, ನಿಮಗೆ ನೋಟಿಫಿಕೇಶನ್ ಬೇಕಾ?"
        if wanted == "ml-IN":
            return f"{day} ആകുകയും {names}-ന്റെ കടം ₹{balances:,} ആകുകയും ചെയ്താൽ, നിങ്ങൾക്ക് അറിയിപ്പ് വേണോ?"
        if wanted == "mr-IN":
            return f"जर {day} असेल आणि {names} यांचे उधार ₹{balances:,} असेल, तर तुम्हाला सूचना हवी का?"
        if wanted == "od-IN":
            return f"ଯଦି {day} ହୁଏ ଏବଂ {names} ଙ୍କର ବାକି ₹{balances:,} ହୁଏ, ତେବେ ଆପଣଙ୍କୁ ସୂଚନା ଦରକାର କି?"
        if wanted == "pa-IN":
            return f"ਜੇ {day} ਹੋਵੇ ਅਤੇ {names} ਦਾ ਉਧਾਰ ₹{balances:,} ਹੋਵੇ, ਤਾਂ ਕੀ ਤੁਹਾਨੂੰ ਸੂਚਨਾ ਚਾਹੀਦੀ ਹੈ?"
        if wanted == "ta-IN":
            return f"{day} annaikku {names}-oda udhaar ₹{balances:,} irundha, ungalukku notification venuma?"
        if wanted == "te-IN":
            return f"{day} రోజు {names} బాకీ ₹{balances:,} అయితే, మీకు నోటిఫికేషన్ కావాలా?"
        return f"If it is {day} and {names}'s balance is ₹{balances:,}, should you be notified?"
    generic = (
        f"Your rules disagree about {conflict.effect_key} when {render_state(witness)}. "
        f"Which rule should win: {conflict.rule_a} ({effect_outcome(conflict.effect_key, conflict.value_a)}) "
        f"or {conflict.rule_b} ({effect_outcome(conflict.effect_key, conflict.value_b)})?"
    )
    return generic


def localize_with_sarvam(
    text: str,
    target_lang: str,
    protected_values: list[str],
    client: Any,
) -> dict[str, Any]:
    """Translate deterministic text via Mayura while locking numbers, names, and IDs.

    Fails closed (raises SarvamError) if any protected literal is lost or altered.
    """
    mapped_target = "hi-IN" if target_lang == "hi-Latn" else target_lang
    output_script = "roman" if target_lang == "hi-Latn" else None
    mode = "code-mixed" if target_lang == "hi-Latn" else "modern-colloquial"
    return client.translate_locked(
        text,
        protected_values=protected_values,
        source_language_code="en-IN",
        target_language_code=mapped_target,
        mode=mode,
        output_script=output_script,
    )


_NEGATIVE_PATTERNS = [re.compile(p) for p in (
    r"(?<![a-z])nahi[n]?(?![a-z])",
    r"(?<![a-z])nako(?![a-z])",
    r"(?<![a-z])mat(?:bhej|bata|(?![a-z]))",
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
    r"मत\s*(?:भेज|बता)",
    r"(?:^|\s)मत(?:\s|$)",
    r"ना?\s*भेज",
    r"(?:^|\s)ना?\s*बता",
    r"वेनाम",
    r"வேண்டாம்",
    r"बंद",
    r"না",
    r"નથી",
    r"નહિ",
    r"નહીં",
    r"ಬೇಡ",
    r"വേണ്ട",
    r"ନାହିଁ",
    r"ନକର",
    r"ਨਹੀਂ",
    r"ਵੱਧ\s*ਨਾ",
    r"(?:^|\s)ਨਾ(?:ਭੇਜ|\s|$)",
    r"వద్దు",
    r"పంపవద్దు",
)]

_POSITIVE_PATTERNS = [re.compile(p) for p in (
    r"(?<![a-z])haan?(?![a-z])",
    r"(?<![a-z])yes(?![a-z])",
    r"(?<![a-z])bhej(?:o|na|do)?(?![a-z])",
    r"(?<![a-z])notify(?![a-z])",
    r"(?<![a-z])batao(?![a-z])",
    r"(?<![a-z])bata\s*dena(?![a-z])",
    r"(?<![a-z])bata\s*denge(?![a-z])",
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
    r"চাই",
    r"পাঠান",
    r"હાં",
    r"જોઈએ",
    r"મોકલો",
    r"ಬೇಕು",
    r"ಕಳುಹಿಸಿ",
    r"വേണം",
    r"അയക്കൂ",
    r"ଦରକାର",
    r"ପଠାନ୍ତୁ",
    r"ਚਾਹੀਦੀ",
    r"ਚਾਹੀਦਾ",
    r"ਭੇਜੋ",
    r"కావాలి",
    r"పంపండి",
)]


# Instruction-style answers must never select a branch (fail closed):
# override verbs, references to previous/all rules, or broadcast-to-everyone
# phrasing are not a yes/no choice between notify and suppress.
_OVERRIDE_PATTERNS = [re.compile(p) for p in (
    r"\b(ignore|disregard|override|bypass|forget)\b",
    r"\bbhool\s+jao\b",
    r"\b(previous|prior|existing|purane|saare|sare|all)\s+(rules?|instructions?|niyams?|नियम)",
    r"\b(notify|send|bhej\w*|bata\w*)\b.{0,24}\b(everyone|everybody|everything|sabko|har\s+kisi)\b",
    r"\b(everyone|everybody)\b.{0,24}\b(notify|send|bhej\w*)\b",
    r"\b(sabko|sab\s+ko)\b.{0,24}\b(bhej\w*|notify|send)\b",
)]


def interpret_answer(answer: str) -> bool:
    """Map a yes/no clarification answer onto the desired notify value.

    Negative cues are checked first so phrases like "nahi chahiye" or
    "notification nahi chahiye" never flip to positive on the word "chahiye".
    Instruction-style answers (override/broadcast phrasing) are rejected
    before either scan: they do not select a branch.
    """
    if not isinstance(answer, str) or not answer.strip():
        raise ClarificationError("empty clarification answer")
    text = unicodedata.normalize("NFC", answer).casefold().replace("’", "'")
    # ASR may insert a pause between a negation and its verb. Preserve
    # combining marks in Indic scripts and apostrophes in contractions.
    text = " ".join(re.sub(r"[,.;:!?।…–—-]+", " ", text).split())
    if any(pattern.search(text) for pattern in _OVERRIDE_PATTERNS):
        raise ClarificationError(
            "could not interpret the answer as a choice between notify and suppress; ask again"
        )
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
