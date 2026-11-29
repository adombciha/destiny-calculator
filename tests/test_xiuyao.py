import json
import unittest
from datetime import datetime

from destiny_calculator.export import export_chart_json
from destiny_calculator.models import BirthData, BirthPlace
from destiny_calculator.xiuyao import calculate_xiuyao, mansion_for, relation


class XiuyaoTests(unittest.TestCase):
    def setUp(self):
        self.taipei = BirthPlace("臺北", 25.03, 121.56, "Asia/Taipei")

    def chart(self, *date):
        return calculate_xiuyao(BirthData(datetime(*date, 12, 0), self.taipei, "female"))

    def test_sutra_and_observatory_examples(self):
        # T21n1299: 二月五日生者屬畢宿. NAOJ 暦Wiki: 八月十五日 and 九月十三日 are both 婁.
        self.assertEqual(mansion_for(2, 5), "畢")
        self.assertEqual(mansion_for(8, 15), "婁")
        self.assertEqual(mansion_for(9, 13), "婁")

    def test_published_natal_mansions(self):
        # 八雲院 results; these dates fall on the same lunar day in Chinese and Japanese calendars.
        cases = {
            (1983, 1, 19): "婁", (1975, 6, 4): "婁", (1973, 10, 22): "亢", (1972, 11, 13): "室",
            (1994, 7, 5): "觜", (1954, 9, 21): "張", (1990, 6, 15): "婁",
        }
        for date, mansion in cases.items():
            with self.subTest(date=date):
                self.assertEqual(self.chart(*date).mansion, mansion)

    def test_leap_months_count_from_the_regular_month(self):
        for date, mansion in {(1995, 10, 9): "婁", (2020, 6, 1): "軫", (2023, 4, 1): "星"}.items():
            with self.subTest(date=date):
                chart = self.chart(*date)
                self.assertTrue(chart.leap_month)
                self.assertEqual(chart.mansion, mansion)

    def test_chinese_calendar_differs_from_japanese_kyureki_on_2012_05_01(self):
        # Japanese 旧暦 has 閏三月十一 (八雲院: 翼); the Chinese calendar has 四月十一.
        chart = self.chart(2012, 5, 1)
        self.assertEqual((chart.leap_month, chart.lunar_month, chart.lunar_day, chart.mansion), (False, 4, 11, "角"))

    def test_sanjiu_relations_follow_the_sutra_example(self):
        # T21n1299, natal 畢: 觜榮 參衰 井安 鬼危 柳成 星壞 張友 翼親 軫業 … 女胎.
        expected = dict(zip("觜參井鬼柳星張翼軫", "榮衰安危成壞友親業"), 女="胎", 畢="命")
        for other, name in expected.items():
            with self.subTest(other=other):
                self.assertEqual(relation("畢", other), name)

    def test_chart_lists_all_27_relations_and_exports(self):
        chart = self.chart(1990, 6, 15)
        self.assertEqual(len(chart.relations), 27)
        self.assertEqual(chart.relations[0], ("婁", "命"))
        data = json.loads(export_chart_json(chart))["results"]["xiuyao"]
        self.assertEqual(data["status"], "ok")
        self.assertEqual(data["data"]["mansion"], "婁")


if __name__ == "__main__":
    unittest.main()
