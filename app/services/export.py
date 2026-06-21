"""
DOCX exporter — produces a Self-Assessment Report matching NEAA Образец 1
structure: standards → criteria → Q-blocks → indicator analysis boxes.
"""
from __future__ import annotations
import re
from datetime import datetime, timezone
from pathlib import Path
import uuid
from docx import Document
from ..config import GENERATED_DIR, DOCX_TEMPLATE_PATH
from ..schemas import ProjectConfig
from .i18n import t, normalise, WORKFLOW_STATE_KEY


_MARKER_PATTERN = re.compile(r"\[(E\d+\.\d+)\]")


class ExportService:
    def generate_docx(
        self,
        config: ProjectConfig,
        metrics: dict,
        rows: list[dict],
        sections: list[dict],
        swot: dict[str, list[str]],
        time_series_table: dict | None = None,
        employment_summary: dict | None = None,
        action_plan: list[dict] | None = None,
        citations: list[dict] | None = None,
        validation_issues: list[dict] | None = None,
        executive_summary: str | None = None,
        workflow_state: str = "draft",
        template_path: str | None = None,
    ) -> Path:
        lang = normalise(config.language)
        GENERATED_DIR.mkdir(parents=True, exist_ok=True)
        path = GENERATED_DIR / f"sar_report_{uuid.uuid4().hex[:8]}.docx"

        resolved_template = template_path or DOCX_TEMPLATE_PATH
        if resolved_template and Path(resolved_template).exists():
            doc = Document(resolved_template)
        else:
            doc = Document()

        time_series_table = time_series_table or {"years": [], "rows": []}
        employment_summary = employment_summary or {"cohorts": [], "overall": {}}
        action_plan = action_plan or []
        citations = citations or []
        validation_issues = validation_issues or []
        citation_index = {c["id"]: c for c in citations}

        # ---- Title page ----
        doc.add_heading(t("report_title", lang), 0)
        ws_label = t(WORKFLOW_STATE_KEY.get(workflow_state, "ws_draft"), lang)
        for line in [
            f"{t('programme', lang)}: {config.programme_name}",
            f"{t('institution', lang)}: {config.institution}",
            f"{t('field', lang)}: {config.field_code}",
            f"{t('period', lang)}: {config.period}",
            f"{t('generated', lang)}: {datetime.now(timezone.utc).astimezone().isoformat(timespec='seconds')}",
            f"{t('workflow_state', lang)}: {ws_label}",
            f"{t('language', lang)}: {lang.upper()}",
            f"{t('programme_score', lang)}: {metrics.get('programme_score', 0)}/10",
        ]:
            doc.add_paragraph(line)

        # ---- Executive summary ----
        doc.add_heading(t("executive_summary", lang), level=1)
        doc.add_paragraph(executive_summary or self._fallback_executive_summary(metrics, lang))

        # ---- Validation ----
        if validation_issues:
            doc.add_heading(t("data_validation", lang), level=1)
            errors = [i for i in validation_issues if i["severity"] == "error"]
            warnings = [i for i in validation_issues if i["severity"] == "warning"]
            doc.add_paragraph(t("validation_summary_template", lang, errors=len(errors), warnings=len(warnings)))
            for label_key, items in (("errors", errors), ("warnings", warnings)):
                if items:
                    doc.add_heading(t(label_key, lang), level=2)
                    for issue in items:
                        doc.add_paragraph(
                            f"[{issue.get('indicator') or 'n/a'}] {issue['message']}",
                            style="List Bullet",
                        )

        # ---- Primary data table ----
        doc.add_heading(t("primary_data_table", lang), level=1)
        table = doc.add_table(rows=1, cols=5)
        try:
            table.style = "Light Grid Accent 1"
        except KeyError:
            pass
        hdr = table.rows[0].cells
        for cell, key in zip(hdr, ["col_ref", "col_description", "col_value", "col_indicator", "col_source"]):
            cell.text = t(key, lang)
        for row in rows:
            cells = table.add_row().cells
            cells[0].text = str(row.get("ref", ""))
            cells[1].text = row.get("description", "")
            cells[2].text = row.get("display_value", "")
            cells[3].text = row.get("indicator", "")
            cells[4].text = row.get("source", "")

        # ---- Multi-year trends ----
        if time_series_table.get("years") and time_series_table.get("rows"):
            doc.add_heading(t("multi_year_trends", lang), level=1)
            years = time_series_table["years"]
            ts_table = doc.add_table(rows=1, cols=3 + len(years) + 2)
            try:
                ts_table.style = "Light Grid Accent 1"
            except KeyError:
                pass
            hdr = ts_table.rows[0].cells
            base_headers = [t("col_indicator", lang), t("col_description", lang), t("col_unit", lang)]
            tail_headers = [t("col_mean", lang), t("col_trend", lang)]
            for cell, label in zip(hdr, base_headers + [str(y) for y in years] + tail_headers):
                cell.text = label
            trend_keys = {"rising": "trend_rising", "falling": "trend_falling", "flat": "trend_flat"}
            for row in time_series_table["rows"]:
                cells = ts_table.add_row().cells
                cells[0].text = row["indicator"]
                cells[1].text = row["description"]
                cells[2].text = row["unit"]
                for i, val in enumerate(row["values"]):
                    cells[3 + i].text = "" if val is None else str(val)
                cells[3 + len(years)].text = "" if row["mean"] is None else str(row["mean"])
                cells[4 + len(years)].text = t(trend_keys.get(row["trend"], "trend_flat"), lang)

        # ---- Employment outcomes ----
        if employment_summary.get("cohorts"):
            doc.add_heading(t("employment_outcomes", lang), level=1)
            overall = employment_summary.get("overall", {})
            doc.add_paragraph(t(
                "employment_overview",
                lang,
                graduates=overall.get("total_graduates", 0),
                respondents=overall.get("total_respondents", 0),
                response_rate=overall.get("response_rate_pct", 0),
                academic=overall.get("academic_career_pct", 0),
                research=overall.get("research_position_pct", 0),
                industry=overall.get("industry_pct", 0),
                public=overall.get("public_sector_pct", 0),
                unemployed=overall.get("unemployed_pct", 0),
                field_match=overall.get("field_match_pct", 0),
            ))
            cohorts = employment_summary["cohorts"]
            emp_keys = ["col_cohort", "col_graduates", "col_respondents", "col_academic_pct", "col_research_pct", "col_industry_pct", "col_public_pct", "col_unempl_pct", "col_field_match_pct"]
            emp_table = doc.add_table(rows=1, cols=len(emp_keys))
            try:
                emp_table.style = "Light Grid Accent 1"
            except KeyError:
                pass
            for cell, key in zip(emp_table.rows[0].cells, emp_keys):
                cell.text = t(key, lang)
            for cohort in cohorts:
                cells = emp_table.add_row().cells
                cells[0].text = str(cohort.get("cohort_year", ""))
                cells[1].text = str(cohort.get("graduates", ""))
                cells[2].text = str(cohort.get("respondents", ""))
                cells[3].text = str(cohort.get("academic_career_pct", ""))
                cells[4].text = str(cohort.get("research_position_pct", ""))
                cells[5].text = str(cohort.get("industry_pct", ""))
                cells[6].text = str(cohort.get("public_sector_pct", ""))
                cells[7].text = str(cohort.get("unemployed_pct", ""))
                cells[8].text = str(cohort.get("field_match_pct", ""))

        # ---- Per-standard, per-Q-criterion narrative (NEAA Образец 1 shape) ----
        rows_by_code = {r.get("indicator"): r for r in rows}
        for section in sections:
            std_num = section["standard"]
            std_title = section.get("title", "")
            doc.add_heading(f"{t('standard', lang)} {std_num}. {std_title}", level=1)
            doc.add_paragraph(
                f"{t('standard_score', lang)}: {section.get('standard_score', 0):.2f}/10 "
                f"({t('coefficient', lang)}: {section.get('coefficient_sum', 0):.2f})"
            )

            for crit in section.get("criteria", []):
                doc.add_heading(f"{t('criterion', lang)} {crit['criterion']}", level=2)
                if crit.get("description"):
                    doc.add_paragraph(crit["description"])
                doc.add_paragraph(
                    f"{t('criterion_score', lang)}: {crit.get('criterion_score', 0):.2f}/10 "
                    f"({t('coefficient', lang)}: {crit.get('coefficient', 0):.2f})"
                )

                # Per-Q block
                section_citations: list[str] = []
                def _replace(match: re.Match) -> str:
                    cid = match.group(1)
                    if cid not in section_citations and cid in citation_index:
                        section_citations.append(cid)
                    return f"[{cid}]"

                for q in crit.get("q_blocks", []):
                    doc.add_heading(f"{q['q_code']} — {q['q_description']}", level=3)
                    narrative = _MARKER_PATTERN.sub(_replace, q.get("narrative", ""))
                    doc.add_paragraph(narrative)
                    doc.add_paragraph(
                        f"{t('q_score_label', lang)}: {q['q_score']:.0f}/10 — {q.get('compliance_band', '')}"
                    )
                    if q.get("justification"):
                        doc.add_paragraph(f"{t('justification', lang)}: {q['justification']}")

                    # Indicator analysis box (the official template's "Анализ на стойностите...")
                    bound_codes = q.get("indicator_codes", [])
                    if bound_codes:
                        doc.add_paragraph(t("indicator_analysis", lang) + ":")
                        ind_table = doc.add_table(rows=1, cols=3)
                        try:
                            ind_table.style = "Light Grid Accent 1"
                        except KeyError:
                            pass
                        for cell, key in zip(ind_table.rows[0].cells, ["col_indicator", "col_description", "col_value"]):
                            cell.text = t(key, lang)
                        for code in bound_codes:
                            r = rows_by_code.get(code, {})
                            cells = ind_table.add_row().cells
                            cells[0].text = code
                            cells[1].text = r.get("description", "")
                            cells[2].text = r.get("display_value", "—")

                # Per-standard citation footnotes
                if section_citations:
                    doc.add_paragraph(t("citations", lang) + ":")
                    for cid in section_citations:
                        entry = citation_index[cid]
                        p = doc.add_paragraph(style="List Number")
                        p.add_run(f"[{cid}] ").bold = True
                        p.add_run(f"{entry['source_label']} — {entry['excerpt']}")
                        if entry.get("url"):
                            p.add_run(f" ({entry['url']})")

            # Supporting evidence appendix per standard
            if section.get("evidence"):
                doc.add_paragraph(t("supporting_evidence", lang) + ":")
                for item in section["evidence"]:
                    doc.add_paragraph(f"- {item['text']}")

        # ---- SWOT ----
        doc.add_heading(t("swot_analysis", lang), level=1)
        swot_keys = {"strengths": "strengths", "weaknesses": "weaknesses", "opportunities": "opportunities", "threats": "threats"}
        for key, values in swot.items():
            doc.add_heading(t(swot_keys.get(key, key), lang), level=2)
            for value in values:
                doc.add_paragraph(value, style="List Bullet")

        # ---- Improvement plan ----
        if action_plan:
            doc.add_heading(t("improvement_plan", lang), level=1)
            ap_keys = ["col_id", "col_std", "col_criterion", "col_q", "col_priority", "col_issue", "col_action", "col_owner", "col_deadline", "col_kpi"]
            ap_table = doc.add_table(rows=1, cols=len(ap_keys))
            try:
                ap_table.style = "Light Grid Accent 1"
            except KeyError:
                pass
            for cell, key in zip(ap_table.rows[0].cells, ap_keys):
                cell.text = t(key, lang)
            priority_keys = {"high": "priority_high", "medium": "priority_medium", "low": "priority_low"}
            for item in action_plan:
                cells = ap_table.add_row().cells
                cells[0].text = item.get("id", "")
                cells[1].text = item.get("standard", "")
                cells[2].text = item.get("criterion", "") or ""
                cells[3].text = item.get("q_code", "") or ""
                cells[4].text = t(priority_keys.get(item.get("priority", ""), "priority_medium"), lang)
                cells[5].text = item.get("issue", "")
                cells[6].text = item.get("action", "")
                cells[7].text = item.get("owner", "")
                cells[8].text = item.get("deadline", "")
                cells[9].text = item.get("kpi", "")

        # ---- Master citation index ----
        if citations:
            doc.add_heading(t("master_citation_index", lang), level=1)
            doc.add_paragraph(t("citation_index_intro", lang))
            for entry in citations:
                p = doc.add_paragraph(style="List Bullet")
                p.add_run(f"[{entry['id']}] ").bold = True
                p.add_run(f"({entry['source_type']}) {entry['source_label']}: ")
                p.add_run(entry["excerpt"])
                if entry.get("url"):
                    p.add_run(f" — {entry['url']}")

        doc.save(path)
        return path

    def _fallback_executive_summary(self, metrics: dict, lang: str) -> str:
        if lang == "bg":
            return (
                f"Системата изчисли {metrics['n_indicator_count']} N-показателя и "
                f"{metrics['q_indicator_count']} Q-показателя. Програмната оценка е "
                f"{metrics['programme_score']}/10. Ключови показатели: "
                f"{metrics['habilitated_staff']} хабилитирани преподаватели, "
                f"{metrics['active_doctoral_students']} активни докторанти, "
                f"{metrics['avg_publications']} публикации годишно в WoS/Scopus и "
                f"{metrics['employability_outcomes']}% продължаващи академична кариера."
            )
        return (
            f"This system computed {metrics['n_indicator_count']} N-indicators and "
            f"{metrics['q_indicator_count']} Q-indicators. The programme score is "
            f"{metrics['programme_score']}/10. Key operational metrics include "
            f"{metrics['habilitated_staff']} habilitated staff, "
            f"{metrics['active_doctoral_students']} active doctoral students, "
            f"{metrics['avg_publications']} annual WoS/Scopus publications, and "
            f"{metrics['employability_outcomes']}% academic career continuation."
        )
