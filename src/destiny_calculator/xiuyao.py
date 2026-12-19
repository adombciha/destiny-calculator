"""Sukuyō (宿曜) natal mansion from the lunar birth date, with the 三九 relations."""

from dataclasses import dataclass

from .calendar_rules import solar
from .models import BirthData

XIUYAO_RULE_VERSION = "xiuyao-27-chinese-lunar-v1"
# 27 mansions without 牛, and the mansion on the first day of each lunar month.
MANSIONS = "昴畢觜參井鬼柳星張翼軫角亢氐房心尾箕斗女虛危室壁奎婁胃"
_FIRST_DAY = "室奎胃畢參鬼張角氐心斗虛"
_HEADS = "命業胎"
_CYCLE = "榮衰安危成壞友親"


@dataclass(frozen=True, slots=True)
class XiuyaoChart:
    """relations run from the natal mansion through all 27, each with its 三九 name."""

    birth: BirthData
    lunar_month: int
    leap_month: bool
    lunar_day: int
    mansion: str
    relations: tuple[tuple[str, str], ...]
    rule_version: str = XIUYAO_RULE_VERSION


def mansion_for(lunar_month: int, lunar_day: int) -> str:
    """A leap month counts from the first-day mansion of the regular month with the same number."""
    return MANSIONS[(MANSIONS.index(_FIRST_DAY[lunar_month - 1]) + lunar_day - 1) % 27]


def relation(natal: str, other: str) -> str:
    distance = (MANSIONS.index(other) - MANSIONS.index(natal)) % 27
    group, step = divmod(distance, 9)
    return _HEADS[group] if step == 0 else _CYCLE[step - 1]


def calculate_xiuyao(birth: BirthData) -> XiuyaoChart:
    """Use the Chinese lunar calendar for the civil birth date; Japanese 旧暦 can differ by a day."""
    if not isinstance(birth, BirthData):
        raise ValueError("birth must be a BirthData.")
    lunar = solar(birth.local_datetime).getLunar()
    month, day = abs(lunar.getMonth()), lunar.getDay()
    natal = mansion_for(month, day)
    start = MANSIONS.index(natal)
    others = (MANSIONS[(start + offset) % 27] for offset in range(27))
    return XiuyaoChart(
        birth=birth,
        lunar_month=month,
        leap_month=lunar.getMonth() < 0,
        lunar_day=day,
        mansion=natal,
        relations=tuple((other, relation(natal, other)) for other in others),
    )
