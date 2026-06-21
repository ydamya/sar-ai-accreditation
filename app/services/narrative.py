"""
Narrative generator — emits the per-Q-criterion sections that match the
NEAA `Образец 1` SAR template (one narrative paragraph per Q-indicator,
grouped under criteria, grouped under standards).

Each standard becomes one section. Inside, each criterion holds an
ordered list of Q-blocks; each Q-block has its own narrative plus a
list of bound N-indicator codes (so the DOCX exporter can render the
official "Анализ на стойностите на индикатори" boxes).

LLM batching: one call per standard produces narratives for all Q-blocks
in that standard at once (≈ 10 calls/run, same cost as before).
"""
from __future__ import annotations
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Callable
from ..schemas import ProjectConfig
from .citations import CitationRegistry
from .descriptions import desc_criterion, desc_q
from .i18n import t, normalise
from . import llm


# How many per-standard LLM calls can be in flight simultaneously. Ollama
# serves multiple requests by queueing them on the GPU; 3 is a safe default
# that gives most of the speedup without thrashing.
_MAX_PARALLEL = 3


def _compliance_band(score: float, lang: str) -> tuple[str, str]:
    """Return (band_title_case, band_lowercase) keys for the given Q-score."""
    if score >= 9:
        key = "compliance_full"
    elif score >= 7:
        key = "compliance_substantial"
    elif score >= 4:
        key = "compliance_partial"
    else:
        key = "compliance_none"
    label = t(key, lang)
    return label, label.lower()


class NarrativeService:
    def build_sections(
        self,
        rows: list[dict[str, Any]],
        scored_standards: list[dict[str, Any]],
        evidence_lookup: dict[str, list[dict[str, Any]]],
        config: ProjectConfig,
        citations: CitationRegistry,
        progress: Callable[[int, int, str], None] | None = None,
    ) -> list[dict[str, Any]]:
        """
        Generate per-Q narrative blocks for every standard.

        LLM calls are fan-out across `_MAX_PARALLEL` worker threads so the
        per-standard generations run concurrently against Ollama. The original
        per-standard ordering is preserved in the output sections list.

        If `progress` is provided, it is called as each standard finishes
        with (done, total, current_standard_label) for UI updates.
        """
        lang = normalise(config.language)
        rows_by_code = {r["indicator"]: r for r in rows}

        # ----- 1. Fan out the LLM calls in parallel -----
        if llm.is_enabled() and len(scored_standards) > 1:
            llm_results: dict[str, dict[str, str]] = {}
            total = len(scored_standards)
            done = 0
            with ThreadPoolExecutor(max_workers=_MAX_PARALLEL) as pool:
                futures = {
                    pool.submit(
                        self._llm_narratives_for_standard,
                        std, evidence_lookup.get(std["standard"], []),
                        rows_by_code, config,
                        [c["id"] for c in citations.by_standard.get(std["standard"], [])],
                        lang,
                    ): std["standard"]
                    for std in scored_standards
                }
                for fut in as_completed(futures):
                    std_num = futures[fut]
                    try:
                        llm_results[std_num] = fut.result() or {}
                    except Exception as exc:
                        print(f"[narrative] standard {std_num} LLM failed: {exc}")
                        llm_results[std_num] = {}
                    done += 1
                    if progress:
                        try:
                            progress(done, total, f"Standard {std_num}")
                        except Exception:
                            pass
        else:
            llm_results = {std["standard"]: {} for std in scored_standards}

        # ----- 2. Assemble sections in the original (deterministic) order -----
        sections: list[dict[str, Any]] = []
        for std in scored_standards:
            std_num = std["standard"]
            std_evidence = evidence_lookup.get(std_num, [])
            available_citation_ids = [c["id"] for c in citations.by_standard.get(std_num, [])]
            llm_q_texts = llm_results.get(std_num, {})

            criteria_out: list[dict[str, Any]] = []
            full_narrative_chunks: list[str] = []
            for crit in std["criteria"]:
                q_blocks: list[dict[str, Any]] = []
                for q in crit["q_indicators"]:
                    indicator_summary = self._indicator_summary(
                        crit.get("n_indicator_codes", []), rows_by_code
                    )
                    q_desc_localised = desc_q(q, lang)
                    narrative_text = llm_q_texts.get(q["code"]) or self._template_q_narrative(
                        q, std_num, indicator_summary, available_citation_ids, lang
                    )
                    narrative_text = citations.autoinject(std_num, narrative_text)
                    band_label, _ = _compliance_band(q["score"], lang)
                    justification = q.get(f"justification_{lang}") or q.get("justification") or ""
                    q_blocks.append({
                        "q_code": q["code"],
                        "q_description": q_desc_localised,
                        "q_score": q["score"],
                        "weight": q.get("weight"),
                        "norm_weight": q.get("norm_weight"),
                        "compliance_band": band_label,
                        "justification": justification,
                        "narrative": narrative_text,
                        "indicator_codes": list(crit.get("n_indicator_codes", [])),
                        "cited_ids": citations.extract_markers(narrative_text),
                        "llm_generated": q["code"] in llm_q_texts,
                    })
                    full_narrative_chunks.append(narrative_text)
                criteria_out.append({
                    "criterion": crit["criterion"],
                    "description": desc_criterion(crit, lang),
                    "coefficient": crit.get("coefficient"),
                    "criterion_score": crit.get("criterion_score"),
                    "q_blocks": q_blocks,
                    "n_indicator_codes": list(crit.get("n_indicator_codes", [])),
                })

            title_localised = std.get(f"title_{lang}") or std.get("title") or std.get("title_en") or ""
            sections.append({
                "standard": std_num,
                "title": title_localised,
                "title_bg": std.get("title_bg"),
                "title_en": std.get("title_en"),
                # Legacy scalar score retained for back-compat
                "q_score": std["standard_score"],
                "standard_score": std["standard_score"],
                "coefficient_sum": std["coefficient_sum"],
                "n_indicators": std["n_indicators"],
                "q_indicators": std["q_indicators"],
                "criteria": criteria_out,
                "evidence": std_evidence,
                "narrative": " ".join(full_narrative_chunks),
                "llm_generated": any(b["llm_generated"] for c in criteria_out for b in c["q_blocks"]),
            })
        return sections

    # ------------------------------------------------------------------
    # Per-standard LLM batch call → {Q-code: narrative}
    # ------------------------------------------------------------------
    def _llm_narratives_for_standard(
        self,
        std: dict[str, Any],
        evidence: list[dict[str, Any]],
        rows_by_code: dict[str, dict[str, Any]],
        config: ProjectConfig,
        available_citation_ids: list[str],
        lang: str,
    ) -> dict[str, str]:
        if not llm.is_enabled():
            return {}

        std_num = std["standard"]
        evidence_summary = "; ".join(e["text"] for e in evidence[:5]) or "—"
        cite_hint = ", ".join(available_citation_ids[:8]) or "—"

        # Build a compact prompt that lists every Q with its bound N-indicators
        q_block_lines: list[str] = []
        for crit in std["criteria"]:
            for q in crit["q_indicators"]:
                indicator_summary = self._indicator_summary(
                    crit.get("n_indicator_codes", []), rows_by_code
                ) or "no N-indicators bound"
                q_text = desc_q(q, lang)[:200]
                q_block_lines.append(
                    f"  - {q['code']} (score {q['score']:.0f}/10, criterion {crit['criterion']}): "
                    f"{q_text}"
                    f"\n    Bound indicators: {indicator_summary}"
                )
        q_blob = "\n".join(q_block_lines)

        if lang == "bg":
            prompt = (
                f"Вие сте академичен анализатор по акредитация, който пише раздел от "
                f"Доклад за самооценка (НАОА Образец 1).\n\n"
                f"Програма: {config.programme_name}\n"
                f"Институция: {config.institution}\n"
                f"Направление: {config.field_code}\n"
                f"Период: {config.period}\n"
                f"Стандарт {std_num}: {std.get('title_bg') or std.get('title')}\n\n"
                f"Q-показатели за анализ:\n{q_blob}\n\n"
                f"Подкрепящи доказателства: {evidence_summary}\n"
                f"Маркери за цитиране (използвайте поне 1-2): {cite_hint}\n\n"
                f"За ВСЕКИ Q-показател напишете 3-4 изречения аналитичен наратив НА БЪЛГАРСКИ.\n"
                f"Всеки наратив ТРЯБВА да:\n"
                f"- започва направо с оценка на съответствието, чиято формулировка "
                f"СЪОТВЕТСТВА на оценката на показателя: оценка 9 → 'пълно съответствие', "
                f"7 → 'съществено съответствие', 4 → 'частично съответствие', "
                f"0 → 'липса на съответствие'. БЕЗ да преповтаря описанието на показателя;\n"
                f"- посочва конкретните стойности на свързаните N-показатели и вмъква цитат "
                f"в квадратни скоби;\n"
                f"- назовава една конкретна силна страна И една конкретна слабост или риск.\n\n"
                f"ПРИМЕР за изисквания стил (за друг показател, оценен 7/10):\n"
                f"\"Съответствието е съществено. Стратегическият план поставя ясни цели, а "
                f"двата вътрешни одита за периода (N1.1.1=2) потвърждават последователното "
                f"им прилагане [E1.1]. Основната слабост е липсата на специализиран "
                f"софтуер срещу плагиатство, който следва да се осигури преди следващия цикъл.\"\n\n"
                f"Обърнете внимание: примерът започва с присъдата, а не с преповтаряне на показателя.\n\n"
                f"Върнете JSON с точно тази структура (ключът е Q-кодът):\n"
                f'{{"Q1.1.1": "наратив...", "Q1.1.2": "наратив...", ...}}'
            )
        else:
            prompt = (
                f"You are an academic accreditation analyst writing a section of a "
                f"Self-Assessment Report submitted to NEAA (form Образец 1).\n\n"
                f"Programme: {config.programme_name}\n"
                f"Institution: {config.institution}\n"
                f"Field: {config.field_code}\n"
                f"Period: {config.period}\n"
                f"Standard {std_num}: {std.get('title_en') or std.get('title')}\n\n"
                f"Q-indicators to analyse:\n{q_blob}\n\n"
                f"Supporting evidence: {evidence_summary}\n"
                f"Citation markers to use (insert at least 1-2): {cite_hint}\n\n"
                f"For EACH Q-indicator write a 3-4 sentence analytical narrative IN ENGLISH.\n"
                f"Every narrative MUST:\n"
                f"- begin directly with a compliance verdict whose wording MATCHES that "
                f"indicator's score: score 9 → 'full compliance', 7 → 'substantial "
                f"compliance', 4 → 'partial compliance', 0 → 'no compliance'. Do NOT open "
                f"by restating the indicator's description;\n"
                f"- reference the bound N-indicator values by their actual numbers and "
                f"insert a bracketed citation;\n"
                f"- name one concrete strength AND one concrete weakness or risk.\n\n"
                f"EXAMPLE of the required style (for a different indicator, scored 7/10):\n"
                f"\"Compliance is substantial. The strategic plan sets explicit objectives, "
                f"and the two internal audits in the period (N1.1.1=2) confirm they are "
                f"applied consistently [E1.1]. The main weakness is the absence of a "
                f"dedicated plagiarism-detection tool, which should be procured before "
                f"the next monitoring cycle.\"\n\n"
                f"Note how the example opens with the verdict, not with a restatement of "
                f"the indicator.\n\n"
                f"Return JSON keyed by Q-code:\n"
                f'{{"Q1.1.1": "narrative...", "Q1.1.2": "narrative...", ...}}'
            )

        # Higher temperature than the default (0.3): the narrative is prose and
        # benefits from varied phrasing between indicators, while the JSON
        # structure is still reliably produced under format="json".
        data = llm.call_json(prompt, timeout=180.0, temperature=0.6)
        if not isinstance(data, dict):
            return {}
        cleaned: dict[str, str] = {}
        for code, text in data.items():
            if isinstance(text, str) and text.strip():
                cleaned[str(code)] = text.strip()
        return cleaned

    # ------------------------------------------------------------------
    # Template fallback (deterministic) when LLM is unavailable
    # ------------------------------------------------------------------
    def _template_q_narrative(
        self,
        q: dict[str, Any],
        std_num: str,
        indicator_summary: str,
        available_citation_ids: list[str],
        lang: str,
    ) -> str:
        band_title, band_lower = _compliance_band(q["score"], lang)
        cite1 = f" [{available_citation_ids[0]}]" if len(available_citation_ids) > 0 else ""
        cite2 = f" [{available_citation_ids[1]}]" if len(available_citation_ids) > 1 else ""

        indicator_clause = (
            t("q_indicator_clause", lang, indicator_summary=indicator_summary)
            if indicator_summary
            else t("q_indicator_clause_empty", lang)
        )

        return t(
            "q_narrative_template", lang,
            q_code=q["code"],
            description=desc_q(q, lang),
            compliance_band=band_title,
            compliance_band_lower=band_lower,
            score=q["score"],
            standard=std_num,
            indicator_clause=indicator_clause,
            cite1=cite1, cite2=cite2,
        )

    def _indicator_summary(
        self,
        codes: list[str],
        rows_by_code: dict[str, dict[str, Any]],
    ) -> str:
        parts: list[str] = []
        for code in codes:
            row = rows_by_code.get(code)
            if not row:
                continue
            disp = row.get("display_value")
            if disp in (None, "—"):
                disp = row.get("value")
            if disp is None:
                continue
            parts.append(f"{code}={disp}")
        return ", ".join(parts)

    # ------------------------------------------------------------------
    # SWOT (operates on the per-standard rollups inside sections)
    # ------------------------------------------------------------------
    def build_swot(
        self,
        sections: list[dict[str, Any]],
        metrics: dict[str, Any],
        language: str = "en",
        employment: dict[str, Any] | None = None,
        validation_summary: dict[str, int] | None = None,
    ) -> dict[str, list[str]]:
        lang = normalise(language)
        llm_swot = self._llm_swot(sections, metrics, employment or {}, validation_summary or {}, lang)
        if llm_swot:
            return llm_swot
        return self._template_swot(sections, metrics, lang)

    def _llm_swot(
        self,
        sections: list[dict[str, Any]],
        metrics: dict[str, Any],
        employment: dict[str, Any],
        validation_summary: dict[str, int],
        lang: str,
    ) -> dict[str, list[str]] | None:
        if not llm.is_enabled():
            return None

        section_summary = "\n".join(
            f"- Standard {s['standard']} ({s['title']}): score={s['standard_score']:.1f}/10, "
            f"N-indicators={s['n_indicators']}, Q-indicators={s['q_indicators']}"
            for s in sections
        )
        emp_overall = employment.get("overall", {}) if employment else {}
        emp_line = ""
        if emp_overall:
            emp_line = (
                f"Employment outcomes — academic: {emp_overall.get('academic_career_pct', 0)}%, "
                f"research: {emp_overall.get('research_position_pct', 0)}%, "
                f"unemployed: {emp_overall.get('unemployed_pct', 0)}%, "
                f"field-matched: {emp_overall.get('field_match_pct', 0)}%.\n"
            )

        if lang == "bg":
            prompt = (
                f"Вие сте академичен анализатор. Напишете SWOT анализ за следната програма НА БЪЛГАРСКИ.\n\n"
                f"Програмна оценка: {metrics['programme_score']}/10\n"
                f"Хабилитирани преподаватели: {metrics['habilitated_staff']}\n"
                f"Активни докторанти: {metrics['active_doctoral_students']}\n"
                f"Публикации годишно (WoS/Scopus): {metrics['avg_publications']}\n"
                f"Грешки във валидацията: {validation_summary.get('errors', 0)}\n"
                f"Предупреждения: {validation_summary.get('warnings', 0)}\n"
                f"{emp_line}\n"
                f"Оценки по стандартите:\n{section_summary}\n\n"
                f"Върнете ТОЧНО следната JSON структура. Всеки елемент в списъците ТРЯБВА да "
                f"бъде обикновен низ. БЕЗ префикси. Точно три елемента във всеки списък:\n"
                f'{{"strengths":["изр.1","изр.2","изр.3"],'
                f'"weaknesses":["изр.1","изр.2","изр.3"],'
                f'"opportunities":["изр.1","изр.2","изр.3"],'
                f'"threats":["изр.1","изр.2","изр.3"]}}'
            )
        else:
            prompt = (
                f"You are an academic accreditation analyst. Write a SWOT analysis for the "
                f"following programme IN ENGLISH.\n\n"
                f"Programme score: {metrics['programme_score']}/10\n"
                f"Habilitated staff: {metrics['habilitated_staff']}\n"
                f"Active doctoral students: {metrics['active_doctoral_students']}\n"
                f"Annual WoS/Scopus publications: {metrics['avg_publications']}\n"
                f"Validation errors: {validation_summary.get('errors', 0)}\n"
                f"Validation warnings: {validation_summary.get('warnings', 0)}\n"
                f"{emp_line}\n"
                f"Per-standard scores:\n{section_summary}\n\n"
                f"Return EXACTLY this JSON structure. Each list item MUST be a plain string, "
                f"NOT an object. NO prefixes. Exactly three items per list:\n"
                f'{{"strengths":["s1","s2","s3"],"weaknesses":["s1","s2","s3"],'
                f'"opportunities":["s1","s2","s3"],"threats":["s1","s2","s3"]}}'
            )

        data = llm.call_json(prompt)
        if not isinstance(data, dict):
            return None
        required = ("strengths", "weaknesses", "opportunities", "threats")
        if not all(k in data and isinstance(data[k], list) and data[k] for k in required):
            return None

        def _flat(item: Any) -> str | None:
            if isinstance(item, str):
                return item.strip() or None
            if isinstance(item, dict) and item:
                values = list(item.values())
                if values and isinstance(values[0], str):
                    return values[0].strip() or None
            return None

        cleaned: dict[str, list[str]] = {}
        for key in required:
            items = [_flat(raw) for raw in data[key]]
            items = [i for i in items if i]
            if not items:
                return None
            cleaned[key] = items[:5]
        return cleaned

    def _template_swot(self, sections: list[dict[str, Any]], metrics: dict[str, Any], lang: str) -> dict[str, list[str]]:
        strongest = max(sections, key=lambda s: s["standard_score"])
        weakest = min(sections, key=lambda s: s["standard_score"])
        return {
            "strengths": [
                t("swot_strength_top", lang, standard=strongest["standard"], title=strongest["title"]),
                t("swot_strength_pubs", lang, value=metrics["avg_publications"]),
                t("swot_strength_staff", lang, value=metrics["habilitated_staff"]),
            ],
            "weaknesses": [
                t("swot_weakness_low", lang, standard=weakest["standard"], title=weakest["title"]),
                t("swot_weakness_evidence", lang),
            ],
            "opportunities": [t("swot_opportunity_mcp", lang), t("swot_opportunity_llm", lang)],
            "threats": [t("swot_threat_neaa", lang), t("swot_threat_data", lang)],
        }

    # ------------------------------------------------------------------
    # Executive summary
    # ------------------------------------------------------------------
    def build_executive_summary(
        self,
        config: ProjectConfig,
        metrics: dict[str, Any],
        employment: dict[str, Any],
        action_plan: list[dict[str, Any]],
        validation_summary: dict[str, int],
    ) -> str:
        lang = normalise(config.language)
        llm_summary = self._llm_executive_summary(config, metrics, employment, action_plan, validation_summary, lang)
        if llm_summary:
            return llm_summary
        return self._template_executive_summary(config, metrics, employment, action_plan, validation_summary, lang)

    def _llm_executive_summary(
        self, config, metrics, employment, action_plan, validation_summary, lang,
    ) -> str | None:
        if not llm.is_enabled():
            return None
        emp = employment.get("overall", {}) if employment else {}
        high_count = sum(1 for a in action_plan if a.get("priority") == "high")
        emp_block = ""
        if emp:
            emp_block = (
                f"Employment: {emp.get('total_respondents', 0)}/{emp.get('total_graduates', 0)} responded "
                f"({emp.get('response_rate_pct', 0)}%); academic={emp.get('academic_career_pct', 0)}%, "
                f"research={emp.get('research_position_pct', 0)}%, industry={emp.get('industry_pct', 0)}%, "
                f"field-matched={emp.get('field_match_pct', 0)}%.\n"
            )
        if lang == "bg":
            prompt = (
                f"Напишете официално резюме (5-7 изречения) за Доклад за самооценка пред НАОА НА БЪЛГАРСКИ.\n\n"
                f"Програма: {config.programme_name}\nИнституция: {config.institution}\n"
                f"Направление: {config.field_code}\nПериод: {config.period}\n"
                f"N-показатели: {metrics['n_indicator_count']}, Q-показатели: {metrics['q_indicator_count']}\n"
                f"Програмна оценка: {metrics['programme_score']}/10\n"
                f"Хабилитирани: {metrics['habilitated_staff']}, докторанти: {metrics['active_doctoral_students']}, "
                f"публикации/год: {metrics['avg_publications']}\n"
                f"{emp_block}"
                f"Грешки: {validation_summary.get('errors', 0)}, предупреждения: {validation_summary.get('warnings', 0)}\n"
                f"План: {len(action_plan)} действия ({high_count} с висок приоритет).\n\n"
                f"Само проза — без заглавия."
            )
        else:
            prompt = (
                f"Write a formal executive summary (5-7 sentences) for a NEAA Self-Assessment Report IN ENGLISH.\n\n"
                f"Programme: {config.programme_name}\nInstitution: {config.institution}\n"
                f"Field: {config.field_code}\nPeriod: {config.period}\n"
                f"N-indicators: {metrics['n_indicator_count']}, Q-indicators: {metrics['q_indicator_count']}\n"
                f"Programme score: {metrics['programme_score']}/10\n"
                f"Habilitated: {metrics['habilitated_staff']}, doctoral students: {metrics['active_doctoral_students']}, "
                f"publications/yr: {metrics['avg_publications']}\n"
                f"{emp_block}"
                f"Errors: {validation_summary.get('errors', 0)}, warnings: {validation_summary.get('warnings', 0)}\n"
                f"Plan: {len(action_plan)} action items ({high_count} high-priority).\n\n"
                f"Prose only — no headers."
            )
        return llm.call_text(prompt)

    def _template_executive_summary(
        self, config, metrics, employment, action_plan, validation_summary, lang,
    ) -> str:
        emp = employment.get("overall", {}) if employment else {}
        emp_text = ""
        if emp:
            emp_text = t(
                "exec_emp_clause", lang,
                respondents=emp.get("total_respondents", 0),
                graduates=emp.get("total_graduates", 0),
                response_rate=emp.get("response_rate_pct", 0),
                academic_pct=emp.get("academic_career_pct", 0),
                field_match_pct=emp.get("field_match_pct", 0),
            )
        high_count = sum(1 for a in action_plan if a.get("priority") == "high")
        return t(
            "exec_summary", lang,
            programme=config.programme_name, institution=config.institution,
            field=config.field_code, period=config.period,
            n_count=metrics["n_indicator_count"], q_count=metrics["q_indicator_count"],
            q_score=metrics["programme_score"],
            hab_staff=metrics["habilitated_staff"],
            doc_students=metrics["active_doctoral_students"],
            publications=metrics["avg_publications"],
            emp_text=emp_text,
            errors=validation_summary.get("errors", 0),
            warnings=validation_summary.get("warnings", 0),
            plan_count=len(action_plan), high_count=high_count,
        )
