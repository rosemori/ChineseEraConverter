"""Generate the year-level CSV from the DDBC Chinese calendar SQL dump."""

from __future__ import annotations

import argparse
import ast
import csv
import re
from collections import defaultdict
from pathlib import Path


FIELDS = [
    "id", "dynasty", "polity", "ruler", "record_type", "era_name", "era_aliases",
    "qualifier_aliases", "start_year", "end_year", "start_era_year",
    "end_era_year", "start_chinese_date", "end_chinese_date", "start_jdn",
    "end_jdn", "calendar_system", "source_id", "certainty", "notes",
]
MONTH_FIELDS = [
    "id", "chronology_id", "era_year", "month_number", "month_name",
    "leap_type", "first_jdn", "last_jdn", "year_ganzhi", "start_from",
    "eclipse", "source_id",
]
TABLES = {"t_dynasty_names", "t_emperor", "t_emperor_names", "t_era", "t_era_names", "t_month"}
MANUAL_T2S = {"乾": "乾", "祐": "佑", "○": "〇", "兩": "两"}

# Corrections to individual DDBC month records whose first/last JDN are
# inconsistent with start_from and with the neighbouring months (checked
# against the same month in parallel regimes). Keyed by t_month id;
# values replace (first_jdn, last_jdn). Without these, two residual
# months are dropped by the day-ordinal filter below and era start
# years/JDNs derived from them are wrong.
MONTH_JDN_CORRECTIONS = {
    # Liao Tianzan 1, month 2 from day 22: source first_jdn 2057800 is
    # 100 days early (Shence 7 month 2 day 21 is JDN 2057899, month 3
    # begins 2057908); it also made the era start year 921 instead of 922.
    23237: (2057900, 2057907),
    # Northern Song Shaosheng 1, month 4 from day 12: source spans the
    # new-moon day to the era-change day; the month has 29 days and the
    # leap month begins at JDN 2120778.
    28321: (2120760, 2120777),
    # Jin Tianhui 1, month 9 from day 16: source first_jdn is the
    # new-moon day (2131498), not day 16.
    29472: (2131513, 2131526),
    # Southern Liang Tianzheng 1, month 5: source last_jdn truncates the
    # 29-day month by 10 days (parallel regimes end it at 1922863).
    17811: (1922835, 1922863),
    # Liao Taizu 7, month 1: source last_jdn truncates the 30-day month
    # by 10 days (parallel regimes end it at 2054600).
    52709: (2054571, 2054600),
}
# Era ids whose records the corrections above affect, for the notes field.
CORRECTED_ERA_IDS = {523, 491, 547, 1278, 815}


def read_tables(path: Path) -> dict[str, list[tuple]]:
    tables: dict[str, list[tuple]] = defaultdict(list)
    pattern = re.compile(r"INSERT INTO `([^`]+)` VALUES (.*);\n?$")
    with path.open(encoding="utf-8") as file:
        for line in file:
            match = pattern.match(line)
            if match and match.group(1) in TABLES:
                tables[match.group(1)].extend(ast.literal_eval("[" + match.group(2).replace("NULL", "None") + "]"))
    missing = TABLES - tables.keys()
    if missing:
        raise RuntimeError(f"SQL 缺少数据表：{', '.join(sorted(missing))}")
    return tables


def read_t2s(path: Path) -> dict[str, str]:
    mapping = {}
    with path.open(encoding="utf-8") as file:
        for line in file:
            if line.startswith("#") or "\t" not in line:
                continue
            traditional, choices = line.rstrip().split("\t", 1)
            targets = choices.split()
            if targets:
                mapping[traditional] = targets[0]
    mapping.update(MANUAL_T2S)
    return mapping


def simplify(text: str, mapping: dict[str, str]) -> str:
    return "".join(mapping.get(char, char) for char in text)


def historical_gregorian_year(jdn: int) -> int:
    """Convert JDN to a proleptic Gregorian year, expressed without year zero."""
    a = jdn + 32044
    b = (4 * a + 3) // 146097
    c = a - (146097 * b) // 4
    d = (4 * c + 3) // 1461
    e = c - (1461 * d) // 4
    m = (5 * e + 2) // 153
    astronomical_year = 100 * b + d - 4800 + m // 10
    return astronomical_year if astronomical_year > 0 else astronomical_year - 1


def historical_year_add(year: int, offset: int) -> int:
    result = year + offset
    return result + 1 if year < 0 <= result else result


def conventional_start_year(era_months: list[tuple], first: tuple) -> int:
    """Use the civil year containing 正月 when an era-year begins in autumn."""
    first_era_year = first[1]
    first_month = first[2]
    for month in sorted((row for row in era_months if row[1] == first_era_year), key=lambda row: row[6]):
        if month[2] < first_month:
            return historical_gregorian_year(month[6])
    return historical_gregorian_year(first[6])


def chinese_date(month: tuple, end: bool = False) -> str:
    _, year, _, month_name, _, _, first, last, _, start_from, _, _ = month
    day = start_from + (last - first if end else 0)
    return f"{year}年{month_name}月{day}日"


def ranked_names(rows: list[tuple]) -> dict[int, list[str]]:
    names: dict[int, list[tuple[int, str]]] = defaultdict(list)
    for entity_id, name, ranking, language_id in rows:
        if language_id == 1:
            names[entity_id].append((ranking, name))
    return {entity_id: [name for _, name in sorted(values)] for entity_id, values in names.items()}


def broad_polity_alias(name: str) -> str:
    return name[1:] if len(name) > 1 and name[0] in "東西南北前後" else ""


def month_segments(rows: list[tuple]) -> list[list[tuple]]:
    """Split the one DDBC record whose ordinal years reset from 37 to 1."""
    segments: list[list[tuple]] = [[]]
    for month in sorted(rows, key=lambda row: row[6]):
        if segments[-1] and month[1] < segments[-1][-1][1]:
            segments.append([])
        segments[-1].append(month)
    return segments


def generate(
    sql_path: Path,
    opencc_path: Path,
    output_path: Path,
    mapping_path: Path,
    months_path: Path | None = None,
) -> int:
    tables = read_tables(sql_path)
    t2s = read_t2s(opencc_path)
    dynasty_names = ranked_names(tables["t_dynasty_names"])
    emperor_names = ranked_names(tables["t_emperor_names"])
    era_names = ranked_names(tables["t_era_names"])
    emperor_dynasty = dict(tables["t_emperor"])
    era_emperor = dict(tables["t_era"])
    months: dict[int, list[tuple]] = defaultdict(list)
    for month in tables["t_month"]:
        if month[10] == "S":
            if month[0] in MONTH_JDN_CORRECTIONS:
                first_jdn, last_jdn = MONTH_JDN_CORRECTIONS[month[0]]
                month = month[:6] + (first_jdn, last_jdn) + month[8:]
            months[month[5]].append(month)

    records = []
    for era_id, all_era_months in months.items():
        if era_id not in era_names or era_id not in era_emperor:
            continue
        emperor_id = era_emperor[era_id]
        dynasty_id = emperor_dynasty[emperor_id]
        if dynasty_id not in dynasty_names or emperor_id not in emperor_names:
            continue
        polity_source = dynasty_names[dynasty_id][0]
        ruler_source = emperor_names[emperor_id][0]
        era_source = era_names[era_id][0]
        polity = simplify(polity_source, t2s)
        if polity == "民国":
            continue
        ruler = simplify(ruler_source, t2s)
        era_name = simplify(era_source, t2s)

        alternate_eras = {simplify(name, t2s) for name in era_names[era_id][1:]}
        alternate_eras.update(name for name in era_names[era_id] if name != era_name)
        if polity == "秦" and ruler == "始皇帝" and era_name == "（无年号）":
            alternate_eras.update({"秦始皇", "始皇", "秦王政"})
        qualifiers = set(dynasty_names[dynasty_id] + emperor_names[emperor_id])
        qualifiers.update({polity, ruler, polity + ruler})
        broad = broad_polity_alias(polity)
        if broad:
            qualifiers.update({broad, broad + ruler})

        segments = month_segments(all_era_months)
        for segment_number, era_months in enumerate(segments, 1):
            first = era_months[0]
            last = era_months[-1]
            start_year = conventional_start_year(era_months, first)
            suffix = f"_{segment_number}" if len(segments) > 1 else ""
            records.append({
                "id": f"ddbc_{era_id}{suffix}",
                "dynasty": polity,
                "polity": polity,
                "ruler": ruler,
                "record_type": "ruler" if era_name == "（无年号）" else "era",
                "era_name": era_name,
                "era_aliases": ";".join(sorted(alternate_eras)),
                "qualifier_aliases": ";".join(sorted(qualifiers)),
                "start_year": start_year,
                "end_year": historical_year_add(start_year, last[1] - first[1]),
                "start_era_year": first[1],
                "end_era_year": last[1],
                "start_chinese_date": chinese_date(first),
                "end_chinese_date": chinese_date(last, end=True),
                "start_jdn": first[6],
                "end_jdn": last[7],
                "calendar_system": "",
                "source_id": "ddbc_time_2012_02",
                "certainty": "DDBC-S",
                "notes": "；".join(filter(None, [
                    "同一来源记录发生纪年序数重置，已分段" if len(segments) > 1 else "",
                    "源数据月记录 JDN 已校正，见 import_ddbc.py" if era_id in CORRECTED_ERA_IDS else "",
                ])),
            })

    records.sort(key=lambda row: (int(row["start_jdn"]), row["id"]))
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(records)

    if months_path is not None:
        valid_ids = {row["id"] for row in records}
        month_records = []
        for era_id, all_era_months in months.items():
            segments = month_segments(all_era_months)
            for segment_number, era_months in enumerate(segments, 1):
                suffix = f"_{segment_number}" if len(segments) > 1 else ""
                chronology_id = f"ddbc_{era_id}{suffix}"
                if chronology_id not in valid_ids:
                    continue
                for month in era_months:
                    if month[9] + month[7] - month[6] > 30:
                        continue
                    month_records.append({
                        "id": f"ddbc_month_{month[0]}",
                        "chronology_id": chronology_id,
                        "era_year": month[1],
                        "month_number": month[2],
                        "month_name": simplify(month[3], t2s),
                        "leap_type": month[4],
                        "first_jdn": month[6],
                        "last_jdn": month[7],
                        "year_ganzhi": simplify(month[8], t2s),
                        "start_from": month[9],
                        "eclipse": month[11],
                        "source_id": "ddbc_time_2012_02",
                    })
        month_records.sort(key=lambda row: (int(row["first_jdn"]), row["id"]))
        months_path.parent.mkdir(parents=True, exist_ok=True)
        with months_path.open("w", encoding="utf-8", newline="") as file:
            writer = csv.DictWriter(file, fieldnames=MONTH_FIELDS)
            writer.writeheader()
            writer.writerows(month_records)

    used_characters = set("".join(str(value) for row in records for value in row.values()))
    with mapping_path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(["traditional", "simplified"])
        writer.writerows(sorted((source, target) for source, target in t2s.items() if source in used_characters))
    return len(records)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("sql", type=Path)
    parser.add_argument("opencc", type=Path)
    parser.add_argument("--output", type=Path, default=Path("data/eras.csv"))
    parser.add_argument("--months", type=Path, default=Path("data/months.csv"))
    parser.add_argument("--mapping", type=Path, default=Path("data/traditional_simplified.csv"))
    args = parser.parse_args()
    count = generate(args.sql, args.opencc, args.output, args.mapping, args.months)
    print(f"generated {count} era records")


if __name__ == "__main__":
    main()
