"""Local Streamlit interface for Chinese and Western natal charts."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from functools import partial
from pathlib import Path
from typing import Literal

import streamlit as st

from app_ui import birthday, classic
from app_ui.classic import TIMING_LEVELS, RenderContext, timing_label, timing_panel, timing_stamp
from app_ui.classic import format_time as _format
from destiny_calculator import (
    AmbiguousTimeError,
    BaziChart,
    BirthData,
    BirthPlace,
    NonexistentTimeError,
    calculate_bazi,
    calculate_birthday_card,
    calculate_chenggu,
    calculate_heluo,
    calculate_jyotish,
    calculate_ninestar,
    calculate_qizheng,
    calculate_tzolkin,
    calculate_ziwei,
    calculate_western,
    calculate_xiuyao,
    export_report_json,
    get_city,
    list_cities,
    resolve_local_time,
)
from destiny_calculator.time_utils import DEFAULT_FLOW_YEARS, MAX_FLOW_YEARS
from destiny_calculator.timing import timing_bounds, timing_window
from destiny_calculator.western_timing import calculate_western_timing


FOLDS = {"自動判定（重複時間需另選）": None, "第一次": 0, "第二次": 1}
EPHEMERIS_PATH = Path(__file__).resolve().parent / "data" / "ephemeris"


@dataclass(frozen=True, slots=True)
class SystemSpec:
    """One chart tab: calculate(birth, query) builds the chart, render(chart, ctx) draws it."""

    name: str
    label: str
    group: Literal["hour", "birthday"]
    calculate: Callable
    render: Callable
    natal_only: bool = True
    timeline: bool = False


def _with_query(calculator):
    return lambda birth, query: calculator(birth, query.replace(tzinfo=None), fold=query.fold)


def _natal(calculator):
    return lambda birth, query: calculator(birth)


def _ephemeris(calculator):
    return _natal(partial(calculator, ephemeris_path=EPHEMERIS_PATH))


SYSTEM_SPECS = (
    SystemSpec("ziwei", "紫微斗數", "hour", _with_query(calculate_ziwei), classic.ziwei, natal_only=False),
    SystemSpec("bazi", "八字", "hour", _with_query(calculate_bazi), classic.bazi, natal_only=False),
    SystemSpec("western", "西洋占星", "hour", _ephemeris(calculate_western), classic.western),
    SystemSpec("jyotish", "印度占星", "hour", _ephemeris(calculate_jyotish), classic.jyotish, timeline=True),
    SystemSpec("qizheng", "七政四餘", "hour", _ephemeris(calculate_qizheng), classic.qizheng, timeline=True),
    SystemSpec("heluo", "河洛理數", "hour", _natal(calculate_heluo), classic.heluo, timeline=True),
    SystemSpec("ninestar", "九星氣學", "birthday", _natal(calculate_ninestar), birthday.ninestar),
    SystemSpec("xiuyao", "宿曜", "birthday", _natal(calculate_xiuyao), birthday.xiuyao),
    SystemSpec("tzolkin", "瑪雅曆", "birthday", _natal(calculate_tzolkin), birthday.tzolkin),
    SystemSpec("birthday_card", "生日小卡", "birthday", _natal(calculate_birthday_card), birthday.birthday_card),
    SystemSpec("chenggu", "稱骨（需時辰）", "birthday", _natal(calculate_chenggu), birthday.chenggu),
)
SYSTEMS = {spec.name: spec.label for spec in SYSTEM_SPECS}
GROUPS = {"hour": "命盤（需時辰）", "birthday": "生日系統"}


def calculate_results(birth, query, *, natal_charts=None):
    charts, errors = {}, {}
    for spec in SYSTEM_SPECS:
        try:
            if spec.natal_only and natal_charts and spec.name in natal_charts:
                charts[spec.name] = natal_charts[spec.name]
            else:
                charts[spec.name] = spec.calculate(birth, query)
        except ValueError as error:
            errors[spec.name] = str(error)
    return charts, errors


def adjacent_month_query(chart, direction):
    if direction not in (-1, 1):
        raise ValueError("direction must be -1 or 1.")
    birth = chart.birth
    period = chart.flow_month
    calculator = calculate_bazi if isinstance(chart, BaziChart) else calculate_ziwei
    if direction < 0 and period.starts_at.astimezone(UTC) <= birth.utc_datetime:
        return None
    target = (
        period.ends_at.astimezone(UTC)
        if direction > 0
        else period.starts_at.astimezone(UTC) - timedelta(seconds=1)
    )
    try:
        local = target.astimezone(birth.resolved_datetime.tzinfo)
        probe = calculator(birth, local.replace(tzinfo=None), fold=local.fold)
        target = max(probe.flow_month.starts_at.astimezone(UTC), birth.utc_datetime)
        local = target.astimezone(birth.resolved_datetime.tzinfo)
        return birth.resolve_query_time(local.replace(tzinfo=None), fold=local.fold)
    except ValueError:
        return None


def _reset_ziwei_browse(chart):
    st.session_state["ziwei_browse_anchor"] = chart
    st.session_state.pop("ziwei_browse_year", None)
    st.session_state.pop("ziwei_browse_period", None)


def _set_query(birth, query=None, *, ziwei_mode=None):
    try:
        resolved = birth.resolve_query_time() if query is None else query
        previous = st.session_state.get("report")
        charts, errors = calculate_results(
            birth, resolved, natal_charts=previous[2] if previous and previous[0] == birth else None
        )
        if ziwei_mode is not None and "ziwei" not in charts:
            raise ValueError(errors["ziwei"])
        if not charts and errors:
            raise ValueError("；".join(f"{SYSTEMS[name]}：{error}" for name, error in errors.items()))
        st.session_state["report"] = (birth, resolved, charts, errors)
        st.session_state["query_date"] = resolved.date()
        st.session_state["query_time"] = resolved.timetz().replace(tzinfo=None)
        st.session_state["query_fold"] = "第二次" if resolved.fold else "第一次"
        st.session_state["use_now"] = query is None
        if query is None:
            _reset_ziwei_browse(charts.get("ziwei"))
        if ziwei_mode is not None:
            st.session_state["ziwei_mode"] = ziwei_mode
        st.session_state.pop("navigation_error", None)
    except ValueError as error:
        st.session_state["navigation_error"] = str(error)


def _clear():
    st.session_state.clear()


def _input_error(error, local, place):
    if isinstance(error, AmbiguousTimeError):
        choices = [resolve_local_time(local, place.timezone, fold) for fold in (0, 1)]
        return "此當地時間因時區調整而出現兩次，請選第一次或第二次。" + "；".join(
            f"{'第一次' if i == 0 else '第二次'}：{_format(value)}，UTC {_format(value.astimezone(UTC))}"
            for i, value in enumerate(choices)
        )
    if isinstance(error, NonexistentTimeError):
        return "此當地時間因時區或夏令時間調整而不存在，請重新確認鐘錶時間。"
    return "請檢查日期、時間、座標與 IANA 時區；查詢不可早於出生。詳細原因：" + str(error)


def _keep_draft(defaults, visible):
    # Streamlit discards widget state when the widget is omitted from a run.
    state = st.session_state
    for key, default in defaults.items():
        saved_key = "draft_" + key
        if key in state:
            state[saved_key] = state[key]
        if visible:
            state.setdefault(key, state.get(saved_key, default))


def _birth_form():
    defaults = {
        "city": "臺北",
        "birth_date": date(2000, 8, 16),
        "birth_time": time(4),
        "gender": "女",
        "birth_fold": next(iter(FOLDS)),
        "use_now": True,
        "query_fold": next(iter(FOLDS)),
    }
    for key, value in defaults.items():
        st.session_state.setdefault(key, value)
    error_at, message, repeated = st.session_state.get("input_error", (None, "", False))

    st.subheader("出生資料")
    st.caption("初始值為公開示範資料。出生時間採當地鐘錶時間，填至分鐘。")
    city = st.selectbox("出生地", [c.name for c in list_cities()] + ["手動地點"], key="city")
    manual = city == "手動地點"
    _keep_draft(
        {"place_name": "手動地點", "timezone": "Asia/Taipei", "latitude": 25.05306, "longitude": 121.52639},
        manual,
    )
    if manual:
        place, zone = st.columns(2)
        place.text_input("地點名稱", max_chars=100, key="place_name")
        zone.text_input("IANA 時區", max_chars=100, key="timezone")
        north, east = st.columns(2)
        north.number_input("緯度（北正南負）", -90.0, 90.0, format="%.6f", key="latitude")
        east.number_input("經度（東正西負）", -180.0, 180.0, format="%.6f", key="longitude")
        if error_at == "地點":
            st.error(message)

    birth_day, birth_clock, gender = st.columns(3)
    birth_day.date_input(
        "出生日期（西元）",
        min_value=date(1900, 1, 1),
        max_value=date(2099, 12, 31),
        key="birth_date",
    )
    birth_clock.time_input("出生時間", step=60, key="birth_time")
    gender.selectbox("傳統排運性別", ["女", "男"], key="gender")
    if error_at == "出生時間" and not repeated:
        st.error(message)

    st.subheader("查詢時間")
    use_now = st.checkbox("使用目前時間查詢", key="use_now")
    _keep_draft({"query_date": date.today(), "query_time": time(12)}, not use_now)
    if use_now:
        st.caption("排盤時以出生地的目前時間查詢。取消勾選可指定時間。")
    else:
        query_day, query_clock = st.columns(2)
        query_day.date_input(
            "查詢日期（出生地時間）",
            min_value=date(1900, 1, 1),
            max_value=date(2099, 12, 31),
            key="query_date",
        )
        query_clock.time_input("查詢時間（含秒）", step=1, key="query_time")
    if error_at == "查詢時間" and not repeated:
        st.error(message)

    with st.expander("進階時間設定", expanded=repeated):
        st.caption("當地鐘錶因時區調整而出現兩次相同時間時，請選擇第一次或第二次。")
        st.selectbox("出生重複時刻", list(FOLDS), key="birth_fold")
        if error_at == "出生時間" and repeated:
            st.error(message)
        st.selectbox("查詢重複時刻", list(FOLDS), disabled=use_now, key="query_fold")
        if error_at == "查詢時間" and repeated and not use_now:
            st.error(message)

    st.caption("出生資料只在本次連線暫存。下載才會輸出檔案。")
    with st.container(horizontal=True):
        submitted = st.button("開始排盤", type="primary", key="submit_birth")
        st.button("清除資料與結果", type="tertiary", on_click=_clear)
    if not submitted:
        return

    with st.spinner("排盤中…"):
        _submit_birth()
    st.rerun()


def _submit_birth():
    state = st.session_state
    stage = "地點"
    try:
        place = (
            BirthPlace(state.place_name, state.latitude, state.longitude, state.timezone)
            if state.city == "手動地點"
            else get_city(state.city)
        )
        stage = "出生時間"
        local = datetime.combine(state.birth_date, state.birth_time)
        birth = BirthData(
            local, place, "male" if state.gender == "男" else "female", fold=FOLDS[state.birth_fold]
        )
        stage = "查詢時間"
        if state.use_now:
            query = birth.resolve_query_time()
        else:
            local = datetime.combine(state.query_date, state.query_time)
            query = birth.resolve_query_time(local, fold=FOLDS[state.query_fold])
        charts, errors = calculate_results(birth, query)
        state["report"] = (birth, query, charts, errors)
        _reset_ziwei_browse(charts.get("ziwei"))
        state.pop("navigation_error", None)
        state.pop("input_error", None)
    except ValueError as error:
        state.pop("report", None)
        _reset_ziwei_browse(None)
        state.pop("navigation_error", None)
        message = (
            "地點設定無效：" + str(error)
            if stage == "地點"
            else _input_error(error, local, place)
        )
        state["input_error"] = stage, message, isinstance(error, AmbiguousTimeError)


def _navigation(chart, name):
    previous = adjacent_month_query(chart, -1)
    following = adjacent_month_query(chart, 1)
    label = "節氣月" if name == "bazi" else "農曆月／分段"
    with st.container(horizontal=True):
        st.button(
            "← 上一" + label,
            key=name + "_previous",
            disabled=previous is None,
            on_click=_set_query,
            args=(chart.birth, previous),
        )
        st.button("回到現在", key=name + "_now", on_click=_set_query, args=(chart.birth,))
        st.button(
            "下一" + label + " →",
            key=name + "_next",
            disabled=following is None,
            on_click=_set_query,
            args=(chart.birth, following),
        )
    if previous is None or following is None:
        st.caption("停用的方向沒有可查詢的分段。")



def _set_timeline_day(birth, query, date_key):
    local = datetime.combine(st.session_state[date_key], query.time())
    if local == query.replace(tzinfo=None):
        _set_query(birth, query)
        return
    if local <= birth.local_datetime and local.date() == birth.local_datetime.date():
        _set_query(birth, birth.resolved_datetime)
        return
    try:
        target = birth.resolve_query_time(local)
    except ValueError as error:
        st.session_state["navigation_error"] = _input_error(error, local, birth.place)
    else:
        _set_query(birth, target)


def _timeline(birth, query, years, periods):
    day, submit = st.columns((2, 1), vertical_alignment="bottom")
    date_key = f"timing_day_{query.date().isoformat()}"
    day.date_input("查看日期（出生地時間）", value=query.date(), min_value=birth.local_datetime.date(),
                   max_value=date(2099, 12, 31), key=date_key)
    submit.button("查看當日運限", on_click=_set_timeline_day, args=(birth, query, date_key))
    window = timing_window(periods, query, years)
    left, right = window.starts_at.astimezone(UTC), window.ends_at.astimezone(UTC)
    rows = []
    for p in window.periods:
        if p.level != 1:
            continue
        start, end = max(left, p.starts_at.astimezone(UTC)), min(right, p.ends_at.astimezone(UTC))
        if start < end:
            lane = TIMING_LEVELS[p.method][0]
            rows.append({
                "運限": lane, "區段": timing_label(p),
                "開始": timing_stamp(p.starts_at, query),
                "結束": timing_stamp(p.ends_at, query),
                "start": start.isoformat(), "end": end.isoformat(),
            })
    if rows:
        st.vega_lite_chart(rows, {
            "description": "多系統運限比較",
            "height": {"step": 29},
            "mark": {"type": "bar", "cornerRadius": 3},
            "encoding": {
                "x": {"field": "start", "type": "temporal", "scale": {"type": "utc"}, "title": None},
                "x2": {"field": "end"},
                "y": {"field": "運限", "type": "nominal", "title": None},
                "color": {"field": "運限", "type": "nominal", "legend": None},
                "tooltip": [{"field": key, "type": "nominal"} for key in ("運限", "區段", "開始", "結束")],
            },
        }, width="stretch")
    timing_panel(periods, query, years)


def main():
    st.set_page_config(page_title="命盤計算器", layout="wide")
    browse_request = st.session_state.pop("ziwei_browse_request", None)
    if browse_request is not None:
        birth, query, mode = browse_request
        _set_query(birth, query, ziwei_mode=mode)
    # Download links from the previous report stay mounted while Streamlit reruns.
    st.html(
        '<style>[data-testid="stApp"]:is([data-test-script-state="running"],'
        '[data-test-script-state="rerunRequested"]) [data-testid="stDownloadButton"]'
        '{visibility:hidden}</style>'
    )
    st.title("命盤計算器", anchor=False)
    if "report" not in st.session_state:
        st.write("一次輸入出生資料，比對各系統命盤與運限時間軸。")
        with st.container(border=True):
            _birth_form()
        return

    birth, query, charts, errors = st.session_state["report"]
    with st.container(border=True):
        st.subheader("本次命盤", anchor=False)
        st.text(f"已提交的出生資料：{_format(birth.resolved_datetime)} · {birth.place.name}")
        st.text(f"查詢時間：{_format(query)} · {birth.place.timezone}")
    with st.expander("編輯出生資料"):
        st.caption("按「開始排盤」後才會更新結果。")
        _birth_form()

    if "navigation_error" in st.session_state:
        st.warning("查詢時間未更新，仍顯示上次結果。原因：" + st.session_state["navigation_error"])
    if not charts:
        st.error("目前沒有可用的命盤。請查看各分頁的原因，再重新排盤。")
    elif errors:
        st.warning("部分命盤無法計算：" + "、".join(SYSTEMS[name] for name in SYSTEMS if name in errors))
    flow_years = DEFAULT_FLOW_YEARS
    if charts:
        with st.expander("多年瀏覽與 JSON 匯出範圍"):
            st.caption("紫微瀏覽、運限時間軸和 JSON 都以目前查詢時間及下列年數為基準。")
            past, future = st.columns(2)
            flow_years = (
                past.number_input(
                    "回溯年數",
                    min_value=0,
                    max_value=MAX_FLOW_YEARS,
                    value=DEFAULT_FLOW_YEARS[0],
                    key="ziwei_years_before",
                ),
                future.number_input(
                    "預測年數",
                    min_value=0,
                    max_value=MAX_FLOW_YEARS,
                    value=DEFAULT_FLOW_YEARS[1],
                    key="ziwei_years_after",
                ),
            )
    if charts:
        st.download_button(
            "下載合併 JSON 報告" if not errors else "下載合併 JSON 報告（部分結果）",
            partial(
                export_report_json, tuple(charts.values()), errors=errors,
                ziwei_years=flow_years, bazi_years=flow_years,
                query_datetime=query, timing_years=flow_years,
            ),
            file_name=f"destiny-report-{query.date().isoformat()}.json",
            mime="application/json",
            key="report_json",
            on_click="ignore",
        )
    timing, timing_error = None, None
    if "western" in charts:
        try:
            _, horizon = timing_bounds(query, flow_years)
            timing = calculate_western_timing(charts["western"], through=horizon)
        except ValueError as error:
            timing_error = str(error)

    ctx = RenderContext(query, flow_years, _navigation, timing, timing_error)
    groups = tuple(dict.fromkeys(spec.group for spec in SYSTEM_SPECS))
    tabs = st.tabs([*(GROUPS[g] for g in groups), "運限時間軸"], key="chart_tabs", on_change="rerun")
    for tab, group in zip(tabs, groups):
        specs = [spec for spec in SYSTEM_SPECS if spec.group == group]
        with tab:
            inner_tabs = st.tabs([spec.label for spec in specs], key=f"{group}_tabs", on_change="rerun")
            for inner, spec in zip(inner_tabs, specs):
                with inner:
                    if spec.name in charts:
                        spec.render(charts[spec.name], ctx)
                    else:
                        st.warning(f"{spec.label}無法計算。原因：{errors.get(spec.name, '請重新排盤。')}")
    with tabs[-1]:
        periods = tuple(
            p for spec in SYSTEM_SPECS if spec.timeline and spec.name in charts for p in charts[spec.name].periods
        )
        _timeline(birth, query, flow_years, periods + timing.periods if timing else periods)
    with st.expander("計算規則與資料來源"):
        for name, label in SYSTEMS.items():
            if name in charts:
                chart = charts[name]
                engine = getattr(chart, "engine_version", None)
                rules = chart.rules_version if hasattr(chart, "rules_version") else chart.rule_version
                st.write(f"{label}｜" + (f"引擎 {engine}｜" if engine else "") + f"規則 {rules}")
        if timing:
            st.write(f"西洋時間主星｜規則 {timing.rule_version}")
        st.caption(
            "八字以立春及十二節切換年月；紫微以農曆年月及閏月規則切換。出生採民用時間，未校正真太陽時。城市資料：GeoNames，CC BY 4.0；內建城市為代表座標，可改用手動地點。"
        )


if __name__ == "__main__":
    main()
