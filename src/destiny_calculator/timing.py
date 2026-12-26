"""Shared interval representation for natal timing methods."""

from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime

from .calendar_rules import LAST_YEAR, local_midnight, shift_local_years
from .time_utils import MAX_FLOW_YEARS, validate_flow_years


@dataclass(frozen=True, slots=True)
class TimingPeriod:
    method: str
    level: int
    label: str
    starts_at: datetime
    ends_at: datetime


@dataclass(frozen=True, slots=True)
class TimingWindow:
    starts_at: datetime
    ends_at: datetime
    current: tuple[TimingPeriod, ...]
    periods: tuple[TimingPeriod, ...]


@dataclass(frozen=True, slots=True)
class TimingTransition:
    method: str
    level: int
    starts_at: datetime
    previous: TimingPeriod | None
    following: TimingPeriod
    days_away: int


@dataclass(frozen=True, slots=True)
class UpcomingTransitions:
    starts_at: datetime
    requested_ends_at: datetime
    ends_at: datetime
    truncated: bool
    transitions: tuple[TimingTransition, ...]


def _require_aware_query(query: datetime) -> None:
    if not isinstance(query, datetime) or query.utcoffset() is None:
        raise ValueError("Timing query must include a timezone.")


def _validate_horizon_years(years: int) -> None:
    if type(years) is not int or not 1 <= years <= MAX_FLOW_YEARS:
        raise ValueError(f"Timing years must be an integer between 1 and {MAX_FLOW_YEARS}.")


def timing_bounds(query: datetime, years: tuple[int, int]) -> tuple[datetime, datetime]:
    _require_aware_query(query)
    before, after = validate_flow_years(
        years, f"Timing years must be two integers between 0 and {MAX_FLOW_YEARS}."
    )
    return shift_local_years(query, -before), shift_local_years(query, after)


def upcoming_end(query: datetime, years: int) -> datetime:
    _require_aware_query(query)
    _validate_horizon_years(years)
    requested = shift_local_years(query, years)
    limit = local_midnight(date(LAST_YEAR + 1, 1, 1), query.tzinfo)
    return min(requested, limit, key=lambda t: t.astimezone(UTC))


def upcoming_transitions(
    periods: Iterable[TimingPeriod],
    query: datetime,
    years: int,
    *,
    methods: Collection[str] | None = None,
    max_level: int | None = 1,
    method_order: Sequence[str] | None = None,
) -> UpcomingTransitions:
    _require_aware_query(query)
    _validate_horizon_years(years)
    if max_level is not None and (type(max_level) is not int or max_level < 1):
        raise ValueError("max_level must be a positive integer or None.")

    zone = query.tzinfo
    query_utc = query.astimezone(UTC)
    requested_end = shift_local_years(query, years)
    requested_end_utc = requested_end.astimezone(UTC)
    limit = local_midnight(date(LAST_YEAR + 1, 1, 1), zone)
    limit_utc = limit.astimezone(UTC)
    truncated = requested_end_utc >= limit_utc
    ends_at = max(query, limit, key=lambda t: t.astimezone(UTC)) if truncated else requested_end

    allowed_methods = None if methods is None else set(methods)
    seen_order: dict[str, int] = {}
    groups: dict[tuple[str, int], list[TimingPeriod]] = {}
    for period in periods:
        if period.method not in seen_order:
            seen_order[period.method] = len(seen_order)
        if allowed_methods is not None and period.method not in allowed_methods:
            continue
        if max_level is not None and period.level > max_level:
            continue
        groups.setdefault((period.method, period.level), []).append(period)

    rank = (
        {name: idx for idx, name in enumerate(method_order)}
        if method_order is not None
        else seen_order
    )

    items: list[TimingTransition] = []
    for (method, level), group in groups.items():
        group.sort(key=lambda p: p.starts_at.astimezone(UTC))
        for idx, period in enumerate(group):
            start_utc = period.starts_at.astimezone(UTC)
            if start_utc <= query_utc:
                continue
            if start_utc > requested_end_utc or start_utc >= limit_utc:
                break
            previous = (
                group[idx - 1]
                if idx > 0 and group[idx - 1].ends_at.astimezone(UTC) == start_utc
                else None
            )
            local_start = period.starts_at.astimezone(zone)
            days_away = max(0, (local_start.date() - query.date()).days)
            items.append(TimingTransition(method, level, local_start, previous, period, days_away))

    items.sort(key=lambda t: (t.starts_at.astimezone(UTC), rank.get(t.method, len(rank)), t.method, t.level))
    return UpcomingTransitions(query, requested_end, ends_at, truncated, tuple(items))


def timing_window(
    periods: tuple[TimingPeriod, ...], query: datetime, years: tuple[int, int]
) -> TimingWindow:
    start, end = timing_bounds(query, years)
    instant, start_utc, end_utc = (value.astimezone(UTC) for value in (query, start, end))
    current, visible = [], []
    for period in periods:
        left, right = period.starts_at.astimezone(UTC), period.ends_at.astimezone(UTC)
        active = left <= instant < right
        if active:
            current.append(period)
        if active or (left < end_utc and right > start_utc):
            visible.append(period)
    return TimingWindow(start, end, tuple(current), tuple(visible))
