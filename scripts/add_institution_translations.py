"""
Augments data/institutions.json with English `name_en` and `abbreviation_en`
fields for every entry. Idempotent; re-run any time.

The English names follow each institution's most common self-reference on
their English-language websites.
"""
from __future__ import annotations
import json
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data"


# Keyed by NACID id_vu
TRANSLATIONS: dict[int, dict[str, str]] = {
    142:  {"name_en": "Agricultural University - Plovdiv",                                            "abbreviation_en": "AU-Plovdiv"},
    736:  {"name_en": "Academy of Music, Dance and Fine Arts \"Prof. Asen Diamandiev\" - Plovdiv",    "abbreviation_en": "AMDFA-Plovdiv"},
    815:  {"name_en": "Academy of the Ministry of Interior",                                          "abbreviation_en": "MoI Academy-Sofia"},
    731:  {"name_en": "American University in Bulgaria",                                              "abbreviation_en": "AUBG-Blagoevgrad"},
    114:  {"name_en": "Burgas State University \"Prof. Dr. Asen Zlatarov\"",                          "abbreviation_en": "BSU-Burgas"},
    732:  {"name_en": "Burgas Free University",                                                       "abbreviation_en": "BFU-Burgas"},
    734:  {"name_en": "Varna Free University \"Chernorizets Hrabar\"",                                "abbreviation_en": "VFU-Varna"},
    540:  {"name_en": "University of Veliko Tarnovo \"Sts. Cyril and Methodius\"",                    "abbreviation_en": "UoVT-Veliko Tarnovo"},
    743:  {"name_en": "Air Force Academy \"Georgi Benkovski\"",                                       "abbreviation_en": "AFA-Dolna Mitropolia"},
    245:  {"name_en": "Nikola Vaptsarov Naval Academy",                                               "abbreviation_en": "NVNA-Varna"},
    613:  {"name_en": "Higher School of Civil Engineering \"Lyuben Karavelov\"",                      "abbreviation_en": "HSCE-Sofia"},
    70:   {"name_en": "Todor Kableshkov University of Transport",                                     "abbreviation_en": "TUT-Sofia"},
    407:  {"name_en": "University of Agribusiness and Rural Development - Plovdiv",                   "abbreviation_en": "UARD-Plovdiv"},
    857:  {"name_en": "Varna University of Management",                                               "abbreviation_en": "VUM-Varna"},
    964:  {"name_en": "Higher School of Security and Economics - Plovdiv",                            "abbreviation_en": "HSSE-Plovdiv"},
    975:  {"name_en": "Higher School of Telecommunications and Posts",                                "abbreviation_en": "HSTP-Sofia"},
    522:  {"name_en": "Rakovski National Defence College",                                            "abbreviation_en": "MA-Sofia"},
    949:  {"name_en": "European Polytechnical University",                                            "abbreviation_en": "EPU-Pernik"},
    623:  {"name_en": "University of Economics - Varna",                                              "abbreviation_en": "UE-Varna"},
    1244: {"name_en": "College of Management, Trade and Marketing - Sofia",                          "abbreviation_en": "CMTM-Sofia"},
    860:  {"name_en": "College of Tourism - Blagoevgrad",                                             "abbreviation_en": "CT-Blagoevgrad"},
    148:  {"name_en": "University of Forestry",                                                       "abbreviation_en": "UF-Sofia"},
    143:  {"name_en": "Medical University \"Prof. Dr. Paraskev Stoyanov\" - Varna",                   "abbreviation_en": "MU-Varna"},
    858:  {"name_en": "Medical University - Pleven",                                                  "abbreviation_en": "MU-Pleven"},
    145:  {"name_en": "Medical University - Plovdiv",                                                 "abbreviation_en": "MU-Plovdiv"},
    365:  {"name_en": "Medical University - Sofia",                                                   "abbreviation_en": "MU-Sofia"},
    954:  {"name_en": "International Business School - Botevgrad",                                    "abbreviation_en": "IBS-Botevgrad"},
    216:  {"name_en": "University of Mining and Geology \"St. Ivan Rilski\"",                         "abbreviation_en": "UMG-Sofia"},
    813:  {"name_en": "Vasil Levski National Military University",                                    "abbreviation_en": "NMU-Veliko Tarnovo"},
    100:  {"name_en": "Krastyo Sarafov National Academy of Theatre and Film Arts",                    "abbreviation_en": "NATFA-Sofia"},
    737:  {"name_en": "Pancho Vladigerov National Academy of Music",                                  "abbreviation_en": "NAM-Sofia"},
    277:  {"name_en": "Vasil Levski National Sports Academy",                                         "abbreviation_en": "NSA-Sofia"},
    738:  {"name_en": "National Academy of Art",                                                      "abbreviation_en": "NAA-Sofia"},
    22:   {"name_en": "New Bulgarian University",                                                     "abbreviation_en": "NBU-Sofia"},
    60:   {"name_en": "Plovdiv University \"Paisii Hilendarski\"",                                    "abbreviation_en": "PU-Plovdiv"},
    190:  {"name_en": "University of Ruse \"Angel Kanchev\"",                                         "abbreviation_en": "UR-Ruse"},
    44:   {"name_en": "Sofia University \"St. Kliment Ohridski\"",                                    "abbreviation_en": "SU-Sofia"},
    324:  {"name_en": "D. A. Tsenov Academy of Economics - Svishtov",                                 "abbreviation_en": "TAE-Svishtov"},
    856:  {"name_en": "Lyuben Groys Theatre College",                                                 "abbreviation_en": "TC-Sofia"},
    207:  {"name_en": "Technical University of Varna",                                                "abbreviation_en": "TU-Varna"},
    529:  {"name_en": "Technical University of Gabrovo",                                              "abbreviation_en": "TU-Gabrovo"},
    56:   {"name_en": "Technical University of Sofia",                                                "abbreviation_en": "TU-Sofia"},
    740:  {"name_en": "Trakia University - Stara Zagora",                                             "abbreviation_en": "TrU-Stara Zagora"},
    178:  {"name_en": "University of National and World Economy",                                     "abbreviation_en": "UNWE-Sofia"},
    40:   {"name_en": "University of Architecture, Civil Engineering and Geodesy",                    "abbreviation_en": "UACEG-Sofia"},
    814:  {"name_en": "University of Library Studies and Information Technologies",                   "abbreviation_en": "ULSIT-Sofia"},
    859:  {"name_en": "VUZF University (Higher School of Insurance and Finance)",                    "abbreviation_en": "VUZF-Sofia"},
    137:  {"name_en": "University of Food Technologies",                                              "abbreviation_en": "UFT-Plovdiv"},
    71:   {"name_en": "University of Chemical Technology and Metallurgy",                             "abbreviation_en": "UCTM-Sofia"},
    188:  {"name_en": "Konstantin Preslavsky University of Shumen",                                   "abbreviation_en": "ShU-Shumen"},
    196:  {"name_en": "South-West University \"Neofit Rilski\"",                                      "abbreviation_en": "SWU-Blagoevgrad"},
}


def main() -> None:
    path = DATA / "institutions.json"
    institutions = json.loads(path.read_text(encoding="utf-8"))
    missing: list[int] = []
    for entry in institutions:
        tr = TRANSLATIONS.get(entry.get("id_vu"))
        if not tr:
            missing.append(entry.get("id_vu"))
            entry["name_en"] = entry["name"]
            entry["abbreviation_en"] = entry.get("abbreviation", "")
            continue
        entry["name_en"] = tr["name_en"]
        entry["abbreviation_en"] = tr["abbreviation_en"]
    path.write_text(json.dumps(institutions, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"institutions.json: {len(institutions)} entries; {len(institutions) - len(missing)} translated")
    if missing:
        print(f"  no translation for id_vu: {missing}")


if __name__ == "__main__":
    main()
