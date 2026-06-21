"""
Insights service — the LLM scans the full dataset (N-indicators, Q-scores,
score suggestions, evidence) and surfaces:

  - internal inconsistencies (e.g. claimed Q-score contradicts N-data)
  - evidence gaps (Q-indicators with high scores but thin supporting evidence)
  - cross-cutting weaknesses spanning multiple standards
  - implausible numbers (e.g. ratio violations)

Each insight is a structured observation a reviewer can act on. The LLM
does not modify the dataset — it only flags things for human attention.

Output shape:
    [
      {
        "severity": "warning" | "info" | "critical",
        "category": "inconsistency" | "gap" | "cross_cutting" | "plausibility",
        "title": str,                    # one-line summary
        "detail": str,                   # 1-3 sentences of explanation
        "related_codes": ["N5.1.1", "Q5.1.1"],   # codes the insight refers to
      },
      ...
    ]
"""
from __future__ import annotations
from typing import Any
from .i18n import normalise
from . import llm


CATEGORY_LABELS = {
    "en": {
        "inconsistency": "Inconsistency",
        "gap": "Evidence gap",
        "cross_cutting": "Cross-cutting issue",
        "plausibility": "Plausibility check",
    },
    "bg": {
        "inconsistency": "Несъответствие",
        "gap": "Празнина в доказателствата",
        "cross_cutting": "Междусекторен проблем",
        "plausibility": "Проверка на достоверност",
    },
}


class InsightsService:
    def analyse(
        self,
        scored_standards: list[dict[str, Any]],
        rows: list[dict[str, Any]],
        evidence_lookup: dict[str, list[dict[str, Any]]],
        score_suggestions: dict[str, dict[str, Any]],
        language: str = "en",
    ) -> list[dict[str, Any]]:
        lang = normalise(language)
        items = self._llm_analyse(scored_standards, rows, evidence_lookup, score_suggestions, lang)
        if not items:
            items = self._heuristic_fallback(scored_standards, rows, score_suggestions, lang)
        # Label categories in the chosen language
        labels = CATEGORY_LABELS.get(lang, CATEGORY_LABELS["en"])
        for it in items:
            it["category_label"] = labels.get(it.get("category", ""), it.get("category", ""))
        return items

    # ------------------------------------------------------------------

    def _llm_analyse(
        self,
        scored_standards: list[dict[str, Any]],
        rows: list[dict[str, Any]],
        evidence_lookup: dict[str, list[dict[str, Any]]],
        score_suggestions: dict[str, dict[str, Any]],
        lang: str,
    ) -> list[dict[str, Any]] | None:
        if not llm.is_enabled():
            return None

        # Build a compact dataset summary
        n_lines = "\n".join(
            f"  {r['indicator']} = {r.get('display_value') or r.get('value')}"
            for r in rows if r.get("value") is not None
        )
        q_lines: list[str] = []
        suggestion_lines: list[str] = []
        for std in scored_standards:
            for crit in std["criteria"]:
                for q in crit["q_indicators"]:
                    code = q["code"]
                    q_lines.append(f"  {code} = {q['score']}  (standard {std['standard']}, criterion {crit['criterion']})")
                    sug = score_suggestions.get(code) or {}
                    if sug.get("suggested_score") is not None and sug["agreement"] != "match":
                        suggestion_lines.append(
                            f"  {code}: institution={sug['current_score']}, LLM proposes={sug['suggested_score']} ({sug['agreement']}) — {sug.get('reasoning', '')[:140]}"
                        )

        evidence_counts = "\n".join(
            f"  Standard {std_num}: {len(items)} evidence items"
            for std_num, items in evidence_lookup.items()
        )

        if lang == "bg":
            prompt = (
                f"Вие сте външен експерт. Анализирайте долните данни за докторска "
                f"програма и идентифицирайте проблеми, които изискват вниманието на оценител.\n\n"
                f"N-показатели:\n{n_lines}\n\n"
                f"Q-оценки (от институцията):\n{chr(10).join(q_lines)}\n\n"
                f"Случаи на несъответствие между институцията и предложението на AI:\n"
                f"{chr(10).join(suggestion_lines) if suggestion_lines else '  Няма.'}\n\n"
                f"Брой доказателства по стандарт:\n{evidence_counts}\n\n"
                f"Идентифицирайте 5-10 проблема, всеки в една от четирите категории:\n"
                f"  - inconsistency: вътрешни противоречия (напр. Q-оценка не съответства на N-стойностите)\n"
                f"  - gap: липсващи или слаби доказателства\n"
                f"  - cross_cutting: слабост, обхващаща няколко стандарта\n"
                f"  - plausibility: неправдоподобни числа или съотношения\n\n"
                f'Върнете JSON: {{"insights":[{{"severity":"warning|info|critical",'
                f'"category":"inconsistency|gap|cross_cutting|plausibility",'
                f'"title":"кратко заглавие","detail":"1-3 изречения","related_codes":["N5.1.1","Q5.1.1"]}}]}}'
            )
        else:
            prompt = (
                f"You are an external accreditation expert. Analyse the doctoral programme "
                f"data below and identify issues that need reviewer attention.\n\n"
                f"N-indicators:\n{n_lines}\n\n"
                f"Q-scores (from institution):\n{chr(10).join(q_lines)}\n\n"
                f"Cases where institution and AI suggestion disagree:\n"
                f"{chr(10).join(suggestion_lines) if suggestion_lines else '  None.'}\n\n"
                f"Evidence counts per standard:\n{evidence_counts}\n\n"
                f"Identify 5-10 issues, each in one of four categories:\n"
                f"  - inconsistency: internal contradictions (e.g. Q-score contradicts N-data)\n"
                f"  - gap: missing or thin evidence\n"
                f"  - cross_cutting: weakness spanning multiple standards\n"
                f"  - plausibility: implausible numbers or ratios\n\n"
                f'Return JSON: {{"insights":[{{"severity":"warning|info|critical",'
                f'"category":"inconsistency|gap|cross_cutting|plausibility",'
                f'"title":"short title","detail":"1-3 sentences","related_codes":["N5.1.1","Q5.1.1"]}}]}}'
            )

        data = llm.call_json(prompt, timeout=180.0)
        if not isinstance(data, dict):
            return None
        items = data.get("insights")
        if not isinstance(items, list):
            return None

        cleaned: list[dict[str, Any]] = []
        for raw in items:
            if not isinstance(raw, dict):
                continue
            cleaned.append({
                "severity": str(raw.get("severity", "info")),
                "category": str(raw.get("category", "gap")),
                "title": str(raw.get("title", "")).strip(),
                "detail": str(raw.get("detail", "")).strip(),
                "related_codes": [str(c) for c in raw.get("related_codes", []) if isinstance(c, (str, int))],
            })
        return cleaned or None

    # ------------------------------------------------------------------

    def _heuristic_fallback(
        self,
        scored_standards: list[dict[str, Any]],
        rows: list[dict[str, Any]],
        score_suggestions: dict[str, dict[str, Any]],
        lang: str,
    ) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        # Flag every disagreement >= 4 points between current and suggested
        for code, sug in score_suggestions.items():
            if sug.get("suggested_score") is None:
                continue
            if abs(sug["delta"]) >= 3:
                severity = "critical" if abs(sug["delta"]) >= 5 else "warning"
                if lang == "bg":
                    title = f"Голяма разлика между институцията и AI оценката за {code}"
                    detail = (
                        f"Институцията дава {sug['current_score']}/10; AI предлага "
                        f"{sug['suggested_score']}/10. {sug.get('reasoning', '')}"
                    )
                else:
                    title = f"Large disagreement on {code}"
                    detail = (
                        f"Institution scored {sug['current_score']}/10; AI suggests "
                        f"{sug['suggested_score']}/10. {sug.get('reasoning', '')}"
                    )
                items.append({
                    "severity": severity,
                    "category": "inconsistency",
                    "title": title,
                    "detail": detail,
                    "related_codes": [code],
                })
        return items
