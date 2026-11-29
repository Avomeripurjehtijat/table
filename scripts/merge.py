"""
merge.py — Regenerate frmerge.csv from the ORC API and tabledata/FIN_table.csv.

Data sources:
  - ORC individual certificates: fetched from sas.orc.org via ORC_API_KEY env var.
    Falls back to example_data/FIN_ORC.json when ORC_API_KEY is not set (local dev/testing).
  - TABLE-category boats: tabledata/FIN_table.csv (manually maintained, 93 cols).
    Columns 93–105 (C_TYPE, FinRating values, CDL, SAILNUMB, NAME) are supplemented
    from tabledata/FinnishClass.json, keyed by stripping '.dxt' from the Data File value.

Output: frmerge.csv at the repo root (semicolon-delimited, decimal commas, UTF-8).

Update VPP_YEAR each season.
"""

import csv
import json
import os
import sys
from pathlib import Path

import requests

# --- Configuration -----------------------------------------------------------

VPP_YEAR = 2026
# One request per certificate family: ORC (INTL/CLUB), DH (DHIN/DHCL), NS (NSIN/NSCL).
FAMILIES = ["ORC", "DH", "NS"]
ORC_API_URL = (
    "https://sas.orc.org/api/{key}/DownRMS"
    "?CountryId=FIN&Family={family}&VPPYear={year}&ext=json"
)

REPO_ROOT = Path(__file__).resolve().parent.parent
FIN_TABLE_CSV = REPO_ROOT / "tabledata" / "FIN_table.csv"
FINNISH_CLASS_JSON = REPO_ROOT / "tabledata" / "FinnishClass.json"
EXAMPLE_JSON = REPO_ROOT / "example_data" / "FIN_ORC.json"
OUTPUT_CSV = REPO_ROOT / "frmerge.csv"

# CSV column header — must match frmerge.csv exactly (106 columns, 0-indexed).
HEADER = [
    "Data File", "TMF_Offshore", "Class", "Designer", "Builder", "Series Date",
    "LOA", "LWL", "MB", "Draft", "Displacement", "Crew Weight", "Wetted Area",
    "Propeller Type", "", "Propeller Installation", "", "PRD",
    "P", "E", "IG", "J", "SPL", "TPS",
    "HB", "HB_Default", "HB_Measured",
    "MGT", "MGT_Default", "MGT_Measured",
    "MGU", "MGU_Default", "MGU_Measured",
    "MGM", "MGM_Default", "MGM_Measured",
    "MGL", "MGL_Default", "MGL_Measured",
    "Area_Main_Measured",
    "JH", "JH0_Measured", "JH_Measured",
    "JL", "JL_Default", "JL_Measured",
    "LPG_Measured",
    "JGT", "JGT_Default", "JGT_Measured",
    "JGU", "JGU_Default", "JGU_Measured",
    "JGM", "JGM_Default", "JGM_Measured",
    "JGL", "JGL_Default", "JGL_Measured",
    "Area_Jib_Measured",
    "SL", "SL_Default", "SL_Measured",
    "SMG", "SMG_Measured", "SMG_Default",
    "SF", "SF_Default", "SF_Measured",
    "Area_Sym_Measured",
    "ASL", "ASL_Default", "ASL_Measured",
    "AMG", "AMG_Default", "AMG_Measured",
    "ASF", "ASF_Default", "ASF_Measured",
    "Area_Asym_Measured",
    "TND_Offshore_Low", "TND_Offshore_Medium", "TND_Offshore_High",
    "TND_Inshore_Low", "TND_Inshore_Medium", "TND_Inshore_High",
    "TN_Offshore_Low", "TN_Offshore_Medium", "TN_Offshore_High",
    "TN_Inshore_Low", "TN_Inshore_Medium", "TN_Inshore_High",
    "FinRating Aikaa matkalle ToD", "", "", "",
    "C_TYPE",
    "FIN_FinRating_TOT", "FIN_FinRating_H_TOT", "FIN_FinRating_L_TOT",
    "CDL",
    "FIN_FinRating_TOD", "FIN_FinRating_H_TOD", "FIN_FinRating_L_TOD",
    "SAILNUMB", "NAME",
]

assert len(HEADER) == 106, f"Header has {len(HEADER)} columns, expected 106"


# --- Helpers -----------------------------------------------------------------

def fmt(value):
    """Format a numeric value as a decimal-comma string, or '' for None."""
    if value is None:
        return ""
    if isinstance(value, float):
        return f"{value}".replace(".", ",")
    if isinstance(value, int):
        return str(value)
    return str(value).replace(".", ",")


def fmt_dot(value):
    """Dot-decimal string for the columns the frontend parses with Number()."""
    return "" if value is None else str(value)


def fetch_orc_data():
    """Return boat dicts for all families from the ORC API, or the local fallback."""
    api_key = os.environ.get("ORC_API_KEY", "").strip()

    if not api_key:
        print(
            f"ORC_API_KEY not set — loading fallback from {EXAMPLE_JSON} (ORC family only)",
            file=sys.stderr,
        )
        with open(EXAMPLE_JSON, encoding="utf-8-sig") as f:
            data = json.load(f)
        boats = data if isinstance(data, list) else data.get("rms", [])
        print(f"  {len(boats)} certificate(s) loaded.")
        return boats

    boats = []
    for family in FAMILIES:
        url = ORC_API_URL.format(key=api_key, family=family, year=VPP_YEAR)
        print(f"Fetching family {family} (year={VPP_YEAR})…")
        response = requests.get(url, timeout=60)
        response.raise_for_status()
        data = response.json()
        family_boats = data if isinstance(data, list) else data.get("rms", [])
        print(f"  {len(family_boats)} {family} certificate(s) loaded.")
        boats.extend(family_boats)
    return boats


def load_finnish_class_index():
    """Return a dict keyed by BIN (lowercase) → boat dict from FinnishClass.json."""
    with open(FINNISH_CLASS_JSON, encoding="utf-8-sig") as f:
        data = json.load(f)
    return {b["BIN"].lower(): b for b in data.get("rms", [])}


def orc_boat_to_row(boat):
    """Convert one ORC JSON boat dict to a 106-element list matching HEADER."""
    # Individual certificate JSON does not carry detailed sail dimensions
    # (P, E, IG, J, HB, MGT, etc.) — those are class-level data not in DownRMS.
    # Those columns are left empty, matching the existing frmerge.csv behaviour.
    row = [""] * 106

    # col 0  — Data File (RefNo acts as the unique file identifier)
    row[0] = boat.get("RefNo") or boat.get("BIN") or ""

    # col 1  — TMF_Offshore
    row[1] = fmt(boat.get("TMF_Offshore"))

    # col 2  — Class
    row[2] = boat.get("Class") or ""

    # col 3  — Designer
    row[3] = boat.get("Designer") or ""

    # col 4  — Builder
    row[4] = boat.get("Builder") or ""

    # col 5  — Series Date (Age_Year → "01/01/YYYY")
    age = boat.get("Age_Year")
    row[5] = f"01/01/{age}" if age else ""

    # col 6  — LOA
    row[6] = fmt(boat.get("LOA"))

    # col 7  — LWL (IMSL is the ORC field for waterline length)
    row[7] = fmt(boat.get("IMSL"))

    # col 8  — MB (beam)
    row[8] = fmt(boat.get("MB"))

    # col 9  — Draft
    row[9] = fmt(boat.get("Draft"))

    # col 10 — Displacement (measurement displacement)
    row[10] = fmt(boat.get("Dspl_Measurement"))

    # col 11 — Crew Weight
    row[11] = fmt(boat.get("CrewWT"))

    # col 12 — Wetted Area
    row[12] = fmt(boat.get("WSS"))

    # cols 13–17: Propeller fields + PRD (not in cert JSON, leave empty)

    # cols 18–79: sail dimensions — not in cert JSON, left empty

    # cols 80–91: TND / TN values
    row[80] = fmt(boat.get("TND_Offshore_Low"))
    row[81] = fmt(boat.get("TND_Offshore_Medium"))
    row[82] = fmt(boat.get("TND_Offshore_High"))
    row[83] = fmt(boat.get("TND_Inshore_Low"))
    row[84] = fmt(boat.get("TND_Inshore_Medium"))
    row[85] = fmt(boat.get("TND_Inshore_High"))
    row[86] = fmt(boat.get("TN_Offshore_Low"))
    row[87] = fmt(boat.get("TN_Offshore_Medium"))
    row[88] = fmt(boat.get("TN_Offshore_High"))
    row[89] = fmt(boat.get("TN_Inshore_Low"))
    row[90] = fmt(boat.get("TN_Inshore_Medium"))
    row[91] = fmt(boat.get("TN_Inshore_High"))

    # col 92 — FinRating Aikaa matkalle ToD (OSN)
    row[92] = fmt(boat.get("OSN"))

    # cols 93–95: empty blank columns

    # col 96 — C_TYPE
    row[96] = boat.get("C_Type") or ""

    # col 97 — FIN_FinRating_TOT
    row[97] = fmt_dot(boat.get("FIN_FinRating_TOT"))

    # col 98 — FIN_FinRating_H_TOT
    row[98] = fmt_dot(boat.get("FIN_FinRating_H_TOT"))

    # col 99 — FIN_FinRating_L_TOT
    row[99] = fmt_dot(boat.get("FIN_FinRating_L_TOT"))

    # col 100 — CDL
    row[100] = fmt_dot(boat.get("CDL"))

    # col 101 — FIN_FinRating_TOD
    row[101] = fmt_dot(boat.get("FIN_FinRating_TOD"))

    # col 102 — FIN_FinRating_H_TOD
    row[102] = fmt_dot(boat.get("FIN_FinRating_H_TOD"))

    # col 103 — FIN_FinRating_L_TOD
    row[103] = fmt_dot(boat.get("FIN_FinRating_L_TOD"))

    # col 104 — SAILNUMB
    row[104] = boat.get("SailNo") or ""

    # col 105 — NAME
    row[105] = boat.get("YachtName") or ""

    return row


def read_table_rows(class_index):
    """
    Read tabledata/FIN_table.csv and return 106-column rows.

    FIN_table.csv has 93 columns (through 'FinRating Aikaa matkalle ToD').
    Columns 96–103 (C_TYPE, FinRating values, CDL) are looked up from
    FinnishClass.json using the BIN derived from the 'Data File' column
    (strip the '.dxt' suffix).  Columns 104–105 (SAILNUMB, NAME) are empty
    for class-level table boats.
    """
    rows = []
    missing = 0
    with open(FIN_TABLE_CSV, encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f, delimiter=";")
        next(reader)  # skip header
        for src in reader:
            if not any(cell.strip() for cell in src):
                continue

            # Pad/trim to 106 columns
            row = (src + [""] * 106)[:106]

            # Derive BIN from Data File column (strip '.dxt')
            data_file = src[0].strip()
            bin_key = data_file.lower().removesuffix(".dxt")

            cls = class_index.get(bin_key)
            if cls:
                row[96] = "TABLE"
                row[97] = fmt_dot(cls.get("FIN_FinRating_TOT"))
                row[98] = fmt_dot(cls.get("FIN_FinRating_H_TOT"))
                row[99] = fmt_dot(cls.get("FIN_FinRating_L_TOT"))
                row[100] = fmt_dot(cls.get("CDL"))
                row[101] = fmt_dot(cls.get("FIN_FinRating_TOD"))
                row[102] = fmt_dot(cls.get("FIN_FinRating_H_TOD"))
                row[103] = fmt_dot(cls.get("FIN_FinRating_L_TOD"))
                row[104] = ""   # TABLE boats have no individual sail number
                row[105] = ""   # TABLE boats have no individual name
            else:
                # Class not in FinnishClass.json — keep whatever was in cols 96+
                # (they'll be empty since FIN_table.csv only has 93 cols)
                row[96] = "TABLE"
                missing += 1

            rows.append(row)

    if missing:
        print(
            f"  Warning: {missing} TABLE boat(s) had no match in FinnishClass.json "
            f"— FinRating values left empty for those rows.",
            file=sys.stderr,
        )
    print(f"  {len(rows)} TABLE boat(s) loaded from {FIN_TABLE_CSV.name}.")
    return rows


def write_csv(orc_rows, table_rows):
    """Write the merged frmerge.csv."""
    with open(OUTPUT_CSV, "w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, delimiter=";", quoting=csv.QUOTE_MINIMAL)
        writer.writerow(HEADER)
        for row in orc_rows:
            writer.writerow(row)
        for row in table_rows:
            writer.writerow(row)
    total = len(orc_rows) + len(table_rows)
    print(
        f"Wrote {total} rows "
        f"({len(orc_rows)} ORC + {len(table_rows)} TABLE) → {OUTPUT_CSV}"
    )


# --- Main --------------------------------------------------------------------

def main():
    orc_boats = fetch_orc_data()
    orc_rows = [orc_boat_to_row(b) for b in orc_boats]
    class_index = load_finnish_class_index()
    table_rows = read_table_rows(class_index)
    write_csv(orc_rows, table_rows)


if __name__ == "__main__":
    main()
