"""Unit, DST/boundary, minimal-env, and Streamlit UI tests for birth-hour comparison."""

import ast
import importlib.util
import json
import os
import subprocess
import sys
import textwrap
import unittest
from dataclasses import FrozenInstanceError, replace
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zoneinfo import ZoneInfo

from destiny_calculator import (
    BirthData,
    BirthPlace,
    calculate_bazi,
    calculate_chenggu,
    calculate_heluo,
    calculate_western,
    calculate_ziwei,
    export_report_json,
    get_city,
    western,
)

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
EPHEMERIS = ROOT / "data" / "ephemeris"
HAS_UI = importlib.util.find_spec("streamlit") is not None
HAS_WESTERN = importlib.util.find_spec("swisseph") is not None and all(
    (EPHEMERIS / name).is_file() for name in ("sepl_18.se1", "semo_18.se1")
)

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
    "西洋上升星座",
)

MINIMAL_ENV_CHILD = textwrap.dedent("""
    import importlib.abc, json, socket, sys
    from datetime import datetime
    from pathlib import Path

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
    ephem = Path.cwd() / "data" / "ephemeris"
    rows_no_ephem = compare_birth_hours(birth)
    rows_with_ephem = compare_birth_hours(birth, ephemeris_path=ephem)
    print(json.dumps({
        "cases": [
            {
                "count": len(rows),
                "statuses": [r.time_status for r in rows],
                "current_indices": [r.slot.index for r in rows if r.is_current],
                "western_all_none": all(r.western_ascendant_signs is None for r in rows),
                "chinese_all_present": all(
                    r.four_pillars is not None
                    and r.ziwei_ming_gan_zhi is not None
                    and r.heluo_hexagram is not None
                    and r.chenggu_weight_text is not None
                    for r in rows
                ),
            }
            for rows in (rows_no_ephem, rows_with_ephem)
        ],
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
        self.assertEqual(len(out["cases"]), 2)
        for case in out["cases"]:
            self.assertEqual(case["count"], 13)
            self.assertEqual(case["statuses"], ["ok"] * 13)
            self.assertEqual(case["current_indices"], [2])
            self.assertTrue(case["western_all_none"])
            self.assertTrue(case["chinese_all_present"])
        self.assertEqual(out["blocked_loaded"], [])

    def test_all_24_hours_and_minute_boundaries_map_to_expected_slot(self):
        from destiny_calculator.birth_hours import compare_birth_hours, slot_index_for_hour

        expected_indices = [0] + [i for i in range(1, 12) for _ in range(2)] + [12]
        self.assertEqual([slot_index_for_hour(h) for h in range(24)], expected_indices)

        taipei = get_city("臺北")
        for hour, minute, expected_index, expected_name in (
            (0, 59, 0, "早子"),
            (1, 0, 1, "丑"),
            (2, 59, 1, "丑"),
            (22, 59, 11, "亥"),
            (23, 0, 12, "晚子"),
            (23, 59, 12, "晚子"),
        ):
            with self.subTest(time=f"{hour:02d}:{minute:02d}"):
                birth = BirthData(datetime(2000, 8, 16, hour, minute), taipei, "female")
                rows = compare_birth_hours(birth)
                current_rows = [r for r in rows if r.is_current]
                self.assertEqual(len(current_rows), 1)
                current = current_rows[0]
                self.assertEqual(current.slot.index, expected_index)
                self.assertEqual(current.slot.name, expected_name)
                self.assertEqual(current.birth, birth)
                self.assertEqual(current.birth.local_datetime.minute, minute)
                if HAS_UI:
                    note = birth_hours_ui.table_rows(rows)[expected_index]["備註"]
                    self.assertEqual(note, f"目前（{hour:02d}:{minute:02d}）")

    def test_solar_term_boundary_in_new_york_and_male_gender_propagation(self):
        from destiny_calculator.birth_hours import compare_birth_hours

        ny = BirthPlace("New York", 40.7128, -74.006, "America/New_York")
        # 立春 2024 is 2024-02-04 16:27 UTC+8 = 03:27 EST (inside 寅 03:00–05:00).
        in_yin = BirthData(datetime(2024, 2, 4, 4, 0), ny, "male")
        in_yin_rows = compare_birth_hours(in_yin)
        self.assertEqual(in_yin_rows[1].four_pillars[:2], ("癸卯", "乙丑"))
        self.assertEqual(in_yin_rows[2].four_pillars[:2], ("甲辰", "丙寅"))
        self.assertTrue(in_yin_rows[2].is_current)

        noon = BirthData(datetime(2024, 2, 4, 12, 0), ny, "male")
        noon_rows = compare_birth_hours(noon)
        self.assertEqual(noon_rows[2].four_pillars[:2], ("癸卯", "乙丑"))
        self.assertEqual(noon_rows[3].four_pillars[:2], ("甲辰", "丙寅"))

        # Confirm birth.gender="male" is propagated to every non-current row.
        female_rows = compare_birth_hours(BirthData(datetime(2024, 2, 4, 12, 0), ny, "female"))
        self.assertNotEqual(
            tuple((r.ziwei_ming_gan_zhi, r.heluo_yuan_tang) for r in noon_rows),
            tuple((r.ziwei_ming_gan_zhi, r.heluo_yuan_tang) for r in female_rows),
        )
        for row in noon_rows:
            with self.subTest(slot=row.slot.name):
                self.assertEqual(row.birth.gender, "male")
                expected = _engine_snapshot(row.birth)
                for field_name, value in expected.items():
                    self.assertEqual(getattr(row, field_name), value)

    def test_leap_month_late_zi_lunar_new_year_and_1900_01_30_boundary(self):
        from destiny_calculator.birth_hours import compare_birth_hours

        taipei = get_city("臺北")
        # 2034-01-05 is 2033 閏冬月十五; late zi rolls to day 16 (corrected izthon table).
        for birth_dt, case in (
            (datetime(2034, 1, 5, 12, 0), "leap_2033_day_15"),
            (datetime(2023, 1, 21, 12, 0), "lunar_new_year_eve_2023"),
        ):
            with self.subTest(case=case):
                rows = compare_birth_hours(BirthData(birth_dt, taipei, "female"))
                for idx in (0, 12):
                    expected = _engine_snapshot(rows[idx].birth)
                    for field_name, value in expected.items():
                        self.assertEqual(getattr(rows[idx], field_name), value)
                self.assertNotEqual(rows[0].chenggu_weight_text, rows[12].chenggu_weight_text)

        # 1900-01-30 23:30 rolls into 1900-01-31 for chenggu, while Ziwei stays below its floor.
        jan30_late = BirthData(datetime(1900, 1, 30, 23, 30), taipei, "female")
        jan30_rows = compare_birth_hours(jan30_late)
        self.assertEqual(len(jan30_rows), 13)
        for row in jan30_rows:
            self.assertIsNone(row.ziwei_ming_gan_zhi)
            self.assertIsNone(row.ziwei_major_stars)
            self.assertIsNone(row.ziwei_five_elements_class)
            self.assertEqual(row.four_pillars, tuple(
                p.gan_zhi for p in (
                    lambda c: (c.year, c.month, c.day, c.hour)
                )(calculate_bazi(row.birth, row.birth.local_datetime))
            ))
            self.assertEqual(row.chenggu_weight_text, calculate_chenggu(row.birth).weight_text)
            self.assertEqual(row.heluo_hexagram, calculate_heluo(row.birth).earlier_heaven.name)
        self.assertTrue(jan30_rows[12].is_current)
        self.assertNotEqual(jan30_rows[0].chenggu_weight_text, jan30_rows[12].chenggu_weight_text)

    def test_dst_midnight_skipped_and_ambiguous_occurrences_in_other_zones(self):
        from destiny_calculator.birth_hours import compare_birth_hours

        sao_paulo = BirthPlace("Sao Paulo", -23.5505, -46.6333, "America/Sao_Paulo")
        # 2018-11-04 skipped 00:00 (spring forward 00:00 -> 01:00).
        sp_spring = compare_birth_hours(BirthData(datetime(2018, 11, 4, 12, 0), sao_paulo, "male"))
        self.assertEqual(sp_spring[0].time_status, "nonexistent")
        self.assertIsNone(sp_spring[0].birth)
        self.assertEqual(sp_spring[1].time_status, "ok")
        self.assertIsNotNone(sp_spring[1].four_pillars)

        # 2019-02-17 00:00 fell back to 2019-02-16 23:00, making late zi ambiguous.
        sp_autumn = compare_birth_hours(BirthData(datetime(2019, 2, 16, 12, 0), sao_paulo, "female"))
        self.assertEqual(sp_autumn[12].time_status, "ambiguous")
        self.assertEqual(sp_autumn[12].fold, 0)
        self.assertEqual(sp_autumn[12].birth.resolved_datetime.fold, 0)
        for field_name, value in _engine_snapshot(sp_autumn[12].birth).items():
            self.assertEqual(getattr(sp_autumn[12], field_name), value)

        # Non-current and current fold=0 vs fold=1 on America/New_York fall-back day.
        ny = BirthPlace("New York", 40.7128, -74.006, "America/New_York")
        ny_noon = compare_birth_hours(BirthData(datetime(2024, 11, 3, 12, 0), ny, "male"))
        self.assertEqual(ny_noon[1].time_status, "ambiguous")
        self.assertEqual(ny_noon[1].fold, 0)
        self.assertFalse(ny_noon[1].is_current)

        ny_fold0 = BirthData(datetime(2024, 11, 3, 1, 30), ny, "male", fold=0)
        ny_fold1 = BirthData(datetime(2024, 11, 3, 1, 30), ny, "male", fold=1)
        rows0 = compare_birth_hours(ny_fold0)
        rows1 = compare_birth_hours(ny_fold1)
        self.assertEqual((rows0[1].time_status, rows0[1].fold), ("ambiguous", 0))
        self.assertEqual((rows1[1].time_status, rows1[1].fold), ("ambiguous", 1))
        self.assertEqual(rows1[1].birth.utc_datetime - rows0[1].birth.utc_datetime, timedelta(hours=1))
        if HAS_UI:
            self.assertEqual(birth_hours_ui.table_rows(ny_noon)[1]["備註"], "重複時刻，採第一次")
            self.assertEqual(birth_hours_ui.table_rows(rows0)[1]["備註"], "目前（01:30）；重複時刻第一次")
            self.assertEqual(birth_hours_ui.table_rows(rows1)[1]["備註"], "目前（01:30）；重複時刻第二次")

    def test_bazi_ziwei_failure_isolation_heluo_empty_yuan_tang_and_imports(self):
        from destiny_calculator import birth_hours as birth_hours_mod
        from destiny_calculator.birth_hours import compare_birth_hours

        demo = BirthData(datetime(2000, 8, 16, 4, 0), get_city("臺北"), "female")

        with patch("destiny_calculator.calendar_rules.natal_gan_zhi", side_effect=ValueError("bazi down")):
            bazi_fail = compare_birth_hours(demo)
        for row in bazi_fail:
            self.assertIsNone(row.four_pillars)
            self.assertIsNotNone(row.ziwei_ming_gan_zhi)
            self.assertIsNotNone(row.heluo_hexagram)
            self.assertIsNotNone(row.chenggu_weight_text)
        if HAS_UI:
            self.assertEqual(birth_hours_ui.table_rows(bazi_fail)[0]["四柱"], "無法計算")

        with patch("destiny_calculator.ziwei.calculate_ziwei", side_effect=ValueError("ziwei down")):
            ziwei_fail = compare_birth_hours(demo)
        for row in ziwei_fail:
            self.assertIsNone(row.ziwei_ming_gan_zhi)
            self.assertIsNone(row.ziwei_major_stars)
            self.assertIsNone(row.ziwei_five_elements_class)
            self.assertIsNotNone(row.four_pillars)
            self.assertIsNotNone(row.heluo_hexagram)
            self.assertIsNotNone(row.chenggu_weight_text)
        if HAS_UI:
            row0_ui = birth_hours_ui.table_rows(ziwei_fail)[0]
            self.assertEqual(row0_ui["紫微命宮干支"], "無法計算")
            self.assertEqual(row0_ui["命宮主星"], "無法計算")
            self.assertEqual(row0_ui["五行局"], "無法計算")

        if HAS_UI:
            no_yuan_tang = replace(compare_birth_hours(demo)[0], heluo_yuan_tang=None)
            self.assertEqual(
                birth_hours_ui.table_rows((no_yuan_tang,))[0]["河洛先天卦"],
                no_yuan_tang.heluo_hexagram,
            )

        tree = ast.parse(Path(birth_hours_mod.__file__).read_text(encoding="utf-8"))
        banned = {"bazi", "izthon", "swisseph", "streamlit"}
        found = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                found.update(a.name.partition(".")[0] for a in node.names)
            elif isinstance(node, ast.ImportFrom):
                if node.module:
                    found.add(node.module.partition(".")[0])
                found.update(a.name for a in node.names)
        self.assertFalse(found & banned, f"Forbidden imports in birth_hours.py: {sorted(found & banned)}")

    @staticmethod
    def _asc_sign(birth: BirthData) -> str:
        chart = calculate_western(birth, ephemeris_path=EPHEMERIS)
        return western.SIGNS[int(chart.ascendant // 30) % 12]

    @unittest.skipUnless(HAS_WESTERN, "Install the western extra and pinned ephemeris data.")
    def test_western_ascendant_signs_match_calculate_western_across_all_13_slots(self):
        from destiny_calculator.birth_hours import compare_birth_hours

        taipei = get_city("臺北")
        birth = BirthData(datetime(2000, 8, 16, 4, 0), taipei, "female")
        rows = compare_birth_hours(birth, ephemeris_path=EPHEMERIS)
        self.assertEqual(len(rows), 13)

        for row in rows:
            with self.subTest(slot=row.slot.name):
                self.assertIsInstance(row.western_ascendant_signs, tuple)
                self.assertEqual(len(row.western_ascendant_signs), 2)
                start_sign, end_sign = row.western_ascendant_signs
                self.assertIn(start_sign, western.SIGNS)
                self.assertIn(end_sign, western.SIGNS)
                start_local = datetime.combine(date(2000, 8, 16), time(row.slot.start_hour, 0))
                end_local = (
                    datetime(2000, 8, 17, 0, 0)
                    if row.slot.end_hour == 24
                    else datetime.combine(date(2000, 8, 16), time(row.slot.end_hour, 0))
                )
                self.assertEqual(start_sign, self._asc_sign(BirthData(start_local, taipei, "female")))
                self.assertEqual(end_sign, self._asc_sign(BirthData(end_local, taipei, "female")))

        for prev_row, next_row in zip(rows, rows[1:]):
            self.assertEqual(prev_row.western_ascendant_signs[1], next_row.western_ascendant_signs[0])

        same_sign = [r for r in rows if r.western_ascendant_signs[0] == r.western_ascendant_signs[1]]
        cross_sign = [r for r in rows if r.western_ascendant_signs[0] != r.western_ascendant_signs[1]]
        self.assertTrue(same_sign)
        self.assertTrue(cross_sign)
        if HAS_UI:
            formatted = birth_hours_ui.table_rows(rows)
            for row in same_sign:
                cell = formatted[row.slot.index]["西洋上升星座"]
                self.assertEqual(cell, row.western_ascendant_signs[0])
                self.assertNotIn("→", cell)
            for row in cross_sign:
                start_sign, end_sign = row.western_ascendant_signs
                self.assertEqual(formatted[row.slot.index]["西洋上升星座"], f"{start_sign} → {end_sign}")

        ny = BirthPlace("New York", 40.7128, -74.006, "America/New_York")
        ny_rows = compare_birth_hours(BirthData(datetime(2000, 8, 16, 4, 0), ny, "female"), ephemeris_path=EPHEMERIS)
        self.assertNotEqual(
            tuple(r.western_ascendant_signs for r in ny_rows),
            tuple(r.western_ascendant_signs for r in rows),
        )
        self.assertEqual(
            ny_rows[0].western_ascendant_signs,
            (
                self._asc_sign(BirthData(datetime(2000, 8, 16, 0, 0), ny, "female")),
                self._asc_sign(BirthData(datetime(2000, 8, 16, 1, 0), ny, "female")),
            ),
        )

        no_ephem = compare_birth_hours(birth)
        self.assertTrue(all(r.western_ascendant_signs is None for r in no_ephem))
        if HAS_UI:
            self.assertTrue(
                all(item["西洋上升星座"] == "無法計算" for item in birth_hours_ui.table_rows(no_ephem))
            )

    def test_western_ascendant_polar_missing_ephemeris_and_date_boundaries(self):
        from destiny_calculator.birth_hours import compare_birth_hours

        taipei = get_city("臺北")
        demo = BirthData(datetime(2000, 8, 16, 4, 0), taipei, "female")

        with TemporaryDirectory() as folder:
            empty_dir = Path(folder)
            empty_rows = compare_birth_hours(demo, ephemeris_path=empty_dir)
            (empty_dir / "sepl_18.se1").write_bytes(b"corrupt")
            corrupt_rows = compare_birth_hours(demo, ephemeris_path=empty_dir)
        with patch(
            "destiny_calculator.western.ephemeris_session",
            side_effect=ValueError("Install destiny-calculator[western]"),
        ):
            missing_dep_rows = compare_birth_hours(demo, ephemeris_path=EPHEMERIS)

        for label, rows in (
            ("empty_dir", empty_rows),
            ("corrupt_dir", corrupt_rows),
            ("missing_dep", missing_dep_rows),
        ):
            with self.subTest(case=label):
                self.assertEqual(len(rows), 13)
                for row in rows:
                    self.assertIsNone(row.western_ascendant_signs)
                    self.assertIsNotNone(row.four_pillars)
                    self.assertIsNotNone(row.ziwei_ming_gan_zhi)
                    self.assertIsNotNone(row.heluo_hexagram)
                    self.assertIsNotNone(row.chenggu_weight_text)
                if HAS_UI:
                    self.assertTrue(
                        all(
                            item["西洋上升星座"] == "無法計算"
                            for item in birth_hours_ui.table_rows(rows)
                        )
                    )

        if HAS_WESTERN:
            polar = BirthPlace("Polar test", 89.0, 0.0, "UTC")
            polar_rows = compare_birth_hours(
                BirthData(datetime(2000, 8, 16, 4, 0), polar, "female"),
                ephemeris_path=EPHEMERIS,
            )
            for row in polar_rows:
                self.assertIsNone(row.western_ascendant_signs)
                self.assertIsNotNone(row.four_pillars)
                self.assertIsNotNone(row.ziwei_ming_gan_zhi)
                self.assertIsNotNone(row.heluo_hexagram)
                self.assertIsNotNone(row.chenggu_weight_text)
            if HAS_UI:
                self.assertTrue(
                    all(
                        item["西洋上升星座"] == "無法計算"
                        for item in birth_hours_ui.table_rows(polar_rows)
                    )
                )

            early_rows = compare_birth_hours(
                BirthData(datetime(1900, 1, 10, 12, 0), taipei, "female"),
                ephemeris_path=EPHEMERIS,
            )
            for row in early_rows:
                self.assertIsNone(row.ziwei_ming_gan_zhi)
                self.assertIsNone(row.ziwei_major_stars)
                self.assertIsNone(row.ziwei_five_elements_class)
                self.assertIsNotNone(row.western_ascendant_signs)
                self.assertIsNotNone(row.four_pillars)
                self.assertIsNotNone(row.heluo_hexagram)
                self.assertIsNotNone(row.chenggu_weight_text)

            ny = BirthPlace("New York", 40.7128, -74.006, "America/New_York")
            for place_label, place in (("taipei", taipei), ("new_york", ny)):
                with self.subTest(place=place_label):
                    y2099_rows = compare_birth_hours(
                        BirthData(datetime(2099, 12, 31, 23, 30), place, "female"),
                        ephemeris_path=EPHEMERIS,
                    )
                    self.assertEqual(len(y2099_rows), 13)
                    for row in y2099_rows:
                        self.assertIsNotNone(row.western_ascendant_signs)
                        self.assertEqual(len(row.western_ascendant_signs), 2)
                    self.assertEqual(
                        y2099_rows[12].western_ascendant_signs[1],
                        western.placidus_ascendant_signs(
                            (
                                datetime(2100, 1, 1, 0, 0)
                                .replace(tzinfo=ZoneInfo(place.timezone))
                                .astimezone(UTC),
                            ),
                            place,
                            ephemeris_path=EPHEMERIS,
                        )[0],
                    )

    @unittest.skipUnless(HAS_WESTERN, "Install the western extra and pinned ephemeris data.")
    def test_western_ascendant_dst_spring_forward_and_fall_back_boundaries(self):
        from destiny_calculator.birth_hours import _slot_boundary_utc, compare_birth_hours

        taipei = get_city("臺北")
        spring_rows = compare_birth_hours(
            BirthData(datetime(1974, 4, 1, 12, 0), taipei, "female"),
            ephemeris_path=EPHEMERIS,
        )
        self.assertEqual(spring_rows[0].time_status, "nonexistent")
        self.assertIsNone(spring_rows[0].western_ascendant_signs)
        for row in spring_rows[1:]:
            self.assertIsNotNone(row.western_ascendant_signs)
        if HAS_UI:
            self.assertEqual(birth_hours_ui.table_rows(spring_rows)[0]["西洋上升星座"], "—")

        eve_rows = compare_birth_hours(
            BirthData(datetime(1974, 3, 31, 12, 0), taipei, "female"),
            ephemeris_path=EPHEMERIS,
        )
        self.assertIsNotNone(eve_rows[12].western_ascendant_signs)
        self.assertEqual(
            eve_rows[12].western_ascendant_signs[1],
            self._asc_sign(BirthData(datetime(1974, 4, 1, 1, 0), taipei, "female")),
        )

        london = BirthPlace("London", 51.5074, -0.1278, "Europe/London")
        london_rows = compare_birth_hours(
            BirthData(datetime(2024, 3, 31, 2, 30), london, "female"),
            ephemeris_path=EPHEMERIS,
        )
        self.assertIsNotNone(london_rows[0].western_ascendant_signs)
        self.assertIsNotNone(london_rows[1].western_ascendant_signs)
        london_0200 = self._asc_sign(BirthData(datetime(2024, 3, 31, 2, 0), london, "female"))
        self.assertEqual(london_rows[0].western_ascendant_signs[1], london_0200)
        self.assertEqual(london_rows[1].western_ascendant_signs[0], london_0200)

        autumn_rows = compare_birth_hours(
            BirthData(datetime(1974, 9, 30, 12, 0), taipei, "female"),
            ephemeris_path=EPHEMERIS,
        )
        self.assertEqual(
            autumn_rows[12].western_ascendant_signs[0],
            self._asc_sign(BirthData(datetime(1974, 9, 30, 23, 0), taipei, "female", fold=0)),
        )
        for prev_row, next_row in zip(autumn_rows, autumn_rows[1:]):
            self.assertEqual(prev_row.western_ascendant_signs[1], next_row.western_ascendant_signs[0])

        ny = BirthPlace("New York", 40.7128, -74.006, "America/New_York")
        ny_rows = compare_birth_hours(
            BirthData(datetime(2024, 11, 3, 1, 30), ny, "male", fold=1),
            ephemeris_path=EPHEMERIS,
        )
        ny_0100_fold0 = self._asc_sign(BirthData(datetime(2024, 11, 3, 1, 0), ny, "male", fold=0))
        self.assertEqual(ny_rows[0].western_ascendant_signs[1], ny_0100_fold0)
        self.assertEqual(ny_rows[1].western_ascendant_signs[0], ny_0100_fold0)
        for prev_row, next_row in zip(ny_rows, ny_rows[1:]):
            self.assertEqual(prev_row.western_ascendant_signs[1], next_row.western_ascendant_signs[0])

        st_johns = BirthPlace("St Johns", 47.5615, -52.7126, "America/St_Johns")
        sj_birth = BirthData(datetime(2005, 4, 3, 1, 30), st_johns, "female")
        jump_utc = _slot_boundary_utc(datetime(2005, 4, 3, 1, 0), ZoneInfo(st_johns.timezone))
        self.assertEqual(jump_utc, datetime(2005, 4, 3, 3, 31, tzinfo=UTC))
        self.assertLess(jump_utc, sj_birth.utc_datetime)
        sj_rows = compare_birth_hours(sj_birth, ephemeris_path=EPHEMERIS)
        self.assertIsNotNone(sj_rows[0].western_ascendant_signs)
        self.assertIsNotNone(sj_rows[1].western_ascendant_signs)
        self.assertEqual(sj_rows[0].western_ascendant_signs[1], sj_rows[1].western_ascendant_signs[0])

    @unittest.skipUnless(HAS_WESTERN, "Install the western extra and pinned ephemeris data.")
    def test_western_ascendant_deduplicates_calls_and_isolates_partial_boundary_failures(self):
        from destiny_calculator.birth_hours import BirthHourRow, compare_birth_hours

        taipei = get_city("臺北")
        demo = BirthData(datetime(2000, 8, 16, 4, 0), taipei, "female")

        # Omitting ephemeris_path never calls placidus_ascendant_signs.
        with patch.object(
            western,
            "placidus_ascendant_signs",
            side_effect=AssertionError("must not be called without ephemeris_path"),
        ):
            no_ephem = compare_birth_hours(demo)
        self.assertTrue(all(r.western_ascendant_signs is None for r in no_ephem))

        # A normal day calls placidus_ascendant_signs exactly once with 14 ordered UTC instants.
        real_signs = western.placidus_ascendant_signs
        with patch.object(western, "placidus_ascendant_signs", wraps=real_signs) as spy:
            str_rows = compare_birth_hours(demo, ephemeris_path=str(EPHEMERIS))
        self.assertEqual(spy.call_count, 1)
        instants, called_place = spy.call_args.args
        self.assertEqual(called_place, taipei)
        self.assertEqual(len(instants), 14)
        self.assertTrue(all(dt.tzinfo is UTC for dt in instants))
        self.assertEqual(list(instants), sorted(set(instants)))
        self.assertEqual(spy.call_args.kwargs["ephemeris_path"], str(EPHEMERIS))

        # Verify partial failure: failing the shared 03:00 boundary clears only 丑 and 寅.
        target_0300 = datetime(2000, 8, 15, 19, 0, tzinfo=UTC)
        with patch.object(
            western,
            "placidus_ascendant_signs",
            side_effect=lambda seq, place, *, ephemeris_path: tuple(
                None if dt == target_0300 else sign
                for dt, sign in zip(
                    seq,
                    real_signs(seq, place, ephemeris_path=ephemeris_path),
                    strict=True,
                )
            ),
        ):
            partial_rows = compare_birth_hours(demo, ephemeris_path=EPHEMERIS)
        for row in partial_rows:
            if row.slot.index in (1, 2):
                self.assertIsNone(row.western_ascendant_signs)
            else:
                self.assertIsNotNone(row.western_ascendant_signs)
                self.assertEqual(row.western_ascendant_signs, str_rows[row.slot.index].western_ascendant_signs)
        if HAS_UI:
            formatted = birth_hours_ui.table_rows(partial_rows)
            self.assertEqual(formatted[1]["西洋上升星座"], "無法計算")
            self.assertEqual(formatted[2]["西洋上升星座"], "無法計算")
            self.assertNotEqual(formatted[0]["西洋上升星座"], "無法計算")
            self.assertNotEqual(formatted[3]["西洋上升星座"], "無法計算")

        # Failing only the final 24:00 boundary clears only 晚子.
        target_2400 = datetime(2000, 8, 16, 16, 0, tzinfo=UTC)
        with patch.object(
            western,
            "placidus_ascendant_signs",
            side_effect=lambda seq, place, *, ephemeris_path: tuple(
                None if dt == target_2400 else sign
                for dt, sign in zip(
                    seq,
                    real_signs(seq, place, ephemeris_path=ephemeris_path),
                    strict=True,
                )
            ),
        ):
            tail_fail = compare_birth_hours(demo, ephemeris_path=EPHEMERIS)
        self.assertIsNone(tail_fail[12].western_ascendant_signs)
        self.assertTrue(all(r.western_ascendant_signs is not None for r in tail_fail[:12]))

        # Spring-forward nonexistent Early Zi skips 00:00 and passes 13 unique instants.
        spring_birth = BirthData(datetime(1974, 4, 1, 12, 0), taipei, "female")
        with patch.object(western, "placidus_ascendant_signs", wraps=real_signs) as spring_spy:
            spring_rows = compare_birth_hours(spring_birth, ephemeris_path=EPHEMERIS)
        self.assertEqual(spring_spy.call_count, 1)
        spring_instants = spring_spy.call_args.args[0]
        self.assertEqual(len(spring_instants), 13)
        self.assertEqual(spring_rows[0].time_status, "nonexistent")
        self.assertIsNone(spring_rows[0].western_ascendant_signs)

        # BirthHourRow defaults western_ascendant_signs to None.
        base = str_rows[0]
        defaulted = BirthHourRow(
            slot=base.slot,
            is_current=base.is_current,
            time_status=base.time_status,
            birth=base.birth,
            fold=base.fold,
            four_pillars=base.four_pillars,
            ziwei_ming_gan_zhi=base.ziwei_ming_gan_zhi,
            ziwei_major_stars=base.ziwei_major_stars,
            ziwei_five_elements_class=base.ziwei_five_elements_class,
            heluo_hexagram=base.heluo_hexagram,
            heluo_yuan_tang=base.heluo_yuan_tang,
            chenggu_weight_text=base.chenggu_weight_text,
        )
        self.assertIsNone(defaulted.western_ascendant_signs)

        # Nonexistent rows always format as DASH even if western_ascendant_signs were populated.
        if HAS_UI:
            self.assertEqual(birth_hours_ui._format_ascendant(None), "無法計算")
            self.assertEqual(birth_hours_ui._format_ascendant(("雙子", "雙子")), "雙子")
            self.assertEqual(birth_hours_ui._format_ascendant(("雙子", "巨蟹")), "雙子 → 巨蟹")
            fake_nonexistent = replace(
                spring_rows[0], western_ascendant_signs=("雙子", "巨蟹")
            )
            self.assertEqual(birth_hours_ui.table_rows((fake_nonexistent,))[0]["西洋上升星座"], "—")

    @unittest.skipUnless(HAS_WESTERN, "Install the western extra and pinned ephemeris data.")
    def test_western_ascendant_midday_dst_gap_30min_jump_midnight_and_late_zi_fold1(self):
        from destiny_calculator.birth_hours import _slot_boundary_utc, compare_birth_hours

        # Mid-day nonexistent slot: Europe/Dublin 2024-03-31 jumps 01:00 -> 02:00.
        dublin = BirthPlace("Dublin", 53.35, -6.26, "Europe/Dublin")
        dublin_rows = compare_birth_hours(
            BirthData(datetime(2024, 3, 31, 12, 0), dublin, "female"),
            ephemeris_path=EPHEMERIS,
        )
        self.assertEqual(dublin_rows[0].time_status, "ok")
        self.assertEqual(dublin_rows[1].time_status, "nonexistent")
        self.assertIsNone(dublin_rows[1].western_ascendant_signs)
        self.assertEqual(dublin_rows[2].time_status, "ok")
        self.assertEqual(
            dublin_rows[0].western_ascendant_signs[1],
            self._asc_sign(BirthData(datetime(2024, 3, 31, 2, 0), dublin, "female")),
        )
        self.assertEqual(
            dublin_rows[2].western_ascendant_signs[0],
            self._asc_sign(BirthData(datetime(2024, 3, 31, 3, 0), dublin, "female")),
        )
        if HAS_UI:
            dublin_table = birth_hours_ui.table_rows(dublin_rows)
            self.assertEqual(dublin_table[1]["西洋上升星座"], "—")
            self.assertNotIn(dublin_table[0]["西洋上升星座"], ("—", "無法計算"))
            self.assertNotIn(dublin_table[2]["西洋上升星座"], ("—", "無法計算"))

        # 30-minute spring-forward inside 丑: Australia/Lord_Howe 2024-10-06 (02:00 -> 02:30).
        lord_howe = BirthPlace("Lord Howe", -31.55, 159.08, "Australia/Lord_Howe")
        jump_utc = _slot_boundary_utc(
            datetime(2024, 10, 6, 2, 0), ZoneInfo(lord_howe.timezone)
        )
        self.assertEqual(jump_utc, datetime(2024, 10, 5, 15, 30, tzinfo=UTC))
        lh_rows = compare_birth_hours(
            BirthData(datetime(2024, 10, 6, 12, 0), lord_howe, "female"),
            ephemeris_path=EPHEMERIS,
        )
        self.assertTrue(all(r.time_status == "ok" for r in lh_rows))
        self.assertTrue(all(r.western_ascendant_signs is not None for r in lh_rows))
        for prev_row, next_row in zip(lh_rows, lh_rows[1:]):
            self.assertEqual(prev_row.western_ascendant_signs[1], next_row.western_ascendant_signs[0])

        # Midnight spring-forward: America/Havana 2024-03-10 (00:00 -> 01:00).
        havana = BirthPlace("Havana", 23.11, -82.36, "America/Havana")
        hav_eve = compare_birth_hours(
            BirthData(datetime(2024, 3, 9, 12, 0), havana, "female"),
            ephemeris_path=EPHEMERIS,
        )
        hav_day = compare_birth_hours(
            BirthData(datetime(2024, 3, 10, 12, 0), havana, "female"),
            ephemeris_path=EPHEMERIS,
        )
        self.assertEqual(hav_day[0].time_status, "nonexistent")
        self.assertIsNone(hav_day[0].western_ascendant_signs)
        hav_0100 = self._asc_sign(BirthData(datetime(2024, 3, 10, 1, 0), havana, "female"))
        self.assertEqual(hav_eve[12].western_ascendant_signs[1], hav_0100)
        self.assertEqual(hav_day[1].western_ascendant_signs[0], hav_0100)

        # Birth on fold=1 of ambiguous Late Zi: row keeps fold=1 while ascendant boundary uses fold=0.
        taipei = get_city("臺北")
        late_fold1 = BirthData(datetime(1974, 9, 30, 23, 30), taipei, "female", fold=1)
        tp_rows = compare_birth_hours(late_fold1, ephemeris_path=EPHEMERIS)
        self.assertEqual((tp_rows[12].time_status, tp_rows[12].fold), ("ambiguous", 1))
        self.assertEqual(
            tp_rows[12].western_ascendant_signs,
            (
                self._asc_sign(BirthData(datetime(1974, 9, 30, 23, 0), taipei, "female", fold=0)),
                self._asc_sign(BirthData(datetime(1974, 10, 1, 0, 0), taipei, "female")),
            ),
        )
        self.assertEqual(tp_rows[11].western_ascendant_signs[1], tp_rows[12].western_ascendant_signs[0])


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
        for col in EXPECTED_COLUMNS[2:-1]:
            self.assertFalse((df[col] == "無法計算").any(), col)
        if HAS_WESTERN:
            self.assertFalse((df["西洋上升星座"] == "無法計算").any())
        else:
            self.assertTrue((df["西洋上升星座"] == "無法計算").all())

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
                    if HAS_WESTERN:
                        self.assertFalse((df["西洋上升星座"] == "無法計算").any())
                    else:
                        self.assertTrue((df["西洋上升星座"] == "無法計算").all())
                elif check == "dst_spring":
                    self.assertEqual(df.iloc[0]["備註"], "這個時刻不存在")
                    for col in EXPECTED_COLUMNS[2:]:
                        self.assertEqual(df.iloc[0][col], "—")
                else:
                    self.assertIn("第一次", df.iloc[12]["備註"])
                    for col in EXPECTED_COLUMNS[2:-1]:
                        self.assertNotIn(df.iloc[12][col], ("—", "無法計算"))
                    if HAS_WESTERN:
                        self.assertNotIn(df.iloc[12]["西洋上升星座"], ("—", "無法計算"))
                    else:
                        self.assertEqual(df.iloc[12]["西洋上升星座"], "無法計算")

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

    def test_manual_timezone_resubmission_and_ambiguous_fold_selection(self):
        app = self._new_app()
        app.selectbox(key="city").set_value("手動地點").run()
        secret_name = "Secret Manual Town"
        app.text_input(key="place_name").set_value(secret_name)
        app.text_input(key="timezone").set_value("America/New_York")
        app.date_input(key="birth_date").set_value(date(2024, 11, 3))
        app.time_input(key="birth_time").set_value(time(1, 30))
        app.selectbox(key="birth_fold").set_value("第二次")
        app.button(key="submit_birth").click().run()
        app.session_state["birth_hours_open"] = True
        app.run()
        self.assertFalse(app.exception)

        panel = self._expander(app)
        captions = "\n".join(c.value for c in panel.caption)
        self.assertIn("2024-11-03", captions)
        self.assertIn("America/New_York", captions)
        self.assertNotIn(secret_name, captions)
        df = panel.dataframe[0].value
        self.assertEqual(df.iloc[1]["備註"], "目前（01:30）；重複時刻第二次")

        # Edit and resubmit a different birth; expanded table must reflect the new birth.
        app.selectbox(key="city").set_value("臺北").run()
        app.date_input(key="birth_date").set_value(date(2000, 8, 16))
        app.time_input(key="birth_time").set_value(time(4, 0))
        app.selectbox(key="birth_fold").set_value("自動判定（重複時間需另選）")
        app.button(key="submit_birth").click().run()
        self.assertFalse(app.exception)
        if not app.session_state["birth_hours_open"]:
            app.session_state["birth_hours_open"] = True
            app.run()
        panel = self._expander(app)
        captions = "\n".join(c.value for c in panel.caption)
        self.assertIn("2000-08-16", captions)
        self.assertIn("Asia/Taipei", captions)
        df = panel.dataframe[0].value
        self.assertEqual(df.iloc[2]["備註"], "目前（04:00）")
        self.assertEqual(df.iloc[1]["備註"], "")

    def test_panel_still_renders_when_main_chart_calculation_fails(self):
        with patch("app.calculate_results", return_value=({}, {"bazi": "simulated failure"})):
            app = self._new_app()
            app.button(key="submit_birth").click().run()
        self.assertFalse(app.exception)
        app.session_state["birth_hours_open"] = True
        app.run()
        self.assertFalse(app.exception)
        df = self._expander(app).dataframe[0].value
        self.assertEqual(len(df), 13)
        self.assertEqual(df.iloc[2]["備註"], "目前（04:00）")

    def test_western_ascendant_column_renders_and_degrades_on_missing_ephemeris_or_polar(self):
        with (
            patch(
                "destiny_calculator.birth_hours.compare_birth_hours",
                side_effect=AssertionError("must not calculate while collapsed"),
            ),
            patch(
                "destiny_calculator.western.placidus_ascendant_signs",
                side_effect=AssertionError("must not calculate while collapsed"),
            ),
        ):
            app = self._new_app()
            app.button(key="submit_birth").click().run()
            self.assertFalse(app.exception)

        with patch(
            "destiny_calculator.western._verified_files",
            side_effect=ValueError("Missing ephemeris"),
        ):
            app.session_state["birth_hours_open"] = True
            app.run()
        self.assertFalse(app.exception)
        df = self._expander(app).dataframe[0].value
        self.assertEqual(tuple(df.columns), EXPECTED_COLUMNS)
        self.assertTrue((df["西洋上升星座"] == "無法計算").all())
        for col in EXPECTED_COLUMNS[2:-1]:
            self.assertFalse((df[col] == "無法計算").any(), col)

        if HAS_WESTERN:
            polar_app = self._new_app()
            polar_app.selectbox(key="city").set_value("手動地點").run()
            polar_app.text_input(key="place_name").set_value("Polar Test")
            polar_app.number_input(key="latitude").set_value(89.0)
            polar_app.number_input(key="longitude").set_value(0.0)
            polar_app.text_input(key="timezone").set_value("UTC")
            polar_app.button(key="submit_birth").click().run()
            polar_app.session_state["birth_hours_open"] = True
            polar_app.run()
            self.assertFalse(polar_app.exception)
            polar_df = self._expander(polar_app).dataframe[0].value
            self.assertTrue((polar_df["西洋上升星座"] == "無法計算").all())
            for col in EXPECTED_COLUMNS[2:-1]:
                self.assertFalse((polar_df[col] == "無法計算").any(), col)

    def test_app_wires_ephemeris_path_and_caption_explains_western_ascendant(self):
        from destiny_calculator.birth_hours import compare_birth_hours

        app = self._new_app()
        app.button(key="submit_birth").click().run()
        app.session_state["birth_hours_open"] = True
        app.run()
        self.assertFalse(app.exception)
        panel = self._expander(app)
        captions = "\n".join(c.value for c in panel.caption)
        self.assertIn("西洋上升星座", captions)
        self.assertIn("Placidus", captions)

        df = panel.dataframe[0].value
        if HAS_WESTERN:
            demo = BirthData(datetime(2000, 8, 16, 4, 0), get_city("臺北"), "female")
            expected = birth_hours_ui.table_rows(
                compare_birth_hours(demo, ephemeris_path=EPHEMERIS)
            )
            expected_col = [row["西洋上升星座"] for row in expected]
            self.assertEqual(list(df["西洋上升星座"]), expected_col)
            self.assertTrue(any("→" in cell for cell in expected_col))
            self.assertTrue(any("→" not in cell for cell in expected_col))
        else:
            self.assertTrue((df["西洋上升星座"] == "無法計算").all())


if __name__ == "__main__":
    unittest.main()
