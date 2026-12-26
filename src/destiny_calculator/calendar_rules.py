"""Shared calendar rules: local civil time, supported years, both lunar engines and 23:00.

Local input is resolved without silently changing ambiguous times. Solar-term instants are
UTC+8, and the natal gan-zhi rule lives here.
"""

from calendar import monthrange
from datetime import UTC, date, datetime, timedelta, timezone, tzinfo
from typing import TYPE_CHECKING, NamedTuple
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

# ziwei takes the izthon converters from here so they are never used without the table fix below.
from izthon.lunar_lite import LunarDate, lunar_to_solar, solar_to_lunar
from izthon.lunar_lite import constants as _izthon_constants, convertor as _izthon_convertor
from lunar_python import Lunar, Solar
from lunar_python.util import LunarUtil

if TYPE_CHECKING:  # models imports this module at runtime
    from .models import BirthData

# The engine's solar terms are fixed UTC+8, not historical Asia/Shanghai time.
CALENDAR_TIMEZONE = timezone(timedelta(hours=8))
FIRST_YEAR, LAST_YEAR = 1900, 2099

# izthon 0.2.0 ships the common calendar.js lunar table, which is wrong for five lunar years
# in 1900–2099: month starts one day off, and 2033 has 閏七月 instead of 閏十一月. Use lunar-python's
# words so Ziwei gives the same lunar dates as the other systems.
_LUNAR_INFO_FIXES = {  # year: (izthon 0.2.0 word, lunar-python word)
    1933: (0x6E95, 0x16A95), 1954: (0xA5D0, 0xA5B0), 1956: (0x52D0, 0x52B0),
    2033: (0x4BD7, 0x4AFB), 2060: (0xA2E0, 0x92E0),
}


def _fixed_lunar_info(table: tuple[int, ...]) -> tuple[int, ...]:
    fixed = list(table)
    for year, (wrong, right) in _LUNAR_INFO_FIXES.items():
        if fixed[year - 1900] == wrong:  # leave a table a newer izthon already corrected
            fixed[year - 1900] = right
    return tuple(fixed)


_izthon_constants.LUNAR_INFO = _izthon_convertor.LUNAR_INFO = _fixed_lunar_info(_izthon_convertor.LUNAR_INFO)


class AmbiguousTimeError(ValueError):
    """The local time occurs twice and needs an explicit fold."""


class NonexistentTimeError(ValueError):
    """The local time was skipped by a time zone transition."""


def get_timezone(name: str) -> ZoneInfo:
    if not isinstance(name, str) or not name:
        raise ValueError("Time zone must be a nonempty IANA name.")
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, OSError) as error:
        raise ValueError(f"Unknown or unavailable IANA time zone: {name}") from error


def shift_local_years(instant: datetime, years: int) -> datetime:
    if years == 0:
        return instant
    year = instant.year + years
    day = min(instant.day, monthrange(year, instant.month)[1])
    return instant.replace(year=year, day=day, fold=0).astimezone(UTC).astimezone(instant.tzinfo)


def resolve_local_time(
    local_datetime: datetime, timezone_name: str, fold: int | None = None
) -> datetime:
    if not isinstance(local_datetime, datetime) or local_datetime.tzinfo is not None:
        raise ValueError("Local time must be a datetime without tzinfo.")
    if not FIRST_YEAR <= local_datetime.year <= LAST_YEAR:
        raise ValueError("Local date must be between 1900-01-01 and 2099-12-31.")
    if fold is not None and (type(fold) is not int or fold not in (0, 1)):
        raise ValueError("fold must be 0, 1, or None.")

    zone = get_timezone(timezone_name)
    candidates = {}
    for occurrence in (0, 1):
        candidate = local_datetime.replace(tzinfo=zone, fold=occurrence)
        utc = candidate.astimezone(UTC)
        round_trip = utc.astimezone(zone)
        # Attaching tzinfo alone also accepts times skipped by a clock change.
        if round_trip.replace(tzinfo=None) == local_datetime:
            candidates[occurrence] = round_trip

    if not candidates:
        raise NonexistentTimeError("This local time does not exist in the selected time zone.")
    if fold is None and len({value.astimezone(UTC) for value in candidates.values()}) > 1:
        raise AmbiguousTimeError("This local time occurs twice; choose fold=0 or fold=1.")
    return candidates[fold if fold is not None else 0]


def local_midnight(day: date, zone: tzinfo) -> datetime:
    # Round-trip to the first valid instant when a local midnight is skipped.
    return datetime(day.year, day.month, day.day, tzinfo=zone).astimezone(UTC).astimezone(zone)


def roll_late_zi(local: datetime) -> datetime:
    """Move 23:00-23:59 onto the next date, for systems that count 23:00 as the next day.

    稱骨 and 紫微 late 子 use this. The BaZi day pillar does not: under sect 2 it changes
    at 00:00.
    """
    return local + timedelta(hours=1) if local.hour == 23 else local


def hour_branch_index(hour: int) -> int:
    """Index of the double hour's earthly branch, 0 = 子 (23:00-00:59)."""
    return (hour + 1) // 2 % 12


def solar(value: datetime) -> Solar:
    return Solar.fromYmdHms(
        value.year, value.month, value.day, value.hour, value.minute, value.second
    )


def calendar_datetime(solar: Solar) -> datetime:
    return datetime(
        solar.getYear(), solar.getMonth(), solar.getDay(),
        solar.getHour(), solar.getMinute(), solar.getSecond(),
        tzinfo=CALENDAR_TIMEZONE,
    )


class LunarDay(NamedTuple):
    year: int
    month: int  # 1-12, also for a leap month
    day: int
    is_leap: bool


def lunar_date(day: date) -> LunarDay:
    """Chinese lunar date of a civil date, from lunar-python."""
    lunar = Solar.fromYmd(day.year, day.month, day.day).getLunar()
    return LunarDay(lunar.getYear(), abs(lunar.getMonth()), lunar.getDay(), lunar.getMonth() < 0)


def lunar_new_year(year: int) -> date:
    """Civil date of 正月初一, from lunar-python because izthon's table ends at 2100."""
    day = Lunar.fromYmd(year, 1, 1).getSolar()
    return date(day.getYear(), day.getMonth(), day.getDay())


def lunar_year_gan_zhi(year: int) -> str:
    """Gan-zhi of a lunar year, which changes at Lunar New Year rather than 立春."""
    return LunarUtil.JIA_ZI[(year - 1984) % 60]


def natal_gan_zhi(birth: "BirthData") -> tuple[str, str, str, str]:
    """Return the (year, month, day, hour) gan-zhi of the birth.

    Year and month change at the exact 立春/節 instant in UTC+8; day and hour use local
    civil time with the sect 2 late-子 rule: the day pillar changes at 00:00, and from
    23:00 the hour pillar already takes the next day's 子-hour stem while the day stays.
    """
    local = solar(birth.resolved_datetime).getLunar().getEightChar()
    local.setSect(2)
    cal = solar(birth.utc_datetime.astimezone(CALENDAR_TIMEZONE)).getLunar().getEightChar()
    cal.setSect(2)
    return cal.getYear(), cal.getMonth(), local.getDay(), local.getTime()
