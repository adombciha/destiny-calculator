"""Nine Star Ki (九星氣學) natal year and month stars on exact solar-term instants."""

from dataclasses import dataclass

from .bazi import calculate_bazi
from .models import BirthData

NINESTAR_RULE_VERSION = "ninestar-kigaku-v1"
STAR_NAMES = (
    "一白水星", "二黑土星", "三碧木星", "四綠木星", "五黃土星",
    "六白金星", "七赤金星", "八白土星", "九紫火星",
)
_BRANCHES = "子丑寅卯辰巳午未申酉戌亥"
# Star of the 寅 month, keyed by the solar year's branch group.
_FIRST_MONTH_STAR = {**dict.fromkeys("子午卯酉", 8), **dict.fromkeys("辰戌丑未", 5), **dict.fromkeys("寅申巳亥", 2)}


@dataclass(frozen=True, slots=True)
class NineStar:
    number: int
    name: str


@dataclass(frozen=True, slots=True)
class NineStarChart:
    birth: BirthData
    solar_year: int
    year_star: NineStar
    month_star: NineStar
    rule_version: str = NINESTAR_RULE_VERSION


def _star(number: int) -> NineStar:
    return NineStar(number, STAR_NAMES[number - 1])


def calculate_ninestar(birth: BirthData) -> NineStarChart:
    """Years change at the exact 立春 instant and months at each 節, as in the BaZi pillars."""
    if not isinstance(birth, BirthData):
        raise ValueError("birth must be a BirthData.")
    bazi = calculate_bazi(birth, birth.local_datetime, fold=birth.fold)
    year_branch, month_branch = bazi.year.gan_zhi[1], bazi.month.gan_zhi[1]
    civil_year = birth.local_datetime.year
    # The solar year is the civil year or the one before; 4 CE was a 子 year.
    solar_year = next(y for y in (civil_year, civil_year - 1, civil_year + 1) if _BRANCHES[(y - 4) % 12] == year_branch)
    # Year stars descend one per year; 1990 was 一白.
    year_number = (1 - (solar_year - 1990)) % 9 or 9
    months_since_yin = (_BRANCHES.index(month_branch) - 2) % 12
    month_number = (_FIRST_MONTH_STAR[year_branch] - 1 - months_since_yin) % 9 + 1
    return NineStarChart(birth, solar_year, _star(year_number), _star(month_number))
