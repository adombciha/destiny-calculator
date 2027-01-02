"""Unit tests for standalone extra-system archival SVG renderers."""

import ast
import json
import os
import subprocess
import sys
import textwrap
import unittest
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from xml.etree import ElementTree as ET

import destiny_calculator
from destiny_calculator import BirthData, calculate_heluo, get_city
from destiny_calculator.heluo import HeluoHexagram

NS = {"s": "http://www.w3.org/2000/svg"}
ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
CHARTS_EXTRA_PATH = SRC / "destiny_calculator" / "charts_extra.py"

PAPER = "#f8f6f0"
INK = "#17262a"
AMBER = "#855617"

MINIMAL_ENV_CHILD = textwrap.dedent('''
    import importlib.abc, json, socket, sys
    from datetime import datetime
    from xml.etree import ElementTree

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
    socket.socket.sendto = no_network
    socket.getaddrinfo = no_network

    from destiny_calculator import BirthData, calculate_heluo, get_city, render_heluo_svg

    birth = BirthData(datetime(1984, 3, 27, 8), get_city("臺北"), "male")
    svg = render_heluo_svg(calculate_heluo(birth))
    root = ElementTree.fromstring(svg)
    print(json.dumps({
        "tag": root.tag,
        "blocked_loaded": sorted(
            m for m in sys.modules if m.partition(".")[0] in BLOCKED
        ),
    }))
''')


class HeluoSvgTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.birth = BirthData(datetime(1984, 3, 27, 8), get_city("臺北"), "male")
        cls.chart = calculate_heluo(cls.birth)

    def _render(self, chart):
        from destiny_calculator import render_heluo_svg

        return render_heluo_svg(chart)

    def test_heluo_classic_example_structure_and_yao_geometry(self):
        self.assertEqual(
            tuple(pillar.gan_zhi for pillar in self.chart.four_pillars),
            ("甲子", "丁卯", "庚申", "庚辰"),
        )
        self.assertEqual((self.chart.heaven_number, self.chart.earth_number), (31, 34))
        self.assertEqual(self.chart.earlier_heaven.name, "姤")
        self.assertEqual(self.chart.later_heaven.name, "中孚")

        root = ET.fromstring(self._render(self.chart))
        self.assertEqual(root.tag, "{http://www.w3.org/2000/svg}svg")
        self.assertEqual(root.attrib.get("role"), "img")
        self.assertEqual(root.attrib.get("aria-labelledby"), "chart-title chart-description")
        self.assertIsNotNone(root.find("s:title[@id='chart-title']", NS))
        self.assertIsNotNone(root.find("s:desc[@id='chart-description']", NS))

        bg = root.find("s:rect", NS)
        self.assertIsNotNone(bg)
        self.assertEqual(bg.attrib.get("fill"), PAPER)

        all_text = "".join(root.itertext())
        self.assertIn("規則 heluo-1929-v1", all_text)
        self.assertIn("版面 heluo-svg-v1", all_text)

        pillars_group = root.find('.//s:g[@data-section="four-pillars"]', NS)
        self.assertIsNotNone(pillars_group)
        pillars_text = " ".join(pillars_group.itertext())
        for label, gan_zhi in (
            ("年柱", "甲子"),
            ("月柱", "丁卯"),
            ("日柱", "庚申"),
            ("時柱", "庚辰"),
        ):
            self.assertIn(label, pillars_text)
            self.assertIn(gan_zhi, pillars_text)
        for key, gan_zhi in (
            ("year", "甲子"),
            ("month", "丁卯"),
            ("day", "庚申"),
            ("hour", "庚辰"),
        ):
            pillar_node = pillars_group.find(f's:g[@data-pillar="{key}"]', NS)
            self.assertIsNotNone(pillar_node)
            self.assertIn(gan_zhi, "".join(pillar_node.itertext()))

        he_group = root.find('.//s:g[@data-section="heaven-earth"]', NS)
        self.assertIsNotNone(he_group)
        he_text = " ".join(he_group.itertext())
        self.assertIn("天數", he_text)
        self.assertIn("31", he_text)
        self.assertIn("地數", he_text)
        self.assertIn("34", he_text)

        expected_ages = {
            ("earlier", 6): "虛歲 1–9",
            ("later", 3): "虛歲 52–57",
        }
        for phase, hexagram in (
            ("earlier", self.chart.earlier_heaven),
            ("later", self.chart.later_heaven),
        ):
            with self.subTest(phase=phase, hexagram=hexagram.name):
                panel = root.find(f'.//s:g[@data-hexagram="{phase}"]', NS)
                self.assertIsNotNone(panel)
                panel_text = "".join(panel.itertext())
                self.assertIn(hexagram.name, panel_text)
                self.assertIn(hexagram.upper_trigram, panel_text)
                self.assertIn(hexagram.lower_trigram, panel_text)
                self.assertIn(hexagram.line_name, panel_text)
                self.assertIn("元堂", panel_text)

                line_groups = panel.findall("s:g[@data-line]", NS)
                self.assertEqual([int(g.attrib["data-line"]) for g in line_groups], [6, 5, 4, 3, 2, 1])

                bar_ys = {}
                yuan_tang_lines = []
                for g in line_groups:
                    line_num = int(g.attrib["data-line"])
                    is_yang = hexagram.lines[line_num - 1]
                    is_yt = line_num == hexagram.yuan_tang
                    self.assertEqual(g.attrib.get("data-polarity"), "yang" if is_yang else "yin")
                    self.assertEqual(g.attrib.get("data-yuan-tang"), "true" if is_yt else "false")

                    yang_rects = g.findall('s:rect[@data-bar="yang"]', NS)
                    yin_left = g.findall('s:rect[@data-bar="yin-left"]', NS)
                    yin_right = g.findall('s:rect[@data-bar="yin-right"]', NS)
                    expected_fill = AMBER if is_yt else INK

                    if is_yang:
                        self.assertEqual(len(yang_rects), 1)
                        self.assertEqual(len(yin_left), 0)
                        self.assertEqual(len(yin_right), 0)
                        self.assertEqual(yang_rects[0].attrib.get("fill"), expected_fill)
                        bar_ys[line_num] = float(yang_rects[0].attrib["y"])
                    else:
                        self.assertEqual(len(yang_rects), 0)
                        self.assertEqual(len(yin_left), 1)
                        self.assertEqual(len(yin_right), 1)
                        lx = float(yin_left[0].attrib["x"])
                        lw = float(yin_left[0].attrib["width"])
                        rx = float(yin_right[0].attrib["x"])
                        self.assertLess(lx + lw, rx)
                        self.assertEqual(yin_left[0].attrib.get("fill"), expected_fill)
                        self.assertEqual(yin_right[0].attrib.get("fill"), expected_fill)
                        bar_ys[line_num] = float(yin_left[0].attrib["y"])

                    line_text = "".join(g.itertext())
                    if is_yt:
                        yuan_tang_lines.append(line_num)
                        self.assertIn("元堂", line_text)
                    else:
                        self.assertNotIn("元堂", line_text)

                    if (phase, line_num) in expected_ages:
                        self.assertIn(expected_ages[(phase, line_num)], line_text)

                self.assertEqual(yuan_tang_lines, [hexagram.yuan_tang])
                for lower in range(1, 6):
                    self.assertGreater(bar_ys[lower], bar_ys[lower + 1])

    def test_pure_hexagrams_boundary_yuan_tang_and_empty_periods(self):
        qian = HeluoHexagram(
            name="乾",
            upper_trigram="乾",
            lower_trigram="乾",
            lines=(True,) * 6,
            yuan_tang=1,
            line_name="初九",
        )
        kun = HeluoHexagram(
            name="坤",
            upper_trigram="坤",
            lower_trigram="坤",
            lines=(False,) * 6,
            yuan_tang=6,
            line_name="上六",
        )
        chart = replace(self.chart, earlier_heaven=qian, later_heaven=kun, periods=())
        root = ET.fromstring(self._render(chart))

        earlier = root.find('.//s:g[@data-hexagram="earlier"]', NS)
        self.assertEqual(len(earlier.findall('.//s:rect[@data-bar="yang"]', NS)), 6)
        self.assertEqual(len(earlier.findall('.//s:rect[@data-bar="yin-left"]', NS)), 0)
        self.assertEqual(len(earlier.findall('.//s:rect[@data-bar="yin-right"]', NS)), 0)
        self.assertEqual(
            [g.attrib["data-line"] for g in earlier.findall('s:g[@data-yuan-tang="true"]', NS)],
            ["1"],
        )

        later = root.find('.//s:g[@data-hexagram="later"]', NS)
        self.assertEqual(len(later.findall('.//s:rect[@data-bar="yang"]', NS)), 0)
        self.assertEqual(len(later.findall('.//s:rect[@data-bar="yin-left"]', NS)), 6)
        self.assertEqual(len(later.findall('.//s:rect[@data-bar="yin-right"]', NS)), 6)
        self.assertEqual(
            [g.attrib["data-line"] for g in later.findall('s:g[@data-yuan-tang="true"]', NS)],
            ["6"],
        )
        self.assertNotIn("虛歲", "".join(earlier.itertext()))
        self.assertNotIn("虛歲", "".join(later.itertext()))

    def test_xml_escaping_wrapping_and_illegal_character_rejection(self):
        special_name = 'A&B <河洛> "地點" \'test\''
        special_birth = replace(self.birth, place=replace(self.birth.place, name=special_name))
        raw = self._render(replace(self.chart, birth=special_birth))
        self.assertIn("&amp;", raw)
        self.assertIn("&lt;河洛&gt;", raw)
        parsed = ET.fromstring(raw)
        self.assertIn(special_name, "".join(parsed.itertext()))

        for place_name in ("臺" * 60 + "9" * 60, "第一行\n第二行"):
            with self.subTest(place_name_len=len(place_name), multiline="\n" in place_name):
                wrapped_birth = replace(
                    self.birth, place=replace(self.birth.place, name=place_name)
                )
                root = ET.fromstring(self._render(replace(self.chart, birth=wrapped_birth)))
                height = float(root.attrib["height"])
                four_pillars_rect = root.find('.//s:g[@data-section="four-pillars"]/s:rect', NS)
                self.assertIsNotNone(four_pillars_rect)
                four_pillars_top = float(four_pillars_rect.attrib["y"])

                birth_lines = root.findall('s:text[@data-section="birth-subtitle"]', NS)
                self.assertGreaterEqual(len(birth_lines), 2)
                for node in birth_lines:
                    self.assertLess(float(node.attrib["y"]), four_pillars_top)

                for rect in root.findall(".//s:rect", NS):
                    y = float(rect.attrib["y"])
                    h = float(rect.attrib["height"])
                    self.assertGreaterEqual(y, 0)
                    self.assertLessEqual(y + h, height)
                for text in root.findall(".//s:text", NS):
                    y = float(text.attrib["y"])
                    self.assertGreaterEqual(y, 0)
                    self.assertLessEqual(y, height)

        for bad_char in ("\x00", "\x0b", "\x0c", "\x1f", "\ud800", "\ufffe", "\uffff"):
            bad_birth = replace(
                self.birth, place=replace(self.birth.place, name=f"bad{bad_char}place")
            )
            bad_hex = replace(self.chart.earlier_heaven, name=f"卦{bad_char}")
            for label, bad_chart in (
                ("place", replace(self.chart, birth=bad_birth)),
                ("rule_version", replace(self.chart, rule_version=f"v{bad_char}")),
                ("hexagram_name", replace(self.chart, earlier_heaven=bad_hex)),
            ):
                with self.subTest(bad_char=repr(bad_char), field=label):
                    with self.assertRaisesRegex(ValueError, "unsupported by XML"):
                        self._render(bad_chart)

    def test_invalid_inputs_and_pure_deterministic_output(self):
        from destiny_calculator import charts_extra, render_heluo_svg

        self.assertIs(destiny_calculator.render_heluo_svg, charts_extra.render_heluo_svg)
        self.assertIs(render_heluo_svg, charts_extra.render_heluo_svg)

        for bad in (None, "heluo", object()):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                render_heluo_svg(bad)

        bad_charts = [
            replace(self.chart, four_pillars=self.chart.four_pillars[:3]),
            replace(
                self.chart,
                earlier_heaven=replace(self.chart.earlier_heaven, lines=(True,) * 5),
            ),
            replace(
                self.chart,
                later_heaven=replace(self.chart.later_heaven, lines=(True,) * 7),
            ),
            replace(
                self.chart,
                earlier_heaven=replace(self.chart.earlier_heaven, yuan_tang=0),
            ),
            replace(
                self.chart,
                earlier_heaven=replace(self.chart.earlier_heaven, yuan_tang=7),
            ),
            replace(
                self.chart,
                earlier_heaven=replace(self.chart.earlier_heaven, yuan_tang=True),
            ),
            replace(
                self.chart,
                earlier_heaven=replace(self.chart.earlier_heaven, yuan_tang=False),
            ),
        ]
        for bad_chart in bad_charts:
            with self.subTest(bad_chart=bad_chart), self.assertRaises(ValueError):
                render_heluo_svg(bad_chart)

        snapshot = self.chart
        first = render_heluo_svg(self.chart)
        second = render_heluo_svg(self.chart)
        self.assertEqual(first, second)
        self.assertEqual(self.chart, snapshot)

    def test_module_isolation_and_minimal_environment(self):
        tree = ast.parse(
            CHARTS_EXTRA_PATH.read_text(encoding="utf-8"),
            filename=str(CHARTS_EXTRA_PATH),
        )
        banned = {"bazi", "izthon", "swisseph", "streamlit", "charts"}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertFalse(banned.intersection(alias.name.split(".")), alias.name)
            elif isinstance(node, ast.ImportFrom):
                parts = (node.module or "").split(".")
                self.assertFalse(banned.intersection(parts), node.module)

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
        self.assertTrue(out["tag"].endswith("svg"), out["tag"])
        self.assertEqual(out["blocked_loaded"], [])


if __name__ == "__main__":
    unittest.main()
