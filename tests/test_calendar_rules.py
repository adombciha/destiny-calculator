import ast
import re
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock
from zoneinfo import ZoneInfo

from lunar_python import Solar

from destiny_calculator import bazi, calendar_rules, chenggu, heluo, ninestar, qizheng, xiuyao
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


if __name__ == "__main__":
    unittest.main()
