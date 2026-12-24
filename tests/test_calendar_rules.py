import ast
import os
import re
import subprocess
import sys
import unittest
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from unittest import mock
from zoneinfo import ZoneInfo

from izthon.util import time_to_index
from lunar_python import Solar

import destiny_calculator
from destiny_calculator import (
    bazi, calendar_rules, chenggu, export, heluo, ninestar, qizheng, time_utils, xiuyao, ziwei,
)
from destiny_calculator.bazi import Pillar, calculate_bazi, pillar
from destiny_calculator.calendar_rules import CALENDAR_TIMEZONE, calendar_datetime, natal_gan_zhi, solar
from destiny_calculator.chenggu import calculate_chenggu
from destiny_calculator.heluo import _yuan_tang, calculate_heluo
from destiny_calculator.models import BirthData, BirthPlace
from destiny_calculator.ninestar import calculate_ninestar
from destiny_calculator.xiuyao import calculate_xiuyao

TAIPEI = BirthPlace("臺北", 25.03, 121.56, "Asia/Taipei")
NEW_YORK = BirthPlace("New York", 40.71, -74.01, "America/New_York")
AUCKLAND = BirthPlace("Auckland", -36.85, 174.76, "Pacific/Auckland")


def _new_york_li_chun_minutes():
    term = Solar.fromYmd(2024, 7, 1).getLunar().getJieQiTable()["立春"]
    instant = calendar_datetime(term).astimezone(ZoneInfo("America/New_York"))
    floor = instant.replace(second=0, microsecond=0, tzinfo=None)
    return floor - timedelta(minutes=1), floor + timedelta(minutes=1)


def _births():
    before, after = _new_york_li_chun_minutes()
    return {
        "taipei li chun minute before": BirthData(datetime(1990, 2, 4, 10, 13), TAIPEI, "male"),
        "taipei li chun minute": BirthData(datetime(1990, 2, 4, 10, 14), TAIPEI, "female"),
        "taipei new year's eve 23:30": BirthData(datetime(2023, 1, 21, 23, 30), TAIPEI, "male"),
        "new york before li chun": BirthData(before, NEW_YORK, "female"),
        "new york after li chun": BirthData(after, NEW_YORK, "male"),
        "dst fold 0": BirthData(datetime(2023, 11, 5, 1, 30), NEW_YORK, "male", fold=0),
        "dst fold 1": BirthData(datetime(2023, 11, 5, 1, 30), NEW_YORK, "female", fold=1),
        "auckland": BirthData(datetime(2000, 6, 15, 12, 0), AUCKLAND, "female"),
    }


class CalendarRulesTests(unittest.TestCase):
    def test_heluo_and_ninestar_survive_a_bazi_failure(self):
        birth = BirthData(datetime(1990, 2, 4, 10, 14), TAIPEI, "female")
        expected_heluo, expected_ninestar = calculate_heluo(birth), calculate_ninestar(birth)
        with mock.patch(
            "destiny_calculator.bazi.find_bazi_relations", side_effect=ValueError("bazi down")
        ):
            with self.assertRaises(ValueError):
                calculate_bazi(birth, birth.local_datetime)
            self.assertEqual(calculate_heluo(birth), expected_heluo)
            self.assertEqual(calculate_ninestar(birth), expected_ninestar)

    def test_natal_gan_zhi_matches_bazi_pillars(self):
        for name, birth in _births().items():
            with self.subTest(name):
                chart = calculate_bazi(birth, birth.local_datetime, fold=birth.fold)
                self.assertEqual(
                    natal_gan_zhi(birth),
                    tuple(p.gan_zhi for p in (chart.year, chart.month, chart.day, chart.hour)),
                )

    def test_heluo_four_pillars_are_the_bazi_pillars(self):
        for name, birth in _births().items():
            with self.subTest(name):
                chart = calculate_bazi(birth, birth.local_datetime, fold=birth.fold)
                self.assertEqual(
                    calculate_heluo(birth).four_pillars,
                    (chart.year, chart.month, chart.day, chart.hour),
                )

    def test_calendar_timezone_is_fixed_utc_plus_8(self):
        self.assertEqual(CALENDAR_TIMEZONE.utcoffset(None), timedelta(hours=8))

    def test_no_system_imports_bazi_private_helpers(self):
        banned = re.compile(
            r"from \.bazi import .*\b(_solar|_calendar_datetime|_pillar|calculate_bazi|CALENDAR_TIMEZONE)\b"
        )
        for module in (heluo, ninestar, chenggu, xiuyao, qizheng):
            for line in Path(module.__file__).read_text(encoding="utf-8").splitlines():
                with self.subTest(module=module.__name__, line=line):
                    self.assertIsNone(banned.search(line))

    def test_solar_and_calendar_datetime_preserve_wall_clock_and_utc_plus_8(self):
        naive = datetime(2026, 2, 4, 4, 2, 8)
        aware_ny = datetime(2026, 2, 3, 15, 2, 59, tzinfo=ZoneInfo("America/New_York"))
        for value in (naive, aware_ny):
            with self.subTest(value=value):
                s = solar(value)
                self.assertEqual(
                    (s.getYear(), s.getMonth(), s.getDay(), s.getHour(), s.getMinute(), s.getSecond()),
                    (value.year, value.month, value.day, value.hour, value.minute, value.second),
                )
                round_tripped = calendar_datetime(s)
                self.assertEqual(round_tripped.tzinfo, CALENDAR_TIMEZONE)
                self.assertEqual(
                    round_tripped.replace(tzinfo=None),
                    value.replace(tzinfo=None),
                )

    def test_natal_gan_zhi_independent_calendar_rules(self):
        # Late-zi sect 2: 23:30 keeps the same day pillar as 22:30, with the next day's 子 hour stem.
        before_zi = natal_gan_zhi(BirthData(datetime(1988, 2, 15, 22, 30), TAIPEI, "male"))
        late_zi = natal_gan_zhi(BirthData(datetime(1988, 2, 15, 23, 30), TAIPEI, "male"))
        early_zi = natal_gan_zhi(BirthData(datetime(1988, 2, 16, 0, 30), TAIPEI, "male"))
        self.assertEqual(before_zi, ("戊辰", "甲寅", "庚子", "丁亥"))
        self.assertEqual(late_zi, ("戊辰", "甲寅", "庚子", "戊子"))
        self.assertEqual(early_zi, ("戊辰", "甲寅", "辛丑", "戊子"))

        # Same UTC instant in Taipei vs New York: year/month match, day/hour stay local civil time.
        taipei_birth = BirthData(datetime(2005, 12, 23, 8, 37), TAIPEI, "male")
        ny_birth = BirthData(datetime(2005, 12, 22, 19, 37), NEW_YORK, "male")
        self.assertEqual(taipei_birth.utc_datetime, ny_birth.utc_datetime)
        t_gz, n_gz = natal_gan_zhi(taipei_birth), natal_gan_zhi(ny_birth)
        self.assertEqual(t_gz[:2], ("乙酉", "戊子"))
        self.assertEqual(n_gz[:2], t_gz[:2])
        self.assertNotEqual(n_gz[2:], t_gz[2:])

        # Non-立春 solar term (寒露): only the month pillar switches at the exact UTC+8 instant.
        hanlu_before = natal_gan_zhi(BirthData(datetime(2026, 10, 8, 14, 29), TAIPEI, "female"))
        hanlu_after = natal_gan_zhi(BirthData(datetime(2026, 10, 8, 14, 30), TAIPEI, "female"))
        self.assertEqual(hanlu_before, ("丙午", "丁酉", "乙卯", "癸未"))
        self.assertEqual(hanlu_after, ("丙午", "戊戌", "乙卯", "癸未"))

        # Overseas 立春 instant: New York 2026-02-03 15:02 vs 15:03 switches year & month only.
        ny_before = natal_gan_zhi(BirthData(datetime(2026, 2, 3, 15, 2), NEW_YORK, "male"))
        ny_after = natal_gan_zhi(BirthData(datetime(2026, 2, 3, 15, 3), NEW_YORK, "male"))
        self.assertEqual(ny_before[:2], ("乙巳", "己丑"))
        self.assertEqual(ny_after[:2], ("丙午", "庚寅"))
        self.assertEqual(ny_before[2:], ny_after[2:])

        # DST fold spanning 立冬 in America/Denver (2038-11-07 01:50:53-06:00): fold switches month only.
        denver = BirthPlace("Denver", 39.74, -104.99, "America/Denver")
        fold0 = natal_gan_zhi(BirthData(datetime(2038, 11, 7, 1, 30), denver, "male", fold=0))
        fold1 = natal_gan_zhi(BirthData(datetime(2038, 11, 7, 1, 30), denver, "male", fold=1))
        self.assertEqual(fold0, ("戊午", "壬戌", "戊子", "癸丑"))
        self.assertEqual(fold1, ("戊午", "癸亥", "戊子", "癸丑"))

    def test_bazi_public_pillar_and_no_private_shims(self):
        self.assertEqual(
            pillar("庚辰", "丙"),
            Pillar(
                gan_zhi="庚辰",
                hidden_stems=("戊", "乙", "癸"),
                elements=("金", "土"),
                stem_ten_god="偏財",
                hidden_ten_gods=("食神", "正印", "正官"),
            ),
        )
        for removed in ("_solar", "_calendar_datetime", "_pillar"):
            with self.subTest(removed=removed):
                self.assertFalse(hasattr(bazi, removed))

    def test_other_systems_do_not_call_calculate_bazi(self):
        birth = BirthData(datetime(1990, 2, 4, 10, 14), TAIPEI, "female")
        solstice_before = BirthData(datetime(1984, 6, 21, 13, 2), TAIPEI, "female")
        solstice_after = BirthData(datetime(1984, 6, 21, 13, 3), TAIPEI, "female")
        expected = (
            calculate_heluo(birth),
            calculate_ninestar(birth),
            calculate_chenggu(birth),
            calculate_xiuyao(birth),
            _yuan_tang(63, 0, solstice_before),
            _yuan_tang(63, 0, solstice_after),
        )
        with mock.patch(
            "destiny_calculator.bazi.calculate_bazi",
            side_effect=AssertionError("must not call calculate_bazi"),
        ):
            self.assertEqual(
                (
                    calculate_heluo(birth),
                    calculate_ninestar(birth),
                    calculate_chenggu(birth),
                    calculate_xiuyao(birth),
                    _yuan_tang(63, 0, solstice_before),
                    _yuan_tang(63, 0, solstice_after),
                ),
                expected,
            )

    def test_heluo_keeps_local_lunar_year_and_leap_month(self):
        # 2023-01-25 is after Lunar New Year (2023-01-22, 癸卯) but before 立春 (2023-02-04, 壬寅).
        between = BirthData(datetime(2023, 1, 25, 12, 0), TAIPEI, "male")
        chart = calculate_heluo(between)
        self.assertEqual(chart.four_pillars[0].gan_zhi, "壬寅")
        first_annual = next(p for p in chart.periods if p.level == 2)
        self.assertEqual(first_annual.year_gan_zhi, "癸卯")

        # 2023-04-01 is 閏二月十一 (negative lunar month); Heluo still matches BaZi pillars.
        leap = BirthData(datetime(2023, 4, 1, 12, 0), TAIPEI, "female")
        leap_heluo = calculate_heluo(leap)
        leap_bazi = calculate_bazi(leap, leap.local_datetime)
        self.assertEqual(
            leap_heluo.four_pillars,
            (leap_bazi.year, leap_bazi.month, leap_bazi.day, leap_bazi.hour),
        )

    def test_package_bazi_imports_and_no_circular_calendar_rules_import(self):
        pkg_dir = Path(calendar_rules.__file__).resolve().parent
        allowed_bazi_importers = {
            "__init__.py",
            "charts.py",
            "export.py",
            "heluo.py",
            "systems.py",
        }
        removed_names = {"_solar", "_calendar_datetime", "_pillar"}

        for path in sorted(pkg_dir.glob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        if path.name == "calendar_rules.py":
                            self.assertNotIn("bazi", alias.name.split("."))
                elif isinstance(node, ast.ImportFrom):
                    mod = node.module or ""
                    imported = {alias.name for alias in node.names}
                    if path.name == "calendar_rules.py":
                        self.assertNotIn("bazi", mod.split("."))
                    if mod == "bazi" or mod.endswith(".bazi"):
                        self.assertIn(
                            path.name,
                            allowed_bazi_importers,
                            f"{path.name} unexpectedly imports from {mod}: {imported}",
                        )
                        if path.name == "heluo.py":
                            self.assertEqual(imported, {"Pillar", "pillar"})
                        self.assertFalse(
                            imported & removed_names,
                            f"{path.name} imports removed bazi helper(s): {imported & removed_names}",
                        )
                elif isinstance(node, ast.Name) and path.name == "bazi.py":
                    self.assertNotIn(
                        node.id,
                        removed_names,
                        f"{path.name} still references {node.id}",
                    )
                elif isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "bazi":
                    self.assertNotIn(
                        node.attr,
                        removed_names | {"CALENDAR_TIMEZONE"},
                        f"{path.name} still accesses bazi.{node.attr}",
                    )

    def test_local_time_rules_live_only_in_calendar_rules(self):
        for name in (
            "AmbiguousTimeError", "NonexistentTimeError", "get_timezone",
            "resolve_local_time", "shift_local_years",
        ):
            with self.subTest(name):
                self.assertTrue(hasattr(calendar_rules, name))
                self.assertFalse(hasattr(time_utils, name))
        self.assertIs(destiny_calculator.resolve_local_time, calendar_rules.resolve_local_time)

    def test_supported_years_bound_local_time(self):
        self.assertEqual((calendar_rules.FIRST_YEAR, calendar_rules.LAST_YEAR), (1900, 2099))
        for value in (datetime(1900, 1, 1), datetime(2099, 12, 31, 23, 59)):
            self.assertEqual(calendar_rules.resolve_local_time(value, "UTC"), value.replace(tzinfo=UTC))
        for year in (1899, 2100):
            with self.subTest(year), self.assertRaises(ValueError):
                calendar_rules.resolve_local_time(datetime(year, 1, 1), "UTC")

    def test_late_zi_belongs_to_the_next_day(self):
        for local in (datetime(2023, 6, 15, 22, 59), datetime(2023, 6, 15)):
            self.assertEqual(calendar_rules.roll_late_zi(local), local)
        for local, expected in (
            (datetime(2023, 6, 15, 23), date(2023, 6, 16)),
            (datetime(2023, 6, 15, 23, 59), date(2023, 6, 16)),
            (datetime(2023, 12, 31, 23), date(2024, 1, 1)),
        ):
            with self.subTest(local):
                self.assertEqual(calendar_rules.roll_late_zi(local).date(), expected)

    def test_hour_branch_index_matches_izthon(self):
        for hour in range(24):
            with self.subTest(hour):
                self.assertEqual(calendar_rules.hour_branch_index(hour), time_to_index(hour) % 12)
        self.assertEqual([calendar_rules.hour_branch_index(h) for h in (22, 23, 0, 1)], [11, 0, 0, 1])

    def test_local_midnight_uses_first_valid_instant_when_skipped(self):
        for day, zone, expected in (
            (date(2018, 11, 4), "America/Sao_Paulo", "2018-11-04T01:00:00-02:00"),
            (date(2018, 11, 4), "Asia/Taipei", "2018-11-04T00:00:00+08:00"),
        ):
            with self.subTest(zone):
                self.assertEqual(calendar_rules.local_midnight(day, ZoneInfo(zone)).isoformat(), expected)

    def test_export_imports_no_private_names_from_chart_modules(self):
        tree = ast.parse(Path(export.__file__).read_text(encoding="utf-8"))
        private = [
            f"{node.module}.{alias.name}"
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom) and node.module in ("bazi", "ziwei")
            for alias in node.names
            if alias.name.startswith("_")
        ]
        self.assertEqual(private, [])

    def test_lunar_engines_agree_around_solar_terms_and_2300(self):
        # 1933, 1954, 1956, 2033 and 2060 are the years where izthon's own lunar table is wrong.
        mismatches = []
        for year in sorted({*range(1901, 2100, 5), 1933, 1954, 1956, 2033, 2060}):
            for term in Solar.fromYmd(year, 7, 1).getLunar().getJieQiTable().values():
                instant = calendar_datetime(term).replace(tzinfo=None)
                if instant.date() > date(2099, 12, 31):
                    continue
                for value in (instant, instant.replace(hour=23, minute=0, second=0)):
                    lunar = solar(value).getLunar()
                    other = calendar_rules.solar_to_lunar(value.date())
                    expected = (lunar.getYear(), abs(lunar.getMonth()), lunar.getDay(), lunar.getMonth() < 0)
                    actual = (other.lunar_year, other.lunar_month, other.lunar_day, other.is_leap)
                    if actual != expected:
                        mismatches.append((value, expected, actual))
        self.assertEqual(mismatches, [])

    def test_only_calendar_rules_imports_izthon_lunar_lite(self):
        importers = set()
        for path in Path(calendar_rules.__file__).resolve().parent.glob("*.py"):
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"), filename=str(path))):
                if isinstance(node, ast.Import):
                    modules = [alias.name for alias in node.names]
                elif isinstance(node, ast.ImportFrom):
                    modules = [node.module or ""]
                else:
                    continue
                if any(f"{name}.".startswith("izthon.lunar_lite.") for name in modules):
                    importers.add(path.name)
        self.assertEqual(importers, {"calendar_rules.py"})

    def test_calendar_rules_alone_fixes_the_izthon_lunar_table(self):
        # Loaded by path: a package import runs __init__, which loads ziwei and hides the problem.
        script = """
import importlib.util, sys
spec = importlib.util.spec_from_file_location("alone", sys.argv[1])
spec.loader.exec_module(importlib.util.module_from_spec(spec))
assert "destiny_calculator" not in sys.modules
from izthon.lunar_lite import constants, convertor
words = {1933: 0x16A95, 1954: 0xA5B0, 1956: 0x52B0, 2033: 0x4AFB, 2060: 0x92E0}
for table in (convertor.LUNAR_INFO, constants.LUNAR_INFO):
    assert {year: table[year - 1900] for year in words} == words
"""
        result = subprocess.run(
            [sys.executable, "-c", script, calendar_rules.__file__],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_lunar_date_reports_year_month_day_and_leap_flag(self):
        for day, expected in (
            (date(1900, 1, 1), (1899, 12, 1, False)),
            (date(2023, 1, 21), (2022, 12, 30, False)),
            (date(2023, 1, 22), (2023, 1, 1, False)),
            (date(2023, 4, 1), (2023, 2, 11, True)),
            (date(2033, 12, 22), (2033, 11, 1, True)),
            (date(2100, 1, 1), (2099, 11, 21, False)),
        ):
            with self.subTest(day):
                self.assertEqual(calendar_rules.lunar_date(day), expected)

    def test_lunar_year_gan_zhi_matches_lunar_python(self):
        for year in range(1900, 2100):
            with self.subTest(year):
                self.assertEqual(
                    calendar_rules.lunar_year_gan_zhi(year),
                    Solar.fromYmd(year, 7, 1).getLunar().getYearInGanZhi(),
                )
        self.assertEqual(calendar_rules.lunar_year_gan_zhi(1899), "己亥")
        self.assertEqual(calendar_rules.lunar_year_gan_zhi(1984), "甲子")

    def test_lunar_month_systems_do_not_decode_leap_months_themselves(self):
        for module in (chenggu, xiuyao, heluo):
            tree = ast.parse(Path(module.__file__).read_text(encoding="utf-8"))
            if module is heluo:  # _new_year reads the month of a Solar date
                tree.body = [n for n in tree.body if getattr(n, "name", None) != "_new_year"]
            with self.subTest(module.__name__):
                self.assertEqual(
                    [n.lineno for n in ast.walk(tree) if isinstance(n, ast.Attribute) and n.attr == "getMonth"],
                    [],
                )

    def test_fresh_interpreter_imports_have_no_cycle(self):
        src_dir = str(Path(calendar_rules.__file__).resolve().parents[1])
        env = {**os.environ, "PYTHONPATH": src_dir}
        for module_name in (
            "destiny_calculator.models",
            "destiny_calculator.calendar_rules",
            "destiny_calculator.time_utils",
        ):
            with self.subTest(module=module_name):
                result = subprocess.run(
                    [sys.executable, "-c", f"import {module_name}"],
                    env=env,
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(result.returncode, 0, result.stderr)

    def test_public_exports_and_removed_private_helpers(self):
        self.assertIs(destiny_calculator.AmbiguousTimeError, calendar_rules.AmbiguousTimeError)
        self.assertIs(destiny_calculator.NonexistentTimeError, calendar_rules.NonexistentTimeError)
        self.assertTrue(callable(bazi.flow_forecast))
        self.assertTrue(callable(ziwei.flow_forecast))
        self.assertFalse(hasattr(bazi, "_flow_forecast"))
        self.assertFalse(hasattr(ziwei, "_flow_forecast"))
        self.assertFalse(hasattr(ziwei, "_midnight"))
        for name in ("DEFAULT_FLOW_YEARS", "MAX_FLOW_YEARS", "validate_flow_years"):
            self.assertTrue(hasattr(time_utils, name))

    def test_supported_year_error_message_is_unchanged(self):
        expected = "Local date must be between 1900-01-01 and 2099-12-31."
        for value in (datetime(1899, 12, 31, 23, 59), datetime(2100, 1, 1, 0, 0)):
            with self.subTest(value=value):
                with self.assertRaises(ValueError) as caught:
                    calendar_rules.resolve_local_time(value, "UTC")
                self.assertEqual(str(caught.exception), expected)

    def test_roll_late_zi_leap_day_and_minute_preservation(self):
        cases = (
            (datetime(2024, 2, 28, 23, 0), datetime(2024, 2, 29, 0, 0)),
            (datetime(2024, 2, 29, 23, 30), datetime(2024, 3, 1, 0, 30)),
            (datetime(2023, 2, 28, 23, 45), datetime(2023, 3, 1, 0, 45)),
            (datetime(2023, 6, 15, 22, 59), datetime(2023, 6, 15, 22, 59)),
        )
        for local, expected in cases:
            with self.subTest(local=local):
                self.assertEqual(calendar_rules.roll_late_zi(local), expected)

    def test_late_zi_2300_applies_only_to_chenggu_and_ziwei(self):
        # 2023-01-21 is 壬寅年臘月三十; 2023-01-22 is 癸卯年正月初一.
        before = BirthData(datetime(2023, 1, 21, 22, 30), TAIPEI, "male")
        late = BirthData(datetime(2023, 1, 21, 23, 30), TAIPEI, "male")
        next_day = BirthData(datetime(2023, 1, 22, 0, 30), TAIPEI, "male")

        # Chenggu rolls 23:00 to the next lunar day (and new year).
        chenggu_late = calculate_chenggu(late)
        self.assertEqual(
            (chenggu_late.year_gan_zhi, chenggu_late.lunar_month, chenggu_late.lunar_day, chenggu_late.hour_branch),
            ("癸卯", 1, 1, "子"),
        )

        # Xiuyao and Heluo stay on the civil day (00:00 boundary).
        xiuyao_before = calculate_xiuyao(before)
        xiuyao_late = calculate_xiuyao(late)
        self.assertEqual(
            (xiuyao_late.lunar_month, xiuyao_late.lunar_day, xiuyao_late.mansion),
            (xiuyao_before.lunar_month, xiuyao_before.lunar_day, xiuyao_before.mansion),
        )
        self.assertEqual((xiuyao_late.lunar_month, xiuyao_late.lunar_day), (12, 30))

        heluo_before = calculate_heluo(before)
        heluo_late = calculate_heluo(late)
        first_year_before = next(p.year_gan_zhi for p in heluo_before.periods if p.level == 2)
        first_year_late = next(p.year_gan_zhi for p in heluo_late.periods if p.level == 2)
        self.assertEqual(first_year_late, first_year_before)
        self.assertEqual(first_year_late, "壬寅")

        # BaZi day pillar stays on the civil day (sect 2), while hour pillar uses 子.
        bazi_before = calculate_bazi(before, before.local_datetime)
        bazi_late = calculate_bazi(late, late.local_datetime)
        bazi_next = calculate_bazi(next_day, next_day.local_datetime)
        self.assertEqual(bazi_late.day.gan_zhi, bazi_before.day.gan_zhi)
        self.assertNotEqual(bazi_late.day.gan_zhi, bazi_next.day.gan_zhi)
        self.assertEqual(bazi_late.hour.gan_zhi, bazi_next.hour.gan_zhi)

    def test_local_midnight_handles_havana_skipped_and_repeated_midnights(self):
        havana = ZoneInfo("America/Havana")
        skipped = calendar_rules.local_midnight(date(2024, 3, 10), havana)
        self.assertEqual(skipped.isoformat(), "2024-03-10T01:00:00-04:00")

        repeated = calendar_rules.local_midnight(date(2024, 11, 3), havana)
        self.assertEqual(repeated.isoformat(), "2024-11-03T00:00:00-04:00")
        self.assertEqual(repeated.fold, 0)

    def test_heluo_and_ziwei_periods_round_trip_in_skipped_midnight_zones(self):
        places = (
            BirthPlace("São Paulo", -23.55, -46.63, "America/Sao_Paulo"),
            BirthPlace("Havana", 23.11, -82.37, "America/Havana"),
        )
        for place in places:
            with self.subTest(timezone=place.timezone):
                birth = BirthData(datetime(2000, 8, 16, 12, 0), place, "female")
                zone = ZoneInfo(place.timezone)
                heluo_chart = calculate_heluo(birth)
                for period in heluo_chart.periods:
                    for boundary in (period.starts_at, period.ends_at):
                        round_trip = boundary.astimezone(UTC).astimezone(zone)
                        self.assertEqual(round_trip.replace(tzinfo=None), boundary.replace(tzinfo=None))

                ziwei_chart = ziwei.calculate_ziwei(birth, datetime(2024, 3, 10, 12, 0))
                forecast = ziwei.flow_forecast(ziwei_chart, (0, 2))
                for period in (*forecast["years"], *forecast["months"]):
                    for boundary in (period.starts_at, period.ends_at):
                        round_trip = boundary.astimezone(UTC).astimezone(zone)
                        self.assertEqual(round_trip.replace(tzinfo=None), boundary.replace(tzinfo=None))

    def test_public_flow_forecast_clamps_at_last_year_boundary(self):
        birth = BirthData(datetime(2098, 6, 15, 12, 0), TAIPEI, "female")
        query = datetime(2099, 6, 15, 12, 0)

        bazi_chart = calculate_bazi(birth, query)
        bazi_fc = bazi.flow_forecast(bazi_chart, (0, 5))
        self.assertEqual(bazi_fc["ends_at"], datetime(calendar_rules.LAST_YEAR + 1, 1, 1, tzinfo=ZoneInfo("Asia/Taipei")))
        self.assertTrue(all(p.starts_at.year <= calendar_rules.LAST_YEAR for p in bazi_chart.luck_periods))

        ziwei_chart = ziwei.calculate_ziwei(birth, query)
        ziwei_fc = ziwei.flow_forecast(ziwei_chart, (0, 5))
        self.assertEqual(
            ziwei_fc["ends_at"],
            calendar_rules.local_midnight(date(calendar_rules.LAST_YEAR + 1, 1, 1), ZoneInfo("Asia/Taipei")),
        )

        with self.assertRaises(ValueError):
            bazi.flow_forecast(bazi_chart, (-1, 1))
        with self.assertRaises(ValueError):
            ziwei.flow_forecast(ziwei_chart, (-1, 1))

    def test_lunar_day_namedtuple_contract_and_boolean_leap_flag(self):
        cases = (
            (date(2023, 1, 22), 2023, 1, 1, False),
            (date(2023, 4, 1), 2023, 2, 11, True),
            (date(2033, 12, 22), 2033, 11, 1, True),
        )
        for day, year, month, lunar_day, is_leap in cases:
            with self.subTest(day=day):
                got = calendar_rules.lunar_date(day)
                self.assertIsInstance(got, calendar_rules.LunarDay)
                self.assertEqual((got.year, got.month, got.day, got.is_leap), (year, month, lunar_day, is_leap))
                self.assertIs(type(got.is_leap), bool)
                self.assertTrue(1 <= got.month <= 12)

    def test_standalone_calendar_rules_converts_corrected_years_without_ziwei(self):
        script = """
import importlib.util, sys
from datetime import date
spec = importlib.util.spec_from_file_location("alone", sys.argv[1])
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
assert "destiny_calculator" not in sys.modules
assert "destiny_calculator.ziwei" not in sys.modules
cases = (
    (date(1933, 7, 22), (1933, 5, 30, True)),
    (date(1954, 11, 25), (1954, 11, 1, False)),
    (date(1956, 12, 2), (1956, 11, 1, False)),
    (date(2033, 8, 25), (2033, 8, 1, False)),
    (date(2033, 12, 22), (2033, 11, 1, True)),
    (date(2060, 4, 30), (2060, 4, 1, False)),
)
for day, expected in cases:
    assert mod.lunar_date(day) == expected
    iz = mod.solar_to_lunar(day)
    assert (iz.lunar_year, iz.lunar_month, iz.lunar_day, iz.is_leap) == expected
    back = mod.lunar_to_solar(f"{expected[0]}-{expected[1]}-{expected[2]}", expected[3])
    assert date(back.solar_year, back.solar_month, back.solar_day) == day
"""
        result = subprocess.run(
            [sys.executable, "-c", script, calendar_rules.__file__],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_moved_izthon_helpers_and_unused_imports_removed(self):
        for removed in ("_fixed_lunar_info", "_LUNAR_INFO_FIXES", "_izthon_constants", "_izthon_convertor"):
            with self.subTest(ziwei_removed=removed):
                self.assertFalse(hasattr(ziwei, removed))
        self.assertIs(ziwei.LunarDate, calendar_rules.LunarDate)
        self.assertIs(ziwei.solar_to_lunar, calendar_rules.solar_to_lunar)
        self.assertIs(ziwei.lunar_to_solar, calendar_rules.lunar_to_solar)
        self.assertFalse(hasattr(heluo, "LunarUtil"))
        self.assertFalse(hasattr(chenggu, "solar"))
        self.assertFalse(hasattr(xiuyao, "solar"))

    def test_pre_1900_01_31_and_2099_12_31_2330_boundaries_across_lunar_systems(self):
        # 1900-01-01 is before izthon's 1900-01-31 floor; lunar-python must still serve all three systems.
        jan1 = BirthData(datetime(1900, 1, 1, 0, 30), TAIPEI, "male")
        cg_jan1 = calculate_chenggu(jan1)
        xy_jan1 = calculate_xiuyao(jan1)
        hl_jan1 = calculate_heluo(jan1)
        self.assertEqual(
            (cg_jan1.year_gan_zhi, cg_jan1.lunar_month, cg_jan1.lunar_day, cg_jan1.leap_month, cg_jan1.hour_branch),
            ("己亥", 12, 1, False, "子"),
        )
        self.assertEqual((xy_jan1.lunar_month, xy_jan1.lunar_day, xy_jan1.leap_month), (12, 1, False))
        first_hl_jan1 = next(p for p in hl_jan1.periods if p.level == 2)
        self.assertEqual(first_hl_jan1.year_gan_zhi, "己亥")
        self.assertEqual(first_hl_jan1.ends_at.date(), date(1900, 1, 31))

        # 1900-01-30 23:30 is 己亥年臘月三十晚子時: chenggu rolls to 庚子年正月初一, xiuyao/heluo do not.
        jan30_late = BirthData(datetime(1900, 1, 30, 23, 30), TAIPEI, "female")
        cg_jan30 = calculate_chenggu(jan30_late)
        xy_jan30 = calculate_xiuyao(jan30_late)
        hl_jan30 = calculate_heluo(jan30_late)
        self.assertEqual(
            (cg_jan30.year_gan_zhi, cg_jan30.lunar_month, cg_jan30.lunar_day, cg_jan30.leap_month, cg_jan30.hour_branch),
            ("庚子", 1, 1, False, "子"),
        )
        self.assertEqual((xy_jan30.lunar_month, xy_jan30.lunar_day, xy_jan30.leap_month), (12, 30, False))
        self.assertEqual(next(p.year_gan_zhi for p in hl_jan30.periods if p.level == 2), "己亥")

        # 2099-12-31 23:30 rolls to 2100-01-01 in chenggu only; xiuyao and heluo stay on 2099-12-31.
        end_late = BirthData(datetime(2099, 12, 31, 23, 30), TAIPEI, "male")
        cg_end = calculate_chenggu(end_late)
        xy_end = calculate_xiuyao(end_late)
        hl_end = calculate_heluo(end_late)
        self.assertEqual(
            (cg_end.year_gan_zhi, cg_end.lunar_month, cg_end.lunar_day, cg_end.leap_month, cg_end.hour_branch),
            ("己未", 11, 21, False, "子"),
        )
        self.assertEqual((xy_end.lunar_month, xy_end.lunar_day, xy_end.leap_month), (11, 20, False))
        annual_end = [p for p in hl_end.periods if p.level == 2]
        self.assertEqual(annual_end[0].year_gan_zhi, "己未")
        self.assertEqual(
            annual_end[-1].year_gan_zhi,
            calendar_rules.lunar_year_gan_zhi(2099 + len(annual_end) - 1),
        )

    def test_leap_month_day_15_late_zi_and_leap_twelfth_wrap_in_chenggu(self):
        # 2034-01-05 is 2033 閏冬月十五; 23:30 rolls to day 16 and weighs as month 12 in chenggu only.
        noon = BirthData(datetime(2034, 1, 5, 12, 0), TAIPEI, "female")
        late = BirthData(datetime(2034, 1, 5, 23, 30), TAIPEI, "female")

        cg_noon = calculate_chenggu(noon)
        cg_late = calculate_chenggu(late)
        xy_late = calculate_xiuyao(late)
        self.assertEqual((cg_noon.lunar_month, cg_noon.lunar_day, cg_noon.leap_month, cg_noon.weighted_month), (11, 15, True, 11))
        self.assertEqual((cg_late.lunar_month, cg_late.lunar_day, cg_late.leap_month, cg_late.weighted_month), (11, 16, True, 12))
        self.assertEqual((xy_late.lunar_month, xy_late.lunar_day, xy_late.leap_month), (11, 15, True))

        # Leap 12th month wraps to weighted_month 1 after the 15th.
        for day, expected_weighted in ((15, 12), (16, 1)):
            with self.subTest(day=day):
                with mock.patch(
                    "destiny_calculator.chenggu.lunar_date",
                    return_value=calendar_rules.LunarDay(2023, 12, day, True),
                ):
                    chart = calculate_chenggu(noon)
                self.assertEqual((chart.lunar_month, chart.leap_month, chart.weighted_month), (12, True, expected_weighted))

    def test_lunar_year_gan_zhi_cycles_beyond_2099(self):
        self.assertEqual(calendar_rules.lunar_year_gan_zhi(2100), "庚申")
        self.assertEqual(calendar_rules.lunar_year_gan_zhi(2104), "甲子")
        for year in range(1899, 2141):
            with self.subTest(year=year):
                self.assertEqual(
                    calendar_rules.lunar_year_gan_zhi(year),
                    calendar_rules.lunar_year_gan_zhi(year + 60),
                )

    def test_lunar_new_year_matches_both_engines_and_goes_past_2100(self):
        self.assertEqual(calendar_rules.lunar_new_year(2025), date(2025, 1, 29))
        self.assertEqual(calendar_rules.lunar_new_year(2102), date(2102, 2, 17))
        for year in (1901, 1933, 1954, 1956, 2000, 2025, 2033, 2060, 2099, 2100):
            with self.subTest(year=year):
                iz = calendar_rules.lunar_to_solar(f"{year}-1-1", False)
                self.assertEqual(
                    calendar_rules.lunar_new_year(year),
                    date(iz.solar_year, iz.solar_month, iz.solar_day),
                )


if __name__ == "__main__":
    unittest.main()
