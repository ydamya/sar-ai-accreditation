"""
Backfill demo values into the freshly-extracted primary_data.json and
write a sibling q_scores.json with reviewer-style starting Q-scores.

Run after extract_from_form.py to keep the bundled demo runnable.
"""
from __future__ import annotations
import json
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data"
LEGACY = DATA / "_legacy_snapshot" / "primary_data.json"


def load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def main() -> None:
    primary = load(DATA / "primary_data.json")
    standards = load(DATA / "standards.json")

    # Backfill values from legacy demo data
    legacy = load(LEGACY) if LEGACY.exists() else []
    by_code = {row["indicator"]: row for row in legacy}

    filled = 0
    for row in primary:
        legacy_row = by_code.get(row["indicator"])
        if legacy_row and legacy_row.get("value") is not None:
            row["value"] = legacy_row["value"]
            if legacy_row.get("unit"):
                row["unit"] = legacy_row["unit"]
            filled += 1

    (DATA / "primary_data.json").write_text(
        json.dumps(primary, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    # Seed Q-scores: 7 ("substantial compliance") for every Q, as a neutral
    # starting point. Reviewers will overwrite during real use.
    q_scores: dict[str, dict] = {}
    for std in standards:
        for crit in std["criteria"]:
            for q in crit["q_indicators"]:
                q_scores[q["code"]] = {
                    "code": q["code"],
                    "standard": std["standard"],
                    "criterion": crit["criterion"],
                    "score": 7,
                    "justification": "",
                }

    (DATA / "q_scores.json").write_text(
        json.dumps(q_scores, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    print(f"Primary data: {filled}/{len(primary)} values backfilled from legacy")
    print(f"Q-scores seeded: {len(q_scores)} Q-indicators at score=7 (substantial)")


if __name__ == "__main__":
    main()
