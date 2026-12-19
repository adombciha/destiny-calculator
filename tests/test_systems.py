import importlib.util
import unittest
from dataclasses import fields
from datetime import datetime, timedelta
from pathlib import Path

from destiny_calculator import (
    BirthData,
    calculate_heluo,
    calculate_jyotish,
    calculate_qizheng,
    calculate_western,
    get_city,
)
from destiny_calculator.systems import SYSTEM_CATALOG, TIMING_LEVELS, system_of
from destiny_calculator.western_timing import calculate_western_timing

EPHEMERIS = Path(__file__).resolve().parents[1] / "data" / "ephemeris"
HAS_WESTERN = importlib.util.find_spec("swisseph") is not None and all(
    (EPHEMERIS / name).is_file() for name in ("sepl_18.se1", "semo_18.se1")
)


class SystemCatalogTests(unittest.TestCase):
    def test_every_emitted_timing_method_has_level_names(self):
        birth = BirthData(datetime(2000, 8, 16, 4), get_city("臺北"), "female")
        charts = [calculate_heluo(birth)]
        if HAS_WESTERN:
            charts += [
                calculate(birth, ephemeris_path=EPHEMERIS)
                for calculate in (calculate_jyotish, calculate_qizheng, calculate_western)
            ]
        for chart in charts:
            info = system_of(chart)
            if info.name == "western":
                through = birth.resolved_datetime + timedelta(days=365 * 40)
                periods = calculate_western_timing(chart, through=through).periods
            else:
                periods = chart.periods
            with self.subTest(name=info.name):
                self.assertTrue(periods)
                for p in periods:
                    self.assertIn(p.method, TIMING_LEVELS)
                    self.assertIn(p.method, info.timing_levels)
                    self.assertTrue(1 <= p.level <= len(TIMING_LEVELS[p.method]))

    def test_unknown_chart_type_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "Unsupported chart system."):
            system_of(object())

    def test_catalog_flags_match_chart_shape(self):
        for info in SYSTEM_CATALOG.values():
            names = {f.name for f in fields(info.chart_type)}
            with self.subTest(name=info.name):
                self.assertEqual(info.has_periods, "periods" in names)
                self.assertEqual(info.uses_query, "query_datetime" in names)


if __name__ == "__main__":
    unittest.main()
