"""Standalone archival SVG renderers for additional destiny chart systems."""

from datetime import datetime
from math import isfinite
import re
from xml.etree.ElementTree import Element, SubElement, tostring

from .heluo import HeluoChart, HeluoHexagram
from .jyotish import JyotishChart, JyotishPlacement, Nakshatra
from .models import BirthData

FONT = "'Noto Sans CJK TC','Microsoft JhengHei','PingFang TC',sans-serif"
PAPER = "#f8f6f0"
SURFACE = "#ffffff"
INK = "#17262a"
MUTED_INK = "#4d605b"
BORDER = "#bdc9c1"
WHEEL_STROKE = "#788981"
TEAL = "#175f58"
TEAL_TINT = "#eaf2ee"
AMBER = "#855617"
AMBER_TINT = "#fbf0df"

HELUO_LAYOUT_VERSION = "heluo-svg-v1"
JYOTISH_LAYOUT_VERSION = "jyotish-svg-v1"
_PILLAR_META = (("year", "年柱"), ("month", "月柱"), ("day", "日柱"), ("hour", "時柱"))
_YANG_LINE_NAMES = ("初九", "九二", "九三", "九四", "九五", "上九")
_YIN_LINE_NAMES = ("初六", "六二", "六三", "六四", "六五", "上六")
_JYOTISH_DIVISIONS = {"d1": ("D1 本命盤", "Rasi"), "d9": ("D9 九分盤", "Navamsa"), "d10": ("D10 十分盤", "Dasamsa")}
_JYOTISH_SIGN_META = (
    ("Aries", "牡羊", 1, 0), ("Taurus", "金牛", 2, 0), ("Gemini", "雙子", 3, 0), ("Cancer", "巨蟹", 3, 1),
    ("Leo", "獅子", 3, 2), ("Virgo", "處女", 3, 3), ("Libra", "天秤", 2, 3), ("Scorpio", "天蠍", 1, 3),
    ("Sagittarius", "射手", 0, 3), ("Capricorn", "摩羯", 0, 2), ("Aquarius", "水瓶", 0, 1), ("Pisces", "雙魚", 0, 0),
)
_JYOTISH_SIGN_INDEX = {en: idx for idx, (en, _, _, _) in enumerate(_JYOTISH_SIGN_META)}
_JYOTISH_SIGN_ZH = {en: zh for en, zh, _, _ in _JYOTISH_SIGN_META}
_JYOTISH_BODY_LABELS = {
    "Lagna": "上升", "Sun": "太陽", "Moon": "月亮", "Mars": "火星", "Mercury": "水星",
    "Jupiter": "木星", "Venus": "金星", "Saturn": "土星", "Rahu": "羅喉", "Ketu": "計都",
}


def _valid_xml_text(value: object) -> str:
    text = str(value)
    if any(
        not (
            c in "\t\n\r"
            or 0x20 <= ord(c) <= 0xD7FF
            or 0xE000 <= ord(c) <= 0xFFFD
            or 0x10000 <= ord(c) <= 0x10FFFF
        )
        for c in text
    ):
        raise ValueError("Chart text contains characters unsupported by XML.")
    return text


def _attrs(attributes: dict[str, object]) -> dict[str, str]:
    return {key: _valid_xml_text(val) for key, val in attributes.items()}


def _text(parent: Element, x: float, y: float, value: object, *, size=15, color=INK, **attributes) -> Element:
    node = SubElement(parent, "text", _attrs({"x": x, "y": y, "font-size": size, "fill": color, **attributes}))
    node.text = _valid_xml_text(value)
    return node


def _rect(parent: Element, x: float, y: float, width: float, height: float, *, fill=SURFACE, stroke=BORDER, **attributes) -> Element:
    return SubElement(
        parent,
        "rect",
        _attrs({"x": x, "y": y, "width": width, "height": height, "fill": fill, "stroke": stroke, **attributes}),
    )


def _line(parent: Element, x1: float, y1: float, x2: float, y2: float, *, stroke=BORDER, width=1, **attributes) -> Element:
    return SubElement(
        parent,
        "line",
        _attrs({"x1": x1, "y1": y1, "x2": x2, "y2": y2, "stroke": stroke, "stroke-width": width, **attributes}),
    )


def _wrap(value: object, width: int = 40) -> list[str]:
    lines, line, units = [], "", 0
    for token in re.findall(rf"\d{{1,{max(1, width // 2)}}}|[^\d]", str(value)):
        size = sum(1 if ord(c) < 128 and c not in "MW@%#&" else 2 for c in token)
        if token == "\n" or units + size > width:
            lines.append(line)
            line, units = "", 0
            if token == "\n":
                continue
        line += token
        units += size
    if line:
        lines.append(line)
    return lines or [""]


def _document(width: int, height: int, title: str, description: str) -> Element:
    safe_title, safe_description = _valid_xml_text(title), _valid_xml_text(description)
    svg = Element(
        "svg",
        _attrs({
            "xmlns": "http://www.w3.org/2000/svg",
            "width": width,
            "height": height,
            "viewBox": f"0 0 {width} {height}",
            "font-family": FONT,
            "role": "img",
            "aria-labelledby": "chart-title chart-description",
        }),
    )
    SubElement(svg, "title", {"id": "chart-title"}).text = safe_title
    SubElement(svg, "desc", {"id": "chart-description"}).text = safe_description
    _rect(svg, 0, 0, width, height, fill=PAPER, stroke="none")
    _text(svg, 24, 36, safe_title, size=29, color=TEAL, **{"font-weight": "bold"})
    return svg


def _date(value: datetime) -> str:
    return value.isoformat(sep=" ", timespec="seconds")


def _validate_hexagram(hexagram: HeluoHexagram) -> None:
    if not isinstance(hexagram, HeluoHexagram):
        raise ValueError("Hexagram must be a HeluoHexagram.")
    if len(hexagram.lines) != 6 or not all(isinstance(line, bool) for line in hexagram.lines):
        raise ValueError("Hexagram lines must contain exactly 6 booleans.")
    if (
        not isinstance(hexagram.yuan_tang, int)
        or isinstance(hexagram.yuan_tang, bool)
        or not 1 <= hexagram.yuan_tang <= 6
    ):
        raise ValueError("Hexagram yuan_tang must be an integer between 1 and 6.")


def _render_hexagram_panel(
    svg: Element,
    hexagram: HeluoHexagram,
    *,
    phase: str,
    phase_title: str,
    x: int,
    y: int,
    width: int,
    height: int,
    major_ages: dict[tuple[str, int], tuple[int, int]],
) -> None:
    panel = SubElement(
        svg, "g", _attrs({"data-hexagram": phase, "data-name": hexagram.name, "data-yuan-tang": hexagram.yuan_tang})
    )
    _rect(panel, x, y, width, height, fill=SURFACE, stroke=BORDER)
    _rect(panel, x, y, width, 56, fill=TEAL_TINT, stroke=BORDER)
    _text(panel, x + 20, y + 36, f"{phase_title}｜{hexagram.name}", size=22, color=TEAL, **{"font-weight": "bold"})
    _text(
        panel, x + width - 20, y + 35, f"元堂：{hexagram.line_name}（第 {hexagram.yuan_tang} 爻）",
        size=16, color=AMBER, **{"text-anchor": "end", "font-weight": "bold"},
    )
    _text(panel, x + 20, y + 84, f"上卦：{hexagram.upper_trigram}　｜　下卦：{hexagram.lower_trigram}", size=15, color=MUTED_INK)
    _text(panel, x + width - 20, y + 84, "由下而上：初爻至上爻", size=14, color=MUTED_INK, **{"text-anchor": "end"})
    _line(panel, x + 16, y + 98, x + width - 16, y + 98, stroke=BORDER)

    for label, trigram, top_y, bottom_y in (
        ("上卦", hexagram.upper_trigram, y + 118, y + 298),
        ("下卦", hexagram.lower_trigram, y + 324, y + 504),
    ):
        mid_y = (top_y + bottom_y) / 2
        _text(panel, x + 46, mid_y - 6, label, size=14, color=MUTED_INK, **{"text-anchor": "middle"})
        _text(panel, x + 46, mid_y + 18, trigram, size=20, color=TEAL, **{"text-anchor": "middle", "font-weight": "bold"})
        _line(panel, x + 82, top_y + 4, x + 82, bottom_y - 4, stroke=WHEEL_STROKE, width=1.2)
        _line(panel, x + 76, top_y + 4, x + 82, top_y + 4, stroke=WHEEL_STROKE, width=1.2)
        _line(panel, x + 76, bottom_y - 4, x + 82, bottom_y - 4, stroke=WHEEL_STROKE, width=1.2)

    _line(panel, x + 20, y + 311, x + width - 20, y + 311, stroke=BORDER, **{"stroke-dasharray": "5 5"})

    bar_x, bar_h, seg_w, gap = x + 174, 16, 106, 36
    for r in range(6):
        idx = 5 - r
        line_num, is_yang = idx + 1, hexagram.lines[idx]
        is_yt = line_num == hexagram.yuan_tang
        row_y = y + 118 + r * 62 + (20 if r >= 3 else 0)
        line_group = SubElement(
            panel,
            "g",
            _attrs({"data-line": line_num, "data-polarity": "yang" if is_yang else "yin", "data-yuan-tang": "true" if is_yt else "false"}),
        )
        if is_yt:
            _rect(line_group, x + 94, row_y + 2, width - 114, 52, fill=AMBER_TINT, stroke=AMBER)
        label = _YANG_LINE_NAMES[idx] if is_yang else _YIN_LINE_NAMES[idx]
        _text(line_group, x + 108, row_y + 34, label, size=16, color=AMBER if is_yt else INK, **{"font-weight": "bold" if is_yt else "normal"})
        bar_y, bar_fill = row_y + 20, AMBER if is_yt else INK
        if is_yang:
            _rect(line_group, bar_x, bar_y, seg_w * 2 + gap, bar_h, fill=bar_fill, stroke="none", rx=2, **{"data-bar": "yang"})
        else:
            _rect(line_group, bar_x, bar_y, seg_w, bar_h, fill=bar_fill, stroke="none", rx=2, **{"data-bar": "yin-left"})
            _rect(line_group, bar_x + seg_w + gap, bar_y, seg_w, bar_h, fill=bar_fill, stroke="none", rx=2, **{"data-bar": "yin-right"})
        if is_yt:
            _rect(line_group, x + 444, row_y + 16, 48, 24, fill=AMBER, stroke="none", rx=4)
            _text(line_group, x + 468, row_y + 33, "元堂", size=13, color="#ffffff", **{"text-anchor": "middle", "font-weight": "bold"})
        if (phase, line_num) in major_ages:
            start_age, end_age = major_ages[(phase, line_num)]
            _text(line_group, x + width - 30, row_y + 34, f"虛歲 {start_age}–{end_age}", size=14, color=AMBER if is_yt else MUTED_INK, **{"text-anchor": "end"})


def render_heluo_svg(chart: HeluoChart) -> str:
    """Render a calculated He Luo Li Shu chart as a standalone archival SVG."""
    if not isinstance(chart, HeluoChart):
        raise ValueError("chart must be a HeluoChart.")
    if len(chart.four_pillars) != 4:
        raise ValueError("chart.four_pillars must contain exactly 4 pillars.")
    _validate_hexagram(chart.earlier_heaven)
    _validate_hexagram(chart.later_heaven)

    major_ages = {
        (period.phase, period.hexagram.yuan_tang): (period.start_age, period.end_age)
        for period in chart.periods
        if period.level == 1
    }
    subtitle = f"出生：{_date(chart.birth.resolved_datetime)}　{chart.birth.place.name}　{chart.birth.place.timezone}"
    subtitle_lines = _wrap(subtitle, 140)
    meta_y = 66 + len(subtitle_lines) * 22 + 8
    top = max(126, meta_y + 24)
    panel_top, panel_h, width = top + 142, 540, 1400
    height = panel_top + panel_h + 70
    description = (
        f"先天{chart.earlier_heaven.name}（元堂{chart.earlier_heaven.line_name}）、"
        f"後天{chart.later_heaven.name}（元堂{chart.later_heaven.line_name}）；"
        f"天數 {chart.heaven_number}，地數 {chart.earth_number}。"
    )
    svg = _document(width, height, "河洛理數｜先天・後天六爻卦象", description)
    for i, part in enumerate(subtitle_lines):
        _text(svg, 24, 66 + i * 22, part, size=16, **{"data-section": "birth-subtitle"})
    _text(svg, 24, meta_y, "時間基準：出生地民用時間；歲數為虛歲；爻位由下而上為初爻至上爻。", size=15, color=MUTED_INK)

    pillars_group = SubElement(svg, "g", {"data-section": "four-pillars"})
    _rect(pillars_group, 24, top, 820, 118, fill=SURFACE, stroke=BORDER)
    _rect(pillars_group, 24, top, 820, 36, fill=TEAL_TINT, stroke=BORDER)
    _text(pillars_group, 40, top + 24, "四柱干支", size=15, color=TEAL, **{"font-weight": "bold"})
    col_w = 820 / 4
    for i, ((key, label), pillar) in enumerate(zip(_PILLAR_META, chart.four_pillars)):
        cx = 24 + i * col_w
        if i:
            _line(pillars_group, cx, top + 36, cx, top + 118, stroke=BORDER)
        cell = SubElement(pillars_group, "g", {"data-pillar": key})
        _text(cell, cx + col_w / 2, top + 62, label, size=14, color=MUTED_INK, **{"text-anchor": "middle"})
        _text(cell, cx + col_w / 2, top + 100, pillar.gan_zhi, size=28, color=INK, **{"text-anchor": "middle", "font-weight": "bold"})

    he_group = SubElement(svg, "g", {"data-section": "heaven-earth"})
    _rect(he_group, 864, top, 512, 118, fill=SURFACE, stroke=BORDER)
    _rect(he_group, 864, top, 512, 36, fill=TEAL_TINT, stroke=BORDER)
    _text(he_group, 880, top + 24, "天地數", size=15, color=TEAL, **{"font-weight": "bold"})
    _line(he_group, 1120, top + 36, 1120, top + 118, stroke=BORDER)
    for cx, label, num in ((864, "天數", chart.heaven_number), (1120, "地數", chart.earth_number)):
        _text(he_group, cx + 128, top + 62, label, size=14, color=MUTED_INK, **{"text-anchor": "middle"})
        _text(he_group, cx + 128, top + 100, num, size=28, color=INK, **{"text-anchor": "middle", "font-weight": "bold"})

    for phase, title, hexagram, x in (
        ("earlier", "先天卦", chart.earlier_heaven, 24),
        ("later", "後天卦", chart.later_heaven, 712),
    ):
        _render_hexagram_panel(
            svg, hexagram, phase=phase, phase_title=title, x=x, y=panel_top, width=664, height=panel_h, major_ages=major_ages
        )

    _text(svg, 24, height - 26, "依本命計算結果繪製之典藏卦象，僅呈現結構資料，不作吉凶解讀。", size=14, color=MUTED_INK)
    _text(
        svg, width - 24, height - 26, f"規則 {chart.rule_version}　版面 {HELUO_LAYOUT_VERSION}",
        size=14, color=MUTED_INK, **{"text-anchor": "end"},
    )
    return tostring(svg, encoding="unicode")


def _is_finite_number(value: object) -> bool:
    return not isinstance(value, bool) and isinstance(value, (int, float)) and isfinite(value)


def _is_int_in(value: object, low: int, high: int) -> bool:
    return not isinstance(value, bool) and isinstance(value, int) and low <= value <= high


def _validate_jyotish(chart: JyotishChart, division: str) -> tuple[tuple[JyotishPlacement, ...], JyotishPlacement]:
    if not isinstance(chart, JyotishChart):
        raise ValueError("chart must be a JyotishChart.")
    if not isinstance(chart.birth, BirthData):
        raise ValueError("chart.birth must be a BirthData.")
    if not isinstance(division, str) or division not in _JYOTISH_DIVISIONS:
        raise ValueError("division must be one of 'd1', 'd9', or 'd10'.")
    if not _is_finite_number(chart.ayanamsha_degrees):
        raise ValueError("chart.ayanamsha_degrees must be a finite number.")

    moon = chart.moon_nakshatra
    if not isinstance(moon, Nakshatra):
        raise ValueError("chart.moon_nakshatra must be a Nakshatra.")
    if not isinstance(moon.name, str) or not moon.name.strip():
        raise ValueError("chart.moon_nakshatra.name must be a non-empty string.")
    if not isinstance(moon.lord, str) or not moon.lord.strip():
        raise ValueError("chart.moon_nakshatra.lord must be a non-empty string.")
    if not _is_int_in(moon.pada, 1, 4):
        raise ValueError("chart.moon_nakshatra.pada must be an integer between 1 and 4.")
    if not _is_int_in(moon.index, 1, 27):
        raise ValueError("chart.moon_nakshatra.index must be an integer between 1 and 27.")

    placements = getattr(chart, division)
    if not isinstance(placements, (tuple, list)) or not placements:
        raise ValueError(f"chart.{division} must be a non-empty sequence of JyotishPlacement.")

    seen_bodies: set[str] = set()
    lagna: JyotishPlacement | None = None
    for item in placements:
        if not isinstance(item, JyotishPlacement):
            raise ValueError(f"chart.{division} entries must be JyotishPlacement instances.")
        if not isinstance(item.body, str) or not item.body.strip():
            raise ValueError("Placement body must be a non-empty string.")
        if item.body in seen_bodies:
            raise ValueError(f"Duplicate placement body: {item.body!r}.")
        seen_bodies.add(item.body)
        if not isinstance(item.sign, str) or item.sign not in _JYOTISH_SIGN_INDEX:
            raise ValueError(f"Unknown Jyotish sign: {item.sign!r}.")
        if not _is_int_in(item.house, 1, 12):
            raise ValueError("Placement house must be an integer between 1 and 12.")
        if item.longitude is not None and (not _is_finite_number(item.longitude) or not 0 <= item.longitude < 360):
            raise ValueError("Placement longitude must be a finite number in [0, 360).")
        if item.body == "Lagna":
            lagna = item

    if lagna is None:
        raise ValueError(f"chart.{division} must include a Lagna placement.")
    if lagna.house != 1:
        raise ValueError("Lagna must occupy house 1.")

    lagna_idx = _JYOTISH_SIGN_INDEX[lagna.sign]
    for item in placements:
        expected_house = (_JYOTISH_SIGN_INDEX[item.sign] - lagna_idx) % 12 + 1
        if item.house != expected_house:
            raise ValueError(
                f"Placement {item.body!r} in {item.sign} has house {item.house}, expected {expected_house}."
            )
    return tuple(placements), lagna


def _format_sign_degree(longitude: float) -> str:
    # Cap at 29°59′ so values near a sign boundary never round up to 30°00′.
    minutes = min(29 * 60 + 59, round((longitude % 30) * 60))
    deg, mins = divmod(minutes, 60)
    return f"{deg:02d}°{mins:02d}′"


def _jyotish_body_label(body: str, *, compact: bool) -> str:
    if body == "Lagna":
        return "上升 Lagna"
    zh = _JYOTISH_BODY_LABELS.get(body)
    return body if zh is None else (zh if compact else f"{zh} {body}")


def _render_jyotish_cell(
    svg: Element, *, sign_en: str, sign_zh: str, sign_idx: int, col: int, row: int,
    house_num: int, is_lagna: bool, bodies: list[JyotishPlacement], x: int, y: int, cell_w: int, cell_h: int,
) -> None:
    cell = SubElement(svg, "g", _attrs({
        "data-sign": sign_en, "data-sign-index": sign_idx, "data-house": house_num,
        "data-col": col, "data-row": row, "data-lagna": "true" if is_lagna else "false",
    }))
    _rect(cell, x, y, cell_w, cell_h, fill=SURFACE, stroke=AMBER if is_lagna else BORDER, **({"stroke-width": 2} if is_lagna else {}))
    _rect(cell, x, y, cell_w, 40, fill=AMBER_TINT if is_lagna else TEAL_TINT, stroke=AMBER if is_lagna else BORDER)
    if is_lagna:
        _line(cell, x, y + 14, x + 14, y, stroke=AMBER, width=1.8, **{"data-lagna-mark": "diagonal-1"})
        _line(cell, x, y + 22, x + 22, y, stroke=AMBER, width=1.8, **{"data-lagna-mark": "diagonal-2"})
    _text(cell, x + (26 if is_lagna else 12), y + 26, f"{sign_zh} {sign_en}", size=15, color=AMBER if is_lagna else TEAL, **{"font-weight": "bold"})
    _text(
        cell, x + cell_w - 12, y + 25, "第 1 宮 · 上升" if is_lagna else f"第 {house_num} 宮",
        size=13, color=AMBER if is_lagna else MUTED_INK, **{"text-anchor": "end", "font-weight": "bold" if is_lagna else "normal"},
    )

    ordered = sorted(bodies, key=lambda p: 0 if p.body == "Lagna" else 1)
    two_col = len(ordered) >= 5
    chip_w, chip_h, row_step = (152, 30, 36) if two_col else (314, 30, 36)
    for i, placement in enumerate(ordered):
        bx = x + 12 + (i % 2) * 162 if two_col else x + 12
        by = y + 52 + (i // 2 if two_col else i) * row_step
        is_body_lagna = placement.body == "Lagna"
        group = SubElement(cell, "g", _attrs({"data-body": placement.body, "data-sign": placement.sign, "data-house": house_num}))
        _rect(group, bx, by, chip_w, chip_h, fill=AMBER_TINT if is_body_lagna else PAPER, stroke=AMBER if is_body_lagna else BORDER, rx=4)
        _text(
            group, bx + 8, by + 20, _jyotish_body_label(placement.body, compact=two_col and placement.longitude is not None),
            size=13 if two_col else 14, color=AMBER if is_body_lagna else INK, **{"font-weight": "bold" if is_body_lagna else "normal"},
        )
        if placement.longitude is not None:
            _text(
                group, bx + chip_w - 8, by + 20, _format_sign_degree(placement.longitude),
                size=12.5 if two_col else 13.5, color=AMBER if is_body_lagna else MUTED_INK, **{"text-anchor": "end"},
            )


def _render_jyotish_center(
    svg: Element, chart: JyotishChart, lagna: JyotishPlacement, *, div_title: str, div_en: str,
    x: int, y: int, width: int, height: int, nak_lines: list[str], lord_lines: list[str],
    row2_h: int, note_lines: list[str], version_lines: list[str],
) -> None:
    center = SubElement(svg, "g", {"data-section": "center-summary"})
    _rect(center, x, y, width, height, fill=SURFACE, stroke=BORDER)
    mid_x = x + width / 2
    _text(center, mid_x, y + 46, f"{div_title}（{div_en}）", size=26, color=TEAL, **{"text-anchor": "middle", "font-weight": "bold"})
    _text(center, mid_x, y + 74, "南印度固定星座方盤 · 整宮制（Whole Sign）", size=14, color=MUTED_INK, **{"text-anchor": "middle"})
    _line(center, x + 28, y + 92, x + width - 28, y + 92, stroke=BORDER)

    pad_x, gap_x = 28, 16
    card_w = (width - 2 * pad_x - gap_x) / 2
    left_x, right_x = x + pad_x, x + pad_x + card_w + gap_x
    row1_y, row1_h = y + 110, 92
    row2_y = row1_y + row1_h + 14
    moon = chart.moon_nakshatra
    lagna_sub = (
        f"{_format_sign_degree(lagna.longitude)}（恆星黃經 {lagna.longitude:.4f}°）"
        if lagna.longitude is not None
        else "整宮制第 1 宮基準"
    )
    for card_key, cx, cy, ch, label, main_lines, sub in (
        ("lagna", left_x, row1_y, row1_h, "上升星座 Lagna", [f"{_JYOTISH_SIGN_ZH[lagna.sign]} {lagna.sign}"], lagna_sub),
        ("ayanamsha", right_x, row1_y, row1_h, "恆星歲差 Ayanamsha", [f"{chart.ayanamsha_degrees:.4f}°"], "Lahiri 恆星黃道"),
        ("nakshatra", left_x, row2_y, row2_h, "月宿 Moon Nakshatra", nak_lines, f"第 {moon.pada} 足 · 第 {moon.index} 宿"),
        ("nakshatra-lord", right_x, row2_y, row2_h, "月宿宿主 Nakshatra Lord", lord_lines, "Vimshottari 起運主星"),
    ):
        card = SubElement(center, "g", {"data-card": card_key})
        _rect(card, cx, cy, card_w, ch, fill=PAPER, stroke=BORDER, rx=4)
        _text(card, cx + 14, cy + 23, label, size=12.5, color=MUTED_INK)
        for i, line in enumerate(main_lines):
            _text(card, cx + 14, cy + 52 + i * 24, line, size=19, color=TEAL, **{"font-weight": "bold"})
        _text(card, cx + 14, cy + 52 + (len(main_lines) - 1) * 24 + 24, sub, size=12.5, color=MUTED_INK)

    info_y = row2_y + row2_h + 24
    for i, line in enumerate(note_lines):
        _text(center, mid_x, info_y + i * 20, line, size=13, color=MUTED_INK, **{"text-anchor": "middle"})
    divider_y = info_y + len(note_lines) * 20 + 6
    _line(center, x + 28, divider_y, x + width - 28, divider_y, stroke=BORDER)
    for i, line in enumerate(version_lines):
        _text(center, mid_x, divider_y + 24 + i * 19, line, size=12, color=MUTED_INK, **{"text-anchor": "middle"})


def render_jyotish_svg(chart: JyotishChart, *, division: str = "d1") -> str:
    """Render a Jyotish divisional chart as a standalone South Indian 4x4 archival SVG."""
    placements, lagna = _validate_jyotish(chart, division)
    div_title, div_en = _JYOTISH_DIVISIONS[division]
    lagna_idx = _JYOTISH_SIGN_INDEX[lagna.sign]

    grouped: dict[str, list[JyotishPlacement]] = {en: [] for en, _, _, _ in _JYOTISH_SIGN_META}
    for item in placements:
        grouped[item.sign].append(item)
    max_rows = max((len(items) if len(items) <= 4 else (len(items) + 1) // 2) for items in grouped.values())
    min_cell_for_bodies = 52 + (max_rows * 36 - 6 if max_rows else 0) + 18

    width, grid_x, cell_w = 1400, 24, 338
    subtitle = f"出生：{_date(chart.birth.resolved_datetime)}　{chart.birth.place.name}　{chart.birth.place.timezone}"
    subtitle_lines = _wrap(subtitle, 140)
    meta_y = 66 + len(subtitle_lines) * 22 + 8
    grid_top = max(126, meta_y + 24)

    moon = chart.moon_nakshatra
    lord_label = f"{_JYOTISH_BODY_LABELS[moon.lord]} {moon.lord}" if moon.lord in _JYOTISH_BODY_LABELS else moon.lord
    nak_lines, lord_lines = _wrap(moon.name, 24), _wrap(lord_label, 24)
    row2_h = max(92, 52 + (max(len(nak_lines), len(lord_lines)) - 1) * 24 + 40)
    note_lines = [
        *_wrap(f"座標：{chart.birth.place.latitude}, {chart.birth.place.longitude}　｜　時區：{chart.birth.place.timezone}", 62),
        *_wrap("左上雙琥珀斜線標記上升星座（第 1 宮），十二宮順時針遞增；僅顯示結構位置。", 62),
    ]
    version_lines = [
        *_wrap(f"計算引擎：{chart.engine_version}　｜　Swiss Ephemeris：{chart.swiss_ephemeris_version}", 68),
        *_wrap(f"星曆修訂：{chart.ephemeris_revision}", 68),
        *_wrap(f"規則版本：{chart.rule_version}　｜　版面版本：{JYOTISH_LAYOUT_VERSION}", 68),
    ]
    center_required_h = 216 + row2_h + 24 + len(note_lines) * 20 + 6 + 24 + max(0, len(version_lines) - 1) * 19 + 24
    cell_h = max(244, min_cell_for_bodies, (center_required_h + 1) // 2)
    height = grid_top + 4 * cell_h + 56

    description = (
        f"印度占星 {div_title}（{div_en}）南印度固定星座方盤；"
        f"上升星座 {_JYOTISH_SIGN_ZH[lagna.sign]}（{lagna.sign}），"
        f"恆星歲差 {chart.ayanamsha_degrees:.4f}°，月宿 {moon.name} 第 {moon.pada} 足。"
    )
    svg = _document(width, height, f"印度占星｜{div_title}（{div_en}）", description)
    for i, part in enumerate(subtitle_lines):
        _text(svg, 24, 66 + i * 22, part, size=16, **{"data-section": "birth-subtitle"})
    _text(svg, 24, meta_y, "時間基準：出生地民用時間換算恆星黃道（Lahiri 歲差）；整宮制（Whole Sign）。", size=15, color=MUTED_INK)

    for sign_idx, (sign_en, sign_zh, col, row) in enumerate(_JYOTISH_SIGN_META):
        _render_jyotish_cell(
            svg, sign_en=sign_en, sign_zh=sign_zh, sign_idx=sign_idx, col=col, row=row,
            house_num=(sign_idx - lagna_idx) % 12 + 1, is_lagna=sign_en == lagna.sign,
            bodies=grouped[sign_en], x=grid_x + col * cell_w, y=grid_top + row * cell_h,
            cell_w=cell_w, cell_h=cell_h,
        )
    _render_jyotish_center(
        svg, chart, lagna, div_title=div_title, div_en=div_en,
        x=grid_x + cell_w, y=grid_top + cell_h, width=2 * cell_w, height=2 * cell_h,
        nak_lines=nak_lines, lord_lines=lord_lines, row2_h=row2_h,
        note_lines=note_lines, version_lines=version_lines,
    )
    _text(svg, 24, height - 26, "依本命計算結果繪製之南印度典藏方盤，僅呈現結構資料，不作吉凶解讀。", size=14, color=MUTED_INK)
    _text(
        svg, width - 24, height - 26, f"規則 {chart.rule_version}　版面 {JYOTISH_LAYOUT_VERSION}",
        size=14, color=MUTED_INK, **{"text-anchor": "end"},
    )
    return tostring(svg, encoding="unicode")
