"""Compare all 13 traditional double-hour slots for one civil date and birthplace."""

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo

from . import calendar_rules, chenggu, heluo, western, ziwei
from .models import BirthData

TimeStatus = Literal["ok", "ambiguous", "nonexistent"]

_BRANCH_NAMES = ("丑", "寅", "卯", "辰", "巳", "午", "未", "申", "酉", "戌", "亥")


@dataclass(frozen=True, slots=True)
class BirthHourSlot:
    """One traditional double-hour row (early and late zi stay separate)."""

    index: int
    name: str
    start_hour: int
    end_hour: int

    @property
    def label(self) -> str:
        return f"{self.name}（{self.start_hour:02d}:00–{self.end_hour:02d}:00）"


BIRTH_HOUR_SLOTS: tuple[BirthHourSlot, ...] = (
    BirthHourSlot(0, "早子", 0, 1),
    *(
        BirthHourSlot(idx, name, idx * 2 - 1, idx * 2 + 1)
        for idx, name in enumerate(_BRANCH_NAMES, start=1)
    ),
    BirthHourSlot(12, "晚子", 23, 24),
)


@dataclass(frozen=True, slots=True)
class BirthHourRow:
    """Calculated snapshot for one slot; None marks unavailable or nonexistent values."""

    slot: BirthHourSlot
    is_current: bool
    time_status: TimeStatus
    birth: BirthData | None
    fold: int | None
    four_pillars: tuple[str, str, str, str] | None
    ziwei_ming_gan_zhi: str | None
    ziwei_major_stars: tuple[str, ...] | None
    ziwei_five_elements_class: str | None
    heluo_hexagram: str | None
    heluo_yuan_tang: str | None
    chenggu_weight_text: str | None
    western_ascendant_signs: tuple[str, str] | None = None


def slot_index_for_hour(hour: int) -> int:
    """Map a local civil hour (0–23) to its index in BIRTH_HOUR_SLOTS (0–12)."""
    if type(hour) is not int or not 0 <= hour <= 23:
        raise ValueError("hour must be an integer between 0 and 23.")
    return (hour + 1) // 2


def _is_ambiguous(local: datetime, timezone_name: str) -> bool:
    try:
        calendar_rules.resolve_local_time(local, timezone_name, fold=None)
    except calendar_rules.AmbiguousTimeError:
        return True
    return False


def _slot_boundary_utc(local: datetime, zone: ZoneInfo) -> datetime:
    """Convert a naive slot boundary to UTC; use fold=0 for overlaps and the jump instant for gaps."""
    first = local.replace(tzinfo=zone, fold=0).astimezone(UTC)
    if first.astimezone(zone).replace(tzinfo=None) == local:
        return first
    # Spring-forward gap: binary-search the first second local time reaches or passes `local`.
    earlier = local.replace(tzinfo=zone, fold=1).astimezone(UTC)
    span = int((first - earlier).total_seconds())
    if span <= 0:
        return first
    low, high = 0, span
    while low + 1 < high:
        mid = (low + high) // 2
        if (earlier + timedelta(seconds=mid)).astimezone(zone).replace(tzinfo=None) >= local:
            high = mid
        else:
            low = mid
    return earlier + timedelta(seconds=high)


def _slot_utc_bounds(
    birth_date: date, slot: BirthHourSlot, zone: ZoneInfo
) -> tuple[datetime, datetime]:
    start_local = datetime.combine(birth_date, time(slot.start_hour, 0))
    if slot.end_hour == 24:
        end_local = datetime.combine(birth_date + timedelta(days=1), time(0, 0))
    else:
        end_local = datetime.combine(birth_date, time(slot.end_hour, 0))
    return _slot_boundary_utc(start_local, zone), _slot_boundary_utc(end_local, zone)


def _nonexistent_row(slot: BirthHourSlot) -> BirthHourRow:
    return BirthHourRow(
        slot=slot,
        is_current=False,
        time_status="nonexistent",
        birth=None,
        fold=None,
        four_pillars=None,
        ziwei_ming_gan_zhi=None,
        ziwei_major_stars=None,
        ziwei_five_elements_class=None,
        heluo_hexagram=None,
        heluo_yuan_tang=None,
        chenggu_weight_text=None,
        western_ascendant_signs=None,
    )


def _compute_row(
    slot: BirthHourSlot,
    slot_birth: BirthData,
    *,
    is_current: bool,
    time_status: TimeStatus,
    fold: int | None,
    western_ascendant_signs: tuple[str, str] | None = None,
) -> BirthHourRow:
    four_pillars: tuple[str, str, str, str] | None = None
    try:
        four_pillars = calendar_rules.natal_gan_zhi(slot_birth)
    except ValueError:
        pass

    ziwei_ming_gan_zhi: str | None = None
    ziwei_major_stars: tuple[str, ...] | None = None
    ziwei_five_elements_class: str | None = None
    try:
        chart = ziwei.calculate_ziwei(
            slot_birth,
            slot_birth.local_datetime,
            fold=slot_birth.resolved_datetime.fold,
        )
        ming = next(p for p in chart.palaces if p.name == "命宮")
        ziwei_ming_gan_zhi = ming.gan_zhi
        ziwei_major_stars = tuple(star.name for star in ming.major_stars)
        ziwei_five_elements_class = chart.five_elements_class
    except ValueError:
        pass

    heluo_hexagram: str | None = None
    heluo_yuan_tang: str | None = None
    try:
        heluo_chart = heluo.calculate_heluo(slot_birth)
        heluo_hexagram = heluo_chart.earlier_heaven.name
        heluo_yuan_tang = heluo_chart.earlier_heaven.line_name
    except ValueError:
        pass

    chenggu_weight_text: str | None = None
    try:
        chenggu_weight_text = chenggu.calculate_chenggu(slot_birth).weight_text
    except ValueError:
        pass

    return BirthHourRow(
        slot=slot,
        is_current=is_current,
        time_status=time_status,
        birth=slot_birth,
        fold=fold,
        four_pillars=four_pillars,
        ziwei_ming_gan_zhi=ziwei_ming_gan_zhi,
        ziwei_major_stars=ziwei_major_stars,
        ziwei_five_elements_class=ziwei_five_elements_class,
        heluo_hexagram=heluo_hexagram,
        heluo_yuan_tang=heluo_yuan_tang,
        chenggu_weight_text=chenggu_weight_text,
        western_ascendant_signs=western_ascendant_signs,
    )


def compare_birth_hours(
    birth: BirthData, *, ephemeris_path: str | Path | None = None
) -> tuple[BirthHourRow, ...]:
    """Build comparison rows for all 13 slots on birth's civil date and place."""
    if not isinstance(birth, BirthData):
        raise ValueError("birth must be a BirthData.")

    current_index = slot_index_for_hour(birth.local_datetime.hour)
    birth_date = birth.local_datetime.date()
    zone = ZoneInfo(birth.place.timezone)
    pending: list[
        tuple[BirthHourSlot, None, bool, Literal["nonexistent"], None, None]
        | tuple[BirthHourSlot, BirthData, bool, TimeStatus, int | None, tuple[datetime, datetime]]
    ] = []

    for slot in BIRTH_HOUR_SLOTS:
        is_current = slot.index == current_index
        if is_current:
            slot_birth = birth
            if _is_ambiguous(birth.local_datetime, birth.place.timezone):
                time_status: TimeStatus = "ambiguous"
                fold: int | None = birth.resolved_datetime.fold
            else:
                time_status = "ok"
                fold = None
        else:
            slot_local = datetime.combine(birth_date, time(slot.start_hour, 0))
            try:
                slot_birth = BirthData(slot_local, birth.place, birth.gender)
            except calendar_rules.NonexistentTimeError:
                pending.append((slot, None, False, "nonexistent", None, None))
                continue
            except calendar_rules.AmbiguousTimeError:
                slot_birth = BirthData(slot_local, birth.place, birth.gender, fold=0)
                time_status = "ambiguous"
                fold = 0
            else:
                time_status = "ok"
                fold = None

        pending.append(
            (slot, slot_birth, is_current, time_status, fold, _slot_utc_bounds(birth_date, slot, zone))
        )

    asc_by_utc: dict[datetime, str | None] = {}
    if ephemeris_path is not None:
        unique_instants = tuple(
            dict.fromkeys(
                instant
                for _, _, _, status, _, bounds in pending
                if status != "nonexistent" and bounds is not None
                for instant in bounds
            )
        )
        try:
            signs = western.placidus_ascendant_signs(
                unique_instants, birth.place, ephemeris_path=ephemeris_path
            )
        except ValueError:
            asc_by_utc = {}
        else:
            asc_by_utc = dict(zip(unique_instants, signs, strict=True))

    rows: list[BirthHourRow] = []
    for slot, slot_birth, is_current, time_status, fold, bounds in pending:
        if slot_birth is None or bounds is None:
            rows.append(_nonexistent_row(slot))
            continue
        start_sign = asc_by_utc.get(bounds[0])
        end_sign = asc_by_utc.get(bounds[1])
        ascendant_signs = (
            (start_sign, end_sign)
            if start_sign is not None and end_sign is not None
            else None
        )
        rows.append(
            _compute_row(
                slot,
                slot_birth,
                is_current=is_current,
                time_status=time_status,
                fold=fold,
                western_ascendant_signs=ascendant_signs,
            )
        )

    return tuple(rows)
