"""
Score-suggestion service — the LLM proposes a Q-score for each Q-indicator
based on the bound N-indicator values and the available evidence. The
reviewer can accept the suggestion or override.

This is "AI-assisted review", not "AI-decided scoring". The actual scores
that drive the weighted programme score remain whatever was entered in
q_scores.json. Suggestions are surfaced alongside, with reasoning.

Output shape (per Q):
    {
        "suggested_score": 0|4|7|9|null,
        "current_score": <int>,
        "delta": int,                 # suggested - current
        "agreement": "match" | "softer" | "stricter" | "n/a",
        "reasoning": str,
    }
"""
from __future__ import annotations
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Callable
from .descriptions import desc_q
from .i18n import normalise
from . import llm


_MAX_PARALLEL = 3


# Canonical 0/4/7/9 scale per the NEAA form's Q-Оценка lookup
ALLOWED_SCORES = (0, 4, 7, 9)


def _snap_to_band(value: Any) -> int | None:
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    return min(ALLOWED_SCORES, key=lambda s: abs(s - v))


class ScoreSuggestionService:
    def suggest(
        self,
        scored_standards: list[dict[str, Any]],
        rows: list[dict[str, Any]],
        evidence_lookup: dict[str, list[dict[str, Any]]],
        language: str = "en",
        progress: Callable[[int, int, str], None] | None = None,
    ) -> dict[str, dict[str, Any]]:
        """Return {q_code: suggestion_dict} for every Q in the standards tree.

        Per-standard suggestion calls are fanned out across a small thread pool
        so they run concurrently against Ollama. Output is deterministic in
        Q-code order regardless of completion order.
        """
        lang = normalise(language)
        rows_by_code = {r["indicator"]: r for r in rows}

        # Parallel fan-out
        llm_results: dict[str, dict | None] = {}
        if llm.is_enabled() and len(scored_standards) > 1:
            total = len(scored_standards)
            done = 0
            with ThreadPoolExecutor(max_workers=_MAX_PARALLEL) as pool:
                futures = {
                    pool.submit(self._llm_suggest_for_standard, std, rows_by_code,
                                evidence_lookup.get(std["standard"], []), lang): std["standard"]
                    for std in scored_standards
                }
                for fut in as_completed(futures):
                    std_num = futures[fut]
                    try:
                        llm_results[std_num] = fut.result()
                    except Exception as exc:
                        print(f"[score-suggest] standard {std_num} LLM failed: {exc}")
                        llm_results[std_num] = None
                    done += 1
                    if progress:
                        try:
                            progress(done, total, f"Standard {std_num}")
                        except Exception:
                            pass
        else:
            llm_results = {std["standard"]: None for std in scored_standards}

        # Deterministic assembly
        out: dict[str, dict[str, Any]] = {}
        for std in scored_standards:
            std_num = std["standard"]
            llm_data = llm_results.get(std_num)
            for crit in std["criteria"]:
                for q in crit["q_indicators"]:
                    code = q["code"]
                    current = int(q.get("score") or 0)
                    suggested, reasoning = self._extract(llm_data, code)
                    out[code] = self._build_entry(code, current, suggested, reasoning, lang)
        return out

    # ------------------------------------------------------------------

    def _extract(self, llm_data: dict | None, code: str) -> tuple[int | None, str]:
        if not llm_data:
            return None, ""
        entry = llm_data.get(code) or llm_data.get(code.rstrip(".")) or {}
        if isinstance(entry, dict):
            snapped = _snap_to_band(entry.get("score"))
            return snapped, str(entry.get("reasoning", "")).strip()
        if isinstance(entry, (int, float)):
            return _snap_to_band(entry), ""
        return None, ""

    def _build_entry(
        self, code: str, current: int, suggested: int | None,
        reasoning: str, lang: str,
    ) -> dict[str, Any]:
        agreement = "n/a"
        delta = 0
        if suggested is not None:
            delta = suggested - current
            if suggested == current:
                agreement = "match"
            elif suggested < current:
                agreement = "softer"   # LLM thinks the institution is overrating
            else:
                agreement = "stricter" # LLM thinks the institution is underrating
        return {
            "code": code,
            "current_score": current,
            "suggested_score": suggested,
            "delta": delta,
            "agreement": agreement,
            "reasoning": reasoning or _fallback_reasoning(agreement, lang),
        }

    # ------------------------------------------------------------------

    def _llm_suggest_for_standard(
        self,
        std: dict[str, Any],
        rows_by_code: dict[str, dict[str, Any]],
        evidence: list[dict[str, Any]],
        lang: str,
    ) -> dict | None:
        if not llm.is_enabled():
            return None

        evidence_summary = "; ".join(e.get("text", "") for e in evidence[:5]) or "—"
        q_lines: list[str] = []
        for crit in std["criteria"]:
            for q in crit["q_indicators"]:
                bound = []
                for code in crit.get("n_indicator_codes", []):
                    row = rows_by_code.get(code)
                    if not row:
                        continue
                    disp = row.get("display_value") or row.get("value")
                    if disp not in (None, "—"):
                        bound.append(f"{code}={disp}")
                bound_str = ", ".join(bound) if bound else "no N-indicators bound"
                q_lines.append(
                    f"  - {q['code']} (criterion {crit['criterion']}): {desc_q(q, lang)[:200]}\n"
                    f"    Bound indicators: {bound_str}"
                )
        q_blob = "\n".join(q_lines)

        if lang == "bg":
            prompt = (
                f"Вие сте оценител в НАОА. За всеки Q-показател предложете оценка "
                f"от скалата {{0,4,7,9}} (0=липса, 4=частично, 7=съществено, 9=пълно).\n\n"
                f"Стандарт {std['standard']}: {std.get('title_bg') or std.get('title')}\n\n"
                f"Q-показатели:\n{q_blob}\n\n"
                f"Доказателства: {evidence_summary[:300]}\n\n"
                f"Върнете JSON: "
                f'{{"Q1.1.1":{{"score":7,"reasoning":"2-3 изречения с обосновка"}}, ...}}\n'
                f"reasoning трябва да е 2-3 кратки изречения (около 35-50 думи), "
                f"които позовават конкретни N-показатели или доказателства. "
                f"Оценките са от {{0,4,7,9}}."
            )
        else:
            prompt = (
                f"You are a NEAA reviewer. For each Q-indicator propose a score from "
                f"{{0,4,7,9}} (0=none, 4=partial, 7=substantial, 9=full).\n\n"
                f"Standard {std['standard']}: {std.get('title_en') or std.get('title')}\n\n"
                f"Q-indicators:\n{q_blob}\n\n"
                f"Evidence: {evidence_summary[:300]}\n\n"
                f"Return JSON: "
                f'{{"Q1.1.1":{{"score":7,"reasoning":"2-3 sentence justification"}}, ...}}\n'
                f"reasoning must be 2-3 short sentences (about 35-50 words) that "
                f"reference specific N-indicator values or evidence. Scores from {{0,4,7,9}}."
            )

        data = llm.call_json(prompt, timeout=120.0)
        if not isinstance(data, dict):
            return None
        return data


def _fallback_reasoning(agreement: str, lang: str) -> str:
    if agreement == "n/a":
        return ""
    if lang == "bg":
        return {
            "match":    "Препоръката съвпада с текущата оценка.",
            "softer":   "Препоръчителната оценка е по-ниска от текущата — препоръчва се преглед.",
            "stricter": "Препоръчителната оценка е по-висока от текущата.",
        }[agreement]
    return {
        "match":    "Suggestion matches the current score.",
        "softer":   "Suggested score is lower than the current — review recommended.",
        "stricter": "Suggested score is higher than the current.",
    }[agreement]
