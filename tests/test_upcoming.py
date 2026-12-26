import importlib.util
import json
import os
import subprocess
import sys
import textwrap
import unittest
from dataclasses import FrozenInstanceError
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
from destiny_calculator.jyotish import VimshottariPeriod
from destiny_calculator.systems import TIMING_LEVELS, TIMING_SYSTEMS, timeline_periods
from destiny_calculator.time_utils import MAX_FLOW_YEARS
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

    def test_default_method_order_generator_input_and_immutability(self):
        tz = ZoneInfo("Asia/Taipei")
        q = datetime(2026, 1, 1, tzinfo=tz)
        t1 = datetime(2026, 6, 1, tzinfo=tz)
        t2 = datetime(2027, 6, 1, tzinfo=tz)
        raw = [
            TimingPeriod("zeta", 1, "z1", t1, t2),
            TimingPeriod("alpha", 1, "a1", t1, t2),
            TimingPeriod("beta", 1, "b1", t1, t2),
            TimingPeriod("zeta", 2, "z2", t1, t2),
        ]
        # Generator input with method_order=None uses first-seen order (zeta, alpha, beta).
        result = upcoming_transitions((p for p in raw), q, 1, max_level=None)
        self.assertIsInstance(result.transitions, tuple)
        self.assertEqual(
            [(t.method, t.level) for t in result.transitions],
            [("zeta", 1), ("zeta", 2), ("alpha", 1), ("beta", 1)],
        )
        # Unlisted methods sort after explicit method_order, alphabetically by method then level.
        explicit = upcoming_transitions(raw, q, 1, max_level=None, method_order=("beta",))
        self.assertEqual(
            [(t.method, t.level) for t in explicit.transitions],
            [("beta", 1), ("alpha", 1), ("zeta", 1), ("zeta", 2)],
        )
        with self.assertRaises(FrozenInstanceError):
            result.truncated = True
        with self.assertRaises(FrozenInstanceError):
            result.transitions[0].days_away = 99

    def test_leap_day_horizon_and_max_flow_years(self):
        tz = ZoneInfo("Asia/Taipei")
        leap_q = datetime(2024, 2, 29, 12, tzinfo=tz)
        exact_non_leap = datetime(2025, 2, 28, 12, tzinfo=tz)
        after_non_leap = datetime(2025, 2, 28, 12, 0, 1, tzinfo=tz)
        periods = (
            TimingPeriod("bazi", 1, "at-feb28", exact_non_leap, exact_non_leap + timedelta(days=30)),
            TimingPeriod("ziwei", 1, "after-feb28", after_non_leap, after_non_leap + timedelta(days=30)),
        )
        res_1y = upcoming_transitions(periods, leap_q, 1)
        self.assertEqual(res_1y.requested_ends_at, exact_non_leap)
        self.assertEqual([t.following.label for t in res_1y.transitions], ["at-feb28"])

        res_4y = upcoming_transitions((), leap_q, 4)
        self.assertEqual(res_4y.requested_ends_at, datetime(2028, 2, 29, 12, tzinfo=tz))

        self.assertEqual(
            upcoming_end(datetime(2026, 1, 1, tzinfo=tz), MAX_FLOW_YEARS),
            local_midnight(date(LAST_YEAR + 1, 1, 1), tz),
        )
        ny = ZoneInfo("America/New_York")
        ny_end = upcoming_end(datetime(2099, 6, 1, 12, tzinfo=ny), 1)
        self.assertEqual(ny_end.tzinfo, ny)
        self.assertEqual(ny_end.astimezone(UTC), datetime(2100, 1, 1, 5, 0, tzinfo=UTC))

    def test_dst_fallback_fold_and_cross_midnight_days_away(self):
        ny = ZoneInfo("America/New_York")
        fold0 = datetime(2026, 11, 1, 1, 30, tzinfo=ny, fold=0)
        fold1 = datetime(2026, 11, 1, 1, 30, tzinfo=ny, fold=1)
        later = datetime(2026, 11, 1, 3, 0, tzinfo=ny)
        periods = (
            TimingPeriod("bazi", 1, "fold0", fold0, fold1),
            TimingPeriod("bazi", 1, "fold1", fold1, later),
        )
        res_from_0 = upcoming_transitions(periods, fold0, 1)
        self.assertEqual(len(res_from_0.transitions), 1)
        item = res_from_0.transitions[0]
        self.assertEqual(item.following.label, "fold1")
        self.assertEqual(item.starts_at.fold, 1)
        self.assertEqual(item.starts_at.utcoffset(), timedelta(hours=-5))
        self.assertEqual(item.days_away, 0)
        self.assertEqual(item.previous, periods[0])

        res_from_1 = upcoming_transitions(periods, fold1, 1)
        self.assertEqual(res_from_1.transitions, ())

        # Local midnight crossed while UTC stays on the same date -> days_away is 1.
        tpe = ZoneInfo("Asia/Taipei")
        q_tpe = datetime(2026, 10, 28, 23, 30, tzinfo=tpe)
        p_next_local = TimingPeriod(
            "heluo", 1, "next-local-day",
            datetime(2026, 10, 29, 0, 30, tzinfo=tpe),
            datetime(2026, 10, 30, 0, 30, tzinfo=tpe),
        )
        res_local = upcoming_transitions((p_next_local,), q_tpe, 1)
        self.assertEqual(res_local.transitions[0].days_away, 1)

        # Query in UTC converts Taipei-stored transition to UTC before computing days_away.
        q_utc = datetime(2026, 10, 28, 15, 30, tzinfo=UTC)
        res_utc = upcoming_transitions((p_next_local,), q_utc, 1)
        self.assertEqual(res_utc.transitions[0].starts_at.tzinfo, UTC)
        self.assertEqual(res_utc.transitions[0].days_away, 0)

    def test_previous_pairing_mixed_tz_gaps_overlaps_and_level_filters(self):
        tpe = ZoneInfo("Asia/Taipei")
        q = datetime(2026, 1, 1, tzinfo=tpe)
        p_utc_prev = TimingPeriod(
            "bazi", 1, "utc-prev",
            datetime(2025, 1, 1, 0, 0, tzinfo=UTC),
            datetime(2026, 5, 31, 16, 0, tzinfo=UTC),
        )
        p_tpe_next = TimingPeriod(
            "bazi", 1, "tpe-next",
            datetime(2026, 6, 1, 0, 0, tzinfo=tpe),
            datetime(2027, 6, 1, 0, 0, tzinfo=tpe),
        )
        gap_prev = TimingPeriod(
            "firdaria", 2, "gap-prev",
            datetime(2025, 1, 1, tzinfo=tpe),
            datetime(2026, 6, 1, 0, 0, 0, 0, tzinfo=tpe),
        )
        gap_next = TimingPeriod(
            "firdaria", 2, "gap-next",
            datetime(2026, 6, 1, 0, 0, 0, 1, tzinfo=tpe),
            datetime(2027, 6, 1, 0, 0, tzinfo=tpe),
        )
        overlap_prev = TimingPeriod(
            "qizheng", 1, "overlap-prev",
            datetime(2025, 1, 1, tzinfo=tpe),
            datetime(2026, 6, 2, 0, 0, tzinfo=tpe),
        )
        overlap_next = TimingPeriod(
            "qizheng", 1, "overlap-next",
            datetime(2026, 6, 1, 0, 0, tzinfo=tpe),
            datetime(2027, 6, 1, 0, 0, tzinfo=tpe),
        )
        l3_period = TimingPeriod(
            "vimshottari", 3, "l3",
            datetime(2026, 7, 1, 0, 0, tzinfo=tpe),
            datetime(2026, 8, 1, 0, 0, tzinfo=tpe),
        )
        res = upcoming_transitions(
            (p_utc_prev, p_tpe_next, gap_prev, gap_next, overlap_prev, overlap_next, l3_period),
            q,
            1,
            max_level=2,
        )
        by_label = {t.following.label: t for t in res.transitions}
        self.assertEqual(by_label["tpe-next"].previous, p_utc_prev)
        self.assertIsNone(by_label["gap-next"].previous)
        self.assertIsNone(by_label["overlap-next"].previous)
        self.assertNotIn("l3", by_label)

        self.assertEqual(upcoming_transitions((), q, 1).transitions, ())
        self.assertEqual(upcoming_transitions((p_tpe_next,), q, 1, methods={"unknown"}).transitions, ())

    def test_extra_validation_errors(self):
        tz = ZoneInfo("Asia/Taipei")
        q = datetime(2026, 1, 1, tzinfo=tz)
        for bad_query in (None, date(2026, 1, 1)):
            with self.subTest(bad_query=bad_query):
                with self.assertRaises(ValueError):
                    upcoming_transitions((), bad_query, 1)
                with self.assertRaises(ValueError):
                    upcoming_end(bad_query, 1)
        for bad_years in (False, 1.0, "1", None):
            with self.subTest(bad_years=bad_years):
                with self.assertRaises(ValueError):
                    upcoming_transitions((), q, bad_years)
                with self.assertRaises(ValueError):
                    upcoming_end(q, bad_years)
        for bad_level in (-1, False, 1.0, "1"):
            with self.subTest(bad_level=bad_level):
                with self.assertRaises(ValueError):
                    upcoming_transitions((), q, 1, max_level=bad_level)

    def test_timing_module_imports_without_systems_streamlit_or_swisseph(self):
        script = textwrap.dedent('''
            import importlib.abc, json, sys, types
            from datetime import datetime, timezone
            from pathlib import Path

            BLOCKED = {"streamlit", "swisseph", "destiny_calculator.systems"}

            class Blocker(importlib.abc.MetaPathFinder):
                def find_spec(self, name, path=None, target=None):
                    if name in BLOCKED or name.partition(".")[0] in {"streamlit", "swisseph"}:
                        raise ModuleNotFoundError(name, name=name)
                    return None

            sys.meta_path.insert(0, Blocker())
            # Stub the package shell so __init__.py (which imports export -> systems) is skipped;
            # this tests timing.py's own imports in isolation.
            pkg = types.ModuleType("destiny_calculator")
            pkg.__path__ = [str(Path("src/destiny_calculator").resolve())]
            sys.modules["destiny_calculator"] = pkg
            import destiny_calculator.timing as timing

            q = datetime(2026, 1, 1, tzinfo=timezone.utc)
            p = timing.TimingPeriod(
                "bazi", 1, "x",
                datetime(2026, 6, 1, tzinfo=timezone.utc),
                datetime(2027, 6, 1, tzinfo=timezone.utc),
            )
            end = timing.upcoming_end(q, 1)
            res = timing.upcoming_transitions((p,), q, 1)
            print(json.dumps({
                "end": end.isoformat(),
                "count": len(res.transitions),
                "systems_loaded": "destiny_calculator.systems" in sys.modules,
            }))
        ''')
        src = ROOT / "src"
        env = {
            **os.environ,
            "PYTHONPATH": os.pathsep.join([str(src), os.environ.get("PYTHONPATH", "")]).rstrip(os.pathsep),
        }
        proc = subprocess.run(
            [sys.executable, "-c", script],
            cwd=ROOT, env=env, capture_output=True, text=True, timeout=60, encoding="utf-8",
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = json.loads(proc.stdout.strip().splitlines()[-1])
        self.assertEqual(out["count"], 1)
        self.assertFalse(out["systems_loaded"])


@unittest.skipUnless(HAS_UI, "Install the ui extra to run interface tests.")
class UpcomingHelperTests(unittest.TestCase):
    def test_selected_years_fallback(self):
        self.assertEqual(upcoming.selected_years({}), upcoming.DEFAULT_YEARS)
        for valid in upcoming.YEAR_OPTIONS:
            with self.subTest(valid=valid):
                self.assertEqual(upcoming.selected_years({upcoming.YEARS_KEY: valid}), valid)
        for invalid in (0, 2, -1, True, False, "10", 10.0, None):
            with self.subTest(invalid=invalid):
                self.assertEqual(
                    upcoming.selected_years({upcoming.YEARS_KEY: invalid}),
                    upcoming.DEFAULT_YEARS,
                )

    def test_available_systems_order_dedup_and_unknown_methods(self):
        tz = ZoneInfo("Asia/Taipei")
        t0, t1 = datetime(2026, 1, 1, tzinfo=tz), datetime(2027, 1, 1, tzinfo=tz)
        periods = (
            TimingPeriod("heluo", 1, "h", t0, t1),
            TimingPeriod("firdaria", 1, "f", t0, t1),
            TimingPeriod("annual_profections", 1, "p", t0, t1),
            TimingPeriod("unknown_method", 1, "u", t0, t1),
            TimingPeriod("ziwei", 1, "z", t0, t1),
        )
        labels = {"ziwei": "紫微斗數", "western": "西洋占星", "bazi": "八字"}
        self.assertEqual(upcoming.available_systems(periods, labels), ("ziwei", "western"))
        self.assertEqual(upcoming.available_systems((), labels), ())

    def test_change_text_handles_empty_previous_and_vimshottari(self):
        tz = ZoneInfo("Asia/Taipei")
        t0 = datetime(2026, 1, 1, tzinfo=tz)
        t1 = datetime(2027, 1, 1, tzinfo=tz)
        t2 = datetime(2028, 1, 1, tzinfo=tz)
        for method, expected_before in (
            ("bazi", "尚未起運"),
            ("ziwei", "童限"),
            ("heluo", "無"),
            ("firdaria", "無"),
            ("qizheng", "無"),
        ):
            with self.subTest(method=method):
                tr = TimingTransition(method, 1, t1, None, TimingPeriod(method, 1, "後段", t1, t2), 10)
                self.assertEqual(upcoming.change_text(tr), f"{expected_before} → 後段")

        prev_v = VimshottariPeriod("vimshottari", 2, "Sun/Moon", t0, t1, lords=("Sun", "Moon"))
        next_v = VimshottariPeriod("vimshottari", 2, "Sun/Mars", t1, t2, lords=("Sun", "Mars"))
        tr_v = TimingTransition("vimshottari", 2, t1, prev_v, next_v, 10)
        self.assertEqual(upcoming.change_text(tr_v), "太陽／月亮 → 太陽／火星")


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
        self.assertEqual(moved.query.microsecond, target.starts_at.microsecond)
        self.assertEqual(app.session_state["query_time"].microsecond, 0)
        self.assertEqual(app.session_state["query_time"].fold, 0)
        self.assertFalse(app.session_state["use_now"])
        df = self._timeline_tab(app).dataframe[0].value
        self.assertIn(level_name, set(df["運限"]))

    def test_upcoming_dst_fold_one_jump_clears_widget_time_fold_and_microsecond(self):
        app = self._new_app()
        app.selectbox(key="city").set_value("手動地點").run()
        app.text_input(key="place_name").set_value("New York")
        app.number_input(key="latitude").set_value(40.7128)
        app.number_input(key="longitude").set_value(-74.0060)
        app.text_input(key="timezone").set_value("America/New_York")
        app.date_input(key="birth_date").set_value(date(2000, 8, 16))
        app.checkbox(key="use_now").uncheck().run()
        app.date_input(key="query_date").set_value(date(2026, 11, 1))
        app.time_input(key="query_time").set_value(time(0, 30))
        app.button(key="submit_birth").click().run()
        self.assertFalse(app.exception)

        ny = ZoneInfo("America/New_York")
        target = datetime(2026, 11, 1, 1, 30, 0, 123456, tzinfo=ny, fold=1)
        fake_period = TimingPeriod("bazi", 1, "甲子", target, target + timedelta(days=30))
        fake_result = UpcomingTransitions(
            app.session_state["report"].query,
            target + timedelta(days=365),
            target + timedelta(days=365),
            False,
            (TimingTransition("bazi", 1, target, None, fake_period, 0),),
        )
        with patch("app_ui.upcoming.upcoming_transitions", return_value=fake_result):
            app.session_state["chart_tabs"] = "運限時間軸"
            app.run()
            self.assertFalse(app.exception)
            app = self._click_view_for_row(app, "2026-11-01 01:30:00")
        self.assertFalse(app.exception)
        report = app.session_state["report"]
        self.assertEqual(report.query, target)
        self.assertEqual(report.query.fold, 1)
        self.assertEqual(report.query.microsecond, 123456)
        self.assertEqual(report.query.utcoffset(), timedelta(hours=-5))
        self.assertEqual(app.session_state["query_fold"], "第二次")
        self.assertEqual(app.session_state["query_time"], time(1, 30, 0))
        self.assertEqual(app.session_state["query_time"].fold, 0)
        self.assertEqual(app.session_state["query_time"].microsecond, 0)
        self.assertFalse(app.session_state["use_now"])

    def test_upcoming_2099_last_day_empty_and_2098_truncation_toggle(self):
        app = self._submit_at(query_date=date(2099, 12, 31), query_time=time(12, 0))
        self.assertFalse(app.exception)
        tab = self._timeline_tab(app)
        self.assertTrue(any("這個範圍內沒有換運日期" in i.value for i in tab.info))
        self.assertTrue(any("2099-12-31" in c.value for c in tab.caption))
        self.assertEqual([b for b in tab.button if b.key and b.key.startswith("upcoming_view_")], [])

        app_2098 = self._submit_at(query_date=date(2098, 6, 1), query_time=time(12, 0))
        self.assertFalse(app_2098.exception)
        tab_1y = self._timeline_tab(app_2098)
        self.assertFalse(any("2099-12-31" in c.value for c in tab_1y.caption))
        app_2098.radio(key=upcoming.YEARS_KEY).set_value(3).run()
        self.assertFalse(app_2098.exception)
        tab_3y = self._timeline_tab(app_2098)
        self.assertTrue(any("2099-12-31" in c.value for c in tab_3y.caption))

    def test_upcoming_simultaneous_ui_rows_and_partial_system_1900(self):
        app = self._submit_at(query_date=date(2032, 1, 1), query_time=time(12, 0))
        self.assertFalse(app.exception)
        app.checkbox(key=upcoming.MINOR_KEY).check()
        for box in self._system_checkboxes(app):
            if box.key in (f"{upcoming.SYSTEM_KEY_PREFIX}ziwei", f"{upcoming.SYSTEM_KEY_PREFIX}heluo"):
                box.check()
            else:
                box.uncheck()
        app.run()
        self.assertFalse(app.exception)
        tab = self._timeline_tab(app)
        texts = [t.value for t in tab.text]
        view_count = len([b for b in tab.button if b.key and b.key.startswith("upcoming_view_")])
        at_2032_systems = [
            texts[idx * 4 + 1]
            for idx in range(view_count)
            if "2032-02-11" in texts[idx * 4]
        ]
        self.assertEqual(at_2032_systems, ["紫微大限", "河洛流年"])

        # 1900-01-01 fails Ziwei; its checkbox must not appear and the tab must still render.
        app_1900 = self._submit_at(birth_date=date(1900, 1, 1), query_date=date(2026, 12, 24))
        self.assertFalse(app_1900.exception)
        keys = {box.key for box in self._system_checkboxes(app_1900)}
        self.assertNotIn(f"{upcoming.SYSTEM_KEY_PREFIX}ziwei", keys)
        self.assertIn(f"{upcoming.SYSTEM_KEY_PREFIX}bazi", keys)

    @unittest.skipUnless(HAS_WESTERN, "Install western dependencies and ephemeris.")
    def test_upcoming_keeps_larger_flow_years_horizon_for_western(self):
        app = self._submit_at(query_date=date(2026, 12, 24))
        self.assertFalse(app.exception)
        app.number_input(key="ziwei_years_after").set_value(20)
        app.radio(key=upcoming.YEARS_KEY).set_value(1).run()
        self.assertFalse(app.exception)
        tab = self._timeline_tab(app)
        # Timeline keeps its two timing_panel dataframes (current + window expander) and covers 20+ years.
        self.assertEqual(len(tab.dataframe), 2)
        window_df = tab.dataframe[1].value
        self.assertTrue(
            any(
                row["運限"] == "法達大限" and row["開始（含）"] >= "2039"
                for _, row in window_df.iterrows()
            )
        )
        self.assertTrue(
            any(
                row["運限"] == "年度小限" and row["開始（含）"] >= "2046"
                for _, row in window_df.iterrows()
            )
        )


if __name__ == "__main__":
    unittest.main()
