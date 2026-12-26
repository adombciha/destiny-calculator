"""Fill the birth form from a report the user downloaded earlier.

Only the birth data (and, on request, the query time) is read; charts are always recalculated.
"""

import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

import streamlit as st

from destiny_calculator import AmbiguousTimeError, BirthData, BirthPlace, list_cities

FOLDS = {"自動判定（重複時間需另選）": None, "第一次": 0, "第二次": 1}
MAX_REPORT_BYTES = 10 * 1024 * 1024
ROUND_KEY = "load_report_round"
RESULT_KEY = "load_report_result"  # a LoadedReport, or the reason a file was refused
_SCHEMAS = ("destiny-report-v1", "destiny-report-v2")
_BAD_VALUE = (KeyError, TypeError, ValueError, OverflowError, OSError)


@dataclass(frozen=True, slots=True)
class LoadedReport:
    """What a downloaded report says about the form; a fold is set only for a repeated time."""

    birth: BirthData
    birth_fold: int | None
    query: datetime | None
    query_fold: int | None


def _iso(text: object) -> datetime:
    value = datetime.fromisoformat(text)
    if value.isoformat() != text:  # a date alone would silently become 00:00
        raise ValueError("Not a full ISO 8601 datetime.")
    return value


def _resolve(resolve: Callable, fold: object) -> tuple:
    """resolve(None), falling back to the file's fold only when the local time occurs twice."""
    try:
        return resolve(None), None
    except AmbiguousTimeError:
        if type(fold) is not int or fold not in (0, 1):
            raise
        return resolve(fold), fold


def _place(raw: dict) -> BirthPlace:
    # The form allows 100 characters. Check first; multibyte names within 100 chars can still
    # raise OSError in zoneinfo, so get_timezone and _BAD_VALUE also catch OSError.
    if len(raw["name"]) > 100 or len(raw["timezone"]) > 100:
        raise ValueError("Place name or time zone is too long.")
    # Validate the raw values first: float() would accept booleans and strings.
    place = BirthPlace(raw["name"], raw["latitude"], raw["longitude"], raw["timezone"])
    place.name.encode()  # a lone surrogate would crash rendering
    # The form's number inputs have float bounds, so an integer would break them.
    return BirthPlace(place.name, float(place.latitude), float(place.longitude), place.timezone)


def read_report(data: bytes) -> LoadedReport:
    """Parse an untrusted report file; ValueError (in Chinese, without file contents) if unusable."""
    if len(data) > MAX_REPORT_BYTES:
        raise ValueError("檔案太大，上限是 10 MB。")
    try:
        payload = json.loads(data)
    except (ValueError, RecursionError) as error:
        raise ValueError("這不是可讀取的 JSON 檔。") from error
    if not isinstance(payload, dict) or payload.get("schema_version") not in _SCHEMAS:
        raise ValueError("這不是本程式下載的報告。")
    birth = payload.get("birth")
    if not isinstance(birth, dict) or not isinstance(birth.get("place"), dict):
        raise ValueError("報告缺少出生資料。")
    try:
        place = _place(birth["place"])
    except _BAD_VALUE as error:
        raise ValueError("報告的出生地點、座標或時區無效。") from error
    try:
        local, gender = _iso(birth["local_datetime"]), birth["gender"]
        born, birth_fold = _resolve(lambda fold: BirthData(local, place, gender, fold), birth.get("fold"))
    except _BAD_VALUE as error:
        raise ValueError(
            "報告的出生時間或性別無效（出生日期限 1900–2099，時間精確到分鐘，重複時刻須註明第幾次）。"
        ) from error
    if payload.get("query_datetime") is None:
        return LoadedReport(born, birth_fold, None, None)
    try:
        instant = _iso(payload["query_datetime"])
        if instant.utcoffset() is None:
            raise ValueError("The query time needs a UTC offset.")
        moment = instant.astimezone(UTC).astimezone(born.resolved_datetime.tzinfo).replace(microsecond=0)
        query, query_fold = _resolve(
            lambda fold: born.resolve_query_time(moment.replace(tzinfo=None), fold=fold), moment.fold
        )
    except _BAD_VALUE as error:
        raise ValueError("報告的查詢時間無效（不可早於出生，日期限 1900–2099）。") from error
    return LoadedReport(born, birth_fold, query, query_fold)


def _fold_label(fold: int | None) -> str:
    return next(label for label, value in FOLDS.items() if value == fold)


def _load(key: str) -> None:
    state = st.session_state
    upload = state[key]
    if upload is None:
        return
    state[ROUND_KEY] += 1  # a fresh uploader: the file is not kept, and can be chosen again
    try:
        loaded = read_report(upload.getvalue())
    except ValueError as error:
        state[RESULT_KEY] = str(error)
        return
    birth, place = loaded.birth, loaded.birth.place
    if place in list_cities():
        state["city"] = place.name
    else:
        state["city"] = "手動地點"
        state["place_name"], state["timezone"] = place.name, place.timezone
        state["latitude"], state["longitude"] = place.latitude, place.longitude
    state["birth_date"] = birth.local_datetime.date()
    state["birth_time"] = birth.local_datetime.time()
    state["gender"] = "男" if birth.gender == "male" else "女"
    state["birth_fold"] = _fold_label(loaded.birth_fold)
    state["use_now"] = True
    state[RESULT_KEY] = loaded
    state.pop("input_error", None)


def _toggle_query(key: str, loaded: LoadedReport) -> None:
    state = st.session_state
    state["use_now"] = not state[key]
    if state[key]:
        state["query_date"] = loaded.query.date()
        state["query_time"] = loaded.query.time().replace(fold=0)
        state["query_fold"] = _fold_label(loaded.query_fold)


def _occurrence(fold: int | None) -> str:
    return "" if fold is None else f"（重複時刻的{_fold_label(fold)}）"


def _matches_query(state, loaded: LoadedReport) -> bool:
    return (
        not state["use_now"]
        and state.get("query_date") == loaded.query.date()
        and state.get("query_time") == loaded.query.time().replace(fold=0)
        and state.get("query_fold") == _fold_label(loaded.query_fold)
    )


def render() -> None:
    """The file picker, and what the last chosen file filled in."""
    state = st.session_state
    round_ = state.setdefault(ROUND_KEY, 0)
    key = f"load_report_{round_}"
    st.file_uploader(
        "載入以前下載的報告", type="json", max_upload_size=10, key=key, on_change=_load, args=(key,)
    )
    st.caption(
        "檔案只由這台電腦上執行的程式讀取，不會傳給任何外部服務。不沿用舊的排盤結果，全部重新計算。上限 10 MB。"
    )
    loaded = state.get(RESULT_KEY)
    if loaded is None:
        return
    if isinstance(loaded, str):
        st.error(loaded + "表單內容沒有變更。")
        return
    st.success("已填入以下資料，請確認後按「開始排盤」")
    birth, place = loaded.birth, loaded.birth.place
    # st.text only: the values come from a file and must not be read as markdown.
    st.text(
        f"出生時間：{birth.local_datetime:%Y-%m-%d %H:%M}{_occurrence(loaded.birth_fold)}\n"
        f"性別：{'男' if birth.gender == 'male' else '女'}\n"
        f"地點：{place.name}\n"
        f"座標：緯度 {place.latitude}，經度 {place.longitude}\n"
        f"時區：{place.timezone}"
    )
    if loaded.query is None:
        return
    st.text(f"報告的查詢時間：{loaded.query:%Y-%m-%d %H:%M:%S}{_occurrence(loaded.query_fold)}")
    query_key = f"load_report_query_{round_}"
    if state.get(query_key) and not _matches_query(state, loaded):
        state[query_key] = False  # query time was changed afterwards
    st.checkbox("也用報告當時的查詢時間", key=query_key, on_change=_toggle_query, args=(query_key, loaded))
