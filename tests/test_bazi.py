import unittest
from datetime import UTC, datetime, timedelta
from itertools import combinations

from destiny_calculator import (
    AmbiguousTimeError,
    BaziRelation,
    BirthData,
    BirthPlace,
    NonexistentTimeError,
    calculate_bazi,
    find_bazi_relations,
    get_city,
    timing_window,
)
from destiny_calculator.bazi import luck_timing

ALLOWED_RELATION_KINDS = frozenset({
    "天干五合",
    "天干相沖",
    "六合",
    "六沖",
    "三合局",
    "三會",
    "相刑",
    "六害",
})

BRANCH_SAMPLE_PILLAR = {
    "子": "甲子",
    "丑": "乙丑",
    "寅": "丙寅",
    "卯": "丁卯",
    "辰": "戊辰",
    "巳": "己巳",
    "午": "庚午",
    "未": "辛未",
    "申": "壬申",
    "酉": "癸酉",
    "戌": "甲戌",
    "亥": "乙亥",
}


class BaziTests(unittest.TestCase):
    def setUp(self):
        self.taipei = get_city("臺北")
        self.birth = BirthData(datetime(2000, 8, 16, 4), self.taipei, "female")

    def test_reference_b01_four_pillars(self):
        birth = BirthData(datetime(2005, 12, 23, 8, 37), self.taipei, "male")
        chart = calculate_bazi(birth, birth.local_datetime)
        self.assertEqual(
            tuple(p.gan_zhi for p in (chart.year, chart.month, chart.day, chart.hour)),
            ("乙酉", "戊子", "辛巳", "壬辰"),
        )

    def test_reference_b02_late_zi_hour_keeps_day_and_time_pair(self):
        birth = BirthData(datetime(1988, 2, 15, 23, 30), self.taipei, "male")
        chart = calculate_bazi(birth, birth.local_datetime)
        self.assertEqual(
            tuple(p.gan_zhi for p in (chart.year, chart.month, chart.day, chart.hour)),
            ("戊辰", "甲寅", "庚子", "戊子"),
        )

    def test_reference_b03_minute_based_luck_start(self):
        birth = BirthData(datetime(2022, 3, 9, 20, 51), self.taipei, "male")
        chart = calculate_bazi(birth, birth.local_datetime)
        self.assertEqual(chart.luck_start_offset, (8, 9, 2, 10))
        self.assertEqual(chart.luck_starts_at.isoformat(), "2030-12-12T06:51:00+08:00")
        self.assertTrue(chart.luck_forward)
        self.assertIsNone(chart.current_luck)

    def test_example_details_and_current_periods(self):
        chart = calculate_bazi(self.birth, datetime(2026, 10, 28, 12))
        self.assertEqual(
            tuple(p.gan_zhi for p in (chart.year, chart.month, chart.day, chart.hour)),
            ("庚辰", "甲申", "丙午", "庚寅"),
        )
        self.assertEqual(chart.year.hidden_stems, ("戊", "乙", "癸"))
        self.assertEqual(chart.year.elements, ("金", "土"))
        self.assertEqual(chart.year.stem_ten_god, "偏財")
        self.assertEqual(chart.year.hidden_ten_gods, ("食神", "正印", "正官"))
        self.assertEqual(chart.month.hidden_ten_gods, ("偏財", "七殺", "食神"))
        self.assertEqual(chart.day.hidden_ten_gods, ("劫財", "傷官"))
        self.assertFalse(chart.luck_forward)
        self.assertEqual(chart.luck_starts_at.isoformat(), "2003-07-01T00:00:00+08:00")
        self.assertEqual(chart.current_luck.pillar.gan_zhi, "辛巳")
        self.assertEqual(chart.current_luck.starts_at.isoformat(), "2023-07-01T00:00:00+08:00")
        self.assertEqual(chart.flow_year.pillar.gan_zhi, "丙午")
        self.assertEqual(chart.flow_month.pillar.gan_zhi, "戊戌")
        self.assertEqual(chart.flow_month.starts_at.isoformat(), "2026-10-08T14:29:17+08:00")
        self.assertEqual(chart.flow_month.ends_at.isoformat(), "2026-11-07T17:52:05+08:00")
        self.assertEqual(chart.engine_version, "1.4.8")
        self.assertEqual(chart.rule_version, "bazi-v1")

    def test_spring_boundary_changes_year_and_month_at_exact_second(self):
        before = calculate_bazi(self.birth, datetime(2026, 2, 4, 4, 2, 7))
        after = calculate_bazi(self.birth, datetime(2026, 2, 4, 4, 2, 8))
        self.assertEqual((before.flow_year.pillar.gan_zhi, before.flow_month.pillar.gan_zhi), ("乙巳", "己丑"))
        self.assertEqual((after.flow_year.pillar.gan_zhi, after.flow_month.pillar.gan_zhi), ("丙午", "庚寅"))
        self.assertEqual(before.flow_year.ends_at, after.flow_year.starts_at)
        self.assertEqual(before.flow_month.ends_at, after.flow_month.starts_at)

    def test_natal_year_and_month_use_instant_not_local_solar_term_clock(self):
        place = BirthPlace("New York", 40.7, -74.0, "America/New_York")
        before = BirthData(datetime(2026, 2, 3, 15, 2), place, "male")
        after = BirthData(datetime(2026, 2, 3, 15, 3), place, "male")
        first = calculate_bazi(before, before.local_datetime)
        second = calculate_bazi(after, after.local_datetime)
        self.assertEqual((first.year.gan_zhi, first.month.gan_zhi), ("乙巳", "己丑"))
        self.assertEqual((second.year.gan_zhi, second.month.gan_zhi), ("丙午", "庚寅"))

    def test_overseas_civil_day_and_hour_stay_local(self):
        taipei = BirthData(datetime(2005, 12, 23, 8, 37), self.taipei, "male")
        new_york = BirthData(
            datetime(2005, 12, 22, 19, 37),
            BirthPlace("New York", 40.7, -74.0, "America/New_York"),
            "male",
        )
        self.assertEqual(taipei.utc_datetime, new_york.utc_datetime)
        first = calculate_bazi(taipei, taipei.local_datetime)
        second = calculate_bazi(new_york, new_york.local_datetime)
        self.assertEqual((second.year.gan_zhi, second.month.gan_zhi), ("乙酉", "戊子"))
        self.assertEqual((second.day.gan_zhi, second.hour.gan_zhi), ("庚辰", "丙戌"))
        self.assertEqual(first.luck_starts_at.astimezone(UTC), second.luck_starts_at.astimezone(UTC))

    def test_overseas_flow_boundaries_represent_same_instants(self):
        taipei = calculate_bazi(self.birth, datetime(2026, 2, 4, 4, 2, 8))
        new_york_birth = BirthData(
            datetime(2000, 8, 15, 16),
            BirthPlace("New York", 40.7, -74.0, "America/New_York"),
            "female",
        )
        new_york = calculate_bazi(new_york_birth, datetime(2026, 2, 3, 15, 2, 8))
        self.assertEqual(taipei.flow_year.pillar.gan_zhi, new_york.flow_year.pillar.gan_zhi)
        self.assertEqual(taipei.flow_month.pillar.gan_zhi, new_york.flow_month.pillar.gan_zhi)
        self.assertEqual(taipei.flow_year.starts_at.astimezone(UTC), new_york.flow_year.starts_at.astimezone(UTC))
        self.assertEqual(taipei.flow_month.starts_at.astimezone(UTC), new_york.flow_month.starts_at.astimezone(UTC))

    def test_luck_period_changes_on_start_instant_not_january_first(self):
        before = calculate_bazi(self.birth, datetime(2023, 6, 30, 23, 59, 59))
        after = calculate_bazi(self.birth, datetime(2023, 7, 1))
        self.assertEqual(before.current_luck.pillar.gan_zhi, "壬午")
        self.assertEqual(after.current_luck.pillar.gan_zhi, "辛巳")
        self.assertEqual(before.current_luck.ends_at, after.current_luck.starts_at)

    def test_first_luck_start_is_inclusive(self):
        first = calculate_bazi(self.birth, datetime(2003, 7, 1))
        before = calculate_bazi(self.birth, datetime(2003, 6, 30, 23, 59, 59))
        self.assertEqual(first.current_luck.pillar.gan_zhi, "癸未")
        self.assertIsNone(before.current_luck)

    def test_date_range_and_long_luck_horizon(self):
        for local in (datetime(1900, 1, 1), datetime(2099, 12, 31, 23, 59)):
            with self.subTest(local=local):
                birth = BirthData(local, self.taipei, "female")
                chart = calculate_bazi(birth, local)
                instant = chart.query_datetime.astimezone(UTC)
                for period in (chart.flow_year, chart.flow_month):
                    self.assertLessEqual(period.starts_at.astimezone(UTC), instant)
                    self.assertGreater(period.ends_at.astimezone(UTC), instant)
        birth = BirthData(datetime(1900, 1, 1), self.taipei, "female")
        chart = calculate_bazi(birth, datetime(2099, 12, 31, 23, 59))
        self.assertIsNotNone(chart.current_luck)
        for first, second in zip(chart.luck_periods, chart.luck_periods[1:]):
            self.assertEqual(first.ends_at, second.starts_at)

    def test_query_validation_and_fold_are_preserved(self):
        with self.assertRaises(ValueError):
            calculate_bazi(None)
        with self.assertRaises(ValueError):
            calculate_bazi(self.birth, datetime(1999, 1, 1))
        birth = BirthData(
            datetime(2000, 8, 16, 4),
            BirthPlace("New York", 40.7, -74.0, "America/New_York"),
            "female",
        )
        with self.assertRaises(AmbiguousTimeError):
            calculate_bazi(birth, datetime(2024, 11, 3, 1, 30))
        with self.assertRaises(NonexistentTimeError):
            calculate_bazi(birth, datetime(2024, 3, 10, 2, 30))
        chart = calculate_bazi(birth, datetime(2024, 11, 3, 1, 30), fold=1)
        self.assertEqual(chart.query_datetime.fold, 1)
        self.assertEqual(chart.query_datetime.astimezone(UTC), datetime(2024, 11, 3, 6, 30, tzinfo=UTC))

    def test_luck_timing_matches_luck_periods(self):
        chart = calculate_bazi(self.birth, datetime(2026, 10, 28, 12))
        periods = luck_timing(chart)
        self.assertTrue(periods)
        self.assertEqual(periods[0].label, "癸未")
        self.assertEqual(periods[0].starts_at.isoformat(), "2003-07-01T00:00:00+08:00")
        self.assertEqual(
            [(p.label, p.starts_at, p.ends_at) for p in periods],
            [(lp.pillar.gan_zhi, lp.starts_at, lp.ends_at) for lp in chart.luck_periods],
        )
        for p in periods:
            self.assertEqual(p.method, "bazi")
            self.assertEqual(p.level, 1)

        ny_birth = BirthData(
            datetime(2000, 8, 16, 4),
            BirthPlace("New York", 40.7, -74.0, "America/New_York"),
            "female",
        )
        ny_chart = calculate_bazi(ny_birth, ny_birth.local_datetime)
        ny_periods = luck_timing(ny_chart)
        self.assertEqual(ny_periods[0].starts_at.isoformat(), "2003-08-31T00:00:00-04:00")

        birth_chart = calculate_bazi(self.birth, self.birth.local_datetime)
        window = timing_window(luck_timing(birth_chart), birth_chart.query_datetime, (0, 5))
        self.assertEqual(window.current, ())


class BaziRelationTests(unittest.TestCase):
    def setUp(self):
        self.taipei = get_city("臺北")
        self.birth = BirthData(datetime(2000, 8, 16, 4), self.taipei, "female")

    def test_all_eight_relation_kinds_including_punishment_subtypes(self):
        cases = (
            (
                "天干五合",
                (("年", "甲申"), ("月", "己丑"), ("日", "丁卯"), ("時", "戊申")),
                (BaziRelation("天干五合", ("年干", "月干"), ("甲", "己")),),
            ),
            (
                "天干相沖",
                (("年", "甲申"), ("月", "庚申"), ("日", "丁卯"), ("時", "丁丑")),
                (BaziRelation("天干相沖", ("年干", "月干"), ("甲", "庚")),),
            ),
            (
                "六合",
                (("年", "甲子"), ("月", "乙丑"), ("日", "戊申"), ("時", "甲申")),
                (BaziRelation("六合", ("年支", "月支"), ("子", "丑")),),
            ),
            (
                "六沖",
                (("年", "甲子"), ("月", "丙午"), ("日", "戊申"), ("時", "甲申")),
                (BaziRelation("六沖", ("年支", "月支"), ("子", "午")),),
            ),
            (
                "三合局",
                (("年", "甲申"), ("月", "丙子"), ("日", "戊辰")),
                (BaziRelation("三合局", ("年支", "月支", "日支"), ("申", "子", "辰")),),
            ),
            (
                "三會",
                (("年", "甲寅"), ("月", "丁卯"), ("日", "戊辰")),
                (
                    BaziRelation("六害", ("月支", "日支"), ("卯", "辰")),
                    BaziRelation("三會", ("年支", "月支", "日支"), ("寅", "卯", "辰")),
                ),
            ),
            (
                "相刑-丑戌三刑任兩支",
                (("年", "乙丑"), ("月", "戊戌")),
                (BaziRelation("相刑", ("年支", "月支"), ("丑", "戌")),),
            ),
            (
                "相刑-戌未三刑任兩支",
                (("年", "戊戌"), ("月", "己未")),
                (BaziRelation("相刑", ("年支", "月支"), ("戌", "未")),),
            ),
            (
                "相刑-寅巳三刑任兩支",
                (("年", "甲寅"), ("月", "丁巳")),
                (
                    BaziRelation("相刑", ("年支", "月支"), ("寅", "巳")),
                    BaziRelation("六害", ("年支", "月支"), ("寅", "巳")),
                ),
            ),
            (
                "相刑-子卯無禮之刑",
                (("年", "甲子"), ("月", "丁卯"), ("日", "戊申"), ("時", "甲申")),
                (BaziRelation("相刑", ("年支", "月支"), ("子", "卯")),),
            ),
            (
                "相刑-辰辰自刑",
                (("年", "戊辰"), ("月", "甲辰")),
                (BaziRelation("相刑", ("年支", "月支"), ("辰", "辰")),),
            ),
            (
                "相刑-午午自刑",
                (("年", "丙午"), ("月", "甲午")),
                (BaziRelation("相刑", ("年支", "月支"), ("午", "午")),),
            ),
            (
                "相刑-酉酉自刑",
                (("年", "乙酉"), ("月", "丁酉")),
                (BaziRelation("相刑", ("年支", "月支"), ("酉", "酉")),),
            ),
            (
                "相刑-亥亥自刑",
                (("年", "乙亥"), ("月", "丁亥")),
                (BaziRelation("相刑", ("年支", "月支"), ("亥", "亥")),),
            ),
            (
                "六害",
                (("年", "甲子"), ("月", "丁未"), ("日", "戊申"), ("時", "甲申")),
                (BaziRelation("六害", ("年支", "月支"), ("子", "未")),),
            ),
        )
        observed_kinds = set()
        for name, pillars, expected in cases:
            with self.subTest(case=name):
                result = find_bazi_relations(pillars)
                self.assertEqual(result, expected)
                for relation in result:
                    self.assertIn(relation.kind, ALLOWED_RELATION_KINDS)
                    observed_kinds.add(relation.kind)
        self.assertEqual(observed_kinds, ALLOWED_RELATION_KINDS)

    def test_unrelated_stems_and_branches_do_not_trigger_any_relation_kind(self):
        negative_cases = (
            ("天干五合", (("年", "甲申"), ("月", "乙丑"))),
            ("天干相沖", (("年", "甲申"), ("月", "戊申"))),
            ("六合", (("年", "甲子"), ("月", "丙寅"))),
            ("六沖", (("年", "甲子"), ("月", "戊申"))),
            ("三合局", (("年", "甲子"), ("月", "丙寅"), ("日", "戊辰"))),
            ("三會", (("年", "乙丑"), ("月", "丁卯"), ("日", "戊申"))),
            ("相刑", (("年", "甲子"), ("月", "丙子"), ("日", "戊申"), ("時", "甲申"))),
            ("六害", (("年", "乙丑"), ("月", "丁卯"), ("日", "戊申"), ("時", "甲申"))),
        )
        for kind, pillars in negative_cases:
            with self.subTest(kind=kind):
                result = find_bazi_relations(pillars)
                self.assertEqual(result, ())
                self.assertNotIn(kind, {relation.kind for relation in result})

    def test_three_combinations_and_three_meetings_require_all_three_branches(self):
        three_combinations = (
            ("申", "子", "辰"),
            ("亥", "卯", "未"),
            ("寅", "午", "戌"),
            ("巳", "酉", "丑"),
        )
        three_meetings = (
            ("寅", "卯", "辰"),
            ("巳", "午", "未"),
            ("申", "酉", "戌"),
            ("亥", "子", "丑"),
        )
        for group in three_combinations:
            for pair in combinations(group, 2):
                with self.subTest(kind="三合局", pair=pair):
                    pillars = (
                        ("年", BRANCH_SAMPLE_PILLAR[pair[0]]),
                        ("月", BRANCH_SAMPLE_PILLAR[pair[1]]),
                    )
                    kinds = {r.kind for r in find_bazi_relations(pillars)}
                    self.assertNotIn("三合局", kinds)
            # Repeating one of two branches must not satisfy a three-branch combination.
            with self.subTest(kind="三合局-duplicate", group=group):
                pillars = (
                    ("年", BRANCH_SAMPLE_PILLAR[group[0]]),
                    ("月", BRANCH_SAMPLE_PILLAR[group[1]]),
                    ("日", BRANCH_SAMPLE_PILLAR[group[1]]),
                )
                kinds = {r.kind for r in find_bazi_relations(pillars)}
                self.assertNotIn("三合局", kinds)

        for group in three_meetings:
            for pair in combinations(group, 2):
                with self.subTest(kind="三會", pair=pair):
                    pillars = (
                        ("年", BRANCH_SAMPLE_PILLAR[pair[0]]),
                        ("月", BRANCH_SAMPLE_PILLAR[pair[1]]),
                    )
                    kinds = {r.kind for r in find_bazi_relations(pillars)}
                    self.assertNotIn("三會", kinds)
            with self.subTest(kind="三會-duplicate", group=group):
                pillars = (
                    ("年", BRANCH_SAMPLE_PILLAR[group[0]]),
                    ("月", BRANCH_SAMPLE_PILLAR[group[1]]),
                    ("日", BRANCH_SAMPLE_PILLAR[group[1]]),
                )
                kinds = {r.kind for r in find_bazi_relations(pillars)}
                self.assertNotIn("三會", kinds)

    def test_deduplication_and_multiple_relations_on_same_pillar_pair(self):
        multi_pair_cases = (
            (
                (("年", "甲寅"), ("日", "丁巳")),
                (
                    BaziRelation("相刑", ("年支", "日支"), ("寅", "巳")),
                    BaziRelation("六害", ("年支", "日支"), ("寅", "巳")),
                ),
            ),
            (
                (("年", "丁巳"), ("月", "戊申")),
                (
                    BaziRelation("六合", ("年支", "月支"), ("巳", "申")),
                    BaziRelation("相刑", ("年支", "月支"), ("巳", "申")),
                ),
            ),
            (
                (("年", "甲寅"), ("月", "戊申")),
                (
                    BaziRelation("六沖", ("年支", "月支"), ("寅", "申")),
                    BaziRelation("相刑", ("年支", "月支"), ("寅", "申")),
                ),
            ),
            (
                (("年", "乙丑"), ("月", "己未")),
                (
                    BaziRelation("六沖", ("年支", "月支"), ("丑", "未")),
                    BaziRelation("相刑", ("年支", "月支"), ("丑", "未")),
                ),
            ),
        )
        for pillars, expected in multi_pair_cases:
            with self.subTest(pillars=pillars):
                result = find_bazi_relations(pillars)
                self.assertEqual(result, expected)

        # Every (kind, positions) key appears at most once even with repeated labels.
        result = find_bazi_relations((("年", "甲寅"), ("日", "丁巳"), ("年柱", "甲寅")))
        keys = [(relation.kind, relation.positions) for relation in result]
        self.assertEqual(len(keys), len(set(keys)))

    def test_chart_and_period_relations_on_known_example(self):
        chart = calculate_bazi(self.birth, datetime(2026, 10, 28, 12))
        self.assertEqual(
            chart.relations,
            (
                BaziRelation("天干相沖", ("年干", "月干"), ("庚", "甲")),
                BaziRelation("天干相沖", ("月干", "時干"), ("甲", "庚")),
                BaziRelation("六沖", ("月支", "時支"), ("申", "寅")),
                BaziRelation("相刑", ("月支", "時支"), ("申", "寅")),
            ),
        )
        self.assertIsNotNone(chart.current_luck)
        self.assertEqual(
            chart.current_luck.relations,
            (
                BaziRelation("天干五合", ("日干", "大運干"), ("丙", "辛")),
                BaziRelation("六合", ("月支", "大運支"), ("申", "巳")),
                BaziRelation("相刑", ("月支", "大運支"), ("申", "巳")),
                BaziRelation("相刑", ("時支", "大運支"), ("寅", "巳")),
                BaziRelation("六害", ("時支", "大運支"), ("寅", "巳")),
            ),
        )
        self.assertEqual(
            chart.flow_year.relations,
            (BaziRelation("相刑", ("日支", "流年支"), ("午", "午")),),
        )
        self.assertEqual(
            chart.flow_month.relations,
            (
                BaziRelation("六沖", ("年支", "流月支"), ("辰", "戌")),
                BaziRelation("三合局", ("日支", "時支", "流月支"), ("午", "寅", "戌")),
            ),
        )

        # Period relations must only include relations involving that period's pillar
        # and match find_bazi_relations computed against the natal four pillars.
        natal_pillars = (
            ("年", chart.year),
            ("月", chart.month),
            ("日", chart.day),
            ("時", chart.hour),
        )
        for period, prefix in (
            (chart.current_luck, "大運"),
            (chart.flow_year, "流年"),
            (chart.flow_month, "流月"),
        ):
            target_positions = {f"{prefix}干", f"{prefix}支"}
            expected_period_relations = tuple(
                relation
                for relation in find_bazi_relations((*natal_pillars, (prefix, period.pillar)))
                if any(pos in target_positions for pos in relation.positions)
            )
            self.assertEqual(period.relations, expected_period_relations)
            for relation in period.relations:
                self.assertTrue(
                    any(pos in target_positions for pos in relation.positions),
                    f"Natal-only relation leaked into {prefix}: {relation}",
                )
            for natal_relation in chart.relations:
                self.assertNotIn(natal_relation, period.relations)

        # Querying the start of the same flow year must produce an identical flow_year period.
        year_start_chart = calculate_bazi(self.birth, datetime(2026, 2, 4, 4, 2, 8))
        self.assertEqual(year_start_chart.flow_year, chart.flow_year)

    def test_chart_and_period_relations_before_luck_starts(self):
        before_luck = calculate_bazi(self.birth, datetime(2003, 6, 30, 23, 59, 59))
        self.assertIsNone(before_luck.current_luck)
        self.assertEqual(
            before_luck.relations,
            (
                BaziRelation("天干相沖", ("年干", "月干"), ("庚", "甲")),
                BaziRelation("天干相沖", ("月干", "時干"), ("甲", "庚")),
                BaziRelation("六沖", ("月支", "時支"), ("申", "寅")),
                BaziRelation("相刑", ("月支", "時支"), ("申", "寅")),
            ),
        )
        for period, prefix in ((before_luck.flow_year, "流年"), (before_luck.flow_month, "流月")):
            target_positions = {f"{prefix}干", f"{prefix}支"}
            for relation in period.relations:
                self.assertTrue(any(pos in target_positions for pos in relation.positions))
            for natal_relation in before_luck.relations:
                self.assertNotIn(natal_relation, period.relations)

        b03 = BirthData(datetime(2022, 3, 9, 20, 51), self.taipei, "male")
        b03_chart = calculate_bazi(b03, b03.local_datetime)
        self.assertIsNone(b03_chart.current_luck)
        for period, prefix in ((b03_chart.flow_year, "流年"), (b03_chart.flow_month, "流月")):
            target_positions = {f"{prefix}干", f"{prefix}支"}
            for relation in period.relations:
                self.assertTrue(any(pos in target_positions for pos in relation.positions))

    def test_known_chart_flow_month_three_meeting(self):
        # 2026-03-20 is in the Mao solar-term month (辛卯) of the Bing-Wu year,
        # forming 寅卯辰 三會 with natal 庚辰 (year) and 庚寅 (hour).
        chart = calculate_bazi(self.birth, datetime(2026, 3, 20, 12))
        self.assertEqual(chart.flow_month.pillar.gan_zhi, "辛卯")
        self.assertEqual(
            chart.flow_month.relations,
            (
                BaziRelation("天干五合", ("日干", "流月干"), ("丙", "辛")),
                BaziRelation("六害", ("年支", "流月支"), ("辰", "卯")),
                BaziRelation("三會", ("年支", "時支", "流月支"), ("辰", "寅", "卯")),
            ),
        )

    def test_reference_b01_and_b02_natal_relations(self):
        b01 = BirthData(datetime(2005, 12, 23, 8, 37), self.taipei, "male")
        b01_chart = calculate_bazi(b01, b01.local_datetime)
        # B01 pillars: 乙酉, 戊子, 辛巳, 壬辰 (酉子相破, 酉巳半合, 子辰半合, 子巳暗合 must be excluded).
        self.assertEqual(
            b01_chart.relations,
            (
                BaziRelation("天干相沖", ("年干", "日干"), ("乙", "辛")),
                BaziRelation("六合", ("年支", "時支"), ("酉", "辰")),
            ),
        )

        b02 = BirthData(datetime(1988, 2, 15, 23, 30), self.taipei, "male")
        b02_chart = calculate_bazi(b02, b02.local_datetime)
        # B02 pillars: 戊辰, 甲寅, 庚子, 戊子 (子子 is not a self-punishment).
        self.assertEqual(
            b02_chart.relations,
            (BaziRelation("天干相沖", ("月干", "日干"), ("甲", "庚")),),
        )

    def test_out_of_scope_relations_are_not_emitted(self):
        out_of_scope_cases = (
            # Branch destructions (相破)
            ("相破-子酉", (("年", "甲子"), ("月", "癸酉"))),
            ("相破-卯午", (("年", "丁卯"), ("月", "丙午"))),
            ("相破-辰丑", (("年", "戊辰"), ("月", "乙丑"))),
            # Half three-combinations (半合)
            ("半合-申子", (("年", "甲申"), ("月", "丙子"))),
            ("半合-子辰", (("年", "丙子"), ("月", "戊辰"))),
            ("半合-亥卯", (("年", "乙亥"), ("月", "丁卯"))),
            ("半合-卯未", (("年", "丁卯"), ("月", "己未"))),
            ("半合-寅午", (("年", "甲寅"), ("月", "丙午"))),
            ("半合-午戌", (("年", "丙午"), ("月", "戊戌"))),
            ("半合-巳酉", (("年", "己巳"), ("月", "癸酉"))),
            ("半合-酉丑", (("年", "癸酉"), ("月", "乙丑"))),
            # Arching combinations (拱合)
            ("拱合-申辰", (("年", "甲申"), ("月", "戊辰"))),
            ("拱合-亥未", (("年", "乙亥"), ("月", "己未"))),
            ("拱合-寅戌", (("年", "甲寅"), ("月", "戊戌"))),
            ("拱合-巳丑", (("年", "丁巳"), ("月", "乙丑"))),
            # Hidden combinations (暗合)
            ("暗合-寅丑", (("年", "甲寅"), ("月", "乙丑"))),
            ("暗合-午亥", (("年", "丙午"), ("月", "乙亥"))),
            ("暗合-卯申", (("年", "丁卯"), ("月", "戊申"))),
            ("暗合-子巳", (("年", "丙子"), ("月", "己巳"))),
        )
        for label, pillars in out_of_scope_cases:
            with self.subTest(case=label):
                self.assertEqual(find_bazi_relations(pillars), ())

        # Stem combination records only the relation kind without transformation judgment.
        stem_combo = find_bazi_relations((("年", "甲申"), ("月", "己丑")))
        self.assertEqual(stem_combo, (BaziRelation("天干五合", ("年干", "月干"), ("甲", "己")),))
        self.assertNotIn("合化", stem_combo[0].kind)

    def test_find_bazi_relations_accepts_pillar_objects_and_validates_inputs(self):
        chart = calculate_bazi(self.birth, datetime(2026, 10, 28, 12))
        from_pillars = find_bazi_relations((
            ("年柱", chart.year),
            ("月柱", chart.month),
            ("日柱", chart.day),
            ("時柱", chart.hour),
        ))
        self.assertEqual(from_pillars, chart.relations)

        for invalid in (
            (("", "甲子"),),
            (("   ", "甲子"),),
            (("年", "甲"),),
            (("年", "甲甲"),),
            (("年", "子丑"),),
            (("年", 123),),
        ):
            with self.subTest(invalid=invalid):
                with self.assertRaises(ValueError):
                    find_bazi_relations(invalid)


if __name__ == "__main__":
    unittest.main()
