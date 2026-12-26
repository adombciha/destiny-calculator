import importlib.util
import unittest
from dataclasses import FrozenInstanceError, fields
from datetime import datetime, timedelta
from pathlib import Path

from destiny_calculator import (
    BaziChart,
    BirthData,
    calculate_bazi,
    calculate_chenggu,
    calculate_heluo,
    calculate_jyotish,
    calculate_qizheng,
    calculate_western,
    calculate_ziwei,
    get_city,
)
from destiny_calculator.systems import (
    PART_LABELS,
    SYSTEM_CATALOG,
    TIMING_LEVELS,
    TIMING_SYSTEMS,
    system_of,
    system_status,
    timeline_periods,
)
from destiny_calculator.western import WesternChart
from destiny_calculator.western_timing import calculate_western_timing

EPHEMERIS = Path(__file__).resolve().parents[1] / "data" / "ephemeris"
HAS_WESTERN = importlib.util.find_spec("swisseph") is not None and all(
    (EPHEMERIS / name).is_file() for name in ("sepl_18.se1", "semo_18.se1")
)


class SystemCatalogTests(unittest.TestCase):
    def test_every_emitted_timing_method_has_level_names(self):
        birth = BirthData(datetime(2000, 8, 16, 4), get_city("臺北"), "female")
        charts = [calculate_heluo(birth)]
        if HAS_WESTERN:
            charts += [
                calculate(birth, ephemeris_path=EPHEMERIS)
                for calculate in (calculate_jyotish, calculate_qizheng, calculate_western)
            ]
        for chart in charts:
            info = system_of(chart)
            if info.name == "western":
                through = birth.resolved_datetime + timedelta(days=365 * 40)
                periods = calculate_western_timing(chart, through=through).periods
            else:
                periods = chart.periods
            with self.subTest(name=info.name):
                self.assertTrue(periods)
                for p in periods:
                    self.assertIn(p.method, TIMING_LEVELS)
                    self.assertIn(p.method, info.timing_levels)
                    self.assertTrue(1 <= p.level <= len(TIMING_LEVELS[p.method]))

    def test_unknown_chart_type_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "Unsupported chart system."):
            system_of(object())

    def test_catalog_flags_match_chart_shape(self):
        for info in SYSTEM_CATALOG.values():
            names = {f.name for f in fields(info.chart_type)}
            with self.subTest(name=info.name):
                self.assertEqual(info.has_periods, "periods" in names)
                self.assertEqual(info.uses_query, "query_datetime" in names)

    def test_catalog_order_rule_version_and_immutability(self):
        self.assertEqual(
            list(SYSTEM_CATALOG),
            [
                "bazi", "ziwei", "western", "jyotish", "qizheng", "heluo",
                "ninestar", "birthday_card", "tzolkin", "chenggu", "xiuyao",
            ],
        )
        seen_types = set()
        method_count = 0
        for key, info in SYSTEM_CATALOG.items():
            with self.subTest(name=key):
                self.assertEqual(info.name, key)
                self.assertNotIn(info.chart_type, seen_types)
                seen_types.add(info.chart_type)
                field_names = {f.name for f in fields(info.chart_type)}
                self.assertIn("rule_version", field_names)
                self.assertNotIn("rules_version", field_names)
                self.assertFalse(hasattr(info.chart_type, "rules_version"))
                with self.assertRaises(FrozenInstanceError):
                    info.name = "mutated"
                with self.assertRaises(TypeError):
                    info.timing_levels["mutated"] = ("x",)
                method_count += len(info.timing_levels)
                for method, names in info.timing_levels.items():
                    self.assertEqual(TIMING_LEVELS[method], names)
        self.assertEqual(method_count, len(TIMING_LEVELS))

    def test_timing_systems_maps_every_method_and_is_immutable(self):
        self.assertEqual(set(TIMING_SYSTEMS), set(TIMING_LEVELS))
        self.assertEqual(len(TIMING_SYSTEMS), len(TIMING_LEVELS))
        for method, system_name in TIMING_SYSTEMS.items():
            with self.subTest(method=method):
                self.assertIn(system_name, SYSTEM_CATALOG)
                self.assertIn(method, SYSTEM_CATALOG[system_name].timing_levels)
        with self.assertRaises(TypeError):
            TIMING_SYSTEMS["mutated"] = "bazi"

    def test_system_of_rejects_none_and_chart_class(self):
        for bad in (None, BaziChart):
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, r"^Unsupported chart system\.$"):
                system_of(bad)

    def test_lunar_month_systems_name_their_leap_month_rule_and_source(self):
        for name in ("ziwei", "chenggu", "xiuyao", "heluo"):
            with self.subTest(name=name):
                leap = SYSTEM_CATALOG[name].leap_month
                self.assertIsNotNone(leap)
                self.assertIsInstance(leap.rule, str)
                self.assertTrue(leap.rule)
                self.assertIsInstance(leap.source, str)
                self.assertTrue(leap.source)
        self.assertEqual(SYSTEM_CATALOG["heluo"].leap_month.source, "未查證")
        self.assertIn("十五日", SYSTEM_CATALOG["chenggu"].leap_month.rule)

    def test_solar_term_and_solar_systems_have_no_leap_month_rule(self):
        for name in ("bazi", "ninestar", "qizheng", "western", "jyotish", "tzolkin", "birthday_card"):
            with self.subTest(name=name):
                self.assertIsNone(SYSTEM_CATALOG[name].leap_month)

    def test_timeline_periods_cover_bazi_and_ziwei_without_changing_export_flags(self):
        birth = BirthData(datetime(2000, 8, 16, 4), get_city("臺北"), "female")
        query = datetime(2026, 10, 28, 12)
        for chart in (calculate_bazi(birth, query), calculate_ziwei(birth, query)):
            info = system_of(chart)
            periods = timeline_periods(chart)
            with self.subTest(name=info.name):
                self.assertTrue(periods)
                self.assertFalse(info.has_periods)
                for p in periods:
                    self.assertIn(p.method, info.timing_levels)
                    self.assertTrue(1 <= p.level <= len(info.timing_levels[p.method]))
        heluo = calculate_heluo(birth)
        self.assertEqual(timeline_periods(heluo), heluo.periods)
        self.assertEqual(timeline_periods(calculate_chenggu(birth)), ())


class SystemStatusTests(unittest.TestCase):
    @staticmethod
    def fake_western(house_status):
        chart = object.__new__(WesternChart)
        object.__setattr__(chart, "house_status", house_status)
        return chart

    def test_status_error_carries_reason(self):
        status = system_status(None, error="boom")
        self.assertEqual((status.state, status.error), ("error", "boom"))

    def test_status_ok_for_non_western_chart(self):
        birth = BirthData(datetime(2000, 8, 16, 4), get_city("臺北"), "female")
        status = system_status(calculate_bazi(birth, datetime(2026, 10, 28, 12)))
        self.assertEqual(status.state, "ok")
        self.assertEqual(status.problems, {})

    def test_western_status_names_failed_parts(self):
        status = system_status(self.fake_western("unavailable"), timing_error="x")
        self.assertEqual(status.state, "partial")
        self.assertEqual(set(status.problems), {"houses", "timing"})
        self.assertEqual(status.problems["timing"], "x")
        self.assertEqual(PART_LABELS["timing"], "時間主星")
        self.assertEqual(PART_LABELS["houses"], "宮位")

    def test_western_with_houses_and_no_timing_error_is_ok(self):
        self.assertEqual(system_status(self.fake_western("ok")).state, "ok")

    def test_status_error_defaults_reason_and_is_immutable(self):
        status = system_status(None)
        self.assertEqual((status.state, status.error, dict(status.problems)), ("error", "", {}))
        with self.assertRaises(FrozenInstanceError):
            status.state = "ok"
        with self.assertRaises(TypeError):
            status.problems["x"] = "y"
        with self.assertRaises(TypeError):
            PART_LABELS["x"] = "y"

    def test_western_partial_status_for_single_failed_part(self):
        houses_only = system_status(self.fake_western("unavailable"))
        self.assertEqual(houses_only.state, "partial")
        self.assertIsNone(houses_only.error)
        self.assertEqual(dict(houses_only.problems), {"houses": "此地點與時刻的 Placidus 宮位不可用。"})
        with self.assertRaises(TypeError):
            houses_only.problems["timing"] = "mutated"

        timing_only = system_status(self.fake_western("ok"), timing_error="no sun")
        self.assertEqual(timing_only.state, "partial")
        self.assertIsNone(timing_only.error)
        self.assertEqual(dict(timing_only.problems), {"timing": "no sun"})

    def test_non_western_chart_ignores_error_and_timing_error(self):
        birth = BirthData(datetime(2000, 8, 16, 4), get_city("臺北"), "female")
        chart = calculate_bazi(birth, datetime(2026, 10, 28, 12))
        status = system_status(chart, error="ignored", timing_error="ignored")
        self.assertEqual(status.state, "ok")
        self.assertIsNone(status.error)
        self.assertEqual(dict(status.problems), {})


if __name__ == "__main__":
    unittest.main()
