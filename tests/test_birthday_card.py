import json
import unittest
from datetime import date, datetime

from destiny_calculator.birthday_card import (
    burmese_year,
    calculate_birthday_card,
    life_path_number,
    mahabote,
    mahabote_house,
    tarot_birth_cards,
)
from destiny_calculator.export import export_chart_json
from destiny_calculator.models import BirthData, BirthPlace


class LifePathTests(unittest.TestCase):
    # Decoz component method, worked by hand: reduce month, day and year separately
    # (keeping 11 and 22), add them, then reduce the total (keeping 11, 22 and 33).
    def test_plain_reduction(self):
        self.assertEqual(life_path_number(1990, 5, 15), 3)  # 5 + 6 + 1 = 12 → 3

    def test_master_numbers_are_kept(self):
        self.assertEqual(life_path_number(2000, 2, 7), 11)  # 2 + 7 + 2
        self.assertEqual(life_path_number(2002, 9, 9), 22)  # 9 + 9 + 4
        self.assertEqual(life_path_number(2009, 11, 29), 33)  # 11 + 11 + 11

    def test_component_method_differs_from_total_digit_sum(self):
        # Summing every digit of 1982-11-29 gives 33; the component method gives 11 + 11 + 2 = 24 → 6.
        self.assertEqual(life_path_number(1982, 11, 29), 6)


class TarotBirthCardTests(unittest.TestCase):
    # Mary K. Greer: add month + day + year, sum the digits, reduce totals above 22,
    # then keep reducing two-digit cards; 22 is The Fool (0).
    def numbers(self, *date):
        return [card.number for card in tarot_birth_cards(*date)]

    def test_single_card(self):
        self.assertEqual(self.numbers(1990, 5, 15), [3])  # 2010 → 3

    def test_two_cards(self):
        self.assertEqual(self.numbers(1999, 9, 19), [11, 2])  # 2027 → 11 → 2

    def test_sun_wheel_magician(self):
        self.assertEqual(self.numbers(1940, 6, 8), [19, 10, 1])  # 1954 → 19

    def test_twenty_two_is_the_fool_with_the_emperor(self):
        cards = tarot_birth_cards(1950, 8, 8)  # 1966 → 22
        self.assertEqual([c.number for c in cards], [0, 4])
        self.assertEqual([c.name for c in cards], ["愚者", "皇帝"])

    def test_sum_above_twenty_two_reduces_again(self):
        self.assertEqual(self.numbers(1960, 12, 27), [10, 1])  # 1999 → 28 → 10


class MahaboteTests(unittest.TestCase):
    # yan9a/mcal: ME = floor((JDN - 0.5 - MO) / SY); house = (ME - wd) % 7 with wd 0 = Saturday.
    def test_burmese_year_changes_the_day_after_the_atat_day(self):
        # ME 1375 atat time is 2013-04-16 08:10 MMT, so New Year's Day is 04-17.
        self.assertEqual(burmese_year(date(2013, 4, 16)), 1374)
        self.assertEqual(burmese_year(date(2013, 4, 17)), 1375)
        self.assertEqual(burmese_year(date(2000, 1, 1)), 1361)

    def test_published_house_examples(self):
        self.assertEqual(mahabote_house(1342, 2), "Adipati")  # my.wikipedia: ME 1342, Monday
        self.assertEqual(mahabote_house(1346, 5), "Marana")  # dirah: ME 1346, Thursday
        self.assertEqual(mahabote_house(1375, 2), "Atun")  # Saturngod: remainder 3, Monday
        self.assertEqual(mahabote_house(1375, 4), "Puti")  # Saturngod: remainder 3, Wednesday

    def test_sage_asita_wednesday_example_and_rahu_at_noon(self):
        # 1997-01-01 is a Wednesday in ME 1358: Saturn sits in Binga, Mercury in Adipati.
        morning = mahabote(datetime(1997, 1, 1, 11, 59))
        noon = mahabote(datetime(1997, 1, 1, 12, 0))
        self.assertEqual((morning.burmese_year, morning.birth_planet, morning.house), (1358, "水星", "Adipati"))
        self.assertEqual((noon.birth_planet, noon.house), ("羅睺", "Adipati"))
        self.assertEqual(morning.chart[0], ("Binga", "土星"))


class BirthdayCardChartTests(unittest.TestCase):
    def test_uses_the_local_birth_date_and_exports(self):
        place = BirthPlace("New York", 40.71, -74.01, "America/New_York")
        # Late evening in New York is already the next day in Asia; the civil date is what counts.
        chart = calculate_birthday_card(BirthData(datetime(1990, 5, 15, 23, 30), place, "male"))
        self.assertEqual(chart.life_path, 3)
        self.assertEqual([c.name for c in chart.tarot_cards], ["皇后"])
        data = json.loads(export_chart_json(chart))["results"]["birthday_card"]
        self.assertEqual(data["status"], "ok")
        self.assertEqual(data["data"]["life_path"], 3)


if __name__ == "__main__":
    unittest.main()
