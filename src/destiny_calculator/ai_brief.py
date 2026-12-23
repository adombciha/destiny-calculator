"""Compact chart summary sent to a language model together with the user's question.

The full report is far too large for a prompt (the demo chart's merged JSON is ~390K
characters), so this keeps the natal core, the current luck periods, and extra detail
for the palaces that matter to the chosen topic. Coordinates are never included.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
import json

from .calendar_rules import solar_to_lunar
from .export import export_chart_json
from .models import BirthData
from .systems import PART_LABELS, system_status
from .western import format_zodiac
from .ziwei import lunar_month_label

TOPICS: dict[str, tuple[str, ...]] = {
    "整體": (
        "請依這張命盤，整理我的個性特質、優勢與需要留意的地方。",
        "請說明這張命盤最突出的三個結構，以及它們代表的意義。",
        "依目前的大運與大限，我這幾年整體的重點是什麼？",
    ),
    "事業": (
        "依這張命盤，我適合什麼樣的工作型態與產業？",
        "目前的大運與流年，對我的事業發展有什麼提示？",
        "我在職場上的優勢與容易遇到的阻礙是什麼？",
    ),
    "感情": (
        "依這張命盤，我在感情中的特質與適合的相處模式是什麼？",
        "目前的大運與流年，對感情與婚姻有什麼提示？",
        "我在人際與伴侶關係上需要留意什麼？",
    ),
    "財運": (
        "依這張命盤，我的理財與賺錢方式有什麼特點？",
        "目前的大運與流年，對財務有什麼提示？",
        "我適合穩健累積還是積極投資？請說明命盤上的依據。",
    ),
    "健康": (
        "依這張命盤，我在身體與作息上需要留意哪些方面？",
        "目前的大運與流年，健康方面有什麼提示？",
        "請依五行與疾厄宮，說明適合我的調養方向。",
    ),
    "流年": (
        "請說明今年流年對我的整體影響與重點月份。",
        "接下來三年的流年各有什麼重點？",
        "今年流年與本命之間的合沖刑害代表什麼？",
    ),
}
DEFAULT_TOPIC = "整體"

# Extra Ziwei palaces (with their minor stars) that each topic needs.
FOCUS_PALACES: dict[str, tuple[str, ...]] = {
    "整體": ("命宮", "遷移", "福德"),
    "事業": ("官祿", "遷移", "交友"),
    "感情": ("夫妻", "福德", "子女"),
    "財運": ("財帛", "田宅", "福德"),
    "健康": ("疾厄", "命宮", "父母"),
    "流年": ("命宮", "官祿", "財帛"),
}

# The demo chart's brief is ~2K characters (~1.5K tokens on qwen3.5:4b); this cap keeps
# any chart well inside a 32K-token local model with room left for the answer.
MAX_BRIEF_CHARS = 16_000
# Sections dropped, in this order, when the brief is still too long.
_DROP_ORDER = ("西洋占星", "未來流年", "今年流月", "重點宮位")
_FORECAST_YEARS = 3


def _data(chart, query, years=(0, 0)) -> dict:
    report = json.loads(export_chart_json(chart, query_datetime=query, ziwei_years=years, bazi_years=years))
    # "partial": e.g. a western chart above the polar circle, where the houses cannot be drawn.
    return next(r["data"] for r in report["results"].values() if r.get("status") in ("ok", "partial"))


def _pillar(p: dict) -> dict:
    return {"干支": p["gan_zhi"], "天干十神": p["stem_ten_god"], "藏干十神": p["hidden_ten_gods"]}


def _relations(items) -> list[str]:
    return [f"{r['kind']}：{'、'.join(r['positions'])}（{''.join(r['characters'])}）" for r in items or ()]


def _period(p: dict) -> dict:
    return {"干支": p["pillar"]["gan_zhi"], "十神": p["pillar"]["stem_ten_god"],
            "起": p["starts_at"][:10], "迄": p["ends_at"][:10], "合沖刑害": _relations(p.get("relations"))}


def _stars(stars) -> list[str]:
    return [s["name"] + (s["brightness"] or "") + (f"化{s['mutagen']}" if s["mutagen"] else "") for s in stars]


def _this_year_and_later(d: dict) -> tuple[list[dict], list[dict]]:
    forecast = d.get("flow_forecast") or {}
    start = datetime.fromisoformat(d["flow_year"]["starts_at"])
    end = datetime.fromisoformat(d["flow_year"]["ends_at"])
    months = [
        m for m in forecast.get("months", [])
        if start <= datetime.fromisoformat(m["starts_at"]) < end
    ]
    years = [
        y for y in forecast.get("years", [])
        if datetime.fromisoformat(y["starts_at"]) >= end
    ]
    return months, years


def _bazi(chart, query, topic) -> tuple[dict, list[dict], list[dict]]:
    # Look back one year so earlier months of the current flow year are included.
    years = (1, _FORECAST_YEARS) if topic == "流年" else (0, 0)
    d = _data(chart, query, years)
    section = {
        "四柱": {name: _pillar(d[key]) for name, key in (("年", "year"), ("月", "month"), ("日", "day"), ("時", "hour"))},
        "本命合沖刑害": _relations(d["relations"]),
        "目前大運": _period(d["current_luck"]) if d.get("current_luck") else None,
        "流年": _period(d["flow_year"]),
        "流月": _period(d["flow_month"]),
    }
    raw_months, raw_years = _this_year_and_later(d)
    months = [_period(m) for m in raw_months]
    forecast = [_period(y) for y in raw_years]
    return section, months, forecast


def _palace_roles(layer: dict, palaces: list) -> dict:
    # layer["palace_names"][i] is the role the natal palace at index i plays in that layer.
    return {p["name"]: role for p, role in zip(palaces, layer["palace_names"]) if role in ("命宮", "官祿", "財帛", "夫妻", "疾厄")}


def _ziwei(chart, query, topic) -> tuple[dict, dict, list[dict], list[dict]]:
    # Look back one year so earlier months of the current flow year are included.
    years = (1, _FORECAST_YEARS) if topic == "流年" else (0, 0)
    d = _data(chart, query, years)
    palaces = d["palaces"]
    luck = (
        {"干支": d["current_luck"]["gan_zhi"], "四化": d["current_luck"]["mutagens"],
         "宮位對應": _palace_roles(d["current_luck"], palaces)}
        if d.get("current_luck") else None
    )
    # Before the first 大限 the engine's current_luck is the 童限, as the page labels it.
    childhood = d["is_childhood"]
    section = {
        "農曆生日": d["lunar_date"], "命主": d["soul"], "身主": d["body"], "五行局": d["five_elements_class"],
        "虛歲": d["nominal_age"],
        "十二宮": {
            p["name"]: {"干支": p["gan_zhi"], "主星": _stars(p["major_stars"]), "身宮": p["is_body_palace"] or None}
            for p in palaces
        },
        "目前大限": None if childhood else luck,
        **({"目前童限": luck} if childhood else {}),
        "流年": {"干支": d["flow_year"]["gan_zhi"], "四化": d["flow_year"]["mutagens"],
               "宮位對應": _palace_roles(d["flow_year"], palaces)},
    }
    focus = {
        p["name"]: {"輔星": _stars(p["minor_stars"]), "雜曜": _stars(p["adjective_stars"])}
        for p in palaces if p["name"] in FOCUS_PALACES[topic]
    }
    raw_months, raw_years = _this_year_and_later(d)
    months = [
        {
            "月": lunar_month_label(solar_to_lunar(datetime.fromisoformat(m["starts_at"]).date())),
            "干支": m["gan_zhi"],
            "四化": m["mutagens"],
            "命宮": palaces[m["palace_names"].index("命宮")]["name"],
            "起": m["starts_at"][:10],
            "迄": m["ends_at"][:10],
        }
        for m in raw_months
    ]
    forecast = [{"干支": y["gan_zhi"], "四化": y["mutagens"]} for y in raw_years]
    return section, focus, months, forecast


def _western(chart, query) -> dict:
    d = _data(chart, query)
    angle = lambda x: None if x is None else format_zodiac(x)  # None when houses failed
    return {
        "上升": angle(d["ascendant"]),
        "天頂": angle(d["midheaven"]),
        "行星": [f"{p['name']} {format_zodiac(p['longitude'])}" + (f" 第{p['house']}宮" if p.get("house") else "")
               + ("（逆行）" if p["retrograde"] else "") for p in d["planets"]],
    }


def build_brief(
    birth: BirthData,
    query: datetime,
    charts: Mapping[str, object],
    errors: Mapping[str, str],
    topic: str = DEFAULT_TOPIC,
    *,
    limit: int = MAX_BRIEF_CHARS,
) -> str:
    """Return the compact chart for `birth`, `query`, `charts` and `errors` as JSON text."""
    topic = topic if topic in TOPICS else DEFAULT_TOPIC
    # A manual place name is free text the user typed, so only known city names go out.
    manual = birth.place.name not in _known_cities()
    brief: dict = {
        "想問的方向": topic,
        "出生": {
            "當地時間": birth.resolved_datetime.isoformat(timespec="minutes"),
            "地點": None if manual else birth.place.name,
            "時區": birth.place.timezone,
            "傳統排運性別": "男" if birth.gender == "male" else "女",
        },
        "查詢時間": query.isoformat(timespec="minutes"),
    }
    months: dict = {}
    forecast: dict = {}
    if "bazi" in charts:
        brief["八字"], bazi_months, forecast["八字"] = _bazi(charts["bazi"], query, topic)
        if bazi_months:
            months["八字"] = bazi_months
    if "ziwei" in charts:
        brief["紫微斗數"], brief["重點宮位"], ziwei_months, forecast["紫微斗數"] = _ziwei(charts["ziwei"], query, topic)
        if ziwei_months:
            months["紫微斗數"] = ziwei_months
    if months:
        brief["今年流月"] = months
    if any(forecast.values()):
        brief["未來流年"] = forecast
    if "western" in charts:
        brief["西洋占星"] = _western(charts["western"], query)
    for name, key in (("bazi", "八字"), ("ziwei", "紫微斗數"), ("western", "西洋占星")):
        problems = system_status(charts[name]).problems if name in charts else {}
        if problems:
            brief[key]["無法計算的部分"] = {PART_LABELS[p]: reason for p, reason in problems.items()}
    missing = [name for name in ("bazi", "ziwei", "western") if name in errors]
    if missing:
        brief["無法計算"] = {name: errors[name] for name in missing}

    dropped = []
    text = _dump(brief)
    for key in _DROP_ORDER:
        if len(text) <= limit:
            break
        if brief.pop(key, None) is not None:
            dropped.append(key)
            brief["因長度省略"] = dropped
            text = _dump(brief)
    if len(text) > limit:
        brief["仍超過長度上限"] = True
        text = _dump(brief)
    return text


def _dump(brief: dict) -> str:
    return json.dumps(brief, ensure_ascii=False, separators=(",", ":"))


def _known_cities() -> set[str]:
    from .cities import list_cities

    return {c.name for c in list_cities()}
