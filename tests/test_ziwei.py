import json
import unittest
from dataclasses import FrozenInstanceError, asdict
from datetime import UTC, date, datetime, timedelta
from unittest.mock import patch
from zoneinfo import ZoneInfo

from izthon.astro import by_solar, get_config, reset_config, set_config
from izthon.lunar_lite import constants, convertor
from izthon.util import time_to_index
from lunar_python import LunarYear, Solar

from destiny_calculator import (
    AmbiguousTimeError,
    BirthData,
    BirthPlace,
    NonexistentTimeError,
    calculate_chenggu,
    calculate_ziwei,
    export_report_json,
    get_city,
    render_ziwei_svg,
    timing_window,
)
from destiny_calculator import calendar_rules, ziwei
from destiny_calculator.ziwei import _browse_months, _browse_years, decadal_timing


class ZiweiTests(unittest.TestCase):
    def setUp(self):
        self.taipei = get_city("臺北")
        self.birth = BirthData(datetime(2000, 8, 16, 4), self.taipei, "female")

    def test_reference_z01_natal_chart(self):
        chart = calculate_ziwei(self.birth, datetime(2023, 8, 19, 3, 12))
        self.assertEqual(chart.lunar_date, "二〇〇〇年七月十七")
        # The reference profile takes the soul star from the birth-year branch.
        self.assertEqual((chart.soul, chart.body, chart.five_elements_class), ("廉貞", "文昌", "木三局"))
        # The other common school takes the soul star from the Ming palace branch (午 → 破軍).
        self.assertEqual(chart.soul_by_palace, "破軍")
        svg = render_ziwei_svg(chart)
        self.assertIn("命主：年支廉貞／命宮破軍", svg)
        soul = next(p for p in chart.palaces if p.name == "命宮")
        body = next(p for p in chart.palaces if p.is_body_palace)
        self.assertEqual((soul.gan_zhi, body.gan_zhi), ("壬午", "丙戌"))
        self.assertEqual(soul.decadal_age_range, (3, 12))
        self.assertEqual(
            [(p.gan_zhi[-1], tuple(s.name for s in p.major_stars)) for p in chart.palaces],
            [
                ("寅", ("武曲", "天相")), ("卯", ("太陽", "天梁")),
                ("辰", ("七殺",)), ("巳", ("天機",)), ("午", ("紫微",)),
                ("未", ()), ("申", ("破軍",)), ("酉", ()),
                ("戌", ("廉貞", "天府")), ("亥", ("太陰",)),
                ("子", ("貪狼",)), ("丑", ("天同", "巨門")),
            ],
        )
        mutagens = {
            s.mutagen: s.name
            for p in chart.palaces for s in (*p.major_stars, *p.minor_stars)
            if s.mutagen
        }
        self.assertEqual(mutagens, {"祿": "太陽", "權": "武曲", "科": "太陰", "忌": "天同"})
        self.assertEqual(chart.engine_version, "0.2.0")
        self.assertEqual(chart.rule_version, "ziwei-reference-v2")

    def test_reference_z02_flows(self):
        chart = calculate_ziwei(self.birth, datetime(2023, 8, 19, 3, 12))
        self.assertEqual(chart.nominal_age, 24)
        self.assertFalse(chart.is_childhood)
        self.assertEqual((chart.current_luck.index, chart.current_luck.gan_zhi), (2, "庚辰"))
        self.assertEqual((chart.flow_year.index, chart.flow_year.gan_zhi), (1, "癸卯"))
        self.assertEqual((chart.flow_month.index, chart.flow_month.gan_zhi), (3, "庚申"))
        self.assertEqual(chart.flow_month.starts_at.isoformat(), "2023-08-16T00:00:00+08:00")
        self.assertEqual(chart.flow_month.ends_at.isoformat(), "2023-09-15T00:00:00+08:00")
        self.assertEqual(chart.flow_year.mutagens, ("破軍", "巨門", "太陰", "貪狼"))
        for cycle in (chart.current_luck, chart.flow_year, chart.flow_month):
            self.assertEqual(len(cycle.palace_names), 12)
            self.assertEqual(cycle.palace_names[cycle.index], "命宮")
            self.assertEqual(len(cycle.stars), 12)
            self.assertTrue(any(cycle.stars))

    def test_corrected_you_palace_brightness(self):
        cases = (
            (datetime(2005, 12, 23, 5, 30), "太陽", "平"),
            (datetime(2005, 12, 23, 1, 30), "太陰", "旺"),
            (datetime(2023, 3, 22), "七殺", "旺"),
        )
        for local, name, brightness in cases:
            with self.subTest(star=name):
                birth = BirthData(local, self.taipei, "female")
                chart = calculate_ziwei(birth, local)
                palace = next(p for p in chart.palaces if p.gan_zhi[-1] == "酉")
                star = next(s for s in palace.major_stars if s.name == name)
                self.assertEqual(star.brightness, brightness)

    def test_unverified_brightness_is_not_invented(self):
        chart = calculate_ziwei(self.birth, self.birth.local_datetime)
        left = next(s for p in chart.palaces for s in p.minor_stars if s.name == "左輔")
        self.assertEqual(left.brightness, "廟")
        ungraded = {s.name: s for p in chart.palaces for s in p.adjective_stars if s.name in {"天巫", "天廚", "陰煞", "封誥", "臺輔", "月德", "蜚廉", "龍德", "劫煞"}}
        self.assertTrue(all(s.brightness is None for s in ungraded.values()))
        with self.assertRaises(FrozenInstanceError):
            left.brightness = "廟"
        self.assertEqual(len(asdict(chart)["palaces"]), 12)

    def test_lunar_new_year_changes_year_age_and_month_at_midnight(self):
        before = calculate_ziwei(self.birth, datetime(2025, 1, 28, 23, 59, 59))
        after = calculate_ziwei(self.birth, datetime(2025, 1, 29))
        self.assertEqual((before.flow_year.gan_zhi, after.flow_year.gan_zhi), ("甲辰", "乙巳"))
        self.assertEqual((before.nominal_age, after.nominal_age), (25, 26))
        self.assertEqual((before.flow_month.gan_zhi, after.flow_month.gan_zhi), ("丁丑", "戊寅"))
        self.assertEqual(before.flow_year.ends_at, after.flow_year.starts_at)
        self.assertEqual(before.flow_month.ends_at, after.flow_month.starts_at)

    def test_regular_month_boundary(self):
        before = calculate_ziwei(self.birth, datetime(2023, 8, 15, 23, 59, 59))
        after = calculate_ziwei(self.birth, datetime(2023, 8, 16))
        self.assertEqual((before.flow_month.index, after.flow_month.index), (2, 3))
        self.assertEqual((before.flow_month.gan_zhi, after.flow_month.gan_zhi), ("己未", "庚申"))
        self.assertEqual(before.flow_month.ends_at, after.flow_month.starts_at)

    def test_leap_month_has_two_intervals(self):
        first = calculate_ziwei(self.birth, datetime(2025, 7, 25))
        before = calculate_ziwei(self.birth, datetime(2025, 8, 8, 23, 59, 59))
        after = calculate_ziwei(self.birth, datetime(2025, 8, 9))
        next_month = calculate_ziwei(self.birth, datetime(2025, 8, 23))
        self.assertIn("閏六月十五", before.query_lunar_date)
        self.assertEqual((first.flow_month.index, before.flow_month.index), (4, 4))
        self.assertEqual((before.flow_month.gan_zhi, after.flow_month.gan_zhi), ("癸未", "甲申"))
        self.assertEqual(after.flow_month.index, 5)
        self.assertEqual(first.flow_month.starts_at.isoformat(), "2025-07-25T00:00:00+08:00")
        self.assertEqual(before.flow_month.ends_at, after.flow_month.starts_at)
        self.assertEqual(after.flow_month.ends_at, next_month.flow_month.starts_at)

    def test_browse_years_and_months_clip_the_range_and_split_leap_month(self):
        chart = calculate_ziwei(self.birth, datetime(2025, 7, 29, 12, 34))
        with patch("destiny_calculator.ziwei._natal_chart", side_effect=AssertionError):
            first, last = _browse_years(chart, (0, 1))
            first_months = _browse_months(*first[1:])
            last_months = _browse_months(*last[1:])
        self.assertEqual((first[0], last[0]), (2025, 2026))
        self.assertEqual(first[1], chart.query_datetime)
        self.assertEqual(first[2], last[1])
        self.assertEqual(last[1].isoformat(), "2026-02-17T00:00:00+08:00")
        self.assertEqual(last[2].isoformat(), "2026-07-29T12:34:00+08:00")
        self.assertEqual(first_months[0], ("閏六月（前半）", chart.query_datetime, chart.flow_month.ends_at))
        self.assertEqual(first_months[1][0:2], ("閏六月（後半）", chart.flow_month.ends_at))
        self.assertEqual(first_months[1][2].isoformat(), "2025-08-23T00:00:00+08:00")
        self.assertEqual(first_months[-1][2], last_months[0][1])
        self.assertEqual(last_months[-1][2], last[2])

    def test_browse_respects_birth_calendar_and_decade_limits(self):
        for local_birth, query, expected_end in (
            (datetime(2099, 4, 1, 12), datetime(2099, 12, 31, 12), "2100-01-01T00:00:00+08:00"),
            (datetime(1900, 1, 31), datetime(2022, 10, 1, 12), "2024-02-10T00:00:00+08:00"),
        ):
            with self.subTest(query=query):
                birth = BirthData(local_birth, self.taipei, "female")
                chart = calculate_ziwei(birth, query)
                years = _browse_years(chart, (200, 5))
                first, last = years[0], years[-1]
                self.assertEqual(first[1], birth.resolved_datetime)
                self.assertEqual(last[2].isoformat(), expected_end)
                self.assertEqual(_browse_months(*first[1:])[0][1], first[1])
                self.assertEqual(_browse_months(*last[1:])[-1][2], last[2])

    def test_browse_zero_years_keeps_only_the_current_leap_month_half(self):
        chart = calculate_ziwei(self.birth, datetime(2025, 8, 10, 14, 30))
        self.assertEqual(
            _browse_years(chart, (0, 0)),
            ((2025, chart.query_datetime, chart.flow_month.ends_at),),
        )
        self.assertEqual(
            _browse_months(chart.query_datetime, chart.flow_month.ends_at),
            (("閏六月（後半）", chart.query_datetime, chart.flow_month.ends_at),),
        )

    def test_childhood_and_first_decade(self):
        before = calculate_ziwei(self.birth, datetime(2002, 2, 11, 23, 59))
        after = calculate_ziwei(self.birth, datetime(2002, 2, 12))
        self.assertTrue(before.is_childhood)
        self.assertEqual(before.nominal_age, 2)
        self.assertEqual(before.current_luck.index, 0)
        self.assertFalse(after.is_childhood)
        self.assertEqual(after.nominal_age, 3)
        self.assertEqual(after.current_luck.index, 4)

    def test_decade_changes_with_nominal_age(self):
        before = calculate_ziwei(self.birth, datetime(2022, 1, 31, 23, 59))
        after = calculate_ziwei(self.birth, datetime(2022, 2, 1))
        self.assertEqual((before.nominal_age, after.nominal_age), (22, 23))
        self.assertEqual((before.current_luck.index, after.current_luck.index), (3, 2))

    def test_time_branch_boundary_and_late_zi_day(self):
        charts = []
        for local in (datetime(2000, 8, 16, 22, 59), datetime(2000, 8, 16, 23), datetime(2000, 8, 17)):
            birth = BirthData(local, self.taipei, "female")
            charts.append(calculate_ziwei(birth, local))
        placements = [[p.major_stars for p in chart.palaces] for chart in charts]
        self.assertNotEqual(placements[0], placements[1])
        self.assertEqual(placements[1], placements[2])

    def _ziwei(self, local):
        return calculate_ziwei(BirthData(local, self.taipei, "female"), local)

    @staticmethod
    def _ming(chart):
        return next(p.gan_zhi for p in chart.palaces if p.name == "命宮")

    @staticmethod
    def _layout(chart):
        return [[p.gan_zhi, [s.name for s in p.major_stars]] for p in chart.palaces]

    def test_leap_birth_after_fifteenth_uses_next_month_at_every_hour(self):
        noon_15, noon_16 = (self._ziwei(datetime(2023, 4, d, 12)) for d in (5, 6))
        self.assertNotEqual(self._ming(noon_15), self._ming(noon_16))
        # Day 15 is still the current month, even at late zi.
        late_15 = self._ziwei(datetime(2023, 4, 5, 23))
        self.assertEqual(self._ming(late_15), self._ming(self._ziwei(datetime(2023, 4, 5, 0))))
        self.assertEqual((self._ming(late_15), late_15.zi_dou), ("乙卯", "亥"))
        # Day 16 at late zi must agree with the next day's early zi.
        late_16 = self._ziwei(datetime(2023, 4, 6, 23))
        early_17 = self._ziwei(datetime(2023, 4, 7, 0))
        for chart in (late_16, early_17):
            self.assertEqual((self._ming(chart), chart.zi_dou), ("丙辰", "戌"))
        self.assertEqual(self._layout(late_16), self._layout(early_17))

    def test_late_zi_after_leap_fifteenth_matches_next_midnight(self):
        evening = self._ziwei(datetime(2020, 6, 11, 21))
        self.assertEqual((self._ming(evening), evening.zi_dou), ("癸未", "未"))
        late = self._ziwei(datetime(2020, 6, 11, 23))
        self.assertEqual((self._ming(late), late.zi_dou, late.five_elements_class), ("壬午", "申", "木三局"))
        self.assertEqual(self._layout(late), self._layout(self._ziwei(datetime(2020, 6, 12, 0))))
        self.assertEqual(late.lunar_date, "二〇二〇年閏四月二十")

    def test_late_zi_on_last_day_of_leap_month_moves_to_next_month(self):
        late = self._ziwei(datetime(2020, 6, 20, 23))
        next_midnight = self._ziwei(datetime(2020, 6, 21, 0))
        self.assertEqual((self._ming(late), late.zi_dou), ("壬午", "申"))
        self.assertEqual(self._layout(late), self._layout(next_midnight))
        self.assertEqual(late.lunar_date, "二〇二〇年閏四月廿九")

    def test_late_zi_outside_leap_month_is_unchanged(self):
        for local, day in ((datetime(2000, 8, 16, 23), "2000-08-16"), (datetime(2023, 4, 5, 23), "2023-04-05")):
            with self.subTest(local=local):
                chart = self._ziwei(local)
                direct = by_solar(
                    day, 12, "女", fix_leap=True, language="zh-TW",
                    config=ziwei._chart_config(), plate="sky",
                )
                self.assertEqual(self._layout(chart), [
                    [p.heavenly_stem + p.earthly_branch, [s.name for s in p.major_stars]]
                    for p in direct.palaces
                ])
                self.assertEqual(chart.lunar_date, direct.lunar_date.translate(ziwei.TRADITIONAL))
                self.assertEqual(
                    (chart.soul_by_palace, chart.body, chart.five_elements_class),
                    (direct.soul, direct.body, direct.five_elements_class),
                )

    def test_late_zi_after_leap_fifteenth_aligns_body_palace_month_stars_and_flows(self):
        # Verify body palace, month-based stars, full palace layout, and flows for both genders.
        query_zi_cny = datetime(2032, 2, 11, 12)  # 壬子年正月初一
        for gender in ("female", "male"):
            with self.subTest(gender=gender):
                late_birth = BirthData(datetime(2020, 6, 11, 23), self.taipei, gender)
                next_birth = BirthData(datetime(2020, 6, 12, 0), self.taipei, gender)
                late = calculate_ziwei(late_birth, late_birth.local_datetime)
                next_midnight = calculate_ziwei(next_birth, next_birth.local_datetime)

                self.assertEqual(late.palaces, next_midnight.palaces)
                self.assertEqual(
                    (late.soul, late.soul_by_palace, late.body, late.five_elements_class, late.zi_dou),
                    (
                        next_midnight.soul,
                        next_midnight.soul_by_palace,
                        next_midnight.body,
                        next_midnight.five_elements_class,
                        next_midnight.zi_dou,
                    ),
                )

                # Month-based stars (左輔, 右弼) and body palace must move past the day-15 chart.
                day15_late = calculate_ziwei(
                    BirthData(datetime(2020, 6, 6, 23), self.taipei, gender),
                    datetime(2020, 6, 6, 23),
                )
                body_branch = lambda c: next(p.gan_zhi[-1] for p in c.palaces if p.is_body_palace)
                minor_branch = lambda c, star: next(
                    p.gan_zhi[-1] for p in c.palaces if any(s.name == star for s in p.minor_stars)
                )
                self.assertNotEqual(body_branch(late), body_branch(day15_late))
                self.assertNotEqual(minor_branch(late, "左輔"), minor_branch(day15_late, "左輔"))
                self.assertNotEqual(minor_branch(late, "右弼"), minor_branch(day15_late, "右弼"))

                # 23:59 stays shifted with the real lunar date; 22:59 (亥 hour) does not shift.
                late_end = calculate_ziwei(
                    BirthData(datetime(2020, 6, 11, 23, 59), self.taipei, gender),
                    datetime(2020, 6, 11, 23, 59),
                )
                before_zi = calculate_ziwei(
                    BirthData(datetime(2020, 6, 11, 22, 59), self.taipei, gender),
                    datetime(2020, 6, 11, 22, 59),
                )
                self.assertEqual(late_end.palaces, late.palaces)
                self.assertEqual(late_end.lunar_date, "二〇二〇年閏四月二十")
                self.assertNotEqual(before_zi.palaces, late.palaces)

                # Flow month in a 子-year 正月 must land on zi_dou, and forecast must match D+1 00:00.
                late_future = calculate_ziwei(late_birth, query_zi_cny)
                next_future = calculate_ziwei(next_birth, query_zi_cny)
                self.assertEqual(late_future.palaces[late_future.flow_month.index].gan_zhi[-1], late_future.zi_dou)
                self.assertEqual(
                    (late_future.current_luck, late_future.flow_year, late_future.flow_month),
                    (next_future.current_luck, next_future.flow_year, next_future.flow_month),
                )
                late_forecast = json.loads(export_report_json((late_future,), ziwei_years=(0, 1)))["results"]["ziwei"]["data"]["flow_forecast"]
                next_forecast = json.loads(export_report_json((next_future,), ziwei_years=(0, 1)))["results"]["ziwei"]["data"]["flow_forecast"]
                self.assertEqual(late_forecast, next_forecast)

    def test_late_zi_on_thirty_day_leap_month_end_and_render(self):
        late = calculate_ziwei(
            BirthData(datetime(2017, 8, 21, 23), self.taipei, "male"),
            datetime(2017, 8, 21, 23),
        )
        next_midnight = calculate_ziwei(
            BirthData(datetime(2017, 8, 22, 0), self.taipei, "male"),
            datetime(2017, 8, 22, 0),
        )
        self.assertEqual(late.palaces, next_midnight.palaces)
        self.assertEqual(late.zi_dou, next_midnight.zi_dou)
        self.assertEqual(late.lunar_date, "二〇一七年閏六月三十")
        self.assertIn("二〇一七年閏六月三十", render_ziwei_svg(late))

    def test_leap_other_hours_and_lunar_new_year_eve_late_zi_unchanged(self):
        # Non-late-zi hours after leap day 15 must match izthon directly.
        for hour in (0, 1, 3, 5, 7, 9, 11, 13, 15, 17, 19, 21, 22):
            with self.subTest(hour=hour):
                local = datetime(2020, 6, 11, hour)
                chart = self._ziwei(local)
                direct = by_solar(
                    "2020-06-11", time_to_index(hour), "女", fix_leap=True,
                    language="zh-TW", config=ziwei._chart_config(), plate="sky",
                )
                self.assertEqual(self._layout(chart), [
                    [p.heavenly_stem + p.earthly_branch, [s.name for s in p.major_stars]]
                    for p in direct.palaces
                ])
                self.assertEqual(chart.lunar_date, direct.lunar_date.translate(ziwei.TRADITIONAL))
                self.assertEqual(
                    (chart.soul_by_palace, chart.body, chart.five_elements_class),
                    (direct.soul, direct.body, direct.five_elements_class),
                )

        # Non-leap Lunar New Year's Eve at 23:00 must keep 臘月廿九 and match izthon directly.
        lny_eve = self._ziwei(datetime(2025, 1, 28, 23))
        direct_lny = by_solar(
            "2025-01-28", 12, "女", fix_leap=True,
            language="zh-TW", config=ziwei._chart_config(), plate="sky",
        )
        self.assertEqual(lny_eve.lunar_date, "二〇二四年臘月廿九")
        self.assertEqual(self._layout(lny_eve), [
            [p.heavenly_stem + p.earthly_branch, [s.name for s in p.major_stars]]
            for p in direct_lny.palaces
        ])
        self.assertEqual(
            (lny_eve.soul_by_palace, lny_eve.body, lny_eve.five_elements_class),
            (direct_lny.soul, direct_lny.body, direct_lny.five_elements_class),
        )

    def test_birth_date_range_and_long_query_rejection(self):
        birth = BirthData(datetime(1900, 1, 30), self.taipei, "female")
        with self.assertRaisesRegex(ValueError, "1900-01-31"):
            calculate_ziwei(birth, birth.local_datetime)
        for local in (datetime(1900, 1, 31), datetime(2099, 12, 31, 23, 59)):
            with self.subTest(local=local):
                birth = BirthData(local, self.taipei, "female")
                chart = calculate_ziwei(birth, local)
                instant = chart.query_datetime.astimezone(UTC)
                for period in (chart.flow_year, chart.flow_month):
                    self.assertLessEqual(period.starts_at.astimezone(UTC), instant)
                    self.assertGreater(period.ends_at.astimezone(UTC), instant)
        birth = BirthData(datetime(1900, 1, 31), self.taipei, "female")
        with self.assertRaisesRegex(ValueError, "twelve decadal cycles"):
            calculate_ziwei(birth, datetime(2099, 12, 31))

    def test_query_validation_and_dst_fold(self):
        with self.assertRaises(ValueError):
            calculate_ziwei(None)
        with self.assertRaises(ValueError):
            calculate_ziwei(self.birth, datetime(1999, 1, 1))
        birth = BirthData(
            datetime(2000, 8, 16, 4),
            BirthPlace("New York", 40.7, -74, "America/New_York"),
            "female",
        )
        with self.assertRaises(AmbiguousTimeError):
            calculate_ziwei(birth, datetime(2024, 11, 3, 1, 30))
        with self.assertRaises(NonexistentTimeError):
            calculate_ziwei(birth, datetime(2024, 3, 10, 2, 30))
        first = calculate_ziwei(birth, datetime(2024, 11, 3, 1, 30), fold=0)
        second = calculate_ziwei(birth, datetime(2024, 11, 3, 1, 30), fold=1)
        self.assertEqual(second.query_datetime.astimezone(UTC), datetime(2024, 11, 3, 6, 30, tzinfo=UTC))
        self.assertEqual(first.flow_month, second.flow_month)
        self.assertEqual(second.flow_month.starts_at.utcoffset().total_seconds(), -4 * 3600)
        self.assertEqual(second.flow_month.ends_at.utcoffset().total_seconds(), -5 * 3600)

    def test_default_query_uses_birth_timezone(self):
        fixed = datetime(2026, 10, 28, 12, tzinfo=UTC)
        with patch("destiny_calculator.models.datetime") as clock:
            clock.now.return_value = fixed
            chart = calculate_ziwei(self.birth)
        self.assertEqual(chart.query_datetime.isoformat(), "2026-10-28T20:00:00+08:00")

    def test_rules_are_isolated_from_external_engine_configuration(self):
        original = get_config()
        self.addCleanup(set_config, original)
        self.addCleanup(reset_config)
        set_config({
            "algorithm": "zhongzhou", "year_divide": "exact", "horoscope_divide": "exact",
            "age_divide": "birthday", "day_divide": "current",
            "mutagens": {"庚": ["紫微", "天機", "太陽", "武曲"]},
            "brightness": {"紫微": ["陷"] * 12, "左輔": ["陷"] * 12},
        })
        external = get_config()
        chart = calculate_ziwei(self.birth, datetime(2025, 1, 29))
        soul = next(p for p in chart.palaces if p.name == "命宮")
        self.assertEqual(soul.major_stars[0].brightness, "廟")
        self.assertEqual(chart.flow_year.gan_zhi, "乙巳")
        left = next(s for p in chart.palaces for s in p.minor_stars if s.name == "左輔")
        self.assertEqual(left.brightness, "廟")
        sun = next(s for p in chart.palaces for s in p.major_stars if s.name == "太陽")
        self.assertEqual(sun.mutagen, "祿")
        self.assertEqual(get_config(), external)

    def test_reference_empty_star_pairs_and_year_branch_stars(self):
        chart = calculate_ziwei(self.birth, self.birth.local_datetime)
        locations = {
            s.name: (p.gan_zhi[-1], s.brightness)
            for p in chart.palaces for s in p.adjective_stars
        }
        self.assertEqual(locations["截空"], ("午", "廟"))
        self.assertEqual(locations["副截"], ("未", "廟"))
        self.assertEqual(locations["旬空"], ("申", "廟"))
        self.assertEqual(locations["副旬"], ("酉", "廟"))
        self.assertEqual(locations["大耗"], ("亥", "陷"))
        self.assertEqual(locations["龍德"], ("亥", None))
        self.assertEqual(locations["劫煞"], ("巳", None))
        self.assertNotIn("截路", locations)
        self.assertNotIn("空亡", locations)

    def test_empty_star_polarities_across_sexagenary_cycle(self):
        for year in range(1940, 2000):
            with self.subTest(year=year):
                birth = BirthData(datetime(year, 7, 1, 12), self.taipei, "male")
                chart = calculate_ziwei(birth, birth.local_datetime)
                locations = {
                    s.name: "子丑寅卯辰巳午未申酉戌亥".index(p.gan_zhi[-1])
                    for p in chart.palaces for s in p.adjective_stars
                    if s.name in {"截空", "副截", "旬空", "副旬"}
                }
                self.assertEqual(len(locations), 4)
                self.assertEqual(locations["截空"] % 2, (year - 4) % 2)
                self.assertEqual(locations["旬空"] % 2, (year - 4) % 2)
                self.assertEqual(locations["截空"] // 2, locations["副截"] // 2)
                self.assertEqual(locations["旬空"] // 2, locations["副旬"] // 2)
                natal = by_solar(f"{year}-7-1", 6, "男", language="zh-TW", config={"algorithm": "zhongzhou", "year_divide": "normal"})
                primary = next(p.earthly_branch for p in natal.palaces if any(s.name == "截空" for s in p.adjective_stars))
                self.assertEqual(locations["截空"], "子丑寅卯辰巳午未申酉戌亥".index(primary))

    def test_yearly_ages_zi_dou_and_display_names(self):
        chart = calculate_ziwei(self.birth, datetime(2020, 1, 25, 12))
        self.assertEqual(chart.zi_dou, "申")
        self.assertEqual(chart.palaces[chart.flow_month.index].gan_zhi[-1], chart.zi_dou)
        self.assertEqual(chart.palaces[2].yearly_ages[:5], (1, 13, 25, 37, 49))
        self.assertEqual(sorted(age for p in chart.palaces for age in p.yearly_ages), list(range(1, 121)))
        self.assertEqual(next(p for p in chart.palaces if p.name == "交友").gan_zhi, "丁亥")
        self.assertIn("交友", chart.flow_year.palace_names)
        self.assertNotIn("僕役", chart.flow_year.palace_names)
        self.assertEqual(next(p for p in chart.palaces if p.gan_zhi[-1] == "戌").suiqian_12, "歲破")

    def test_calibration_table_uses_canonical_traditional_names(self):
        from destiny_calculator.ziwei import BRIGHTNESS_DATA, DISPLAY_NAMES

        natal = by_solar("2000-8-16", 2, "女", language="zh-TW")
        names = {
            DISPLAY_NAMES.get(s.name, s.name)
            for p in natal.palaces for s in (*p.major_stars, *p.minor_stars, *p.adjective_stars)
        } | {"截空", "副截", "副旬", "大耗"}
        for name, row in BRIGHTNESS_DATA["brightness"].items():
            with self.subTest(star=name):
                self.assertIn(name, names)
                self.assertEqual(len(row), 12)
                self.assertTrue(all(type(value) is int and 0 <= value <= 7 for value in row))
        self.assertIn("MIT License", BRIGHTNESS_DATA["license"])

    def test_decadal_timing_reference(self):
        chart = calculate_ziwei(self.birth, datetime(2023, 8, 19, 3, 12))
        periods = decadal_timing(chart)
        self.assertEqual(len(periods), 10)
        for p in periods:
            self.assertEqual((p.method, p.level), ("ziwei", 1))
        self.assertEqual(periods[0].label, "壬午 · 命宮")
        self.assertEqual(periods[0].starts_at.isoformat(), "2002-02-12T00:00:00+08:00")
        self.assertEqual(periods[0].ends_at.isoformat(), "2012-01-23T00:00:00+08:00")
        self.assertEqual(periods[2].label, "庚辰 · 夫妻")
        self.assertEqual(periods[2].starts_at.date(), date(2022, 2, 1))
        self.assertEqual(periods[2].ends_at.date(), date(2032, 2, 11))
        self.assertEqual(periods[-1].label, "乙酉 · 田宅")
        self.assertEqual(periods[-1].starts_at.date(), date(2092, 2, 7))
        self.assertEqual(periods[-1].ends_at.date(), date(2102, 2, 17))

    def test_decadal_timing_agrees_with_current_luck_at_boundaries(self):
        places = (
            self.taipei,
            BirthPlace("New York", 40.7, -74.0, "America/New_York"),
            BirthPlace("São Paulo", -23.55, -46.63, "America/Sao_Paulo"),
        )
        for place in places:
            with self.subTest(place=place.name):
                birth = BirthData(datetime(2000, 8, 16, 4), place, "female")
                zone = birth.resolved_datetime.tzinfo
                chart = calculate_ziwei(birth, birth.local_datetime)
                periods = decadal_timing(chart)
                self.assertTrue(periods)
                for prev, nxt in zip(periods, periods[1:]):
                    self.assertEqual(prev.ends_at.astimezone(UTC), nxt.starts_at.astimezone(UTC))
                for p in periods:
                    lunar = calendar_rules.lunar_date(p.starts_at.date())
                    self.assertEqual((lunar.month, lunar.day, lunar.is_leap), (1, 1, False))
                for p in periods[:4]:
                    before = (p.starts_at.astimezone(UTC) - timedelta(seconds=1)).astimezone(zone)
                    for probe in (before, p.starts_at):
                        probe_chart = calculate_ziwei(birth, probe.replace(tzinfo=None), fold=probe.fold)
                        window = timing_window(periods, probe_chart.query_datetime, (0, 5))
                        if probe_chart.is_childhood:
                            self.assertEqual(window.current, ())
                        else:
                            self.assertEqual(len(window.current), 1)
                            expected_label = (
                                f"{probe_chart.current_luck.gan_zhi} · "
                                f"{probe_chart.palaces[probe_chart.current_luck.index].name}"
                            )
                            self.assertEqual(window.current[0].label, expected_label)

    def test_decadal_timing_counts_ages_from_the_lunar_birth_year(self):
        # Born in January, and in the late zi hour of 除夕: the civil year is not what counts.
        for born in (datetime(2000, 1, 15, 4), datetime(2000, 2, 4, 23, 30)):
            with self.subTest(born=born):
                birth = BirthData(born, self.taipei, "female")
                periods = decadal_timing(calculate_ziwei(birth, birth.local_datetime))
                self.assertTrue(periods)
                for period in periods[:3]:
                    for probe in (period.starts_at, period.ends_at - timedelta(days=1)):
                        chart = calculate_ziwei(birth, probe.replace(tzinfo=None))
                        self.assertFalse(chart.is_childhood)
                        luck = chart.current_luck
                        self.assertEqual(
                            period.label, f"{luck.gan_zhi} · {chart.palaces[luck.index].name}"
                        )

    def test_decadal_timing_keeps_only_limits_starting_by_the_last_supported_year(self):
        for born, starts in (
            (datetime(2095, 3, 1), [date(2099, 1, 21)]),
            (datetime(2099, 12, 31, 12), []),
        ):
            with self.subTest(born=born):
                birth = BirthData(born, self.taipei, "female")
                periods = decadal_timing(calculate_ziwei(birth, birth.local_datetime))
                self.assertEqual([period.starts_at.date() for period in periods], starts)

    def test_decadal_timing_starts_at_first_valid_instant_when_midnight_is_skipped(self):
        # São Paulo has no skipped midnight on Lunar New Year in 1901-2100, so use Buenos Aires here.
        place = BirthPlace("Buenos Aires", -34.6, -58.38, "America/Argentina/Buenos_Aires")
        birth = BirthData(datetime(1972, 6, 15, 12, 0), place, "female")
        chart = calculate_ziwei(birth, birth.local_datetime)
        periods = decadal_timing(chart)
        self.assertEqual(periods[0].starts_at.isoformat(), "1974-01-23T01:00:00-02:00")


def _lunar_python_word(year):
    """The izthon-style lunar-info word for a lunar year, derived from lunar-python."""
    word = 0
    for month in LunarYear.fromYear(year).getMonths():
        if month.getYear() != year:
            continue
        big = month.getDayCount() == 30
        if month.getMonth() < 0:
            word |= abs(month.getMonth()) | (0x10000 if big else 0)
        elif big:
            word |= 0x10000 >> month.getMonth()
    return word


class ZiweiLunarTableTests(unittest.TestCase):
    def setUp(self):
        self.tz = ZoneInfo("Asia/Taipei")
        self.taipei = get_city("臺北")

    def test_izthon_lunar_table_matches_lunar_python_1900_to_2100(self):
        mismatches = [
            (year, hex(convertor.LUNAR_INFO[year - 1900]), hex(_lunar_python_word(year)))
            for year in range(1900, 2101)
            if convertor.LUNAR_INFO[year - 1900] != _lunar_python_word(year)
        ]
        self.assertEqual(mismatches, [])

    def test_lunar_dates_agree_with_lunar_python_on_sampled_days(self):
        mismatches = []
        for year in range(1900, 2100):
            for month in LunarYear.fromYear(year).getMonths():
                if month.getYear() != year:
                    continue
                first = Solar.fromJulianDay(month.getFirstJulianDay())
                first_day = date(first.getYear(), first.getMonth(), first.getDay())
                leap = month.getMonth() < 0
                offsets = [0, month.getDayCount() - 1] + ([14, 15] if leap else [])
                for offset in offsets:
                    day = first_day + timedelta(days=offset)
                    expected = (year, abs(month.getMonth()), offset + 1, leap)
                    got = calendar_rules.solar_to_lunar(day)
                    actual = (got.lunar_year, got.lunar_month, got.lunar_day, got.is_leap)
                    if actual != expected:
                        mismatches.append((day.isoformat(), actual, expected))
        self.assertEqual(mismatches, [])
        for day, expected in {
            date(1933, 7, 22): (1933, 5, 30, True),
            date(1933, 7, 23): (1933, 6, 1, False),
            date(1954, 11, 25): (1954, 11, 1, False),
            date(1956, 12, 2): (1956, 11, 1, False),
            date(2033, 8, 25): (2033, 8, 1, False),
            date(2033, 12, 22): (2033, 11, 1, True),
            date(2060, 4, 30): (2060, 4, 1, False),
        }.items():
            with self.subTest(day=day):
                got = calendar_rules.solar_to_lunar(day)
                self.assertEqual((got.lunar_year, got.lunar_month, got.lunar_day, got.is_leap), expected)

    def test_ziwei_and_chenggu_agree_on_1954_lunar_day(self):
        birth = BirthData(datetime(1954, 12, 1, 12), self.taipei, "male")
        chart = calculate_ziwei(birth, datetime(2023, 1, 1))
        self.assertEqual(chart.lunar_date, "一九五四年冬月初七")
        ziwei_palace = next(p for p in chart.palaces if any(s.name == "紫微" for s in p.major_stars))
        self.assertEqual(ziwei_palace.gan_zhi[-1], "子")
        self.assertEqual(calculate_chenggu(birth).lunar_day, 7)

    def test_2033_leap_eleventh_month_flow_and_browse(self):
        birth = BirthData(datetime(2000, 8, 16, 4), self.taipei, "female")
        chart = calculate_ziwei(birth, datetime(2033, 12, 25, 12))
        self.assertEqual(chart.query_lunar_date, "二〇三三年閏冬月初四")
        self.assertEqual(chart.flow_month.starts_at.date(), date(2033, 12, 22))
        self.assertEqual(chart.flow_month.ends_at.date(), date(2034, 1, 6))
        months = _browse_months(datetime(2033, 11, 1, tzinfo=self.tz), datetime(2034, 3, 1, tzinfo=self.tz))
        self.assertEqual(
            tuple(label for label, _, _ in months),
            ("十月", "冬月", "閏冬月（前半）", "閏冬月（後半）", "臘月", "正月"),
        )
        self.assertEqual(
            tuple((start.strftime("%m-%d"), end.strftime("%m-%d")) for _, start, end in months),
            (("11-01", "11-22"), ("11-22", "12-22"), ("12-22", "01-06"),
             ("01-06", "01-20"), ("01-20", "02-19"), ("02-19", "03-01")),
        )

    def test_constants_and_convertor_tables_are_both_rebound_and_guard_is_safe(self):
        self.assertEqual(constants.LUNAR_INFO, convertor.LUNAR_INFO)
        reapplied = calendar_rules._fixed_lunar_info(convertor.LUNAR_INFO)
        self.assertIsInstance(reapplied, tuple)
        self.assertEqual(reapplied, convertor.LUNAR_INFO)

        # Simulate a newer izthon that already changed 2033 to a different word, while 1933 is still old.
        synthetic = list(convertor.LUNAR_INFO)
        synthetic[1933 - 1900] = 0x6E95
        synthetic[2033 - 1900] = 0x12345
        original_tuple = tuple(synthetic)
        patched = calendar_rules._fixed_lunar_info(original_tuple)
        self.assertEqual(original_tuple[1933 - 1900], 0x6E95)
        self.assertEqual(patched[1933 - 1900], 0x16A95)
        self.assertEqual(patched[2033 - 1900], 0x12345)

    def test_lunar_to_solar_round_trips_corrected_years(self):
        cases = (
            ((1933, 5, 30, True), date(1933, 7, 22)),
            ((1933, 6, 1, False), date(1933, 7, 23)),
            ((1954, 11, 1, False), date(1954, 11, 25)),
            ((1956, 11, 1, False), date(1956, 12, 2)),
            ((2033, 8, 1, False), date(2033, 8, 25)),
            ((2033, 11, 1, True), date(2033, 12, 22)),
            ((2033, 12, 1, False), date(2034, 1, 20)),
            ((2060, 4, 1, False), date(2060, 4, 30)),
        )
        for (year, month, day, is_leap), expected_solar in cases:
            with self.subTest(lunar=(year, month, day, is_leap)):
                solar = calendar_rules.lunar_to_solar(f"{year}-{month}-{day}", is_leap)
                actual_solar = date(solar.solar_year, solar.solar_month, solar.solar_day)
                self.assertEqual(actual_solar, expected_solar)
                back = calendar_rules.solar_to_lunar(actual_solar)
                self.assertEqual(
                    (back.lunar_year, back.lunar_month, back.lunar_day, back.is_leap),
                    (year, month, day, is_leap),
                )

    def test_ziwei_and_chenggu_agree_across_all_five_corrected_spans(self):
        cases = (
            (datetime(1933, 7, 22, 12), "一九三三年閏五月三十", (5, True, 30)),
            (datetime(1956, 12, 2, 12), "一九五六年冬月初一", (11, False, 1)),
            (datetime(2033, 8, 25, 12), "二〇三三年八月初一", (8, False, 1)),
            (datetime(2033, 12, 22, 12), "二〇三三年閏冬月初一", (11, True, 1)),
            (datetime(2060, 4, 30, 12), "二〇六〇年四月初一", (4, False, 1)),
        )
        for local, expected_text, expected_chenggu in cases:
            with self.subTest(local=local):
                birth = BirthData(local, self.taipei, "female")
                chart = calculate_ziwei(birth, local)
                chenggu = calculate_chenggu(birth)
                self.assertEqual(chart.lunar_date, expected_text)
                self.assertEqual(
                    (chenggu.lunar_month, chenggu.leap_month, chenggu.lunar_day),
                    expected_chenggu,
                )

    def test_2033_regular_eighth_and_leap_eleventh_second_half_flows_and_forecast(self):
        birth = BirthData(datetime(2000, 8, 16, 4), self.taipei, "female")

        # 2033-08-25..2033-09-22 is regular 8th month (not a bogus 閏七月), so it is not split at day 15.
        eighth = calculate_ziwei(birth, datetime(2033, 9, 10, 12))
        self.assertEqual(eighth.query_lunar_date, "二〇三三年八月十七")
        self.assertEqual(eighth.flow_month.starts_at.date(), date(2033, 8, 25))
        self.assertEqual(eighth.flow_month.ends_at.date(), date(2033, 9, 23))

        # Second half of 2033 閏冬月 (days 16..29) advances the flow month palace by 1.
        first_half = calculate_ziwei(birth, datetime(2033, 12, 25, 12))
        second_half = calculate_ziwei(birth, datetime(2034, 1, 10, 12))
        self.assertEqual(second_half.query_lunar_date, "二〇三三年閏冬月二十")
        self.assertEqual(second_half.flow_month.starts_at.date(), date(2034, 1, 6))
        self.assertEqual(second_half.flow_month.ends_at.date(), date(2034, 1, 20))
        self.assertEqual(second_half.flow_month.index, (first_half.flow_month.index + 1) % 12)

        # Flow forecast across 2033-08..2034-08 stays contiguous and uses the corrected month spans.
        start_chart = calculate_ziwei(birth, datetime(2033, 8, 1, 12))
        forecast = ziwei.flow_forecast(start_chart, (0, 1))
        spans = [(m.starts_at.date(), m.ends_at.date()) for m in forecast["months"]]
        for prev, nxt in zip(forecast["months"], forecast["months"][1:]):
            self.assertEqual(prev.ends_at, nxt.starts_at)
        self.assertIn((date(2033, 8, 25), date(2033, 9, 23)), spans)
        self.assertIn((date(2033, 12, 22), date(2034, 1, 6)), spans)
        self.assertIn((date(2034, 1, 6), date(2034, 1, 20)), spans)

    def test_late_zi_rule_on_corrected_leap_months_1933_and_2033(self):
        cases = (
            (datetime(2034, 1, 6, 23), datetime(2034, 1, 7, 0), "二〇三三年閏冬月十六"),
            (datetime(2034, 1, 19, 23), datetime(2034, 1, 20, 0), "二〇三三年閏冬月廿九"),
            (datetime(1933, 7, 22, 23), datetime(1933, 7, 23, 0), "一九三三年閏五月三十"),
        )
        for late_dt, next_dt, expected_lunar in cases:
            with self.subTest(late=late_dt):
                late = calculate_ziwei(BirthData(late_dt, self.taipei, "female"), late_dt)
                next_midnight = calculate_ziwei(BirthData(next_dt, self.taipei, "female"), next_dt)
                self.assertEqual(late.lunar_date, expected_lunar)
                self.assertEqual(late.palaces, next_midnight.palaces)
                self.assertEqual(late.zi_dou, next_midnight.zi_dou)
