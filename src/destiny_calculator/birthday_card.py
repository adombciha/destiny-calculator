"""Birthday-only numbers: life path numerology, tarot birth cards and Burmese Mahabote."""

from dataclasses import dataclass
from datetime import date, datetime
from math import floor

from .models import BirthData

BIRTHDAY_CARD_RULE_VERSION = "birthday-card-decoz-greer-mahabote-yan9a-v1"
# yan9a/mcal: Myanmar solar year and the start of 0 ME, both in Myanmar Time.
_SOLAR_YEAR = 1577917828 / 4320000
_ZERO_ME = 1954168.050623
_ORDINAL_TO_JDN = 1721425
# Weekday 0 is Saturday, as in yan9a; Rahu replaces Mercury from Wednesday noon.
MAHABOTE_PLANETS = ("土星", "太陽", "月亮", "火星", "水星", "木星", "金星")
MAHABOTE_HOUSES = ("Binga", "Atun", "Yaza", "Adipati", "Marana", "Thike", "Puti")
MASTER_NUMBERS = (11, 22, 33)
TAROT_MAJOR_ARCANA = (
    "愚者", "魔術師", "女祭司", "皇后", "皇帝", "教皇", "戀人", "戰車", "力量", "隱者", "命運之輪",
    "正義", "吊人", "死神", "節制", "惡魔", "高塔", "星星", "月亮", "太陽", "審判", "世界",
)


@dataclass(frozen=True, slots=True)
class TarotCard:
    number: int
    name: str


@dataclass(frozen=True, slots=True)
class Mahabote:
    """chart pairs each house with the weekday planet placed in it."""

    burmese_year: int
    birth_planet: str
    house: str
    chart: tuple[tuple[str, str], ...]


@dataclass(frozen=True, slots=True)
class BirthdayCardChart:
    """Tarot cards run from the personality card to the soul card."""

    birth: BirthData
    life_path: int
    tarot_cards: tuple[TarotCard, ...]
    mahabote: Mahabote
    rule_version: str = BIRTHDAY_CARD_RULE_VERSION


def _digit_sum(value: int) -> int:
    return sum(map(int, str(value)))


def _reduce(value: int, keep: tuple[int, ...]) -> int:
    while value > 9 and value not in keep:
        value = _digit_sum(value)
    return value


def life_path_number(year: int, month: int, day: int) -> int:
    """Decoz: reduce each part keeping 11 and 22, then reduce the sum keeping 11, 22 and 33."""
    parts = (_reduce(value, (11, 22)) for value in (month, day, year))
    return _reduce(sum(parts), MASTER_NUMBERS)


def tarot_birth_cards(year: int, month: int, day: int) -> tuple[TarotCard, ...]:
    """Greer: the digit sum of month + day + year, reduced while above 22; 22 is The Fool."""
    numbers = [_digit_sum(month + day + year)]
    while numbers[-1] > 22:
        numbers[-1] = _digit_sum(numbers[-1])
    while numbers[-1] > 9:
        numbers.append(_digit_sum(numbers[-1]))
    return tuple(TarotCard(n % 22, TAROT_MAJOR_ARCANA[n % 22]) for n in numbers)


def burmese_year(value: date) -> int:
    """The new year starts on the day after the atat day."""
    jdn = value.toordinal() + _ORDINAL_TO_JDN
    return floor((jdn - 0.5 - _ZERO_ME) / _SOLAR_YEAR)


def mahabote_house(year: int, weekday: int) -> str:
    return MAHABOTE_HOUSES[(year - weekday) % 7]


def mahabote(local: datetime) -> Mahabote:
    """Use the civil date and clock time at the birthplace; 12:00 on Wednesday counts as Rahu."""
    year = burmese_year(local.date())
    weekday = (local.weekday() + 2) % 7
    rahu = weekday == 4 and local.hour >= 12
    houses = sorted((MAHABOTE_HOUSES.index(mahabote_house(year, k)), k) for k in range(7))
    return Mahabote(
        burmese_year=year,
        birth_planet="羅睺" if rahu else MAHABOTE_PLANETS[weekday],
        house=mahabote_house(year, weekday),
        chart=tuple((MAHABOTE_HOUSES[h], MAHABOTE_PLANETS[k]) for h, k in houses),
    )


def calculate_birthday_card(birth: BirthData) -> BirthdayCardChart:
    """Use the civil birth date at the birthplace."""
    if not isinstance(birth, BirthData):
        raise ValueError("birth must be a BirthData.")
    local = birth.local_datetime
    return BirthdayCardChart(
        birth=birth,
        life_path=life_path_number(local.year, local.month, local.day),
        tarot_cards=tarot_birth_cards(local.year, local.month, local.day),
        mahabote=mahabote(local),
    )
