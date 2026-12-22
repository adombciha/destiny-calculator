import importlib.util
import json
import unittest
from dataclasses import replace
from datetime import datetime
from pathlib import Path

from destiny_calculator import (
    BirthData,
    BirthPlace,
    calculate_bazi,
    calculate_ziwei,
    get_city,
)
from destiny_calculator.ai_brief import MAX_BRIEF_CHARS, TOPICS, build_brief


def _report(place=None, *, errors=None, with_ziwei=True):
    birth = BirthData(datetime(2000, 8, 16, 4), place or get_city("臺北"), "female")
    local_query = datetime(2026, 12, 19, 12)
    query = birth.resolve_query_time(local_query)
    charts = {"bazi": calculate_bazi(birth, local_query)}
    if with_ziwei:
        charts["ziwei"] = calculate_ziwei(birth, local_query)
    return birth, query, charts, errors or {}


EPHEMERIS = Path(__file__).resolve().parents[1] / "data" / "ephemeris"
HAS_WESTERN = importlib.util.find_spec("swisseph") is not None and (EPHEMERIS / "semo_18.se1").is_file()


class BuildBriefTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = _report()

    def test_every_topic_is_valid_json_within_the_limit(self):
        for topic in TOPICS:
            with self.subTest(topic=topic):
                text = build_brief(*self.report, topic)
                self.assertLessEqual(len(text), MAX_BRIEF_CHARS)
                brief = json.loads(text)
                self.assertEqual(brief["想問的方向"], topic)
                self.assertEqual(brief["八字"]["四柱"]["日"]["干支"], "丙午")
                self.assertIn("命宮", brief["紫微斗數"]["十二宮"])

    def test_topic_may_be_left_out(self):
        self.assertEqual(build_brief(*self.report), build_brief(*self.report, "整體"))

    def test_coordinates_never_leave(self):
        text = build_brief(*self.report, "整體")
        self.assertNotIn("25.05", text)
        self.assertNotIn("121.52", text)
        self.assertEqual(json.loads(text)["出生"]["地點"], "臺北")

    def test_manual_place_name_is_not_sent(self):
        report = _report(BirthPlace("我家巷口", 24.1, 120.6, "Asia/Taipei"))
        brief = json.loads(build_brief(*report, "整體"))
        self.assertIsNone(brief["出生"]["地點"])
        self.assertEqual(brief["出生"]["時區"], "Asia/Taipei")
        self.assertNotIn("我家巷口", json.dumps(brief, ensure_ascii=False))
        self.assertNotIn("120.6", json.dumps(brief))

    def test_topic_brings_its_palaces(self):
        self.assertIn("官祿", json.loads(build_brief(*self.report, "事業"))["重點宮位"])
        self.assertIn("財帛", json.loads(build_brief(*self.report, "財運"))["重點宮位"])
        self.assertIn("夫妻", json.loads(build_brief(*self.report, "感情"))["重點宮位"])

    def test_flow_year_topic_adds_coming_years(self):
        brief = json.loads(build_brief(*self.report, "流年"))
        self.assertEqual(len(brief["未來流年"]["八字"]), 3)
        self.assertNotIn("未來流年", json.loads(build_brief(*self.report, "事業")))

    def test_unknown_topic_falls_back_to_overall(self):
        self.assertEqual(json.loads(build_brief(*self.report, "不指定"))["想問的方向"], "整體")

    def test_failed_chart_is_named_and_skipped(self):
        report = _report(errors={"ziwei": "超出範圍"}, with_ziwei=False)
        brief = json.loads(build_brief(*report, "整體"))
        self.assertNotIn("紫微斗數", brief)
        self.assertEqual(brief["無法計算"], {"ziwei": "超出範圍"})

    def test_missing_current_luck_is_left_empty(self):
        birth, query, charts, errors = self.report
        charts = dict(charts, bazi=replace(charts["bazi"], current_luck=None),
                      ziwei=replace(charts["ziwei"], current_luck=None))
        brief = json.loads(build_brief(birth, query, charts, errors, "整體"))
        self.assertIsNone(brief["八字"]["目前大運"])
        self.assertIsNone(brief["紫微斗數"]["目前大限"])

    def test_childhood_limit_is_not_called_a_decadal_limit(self):
        birth = BirthData(datetime(2025, 5, 12, 8), get_city("臺北"), "female")
        local_query = datetime(2026, 12, 23, 12)
        query = birth.resolve_query_time(local_query)
        chart = calculate_ziwei(birth, local_query)
        self.assertTrue(chart.is_childhood)
        charts = {"ziwei": chart}
        for topic in TOPICS:
            with self.subTest(topic=topic):
                ziwei = json.loads(build_brief(birth, query, charts, {}, topic))["紫微斗數"]
                self.assertIsNone(ziwei["目前大限"])
                self.assertEqual(ziwei["目前童限"]["干支"], "乙酉")
                self.assertEqual(ziwei["目前童限"]["四化"], ["天機", "天梁", "紫微", "太陰"])
                self.assertEqual(ziwei["目前童限"]["宮位對應"]["財帛"], "命宮")

    def test_first_decadal_limit_starts_at_lunar_new_year(self):
        birth = BirthData(datetime(2000, 8, 16, 4), get_city("臺北"), "female")

        before = datetime(2002, 2, 11, 12)
        before_brief = json.loads(
            build_brief(birth, birth.resolve_query_time(before), {"ziwei": calculate_ziwei(birth, before)}, {}, "整體")
        )["紫微斗數"]
        self.assertIsNone(before_brief["目前大限"])
        self.assertEqual(before_brief["目前童限"]["干支"], "戊寅")

        after = datetime(2002, 2, 12, 12)
        after_brief = json.loads(
            build_brief(birth, birth.resolve_query_time(after), {"ziwei": calculate_ziwei(birth, after)}, {}, "整體")
        )["紫微斗數"]
        self.assertEqual(after_brief["目前大限"]["干支"], "壬午")
        self.assertNotIn("目前童限", after_brief)

    def test_childhood_lasts_through_age_five_for_the_latest_starting_chart(self):
        # 火六局 has the latest first 大限 (虛歲 6).
        birth = BirthData(datetime(2000, 2, 16, 4), get_city("臺北"), "female")
        for year, age, is_childhood in ((2004, 5, True), (2005, 6, False)):
            with self.subTest(age=age):
                local_query = datetime(year, 7, 1, 12)
                chart = calculate_ziwei(birth, local_query)
                self.assertEqual((chart.five_elements_class, chart.nominal_age), ("火六局", age))
                ziwei = json.loads(build_brief(
                    birth, birth.resolve_query_time(local_query), {"ziwei": chart}, {}, "整體"
                ))["紫微斗數"]
                used, unused = ("目前童限", "目前大限") if is_childhood else ("目前大限", "目前童限")
                self.assertEqual(ziwei[used]["干支"], chart.current_luck.gan_zhi)
                self.assertIsNone(ziwei.get(unused))

    def test_childhood_limit_survives_length_trimming(self):
        birth = BirthData(datetime(2025, 5, 12, 8), get_city("臺北"), "female")
        local_query = datetime(2026, 12, 23, 12)
        charts = {"ziwei": calculate_ziwei(birth, local_query)}
        brief = json.loads(build_brief(
            birth, birth.resolve_query_time(local_query), charts, {}, "流年", limit=10
        ))
        self.assertIn("因長度省略", brief)
        self.assertIsNone(brief["紫微斗數"]["目前大限"])
        self.assertEqual(brief["紫微斗數"]["目前童限"]["干支"], "乙酉")

    def test_brief_past_childhood_keeps_its_ziwei_keys(self):
        for topic in TOPICS:
            with self.subTest(topic=topic):
                ziwei = json.loads(build_brief(*self.report, topic))["紫微斗數"]
                self.assertEqual(
                    list(ziwei),
                    ["農曆生日", "命主", "身主", "五行局", "虛歲", "十二宮", "目前大限", "流年"],
                )

    @unittest.skipUnless(HAS_WESTERN, "Install the western extra and ephemeris to check the western summary.")
    def test_western_angles_and_planets_carry_their_signs(self):
        from destiny_calculator import calculate_western

        birth, query, charts, errors = self.report
        charts = dict(charts, western=calculate_western(birth, ephemeris_path=EPHEMERIS))
        western = json.loads(build_brief(birth, query, charts, errors, "整體"))["西洋占星"]
        self.assertRegex(western["上升"], r"^\S+座? \d{2}°")
        self.assertRegex(western["天頂"], r"^\S+座? \d{2}°")
        self.assertIn("太陽 獅子", " ".join(western["行星"]))

    @unittest.skipUnless(HAS_WESTERN, "Install the western extra and ephemeris to check the western summary.")
    def test_polar_birthplace_without_houses_still_builds(self):
        from destiny_calculator import calculate_western

        report = _report(BirthPlace("特羅姆瑟", 69.6492, 18.9553, "Europe/Oslo"))
        birth, query, charts, errors = report
        charts = dict(charts, western=calculate_western(birth, ephemeris_path=EPHEMERIS))
        brief = json.loads(build_brief(birth, query, charts, errors, "整體"))
        self.assertIsNone(brief["西洋占星"]["上升"])
        self.assertTrue(brief["西洋占星"]["行星"])

    @unittest.skipUnless(HAS_WESTERN, "Install the western extra and ephemeris to check the western summary.")
    def test_polar_birthplace_tells_why_houses_are_missing(self):
        from destiny_calculator import calculate_western
        from destiny_calculator.systems import system_status

        report = _report(BirthPlace("特羅姆瑟", 69.6492, 18.9553, "Europe/Oslo"))
        birth, query, charts, errors = report
        western = calculate_western(birth, ephemeris_path=EPHEMERIS)
        charts = dict(charts, western=western)
        text = build_brief(birth, query, charts, errors, "整體")
        self.assertLessEqual(len(text), MAX_BRIEF_CHARS)
        brief = json.loads(text)
        self.assertEqual(
            brief["西洋占星"]["無法計算的部分"],
            {"宮位": system_status(western).problems["houses"]},
        )
        self.assertIsNone(brief["西洋占星"]["上升"])

    @unittest.skipUnless(HAS_WESTERN, "Install the western extra and ephemeris to check the western summary.")
    def test_ordinary_birthplace_has_no_partial_field(self):
        from destiny_calculator import calculate_western

        birth, query, charts, errors = self.report
        charts = dict(charts, western=calculate_western(birth, ephemeris_path=EPHEMERIS))
        brief = json.loads(build_brief(birth, query, charts, errors, "整體"))
        self.assertNotIn("無法計算的部分", brief["西洋占星"])
        self.assertNotIn("無法計算的部分", brief["八字"])
        self.assertNotIn("無法計算的部分", brief["紫微斗數"])

    @unittest.skipUnless(HAS_WESTERN, "Install the western extra and ephemeris to check the western summary.")
    def test_polar_partial_field_is_dropped_together_with_the_western_section(self):
        from destiny_calculator import calculate_western

        birth, query, charts, errors = _report(BirthPlace("特羅姆瑟", 69.6492, 18.9553, "Europe/Oslo"))
        charts = dict(charts, western=calculate_western(birth, ephemeris_path=EPHEMERIS))
        brief = json.loads(build_brief(birth, query, charts, errors, "整體", limit=10))
        self.assertNotIn("西洋占星", brief)
        self.assertNotIn("無法計算的部分", json.dumps(brief, ensure_ascii=False))

    @unittest.skipUnless(HAS_WESTERN, "Install the western extra and ephemeris to check the western summary.")
    def test_polar_partial_field_leaves_other_systems_and_error_listing_alone(self):
        from destiny_calculator import calculate_western

        birth, query, charts, _ = _report(BirthPlace("特羅姆瑟", 69.6492, 18.9553, "Europe/Oslo"))
        charts = dict(charts, western=calculate_western(birth, ephemeris_path=EPHEMERIS))
        brief = json.loads(build_brief(birth, query, charts, {}, "整體"))
        self.assertNotIn("無法計算的部分", brief["八字"])
        self.assertNotIn("無法計算的部分", brief["紫微斗數"])
        self.assertNotIn("無法計算", brief)
        self.assertTrue(brief["西洋占星"]["行星"])

    def test_whole_system_failure_keeps_top_level_listing_only(self):
        report = _report(errors={"western": "boom"})
        brief = json.loads(build_brief(*report, "整體"))
        self.assertEqual(brief["無法計算"], {"western": "boom"})
        self.assertNotIn("西洋占星", brief)
        self.assertNotIn("無法計算的部分", json.dumps(brief, ensure_ascii=False))

    def test_still_too_long_after_every_drop_says_so(self):
        brief = json.loads(build_brief(*self.report, "流年", limit=10))
        self.assertTrue(brief["仍超過長度上限"])
        self.assertEqual(set(brief["因長度省略"]), {"未來流年", "重點宮位"})

    def test_too_long_brief_drops_sections_and_says_so(self):
        full = build_brief(*self.report, "流年")
        text = build_brief(*self.report, "流年", limit=len(full) - 1)
        brief = json.loads(text)
        self.assertIn("因長度省略", brief)
        for name in brief["因長度省略"]:
            self.assertNotIn(name, brief)
        self.assertIn("八字", brief)


if __name__ == "__main__":
    unittest.main()
