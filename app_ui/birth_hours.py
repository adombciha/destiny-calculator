"""Collapsed-by-default Streamlit panel for comparing the 13 birth-hour slots."""

from pathlib import Path

import streamlit as st

from destiny_calculator import birth_hours as _birth_hours
from destiny_calculator.birth_hours import BirthHourRow
from destiny_calculator.models import BirthData

EXPANDER_LABEL = "出生時辰對照"
EXPANDER_KEY = "birth_hours_open"
UNAVAILABLE = "無法計算"
NONEXISTENT = "這個時刻不存在"
EMPTY_PALACE = "無主星"
DASH = "—"


def _note(row: BirthHourRow) -> str:
    if row.time_status == "nonexistent":
        return NONEXISTENT
    parts: list[str] = []
    if row.is_current and row.birth is not None:
        parts.append(f"目前（{row.birth.local_datetime:%H:%M}）")
    if row.time_status == "ambiguous":
        if row.is_current:
            occurrence = "二" if row.fold else "一"
            parts.append(f"重複時刻第{occurrence}次")
        else:
            parts.append("重複時刻，採第一次")
    return "；".join(parts)


def _format_ascendant(signs: tuple[str, str] | None) -> str:
    if signs is None:
        return UNAVAILABLE
    start, end = signs
    return start if start == end else f"{start} → {end}"


def table_rows(rows: tuple[BirthHourRow, ...]) -> list[dict[str, str]]:
    """Format comparison rows into display dictionaries for st.dataframe."""
    result: list[dict[str, str]] = []
    for row in rows:
        if row.time_status == "nonexistent":
            result.append(
                {
                    "時段": row.slot.label,
                    "備註": NONEXISTENT,
                    "四柱": DASH,
                    "紫微命宮干支": DASH,
                    "命宮主星": DASH,
                    "五行局": DASH,
                    "河洛先天卦": DASH,
                    "稱骨重量": DASH,
                    "西洋上升星座": DASH,
                }
            )
            continue

        if row.ziwei_major_stars is None:
            major_stars = UNAVAILABLE
        elif row.ziwei_major_stars:
            major_stars = "、".join(row.ziwei_major_stars)
        else:
            major_stars = EMPTY_PALACE

        if row.heluo_hexagram is None:
            heluo_text = UNAVAILABLE
        elif row.heluo_yuan_tang:
            heluo_text = f"{row.heluo_hexagram}（{row.heluo_yuan_tang}）"
        else:
            heluo_text = row.heluo_hexagram

        result.append(
            {
                "時段": row.slot.label,
                "備註": _note(row),
                "四柱": " ".join(row.four_pillars) if row.four_pillars is not None else UNAVAILABLE,
                "紫微命宮干支": row.ziwei_ming_gan_zhi if row.ziwei_ming_gan_zhi is not None else UNAVAILABLE,
                "命宮主星": major_stars,
                "五行局": row.ziwei_five_elements_class if row.ziwei_five_elements_class is not None else UNAVAILABLE,
                "河洛先天卦": heluo_text,
                "稱骨重量": row.chenggu_weight_text if row.chenggu_weight_text is not None else UNAVAILABLE,
                "西洋上升星座": _format_ascendant(row.western_ascendant_signs),
            }
        )
    return result


def render(birth: BirthData, *, ephemeris_path: str | Path | None = None) -> None:
    """Render the birth-hour comparison expander; compute only when expanded."""
    with st.expander(EXPANDER_LABEL, key=EXPANDER_KEY, on_change="rerun") as panel:
        if not panel.open:
            return
        st.caption(
            f"比較日期：{birth.local_datetime.date().isoformat()}（時區 {birth.place.timezone}）。"
            "標記「目前」的列採用實際出生時刻，其餘時段取起點整點；遇夏令時間重複時刻採第一次。"
            "西洋上升星座列出該時段起點至終點的回歸黃道 Placidus 上升星座。"
        )
        rows = _birth_hours.compare_birth_hours(birth, ephemeris_path=ephemeris_path)
        st.dataframe(table_rows(rows), hide_index=True, width="stretch")
        st.caption(
            "這張表只列出各時段的排盤差異，不判斷哪個時辰才對，也不推算或校正出生時間；"
            "遇到節氣交接日，同一時段內的年柱或月柱也可能不同。"
        )
