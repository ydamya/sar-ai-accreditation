"""
Internationalisation for the SAR system.

Supports two languages: English (en) and Bulgarian (bg). The Bulgarian SAR
is the primary submission format for NEAA; English is provided for
international peer review.
"""
from __future__ import annotations
from typing import Any


SUPPORTED = ("en", "bg")
DEFAULT = "en"


def normalise(language: str | None) -> str:
    if not language:
        return DEFAULT
    lang = language.lower().strip()
    return lang if lang in SUPPORTED else DEFAULT


TRANSLATIONS: dict[str, dict[str, str]] = {
    # Document headings
    "report_title": {
        "en": "AI-Assisted Self-Assessment Report",
        "bg": "Доклад за самооценка, генериран с помощта на изкуствен интелект",
    },
    "programme": {"en": "Programme", "bg": "Програма"},
    "institution": {"en": "Institution", "bg": "Институция"},
    "field": {"en": "Field", "bg": "Професионално направление"},
    "period": {"en": "Period", "bg": "Период"},
    "generated": {"en": "Generated", "bg": "Генериран на"},
    "workflow_state": {"en": "Workflow state", "bg": "Статус на работния поток"},
    "language": {"en": "Language", "bg": "Език"},

    # Section headings
    "executive_summary": {"en": "Executive summary", "bg": "Резюме"},
    "data_validation": {"en": "Data validation", "bg": "Валидация на данните"},
    "primary_data_table": {"en": "Primary data table", "bg": "Таблица с първични данни"},
    "multi_year_trends": {"en": "Multi-year indicator trends", "bg": "Многогодишни тенденции на показателите"},
    "employment_outcomes": {"en": "Graduate employment outcomes", "bg": "Реализация на завършилите"},
    "standard": {"en": "Standard", "bg": "Критерий"},
    "qualitative_score": {"en": "Qualitative score", "bg": "Качествена оценка"},
    "citations": {"en": "Citations", "bg": "Източници"},
    "supporting_evidence": {"en": "Supporting evidence", "bg": "Подкрепящи доказателства"},
    "swot_analysis": {"en": "SWOT analysis", "bg": "SWOT анализ"},
    "improvement_plan": {"en": "Improvement action plan", "bg": "План за подобрение"},
    "master_citation_index": {"en": "Master citation index", "bg": "Общ списък на източниците"},

    # Validation
    "errors": {"en": "Errors", "bg": "Грешки"},
    "warnings": {"en": "Warnings", "bg": "Предупреждения"},
    "validation_summary_template": {
        "en": "Errors: {errors}; warnings: {warnings}.",
        "bg": "Грешки: {errors}; предупреждения: {warnings}.",
    },

    # Table columns - primary data
    "col_ref": {"en": "Ref", "bg": "№"},
    "col_description": {"en": "Description", "bg": "Описание"},
    "col_value": {"en": "Value", "bg": "Стойност"},
    "col_indicator": {"en": "Indicator", "bg": "Показател"},
    "col_source": {"en": "Source", "bg": "Източник"},
    "col_unit": {"en": "Unit", "bg": "Мерна единица"},
    "col_mean": {"en": "Mean", "bg": "Средно"},
    "col_trend": {"en": "Trend", "bg": "Тенденция"},

    # Trend values
    "trend_rising": {"en": "rising", "bg": "възходяща"},
    "trend_falling": {"en": "falling", "bg": "низходяща"},
    "trend_flat": {"en": "flat", "bg": "стабилна"},

    # Employment table
    "col_cohort": {"en": "Cohort", "bg": "Випуск"},
    "col_graduates": {"en": "Graduates", "bg": "Завършили"},
    "col_respondents": {"en": "Respondents", "bg": "Респонденти"},
    "col_academic_pct": {"en": "Academic %", "bg": "Академична кариера %"},
    "col_research_pct": {"en": "Research %", "bg": "Научна позиция %"},
    "col_industry_pct": {"en": "Industry %", "bg": "Индустрия %"},
    "col_public_pct": {"en": "Public %", "bg": "Публичен сектор %"},
    "col_unempl_pct": {"en": "Unempl %", "bg": "Безработни %"},
    "col_field_match_pct": {"en": "Field match %", "bg": "Съответствие %"},

    # Action plan table
    "col_id": {"en": "ID", "bg": "№"},
    "col_std": {"en": "Std", "bg": "Кр."},
    "col_priority": {"en": "Priority", "bg": "Приоритет"},
    "col_issue": {"en": "Issue", "bg": "Проблем"},
    "col_action": {"en": "Action", "bg": "Действие"},
    "col_owner": {"en": "Owner", "bg": "Отговорник"},
    "col_deadline": {"en": "Deadline", "bg": "Срок"},
    "col_kpi": {"en": "KPI", "bg": "Индикатор за изпълнение"},

    # Priority values
    "priority_high": {"en": "high", "bg": "висок"},
    "priority_medium": {"en": "medium", "bg": "среден"},
    "priority_low": {"en": "low", "bg": "нисък"},

    # Workflow states
    "ws_draft": {"en": "DRAFT", "bg": "ЧЕРНОВА"},
    "ws_under_review": {"en": "UNDER REVIEW", "bg": "В ПРЕГЛЕД"},
    "ws_approved": {"en": "APPROVED", "bg": "ОДОБРЕН"},
    "ws_rejected": {"en": "REJECTED", "bg": "ОТХВЪРЛЕН"},

    # SWOT categories
    "strengths": {"en": "Strengths", "bg": "Силни страни"},
    "weaknesses": {"en": "Weaknesses", "bg": "Слаби страни"},
    "opportunities": {"en": "Opportunities", "bg": "Възможности"},
    "threats": {"en": "Threats", "bg": "Заплахи"},

    # SWOT template items
    "swot_strength_top": {
        "en": "The strongest performance is in Standard {standard} ({title}).",
        "bg": "Най-добро представяне се наблюдава по Критерий {standard} ({title}).",
    },
    "swot_strength_pubs": {
        "en": "The programme sustains {value} WoS/Scopus-indexed publications per year.",
        "bg": "Програмата поддържа {value} индексирани в WoS/Scopus публикации годишно.",
    },
    "swot_strength_staff": {
        "en": "There are {value} habilitated staff members available for supervision.",
        "bg": "Налични са {value} хабилитирани преподаватели за научно ръководство.",
    },
    "swot_weakness_low": {
        "en": "Standard {standard} ({title}) remains the weakest rated area.",
        "bg": "Критерий {standard} ({title}) остава най-слабо оценената област.",
    },
    "swot_weakness_evidence": {
        "en": "Several indicators rely on internal records rather than independently verifiable registers.",
        "bg": "Редица показатели се основават на вътрешни записи, вместо на независимо проверими регистри.",
    },
    "swot_opportunity_mcp": {
        "en": "Connect NACID, ERP, and research registers via live MCP integrations to remove manual data entry.",
        "bg": "Свързване на НАЦИД, ERP и научните регистри чрез интеграции по MCP, за да отпадне ръчното въвеждане на данни.",
    },
    "swot_opportunity_llm": {
        "en": "Use the LLM narrative layer for richer benchmarking against peer programmes.",
        "bg": "Използване на езиков модел за по-задълбочен сравнителен анализ с други програми.",
    },
    "swot_threat_neaa": {
        "en": "Changes in NEAA criteria can invalidate formula assumptions unless the rules engine is maintained.",
        "bg": "Промени в критериите на НАОА могат да обезсилят формулите, ако правилникът не се поддържа.",
    },
    "swot_threat_data": {
        "en": "Missing or delayed upstream data can weaken evidence completeness for accreditation reviewers.",
        "bg": "Липсващи или забавени входни данни могат да намалят пълнотата на доказателствата за оценителите.",
    },

    # Narrative templates
    "narrative_template": {
        "en": (
            "Standard {standard} — {title} for {programme} at {institution} shows a {maturity} compliance "
            "profile{cite1}. The quantified evidence base contains {n_count} N-indicators, including "
            "{top_rows}. The current qualitative score is {q_score:.1f}/10, which suggests that the "
            "programme largely satisfies the NEAA expectations for this area. Supporting evidence "
            "highlights {evidence_text}{cite2}. The main improvement need is {risks}, which should "
            "be addressed in the follow-up action plan."
        ),
        "bg": (
            "Критерий {standard} — {title} за програмата „{programme}\" в {institution} показва "
            "{maturity} профил на съответствие{cite1}. Количествената база съдържа {n_count} "
            "N-показателя, включително {top_rows}. Текущата качествена оценка е {q_score:.1f}/10, "
            "което показва, че програмата като цяло удовлетворява изискванията на НАОА в тази "
            "област. Подкрепящите доказателства подчертават {evidence_text}{cite2}. Основната нужда "
            "от подобрение е {risks} — следва да бъде адресирана в плана за действие."
        ),
    },
    "maturity_strong": {"en": "strong", "bg": "силен"},
    "maturity_developing": {"en": "developing", "bg": "развиващ се"},
    "risk_limited": {"en": "limited benchmarking depth", "bg": "ограничена дълбочина на сравнителния анализ"},
    "risk_normal": {"en": "normal maintenance risk", "bg": "нормален оперативен риск"},

    # Executive summary template
    "exec_summary": {
        "en": (
            "This Self-Assessment Report covers {programme} at {institution} ({field}) for {period}. "
            "The system computed {n_count} N-indicators and {q_count} Q-indicators across the ten "
            "NEAA standards, yielding a weighted quality score of {q_score}/10. Operational highlights "
            "include {hab_staff} habilitated staff, {doc_students} active doctoral students, and "
            "{publications} annual WoS/Scopus publications.{emp_text} Data validation surfaced "
            "{errors} error(s) and {warnings} warning(s). The improvement plan contains {plan_count} "
            "action items ({high_count} high-priority)."
        ),
        "bg": (
            "Настоящият доклад за самооценка обхваща програмата „{programme}\" в {institution} "
            "({field}) за периода {period}. Системата изчисли {n_count} N-показателя и {q_count} "
            "Q-показателя по десетте критерия на НАОА, формирайки средно претеглена качествена "
            "оценка от {q_score}/10. Оперативните акценти включват {hab_staff} хабилитирани "
            "преподаватели, {doc_students} активни докторанти и {publications} индексирани в "
            "WoS/Scopus публикации годишно.{emp_text} Валидацията на данните установи {errors} "
            "грешка(и) и {warnings} предупреждение(я). Планът за подобрение съдържа {plan_count} "
            "действия ({high_count} с висок приоритет)."
        ),
    },
    "exec_emp_clause": {
        "en": (
            " Graduate employment surveys ({respondents} respondents from {graduates} graduates, "
            "{response_rate}% response rate) show {academic_pct}% in academic careers and "
            "{field_match_pct}% in field-matched roles."
        ),
        "bg": (
            " Проучванията за реализация на завършилите ({respondents} респонденти от "
            "{graduates} завършили, {response_rate}% степен на отговор) показват {academic_pct}% "
            "в академична кариера и {field_match_pct}% в позиции, съответстващи на направлението."
        ),
    },

    # Employment narrative
    "employment_overview": {
        "en": (
            "Total graduates surveyed: {graduates} ({respondents} respondents, {response_rate}% "
            "response rate). Average outcomes — academic: {academic}%, research: {research}%, "
            "industry: {industry}%, public sector: {public}%, unemployed: {unemployed}%, "
            "field-matched: {field_match}%."
        ),
        "bg": (
            "Общо проучени завършили: {graduates} ({respondents} респонденти, {response_rate}% "
            "степен на отговор). Средни резултати — академична кариера: {academic}%, научна "
            "позиция: {research}%, индустрия: {industry}%, публичен сектор: {public}%, "
            "безработни: {unemployed}%, съответстваща квалификация: {field_match}%."
        ),
    },

    # Action plan templates
    "ap_owner_quality": {"en": "Quality Assurance Office", "bg": "Отдел „Осигуряване на качеството\""},
    "ap_owner_director": {"en": "Programme Director", "bg": "Ръководител на програмата"},
    "ap_owner_doctoral": {"en": "Doctoral School Coordinator", "bg": "Координатор на докторантската програма"},
    "ap_owner_admissions": {"en": "Admissions & Student Affairs", "bg": "Отдел „Учебна дейност\""},
    "ap_owner_dean": {"en": "Faculty Dean / HR", "bg": "Декан на факултета / „Човешки ресурси\""},
    "ap_owner_library": {"en": "Library & IT Services", "bg": "Библиотека и ИТ услуги"},
    "ap_owner_vrector": {"en": "Vice-Rector for Information Systems", "bg": "Зам.-ректор по информационни системи"},
    "ap_owner_comms": {"en": "Communications Office", "bg": "Отдел „Комуникации\""},
    "ap_owner_audit": {"en": "Internal Audit Committee", "bg": "Комисия по вътрешен одит"},

    "ap_kpi_template": {
        "en": "Raise Standard {standard} q_score from {current:.1f} to ≥ {target} in next self-assessment cycle",
        "bg": "Повишаване на оценката по Критерий {standard} от {current:.1f} до ≥ {target} в следващия цикъл на самооценка",
    },
    "ap_issue_errors": {
        "en": "Standard {standard} ({title}) has {n_errors} data-quality error(s) and a q_score of {q_score:.1f}/10.",
        "bg": "Критерий {standard} ({title}) има {n_errors} грешка(и) в данните и оценка {q_score:.1f}/10.",
    },
    "ap_action_errors": {
        "en": "Remediate the flagged indicators (see validation report) and re-run the rules engine. Engage indicator owners to refresh source data.",
        "bg": "Отстранете маркираните показатели (вж. отчета за валидация) и стартирайте отново правилника. Ангажирайте отговорниците по показателите за обновяване на изходните данни.",
    },
    "ap_issue_developing": {
        "en": "Standard {standard} ({title}) shows a developing maturity level (q_score {q_score:.1f}/10).",
        "bg": "Критерий {standard} ({title}) показва развиващо се ниво на зрялост (оценка {q_score:.1f}/10).",
    },
    "ap_action_developing": {
        "en": "Schedule a targeted improvement project for Standard {standard}: review the underlying processes, document corrective measures, and increase quantitative evidence coverage.",
        "bg": "Планирайте целеви проект за подобрение по Критерий {standard}: преглед на процесите, документиране на коригиращите мерки и разширяване на количествените доказателства.",
    },
    "ap_issue_acceptable": {
        "en": "Standard {standard} ({title}) is acceptable but below the strong threshold (q_score {q_score:.1f}/10).",
        "bg": "Критерий {standard} ({title}) е приемлив, но под нивото за силно представяне (оценка {q_score:.1f}/10).",
    },
    "ap_action_acceptable": {
        "en": "Add one additional supporting evidence item per N-indicator under Standard {standard} and tighten benchmarking against peer programmes.",
        "bg": "Добавете по едно допълнително доказателство за всеки N-показател по Критерий {standard} и засилете сравнителния анализ с други програми.",
    },
    "ap_warning_suffix": {
        "en": " Address the following data warnings first: {warnings}.",
        "bg": " Адресирайте първо следните предупреждения: {warnings}.",
    },
    "ap_cross_cutting_action": {
        "en": "Develop and approve a cross-cutting remediation initiative; assign budget and report progress quarterly to the Faculty Council.",
        "bg": "Разработете и приемете междуразделна инициатива за подобрение; осигурете бюджет и докладвайте прогреса тримесечно пред Факултетния съвет.",
    },
    "ap_cross_cutting_kpi": {
        "en": "Quarterly progress report submitted to Faculty Council; weakness removed in next self-assessment cycle",
        "bg": "Тримесечен доклад за напредъка пред Факултетния съвет; слабостта е отстранена в следващия цикъл на самооценка",
    },

    # Pipeline step names
    "step_init": {"en": "Initialise project", "bg": "Инициализиране на проекта"},
    "step_collect": {"en": "Collect primary data", "bg": "Събиране на първични данни"},
    "step_validate": {"en": "Validate data", "bg": "Валидация на данните"},
    "step_calculate": {"en": "Calculate indicators", "bg": "Изчисляване на показателите"},
    "step_time_series": {"en": "Build multi-year tables", "bg": "Изграждане на многогодишни таблици"},
    "step_employment": {"en": "Summarise employment outcomes", "bg": "Обобщаване на данните за реализацията"},
    "step_evidence": {"en": "Retrieve evidence", "bg": "Извличане на доказателства"},
    "step_narrative": {"en": "Generate narrative", "bg": "Генериране на наратив"},
    "step_swot": {"en": "Generate SWOT", "bg": "Генериране на SWOT анализ"},
    "step_action_plan": {"en": "Build improvement plan", "bg": "Изграждане на плана за подобрение"},
    "step_assemble": {"en": "Assemble document", "bg": "Сглобяване на документа"},

    # Citation index header text
    "citation_index_intro": {
        "en": "All citations cross-referenced from the narrative sections. IDs follow the format E<standard>.<index>.",
        "bg": "Всички източници, цитирани в наративните раздели. Идентификаторите следват формата E<критерий>.<индекс>.",
    },

    # ---- Per-Q (NEAA Образец 1) labels ----
    "criterion": {"en": "Criterion", "bg": "Критерий"},
    "q_indicator": {"en": "Q-indicator", "bg": "Качествен показател"},
    "q_score_label": {"en": "Q-score", "bg": "Оценка"},
    "justification": {"en": "Justification", "bg": "Обосновка"},
    "indicator_analysis": {"en": "Indicator analysis", "bg": "Анализ на стойностите на индикаторите"},
    "criterion_score": {"en": "Criterion score", "bg": "Оценка по критерия"},
    "standard_score": {"en": "Standard score", "bg": "Оценка по стандарта"},
    "programme_score": {"en": "Programme score", "bg": "Програмна оценка"},
    "coefficient": {"en": "Coefficient", "bg": "Коефициент"},

    # Compliance bands matching the form's Q-Оценка scale
    "compliance_full":         {"en": "Full compliance",         "bg": "Пълно съответствие"},
    "compliance_substantial":  {"en": "Substantial compliance",  "bg": "Съществено съответствие"},
    "compliance_partial":      {"en": "Partial compliance",      "bg": "Частично съответствие"},
    "compliance_none":         {"en": "No compliance",           "bg": "Липса на съответствие"},

    # New step names
    "step_xlsx": {"en": "Fill Form-DP-10 workbook", "bg": "Попълване на формуляр Form-DP-10"},
    "step_score_suggest": {"en": "AI reviewer score suggestions", "bg": "AI препоръки за оценки"},
    "step_insights": {"en": "AI insights", "bg": "AI анализ"},

    # Per-Q narrative template — written per Q-indicator, not per standard
    "q_narrative_template": {
        "en": (
            "{q_code} — {description} The institution reports a {compliance_band} level "
            "({score:.0f}/10) for this aspect of Standard {standard}{cite1}. "
            "{indicator_clause}{cite2} Continued attention to this Q-indicator is "
            "expected at the next monitoring cycle."
        ),
        "bg": (
            "{q_code} — {description} Институцията отчита {compliance_band_lower} "
            "({score:.0f}/10) по този аспект от Стандарт {standard}{cite1}. "
            "{indicator_clause}{cite2} Очаква се вниманието към този Q-показател "
            "да бъде запазено в следващия цикъл на мониторинг."
        ),
    },
    "q_indicator_clause": {
        "en": "Supporting quantitative evidence: {indicator_summary}.",
        "bg": "Подкрепящи количествени доказателства: {indicator_summary}.",
    },
    "q_indicator_clause_empty": {
        "en": "No quantitative N-indicators are bound to this Q-criterion in the NEAA form.",
        "bg": "Към този качествен критерий не са обвързани количествени N-показатели в образеца на НАОА.",
    },

    # XLSX export labels
    "xlsx_export": {"en": "Download XLSX (Form-DP-10)", "bg": "Изтегляне на XLSX (Форма DP-10)"},

    # Action plan column header (carries criterion now, not just standard)
    "col_criterion": {"en": "Criterion", "bg": "Критерий"},
    "col_q": {"en": "Q-code", "bg": "Q-код"},
}


def t(key: str, language: str, **kwargs: Any) -> str:
    """Translate a key, formatting with kwargs. Falls back to English then to the key."""
    lang = normalise(language)
    entry = TRANSLATIONS.get(key)
    if not entry:
        return key
    template = entry.get(lang) or entry.get(DEFAULT) or key
    if kwargs:
        try:
            return template.format(**kwargs)
        except (KeyError, IndexError):
            return template
    return template


WORKFLOW_STATE_KEY = {
    "draft": "ws_draft",
    "under_review": "ws_under_review",
    "approved": "ws_approved",
    "rejected": "ws_rejected",
}


OWNER_BY_STANDARD_KEY: dict[str, str] = {
    "1": "ap_owner_quality",
    "2": "ap_owner_director",
    "3": "ap_owner_doctoral",
    "4": "ap_owner_admissions",
    "5": "ap_owner_dean",
    "6": "ap_owner_library",
    "7": "ap_owner_vrector",
    "8": "ap_owner_comms",
    "9": "ap_owner_audit",
    "10": "ap_owner_quality",
}
