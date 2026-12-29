"""Weaknesses found by the accuracy test in evaluation/: queries that hide every source, and quotes filed under one claim only."""
import httpx
import pytest

from app.agents import source_agent
from app.schemas import agents as A
from app.services.llm import Usage
from tests.fakes import World, WorldLLM
from tests.test_rules import _groq, _reply
from tests.test_watchtower import detail, investigated, world  # noqa: F401


@pytest.mark.parametrize("query,expected", [
    ('"Noto Peninsula" earthquake 1 January 2024 magnitude site:gov.jp', "Noto Peninsula earthquake 1 January 2024 magnitude"),
    ("Wajima fire (cause OR origin) -site:x.com filetype:pdf", "Wajima fire cause origin"),
    ("Oregon fire and flood at 16:10", "Oregon fire and flood at 16:10")])
def test_search_operators_are_removed(query, expected):
    assert source_agent.plain(query) == expected


async def test_an_empty_search_is_followed_by_one_broader_attempt(api, world):  # noqa: F811
    real = World.search

    async def picky(query, limit, **k):
        return await real(world, query, limit, **k) if query.startswith("A fire broke out at the Riverside Depot") else []
    world.search = picky
    d = await detail(api, await investigated(api, approve=False))
    assert d["sources"] and d["evidence"]


async def test_nothing_found_stops_after_the_extra_attempt(api, world):  # noqa: F811
    world.pages.clear()
    d = await detail(api, await investigated(api, approve=False))
    assert not d["sources"] and {c["status"] for c in d["claims"]} <= {"UNVERIFIED", "INSUFFICIENT_EVIDENCE"}
    assert len(world.searches) <= 4


async def test_claims_without_evidence_get_one_second_look(api, world, monkeypatch):  # noqa: F811
    asked = []

    def mapping(self, user):
        asked.append(user)
        key = user.split("\nSOURCE ")[1].split()[0]
        links = [("C2", "Crews attended the scene quickly")] if len(asked) == 2 else [("C1", "A fire broke out at the Riverside Depot in Testford")]
        return A.SourceMappingOutput(sources=[A.SourceAssessment(source_key=key, source_type="news", same_incident="yes", attributed_origin=None)],
                                     links=[A.EvidenceLink(source_key=key, claim_key=c, relationship="supports", quote=q, explanation="x") for c, q in links])
    monkeypatch.setattr(WorldLLM, "SourceMappingOutput", mapping)
    d = await detail(api, await investigated(api, approve=False))
    assert len(asked) == 2 and "Nobody was injured" in asked[1] and "A fire broke out at the Riverside Depot.\n" not in asked[1].split("CLAIMS")[1].split("SOURCE")[0]
    assert len(d["sources"]) == 1 and {c["claim_key"]: c["status"] for c in d["claims"]} == {"C1": "PARTIALLY_CORROBORATED", "C2": "PARTIALLY_CORROBORATED"}


async def test_whoever_waits_for_the_ai_allowance_keeps_their_turn(monkeypatch):
    """Two investigations share an allowance that returns one request at a time. The one that waits must go first."""
    import asyncio
    real_sleep, free, order = asyncio.sleep, [False], []

    async def sleep(_):
        await real_sleep(0.01)  # others get every chance to run meanwhile
        free[0] = True
        await real_sleep(0.01)

    def handler(r):
        if not free[0]:
            return httpx.Response(429, headers={"retry-after": "5"}, json={"error": {}})
        free[0] = False
        order.append(b"FIRST" in r.content)
        return _reply('{"queries": []}')
    monkeypatch.setattr("app.services.llm.asyncio.sleep", sleep)
    llm = _groq(handler)

    async def busy():
        for _ in range(8):
            await llm.structured(A.SearchPlan, "s", "OTHER", Usage())
    first = asyncio.create_task(llm.structured(A.SearchPlan, "s", "FIRST", Usage()))
    await real_sleep(0.001)
    await asyncio.gather(first, busy(), busy())
    assert order[0] and len(order) == 17
