"""
Rules engine — computes scores using the official NEAA weighted formula.

Hierarchy:
  standard (10) → criterion (1-2 per standard) → Q-indicator (3-7 per criterion)

Per-Q score:        reviewer-entered 0..10 (canonically: 0/4/7/9)
Per-criterion:      sum(Q.score * Q.norm_weight)         → 0..10
Per-standard:       weighted mean of criteria (weighted by criterion coefficient)
                    normalised so each standard maps to 0..10
Programme score:    sum(standard_score * standard_coefficient_sum)
                    where coefficient_sum per standard = sum of its criterion coefficients
                    (the form's K column adds to 1.0 across all 10 standards)

This module also exposes a back-compat shim that produces the legacy
`q_score`-per-standard fields so callers that haven't been migrated yet
still receive a working scalar.
"""
from __future__ import annotations
from typing import Any


class RulesEngine:
    # ---------- Primary data formatting (unchanged) ----------

    def format_rows(self, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        formatted = []
        for row in rows:
            item = dict(row)
            value = item.get("value")
            unit = item.get("unit", "")
            if value is None:
                item["display_value"] = "—"
            elif unit == "%":
                item["display_value"] = f"{value}%"
            elif unit == "BGN":
                try:
                    item["display_value"] = f"{float(value):,.0f} BGN".replace(",", " ")
                except (TypeError, ValueError):
                    item["display_value"] = f"{value} BGN"
            else:
                item["display_value"] = str(value)
            formatted.append(item)
        return formatted

    # ---------- Scoring ----------

    def score(
        self,
        standards: list[dict[str, Any]],
        q_scores: dict[str, dict[str, Any]] | None,
    ) -> dict[str, Any]:
        """
        Compute per-Q, per-criterion, per-standard, and programme scores
        from the standards tree and a {q_code: {score, justification}} map.
        Missing scores are treated as 0.
        """
        q_scores = q_scores or {}
        out_standards: list[dict[str, Any]] = []
        programme_numer = 0.0
        programme_denom = 0.0

        for std in standards:
            criteria_out: list[dict[str, Any]] = []
            std_numer = 0.0
            std_denom = 0.0
            for crit in std.get("criteria", []):
                q_total = 0.0
                norm_total = 0.0
                q_out: list[dict[str, Any]] = []
                for q in crit.get("q_indicators", []):
                    code = q["code"]
                    entry = q_scores.get(code, {}) or {}
                    raw_score = _coerce_score(entry.get("score"))
                    nw = _f(q.get("norm_weight"))
                    if nw is None:
                        nw = 0.0
                    q_total += raw_score * nw
                    norm_total += nw
                    q_out.append({
                        "code": code,
                        "description": q.get("description", ""),
                        "score": raw_score,
                        "weight": q.get("weight"),
                        "norm_weight": nw,
                        "justification": entry.get("justification", ""),
                        "justification_en": entry.get("justification_en") or entry.get("justification", ""),
                        "justification_bg": entry.get("justification_bg") or entry.get("justification", ""),
                    })
                # criterion_score is the weighted average of Q-scores (0..10 scale)
                criterion_score = q_total if norm_total else 0.0
                coef = _f(crit.get("coefficient")) or 0.0
                std_numer += criterion_score * coef
                std_denom += coef
                criteria_out.append({
                    "criterion": crit["criterion"],
                    "description": crit.get("description", ""),
                    "coefficient": coef,
                    "criterion_score": round(criterion_score, 2),
                    "q_indicators": q_out,
                    "n_indicator_codes": list(crit.get("n_indicator_codes", [])),
                })

            standard_score = (std_numer / std_denom) if std_denom else 0.0
            std_coef_sum = std_denom  # coefficients add up to the standard's total weight
            programme_numer += standard_score * std_coef_sum
            programme_denom += std_coef_sum
            out_standards.append({
                "standard": std["standard"],
                "title": std.get("title") or std.get("title_en") or "",
                "title_bg": std.get("title_bg"),
                "title_en": std.get("title_en"),
                "coefficient_sum": round(std_coef_sum, 4),
                "standard_score": round(standard_score, 2),
                "criteria": criteria_out,
                # Back-compat: scalar q_score per standard
                "q_score": round(standard_score, 2),
                "q_indicators": sum(len(c["q_indicators"]) for c in criteria_out),
                "n_indicators": sum(len(c["n_indicator_codes"]) for c in criteria_out),
            })

        programme_score = (programme_numer / programme_denom) if programme_denom else 0.0
        return {
            "standards": out_standards,
            "programme_score": round(programme_score, 2),
        }

    # ---------- Metrics (back-compat + new fields) ----------

    def metrics(
        self,
        rows: list[dict[str, Any]],
        scored_standards: list[dict[str, Any]],
        programme_score: float,
    ) -> dict[str, Any]:
        by_indicator = {row["indicator"]: row.get("value") for row in rows}

        def _val(code: str, default: int | float = 0):
            v = by_indicator.get(code)
            return v if v is not None else default

        n_total = sum(s["n_indicators"] for s in scored_standards)
        q_total = sum(s["q_indicators"] for s in scored_standards)
        # Programme score is the canonical "weighted quality score" now
        return {
            "habilitated_staff": _val("N5.1.1", 0),
            "active_doctoral_students": _val("N4.1.2", 0),
            "avg_publications": _val("N5.2.1", 0),
            "employability_outcomes": _val("N4.1.4", 0),
            "n_indicator_count": n_total,
            "q_indicator_count": q_total,
            "weighted_quality_score": round(programme_score, 2),
            "programme_score": round(programme_score, 2),
            "rows_with_values": sum(1 for r in rows if r.get("value") is not None),
            "rows_missing": sum(1 for r in rows if r.get("value") is None),
        }

    # ---------- Time series and employment (unchanged) ----------

    def time_series_table(self, time_series: dict[str, Any]) -> dict[str, Any]:
        years = time_series.get("period_years", [])
        series = time_series.get("series", {})
        table_rows: list[dict[str, Any]] = []
        for indicator, payload in series.items():
            values_by_year = payload.get("values", {})
            row = {
                "indicator": indicator,
                "description": payload.get("description", ""),
                "unit": payload.get("unit", ""),
                "values": [values_by_year.get(str(y)) for y in years],
            }
            row["trend"] = self._trend(row["values"])
            row["mean"] = self._mean(row["values"])
            table_rows.append(row)
        return {"years": years, "rows": table_rows}

    def employment_summary(self, employment: dict[str, Any]) -> dict[str, Any]:
        cohorts = employment.get("cohorts", [])
        if not cohorts:
            return {"cohorts": [], "overall": {}}
        n = len(cohorts)
        averages = {
            key: round(sum(c.get(key, 0) for c in cohorts) / n, 1)
            for key in (
                "academic_career_pct",
                "research_position_pct",
                "industry_pct",
                "public_sector_pct",
                "unemployed_pct",
                "field_match_pct",
            )
        }
        total_graduates = sum(c.get("graduates", 0) for c in cohorts)
        total_respondents = sum(c.get("respondents", 0) for c in cohorts)
        response_rate = round(100 * total_respondents / total_graduates, 1) if total_graduates else 0.0
        return {
            "cohorts": cohorts,
            "overall": {
                "total_graduates": total_graduates,
                "total_respondents": total_respondents,
                "response_rate_pct": response_rate,
                **averages,
            },
        }

    def _trend(self, values: list[Any]) -> str:
        numeric = [v for v in values if isinstance(v, (int, float))]
        if len(numeric) < 2:
            return "flat"
        delta = numeric[-1] - numeric[0]
        if abs(delta) < 0.01 * max(abs(numeric[0]), 1):
            return "flat"
        return "rising" if delta > 0 else "falling"

    def _mean(self, values: list[Any]) -> float | None:
        numeric = [v for v in values if isinstance(v, (int, float))]
        if not numeric:
            return None
        return round(sum(numeric) / len(numeric), 2)


def _f(v) -> float | None:
    if v is None:
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _coerce_score(value) -> float:
    """Coerce a Q-score to a float in [0,10], 0 on failure or missing."""
    if value is None:
        return 0.0
    try:
        f = float(value)
    except (TypeError, ValueError):
        return 0.0
    return max(0.0, min(10.0, f))
