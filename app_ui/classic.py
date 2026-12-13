"""Streamlit renderers for the six birth-hour chart systems."""

from base64 import b64encode
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import partial
from html import escape

import streamlit as st

# Look renderers up at call time: this module stays cached across Streamlit reruns,
# so names bound at import would ignore patches applied to the package.
import destiny_calculator as dc
from destiny_calculator.charts import ziwei_transformation_rows
from destiny_calculator.timing import timing_window
from destiny_calculator.western import SIGNS, WesternChart, format_zodiac
from destiny_calculator.ziwei import _browse_months, _browse_years


TIMING_LEVELS = {
    "annual_profections": ("年度小限",),
    "firdaria": ("法達大限", "法達小限"),
    "releasing_fortune": ("黃道分期 · 福點", "黃道次期 · 福點"),
    "releasing_spirit": ("黃道分期 · 精神點", "黃道次期 · 精神點"),
    "vimshottari": ("印度大運", "印度次運", "印度細運"),
    "qizheng": ("七政大限", "七政小限／行度"),
    "heluo": ("河洛大運", "河洛流年"),
}
JYOTISH_NAMES = dict(zip(
    ("Lagna", "Sun", "Moon", "Mars", "Mercury", "Jupiter", "Venus", "Saturn", "Rahu", "Ketu"),
    ("上升", "太陽", "月亮", "火星", "水星", "木星", "金星", "土星", "羅喉", "計都"),
))
JYOTISH_SIGNS = dict(zip(
    ("Aries", "Taurus", "Gemini", "Cancer", "Leo", "Virgo", "Libra", "Scorpio", "Sagittarius", "Capricorn", "Aquarius", "Pisces"),
    SIGNS,
))
MODES = {
    "本命": ("natal",),
    "大限": ("natal", "decadal"),
    "流年": ("natal", "yearly"),
    "流月": ("natal", "yearly", "monthly"),
}


@dataclass(frozen=True, slots=True)
class RenderContext:
    """Per-run values shared by every chart tab."""

    query: datetime
    years: tuple[int, int]
    navigation: Callable[[object, str], None]
    timing: object | None = None
    timing_error: str | None = None


def format_time(value: datetime) -> str:
    return value.isoformat(sep=" ", timespec="seconds")


def _chart_preview(chart, renderer, name, alt, *, json_years=None, json_query=None, **options):
    svg = None
    try:
        svg = renderer(chart, **options)
    except ValueError as error:
        st.warning(f"命盤圖無法繪製。仍可查看完整資料與下載 JSON。原因：{error}")
    if svg is not None:
        st.image(svg, width="stretch", alt=alt)
        with st.expander("查看原尺寸命盤"):
            label = escape(alt, quote=True)
            encoded = b64encode(svg.encode("utf-8")).decode("ascii")
            st.html(
                f'<div role="region" aria-label="{label}" tabindex="0" '
                'style="max-height:70vh;overflow:auto">'
                f'<img alt="{label}" src="data:image/svg+xml;base64,{encoded}" '
                'style="display:block;max-width:none"></div>'
            )
    suffix = "natal" if isinstance(chart, WesternChart) else chart.query_datetime.date().isoformat()
    with st.container(horizontal=True):
        if svg is not None:
            st.download_button(
                "下載此盤 SVG",
                svg,
                file_name=f"{name}-{suffix}.svg",
                mime="image/svg+xml",
                key=name + "_svg",
                on_click="ignore",
            )
        st.download_button(
            "下載此盤完整 JSON",
            dc.export_chart_json(chart)
            if json_years is None
            else partial(
                dc.export_chart_json, chart, ziwei_years=json_years, bazi_years=json_years,
                query_datetime=json_query, timing_years=json_years if json_query is not None else None,
            ),
            file_name=f"{name}-{suffix}.json",
            mime="application/json",
            key=name + "_json",
            on_click="ignore",
        )


def format_bazi_relation(relation) -> str:
    """Format a single BaZi pillar relation as one line without interpretation."""
    participants = " — ".join(
        f"{position}{character}"
        for position, character in zip(relation.positions, relation.characters, strict=True)
    )
    return f"{participants}：{relation.kind}"


def bazi_relation_sections(chart) -> tuple[tuple[str, tuple[str, ...]], ...]:
    """Collect formatted relation lines for natal pillars and active timing periods."""
    groups = [("本命四柱", chart.relations)]
    if chart.current_luck is not None:
        groups.append((f"大運（{chart.current_luck.pillar.gan_zhi}）", chart.current_luck.relations))
    groups.append((f"流年（{chart.flow_year.pillar.gan_zhi}）", chart.flow_year.relations))
    groups.append((f"流月（{chart.flow_month.pillar.gan_zhi}）", chart.flow_month.relations))
    return tuple(
        (title, tuple(format_bazi_relation(relation) for relation in relations))
        for title, relations in groups
        if relations
    )


def _render_bazi_relations(chart) -> None:
    st.subheader("合沖刑害", anchor=False)
    sections = bazi_relation_sections(chart)
    if not sections:
        st.caption("無偵測到合沖刑害關係。")
        return
    for title, lines in sections:
        st.write(f"**{title}**")
        for line in lines:
            st.write(line)


def bazi(chart, ctx):
    pillars = (("年柱", chart.year), ("月柱", chart.month), ("日柱", chart.day), ("時柱", chart.hour))
    with st.container(horizontal=True):
        for label, pillar in pillars:
            st.metric(label, pillar.gan_zhi, border=True, width=112)
    current = chart.current_luck
    if current is not None:
        st.write(f"**當前大運**　{current.pillar.gan_zhi} · {current.pillar.stem_ten_god}")
    else:
        st.write("**當前大運**　此查詢時刻無適用大運")
    ctx.navigation(chart, "bazi")
    st.caption(
        f"節氣流年 {chart.flow_year.pillar.gan_zhi}：{format_time(chart.flow_year.starts_at)} 至 {format_time(chart.flow_year.ends_at)}（不含）"
    )
    st.caption(
        f"節氣流月 {chart.flow_month.pillar.gan_zhi}：{format_time(chart.flow_month.starts_at)} 至 {format_time(chart.flow_month.ends_at)}（不含）"
    )
    _chart_preview(
        chart, dc.render_bazi_svg, "bazi", "八字四柱、大運及節氣流年流月命盤", json_years=ctx.years,
    )
    _render_bazi_relations(chart)
    with st.expander("四柱與大運完整資料"):
        st.subheader("四柱", anchor=False)
        st.dataframe(
            [
                {
                    "柱": label,
                    "干支": p.gan_zhi,
                    "天干十神": p.stem_ten_god,
                    "五行（干／支）": "／".join(p.elements),
                    "藏干": "、".join(p.hidden_stems),
                    "藏干十神": "、".join(p.hidden_ten_gods),
                }
                for label, p in pillars
            ],
            hide_index=True,
        )
        st.subheader("大運", anchor=False)
        st.dataframe(
            [
                {
                    "大運": p.pillar.gan_zhi,
                    "十神": p.pillar.stem_ten_god,
                    "開始": format_time(p.starts_at),
                    "結束（不含）": format_time(p.ends_at),
                    "當前": p == chart.current_luck,
                }
                for p in chart.luck_periods
            ],
            hide_index=True,
        )


def _ziwei_browser(chart, years):
    with st.expander("紫微多年流年流月瀏覽", key="ziwei_browse_open", on_change="rerun") as panel:
        if not panel.open:
            return
        state = st.session_state
        anchor = state.get("ziwei_browse_anchor") or chart
        state["ziwei_browse_anchor"] = anchor
        st.caption(f"瀏覽基準 {format_time(anchor.query_datetime)}。下載範圍以畫面目前的查詢時間起算。")
        year_ranges = {year: (start, end) for year, start, end in _browse_years(anchor, years)}
        if not year_ranges:
            st.info("這個範圍沒有可瀏覽的農曆期間。")
            return
        if state.get("ziwei_browse_year") not in year_ranges:
            state.pop("ziwei_browse_year", None)
        current = chart.query_datetime.astimezone(UTC)
        default_year = next(
            (
                year for year, (start, end) in year_ranges.items()
                if start.astimezone(UTC) <= current < end.astimezone(UTC)
            ),
            min(year_ranges),
        )
        year = st.number_input(
            "農曆年",
            min_value=min(year_ranges),
            max_value=max(year_ranges),
            value=default_year,
            key="ziwei_browse_year",
            on_change=state.pop,
            args=("ziwei_browse_period", None),
        )
        periods = {"流年": year_ranges[year]}
        periods.update({label: (start, end) for label, start, end in _browse_months(*year_ranges[year])})
        if state.get("ziwei_browse_period") not in periods:
            state.pop("ziwei_browse_period", None)
        selected = st.radio("流年或農曆月", tuple(periods), horizontal=True, key="ziwei_browse_period")
        start, end = periods[selected]
        if years == (0, 0):
            st.caption(f"當期查詢 {format_time(anchor.query_datetime)}")
            query = anchor.query_datetime
        else:
            st.caption(f"有效期間 {format_time(start)} 至 {format_time(end)}（不含）")
            query = chart.query_datetime if start.astimezone(UTC) <= current < end.astimezone(UTC) else start
        if st.button("查看命盤", key="ziwei_browse_view"):
            mode = "流年" if selected == "流年" else "流月"
            # Apply the selection before the next run creates the query widgets.
            state["ziwei_browse_request"] = (chart.birth, query, mode)
            st.rerun()


def ziwei(chart, ctx):
    ctx.navigation(chart, "ziwei")
    _ziwei_browser(chart, ctx.years)
    columns = st.columns((3, 2))
    st.session_state.setdefault("ziwei_mode", "流月")
    mode = columns[0].radio("命盤層次", list(MODES), horizontal=True, key="ziwei_mode")
    extra = columns[1].checkbox("同時顯示大限", key="show_decadal", disabled=mode == "大限")
    layers = MODES[mode]
    if extra and "decadal" not in layers:
        layers = ("natal", "decadal", *layers[1:])
    st.caption(
        f"農曆流年 {chart.flow_year.gan_zhi}：{format_time(chart.flow_year.starts_at)} 至 {format_time(chart.flow_year.ends_at)}（不含）"
    )
    st.caption(
        f"農曆流月 {chart.flow_month.gan_zhi}：{format_time(chart.flow_month.starts_at)} 至 {format_time(chart.flow_month.ends_at)}（不含）"
    )
    st.caption(f"查詢農曆日期：{chart.query_lunar_date}。閏月前後段分開查詢。")
    with st.expander("四化總表（文字）"):
        st.table(
            [
                dict(zip(("層次", "祿", "權", "科", "忌"), (label, *stars)))
                for label, stars in ziwei_transformation_rows(chart)
            ]
        )
    _chart_preview(
        chart,
        dc.render_ziwei_svg,
        "ziwei-" + MODES[mode][-1],
        "紫微十二宮：" + "、".join(
            label for label, mode_layers in MODES.items() if mode_layers[-1] in layers
        ),
        json_years=ctx.years,
        layers=layers,
    )
    with st.expander("十二宮完整資料"):

        def stars(values):
            return "、".join(
                s.name
                + (f"（{s.brightness}）" if s.brightness else "")
                + ("化" + s.mutagen if s.mutagen else "")
                for s in values
            )

        st.subheader("本命十二宮", anchor=False)
        st.dataframe(
            [
                {
                    "本命宮": p.name,
                    "干支": p.gan_zhi,
                    "身宮": p.is_body_palace,
                    "主星": stars(p.major_stars),
                    "輔星": stars(p.minor_stars),
                    "雜曜": stars(p.adjective_stars),
                    "大限虛歲": f"{p.decadal_age_range[0]}–{p.decadal_age_range[1]}",
                    "流年虛歲": ", ".join(map(str, p.yearly_ages)),
                    "小限虛歲": ", ".join(map(str, p.ages)),
                    "長生": p.changsheng_12,
                    "博士": p.boshi_12,
                    "將前": p.jiangqian_12,
                    "歲前": p.suiqian_12,
                }
                for p in chart.palaces
            ],
            hide_index=True,
        )
        for label, cycle in (
            ("大限／童限", chart.current_luck),
            ("流年", chart.flow_year),
            ("流月", chart.flow_month),
        ):
            st.subheader(f"{label} {cycle.gan_zhi}", anchor=False)
            st.caption("四化：" + "、".join(s + "化" + kind for s, kind in zip(cycle.mutagens, "祿權科忌")))
            st.dataframe(
                [
                    {
                        "本命宮": p.name,
                        "此層宮名": cycle.palace_names[p.index],
                        "運限星曜": stars(cycle.stars[p.index]),
                    }
                    for p in chart.palaces
                ],
                hide_index=True,
            )


def western(chart, ctx):
    st.caption("本命盤以出生瞬間計算，時間主星依目前查詢日期顯示。")
    alt = "西洋本命圓盤，含十天體及主要相位"
    if chart.house_status != "ok":
        st.warning("此地點與時刻的 Placidus 宮位不可用。仍可查看天體與相位。")
    else:
        alt = "西洋本命圓盤，含十天體、Placidus 宮位及主要相位"
        columns = st.columns(2)
        columns[0].metric("上升 ASC", format_zodiac(chart.ascendant))
        columns[1].metric("天頂 MC", format_zodiac(chart.midheaven))
    _chart_preview(chart, dc.render_western_svg, "western", alt, json_years=ctx.years, json_query=ctx.query)
    with st.expander("天體、相位與宮位資料" if chart.house_cusps else "天體與相位資料"):
        st.subheader("天體", anchor=False)
        st.dataframe(
            [
                {
                    "天體": p.name,
                    "星座位置": format_zodiac(p.longitude),
                    "黃經": p.longitude,
                    "黃緯": p.latitude,
                    "距離 AU": p.distance_au,
                    "黃經速度（度／日）": p.longitude_speed,
                    "逆行": p.retrograde,
                    "宮號": p.house,
                }
                for p in chart.planets
            ],
            hide_index=True,
        )
        names = {p.code: p.name for p in chart.planets}
        st.subheader("相位", anchor=False)
        st.dataframe(
            [
                {
                    "天體一": names[a.first],
                    "天體二": names[a.second],
                    "相位": a.name,
                    "實際夾角": a.separation,
                    "容許度差": a.orb,
                }
                for a in chart.aspects
            ],
            hide_index=True,
        )
        if chart.house_cusps:
            st.subheader("宮頭", anchor=False)
            st.dataframe(
                [
                    {"宮號": i + 1, "宮頭": format_zodiac(c), "黃經": c}
                    for i, c in enumerate(chart.house_cusps)
                ],
                hide_index=True,
            )
        st.caption(
            f"固定星曆來源：{chart.ephemeris_revision}；Swiss Ephemeris {chart.swiss_ephemeris_version}。"
        )
    st.subheader("時間主星", anchor=False)
    if ctx.timing_error is not None:
        st.warning("時間主星無法計算。原因：" + ctx.timing_error)
    elif ctx.timing is not None:
        timing = ctx.timing
        st.write("日生盤" if timing.sect == "day" else "夜生盤")
        if timing.lot_of_fortune is not None:
            st.write(
                f"福點 {format_zodiac(timing.lot_of_fortune)} · 精神點 {format_zodiac(timing.lot_of_spirit)}"
            )
        else:
            st.caption("此位置無可用上升點，可查看法達星限。")
        timing_panel(timing.periods, ctx.query, ctx.years)


def timing_label(period):
    if period.method == "vimshottari":
        return "／".join(JYOTISH_NAMES[name] for name in period.lords)
    return period.label


def timing_stamp(instant, query):
    return instant.astimezone(query.tzinfo).isoformat(sep=" ")


def _timing_rows(periods, query):
    return [
        {
            "運限": TIMING_LEVELS[p.method][p.level - 1],
            "區段": timing_label(p),
            "開始（含）": timing_stamp(p.starts_at, query),
            "結束（不含）": timing_stamp(p.ends_at, query),
        }
        for p in sorted(periods, key=lambda p: (p.starts_at.astimezone(UTC), p.method, p.level))
    ]


def timing_panel(periods, query, years):
    window = timing_window(periods, query, years)
    if window.current:
        st.dataframe(_timing_rows(window.current, query), hide_index=True)
    else:
        st.info("此查詢時間無適用區段。")
    if window.periods and any(years):
        with st.expander("查詢範圍內的完整區段"):
            st.dataframe(_timing_rows(window.periods, query), hide_index=True)


def download_chart_json(chart, name, query, years):
    st.download_button(
        "下載此盤完整 JSON",
        partial(dc.export_chart_json, chart, query_datetime=query, timing_years=years),
        file_name=f"{name}-{query.date().isoformat()}.json",
        mime="application/json",
        key=f"{name}_json",
        on_click="ignore",
    )


def jyotish(chart, ctx):
    moon = chart.moon_nakshatra
    st.caption(f"Lahiri 恆星黃道 · 歲差 {chart.ayanamsha_degrees:.4f}°")
    st.write(f"月宿 **{moon.name}** · 第 {moon.pada} 足 · 宿主 {JYOTISH_NAMES[moon.lord]}")
    for tab, placements in zip(st.tabs(("D1 本命", "D9 九分盤", "D10 十分盤")), (chart.d1, chart.d9, chart.d10)):
        with tab:
            st.dataframe([
                {
                    "星曜": JYOTISH_NAMES[p.body], "星座": JYOTISH_SIGNS[p.sign], "宮位": p.house,
                    **({"恆星黃經": round(p.longitude, 6)} if p.longitude is not None else {}),
                }
                for p in placements
            ], hide_index=True)
    st.subheader("Vimshottari 運限", anchor=False)
    timing_panel(chart.periods, ctx.query, ctx.years)
    download_chart_json(chart, "jyotish", ctx.query, ctx.years)


def qizheng(chart, ctx):
    st.write(f"命宮 **{chart.ming_palace}** · 命度 **{chart.ming_mansion}{chart.ming_mansion_degree:.2f}°**")
    st.dataframe([
        {
            "曜": p.name, "黃經": round(p.longitude, 6), "宮": p.palace,
            "宮度": round(p.palace_degree, 4), "宿": p.mansion, "宿度": round(p.mansion_degree, 4),
        }
        for p in chart.luminaries
    ], hide_index=True)
    with st.expander("十干化曜"):
        st.caption(f"生年 {chart.birth_year_ganzhi}")
        st.table([{"化曜": p.name, "星曜": p.luminary_name} for p in chart.transformations])
    st.subheader("大限、小限與逐年行度", anchor=False)
    timing_panel(chart.periods, ctx.query, ctx.years)
    download_chart_json(chart, "qizheng", ctx.query, ctx.years)


def heluo(chart, ctx):
    st.caption("四柱 " + "　".join(p.gan_zhi for p in chart.four_pillars))
    st.write(f"天數 {chart.heaven_number} · 地數 {chart.earth_number}")
    for col, title, hexagram in zip(st.columns(2), ("先天卦", "後天卦"), (chart.earlier_heaven, chart.later_heaven)):
        col.metric(title, hexagram.name, f"元堂 {hexagram.line_name}", delta_color="off")
    st.subheader("大運爻與流年卦", anchor=False)
    timing_panel(chart.periods, ctx.query, ctx.years)
    download_chart_json(chart, "heluo", ctx.query, ctx.years)
