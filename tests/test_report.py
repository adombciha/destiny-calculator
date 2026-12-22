import importlib.util
import unittest
from datetime import UTC, date, datetime
from unittest.mock import patch

from destiny_calculator import (
    AmbiguousTimeError,
    BirthData,
    BirthPlace,
    NonexistentTimeError,
    get_city,
)
from destiny_calculator.systems import SYSTEM_CATALOG

HAS_UI = importlib.util.find_spec("streamlit") is not None
if HAS_UI:
    import app
    from app_ui.report import Report, adjacent_month_query, day_query, move_query


@unittest.skipUnless(HAS_UI, "Install the ui extra to run interface tests.")
class MoveQueryTests(unittest.TestCase):
    def setUp(self):
        self.birth = BirthData(datetime(2000, 8, 16, 4), get_city("臺北"), "female")

    def report_at(self, local):
        query = self.birth.resolve_query_time(local)
        return Report(self.birth, query, *app.calculate_results(self.birth, query))

    def move(self, report, target, **options):
        return move_query(report, target, app.calculate_results, labels=app.SYSTEMS, **options)

    def assert_moved(self, report, moved, query):
        self.assertIsNot(moved, report)
        self.assertEqual(moved.query.isoformat(), query)
        self.assertEqual(moved.birth, report.birth)
        self.assertEqual(moved.errors, report.errors)
        for name in ("bazi", "ziwei"):
            self.assertEqual(moved.charts[name].query_datetime, moved.query)
        for name, chart in report.charts.items():
            if not SYSTEM_CATALOG[name].uses_query:
                self.assertIs(moved.charts[name], chart, name)

    def test_month_step_across_the_year_returns_a_new_report(self):
        report = self.report_at(datetime(2026, 12, 20, 12))
        original = report.query
        for name, expected in (
            ("bazi", "2027-01-05T22:09:58+08:00"),
            ("ziwei", "2027-01-08T00:00:00+08:00"),
        ):
            with self.subTest(name=name):
                moved = self.move(report, adjacent_month_query(report.charts[name], 1))
                self.assert_moved(report, moved, expected)
                self.assertEqual(report.query, original)

    def test_ziwei_browse_target_returns_a_new_report(self):
        report = self.report_at(datetime(2026, 12, 20, 12))
        target = self.birth.resolve_query_time(datetime(2027, 2, 10))
        moved = self.move(report, target, required="ziwei")
        self.assert_moved(report, moved, "2027-02-10T00:00:00+08:00")

    def test_day_jump_returns_a_new_report_across_the_year(self):
        report = self.report_at(datetime(2026, 12, 20, 12))
        target = day_query(report, date(2027, 1, 5))
        self.assertEqual(target.isoformat(), "2027-01-05T12:00:00+08:00")
        self.assert_moved(report, self.move(report, target), "2027-01-05T12:00:00+08:00")

    def test_2099_boundary(self):
        report = self.report_at(datetime(2099, 11, 20, 12))
        for name, expected in (
            ("bazi", "2099-12-07T04:03:15+08:00"),
            ("ziwei", "2099-12-12T00:00:00+08:00"),
        ):
            with self.subTest(name=name):
                self.assertEqual(adjacent_month_query(report.charts[name], 1).isoformat(), expected)
        end = self.report_at(datetime(2099, 12, 31, 12))
        for name in ("bazi", "ziwei"):
            with self.subTest(name=name):
                self.assertIsNone(adjacent_month_query(end.charts[name], 1))
        self.assertEqual(day_query(report, date(2099, 12, 31)).date(), date(2099, 12, 31))
        with self.assertRaises(ValueError):
            day_query(report, date(2100, 1, 1))

    def test_failed_move_raises_and_leaves_the_report_alone(self):
        query = self.birth.resolve_query_time(datetime(2026, 12, 20, 12))
        target = self.birth.resolve_query_time(datetime(2027, 1, 5, 12))
        report = Report(self.birth, query, {"bazi": "chart"}, {})

        def ziwei_down(birth, query, *, natal_charts=None):
            return {"bazi": "new"}, {"ziwei": "Ziwei down"}

        def all_down(birth, query, *, natal_charts=None):
            return {}, {"ziwei": "a", "bazi": "b"}

        for calculate, required, message in (
            (ziwei_down, "ziwei", "Ziwei down"),
            (all_down, None, "紫微斗數：a；八字：b"),
        ):
            with self.subTest(message=message):
                with self.assertRaises(ValueError) as caught:
                    move_query(report, target, calculate, labels=app.SYSTEMS, required=required)
                self.assertEqual(str(caught.exception), message)
                self.assertEqual(report, Report(self.birth, query, {"bazi": "chart"}, {}))
        moved = move_query(report, target, ziwei_down, labels=app.SYSTEMS)
        self.assertEqual(moved, Report(self.birth, target, {"bazi": "new"}, {"ziwei": "Ziwei down"}))

    def test_day_jump_special_cases(self):
        birth = BirthData(
            datetime(2024, 11, 3, 1, 30), BirthPlace("New York", 40.7, -74, "America/New_York"),
            "female", fold=0,
        )

        def jump(query, day):
            return day_query(Report(birth, query, {}, {}), day)

        birth_day = birth.local_datetime.date()
        # Same-zone datetime comparisons ignore fold, so compare UTC instants.
        clamped = jump(birth.resolve_query_time(datetime(2025, 1, 1)), birth_day)
        self.assertEqual(clamped.astimezone(UTC), datetime(2024, 11, 3, 5, 30, tzinfo=UTC))
        kept = jump(birth.resolve_query_time(birth.local_datetime, fold=1), birth_day)
        self.assertEqual(kept.astimezone(UTC), datetime(2024, 11, 3, 6, 30, tzinfo=UTC))
        with self.assertRaises(AmbiguousTimeError):
            jump(birth.resolve_query_time(datetime(2025, 1, 1, 1, 30)), date(2025, 11, 2))
        with self.assertRaises(NonexistentTimeError):
            jump(birth.resolve_query_time(datetime(2025, 1, 1, 2, 30)), date(2026, 3, 8))
        with self.assertRaises(ValueError):
            jump(birth.resolve_query_time(datetime(2025, 1, 1)), date(2024, 11, 2))

    def test_adjacent_month_query_validates_direction_clamps_to_birth_and_steps_back_across_year(self):
        report = self.report_at(datetime(2027, 1, 10, 12))
        for name in ("bazi", "ziwei"):
            chart = report.charts[name]
            for bad in (0, 2, -2):
                with self.subTest(name=name, direction=bad):
                    with self.assertRaises(ValueError):
                        adjacent_month_query(chart, bad)
            with self.subTest(name=name, direction=-1):
                previous = adjacent_month_query(chart, -1)
                self.assertEqual(previous.year, 2026)
                moved = self.move(report, previous)
                self.assert_moved(report, moved, previous.isoformat())

        after_birth = self.report_at(datetime(2000, 9, 15, 12))
        for name in ("bazi", "ziwei"):
            with self.subTest(clamped=name):
                self.assertEqual(
                    adjacent_month_query(after_birth.charts[name], -1),
                    self.birth.resolved_datetime,
                )

    def test_adjacent_month_query_uses_runtime_package_calculators(self):
        report = self.report_at(datetime(2026, 12, 20, 12))
        for name, target in (
            ("bazi", "destiny_calculator.calculate_bazi"),
            ("ziwei", "destiny_calculator.calculate_ziwei"),
        ):
            with (
                self.subTest(name=name),
                patch(target, side_effect=ValueError("unavailable")),
            ):
                self.assertIsNone(adjacent_month_query(report.charts[name], 1))

    def test_day_query_preserves_seconds_non_birth_fold_and_later_time_on_birth_day(self):
        birth = BirthData(
            datetime(2024, 11, 3, 1, 30),
            BirthPlace("New York", 40.7, -74, "America/New_York"),
            "female",
            fold=0,
        )

        def jump(query, day):
            return day_query(Report(birth, query, {}, {}), day)

        # Staying on an ambiguous non-birth day keeps the existing fold instead of raising.
        ambiguous = birth.resolve_query_time(datetime(2025, 11, 2, 1, 30), fold=1)
        kept = jump(ambiguous, date(2025, 11, 2))
        self.assertEqual(kept.astimezone(UTC), datetime(2025, 11, 2, 6, 30, tzinfo=UTC))

        # Jumping to birth day with a clock time later than birth keeps that clock time and seconds.
        later = jump(birth.resolve_query_time(datetime(2025, 1, 1, 12, 34, 56)), date(2024, 11, 3))
        self.assertEqual(later.isoformat(), "2024-11-03T12:34:56-05:00")

        # Jumping to birth day at the exact birth clock time clamps to birth's resolved instant.
        at_birth = jump(birth.resolve_query_time(datetime(2025, 1, 1, 1, 30)), date(2024, 11, 3))
        self.assertEqual(at_birth.astimezone(UTC), datetime(2024, 11, 3, 5, 30, tzinfo=UTC))

    def test_move_query_passes_natal_charts_and_prioritizes_required_error(self):
        query = self.birth.resolve_query_time(datetime(2026, 12, 20, 12))
        target = self.birth.resolve_query_time(datetime(2027, 1, 5, 12))
        natal = {"western": object(), "bazi": "old"}
        report = Report(self.birth, query, natal, {})
        received = {}

        def ok_partial(birth, when, *, natal_charts=None):
            received["birth"] = birth
            received["when"] = when
            received["natal_charts"] = natal_charts
            return {"ziwei": "z"}, {"bazi": "b"}

        moved = move_query(report, target, ok_partial, labels=app.SYSTEMS, required="ziwei")
        self.assertEqual(received["birth"], self.birth)
        self.assertEqual(received["when"], target)
        self.assertIs(received["natal_charts"], natal)
        self.assertEqual(moved, Report(self.birth, target, {"ziwei": "z"}, {"bazi": "b"}))

        def all_down(birth, when, *, natal_charts=None):
            return {}, {"ziwei": "Ziwei down", "bazi": "Bazi down"}

        with self.assertRaises(ValueError) as caught:
            move_query(report, target, all_down, labels=app.SYSTEMS, required="ziwei")
        self.assertEqual(str(caught.exception), "Ziwei down")
        self.assertEqual(report.charts, natal)

        def exploding(birth, when, *, natal_charts=None):
            raise ValueError("boom")

        with self.assertRaisesRegex(ValueError, "boom"):
            move_query(report, target, exploding, labels=app.SYSTEMS)
        self.assertEqual(report.query, query)


if __name__ == "__main__":
    unittest.main()
