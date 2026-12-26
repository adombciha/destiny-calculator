import importlib.util
import json
import os
import re
import subprocess
import sys
import textwrap
import unittest
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

from destiny_calculator import (
    BirthData,
    calculate_bazi,
    calculate_heluo,
    calculate_jyotish,
    calculate_qizheng,
    calculate_western,
    calculate_ziwei,
    get_city,
)
from destiny_calculator.jyotish import VimshottariPeriod
from destiny_calculator.systems import TIMING_LEVELS, timeline_periods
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

JYOTISH_NAMES = dict(
    zip(
        ("Lagna", "Sun", "Moon", "Mars", "Mercury", "Jupiter", "Venus", "Saturn", "Rahu", "Ketu"),
        ("上升", "太陽", "月亮", "火星", "水星", "木星", "金星", "土星", "羅喉", "計都"),
    )
)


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


def _expected_label(period: TimingPeriod) -> str:
    if period.method == "vimshottari":
        lords = getattr(period, "lords", None)
        if lords:
            return "／".join(JYOTISH_NAMES[name] for name in lords)
        return "／".join(JYOTISH_NAMES[part] for part in period.label.split("/"))
    return period.label


def _expected_change(transition: TimingTransition) -> str:
    empty = {"bazi": "尚未起運", "ziwei": "童限"}
    before = (
        empty.get(transition.method, "無")
        if transition.previous is None
        else _expected_label(transition.previous)
    )
    return f"{before} → {_expected_label(transition.following)}"


def _unescape_ics_text(value: str) -> str:
    out: list[str] = []
    idx = 0
    while idx < len(value):
        ch = value[idx]
        if ch == "\\" and idx + 1 < len(value):
            nxt = value[idx + 1]
            if nxt in ("n", "N"):
                out.append("\n")
            else:
                out.append(nxt)
            idx += 2
        else:
            out.append(ch)
            idx += 1
    return "".join(out)


def _parse_ics_utc(value: str) -> datetime:
    match = re.fullmatch(r"(\d{4})(\d{2})(\d{2})T(\d{2})(\d{2})(\d{2})Z", value)
    if match is None:
        raise AssertionError(f"Expected UTC timestamp YYYYMMDDTHHMMSSZ, got {value!r}")
    parts = tuple(int(g) for g in match.groups())
    return datetime(*parts, tzinfo=UTC)


def _assert_valid_folding(test: unittest.TestCase, raw: str) -> list[str]:
    test.assertTrue(raw.endswith("\r\n"), "ICS output must end with CRLF")
    stripped = raw.replace("\r\n", "")
    test.assertNotIn("\n", stripped, "Found bare LF in ICS output")
    test.assertNotIn("\r", stripped, "Found bare CR in ICS output")

    physical_lines = raw[:-2].split("\r\n")
    unfolded: list[str] = []
    for line in physical_lines:
        raw_bytes = line.encode("utf-8")
        test.assertLessEqual(len(raw_bytes), 75, f"Line exceeds 75 UTF-8 bytes: {line!r}")
        test.assertEqual(raw_bytes.decode("utf-8"), line)
        if line.startswith(" "):
            test.assertTrue(unfolded, "Continuation line appeared before any content line")
            unfolded[-1] += line[1:]
        else:
            unfolded.append(line)
    return unfolded


def _parse_ics(test: unittest.TestCase, raw: str) -> tuple[dict[str, str], list[dict[str, str]]]:
    lines = _assert_valid_folding(test, raw)
    test.assertEqual(lines[0], "BEGIN:VCALENDAR")
    test.assertEqual(lines[-1], "END:VCALENDAR")

    calendar_props: dict[str, str] = {}
    events: list[dict[str, str]] = []
    current: dict[str, str] | None = None
    for line in lines[1:-1]:
        if line == "BEGIN:VEVENT":
            test.assertIsNone(current, "Nested BEGIN:VEVENT")
            current = {}
            continue
        if line == "END:VEVENT":
            test.assertIsNotNone(current, "Unexpected END:VEVENT")
            events.append(current)
            current = None
            continue
        test.assertIn(":", line, f"Malformed property line: {line!r}")
        key, value = line.split(":", 1)
        target = calendar_props if current is None else current
        test.assertNotIn(key, target, f"Duplicate property {key!r}")
        target[key] = value
    test.assertIsNone(current, "Unclosed BEGIN:VEVENT")
    return calendar_props, events


class IcsExportTests(unittest.TestCase):
    def test_demo_chart_ics_count_timestamps_titles_and_no_birth_data(self):
        from destiny_calculator.ics import export_transitions_ics

        query_local = datetime(2026, 10, 28, 12)
        generated_at = datetime(2026, 10, 28, 4, 0, 1, 987654, tzinfo=UTC)
        forbidden = (
            "2000-08-16",
            "20000816",
            "臺北",
            "Asia/Taipei",
            "25.05",
            "121.52",
            "female",
            "女性",
            "性別",
        )
        for years in (1, 3, 10):
            query, periods = _demo_periods(query_local, years)
            for max_level in (1, None):
                with self.subTest(years=years, max_level=max_level):
                    result = upcoming_transitions(
                        periods,
                        query,
                        years,
                        max_level=max_level,
                        method_order=tuple(TIMING_LEVELS),
                    )
                    raw = export_transitions_ics(result, generated_at=generated_at)
                    cal, events = _parse_ics(self, raw)

                    self.assertEqual(cal.get("VERSION"), "2.0")
                    self.assertTrue(cal.get("PRODID"))
                    self.assertEqual(cal.get("CALSCALE"), "GREGORIAN")
                    self.assertEqual(_unescape_ics_text(cal["X-WR-CALNAME"]), "運限換運日期")
                    for disallowed in ("VTIMEZONE", "TZID", "VALARM", "DTEND"):
                        self.assertNotIn(disallowed, raw)

                    self.assertEqual(len(events), len(result.transitions))
                    uids = set()
                    for ev, item in zip(events, result.transitions):
                        self.assertEqual(ev["DTSTAMP"], "20261028T040001Z")
                        dtstart_utc = _parse_ics_utc(ev["DTSTART"])
                        expected_utc = item.starts_at.astimezone(UTC).replace(microsecond=0)
                        self.assertEqual(dtstart_utc, expected_utc)
                        self.assertEqual(
                            dtstart_utc.astimezone(query.tzinfo).isoformat(sep=" ", timespec="seconds"),
                            item.starts_at.astimezone(query.tzinfo).isoformat(sep=" ", timespec="seconds"),
                        )
                        expected_label = _expected_label(item.following)
                        self.assertEqual(
                            _unescape_ics_text(ev["SUMMARY"]),
                            f"{TIMING_LEVELS[item.method][item.level - 1]}：{expected_label}",
                        )
                        self.assertEqual(
                            _unescape_ics_text(ev["DESCRIPTION"]),
                            _expected_change(item),
                        )
                        self.assertEqual(ev["TRANSP"], "TRANSPARENT")
                        self.assertNotIn(ev["UID"], uids)
                        uids.add(ev["UID"])

                    for secret in forbidden:
                        self.assertNotIn(secret, raw)
                    self.assertNotIn("女", raw.replace("子女", ""))

    def test_escaping_utf8_folding_and_crlf_injection_prevention(self):
        from destiny_calculator.ics import export_transitions_ics

        tz = ZoneInfo("Asia/Taipei")
        t0 = datetime(2026, 1, 1, tzinfo=tz)
        t1 = datetime(2027, 1, 1, tzinfo=tz)
        t2 = datetime(2028, 1, 1, tzinfo=tz)
        nasty_label = (
            "七政小限行度：太陽在危宿十二度\x00\x07\\分號;逗號,\r\n"
            "BEGIN:VEVENT\r\nSUMMARY:FAKE\r第二行；超長中文標籤用來確認七十五位元組折行不會切斷任何多位元組中文字元與還原結果一致"
        )
        prev_period = TimingPeriod("qizheng", 2, "前段\\a;b,c\n換行", t0, t1)
        next_period = TimingPeriod("qizheng", 2, nasty_label, t1, t2)
        tr = TimingTransition("qizheng", 2, t1, prev_period, next_period, 365)

        raw = export_transitions_ics((tr,), generated_at=datetime(2026, 1, 1, tzinfo=UTC))
        _, events = _parse_ics(self, raw)
        self.assertEqual(len(events), 1)

        cleaned_next = (
            "七政小限行度：太陽在危宿十二度\\分號;逗號,\n"
            "BEGIN:VEVENT\nSUMMARY:FAKE\n第二行；超長中文標籤用來確認七十五位元組折行不會切斷任何多位元組中文字元與還原結果一致"
        )
        self.assertIn(r"\\", events[0]["SUMMARY"])
        self.assertIn(r"\;", events[0]["SUMMARY"])
        self.assertIn(r"\,", events[0]["SUMMARY"])
        self.assertIn(r"\n", events[0]["SUMMARY"])
        self.assertNotIn("\x00", events[0]["SUMMARY"])
        self.assertNotIn("\x07", events[0]["SUMMARY"])

        expected_summary = f"{TIMING_LEVELS['qizheng'][1]}：{cleaned_next}"
        expected_desc = f"前段\\a;b,c\n換行 → {cleaned_next}"
        self.assertEqual(_unescape_ics_text(events[0]["SUMMARY"]), expected_summary)
        self.assertEqual(_unescape_ics_text(events[0]["DESCRIPTION"]), expected_desc)

    def test_dst_fold_simultaneous_and_stable_unique_uids(self):
        from destiny_calculator.ics import export_transitions_ics

        ny = ZoneInfo("America/New_York")
        fold0 = datetime(2026, 11, 1, 1, 30, tzinfo=ny, fold=0)
        fold1 = datetime(2026, 11, 1, 1, 30, tzinfo=ny, fold=1)
        later = datetime(2026, 11, 1, 3, 0, tzinfo=ny)
        p0 = TimingPeriod("bazi", 1, "甲子", fold0, fold1)
        p1 = TimingPeriod("bazi", 1, "乙丑", fold1, later)
        tr0 = TimingTransition("bazi", 1, fold0, None, p0, 0)
        tr1 = TimingTransition("bazi", 1, fold1, p0, p1, 0)
        gen = datetime(2026, 11, 1, 0, 0, tzinfo=UTC)
        _, dst_events = _parse_ics(self, export_transitions_ics((tr0, tr1), generated_at=gen))
        self.assertEqual([ev["DTSTART"] for ev in dst_events], ["20261101T053000Z", "20261101T063000Z"])
        self.assertNotEqual(dst_events[0]["UID"], dst_events[1]["UID"])

        # Simultaneous multi-system transitions (2032-02-11 ziwei L1 + heluo L2).
        birth = BirthData(datetime(2000, 8, 16, 4), get_city("臺北"), "female")
        query = birth.resolve_query_time(datetime(2032, 1, 1, 12))
        periods = timeline_periods(calculate_ziwei(birth, datetime(2032, 1, 1, 12))) + timeline_periods(
            calculate_heluo(birth)
        )
        res_sim = upcoming_transitions(
            periods, query, 2, max_level=None, method_order=tuple(TIMING_LEVELS)
        )
        _, sim_events = _parse_ics(self, export_transitions_ics(res_sim, generated_at=gen))
        at_2032 = [ev for ev in sim_events if ev["DTSTART"] == "20320210T160000Z"]
        self.assertEqual(len(at_2032), 2)
        self.assertNotEqual(at_2032[0]["UID"], at_2032[1]["UID"])

        # Stable UID across 1-year and 10-year exports for the same real transition.
        q_demo = birth.resolve_query_time(datetime(2026, 10, 28, 12))
        demo_periods = timeline_periods(calculate_bazi(birth, datetime(2026, 10, 28, 12))) + timeline_periods(
            calculate_ziwei(birth, datetime(2026, 10, 28, 12))
        ) + timeline_periods(calculate_heluo(birth))
        res_1y = upcoming_transitions(demo_periods, q_demo, 1, max_level=None, method_order=tuple(TIMING_LEVELS))
        res_10y = upcoming_transitions(demo_periods, q_demo, 10, max_level=None, method_order=tuple(TIMING_LEVELS))
        _, ev_1y = _parse_ics(self, export_transitions_ics(res_1y, generated_at=gen))
        _, ev_10y = _parse_ics(self, export_transitions_ics(res_10y, generated_at=gen))
        map_1y = {(e["DTSTART"], e["SUMMARY"]): e["UID"] for e in ev_1y}
        map_10y = {(e["DTSTART"], e["SUMMARY"]): e["UID"] for e in ev_10y}
        self.assertTrue(map_1y)
        for key, uid in map_1y.items():
            self.assertEqual(map_10y[key], uid)

        # Duplicate identical synthetic transitions still get unique UIDs.
        _, dup_events = _parse_ics(self, export_transitions_ics((tr0, tr0), generated_at=gen))
        self.assertEqual(len(dup_events), 2)
        self.assertNotEqual(dup_events[0]["UID"], dup_events[1]["UID"])

    def test_empty_generator_infant_fallback_and_validation_errors(self):
        from destiny_calculator.ics import export_transitions_ics

        gen = datetime(2026, 1, 1, tzinfo=UTC)
        tz = ZoneInfo("Asia/Taipei")
        t1 = datetime(2027, 1, 1, tzinfo=tz)
        t2 = datetime(2028, 1, 1, tzinfo=tz)

        empty_res = UpcomingTransitions(datetime(2026, 1, 1, tzinfo=tz), t1, t1, False, ())
        for empty in ((), empty_res):
            with self.subTest(empty=type(empty).__name__):
                cal, events = _parse_ics(self, export_transitions_ics(empty, generated_at=gen))
                self.assertEqual(cal["VERSION"], "2.0")
                self.assertEqual(events, [])

        # Generator input, infant previous=None fallbacks, unknown method/level, Sun/Moon label.
        items = [
            TimingTransition("bazi", 1, t1, None, TimingPeriod("bazi", 1, "甲子", t1, t2), 10),
            TimingTransition("ziwei", 1, t1, None, TimingPeriod("ziwei", 1, "甲子 · 命宮", t1, t2), 10),
            TimingTransition("heluo", 1, t1, None, TimingPeriod("heluo", 1, "乾卦", t1, t2), 10),
            TimingTransition("unknown_sys", 9, t1, None, TimingPeriod("unknown_sys", 9, "X", t1, t2), 10),
            TimingTransition("bazi", 5, t1, None, TimingPeriod("bazi", 5, "Y", t1, t2), 10),
            TimingTransition(
                "vimshottari",
                2,
                t1,
                TimingPeriod("vimshottari", 2, "Sun/Moon", t1 - timedelta(days=10), t1),
                TimingPeriod("vimshottari", 2, "Sun/Mars", t1, t2),
                10,
            ),
        ]
        _, events = _parse_ics(self, export_transitions_ics((x for x in items), generated_at=gen))
        self.assertEqual(len(events), len(items))
        self.assertEqual(_unescape_ics_text(events[0]["DESCRIPTION"]), "尚未起運 → 甲子")
        self.assertEqual(_unescape_ics_text(events[1]["DESCRIPTION"]), "童限 → 甲子 · 命宮")
        self.assertEqual(_unescape_ics_text(events[2]["DESCRIPTION"]), "無 → 乾卦")
        self.assertEqual(_unescape_ics_text(events[3]["SUMMARY"]), "unknown_sys：X")
        self.assertEqual(_unescape_ics_text(events[4]["SUMMARY"]), "bazi：Y")
        self.assertEqual(_unescape_ics_text(events[5]["SUMMARY"]), "印度次運：太陽／火星")
        self.assertEqual(_unescape_ics_text(events[5]["DESCRIPTION"]), "太陽／月亮 → 太陽／火星")

        # VimshottariPeriod with .lords still uses lords.
        vp = VimshottariPeriod("vimshottari", 2, "ignored", t1, t2, lords=("Jupiter", "Venus"))
        _, vp_events = _parse_ics(
            self,
            export_transitions_ics((TimingTransition("vimshottari", 2, t1, None, vp, 1),), generated_at=gen),
        )
        self.assertEqual(_unescape_ics_text(vp_events[0]["SUMMARY"]), "印度次運：木星／金星")

        # Validation errors.
        naive_dt = datetime(2027, 1, 1)
        valid_tr = items[0]
        with self.assertRaises(ValueError):
            export_transitions_ics((TimingTransition("bazi", 1, naive_dt, None, valid_tr.following, 1),), generated_at=gen)
        with self.assertRaises(ValueError):
            export_transitions_ics((valid_tr,), generated_at=naive_dt)
        for bad in ("not transitions", b"bytes", 123, (object(),)):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    export_transitions_ics(bad, generated_at=gen)

    def test_ics_module_imports_without_streamlit_swisseph_or_network(self):
        script = textwrap.dedent('''
            import importlib.abc, json, socket, sys
            from datetime import datetime, timezone

            BLOCKED_ROOTS = {"streamlit", "swisseph"}

            class Blocker(importlib.abc.MetaPathFinder):
                def find_spec(self, name, path=None, target=None):
                    if name.partition(".")[0] in BLOCKED_ROOTS:
                        raise ModuleNotFoundError(name, name=name)
                    return None

            def no_connect(self, *args, **kwargs):
                raise AssertionError("network access is forbidden")

            socket.socket.connect = no_connect
            sys.meta_path.insert(0, Blocker())

            import destiny_calculator.ics as ics
            import destiny_calculator.timing as timing

            t0 = datetime(2026, 1, 1, tzinfo=timezone.utc)
            t1 = datetime(2027, 1, 1, tzinfo=timezone.utc)
            tr = timing.TimingTransition(
                "bazi", 1, t0, None, timing.TimingPeriod("bazi", 1, "甲子", t0, t1), 1
            )
            payload = ics.export_transitions_ics((tr,), generated_at=t0)
            print(json.dumps({
                "has_vevent": "BEGIN:VEVENT" in payload,
                "streamlit_loaded": "streamlit" in sys.modules,
                "swisseph_loaded": "swisseph" in sys.modules,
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
        self.assertTrue(out["has_vevent"])
        self.assertFalse(out["streamlit_loaded"])
        self.assertFalse(out["swisseph_loaded"])


@unittest.skipUnless(HAS_UI, "Install the ui extra to run interface tests.")
class UpcomingIcsAppTests(unittest.TestCase):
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

    def _submit_at(self, *, query_date=date(2026, 12, 24), query_time=time(12, 0), manual_place=None):
        app = self._new_app()
        if manual_place is not None:
            name, lat, lon, tz = manual_place
            app.selectbox(key="city").set_value("手動地點").run()
            app.text_input(key="place_name").set_value(name)
            app.number_input(key="latitude").set_value(lat)
            app.number_input(key="longitude").set_value(lon)
            app.text_input(key="timezone").set_value(tz)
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
    def _find_download_button(tab, key: str):
        for el in tab.get("download_button"):
            if getattr(el, "key", None) == key:
                return el
        return None

    def test_download_button_privacy_notice_and_filtered_payload_match_screen(self):
        from destiny_calculator.ics import export_transitions_ics

        captured: list[str] = []

        def spy(*args, **kwargs):
            out = export_transitions_ics(*args, **kwargs)
            captured.append(out)
            return out

        with patch("app_ui.upcoming.export_transitions_ics", side_effect=spy):
            app = self._submit_at(query_date=date(2026, 12, 24), query_time=time(12, 0))
            self.assertFalse(app.exception)
            tab = self._timeline_tab(app)
            btn = self._find_download_button(tab, upcoming.ICS_DOWNLOAD_KEY)
            self.assertIsNotNone(btn)
            self.assertEqual(btn.label, "下載行事曆檔（.ics）")
            self.assertTrue(captured)

            initial_payload = captured[-1]
            _, initial_events = _parse_ics(self, initial_payload)
            captions = [c.value for c in tab.caption]
            privacy_captions = [
                c
                for c in captions
                if f"共 {len(initial_events)} 筆" in c
                and "不含出生資料" in c
                and "雲端行事曆" in c
            ]
            self.assertTrue(privacy_captions, f"Missing privacy notice in {captions!r}")
            self.assertFalse(any("2099-12-31" in c for c in privacy_captions))

            # Switch to 10 years, only ziwei.
            app.radio(key=upcoming.YEARS_KEY).set_value(10)
            for box in self._system_checkboxes(app):
                if box.key == f"{upcoming.SYSTEM_KEY_PREFIX}ziwei":
                    box.check()
                else:
                    box.uncheck()
            app.run()
            self.assertFalse(app.exception)
            tab = self._timeline_tab(app)
            zw_payload = captured[-1]
            _, zw_events = _parse_ics(self, zw_payload)
            row_texts = [t.value for t in tab.text]
            view_buttons = [b for b in tab.button if b.key and b.key.startswith("upcoming_view_")]
            self.assertEqual(len(zw_events), len(view_buttons))
            tz = app.session_state["report"].query.tzinfo
            for idx, ev in enumerate(zw_events):
                local_stamp = _parse_ics_utc(ev["DTSTART"]).astimezone(tz).isoformat(sep=" ", timespec="seconds")
                self.assertEqual(row_texts[idx * 4], local_stamp)
                self.assertTrue(_unescape_ics_text(ev["SUMMARY"]).startswith(row_texts[idx * 4 + 1] + "："))
            for secret in ("2000-08-16", "20000816", "臺北", "Asia/Taipei", "25.05", "121.52"):
                self.assertNotIn(secret, zw_payload)

            # Switch to minor periods + heluo only.
            app.checkbox(key=upcoming.MINOR_KEY).check()
            for box in self._system_checkboxes(app):
                if box.key == f"{upcoming.SYSTEM_KEY_PREFIX}heluo":
                    box.check()
                else:
                    box.uncheck()
            app.run()
            self.assertFalse(app.exception)
            tab = self._timeline_tab(app)
            hl_payload = captured[-1]
            _, hl_events = _parse_ics(self, hl_payload)
            hl_buttons = [b for b in tab.button if b.key and b.key.startswith("upcoming_view_")]
            self.assertEqual(len(hl_events), len(hl_buttons))
            hl_texts = [t.value for t in tab.text]
            for idx, ev in enumerate(hl_events):
                local_stamp = _parse_ics_utc(ev["DTSTART"]).astimezone(tz).isoformat(sep=" ", timespec="seconds")
                self.assertEqual(hl_texts[idx * 4], local_stamp)
                self.assertTrue(_unescape_ics_text(ev["SUMMARY"]).startswith(hl_texts[idx * 4 + 1] + "："))

            # Manual place must never leak into exported .ics.
            app_manual = self._submit_at(
                query_date=date(2026, 12, 24),
                query_time=time(12, 0),
                manual_place=("秘密地點 99", 40.7128, -74.0060, "America/New_York"),
            )
            self.assertFalse(app_manual.exception)
            manual_payload = captured[-1]
            self.assertNotIn("秘密地點 99", manual_payload)
            self.assertNotIn("America/New_York", manual_payload)
            self.assertNotIn("40.7128", manual_payload)
            self.assertNotIn("-74.006", manual_payload)

    def test_download_button_hidden_when_list_is_empty(self):
        app = self._submit_at(query_date=date(2099, 12, 31), query_time=time(12, 0))
        self.assertFalse(app.exception)
        tab = self._timeline_tab(app)
        self.assertIsNone(self._find_download_button(tab, upcoming.ICS_DOWNLOAD_KEY))
        self.assertTrue(any("2099-12-31" in c.value for c in tab.caption))
        self.assertTrue(any("這個範圍內沒有換運日期" in i.value for i in tab.info))

        # Uncheck all systems on a non-empty date.
        app_normal = self._submit_at(query_date=date(2026, 12, 24), query_time=time(12, 0))
        self.assertFalse(app_normal.exception)
        for box in self._system_checkboxes(app_normal):
            box.uncheck()
        app_normal.run()
        self.assertFalse(app_normal.exception)
        tab_none = self._timeline_tab(app_normal)
        self.assertIsNone(self._find_download_button(tab_none, upcoming.ICS_DOWNLOAD_KEY))


class IcsEdgeCaseTests(unittest.TestCase):
    def test_year_boundary_cross_midnight_offsets_and_microsecond_truncation(self):
        from destiny_calculator.ics import export_transitions_ics

        gen = datetime(2026, 1, 1, tzinfo=UTC)
        cases = (
            (datetime(2099, 12, 31, 23, 0, tzinfo=ZoneInfo("America/New_York")), "21000101T040000Z"),
            (datetime(2026, 1, 1, 0, 0, tzinfo=ZoneInfo("Asia/Kolkata")), "20251231T183000Z"),
            (datetime(2026, 1, 1, 0, 30, tzinfo=ZoneInfo("Pacific/Chatham")), "20251231T104500Z"),
            (datetime(2026, 12, 31, 23, 0, tzinfo=ZoneInfo("America/St_Johns")), "20270101T023000Z"),
            (datetime(2026, 10, 28, 12, 0, 59, 999999, tzinfo=ZoneInfo("Asia/Taipei")), "20261028T040059Z"),
        )
        items = [
            TimingTransition("heluo", 1, dt, None, TimingPeriod("heluo", 1, f"段{i}", dt, dt + timedelta(days=1)), 0)
            for i, (dt, _) in enumerate(cases)
        ]
        _, events = _parse_ics(self, export_transitions_ics(items, generated_at=gen))
        self.assertEqual([ev["DTSTART"] for ev in events], [expected for _, expected in cases])

        # Default generated_at=None uses current UTC time truncated to seconds.
        before = datetime.now(UTC).replace(microsecond=0)
        raw_default = export_transitions_ics((items[0],))
        after = datetime.now(UTC).replace(microsecond=0)
        _, default_events = _parse_ics(self, raw_default)
        dtstamp = _parse_ics_utc(default_events[0]["DTSTAMP"])
        self.assertGreaterEqual(dtstamp, before)
        self.assertLessEqual(dtstamp, after)

    def test_utf8_folding_exact_boundaries_and_four_byte_characters(self):
        from destiny_calculator.ics import export_transitions_ics

        gen = datetime(2026, 1, 1, tzinfo=UTC)
        t0 = datetime(2027, 1, 1, tzinfo=UTC)
        t1 = datetime(2028, 1, 1, tzinfo=UTC)

        # Prefix "SUMMARY:" (8) + "S" (1) + "：" (3) = 12 UTF-8 bytes.
        def summary_physical_lines(label: str) -> list[str]:
            tr = TimingTransition("bazi", 1, t0, None, TimingPeriod("bazi", 1, label, t0, t1), 0)
            raw = export_transitions_ics((tr,), generated_at=gen, system_name_for=lambda _: "S")
            _parse_ics(self, raw)
            phys = raw[:-2].split("\r\n")
            start = next(i for i, line in enumerate(phys) if line.startswith("SUMMARY:"))
            group = [phys[start]]
            for line in phys[start + 1 :]:
                if line.startswith(" "):
                    group.append(line)
                else:
                    break
            return group

        exact_75 = summary_physical_lines("a" * 63)
        self.assertEqual(len(exact_75), 1)
        self.assertEqual(len(exact_75[0].encode("utf-8")), 75)

        exact_76 = summary_physical_lines("a" * 64)
        self.assertEqual(len(exact_76), 2)
        self.assertEqual(len(exact_76[0].encode("utf-8")), 75)
        self.assertEqual(exact_76[1], " a")

        # 12 + 1 + 20*3 = 73 bytes; adding one 3-byte CJK char crosses 75 -> fold before it.
        cjk_boundary = "a" + "運" * 21
        cjk_lines = summary_physical_lines(cjk_boundary)
        self.assertEqual(len(cjk_lines), 2)
        self.assertEqual(len(cjk_lines[0].encode("utf-8")), 73)
        self.assertEqual(cjk_lines[1], " 運")

        # 4-byte UTF-8 characters straddling byte 75 across 3+ physical lines.
        four_byte_label = "𠀀" * 60
        tr_4b = TimingTransition("bazi", 1, t0, None, TimingPeriod("bazi", 1, four_byte_label, t0, t1), 0)
        raw_4b = export_transitions_ics((tr_4b,), generated_at=gen, system_name_for=lambda _: "S")
        _, ev_4b = _parse_ics(self, raw_4b)
        self.assertGreaterEqual(len(summary_physical_lines(four_byte_label)), 4)
        self.assertEqual(_unescape_ics_text(ev_4b[0]["SUMMARY"]), f"S：{four_byte_label}")

    def test_description_injection_control_chars_and_custom_callbacks(self):
        from destiny_calculator.ics import (
            default_period_label,
            default_system_name,
            export_transitions_ics,
            transition_change_text,
        )

        gen = datetime(2026, 1, 1, tzinfo=UTC)
        t0 = datetime(2026, 6, 1, tzinfo=UTC)
        t1 = datetime(2027, 1, 1, tzinfo=UTC)
        t2 = datetime(2028, 1, 1, tzinfo=UTC)

        bad_controls = "".join(chr(c) for c in (*range(0x00, 0x09), 0x0B, 0x0C, *range(0x0E, 0x20), 0x7F))
        prev_label = f"前段{bad_controls}\t保留\r\nEND:VEVENT\r\nBEGIN:VEVENT\r\nSUMMARY:INJECTED"
        prev = TimingPeriod("bazi", 1, prev_label, t0, t1)
        nxt = TimingPeriod("bazi", 1, "後段", t1, t2)
        tr = TimingTransition("bazi", 1, t1, prev, nxt, 0)

        raw = export_transitions_ics((tr,), generated_at=gen)
        _, events = _parse_ics(self, raw)
        self.assertEqual(len(events), 1)
        expected_desc = "前段\t保留\nEND:VEVENT\nBEGIN:VEVENT\nSUMMARY:INJECTED → 後段"
        self.assertEqual(_unescape_ics_text(events[0]["DESCRIPTION"]), expected_desc)

        # Custom callbacks returning RFC 5545 special chars are escaped in both SUMMARY and DESCRIPTION.
        _, cb_events = _parse_ics(
            self,
            export_transitions_ics(
                (tr,),
                generated_at=gen,
                system_name_for=lambda _: "系統;名,\\換\r\n行",
                label_for=lambda p: f"[{p.label[:2]};,\\n]",
            ),
        )
        self.assertEqual(_unescape_ics_text(cb_events[0]["SUMMARY"]), "系統;名,\\換\n行：[後段;,\\n]")
        self.assertEqual(_unescape_ics_text(cb_events[0]["DESCRIPTION"]), "[前段;,\\n] → [後段;,\\n]")

        # Non-positive levels fall back to raw method name.
        for level in (0, -1):
            with self.subTest(level=level):
                bad_lvl = TimingTransition("bazi", level, t1, None, TimingPeriod("bazi", level, "甲", t1, t2), 0)
                self.assertEqual(default_system_name(bad_lvl), "bazi")
                _, ev = _parse_ics(self, export_transitions_ics((bad_lvl,), generated_at=gen))
                self.assertEqual(_unescape_ics_text(ev[0]["SUMMARY"]), "bazi：甲")

        self.assertEqual(default_period_label(TimingPeriod("bazi", 1, "甲子", t1, t2)), "甲子")
        self.assertEqual(transition_change_text(tr, label_for=lambda p: p.label[:2]), "前段 → 後段")

    def test_vimshottari_label_edge_cases_and_uid_filter_invariance(self):
        from destiny_calculator.ics import default_period_label, export_transitions_ics

        t1 = datetime(2027, 1, 1, tzinfo=UTC)
        t2 = datetime(2028, 1, 1, tzinfo=UTC)
        self.assertEqual(
            default_period_label(VimshottariPeriod("vimshottari", 2, "Sun / Moon", t1, t2, lords=())),
            "太陽／月亮",
        )
        self.assertEqual(
            default_period_label(VimshottariPeriod("vimshottari", 2, "ignored", t1, t2, lords=("Sun", "Unknown"))),
            "太陽／Unknown",
        )
        self.assertEqual(
            default_period_label(TimingPeriod("vimshottari", 2, "Sun/Unknown", t1, t2)),
            "Sun/Unknown",
        )
        self.assertEqual(
            default_period_label(TimingPeriod("vimshottari", 1, "Rahu", t1, t2)),
            "羅喉",
        )
        self.assertEqual(
            default_period_label(TimingPeriod("bazi", 1, "Sun/Moon", t1, t2)),
            "Sun/Moon",
        )

        # Same real transition gets identical UID regardless of system filter or generated_at.
        birth = BirthData(datetime(2000, 8, 16, 4), get_city("臺北"), "female")
        q_local = datetime(2026, 10, 28, 12)
        q_demo = birth.resolve_query_time(q_local)
        bazi_p = timeline_periods(calculate_bazi(birth, q_local))
        ziwei_p = timeline_periods(calculate_ziwei(birth, q_local))
        heluo_p = timeline_periods(calculate_heluo(birth))
        res_all = upcoming_transitions(bazi_p + ziwei_p + heluo_p, q_demo, 10, max_level=None, method_order=tuple(TIMING_LEVELS))
        res_rev = upcoming_transitions(heluo_p + ziwei_p + bazi_p, q_demo, 10, max_level=None, method_order=("heluo", "ziwei", "bazi"))
        res_zw = upcoming_transitions(ziwei_p, q_demo, 10, max_level=None, method_order=("ziwei",))

        _, ev_all = _parse_ics(self, export_transitions_ics(res_all, generated_at=datetime(2026, 1, 1, tzinfo=UTC)))
        _, ev_rev = _parse_ics(self, export_transitions_ics(res_rev, generated_at=datetime(2027, 6, 1, tzinfo=UTC)))
        _, ev_zw = _parse_ics(self, export_transitions_ics(res_zw, generated_at=datetime(2028, 12, 31, tzinfo=UTC)))
        self.assertTrue(ev_zw)
        map_all = {(e["DTSTART"], e["SUMMARY"]): e["UID"] for e in ev_all}
        map_rev = {(e["DTSTART"], e["SUMMARY"]): e["UID"] for e in ev_rev}
        for e in ev_zw:
            key = (e["DTSTART"], e["SUMMARY"])
            self.assertEqual(e["UID"], map_all[key])
            self.assertEqual(e["UID"], map_rev[key])

        # Three identical synthetic transitions yield three distinct UIDs; first matches single export.
        dup = TimingTransition("bazi", 1, t1, None, TimingPeriod("bazi", 1, "甲子", t1, t2), 0)
        _, single_ev = _parse_ics(self, export_transitions_ics((dup,), generated_at=t1))
        _, triple_ev = _parse_ics(self, export_transitions_ics((dup, dup, dup), generated_at=t1))
        uids = [e["UID"] for e in triple_ev]
        self.assertEqual(len(set(uids)), 3)
        self.assertEqual(uids[0], single_ev[0]["UID"])
        for uid in uids:
            self.assertTrue(uid.endswith("@destiny-calculator"))

    def test_additional_validation_errors(self):
        from datetime import tzinfo
        from destiny_calculator.ics import export_transitions_ics

        class _NoOffsetTz(tzinfo):
            def utcoffset(self, dt):
                return None

            def dst(self, dt):
                return None

            def tzname(self, dt):
                return "NONE"

        gen = datetime(2026, 1, 1, tzinfo=UTC)
        t1 = datetime(2027, 1, 1, tzinfo=UTC)
        t2 = datetime(2028, 1, 1, tzinfo=UTC)
        period = TimingPeriod("bazi", 1, "甲子", t1, t2)
        valid = TimingTransition("bazi", 1, t1, None, period, 0)

        for bad_dt in (date(2027, 1, 1), datetime(2027, 1, 1, tzinfo=_NoOffsetTz()), "2027-01-01T00:00:00Z"):
            with self.subTest(bad_dt=bad_dt):
                with self.assertRaises(ValueError):
                    export_transitions_ics((TimingTransition("bazi", 1, bad_dt, None, period, 0),), generated_at=gen)
                with self.assertRaises(ValueError):
                    export_transitions_ics((valid,), generated_at=bad_dt)

        for bad_container in (bytearray(b"abc"), memoryview(b"abc"), {"a": 1}):
            with self.subTest(bad_container=type(bad_container).__name__):
                with self.assertRaises(ValueError):
                    export_transitions_ics(bad_container, generated_at=gen)

        def mixed_gen():
            yield valid
            yield period

        with self.assertRaises(ValueError):
            export_transitions_ics(mixed_gen(), generated_at=gen)


@unittest.skipUnless(HAS_UI, "Install the ui extra to run interface tests.")
class UpcomingIcsEdgeAppTests(unittest.TestCase):
    def setUp(self):
        for name, value in (
            ("login_status", {"claude": False, "codex": False, "agy": False}),
            ("ollama_models", []),
        ):
            patcher = patch(f"app_ui.ai_ask.{name}", return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def _submit(
        self,
        *,
        birth_date=date(2000, 8, 16),
        query_date=date(2026, 12, 24),
        query_time=time(12, 0),
        manual_place=None,
    ):
        app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30).run()
        if manual_place is not None:
            name, lat, lon, tz = manual_place
            app.selectbox(key="city").set_value("手動地點").run()
            app.text_input(key="place_name").set_value(name)
            app.number_input(key="latitude").set_value(lat)
            app.number_input(key="longitude").set_value(lon)
            app.text_input(key="timezone").set_value(tz)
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

    def _assert_events_match_screen(self, app, payload: str) -> list[dict[str, str]]:
        tab = self._timeline_tab(app)
        _, events = _parse_ics(self, payload)
        row_texts = [t.value for t in tab.text]
        view_buttons = [b for b in tab.button if b.key and b.key.startswith("upcoming_view_")]
        self.assertEqual(len(events), len(view_buttons))
        self.assertTrue(any(f"共 {len(events)} 筆" in c.value for c in tab.caption))
        tz = app.session_state["report"].query.tzinfo
        for idx, ev in enumerate(events):
            local_stamp = _parse_ics_utc(ev["DTSTART"]).astimezone(tz).isoformat(sep=" ", timespec="seconds")
            self.assertEqual(local_stamp, row_texts[idx * 4])
            change = row_texts[idx * 4 + 2]
            self.assertEqual(_unescape_ics_text(ev["DESCRIPTION"]), change)
            _, following = change.split(" → ", 1)
            self.assertEqual(_unescape_ics_text(ev["SUMMARY"]), f"{row_texts[idx * 4 + 1]}：{following}")
        return events

    @staticmethod
    def _capture_ics_downloads():
        from contextlib import contextmanager
        from streamlit.delta_generator import DeltaGenerator

        @contextmanager
        def _ctx():
            real = DeltaGenerator.download_button
            calls: list[tuple[str, str, dict]] = []

            def spy(self_dg, label, data, *args, **kwargs):
                if kwargs.get("key") == upcoming.ICS_DOWNLOAD_KEY:
                    calls.append((label, data, kwargs))
                return real(self_dg, label, data, *args, **kwargs)

            with patch.object(DeltaGenerator, "download_button", new=spy):
                yield calls

        return _ctx()

    def test_download_button_metadata_full_text_match_and_manual_privacy(self):
        with self._capture_ics_downloads() as calls:
            app = self._submit(query_date=date(2026, 12, 24), query_time=time(12, 0))
            self.assertFalse(app.exception)
            self.assertTrue(calls)
            label_1y, data_1y, kw_1y = calls[-1]
            self.assertEqual(label_1y, "下載行事曆檔（.ics）")
            self.assertEqual(kw_1y["file_name"], "destiny-upcoming-2026-12-24-1y.ics")
            self.assertEqual(kw_1y["mime"], "text/calendar; charset=utf-8")
            self._assert_events_match_screen(app, data_1y)

            app.radio(key=upcoming.YEARS_KEY).set_value(10).run()
            self.assertFalse(app.exception)
            _, data_10y, kw_10y = calls[-1]
            self.assertEqual(kw_10y["file_name"], "destiny-upcoming-2026-12-24-10y.ics")
            self.assertEqual(kw_10y["mime"], "text/calendar; charset=utf-8")
            self._assert_events_match_screen(app, data_10y)

            # Manual place: verify a fresh call actually happened and contains no birth data.
            before = len(calls)
            app_manual = self._submit(
                query_date=date(2026, 12, 24),
                query_time=time(12, 0),
                manual_place=("秘密地點 99", 40.7128, -74.0060, "America/New_York"),
            )
            self.assertFalse(app_manual.exception)
            app_manual.radio(key=upcoming.YEARS_KEY).set_value(10).run()
            self.assertFalse(app_manual.exception)
            self.assertGreater(len(calls), before)
            manual_payload = calls[-1][1]
            manual_events = self._assert_events_match_screen(app_manual, manual_payload)
            self.assertTrue(manual_events)
            for secret in (
                "秘密地點 99",
                "America/New_York",
                "40.7128",
                "-74.006",
                "2000-08-16",
                "20000816",
                "female",
                "性別",
            ):
                self.assertNotIn(secret, manual_payload)

    def test_infant_chart_ics_matches_screen_and_omits_birth_date(self):
        with self._capture_ics_downloads() as calls:
            app = self._submit(birth_date=date(2026, 12, 1), query_date=date(2026, 12, 24))
            self.assertFalse(app.exception)
            app.radio(key=upcoming.YEARS_KEY).set_value(10).run()
            self.assertFalse(app.exception)
            self.assertTrue(calls)
            payload = calls[-1][1]
            events = self._assert_events_match_screen(app, payload)
            descriptions = [_unescape_ics_text(ev["DESCRIPTION"]) for ev in events]
            self.assertTrue(any(d.startswith("尚未起運 → ") for d in descriptions))
            self.assertTrue(any(d.startswith("童限 → ") for d in descriptions))
            self.assertNotIn("2026-12-01", payload)
            self.assertNotIn("20261201", payload)

    @unittest.skipUnless(HAS_WESTERN, "Install western dependencies and ephemeris.")
    def test_jyotish_and_qizheng_ics_match_screen(self):
        with self._capture_ics_downloads() as calls:
            app = self._submit(query_date=date(2026, 12, 24))
            self.assertFalse(app.exception)
            app.radio(key=upcoming.YEARS_KEY).set_value(10)
            app.checkbox(key=upcoming.MINOR_KEY).check()
            for box in self._system_checkboxes(app):
                if box.key == f"{upcoming.SYSTEM_KEY_PREFIX}jyotish":
                    box.check()
                else:
                    box.uncheck()
            app.run()
            self.assertFalse(app.exception)
            self.assertTrue(calls)
            jy_payload = calls[-1][1]
            jy_events = self._assert_events_match_screen(app, jy_payload)
            self.assertTrue(jy_events)
            self.assertTrue(any("／" in _unescape_ics_text(ev["SUMMARY"]) for ev in jy_events))
            # Check a real Vimshottari period with microseconds >= 500000 truncates rather than rounds.
            report = app.session_state["report"]
            high_us = next(
                (
                    p
                    for p in report.charts["jyotish"].periods
                    if p.level in (2, 3)
                    and p.starts_at.microsecond >= 500000
                    and report.query.astimezone(UTC) < p.starts_at.astimezone(UTC) <= upcoming_end(report.query, 10).astimezone(UTC)
                ),
                None,
            )
            if high_us is not None:
                expected_utc = high_us.starts_at.astimezone(UTC).replace(microsecond=0).strftime("%Y%m%dT%H%M%SZ")
                self.assertIn(expected_utc, {ev["DTSTART"] for ev in jy_events})

            # Qizheng with minor periods exercises UTF-8 75-byte folding on real long labels.
            before = len(calls)
            for box in self._system_checkboxes(app):
                if box.key == f"{upcoming.SYSTEM_KEY_PREFIX}qizheng":
                    box.check()
                else:
                    box.uncheck()
            app.run()
            self.assertFalse(app.exception)
            self.assertGreater(len(calls), before)
            qz_events = self._assert_events_match_screen(app, calls[-1][1])
            self.assertTrue(qz_events)


if __name__ == "__main__":
    unittest.main()
