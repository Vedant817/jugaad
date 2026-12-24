"""Load the demo schema, sessions and fixtures from the repository."""
from __future__ import annotations

import json
import os
import unicodedata
from pathlib import Path
from typing import Any, Iterator

from .ir import Schema

PACKAGE_DIR = Path(__file__).resolve().parent
DEFAULT_FIXTURES_DIR = PACKAGE_DIR.parents[1] / "fixtures"


def fixtures_dir() -> Path:
    root = Path(os.environ.get("JUGAAD_FIXTURES", str(DEFAULT_FIXTURES_DIR)))
    if not root.is_dir():
        raise FileNotFoundError(
            f"fixtures directory not found at {root}; set JUGAAD_FIXTURES to the repo's fixtures/ folder"
        )
    return root


def normalize_utterance(text: str) -> str:
    """Normalize Unicode and whitespace for lookup; provenance keeps the original."""
    if not isinstance(text, str):
        raise TypeError("utterance must be a string")
    text = unicodedata.normalize("NFC", text)
    return " ".join(text.split()).casefold()


def load_schema(path: str | os.PathLike[str] | None = None) -> Schema:
    schema_path = Path(path) if path is not None else fixtures_dir() / "schema.json"
    return Schema.from_dict(json.loads(schema_path.read_text(encoding="utf-8")))


def session_paths() -> list[Path]:
    return sorted((fixtures_dir() / "sessions").glob("*.json"))


def list_sessions() -> list[str]:
    return [path.stem for path in session_paths()]


def load_session(name: str) -> dict[str, Any]:
    if not name or "/" in name or "\\" in name or ".." in name:
        raise ValueError(f"invalid session name {name!r}")
    path = fixtures_dir() / "sessions" / f"{name}.json"
    if not path.is_file():
        available = ", ".join(list_sessions())
        raise FileNotFoundError(f"unknown fixture session {name!r}; available: {available}")
    session = json.loads(path.read_text(encoding="utf-8"))
    for key in ("name", "language", "utterances", "rules"):
        if key not in session:
            raise ValueError(f"{path}: missing key {key!r}")
    if session["name"] != name:
        raise ValueError(f"{path}: session name {session['name']!r} does not match file name {name!r}")
    if not isinstance(session["language"], str) or not session["language"]:
        raise ValueError(f"{path}: language must be a non-empty string")
    rules = session["rules"]
    if not isinstance(rules, list) or not rules:
        raise ValueError(f"{path}: rules must be a non-empty list")
    rule_ids: list[str] = []
    for index, rule in enumerate(rules):
        if not isinstance(rule, dict) or not isinstance(rule.get("id"), str):
            raise ValueError(f"{path}: rules[{index}] must be an object with a string id")
        if "source" in rule:
            raise ValueError(f"{path}: rules[{index}] must not embed provenance; it is attached by the parser")
        rule_ids.append(rule["id"])

    utterances = session["utterances"]
    if not isinstance(utterances, list) or not utterances:
        raise ValueError(f"{path}: utterances must be a non-empty list")
    referenced: dict[str, int] = {rule_id: 0 for rule_id in rule_ids}
    for index, item in enumerate(utterances):
        if not isinstance(item, dict):
            raise ValueError(f"{path}: utterances[{index}] must be an object with text and rule_ids")
        text = item.get("text")
        ids = item.get("rule_ids")
        if not isinstance(text, str) or not text.strip():
            raise ValueError(f"{path}: utterances[{index}].text must be a non-empty string")
        if not isinstance(ids, list) or not ids or not all(isinstance(i, str) for i in ids):
            raise ValueError(f"{path}: utterances[{index}].rule_ids must be a non-empty list of strings")
        for rule_id in ids:
            if rule_id not in referenced:
                raise ValueError(f"{path}: utterances[{index}] references unknown rule {rule_id!r}")
            referenced[rule_id] += 1
    missing = sorted(rule_id for rule_id, count in referenced.items() if count == 0)
    duplicated = sorted(rule_id for rule_id, count in referenced.items() if count > 1)
    if missing:
        raise ValueError(f"{path}: rules without a spoken source: {missing}")
    if duplicated:
        raise ValueError(f"{path}: rules attributed to more than one utterance: {duplicated}")
    return session


def iter_sessions() -> Iterator[dict[str, Any]]:
    for path in session_paths():
        yield load_session(path.stem)


def utterance_texts(session: dict[str, Any]) -> list[str]:
    return [item["text"] for item in session["utterances"]]
