import importlib.util
import json
import unittest
from dataclasses import fields, is_dataclass, replace
from datetime import UTC, datetime, timedelta
from enum import Enum
from pathlib import Path
from unittest.mock import patch

from destiny_calculator import (
    BirthData,
    BirthPlace,
    calculate_bazi,
    calculate_birthday_card,
    calculate_chenggu,
    calculate_heluo,
    calculate_jyotish,
    calculate_ninestar,
    calculate_qizheng,
    calculate_tzolkin,
    calculate_western,
    calculate_xiuyao,
    calculate_ziwei,
    export_chart_json,
    export_report_json,
    get_city,
)
from destiny_calculator.systems import system_of


EPHEMERIS = Path(__file__).resolve().parents[1] / "data" / "ephemeris"
HAS_WESTERN = importlib.util.find_spec("swisseph") is not None and all(
    (EPHEMERIS / name).is_file() for name in ("sepl_18.se1", "semo_18.se1")
)


class ExportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.birth = BirthData(datetime(2000, 8, 16, 4), get_city("臺北"), "female")
        cls.bazi = calculate_bazi(cls.birth, datetime(2026, 10, 28, 12))
        cls.ziwei = calculate_ziwei(cls.birth, datetime(2026, 10, 28, 12))

    def test_report_preserves_time_rules_layers_and_null_values(self):
        stamp = datetime(2026, 10, 28, tzinfo=UTC)
        raw = export_report_json((self.bazi, self.ziwei), generated_at=stamp)
        report = json.loads(raw)
        self.assertIn("臺北", raw)
        self.assertEqual(report["birth"]["utc_datetime"], "2000-08-15T20:00:00+00:00")
        self.assertEqual(report["birth"]["place"]["timezone"], "Asia/Taipei")
        self.assertEqual(report["query_datetime"], "2026-10-28T12:00:00+08:00")
        bazi = report["results"]["bazi"]["data"]
        self.assertEqual(bazi["rule_version"], "bazi-v1")
        forecast = bazi["flow_forecast"]
        self.assertEqual(forecast["starts_at"], report["query_datetime"])
        self.assertEqual(forecast["ends_at"], "2031-10-28T12:00:00+08:00")
        for periods, current in (
            ("years", "flow_year"), ("months", "flow_month"), ("luck_periods", "current_luck"),
        ):
            self.assertEqual(forecast[periods][0], bazi[current])
        ziwei = report["results"]["ziwei"]["data"]
        self.assertEqual(len(ziwei["palaces"]), 12)
        self.assertEqual(len(ziwei["flow_month"]["mutagens"]), 4)
        forecast = ziwei["flow_forecast"]
        self.assertEqual(forecast["starts_at"], report["query_datetime"])
        self.assertEqual(forecast["ends_at"], "2031-10-28T12:00:00+08:00")
        self.assertEqual(forecast["years"][0], ziwei["flow_year"])
        self.assertEqual(forecast["months"][0], ziwei["flow_month"])
        self.assertEqual(
            [period["gan_zhi"] for period in forecast["years"]],
            ["丙午", "丁未", "戊申", "己酉", "庚戌", "辛亥"],
        )
        self.assertTrue(
            any(s["mutagen"] is None for p in ziwei["palaces"] for s in p["major_stars"])
        )
        self.assertEqual(report["results"]["western"]["status"], "not_requested")
        self.assertEqual(raw, export_report_json((self.bazi, self.ziwei), generated_at=stamp))

    def test_bazi_custom_range_matches_both_export_apis(self):
        single = json.loads(export_chart_json(self.bazi, bazi_years=(2, 1)))
        combined = json.loads(
            export_report_json((self.ziwei, self.bazi), ziwei_years=(0, 0), bazi_years=(2, 1))
        )
        forecast = single["results"]["bazi"]["data"]["flow_forecast"]
        self.assertEqual(forecast, combined["results"]["bazi"]["data"]["flow_forecast"])
        self.assertEqual(forecast["starts_at"], "2024-10-28T12:00:00+08:00")
        self.assertEqual(forecast["ends_at"], "2027-10-28T12:00:00+08:00")
        self.assertEqual(combined["results"]["ziwei"]["data"]["flow_forecast"]["years"], [])
        for key in ("years", "months"):
            periods = forecast[key]
            self.assertEqual(
                [period["ends_at"] for period in periods[:-1]],
                [period["starts_at"] for period in periods[1:]],
            )
            self.assertLess(periods[0]["starts_at"], forecast["starts_at"])
            self.assertGreater(periods[-1]["ends_at"], forecast["ends_at"])

    def test_bazi_solar_and_luck_transitions_are_half_open(self):
        for query, layers, before_pillars, after_pillars in (
            (datetime(2026, 2, 4, 4, 2, 8), ("years", "months"), ("乙巳", "己丑"), ("丙午", "庚寅")),
            (datetime(2023, 7, 1), ("luck_periods",), ("壬午",), ("辛巳",)),
        ):
            with self.subTest(query=query):
                chart = calculate_bazi(self.birth, query)
                earlier = json.loads(export_chart_json(chart, bazi_years=(1, 0)))
                later = json.loads(export_chart_json(chart, bazi_years=(0, 1)))
                before = earlier["results"]["bazi"]["data"]["flow_forecast"]
                after = later["results"]["bazi"]["data"]["flow_forecast"]
                instant = chart.query_datetime.isoformat()
                for layer, from_pillar, to_pillar in zip(layers, before_pillars, after_pillars):
                    first, second = before[layer][-1], after[layer][0]
                    self.assertEqual(first["ends_at"], instant)
                    self.assertEqual(second["starts_at"], instant)
                    self.assertEqual(first["pillar"]["gan_zhi"], from_pillar)
                    self.assertEqual(second["pillar"]["gan_zhi"], to_pillar)

    def test_bazi_range_reports_birth_calendar_and_fold_limits(self):
        birth = BirthData(datetime(2099, 4, 1, 12), self.birth.place, "female")
        chart = calculate_bazi(birth, datetime(2099, 12, 31, 12))
        report = json.loads(export_chart_json(chart, bazi_years=(1, 5)))
        forecast = report["results"]["bazi"]["data"]["flow_forecast"]
        self.assertEqual(forecast["requested_starts_at"], "2098-12-31T12:00:00+08:00")
        self.assertEqual(forecast["requested_ends_at"], "2104-12-31T12:00:00+08:00")
        self.assertEqual(forecast["starts_at"], birth.resolved_datetime.isoformat())
        self.assertEqual(forecast["ends_at"], "2100-01-01T00:00:00+08:00")
        self.assertLess(forecast["months"][0]["starts_at"], forecast["starts_at"])
        self.assertGreater(forecast["months"][-1]["ends_at"], forecast["ends_at"])

        local = datetime(2024, 11, 3, 1, 30)
        place = BirthPlace("New York", 40.7, -74, "America/New_York")
        birth = BirthData(local, place, "female", fold=0)
        chart = calculate_bazi(birth, local, fold=1)
        report = json.loads(export_chart_json(chart, bazi_years=(1, 0)))
        forecast = report["results"]["bazi"]["data"]["flow_forecast"]
        self.assertEqual(forecast["starts_at"], "2024-11-03T01:30:00-04:00")
        self.assertEqual(forecast["ends_at"], "2024-11-03T01:30:00-05:00")
        self.assertEqual(len(forecast["years"]), 1)
        self.assertEqual(len(forecast["months"]), 1)
        self.assertEqual(forecast["luck_periods"], [])

    def test_bazi_zero_years_keeps_current_periods(self):
        report = json.loads(export_chart_json(self.bazi, bazi_years=(0, 0)))
        data = report["results"]["bazi"]["data"]
        forecast = data["flow_forecast"]
        self.assertEqual(forecast["starts_at"], forecast["ends_at"])
        self.assertEqual(data["flow_year"]["pillar"]["gan_zhi"], "丙午")
        self.assertEqual(data["flow_month"]["pillar"]["gan_zhi"], "戊戌")
        self.assertEqual(data["current_luck"]["pillar"]["gan_zhi"], "辛巳")
        for key in ("years", "months", "luck_periods"):
            self.assertEqual(forecast[key], [])
        for years in ((-1, 0), (0, 201), (True, 0), (0,), None):
            with self.subTest(years=years), self.assertRaises(ValueError):
                export_chart_json(self.bazi, bazi_years=years)

    def test_ziwei_custom_range_keeps_both_leap_month_segments(self):
        single = json.loads(export_chart_json(self.ziwei, ziwei_years=(2, 5)))
        combined = json.loads(export_report_json((self.bazi, self.ziwei), ziwei_years=(2, 5)))
        forecast = single["results"]["ziwei"]["data"]["flow_forecast"]
        self.assertEqual(forecast, combined["results"]["ziwei"]["data"]["flow_forecast"])
        self.assertEqual(forecast["starts_at"], "2024-10-28T12:00:00+08:00")
        self.assertEqual(forecast["ends_at"], "2031-10-28T12:00:00+08:00")
        months = forecast["months"]
        self.assertEqual(
            [period["ends_at"] for period in months[:-1]],
            [period["starts_at"] for period in months[1:]],
        )
        self.assertEqual(
            [
                (period["starts_at"], period["ends_at"])
                for period in months
                if "2025-07-25" <= period["starts_at"] < "2025-08-23"
            ],
            [
                ("2025-07-25T00:00:00+08:00", "2025-08-09T00:00:00+08:00"),
                ("2025-08-09T00:00:00+08:00", "2025-08-23T00:00:00+08:00"),
            ],
        )
        self.assertLess(months[-1]["starts_at"], forecast["ends_at"])
        self.assertGreaterEqual(months[-1]["ends_at"], forecast["ends_at"])

    def test_ziwei_range_reports_birth_calendar_and_decade_limits(self):
        taipei = self.birth.place
        for local_birth, local_query, expected_end in (
            (datetime(2099, 4, 1, 12), datetime(2099, 12, 31, 12), "2100-01-01T00:00:00+08:00"),
            (datetime(1900, 1, 31), datetime(2022, 10, 1, 12), "2024-02-10T00:00:00+08:00"),
        ):
            with self.subTest(local_query=local_query):
                birth = BirthData(local_birth, taipei, "female")
                chart = calculate_ziwei(birth, local_query)
                report = json.loads(export_chart_json(chart, ziwei_years=(1, 5)))
                forecast = report["results"]["ziwei"]["data"]["flow_forecast"]
                self.assertEqual(forecast["ends_at"], expected_end)
                self.assertGreater(forecast["requested_ends_at"], expected_end)
                self.assertLess(forecast["months"][-1]["starts_at"], expected_end)
                self.assertGreaterEqual(forecast["months"][-1]["ends_at"], expected_end)
                if local_query.year == 2099:
                    self.assertEqual(forecast["starts_at"], birth.resolved_datetime.isoformat())
                    self.assertLess(forecast["requested_starts_at"], forecast["starts_at"])

    def test_ziwei_zero_years_keeps_the_current_periods(self):
        report = json.loads(export_chart_json(self.ziwei, ziwei_years=(0, 0)))
        data = report["results"]["ziwei"]["data"]
        self.assertEqual(data["flow_month"]["gan_zhi"], self.ziwei.flow_month.gan_zhi)
        forecast = data["flow_forecast"]
        self.assertEqual(forecast["starts_at"], forecast["ends_at"])
        self.assertEqual(forecast["years"], [])
        self.assertEqual(forecast["months"], [])
        with self.assertRaises(ValueError):
            export_chart_json(self.ziwei, ziwei_years=(-1, 5))

    def test_single_chart_and_partial_failure_are_distinct(self):
        single = json.loads(export_chart_json(self.bazi))
        self.assertEqual(single["results"]["ziwei"]["status"], "not_requested")
        partial = json.loads(
            export_report_json((self.bazi,), errors={"ziwei": "unsupported range"})
        )
        self.assertEqual(partial["results"]["ziwei"]["status"], "error")
        self.assertEqual(partial["errors"][0]["system"], "ziwei")
        self.assertEqual(partial["results"]["bazi"]["status"], "ok")

    @unittest.skipUnless(HAS_WESTERN, "Install Swiss Ephemeris and data.")
    def test_adds_four_timing_systems_to_single_and_combined_reports(self):
        western, jyotish, qizheng = (
            calculate(self.birth, ephemeris_path=EPHEMERIS)
            for calculate in (calculate_western, calculate_jyotish, calculate_qizheng)
        )
        heluo = calculate_heluo(self.birth)
        query = self.bazi.query_datetime
        options = dict(query_datetime=query, timing_years=(2, 1))
        report = json.loads(export_report_json((self.bazi, self.ziwei, western, jyotish, qizheng, heluo), **options))
        self.assertEqual(report["query_datetime"], query.isoformat())
        methods = {"annual_profections", "firdaria", "releasing_fortune", "releasing_spirit"}
        for name, chart, expected in (
            ("western", western, methods), ("jyotish", jyotish, {"vimshottari"}),
            ("qizheng", qizheng, {"qizheng"}), ("heluo", heluo, {"heluo"}),
        ):
            with self.subTest(name=name):
                result = report["results"][name]["data"]
                timing = result["timing"]
                single = json.loads(export_chart_json(chart, **options))
                self.assertEqual(timing, single["results"][name]["data"]["timing"])
                self.assertEqual(timing["starts_at"], "2024-10-28T12:00:00+08:00")
                self.assertEqual(timing["ends_at"], "2027-10-28T12:00:00+08:00")
                self.assertEqual(expected, {p["method"] for p in timing["current"]})
                for p in timing["current"]:
                    self.assertLessEqual(datetime.fromisoformat(p["starts_at"]), query)
                    self.assertLess(query, datetime.fromisoformat(p["ends_at"]))
                    self.assertIn(p, timing["periods"])
        jyotish_periods = report["results"]["jyotish"]["data"]["timing"]["current"]
        self.assertTrue(all(len(p["lords"]) == p["level"] for p in jyotish_periods))
        legacy = json.loads(export_chart_json(western))
        self.assertEqual(set(legacy["results"]), {"bazi", "ziwei", "western"})
        self.assertNotIn("timing", legacy["results"]["western"]["data"])
        with self.assertRaisesRegex(ValueError, "same birth data and query instant"):
            export_report_json((self.bazi, heluo), query_datetime=query + timedelta(seconds=1))

    @unittest.skipUnless(HAS_WESTERN, "Install Swiss Ephemeris and data.")
    def test_western_timing_failure_is_partial_with_reason(self):
        western = calculate_western(self.birth, ephemeris_path=EPHEMERIS)
        with patch("destiny_calculator.western_timing.calculate_western_timing", side_effect=ValueError("no sun")):
            report = json.loads(export_report_json(
                (western,), query_datetime=self.bazi.query_datetime, timing_years=(0, 5),
            ))
        result = report["results"]["western"]
        self.assertEqual(result["status"], "partial")
        self.assertEqual(result["problems"], {"timing": "no sun"})
        self.assertEqual(result["data"]["timing_error"], "no sun")

    def test_ok_error_and_not_requested_results_omit_problems(self):
        report = json.loads(export_report_json((self.bazi,), errors={"ziwei": "failed"}))
        self.assertEqual(report["results"]["bazi"]["status"], "ok")
        self.assertNotIn("problems", report["results"]["bazi"])
        self.assertEqual(report["results"]["ziwei"], {"status": "error"})
        self.assertEqual(report["results"]["western"], {"status": "not_requested"})

    def test_western_error_skips_timing_calculation(self):
        with patch("destiny_calculator.western_timing.calculate_western_timing") as calc_timing:
            report = json.loads(export_report_json(
                (self.bazi,), errors={"western": "missing ephemeris"}, timing_years=(0, 5),
            ))
        calc_timing.assert_not_called()
        self.assertEqual(report["results"]["western"], {"status": "error"})

    @unittest.skipUnless(HAS_WESTERN, "Install Swiss Ephemeris and data.")
    def test_polar_western_exports_houses_and_combined_problems(self):
        polar_birth = replace(self.birth, place=BirthPlace("Polar test", 89, 0, "UTC"))
        polar = calculate_western(polar_birth, ephemeris_path=EPHEMERIS)
        natal_only = json.loads(export_chart_json(polar))["results"]["western"]
        self.assertEqual(natal_only["status"], "partial")
        self.assertEqual(natal_only["problems"], {"houses": "此地點與時刻的 Placidus 宮位不可用。"})
        self.assertNotIn("timing_error", natal_only["data"])

        with patch("destiny_calculator.western_timing.calculate_western_timing", side_effect=ValueError("no sun")):
            combined = json.loads(export_report_json(
                (polar,), query_datetime=polar_birth.resolved_datetime, timing_years=(0, 5),
            ))["results"]["western"]
        self.assertEqual(combined["status"], "partial")
        self.assertEqual(
            combined["problems"],
            {"houses": "此地點與時刻的 Placidus 宮位不可用。", "timing": "no sun"},
        )
        self.assertEqual(combined["data"]["timing_error"], "no sun")

    def test_every_system_exports_with_catalog_name_and_rule_version(self):
        charts = [
            self.bazi, self.ziwei, calculate_heluo(self.birth), calculate_ninestar(self.birth),
            calculate_xiuyao(self.birth), calculate_tzolkin(self.birth),
            calculate_birthday_card(self.birth), calculate_chenggu(self.birth),
        ]
        if HAS_WESTERN:
            charts += [
                calculate(self.birth, ephemeris_path=EPHEMERIS)
                for calculate in (calculate_western, calculate_jyotish, calculate_qizheng)
            ]
        options = dict(query_datetime=self.bazi.query_datetime, timing_years=(2, 1))
        raw = export_report_json(tuple(charts), **options)
        report = json.loads(raw)
        self.assertEqual(report["schema_version"], "destiny-report-v2")
        self.assertNotIn("rules_version", raw)
        for chart in charts:
            info = system_of(chart)
            with self.subTest(name=info.name):
                result = report["results"][info.name]
                self.assertIn(result["status"], ("ok", "partial"))
                data = result["data"]
                self.assertNotIn("rules_version", data)
                self.assertEqual(data["rule_version"], chart.rule_version)
                self.assertEqual("timing" in data, info.has_periods or info.name == "western")
                single = json.loads(export_chart_json(chart, **options))
                self.assertEqual(single["results"][info.name], result)

    def test_rejects_mixed_births_queries_duplicates_and_conflicting_errors(self):
        others = (
            replace(self.ziwei, query_datetime=self.ziwei.query_datetime + timedelta(seconds=1)),
            replace(self.ziwei, birth=replace(self.birth, gender="male")),
            self.bazi,
        )
        for other in others:
            with self.subTest(other=type(other).__name__), self.assertRaises(ValueError):
                export_report_json((self.bazi, other))
        with self.assertRaises(ValueError):
            export_report_json((self.bazi,), errors={"bazi": "conflicting status"})

    def test_natal_only_and_bazi_ziwei_reports_handle_query_and_timing(self):
        for kwargs in ({}, {"timing_years": (1, 1)}):
            with self.subTest(kwargs=kwargs):
                report = json.loads(export_report_json((self.bazi, self.ziwei), **kwargs))
                self.assertEqual(report["schema_version"], "destiny-report-v2")
                self.assertNotIn("timing", report["results"]["bazi"]["data"])
                self.assertNotIn("timing", report["results"]["ziwei"]["data"])

        ninestar = calculate_ninestar(self.birth)
        natal_report = json.loads(export_chart_json(ninestar))
        self.assertEqual(natal_report["schema_version"], "destiny-report-v2")
        self.assertIsNone(natal_report["query_datetime"])
        self.assertNotIn("timing", natal_report["results"]["ninestar"]["data"])

        heluo = calculate_heluo(self.birth)
        heluo_report = json.loads(export_chart_json(heluo))
        self.assertEqual(heluo_report["query_datetime"], self.birth.resolved_datetime.isoformat())
        self.assertIn("timing", heluo_report["results"]["heluo"]["data"])

        if HAS_WESTERN:
            western = calculate_western(self.birth, ephemeris_path=EPHEMERIS)
            western_report = json.loads(export_chart_json(western))
            self.assertEqual(western_report["schema_version"], "destiny-report-v2")
            self.assertIsNone(western_report["query_datetime"])
            data = western_report["results"]["western"]["data"]
            self.assertNotIn("timing", data)
            self.assertNotIn("rules_version", data)
            self.assertEqual(data["rule_version"], "western-v1")

    def test_results_preserve_catalog_key_order_and_error_validation(self):
        heluo = calculate_heluo(self.birth)
        xiuyao = calculate_xiuyao(self.birth)
        report = json.loads(export_report_json((xiuyao, heluo, self.ziwei, self.bazi)))
        self.assertEqual(
            list(report["results"]),
            ["bazi", "ziwei", "western", "heluo", "xiuyao"],
        )

        with self.assertRaisesRegex(ValueError, r"^Unsupported chart system\.$"):
            export_report_json((object(),))
        with self.assertRaisesRegex(ValueError, r"^A report cannot contain duplicate chart systems\.$"):
            export_report_json((heluo, heluo))
        with self.assertRaisesRegex(
            ValueError, r"^Errors must name a supported system without a successful chart\.$"
        ):
            export_report_json((self.bazi,), errors={"unknown_system": "boom"})

        partial = json.loads(export_report_json((self.bazi,), errors={"heluo": "failed"}))
        self.assertEqual(partial["results"]["heluo"], {"status": "error"})
        self.assertEqual(
            partial["errors"],
            [{"system": "heluo", "code": "calculation_failed", "message": "failed"}],
        )

    def test_rejects_empty_invalid_time_and_nonfinite_data(self):
        for charts in ((), (object(),)):
            with self.assertRaises(ValueError):
                export_report_json(charts)
        with self.assertRaises(ValueError):
            export_report_json((self.bazi,), generated_at=datetime(2026, 1, 1))
        invalid = replace(self.bazi, year=replace(self.bazi.year, elements=(float("nan"), "土")))
        with self.assertRaises(ValueError):
            export_chart_json(invalid)

    @staticmethod
    def _as_json_data(value):
        if isinstance(value, Enum):
            return value.value
        if is_dataclass(value) and not isinstance(value, type):
            return {f.name: ExportTests._as_json_data(getattr(value, f.name)) for f in fields(value)}
        if isinstance(value, (tuple, list)):
            return [ExportTests._as_json_data(item) for item in value]
        if isinstance(value, dict):
            return {key: ExportTests._as_json_data(item) for key, item in value.items()}
        return value

    @staticmethod
    def _relation_field_name(obj) -> str:
        if hasattr(obj, "relations"):
            return "relations"
        known = {
            "birth", "query_datetime", "year", "month", "day", "hour",
            "luck_forward", "luck_start_offset", "luck_starts_at", "luck_periods",
            "current_luck", "flow_year", "flow_month", "engine_version", "rule_version",
            "pillar", "starts_at", "ends_at",
        }
        extra = [f.name for f in fields(obj) if f.name not in known]
        if len(extra) == 1:
            return extra[0]
        raise AssertionError(f"Expected a relation field on {type(obj).__name__}, found extras: {extra}")

    def test_bazi_relations_exported_in_single_and_combined_reports(self):
        stamp = datetime(2026, 10, 28, tzinfo=UTC)
        single_raw = export_chart_json(self.bazi)
        combined_raw = export_report_json((self.bazi, self.ziwei), generated_at=stamp)
        single = json.loads(single_raw)
        combined = json.loads(combined_raw)
        chart_field = self._relation_field_name(self.bazi)
        period_field = self._relation_field_name(self.bazi.flow_year)
        expected_natal = self._as_json_data(getattr(self.bazi, chart_field))
        self.assertIsInstance(expected_natal, list)
        self.assertTrue(expected_natal)

        for raw, report in ((single_raw, single), (combined_raw, combined)):
            self.assertEqual(report["schema_version"], "destiny-report-v2")
            self.assertEqual(report["results"]["bazi"]["status"], "ok")
            bazi = report["results"]["bazi"]["data"]
            self.assertEqual(bazi[chart_field], expected_natal)
            for value in expected_natal[0].values():
                if isinstance(value, str) and value:
                    self.assertIn(value, raw)
            for period_key in ("current_luck", "flow_year", "flow_month"):
                expected_period = self._as_json_data(
                    getattr(getattr(self.bazi, period_key), period_field)
                )
                self.assertIsInstance(bazi[period_key][period_field], list)
                self.assertTrue(expected_period)
                self.assertEqual(bazi[period_key][period_field], expected_period)
            forecast = bazi["flow_forecast"]
            for forecast_key, period_key in (
                ("luck_periods", "current_luck"),
                ("years", "flow_year"),
                ("months", "flow_month"),
            ):
                self.assertEqual(
                    forecast[forecast_key][0][period_field],
                    bazi[period_key][period_field],
                )

        self.assertEqual(
            single["results"]["bazi"]["data"][chart_field],
            combined["results"]["bazi"]["data"][chart_field],
        )
        for period_key in ("current_luck", "flow_year", "flow_month"):
            self.assertEqual(
                single["results"]["bazi"]["data"][period_key][period_field],
                combined["results"]["bazi"]["data"][period_key][period_field],
            )

    def test_bazi_relations_export_handles_none_current_luck(self):
        query = datetime(2001, 1, 1, 12)
        pre_luck_bazi = calculate_bazi(self.birth, query)
        pre_luck_ziwei = calculate_ziwei(self.birth, query)
        self.assertIsNone(pre_luck_bazi.current_luck)
        chart_field = self._relation_field_name(pre_luck_bazi)
        period_field = self._relation_field_name(pre_luck_bazi.flow_year)

        for raw in (
            export_chart_json(pre_luck_bazi),
            export_report_json((pre_luck_bazi, pre_luck_ziwei)),
        ):
            report = json.loads(raw)
            bazi = report["results"]["bazi"]["data"]
            self.assertIsNone(bazi["current_luck"])
            self.assertEqual(
                bazi[chart_field],
                self._as_json_data(getattr(pre_luck_bazi, chart_field)),
            )
            self.assertEqual(
                bazi["flow_year"][period_field],
                self._as_json_data(getattr(pre_luck_bazi.flow_year, period_field)),
            )
            self.assertEqual(
                bazi["flow_month"][period_field],
                self._as_json_data(getattr(pre_luck_bazi.flow_month, period_field)),
            )
            forecast = bazi["flow_forecast"]
            self.assertEqual(
                forecast["years"][0][period_field],
                bazi["flow_year"][period_field],
            )
            self.assertEqual(
                forecast["months"][0][period_field],
                bazi["flow_month"][period_field],
            )
