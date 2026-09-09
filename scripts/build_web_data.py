"""Build the compact, static data bundle used by GitHub Pages."""

from __future__ import annotations

import csv
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
ERA_FIELDS = [
    "id", "dynasty", "polity", "ruler", "record_type", "era_name",
    "era_aliases", "qualifier_aliases", "start_year", "end_year",
    "start_era_year", "end_era_year", "source_id", "certainty", "notes",
]
MONTH_FIELDS = [
    "chronology_id", "era_year", "month_number", "month_name", "leap_type",
    "first_jdn", "last_jdn", "start_from",
]


def rows(path: Path, fields: list[str]) -> list[list[object]]:
    integer_fields = {
        "start_year", "end_year", "start_era_year", "end_era_year", "era_year",
        "month_number", "leap_type", "first_jdn", "last_jdn", "start_from",
    }
    list_fields = {"era_aliases", "qualifier_aliases"}
    with path.open(encoding="utf-8-sig", newline="") as file:
        output = []
        for row in csv.DictReader(file):
            output.append([
                int(row[field]) if field in integer_fields
                else list(filter(None, row[field].split(";"))) if field in list_fields
                else row[field]
                for field in fields
            ])
        return output


def main() -> None:
    eras = []
    for name in ("eras.csv", "chronology_supplements.csv", "preqin_polities.csv"):
        eras.extend(rows(ROOT / "data" / name, ERA_FIELDS))
    with (ROOT / "data" / "traditional_simplified.csv").open(encoding="utf-8-sig", newline="") as file:
        normalization = {row["traditional"]: row["simplified"] for row in csv.DictReader(file)}
    payload = {
        "eraFields": ERA_FIELDS,
        "eras": eras,
        "monthFields": MONTH_FIELDS,
        "months": rows(ROOT / "data" / "months.csv", MONTH_FIELDS),
        "normalization": normalization,
    }
    output = ROOT / "docs" / "data.json"
    output.parent.mkdir(exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"generated {len(eras)} eras and {len(payload['months'])} months: {output}")


if __name__ == "__main__":
    main()
