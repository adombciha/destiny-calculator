"""Entry point to lunar-python: UTC+8 solar-term instants and the natal gan-zhi rule."""

from datetime import datetime, timedelta, timezone

from lunar_python import Solar

from .models import BirthData

# The engine's solar terms are fixed UTC+8, not historical Asia/Shanghai time.
CALENDAR_TIMEZONE = timezone(timedelta(hours=8))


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


def natal_gan_zhi(birth: BirthData) -> tuple[str, str, str, str]:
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
