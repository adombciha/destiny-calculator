"""Unit, DST/boundary, minimal-env, and Streamlit UI tests for birth-hour comparison."""

import importlib.util
import json
import os
import subprocess
import sys
import textwrap
import unittest
from dataclasses import FrozenInstanceError
from datetime import UTC, date, datetime, time
from pathlib import Path
from unittest.mock import patch

from destiny_calculator import (
    BirthData,
    BirthPlace,
    calculate_bazi,
    calculate_chenggu,
    calculate_heluo,
    calculate_ziwei,
    export_report_json,
    get_city,
)

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
HAS_UI = importlib.util.find_spec("streamlit") is not None

if HAS_UI:
    from streamlit.testing.v1 import AppTest

    from app_ui import birth_hours as birth_hours_ui

EXPECTED_LABELS = (
    "早子（00:00–01:00）",
    "丑（01:00–03:00）",
    "寅（03:00–05:00）",
    "卯（05:00–07:00）",
    "辰（07:00–09:00）",
    "巳（09:00–11:00）",
    "午（11:00–13:00）",
    "未（13:00–15:00）",
    "申（15:00–17:00）",
    "酉（17:00–19:00）",
    "戌（19:00–21:00）",
    "亥（21:00–23:00）",
    "晚子（23:00–24:00）",
)

EXPECTED_COLUMNS = (
    "時段",
    "備註",
    "四柱",
    "紫微命宮干支",
    "命宮主星",
    "五行局",
    "河洛先天卦",
    "稱骨重量",
)

MINIMAL_ENV_CHILD = textwrap.dedent("""
    import importlib.abc, json, socket, sys
    from datetime import datetime

    BLOCKED = {"swisseph", "streamlit"}

    class Blocker(importlib.abc.MetaPathFinder):
        def find_spec(self, name, path=None, target=None):
            if name.partition(".")[0] in BLOCKED:
                raise ModuleNotFoundError(f"No module named {name!r}", name=name)
            return None

    sys.meta_path.insert(0, Blocker())

    def no_network(*args, **kwargs):
        raise OSError("network disabled in minimal-env test")

    socket.socket.connect = no_network
    socket.socket.connect_ex = no_network

    from destiny_calculator import BirthData, get_city
    from destiny_calculator.birth_hours import compare_birth_hours

    birth = BirthData(datetime(2000, 8, 16, 4, 0), get_city("臺北"), "female")
    rows = compare_birth_hours(birth)
    print(json.dumps({
        "count": len(rows),
        "statuses": [r.time_status for r in rows],
        "current_indices": [r.slot.index for r in rows if r.is_current],
        "blocked_loaded": sorted(
            m for m in sys.modules if m.partition(".")[0] in BLOCKED
        ),
    }))
""")


def _engine_snapshot(birth: BirthData) -> dict:
    bazi = calculate_bazi(birth, birth.local_datetime, fold=birth.resolved_datetime.fold)
    ziwei = calculate_ziwei(birth, birth.local_datetime, fold=birth.resolved_datetime.fold)
    heluo = calculate_heluo(birth)
    chenggu = calculate_chenggu(birth)
    ming = next(p for p in ziwei.palaces if p.name == "命宮")
    return {
        "four_pillars": tuple(p.gan_zhi for p in (bazi.year, bazi.month, bazi.day, bazi.hour)),
        "ziwei_ming_gan_zhi": ming.gan_zhi,
        "ziwei_major_stars": tuple(s.name for s in ming.major_stars),
        "ziwei_five_elements_class": ziwei.five_elements_class,
        "heluo_hexagram": heluo.earlier_heaven.name,
        "heluo_yuan_tang": heluo.earlier_heaven.line_name,
        "chenggu_weight_text": chenggu.weight_text,
    }


def _find_empty_ming_birth() -> BirthData:
    place = get_city("臺北")
    for day in range(1, 20):
        for hour in range(0, 24, 2):
            birth = BirthData(datetime(2000, 1, day, hour, 0), place, "female")
            chart = calculate_ziwei(birth, birth.local_datetime)
            ming = next(p for p in chart.palaces if p.name == "命宮")
            if not ming.major_stars:
                return birth
    raise AssertionError("Could not find a date/hour with an empty Ziwei Ming palace.")


class BirthHoursTests(unittest.TestCase):
    def test_demo_chart_produces_13_slots_and_current_row_matches_all_engines(self):
        from destiny_calculator.birth_hours import (
            BIRTH_HOUR_SLOTS,
            BirthHourRow,
            BirthHourSlot,
            compare_birth_hours,
            slot_index_for_hour,
        )

        birth = BirthData(datetime(2000, 8, 16, 4, 0), get_city("臺北"), "female")
        rows = compare_birth_hours(birth)

        self.assertIsInstance(rows, tuple)
        self.assertEqual(len(rows), 13)
        self.assertEqual(tuple(r.slot.label for r in rows), EXPECTED_LABELS)
        self.assertEqual(tuple(s.label for s in BIRTH_HOUR_SLOTS), EXPECTED_LABELS)
        self.assertEqual([r.slot.index for r in rows], list(range(13)))
        self.assertEqual(slot_index_for_hour(4), 2)

        for invalid_hour in (-1, 24, True, 1.0, "4"):
            with self.subTest(invalid_hour=invalid_hour), self.assertRaises(ValueError):
                slot_index_for_hour(invalid_hour)

        current_rows = [r for r in rows if r.is_current]
        self.assertEqual(len(current_rows), 1)
        current = current_rows[0]
        self.assertEqual(current.slot.index, 2)
        self.assertEqual(current.slot.name, "寅")
        self.assertEqual(current.birth, birth)
        self.assertEqual(current.time_status, "ok")
        self.assertIsNone(current.fold)

        for row in rows:
            with self.subTest(slot=row.slot.name):
                self.assertIsInstance(row, BirthHourRow)
                self.assertIsInstance(row.slot, BirthHourSlot)
                if not row.is_current:
                    self.assertEqual(
                        row.birth,
                        BirthData(
                            datetime.combine(date(2000, 8, 16), time(row.slot.start_hour, 0)),
                            birth.place,
                            birth.gender,
                        ),
                    )
                expected = _engine_snapshot(row.birth)
                for field_name, value in expected.items():
                    self.assertEqual(getattr(row, field_name), value)

        with self.assertRaises(FrozenInstanceError):
            current.is_current = False
        with self.assertRaises(FrozenInstanceError):
            current.slot.name = "卯"

    def test_early_zi_and_late_zi_follow_sect_2_and_empty_palace_formatting(self):
        from destiny_calculator.birth_hours import compare_birth_hours

        birth = BirthData(datetime(2000, 8, 16, 4, 0), get_city("臺北"), "female")
        rows = compare_birth_hours(birth)
        early_zi, late_zi = rows[0], rows[12]

        self.assertNotEqual(early_zi, late_zi)
        self.assertEqual(late_zi.four_pillars[2], rows[6].four_pillars[2])
        self.assertEqual(late_zi.four_pillars[2], "丙午")
        next_day_early_zi = calculate_bazi(
            BirthData(datetime(2000, 8, 17, 0, 0), birth.place, birth.gender),
            datetime(2000, 8, 17, 0, 0),
        )
        self.assertEqual(late_zi.four_pillars[3], next_day_early_zi.hour.gan_zhi)
        self.assertEqual(late_zi.four_pillars[3], "庚子")
        self.assertEqual(early_zi.four_pillars[3], "戊子")
        self.assertNotEqual(late_zi.four_pillars[3], early_zi.four_pillars[3])

        empty_birth = _find_empty_ming_birth()
        empty_rows = compare_birth_hours(empty_birth)
        empty_current = next(r for r in empty_rows if r.is_current)
        self.assertEqual(empty_current.ziwei_major_stars, ())
        if HAS_UI:
            formatted = birth_hours_ui.table_rows(empty_rows)
            self.assertEqual(formatted[empty_current.slot.index]["命宮主星"], "無主星")

    def test_taipei_1974_dst_nonexistent_early_zi_and_ambiguous_late_zi(self):
        from destiny_calculator.birth_hours import compare_birth_hours

        taipei = get_city("臺北")
        spring_birth = BirthData(datetime(1974, 4, 1, 12, 0), taipei, "female")
        spring_rows = compare_birth_hours(spring_birth)
        self.assertEqual(spring_rows[0].time_status, "nonexistent")
        self.assertIsNone(spring_rows[0].birth)
        self.assertIsNone(spring_rows[0].fold)
        for field_name in (
            "four_pillars",
            "ziwei_ming_gan_zhi",
            "ziwei_major_stars",
            "ziwei_five_elements_class",
            "heluo_hexagram",
            "heluo_yuan_tang",
            "chenggu_weight_text",
        ):
            self.assertIsNone(getattr(spring_rows[0], field_name))
        for row in spring_rows[1:]:
            self.assertEqual(row.time_status, "ok")
            self.assertIsNotNone(row.four_pillars)
            self.assertIsNotNone(row.ziwei_ming_gan_zhi)
            self.assertIsNotNone(row.heluo_hexagram)
            self.assertIsNotNone(row.chenggu_weight_text)

        if HAS_UI:
            spring_table = birth_hours_ui.table_rows(spring_rows)
            self.assertEqual(spring_table[0]["備註"], "這個時刻不存在")
            for col in EXPECTED_COLUMNS[2:]:
                self.assertEqual(spring_table[0][col], "—")

        autumn_birth = BirthData(datetime(1974, 9, 30, 12, 0), taipei, "female")
        autumn_rows = compare_birth_hours(autumn_birth)
        late_zi = autumn_rows[12]
        self.assertEqual(late_zi.time_status, "ambiguous")
        self.assertEqual(late_zi.fold, 0)
        self.assertEqual(late_zi.birth.resolved_datetime.fold, 0)
        self.assertEqual(late_zi.birth.utc_datetime, datetime(1974, 9, 30, 14, 0, tzinfo=UTC))
        self.assertIsNotNone(late_zi.four_pillars)
        self.assertIsNotNone(late_zi.ziwei_ming_gan_zhi)
        self.assertIsNotNone(late_zi.heluo_hexagram)
        self.assertIsNotNone(late_zi.chenggu_weight_text)
        if HAS_UI:
            autumn_table = birth_hours_ui.table_rows(autumn_rows)
            self.assertIn("第一次", autumn_table[12]["備註"])

        denver = BirthPlace("Denver", 39.7392, -104.9903, "America/Denver")
        denver_birth = BirthData(datetime(2038, 11, 7, 1, 30), denver, "male", fold=1)
        denver_rows = compare_birth_hours(denver_birth)
        denver_current = denver_rows[1]
        self.assertTrue(denver_current.is_current)
        self.assertEqual(denver_current.birth, denver_birth)
        self.assertEqual(denver_current.time_status, "ambiguous")
        self.assertEqual(denver_current.fold, 1)
        self.assertEqual(
            denver_current.four_pillars,
            _engine_snapshot(denver_birth)["four_pillars"],
        )
        if HAS_UI:
            denver_table = birth_hours_ui.table_rows(denver_rows)
            self.assertIn("目前（01:30）", denver_table[1]["備註"])
            self.assertIn("第二次", denver_table[1]["備註"])

        london = BirthPlace("London", 51.5074, -0.1278, "Europe/London")
        london_birth = BirthData(datetime(2024, 3, 31, 2, 30), london, "female")
        london_rows = compare_birth_hours(london_birth)
        london_current = london_rows[1]
        self.assertTrue(london_current.is_current)
        self.assertEqual(london_current.birth, london_birth)
        self.assertEqual(london_current.time_status, "ok")
        self.assertIsNone(london_current.fold)
        self.assertIsNotNone(london_current.four_pillars)

        non_ambiguous_fold1 = BirthData(datetime(2000, 8, 16, 4, 0), taipei, "female", fold=1)
        na_rows = compare_birth_hours(non_ambiguous_fold1)
        self.assertEqual(na_rows[2].time_status, "ok")
        self.assertIsNone(na_rows[2].fold)

    def test_1900_pre_ziwei_floor_and_per_column_failure_isolation(self):
        from destiny_calculator.birth_hours import compare_birth_hours

        taipei = get_city("臺北")
        early_birth = BirthData(datetime(1900, 1, 10, 12, 0), taipei, "female")
        early_rows = compare_birth_hours(early_birth)
        self.assertEqual(len(early_rows), 13)
        for row in early_rows:
            self.assertIsNone(row.ziwei_ming_gan_zhi)
            self.assertIsNone(row.ziwei_major_stars)
            self.assertIsNone(row.ziwei_five_elements_class)
            self.assertIsNotNone(row.four_pillars)
            self.assertIsNotNone(row.heluo_hexagram)
            self.assertIsNotNone(row.heluo_yuan_tang)
            self.assertIsNotNone(row.chenggu_weight_text)
        if HAS_UI:
            early_table = birth_hours_ui.table_rows(early_rows)
            for item in early_table:
                self.assertEqual(item["紫微命宮干支"], "無法計算")
                self.assertEqual(item["命宮主星"], "無法計算")
                self.assertEqual(item["五行局"], "無法計算")
                self.assertNotEqual(item["四柱"], "無法計算")
                self.assertNotEqual(item["河洛先天卦"], "無法計算")
                self.assertNotEqual(item["稱骨重量"], "無法計算")

        demo = BirthData(datetime(2000, 8, 16, 4, 0), taipei, "female")
        with patch("destiny_calculator.heluo.calculate_heluo", side_effect=ValueError("heluo down")):
            heluo_fail = compare_birth_hours(demo)
        for row in heluo_fail:
            self.assertIsNone(row.heluo_hexagram)
            self.assertIsNone(row.heluo_yuan_tang)
            self.assertIsNotNone(row.four_pillars)
            self.assertIsNotNone(row.ziwei_ming_gan_zhi)
            self.assertIsNotNone(row.chenggu_weight_text)
        if HAS_UI:
            self.assertEqual(birth_hours_ui.table_rows(heluo_fail)[0]["河洛先天卦"], "無法計算")

        with patch("destiny_calculator.chenggu.calculate_chenggu", side_effect=ValueError("chenggu down")):
            chenggu_fail = compare_birth_hours(demo)
        for row in chenggu_fail:
            self.assertIsNone(row.chenggu_weight_text)
            self.assertIsNotNone(row.four_pillars)
            self.assertIsNotNone(row.ziwei_ming_gan_zhi)
            self.assertIsNotNone(row.heluo_hexagram)
        if HAS_UI:
            self.assertEqual(birth_hours_ui.table_rows(chenggu_fail)[0]["稱骨重量"], "無法計算")

        for boundary in (datetime(1900, 1, 31, 0, 0), datetime(2099, 12, 31, 23, 59)):
            with self.subTest(boundary=boundary):
                rows = compare_birth_hours(BirthData(boundary, taipei, "male"))
                self.assertEqual(len(rows), 13)
                for row in rows:
                    self.assertEqual(row.time_status, "ok")
                    self.assertIsNotNone(row.ziwei_ming_gan_zhi)

        with self.assertRaises(ValueError):
            compare_birth_hours(None)

    def test_birth_hours_module_imports_without_swisseph_streamlit_or_network(self):
        env = {
            **os.environ,
            "PYTHONPATH": os.pathsep.join(
                [str(SRC), os.environ.get("PYTHONPATH", "")]
            ).rstrip(os.pathsep),
            "PYTHONIOENCODING": "utf-8",
        }
        proc = subprocess.run(
            [sys.executable, "-c", MINIMAL_ENV_CHILD],
            cwd=ROOT,
            env=env,
            capture_output=True,
            text=True,
            timeout=120,
            encoding="utf-8",
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = json.loads(proc.stdout.strip().splitlines()[-1])
        self.assertEqual(out["count"], 13)
        self.assertEqual(out["statuses"], ["ok"] * 13)
        self.assertEqual(out["current_indices"], [2])
        self.assertEqual(out["blocked_loaded"], [])


@unittest.skipUnless(HAS_UI, "Install the ui extra to run interface tests.")
class BirthHoursAppTests(unittest.TestCase):
    def setUp(self):
        for name, value in (
            ("login_status", {"claude": False, "codex": False, "agy": False}),
            ("ollama_models", []),
        ):
            patcher = patch(f"app_ui.ai_ask.{name}", return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)

    @staticmethod
    def _new_app():
        return AppTest.from_file(str(ROOT / "app.py"), default_timeout=30).run()

    @staticmethod
    def _expander(app):
        return next(e for e in app.expander if e.label == "出生時辰對照")

    def test_collapsed_panel_does_not_calculate_and_expanding_renders_13_rows(self):
        with patch(
            "destiny_calculator.birth_hours.compare_birth_hours",
            side_effect=AssertionError("must not calculate while collapsed"),
        ):
            app = self._new_app()
            app.button(key="submit_birth").click().run()
            self.assertFalse(app.exception)
            self._expander(app)

        app.session_state["birth_hours_open"] = True
        app.run()
        self.assertFalse(app.exception)
        panel = self._expander(app)
        self.assertEqual(len(panel.dataframe), 1)
        df = panel.dataframe[0].value
        self.assertEqual(len(df), 13)
        self.assertEqual(tuple(df.columns), EXPECTED_COLUMNS)
        self.assertEqual(df.iloc[2]["備註"], "目前（04:00）")
        captions = "\n".join(c.value for c in panel.caption)
        self.assertIn("不判斷哪個時辰才對", captions)
        self.assertIn("節氣交接日", captions)

    def test_same_day_query_and_1900_birth_and_dst_dates_render_cleanly(self):
        app = self._new_app()
        app.checkbox(key="use_now").uncheck().run()
        app.date_input(key="query_date").set_value(date(2000, 8, 16))
        app.time_input(key="query_time").set_value(time(4, 0))
        app.button(key="submit_birth").click().run()
        app.session_state["birth_hours_open"] = True
        app.run()
        self.assertFalse(app.exception)
        df = self._expander(app).dataframe[0].value
        self.assertEqual(len(df), 13)
        for col in EXPECTED_COLUMNS[2:]:
            self.assertFalse((df[col] == "無法計算").any(), col)

        for birth_day, check in (
            (date(1900, 1, 10), "1900"),
            (date(1974, 4, 1), "dst_spring"),
            (date(1974, 9, 30), "dst_autumn"),
        ):
            with self.subTest(case=check):
                app = self._new_app()
                app.date_input(key="birth_date").set_value(birth_day)
                app.time_input(key="birth_time").set_value(time(12, 0))
                app.button(key="submit_birth").click().run()
                app.session_state["birth_hours_open"] = True
                app.run()
                self.assertFalse(app.exception)
                df = self._expander(app).dataframe[0].value
                if check == "1900":
                    for col in ("紫微命宮干支", "命宮主星", "五行局"):
                        self.assertTrue((df[col] == "無法計算").all())
                    for col in ("四柱", "河洛先天卦", "稱骨重量"):
                        self.assertFalse((df[col] == "無法計算").any())
                elif check == "dst_spring":
                    self.assertEqual(df.iloc[0]["備註"], "這個時刻不存在")
                    for col in EXPECTED_COLUMNS[2:]:
                        self.assertEqual(df.iloc[0][col], "—")
                else:
                    self.assertIn("第一次", df.iloc[12]["備註"])
                    for col in EXPECTED_COLUMNS[2:]:
                        self.assertNotIn(df.iloc[12][col], ("—", "無法計算"))

    def test_export_json_and_existing_charts_unchanged_and_manual_place_not_in_caption(self):
        app = self._new_app()
        app.selectbox(key="city").set_value("手動地點").run()
        marker = "![x](http://example.test/a)"
        app.text_input(key="place_name").set_value(marker)
        app.button(key="submit_birth").click().run()
        self.assertFalse(app.exception)
        report_before = app.session_state["report"]
        json_before = json.loads(
            export_report_json(
                tuple(report_before.charts.values()),
                errors=report_before.errors,
                query_datetime=report_before.query,
            )
        )

        app.session_state["birth_hours_open"] = True
        app.run()
        self.assertFalse(app.exception)
        report_after = app.session_state["report"]
        json_after = json.loads(
            export_report_json(
                tuple(report_after.charts.values()),
                errors=report_after.errors,
                query_datetime=report_after.query,
            )
        )
        json_before.pop("generated_at")
        json_after.pop("generated_at")
        self.assertEqual(report_before.charts, report_after.charts)
        self.assertEqual(json_before, json_after)

        panel = self._expander(app)
        for cap in panel.caption:
            self.assertNotIn(marker, cap.value)
        for md in panel.markdown:
            self.assertNotIn(marker, md.value)


if __name__ == "__main__":
    unittest.main()
