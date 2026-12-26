"""One registry for what each chart system is and how the report and UI treat it."""

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Literal, NamedTuple

from .bazi import BaziChart, luck_timing
from .birthday_card import BirthdayCardChart
from .chenggu import ChengguChart
from .heluo import HeluoChart
from .jyotish import JyotishChart
from .ninestar import NineStarChart
from .qizheng import QizhengChart
from .timing import TimingPeriod
from .tzolkin import TzolkinChart
from .western import WesternChart
from .xiuyao import XiuyaoChart
from .ziwei import ZiweiChart, decadal_timing


class LeapMonthRule(NamedTuple):
    rule: str
    source: str


@dataclass(frozen=True, slots=True)
class SystemInfo:
    name: str
    chart_type: type
    uses_query: bool = False  # chart depends on the query time (bazi, ziwei)
    has_periods: bool = False  # chart has its own periods, exported under timing (jyotish, qizheng, heluo)
    timing_levels: Mapping[str, tuple[str, ...]] = MappingProxyType({})  # method -> level names, index = level - 1
    leap_month: LeapMonthRule | None = None  # None: the system does not use Chinese lunar months


# Order is the JSON key order of export reports; the app keeps its own tab order.
SYSTEM_CATALOG = {
    info.name: info
    for info in (
        SystemInfo(
            "bazi",
            BaziChart,
            uses_query=True,
            timing_levels=MappingProxyType({"bazi": ("八字大運",)}),
        ),
        SystemInfo(
            "ziwei",
            ZiweiChart,
            uses_query=True,
            timing_levels=MappingProxyType({"ziwei": ("紫微大限",)}),
            leap_month=LeapMonthRule(
                "閏月十五日前依本月，十六日起依次月",
                "iztro 預設與知命八字；《紫微斗數全書》原文整個閏月算下月，未採用",
            ),
        ),
        SystemInfo("western", WesternChart, timing_levels=MappingProxyType({
            "annual_profections": ("年度小限",),
            "firdaria": ("法達大限", "法達小限"),
            "releasing_fortune": ("黃道分期 · 福點", "黃道次期 · 福點"),
            "releasing_spirit": ("黃道分期 · 精神點", "黃道次期 · 精神點"),
        })),
        SystemInfo("jyotish", JyotishChart, has_periods=True, timing_levels=MappingProxyType({
            "vimshottari": ("印度大運", "印度次運", "印度細運"),
        })),
        SystemInfo("qizheng", QizhengChart, has_periods=True, timing_levels=MappingProxyType({
            "qizheng": ("七政大限", "七政小限／行度"),
        })),
        SystemInfo(
            "heluo",
            HeluoChart,
            has_periods=True,
            timing_levels=MappingProxyType({
                "heluo": ("河洛大運", "河洛流年"),
            }),
            leap_month=LeapMonthRule(
                "閏月照同號月，只影響坎、屯、蹇三卦的陽月／陰月例外",
                "未查證",
            ),
        ),
        SystemInfo("ninestar", NineStarChart),
        SystemInfo("birthday_card", BirthdayCardChart),
        SystemInfo("tzolkin", TzolkinChart),
        SystemInfo(
            "chenggu",
            ChengguChart,
            leap_month=LeapMonthRule(
                "閏月十五日前依本月，十六日起依次月",
                "常見說法，只有網頁來源，未見古籍規定",
            ),
        ),
        SystemInfo(
            "xiuyao",
            XiuyaoChart,
            leap_month=LeapMonthRule(
                "閏月照同號月",
                "日本宿曜多數派；《宿曜經》原文未提閏月",
            ),
        ),
    )
}
TIMING_LEVELS = {m: names for s in SYSTEM_CATALOG.values() for m, names in s.timing_levels.items()}
TIMING_SYSTEMS = MappingProxyType(
    {m: s.name for s in SYSTEM_CATALOG.values() for m in s.timing_levels}
)
_BY_TYPE = {info.chart_type: info for info in SYSTEM_CATALOG.values()}


def system_of(chart) -> SystemInfo:
    try:
        return _BY_TYPE[type(chart)]
    except KeyError:
        raise ValueError("Unsupported chart system.") from None


def timeline_periods(chart) -> tuple[TimingPeriod, ...]:
    """Periods for the page's timeline. Kept apart from has_periods, which also drives the export."""
    if isinstance(chart, BaziChart):
        return luck_timing(chart)
    if isinstance(chart, ZiweiChart):
        return decadal_timing(chart)
    return chart.periods if system_of(chart).has_periods else ()


PART_LABELS = MappingProxyType({"houses": "宮位", "timing": "時間主星"})
_HOUSES_UNAVAILABLE = "此地點與時刻的 Placidus 宮位不可用。"


@dataclass(frozen=True, slots=True)
class SystemStatus:
    """One result per system, read by the page and the export alike."""

    state: Literal["ok", "partial", "error"]
    error: str | None = None  # reason when state == "error"
    problems: Mapping[str, str] = MappingProxyType({})  # part id -> reason when partial


def system_status(chart=None, *, error: str | None = None, timing_error: str | None = None) -> SystemStatus:
    if chart is None:
        return SystemStatus("error", error=error or "")
    problems = {}
    if isinstance(chart, WesternChart):
        if chart.house_status != "ok":
            problems["houses"] = _HOUSES_UNAVAILABLE
        if timing_error is not None:
            problems["timing"] = timing_error
    return SystemStatus("partial", problems=MappingProxyType(problems)) if problems else SystemStatus("ok")
