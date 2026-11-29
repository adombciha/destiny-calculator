import json
import unittest
from datetime import datetime

from lunar_python import Solar

from destiny_calculator.export import export_chart_json
from destiny_calculator.models import BirthData, BirthPlace
from destiny_calculator.ninestar import calculate_ninestar


NUMERALS = "一二三四五六七八九"


class NineStarTests(unittest.TestCase):
    def setUp(self):
        self.taipei = BirthPlace("臺北", 25.03, 121.56, "Asia/Taipei")

    def chart(self, local, place=None):
        return calculate_ninestar(BirthData(local, place or self.taipei, "female"))

    def test_year_star_table(self):
        # 九星早見表: 1990 一白, 1984 七赤, 1998 二黑, 2000 九紫 (each for births after 立春).
        for year, star in ((1990, "一白水星"), (1984, "七赤金星"), (1998, "二黑土星"), (2000, "九紫火星")):
            with self.subTest(year=year):
                self.assertEqual(self.chart(datetime(year, 6, 15, 12)).year_star.name, star)

    def test_li_chun_minute_switches_year_and_month(self):
        # 1990 立春 is 1990-02-04 10:14 UTC+8.
        before = self.chart(datetime(1990, 2, 4, 10, 13))
        after = self.chart(datetime(1990, 2, 4, 10, 14))
        self.assertEqual((before.solar_year, before.year_star.number, before.month_star.number), (1989, 2, 9))
        self.assertEqual((after.solar_year, after.year_star.number, after.month_star.number), (1990, 1, 8))
        self.assertEqual(after.month_star.name, "八白土星")

    def test_other_time_zone_uses_the_solar_term_instant(self):
        new_york = BirthPlace("New York", 40.71, -74.01, "America/New_York")
        # 21:30 EST on 2/3 is 10:30 UTC+8 on 2/4, after 立春.
        self.assertEqual(self.chart(datetime(1990, 2, 3, 21, 30), new_york).year_star.number, 1)
        self.assertEqual(self.chart(datetime(1990, 2, 3, 21, 0), new_york).year_star.number, 2)

    def test_matches_lunar_python_away_from_boundaries(self):
        # lunar-python switches on the term's date, so compare only mid-month instants.
        for year in range(1950, 2050):
            for month in range(1, 13):
                local = datetime(year, month, 15, 12)
                lunar = Solar.fromYmdHms(year, month, 15, 12, 0, 0).getLunar()
                chart = self.chart(local)
                with self.subTest(local=local):
                    self.assertEqual(chart.year_star.number, NUMERALS.index(lunar.getYearNineStar().toString()[0]) + 1)
                    self.assertEqual(chart.month_star.number, NUMERALS.index(lunar.getMonthNineStar().toString()[0]) + 1)

    def test_json_export(self):
        data = json.loads(export_chart_json(self.chart(datetime(1984, 3, 27, 8))))["results"]["ninestar"]
        self.assertEqual(data["status"], "ok")
        self.assertEqual(data["data"]["year_star"]["name"], "七赤金星")
        self.assertEqual(data["data"]["month_star"]["name"], "七赤金星")
        self.assertEqual(data["data"]["rule_version"], "ninestar-kigaku-v1")


if __name__ == "__main__":
    unittest.main()
