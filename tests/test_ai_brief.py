import importlib.util
import json
import unittest
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path

from destiny_calculator import (
    BirthData,
    BirthPlace,
    calculate_bazi,
    calculate_ziwei,
    export_chart_json,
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
        self.assertEqual(set(brief["因長度省略"]), {"未來流年", "今年流月", "重點宮位"})

    def test_too_long_brief_drops_sections_and_says_so(self):
        full = build_brief(*self.report, "流年")
        text = build_brief(*self.report, "流年", limit=len(full) - 1)
        brief = json.loads(text)
        self.assertIn("因長度省略", brief)
        for name in brief["因長度省略"]:
            self.assertNotIn(name, brief)
        self.assertIn("八字", brief)


def _flow_brief(
    birth: BirthData,
    local_query: datetime,
    systems: tuple[str, ...] = ("bazi", "ziwei"),
) -> dict:
    query = birth.resolve_query_time(local_query)
    charts = {}
    if "bazi" in systems:
        charts["bazi"] = calculate_bazi(birth, local_query)
    if "ziwei" in systems:
        charts["ziwei"] = calculate_ziwei(birth, local_query)
    return json.loads(build_brief(birth, query, charts, {}, "流年"))


class FlowMonthTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.birth = BirthData(datetime(2000, 8, 16, 4), get_city("臺北"), "female")
        cls.report = _report()

    def test_flow_year_topic_lists_every_solar_month_of_this_year(self):
        brief = _flow_brief(self.birth, datetime(2026, 7, 1, 12), ("bazi",))
        months = brief["今年流月"]["八字"]
        self.assertEqual(len(months), 12)
        self.assertEqual(months[0]["起"], brief["八字"]["流年"]["起"])
        self.assertEqual(months[0]["起"], "2026-02-04")
        self.assertEqual(months[-1]["迄"], brief["八字"]["流年"]["迄"])
        self.assertEqual(months[-1]["迄"], "2027-02-04")
        for prev, nxt in zip(months, months[1:]):
            self.assertEqual(prev["迄"], nxt["起"])
        self.assertIn(brief["八字"]["流月"], months)

    def test_leap_lunar_year_lists_both_halves_of_the_leap_month(self):
        brief = _flow_brief(self.birth, datetime(2023, 4, 10, 12), ("ziwei",))
        months = brief["今年流月"]["紫微斗數"]
        self.assertEqual(len(months), 14)
        self.assertEqual(
            [m["月"] for m in months],
            [
                "正月", "二月", "閏二月（前半）", "閏二月（後半）",
                "三月", "四月", "五月", "六月", "七月", "八月", "九月", "十月", "冬月", "臘月",
            ],
        )
        self.assertEqual(months[0]["起"], "2023-01-22")
        self.assertEqual(months[-1]["迄"], "2024-02-10")
        for prev, nxt in zip(months, months[1:]):
            self.assertEqual(prev["迄"], nxt["起"])

        first_half, second_half = months[2], months[3]
        self.assertEqual(set(first_half), {"月", "干支", "四化", "命宮", "起", "迄"})
        self.assertEqual(
            {k: first_half[k] for k in ("干支", "命宮", "起", "迄")},
            {"干支": "乙卯", "命宮": "遷移", "起": "2023-03-22", "迄": "2023-04-06"},
        )
        self.assertTrue(first_half["四化"])

        self.assertEqual(set(second_half), {"月", "干支", "四化", "命宮", "起", "迄"})
        self.assertEqual(
            {k: second_half[k] for k in ("干支", "命宮", "起", "迄")},
            {"干支": "丙辰", "命宮": "疾厄", "起": "2023-04-06", "迄": "2023-04-20"},
        )
        self.assertTrue(second_half["四化"])

    def test_months_do_not_depend_on_the_query_day_within_the_year(self):
        bazi_lists = [
            _flow_brief(self.birth, dt, ("bazi",))["今年流月"]["八字"]
            for dt in (datetime(2026, 2, 4, 5), datetime(2026, 7, 1, 12), datetime(2027, 2, 4, 9))
        ]
        self.assertEqual(bazi_lists[0], bazi_lists[1])
        self.assertEqual(bazi_lists[1], bazi_lists[2])

        ziwei_lists = [
            _flow_brief(self.birth, dt, ("ziwei",))["今年流月"]["紫微斗數"]
            for dt in (datetime(2023, 1, 22, 12), datetime(2023, 7, 1, 12), datetime(2024, 2, 9, 23))
        ]
        self.assertEqual(ziwei_lists[0], ziwei_lists[1])
        self.assertEqual(ziwei_lists[1], ziwei_lists[2])

    def test_coming_years_are_unchanged_by_the_wider_range(self):
        for local_query in (
            datetime(2026, 12, 19, 12),
            datetime(2024, 2, 9, 12),
            datetime(2027, 2, 4, 9),
        ):
            with self.subTest(query=local_query.isoformat()):
                query = self.birth.resolve_query_time(local_query)
                bazi_chart = calculate_bazi(self.birth, local_query)
                ziwei_chart = calculate_ziwei(self.birth, local_query)
                brief = json.loads(
                    build_brief(self.birth, query, {"bazi": bazi_chart, "ziwei": ziwei_chart}, {}, "流年")
                )
                bazi_ref = json.loads(
                    export_chart_json(bazi_chart, query_datetime=query, bazi_years=(0, 3))
                )["results"]["bazi"]["data"]["flow_forecast"]["years"][1:]
                ziwei_ref = json.loads(
                    export_chart_json(ziwei_chart, query_datetime=query, ziwei_years=(0, 3))
                )["results"]["ziwei"]["data"]["flow_forecast"]["years"][1:]

                self.assertEqual(
                    [(y["干支"], y["起"], y["迄"]) for y in brief["未來流年"]["八字"]],
                    [(y["pillar"]["gan_zhi"], y["starts_at"][:10], y["ends_at"][:10]) for y in bazi_ref],
                )
                self.assertEqual(
                    [y["干支"] for y in brief["未來流年"]["紫微斗數"]],
                    [y["gan_zhi"] for y in ziwei_ref],
                )

    def test_birth_year_lists_only_months_from_birth_on(self):
        brief = _flow_brief(self.birth, datetime(2000, 12, 1, 12))
        for system in ("八字", "紫微斗數"):
            with self.subTest(system=system):
                months = brief["今年流月"][system]
                self.assertEqual(len(months), 6)
                self.assertLessEqual(months[0]["起"], "2000-08-16")
                self.assertLess("2000-08-16", months[0]["迄"])

    def test_last_supported_year_still_builds(self):
        brief = _flow_brief(self.birth, datetime(2099, 12, 31, 12))
        bazi_months = brief["今年流月"]["八字"]
        ziwei_months = brief["今年流月"]["紫微斗數"]
        self.assertEqual(len(bazi_months), 11)
        self.assertEqual(len(ziwei_months), 13)
        for months in (bazi_months, ziwei_months):
            for prev, nxt in zip(months, months[1:]):
                self.assertEqual(prev["迄"], nxt["起"])
        self.assertIn(brief["八字"]["流月"], bazi_months)
        self.assertNotIn("未來流年", brief)

    def test_other_topics_have_no_flow_months(self):
        for topic in TOPICS:
            if topic == "流年":
                continue
            with self.subTest(topic=topic):
                brief = json.loads(build_brief(*self.report, topic))
                self.assertNotIn("今年流月", brief)
                self.assertNotIn("未來流年", brief)

    def test_flow_months_are_dropped_after_coming_years(self):
        full = build_brief(*self.report, "流年")
        trimmed = json.loads(build_brief(*self.report, "流年", limit=len(full) - 1))
        self.assertEqual(trimmed["因長度省略"], ["未來流年"])
        self.assertNotIn("未來流年", trimmed)
        self.assertIn("今年流月", trimmed)

        tiny = json.loads(build_brief(*self.report, "流年", limit=10))
        self.assertEqual(tiny["因長度省略"], ["未來流年", "今年流月", "重點宮位"])

    @unittest.skipUnless(HAS_WESTERN, "Install the western extra and ephemeris to check the western summary.")
    def test_flow_year_brief_with_western_keeps_flow_months_within_limit(self):
        from destiny_calculator import calculate_western

        birth, query, charts, errors = self.report
        charts = dict(charts, western=calculate_western(birth, ephemeris_path=EPHEMERIS))
        text = build_brief(birth, query, charts, errors, "流年")
        self.assertLessEqual(len(text), MAX_BRIEF_CHARS)
        brief = json.loads(text)
        self.assertIn("今年流月", brief)
        self.assertNotIn("因長度省略", brief)

    def test_manual_place_name_is_not_sent_for_flow_year(self):
        report = _report(BirthPlace("我家巷口", 24.1, 120.6, "Asia/Taipei"))
        text = build_brief(*report, "流年")
        brief = json.loads(text)
        self.assertIsNone(brief["出生"]["地點"])
        self.assertEqual(brief["出生"]["時區"], "Asia/Taipei")
        self.assertNotIn("我家巷口", text)
        self.assertNotIn("24.1", text)
        self.assertNotIn("120.6", text)

    def test_single_system_flow_months_only_includes_that_system(self):
        report = _report(with_ziwei=False)
        brief = json.loads(build_brief(*report, "流年"))
        self.assertEqual(list(brief["今年流月"]), ["八字"])


class FlowMonthAccuracyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.birth = BirthData(datetime(2000, 8, 16, 4), get_city("臺北"), "female")

    @staticmethod
    def _noon_after(day: str, days: int) -> datetime:
        return datetime.fromisoformat(day) + timedelta(days=days, hours=12)

    def test_each_bazi_month_matches_a_query_made_inside_it(self):
        months = _flow_brief(self.birth, datetime(2026, 7, 1, 12), ("bazi",))["今年流月"]["八字"]
        for month in months:
            with self.subTest(month=month["起"]):
                inside = _flow_brief(self.birth, self._noon_after(month["起"], 10), ("bazi",))
                self.assertEqual(month, inside["八字"]["流月"])

    def test_each_ziwei_month_matches_a_query_made_inside_it(self):
        # 2023 has a leap month, so both halves are checked as well.
        months = _flow_brief(self.birth, datetime(2023, 4, 10, 12), ("ziwei",))["今年流月"]["紫微斗數"]
        for month in months:
            with self.subTest(month=month["月"]):
                chart = calculate_ziwei(self.birth, self._noon_after(month["起"], 5))
                flow = chart.flow_month
                self.assertEqual(month["干支"], flow.gan_zhi)
                self.assertEqual(month["四化"], list(flow.mutagens))
                self.assertEqual(month["命宮"], chart.palaces[flow.palace_names.index("命宮")].name)
                self.assertEqual(month["起"], flow.starts_at.date().isoformat())
                self.assertEqual(month["迄"], flow.ends_at.date().isoformat())

    def test_each_system_changes_year_at_its_own_boundary(self):
        # 立春 2027 falls mid-morning on 02-04 in Taipei; lunar new year is 02-06.
        cases = (
            (datetime(2027, 2, 4, 9), "2026-02-04", "2026-02-17"),
            (datetime(2027, 2, 5, 12), "2027-02-04", "2026-02-17"),
            (datetime(2027, 2, 6, 0), "2027-02-04", "2027-02-06"),
        )
        for local_query, bazi_start, ziwei_start in cases:
            with self.subTest(query=local_query.isoformat()):
                months = _flow_brief(self.birth, local_query)["今年流月"]
                self.assertEqual(months["八字"][0]["起"], bazi_start)
                self.assertEqual(months["紫微斗數"][0]["起"], ziwei_start)
                self.assertEqual(len(months["八字"]), 12)

    def test_daylight_saving_zones_keep_whole_years(self):
        for zone, latitude, longitude in (
            ("America/New_York", 40.7, -74.0),
            ("Australia/Sydney", -33.9, 151.2),
            ("America/Santiago", -33.4, -70.7),
        ):
            birth = BirthData(
                datetime(2000, 8, 16, 4), BirthPlace("測試地", latitude, longitude, zone), "female"
            )
            for local_query in (datetime(2026, 1, 2, 12), datetime(2026, 7, 1, 12)):
                with self.subTest(zone=zone, query=local_query.isoformat()):
                    brief = _flow_brief(birth, local_query)
                    bazi = brief["今年流月"]["八字"]
                    self.assertEqual(len(bazi), 12)
                    self.assertEqual(bazi[0]["起"], brief["八字"]["流年"]["起"])
                    self.assertEqual(bazi[-1]["迄"], brief["八字"]["流年"]["迄"])
                    ziwei = brief["今年流月"]["紫微斗數"]
                    self.assertIn(len(ziwei), (12, 14))
                    self.assertEqual(ziwei[0]["月"], "正月")
                    self.assertEqual(ziwei[-1]["月"], "臘月")
                    for months in (bazi, ziwei):
                        for previous, following in zip(months, months[1:]):
                            self.assertEqual(previous["迄"], following["起"])

    def test_birth_in_second_half_of_leap_month_skips_the_first_half(self):
        birth = BirthData(datetime(2023, 4, 10, 12), get_city("臺北"), "female")
        months = _flow_brief(birth, datetime(2023, 5, 1, 12), ("ziwei",))["今年流月"]["紫微斗數"]
        self.assertEqual(months[0]["月"], "閏二月（後半）")
        self.assertEqual(months[0]["起"], "2023-04-06")
        self.assertEqual(months[-1]["月"], "臘月")

    def test_current_periods_are_unchanged_by_the_wider_range(self):
        report = _report()
        flow = json.loads(build_brief(*report, "流年"))
        overall = json.loads(build_brief(*report, "整體"))
        self.assertEqual(flow["八字"], overall["八字"])
        self.assertEqual(flow["紫微斗數"], overall["紫微斗數"])

    def test_focus_palaces_survive_when_dropping_flow_months_is_enough(self):
        report = _report()
        full = build_brief(*report, "流年")
        without_years = build_brief(*report, "流年", limit=len(full) - 1)
        brief = json.loads(build_brief(*report, "流年", limit=len(without_years) - 1))
        self.assertEqual(brief["因長度省略"], ["未來流年", "今年流月"])
        self.assertNotIn("今年流月", brief)
        self.assertIn("重點宮位", brief)
        self.assertNotIn("仍超過長度上限", brief)


if __name__ == "__main__":
    unittest.main()
