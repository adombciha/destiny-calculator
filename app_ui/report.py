"""Session report model shared by the Streamlit page and its UI tabs."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

# Look calculators up at call time: this module stays cached across Streamlit reruns,
# so names bound at import would ignore patches applied to the package.
import destiny_calculator as dc


# Lives in an imported module because Streamlit re-executes app.py on every run,
# which would otherwise create a distinct class object on each rerun.
@dataclass(frozen=True, slots=True)
class Report:
    """One calculation: who, for which moment, and each system's chart or error."""

    birth: dc.BirthData
    query: datetime
    charts: Mapping[str, object]
    errors: Mapping[str, str]


def adjacent_month_query(chart: dc.BaziChart | dc.ZiweiChart, direction: int) -> datetime | None:
    """The query time one flow month before (-1) or after (1) the chart's, or None if there is none."""
    if direction not in (-1, 1):
        raise ValueError("direction must be -1 or 1.")
    birth = chart.birth
    period = chart.flow_month
    calculator = dc.calculate_bazi if isinstance(chart, dc.BaziChart) else dc.calculate_ziwei
    if direction < 0 and period.starts_at.astimezone(UTC) <= birth.utc_datetime:
        return None
    target = (
        period.ends_at.astimezone(UTC)
        if direction > 0
        else period.starts_at.astimezone(UTC) - timedelta(seconds=1)
    )
    try:
        local = target.astimezone(birth.resolved_datetime.tzinfo)
        probe = calculator(birth, local.replace(tzinfo=None), fold=local.fold)
        target = max(probe.flow_month.starts_at.astimezone(UTC), birth.utc_datetime)
        local = target.astimezone(birth.resolved_datetime.tzinfo)
        return birth.resolve_query_time(local.replace(tzinfo=None), fold=local.fold)
    except ValueError:
        return None


def day_query(report: Report, day: date) -> datetime:
    """The query time on another day at the same clock time; ValueError if that time is unusable."""
    birth = report.birth
    local = datetime.combine(day, report.query.time())
    if local == report.query.replace(tzinfo=None):
        return report.query
    if local <= birth.local_datetime and day == birth.local_datetime.date():
        return birth.resolved_datetime
    return birth.resolve_query_time(local)


def move_query(
    report: Report,
    target: datetime,
    calculate: Callable[..., tuple[Mapping[str, object], Mapping[str, str]]],
    *,
    labels: Mapping[str, str],
    required: str | None = None,
) -> Report:
    """A new Report at the target time; ValueError if the move counts as failed."""
    charts, errors = calculate(report.birth, target, natal_charts=report.charts)
    if required is not None and required not in charts:
        raise ValueError(errors[required])
    if not charts and errors:
        raise ValueError("；".join(f"{labels[name]}：{error}" for name, error in errors.items()))
    return Report(report.birth, target, charts, errors)
