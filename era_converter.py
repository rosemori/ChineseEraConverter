"""Chinese historical chronology conversion backed by editable CSV files."""

from __future__ import annotations

import csv
import re
import unicodedata
from dataclasses import asdict, dataclass
from pathlib import Path


DATA_DIR = Path(__file__).with_name("data")
DATA_FILE = DATA_DIR / "eras.csv"
SUPPLEMENT_FILE = DATA_DIR / "chronology_supplements.csv"
PREQIN_FILE = DATA_DIR / "preqin_polities.csv"
MONTHS_FILE = DATA_DIR / "months.csv"
T2S_FILE = DATA_DIR / "traditional_simplified.csv"
SOURCES_FILE = DATA_DIR / "sources.csv"


def _normalization_table() -> dict[str, str]:
    mapping = {
        "漢": "汉",
        "晉": "晋",
        "遼": "辽",
        "國": "国",
        "貞": "贞",
        "觀": "观",
        "慶": "庆",
        "紹": "绍",
        "興": "兴",
        "豐": "丰",
        "緒": "绪",
        "祐": "佑",
        "萬": "万",
        "曆": "历",
        "統": "统",
        "順": "顺",
        "顏": "颜",
        "劉": "刘",
        "趙": "赵",
        "兩": "两",
        "○": "〇",
    }
    if T2S_FILE.exists():
        with T2S_FILE.open(encoding="utf-8", newline="") as file:
            mapping.update({row["traditional"]: row["simplified"] for row in csv.DictReader(file)})
    return mapping


_CHAR_NORMALIZATION = str.maketrans(_normalization_table())
_DIGITS = {"零": 0, "〇": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4,
           "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
_UNITS = {"十": 10, "百": 100, "千": 1000}
_YEAR_RE = re.compile(r"(元|[0-9零〇一二两三四五六七八九十百千廿卄卅卌]+)年")
_GANZHI = tuple(
    "甲乙丙丁戊己庚辛壬癸"[index % 10] + "子丑寅卯辰巳午未申酉戌亥"[index % 12]
    for index in range(60)
)
_CALENDAR_LABELS = {"gregorian": "推算格里高利历", "julian": "推算儒略历"}
_CERTAINTY_LABELS = {
    "DDBC-S": "历法数据库记录",
    "approximate-framework": "约略年代框架",
    "proposed-xszz": "拟定年代（有学术争议）",
    "table-range": "帝王年表换算",
    "formula": "纪年公式",
    "shiji-table": "《史记》年表",
}


class ConversionError(ValueError):
    """A user-facing parse or lookup error."""


@dataclass(frozen=True)
class Era:
    id: str
    dynasty: str
    polity: str
    ruler: str
    record_type: str
    era_name: str
    era_aliases: tuple[str, ...]
    qualifier_aliases: tuple[str, ...]
    start_year: int
    end_year: int
    start_era_year: int
    end_era_year: int
    start_chinese_date: str
    end_chinese_date: str
    start_jdn: str
    end_jdn: str
    calendar_system: str
    source_id: str
    certainty: str
    notes: str

    @property
    def all_era_names(self) -> tuple[str, ...]:
        return (self.era_name, *self.era_aliases)

    @property
    def max_era_year(self) -> int:
        return self.end_era_year


@dataclass(frozen=True)
class Month:
    id: str
    chronology_id: str
    era_year: int
    month_number: int
    month_name: str
    leap_type: int
    first_jdn: int
    last_jdn: int
    year_ganzhi: str
    start_from: int
    eclipse: int
    source_id: str

    @property
    def last_day(self) -> int:
        return self.start_from + self.last_jdn - self.first_jdn


@dataclass(frozen=True)
class WesternDate:
    year: int
    month: int | None = None
    day: int | None = None


def normalize(text: str) -> str:
    return re.sub(r"[\s，,。．.]", "", unicodedata.normalize("NFKC", text).translate(_CHAR_NORMALIZATION))


def chinese_number(text: str) -> int:
    """Parse era-year forms such as 元、二十三、廿三、卅 and 一百零三."""
    value = normalize(text)
    if value == "元":
        return 1
    if value.isdigit():
        number = int(value)
        if number < 1:
            raise ConversionError("年号年数必须大于零。")
        return number

    value = value.replace("卄", "廿")
    shorthand = {"廿": "二十", "卅": "三十", "卌": "四十"}
    if value[:1] in shorthand:
        value = shorthand[value[0]] + value[1:]
    if not value or any(char not in _DIGITS and char not in _UNITS for char in value):
        raise ConversionError(f"无法识别中文数字：{text}")

    if not any(char in _UNITS for char in value):
        number = int("".join(str(_DIGITS[char]) for char in value))
    else:
        number = 0
        pending = 0
        for char in value:
            if char in _DIGITS:
                pending = _DIGITS[char]
            else:
                number += (pending or 1) * _UNITS[char]
                pending = 0
        number += pending
    if number < 1:
        raise ConversionError("年号年数必须大于零。")
    return number


def historical_year_add(year: int, offset: int) -> int:
    """Add years in BCE/CE numbering, which has no year zero."""
    result = year + offset
    return result + 1 if year < 0 <= result else result


def historical_year_distance(start: int, end: int) -> int:
    distance = end - start
    return distance - 1 if start < 0 < end else distance


def format_western_year(year: int) -> str:
    return f"公元前{-year}年" if year < 0 else f"公元{year}年"


def format_western_date(date: WesternDate) -> str:
    label = format_western_year(date.year)
    return label if date.month is None else f"{label}{date.month}月{date.day}日"


def _astronomical_year(year: int) -> int:
    return year if year > 0 else year + 1


def _historical_year(year: int) -> int:
    return year if year > 0 else year - 1


def date_to_jdn(date: WesternDate, calendar: str = "gregorian") -> int:
    """Convert a BCE/CE civil date (without year zero) to an integer JDN."""
    if date.month is None or date.day is None:
        raise ConversionError("日期必须包含月和日。")
    if date.year == 0 or not 1 <= date.month <= 12 or not 1 <= date.day <= 31:
        raise ConversionError("公元日期无效。")
    year = _astronomical_year(date.year)
    a = (14 - date.month) // 12
    y = year + 4800 - a
    m = date.month + 12 * a - 3
    if calendar == "gregorian":
        jdn = date.day + (153 * m + 2) // 5 + 365 * y + y // 4 - y // 100 + y // 400 - 32045
    elif calendar == "julian":
        jdn = date.day + (153 * m + 2) // 5 + 365 * y + y // 4 - 32083
    else:
        raise ConversionError("未知西历类型。")
    if jdn_to_date(jdn, calendar) != date:
        raise ConversionError("公元日期无效。")
    return jdn


def jdn_to_date(jdn: int, calendar: str = "gregorian") -> WesternDate:
    if calendar == "gregorian":
        a = jdn + 32044
        b = (4 * a + 3) // 146097
        c = a - (146097 * b) // 4
        d = (4 * c + 3) // 1461
        e = c - (1461 * d) // 4
        m = (5 * e + 2) // 153
        day = e - (153 * m + 2) // 5 + 1
        month = m + 3 - 12 * (m // 10)
        year = 100 * b + d - 4800 + m // 10
    elif calendar == "julian":
        c = jdn + 32082
        d = (4 * c + 3) // 1461
        e = c - (1461 * d) // 4
        m = (5 * e + 2) // 153
        day = e - (153 * m + 2) // 5 + 1
        month = m + 3 - 12 * (m // 10)
        year = d - 4800 + m // 10
    else:
        raise ConversionError("未知西历类型。")
    return WesternDate(_historical_year(year), month, day)


def day_ganzhi(jdn: int) -> str:
    """Return the traditional sexagenary day; JDN 2451551 is 甲子."""
    return _GANZHI[(jdn + 49) % 60]


def format_chinese_day(day: int) -> str:
    if day <= 10:
        return "初" + chinese_integer(day)
    if day < 20:
        return "十" + ("" if day == 10 else chinese_integer(day - 10))
    if day == 20:
        return "二十"
    if day < 30:
        return "廿" + chinese_integer(day - 20)
    return "三十"


def parse_calendar(text: str) -> str:
    value = normalize(text or "gregorian").lower()
    aliases = {
        "gregorian": "gregorian", "公历": "gregorian", "格里高利历": "gregorian", "推算格里高利历": "gregorian",
        "julian": "julian", "儒略历": "julian", "推算儒略历": "julian",
    }
    if value not in aliases:
        raise ConversionError("请选择“推算格里高利历”或“推算儒略历”。")
    return aliases[value]


def chinese_integer(number: int) -> str:
    """Format a positive integer up to 9999 with standard Chinese numerals."""
    if not 1 <= number <= 9999:
        return str(number)
    digits = "零一二三四五六七八九"
    parts: list[str] = []
    zero_pending = False
    remainder = number
    for divisor, unit in ((1000, "千"), (100, "百"), (10, "十"), (1, "")):
        digit, remainder = divmod(remainder, divisor)
        if digit:
            if zero_pending:
                parts.append("零")
                zero_pending = False
            if not (divisor == 10 and digit == 1 and not parts):
                parts.append(digits[digit])
            parts.append(unit)
        elif parts and remainder:
            zero_pending = True
    return "".join(parts)


def chronology_label(era: Era, era_year: int) -> str:
    if era.record_type == "framework":
        return era.ruler
    ordinal = "元" if era_year == 1 else chinese_integer(era_year)
    if era.record_type == "ruler":
        return f"{era.ruler}{ordinal}年"
    return f"{era.era_name}{ordinal}年"


def load_eras(path: Path | None = None) -> list[Era]:
    paths = (path,) if path is not None else (DATA_FILE, SUPPLEMENT_FILE, PREQIN_FILE)
    eras: list[Era] = []
    required = set(Era.__dataclass_fields__)
    for source_path in paths:
        with source_path.open(encoding="utf-8-sig", newline="") as file:
            rows = csv.DictReader(file)
            if set(rows.fieldnames or ()) != required:
                raise RuntimeError(f"纪年数据字段不匹配（{source_path.name}）：需要 {', '.join(required)}")
            for row in rows:
                if None in row or any(row[field] is None for field in required):
                    raise RuntimeError(f"纪年数据列数错误：{source_path.name} 第 {rows.line_num} 行")
                row["era_aliases"] = tuple(filter(None, row["era_aliases"].split(";")))
                row["qualifier_aliases"] = tuple(filter(None, row["qualifier_aliases"].split(";")))
                row["start_year"] = int(row["start_year"])
                row["end_year"] = int(row["end_year"])
                row["start_era_year"] = int(row["start_era_year"])
                row["end_era_year"] = int(row["end_era_year"])
                eras.append(Era(**row))
    if len({era.id for era in eras}) != len(eras):
        raise RuntimeError("纪年数据含有重复 ID。")
    if any(era.start_year > era.end_year for era in eras):
        raise RuntimeError("纪年数据含有起始年晚于结束年的记录。")
    if any(era.record_type not in {"era", "ruler", "framework"} for era in eras):
        raise RuntimeError("纪年数据含有未知 record_type。")
    if any(
        historical_year_distance(era.start_year, era.end_year) + era.start_era_year != era.end_era_year
        for era in eras
    ):
        raise RuntimeError("纪年数据的公元跨度与纪年序数不一致。")
    with SOURCES_FILE.open(encoding="utf-8-sig", newline="") as file:
        source_ids = {row["id"] for row in csv.DictReader(file)}
    missing_sources = {era.source_id for era in eras} - source_ids
    if missing_sources:
        raise RuntimeError(f"纪年数据引用了未登记来源：{', '.join(sorted(missing_sources))}")
    return eras


def load_months(path: Path = MONTHS_FILE) -> list[Month]:
    months: list[Month] = []
    required = set(Month.__dataclass_fields__)
    with path.open(encoding="utf-8-sig", newline="") as file:
        rows = csv.DictReader(file)
        if set(rows.fieldnames or ()) != required:
            raise RuntimeError(f"月份数据字段不匹配（{path.name}）：需要 {', '.join(required)}")
        for row in rows:
            for field in ("era_year", "month_number", "leap_type", "first_jdn", "last_jdn", "start_from", "eclipse"):
                row[field] = int(row[field])
            months.append(Month(**row))
    if any(
        month.first_jdn > month.last_jdn or not 1 <= month.start_from <= month.last_day <= 30
        for month in months
    ):
        raise RuntimeError("月份数据含有无效日期范围。")
    return months


class EraConverter:
    def __init__(self, eras: list[Era] | None = None, months: list[Month] | None = None):
        self.eras = eras if eras is not None else load_eras()
        self.months = months if months is not None else load_months()
        self.era_by_id = {era.id: era for era in self.eras}
        self.months_by_chronology_year: dict[tuple[str, int], list[Month]] = {}
        for month in self.months:
            self.months_by_chronology_year.setdefault((month.chronology_id, month.era_year), []).append(month)

    @staticmethod
    def _public_match(era: Era, era_year: int, western_year: int) -> dict:
        result = asdict(era)
        result.pop("qualifier_aliases")
        label = chronology_label(era, era_year)
        if era.record_type == "era" and not era.ruler.endswith("纪元"):
            display_label = f"{era.polity} · {era.ruler} · {label}"
        else:
            display_label = f"{era.polity} · {label}"
        result.update(
            era_year=era_year,
            western_year=western_year,
            western_year_label=format_western_year(western_year),
            chronology_label=label,
            display_label=display_label,
            certainty_label=_CERTAINTY_LABELS.get(era.certainty, era.certainty),
        )
        return result

    @staticmethod
    def _chronology_names(era: Era) -> tuple[str, ...]:
        if era.record_type == "framework":
            return ()
        if era.record_type == "era":
            return era.all_era_names
        base_ruler = re.sub(r"（[^）]*）", "", era.ruler)
        broad_names = [
            alias for alias in era.qualifier_aliases
            if normalize(alias) not in {normalize(era.dynasty), normalize(era.polity)}
        ]
        return tuple(dict.fromkeys((era.ruler, base_ruler, *era.era_aliases, *broad_names)))

    @staticmethod
    def _parse_month_day(text: str) -> tuple[str, str, int | str]:
        value = text[:-1] if text.endswith("日") else text
        month_name, separator, day_text = value.partition("月")
        if not separator or not month_name or not day_text or "月" in day_text:
            raise ConversionError("月日格式无法识别，例如可写“八月十五日”“闰五月甲子日”或“正月朔”。")
        if day_text == "晦":
            return month_name, "last", day_text
        if day_text in {"朔", "望"}:
            return month_name, "number", 1 if day_text == "朔" else 15
        if day_text in _GANZHI:
            return month_name, "ganzhi", day_text
        if day_text.startswith("初"):
            day_text = day_text[1:]
        day = chinese_number(day_text)
        if day > 30:
            raise ConversionError("中国历月的日期只能在初一至三十之间。")
        return month_name, "number", day

    @staticmethod
    def _month_number(name: str) -> tuple[int, int] | None:
        leap_type = 1 if name.startswith("闰") else 2 if name.startswith("后") else 0
        base = name[1:] if leap_type else name
        aliases = {"正": 1, "冬": 11, "腊": 12}
        if base in aliases:
            return aliases[base], leap_type
        try:
            number = chinese_number(base)
        except ConversionError:
            return None
        return (number, leap_type) if 1 <= number <= 12 else None

    def _find_months(self, era: Era, era_year: int, requested_name: str) -> list[Month]:
        candidates = self.months_by_chronology_year.get((era.id, era_year), [])
        exact = [month for month in candidates if normalize(month.month_name) == requested_name]
        if exact:
            return exact
        parsed = self._month_number(requested_name)
        if parsed is None:
            return []
        number, leap_type = parsed
        return [month for month in candidates if month.month_number == number and month.leap_type == leap_type]

    @staticmethod
    def _resolve_days(month: Month, kind: str, value: int | str) -> list[int]:
        if kind == "last":
            return [month.last_day]
        if kind == "number":
            day = int(value)
            return [day] if month.start_from <= day <= month.last_day else []
        return [
            day for day in range(month.start_from, month.last_day + 1)
            if day_ganzhi(month.first_jdn + day - month.start_from) == value
        ]

    @staticmethod
    def _dated_match(base: dict, month: Month, day: int, calendar: str) -> dict:
        jdn = month.first_jdn + day - month.start_from
        gregorian = jdn_to_date(jdn, "gregorian")
        julian = jdn_to_date(jdn, "julian")
        selected = gregorian if calendar == "gregorian" else julian
        terms = []
        if day == 1:
            terms.append("朔")
        if day == 15:
            terms.append("望")
        if day == month.last_day:
            terms.append("晦")
        month_label = f"{month.month_name}月"
        day_label = format_chinese_day(day)
        base.update(
            precision="day",
            jdn=jdn,
            month_number=month.month_number,
            month_name=month.month_name,
            month_label=month_label,
            is_leap=month.leap_type != 0,
            day=day,
            day_label=day_label,
            day_ganzhi=day_ganzhi(jdn),
            traditional_day_terms=terms,
            chronology_date_label=f"{base['chronology_label']}{month_label}{day_label}",
            gregorian_date=asdict(gregorian),
            gregorian_date_label=format_western_date(gregorian),
            julian_date=asdict(julian),
            julian_date_label=format_western_date(julian),
            calendar=calendar,
            calendar_label=_CALENDAR_LABELS[calendar],
            western_year=selected.year,
            western_year_label=format_western_year(selected.year),
            western_date_label=format_western_date(selected),
        )
        return base

    def convert(self, query: str, calendar: str = "gregorian") -> dict:
        calendar = parse_calendar(calendar)
        cleaned = normalize(query)
        match = _YEAR_RE.search(cleaned)
        if not match:
            raise ConversionError("请输入中国历史纪年，例如“金大定二十三年”或“周宣王三年”。")

        era_year = chinese_number(match.group(1))
        prefix = cleaned[: match.start()]
        remainder = cleaned[match.end():]
        named: list[tuple[Era, str]] = []
        for era in self.eras:
            for name in self._chronology_names(era):
                normalized_name = normalize(name)
                if prefix.endswith(normalized_name):
                    named.append((era, prefix[: -len(normalized_name)]))
                    break
        if not named:
            raise ConversionError("数据中没有找到这个历史纪年。商代早期只有年代框架，不能可靠换算具体王年。")

        qualified = [
            era for era, qualifier in named
            if not qualifier or qualifier in {normalize(alias) for alias in era.qualifier_aliases}
        ]
        if not qualified:
            choices = "、".join(f"{era.polity}·{era.ruler}" for era, _ in named)
            raise ConversionError(f"限定词与该年号不匹配。现有候选：{choices}")

        valid = [era for era in qualified if era.start_era_year <= era_year <= era.end_era_year]
        if not valid:
            ranges = "、".join(f"{era.polity}{chronology_label(era, era.start_era_year)[:-1]}（{era.start_era_year}–{era.end_era_year}年）" for era in qualified)
            raise ConversionError(f"年数超出已知使用范围：{ranges}")

        year_matches = [
            self._public_match(era, era_year, historical_year_add(era.start_year, era_year - era.start_era_year))
            for era in valid
        ]
        if not remainder:
            return {"status": "ok" if len(year_matches) == 1 else "ambiguous", "query": query, "matches": year_matches}

        requested_month, day_kind, day_value = self._parse_month_day(remainder)
        matches = []
        unavailable = False
        for era, base in zip(valid, year_matches):
            year_months = self.months_by_chronology_year.get((era.id, era_year), [])
            if not year_months:
                base["precision"] = "year"
                matches.append(base)
                unavailable = True
                continue
            month_matches = self._find_months(era, era_year, requested_month)
            if not month_matches:
                raise ConversionError(f"{chronology_label(era, era_year)}没有找到“{requested_month}月”的可靠记录。")
            resolved = [
                self._dated_match(base.copy(), month, day, calendar)
                for month in month_matches
                for day in self._resolve_days(month, day_kind, day_value)
            ]
            if not resolved:
                detail = f"{day_value}日" if day_kind != "last" else "晦日"
                raise ConversionError(f"{chronology_label(era, era_year)}{requested_month}月中没有有效的“{detail}”记录。")
            matches.extend(resolved)
        result = {
            "status": "ok" if len(matches) == 1 else "ambiguous",
            "query": query,
            "calendar": calendar,
            "calendar_label": _CALENDAR_LABELS[calendar],
            "matches": matches,
        }
        if unavailable:
            result["precision_note"] = "部分或全部候选的月、日无可靠数据；相应结果仅换算到年份。"
        return result

    def reverse(self, year: int) -> dict:
        if year == 0:
            raise ConversionError("历史纪年没有公元0年。")
        matches = []
        for era in self.eras:
            if era.start_year <= year <= era.end_year:
                era_year = historical_year_distance(era.start_year, year) + era.start_era_year
                matches.append(self._public_match(era, era_year, year))
        return {"status": "ok" if matches else "not_found", "year": year, "year_label": format_western_year(year), "matches": matches}

    def reverse_date(self, date: WesternDate, calendar: str = "gregorian") -> dict:
        calendar = parse_calendar(calendar)
        if date.month is None:
            return self.reverse(date.year)
        jdn = date_to_jdn(date, calendar)
        matches = []
        for month in self.months:
            if month.first_jdn <= jdn <= month.last_jdn and month.chronology_id in self.era_by_id:
                era = self.era_by_id[month.chronology_id]
                day = month.start_from + jdn - month.first_jdn
                base = self._public_match(era, month.era_year, jdn_to_date(jdn, "gregorian").year)
                matches.append(self._dated_match(base, month, day, calendar))
        if not matches:
            gregorian_year = jdn_to_date(jdn, "gregorian").year
            fallback = self.reverse(gregorian_year)
            fallback.update(
                query_date_label=format_western_date(date),
                calendar=calendar,
                calendar_label=_CALENDAR_LABELS[calendar],
                precision_note="该日期的月、日无可靠数据；以下仅按年份列出可能的中国历史纪年。",
            )
            return fallback
        return {
            "status": "ok",
            "query_date_label": format_western_date(date),
            "calendar": calendar,
            "calendar_label": _CALENDAR_LABELS[calendar],
            "jdn": jdn,
            "matches": matches,
        }


def parse_western_year(text: str) -> int:
    date = parse_western_date(text)
    if date.month is not None:
        raise ConversionError("这里只能输入年份。")
    return date.year


def parse_western_date(text: str) -> WesternDate:
    value = normalize(text)
    bce = re.fullmatch(r"(?:公元前|前|BCE?)(\d+)(?:年(?:(\d{1,2})月(\d{1,2})日?)?)?", value, re.I)
    ce = re.fullmatch(r"(?:公元)?(\d+)(?:年(?:(\d{1,2})月(\d{1,2})日?)?)?", value)
    iso = re.fullmatch(r"(-?\d+)(?:-(\d{1,2})-(\d{1,2}))?", value)
    if bce:
        year_text, month_text, day_text = bce.groups()
        year = -int(year_text)
    elif ce:
        year_text, month_text, day_text = ce.groups()
        year = int(year_text)
    elif iso:
        year_text, month_text, day_text = iso.groups()
        year = int(year_text)
    else:
        raise ConversionError("请输入公元年份或日期，例如“1183”“前138年”或“1183-09-15”。")
    if year == 0:
        raise ConversionError("历史纪年没有公元0年。")
    if (month_text is None) != (day_text is None):
        raise ConversionError("日期必须同时包含月和日。")
    return WesternDate(year, int(month_text) if month_text else None, int(day_text) if day_text else None)
