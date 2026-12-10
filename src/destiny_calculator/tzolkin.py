"""Maya calendar day for a birth date: traditional GMT correlation and Dreamspell side by side."""

from dataclasses import dataclass
from datetime import date

from .models import BirthData

TZOLKIN_RULE_VERSION = "tzolkin-gmt584283-dreamspell-v1"
GMT_CORRELATION = 584283
_ORDINAL_TO_JDN = 1721425
DAY_SIGNS = (
    "Imix", "Ik'", "Ak'b'al", "K'an", "Chikchan", "Kimi", "Manik'", "Lamat", "Muluk", "Ok",
    "Chuwen", "Eb'", "B'en", "Ix", "Men", "Kib'", "Kab'an", "Etz'nab'", "Kawak", "Ajaw",
)
HAAB_MONTHS = (
    "Pop", "Wo'", "Sip", "Sotz'", "Sek", "Xul", "Yaxk'in", "Mol", "Ch'en", "Yax",
    "Sak'", "Keh", "Mak", "K'ank'in", "Muwan", "Pax", "K'ayab", "Kumk'u", "Wayeb'",
)
DREAMSPELL_SEALS = (
    "紅龍", "白風", "藍夜", "黃種子", "紅蛇", "白世界橋", "藍手", "黃星星", "紅月", "白狗",
    "藍猴", "黃人", "紅天行者", "白巫師", "藍鷹", "黃戰士", "紅地球", "白鏡", "藍風暴", "黃太陽",
)
DREAMSPELL_TONES = (
    "磁性", "月亮", "電力", "自我存在", "超頻", "韻律", "共振",
    "銀河", "太陽", "行星", "光譜", "水晶", "宇宙",
)
_DREAMSPELL_ANCHOR = date(1987, 7, 26)  # Kin 34, White Galactic Wizard
_DREAMSPELL_ANCHOR_KIN = 34


@dataclass(frozen=True, slots=True)
class TraditionalDay:
    long_count: tuple[int, int, int, int, int]
    tone: int
    sign: str
    haab_day: int
    haab_month: str


@dataclass(frozen=True, slots=True)
class DreamspellKin:
    kin: int
    tone: int
    tone_name: str
    seal: str


@dataclass(frozen=True, slots=True)
class TzolkinChart:
    birth: BirthData
    traditional: TraditionalDay
    dreamspell: DreamspellKin
    rule_version: str = TZOLKIN_RULE_VERSION


def traditional_day(value: date) -> TraditionalDay:
    """Day 0 of the Long Count is 4 Ajaw 8 Kumk'u at JDN 584283."""
    days = value.toordinal() + _ORDINAL_TO_JDN - GMT_CORRELATION
    long_count, rest = [], days
    for size in (144000, 7200, 360, 20, 1):
        unit, rest = divmod(rest, size)
        long_count.append(unit)
    haab_day, haab_month = divmod((days + 348) % 365, 20)[::-1]
    return TraditionalDay(
        long_count=tuple(long_count),
        tone=(days + 3) % 13 + 1,
        sign=DAY_SIGNS[(days + 19) % 20],
        haab_day=haab_day,
        haab_month=HAAB_MONTHS[haab_month],
    )


def _leap_days_through(value: date) -> int:
    year = value.year - 1
    leaps = year // 4 - year // 100 + year // 400
    is_leap = value.year % 4 == 0 and (value.year % 100 != 0 or value.year % 400 == 0)
    return leaps + (is_leap and value >= date(value.year, 2, 29))


def _dreamspell_days(value: date) -> int:
    # Dreamspell skips 29 February, which shares the kin of 28 February.
    return value.toordinal() - _leap_days_through(value)


def dreamspell_kin(value: date) -> DreamspellKin:
    offset = _dreamspell_days(value) - _dreamspell_days(_DREAMSPELL_ANCHOR)
    kin = (_DREAMSPELL_ANCHOR_KIN - 1 + offset) % 260 + 1
    tone = (kin - 1) % 13 + 1
    return DreamspellKin(kin, tone, DREAMSPELL_TONES[tone - 1], DREAMSPELL_SEALS[(kin - 1) % 20])


def calculate_tzolkin(birth: BirthData) -> TzolkinChart:
    """Use the civil birth date at the birthplace for both counts."""
    if not isinstance(birth, BirthData):
        raise ValueError("birth must be a BirthData.")
    local = birth.local_datetime.date()
    return TzolkinChart(birth, traditional_day(local), dreamspell_kin(local))
