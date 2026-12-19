"""One registry for what each chart system is and how the report and UI treat it."""

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType

from .bazi import BaziChart
from .birthday_card import BirthdayCardChart
from .chenggu import ChengguChart
from .heluo import HeluoChart
from .jyotish import JyotishChart
from .ninestar import NineStarChart
from .qizheng import QizhengChart
from .tzolkin import TzolkinChart
from .western import WesternChart
from .xiuyao import XiuyaoChart
from .ziwei import ZiweiChart


@dataclass(frozen=True, slots=True)
class SystemInfo:
    name: str
    chart_type: type
    uses_query: bool = False  # chart depends on the query time (bazi, ziwei)
    has_periods: bool = False  # chart.periods feed the timeline (jyotish, qizheng, heluo)
    timing_levels: Mapping[str, tuple[str, ...]] = MappingProxyType({})  # method -> level names, index = level - 1


# Order is the JSON key order of export reports; the app keeps its own tab order.
SYSTEM_CATALOG = {
    info.name: info
    for info in (
        SystemInfo("bazi", BaziChart, uses_query=True),
        SystemInfo("ziwei", ZiweiChart, uses_query=True),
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
        SystemInfo("heluo", HeluoChart, has_periods=True, timing_levels=MappingProxyType({
            "heluo": ("河洛大運", "河洛流年"),
        })),
        SystemInfo("ninestar", NineStarChart),
        SystemInfo("birthday_card", BirthdayCardChart),
        SystemInfo("tzolkin", TzolkinChart),
        SystemInfo("chenggu", ChengguChart),
        SystemInfo("xiuyao", XiuyaoChart),
    )
}
TIMING_LEVELS = {m: names for s in SYSTEM_CATALOG.values() for m, names in s.timing_levels.items()}
_BY_TYPE = {info.chart_type: info for info in SYSTEM_CATALOG.values()}


def system_of(chart) -> SystemInfo:
    try:
        return _BY_TYPE[type(chart)]
    except KeyError:
        raise ValueError("Unsupported chart system.") from None
