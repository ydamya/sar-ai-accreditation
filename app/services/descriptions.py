"""
Language-aware description helpers.

The official NEAA form (and our standards.json) holds Bulgarian text only,
because that is the canonical submission language. For internal/peer-review
output in English, we maintain a parallel translation file at
`data/translations_en.json`. At runtime, callers pick the right text using
`desc_criterion()`, `desc_q()`, and `desc_n()`.
"""
from __future__ import annotations
import json
from functools import lru_cache
from ..config import DATA_DIR


@lru_cache(maxsize=1)
def _translations_en() -> dict:
    path = DATA_DIR / "translations_en.json"
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def desc_criterion(criterion_obj: dict, language: str) -> str:
    """
    Pick the criterion description in the target language.
    Falls back to the Bulgarian original when no translation exists.
    """
    if language == "en":
        return (
            _translations_en().get("criteria", {}).get(criterion_obj["criterion"])
            or criterion_obj.get("description", "")
        )
    return criterion_obj.get("description", "")


def desc_q(q_obj: dict, language: str) -> str:
    """Pick the Q-indicator description in the target language."""
    if language == "en":
        return (
            _translations_en().get("q_indicators", {}).get(q_obj["code"])
            or q_obj.get("description", "")
        )
    return q_obj.get("description", "")


def desc_n(n_obj: dict, language: str) -> str:
    """Pick the N-indicator (primary-data row) description in the target language."""
    code = n_obj.get("indicator") or n_obj.get("code") or ""
    if language == "en":
        return (
            _translations_en().get("n_indicators", {}).get(code)
            or n_obj.get("description", "")
        )
    return n_obj.get("description", "")
