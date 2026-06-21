"""Business-rule validators for SAR primary data and Q-scores."""
from __future__ import annotations
from typing import Any


# Canonical Q-score values per the official form's `Q-Оценка` scale
ALLOWED_Q_SCORES = {0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10}
CANONICAL_Q_SCORES = {0, 4, 7, 9}


class DataValidator:
    """
    Applies business rules to incoming primary data, standards tree, and
    Q-scores. Returns a list of issues categorised by severity (error,
    warning, info). Errors do not block report generation — they are
    surfaced to the user.
    """

    def validate(
        self,
        rows: list[dict[str, Any]],
        standards: list[dict[str, Any]],
        q_scores: dict[str, dict[str, Any]] | None = None,
    ) -> list[dict[str, Any]]:
        issues: list[dict[str, Any]] = []
        seen_indicators: set[str] = set()

        # ---- Primary-data row checks ----
        for row in rows:
            indicator = row.get("indicator", "")
            value = row.get("value")
            unit = row.get("unit")

            if not indicator:
                issues.append({"severity": "error", "indicator": None, "message": f"Row {row.get('ref', '?')} has no indicator code."})
                continue

            if indicator in seen_indicators:
                issues.append({"severity": "warning", "indicator": indicator, "message": f"Indicator {indicator} appears more than once — only the first value will be used."})
            seen_indicators.add(indicator)

            if value is None:
                issues.append({"severity": "info", "indicator": indicator, "message": f"Indicator {indicator} has no value yet."})
                continue

            if not isinstance(value, (int, float)):
                issues.append({"severity": "error", "indicator": indicator, "message": f"Indicator {indicator} value is not numeric (got {type(value).__name__})."})
                continue

            if value < 0:
                issues.append({"severity": "error", "indicator": indicator, "message": f"Indicator {indicator} is negative ({value}) — counts and rates must be ≥ 0."})

            if unit == "%" and value > 100:
                issues.append({"severity": "error", "indicator": indicator, "message": f"Indicator {indicator} is a percentage but exceeds 100% (got {value})."})

            # Indicator-specific business rules
            if indicator == "N4.1.1" and value > 50:
                issues.append({"severity": "warning", "indicator": indicator, "message": f"Applicants-per-place of {value} is unusually high — verify source."})
            if indicator == "N5.1.1" and value < 3:
                issues.append({"severity": "warning", "indicator": indicator, "message": f"Only {value} habilitated staff on primary contract — NEAA typically expects ≥ 3."})
            if indicator == "N5.2.1" and value < 1:
                issues.append({"severity": "warning", "indicator": indicator, "message": f"Average WoS/Scopus publications below 1.0 — research output may be flagged by reviewers."})

        # ---- Standards tree shape checks ----
        if not standards:
            issues.append({"severity": "error", "indicator": None, "message": "Standards tree is empty."})

        all_expected_n_codes: set[str] = set()
        all_q_codes: set[str] = set()
        for std in standards:
            if not std.get("criteria"):
                issues.append({"severity": "warning", "indicator": None, "message": f"Standard {std.get('standard', '?')} has no criteria defined."})
            for crit in std.get("criteria", []):
                if crit.get("coefficient") in (None, 0):
                    issues.append({"severity": "warning", "indicator": None, "message": f"Criterion {crit.get('criterion', '?')} has no coefficient — it will not contribute to the standard score."})
                for code in crit.get("n_indicator_codes", []):
                    all_expected_n_codes.add(code)
                for q in crit.get("q_indicators", []):
                    all_q_codes.add(q["code"])

        # ---- Q-score completeness ----
        q_scores = q_scores or {}
        missing_q = all_q_codes - set(q_scores.keys())
        for code in sorted(missing_q):
            issues.append({"severity": "info", "indicator": code, "message": f"Q-indicator {code} has no reviewer score yet — treated as 0."})

        # Q-score range
        for code, entry in q_scores.items():
            score = entry.get("score") if isinstance(entry, dict) else entry
            if score is None:
                continue
            try:
                s = float(score)
            except (TypeError, ValueError):
                issues.append({"severity": "error", "indicator": code, "message": f"Q-score for {code} is not numeric (got {score!r})."})
                continue
            if s < 0 or s > 10:
                issues.append({"severity": "error", "indicator": code, "message": f"Q-score for {code} is {s} — must be in 0..10."})
            elif s not in CANONICAL_Q_SCORES:
                issues.append({"severity": "info", "indicator": code, "message": f"Q-score for {code} is {s} — outside the canonical 0/4/7/9 scale (will still be scored)."})

        # ---- N-indicator coverage ----
        missing_n = all_expected_n_codes - seen_indicators
        for ind in sorted(missing_n):
            issues.append({"severity": "warning", "indicator": ind, "message": f"N-indicator {ind} is defined in the standards tree but has no primary-data row."})

        return issues

    def summary(self, issues: list[dict[str, Any]]) -> dict[str, int]:
        return {
            "errors": sum(1 for i in issues if i["severity"] == "error"),
            "warnings": sum(1 for i in issues if i["severity"] == "warning"),
            "info": sum(1 for i in issues if i["severity"] == "info"),
            "total": len(issues),
        }
