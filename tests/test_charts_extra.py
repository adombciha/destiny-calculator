"""Unit tests for standalone extra-system archival SVG renderers."""

import ast
import importlib.util
import json
import os
import subprocess
import sys
import textwrap
import unittest
from dataclasses import replace
from datetime import datetime
from math import nextafter
from pathlib import Path
from xml.etree import ElementTree as ET

import destiny_calculator
from destiny_calculator import BirthData, BirthPlace, calculate_heluo, get_city
from destiny_calculator.heluo import HeluoHexagram
from destiny_calculator.jyotish import (
    JyotishChart,
    JyotishPlacement,
    Nakshatra,
    _moon_nakshatra,
    _placements,
    calculate_jyotish,
)

NS = {"s": "http://www.w3.org/2000/svg"}
ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
CHARTS_EXTRA_PATH = SRC / "destiny_calculator" / "charts_extra.py"
EPHEMERIS = ROOT / "data" / "ephemeris"
HAS_EPHEMERIS = importlib.util.find_spec("swisseph") is not None and all(
    (EPHEMERIS / name).is_file() for name in ("sepl_18.se1", "semo_18.se1")
)

PAPER = "#f8f6f0"
INK = "#17262a"
AMBER = "#855617"
AMBER_TINT = "#fbf0df"

JYOTISH_SIGNS_CLOCKWISE = (
    ("Pisces", 0, 0),
    ("Aries", 1, 0),
    ("Taurus", 2, 0),
    ("Gemini", 3, 0),
    ("Cancer", 3, 1),
    ("Leo", 3, 2),
    ("Virgo", 3, 3),
    ("Libra", 2, 3),
    ("Scorpio", 1, 3),
    ("Sagittarius", 0, 3),
    ("Capricorn", 0, 2),
    ("Aquarius", 0, 1),
)
JYOTISH_SIGN_ORDER = (
    "Aries", "Taurus", "Gemini", "Cancer", "Leo", "Virgo",
    "Libra", "Scorpio", "Sagittarius", "Capricorn", "Aquarius", "Pisces",
)
GREENWICH_2000_POSITIONS = {
    "Lagna": 0.4223994021,
    "Sun": 256.5157004022,
    "Moon": 199.4705781394,
    "Mars": 304.1100832611,
    "Mercury": 248.0360609430,
    "Jupiter": 1.3998655036,
    "Venus": 217.7125708700,
    "Saturn": 16.5424409095,
    "Rahu": 101.1874233528,
    "Ketu": 281.1874233528,
}


def _make_jyotish_chart(
    positions: dict[str, float] | None = None,
    *,
    birth: BirthData | None = None,
    ayanamsha_degrees: float = 23.8570923539,
    engine_version: str = "test-engine-1.0",
    swiss_ephemeris_version: str = "2.10.03",
    ephemeris_revision: str = "ad0935c2993405b57db161240e0af7e451840efd",
    rule_version: str = "jyotish-v1",
) -> JyotishChart:
    pos = GREENWICH_2000_POSITIONS if positions is None else positions
    b = (
        BirthData(
            datetime(2000, 1, 1, 12),
            BirthPlace("Greenwich", 51.4779, 0.0, "UTC"),
            "female",
        )
        if birth is None
        else birth
    )
    return JyotishChart(
        birth=b,
        d1=_placements(pos, 1),
        d9=_placements(pos, 9),
        d10=_placements(pos, 10),
        moon_nakshatra=_moon_nakshatra(pos["Moon"]),
        periods=(),
        ayanamsha_degrees=ayanamsha_degrees,
        engine_version=engine_version,
        swiss_ephemeris_version=swiss_ephemeris_version,
        ephemeris_revision=ephemeris_revision,
        ephemeris_files=(),
        rule_version=rule_version,
    )


def _rect_bounds(rect: ET.Element) -> tuple[float, float, float, float]:
    x, y = float(rect.attrib["x"]), float(rect.attrib["y"])
    return x, y, x + float(rect.attrib["width"]), y + float(rect.attrib["height"])


def _rects_overlap(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]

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

    from destiny_calculator import (
        BirthData,
        BirthPlace,
        calculate_heluo,
        get_city,
        render_heluo_svg,
        render_jyotish_svg,
    )
    from destiny_calculator.jyotish import JyotishChart, _moon_nakshatra, _placements

    birth = BirthData(datetime(1984, 3, 27, 8), get_city("臺北"), "male")
    svg = render_heluo_svg(calculate_heluo(birth))
    root = ElementTree.fromstring(svg)

    jyotish_birth = BirthData(
        datetime(2000, 1, 1, 12),
        BirthPlace("Greenwich", 51.4779, 0.0, "UTC"),
        "female",
    )
    positions = {
        "Lagna": 0.4223994021,
        "Sun": 256.5157004022,
        "Moon": 199.4705781394,
        "Mars": 304.1100832611,
        "Mercury": 248.0360609430,
        "Jupiter": 1.3998655036,
        "Venus": 217.7125708700,
        "Saturn": 16.5424409095,
        "Rahu": 101.1874233528,
        "Ketu": 281.1874233528,
    }
    jyotish_chart = JyotishChart(
        birth=jyotish_birth,
        d1=_placements(positions, 1),
        d9=_placements(positions, 9),
        d10=_placements(positions, 10),
        moon_nakshatra=_moon_nakshatra(positions["Moon"]),
        periods=(),
        ayanamsha_degrees=23.8570923539,
        engine_version="test-engine",
        swiss_ephemeris_version="2.10.03",
        ephemeris_revision="ad0935c2993405b57db161240e0af7e451840efd",
        ephemeris_files=(),
    )
    jyotish_tags = [
        ElementTree.fromstring(render_jyotish_svg(jyotish_chart, division=div)).tag
        for div in ("d1", "d9", "d10")
    ]
    print(json.dumps({
        "tag": root.tag,
        "jyotish_tags": jyotish_tags,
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
        self.assertEqual(len(out["jyotish_tags"]), 3)
        for tag in out["jyotish_tags"]:
            self.assertTrue(tag.endswith("svg"), tag)
        self.assertEqual(out["blocked_loaded"], [])

    def test_all_line_names_all_major_ages_and_panel_metadata(self):
        self.assertIn("render_heluo_svg", destiny_calculator.__all__)

        root = ET.fromstring(self._render(self.chart))
        width, height = root.attrib["width"], root.attrib["height"]
        self.assertEqual(root.attrib.get("viewBox"), f"0 0 {width} {height}")

        title = root.find("s:title[@id='chart-title']", NS)
        desc = root.find("s:desc[@id='chart-description']", NS)
        self.assertTrue((title.text or "").strip())
        desc_text = desc.text or ""
        for token in ("姤", "上九", "中孚", "六三", "31", "34"):
            self.assertIn(token, desc_text)

        expected_line_names = {
            "earlier": {1: "初六", 2: "九二", 3: "九三", 4: "九四", 5: "九五", 6: "上九"},
            "later": {1: "初九", 2: "九二", 3: "六三", 4: "六四", 5: "九五", 6: "上九"},
        }
        expected_ages = {
            (p.phase, p.hexagram.yuan_tang): f"虛歲 {p.start_age}–{p.end_age}"
            for p in self.chart.periods
            if p.level == 1
        }
        self.assertEqual(len(expected_ages), 12)

        for phase, hexagram in (
            ("earlier", self.chart.earlier_heaven),
            ("later", self.chart.later_heaven),
        ):
            panel = root.find(f'.//s:g[@data-hexagram="{phase}"]', NS)
            self.assertIsNotNone(panel)
            self.assertEqual(panel.attrib.get("data-name"), hexagram.name)
            self.assertEqual(panel.attrib.get("data-yuan-tang"), str(hexagram.yuan_tang))

            for line_num in range(1, 7):
                with self.subTest(phase=phase, line=line_num):
                    group = panel.find(f's:g[@data-line="{line_num}"]', NS)
                    self.assertIsNotNone(group)
                    line_text = "".join(group.itertext())
                    self.assertIn(expected_line_names[phase][line_num], line_text)
                    self.assertIn(expected_ages[(phase, line_num)], line_text)

    def test_layout_geometry_symmetry_and_non_overlapping_sections(self):
        root = ET.fromstring(self._render(self.chart))
        svg_w = float(root.attrib["width"])
        svg_h = float(root.attrib["height"])

        pillars_box = root.find('.//s:g[@data-section="four-pillars"]/s:rect', NS)
        he_box = root.find('.//s:g[@data-section="heaven-earth"]/s:rect', NS)
        earlier_panel = root.find('.//s:g[@data-hexagram="earlier"]', NS)
        later_panel = root.find('.//s:g[@data-hexagram="later"]', NS)
        earlier_box = earlier_panel.find("s:rect", NS)
        later_box = later_panel.find("s:rect", NS)

        def bounds(rect):
            x, y = float(rect.attrib["x"]), float(rect.attrib["y"])
            w, h = float(rect.attrib["width"]), float(rect.attrib["height"])
            return x, y, x + w, y + h

        px1, py1, px2, py2 = bounds(pillars_box)
        hx1, hy1, hx2, hy2 = bounds(he_box)
        ex1, ey1, ex2, ey2 = bounds(earlier_box)
        lx1, ly1, lx2, ly2 = bounds(later_box)

        self.assertLess(px2, hx1)
        self.assertLess(ex2, lx1)
        self.assertLess(max(py2, hy2), min(ey1, ly1))
        for x1, y1, x2, y2 in ((px1, py1, px2, py2), (hx1, hy1, hx2, hy2), (ex1, ey1, ex2, ey2), (lx1, ly1, lx2, ly2)):
            self.assertGreaterEqual(x1, 0)
            self.assertGreaterEqual(y1, 0)
            self.assertLessEqual(x2, svg_w)
            self.assertLessEqual(y2, svg_h)

        for phase, panel in (("earlier", earlier_panel), ("later", later_panel)):
            with self.subTest(phase=phase):
                yang_spans = []
                yin_spans = []
                bar_ys = {}
                for g in panel.findall("s:g[@data-line]", NS):
                    line_num = int(g.attrib["data-line"])
                    yang = g.find('s:rect[@data-bar="yang"]', NS)
                    if yang is not None:
                        x = float(yang.attrib["x"])
                        w = float(yang.attrib["width"])
                        yang_spans.append((x, x + w))
                        bar_ys[line_num] = float(yang.attrib["y"])
                    else:
                        left = g.find('s:rect[@data-bar="yin-left"]', NS)
                        right = g.find('s:rect[@data-bar="yin-right"]', NS)
                        self.assertEqual(float(left.attrib["y"]), float(right.attrib["y"]))
                        self.assertEqual(float(left.attrib["height"]), float(right.attrib["height"]))
                        self.assertAlmostEqual(float(left.attrib["width"]), float(right.attrib["width"]))
                        lx = float(left.attrib["x"])
                        rx2 = float(right.attrib["x"]) + float(right.attrib["width"])
                        yin_spans.append((lx, rx2))
                        bar_ys[line_num] = float(left.attrib["y"])

                self.assertTrue(yang_spans and yin_spans)
                ref_span = yang_spans[0]
                for span in (*yang_spans, *yin_spans):
                    self.assertAlmostEqual(span[0], ref_span[0])
                    self.assertAlmostEqual(span[1], ref_span[1])

                upper_step = bar_ys[4] - bar_ys[5]
                lower_step = bar_ys[2] - bar_ys[3]
                trigram_gap = bar_ys[3] - bar_ys[4]
                self.assertGreater(trigram_gap, upper_step)
                self.assertGreater(trigram_gap, lower_step)

    def test_annual_only_and_partial_major_periods_handling(self):
        annual_only = tuple(p for p in self.chart.periods if p.level == 2)
        self.assertTrue(annual_only)
        root_annual = ET.fromstring(self._render(replace(self.chart, periods=annual_only)))
        for phase in ("earlier", "later"):
            panel = root_annual.find(f'.//s:g[@data-hexagram="{phase}"]', NS)
            self.assertNotIn("虛歲", "".join(panel.itertext()))

        earlier_major = tuple(p for p in self.chart.periods if p.level == 1 and p.phase == "earlier")
        root_partial = ET.fromstring(self._render(replace(self.chart, periods=earlier_major)))
        earlier_panel = root_partial.find('.//s:g[@data-hexagram="earlier"]', NS)
        later_panel = root_partial.find('.//s:g[@data-hexagram="later"]', NS)
        for p in earlier_major:
            group = earlier_panel.find(f's:g[@data-line="{p.hexagram.yuan_tang}"]', NS)
            self.assertIn(f"虛歲 {p.start_age}–{p.end_age}", "".join(group.itertext()))
        self.assertNotIn("虛歲", "".join(later_panel.itertext()))

    def test_diverse_calculated_charts_female_dst_fold_and_boundary_years(self):
        from destiny_calculator import BirthPlace

        taipei = get_city("臺北")
        new_york = BirthPlace("紐約", 40.71, -74.01, "America/New_York")
        cases = (
            ("female_2000", BirthData(datetime(2000, 8, 16, 4, 0), taipei, "female"), "+08:00"),
            ("leap_month_1952", BirthData(datetime(1952, 6, 29, 18, 0), taipei, "male"), "+09:00"),
            ("ny_fold0", BirthData(datetime(2025, 11, 2, 1, 30), new_york, "female", fold=0), "-04:00"),
            ("ny_fold1", BirthData(datetime(2025, 11, 2, 1, 30), new_york, "female", fold=1), "-05:00"),
            ("min_year_1900", BirthData(datetime(1900, 1, 1, 0, 0), taipei, "male"), "+08:00"),
            ("max_year_2099", BirthData(datetime(2099, 12, 31, 23, 59), taipei, "female"), "+08:00"),
        )
        for label, birth, expected_offset in cases:
            with self.subTest(case=label):
                chart = calculate_heluo(birth)
                root = ET.fromstring(self._render(chart))
                subtitle_text = "".join(
                    node.text or "" for node in root.findall('s:text[@data-section="birth-subtitle"]', NS)
                )
                self.assertIn(expected_offset, subtitle_text)
                self.assertIn(birth.place.timezone, subtitle_text)
                for phase, hexagram in (
                    ("earlier", chart.earlier_heaven),
                    ("later", chart.later_heaven),
                ):
                    panel = root.find(f'.//s:g[@data-hexagram="{phase}"]', NS)
                    self.assertEqual(panel.attrib.get("data-name"), hexagram.name)
                    self.assertEqual(len(panel.findall("s:g[@data-line]", NS)), 6)
                    self.assertEqual(
                        [g.attrib["data-line"] for g in panel.findall('s:g[@data-yuan-tang="true"]', NS)],
                        [str(hexagram.yuan_tang)],
                    )
                    age_matches = [g for g in panel.findall("s:g[@data-line]", NS) if "虛歲 " in "".join(g.itertext())]
                    self.assertEqual(len(age_matches), 6)

    def test_xml_escaping_across_hexagram_fields_and_xml_boundary_chars(self):
        tricky_earlier = '乾&<1>"\'x'
        tricky_later = '坤<2>&"y\''
        tricky_pillar = replace(self.chart.four_pillars[0], gan_zhi="甲&<子>")
        escaped_chart = replace(
            self.chart,
            four_pillars=(tricky_pillar, *self.chart.four_pillars[1:]),
            earlier_heaven=replace(self.chart.earlier_heaven, name=tricky_earlier),
            later_heaven=replace(self.chart.later_heaven, name=tricky_later),
        )
        root = ET.fromstring(self._render(escaped_chart))
        self.assertEqual(
            root.find('.//s:g[@data-hexagram="earlier"]', NS).attrib["data-name"],
            tricky_earlier,
        )
        self.assertEqual(
            root.find('.//s:g[@data-hexagram="later"]', NS).attrib["data-name"],
            tricky_later,
        )
        desc_text = root.find("s:desc[@id='chart-description']", NS).text or ""
        self.assertIn(tricky_earlier, desc_text)
        self.assertIn(tricky_later, desc_text)
        self.assertIn("甲&<子>", "".join(root.find('.//s:g[@data-pillar="year"]', NS).itertext()))

        # Valid XML 1.0 edge characters (tab, CR, astral plane U+20000) must succeed.
        valid_edge_name = "臺北\t區\r\U00020000"
        valid_birth = replace(self.birth, place=replace(self.birth.place, name=valid_edge_name))
        valid_root = ET.fromstring(self._render(replace(self.chart, birth=valid_birth)))
        self.assertIn("\U00020000", "".join(valid_root.itertext()))

        # Illegal XML 1.0 characters in remaining rendered fields must also be rejected.
        for bad_char in ("\x00", "\x08", "\x0e", "\udfff"):
            bad_cases = (
                ("later_name", replace(self.chart, later_heaven=replace(self.chart.later_heaven, name=f"卦{bad_char}"))),
                ("later_line_name", replace(self.chart, later_heaven=replace(self.chart.later_heaven, line_name=f"六{bad_char}"))),
                ("earlier_upper", replace(self.chart, earlier_heaven=replace(self.chart.earlier_heaven, upper_trigram=f"乾{bad_char}"))),
                ("later_lower", replace(self.chart, later_heaven=replace(self.chart.later_heaven, lower_trigram=f"兌{bad_char}"))),
                ("pillar_gan_zhi", replace(self.chart, four_pillars=(replace(self.chart.four_pillars[0], gan_zhi=f"甲{bad_char}"), *self.chart.four_pillars[1:]))),
            )
            for label, bad_chart in bad_cases:
                with self.subTest(bad_char=repr(bad_char), field=label):
                    with self.assertRaisesRegex(ValueError, "unsupported by XML"):
                        self._render(bad_chart)

    def test_additional_malformed_chart_inputs_and_stdlib_only_imports(self):
        bad_charts = [
            ("empty_pillars", replace(self.chart, four_pillars=())),
            ("five_pillars", replace(self.chart, four_pillars=(*self.chart.four_pillars, self.chart.four_pillars[0]))),
            ("earlier_not_hexagram", replace(self.chart, earlier_heaven=None)),
            ("later_not_hexagram", replace(self.chart, later_heaven="中孚")),
            ("non_bool_int_lines", replace(self.chart, earlier_heaven=replace(self.chart.earlier_heaven, lines=(1, 0, 1, 0, 1, 0)))),
            ("non_bool_str_lines", replace(self.chart, later_heaven=replace(self.chart.later_heaven, lines=("1",) * 6))),
            ("later_yt_zero", replace(self.chart, later_heaven=replace(self.chart.later_heaven, yuan_tang=0))),
            ("later_yt_seven", replace(self.chart, later_heaven=replace(self.chart.later_heaven, yuan_tang=7))),
            ("later_yt_negative", replace(self.chart, later_heaven=replace(self.chart.later_heaven, yuan_tang=-1))),
            ("later_yt_bool_true", replace(self.chart, later_heaven=replace(self.chart.later_heaven, yuan_tang=True))),
            ("later_yt_bool_false", replace(self.chart, later_heaven=replace(self.chart.later_heaven, yuan_tang=False))),
            ("later_yt_float", replace(self.chart, later_heaven=replace(self.chart.later_heaven, yuan_tang=3.0))),
            ("later_yt_str", replace(self.chart, later_heaven=replace(self.chart.later_heaven, yuan_tang="3"))),
        ]
        for label, bad_chart in bad_charts:
            with self.subTest(case=label), self.assertRaises(ValueError):
                self._render(bad_chart)

        # Verify charts_extra.py imports only Python stdlib modules and relative package modules.
        tree = ast.parse(
            CHARTS_EXTRA_PATH.read_text(encoding="utf-8"),
            filename=str(CHARTS_EXTRA_PATH),
        )
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".")[0]
                    self.assertIn(top, sys.stdlib_module_names, alias.name)
            elif isinstance(node, ast.ImportFrom):
                if node.level == 0:
                    top = (node.module or "").split(".")[0]
                    self.assertIn(top, sys.stdlib_module_names, node.module)


class JyotishSvgTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.chart = _make_jyotish_chart()

    def _render(self, chart, **kwargs):
        from destiny_calculator import render_jyotish_svg

        return render_jyotish_svg(chart, **kwargs)

    def test_south_indian_fixed_geometry_opposite_signs_and_divisions(self):
        expected_coords = {sign: (col, row) for sign, col, row in JYOTISH_SIGNS_CLOCKWISE}
        for sign1, sign2 in (
            ("Pisces", "Virgo"),
            ("Aries", "Libra"),
            ("Taurus", "Scorpio"),
            ("Gemini", "Sagittarius"),
            ("Cancer", "Capricorn"),
            ("Leo", "Aquarius"),
        ):
            c1, r1 = expected_coords[sign1]
            c2, r2 = expected_coords[sign2]
            self.assertEqual((c1 + c2, r1 + r2), (3, 3))

        division_calls = (
            ("d1", {}, "D1 本命盤"),
            ("d9", {"division": "d9"}, "D9 九分盤"),
            ("d10", {"division": "d10"}, "D10 十分盤"),
        )
        for division, kwargs, expected_title in division_calls:
            with self.subTest(division=division):
                raw = self._render(self.chart, **kwargs)
                root = ET.fromstring(raw)
                width, height = root.attrib["width"], root.attrib["height"]
                self.assertEqual(root.attrib.get("role"), "img")
                self.assertEqual(root.attrib.get("aria-labelledby"), "chart-title chart-description")
                self.assertIsNotNone(root.find("s:title[@id='chart-title']", NS))
                self.assertIsNotNone(root.find("s:desc[@id='chart-description']", NS))
                self.assertEqual(root.attrib.get("viewBox"), f"0 0 {width} {height}")
                self.assertEqual(root.find("s:rect", NS).attrib.get("fill"), PAPER)

                placements = getattr(self.chart, division)
                lagna = next(p for p in placements if p.body == "Lagna")
                lagna_idx = JYOTISH_SIGN_ORDER.index(lagna.sign)

                center = root.find('.//s:g[@data-section="center-summary"]', NS)
                self.assertIsNotNone(center)
                center_box = _rect_bounds(center.find("s:rect", NS))

                cells = root.findall("s:g[@data-sign]", NS)
                self.assertEqual(len(cells), 12)
                cell_boxes = {}
                lagna_cells = []
                total_bodies = 0
                cell_w = cell_h = grid_x = grid_top = None
                for cell in cells:
                    sign = cell.attrib["data-sign"]
                    col = int(cell.attrib["data-col"])
                    row = int(cell.attrib["data-row"])
                    house = int(cell.attrib["data-house"])
                    self.assertEqual((col, row), expected_coords[sign])
                    expected_house = (JYOTISH_SIGN_ORDER.index(sign) - lagna_idx) % 12 + 1
                    self.assertEqual(house, expected_house)

                    outer = cell.find("s:rect", NS)
                    box = _rect_bounds(outer)
                    cell_boxes[sign] = box
                    if cell_w is None:
                        cell_w = box[2] - box[0]
                        cell_h = box[3] - box[1]
                    if (col, row) == (0, 0):
                        grid_x, grid_top = box[0], box[1]

                    self.assertFalse(_rects_overlap(box, center_box))

                    header_rect = cell.findall("s:rect", NS)[1]
                    marks = cell.findall("s:line[@data-lagna-mark]", NS)
                    if sign == lagna.sign:
                        lagna_cells.append(sign)
                        self.assertEqual(cell.attrib.get("data-lagna"), "true")
                        self.assertEqual(house, 1)
                        self.assertEqual(header_rect.attrib.get("fill"), AMBER_TINT)
                        self.assertEqual(
                            sorted(m.attrib["data-lagna-mark"] for m in marks),
                            ["diagonal-1", "diagonal-2"],
                        )
                    else:
                        self.assertEqual(cell.attrib.get("data-lagna"), "false")
                        self.assertEqual(marks, [])

                    body_nodes = cell.findall("s:g[@data-body]", NS)
                    total_bodies += len(body_nodes)
                    for bnode in body_nodes:
                        self.assertEqual(bnode.attrib["data-sign"], sign)
                        self.assertEqual(int(bnode.attrib["data-house"]), expected_house)

                self.assertEqual(lagna_cells, [lagna.sign])
                self.assertEqual(total_bodies, len(placements))
                for sign, box in cell_boxes.items():
                    col, row = expected_coords[sign]
                    self.assertAlmostEqual(box[0], grid_x + col * cell_w)
                    self.assertAlmostEqual(box[1], grid_top + row * cell_h)
                box_list = list(cell_boxes.values())
                for i in range(len(box_list)):
                    for j in range(i + 1, len(box_list)):
                        self.assertFalse(_rects_overlap(box_list[i], box_list[j]))

                for p in placements:
                    cell = root.find(f'.//s:g[@data-sign="{p.sign}"]', NS)
                    bnode = cell.find(f's:g[@data-body="{p.body}"]', NS)
                    self.assertIsNotNone(bnode, (division, p.body, p.sign))
                    self.assertEqual(int(bnode.attrib["data-house"]), p.house)
                    card_text = "".join(bnode.itertext())
                    if division == "d1":
                        self.assertIn("°", card_text)
                        self.assertIn("′", card_text)
                    else:
                        self.assertNotIn("°", card_text)
                        self.assertNotIn("′", card_text)

                if division == "d1":
                    self.assertIn(
                        "00°25′",
                        "".join(root.find('.//s:g[@data-body="Lagna"]', NS).itertext()),
                    )
                    self.assertIn(
                        "16°31′",
                        "".join(root.find('.//s:g[@data-body="Sun"]', NS).itertext()),
                    )

                center_text = "".join(center.itertext())
                for token in (
                    expected_title,
                    lagna.sign,
                    "23.8571°",
                    "Swati",
                    "第 4 足",
                    "羅喉",
                    "51.4779",
                    "0.0",
                    self.chart.engine_version,
                    self.chart.swiss_ephemeris_version,
                    self.chart.ephemeris_revision,
                ):
                    self.assertIn(token, center_text)
                all_text = "".join(root.itertext())
                self.assertIn("規則 jyotish-v1", all_text)
                self.assertIn("版面 jyotish-svg-v1", all_text)

        # Verify house rotation for different Lagna signs.
        for lagna_sign, lagna_lon in (("Capricorn", 275.0), ("Scorpio", 215.0), ("Pisces", 345.0)):
            with self.subTest(lagna_sign=lagna_sign):
                rotated = _make_jyotish_chart({**GREENWICH_2000_POSITIONS, "Lagna": lagna_lon})
                root = ET.fromstring(self._render(rotated))
                lagna_idx = JYOTISH_SIGN_ORDER.index(lagna_sign)
                for cell in root.findall("s:g[@data-sign]", NS):
                    sign = cell.attrib["data-sign"]
                    expected_house = (JYOTISH_SIGN_ORDER.index(sign) - lagna_idx) % 12 + 1
                    self.assertEqual(int(cell.attrib["data-house"]), expected_house)
                    self.assertEqual(cell.attrib["data-lagna"], "true" if sign == lagna_sign else "false")

    def test_same_house_multi_planet_stacking_and_dynamic_height(self):
        def assert_geometry(svg_text: str, *, expect_sign: str, expected_count: int):
            root = ET.fromstring(svg_text)
            width, height = float(root.attrib["width"]), float(root.attrib["height"])
            for rect in root.findall(".//s:rect", NS):
                x1, y1, x2, y2 = _rect_bounds(rect)
                self.assertGreaterEqual(x1, 0)
                self.assertGreaterEqual(y1, 0)
                self.assertLessEqual(x2, width)
                self.assertLessEqual(y2, height)
            for text in root.findall(".//s:text", NS):
                x, y = float(text.attrib["x"]), float(text.attrib["y"])
                self.assertGreaterEqual(x, 0)
                self.assertLessEqual(x, width)
                self.assertGreaterEqual(y, 0)
                self.assertLessEqual(y, height)

            cell = root.find(f'.//s:g[@data-sign="{expect_sign}"]', NS)
            cx1, cy1, cx2, cy2 = _rect_bounds(cell.find("s:rect", NS))
            body_groups = cell.findall("s:g[@data-body]", NS)
            self.assertEqual(len(body_groups), expected_count)
            self.assertEqual(body_groups[0].attrib["data-body"], "Lagna")

            card_boxes = []
            for bg in body_groups:
                rect = bg.find("s:rect", NS)
                bx1, by1, bx2, by2 = _rect_bounds(rect)
                self.assertGreater(bx1, cx1)
                self.assertLess(bx2, cx2)
                self.assertGreaterEqual(by1, cy1 + 40)
                self.assertLessEqual(by2, cy2)
                card_boxes.append((bx1, by1, bx2, by2))
                for t in bg.findall("s:text", NS):
                    tx, ty = float(t.attrib["x"]), float(t.attrib["y"])
                    self.assertGreaterEqual(tx, bx1)
                    self.assertLessEqual(tx, bx2)
                    self.assertGreaterEqual(ty, cy1 + 40)
                    self.assertLessEqual(ty, cy2)

            for i in range(len(card_boxes)):
                for j in range(i + 1, len(card_boxes)):
                    self.assertFalse(_rects_overlap(card_boxes[i], card_boxes[j]))
            return root, card_boxes

        base_bodies = ("Sun", "Moon", "Mars", "Mercury", "Jupiter", "Venus", "Saturn", "Rahu", "Ketu")
        baseline_h = float(ET.fromstring(self._render(self.chart)).attrib["height"])

        # 4 planets (single column), 5 planets (two columns), 7 planets, 10 planets (Lagna last in tuple).
        for count in (4, 5, 7, 10):
            with self.subTest(count=count):
                others = base_bodies[: count - 1]
                # Put Lagna last to verify it is still sorted first in the cell.
                d1 = tuple(
                    JyotishPlacement(body, "Aries", 1, 5.0 + i)
                    for i, body in enumerate(others)
                ) + (JyotishPlacement("Lagna", "Aries", 1, 1.5),)
                d9 = tuple(
                    JyotishPlacement(body, "Aries", 1, None)
                    for body in others
                ) + (JyotishPlacement("Lagna", "Aries", 1, None),)
                chart = replace(self.chart, d1=d1, d9=d9)
                _, boxes_d1 = assert_geometry(
                    self._render(chart, division="d1"), expect_sign="Aries", expected_count=count
                )
                assert_geometry(
                    self._render(chart, division="d9"), expect_sign="Aries", expected_count=count
                )
                distinct_xs = {round(b[0], 1) for b in boxes_d1}
                if count <= 4:
                    self.assertEqual(len(distinct_xs), 1)
                else:
                    self.assertEqual(len(distinct_xs), 2)

        # 12 synthetic bodies in one sign trigger dynamic cell_h growth.
        twelve = tuple(
            JyotishPlacement(f"Extra{i}", "Aries", 1, float(i))
            for i in range(11)
        ) + (JyotishPlacement("Lagna", "Aries", 1, 0.5),)
        chart12 = replace(self.chart, d1=twelve)
        root12, _ = assert_geometry(
            self._render(chart12, division="d1"), expect_sign="Aries", expected_count=12
        )
        self.assertGreater(float(root12.attrib["height"]), baseline_h)

    def test_degree_formatting_boundaries(self):
        boundary_pos = {
            **GREENWICH_2000_POSITIONS,
            "Lagna": 0.0,
            "Sun": nextafter(30.0, 0.0),
            "Moon": 30.0,
            "Mars": nextafter(360.0, 0.0),
        }
        chart = _make_jyotish_chart(boundary_pos)
        root = ET.fromstring(self._render(chart, division="d1"))
        expected = {
            "Lagna": "00°00′",
            "Sun": "29°59′",
            "Moon": "00°00′",
            "Mars": "29°59′",
        }
        for body, deg_text in expected.items():
            with self.subTest(body=body):
                text = "".join(root.find(f'.//s:g[@data-body="{body}"]', NS).itertext())
                self.assertIn(deg_text, text)
                self.assertNotIn("30°00′", text)

    def test_xml_escaping_wrapping_and_illegal_characters(self):
        special = 'A&B <印度> "占星" \'test\''
        escaped_chart = replace(
            self.chart,
            birth=replace(self.chart.birth, place=replace(self.chart.birth.place, name=special)),
            moon_nakshatra=replace(self.chart.moon_nakshatra, name=special),
            ephemeris_revision=special,
            rule_version=special,
        )
        raw = self._render(escaped_chart)
        self.assertIn("&amp;", raw)
        self.assertIn("&lt;印度&gt;", raw)
        root = ET.fromstring(raw)
        all_text = "".join(root.itertext())
        self.assertIn(special, all_text)

        # Long and multiline place.name wrap above grid_top; long revision/nakshatra stay in center box.
        baseline_h = float(ET.fromstring(self._render(self.chart)).attrib["height"])
        for place_name in ("臺" * 60 + "9" * 60, "第一行\n第二行"):
            with self.subTest(place_len=len(place_name), multiline="\n" in place_name):
                wrapped_chart = replace(
                    self.chart,
                    birth=replace(self.chart.birth, place=replace(self.chart.birth.place, name=place_name)),
                    ephemeris_revision="r" * 220,
                    moon_nakshatra=replace(self.chart.moon_nakshatra, name="宿" * 40),
                )
                wroot = ET.fromstring(self._render(wrapped_chart))
                pisces_box = _rect_bounds(wroot.find('.//s:g[@data-sign="Pisces"]/s:rect', NS))
                grid_top = pisces_box[1]
                sub_lines = wroot.findall('s:text[@data-section="birth-subtitle"]', NS)
                self.assertGreaterEqual(len(sub_lines), 2)
                for node in sub_lines:
                    self.assertLess(float(node.attrib["y"]), grid_top)

                center = wroot.find('.//s:g[@data-section="center-summary"]', NS)
                cx1, cy1, cx2, cy2 = _rect_bounds(center.find("s:rect", NS))
                for t in center.findall(".//s:text", NS):
                    tx, ty = float(t.attrib["x"]), float(t.attrib["y"])
                    self.assertGreaterEqual(tx, cx1)
                    self.assertLessEqual(tx, cx2)
                    self.assertGreaterEqual(ty, cy1)
                    self.assertLessEqual(ty, cy2)
                self.assertGreater(float(wroot.attrib["height"]), baseline_h)

        # Illegal XML 1.0 characters in every rendered string field must fail fast.
        for bad_char in ("\x00", "\x0b", "\x0c", "\x1f", "\ud800", "\ufffe", "\uffff"):
            bad_cases = (
                ("place", replace(self.chart, birth=replace(self.chart.birth, place=replace(self.chart.birth.place, name=f"a{bad_char}b")))),
                ("nakshatra_name", replace(self.chart, moon_nakshatra=replace(self.chart.moon_nakshatra, name=f"a{bad_char}b"))),
                ("nakshatra_lord", replace(self.chart, moon_nakshatra=replace(self.chart.moon_nakshatra, lord=f"a{bad_char}b"))),
                ("rule_version", replace(self.chart, rule_version=f"v{bad_char}")),
                ("engine_version", replace(self.chart, engine_version=f"e{bad_char}")),
                ("swiss_ephemeris_version", replace(self.chart, swiss_ephemeris_version=f"s{bad_char}")),
                ("ephemeris_revision", replace(self.chart, ephemeris_revision=f"r{bad_char}")),
                (
                    "placement_body",
                    replace(
                        self.chart,
                        d1=(self.chart.d1[0], replace(self.chart.d1[1], body=f"Sun{bad_char}"), *self.chart.d1[2:]),
                    ),
                ),
            )
            for label, bad_chart in bad_cases:
                with self.subTest(bad_char=repr(bad_char), field=label):
                    with self.assertRaisesRegex(ValueError, "unsupported by XML"):
                        self._render(bad_chart)

    def test_invalid_inputs_exports_and_determinism(self):
        from destiny_calculator import charts_extra, render_jyotish_svg

        self.assertIs(destiny_calculator.render_jyotish_svg, charts_extra.render_jyotish_svg)
        self.assertIn("render_jyotish_svg", destiny_calculator.__all__)

        for bad in (None, "jyotish", object()):
            with self.subTest(bad_chart=bad), self.assertRaises(ValueError):
                render_jyotish_svg(bad)

        for bad_div in ("d2", "D1", "", 1, None, []):
            with self.subTest(bad_div=bad_div), self.assertRaises(ValueError):
                render_jyotish_svg(self.chart, division=bad_div)

        bad_charts = [
            ("birth_none", replace(self.chart, birth=None)),
            ("empty_d1", replace(self.chart, d1=())),
            ("missing_lagna", replace(self.chart, d1=tuple(p for p in self.chart.d1 if p.body != "Lagna"))),
            ("duplicate_lagna", replace(self.chart, d1=(*self.chart.d1, JyotishPlacement("Lagna", "Aries", 1, 1.0)))),
            ("duplicate_body", replace(self.chart, d1=(*self.chart.d1, JyotishPlacement("Sun", "Sagittarius", 9, 250.0)))),
            ("unknown_sign", replace(self.chart, d1=(replace(self.chart.d1[0], sign="Ophiuchus"), *self.chart.d1[1:]))),
            ("house_zero", replace(self.chart, d1=(self.chart.d1[0], replace(self.chart.d1[1], house=0), *self.chart.d1[2:]))),
            ("house_13", replace(self.chart, d1=(self.chart.d1[0], replace(self.chart.d1[1], house=13), *self.chart.d1[2:]))),
            ("house_bool", replace(self.chart, d1=(self.chart.d1[0], replace(self.chart.d1[1], house=True), *self.chart.d1[2:]))),
            ("lagna_house_not_1", replace(self.chart, d1=(replace(self.chart.d1[0], house=2), *self.chart.d1[1:]))),
            ("house_mismatch", replace(self.chart, d1=(self.chart.d1[0], replace(self.chart.d1[1], house=1), *self.chart.d1[2:]))),
            ("lon_nan", replace(self.chart, d1=(replace(self.chart.d1[0], longitude=float("nan")), *self.chart.d1[1:]))),
            ("lon_inf", replace(self.chart, d1=(replace(self.chart.d1[0], longitude=float("inf")), *self.chart.d1[1:]))),
            ("lon_neg", replace(self.chart, d1=(replace(self.chart.d1[0], longitude=-0.1), *self.chart.d1[1:]))),
            ("lon_360", replace(self.chart, d1=(replace(self.chart.d1[0], longitude=360.0), *self.chart.d1[1:]))),
            ("lon_bool", replace(self.chart, d1=(replace(self.chart.d1[0], longitude=True), *self.chart.d1[1:]))),
            ("ayanamsha_nan", replace(self.chart, ayanamsha_degrees=float("nan"))),
            ("ayanamsha_inf", replace(self.chart, ayanamsha_degrees=float("inf"))),
            ("ayanamsha_bool", replace(self.chart, ayanamsha_degrees=True)),
            ("nakshatra_wrong_type", replace(self.chart, moon_nakshatra="Swati")),
            ("nakshatra_pada_0", replace(self.chart, moon_nakshatra=Nakshatra("Swati", 0, "Rahu", 15))),
            ("nakshatra_pada_5", replace(self.chart, moon_nakshatra=Nakshatra("Swati", 5, "Rahu", 15))),
            ("nakshatra_pada_bool", replace(self.chart, moon_nakshatra=Nakshatra("Swati", True, "Rahu", 15))),
            ("nakshatra_index_0", replace(self.chart, moon_nakshatra=Nakshatra("Swati", 4, "Rahu", 0))),
            ("nakshatra_index_28", replace(self.chart, moon_nakshatra=Nakshatra("Swati", 4, "Rahu", 28))),
            ("nakshatra_index_bool", replace(self.chart, moon_nakshatra=Nakshatra("Swati", 4, "Rahu", True))),
            ("nakshatra_empty_name", replace(self.chart, moon_nakshatra=Nakshatra("", 4, "Rahu", 15))),
            ("nakshatra_empty_lord", replace(self.chart, moon_nakshatra=Nakshatra("Swati", 4, "", 15))),
        ]
        for label, bad_chart in bad_charts:
            with self.subTest(case=label), self.assertRaises(ValueError):
                render_jyotish_svg(bad_chart)

        snapshot = self.chart
        first = render_jyotish_svg(self.chart)
        second = render_jyotish_svg(self.chart)
        self.assertEqual(first, second)
        self.assertEqual(self.chart, snapshot)

    def test_all_twelve_lagna_rotations_empty_houses_and_lagna_mark_geometry(self):
        expected_coords = {sign: (col, row) for sign, col, row in JYOTISH_SIGNS_CLOCKWISE}
        for lagna_idx, lagna_sign in enumerate(JYOTISH_SIGN_ORDER):
            with self.subTest(lagna_sign=lagna_sign):
                chart = replace(
                    self.chart,
                    d1=(JyotishPlacement("Lagna", lagna_sign, 1, lagna_idx * 30 + 12.5),),
                )
                root = ET.fromstring(self._render(chart, division="d1"))
                cells = root.findall("s:g[@data-sign]", NS)
                self.assertEqual(len(cells), 12)
                empty_count = 0
                for cell in cells:
                    sign = cell.attrib["data-sign"]
                    sign_idx = JYOTISH_SIGN_ORDER.index(sign)
                    self.assertEqual(int(cell.attrib["data-sign-index"]), sign_idx)
                    self.assertEqual(
                        (int(cell.attrib["data-col"]), int(cell.attrib["data-row"])),
                        expected_coords[sign],
                    )
                    expected_house = (sign_idx - lagna_idx) % 12 + 1
                    self.assertEqual(int(cell.attrib["data-house"]), expected_house)

                    outer_rect, header_rect = cell.findall("s:rect", NS)[:2]
                    cx1, cy1, cx2, cy2 = _rect_bounds(outer_rect)
                    direct_texts = [t.text or "" for t in cell.findall("s:text", NS)]
                    body_groups = cell.findall("s:g[@data-body]", NS)
                    marks = cell.findall("s:line[@data-lagna-mark]", NS)

                    if sign == lagna_sign:
                        self.assertEqual(cell.attrib["data-lagna"], "true")
                        self.assertEqual(outer_rect.attrib["stroke"], AMBER)
                        self.assertEqual(outer_rect.attrib.get("stroke-width"), "2")
                        self.assertEqual(header_rect.attrib["fill"], AMBER_TINT)
                        self.assertIn("第 1 宮 · 上升", direct_texts)
                        self.assertEqual(len(body_groups), 1)
                        self.assertEqual(len(marks), 2)
                        max_mark_x = max(
                            max(float(m.attrib["x1"]), float(m.attrib["x2"])) for m in marks
                        )
                        for m in marks:
                            for xk in ("x1", "x2"):
                                self.assertGreaterEqual(float(m.attrib[xk]), cx1)
                                self.assertLessEqual(float(m.attrib[xk]), cx2)
                            for yk in ("y1", "y2"):
                                self.assertGreaterEqual(float(m.attrib[yk]), cy1)
                                self.assertLessEqual(float(m.attrib[yk]), cy1 + 40)
                        sign_title_x = float(cell.findall("s:text", NS)[0].attrib["x"])
                        self.assertGreater(sign_title_x, max_mark_x)
                    else:
                        empty_count += 1
                        self.assertEqual(cell.attrib["data-lagna"], "false")
                        self.assertEqual(header_rect.attrib["fill"], "#eaf2ee")
                        self.assertIn(f"第 {expected_house} 宮", direct_texts)
                        self.assertEqual(body_groups, [])
                        self.assertEqual(marks, [])
                        self.assertEqual(len(direct_texts), 2)
                self.assertEqual(empty_count, 11)

    def test_center_summary_cards_accessibility_and_all_nakshatra_lords(self):
        for division, div_title, div_en in (
            ("d1", "D1 本命盤", "Rasi"),
            ("d9", "D9 九分盤", "Navamsa"),
            ("d10", "D10 十分盤", "Dasamsa"),
        ):
            with self.subTest(division=division):
                root = ET.fromstring(self._render(self.chart, division=division))
                placements = getattr(self.chart, division)
                lagna = next(p for p in placements if p.body == "Lagna")

                title_text = root.find("s:title[@id='chart-title']", NS).text or ""
                desc_text = root.find("s:desc[@id='chart-description']", NS).text or ""
                self.assertIn(div_title, title_text)
                self.assertIn(div_en, title_text)
                for token in (div_title, div_en, lagna.sign, "23.8571°", "Swati", "第 4 足"):
                    self.assertIn(token, desc_text)

                center = root.find('.//s:g[@data-section="center-summary"]', NS)
                cx1, cy1, cx2, cy2 = _rect_bounds(center.find("s:rect", NS))
                card_boxes = []
                cards = {}
                for card_key in ("lagna", "ayanamsha", "nakshatra", "nakshatra-lord"):
                    card = center.find(f's:g[@data-card="{card_key}"]', NS)
                    self.assertIsNotNone(card, card_key)
                    box = _rect_bounds(card.find("s:rect", NS))
                    self.assertGreater(box[0], cx1)
                    self.assertLess(box[2], cx2)
                    self.assertGreater(box[1], cy1)
                    self.assertLess(box[3], cy2)
                    card_boxes.append(box)
                    cards[card_key] = "".join(card.itertext())
                for i in range(len(card_boxes)):
                    for j in range(i + 1, len(card_boxes)):
                        self.assertFalse(_rects_overlap(card_boxes[i], card_boxes[j]))

                if division == "d1":
                    self.assertIn("00°25′", cards["lagna"])
                    self.assertIn("恆星黃經 0.4224°", cards["lagna"])
                else:
                    self.assertIn("整宮制第 1 宮基準", cards["lagna"])
                    self.assertNotIn("恆星黃經", cards["lagna"])
                    self.assertNotIn("°", cards["lagna"])

                self.assertIn("23.8571°", cards["ayanamsha"])
                self.assertIn("第 4 足 · 第 15 宿", cards["nakshatra"])
                self.assertIn("羅喉 Rahu", cards["nakshatra-lord"])
                self.assertIn("Vimshottari 起運主星", cards["nakshatra-lord"])

        # All 9 Vimshottari lords map to bilingual labels; unknown lords render verbatim and wrap.
        lord_map = (
            ("Ketu", "計都 Ketu"),
            ("Venus", "金星 Venus"),
            ("Sun", "太陽 Sun"),
            ("Moon", "月亮 Moon"),
            ("Mars", "火星 Mars"),
            ("Rahu", "羅喉 Rahu"),
            ("Jupiter", "木星 Jupiter"),
            ("Saturn", "土星 Saturn"),
            ("Mercury", "水星 Mercury"),
            ("CustomLord", "CustomLord"),
        )
        for lord, expected_label in lord_map:
            with self.subTest(lord=lord):
                chart = replace(self.chart, moon_nakshatra=replace(self.chart.moon_nakshatra, lord=lord))
                root = ET.fromstring(self._render(chart))
                lord_card = root.find('.//s:g[@data-card="nakshatra-lord"]', NS)
                self.assertIn(expected_label, "".join(lord_card.itertext()))

    def test_body_label_modes_stable_ordering_list_input_and_odd_overflow(self):
        # Single-column D1 (<=4 bodies): bilingual labels + stable ordering with Lagna moved first.
        four_d1 = [
            JyotishPlacement("Venus", "Aries", 1, 10.5),
            JyotishPlacement("Chiron", "Aries", 1, 12.25),
            JyotishPlacement("Lagna", "Aries", 1, 1.0),
            JyotishPlacement("Sun", "Aries", 1, 20.0),
        ]
        root4 = ET.fromstring(self._render(replace(self.chart, d1=four_d1), division="d1"))
        aries4 = root4.find('.//s:g[@data-sign="Aries"]', NS)
        groups4 = aries4.findall("s:g[@data-body]", NS)
        self.assertEqual([g.attrib["data-body"] for g in groups4], ["Lagna", "Venus", "Chiron", "Sun"])
        self.assertEqual(groups4[0].find("s:rect", NS).attrib["fill"], AMBER_TINT)
        self.assertEqual(groups4[1].find("s:rect", NS).attrib["fill"], PAPER)
        self.assertIn("上升 Lagna", "".join(groups4[0].itertext()))
        self.assertIn("金星 Venus", "".join(groups4[1].itertext()))
        self.assertIn("Chiron", "".join(groups4[2].itertext()))
        self.assertIn("太陽 Sun", "".join(groups4[3].itertext()))

        # Two-column mode (>=5 bodies): D1 uses compact Chinese for known planets (Lagna stays full);
        # D9 (longitude=None) keeps full bilingual labels; unknown bodies stay verbatim.
        bodies5 = ("Venus", "Chiron", "Lagna", "Sun", "Mars")
        five_d1 = [JyotishPlacement(b, "Aries", 1, 2.0 + i) for i, b in enumerate(bodies5)]
        five_d9 = [JyotishPlacement(b, "Aries", 1, None) for b in bodies5]
        chart5 = replace(self.chart, d1=five_d1, d9=five_d9)

        root5_d1 = ET.fromstring(self._render(chart5, division="d1"))
        self.assertIn("上升 Lagna", "".join(root5_d1.find('.//s:g[@data-body="Lagna"]', NS).itertext()))
        sun_d1_text = "".join(root5_d1.find('.//s:g[@data-body="Sun"]', NS).itertext())
        self.assertIn("太陽", sun_d1_text)
        self.assertNotIn("Sun", sun_d1_text)
        self.assertIn("Chiron", "".join(root5_d1.find('.//s:g[@data-body="Chiron"]', NS).itertext()))

        root5_d9 = ET.fromstring(self._render(chart5, division="d9"))
        sun_d9_text = "".join(root5_d9.find('.//s:g[@data-body="Sun"]', NS).itertext())
        self.assertIn("太陽 Sun", sun_d9_text)
        self.assertNotIn("°", sun_d9_text)

        # Odd overflow (11 bodies in one sign) triggers dynamic cell_h growth with non-overlapping cards.
        baseline_h = float(ET.fromstring(self._render(self.chart)).attrib["height"])
        eleven_d1 = [JyotishPlacement("Lagna", "Taurus", 1, 31.0)] + [
            JyotishPlacement(f"Extra{i}", "Taurus", 1, 32.0 + i) for i in range(10)
        ]
        root11 = ET.fromstring(self._render(replace(self.chart, d1=eleven_d1), division="d1"))
        self.assertGreater(float(root11.attrib["height"]), baseline_h)
        taurus = root11.find('.//s:g[@data-sign="Taurus"]', NS)
        tx1, ty1, tx2, ty2 = _rect_bounds(taurus.find("s:rect", NS))
        boxes = [_rect_bounds(g.find("s:rect", NS)) for g in taurus.findall("s:g[@data-body]", NS)]
        self.assertEqual(len(boxes), 11)
        for bx1, by1, bx2, by2 in boxes:
            self.assertGreater(bx1, tx1)
            self.assertLess(bx2, tx2)
            self.assertGreaterEqual(by1, ty1 + 40)
            self.assertLessEqual(by2, ty2)
        for i in range(len(boxes)):
            for j in range(i + 1, len(boxes)):
                self.assertFalse(_rects_overlap(boxes[i], boxes[j]))

    def test_additional_degree_boundaries_and_dst_negative_coordinates(self):
        boundary_chart = _make_jyotish_chart(
            {
                **GREENWICH_2000_POSITIONS,
                "Lagna": nextafter(0.0, 1.0),
                "Sun": 0.5,
                "Moon": 15.995,
                "Mars": 29.999,
                "Mercury": 59.999,
                "Jupiter": 120,
                "Venus": 359.999,
            }
        )
        root = ET.fromstring(self._render(boundary_chart, division="d1"))
        for body, expected in (
            ("Lagna", "00°00′"),
            ("Sun", "00°30′"),
            ("Moon", "16°00′"),
            ("Mars", "29°59′"),
            ("Mercury", "29°59′"),
            ("Jupiter", "00°00′"),
            ("Venus", "29°59′"),
        ):
            with self.subTest(body=body):
                text = "".join(root.find(f'.//s:g[@data-body="{body}"]', NS).itertext())
                self.assertIn(expected, text)
                self.assertNotIn("30°00′", text)

        ny = BirthPlace("紐約", 40.71, -74.01, "America/New_York")
        ba = BirthPlace("布宜諾斯艾利斯", -34.6037, -58.3816, "America/Argentina/Buenos_Aires")
        for label, birth, expected_offset, expected_coords in (
            ("ny_fold0", BirthData(datetime(2025, 11, 2, 1, 30), ny, "female", fold=0), "-04:00", "40.71, -74.01"),
            ("ny_fold1", BirthData(datetime(2025, 11, 2, 1, 30), ny, "female", fold=1), "-05:00", "40.71, -74.01"),
            ("southern_west", BirthData(datetime(2000, 6, 15, 9, 0), ba, "male"), "-03:00", "-34.6037, -58.3816"),
        ):
            with self.subTest(case=label):
                svg_root = ET.fromstring(self._render(_make_jyotish_chart(birth=birth)))
                subtitle = "".join(
                    n.text or "" for n in svg_root.findall('s:text[@data-section="birth-subtitle"]', NS)
                )
                center_text = "".join(svg_root.find('.//s:g[@data-section="center-summary"]', NS).itertext())
                self.assertIn(expected_offset, subtitle)
                self.assertIn(birth.place.timezone, subtitle)
                self.assertIn(expected_coords, center_text)

    def test_xml_edge_chars_remaining_escaping_division_validation_and_imports(self):
        # Valid XML 1.0 edge characters (tab, CR, astral plane U+20000) must succeed.
        valid_edge = "臺北\t區\r\U00020000"
        edge_chart = replace(
            self.chart,
            birth=replace(self.chart.birth, place=replace(self.chart.birth.place, name=valid_edge)),
        )
        edge_root = ET.fromstring(self._render(edge_chart))
        self.assertIn("\U00020000", "".join(edge_root.itertext()))

        # Special XML characters in remaining rendered fields & data-body attribute round-trip cleanly.
        special = 'X&Y <測試> "q" \'a\''
        escaped_chart = replace(
            self.chart,
            moon_nakshatra=replace(self.chart.moon_nakshatra, lord=special),
            engine_version=special,
            swiss_ephemeris_version=special,
            d1=(self.chart.d1[0], replace(self.chart.d1[1], body=special), *self.chart.d1[2:]),
        )
        escaped_root = ET.fromstring(self._render(escaped_chart))
        all_text = "".join(escaped_root.itertext())
        self.assertIn(special, all_text)
        body_attrs = [g.attrib["data-body"] for g in escaped_root.findall(".//s:g[@data-body]", NS)]
        self.assertIn(special, body_attrs)

        # Long nakshatra lord and engine versions wrap inside center summary and grow height safely.
        baseline_h = float(ET.fromstring(self._render(self.chart)).attrib["height"])
        long_center = replace(
            self.chart,
            moon_nakshatra=replace(self.chart.moon_nakshatra, lord="主" * 40),
            engine_version="engine-" + "x" * 180,
            swiss_ephemeris_version="swe-" + "y" * 180,
        )
        long_root = ET.fromstring(self._render(long_center))
        self.assertGreater(float(long_root.attrib["height"]), baseline_h)
        center = long_root.find('.//s:g[@data-section="center-summary"]', NS)
        cx1, cy1, cx2, cy2 = _rect_bounds(center.find("s:rect", NS))
        lord_card = center.find('s:g[@data-card="nakshatra-lord"]', NS)
        lx1, ly1, lx2, ly2 = _rect_bounds(lord_card.find("s:rect", NS))
        self.assertLessEqual(ly2, cy2)
        for t in lord_card.findall("s:text", NS):
            ty = float(t.attrib["y"])
            self.assertGreaterEqual(ty, ly1)
            self.assertLessEqual(ty, ly2)
        for t in center.findall(".//s:text", NS):
            tx, ty = float(t.attrib["x"]), float(t.attrib["y"])
            self.assertGreaterEqual(tx, cx1)
            self.assertLessEqual(tx, cx2)
            self.assertGreaterEqual(ty, cy1)
            self.assertLessEqual(ty, cy2)

        # division parameter must be keyword-only.
        from destiny_calculator import render_jyotish_svg

        with self.assertRaises(TypeError):
            render_jyotish_svg(self.chart, "d1")  # type: ignore[misc]

        # Malformed d9 and d10 placements fail when rendering those divisions.
        for division in ("d9", "d10"):
            orig = getattr(self.chart, division)
            div_bad_cases = (
                ("empty", ()),
                ("missing_lagna", tuple(p for p in orig if p.body != "Lagna")),
                ("house_mismatch", (orig[0], replace(orig[1], house=(orig[1].house % 12) + 1), *orig[2:])),
                ("unknown_sign", (replace(orig[0], sign="Unknown"), *orig[1:])),
                ("bad_longitude", (replace(orig[0], longitude=360.0), *orig[1:])),
            )
            for label, bad_seq in div_bad_cases:
                with self.subTest(division=division, case=label), self.assertRaises(ValueError):
                    render_jyotish_svg(replace(self.chart, **{division: bad_seq}), division=division)

        # Expanded invalid input matrix (unhashable types, False, floats, whitespace, non-sequence).
        extra_bad = (
            ("d1_none", replace(self.chart, d1=None)),
            ("d1_set", replace(self.chart, d1=set(self.chart.d1))),
            ("d1_str", replace(self.chart, d1="Lagna")),
            ("entry_not_placement", replace(self.chart, d1=(self.chart.d1[0], ("Sun", "Sagittarius", 9, 256.5)))),
            ("body_empty", replace(self.chart, d1=(self.chart.d1[0], replace(self.chart.d1[1], body=""), *self.chart.d1[2:]))),
            ("body_whitespace", replace(self.chart, d1=(self.chart.d1[0], replace(self.chart.d1[1], body="   "), *self.chart.d1[2:]))),
            ("body_non_str", replace(self.chart, d1=(self.chart.d1[0], replace(self.chart.d1[1], body=123), *self.chart.d1[2:]))),
            ("sign_unhashable", replace(self.chart, d1=(replace(self.chart.d1[0], sign=["Aries"]), *self.chart.d1[1:]))),
            ("sign_lowercase", replace(self.chart, d1=(replace(self.chart.d1[0], sign="aries"), *self.chart.d1[1:]))),
            ("house_false", replace(self.chart, d1=(self.chart.d1[0], replace(self.chart.d1[1], house=False), *self.chart.d1[2:]))),
            ("house_float", replace(self.chart, d1=(self.chart.d1[0], replace(self.chart.d1[1], house=9.0), *self.chart.d1[2:]))),
            ("house_negative", replace(self.chart, d1=(self.chart.d1[0], replace(self.chart.d1[1], house=-1), *self.chart.d1[2:]))),
            ("lon_false", replace(self.chart, d1=(replace(self.chart.d1[0], longitude=False), *self.chart.d1[1:]))),
            ("lon_neg_inf", replace(self.chart, d1=(replace(self.chart.d1[0], longitude=float("-inf")), *self.chart.d1[1:]))),
            ("lon_str", replace(self.chart, d1=(replace(self.chart.d1[0], longitude="10.0"), *self.chart.d1[1:]))),
            ("ayanamsha_false", replace(self.chart, ayanamsha_degrees=False)),
            ("ayanamsha_neg_inf", replace(self.chart, ayanamsha_degrees=float("-inf"))),
            ("ayanamsha_str", replace(self.chart, ayanamsha_degrees="23.85")),
            ("nakshatra_ws_name", replace(self.chart, moon_nakshatra=Nakshatra("   ", 4, "Rahu", 15))),
            ("nakshatra_ws_lord", replace(self.chart, moon_nakshatra=Nakshatra("Swati", 4, "\t ", 15))),
            ("nakshatra_name_none", replace(self.chart, moon_nakshatra=Nakshatra(None, 4, "Rahu", 15))),
            ("nakshatra_pada_false", replace(self.chart, moon_nakshatra=Nakshatra("Swati", False, "Rahu", 15))),
            ("nakshatra_pada_float", replace(self.chart, moon_nakshatra=Nakshatra("Swati", 4.0, "Rahu", 15))),
            ("nakshatra_index_false", replace(self.chart, moon_nakshatra=Nakshatra("Swati", 4, "Rahu", False))),
            ("nakshatra_index_float", replace(self.chart, moon_nakshatra=Nakshatra("Swati", 4, "Rahu", 15.0))),
        )
        for label, bad_chart in extra_bad:
            with self.subTest(case=label), self.assertRaises(ValueError):
                render_jyotish_svg(bad_chart)

        # Verify charts_extra.py respects module boundaries (no forbidden absolute/relative imports).
        forbidden = {"bazi", "izthon", "swisseph", "streamlit", "charts"}
        tree = ast.parse(
            CHARTS_EXTRA_PATH.read_text(encoding="utf-8"),
            filename=str(CHARTS_EXTRA_PATH),
        )
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertNotIn(alias.name.split(".")[0], forbidden)
            elif isinstance(node, ast.ImportFrom):
                mod_top = (node.module or "").split(".")[0]
                self.assertNotIn(mod_top, forbidden)
                for alias in node.names:
                    self.assertNotIn(alias.name, forbidden)


@unittest.skipUnless(
    HAS_EPHEMERIS, "Install the western extra and pinned ephemeris data."
)
class JyotishSvgEphemerisTests(unittest.TestCase):
    def test_calculated_jyotish_charts_render_all_divisions(self):
        from destiny_calculator import render_jyotish_svg

        cases = (
            BirthData(datetime(2000, 1, 1, 12), BirthPlace("Greenwich", 51.4779, 0.0, "UTC"), "female"),
            BirthData(datetime(2000, 8, 16, 4), get_city("臺北"), "female"),
        )
        for birth in cases:
            chart = calculate_jyotish(birth, ephemeris_path=EPHEMERIS)
            for division in ("d1", "d9", "d10"):
                with self.subTest(place=birth.place.name, division=division):
                    root = ET.fromstring(render_jyotish_svg(chart, division=division))
                    placements = getattr(chart, division)
                    lagna = next(p for p in placements if p.body == "Lagna")
                    lagna_cells = root.findall('.//s:g[@data-lagna="true"]', NS)
                    self.assertEqual(len(lagna_cells), 1)
                    self.assertEqual(lagna_cells[0].attrib["data-sign"], lagna.sign)
                    for p in placements:
                        bnode = root.find(f'.//s:g[@data-sign="{p.sign}"]/s:g[@data-body="{p.body}"]', NS)
                        self.assertIsNotNone(bnode)
                        self.assertEqual(int(bnode.attrib["data-house"]), p.house)
                    center_text = "".join(root.find('.//s:g[@data-section="center-summary"]', NS).itertext())
                    self.assertIn(chart.moon_nakshatra.name, center_text)
                    self.assertIn(f"第 {chart.moon_nakshatra.pada} 足", center_text)
                    self.assertIn(f"{chart.ayanamsha_degrees:.4f}°", center_text)

    def test_calculated_dst_fold_charts_render_distinct_offsets(self):
        from destiny_calculator import render_jyotish_svg

        ny = BirthPlace("紐約", 40.71, -74.01, "America/New_York")
        for fold, expected_offset in ((0, "-04:00"), (1, "-05:00")):
            birth = BirthData(datetime(2025, 11, 2, 1, 30), ny, "female", fold=fold)
            chart = calculate_jyotish(birth, ephemeris_path=EPHEMERIS)
            for division in ("d1", "d9", "d10"):
                with self.subTest(fold=fold, division=division):
                    root = ET.fromstring(render_jyotish_svg(chart, division=division))
                    subtitle = "".join(
                        n.text or "" for n in root.findall('s:text[@data-section="birth-subtitle"]', NS)
                    )
                    self.assertIn(expected_offset, subtitle)
                    placements = getattr(chart, division)
                    self.assertEqual(len(root.findall(".//s:g[@data-body]", NS)), len(placements))
                    lagna = next(p for p in placements if p.body == "Lagna")
                    self.assertEqual(
                        root.find('.//s:g[@data-lagna="true"]', NS).attrib["data-sign"],
                        lagna.sign,
                    )


if __name__ == "__main__":
    unittest.main()
