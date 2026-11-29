import json
import unittest
from datetime import date, datetime

from destiny_calculator.export import export_chart_json
from destiny_calculator.models import BirthData, BirthPlace
from destiny_calculator.tzolkin import calculate_tzolkin, dreamspell_kin, traditional_day


class TraditionalTests(unittest.TestCase):
    def test_end_of_thirteenth_baktun(self):
        # GMT 584283: 2012-12-21 is 13.0.0.0.0 4 Ajaw 3 K'ank'in.
        day = traditional_day(date(2012, 12, 21))
        self.assertEqual(day.long_count, (13, 0, 0, 0, 0))
        self.assertEqual((day.tone, day.sign), (4, "Ajaw"))
        self.assertEqual((day.haab_day, day.haab_month), (3, "K'ank'in"))

    def test_published_dates(self):
        # NMAI: 2000-01-01; Wikipedia Tzolk'in: 2005-01-01 is 5 Muluk; the rest are Rosetta Code's GMT table.
        cases = {
            date(2000, 1, 1): ((12, 19, 6, 15, 2), 11, "Ik'", 10, "K'ank'in"),
            date(2004, 6, 19): ((12, 19, 11, 6, 13), 4, "B'en", 16, "Sotz'"),
            date(2012, 12, 18): ((12, 19, 19, 17, 17), 1, "Kab'an", 0, "K'ank'in"),
            date(2019, 1, 19): ((13, 0, 6, 3, 0), 1, "Ajaw", 13, "Muwan"),
            date(2019, 3, 27): ((13, 0, 6, 6, 7), 3, "Manik'", 0, "Wayeb'"),
            date(2020, 2, 29): ((13, 0, 7, 5, 6), 4, "Kimi", 14, "K'ayab"),
            date(2020, 3, 1): ((13, 0, 7, 5, 7), 5, "Manik'", 15, "K'ayab"),
        }
        for value, expected in cases.items():
            with self.subTest(value=value):
                day = traditional_day(value)
                self.assertEqual((day.long_count, day.tone, day.sign, day.haab_day, day.haab_month), expected)
        day = traditional_day(date(2005, 1, 1))
        self.assertEqual((day.tone, day.sign), (5, "Muluk"))

    def test_next_day_advances_every_cycle(self):
        day = traditional_day(date(2012, 12, 22))
        self.assertEqual(day.long_count, (13, 0, 0, 0, 1))
        self.assertEqual((day.tone, day.sign), (5, "Imix"))
        self.assertEqual((day.haab_day, day.haab_month), (4, "K'ank'in"))


class DreamspellTests(unittest.TestCase):
    def test_published_anchors(self):
        self.assertEqual(dreamspell_kin(date(1987, 7, 26)).kin, 34)  # White Galactic Wizard
        self.assertEqual(dreamspell_kin(date(2012, 12, 21)).kin, 207)  # Blue Crystal Hand

    def test_more_published_kin(self):
        # Wikipedia: 2005-01-01 is 2 Etznab (Kin 158); yokai.jp year bearers on 26 July.
        self.assertEqual(dreamspell_kin(date(2005, 1, 1)).kin, 158)
        self.assertEqual(dreamspell_kin(date(2012, 7, 26)).kin, 59)
        self.assertEqual(dreamspell_kin(date(2024, 7, 26)).kin, 19)
        # 29 February is 0.0 Hunab Ku, so 28 February and 1 March are consecutive kin.
        self.assertEqual((dreamspell_kin(date(2024, 2, 28)).kin, dreamspell_kin(date(2024, 3, 1)).kin), (131, 132))

    def test_names(self):
        kin = dreamspell_kin(date(1987, 7, 26))
        self.assertEqual((kin.tone, kin.tone_name, kin.seal), (8, "銀河", "白巫師"))
        hand = dreamspell_kin(date(2012, 12, 21))
        self.assertEqual((hand.tone, hand.tone_name, hand.seal), (12, "水晶", "藍手"))

    def test_leap_day_shares_the_kin_of_february_28(self):
        feb28, feb29, mar1 = (dreamspell_kin(d) for d in (date(2000, 2, 28), date(2000, 2, 29), date(2000, 3, 1)))
        self.assertEqual(feb29.kin, feb28.kin)
        self.assertEqual(mar1.kin, feb28.kin % 260 + 1)

    def test_dates_before_the_anchor(self):
        # One 260-day cycle before the anchor returns to Kin 34 when no leap day intervenes.
        self.assertEqual(dreamspell_kin(date(1986, 11, 8)).kin, 34)


class ChartTests(unittest.TestCase):
    def test_both_methods_use_the_civil_birth_date_and_export(self):
        place = BirthPlace("臺北", 25.03, 121.56, "Asia/Taipei")
        chart = calculate_tzolkin(BirthData(datetime(2012, 12, 21, 23, 59), place, "female"))
        self.assertEqual(chart.traditional.long_count, (13, 0, 0, 0, 0))
        self.assertEqual(chart.dreamspell.kin, 207)
        data = json.loads(export_chart_json(chart))["results"]["tzolkin"]
        self.assertEqual(data["status"], "ok")
        self.assertEqual(data["data"]["dreamspell"]["kin"], 207)
        self.assertEqual(data["data"]["traditional"]["sign"], "Ajaw")


if __name__ == "__main__":
    unittest.main()
