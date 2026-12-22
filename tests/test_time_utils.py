import unittest
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from destiny_calculator import (
    BirthData,
    calculate_bazi,
    calculate_ziwei,
    export_chart_json,
    get_city,
)
from destiny_calculator.calendar_rules import shift_local_years
from destiny_calculator.time_utils import MAX_FLOW_YEARS, validate_flow_years
from destiny_calculator.timing import timing_bounds

TP = ZoneInfo("Asia/Taipei")
NY = ZoneInfo("America/New_York")


KEYED_YEARS = {}
KEYED_YEARS[0] = "a"
KEYED_YEARS[1] = "b"
BAD_EXPORT_YEARS = (5, None, KEYED_YEARS, range(2))


class FlowYearsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.birth = BirthData(datetime(2000, 8, 16, 4), get_city("臺北"), "female")
        cls.query = datetime(2026, 10, 28, 12)

    def test_validate_flow_years_accepts_two_bounded_integers(self):
        for years in ((0, 0), (2, 5), [1, MAX_FLOW_YEARS]):
            with self.subTest(years=years):
                result = validate_flow_years(years, "msg")
                self.assertIsInstance(result, tuple)
                self.assertEqual(result, tuple(years))
                self.assertEqual([type(value) for value in result], [int, int])

    def test_validate_flow_years_rejects_malformed_input_with_given_message(self):
        bad_inputs = (
            5, None, (0,), (1, 2, 3), (-1, 0), (0, MAX_FLOW_YEARS + 1),
            (True, 0), (0.0, 1), "ab", KEYED_YEARS, range(2),
        )
        for years in bad_inputs:
            with self.subTest(years=years):
                with self.assertRaises(ValueError) as caught:
                    validate_flow_years(years, "custom message")
                self.assertEqual(str(caught.exception), "custom message")

    def test_ziwei_export_rejects_non_sequence_years_with_value_error(self):
        chart = calculate_ziwei(self.birth, self.query)
        for years in BAD_EXPORT_YEARS:
            with self.subTest(years=years):
                with self.assertRaises(ValueError):
                    export_chart_json(chart, ziwei_years=years)

    def test_bazi_export_and_timing_bounds_reject_the_same_inputs(self):
        chart = calculate_bazi(self.birth, self.query)
        for years in BAD_EXPORT_YEARS:
            with self.subTest(years=years):
                with self.assertRaises(ValueError):
                    export_chart_json(chart, bazi_years=years)
                with self.assertRaises(ValueError):
                    timing_bounds(self.query.replace(tzinfo=UTC), years)

class ShiftLocalYearsTests(unittest.TestCase):
    def test_zero_shift_returns_the_same_instant_including_fold(self):
        ambiguous = datetime(2023, 11, 5, 1, 30, tzinfo=NY, fold=1)
        result = shift_local_years(ambiguous, 0)
        self.assertIs(result, ambiguous)
        self.assertEqual(result.fold, 1)

    def test_leap_day_clamps_to_february_28_in_common_years_and_keeps_it_in_leap_years(self):
        leap_day = datetime(2000, 2, 29, 12, tzinfo=TP)
        for years, expected in (
            (1, "2001-02-28T12:00:00+08:00"),
            (4, "2004-02-29T12:00:00+08:00"),
            (-1, "1999-02-28T12:00:00+08:00"),
        ):
            with self.subTest(years=years):
                self.assertEqual(shift_local_years(leap_day, years).isoformat(), expected)

    def test_local_time_skipped_by_dst_moves_forward_to_a_real_instant(self):
        result = shift_local_years(datetime(2023, 3, 10, 2, 30, tzinfo=NY), 1)
        self.assertEqual(result.isoformat(), "2024-03-10T03:30:00-04:00")
        round_trip = result.astimezone(UTC).astimezone(NY)
        self.assertEqual(round_trip.replace(tzinfo=None), result.replace(tzinfo=None))

    def test_repeated_local_time_resolves_to_first_occurrence(self):
        result = shift_local_years(datetime(2023, 11, 3, 1, 30, tzinfo=NY), 1)
        self.assertEqual(result.isoformat(), "2024-11-03T01:30:00-04:00")
        self.assertEqual(result.fold, 0)
        second = datetime(2023, 11, 5, 1, 30, tzinfo=NY, fold=1)
        shifted = shift_local_years(second, 1)
        self.assertEqual(shifted.isoformat(), "2024-11-05T01:30:00-05:00")
        self.assertEqual(shifted.fold, 0)

    def test_negative_and_positive_shifts_keep_wall_clock_and_zone(self):
        source = datetime(1990, 7, 1, 23, 59, tzinfo=TP)
        for years, year in ((-10, 1980), (50, 2040)):
            with self.subTest(years=years):
                result = shift_local_years(source, years)
                self.assertEqual(
                    (result.year, result.month, result.day, result.hour, result.minute),
                    (year, 7, 1, 23, 59),
                )
                self.assertIs(result.tzinfo, TP)


if __name__ == "__main__":
    unittest.main()
