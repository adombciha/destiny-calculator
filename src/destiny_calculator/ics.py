"""RFC 5545 iCalendar (.ics) serialization for upcoming timing transitions."""

from collections.abc import Callable, Iterable
from datetime import UTC, datetime
import hashlib
import re

from .systems import TIMING_LEVELS
from .timing import TimingPeriod, TimingTransition, UpcomingTransitions

_PRODID = "-//Destiny Calculator//Upcoming Timing Transitions//ZH"
_CALNAME = "運限換運日期"
EMPTY_PREVIOUS = {"bazi": "尚未起運", "ziwei": "童限"}
_JYOTISH_LORDS = dict(
    zip(
        ("Lagna", "Sun", "Moon", "Mars", "Mercury", "Jupiter", "Venus", "Saturn", "Rahu", "Ketu"),
        ("上升", "太陽", "月亮", "火星", "水星", "木星", "金星", "土星", "羅喉", "計都"),
    )
)
_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def default_period_label(period: TimingPeriod) -> str:
    """Return the display label for a timing period without importing UI modules."""
    if period.method == "vimshottari":
        lords = getattr(period, "lords", None)
        if lords:
            return "／".join(_JYOTISH_LORDS.get(name, name) for name in lords)
        parts = [part.strip() for part in period.label.split("/")]
        if parts and all(part in _JYOTISH_LORDS for part in parts):
            return "／".join(_JYOTISH_LORDS[part] for part in parts)
    return period.label


def default_system_name(transition: TimingTransition) -> str:
    """Return the Traditional Chinese level name, falling back to the raw method key."""
    levels = TIMING_LEVELS.get(transition.method)
    if levels is not None and 1 <= transition.level <= len(levels):
        return levels[transition.level - 1]
    return transition.method


def transition_change_text(
    transition: TimingTransition,
    *,
    label_for: Callable[[TimingPeriod], str] = default_period_label,
) -> str:
    """Format a transition as '<previous> → <following>' with infant fallbacks."""
    before = (
        EMPTY_PREVIOUS.get(transition.method, "無")
        if transition.previous is None
        else label_for(transition.previous)
    )
    return f"{before} → {label_for(transition.following)}"


def _format_utc(value: datetime, *, field_name: str) -> str:
    if not isinstance(value, datetime) or value.utcoffset() is None:
        raise ValueError(f"{field_name} must be a timezone-aware datetime.")
    utc = value.astimezone(UTC)
    return f"{utc.year:04d}{utc.month:02d}{utc.day:02d}T{utc.hour:02d}{utc.minute:02d}{utc.second:02d}Z"


def _escape_text(value: str) -> str:
    normalized = value.replace("\r\n", "\n").replace("\r", "\n")
    cleaned = _CONTROL_CHARS.sub("", normalized)
    return (
        cleaned.replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\n", "\\n")
    )


def _fold_line(line: str, *, limit: int = 75) -> str:
    # RFC 5545 folds at 75 octets; split on character boundaries so UTF-8 sequences stay intact.
    chunks: list[str] = []
    current: list[str] = []
    size = 0
    for ch in line:
        ch_size = len(ch.encode("utf-8"))
        if current and size + ch_size > limit:
            chunks.append("".join(current))
            current = [" ", ch]
            size = 1 + ch_size
        else:
            current.append(ch)
            size += ch_size
    if current or not chunks:
        chunks.append("".join(current))
    return "\r\n".join(chunks)


def _event_uid(transition: TimingTransition, dtstart: str, seen: dict[str, int]) -> str:
    raw = "\x1f".join((transition.method, str(transition.level), dtstart, transition.following.label))
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]
    count = seen.get(digest, 0)
    seen[digest] = count + 1
    suffix = "" if count == 0 else f"-{count}"
    return f"{digest}{suffix}@destiny-calculator"


def export_transitions_ics(
    transitions: UpcomingTransitions | Iterable[TimingTransition],
    *,
    generated_at: datetime | None = None,
    label_for: Callable[[TimingPeriod], str] | None = None,
    system_name_for: Callable[[TimingTransition], str] | None = None,
) -> str:
    """Serialize timing transitions as an RFC 5545 UTF-8 .ics string without birth data."""
    stamp_dt = datetime.now(UTC) if generated_at is None else generated_at
    dtstamp = _format_utc(stamp_dt, field_name="generated_at")

    if isinstance(transitions, UpcomingTransitions):
        items: Iterable[TimingTransition] = transitions.transitions
    elif isinstance(transitions, (str, bytes, bytearray)):
        raise ValueError("transitions must be an UpcomingTransitions or iterable of TimingTransition.")
    else:
        try:
            items = iter(transitions)
        except TypeError as exc:
            raise ValueError(
                "transitions must be an UpcomingTransitions or iterable of TimingTransition."
            ) from exc

    resolve_label = default_period_label if label_for is None else label_for
    resolve_system = default_system_name if system_name_for is None else system_name_for

    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        f"PRODID:{_PRODID}",
        "CALSCALE:GREGORIAN",
        f"X-WR-CALNAME:{_escape_text(_CALNAME)}",
    ]
    seen: dict[str, int] = {}
    for item in items:
        if not isinstance(item, TimingTransition):
            raise ValueError("transitions must contain only TimingTransition instances.")
        dtstart = _format_utc(item.starts_at, field_name="starts_at")
        uid = _event_uid(item, dtstart, seen)
        summary = f"{resolve_system(item)}：{resolve_label(item.following)}"
        description = transition_change_text(item, label_for=resolve_label)
        lines.extend(
            (
                "BEGIN:VEVENT",
                f"UID:{uid}",
                f"DTSTAMP:{dtstamp}",
                f"DTSTART:{dtstart}",
                f"SUMMARY:{_escape_text(summary)}",
                f"DESCRIPTION:{_escape_text(description)}",
                "TRANSP:TRANSPARENT",
                "END:VEVENT",
            )
        )
    lines.append("END:VCALENDAR")
    return "\r\n".join(_fold_line(line) for line in lines) + "\r\n"
