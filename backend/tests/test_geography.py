"""Precision, conflicts and materiality rules, without a database."""
from datetime import datetime

from app.services.independence import publication_date
from app.services import geography as g
from app.services.materiality import proposed_findings, repeats, settle_verdicts, timeline_findings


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
    kept, dropped, _ = proposed_findings([item, item], _state([]), _state([s]), {"S2"}, [], lambda q, t: q in t)
    assert dropped == 1 and kept[0]["category"] == "NEW_INFORMATION" and "published before" in " ".join(kept[0]["factors"])


def test_a_year_the_page_never_gives_is_not_reported():
    """Seen live: a 2025 page said "this December", its stated date was wrong, and the finding said December 2026."""
    url = "https://www.fairfield.edu/news/press-releases/2025/february/recovery.html"
    assert publication_date(url, "2026-12-27") is None and publication_date(url, "2025-02-20") == "2025-02-20"
    assert publication_date("https://www.france24.com/en/20190418-tribute", "2019-04-18") == "2019-04-18"
    assert publication_date("https://www.france24.com/en/20190418-tribute", "2026-12-01") is None
    assert publication_date("https://example.org/article/201912345", "2026-12-01") == "2026-12-01"
    s = {"key": "S2", "source_type": "official", "same_incident": "yes", "page_retrieved": True, "independence_group": "S2", "title": "T", "url": url,
         "text": "This December, the cathedral reopened after a five-year project.", "published_at": None, "dependency_reason": None}
    item = {"category": "DEVELOPMENT", "statement": "The cathedral reopened in December 2026.", "source_key": "S2",
            "quote": "This December, the cathedral reopened", "claim_key": None, "significance": "major", "sensitive": False}
    kept, dropped, _ = proposed_findings([item, {**item, "statement": "The cathedral reopened this December."}], _state([]), _state([s]), {"S2"}, [], lambda q, t: q in t)
    assert dropped == 1 and [k["statement"] for k in kept] == ["The cathedral reopened this December."]


def test_a_verdict_cannot_move_without_new_evidence():
    old = {"C1": {"status": "PARTIALLY_CORROBORATED", "confidence": "LOW"}}
    before = {**_state([]), "verdicts": old}
    assert settle_verdicts(before, _state([]), {"C1": {"status": "CONTRADICTED", "confidence": "HIGH"}}) == old


def _t(expression, value, key):
    return {"expression": expression, "normalized_local_time": value, "source_key": key}


def test_written_dates_and_bare_hours_are_understood():
    """Taken from a live run: the model left out dates that were written in full."""
    times = [_t("around 6:05 pm", "18:05", "S6"), _t("18:04 WEST", "18:04", "S9"), _t("3 September 2025", None, "S13"), _t("September 2025", None, "S18")]
    assert [t["normalized_local_time"] for t in g.normalize_times(times)] == ["2025-09-03T18:05", "2025-09-03T18:04", "2025-09-03", None]
    assert g.event_time({"times": times}, None) == (datetime(2025, 9, 3, 18, 4), "sources", True)
    two_days = g.normalize_times([_t("18:04", "18:04", "S1"), _t("September 3, 2025", None, "S2"), _t("4th of September 2025", None, "S3")])
    assert [t["normalized_local_time"] for t in two_days] == ["18:04", "2025-09-03", "2025-09-04"]  # which day is unknown, so it is not guessed
    assert g.normalize_times([_t("31 February 2025", None, "S1")])[0]["normalized_local_time"] is None


def test_a_known_date_is_not_announced_again():
    src = {"source_type": "news", "same_incident": "yes", "page_retrieved": True, "dependency_reason": None, "published_at": None}
    before = {**_state([{**src, "key": "S1", "independence_group": "S1"}]), "temporal": {"times": [_t("3 September 2025", None, "S1"), _t("18:04", "18:04", "S1")]}}
    after = {**_state([*before["sources"], {**src, "key": "S2", "independence_group": "S2"}]),
             "temporal": {"times": [*before["temporal"]["times"], _t("3 September 2025", "2025-09-03", "S2"), _t("September 2025", None, "S2")]}}
    assert timeline_findings(before, after, {"S2"}) == []


def test_accusations_are_withheld_and_known_death_tolls_are_not_news():
    text = "The company was named as a suspect. In the crash 16 people died. The line will reopen in 2029."
    s = {"key": "S2", "source_type": "news", "same_incident": "yes", "page_retrieved": True, "independence_group": "S2", "title": "T", "text": text,
         "published_at": None, "dependency_reason": None}

    def item(statement, quote):
        return {"category": "NEW_INFORMATION", "statement": statement, "source_key": "S2", "quote": quote, "claim_key": None, "significance": "major", "sensitive": False}
    before = {**_state([]), "evidence": [{"quote": "The accident killed 16 people."}]}
    kept, dropped, withheld = proposed_findings(
        [item("Carris has been named as a suspect.", "The company was named as a suspect."), item("The crash resulted in 16 fatalities.", "In the crash 16 people died."),
         item("The line will reopen in 2029.", "The line will reopen in 2029.")], before, _state([s]), {"S2"}, [], lambda q, t: q in t)
    assert [k["statement"] for k in kept] == ["The line will reopen in 2029."] and dropped == 1 and withheld == ["S2"]
