import json
import unittest
from datetime import datetime

from destiny_calculator.chenggu import DAY, HOUR, MONTH, YEAR, calculate_chenggu
from destiny_calculator.export import export_chart_json
from destiny_calculator.models import BirthData, BirthPlace


class ChengguTests(unittest.TestCase):
    def setUp(self):
        self.taipei = BirthPlace("臺北", 25.03, 121.56, "Asia/Taipei")

    def chart(self, *args):
        return calculate_chenggu(BirthData(datetime(*args), self.taipei, "male"))

    def test_published_examples(self):
        # wtabcd / cnblogs: 甲子年正月初一子時 = 1.2 + 0.6 + 0.5 + 1.6 = 三兩九錢.
        first = self.chart(1984, 2, 2, 0, 30)
        self.assertEqual((first.weight, first.weight_text), (39, "三兩九錢"))
        # zhunsuan: 1988-08-08 08:00 is 戊辰年六月廿六辰時 = 1.2 + 1.6 + 1.8 + 0.9.
        second = self.chart(1988, 8, 8, 8, 0)
        self.assertEqual((second.year_gan_zhi, second.lunar_month, second.lunar_day, second.hour_branch), ("戊辰", 6, 26, "辰"))
        self.assertEqual((second.weight, second.weight_text), (55, "五兩五錢"))
        # baike: 辛亥年正月初一子時 = 1.7 + 0.6 + 0.5 + 1.6.
        self.assertEqual(self.chart(1971, 1, 27, 0, 30).weight, 44)

    def test_late_zi_hour_counts_as_the_next_day(self):
        chart = self.chart(1990, 1, 26, 23, 30)  # 腊月三十 23:30 → 庚午年正月初一子時
        self.assertEqual((chart.year_gan_zhi, chart.lunar_month, chart.lunar_day, chart.hour_branch), ("庚午", 1, 1, "子"))

    def test_year_changes_at_lunar_new_year(self):
        self.assertEqual(self.chart(1990, 1, 26, 12, 0).year_gan_zhi, "己巳")
        self.assertEqual(self.chart(1990, 1, 27, 12, 0).year_gan_zhi, "庚午")

    def test_leap_month_first_half_uses_the_month_and_second_half_the_next(self):
        # 2020 閏四月: 十四 and 十五 weigh as 四月, 十六 as 五月.
        for day, month in ((5, 4), (6, 4), (7, 5)):
            with self.subTest(day=day):
                chart = self.chart(2020, 6, day, 12, 0)
                self.assertTrue(chart.leap_month)
                self.assertEqual(chart.weighted_month, month)

    def test_tables_are_complete_and_the_range_is_21_to_71(self):
        self.assertEqual((len(YEAR), len(MONTH), len(DAY), len(HOUR)), (60, 12, 30, 12))
        lightest = min(YEAR.values()) + min(MONTH) + min(DAY) + min(HOUR.values())
        heaviest = max(YEAR.values()) + max(MONTH) + max(DAY) + max(HOUR.values())
        self.assertEqual((lightest, heaviest), (21, 71))

    def test_json_export(self):
        data = json.loads(export_chart_json(self.chart(1984, 2, 2, 0, 30)))["results"]["chenggu"]
        self.assertEqual(data["status"], "ok")
        self.assertEqual(data["data"]["weight"], 39)


if __name__ == "__main__":
    unittest.main()
