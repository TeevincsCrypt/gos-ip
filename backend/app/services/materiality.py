"""Deterministic change rules for monitoring: what a new page changes, and whether that deserves a new version and an alert.

Counts and conclusions come from comparing records before and after a check. The model's own proposals are kept only if
their quote is in the page, they are new, and the page is about this incident.
"""
import re
from datetime import datetime

from .assessment import CERTAINTY, RANK, WEIGHTS, tally
from .geography import disagree, distance_km, event_time, normalize_times, primary, short_name, with_precision

TIME_CHANGE_MIN = 45
MAX_CLAIMS = 12


def _words(s: str) -> set[str]:
    return set(re.findall(r"\w{3,}", s.lower()))


# Naming who is accused is for a person reading the source, never for an automatic alert.
_ACCUSES = re.compile(r"\b(suspects?|suspected|accused|culprits?|perpetrators?|defendants?|arrest(s|ed)?|detained|charged|indict\w*|prosecut\w*|"
                      r"guilty|convict\w*|arguid[oa]s?|liable|blamed?|responsible for)\b", re.I)
_CASUALTY = re.compile(r"\b(kill|dead|die|death|fatal|injur|wound|casualt|victim|mort|muer|murier)\w*", re.I)


def accuses(statement: str) -> bool:
    return bool(_ACCUSES.search(statement))


def known_figure(statement: str, quotes: list[str]) -> bool:
    """A casualty figure that is already on record is not news, however it is worded."""
    n = set(re.findall(r"\d+", statement))
    return bool(n and _CASUALTY.search(statement)) and any(_CASUALTY.search(q) and n <= set(re.findall(r"\d+", q)) for q in quotes)


def repeats(statement: str, known: list[str]) -> bool:
    """Mostly the same words, and every number in it already known, means nothing new was said."""
    w = _words(statement)
    for k in known:
        same = len(w & _words(k)) / max(1, len(w))
        if same >= 0.75 and set(re.findall(r"\d+", statement)) <= set(re.findall(r"\d+", k)):
            return True
    return False


def weight(s: dict) -> float:
    w = WEIGHTS.get(s.get("source_type", "other"), 0.5)
    return w * (1 if s.get("same_incident") == "yes" else 0.5) * (1 if s.get("page_retrieved") else 0.5)


def published(s: dict) -> datetime | None:
    try:
        return datetime.fromisoformat((s.get("published_at") or "").replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError:
        return None


def invented_year(statement: str, s: dict) -> bool:
    """A year that neither the page, its title nor its address contains was worked out, not read."""
    return bool(set(re.findall(r"\b(?:19|20)\d\d\b", statement)) - set(re.findall(r"(?:19|20)\d\d", f"{s['title']} {s['text']} {s.get('url') or ''}")))


def source_factors(s: dict, known_groups: set[str]) -> list[str]:
    when = published(s)
    return [f"{s['key']} is {'an' if s['source_type'] in ('official', 'other') else 'a'} {s['source_type']} source"
            + ("" if s.get("page_retrieved") else ", seen only as a search excerpt"),
            "about the same incident" if s.get("same_incident") == "yes" else "possibly about this incident",
            "independent of the sources already held" if s.get("independence_group") not in known_groups
            else f"grouped with a source already held: {s.get('dependency_reason') or 'shares an origin with a known source'}",
            f"published {when:%d %b %Y}" if when else "publication date unknown"]


def settle_verdicts(before: dict, state: dict, proposed: dict[str, dict]) -> dict[str, dict]:
    """Only claims with new independent evidence may change, and only in the direction that evidence points."""
    out = {k: dict(v) for k, v in before["verdicts"].items()}
    for key, new in proposed.items():
        old = out.get(key)
        if old is None:
            out[key] = new
            continue
        pro, con = new_groups(before, state, key)
        if not pro and not con:
            continue
        more = CERTAINTY[new["status"]] >= CERTAINTY[old["status"]] and RANK[new["confidence"]] >= RANK[old["confidence"]]
        if con or more:
            out[key] = new
    return out


def new_groups(before: dict, after: dict, key: str) -> tuple[set[str], set[str]]:
    when = after["report"].get("reported_at")
    a, b = (tally(key, x.get("evidence", []), x.get("sources", []), when) for x in (before, after))
    return set(b["supports"]) - set(a["supports"]), set(b["contradicts"]) - set(a["contradicts"])


def claim_findings(before: dict, after: dict, new_keys: set[str]) -> list[dict]:
    src = {s["key"]: s for s in after["sources"]}
    known = {s["independence_group"] for s in before["sources"]}
    out = []
    for c in after["claims"]:
        old, new = before["verdicts"].get(c["key"]), after["verdicts"].get(c["key"])
        if not old or not new:
            continue
        pro, con = new_groups(before, after, c["key"])
        changed = (old["status"], old["confidence"]) != (new["status"], new["confidence"])
        had_opposition = bool(tally(c["key"], before["evidence"], before["sources"], before["report"].get("reported_at"))["contradicts"])
        for groups, rel, category in ((con, "contradicts", "CONTRADICTION"), (pro, "supports", "CORROBORATION")):
            links = [e for e in after["evidence"] if e["claim_key"] == c["key"] and e["relationship"] == rel
                     and e.get("source_key") in new_keys and e.get("accepted") is not False
                     and src[e["source_key"]]["independence_group"] in groups]
            if not links:
                continue
            best = max(links, key=lambda e: weight(src[e["source_key"]]))
            s = src[best["source_key"]]
            material = changed or (category == "CONTRADICTION" and not had_opposition and weight(s) >= 1)
            verb = "contradicts" if category == "CONTRADICTION" else "supports"
            out.append({
                "category": category, "claim_key": c["key"], "source_keys": sorted({e["source_key"] for e in links}),
                "statement": f"{s['publisher'] or s['domain']} {verb} the claim: {c['text']}", "quote": best["quote"],
                "material": material, "before": {"status": old["status"], "confidence": old["confidence"]},
                "after": {"status": new["status"], "confidence": new["confidence"]},
                "factors": [*source_factors(s, known), f"first support or opposition for this claim from {len(groups)} independent group(s)",
                            "changes the claim's status or confidence" if changed else
                            "first evidence against the claim" if material else "does not change the claim's status or confidence"]})
    return out


def _place(p: dict | None) -> dict | None:
    return p and {"name": short_name(p), "latitude": p["latitude"], "longitude": p["longitude"],
                  "precision": "AMBIGUOUS" if p.get("ambiguous") else with_precision(p)["level"]}


def location_findings(before: dict, after: dict, new_keys: set[str]) -> list[dict]:
    a, b = ((x.get("geographic") or {}) for x in (before, after))
    old, new, src = primary(a.get("points", [])), primary(b.get("points", [])), {s["key"]: s for s in after["sources"]}
    known = {s["independence_group"] for s in before["sources"]}
    out = []

    def add(statement: str, point: dict, why: str, moved: bool = True) -> None:
        keys = sorted(new_keys & set(point["source_keys"]))
        s = max((src[k] for k in keys), key=weight, default=None)
        out.append({"category": "LOCATION_UPDATE", "claim_key": None, "statement": statement, "source_keys": keys, "quote": None,
                    "material": s is not None and weight(s) >= 0.5, "before": _place(old) if moved else None,
                    "after": _place(point) if moved else {"alternative": _place(point)},  # the best supported place did not change
                    "factors": [*(source_factors(s, known) if s else []), why]})

    if new and not old:
        add(f"First location found: {short_name(new)}", new, "no location was known before")
    elif new and old and distance_km(old, new) >= 0.05 and new_keys & set(new["source_keys"]):
        if disagree(old, new):
            add(f"Best supported location is now {short_name(new)}, {distance_km(old, new):.1f} km from {short_name(old)}", new,
                "the two places are too far apart to be the same")
        elif with_precision(new)["radius_km"] < with_precision(old)["radius_km"]:
            add(f"Location narrowed from {short_name(old)} to {short_name(new)}", new, "more precise, and consistent with the earlier place")
    for p in b.get("points", []):
        fresh = all(distance_km(p, q) >= 0.05 for q in a.get("points", []))
        if p.get("conflicts") and fresh and p is not new and new_keys & set(p["source_keys"]):
            add(f"A source gives a different location: {short_name(p)}", p, "conflicts with a place already on record. Both are kept", moved=False)
    return out


def timeline_findings(before: dict, after: dict, new_keys: set[str]) -> list[dict]:
    when = after["report"].get("reported_at")
    (old, _, old_hour), (new, _, new_hour) = (event_time(x.get("temporal"), when) for x in (before, after))
    # Only statements precise enough to carry a date can have changed the timeline.
    fresh = [t for t in normalize_times((after.get("temporal") or {}).get("times", []))
             if t.get("source_key") in new_keys and re.match(r"\d{4}-\d\d-\d\d", t["normalized_local_time"] or "")]
    if not fresh:
        return []
    src = {s["key"]: s for s in after["sources"]}
    known = {s["independence_group"] for s in before["sources"]}
    conflict = (after.get("temporal") or {}).get("conflict") and not (before.get("temporal") or {}).get("conflict")
    why = None
    if new and not old:
        why = "no time was known before"
    elif new and old and new.date() != old.date():
        why = "the best supported date changed"
    elif new and old and new_hour and not old_hour:
        why = "the hour was not known before"
    elif new and old and new_hour and abs((new - old).total_seconds()) > TIME_CHANGE_MIN * 60:
        why = f"the stated hour moved by more than {TIME_CHANGE_MIN} minutes"
    elif conflict:
        why = "stated times now disagree"
    if not why:
        return []
    s = max((src[t["source_key"]] for t in fresh), key=weight)
    fmt = lambda d, h: d and (f"{d:%Y-%m-%d %H:%M}" if h else f"{d:%Y-%m-%d}")  # noqa: E731
    text = f"Stated time of the incident is now {fmt(new, new_hour)}" if new and why != "stated times now disagree" \
        else "Sources now disagree about when the incident happened"
    return [{"category": "TIMELINE_UPDATE", "claim_key": None, "statement": text, "quote": fresh[0]["expression"],
             "source_keys": sorted({t["source_key"] for t in fresh}), "material": weight(s) >= 0.5,
             "before": {"time": fmt(old, old_hour)}, "after": {"time": fmt(new, new_hour)},
             "factors": [*source_factors(s, known), why]}]


def proposed_findings(items: list[dict], before: dict, after: dict, new_keys: set[str], earlier: list[str],
                      genuine) -> tuple[list[dict], int, list[str]]:
    """(kept proposals, number discarded, sources of withheld accusations)."""
    src = {s["key"]: s for s in after["sources"] if s["key"] in new_keys}
    known_groups = {s["independence_group"] for s in before["sources"]}
    known = [c["text"] for c in after["claims"]] + earlier
    baseline = datetime.fromisoformat(before["final_report"]["generated_at"]).replace(tzinfo=None)
    claim_keys = {c["key"] for c in after["claims"]}
    quotes = [e["quote"] for e in before["evidence"] if e.get("quote") and e.get("accepted") is not False]
    out, dropped, withheld = [], 0, []
    for x in items:
        s = src.get(x["source_key"])
        if not s or s["same_incident"] != "yes" or not genuine(x["quote"], f"{s['title']}\n{s['text']}") or repeats(x["statement"], known) or known_figure(x["statement"], quotes) \
                or invented_year(x["statement"], s):
            dropped += 1
            continue
        if accuses(x["statement"]):
            withheld.append(s["key"])
            continue
        known.append(x["statement"])
        category, when, w = x["category"], published(s), weight(s)
        factors = source_factors(s, known_groups)
        if category == "DEVELOPMENT" and when and when.date() < baseline.date():
            category = "NEW_INFORMATION"
            factors.append("published before the last investigation, so it is new to the record rather than a new event")
        material = w >= 1 and (x["significance"] == "major" or category == "CORRECTION")
        factors.append("judged major by the Watch Agent" if x["significance"] == "major" else "judged minor by the Watch Agent")
        if w < 1:
            factors.append("this source alone is too weak to change the record")
        out.append({"category": category, "claim_key": x["claim_key"] if x["claim_key"] in claim_keys else None,
                    "statement": x["statement"][:400], "quote": x["quote"], "source_keys": [s["key"]], "material": material,
                    "before": None, "after": None, "factors": factors, "sensitive": x["sensitive"]})
    return out, dropped, sorted(set(withheld))
