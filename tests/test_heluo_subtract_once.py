import unittest
from datetime import datetime, timedelta
from pathlib import Path

from destiny_calculator.heluo import calculate_heluo
from destiny_calculator.models import BirthData, BirthPlace


ROOT = Path(__file__).resolve().parents[1]
# Luo Shu number -> trigram; 5 (centre palace) is left out on purpose.
TRIGRAM_BY_DIGIT = {1: "坎", 2: "坤", 3: "震", 4: "巽", 6: "乾", 7: "兌", 8: "艮", 9: "離"}


def _expected_trigram(total, base):
    rest = total - base if total > base else total
    return TRIGRAM_BY_DIGIT.get(rest % 10 or rest // 10)


class HeluoSubtractOnceChartTests(unittest.TestCase):
    def test_charts_of_both_genders_subtract_the_base_only_once(self):
        place = BirthPlace("臺北", 25.03, 121.56, "Asia/Taipei")
        heaven_totals, earth_totals = set(), set()
        for index in range(1500):
            moment = datetime(1960, 1, 1, 0, 30) + timedelta(days=17 * index, hours=2 * index)
            for gender in ("male", "female"):
                chart = calculate_heluo(BirthData(moment, place, gender))
                heaven = _expected_trigram(chart.heaven_number, 25)
                earth = _expected_trigram(chart.earth_number, 30)
                if heaven is None or earth is None:
                    continue
                heaven_totals.add(chart.heaven_number)
                earth_totals.add(chart.earth_number)
                first = chart.earlier_heaven
                # Which of the two goes on top depends on gender and year polarity.
                self.assertIn(
                    (first.upper_trigram, first.lower_trigram),
                    ((heaven, earth), (earth, heaven)),
                    f"{moment} {gender} {chart.heaven_number}/{chart.earth_number}",
                )
        # The sweep must reach totals where "once" and "multiples" differ.
        self.assertGreater(max(heaven_totals), 50)
        self.assertGreaterEqual(max(earth_totals), 60)


class HeluoSubtractOnceDocumentTests(unittest.TestCase):
    def test_manual_states_the_rule_as_unverified(self):
        manual = (ROOT / "docs" / "zh-TW" / "軟體手冊.md").read_text(encoding="utf-8")
        paragraph = next(line for line in manual.splitlines() if line.startswith("河洛理數："))
        for text in ("25", "30", "原典未查證"):
            with self.subTest(text=text):
                self.assertIn(text, paragraph)

    def test_changelog_records_issue_21(self):
        self.assertIn("#21", (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
