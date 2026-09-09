"""Generate pre-Qin polity reign ranges from CText's Shiji annual tables."""

from __future__ import annotations

import argparse
import csv
import re
from collections import defaultdict
from html.parser import HTMLParser
from pathlib import Path


FIELDS = [
    "id", "dynasty", "polity", "ruler", "record_type", "era_name", "era_aliases",
    "qualifier_aliases", "start_year", "end_year", "start_era_year", "end_era_year",
    "start_chinese_date", "end_chinese_date", "start_jdn", "end_jdn", "calendar_system",
    "source_id", "certainty", "notes",
]
TWELVE_STATES = ["鲁", "齐", "晋", "秦", "楚", "宋", "卫", "陈", "蔡", "曹", "郑", "燕", "吴"]
SIX_STATES = ["周", "秦", "魏", "韩", "赵", "楚", "燕", "齐"]
STATE_START = {"魏": -424, "韩": -424, "赵": -457}
STATE_END = {"秦": -221}
NUMERAL = "元〇零一二三四五六七八九十百廿卄卅卌"
NUMBER_PATTERN = r"(?:元|[一二三四五六七八九]?百(?:零?[一二三四五六七八九])?(?:十[一二三四五六七八九]?)?|[二三四五六七八九]?十[一二三四五六七八九]?|[廿卄卅卌][一二三四五六七八九]?|[一二三四五六七八九])"
MANUAL = {
    ("晋", -739): ("晋孝侯", 1),
    ("晋", -678): ("晋武公称", 38),
    ("楚", -740): ("楚武王", 1),
    ("卫", -686): ("卫惠公朔", 14),
    ("秦", -324): ("秦惠文王（后元）", 1),
    ("秦", -249): ("秦庄襄王", 1),
}
EXTRA_ALIASES = {
    "秦昭襄王": {"昭襄王", "秦昭王", "昭王"},
    "始皇帝": {"秦始皇", "始皇", "秦始皇帝", "秦王政"},
    "秦惠文王（后元）": {"秦惠文王后元", "惠文王后元"},
}


class TableParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.stack: list[dict] = []
        self.tables: list[list[list[str]]] = []

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag == "table":
            self.stack.append({"rows": [], "row": None, "cell": None})
        elif self.stack and tag == "tr":
            self.stack[-1]["row"] = []
        elif self.stack and tag in {"th", "td"}:
            table = self.stack[-1]
            table["row"] = table["row"] if table["row"] is not None else []
            table["cell"] = []
        elif self.stack and tag == "br" and self.stack[-1]["cell"] is not None:
            self.stack[-1]["cell"].append(" ")

    def handle_data(self, data: str) -> None:
        if self.stack and self.stack[-1]["cell"] is not None:
            self.stack[-1]["cell"].append(data)

    def handle_endtag(self, tag: str) -> None:
        if not self.stack:
            return
        table = self.stack[-1]
        if tag in {"th", "td"} and table["cell"] is not None:
            table["row"].append(" ".join("".join(table["cell"]).split()))
            table["cell"] = None
        elif tag == "tr" and table["row"] is not None:
            table["rows"].append(table["row"])
            table["row"] = None
        elif tag == "table":
            if table["row"]:
                table["rows"].append(table["row"])
            self.tables.append(self.stack.pop()["rows"])


def annual_table(path: Path) -> list[list[str]]:
    parser = TableParser()
    parser.feed(path.read_text(encoding="utf-8"))
    return max(parser.tables, key=len)


def chinese_number(text: str) -> int:
    digits = {"零": 0, "〇": 0, "一": 1, "二": 2, "三": 3, "四": 4, "五": 5,
              "六": 6, "七": 7, "八": 8, "九": 9}
    text = text.replace("卄", "廿").replace("廿", "二十").replace("卅", "三十").replace("卌", "四十")
    if text == "元":
        return 1
    if "百" in text:
        left, right = text.split("百", 1)
        return digits.get(left, 1) * 100 + (chinese_number(right) if right else 0)
    if "十" in text:
        left, right = text.split("十", 1)
        return digits.get(left, 1) * 10 + (digits[right] if right else 0)
    return int("".join(str(digits[char]) for char in text))


def first_ordinal(cell: str) -> int | None:
    match = re.match(rf"^({NUMBER_PATTERN})(?![{NUMERAL}月日])", cell)
    return chinese_number(match.group(1)) if match else None


def transition(state: str, year: int, cell: str, current: str | None) -> tuple[str, int] | None:
    if (state, year) in MANUAL:
        return MANUAL[(state, year)]
    if "元年" in cell and first_ordinal(cell) is None:
        before = cell.split("元年", 1)[0].rstrip(" 。；;")
        name = re.split(r"[。；;]", before)[-1].strip(" 。")
        if name.endswith("后"):
            name = f"{name[:-1]}（后元）"
        if name.endswith("立"):
            name = name[:-1]
        return (name, 1) if name else None
    if current is None:
        match = re.match(rf"^(.+?)({NUMBER_PATTERN})年", cell)
        if match:
            return match.group(1).strip(), chinese_number(match.group(2))
    return None


def aliases(state: str, ruler: str) -> list[str]:
    full = ruler if ruler.startswith(state) else state + ruler
    values = set(EXTRA_ALIASES.get(ruler, EXTRA_ALIASES.get(full, set())))
    if full != ruler:
        values.add(ruler)
    plain = full.replace("（后元）", "后元")
    if plain.startswith(state) and len(plain) > len(state):
        values.add(plain[len(state):])
    title = re.match(rf"^({state}.{{1,4}}(?:公|王|侯|伯|子))[^（]", plain)
    if title and len(title.group(1)) > len(state) + 1:
        values.update({title.group(1), title.group(1)[len(state):]})
    values.discard(full)
    return sorted(values)


def generate(twelve_path: Path, six_path: Path, output_path: Path) -> int:
    cells: dict[str, list[tuple[int, str]]] = defaultdict(list)

    twelve = annual_table(twelve_path)
    headers = twelve[0]
    for row in twelve[1:]:
        year = -int(row[0])
        for state in TWELVE_STATES:
            cells[state].append((year, row[headers.index(state)].strip()))

    six = annual_table(six_path)
    for row in six[1:]:
        row += [""] * (9 - len(row))
        year = -int(row[0].replace("公元前", ""))
        for index, state in enumerate(SIX_STATES, 1):
            if state == "周":
                continue
            cells[state].append((year, row[index].strip()))

    records = []
    for state, annual in cells.items():
        current = None
        start_year = start_ordinal = last_year = None

        def close(end_year: int | None) -> None:
            if current is None or end_year is None:
                return
            limit = STATE_END.get(state)
            if limit is not None:
                end_year = min(end_year, limit)
            if end_year < start_year:
                return
            end_ordinal = start_ordinal + end_year - start_year
            record_state = "代" if current.startswith("代王") else state
            record_aliases = aliases(record_state, current)
            record_ruler = current if current.startswith(record_state) else record_state + current
            qualifiers = sorted({record_state, record_ruler, *record_aliases})
            records.append({
                "id": f"shiji_{state}_{abs(start_year)}_{len(records) + 1}",
                "dynasty": "周", "polity": record_state, "ruler": record_ruler,
                "record_type": "ruler", "era_name": "（无年号）",
                "era_aliases": ";".join(record_aliases),
                "qualifier_aliases": ";".join(qualifiers),
                "start_year": start_year, "end_year": end_year,
                "start_era_year": start_ordinal, "end_era_year": end_ordinal,
                "start_chinese_date": "", "end_chinese_date": "", "start_jdn": "", "end_jdn": "",
                "calendar_system": "", "source_id": "ctext_shiji_tables", "certainty": "shiji-table",
                "notes": "据《史记》年表逐年纪年生成；同年更替和异文以原表为准",
            })

        for year, cell in sorted(annual):
            if state in STATE_START and year < STATE_START[state]:
                continue
            if state in STATE_END and year > STATE_END[state]:
                break
            change = transition(state, year, cell, current) if cell else None
            if change:
                if current is not None:
                    close(year - 1)
                current, start_ordinal = change
                start_year = last_year = year
            elif current is not None and cell:
                last_year = year
        close(last_year)

    records.sort(key=lambda row: (int(row["start_year"]), row["polity"], row["id"]))
    checked_ordinals = 0
    annual_lookup = {(state, year): cell for state, annual in cells.items() for year, cell in annual}
    for row in records:
        source_state = row["id"].split("_")[1]
        start_year = int(row["start_year"])
        for year in range(start_year, int(row["end_year"]) + 1):
            observed = first_ordinal(annual_lookup.get((source_state, year), ""))
            if observed is None:
                continue
            expected = int(row["start_era_year"]) + year - start_year
            if observed != expected:
                raise RuntimeError(
                    f"《史记》年表序数解析失败：{source_state}{year}年，预期{expected}，读到{observed}"
                )
            checked_ordinals += 1
    if checked_ordinals < 5000:
        raise RuntimeError("《史记》年表可核对的逐年序数异常不足。")

    anchors = {
        ("鲁", "鲁隐公息姑", -722, 1),
        ("齐", "齐桓公小白", -685, 1),
        ("秦", "秦穆公任好", -659, 1),
        ("魏", "魏文侯斯", -424, 1),
        ("秦", "秦始皇帝", -246, 1),
    }
    actual = {(row["polity"], row["ruler"], row["start_year"], row["start_era_year"]) for row in records}
    if not anchors <= actual:
        raise RuntimeError(f"《史记》年表列序或关键锚点解析失败：{sorted(anchors - actual)}")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(records)
    return len(records)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("twelve_lords", type=Path)
    parser.add_argument("six_states", type=Path)
    parser.add_argument("--output", type=Path, default=Path("data/preqin_polities.csv"))
    args = parser.parse_args()
    print(f"generated {generate(args.twelve_lords, args.six_states, args.output)} pre-Qin reign records")


if __name__ == "__main__":
    main()
