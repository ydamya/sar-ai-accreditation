"""
One-off extractor: reads the official NEAA Form-DP-10 workbook and produces:

  data/standards.json          — full standards tree (10 standards → criteria → Q-indicators)
  data/n_indicators.json       — catalogue of all N-indicators with description/weight
  data/primary_data.json       — placeholder rows for all N-indicators (null values)
  data/institutions.json       — NACID-keyed registry of every Bulgarian HEI
  data/scoring_coefficients.json — per-standard coefficients for the weighted formula
  data/Form-DP-10-template.xlsx — pristine copy of the form used as XLSX export template

Run from the repo root:
    python scripts/extract_from_form.py <path-to-Form-DP-10.xlsx>

Idempotent. Re-running rebuilds JSON; the legacy snapshot in data/_legacy_snapshot/
stays untouched.
"""
from __future__ import annotations
import json
import re
import shutil
import sys
from pathlib import Path

import openpyxl


REPO_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = REPO_ROOT / "data"

INDICATOR_RE = re.compile(r"^([NQ])(\d+)\.(\d+)(?:\.(\d+[a-zA-Zа-яА-Я]?))?\.?$")
WEIGHT_IN_LABEL_RE = re.compile(r"\(тегло\s+(\d+(?:[\.,]\d+)?)\)", re.IGNORECASE)


def _norm_code(code: str) -> str | None:
    """Normalise N1.1.1. / Q5.2.14 etc. into canonical 'N1.1.1' form."""
    if not code:
        return None
    m = INDICATOR_RE.match(code.strip().rstrip("."))
    if not m:
        return None
    kind, std, crit, idx = m.groups()
    if idx is None:
        return f"{kind}{std}.{crit}"
    return f"{kind}{std}.{crit}.{idx}"


def _f(v) -> float | None:
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    try:
        return float(str(v).replace(",", "."))
    except ValueError:
        return None


def extract_standards_tree(wb) -> tuple[list[dict], list[dict], list[dict]]:
    """
    Returns (standards_tree, n_indicators_catalogue, primary_data_placeholders).

    The 'Стандарти' sheet has three parallel column groups starting at row 7:
      - E/F  : standard/criterion text (one row per criterion, top-level)
      - H..L : flattened list of criteria with NEAA description + coefficient
      - N..W : Q-indicators with index, weight, normalized weight
      - Y..AH: N-indicators with index, weight, normalized weight
    """
    ws = wb["Стандарти"]

    # ---- Pass 1: criteria + coefficients (cols I..K) ----
    # I = criterion code ("1.1.", "5.2.", ...), J = NEAA description, K = coefficient
    criteria: list[dict] = []
    for row in ws.iter_rows(min_row=7, values_only=True):
        s_no = row[8]    # I col
        s_desc = row[9]  # J col
        coef = _f(row[10])  # K col
        if not s_no or not isinstance(s_no, str):
            continue
        s_no_clean = s_no.strip().rstrip(".")
        if not re.match(r"^\d+\.\d+$", s_no_clean):
            continue
        std_num = s_no_clean.split(".")[0]
        criteria.append({
            "standard": std_num,
            "criterion": s_no_clean,
            "description": (s_desc or "").strip(),
            "coefficient": coef,
        })

    # ---- Pass 2: Q-indicators (cols Q..W) ----
    q_items: list[dict] = []
    for row in ws.iter_rows(min_row=7, values_only=True):
        q_code_raw = row[17]   # R col
        q_desc = row[18]       # S col
        q_index = row[19]      # T col, e.g. "1.1."
        q_weight = _f(row[20]) # U col
        q_norm = _f(row[22])   # W col
        code = _norm_code(q_code_raw) if isinstance(q_code_raw, str) else None
        if not code or not code.startswith("Q"):
            continue
        criterion = (q_index or "").strip().rstrip(".") if isinstance(q_index, str) else None
        std = code[1:].split(".")[0]
        q_items.append({
            "code": code,
            "standard": std,
            "criterion": criterion,
            "description": (q_desc or "").strip(),
            "weight": q_weight,
            "norm_weight": q_norm,
        })

    # ---- Pass 3: N-indicators (cols AC..AH) ----
    n_items: list[dict] = []
    for row in ws.iter_rows(min_row=7, values_only=True):
        n_code_raw = row[28]   # AC col
        n_desc = row[29]       # AD col
        n_index = row[30]      # AE col
        n_weight = _f(row[31]) # AF col
        n_norm = _f(row[33])   # AH col
        code = _norm_code(n_code_raw) if isinstance(n_code_raw, str) else None
        if not code or not code.startswith("N"):
            continue
        criterion = (n_index or "").strip().rstrip(".") if isinstance(n_index, str) else None
        std = code[1:].split(".")[0]
        n_items.append({
            "code": code,
            "standard": std,
            "criterion": criterion,
            "description": (n_desc or "").strip(),
            "weight": n_weight,
            "norm_weight": n_norm,
        })

    # ---- Standard titles (col J inside criteria descriptions) ----
    # The first row of each standard group in 'Стандарти'!J carries the long title;
    # easier to derive from criterion descriptions by taking the first sentence.
    standard_titles_bg = {
        "1": "Политика за осигуряване на качеството",
        "2": "Разработване и одобряване на програмите",
        "3": "Обучение, преподаване и оценяване, ориентирани към докторантите",
        "4": "Прием, развитие, признаване и дипломиране на докторантите",
        "5": "Преподавателски състав",
        "6": "Учебни ресурси и подпомагане на докторантите",
        "7": "Управление на информацията",
        "8": "Информация за обществеността",
        "9": "Текущ мониторинг и периодичен преглед на програмите",
        "10": "Циклично външно осигуряване на качеството",
    }
    standard_titles_en = {
        "1": "Quality assurance policy",
        "2": "Programme design and approval",
        "3": "Student-centred learning, teaching, and assessment",
        "4": "Student admission, progression, recognition, and certification",
        "5": "Teaching staff",
        "6": "Learning resources and student support",
        "7": "Information management",
        "8": "Public information",
        "9": "Ongoing monitoring and periodic review of programmes",
        "10": "Cyclical external quality assurance",
    }

    # ---- Build tree: standard → criteria → Q-indicators + N-indicator codes ----
    by_std: dict[str, dict] = {}
    for std in sorted(standard_titles_bg.keys(), key=int):
        by_std[std] = {
            "standard": std,
            "title_bg": standard_titles_bg[std],
            "title_en": standard_titles_en[std],
            "title": standard_titles_en[std],
            "criteria": [],
        }

    crit_lookup: dict[tuple[str, str], dict] = {}
    for c in criteria:
        std = c["standard"]
        if std not in by_std:
            continue
        crit_entry = {
            "criterion": c["criterion"],
            "description": c["description"],
            "coefficient": c["coefficient"],
            "q_indicators": [],
            "n_indicator_codes": [],
        }
        by_std[std]["criteria"].append(crit_entry)
        crit_lookup[(std, c["criterion"])] = crit_entry

    for q in q_items:
        key = (q["standard"], q["criterion"])
        if key in crit_lookup:
            crit_lookup[key]["q_indicators"].append({
                "code": q["code"],
                "description": q["description"],
                "weight": q["weight"],
                "norm_weight": q["norm_weight"],
            })

    for n in n_items:
        key = (n["standard"], n["criterion"])
        if key in crit_lookup:
            crit_lookup[key]["n_indicator_codes"].append(n["code"])

    standards_tree = [by_std[s] for s in sorted(by_std.keys(), key=int)]

    # ---- N-indicator catalogue (deduped) ----
    seen = set()
    n_catalogue = []
    for n in n_items:
        if n["code"] in seen:
            continue
        seen.add(n["code"])
        n_catalogue.append({
            "indicator": n["code"],
            "standard": n["standard"],
            "criterion": n["criterion"],
            "description": n["description"],
            "weight": n["weight"],
            "norm_weight": n["norm_weight"],
            "unit": "",
            "source": _guess_source(n["code"]),
        })
    n_catalogue.sort(key=_indicator_sort_key)

    # ---- Primary data: placeholder rows (null values) ----
    placeholders = []
    for i, n in enumerate(n_catalogue, start=1):
        placeholders.append({
            "ref": f"{n['standard']}.{i}",
            "indicator": n["indicator"],
            "description": n["description"],
            "value": None,
            "unit": n["unit"],
            "source": n["source"],
        })

    return standards_tree, n_catalogue, placeholders


def _guess_source(code: str) -> str:
    """Best-effort default source assignment for an N-indicator code."""
    # Standard 4 (students) and 5.1 (staff) are NACID territory
    if code.startswith("N4."):
        return "nacid"
    if code.startswith("N5.1"):
        return "nacid"
    # Standard 5.2 is research output → research register
    if code.startswith("N5.2"):
        return "res"
    # Standard 8 is public/web information
    if code.startswith("N8."):
        return "web"
    return "erp"


def _indicator_sort_key(item: dict) -> tuple:
    parts = item["indicator"][1:].split(".")
    return tuple(int(p) for p in parts if p.isdigit())


def extract_institutions(wb) -> list[dict]:
    """Extract the NACID-keyed institution registry from the 'ВУ' sheet."""
    ws = wb["ВУ"]
    rows: list[dict] = []
    for row in ws.iter_rows(min_row=7, values_only=True):
        # cols: B=blank, C=#, D=idВУpar, E=idВУ, F=name, G=abbreviation
        idx = row[2]
        id_par = row[3]
        id_vu = row[4]
        name = row[5]
        abbr = row[6]
        if not isinstance(name, str) or not name.strip():
            continue
        rows.append({
            "id_vu": id_vu,
            "id_vu_par": id_par,
            "name": name.strip(),
            "abbreviation": (abbr or "").strip() if isinstance(abbr, str) else "",
            "index": idx,
        })
    return rows


def main(xlsx_path: str) -> None:
    src = Path(xlsx_path).expanduser().resolve()
    if not src.exists():
        sys.exit(f"Form file not found: {src}")

    print(f"Loading {src.name} ...")
    wb = openpyxl.load_workbook(src, data_only=True)

    print("Extracting standards tree ...")
    standards, n_catalogue, primary_placeholders = extract_standards_tree(wb)

    print("Extracting institution registry ...")
    institutions = extract_institutions(wb)

    print("Writing JSON outputs ...")
    DATA_DIR.mkdir(exist_ok=True)
    (DATA_DIR / "standards.json").write_text(
        json.dumps(standards, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (DATA_DIR / "n_indicators.json").write_text(
        json.dumps(n_catalogue, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (DATA_DIR / "primary_data.json").write_text(
        json.dumps(primary_placeholders, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (DATA_DIR / "institutions.json").write_text(
        json.dumps(institutions, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    # Per-standard coefficient lookup (extracted from criteria)
    coefficients: dict[str, list[dict]] = {}
    for s in standards:
        coefficients[s["standard"]] = [
            {"criterion": c["criterion"], "coefficient": c["coefficient"]}
            for c in s["criteria"]
        ]
    (DATA_DIR / "scoring_coefficients.json").write_text(
        json.dumps(coefficients, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    # Copy the official form as the XLSX export template
    template_dst = DATA_DIR / "Form-DP-10-template.xlsx"
    shutil.copyfile(src, template_dst)

    # Summary
    crit_count = sum(len(s["criteria"]) for s in standards)
    q_count = sum(len(c["q_indicators"]) for s in standards for c in s["criteria"])
    print(f"  standards.json:            {len(standards)} standards, {crit_count} criteria, {q_count} Q-indicators")
    print(f"  n_indicators.json:         {len(n_catalogue)} N-indicators")
    print(f"  primary_data.json:         {len(primary_placeholders)} placeholder rows")
    print(f"  institutions.json:         {len(institutions)} institutions")
    print(f"  scoring_coefficients.json: {sum(len(v) for v in coefficients.values())} coefficient entries")
    print(f"  Form-DP-10-template.xlsx:  copied ({template_dst.stat().st_size} bytes)")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit("Usage: python scripts/extract_from_form.py <path-to-Form-DP-10.xlsx>")
    main(sys.argv[1])
