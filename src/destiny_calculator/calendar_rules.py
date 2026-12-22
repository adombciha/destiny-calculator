"""Shared calendar rules: local civil time, supported years, lunar-python and 23:00.

Local input is resolved without silently changing ambiguous times. Solar-term instants are
UTC+8, and the natal gan-zhi rule lives here.
"""

from calendar import monthrange
from datetime import UTC, date, datetime, timedelta, timezone, tzinfo
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from lunar_python import Solar

if TYPE_CHECKING:  # models imports this module at runtime
    from .models import BirthData

# The engine's solar terms are fixed UTC+8, not historical Asia/Shanghai time.
CALENDAR_TIMEZONE = timezone(timedelta(hours=8))
FIRST_YEAR, LAST_YEAR = 1900, 2099


class AmbiguousTimeError(ValueError):
    """The local time occurs twice and needs an explicit fold."""


class NonexistentTimeError(ValueError):
    """The local time was skipped by a time zone transition."""


def get_timezone(name: str) -> ZoneInfo:
    if not isinstance(name, str) or not name:
        raise ValueError("Time zone must be a nonempty IANA name.")
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError) as error:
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
