"""Local Streamlit interface for Chinese and Western natal charts."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from functools import partial
from pathlib import Path
from typing import Literal

import streamlit as st

from app_ui import ai_ask, birthday, classic
from app_ui.classic import RenderContext, timing_label, timing_panel, timing_stamp
from app_ui.classic import format_time as _format
from app_ui.report import Report
from app_ui.theme import (
    ACCENT_CINNABAR,
    FOLIO_COLORS,
    TIMELINE_PALETTE,
    inject_theme,
    render_cards,
    render_context_bar,
    render_landing_reference,
    render_masthead,
    render_plate_header,
    render_sidebar_profile,
)
from destiny_calculator.ai_brief import DEFAULT_TOPIC, TOPICS
from destiny_calculator import western_timing
from destiny_calculator.systems import PART_LABELS, SYSTEM_CATALOG, TIMING_LEVELS, system_status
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


def _with_query(calculator):
    return lambda birth, query: calculator(birth, query.replace(tzinfo=None), fold=query.fold)


def _natal(calculator):
    return lambda birth, query: calculator(birth)


def _ephemeris(calculator):
    return _natal(partial(calculator, ephemeris_path=EPHEMERIS_PATH))


SYSTEM_SPECS = (
    SystemSpec("ziwei", "紫微斗數", "hour", _with_query(calculate_ziwei), classic.ziwei),
    SystemSpec("bazi", "八字", "hour", _with_query(calculate_bazi), classic.bazi),
    SystemSpec("western", "西洋占星", "hour", _ephemeris(calculate_western), classic.western),
    SystemSpec("jyotish", "印度占星", "hour", _ephemeris(calculate_jyotish), classic.jyotish),
    SystemSpec("qizheng", "七政四餘", "hour", _ephemeris(calculate_qizheng), classic.qizheng),
    SystemSpec("heluo", "河洛理數", "hour", _natal(calculate_heluo), classic.heluo),
    SystemSpec("ninestar", "九星氣學", "birthday", _natal(calculate_ninestar), birthday.ninestar),
    SystemSpec("xiuyao", "宿曜", "birthday", _natal(calculate_xiuyao), birthday.xiuyao),
    SystemSpec("tzolkin", "瑪雅曆", "birthday", _natal(calculate_tzolkin), birthday.tzolkin),
    SystemSpec("birthday_card", "生日小卡", "birthday", _natal(calculate_birthday_card), birthday.birthday_card),
    SystemSpec("chenggu", "稱骨（需時辰）", "birthday", _natal(calculate_chenggu), birthday.chenggu),
)
SYSTEMS = {spec.name: spec.label for spec in SYSTEM_SPECS}
NO_TOPIC = "不指定"
GROUPS = {"hour": "命盤（需時辰）", "birthday": "生日系統"}


def calculate_results(birth, query, *, natal_charts=None):
    charts, errors = {}, {}
    for spec in SYSTEM_SPECS:
        try:
            if not SYSTEM_CATALOG[spec.name].uses_query and natal_charts and spec.name in natal_charts:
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
            birth, resolved, natal_charts=previous.charts if previous and previous.birth == birth else None
        )
        if ziwei_mode is not None and "ziwei" not in charts:
            raise ValueError(errors["ziwei"])
        if not charts and errors:
            raise ValueError("；".join(f"{SYSTEMS[name]}：{error}" for name, error in errors.items()))
        st.session_state["report"] = Report(birth, resolved, charts, errors)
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
    ai_ask.cleanup()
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


def _birth_form(*, compact: bool = False):
    defaults = {
        "city": "臺北",
        "birth_date": date(2000, 8, 16),
        "birth_time": time(4),
        "gender": "女",
        "birth_fold": next(iter(FOLDS)),
        "use_now": True,
        "query_fold": next(iter(FOLDS)),
        "ai_topic": NO_TOPIC,
    }
    for key, value in defaults.items():
        st.session_state.setdefault(key, value)
    error_at, message, repeated = st.session_state.get("input_error", (None, "", False))

    if not compact:
        st.subheader("出生資料", anchor=False)
        st.caption("初始值為公開示範資料。出生時間採當地鐘錶時間，填至分鐘。")
    city = st.selectbox("出生地", [c.name for c in list_cities()] + ["手動地點"], key="city")
    manual = city == "手動地點"
    _keep_draft(
        {"place_name": "手動地點", "timezone": "Asia/Taipei", "latitude": 25.05306, "longitude": 121.52639},
        manual,
    )
    if manual:
        if compact:
            st.text_input("地點名稱", max_chars=100, key="place_name")
            st.text_input("IANA 時區", max_chars=100, key="timezone")
            north, east = st.columns(2)
            north.number_input("緯度（北正南負）", -90.0, 90.0, format="%.6f", key="latitude")
            east.number_input("經度（東正西負）", -180.0, 180.0, format="%.6f", key="longitude")
        else:
            place, zone = st.columns(2)
            place.text_input("地點名稱", max_chars=100, key="place_name")
            zone.text_input("IANA 時區", max_chars=100, key="timezone")
            north, east = st.columns(2)
            north.number_input("緯度（北正南負）", -90.0, 90.0, format="%.6f", key="latitude")
            east.number_input("經度（東正西負）", -180.0, 180.0, format="%.6f", key="longitude")
        if error_at == "地點":
            st.error(message)

    if compact:
        st.date_input(
            "出生日期（西元）",
            min_value=date(1900, 1, 1),
            max_value=date(2099, 12, 31),
            key="birth_date",
        )
        birth_clock, gender = st.columns(2)
        birth_clock.time_input("出生時間", step=60, key="birth_time")
        gender.selectbox("傳統排運性別", ["女", "男"], key="gender")
    else:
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

    if not compact:
        st.subheader("查詢時間", anchor=False)
    use_now = st.checkbox("使用目前時間查詢", key="use_now")
    _keep_draft({"query_date": date.today(), "query_time": time(12)}, not use_now)
    if use_now:
        st.caption("排盤時以出生地的目前時間查詢。取消勾選可指定時間。")
    else:
        if compact:
            st.date_input(
                "查詢日期（出生地時間）",
                min_value=date(1900, 1, 1),
                max_value=date(2099, 12, 31),
                key="query_date",
            )
            st.time_input("查詢時間（含秒）", step=1, key="query_time")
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

    st.selectbox("想問的方向（選填）", [NO_TOPIC, *TOPICS], key="ai_topic",
                 help="排盤後可在「AI 問答」分頁請 AI 依這個方向回答，也可以之後再改。")

    with st.expander("進階時間設定", expanded=repeated):
        st.caption("當地鐘錶因時區調整而出現兩次相同時間時，請選擇第一次或第二次。")
        st.selectbox("出生重複時刻", list(FOLDS), key="birth_fold")
        if error_at == "出生時間" and repeated:
            st.error(message)
        st.selectbox("查詢重複時刻", list(FOLDS), disabled=use_now, key="query_fold")
        if error_at == "查詢時間" and repeated and not use_now:
            st.error(message)

    if compact:
        st.caption("出生資料只在本次連線暫存。下載才會輸出檔案。")
        submitted = st.button("開始排盤", type="primary", key="submit_birth", width="stretch")
        st.button("清除資料與結果", type="tertiary", on_click=_clear, width="stretch")
    else:
        st.html('<div class="folio-privacy-note">出生資料只在本次連線暫存於本機記憶體，下載 SVG 或 JSON 才會輸出檔案。</div>')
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
        state["report"] = Report(birth, query, charts, errors)
        state["ai_topic_choice"] = state.ai_topic if state.ai_topic in TOPICS else DEFAULT_TOPIC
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
    window = timing_window(periods, query, years)
    left_local = window.starts_at.astimezone(query.tzinfo).date().isoformat()
    right_local = window.ends_at.astimezone(query.tzinfo).date().isoformat()

    with st.container(border=True):
        day, submit, meta = st.columns((1.6, 1, 1.4), vertical_alignment="bottom")
        date_key = f"timing_day_{query.date().isoformat()}"
        day.date_input(
            "查看日期（出生地時間）",
            value=query.date(),
            min_value=birth.local_datetime.date(),
            max_value=date(2099, 12, 31),
            key=date_key,
        )
        submit.button(
            "查看當日運限",
            type="primary",
            on_click=_set_timeline_day,
            args=(birth, query, date_key),
            width="stretch",
        )
        meta.caption(f"目前對照區間：{left_local} 至 {right_local}")

    # Active level-1 periods glance cards
    active_cards = []
    seen_methods = set()
    for p in window.current:
        if p.level == 1 and p.method not in seen_methods:
            seen_methods.add(p.method)
            lane = TIMING_LEVELS[p.method][0]
            active_cards.append(
                {
                    "label": lane,
                    "value": timing_label(p),
                    "meta": f"{p.starts_at.astimezone(query.tzinfo).date().isoformat()} – {p.ends_at.astimezone(query.tzinfo).date().isoformat()}",
                    "highlight": len(active_cards) == 0,
                }
            )
    if active_cards:
        render_cards(active_cards, columns="auto")

    left, right = window.starts_at.astimezone(UTC), window.ends_at.astimezone(UTC)
    rows = []
    for p in window.periods:
        if p.level != 1:
            continue
        start, end = max(left, p.starts_at.astimezone(UTC)), min(right, p.ends_at.astimezone(UTC))
        if start < end:
            lane = TIMING_LEVELS[p.method][0]
            rows.append({
                "運限": lane,
                "區段": timing_label(p),
                "開始": timing_stamp(p.starts_at, query),
                "結束": timing_stamp(p.ends_at, query),
                "start": start.isoformat(),
                "end": end.isoformat(),
            })
    if rows:
        query_utc = query.astimezone(UTC).isoformat()
        with st.container(border=True):
            render_plate_header(
                "多系統運限平行時間軸",
                f"查詢基準線：{query.date().isoformat()} · 顯示範圍 {left_local} 至 {right_local}",
            )
            st.vega_lite_chart(
                rows,
                {
                    "description": "多系統運限比較",
                    "background": "transparent",
                    "config": {
                        "view": {"stroke": "transparent"},
                        "axis": {
                            "labelColor": FOLIO_COLORS["muted"],
                            "gridColor": FOLIO_COLORS["surface_alt"],
                            "domainColor": FOLIO_COLORS["border"],
                            "tickColor": FOLIO_COLORS["border"],
                            "labelFontSize": 12,
                        },
                    },
                    "height": {"step": 34},
                    "layer": [
                        {
                            "mark": {"type": "bar", "cornerRadius": 4, "height": 20},
                            "encoding": {
                                "x": {"field": "start", "type": "temporal", "scale": {"type": "utc"}, "title": None},
                                "x2": {"field": "end"},
                                "y": {"field": "運限", "type": "nominal", "title": None},
                                "color": {
                                    "field": "運限",
                                    "type": "nominal",
                                    "legend": None,
                                    "scale": {"range": list(TIMELINE_PALETTE)},
                                },
                                "tooltip": [{"field": key, "type": "nominal"} for key in ("運限", "區段", "開始", "結束")],
                            },
                        },
                        {
                            "data": {"values": [{"marker": query_utc, "基準": query.date().isoformat()}]},
                            "mark": {"type": "rule", "color": ACCENT_CINNABAR, "strokeWidth": 2, "strokeDash": [4, 3]},
                            "encoding": {
                                "x": {"field": "marker", "type": "temporal", "scale": {"type": "utc"}},
                                "tooltip": [{"field": "基準", "type": "nominal", "title": "查詢基準日"}],
                            },
                        },
                    ],
                },
                width="stretch",
            )
    timing_panel(periods, query, years)


def _render_rules_expander(charts, timing):
    with st.expander("計算規則與資料來源"):
        for name, label in SYSTEMS.items():
            if name in charts:
                chart = charts[name]
                engine = getattr(chart, "engine_version", None)
                leap = SYSTEM_CATALOG[name].leap_month
                st.write(
                    f"{label}｜"
                    + (f"引擎 {engine}｜" if engine else "")
                    + f"規則 {chart.rule_version}"
                    + (f"｜閏月 {leap.rule}（{leap.source}）" if leap else "")
                )
        if timing:
            st.write(f"西洋時間主星｜規則 {timing.rule_version}")
        st.caption(
            "八字以立春及十二節切換年月；紫微以農曆年月及閏月規則切換。出生採民用時間，未校正真太陽時。城市資料：GeoNames，CC BY 4.0；內建城市為代表座標，可改用手動地點。"
        )


def main():
    st.set_page_config(page_title="命盤計算器", layout="wide", initial_sidebar_state="auto")
    inject_theme()

    browse_request = st.session_state.pop("ziwei_browse_request", None)
    if browse_request is not None:
        birth, query, mode = browse_request
        _set_query(birth, query, ziwei_mode=mode)

    if "report" not in st.session_state:
        render_masthead(
            "命盤計算器",
            "一次輸入出生資料，同步比對十一套東西方曆法命盤與多系統運限時間軸。",
            badges=[("本機離線運算", "primary"), ("1900–2099 西曆", "neutral")],
        )
        form_col, ref_col = st.columns((1.55, 1), gap="large")
        with form_col:
            with st.container(border=True):
                _birth_form(compact=False)
        with ref_col:
            render_landing_reference()
        return

    report = st.session_state["report"]
    birth, query = report.birth, report.query
    charts, errors = report.charts, report.errors
    gender_label = "男" if birth.gender == "male" else "女"
    flow_years = DEFAULT_FLOW_YEARS
    timing, timing_error = None, None

    with st.sidebar:
        profile_slot = st.empty()  # filled once every system's status is known
        with st.expander("編輯出生資料"):
            st.caption("按「開始排盤」後才會更新結果。")
            _birth_form(compact=True)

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
                span_start, span_end = timing_bounds(query, flow_years)
                st.caption(
                    f"涵蓋區間：{span_start.astimezone(query.tzinfo).year} – {span_end.astimezone(query.tzinfo).year}"
                )
        if "western" in charts:
            try:
                _, horizon = timing_bounds(query, flow_years)
                timing = western_timing.calculate_western_timing(charts["western"], through=horizon)
            except ValueError as error:
                timing_error = str(error)
        statuses = {
            s.name: system_status(
                charts.get(s.name), error=errors.get(s.name),
                timing_error=timing_error if s.name == "western" else None,
            )
            for s in SYSTEM_SPECS
        }
        degraded = any(v.state != "ok" for v in statuses.values())
        with profile_slot.container():
            render_sidebar_profile(
                _format(birth.resolved_datetime),
                birth.place.name,
                gender_label,
                _format(query),
                birth.place.timezone,
                has_errors=degraded,
            )
        if charts:
            st.download_button(
                "下載合併 JSON 報告（部分結果）" if degraded else "下載合併 JSON 報告",
                partial(
                    export_report_json, tuple(charts.values()), errors=errors,
                    ziwei_years=flow_years, bazi_years=flow_years,
                    query_datetime=query, timing_years=flow_years,
                ),
                file_name=f"destiny-report-{query.date().isoformat()}.json",
                mime="application/json",
                key="report_json",
                type="primary",
                width="stretch",
                on_click="ignore",
            )

    with st.sidebar:
        _render_rules_expander(charts, timing)

    span_start, span_end = timing_bounds(query, flow_years)
    year_window_text = f"時間窗 {span_start.astimezone(query.tzinfo).year}–{span_end.astimezone(query.tzinfo).year}"
    render_context_bar(
        _format(birth.resolved_datetime),
        birth.place.name,
        gender_label,
        _format(query),
        birth.place.timezone,
        year_window_text,
    )

    if "navigation_error" in st.session_state:
        st.warning("查詢時間未更新，仍顯示上次結果。原因：" + st.session_state["navigation_error"])
    if not charts:
        st.error("目前沒有可用的命盤。請查看各分頁的原因，再重新排盤。")
    elif degraded:
        st.warning("部分命盤無法計算：" + "、".join(
            label + (
                "（" + "、".join(PART_LABELS[p] for p in statuses[name].problems) + "）"
                if statuses[name].problems else ""
            )
            for name, label in SYSTEMS.items() if statuses[name].state != "ok"
        ))

    ctx = RenderContext(query, flow_years, _navigation, timing, statuses)
    groups = tuple(dict.fromkeys(spec.group for spec in SYSTEM_SPECS))
    tabs = st.tabs([*(GROUPS[g] for g in groups), "運限時間軸", "AI 問答"], key="chart_tabs", on_change="rerun")
    for tab, group in zip(tabs, groups):
        specs = [spec for spec in SYSTEM_SPECS if spec.group == group]
        with tab:
            inner_tabs = st.tabs([spec.label for spec in specs], key=f"{group}_tabs", on_change="rerun")
            for inner, spec in zip(inner_tabs, specs):
                with inner:
                    if spec.name in charts:
                        spec.render(charts[spec.name], ctx)
                    else:
                        st.warning(f"{spec.label}無法計算。原因：{statuses[spec.name].error or '請重新排盤。'}")
    with tabs[-2]:
        periods = tuple(
            p for spec in SYSTEM_SPECS
            if SYSTEM_CATALOG[spec.name].has_periods and spec.name in charts for p in charts[spec.name].periods
        )
        _timeline(birth, query, flow_years, periods + timing.periods if timing else periods)
    with tabs[-1]:
        ai_ask.render(report, opened=tabs[-1].open)


if __name__ == "__main__":
    main()
