"""Deterministic geographic rules: how precise a place is, when two places disagree, and which is best supported.

A geocoder returns a point even for a whole city. The rules below keep that point from being read as an address.
"""
import math
import re
from datetime import datetime

PLACE_CONFLICT_KM = 1.5
LEVELS = ["EXACT_LOCATION", "APPROXIMATE_LOCATION", "AREA_LEVEL", "CITY_LEVEL", "REGION_LEVEL"]
DEFAULT_RADIUS_KM = dict(zip(LEVELS, (0.1, 0.5, 2.5, 10.0, 100.0)))
_TYPES = {
    "APPROXIMATE_LOCATION": "road street residential footway path pedestrian square highway railway waterway river "
                            "motorway trunk primary secondary tertiary unclassified",
    "AREA_LEVEL": "suburb quarter neighbourhood neighborhood city_block borough district city_district hamlet postcode "
                  "industrial commercial locality isolated_dwelling farm allotments island islet natural water bay forest",
    "CITY_LEVEL": "city town village municipality",
    "REGION_LEVEL": "county state region province country state_district archipelago continent sea ocean political "
                    "administrative unknown",
}
_LEVEL_OF = {t: level for level, names in _TYPES.items() for t in names.split()}


def distance_km(a: dict, b: dict) -> float:
    la1, lo1, la2, lo2 = (math.radians(x) for x in (a["latitude"], a["longitude"], b["latitude"], b["longitude"]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 12742 * math.asin(math.sqrt(min(1.0, h)))


def valid(p: dict) -> bool:
    """A usable coordinate. Exactly 0,0 is what broken geocoders return, so it is refused."""
    try:
        la, lo = float(p["latitude"]), float(p["longitude"])
    except (KeyError, TypeError, ValueError):
        return False
    return math.isfinite(la) and math.isfinite(lo) and abs(la) <= 90 and abs(lo) <= 180 and (la, lo) != (0.0, 0.0)


def with_precision(p: dict) -> dict:
    """Adds level and radius_km. Named buildings and sites count as exact; everything else as an area."""
    if p.get("level") in LEVELS and p.get("radius_km") is not None:
        return p
    level = "EXACT_LOCATION" if p.get("precision") == "user_supplied" else _LEVEL_OF.get(p.get("precision") or "unknown", "EXACT_LOCATION")
    box = p.get("bbox")  # south, north, west, east
    radius = DEFAULT_RADIUS_KM[level]
    if box:
        half = distance_km({"latitude": box[0], "longitude": box[2]}, {"latitude": box[1], "longitude": box[3]}) / 2
        radius = round(max(half, 0.05), 2)
        if level == "EXACT_LOCATION" and radius > 2:  # a "site" this large is an area, whatever its tag says
            level = "AREA_LEVEL"
    return {**p, "level": level, "radius_km": radius}


def disagree(a: dict, b: dict) -> bool:
    """A street inside a city does not disagree with the city. Only a gap between the two areas is a conflict."""
    a, b = with_precision(a), with_precision(b)
    return distance_km(a, b) - a["radius_km"] - b["radius_km"] > PLACE_CONFLICT_KM


def mark_conflicts(points: list[dict]) -> tuple[list[dict], float]:
    """(points with `conflicts` set, largest distance between two places that disagree)."""
    points = [with_precision(p) for p in points if valid(p)]
    pairs = [(a, b) for i, a in enumerate(points) for b in points[:i] if disagree(a, b)]
    for p in points:
        p["conflicts"] = any(p is a or p is b for a, b in pairs)
    return points, max((distance_km(a, b) for a, b in pairs), default=0.0)


def primary(points: list[dict]) -> dict | None:
    """Best supported place, made more precise only by places that agree with it.

    A place named only in the submitted report is used only when no source gives one.
    """
    points = [with_precision(p) for p in points if valid(p)]
    pool = [p for p in points if p.get("source_keys")] or points
    if not pool:
        return None
    best = min(pool, key=lambda p: (-p.get("independent_groups", 0), p["radius_km"]))
    return min((p for p in pool if p is best or not disagree(p, best)), key=lambda p: p["radius_km"])


def location_status(points: list[dict]) -> str:
    best = primary(points)
    if not best:
        return "UNKNOWN"
    if any(p.get("conflicts") for p in points):
        return "CONFLICTING"
    return "AMBIGUOUS" if best.get("ambiguous") else with_precision(best)["level"]


_MONTHS = {m: i for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}
_MONTH = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"
_DATES = ((re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?{_MONTH},?\s+(\d{{4}})\b", re.I), (3, 2, 1)),
          (re.compile(rf"\b{_MONTH}\s+(\d{{1,2}})(?:st|nd|rd|th)?,?\s+(\d{{4}})\b", re.I), (3, 1, 2)))


def _written_date(text: str) -> str | None:
    """The day in wording such as "3 September 2025". Nothing is guessed when the year is missing."""
    for pattern, (y, m, d) in _DATES:
        if hit := pattern.search(text or ""):
            try:
                return datetime(int(hit[y]), _MONTHS[hit[m][:3].lower()], int(hit[d])).date().isoformat()
            except ValueError:
                return None
    return None


def normalize_times(times: list[dict]) -> list[dict]:
    """Repair what models often leave out: a date that is written in full, and the day of a bare "18:04".

    A bare hour is given a day only when every dated statement names the same one.
    """
    out = []
    for t in times:
        value = t.get("normalized_local_time")
        if not value and (day := _written_date(t.get("expression", ""))):
            value = day
        out.append({**t, "normalized_local_time": value})
    days = {v[:10] for t in out if re.match(r"\d{4}-\d\d-\d\d", v := t["normalized_local_time"] or "")}
    for t in out:
        if re.fullmatch(r"\d\d:\d\d(:\d\d)?", t["normalized_local_time"] or ""):
            day = _written_date(t.get("expression", "")) or (next(iter(days)) if len(days) == 1 else None)
            if day:
                t["normalized_local_time"] = f"{day}T{t['normalized_local_time']}"
    return out


def event_time(temporal: dict, reported_at: str | None) -> tuple[datetime | None, str | None, bool]:
    """(local time of the incident, basis, whether an hour is known). The date most sources give wins."""
    stated = []
    for t in normalize_times((temporal or {}).get("times", [])):
        try:
            value = t.get("normalized_local_time") or ""
            stated.append((datetime.fromisoformat(value).replace(tzinfo=None), "T" in value, bool(t.get("source_key"))))
        except ValueError:
            continue
    pool = [x for x in stated if x[2]] or stated
    if pool:
        days = [d.date() for d, _, _ in pool]
        day = max(sorted(set(days)), key=days.count)
        hours = sorted(d for d, hour, _ in pool if hour and d.date() == day)
        basis = "sources" if pool[0][2] else "report"
        return (hours[0], basis, True) if hours else (datetime.combine(day, datetime.min.time()), basis, False)
    if reported_at:
        when = datetime.fromisoformat(reported_at.replace("Z", "+00:00")).replace(tzinfo=None)
        return when, "report", (when.hour, when.minute) != (0, 0)
    return None, None, False


def short_name(p: dict) -> str:
    return re.split(r",", p.get("display_name") or p.get("name") or "Unknown place")[0]
