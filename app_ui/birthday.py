"""Streamlit renderers for the birthday-based chart systems."""

import streamlit as st

from app_ui.classic import download_chart_json


def ninestar(chart, ctx):
    st.caption(f"以立春與十二節的交接時刻切換年月 · 節氣年 {chart.solar_year}")
    year, month = st.columns(2)
    year.metric("本命星", chart.year_star.name, border=True)
    month.metric("月命星", chart.month_star.name, border=True)
    download_chart_json(chart, "ninestar", ctx.query, ctx.years)


def birthday_card(chart, ctx):
    st.caption("依出生地的西元生日計算")
    life, tarot = st.columns(2)
    master = "（主數）" if chart.life_path in (11, 22, 33) else ""
    life.metric("生命靈數", f"{chart.life_path}{master}", border=True)
    tarot.metric("塔羅生日牌", " → ".join(f"{c.number} {c.name}" for c in chart.tarot_cards), border=True)
    st.caption("生命靈數：月、日、年分別化約後相加，保留 11／22／33。塔羅：Mary K. Greer 算法，由人格牌至靈魂牌，22 為 0 號愚者。")
    maha = chart.mahabote
    st.subheader("緬甸 Mahabote", anchor=False)
    st.write(f"緬曆 {maha.burmese_year} 年 · 出生星 **{maha.birth_planet}** · 位於 **{maha.house}** 宮")
    st.dataframe([{"宮": house, "星": planet} for house, planet in maha.chart], hide_index=True)
    st.caption("緬曆新年依 yan9a 演算法，以 atat 日的次日起算；週三正午（含 12:00）後出生以羅睺為出生星。")
    download_chart_json(chart, "birthday_card", ctx.query, ctx.years)


def tzolkin(chart, ctx):
    st.caption("依出生地的西元生日計算，兩種算法並列")
    day, kin = chart.traditional, chart.dreamspell
    traditional, dreamspell = st.columns(2)
    traditional.metric("傳統曆（GMT 584283）", f"{day.tone} {day.sign}", border=True)
    traditional.caption("長紀曆 " + ".".join(map(str, day.long_count)) + f" · Haab {day.haab_day} {day.haab_month}")
    dreamspell.metric("Dreamspell", f"Kin {kin.kin}", border=True)
    dreamspell.caption(f"{kin.tone_name}調性（{kin.tone}）· {kin.seal} · 2/29 不計入，該日出生沿用 2/28")
    download_chart_json(chart, "tzolkin", ctx.query, ctx.years)


def chenggu(chart, ctx):
    st.caption("需出生時辰 · 依出生地民用時間換算農曆，農曆正月初一換年，23:00 後算次日子時")
    st.metric("骨重", chart.weight_text, border=True)
    leap = "閏" if chart.leap_month else ""
    st.write(
        f"{chart.year_gan_zhi}年 {leap}{chart.lunar_month}月 {chart.lunar_day}日 {chart.hour_branch}時"
        + (f"（閏月依 {chart.weighted_month} 月稱重）" if chart.leap_month else "")
    )
    download_chart_json(chart, "chenggu", ctx.query, ctx.years)


def xiuyao(chart, ctx):
    st.caption("依出生地的西元生日換算中國農曆；閏月沿用同號月的朔日宿。日本舊曆偶有一日之差。")
    leap = "閏" if chart.leap_month else ""
    st.metric("本命宿", chart.mansion + "宿", f"農曆 {leap}{chart.lunar_month} 月 {chart.lunar_day} 日", delta_color="off", border=True)
    with st.expander("三九秘法：二十七宿關係"):
        st.dataframe([{"宿": m, "關係": r} for m, r in chart.relations], hide_index=True)
    download_chart_json(chart, "xiuyao", ctx.query, ctx.years)
