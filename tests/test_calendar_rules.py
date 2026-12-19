import re
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock
from zoneinfo import ZoneInfo

from lunar_python import Solar

from destiny_calculator import chenggu, heluo, ninestar, qizheng, xiuyao
from destiny_calculator.bazi import calculate_bazi
from destiny_calculator.calendar_rules import CALENDAR_TIMEZONE, calendar_datetime, natal_gan_zhi
from destiny_calculator.heluo import calculate_heluo
from destiny_calculator.models import BirthData, BirthPlace
from destiny_calculator.ninestar import calculate_ninestar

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


if __name__ == "__main__":
    unittest.main()
