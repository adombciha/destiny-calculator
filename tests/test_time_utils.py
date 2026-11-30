import unittest
from datetime import UTC, datetime

from destiny_calculator import (
    BirthData,
    calculate_bazi,
    calculate_ziwei,
    export_chart_json,
    get_city,
)
from destiny_calculator.time_utils import MAX_FLOW_YEARS, validate_flow_years
from destiny_calculator.timing import timing_bounds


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


if __name__ == "__main__":
    unittest.main()
