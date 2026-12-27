"""Evidence rules, source independence, output validation and fetch safety."""
import groq
import httpx
import pytest
from pydantic import ValidationError

from app.agents import geo_temporal_agent
from app.agents.base import AgentContext
from app.agents.geo_temporal_agent import compare_times
from app.agents.source_agent import quote_is_genuine
from app.config import get_settings
from app.schemas import agents as A
from app.services.assessment import after_objection, confidence, overall, permitted_status, tally
from app.services.independence import assign_groups, content_hash, normalize_url
from app.services.llm import GroqLLM, LLMError, Usage
from app.tools.media_analysis import sniff
from app.tools.search import SearchNotConfigured, get_search_provider, load_corpus
from app.tools.source_fetcher import FetchError, assert_public


def src(key, text="", **kw):
    return {"key": key, "url": f"https://{key.lower()}.example/a", "domain": f"{key.lower()}.example", "text": text,
            "content_hash": content_hash(text or key), "source_type": "news", "same_incident": "yes",
            "page_retrieved": True, "publisher": key, **kw}


def ev(claim, source, rel):
    return {"claim_key": claim, "source_key": source, "relationship": rel}


def test_syndicated_copy_is_not_independent():
    corpus = load_corpus()
    s = assign_groups([src(f"S{i}", d["text"]) for i, d in enumerate(corpus)])
    groups = {x["key"]: x["independence_group"] for x in s}
    assert groups["S0"] == groups["S1"]            # Courier and its syndicated copy
    assert len({groups[k] for k in ("S0", "S2", "S3", "S4", "S5")}) == 5
    assert "S0" in s[1]["dependency_reason"]


def test_shared_origin_and_links_create_dependency():
    a, b = src("A", attributed_origin="Reuters"), src("B", attributed_origin="the Reuters")
    assert len({x["independence_group"] for x in assign_groups([a, b])}) == 1
    c, d = src("C"), src("D", links=[normalize_url("https://www.c.example/a?utm_source=x")])
    assert len({x["independence_group"] for x in assign_groups([c, d])}) == 1


def test_duplicates_count_once():
    s = [src("S1", independence_group="S1"), src("S2", independence_group="S1")]
    t = tally("C1", [ev("C1", "S1", "supports"), ev("C1", "S2", "supports")], s)
    assert len(t["supports"]) == 1
    assert permitted_status("CORROBORATED", t)[0] == "PARTIALLY_CORROBORATED"


def test_independent_support_corroborates():
    s = [src("S1", independence_group="S1"), src("S2", independence_group="S2")]
    t = tally("C1", [ev("C1", "S1", "supports"), ev("C1", "S2", "supports")], s)
    assert permitted_status("CORROBORATED", t) == ("CORROBORATED", None)


def test_recorded_evidence_cannot_be_ignored():
    assert permitted_status("UNVERIFIED", {"supports": {"a": 1.0}, "contradicts": {}})[0] == "PARTIALLY_CORROBORATED"
    assert permitted_status("UNVERIFIED", {"supports": {}, "contradicts": {"a": 1.5}})[0] == "CONTRADICTED"
    assert permitted_status("UNVERIFIED", {"supports": {}, "contradicts": {"a": 0.5}})[0] == "UNVERIFIED"


def test_misread_evidence_does_not_count():
    assert tally("C1", [{**ev("C1", "S1", "supports"), "accepted": False}], [src("S1")])["supports"] == {}


def test_no_evidence_is_neither_true_nor_false():
    t = tally("C1", [], [])
    for proposed in ("CORROBORATED", "CONTRADICTED", "CONFLICTING"):
        assert permitted_status(proposed, t)[0] == "UNVERIFIED"


def test_both_sides_are_conflicting_and_capped():
    s = [src("S1", independence_group="S1"), src("S2", independence_group="S2", source_type="official")]
    t = tally("C1", [ev("C1", "S1", "supports"), ev("C1", "S2", "contradicts")], s)
    assert permitted_status("CORROBORATED", t)[0] == "CONFLICTING"
    level, factors = confidence({"claim_type": "location"}, "CONFLICTING", t, open_challenge=False, geo_conflict=False, time_conflict=False)
    assert level in ("LOW", "INSUFFICIENT") and factors


@pytest.mark.parametrize("proposed", ["CONFLICTING", "CORROBORATED", "UNVERIFIED"])
def test_a_weak_dissenter_does_not_cancel_strong_evidence(proposed):
    rumour, official = {"forum": 0.25}, {"fire service": 1.5}
    assert permitted_status(proposed, {"supports": rumour, "contradicts": official})[0] == "CONTRADICTED"
    assert permitted_status(proposed, {"supports": {"a": 1.0, "b": 1.5}, "contradicts": rumour})[0] == "PARTIALLY_CORROBORATED"
    # Close or thin disagreements stay conflicting.
    assert permitted_status(proposed, {"supports": {"a": 0.5}, "contradicts": official})[0] == "CONFLICTING"
    assert permitted_status(proposed, {"supports": rumour, "contradicts": {"a": 1.0}})[0] == "CONFLICTING"


def test_other_incidents_old_pages_and_uploads_are_ignored():
    s = [src("S1", same_incident="no"), src("S2", published_at="2020-01-01")]
    e = [ev("C1", "S1", "supports"), ev("C1", "S2", "supports"), ev("C1", None, "context")]
    assert tally("C1", e, s, "2026-11-14T00:00:00+00:00") == {"supports": {}, "contradicts": {}}


def test_challenge_lowers_confidence():
    t = {"supports": {"a": 1.5, "b": 1.0}, "contradicts": {}}
    kw = dict(geo_conflict=False, time_conflict=False)
    assert confidence({"claim_type": "event"}, "CORROBORATED", t, open_challenge=False, **kw)[0] == "HIGH"
    assert confidence({"claim_type": "event"}, "CORROBORATED", t, open_challenge=True, **kw)[0] == "MODERATE"


def test_objection_cannot_erase_recorded_evidence():
    official = {"supports": {}, "contradicts": {"S1": 1.5}}
    weak = {"supports": {"S1": 0.5}, "contradicts": {}}
    assert after_objection("CONTRADICTED", "UNVERIFIED", official) == "CONTRADICTED"
    assert after_objection("PARTIALLY_CORROBORATED", "UNVERIFIED", weak) == "UNVERIFIED"
    assert after_objection("CORROBORATED", "UNVERIFIED", {"supports": {"a": 1, "b": 1}, "contradicts": {}}) == "PARTIALLY_CORROBORATED"
    assert after_objection("PARTIALLY_CORROBORATED", "CORROBORATED", weak) == "PARTIALLY_CORROBORATED"


def test_overall_is_floored():
    assert overall(["HIGH", "INSUFFICIENT"]) == "LOW"
    assert overall([]) == "INSUFFICIENT"


def test_quotes_must_exist_in_the_source():
    text = "The fire service said “three people” were treated\nfor minor injuries."
    assert quote_is_genuine('said "three people" were treated for minor injuries', text)
    assert not quote_is_genuine("five people were killed in the blast", text)


def test_time_spread():
    assert compare_times([{"normalized_local_time": "2026-11-14T14:20"}, {"normalized_local_time": "2026-11-14T16:05:00"},
                          {"normalized_local_time": None}]) == 105
    assert compare_times([{"normalized_local_time": "garbage"}]) is None
    assert compare_times([{"normalized_local_time": "2025-09-03"}, {"normalized_local_time": "2025-09-03T18:00:00"}]) is None


@pytest.mark.parametrize("model", [A.EvidenceOutput, A.SearchPlan, A.SourceMappingOutput, A.GeoTemporalOutput,
                                   A.VerificationOutput, A.AdversarialOutput, A.SynthesisOutput])
def test_schemas_meet_strict_mode(model):
    def check(n):
        if isinstance(n, dict):
            if n.get("type") == "object":
                assert n["additionalProperties"] is False and set(n["required"]) == set(n["properties"])
            for v in n.values():
                check(v)
        elif isinstance(n, list):
            for v in n:
                check(v)
    check(A.strict_schema(model))


def test_invalid_status_is_rejected():
    with pytest.raises(ValidationError):
        A.ClaimVerdict(claim_key="C1", status="TRUE", explanation="", evidence_keys=[], misread_evidence_keys=[], missing_evidence=[])


async def test_live_search_without_key_never_falls_back_to_fixtures():
    with pytest.raises(SearchNotConfigured):
        get_search_provider("live")


@pytest.mark.parametrize("url", ["http://127.0.0.1/", "http://169.254.169.254/latest", "http://[::1]/", "file:///etc/passwd",
                                 "http://10.0.0.1/", "http://localhost:5432/"])
async def test_fetcher_blocks_internal_addresses(url):
    with pytest.raises(FetchError):
        await assert_public(url)


def test_upload_type_comes_from_content():
    assert sniff(b"%PDF-1.7 ...") == "application/pdf"
    assert sniff(b"MZ\x00\x01\xff\xfe") is None


def _groq(handler) -> GroqLLM:
    llm = GroqLLM()
    llm.client = groq.AsyncGroq(api_key="x", max_retries=0, http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    return llm


def _reply(content):
    return httpx.Response(200, json={"id": "1", "object": "chat.completion", "created": 1, "model": "m", "choices": [
        {"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": content}}],
        "usage": {"prompt_tokens": 5, "completion_tokens": 5, "total_tokens": 10}})


async def test_malformed_output_is_repaired_once():
    replies = iter(["{not json", '{"queries": ["a"]}'])
    usage = Usage()
    out = await _groq(lambda r: _reply(next(replies))).structured(A.SearchPlan, "s", "u", usage)
    assert out.queries == ["a"] and usage.repairs == 1 and usage.prompt_tokens == 10


async def test_malformed_output_is_never_accepted():
    with pytest.raises(LLMError, match="invalid model output"):
        await _groq(lambda r: _reply("{}")).structured(A.SearchPlan, "s", "u", Usage())


async def test_rate_limit_wait_is_announced_and_retried(monkeypatch):
    slept, told = [], []

    async def sleep(s):
        slept.append(s)

    async def on_wait(text):
        told.append(text)
    monkeypatch.setattr("app.services.llm.asyncio.sleep", sleep)
    replies = iter([httpx.Response(429, headers={"retry-after": "12"}, json={"error": {}}), _reply('{"queries": []}')])
    await _groq(lambda r: next(replies)).structured(A.SearchPlan, "s", "u", Usage(on_wait=on_wait))
    assert slept == [12.5] and "12 s" in told[0]


async def test_daily_rate_limit_switches_model():
    main = get_settings().groq_model

    def handler(r):
        return httpx.Response(429, headers={"retry-after": "900"}, json={"error": {}}) if main.encode() in r.content \
            else _reply('{"queries": []}')
    usage = Usage()
    await _groq(handler).structured(A.SearchPlan, "s", "u", usage)
    assert usage.models == [get_settings().groq_fast_model]


async def test_daily_limit_on_both_models_stops_with_a_clear_message():
    calls = []

    def handler(r):
        calls.append(1)
        return httpx.Response(429, headers={"retry-after": "864"}, json={"error": {}})
    with pytest.raises(LLMError, match="daily AI limit is used up.*about 15 minutes"):
        await _groq(handler).structured(A.SearchPlan, "s", "u", Usage())
    assert len(calls) == 2


async def test_a_source_that_rules_a_place_out_does_not_support_it():
    place = {"name": "Ferry Terminal", "geocoding_query": "North Ferry Terminal, Port Halden"}

    class LLM:
        async def structured(self, *_, **__):
            return A.GeoTemporalOutput(times=[], timezone=None, concerns=[], places=[
                A.PlaceReference(**place, source_key="S1", stance="happened_here"),
                A.PlaceReference(**place, source_key="S2", stance="ruled_out"),
                A.PlaceReference(name="Market", geocoding_query="Central Market", source_key="S2", stance="only_mentioned")])

    state = {"report": {"title": "t", "description": "d", "data_mode": "synthetic_demo"},
             "claims": [{"key": "C1", "text": "An explosion occurred.", "claim_type": "event"}],
             "sources": [{**src(k, independence_group=k), "text": "x", "published_at": None} for k in ("S1", "S2")]}
    geo = (await geo_temporal_agent.run(state, AgentContext(llm=LLM(), settings=get_settings()))).update["geographic"]
    assert [(p["source_keys"], p["status"]) for p in geo["points"]] == [(["S1"], "stated by one source")]
    assert "Ferry Terminal: ruled out as the location by S2" in geo["findings"]
