"""Streamlit renderers for the birthday-based chart systems."""

import streamlit as st

from app_ui.classic import download_chart_json
from app_ui.theme import render_cards, render_plate_header


def ninestar(chart, ctx):
    st.caption(f"以立春與十二節的交接時刻切換年月 · 節氣年 {chart.solar_year}")
    render_cards(
        [
            {
                "label": "本命星",
                "value": chart.year_star.name,
                "badge": f"節氣年 {chart.solar_year}",
                "badge_variant": "primary",
                "highlight": True,
            },
            {
                "label": "月命星",
                "value": chart.month_star.name,
                "badge": "十二節交接",
            },
        ],
        columns="2",
    )
    download_chart_json(chart, "ninestar", ctx.query, ctx.years)


def birthday_card(chart, ctx):
    st.caption("依出生地的西元生日計算，僅輸出排盤結果，不附解讀文字。")
    master = "主數" if chart.life_path in (11, 22, 33) else ""
    maha = chart.mahabote
    render_cards(
        [
            {
                "label": "生命靈數",
                "value": f"{chart.life_path}{'（主數）' if master else ''}",
                "badge": master or "Decoz 化約法",
                "badge_variant": "primary" if master else "neutral",
                "highlight": True,
                "meta": "月、日、年分別化約後相加，保留 11／22／33",
            },
            {
                "label": "塔羅生日牌",
                "value": " → ".join(f"{c.number} {c.name}" for c in chart.tarot_cards),
                "badge": "Mary K. Greer",
                "meta": "由人格牌至靈魂牌，22 為 0 號愚者",
            },
            {
                "label": "緬甸 Mahabote",
                "value": f"{maha.birth_planet} · {maha.house}宮",
                "badge": f"緬曆 {maha.burmese_year} 年",
                "badge_variant": "accent",
                "meta": "週三正午（含 12:00）後出生以羅睺為出生星",
            },
        ],
        columns="3",
    )
    with st.container(border=True):
        render_plate_header("緬甸 Mahabote 宮星對照", f"緬曆 {maha.burmese_year} 年 · 出生星 {maha.birth_planet}（{maha.house}宮）")
        st.dataframe([{"宮": house, "星": planet} for house, planet in maha.chart], hide_index=True, width="stretch")
        st.caption("緬曆新年依 yan9a 演算法，以 atat 日的次日起算；週三正午（含 12:00）後出生以羅睺為出生星。")
    download_chart_json(chart, "birthday_card", ctx.query, ctx.years)


def tzolkin(chart, ctx):
    st.caption("依出生地的西元生日計算，兩種算法並列對照。")
    day, kin = chart.traditional, chart.dreamspell
    render_cards(
        [
            {
                "label": "傳統曆（GMT 584283）",
                "value": f"{day.tone} {day.sign}",
                "badge": "古典卓爾金曆",
                "badge_variant": "primary",
                "highlight": True,
                "meta": "長紀曆 " + ".".join(map(str, day.long_count)) + f" · Haab {day.haab_day} {day.haab_month}",
            },
            {
                "label": "Dreamspell",
                "value": f"Kin {kin.kin}",
                "badge": f"{kin.tone_name}調性（{kin.tone}）",
                "badge_variant": "accent",
                "meta": f"{kin.seal} · 2/29 不計入，該日出生沿用 2/28",
            },
        ],
        columns="2",
    )
    download_chart_json(chart, "tzolkin", ctx.query, ctx.years)


def chenggu(chart, ctx):
    st.caption("需出生時辰 · 依出生地民用時間換算農曆，農曆正月初一換年，23:00 後算次日子時。")
    leap = "閏" if chart.leap_month else ""
    lunar_date = f"{chart.year_gan_zhi}年 {leap}{chart.lunar_month}月 {chart.lunar_day}日 {chart.hour_branch}時"
    leap_note = f"閏月依 {chart.weighted_month} 月稱重" if chart.leap_month else "依農曆正月初一換年"
    render_cards(
        [
            {
                "label": "稱骨骨重",
                "value": chart.weight_text,
                "badge": f"{chart.hour_branch}時",
                "badge_variant": "primary",
                "highlight": True,
                "meta": "依多數來源讀法計算骨重，不附歌訣詮釋",
            },
            {
                "label": "換算農曆時辰",
                "value": lunar_date,
                "badge": "閏月調整" if chart.leap_month else "民用時間",
                "meta": leap_note,
            },
        ],
        columns="2",
    )
    download_chart_json(chart, "chenggu", ctx.query, ctx.years)


def xiuyao(chart, ctx):
    st.caption("依出生地的西元生日換算中國農曆；閏月沿用同號月的朔日宿。日本舊曆偶有一日之差。")
    leap = "閏" if chart.leap_month else ""
    render_cards(
        [
            {
                "label": "本命宿",
                "value": chart.mansion + "宿",
                "badge": "二十七宿",
                "badge_variant": "primary",
                "highlight": True,
                "meta": "《宿曜經》二十七宿系統（不含牛宿）",
            },
            {
                "label": "換算農曆日期",
                "value": f"農曆 {leap}{chart.lunar_month} 月 {chart.lunar_day} 日",
                "badge": "閏月沿用同號月" if chart.leap_month else "中國農曆",
                "meta": "各月朔日宿加日數推算本命宿",
            },
        ],
        columns="2",
    )
    with st.expander("三九秘法：二十七宿關係"):
        st.dataframe([{"宿": m, "關係": r} for m, r in chart.relations], hide_index=True, width="stretch")
    download_chart_json(chart, "xiuyao", ctx.query, ctx.years)
