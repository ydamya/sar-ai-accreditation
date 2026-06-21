"""
Action plan generator — derives a structured improvement plan from the
per-Q-criterion scores, validation issues, and SWOT analysis.

Targeting is now per Q-indicator: any Q-block scoring below the high
threshold becomes a candidate, with priority driven by score band and
the presence of related N-indicator validation errors.
"""
from __future__ import annotations
from datetime import date, timedelta
from typing import Any
from .i18n import t, normalise, OWNER_BY_STANDARD_KEY
from . import llm


PRIORITY_ORDER = {"high": 0, "medium": 1, "low": 2}


def _suggested_owner(standard: str, lang: str) -> str:
    key = OWNER_BY_STANDARD_KEY.get(standard, "ap_owner_director")
    return t(key, lang)


def _suggested_kpi(q_code: str, q_score: float, lang: str) -> str:
    target = round(min(10.0, q_score + 2.0), 1)
    return t("ap_kpi_template", lang, standard=q_code, current=q_score, target=target)


def _priority(q_score: float, has_errors: bool) -> str:
    if has_errors or q_score < 4:
        return "high"
    if q_score < 7:
        return "medium"
    return "low"


def _deadline(priority: str) -> str:
    today = date.today()
    months = {"high": 3, "medium": 6, "low": 12}[priority]
    return (today + timedelta(days=30 * months)).isoformat()


class ActionPlanService:
    def build(
        self,
        sections: list[dict[str, Any]],
        swot: dict[str, list[str]],
        validation_issues: list[dict[str, Any]],
        metrics: dict[str, Any],
        language: str = "en",
    ) -> list[dict[str, Any]]:
        lang = normalise(language)
        targets = self._select_q_targets(sections, validation_issues)
        if not targets:
            return self._cross_cutting_items(swot, 1, lang)

        # Per-Q items (LLM-written issue/action prose, deterministic owner/deadline/KPI)
        llm_items = self._llm_items(targets, swot, lang)
        plan: list[dict[str, Any]] = []
        for idx, target in enumerate(targets, start=1):
            entry = (llm_items or {}).get(target["q_code"], {})
            issue = entry.get("issue") or self._fallback_issue(target, lang)
            action = entry.get("action") or self._fallback_action(target, lang)
            plan.append({
                "id": f"AP{idx:02d}",
                "type": "per_q",
                "standard": target["standard"],
                "criterion": target["criterion"],
                "q_code": target["q_code"],
                "issue": issue,
                "action": action,
                "owner": _suggested_owner(target["standard"], lang),
                "deadline": _deadline(target["priority"]),
                "kpi": _suggested_kpi(target["q_code"], target["q_score"], lang),
                "priority": target["priority"],
                "llm_generated": target["q_code"] in (llm_items or {}),
            })

        # NEW: thematic cross-cutting initiatives (LLM groups related weaknesses)
        initiatives = self._llm_cross_cutting_initiatives(targets, sections, swot, lang)
        for idx, init in enumerate(initiatives, start=len(plan) + 1):
            plan.append({
                "id": f"AP{idx:02d}",
                "type": "initiative",
                "standard": init.get("primary_standard", "0"),
                "criterion": "",
                "q_code": ", ".join(init.get("related_qs", [])[:6]),
                "issue": init.get("theme", ""),
                "action": init.get("action", ""),
                "owner": init.get("owner") or t("ap_owner_director", lang),
                "deadline": _deadline(init.get("priority", "medium")),
                "kpi": init.get("kpi", ""),
                "priority": init.get("priority", "medium"),
                "llm_generated": True,
            })

        plan.extend(self._cross_cutting_items(swot, len(plan) + 1, lang))
        plan.sort(key=lambda x: (PRIORITY_ORDER[x["priority"]], x.get("type", "z"), x["standard"], x.get("q_code") or ""))
        return plan

    # ------------------------------------------------------------------

    def _llm_cross_cutting_initiatives(
        self,
        targets: list[dict[str, Any]],
        sections: list[dict[str, Any]],
        swot: dict[str, list[str]],
        lang: str,
    ) -> list[dict[str, Any]]:
        """Ask the LLM to group related weaknesses into 2-4 thematic initiatives."""
        if not llm.is_enabled() or not targets:
            return []

        weakness_lines = []
        for t_ in targets[:30]:
            weakness_lines.append(
                f"  - {t_['q_code']} (std {t_['standard']}): score {t_['q_score']:.0f}/10 — {t_['q_description'][:120]}"
            )
        weak_block = "\n".join(weakness_lines)
        swot_weaknesses = "\n".join(f"- {w}" for w in swot.get("weaknesses", [])[:5]) or "- none"

        if lang == "bg":
            prompt = (
                f"Вие сте академичен анализатор. Анализирайте следните Q-показатели "
                f"под нивото на пълно съответствие и групирайте свързаните слабости в "
                f"2-4 тематични инициативи (не по една инициатива на показател).\n\n"
                f"Q-показатели под прага:\n{weak_block}\n\n"
                f"Слабости от SWOT:\n{swot_weaknesses}\n\n"
                f"Върнете JSON: {{\"initiatives\":["
                f'{{"theme":"кратко тема","action":"какво да се направи (2-3 изречения)",'
                f'"related_qs":["Q1.1.5","Q3.1.5"],"primary_standard":"1",'
                f'"owner":"длъжност","priority":"high|medium|low","kpi":"критерий за успех"}}]}}'
            )
        else:
            prompt = (
                f"You are an academic accreditation analyst. Look at the Q-indicators below "
                f"scoring under full compliance and group related weaknesses into 2-4 "
                f"thematic initiatives (NOT one initiative per indicator).\n\n"
                f"Below-threshold Q-indicators:\n{weak_block}\n\n"
                f"SWOT weaknesses:\n{swot_weaknesses}\n\n"
                f"Return JSON: {{\"initiatives\":["
                f'{{"theme":"short theme","action":"what to do (2-3 sentences)",'
                f'"related_qs":["Q1.1.5","Q3.1.5"],"primary_standard":"1",'
                f'"owner":"role","priority":"high|medium|low","kpi":"success criterion"}}]}}'
            )

        data = llm.call_json(prompt, timeout=180.0)
        if not isinstance(data, dict):
            return []
        items = data.get("initiatives")
        if not isinstance(items, list):
            return []

        cleaned = []
        for raw in items:
            if not isinstance(raw, dict):
                continue
            theme = str(raw.get("theme", "")).strip()
            action = str(raw.get("action", "")).strip()
            if not theme or not action:
                continue
            cleaned.append({
                "theme": theme,
                "action": action,
                "related_qs": [str(c) for c in raw.get("related_qs", []) if isinstance(c, (str, int))],
                "primary_standard": str(raw.get("primary_standard", "0")),
                "owner": str(raw.get("owner", "")).strip(),
                "priority": str(raw.get("priority", "medium")).strip().lower(),
                "kpi": str(raw.get("kpi", "")).strip(),
            })
        return cleaned

    # ------------------------------------------------------------------

    def _select_q_targets(self, sections: list[dict[str, Any]], validation_issues: list[dict[str, Any]]) -> list[dict[str, Any]]:
        targets: list[dict[str, Any]] = []
        for section in sections:
            std = section["standard"]
            for crit in section.get("criteria", []):
                for q in crit.get("q_blocks", []):
                    score = q["q_score"]
                    if score >= 9:
                        continue
                    related_errors = [
                        i for i in validation_issues
                        if i["severity"] == "error" and (i.get("indicator") or "") in q.get("indicator_codes", [])
                    ]
                    related_warnings = [
                        i for i in validation_issues
                        if i["severity"] == "warning" and (i.get("indicator") or "") in q.get("indicator_codes", [])
                    ]
                    targets.append({
                        "standard": std,
                        "criterion": crit["criterion"],
                        "q_code": q["q_code"],
                        "q_description": q["q_description"],
                        "q_score": score,
                        "priority": _priority(score, bool(related_errors)),
                        "errors": related_errors,
                        "warnings": related_warnings,
                    })
        return targets

    def _llm_items(
        self,
        targets: list[dict[str, Any]],
        swot: dict[str, list[str]],
        lang: str,
    ) -> dict[str, dict[str, str]] | None:
        if not llm.is_enabled() or not targets:
            return None

        target_lines = []
        for tgt in targets:
            err_summary = "; ".join(e["message"] for e in tgt["errors"][:2]) if tgt["errors"] else "none"
            warn_summary = "; ".join(w["message"] for w in tgt["warnings"][:2]) if tgt["warnings"] else "none"
            target_lines.append(
                f"- {tgt['q_code']} (Standard {tgt['standard']}, criterion {tgt['criterion']}): "
                f"score={tgt['q_score']:.0f}/10, priority={tgt['priority']}; "
                f"\"{tgt['q_description'][:160]}\"; errors=[{err_summary}], warnings=[{warn_summary}]"
            )
        targets_block = "\n".join(target_lines)
        weaknesses_block = "\n".join(f"- {w}" for w in swot.get("weaknesses", [])[:4]) or "- none"
        code_list_json = ", ".join(f'"{tgt["q_code"]}"' for tgt in targets)

        if lang == "bg":
            prompt = (
                f"Вие сте академичен анализатор по акредитация. За всеки от изброените Q-показатели "
                f"напишете конкретно описание на проблема и конкретно действие за подобрение НА БЪЛГАРСКИ.\n\n"
                f"Q-показатели за подобрение:\n{targets_block}\n\n"
                f"Слаби страни от SWOT:\n{weaknesses_block}\n\n"
                f"Върнете JSON с точно тази структура (ключовете са Q-кодовете: {code_list_json}):\n"
                f'{{"<Q-код>":{{"issue":"едно изречение","action":"едно или две изречения"}}, ...}}'
            )
        else:
            prompt = (
                f"You are an academic accreditation analyst. For each listed Q-indicator write a "
                f"specific issue description and a specific improvement action IN ENGLISH.\n\n"
                f"Q-indicators needing action:\n{targets_block}\n\n"
                f"Weaknesses from SWOT:\n{weaknesses_block}\n\n"
                f"Return JSON keyed by Q-code ({code_list_json}):\n"
                f'{{"<Q-code>":{{"issue":"one sentence","action":"one or two sentences"}}, ...}}'
            )

        data = llm.call_json(prompt, timeout=180.0)
        if not isinstance(data, dict):
            return None

        cleaned: dict[str, dict[str, str]] = {}
        for code, entry in data.items():
            if not isinstance(entry, dict):
                continue
            issue = entry.get("issue")
            action = entry.get("action")
            if isinstance(issue, str) and isinstance(action, str) and issue.strip() and action.strip():
                cleaned[str(code)] = {"issue": issue.strip(), "action": action.strip()}
        return cleaned or None

    # ------------------------------------------------------------------

    def _fallback_issue(self, target: dict[str, Any], lang: str) -> str:
        std = target["standard"]
        q = target["q_code"]
        score = target["q_score"]
        if target["errors"]:
            return t("ap_issue_errors", lang, standard=q, title=target["q_description"][:80], n_errors=len(target["errors"]), q_score=score)
        if score < 7.0:
            return t("ap_issue_developing", lang, standard=q, title=target["q_description"][:80], q_score=score)
        return t("ap_issue_acceptable", lang, standard=q, title=target["q_description"][:80], q_score=score)

    def _fallback_action(self, target: dict[str, Any], lang: str) -> str:
        std = target["standard"]
        if target["errors"]:
            action = t("ap_action_errors", lang)
        elif target["q_score"] < 7.0:
            action = t("ap_action_developing", lang, standard=std)
        else:
            action = t("ap_action_acceptable", lang, standard=std)
        if target["warnings"]:
            warning_summary = "; ".join(w["message"] for w in target["warnings"][:2])
            action = action + t("ap_warning_suffix", lang, warnings=warning_summary)
        return action

    def _cross_cutting_items(self, swot: dict[str, list[str]], start_id: int, lang: str) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        weaknesses = swot.get("weaknesses", [])
        for idx, weakness in enumerate(weaknesses):
            items.append({
                "id": f"AP{start_id + idx:02d}",
                "standard": "0",
                "criterion": "",
                "q_code": "",
                "issue": weakness,
                "action": t("ap_cross_cutting_action", lang),
                "owner": t("ap_owner_director", lang),
                "deadline": _deadline("medium"),
                "kpi": t("ap_cross_cutting_kpi", lang),
                "priority": "medium",
                "llm_generated": False,
            })
        return items
