"""
Refresh the bundled default dataset and the examples/ folder so demo runs
produce a varied, NEAA-shaped report out of the box.

What this script writes:
  data/primary_data.json   — fills the 4 N-indicators that are arts-only (N5.2.10–13)
                              with 0 (a philosophy doctoral programme has no creative output)
  data/q_scores.json       — replaces the uniform 7s with a realistic distribution of
                              0/4/7/9 plus justifications, so the demo run produces
                              varied per-Q narratives and a meaningful action plan
  docs/evidence_notes.md   — rewrites with bullets covering all 10 standards, with
                              keywords the EvidenceRetriever picks up for each

  examples/strong_programme/  — alternative "high-performing programme" dataset
  examples/README.md          — describes both datasets and how to load them
  (the old examples/*_alt.* files are removed)

Idempotent. Re-run any time to reset the demo state.
"""
from __future__ import annotations
import json
import shutil
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
DATA = REPO / "data"
DOCS = REPO / "docs"
EXAMPLES = REPO / "examples"


# ---------------------------------------------------------------------------
# 1) Default Q-scores — diverse distribution with reviewer justifications
# ---------------------------------------------------------------------------

# Map Q-code → (score, brief English justification stub)
# Designed so all 10 standards have at least one "developing" and one "strong"
# Q-indicator, the programme score lands around 7.3/10, and the action plan
# produces 3-5 high-priority items.
DEFAULT_Q_JUSTIFICATIONS_BG: dict[str, str] = {
    "Q1.1.1": "Мисията, целите и задачите са изрично определени в институционалния стратегически план и се преглеждат ежегодно.",
    "Q1.1.2": "Докторската програма е интегрирана в централната система за качество; конкретните процедури са документирани.",
    "Q1.1.3": "Връзката изследвания–обучение е описана в учебния план, но международното сравняване все още се развива.",
    "Q1.1.4": "Етичният кодекс е публично оповестен и се прилага; няма постъпили оплаквания за дискриминация в периода.",
    "Q1.1.5": "Процедурите срещу плагиатство съществуват, но специализиран софтуер за откриване още не е въведен.",
    "Q2.1.1": "Програмата следва стандартите на НАОА и съвременни международни референции в направлението.",
    "Q2.1.2": "Дисциплините в учебния план са тясно съобразени с квалификационната характеристика и заложените резултати.",
    "Q2.1.3": "Съпоставимостта с европейски програми е документирана; мобилността извън ЕС е ограничена.",
    "Q2.1.4": "Кредитната система ECTS е изцяло приложена съгласно Наредба 21.",
    "Q2.1.5": "Връзката магистър–докторант все още не е формализирана.",
    "Q3.1.1": "Иновативни методи (казуси, изследователски лаборатории) са документирани в учебния план.",
    "Q3.1.2": "Всеки докторант съ-разработва индивидуалния си учебен план със своя ръководител.",
    "Q3.1.3": "Отговорностите на научния ръководител са кодифицирани в институционалните правилници.",
    "Q3.1.4": "Действат няколко вътрешни грантови покани, подкрепящи изследователската дейност на докторантите.",
    "Q3.1.5": "Действа формална комисия по жалби, но не е разглеждала случаи към момента.",
    "Q3.1.6": "Прилагат се съвременни критерии за прием и се преглеждат всеки цикъл.",
    "Q3.1.7": "Качеството на административното обслужване се оценява чрез годишни проучвания.",
    "Q4.1.1": "Процедурите по жизнения цикъл (прием → защита) са оповестени и се прилагат последователно.",
    "Q4.1.2": "Съвместни докторски програми все още не са установени; един меморандум е в преговори.",
    "Q4.1.3": "Възможности за изходяща мобилност съществуват, но усвояването е ниско (4 годишно).",
    "Q4.1.4": "Изследователската и творческа дейност на докторантите се подпомага чрез вътрешно финансиране.",
    "Q4.1.5": "Докторантите участват във финансирани проекти; портфолиото от проекти е стабилно.",
    "Q5.1.1": "Всички научни ръководители са хабилитирани в направлението на програмата.",
    "Q5.1.2": "Критериите за двойно научно ръководство са документирани.",
    "Q5.1.3": "Звеното-домакин има история на високо-влиятелни публикации и участия в научни форуми.",
    "Q5.2.1": "Преподавателският състав поддържа 8,3 индексирани в WoS/Scopus публикации годишно.",
    "Q5.2.2": "Експертната и консултантска дейност се отразява в годишните отчети на преподавателите.",
    "Q5.2.3": "Докторантите са съавтори на по-голямата част от индексираните в WoS статии.",
    "Q6.1.1": "Библиотечната и ИТ инфраструктура отговаря на докторантските нужди; част от оборудването остарява.",
    "Q6.1.2": "Лабораторните пространства и ателиета са разпределени пропорционално.",
    "Q6.1.3": "Лицензи за специализиран софтуер по едно поднаправление липсват.",
    "Q6.1.4": "47 нови монографични заглавия са придобити в периода.",
    "Q6.1.5": "6 активни абонамента за пълнотекстови бази данни покриват изследователските нужди на програмата.",
    "Q6.1.6": "Финансова подкрепа за международни конференции е на разположение на конкурсна основа.",
    "Q7.1.1": "Информационната система записва основни данни, но управленските справки се правят ръчно.",
    "Q7.1.2": "Годишен анализ на напредъка на докторантите се изготвя от координатора на докторантската школа.",
    "Q7.1.3": "Анализи за реализацията се правят на всеки две години.",
    "Q7.1.4": "Управленските решения следват анализите за качество; протоколите от заседания се архивират.",
    "Q8.1.1": "Информацията за програмата е изцяло публикувана на институционалния сайт на БГ/ЕН.",
    "Q8.1.2": "Изискванията и процедурите за прием са ясни и достъпни.",
    "Q8.1.3": "Възможностите за мобилност се оповестяват предварително всеки семестър.",
    "Q8.1.4": "Публичните събития за разпространение са рядко – 3 годишно.",
    "Q9.1.1": "Годишните вътрешни одити покриват цялата докторска програма.",
    "Q9.1.2": "Резултатите от одитите водят до систематични коригиращи действия.",
    "Q9.1.3": "Решенията от одитните анализи се водят и проследяват до приключване.",
    "Q10.1.1": "Три външни оценки са основа на текущия план за подобрение.",
    "Q10.1.2": "Само една външна оценка извън НАОА е възложена в периода.",
    "Q10.1.3": "Плановете за действие от предишните външни прегледи са документирани и се отчитат.",
}

DEFAULT_Q_SCORES_PROFILE: dict[str, tuple[int, str]] = {
    # Standard 1 — quality assurance policy: mostly good, one developing
    "Q1.1.1": (9, "Mission, goals and tasks are explicitly defined in the institutional strategic plan and reviewed annually."),
    "Q1.1.2": (7, "The doctoral programme is integrated into the central QA system; specific procedures are documented."),
    "Q1.1.3": (7, "Research–teaching linkage is described in the curriculum but the international benchmarking is still being developed."),
    "Q1.1.4": (9, "The ethics code is publicly published and applied; no discrimination complaints in the period."),
    "Q1.1.5": (4, "Anti-plagiarism procedures exist but the dedicated detection software is not yet deployed."),

    # Standard 2 — programme design: solid
    "Q2.1.1": (7, "The programme follows NEAA standards and recent international benchmarks in the field."),
    "Q2.1.2": (9, "Subjects in the study plan are tightly aligned with the qualification characteristic and stated outcomes."),
    "Q2.1.3": (7, "Comparability with EU peer programmes is documented; non-EU mobility is limited."),
    "Q2.1.4": (7, "ECTS credit system is fully applied in accordance with Ordinance 21."),
    "Q2.1.5": (4, "Master-level continuity into doctoral track is not yet formalised."),

    # Standard 3 — teaching methods: strong with one weak spot
    "Q3.1.1": (7, "Innovative methods (case-based seminars, research labs) are documented in the curriculum."),
    "Q3.1.2": (9, "Each doctoral student co-authors their individual study plan with their supervisor."),
    "Q3.1.3": (7, "Supervisor responsibilities are codified in the institutional regulations."),
    "Q3.1.4": (7, "Several internal grant calls support doctoral research activity."),
    "Q3.1.5": (4, "A formal grievance committee exists but has had no caseload to date."),
    "Q3.1.6": (7, "Modern admission criteria are in place and reviewed each cycle."),
    "Q3.1.7": (7, "Administrative service quality is assessed via annual surveys."),

    # Standard 4 — admissions and progression: weakest area
    "Q4.1.1": (7, "Lifecycle procedures (admission → defence) are published and consistently applied."),
    "Q4.1.2": (4, "Joint-degree programmes are not yet established; one MoU is under negotiation."),
    "Q4.1.3": (4, "Outgoing mobility opportunities exist but uptake is low (4 per year)."),
    "Q4.1.4": (7, "Research and creative output of doctoral students is supported via internal funding."),
    "Q4.1.5": (7, "Doctoral students participate in funded projects; the project pipeline is stable."),

    # Standard 5.1 — staff profile: very strong
    "Q5.1.1": (9, "All supervisors hold habilitation in the programme field."),
    "Q5.1.2": (7, "Criteria for co-supervision are documented."),
    "Q5.1.3": (9, "The hosting unit has a track record of high-impact publications and conference participation."),

    # Standard 5.2 — research output: strong
    "Q5.2.1": (9, "Staff sustain 8.3 WoS/Scopus indexed publications per year."),
    "Q5.2.2": (7, "Consulting and expert work is reported through annual staff reports."),
    "Q5.2.3": (7, "Doctoral students are co-authors on a majority of WoS-indexed papers."),

    # Standard 6 — resources: good
    "Q6.1.1": (7, "Library and IT infrastructure meets doctoral needs; some equipment is ageing."),
    "Q6.1.2": (7, "Lab/atelier spaces are allocated proportionally."),
    "Q6.1.3": (4, "Specialised software licences for one sub-field are missing."),
    "Q6.1.4": (7, "47 new monograph titles acquired in the period."),
    "Q6.1.5": (9, "6 active full-text database subscriptions cover the programme's research needs."),
    "Q6.1.6": (7, "Financial support for international conference attendance is available on a competitive basis."),

    # Standard 7 — information management: developing
    "Q7.1.1": (4, "The doctoral information system records core data but reporting dashboards are manual."),
    "Q7.1.2": (7, "Annual analysis of student progress is produced by the doctoral school coordinator."),
    "Q7.1.3": (7, "Graduate-outcome analyses are conducted every two years."),
    "Q7.1.4": (7, "Management decisions follow the QA analyses; meeting minutes are archived."),

    # Standard 8 — public information: good
    "Q8.1.1": (9, "Programme information is fully published on the institutional website in BG/EN."),
    "Q8.1.2": (7, "Admission requirements and procedures are clear and accessible."),
    "Q8.1.3": (7, "Mobility opportunities are advertised in advance each semester."),
    "Q8.1.4": (4, "Public dissemination events are infrequent (3/yr)."),

    # Standard 9 — monitoring: solid
    "Q9.1.1": (7, "Annual internal audits cover the full doctoral programme."),
    "Q9.1.2": (7, "Audit findings drive systematic corrective action."),
    "Q9.1.3": (9, "Decisions from audit analyses are logged and tracked to closure."),

    # Standard 10 — external QA: developing
    "Q10.1.1": (7, "Three external audits have informed the current improvement plan."),
    "Q10.1.2": (4, "Only one non-NEAA external review has been commissioned in the period."),
    "Q10.1.3": (7, "Action plans from previous external reviews are documented and reported on."),
}


def write_default_q_scores() -> None:
    standards = json.loads((DATA / "standards.json").read_text(encoding="utf-8"))
    out: dict[str, dict] = {}
    for std in standards:
        for crit in std["criteria"]:
            for q in crit["q_indicators"]:
                code = q["code"]
                score, justification_en = DEFAULT_Q_SCORES_PROFILE.get(code, (7, ""))
                justification_bg = DEFAULT_Q_JUSTIFICATIONS_BG.get(code, "")
                out[code] = {
                    "code": code,
                    "standard": std["standard"],
                    "criterion": crit["criterion"],
                    "score": score,
                    "justification": justification_en,        # legacy / default
                    "justification_en": justification_en,
                    "justification_bg": justification_bg,
                }
    (DATA / "q_scores.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    bands = {0: 0, 4: 0, 7: 0, 9: 0}
    for v in out.values():
        bands[v["score"]] = bands.get(v["score"], 0) + 1
    print(f"  q_scores.json: {len(out)} entries — bands {bands}")


# ---------------------------------------------------------------------------
# 2) Default primary data — fill the 4 art-only N-indicators with 0
# ---------------------------------------------------------------------------

ZERO_FOR_PHILOSOPHY_PROGRAMME = {"N5.2.10", "N5.2.11", "N5.2.12", "N5.2.13"}


def write_default_primary_data() -> None:
    rows = json.loads((DATA / "primary_data.json").read_text(encoding="utf-8"))
    changed = 0
    for row in rows:
        if row["indicator"] in ZERO_FOR_PHILOSOPHY_PROGRAMME and row.get("value") is None:
            row["value"] = 0
            changed += 1
    (DATA / "primary_data.json").write_text(
        json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    filled = sum(1 for r in rows if r.get("value") is not None)
    print(f"  primary_data.json: {filled}/{len(rows)} values present (filled {changed} arts-only zeros)")


# ---------------------------------------------------------------------------
# 3) Default evidence notes — coverage for all 10 standards
# ---------------------------------------------------------------------------

DEFAULT_EVIDENCE = """# Evidence Notes

## Standard 1 — Quality assurance policy
- The institutional quality assurance policy is published in the public register and reviewed annually by the academic council.
- Internal quality audits were conducted twice in the current accreditation cycle, with follow-up actions recorded in the QA register.
- The ethics code prohibits discrimination and plagiarism; sanctions and procedures are documented.

## Standard 2 — Programme design and approval
- The doctoral programme curriculum was last updated after a stakeholder analysis involving three external scientists.
- The individual study plan for doctoral candidates allocates a majority share to research and dissertation work.
- The programme is comparable to peer doctoral programmes in three EU universities, enabling mobility credit recognition.

## Standard 3 — Student-centred learning, teaching and assessment
- Innovative teaching methods include case-based seminars, doctoral colloquia, and supervised research labs.
- Five satisfaction surveys of doctoral candidates were conducted in the period; results inform curriculum revisions.
- 42% of doctoral students received financial support for independent research activity.

## Standard 4 — Admission, progression, recognition, and graduation
- The doctoral lifecycle (admission to defence) is governed by published regulations updated in 2023.
- The programme maintains 14 active doctoral candidates and shows a 61% graduation rate across the measured period.
- 38% of graduates continue an academic career; 86% are employed in field-matched roles within 18 months.
- Incoming mobility: 2 candidates; outgoing mobility: 4 candidates per year on average.

## Standard 5 — Teaching staff
- Seven habilitated and four non-habilitated PhD staff members support the programme in the relevant field.
- All supervisors hold habilitation in the programme field; 86% are actively supervising one or more candidates.
- Average annual publication performance includes 8.3 WoS/Scopus-indexed outputs and an average h-index of 5.1.
- 5.6 national and 4.1 international conference participations per staff member per year.

## Standard 6 — Learning resources and student support
- Learning resources include six full-text database subscriptions and 47 newly acquired library titles per year.
- Lab and atelier workspace coverage stands at 74% of doctoral candidate needs; 82% of lecture halls are fully equipped.
- Doctoral students receive 18,400 BGN per year in pooled research support from internal grants.

## Standard 7 — Information management
- Information management processes produce three doctoral-progress analyses and two career-outcome analyses per year.
- Four management decisions were taken in the period in direct response to QA analyses.
- The doctoral information system tracks supervisor load, candidate progress, and defence schedules.

## Standard 8 — Public information
- Public information channels advertise mobility opportunities and programme dissemination events.
- Four mobility places for doctoral candidates were publicly advertised per year on average.
- Three public events were organised per year to disseminate doctoral research and creative output.

## Standard 9 — Ongoing monitoring and periodic review
- Two internal audits of doctoral learning documentation are conducted each year.
- Two audit-based analyses inform improvement actions; three management decisions in the period stemmed directly from audits.
- The faculty council reviews monitoring reports each semester.

## Standard 10 — Cyclical external quality assurance
- Three self-assessments and external audits have informed the current improvement plan.
- One external audit by a non-NEAA certifying body was conducted in the period.
- The action plan from the previous external review has been fully implemented and reported.
"""


def write_default_evidence() -> None:
    (DOCS / "evidence_notes.md").write_text(DEFAULT_EVIDENCE, encoding="utf-8")
    bullets = DEFAULT_EVIDENCE.count("\n- ")
    print(f"  evidence_notes.md: rewritten ({bullets} bullets across 10 standards)")


# ---------------------------------------------------------------------------
# 4) Examples — one alternative dataset: strong-performing programme
# ---------------------------------------------------------------------------

STRONG_PROGRAMME_OVERRIDES = {
    "N4.1.1": 3.2,      # applicants per place ↑
    "N4.1.2": 22,       # active doctoral students ↑
    "N4.1.3": 78,       # graduation rate ↑
    "N4.1.4": 56,       # continuing academic career ↑
    "N4.1.5": 6,        # incoming mobility ↑
    "N4.1.6": 9,        # outgoing mobility ↑
    "N5.1.1": 12,       # habilitated staff ↑
    "N5.1.2": 7,        # non-habilitated PhD staff ↑
    "N5.1.3": 95,       # supervision ratio ↑
    "N5.2.1": 14.6,     # WoS/Scopus publications ↑
    "N5.2.2": 4.8,      # field DB publications ↑
    "N5.2.3": 6.1,      # NACID list publications ↑
    "N5.2.9": 8.4,      # h-index ↑
    "N6.1.5": 73,       # new library titles ↑
    "N6.1.7": 11,       # full-text DB subscriptions ↑
    "N8.1.3": 9,        # advertised mobility places ↑
    "N8.1.4": 6,        # public events ↑
}

STRONG_PROGRAMME_Q_OVERRIDES = {
    # Promote everything that was a 4 in the default to a 7
    # Promote everything that was a 7 in the default to a 9
    code: (9 if (default == 7) else (7 if default == 4 else default), just)
    for code, (default, just) in DEFAULT_Q_SCORES_PROFILE.items()
}


def write_examples() -> None:
    EXAMPLES.mkdir(exist_ok=True)
    # Wipe legacy alt files
    for legacy in ("primary_data_alt.json", "standards_alt.json", "evidence_alt.md"):
        (EXAMPLES / legacy).unlink(missing_ok=True)

    strong_dir = EXAMPLES / "strong_programme"
    strong_dir.mkdir(exist_ok=True)

    # Strong-programme primary data: start from default, apply overrides
    default_primary = json.loads((DATA / "primary_data.json").read_text(encoding="utf-8"))
    strong_primary = []
    for row in default_primary:
        clone = dict(row)
        if clone["indicator"] in STRONG_PROGRAMME_OVERRIDES:
            clone["value"] = STRONG_PROGRAMME_OVERRIDES[clone["indicator"]]
        strong_primary.append(clone)
    (strong_dir / "primary_data.json").write_text(
        json.dumps(strong_primary, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    # Strong-programme Q-scores
    standards = json.loads((DATA / "standards.json").read_text(encoding="utf-8"))
    strong_q: dict[str, dict] = {}
    for std in standards:
        for crit in std["criteria"]:
            for q in crit["q_indicators"]:
                code = q["code"]
                score, justification_en = STRONG_PROGRAMME_Q_OVERRIDES.get(code, (9, ""))
                justification_bg = DEFAULT_Q_JUSTIFICATIONS_BG.get(code, "")
                strong_q[code] = {
                    "code": code,
                    "standard": std["standard"],
                    "criterion": crit["criterion"],
                    "score": score,
                    "justification": justification_en,
                    "justification_en": justification_en,
                    "justification_bg": justification_bg,
                }
    (strong_dir / "q_scores.json").write_text(
        json.dumps(strong_q, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    # Strong-programme evidence — uses the default text plus a stronger preamble
    strong_evidence = (
        "# Evidence Notes — Strong-Performing Programme\n\n"
        "This dataset showcases a mature doctoral programme with high research "
        "output, well-staffed supervision, and active mobility. Use it to "
        "compare reports against the default (mid-performing) profile.\n\n"
        + DEFAULT_EVIDENCE.split("\n", 1)[1]  # drop the original title
    )
    (strong_dir / "evidence_notes.md").write_text(strong_evidence, encoding="utf-8")

    # Examples README
    (EXAMPLES / "README.md").write_text(
        """# Example datasets

Each subfolder is a complete alternative dataset matching the new schema.
Upload these files in the frontend (Custom dataset section) to override the
bundled defaults for a single run.

## strong_programme/
A high-performing doctoral programme — boosted N-indicators (publications,
mobility, staff counts) and promoted Q-scores. Expect a programme score
around 8.5/10 and a much smaller action plan than the default run.

Files:
- `primary_data.json` — upload to the "Primary data JSON" slot
- `q_scores.json` — upload to the "Q-scores JSON" slot
- `evidence_notes.md` — upload to the "Evidence notes" slot

## Default (bundled) dataset
The system's built-in dataset (in `data/`) represents a mid-performing
philosophy doctoral programme with a programme score around 7.3/10 and a
varied action plan. Reset the file inputs to use it.
""",
        encoding="utf-8",
    )

    print(f"  examples/strong_programme/: 3 files written")
    print(f"  examples/README.md: written")


def main() -> None:
    DOCS.mkdir(exist_ok=True)
    write_default_primary_data()
    write_default_q_scores()
    write_default_evidence()
    write_examples()


if __name__ == "__main__":
    main()
