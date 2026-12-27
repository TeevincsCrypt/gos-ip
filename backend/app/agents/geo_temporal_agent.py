"""Agent 3. The model reads places and times; geocoding, distances and conflicts are computed."""
import re
from datetime import datetime

from ..schemas.agents import GeoTemporalOutput
from ..services.geography import distance_km, mark_conflicts, normalize_times, primary
from ..tools.geocoding import GeocodingError, geocode
from .base import AgentContext, AgentResult, relevant_passages, report_block, untrusted

SYSTEM = """You are the Geo-Temporal Agent of an incident investigation system.
List where and when the incident is said to have happened, according to the report and each source.
- places: places given as the incident's location, or that a source rules out. Every source that
  locates the incident needs its own entry with its own source_key, even when sources agree; the report needs one with null.
  geocoding_query: the place name plus its city and country when known. source_key: the source, or null for the report.
  stance: happened_here if that source says the incident was at this place; ruled_out if it says it was not there, or that
  the place was normal; only_mentioned for anything else, such as a closed tram stop or a crew's base.
- times: only statements about when the incident itself happened, not responses or publication.
  normalized_local_time: ISO 8601 local time without offset, only if the text and its publication date support it.
  Use null for vague expressions such as "this afternoon".
- timezone: the IANA name if the location makes it clear, else null.
- concerns: impossible or inconsistent places or sequences, at most 4, one sentence each."""

TIME_CONFLICT_MIN = 45


def compare_times(times: list[dict]) -> int | None:
    """Spread in minutes between normalized times, or None with fewer than two."""
    parsed = []
    for t in times:
        try:
            if "T" not in t["normalized_local_time"]:
                continue
            parsed.append(datetime.fromisoformat(t["normalized_local_time"]).replace(tzinfo=None))
        except (TypeError, ValueError):
            continue
    return int((max(parsed) - min(parsed)).total_seconds() // 60) if len(parsed) > 1 else None


def settle_places(points: list[dict], sources: dict[str, dict], unresolved: list[str], ruled_out: dict[str, list[str]]) -> dict:
    """Support, precision and conflicts for a set of places. Used for a first run and when monitoring adds places."""
    points, span = mark_conflicts(points)
    for x in points:
        groups = {sources[k]["independence_group"] for k in x["source_keys"] if k in sources}
        x["independent_groups"] = len(groups)
        x["status"] = "stated by independent sources" if len(groups) > 1 else \
                      "stated by one source" if groups else "reported only"
    best = primary(points)
    for x in points:
        x["primary"] = x is best
    found = [f"{x['name']}: {x['status']}" + (f" ({', '.join(x['source_keys'])})" if x["source_keys"] else "")
             + (". The name also matches other places" if x.get("ambiguous") else "") for x in points]
    found += [f"{name}: ruled out as the location by {', '.join(dict.fromkeys(keys))}" for name, keys in ruled_out.items()]
    if span:
        found.append(f"Conflict: stated locations are up to {span:.1f} km apart")
    if unresolved:
        found.append("Could not be geocoded: " + ", ".join(sorted(set(unresolved))))
    if not points:
        found.append("The incident location remains unknown")
    return {"points": points, "conflict": span > 0, "max_distance_km": round(span, 2), "ruled_out": ruled_out,
            "unresolved": sorted(set(unresolved)), "findings": found,
            "note": "Geocoding shows where a named place is. It does not show that the incident happened there."}


def settle_times(times: list[dict], timezone: str | None, concerns: list[str]) -> dict:
    times = normalize_times(times)
    spread = compare_times(times)
    conflict = spread is not None and spread > TIME_CONFLICT_MIN
    found = [f"{t['source_key'] or 'Report'}: \"{t['expression']}\" -> {t['normalized_local_time'] or 'too vague to normalize'}"
             for t in times]
    if conflict:
        found.append(f"Conflict: stated times differ by {spread} minutes")
    if not times:
        found.append("No incident time could be established")
    return {"times": times, "timezone": timezone, "spread_minutes": spread, "conflict": conflict, "findings": found,
            "concerns": concerns}


async def run(state: dict, ctx: AgentContext) -> AgentResult:
    report = state["report"]
    sources = {s["key"]: s for s in state.get("sources", []) if s["same_incident"] != "no"}
    loc_claims = [c for c in state["claims"] if c["claim_type"] in ("location", "time", "event")] or state["claims"]
    text = "\n\n".join(f"SOURCE {s['key']} published {s['published_at'] or 'unknown'}\n"
                       + untrusted(relevant_passages(s["text"], loc_claims, 900)) for s in sources.values())
    out = await ctx.llm.structured(GeoTemporalOutput, SYSTEM, f"REPORT\n{report_block(report)}\n\n{text}",
                                   ctx.usage, fast=True, max_tokens=2000)

    points: list[dict] = []
    if report.get("latitude") is not None and report.get("longitude") is not None:
        points.append({"name": report.get("location") or "Reported coordinates", "source_keys": [],
                       "basis": "user_provided", "latitude": report["latitude"], "longitude": report["longitude"],
                       "precision": "user_supplied", "provider": "user", "ambiguous": False,
                       "by_report": True})
    cache: dict[str, dict | None] = {}
    unresolved = []
    ruled_out: dict[str, list[str]] = {}
    for p in out.places:
        if p.source_key and p.source_key not in sources:
            continue
        if p.stance == "ruled_out" and p.source_key:
            ruled_out.setdefault(p.name, []).append(p.source_key)
        if p.stance != "happened_here":
            continue
        q = p.geocoding_query.strip().lower()
        if q not in cache:
            if len(cache) >= 5:
                continue
            try:
                cache[q] = await geocode(p.geocoding_query, report["data_mode"])
                ctx.record("geocode", p.geocoding_query, True, (cache[q] or {}).get("display_name", "no match"))
            except GeocodingError as e:
                cache[q] = None
                ctx.record("geocode", p.geocoding_query, False, str(e))
        hit = cache[q]
        if not hit:
            unresolved.append(p.name)
            continue
        same = next((x for x in points if distance_km(x, hit) < 0.05), None)
        if same:
            if p.source_key and p.source_key not in same["source_keys"]:
                same["source_keys"].append(p.source_key)
            if not p.source_key:
                same["by_report"] = True
        else:
            points.append({"name": p.name, "source_keys": [p.source_key] if p.source_key else [],
                           "basis": "source" if p.source_key else
                                    "user_provided" if report.get("location") else "inferred_from_text",
                           "by_report": not p.source_key, **hit})
    times = [t.model_dump() for t in out.times if not t.source_key or t.source_key in sources]
    for t in times:  # a bare date comes back as midnight; that is not a stated hour
        day, _, hour = (t["normalized_local_time"] or "").partition("T")
        if hour.startswith("00:00") and not re.search(r"midnight|00:00|12(:00)? ?a\.?m", t["expression"], re.I):
            t["normalized_local_time"] = day
    geographic = settle_places(points, sources, unresolved, ruled_out)
    temporal = settle_times(times, out.timezone, out.concerns[:4])
    return AgentResult(
        update={"geographic": geographic, "temporal": temporal},
        summary=f"{len(geographic['points'])} location(s), {len(times)} time reference(s)"
                + ("; location conflict" if geographic["conflict"] else "") + ("; time conflict" if temporal["conflict"] else ""),
        output=out.model_dump())
