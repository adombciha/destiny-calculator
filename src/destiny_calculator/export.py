"""Serialize calculated charts without writing personal data to disk."""

import json
import platform
from dataclasses import fields, is_dataclass
from datetime import UTC, datetime

from .bazi import BaziChart
from .birthday_card import BirthdayCardChart
from .chenggu import ChengguChart
from .bazi import _flow_forecast as _bazi_flow_forecast
from .heluo import HeluoChart
from .jyotish import JyotishChart
from .ninestar import NineStarChart
from .qizheng import QizhengChart
from . import western_timing
from .systems import SYSTEM_CATALOG, system_of, system_status
from .time_utils import DEFAULT_FLOW_YEARS
from .tzolkin import TzolkinChart
from .timing import timing_bounds, timing_window
from .western import WesternChart
from .xiuyao import XiuyaoChart
from .ziwei import ZiweiChart
from .ziwei import _flow_forecast as _ziwei_flow_forecast


Chart = BaziChart | ZiweiChart | WesternChart | JyotishChart | QizhengChart | HeluoChart | NineStarChart | BirthdayCardChart | TzolkinChart | ChengguChart | XiuyaoChart


def _value(value):
    if isinstance(value, datetime):
        return value.isoformat()
    if is_dataclass(value):
        return {f.name: _value(getattr(value, f.name)) for f in fields(value)}
    if isinstance(value, (tuple, list)):
        return [_value(item) for item in value]
    if isinstance(value, dict):
        return {key: _value(item) for key, item in value.items()}
    return value


def export_report_json(
    charts: tuple[Chart, ...],
    *,
    errors: dict[str, str] | None = None,
    generated_at: datetime | None = None,
    ziwei_years: tuple[int, int] = DEFAULT_FLOW_YEARS,
    bazi_years: tuple[int, int] = DEFAULT_FLOW_YEARS,
    query_datetime: datetime | None = None,
    timing_years: tuple[int, int] | None = None,
) -> str:
    if not charts:
        raise ValueError("At least one calculated chart is required.")
    infos = [system_of(c) for c in charts]
    names = [i.name for i in infos]
    first = charts[0]
    timed = [c for c, i in zip(charts, infos) if i.uses_query]
    periods_requested = timing_years is not None or any(i.has_periods for i in infos)
    query = query_datetime if query_datetime is not None else (
        timed[0].query_datetime if timed else first.birth.resolved_datetime if periods_requested else None
    )
    if query is not None:
        if not isinstance(query, datetime) or query.utcoffset() is None:
            raise ValueError("query_datetime must include a timezone.")
        query = query.astimezone(first.birth.resolved_datetime.tzinfo)
        if query.astimezone(UTC) < first.birth.utc_datetime:
            raise ValueError("Query time cannot be earlier than birth time.")
    if any(c.birth != first.birth for c in charts) or any(
        c.query_datetime.astimezone(UTC) != query.astimezone(UTC) for c in timed
    ):
        raise ValueError("Charts must share the same birth data and query instant.")
    generated_at = generated_at or datetime.now(UTC)
    if (
        not isinstance(generated_at, datetime)
        or generated_at.tzinfo is None
        or generated_at.utcoffset() is None
    ):
        raise ValueError("generated_at must include a timezone.")
    errors = errors or {}
    results = {
        name: {"status": "not_requested"}
        for name in SYSTEM_CATALOG
        if name in ("bazi", "ziwei", "western") or name in names or name in errors
    }
    years = DEFAULT_FLOW_YEARS if timing_years is None else timing_years
    if periods_requested:
        _, horizon = timing_bounds(query, years)
    for chart, info in zip(charts, infos):
        name = info.name
        if results[name]["status"] != "not_requested":
            raise ValueError("A report cannot contain duplicate chart systems.")
        data = {f.name: _value(getattr(chart, f.name)) for f in fields(chart) if f.name not in ("birth", "periods")}
        timing_error = None
        if name == "bazi":
            data["flow_forecast"] = _value(_bazi_flow_forecast(chart, bazi_years))
        elif name == "ziwei":
            data["flow_forecast"] = _value(_ziwei_flow_forecast(chart, ziwei_years))
        elif name == "western":
            if periods_requested:
                try:
                    timing = western_timing.calculate_western_timing(chart, through=horizon)
                except ValueError as error:
                    timing_error = data["timing_error"] = str(error)
                else:
                    data["timing"] = {
                        **{f.name: _value(getattr(timing, f.name)) for f in fields(timing) if f.name != "periods"},
                        **_value(timing_window(timing.periods, query, years)),
                    }
        elif info.has_periods:
            data["timing"] = _value(timing_window(chart.periods, query, years))
        status = system_status(chart, timing_error=timing_error)
        results[name] = {"status": status.state, "data": data}
        if status.problems:
            results[name]["problems"] = dict(status.problems)
    for name in errors:
        if name not in results or results[name]["status"] != "not_requested":
            raise ValueError("Errors must name a supported system without a successful chart.")
        results[name] = {"status": "error"}
    birth = _value(first.birth)
    birth["utc_datetime"] = first.birth.utc_datetime.isoformat()
    birth["fold"] = first.birth.resolved_datetime.fold
    payload = {
        "schema_version": "destiny-report-v2",
        "generated_at": generated_at.isoformat(),
        "birth": birth,
        "query_datetime": query.isoformat() if query else None,
        "results": results,
        "errors": [
            {"system": name, "code": "calculation_failed", "message": message}
            for name, message in errors.items()
        ],
        "provenance": {
            "python": platform.python_version(),
            "timezone_database_version": None,
        },
    }
    return json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False)


def export_chart_json(
    chart: Chart,
    *,
    ziwei_years: tuple[int, int] = DEFAULT_FLOW_YEARS,
    bazi_years: tuple[int, int] = DEFAULT_FLOW_YEARS,
    query_datetime: datetime | None = None,
    timing_years: tuple[int, int] | None = None,
) -> str:
    return export_report_json(
        (chart,), ziwei_years=ziwei_years, bazi_years=bazi_years,
        query_datetime=query_datetime, timing_years=timing_years,
    )
