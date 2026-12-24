"""JUGAAD — a spoken-language compiler and verifier for everyday rules."""

from .ir import (
    Action,
    And,
    Atom,
    Const,
    Formula,
    Not,
    Or,
    Program,
    Rule,
    Schema,
    Source,
    semantic_fingerprint,
)

__all__ = [
    "Action",
    "And",
    "Atom",
    "Const",
    "Formula",
    "Not",
    "Or",
    "Program",
    "Rule",
    "Schema",
    "Source",
    "semantic_fingerprint",
]

__version__ = "0.1.0"
