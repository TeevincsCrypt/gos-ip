"""Precision, conflicts and materiality rules, without a database."""
from datetime import datetime

from app.services import geography as g
from app.services.materiality import proposed_findings, repeats, settle_verdicts


def p(lat, lon, kind, keys=("S1",), **k):
    return g.with_precision({"name": k.pop("name", kind), "latitude": lat, "longitude": lon, "precision": kind, "source_keys": list(keys), **k})


def test_a_bridge_does_not_conflict_with_its_own_city():
    bridge, city = p(39.2170, -76.5300, "building", name="Key Bridge"), p(39.2909, -76.6108, "city", ["S2"], name="Baltimore")
    assert g.distance_km(bridge, city) > 10 and not g.disagree(bridge, city)
    points, span = g.mark_conflicts([bridge, city])
    assert span == 0 and not any(x["conflicts"] for x in points)


def test_two_precise_places_far_apart_conflict():
    _, span = g.mark_conflicts([p(51.50, -0.10, "building"), p(51.56, -0.10, "building", ["S2"])])
    assert span > 5


def test_precision_is_never_overstated():
    assert p(1, 1, "city")["level"] == "CITY_LEVEL" and p(1, 1, "state")["level"] == "REGION_LEVEL"
    assert p(1, 1, "city")["radius_km"] > 1 and p(1, 1, "building")["level"] == "EXACT_LOCATION"
    assert not g.valid({"latitude": 91, "longitude": 0}) and not g.valid({"latitude": 0, "longitude": 0})


def test_publication_date_is_not_used_as_the_event_time():
    at, basis, hour = g.event_time({"times": []}, None)
    assert at is None and basis is None and not hour
    at, basis, hour = g.event_time({"times": [{"source_key": "S1", "expression": "x", "normalized_local_time": "2026-03-01"}]}, None)
    assert at == datetime(2026, 3, 1) and basis == "sources" and not hour


def test_repeats_notices_a_new_number():
    known = ["Six workers died after the bridge collapsed in Baltimore."]
    assert repeats("Six workers died after the bridge collapsed in Baltimore.", known)
    assert not repeats("7 workers died after the bridge collapsed in Baltimore.", known)


def _state(sources):
    return {"sources": sources, "claims": [], "report": {}, "evidence": [], "final_report": {"generated_at": "2026-12-20T00:00:00"}}


def test_old_news_is_not_called_a_development():
    s = {"key": "S2", "source_type": "official", "same_incident": "yes", "page_retrieved": True, "independence_group": "S2", "title": "T",
         "text": "An inquiry was opened in March.", "published_at": "2026-03-02", "dependency_reason": None}
    item = {"category": "DEVELOPMENT", "statement": "An inquiry was opened.", "source_key": "S2", "quote": "An inquiry was opened in March.",
            "claim_key": None, "significance": "major", "sensitive": False}
    kept, dropped = proposed_findings([item, item], _state([]), _state([s]), {"S2"}, [], lambda q, t: q in t)
    assert dropped == 1 and kept[0]["category"] == "NEW_INFORMATION" and "published before" in " ".join(kept[0]["factors"])


def test_a_verdict_cannot_move_without_new_evidence():
    old = {"C1": {"status": "PARTIALLY_CORROBORATED", "confidence": "LOW"}}
    before = {**_state([]), "verdicts": old}
    assert settle_verdicts(before, _state([]), {"C1": {"status": "CONTRADICTED", "confidence": "HIGH"}}) == old
