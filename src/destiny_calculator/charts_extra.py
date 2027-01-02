"""Standalone archival SVG renderers for additional destiny chart systems."""

from datetime import datetime
import re
from xml.etree.ElementTree import Element, SubElement, tostring

from .heluo import HeluoChart, HeluoHexagram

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
_PILLAR_META = (("year", "年柱"), ("month", "月柱"), ("day", "日柱"), ("hour", "時柱"))
_YANG_LINE_NAMES = ("初九", "九二", "九三", "九四", "九五", "上九")
_YIN_LINE_NAMES = ("初六", "六二", "六三", "六四", "六五", "上六")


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
