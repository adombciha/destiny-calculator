"""Yuan Tiangang bone weight (袁天罡稱骨): lunar year, month, day and hour weights in qian."""

from dataclasses import dataclass
from datetime import timedelta

from .calendar_rules import solar
from .models import BirthData

CHENGGU_RULE_VERSION = "chenggu-majority-table-v1"
# Majority reading across the cross-checked sources; minority values are 癸亥 7 and 二十日 10.
YEAR = dict(zip(
    (
        "甲子", "乙丑", "丙寅", "丁卯", "戊辰", "己巳", "庚午", "辛未", "壬申", "癸酉",
        "甲戌", "乙亥", "丙子", "丁丑", "戊寅", "己卯", "庚辰", "辛巳", "壬午", "癸未",
        "甲申", "乙酉", "丙戌", "丁亥", "戊子", "己丑", "庚寅", "辛卯", "壬辰", "癸巳",
        "甲午", "乙未", "丙申", "丁酉", "戊戌", "己亥", "庚子", "辛丑", "壬寅", "癸卯",
        "甲辰", "乙巳", "丙午", "丁未", "戊申", "己酉", "庚戌", "辛亥", "壬子", "癸丑",
        "甲寅", "乙卯", "丙辰", "丁巳", "戊午", "己未", "庚申", "辛酉", "壬戌", "癸亥",
    ),
    (
        12, 9, 6, 7, 12, 5, 9, 8, 7, 8,
        15, 9, 16, 8, 8, 19, 12, 6, 8, 7,
        5, 15, 6, 16, 15, 7, 9, 12, 10, 7,
        15, 6, 5, 14, 14, 9, 7, 7, 9, 12,
        8, 7, 13, 5, 14, 5, 9, 17, 5, 7,
        12, 8, 8, 6, 19, 6, 8, 16, 10, 6,
    ),
))
MONTH = (6, 7, 18, 9, 5, 16, 9, 15, 18, 8, 9, 5)
DAY = (
    5, 10, 8, 15, 16, 15, 8, 16, 8, 16,
    9, 17, 8, 17, 10, 8, 9, 18, 5, 15,
    10, 9, 8, 9, 15, 18, 7, 8, 16, 6,
)
HOUR = dict(zip("子丑寅卯辰巳午未申酉戌亥", (16, 6, 7, 10, 9, 16, 10, 8, 8, 9, 6, 6)))
_BRANCHES = "子丑寅卯辰巳午未申酉戌亥"
_DIGITS = "零一二三四五六七八九"


@dataclass(frozen=True, slots=True)
class ChengguChart:
    """weight is in qian (錢); ten qian make one liang (兩)."""

    birth: BirthData
    year_gan_zhi: str
    lunar_month: int
    leap_month: bool
    lunar_day: int
    hour_branch: str
    weighted_month: int
    weight: int
    weight_text: str
    rule_version: str = CHENGGU_RULE_VERSION


def calculate_chenggu(birth: BirthData) -> ChengguChart:
    """Civil time at the birthplace; years change at Lunar New Year and 23:00 starts the next day."""
    if not isinstance(birth, BirthData):
        raise ValueError("birth must be a BirthData.")
    local = birth.local_datetime
    hour_branch = _BRANCHES[(local.hour + 1) // 2 % 12]
    lunar = solar(local + timedelta(hours=1) if local.hour == 23 else local).getLunar()
    month, day = lunar.getMonth(), lunar.getDay()
    leap = month < 0
    # A leap month weighs as its own month through the 15th and as the next month after.
    weighted = abs(month) % 12 + 1 if leap and day > 15 else abs(month)
    year = lunar.getYearInGanZhi()
    weight = YEAR[year] + MONTH[weighted - 1] + DAY[day - 1] + HOUR[hour_branch]
    liang, qian = divmod(weight, 10)
    return ChengguChart(
        birth=birth,
        year_gan_zhi=year,
        lunar_month=abs(month),
        leap_month=leap,
        lunar_day=day,
        hour_branch=hour_branch,
        weighted_month=weighted,
        weight=weight,
        weight_text=f"{_DIGITS[liang]}兩" + (f"{_DIGITS[qian]}錢" if qian else ""),
    )
