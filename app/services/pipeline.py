from __future__ import annotations
from datetime import datetime, timezone
from pathlib import Path
import uuid
from typing import Any
from ..schemas import ProjectConfig
from ..config import USE_LLM, USE_MCP, DATA_DIR, XLSX_TEMPLATE_PATH, OLLAMA_MODEL
from . import llm
from .adapters import LocalDataHub, MCPDataHub
from .evidence import EvidenceRetriever
from .rules_engine import RulesEngine
from .narrative import NarrativeService
from .export import ExportService
from .xlsx_export import fill_form as fill_xlsx_form
from .validators import DataValidator
from .citations import CitationRegistry
from .action_plan import ActionPlanService
from .score_suggestion import ScoreSuggestionService
from .insights import InsightsService
from .descriptions import desc_n
from .i18n import t, normalise


class PipelineService:
    def __init__(self) -> None:
        self.rules = RulesEngine()
        self.narrative = NarrativeService()
        self.exporter = ExportService()
        self.validator = DataValidator()
        self.action_planner = ActionPlanService()
        self.score_suggestor = ScoreSuggestionService()
        self.insights = InsightsService()

    def run(self, config: ProjectConfig, progress: 'callable | None' = None) -> dict[str, Any]:
        """
        Execute the full pipeline.

        `progress`, if provided, is called with a single dict each time the
        pipeline reaches a milestone:

            {"step": "narrative", "step_index": 8, "total_steps": 14,
             "detail": "narrative 7/10 (Standard 7)"}

        The dict is opaque to the pipeline; consumers should JSON-encode and
        forward it to the UI for live feedback.
        """
        _emit = progress if callable(progress) else (lambda *_a, **_kw: None)
        lang = normalise(config.language)
        # Select the generation model for this run (None ⇒ server default).
        llm.set_active_model(getattr(config, "model", None))
        effective_model = (getattr(config, "model", None) or OLLAMA_MODEL) if USE_LLM else "templates (no AI)"
        TOTAL_STEPS = 14

        def _step(idx: int, name_key: str, detail: str) -> None:
            _emit({"step": name_key, "step_index": idx, "total_steps": TOTAL_STEPS, "detail": detail})

        _step(1, "step_init", "Loading configuration…")
        hub = MCPDataHub(config.dataset, language=lang) if USE_MCP else LocalDataHub(config.dataset)
        # When this run supplies its own evidence, drop the cached semantic index so
        # it re-embeds from the supplied text instead of reusing a previous run's
        # (or the bundled default's) vectors. Harmless in keyword mode.
        if config.dataset and config.dataset.evidence_text:
            EvidenceRetriever.reset_store()
        evidence = EvidenceRetriever(hub.evidence_text)
        citations = CitationRegistry()
        steps: list[dict[str, str]] = []

        if USE_MCP:
            data_source = getattr(hub, "data_source", "mcp")
            mode = f"MCP server ({data_source})"
        elif config.dataset and (config.dataset.primary_data or config.dataset.standards or config.dataset.evidence_text):
            mode = "custom uploaded dataset"
        else:
            mode = "default bundled dataset"

        adapter_sources = getattr(hub, "adapter_sources", {})
        remote_adapters = [name for name, src in adapter_sources.items() if src == "remote"]
        adapter_note = f' Live remote adapters: {", ".join(remote_adapters)}.' if remote_adapters else " All adapters using local fallback."
        narrative_mode = f'Ollama ({"enabled" if USE_LLM else "disabled, using templates"})'
        steps.append({
            "name_key": "step_init",
            "name": t("step_init", lang),
            "detail": f"Loaded configuration using {mode}.{adapter_note} Narrative: {narrative_mode}. Language: {lang}.",
        })

        # ---- Collect primary data ----
        _step(2, "step_collect", "Collecting primary data…")
        rows = self.rules.format_rows(hub.collect_all())
        # Localise N-indicator descriptions for the selected report language
        for row in rows:
            row["description"] = desc_n(row, lang)
        steps.append({
            "name_key": "step_collect",
            "name": t("step_collect", lang),
            "detail": f"Collected {len(rows)} primary indicator rows from NACID, ERP, research, and web adapters.",
        })

        # ---- Validate ----
        _step(3, "step_validate", "Validating data…")
        validation_issues = self.validator.validate(rows, hub.standards, hub.q_scores)
        validation_summary = self.validator.summary(validation_issues)
        steps.append({
            "name_key": "step_validate",
            "name": t("step_validate", lang),
            "detail": f"Validation: {validation_summary['errors']} error(s), {validation_summary['warnings']} warning(s), {validation_summary['info']} info.",
        })

        # ---- Score (per Q, per criterion, per standard, programme-wide) ----
        _step(4, "step_calculate", "Calculating weighted scores…")
        scored = self.rules.score(hub.standards, hub.q_scores)
        scored_standards = scored["standards"]
        programme_score = scored["programme_score"]
        metrics = self.rules.metrics(rows, scored_standards, programme_score)
        steps.append({
            "name_key": "step_calculate",
            "name": t("step_calculate", lang),
            "detail": f"Computed {metrics['n_indicator_count']} N-indicators and {metrics['q_indicator_count']} Q-indicators; programme score {programme_score}/10.",
        })

        # ---- Time series ----
        _step(5, "step_time_series", "Aggregating multi-year data…")
        time_series_table = self.rules.time_series_table(getattr(hub, "time_series", {}))

        # ---- Employment outcomes ----
        _step(6, "step_employment", "Summarising graduate-employment outcomes…")
        employment_summary = self.rules.employment_summary(getattr(hub, "employment_outcomes", {}))
        if time_series_table["rows"]:
            steps.append({
                "name_key": "step_time_series",
                "name": t("step_time_series", lang),
                "detail": f"Built time-series for {len(time_series_table['rows'])} indicators across {len(time_series_table['years'])} years.",
            })
        if employment_summary["cohorts"]:
            steps.append({
                "name_key": "step_employment",
                "name": t("step_employment", lang),
                "detail": f"Analysed {len(employment_summary['cohorts'])} graduate cohorts; average academic-career rate {employment_summary['overall'].get('academic_career_pct', 0)}%.",
            })

        # ---- Evidence + citations ----
        _step(7, "step_evidence", "Retrieving evidence (semantic + keyword)…")
        evidence_lookup = {std["standard"]: evidence.search(std["standard"]) for std in hub.standards}
        citations.register_evidence_items(evidence_lookup)
        reg_count = hub.evidence_text.count("TU-Sofia") + sum(1 for line in hub.evidence_text.splitlines() if line.startswith("- ["))
        reg_note = f" Includes TU-Sofia regulatory snippets ({reg_count} reference markers)." if reg_count else ""
        steps.append({
            "name_key": "step_evidence",
            "name": t("step_evidence", lang),
            "detail": f"Indexed and ranked evidence notes; registered {len(citations.all())} citations.{reg_note}",
        })

        # ---- Score suggestions (LLM-recommended Q-scores per indicator) ----
        _step(8, "step_score_suggest", "AI reviewer suggesting Q-scores…")
        def _sug_progress(done: int, total: int, label: str) -> None:
            _step(8, "step_score_suggest", f"AI score suggestions {done}/{total} ({label})…")
        score_suggestions = self.score_suggestor.suggest(scored_standards, rows, evidence_lookup, language=lang, progress=_sug_progress)
        disagreements = sum(1 for s in score_suggestions.values() if s["agreement"] in ("softer", "stricter"))
        steps.append({
            "name_key": "step_score_suggest",
            "name": t("step_score_suggest", lang),
            "detail": f"AI reviewer proposed scores for {len(score_suggestions)} Q-indicators; {disagreements} disagree with the institution's scores.",
        })

        # ---- Narrative (per Q) ----
        _step(9, "step_narrative", "Generating Q-indicator narratives…")
        def _nar_progress(done: int, total: int, label: str) -> None:
            _step(9, "step_narrative", f"Narrative {done}/{total} ({label})…")
        sections = self.narrative.build_sections(rows, scored_standards, evidence_lookup, config, citations, progress=_nar_progress)
        # Attach score suggestions to each q_block so the UI / DOCX can render them
        for sec in sections:
            for crit in sec.get("criteria", []):
                for b in crit.get("q_blocks", []):
                    b["score_suggestion"] = score_suggestions.get(b["q_code"], {})
        total_q_blocks = sum(len(c["q_blocks"]) for s in sections for c in s.get("criteria", []))
        llm_q_blocks = sum(1 for s in sections for c in s.get("criteria", []) for b in c["q_blocks"] if b.get("llm_generated"))
        steps.append({
            "name_key": "step_narrative",
            "name": t("step_narrative", lang),
            "detail": f"Generated {total_q_blocks} Q-indicator narrative blocks across {len(sections)} standards ({llm_q_blocks} via LLM, {total_q_blocks - llm_q_blocks} via templates).",
        })

        # ---- SWOT ----
        _step(10, "step_swot", "Synthesising SWOT…")
        swot = self.narrative.build_swot(
            sections, metrics, language=lang,
            employment=employment_summary, validation_summary=validation_summary,
        )
        steps.append({
            "name_key": "step_swot",
            "name": t("step_swot", lang),
            "detail": "Synthesised strengths, weaknesses, opportunities, and threats.",
        })

        # ---- Action plan ----
        _step(11, "step_action_plan", "Drafting improvement plan…")
        action_plan = self.action_planner.build(sections, swot, validation_issues, metrics, language=lang)
        initiatives = sum(1 for a in action_plan if a.get("type") == "initiative")
        steps.append({
            "name_key": "step_action_plan",
            "name": t("step_action_plan", lang),
            "detail": f"Drafted {len(action_plan)} action items ({sum(1 for a in action_plan if a['priority'] == 'high')} high-priority, {initiatives} cross-cutting initiatives).",
        })

        # ---- Insights (LLM scans the full dataset for issues) ----
        _step(12, "step_insights", "Cross-dataset insights scan…")
        insights_items = self.insights.analyse(scored_standards, rows, evidence_lookup, score_suggestions, language=lang)
        steps.append({
            "name_key": "step_insights",
            "name": t("step_insights", lang),
            "detail": f"Identified {len(insights_items)} reviewer insights ({sum(1 for i in insights_items if i['severity'] == 'critical')} critical, {sum(1 for i in insights_items if i['severity'] == 'warning')} warnings).",
        })

        # ---- Executive summary ----
        executive_summary = self.narrative.build_executive_summary(
            config, metrics, employment_summary, action_plan, validation_summary,
        )

        # ---- DOCX export ----
        _step(13, "step_assemble", "Assembling DOCX report…")
        report_path = self.exporter.generate_docx(
            config=config,
            metrics=metrics,
            rows=rows,
            sections=sections,
            swot=swot,
            time_series_table=time_series_table,
            employment_summary=employment_summary,
            action_plan=action_plan,
            citations=citations.all(),
            validation_issues=validation_issues,
            executive_summary=executive_summary,
            workflow_state="draft",
            template_path=config.template_path,
        )
        steps.append({
            "name_key": "step_assemble",
            "name": t("step_assemble", lang),
            "detail": f"Exported DOCX report to {report_path.name}.",
        })

        # ---- XLSX export (official NEAA Form-DP-10) ----
        _step(14, "step_xlsx", "Filling Form-DP-10 workbook…")
        xlsx_template = Path(config.xlsx_template_path) if config.xlsx_template_path else Path(XLSX_TEMPLATE_PATH or (DATA_DIR / "Form-DP-10-template.xlsx"))
        xlsx_path: Path | None = None
        if xlsx_template.exists():
            try:
                xlsx_path = fill_xlsx_form(
                    xlsx_template, rows, hub.q_scores,
                    header_fields={
                        "programme_name": config.programme_name,
                        "field_code": config.field_code,
                        "institution": config.institution,
                    },
                    report={
                        "config": {
                            "programme_name": config.programme_name,
                            "institution": config.institution,
                            "field_code": config.field_code,
                            "period": config.period,
                        },
                        "metrics": metrics,
                        "sections": sections,
                        "swot": swot,
                        "action_plan": action_plan,
                        "score_suggestions": score_suggestions,
                        "insights": insights_items,
                        "validation_issues": validation_issues,
                        "executive_summary": executive_summary,
                    },
                )
                steps.append({
                    "name_key": "step_xlsx",
                    "name": t("step_xlsx", lang),
                    "detail": f"Filled official NEAA workbook → {xlsx_path.name}.",
                })
            except Exception as exc:
                import traceback
                steps.append({
                    "name_key": "step_xlsx",
                    "name": t("step_xlsx", lang),
                    "detail": f"XLSX export FAILED: {type(exc).__name__}: {exc}",
                })
                print(f"[xlsx_export] FAILED: {type(exc).__name__}: {exc}")
                traceback.print_exc()
        else:
            steps.append({
                "name_key": "step_xlsx",
                "name": t("step_xlsx", lang),
                "detail": f"XLSX export skipped: template not found at {xlsx_template}",
            })

        return {
            "run_id": uuid.uuid4().hex[:12],
            "generated_at": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
            "steps": steps,
            "metrics": metrics,
            "rows": rows,
            "sections": sections,
            "swot": swot,
            "report_path": str(report_path),
            "xlsx_path": str(xlsx_path) if xlsx_path else None,
            "evidence_index": [{"standard": key, "items": value} for key, value in evidence_lookup.items()],
            "citations": citations.all(),
            "action_plan": action_plan,
            "validation_issues": validation_issues,
            "time_series": time_series_table,
            "employment_outcomes": employment_summary,
            "programme_score": programme_score,
            "score_suggestions": score_suggestions,
            "insights": insights_items,
            "model": effective_model,
        }
