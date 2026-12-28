import unittest

from era_converter import (
    ConversionError,
    EraConverter,
    WesternDate,
    chinese_integer,
    chinese_number,
    date_to_jdn,
    day_ganzhi,
    jdn_to_date,
    parse_western_date,
    parse_western_year,
)


class ConverterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.converter = EraConverter()

    def test_chinese_numbers(self):
        expected = {"元": 1, "十": 10, "二十三": 23, "廿三": 23, "卅": 30, "卅一": 31, "一百零三": 103, "２３": 23}
        for text, number in expected.items():
            with self.subTest(text=text):
                self.assertEqual(chinese_number(text), number)
        self.assertEqual(chinese_integer(115), "一百一十五")
        self.assertEqual(chinese_integer(1005), "一千零五")

    def test_forward_conversion(self):
        result = self.converter.convert("金大定二十三年")
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["matches"][0]["western_year"], 1183)

    def test_traditional_and_shorthand(self):
        result = self.converter.convert("金大定廿三年")
        self.assertEqual(result["matches"][0]["western_year"], 1183)
        self.assertEqual(self.converter.convert("清乾隆卅年")["matches"][0]["western_year"], 1765)

    def test_month_day_conversion_and_calendars(self):
        result = self.converter.convert("清康熙五十三年八月初三")
        match = result["matches"][0]
        self.assertEqual(match["gregorian_date_label"], "公元1714年9月11日")
        self.assertEqual(match["julian_date_label"], "公元1714年8月31日")
        self.assertEqual(match["day_ganzhi"], "壬申")
        self.assertEqual(self.converter.convert("清康熙五十三年八月壬申日")["matches"][0]["day"], 3)
        julian = self.converter.convert("清康熙五十三年八月初三", "julian")["matches"][0]
        self.assertEqual(julian["western_date_label"], "公元1714年8月31日")

    def test_new_moon_full_moon_and_last_day(self):
        first = self.converter.convert("清康熙五十三年八月朔")["matches"][0]
        middle = self.converter.convert("清康熙五十三年八月望")["matches"][0]
        last = self.converter.convert("清康熙五十三年八月晦")["matches"][0]
        self.assertEqual((first["day"], middle["day"], last["day"]), (1, 15, 29))
        self.assertEqual(first["traditional_day_terms"], ["朔"])
        self.assertIn("望", middle["traditional_day_terms"])
        self.assertIn("晦", last["traditional_day_terms"])

    def test_pre_qin_month_day_falls_back_to_year(self):
        result = self.converter.convert("秦始皇二十六年十月初一")
        self.assertEqual(result["matches"][0]["western_year"], -221)
        self.assertEqual(result["matches"][0]["precision"], "year")
        self.assertIn("月、日无可靠数据", result["precision_note"])

    def test_reverse_exact_date(self):
        result = self.converter.reverse_date(parse_western_date("1183-09-10"))
        match = next(item for item in result["matches"] if item["era_name"] == "大定")
        self.assertEqual(match["chronology_date_label"], "大定二十三年八月十五")
        self.assertEqual(match["day_ganzhi"], "丁未")

    def test_jdn_and_ganzhi_reference(self):
        date = WesternDate(2000, 1, 7)
        self.assertEqual(date_to_jdn(date), 2451551)
        self.assertEqual(jdn_to_date(2451551), date)
        self.assertEqual(day_ganzhi(2451551), "甲子")
        bce = WesternDate(-221, 11, 15)
        self.assertEqual(jdn_to_date(date_to_jdn(bce)), bce)

    def test_ambiguous_era_and_qualifier(self):
        self.assertEqual(self.converter.convert("建兴三年")["status"], "ambiguous")
        result = self.converter.convert("蜀汉建興三年")
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["matches"][0]["western_year"], 225)

    def test_reverse_lists_concurrent_polities(self):
        matches = self.converter.reverse(1183)["matches"]
        result = {(m["polity"], m["era_name"]): m["era_year"] for m in matches}
        self.assertEqual(result[("金", "大定")], 23)
        self.assertEqual(result[("南宋", "淳熙")], 10)
        self.assertEqual(result[("西夏", "乾佑")], 14)

    def test_reverse_late_qing(self):
        match = self.converter.reverse(1883)["matches"][0]
        self.assertEqual((match["era_name"], match["era_year"]), ("光绪", 9))

    def test_reverse_has_continuous_source_coverage(self):
        for year in range(-1600, 2027):
            if year != 0:
                with self.subTest(year=year):
                    self.assertTrue(self.converter.reverse(year)["matches"])

    def test_early_chronology_and_scholarly_boundaries(self):
        early_shang = self.converter.reverse(-1500)["matches"]
        self.assertEqual(early_shang[0]["record_type"], "framework")
        self.assertEqual(early_shang[0]["chronology_label"], "商前期（具体王年未定）")

        wuding = self.converter.convert("商王武丁三年")["matches"][0]
        self.assertEqual(wuding["western_year"], -1248)
        self.assertEqual(wuding["display_label"], "商 · 商王武丁三年")
        self.assertEqual(wuding["certainty"], "proposed-xszz")

        transition = {match["chronology_label"] for match in self.converter.reverse(-841)["matches"]}
        self.assertIn("周厉王三十七年", transition)
        self.assertIn("共和元年", transition)

    def test_ruler_year_and_minguo_display(self):
        han = self.converter.convert("汉高祖二年")["matches"][0]
        self.assertEqual(han["western_year"], -205)
        self.assertNotIn("无年号", han["display_label"])

        minguo = self.converter.convert("民国一百一十五年")["matches"][0]
        self.assertEqual(minguo["western_year"], 2026)
        self.assertEqual(minguo["display_label"], "中华民国 · 民国一百一十五年")
        reverse = self.converter.reverse(2026)["matches"]
        self.assertEqual(reverse[0]["chronology_label"], "民国一百一十五年")

    def test_major_data_boundaries(self):
        qin = self.converter.convert("秦昭王四十八年")["matches"][0]
        self.assertEqual(qin["western_year"], -259)
        self.assertEqual(qin["chronology_label"], "秦昭襄王四十八年")
        self.assertIn("秦始皇帝二十六年", {m["chronology_label"] for m in self.converter.reverse(-221)["matches"]})
        self.assertIn("始皇帝二十七年", {m["chronology_label"] for m in self.converter.reverse(-220)["matches"]})
        self.assertIn("宣统三年", {m["chronology_label"] for m in self.converter.reverse(1911)["matches"]})
        self.assertEqual(self.converter.reverse(1912)["matches"][0]["chronology_label"], "民国元年")

    def test_all_qin_shihuang_years(self):
        for ordinal in range(1, 38):
            with self.subTest(ordinal=ordinal):
                match = self.converter.convert(f"秦始皇{ordinal}年")["matches"][0]
                self.assertEqual(match["western_year"], -247 + ordinal)
                reverse = self.converter.reverse(-247 + ordinal)["matches"]
                self.assertTrue(any(
                    item["polity"] == "秦" and item["era_year"] == ordinal and "始皇" in item["ruler"]
                    for item in reverse
                ))

    def test_spring_autumn_and_warring_states(self):
        examples = {
            "鲁隐公元年": -722,
            "齐桓公元年": -685,
            "晋文公五年": -632,
            "秦穆公三十三年": -627,
            "楚庄王三年": -611,
            "魏文侯元年": -424,
            "赵武灵王十九年": -307,
        }
        for query, year in examples.items():
            with self.subTest(query=query):
                self.assertEqual(self.converter.convert(query)["matches"][0]["western_year"], year)
        polities = {match["polity"] for match in self.converter.reverse(-259)["matches"]}
        self.assertTrue({"东周", "秦", "魏", "韩", "赵", "楚", "燕", "齐"}.issubset(polities))

    def test_corrected_ddbc_month_records(self):
        # Liao Tianzan 1 is 922, beginning on day 22 of month 2; the
        # source first_jdn was 100 days early and the residual month
        # was dropped on import.
        self.assertEqual(self.converter.convert("辽天赞元年")["matches"][0]["western_year"], 922)
        tianzan = self.converter.convert("辽天赞元年二月二十二日")["matches"][0]
        self.assertEqual(tianzan["gregorian_date_label"], "公元922年3月28日")
        # Northern Song Shaosheng 1 begins on day 12 of the 29-day
        # month 4; day 12 is not the new-moon day.
        shaosheng = self.converter.convert("北宋绍圣元年四月十二日")["matches"][0]
        self.assertEqual(shaosheng["gregorian_date_label"], "公元1094年5月5日")
        self.assertEqual(
            self.converter.convert("北宋绍圣元年四月二十九日")["matches"][0]["day"], 29)
        # Jin Tianhui 1 begins on day 16 of month 9; the residual month
        # was likewise dropped on import.
        tianhui = self.converter.convert("金天会元年九月十六日")["matches"][0]
        self.assertEqual(tianhui["western_year"], 1123)
        # Truncated month ends: Southern Liang Tianzheng 1 month 5 has
        # 29 days and Liao Taizu 7 month 1 has 30 days.
        self.assertEqual(
            self.converter.convert("南梁武陵王天正元年五月二十九日")["matches"][0]["day"], 29)
        self.assertEqual(
            self.converter.convert("辽太祖七年正月三十日")["matches"][0]["day"], 30)

    def test_database_integrity(self):
        self.assertEqual(len({era.id for era in self.converter.eras}), len(self.converter.eras))
        self.assertEqual({era.record_type for era in self.converter.eras}, {"era", "ruler", "framework"})
        self.assertTrue(all(era.source_id for era in self.converter.eras))
        self.assertGreater(len(self.converter.months), 51000)
        self.assertTrue(all(1 <= month.start_from <= month.last_day <= 30 for month in self.converter.months))

    def test_bce_and_no_year_zero(self):
        for text in ("公元前138年", "前138年", "BCE138", "-138"):
            self.assertEqual(parse_western_year(text), -138)
        self.assertEqual(parse_western_date("前138年3月2日"), WesternDate(-138, 3, 2))
        self.assertEqual(self.converter.convert("汉建元三年")["matches"][0]["western_year"], -138)
        self.assertTrue(self.converter.reverse(-205)["matches"])
        with self.assertRaises(ConversionError):
            parse_western_year("0")

    def test_out_of_range(self):
        with self.assertRaises(ConversionError):
            self.converter.convert("大定三十年")


if __name__ == "__main__":
    unittest.main()
