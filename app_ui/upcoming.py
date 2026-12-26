"""Upcoming timing transitions section for the timeline tab."""

from collections.abc import Callable, Iterable, Mapping
from datetime import datetime

import streamlit as st

from app_ui.classic import format_time, timing_label
from app_ui.theme import render_plate_header
from destiny_calculator.ics import export_transitions_ics, transition_change_text
from destiny_calculator.systems import TIMING_LEVELS, TIMING_SYSTEMS
from destiny_calculator.timing import TimingPeriod, TimingTransition, upcoming_transitions


YEAR_OPTIONS = (1, 3, 10)
DEFAULT_YEARS = 1
YEARS_KEY = "upcoming_years"
MINOR_KEY = "upcoming_include_minor"
SYSTEM_KEY_PREFIX = "upcoming_sys_"
ICS_DOWNLOAD_KEY = "upcoming_ics"

_COL_WIDTHS = (1.8, 1.3, 2.8, 0.8, 0.7)


def selected_years(state: Mapping) -> int:
    value = state.get(YEARS_KEY, DEFAULT_YEARS)
    return value if type(value) is int and value in YEAR_OPTIONS else DEFAULT_YEARS


def available_systems(
    periods: Iterable[TimingPeriod], system_labels: Mapping[str, str]
) -> tuple[str, ...]:
    present = {TIMING_SYSTEMS[p.method] for p in periods if p.method in TIMING_SYSTEMS}
    return tuple(name for name in system_labels if name in present)


def change_text(transition: TimingTransition) -> str:
    return transition_change_text(transition, label_for=timing_label)


def render(
    periods: Iterable[TimingPeriod],
    query: datetime,
    system_labels: Mapping[str, str],
    on_view: Callable[[datetime], None],
) -> None:
    """Render the upcoming timing transitions list with filters and per-row jump buttons."""
    state = st.session_state
    state.setdefault(YEARS_KEY, DEFAULT_YEARS)
    state.setdefault(MINOR_KEY, False)

    with st.container(border=True):
        render_plate_header("接下來的換運日期", f"基準：{format_time(query)}")
        range_col, minor_col = st.columns((1.6, 1), vertical_alignment="center")
        years = range_col.radio(
            "查詢範圍",
            YEAR_OPTIONS,
            format_func=lambda y: f"未來 {y} 年",
            horizontal=True,
            key=YEARS_KEY,
        )
        include_minor = minor_col.checkbox("包含流年、次運等較短期間", key=MINOR_KEY)

        systems = available_systems(periods, system_labels)
        if not systems:
            st.info("目前沒有可用的運限資料。")
            return

        cols = st.columns(len(systems))
        chosen: set[str] = set()
        for col, name in zip(cols, systems):
            key = f"{SYSTEM_KEY_PREFIX}{name}"
            state.setdefault(key, True)
            if col.checkbox(system_labels[name], key=key):
                chosen.add(name)

        st.caption("預設只列大運／主層交接；勾選較短期間會一併列出流年、次運與細運。僅整理既有期間，不加解讀。")
        if not chosen:
            st.info("請至少勾選一個系統。")
            return

        methods = {m for m, s in TIMING_SYSTEMS.items() if s in chosen}
        result = upcoming_transitions(
            periods,
            query,
            years,
            methods=methods,
            max_level=None if include_minor else 1,
            method_order=tuple(TIMING_LEVELS),
        )

        if result.transitions:
            dl_col, note_col = st.columns((1.2, 2.8), vertical_alignment="center")
            dl_col.download_button(
                "下載行事曆檔（.ics）",
                export_transitions_ics(result.transitions, label_for=timing_label),
                file_name=f"destiny-upcoming-{query.date().isoformat()}-{years}y.ics",
                mime="text/calendar; charset=utf-8",
                key=ICS_DOWNLOAD_KEY,
                on_click="ignore",
                width="stretch",
            )
            note_col.caption(
                f"共 {len(result.transitions)} 筆，與下方清單相同，標題僅含系統與區段名稱、不含出生資料。"
                "提醒：匯入 Google、Apple 等雲端行事曆後，內容將由該服務保管。"
            )
            header = st.columns(_COL_WIDTHS)
            for col, title in zip(header, ("日期時間", "系統", "區段變化", "距離查詢日", "操作")):
                col.caption(title)
            for idx, item in enumerate(result.transitions):
                row = st.columns(_COL_WIDTHS, vertical_alignment="center")
                row[0].text(format_time(item.starts_at))
                row[1].text(TIMING_LEVELS[item.method][item.level - 1])
                row[2].text(change_text(item))
                row[3].text(f"{item.days_away} 天")
                row[4].button(
                    "查看",
                    key=f"upcoming_view_{idx}",
                    on_click=on_view,
                    args=(item.starts_at,),
                    width="stretch",
                )
        else:
            st.info("這個範圍內沒有換運日期。可放寬查詢範圍，或勾選其他系統與較短期間。")

        if result.truncated:
            st.caption("支援查詢範圍只到 2099-12-31，超過的部分不列出。")
