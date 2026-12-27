"""End-to-end orchestration and API behaviour on a real database, with a scripted model."""
import asyncio

from app.orchestration.graph import route_after_review
from app.services.llm import LLMError
from tests.conftest import finish

LIVE = {"title": "Reported fire at depot", "description": "Smoke was seen rising from the bus depot this morning.", "category": "fire"}


async def start_demo(api):
    return (await api.post("/api/demo")).json()["id"]


async def test_full_run_then_human_approval(api):
    inv = await start_demo(api)
    d = await finish(api, inv)
    assert d["investigation"]["status"] == "awaiting_review"
    claims = {c["claim_key"]: c for c in d["claims"]}
    # The scripted model called everything CORROBORATED; the rules did not allow it.
    assert claims["C1"]["status"] == "PARTIALLY_CORROBORATED"  # two reports, one independent group
    assert claims["C1"]["confidence"] == "LOW"             # the open objection costs confidence, evidence stays
    assert claims["C2"]["status"] == "CONTRADICTED"
    assert claims["C3"]["status"] == "UNVERIFIED"          # its only quote was invented, so it was discarded
    assert not any(e["quote"] and "mayor" in e["quote"] for e in d["evidence"])
    assert any(s["dependency_reason"] for s in d["sources"])
    assert "Synthetic demonstration data" in d["report"]["report_markdown"]
    assert d["report"]["report_json"]["geographic"]["conflict"] and d["report"]["report_json"]["temporal"]["spread_minutes"] == 105

    r = await api.post(f"/api/investigations/{inv}/review", json={"decision": "approved", "notes": "Checked"})
    assert r.json()["status"] == "completed"
    assert (await api.post(f"/api/investigations/{inv}/review", json={"decision": "approved"})).status_code == 409


async def test_timeline_and_graph_reflect_records(api):
    inv = await start_demo(api)
    d = await finish(api, inv)
    live = (await api.get(f"/api/investigations/{inv}/live")).json()
    assert {r["agent_name"] for r in live["runs"]} == {"Evidence Agent", "Source Agent", "Geo-Temporal Agent",
                                                       "Verification Agent", "Adversarial Reviewer", "Synthesis Agent"}
    assert all(r["status"] == "succeeded" and r["duration_ms"] is not None for r in live["runs"])
    last = live["events"][-1]["id"]
    assert (await api.get(f"/api/investigations/{inv}/live?after={last}")).json()["events"] == []
    g = (await api.get(f"/api/investigations/{inv}/graph")).json()
    ids = [n["id"] for n in g["nodes"]]
    assert len(ids) == len(set(ids)) and all(e["source"] in ids and e["target"] in ids for e in g["edges"])
    assert {s["source_key"] for s in d["sources"]} <= set(ids)
    assert {"supports", "contradicts", "missing", "duplicates", "challenge"} <= {e["relation"] for e in g["edges"]}


async def test_review_loop_terminates(api):
    await finish(api, await start_demo(api))      # the scripted reviewer always asks for more
    assert api.llm.calls.count("AdversarialOutput") == 2 and api.llm.calls.count("VerificationOutput") == 2
    assert route_after_review({"followup_queries": ["q"], "iteration": 1}, 1) == "final_verification"
    assert route_after_review({"followup_queries": [], "iteration": 0}, 1) == "final_verification"


async def test_transient_failure_is_retried(api):
    api.llm.fail["GeoTemporalOutput"] = 1
    inv = await start_demo(api)
    await finish(api, inv)
    runs = (await api.get(f"/api/investigations/{inv}/live")).json()["runs"]
    assert next(r for r in runs if r["agent_name"] == "Geo-Temporal Agent")["retry_count"] == 1


async def test_optional_agent_failure_is_reported_not_hidden(api):
    api.llm.fail["GeoTemporalOutput"] = 99
    d = await finish(api, await start_demo(api))
    assert d["investigation"]["status"] == "awaiting_review"
    assert any("Geo-Temporal Agent" in x for x in d["report"]["report_json"]["limitations"])


async def test_required_failure_resumes_without_repeating_work(api):
    api.llm.fail["SynthesisOutput"] = 3            # equals the attempt limit
    inv = await start_demo(api)
    d = await finish(api, inv)
    assert d["investigation"]["status"] == "failed" and len(d["claims"]) == 3 and d["sources"]
    before = api.llm.calls.count("EvidenceOutput")
    assert (await api.post(f"/api/investigations/{inv}/start")).status_code == 202
    d = await finish(api, inv)
    assert d["investigation"]["status"] == "awaiting_review"
    assert api.llm.calls.count("EvidenceOutput") == before == 1


async def test_daily_limit_stops_at_once_and_can_be_resumed(api):
    original, used_up = api.llm.structured, [True]

    async def limited(output, *a, **k):
        if output.__name__ == "VerificationOutput" and used_up[0]:
            api.llm.calls.append("limited")
            raise LLMError("The app's daily AI limit is used up. Capacity returns gradually, starting in about 15 minutes.")
        return await original(output, *a, **k)
    api.llm.structured = limited
    inv = await start_demo(api)
    d = await finish(api, inv)
    assert d["investigation"]["status"] == "failed" and "daily AI limit is used up" in d["investigation"]["error_message"]
    assert api.llm.calls.count("limited") == 1     # retrying would only spend the allowance
    used_up[0] = False
    await api.post(f"/api/investigations/{inv}/start")
    assert (await finish(api, inv))["investigation"]["status"] == "awaiting_review"


async def test_interrupted_worker_is_recovered(api):
    gate = asyncio.Event()
    original = api.llm.structured

    async def hang(output, *a, **k):
        if output.__name__ == "VerificationOutput" and not gate.is_set():
            gate.set()
            await asyncio.sleep(60)
        return await original(output, *a, **k)
    api.llm.structured = hang
    inv = await start_demo(api)
    await gate.wait()
    api.runner.tasks[inv].cancel()                  # process dies mid-stage
    await asyncio.sleep(0.05)
    await api.repo._exec("update investigations set heartbeat_at = now() - interval '1 hour' where id=%s", (inv,))
    assert inv in await api.repo.abandoned(90)
    api.runner.submit(inv)
    d = await finish(api, inv)
    assert d["investigation"]["status"] == "awaiting_review"
    assert api.llm.calls.count("EvidenceOutput") == 1
    runs = (await api.get(f"/api/investigations/{inv}/live")).json()["runs"]
    assert [r["status"] for r in runs].count("interrupted") == 1


async def test_live_run_without_search_key_is_honest(api, monkeypatch):
    async def no_match(*_):
        return None
    monkeypatch.setattr("app.agents.geo_temporal_agent.geocode", no_match)
    inv = (await api.post("/api/investigations", json=LIVE)).json()["id"]
    await api.post(f"/api/investigations/{inv}/start")
    d = await finish(api, inv)
    assert d["investigation"]["status"] == "awaiting_review" and d["sources"] == []
    assert {c["status"] for c in d["claims"]} == {"UNVERIFIED"}
    assert any("SEARCH_API_KEY" in x for x in d["report"]["report_json"]["limitations"])


async def test_draft_is_not_started_by_recovery_and_accepts_uploads(api):
    inv = (await api.post("/api/investigations", json=LIVE)).json()["id"]
    assert inv not in await api.repo.abandoned(90)
    up = await api.post(f"/api/investigations/{inv}/media", files={"file": ("n.txt", b"Notice text", "text/plain")},
                        data={"description": "From a noticeboard"})
    assert up.status_code == 201 and up.json()["extracted"]["text"] == "Notice text" and up.json()["metadata_verified"] is False
    assert (await api.get(f"/api/investigations/{inv}/media/{up.json()['id']}")).content == b"Notice text"
    bad = await api.post(f"/api/investigations/{inv}/media", files={"file": ("x.png", b"MZ\x00\xff", "image/png")})
    assert bad.status_code == 415


async def test_other_users_cannot_see_an_investigation(api):
    inv = (await api.post("/api/investigations", json=LIVE)).json()["id"]
    bob = {"X-Dev-User": "bob@example.com"}
    for path in ("", "/live", "/graph"):
        assert (await api.get(f"/api/investigations/{inv}{path}", headers=bob)).status_code == 404
    assert (await api.post(f"/api/investigations/{inv}/start", headers=bob)).status_code == 404
    assert (await api.get("/api/investigations", headers=bob)).json() == []
    assert (await api.get("/api/investigations", headers={"X-Dev-User": ""})).status_code == 401


async def test_row_level_security_isolates_users(api):
    row = (await api.post("/api/investigations", json=LIVE)).json()

    async def visible(uid):
        async with api.repo.pool.connection() as c, c.transaction():
            await c.execute("select set_config('request.jwt.claim.sub', %s, true)", (uid,))
            await c.execute("set local role authenticated")
            a = (await (await c.execute("select count(*) n from investigations")).fetchone())["n"]
            b = (await (await c.execute("select count(*) n from investigation_events")).fetchone())["n"]
            return a, b
    assert await visible(row["user_id"]) == (1, 1)
    assert await visible("00000000-0000-0000-0000-000000000001") == (0, 0)
