import importlib.util
import unittest
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

from destiny_calculator import (
    BirthData,
    BirthPlace,
    calculate_bazi,
    calculate_heluo,
    calculate_jyotish,
    calculate_qizheng,
    calculate_western,
    calculate_ziwei,
    get_city,
)
from destiny_calculator.calendar_rules import LAST_YEAR, local_midnight, shift_local_years
from destiny_calculator.systems import TIMING_LEVELS, TIMING_SYSTEMS, timeline_periods
from destiny_calculator.timing import (
    TimingPeriod,
    TimingTransition,
    UpcomingTransitions,
    upcoming_end,
    upcoming_transitions,
)
from destiny_calculator.western_timing import calculate_western_timing

ROOT = Path(__file__).resolve().parents[1]
EPHEMERIS = ROOT / "data" / "ephemeris"
HAS_UI = importlib.util.find_spec("streamlit") is not None
HAS_WESTERN = importlib.util.find_spec("swisseph") is not None and all(
    (EPHEMERIS / name).is_file() for name in ("sepl_18.se1", "semo_18.se1")
)
if HAS_UI:
    from streamlit.testing.v1 import AppTest

    from app_ui import upcoming


def _demo_periods(query: datetime, years: int):
    birth = BirthData(datetime(2000, 8, 16, 4), get_city("臺北"), "female")
    resolved = birth.resolve_query_time(query)
    charts = [
        calculate_bazi(birth, query),
        calculate_ziwei(birth, query),
        calculate_heluo(birth),
    ]
    if HAS_WESTERN:
        charts += [
            calculate_jyotish(birth, ephemeris_path=EPHEMERIS),
            calculate_qizheng(birth, ephemeris_path=EPHEMERIS),
        ]
    periods = tuple(p for chart in charts for p in timeline_periods(chart))
    if HAS_WESTERN:
        western = calculate_western(birth, ephemeris_path=EPHEMERIS)
        through = upcoming_end(resolved, years)
        periods += calculate_western_timing(western, through=through).periods
    return resolved, periods


class UpcomingTransitionsTests(unittest.TestCase):
    def test_demo_chart_transitions_match_period_starts_and_miss_none(self):
        query_local = datetime(2026, 10, 28, 12)
        for years in (1, 3, 10):
            query, periods = _demo_periods(query_local, years)
            requested_end = shift_local_years(query, years)
            limit = local_midnight(date(LAST_YEAR + 1, 1, 1), query.tzinfo)
            q_utc = query.astimezone(UTC)
            req_utc = requested_end.astimezone(UTC)
            lim_utc = limit.astimezone(UTC)
            for max_level in (1, None):
                with self.subTest(years=years, max_level=max_level):
                    result = upcoming_transitions(
                        periods,
                        query,
                        years,
                        max_level=max_level,
                        method_order=tuple(TIMING_LEVELS),
                    )
                    self.assertIsInstance(result, UpcomingTransitions)
                    self.assertFalse(result.truncated)

                    expected_periods = [
                        p
                        for p in periods
                        if (max_level is None or p.level <= max_level)
                        and q_utc < p.starts_at.astimezone(UTC) <= req_utc
                        and p.starts_at.astimezone(UTC) < lim_utc
                    ]
                    self.assertEqual(len(result.transitions), len(expected_periods))
                    self.assertEqual(
                        [id(t.following) for t in result.transitions],
                        sorted(
                            (id(p) for p in expected_periods),
                            key=lambda pid: next(
                                (
                                    p.starts_at.astimezone(UTC),
                                    tuple(TIMING_LEVELS).index(p.method),
                                    p.method,
                                    p.level,
                                )
                                for p in expected_periods
                                if id(p) == pid
                            ),
                        ),
                    )
                    for t in result.transitions:
                        self.assertIsInstance(t, TimingTransition)
                        self.assertIn(t.following, periods)
                        self.assertEqual(t.starts_at.astimezone(UTC), t.following.starts_at.astimezone(UTC))
                        self.assertEqual(t.starts_at.tzinfo, query.tzinfo)
                        self.assertEqual(t.days_away, (t.starts_at.date() - query.date()).days)
                        if t.previous is not None:
                            self.assertEqual(
                                t.previous.ends_at.astimezone(UTC),
                                t.starts_at.astimezone(UTC),
                            )

    def test_simultaneous_transitions_are_all_listed_in_deterministic_order(self):
        # Lunar New Year 2032-02-11 triggers ziwei L1 + heluo L2; 2033-01-31 triggers heluo L1 + L2.
        birth = BirthData(datetime(2000, 8, 16, 4), get_city("臺北"), "female")
        query = birth.resolve_query_time(datetime(2032, 1, 1, 12))
        periods = timeline_periods(calculate_ziwei(birth, datetime(2032, 1, 1, 12))) + timeline_periods(
            calculate_heluo(birth)
        )
        result = upcoming_transitions(
            periods, query, 2, max_level=None, method_order=tuple(TIMING_LEVELS)
        )
        target_2032 = datetime(2032, 2, 11, 0, 0, tzinfo=query.tzinfo).astimezone(UTC)
        at_2032 = [t for t in result.transitions if t.starts_at.astimezone(UTC) == target_2032]
        self.assertEqual(
            [(t.method, t.level) for t in at_2032],
            [("ziwei", 1), ("heluo", 2)],
        )
        target_2033 = datetime(2033, 1, 31, 0, 0, tzinfo=query.tzinfo).astimezone(UTC)
        at_2033 = [t for t in result.transitions if t.starts_at.astimezone(UTC) == target_2033]
        self.assertEqual(
            [(t.method, t.level) for t in at_2033],
            [("heluo", 1), ("heluo", 2)],
        )

        # Custom simultaneous periods with explicit method_order.
        tz = ZoneInfo("Asia/Taipei")
        t0 = datetime(2027, 1, 1, tzinfo=tz)
        t1 = datetime(2027, 6, 1, tzinfo=tz)
        t2 = datetime(2028, 6, 1, tzinfo=tz)
        custom = (
            TimingPeriod("m_b", 2, "b2", t1, t2),
            TimingPeriod("m_a", 1, "a1", t1, t2),
            TimingPeriod("m_b", 1, "b1", t1, t2),
            TimingPeriod("m_a", 2, "a2", t1, t2),
        )
        ordered = upcoming_transitions(
            custom, t0, 1, max_level=None, method_order=("m_b", "m_a")
        )
        self.assertEqual(
            [(t.method, t.level) for t in ordered.transitions],
            [("m_b", 1), ("m_b", 2), ("m_a", 1), ("m_a", 2)],
        )

    def test_infant_before_luck_lists_first_luck_with_no_previous(self):
        birth = BirthData(datetime(2026, 12, 1, 4), get_city("臺北"), "female")
        query = birth.resolve_query_time(datetime(2026, 12, 24, 12))
        bazi = calculate_bazi(birth, datetime(2026, 12, 24, 12))
        ziwei = calculate_ziwei(birth, datetime(2026, 12, 24, 12))
        heluo = calculate_heluo(birth)
        periods = timeline_periods(bazi) + timeline_periods(ziwei) + timeline_periods(heluo)

        result = upcoming_transitions(periods, query, 10, max_level=1, method_order=tuple(TIMING_LEVELS))
        bazi_items = [t for t in result.transitions if t.method == "bazi"]
        ziwei_items = [t for t in result.transitions if t.method == "ziwei"]
        self.assertTrue(bazi_items)
        self.assertTrue(ziwei_items)
        self.assertEqual(bazi_items[0].starts_at.astimezone(UTC), bazi.luck_starts_at.astimezone(UTC))
        self.assertIsNone(bazi_items[0].previous)
        self.assertIsNone(ziwei_items[0].previous)
        # Birth-started heluo period is already active at query time and must not appear.
        self.assertFalse(any(t.starts_at.astimezone(UTC) <= query.astimezone(UTC) for t in result.transitions))
        self.assertFalse(any(t.method == "heluo" and t.following == heluo.periods[0] for t in result.transitions))

    def test_firdaria_subperiod_after_nodes_gap_has_no_previous(self):
        birth = BirthData(datetime(2000, 8, 16, 4), get_city("臺北"), "female")
        query = birth.resolve_query_time(datetime(2074, 1, 1, 12))
        if HAS_WESTERN:
            western = calculate_western(birth, ephemeris_path=EPHEMERIS)
            through = upcoming_end(query, 3)
            periods = calculate_western_timing(western, through=through).periods
            result = upcoming_transitions(periods, query, 3, methods={"firdaria"}, max_level=2)
            l2_after_nodes = [
                t
                for t in result.transitions
                if t.method == "firdaria" and t.level == 2 and t.starts_at.year == 2075
            ]
            self.assertTrue(l2_after_nodes)
            self.assertIsNone(l2_after_nodes[0].previous)
        else:
            tz = ZoneInfo("Asia/Taipei")
            p_before = TimingPeriod("firdaria", 2, "火星／火星", datetime(2069, 1, 1, tzinfo=tz), datetime(2070, 8, 16, tzinfo=tz))
            p_after = TimingPeriod("firdaria", 2, "太陽／太陽", datetime(2075, 8, 16, tzinfo=tz), datetime(2077, 1, 1, tzinfo=tz))
            result = upcoming_transitions((p_before, p_after), query, 3, methods={"firdaria"}, max_level=2)
            self.assertEqual(len(result.transitions), 1)
            self.assertIsNone(result.transitions[0].previous)

    def test_boundary_excludes_query_instant_includes_exact_horizon_and_caps_at_2099(self):
        tz = ZoneInfo("Asia/Taipei")
        q = datetime(2026, 8, 16, 4, tzinfo=tz)
        exact_horizon = datetime(2027, 8, 16, 4, tzinfo=tz)
        past_horizon = datetime(2027, 8, 16, 4, 0, 1, tzinfo=tz)
        periods = (
            TimingPeriod("bazi", 1, "at-query", q, exact_horizon),
            TimingPeriod("bazi", 1, "at-horizon", exact_horizon, past_horizon + timedelta(days=30)),
            TimingPeriod("ziwei", 1, "past-horizon", past_horizon, past_horizon + timedelta(days=30)),
        )
        result = upcoming_transitions(periods, q, 1, max_level=1)
        self.assertEqual([t.following.label for t in result.transitions], ["at-horizon"])
        self.assertFalse(result.truncated)

        # 2098-06-01 + 1 year is within 2099; + 3 years truncates.
        q_2098 = datetime(2098, 6, 1, 12, tzinfo=tz)
        p_2099 = TimingPeriod("bazi", 1, "in-2099", datetime(2099, 12, 31, 23, 59, tzinfo=tz), datetime(2100, 5, 1, tzinfo=tz))
        p_2100 = TimingPeriod("bazi", 1, "in-2100", datetime(2100, 1, 1, 0, 0, tzinfo=tz), datetime(2101, 1, 1, tzinfo=tz))
        res_1y = upcoming_transitions((p_2099, p_2100), q_2098, 1)
        self.assertFalse(res_1y.truncated)
        self.assertEqual(res_1y.transitions, ())
        res_3y = upcoming_transitions((p_2099, p_2100), q_2098, 3)
        self.assertTrue(res_3y.truncated)
        self.assertEqual([t.following.label for t in res_3y.transitions], ["in-2099"])

        # 2099-01-01 00:00 + 1 year hits 2100-01-01 00:00 -> truncated is True.
        q_2099_start = datetime(2099, 1, 1, 0, 0, tzinfo=tz)
        res_exact_cap = upcoming_transitions((p_2099, p_2100), q_2099_start, 1)
        self.assertTrue(res_exact_cap.truncated)
        self.assertEqual([t.following.label for t in res_exact_cap.transitions], ["in-2099"])

        # Timezone across UTC midnight at 2099/2100 boundary (America/New_York).
        ny = ZoneInfo("America/New_York")
        q_ny = datetime(2099, 12, 31, 12, 0, tzinfo=ny)
        ny_in_2099 = TimingPeriod(
            "bazi", 1, "ny-2099",
            datetime(2099, 12, 31, 23, 0, tzinfo=ny),
            datetime(2100, 1, 1, 1, 0, tzinfo=ny),
        )
        ny_in_2100 = TimingPeriod(
            "bazi", 1, "ny-2100",
            datetime(2100, 1, 1, 0, 0, tzinfo=ny),
            datetime(2100, 1, 2, 0, 0, tzinfo=ny),
        )
        res_ny = upcoming_transitions((ny_in_2099, ny_in_2100), q_ny, 1)
        self.assertTrue(res_ny.truncated)
        self.assertEqual([t.following.label for t in res_ny.transitions], ["ny-2099"])

        # 2099-12-31 12:00 + 1 year returns empty transitions with truncated=True and no error.
        q_last = datetime(2099, 12, 31, 12, 0, tzinfo=tz)
        res_last = upcoming_transitions((p_2100,), q_last, 1)
        self.assertTrue(res_last.truncated)
        self.assertEqual(res_last.transitions, ())
        self.assertGreaterEqual(res_last.ends_at.astimezone(UTC), res_last.starts_at.astimezone(UTC))

    def test_validation_unsorted_input_and_filters(self):
        tz = ZoneInfo("Asia/Taipei")
        q = datetime(2026, 1, 1, tzinfo=tz)
        p1 = TimingPeriod("bazi", 1, "first", datetime(2025, 1, 1, tzinfo=tz), datetime(2026, 7, 1, tzinfo=tz))
        p2 = TimingPeriod("bazi", 1, "second", datetime(2026, 7, 1, tzinfo=tz), datetime(2027, 7, 1, tzinfo=tz))
        p3 = TimingPeriod("ziwei", 1, "zw", datetime(2026, 8, 1, tzinfo=tz), datetime(2027, 8, 1, tzinfo=tz))

        # Unsorted input still pairs previous correctly.
        result = upcoming_transitions((p3, p2, p1), q, 1)
        self.assertEqual([t.following for t in result.transitions], [p2, p3])
        self.assertEqual(result.transitions[0].previous, p1)
        self.assertIsNone(result.transitions[1].previous)

        # methods filtering and empty set.
        only_ziwei = upcoming_transitions((p3, p2, p1), q, 1, methods={"ziwei"})
        self.assertEqual([t.following for t in only_ziwei.transitions], [p3])
        empty_filter = upcoming_transitions((p3, p2, p1), q, 1, methods=set())
        self.assertEqual(empty_filter.transitions, ())

        # Validation errors.
        naive = datetime(2026, 1, 1)
        with self.assertRaises(ValueError):
            upcoming_transitions((), naive, 1)
        with self.assertRaises(ValueError):
            upcoming_end(naive, 1)
        for bad_years in (0, -1, True, 201):
            with self.subTest(bad_years=bad_years):
                with self.assertRaises(ValueError):
                    upcoming_transitions((), q, bad_years)
                with self.assertRaises(ValueError):
                    upcoming_end(q, bad_years)
        for bad_level in (0, True):
            with self.subTest(bad_level=bad_level):
                with self.assertRaises(ValueError):
                    upcoming_transitions((), q, 1, max_level=bad_level)


@unittest.skipUnless(HAS_UI, "Install the ui extra to run interface tests.")
class UpcomingAppTests(unittest.TestCase):
    def setUp(self):
        for name, value in (
            ("login_status", {"claude": False, "codex": False, "agy": False}),
            ("ollama_models", []),
        ):
            patcher = patch(f"app_ui.ai_ask.{name}", return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def _new_app(self):
        return AppTest.from_file(str(ROOT / "app.py"), default_timeout=30).run()

    def _submit_at(self, *, birth_date=None, query_date=date(2026, 12, 24), query_time=time(12, 0)):
        app = self._new_app()
        if birth_date is not None:
            app.date_input(key="birth_date").set_value(birth_date)
        app.checkbox(key="use_now").uncheck().run()
        app.date_input(key="query_date").set_value(query_date)
        app.time_input(key="query_time").set_value(query_time)
        app.button(key="submit_birth").click().run()
        app.session_state["chart_tabs"] = "運限時間軸"
        return app.run()

    @staticmethod
    def _timeline_tab(app):
        return next(tab for tab in app.tabs if tab.label == "運限時間軸")

    @staticmethod
    def _system_checkboxes(app):
        return [c for c in app.checkbox if c.key and c.key.startswith(upcoming.SYSTEM_KEY_PREFIX)]

    @staticmethod
    def _click_view_for_row(app, needle: str):
        tab = UpcomingAppTests._timeline_tab(app)
        row_texts = [t.value for t in tab.text]
        view_buttons = [b for b in tab.button if b.key and b.key.startswith("upcoming_view_")]
        # Each transition renders 4 text cells: datetime, system, change, days_away.
        for idx in range(len(view_buttons)):
            chunk = " ".join(row_texts[idx * 4 : (idx + 1) * 4])
            if needle in chunk:
                return view_buttons[idx].click().run()
        raise AssertionError(f"Could not find upcoming row matching {needle!r} in {row_texts!r}")

    def test_upcoming_section_defaults_filters_and_jump(self):
        app = self._submit_at()
        self.assertFalse(app.exception)
        self.assertEqual(app.radio(key=upcoming.YEARS_KEY).value, 1)
        self.assertFalse(app.checkbox(key=upcoming.MINOR_KEY).value)
        sys_boxes = self._system_checkboxes(app)
        self.assertTrue(sys_boxes)
        self.assertTrue(all(box.value for box in sys_boxes))

        # Switch to 10 years and keep only 紫微斗數 checked.
        app.radio(key=upcoming.YEARS_KEY).set_value(10)
        for box in sys_boxes:
            if box.key == f"{upcoming.SYSTEM_KEY_PREFIX}ziwei":
                box.check()
            else:
                box.uncheck()
        app.run()
        self.assertFalse(app.exception)

        tab = self._timeline_tab(app)
        texts = [t.value for t in tab.text]
        self.assertTrue(any("2032-02-11" in text for text in texts))
        self.assertTrue(any("庚辰 · 夫妻 → 己卯 · 子女" in text for text in texts))

        app = self._click_view_for_row(app, "2032-02-11")
        self.assertFalse(app.exception)
        report = app.session_state["report"]
        self.assertEqual(report.query.isoformat(), "2032-02-11T00:00:00+08:00")
        tab = self._timeline_tab(app)
        df = tab.dataframe[0].value
        self.assertEqual(list(df[df["運限"] == "紫微大限"]["區段"]), ["己卯 · 子女"])
        self.assertFalse(any("2032-02-11" in t.value for t in tab.text))

    def test_upcoming_infant_shows_first_luck_labels_and_jumps_into_luck(self):
        app = self._submit_at(birth_date=date(2026, 12, 1), query_date=date(2026, 12, 24))
        self.assertFalse(app.exception)
        app.radio(key=upcoming.YEARS_KEY).set_value(10).run()
        self.assertFalse(app.exception)

        tab = self._timeline_tab(app)
        texts = [t.value for t in tab.text]
        self.assertTrue(any(text.startswith("尚未起運 → ") for text in texts))
        self.assertTrue(any(text.startswith("童限 → ") for text in texts))

        app = self._click_view_for_row(app, "尚未起運 → ")
        self.assertFalse(app.exception)
        report = app.session_state["report"]
        self.assertIsNotNone(report.charts["bazi"].current_luck)
        df = self._timeline_tab(app).dataframe[0].value
        self.assertIn("八字大運", set(df["運限"]))

    def test_upcoming_truncation_notice_past_2099_and_empty_filters(self):
        app = self._submit_at(query_date=date(2099, 6, 1))
        self.assertFalse(app.exception)
        tab = self._timeline_tab(app)
        self.assertTrue(any("2099-12-31" in c.value for c in tab.caption))

        for box in self._system_checkboxes(app):
            box.uncheck()
        app.run()
        self.assertFalse(app.exception)
        tab = self._timeline_tab(app)
        self.assertTrue(any("請至少勾選一個系統" in i.value for i in tab.info))

    @unittest.skipUnless(HAS_WESTERN, "Install western dependencies and ephemeris.")
    def test_upcoming_western_ten_year_horizon_and_microsecond_jyotish_jump(self):
        app = self._submit_at(query_date=date(2026, 12, 24))
        self.assertFalse(app.exception)
        app.number_input(key="ziwei_years_after").set_value(0)
        app.radio(key=upcoming.YEARS_KEY).set_value(10).run()
        self.assertFalse(app.exception)

        tab = self._timeline_tab(app)
        texts = [t.value for t in tab.text]
        self.assertTrue(
            any("2032-08-16" in t for t in texts) and any(t == "法達大限" for t in texts)
        )

        # Enable minor periods, find a Vimshottari period with microseconds, and click 查看.
        app.checkbox(key=upcoming.MINOR_KEY).check().run()
        self.assertFalse(app.exception)
        report = app.session_state["report"]
        jyotish_periods = report.charts["jyotish"].periods
        query = report.query
        limit = local_midnight(date(LAST_YEAR + 1, 1, 1), query.tzinfo)
        horizon = upcoming_end(query, 10)
        target = next(
            p
            for p in jyotish_periods
            if p.level in (2, 3)
            and p.starts_at.microsecond != 0
            and query.astimezone(UTC) < p.starts_at.astimezone(UTC) <= horizon.astimezone(UTC)
            and p.starts_at.astimezone(UTC) < limit.astimezone(UTC)
        )
        # Filter down to jyotish so the button list stays short and unambiguous.
        for box in self._system_checkboxes(app):
            if box.key == f"{upcoming.SYSTEM_KEY_PREFIX}jyotish":
                box.check()
            else:
                box.uncheck()
        app.run()
        self.assertFalse(app.exception)

        stamp = target.starts_at.astimezone(query.tzinfo).isoformat(sep=" ", timespec="seconds")
        level_name = TIMING_LEVELS[target.method][target.level - 1]
        app = self._click_view_for_row(app, f"{stamp} {level_name}")
        self.assertFalse(app.exception)
        moved = app.session_state["report"]
        self.assertEqual(moved.query.astimezone(UTC), target.starts_at.astimezone(UTC))
        df = self._timeline_tab(app).dataframe[0].value
        self.assertIn(level_name, set(df["運限"]))


if __name__ == "__main__":
    unittest.main()
