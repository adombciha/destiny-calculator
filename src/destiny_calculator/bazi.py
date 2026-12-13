"""BaZi charts with local civil days and UTC+8 solar-term boundaries."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta, timezone
from importlib.metadata import version
from itertools import combinations

from lunar_python import Lunar, Solar
from lunar_python.util import LunarUtil

from .models import BirthData
from .time_utils import MAX_FLOW_YEARS, shift_local_years, validate_flow_years

CALENDAR_TIMEZONE = timezone(timedelta(hours=8))
TRADITIONAL = str.maketrans({"财": "財", "伤": "傷", "杀": "殺"})

HEAVENLY_STEMS = frozenset("甲乙丙丁戊己庚辛壬癸")
EARTHLY_BRANCHES = frozenset("子丑寅卯辰巳午未申酉戌亥")

STEM_COMBINATIONS = frozenset({
    frozenset({"甲", "己"}),
    frozenset({"乙", "庚"}),
    frozenset({"丙", "辛"}),
    frozenset({"丁", "壬"}),
    frozenset({"戊", "癸"}),
})
STEM_CLASHES = frozenset({
    frozenset({"甲", "庚"}),
    frozenset({"乙", "辛"}),
    frozenset({"丙", "壬"}),
    frozenset({"丁", "癸"}),
})
BRANCH_SIX_COMBINATIONS = frozenset({
    frozenset({"子", "丑"}),
    frozenset({"寅", "亥"}),
    frozenset({"卯", "戌"}),
    frozenset({"辰", "酉"}),
    frozenset({"巳", "申"}),
    frozenset({"午", "未"}),
})
BRANCH_SIX_CLASHES = frozenset({
    frozenset({"子", "午"}),
    frozenset({"丑", "未"}),
    frozenset({"寅", "申"}),
    frozenset({"卯", "酉"}),
    frozenset({"辰", "戌"}),
    frozenset({"巳", "亥"}),
})
BRANCH_THREE_COMBINATIONS = frozenset({
    frozenset({"申", "子", "辰"}),
    frozenset({"亥", "卯", "未"}),
    frozenset({"寅", "午", "戌"}),
    frozenset({"巳", "酉", "丑"}),
})
BRANCH_THREE_MEETINGS = frozenset({
    frozenset({"寅", "卯", "辰"}),
    frozenset({"巳", "午", "未"}),
    frozenset({"申", "酉", "戌"}),
    frozenset({"亥", "子", "丑"}),
})
BRANCH_PAIR_PUNISHMENTS = frozenset({
    frozenset({"寅", "巳"}),
    frozenset({"巳", "申"}),
    frozenset({"寅", "申"}),
    frozenset({"丑", "戌"}),
    frozenset({"戌", "未"}),
    frozenset({"丑", "未"}),
    frozenset({"子", "卯"}),
})
BRANCH_SELF_PUNISHMENTS = frozenset({"辰", "午", "酉", "亥"})
BRANCH_SIX_HARMS = frozenset({
    frozenset({"子", "未"}),
    frozenset({"丑", "午"}),
    frozenset({"寅", "巳"}),
    frozenset({"卯", "辰"}),
    frozenset({"申", "亥"}),
    frozenset({"酉", "戌"}),
})


@dataclass(frozen=True, slots=True)
class Pillar:
    gan_zhi: str
    hidden_stems: tuple[str, ...]
    elements: tuple[str, str]
    stem_ten_god: str
    hidden_ten_gods: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class BaziRelation:
    kind: str
    positions: tuple[str, ...]
    characters: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class BaziPeriod:
    pillar: Pillar
    starts_at: datetime
    ends_at: datetime
    relations: tuple[BaziRelation, ...] = ()


@dataclass(frozen=True, slots=True)
class BaziChart:
    birth: BirthData
    year: Pillar
    month: Pillar
    day: Pillar
    hour: Pillar
    luck_forward: bool
    luck_start_offset: tuple[int, int, int, int]
    luck_starts_at: datetime
    luck_periods: tuple[BaziPeriod, ...]
    query_datetime: datetime
    current_luck: BaziPeriod | None
    flow_year: BaziPeriod
    flow_month: BaziPeriod
    engine_version: str
    rules_version: str = "bazi-v1"
    relations: tuple[BaziRelation, ...] = ()


def _solar(value: datetime) -> Solar:
    return Solar.fromYmdHms(
        value.year, value.month, value.day, value.hour, value.minute, value.second
    )


def _calendar_datetime(solar: Solar) -> datetime:
    return datetime(
        solar.getYear(), solar.getMonth(), solar.getDay(),
        solar.getHour(), solar.getMinute(), solar.getSecond(),
        tzinfo=CALENDAR_TIMEZONE,
    )


def _normalize_pillar_entry(label: str, item: Pillar | str) -> tuple[str, str, str]:
    if not isinstance(label, str) or not label.strip():
        raise ValueError("pillar label must be a non-empty string.")
    clean_label = label.strip()
    if len(clean_label) > 1 and clean_label.endswith("柱"):
        clean_label = clean_label[:-1]
    if isinstance(item, Pillar):
        gan_zhi = item.gan_zhi
    elif isinstance(item, str):
        gan_zhi = item
    else:
        raise ValueError("pillar value must be a Pillar or a two-character gan-zhi string.")
    if len(gan_zhi) != 2 or gan_zhi[0] not in HEAVENLY_STEMS or gan_zhi[1] not in EARTHLY_BRANCHES:
        raise ValueError(f"invalid gan-zhi value: {gan_zhi!r}")
    return clean_label, gan_zhi[0], gan_zhi[1]


def find_bazi_relations(
    pillars: Iterable[tuple[str, Pillar | str]],
) -> tuple[BaziRelation, ...]:
    """Detect stem and branch combinations, clashes, punishments, and harms."""
    entries = tuple(_normalize_pillar_entry(label, item) for label, item in pillars)
    relations: list[BaziRelation] = []
    seen: set[tuple[str, tuple[str, ...]]] = set()

    def _add(kind: str, positions: tuple[str, ...], characters: tuple[str, ...]) -> None:
        key = (kind, positions)
        if key not in seen:
            seen.add(key)
            relations.append(BaziRelation(kind=kind, positions=positions, characters=characters))

    # Pairwise stem relations.
    for (label_a, stem_a, _), (label_b, stem_b, _) in combinations(entries, 2):
        pair = frozenset({stem_a, stem_b})
        positions = (f"{label_a}干", f"{label_b}干")
        chars = (stem_a, stem_b)
        if pair in STEM_COMBINATIONS:
            _add("天干五合", positions, chars)
        if pair in STEM_CLASHES:
            _add("天干相沖", positions, chars)

    # Pairwise branch relations.
    for (label_a, _, branch_a), (label_b, _, branch_b) in combinations(entries, 2):
        pair = frozenset({branch_a, branch_b})
        positions = (f"{label_a}支", f"{label_b}支")
        chars = (branch_a, branch_b)
        if pair in BRANCH_SIX_COMBINATIONS:
            _add("六合", positions, chars)
        if pair in BRANCH_SIX_CLASHES:
            _add("六沖", positions, chars)
        if (branch_a == branch_b and branch_a in BRANCH_SELF_PUNISHMENTS) or (
            pair in BRANCH_PAIR_PUNISHMENTS
        ):
            _add("相刑", positions, chars)
        if pair in BRANCH_SIX_HARMS:
            _add("六害", positions, chars)

    # Three-branch relations (all three distinct branches must be present).
    for (label_a, _, branch_a), (label_b, _, branch_b), (label_c, _, branch_c) in combinations(
        entries, 3
    ):
        triple = frozenset({branch_a, branch_b, branch_c})
        if len(triple) != 3:
            continue
        positions = (f"{label_a}支", f"{label_b}支", f"{label_c}支")
        chars = (branch_a, branch_b, branch_c)
        if triple in BRANCH_THREE_COMBINATIONS:
            _add("三合局", positions, chars)
        if triple in BRANCH_THREE_MEETINGS:
            _add("三會", positions, chars)

    return tuple(relations)


def _period_relations(
    natal_pillars: tuple[tuple[str, Pillar], ...],
    label: str,
    period: BaziPeriod,
) -> tuple[BaziRelation, ...]:
    target_positions = (f"{label}干", f"{label}支")
    return tuple(
        relation
        for relation in find_bazi_relations((*natal_pillars, (label, period.pillar)))
        if any(pos in target_positions for pos in relation.positions)
    )


def _with_period_relations(
    period: BaziPeriod,
    natal_pillars: tuple[tuple[str, Pillar], ...],
    label: str,
) -> BaziPeriod:
    return BaziPeriod(
        pillar=period.pillar,
        starts_at=period.starts_at,
        ends_at=period.ends_at,
        relations=_period_relations(natal_pillars, label, period),
    )


def _pillar(gan_zhi: str, day_stem: str) -> Pillar:
    stem, branch = gan_zhi
    hidden = tuple(LunarUtil.ZHI_HIDE_GAN[branch])
    return Pillar(
        gan_zhi=gan_zhi,
        hidden_stems=hidden,
        elements=(LunarUtil.WU_XING_GAN[stem], LunarUtil.WU_XING_ZHI[branch]),
        stem_ten_god=LunarUtil.SHI_SHEN[day_stem + stem].translate(TRADITIONAL),
        hidden_ten_gods=tuple(
            LunarUtil.SHI_SHEN[day_stem + item].translate(TRADITIONAL) for item in hidden
        ),
    )


def _li_chun(year: int) -> Solar:
    return Solar.fromYmd(year, 7, 1).getLunar().getJieQiTable()["立春"]


def _flow_year(query: datetime, lunar: Lunar, day_stem: str) -> BaziPeriod:
    year = lunar.getSolar().getYear()
    spring = _calendar_datetime(_li_chun(year))
    if query.astimezone(UTC) < spring.astimezone(UTC):
        start, end = _calendar_datetime(_li_chun(year - 1)), spring
    else:
        start, end = spring, _calendar_datetime(_li_chun(year + 1))
    return BaziPeriod(
        _pillar(lunar.getEightChar().getYear(), day_stem),
        start.astimezone(query.tzinfo), end.astimezone(query.tzinfo),
    )


def _flow_month(query: datetime, lunar: Lunar, day_stem: str) -> BaziPeriod:
    return BaziPeriod(
        _pillar(lunar.getEightChar().getMonth(), day_stem),
        _calendar_datetime(lunar.getPrevJie().getSolar()).astimezone(query.tzinfo),
        _calendar_datetime(lunar.getNextJie().getSolar()).astimezone(query.tzinfo),
    )


def _flow_forecast(
    chart: BaziChart, years: tuple[int, int]
) -> dict[str, datetime | list[BaziPeriod]]:
    before, after = validate_flow_years(
        years, f"BaZi forecast needs two whole year counts between 0 and {MAX_FLOW_YEARS}."
    )
    query = chart.query_datetime
    zone = query.tzinfo
    requested_start = shift_local_years(query, -before)
    requested_end = shift_local_years(query, after)
    start = max(requested_start.astimezone(UTC), chart.birth.utc_datetime)
    end = min(requested_end.astimezone(UTC), datetime(2100, 1, 1, tzinfo=zone).astimezone(UTC))
    annual, monthly, luck = [], [], []
    if start < end:
        luck = [
            period for period in chart.luck_periods
            if period.starts_at.astimezone(UTC) < end and period.ends_at.astimezone(UTC) > start
        ]
        natal_pillars = (
            ("年", chart.year),
            ("月", chart.month),
            ("日", chart.day),
            ("時", chart.hour),
        )
        day_stem = chart.day.gan_zhi[0]
        cursor = start
        while cursor < end:
            local_cursor = cursor.astimezone(zone)
            lunar = _solar(cursor.astimezone(CALENDAR_TIMEZONE)).getLunar()
            if not annual or annual[-1].ends_at.astimezone(UTC) <= cursor:
                annual.append(
                    _with_period_relations(
                        _flow_year(local_cursor, lunar, day_stem), natal_pillars, "流年"
                    )
                )
            month = _with_period_relations(
                _flow_month(local_cursor, lunar, day_stem), natal_pillars, "流月"
            )
            monthly.append(month)
            next_cursor = month.ends_at.astimezone(UTC)
            if next_cursor <= cursor:
                raise ValueError("BaZi forecast did not advance to the next solar term.")
            cursor = next_cursor

    return {
        "requested_starts_at": requested_start,
        "requested_ends_at": requested_end,
        "starts_at": start.astimezone(zone),
        "ends_at": end.astimezone(zone),
        "years": annual,
        "months": monthly,
        "luck_periods": luck,
    }


def calculate_bazi(
    birth: BirthData,
    query_datetime: datetime | None = None,
    *,
    fold: int | None = None,
) -> BaziChart:
    if not isinstance(birth, BirthData):
        raise ValueError("birth must be a BirthData.")
    query = birth.resolve_query_time(query_datetime, fold=fold)
    local_eight = _solar(birth.resolved_datetime).getLunar().getEightChar()
    local_eight.setSect(2)

    # The engine's solar terms are fixed UTC+8, not historical Asia/Shanghai time.
    calendar_birth = birth.utc_datetime.astimezone(CALENDAR_TIMEZONE)
    calendar_eight = _solar(calendar_birth).getLunar().getEightChar()
    calendar_eight.setSect(2)
    day_stem = local_eight.getDayGan()
    year_pillar = _pillar(calendar_eight.getYear(), day_stem)
    month_pillar = _pillar(calendar_eight.getMonth(), day_stem)
    day_pillar = _pillar(local_eight.getDay(), day_stem)
    hour_pillar = _pillar(local_eight.getTime(), day_stem)
    natal_pillars = (
        ("年", year_pillar),
        ("月", month_pillar),
        ("日", day_pillar),
        ("時", hour_pillar),
    )

    yun = calendar_eight.getYun(1 if birth.gender == "male" else 0, 2)
    start_solar = yun.getStartSolar()
    zone = birth.resolved_datetime.tzinfo
    luck_periods = []
    for cycle in yun.getDaYun((2100 - calendar_birth.year) // 10 + 2)[1:]:
        index = cycle.getIndex() - 1
        starts_at = _calendar_datetime(start_solar.nextYear(index * 10)).astimezone(zone)
        ends_at = _calendar_datetime(start_solar.nextYear((index + 1) * 10)).astimezone(zone)
        if starts_at.year > 2099:
            break
        luck_periods.append(
            _with_period_relations(
                BaziPeriod(_pillar(cycle.getGanZhi(), day_stem), starts_at, ends_at),
                natal_pillars,
                "大運",
            )
        )
    query_utc = query.astimezone(UTC)
    current_luck = next(
        (
            period for period in luck_periods
            if period.starts_at.astimezone(UTC) <= query_utc < period.ends_at.astimezone(UTC)
        ),
        None,
    )

    query_lunar = _solar(query.astimezone(CALENDAR_TIMEZONE)).getLunar()

    return BaziChart(
        birth=birth,
        year=year_pillar,
        month=month_pillar,
        day=day_pillar,
        hour=hour_pillar,
        luck_forward=yun.isForward(),
        luck_start_offset=(
            yun.getStartYear(), yun.getStartMonth(), yun.getStartDay(), yun.getStartHour()
        ),
        luck_starts_at=_calendar_datetime(start_solar).astimezone(zone),
        luck_periods=tuple(luck_periods),
        query_datetime=query,
        current_luck=current_luck,
        flow_year=_with_period_relations(
            _flow_year(query, query_lunar, day_stem), natal_pillars, "流年"
        ),
        flow_month=_with_period_relations(
            _flow_month(query, query_lunar, day_stem), natal_pillars, "流月"
        ),
        engine_version=version("lunar-python"),
        relations=find_bazi_relations(natal_pillars),
    )
