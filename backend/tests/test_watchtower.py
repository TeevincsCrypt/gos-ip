"""WATCHTOWER and the map, end to end on a real database."""
import asyncio
import os
import signal
import subprocess
import sys
from pathlib import Path

import psycopg
import pytest

from app.config import get_settings
from app.database.watch_repo import LeaseLost
from app.main import app
from app.orchestration.scheduler import Scheduler
from app.orchestration.watch_graph import WatchNodes, build_watch_graph
from tests.conftest import _graph_with, finish
from tests.fakes import World, WorldLLM, ago, page

REPORT = {"title": "Reported fire at Riverside Depot", "description": "Smoke was seen rising from the Riverside Depot this morning.",
          "category": "fire", "reported_location": "Riverside Depot, Testford"}
ALL = {"interval_minutes": 60, "duration_hours": 24, "scope": ["news", "official", "web", "reports"]}
OFFICIAL = page("fire-service", "Testford Fire Service",
                "The Service confirms that a fire broke out at the Riverside Depot. An inquiry into the cause was opened today by the Service.",
                kind="official", links=[("C1", "supports", "a fire broke out at the Riverside Depot")], places=["Riverside Depot"],
                items=[("DEVELOPMENT", "The Service opened an inquiry into the cause.", "An inquiry into the cause was opened today by the Service.")])
DISPUTE = page("second", "Second News", "Second News has learned that two workers were injured during the incident, contrary to the first accounts published.",
               links=[("C2", "contradicts", "two workers were injured during the incident")])
ELSEWHERE = page("third", "Third News", "The fire was in fact at the Northgate Yard, according to the operator, who spoke on Tuesday afternoon.",
                 links=[("C1", "contradicts", "The fire was in fact at the Northgate Yard")], places=["Northgate Yard"])


@pytest.fixture
async def world(api, monkeypatch):
    w = World()
    w.install(monkeypatch.setattr)
    monkeypatch.setattr(get_settings(), "search_api_key", "test")
    api.llm = WorldLLM(w)
    api.runner.graph = _graph_with(api.llm)
    api.watch = app.state.watch
    api.sched = make_scheduler(api)
    return w


def make_scheduler(api) -> Scheduler:
    nodes = WatchNodes(api.watch, api.llm, get_settings(), api.runner.graph)
    return Scheduler(build_watch_graph(nodes, api.runner.graph.checkpointer), api.watch, get_settings())


async def investigated(api, approve=True, **extra) -> str:
    inv = (await api.post("/api/investigations", json={**REPORT, **extra})).json()["id"]
    await api.post(f"/api/investigations/{inv}/start")
    await finish(api, inv)
    if approve:
        assert (await api.post(f"/api/investigations/{inv}/review", json={"decision": "approved"})).status_code == 200
    return inv


async def monitored(api, **extra) -> str:
    inv = await investigated(api, **extra)
    r = await api.post(f"/api/investigations/{inv}/watch", json=ALL)
    assert r.status_code == 201, r.text
    return inv


async def check(api, inv: str, sched=None) -> dict:
    """Make the next check due, let the scheduler run it, and return what the interface would show."""
    sched = sched or api.sched
    await api.repo._exec("update monitoring_sessions set next_run_at=now() where investigation_id=%s and status='active'", (inv,))
    await sched.tick()
    if sched.current:
        await sched.current
    return (await api.get(f"/api/investigations/{inv}/watch")).json()


async def detail(api, inv):
    return (await api.get(f"/api/investigations/{inv}")).json()


async def notes(api):
    return (await api.get("/api/notifications")).json()


# --- activation
async def test_activation_is_persisted_and_guarded(api, world):
    inv = await investigated(api, approve=False)
    assert (await api.post(f"/api/investigations/{inv}/watch", json=ALL)).status_code == 409  # not reviewed yet
    await api.post(f"/api/investigations/{inv}/review", json={"decision": "approved"})
    assert (await api.post(f"/api/investigations/{inv}/watch", json={**ALL, "interval_minutes": 7})).status_code == 422
    r = await api.post(f"/api/investigations/{inv}/watch", json=ALL)
    assert r.status_code == 201 and r.json()["session"]["status"] == "active" and r.json()["session"]["next_run_at"]
    assert (await api.post(f"/api/investigations/{inv}/watch", json=ALL)).status_code == 409  # one at a time
    row = await api.repo._one("select * from monitoring_sessions where investigation_id=%s", (inv,))
    assert row["interval_minutes"] == 60 and (row["ends_at"] - row["started_at"]).total_seconds() == 24 * 3600


async def test_demo_cannot_be_monitored(api, world):
    inv = (await api.post("/api/demo")).json()["id"]
    await finish(api, inv)
    await api.post(f"/api/investigations/{inv}/review", json={"decision": "approved"})
    r = await api.post(f"/api/investigations/{inv}/watch", json=ALL)
    assert r.status_code == 409 and "fictional" in r.json()["detail"]


async def test_frequency_beyond_the_search_allowance_is_refused(api, world, monkeypatch):
    monkeypatch.setattr(get_settings(), "watch_daily_searches", 30)
    inv = await investigated(api)
    r = await api.post(f"/api/investigations/{inv}/watch", json={**ALL, "interval_minutes": 15})
    assert r.status_code == 409 and "96 searches a day" in r.json()["detail"]
    offered = {x["minutes"]: x["available"] for x in (await api.get(f"/api/investigations/{inv}/watch")).json()["intervals"]}
    assert not offered[15] and offered[60]


# --- the cycle
async def test_no_change_cycle_uses_no_ai_and_makes_no_version(api, world):
    inv = await monitored(api)
    w = await check(api, inv)
    assert w["executions"][0]["status"] == "no_change" and w["executions"][0]["duplicates"] == 1
    assert w["session"]["cycles"] == 1 and w["session"]["last_success_at"] and w["session"]["next_run_at"]
    api.llm.calls.clear()
    w = await check(api, inv)
    assert api.llm.calls == [] and w["session"]["cycles"] == 2
    assert (await detail(api, inv))["investigation"]["current_version"] == 1 and (await notes(api))["items"] == []
    assert world.searches[-2][2] == "month" and world.searches[-1][2] == "week"


async def test_new_source_creates_a_version_and_keeps_the_original(api, world):
    inv = await monitored(api)
    original = (await api.get(f"/api/investigations/{inv}/versions/1")).json()
    world.pages.append(OFFICIAL)
    w = await check(api, inv)
    e = w["executions"][0]
    assert e["status"] == "updated" and e["new_sources"] == 1 and e["searches"] == 1 and e["ai_calls"] >= 4
    found = {f["category"]: f for f in w["findings"]}
    assert found["CORROBORATION"]["before"]["status"] == "PARTIALLY_CORROBORATED" and found["CORROBORATION"]["after"]["status"] == "CORROBORATED"
    assert found["DEVELOPMENT"]["material"] and found["DEVELOPMENT"]["quote"] in OFFICIAL["text"]

    d = await detail(api, inv)
    assert d["investigation"]["current_version"] == 2 and d["report"]["report_json"]["claims"][0]["status"] == "CORROBORATED"
    assert any(c["claim_text"] == "The Service opened an inquiry into the cause." for c in d["claims"])
    assert [v["version"] for v in d["versions"]] == [2, 1] and d["versions"][0]["review_decision"] is None
    assert (await api.get(f"/api/investigations/{inv}/versions/1")).json() == original
    with pytest.raises(psycopg.Error):  # history cannot be rewritten, not even by the server
        await api.repo._exec("update investigation_versions set report_markdown='x' where investigation_id=%s", (inv,))

    n = await notes(api)
    assert n["unread"] == 2 and all(x["finding_id"] and x["sources"][0]["url"] == OFFICIAL["url"] for x in n["items"])
    await api.post("/api/notifications/read", json={})
    assert (await notes(api))["unread"] == 0

    r = await api.post(f"/api/investigations/{inv}/versions/2/review", json={"decision": "approved"})
    assert r.status_code == 200
    assert (await api.post(f"/api/investigations/{inv}/versions/2/review", json={"decision": "rejected"})).status_code == 409


async def test_same_story_is_never_reported_twice(api, world):
    inv = await monitored(api)
    world.pages.append(OFFICIAL)
    await check(api, inv)
    copy = {**OFFICIAL, "url": "https://mirror.example/x", "publisher": "Mirror"}
    world.pages.append(copy)
    w = await check(api, inv)
    assert w["executions"][0]["status"] == "no_change" and w["executions"][0]["new_sources"] == 0
    seen = await api.repo._one("select * from monitoring_seen where outcome='copy' and investigation_id=%s", (inv,))
    assert seen["url"] == copy["url"] and "same text" in seen["reason"]
    assert (await notes(api))["unread"] == 2 and (await detail(api, inv))["investigation"]["current_version"] == 2


async def test_unrelated_page_is_dropped_and_remembered(api, world):
    inv = await monitored(api)
    world.pages.append(page("far", "Far News", "A completely different fire destroyed a barn in another country last week, said police.", same="no"))
    w = await check(api, inv)
    assert w["executions"][0]["status"] == "no_change" and w["executions"][0]["irrelevant"] == 1 and w["totals"]["new_sources"] == 0
    api.llm.calls.clear()
    await check(api, inv)
    assert api.llm.calls == []  # not read a second time


async def test_contradiction_is_recorded_with_both_sides(api, world):
    first = page("clinic", "Clinic Weekly", "Hospital officials told Clinic Weekly that nobody was injured and all staff left safely.",
                 links=[("C2", "supports", "nobody was injured and all staff left safely")])
    world.pages.append(first)
    inv = await monitored(api)
    world.pages.append(DISPUTE)
    w = await check(api, inv)
    f = next(f for f in w["findings"] if f["category"] == "CONTRADICTION")
    assert f["material"] and f["after"]["status"] == "CONFLICTING" and "injured" in f["quote"]
    assert [u["claim_key"] for u in w["unresolved"]] == ["C2"]
    evidence = [e for e in (await detail(api, inv))["evidence"] if e["claim_id"] == next(
        c["id"] for c in (await detail(api, inv))["claims"] if c["claim_key"] == "C2")]
    assert {e["relationship"] for e in evidence} == {"supports", "contradicts"}
    assert any(n["kind"] == "contradiction" for n in (await notes(api))["items"])


async def test_unsupported_or_minor_proposals_do_not_change_conclusions(api, world):
    inv = await monitored(api)
    world.pages.append(page("gossip", "Gossip", "Neighbours near the depot said the smell lingered for several hours after the crews had left.",
                            items=[("DEVELOPMENT", "The owner was arrested.", "The owner was arrested by police on site")]))  # invented quote
    w = await check(api, inv)
    assert w["executions"][0]["status"] == "no_change" and w["findings"] == [] and w["executions"][0]["new_sources"] == 1
    assert any("1 discarded" in x["message"] for x in w["log"])


async def test_correction_on_a_known_page_is_noticed(api, world):
    inv = await monitored(api)
    line = ("Correction: an earlier version of this article said that the fire began in the workshop. "
            "Investigators have since established that it started in the fuel store, and the article has been amended to reflect this finding.")
    changed = {**world.pages[0], "text": world.pages[0]["text"] + "\n" + line, "places": [], "links": []}
    world.pages[0] = changed
    llm = api.llm
    llm.WatchOutput = lambda user: type(llm).WatchOutput(llm, user) if "Correction" not in user else __import__("app.schemas.agents", fromlist=["x"]).WatchOutput(
        items=[dict(category="CORRECTION", statement="The fire started in the fuel store, not the workshop.", source_key="S2",
                    quote="it started in the fuel store", claim_key=None, significance="major", sensitive=True)])
    from app.schemas import agents as A
    llm.SourceMappingOutput = lambda user: A.SourceMappingOutput(
        sources=[A.SourceAssessment(source_key="S2", source_type="news", same_incident="yes", attributed_origin=None)], links=[])
    w = await check(api, inv)
    assert [f["category"] for f in w["findings"]] == ["CORRECTION"] and w["findings"][0]["material"]
    s = {s["source_key"]: s for s in (await detail(api, inv))["sources"]}
    assert s["S2"]["independence_group"] == s["S1"]["independence_group"]  # the same outlet does not count twice


# --- control
async def test_pause_resume_modify_and_stop(api, world):
    inv = await monitored(api)

    async def act(a):
        return await api.post(f"/api/investigations/{inv}/watch/action", json={"action": a})
    assert (await act("pause")).json()["session"]["status"] == "paused"
    await api.sched.tick()
    assert api.sched.current is None  # nothing runs while paused
    assert (await act("pause")).status_code == 409
    assert (await act("resume")).json()["session"]["status"] == "active"
    r = await api.patch(f"/api/investigations/{inv}/watch", json={"interval_minutes": 360, "duration_hours": 72, "scope": ["news"]})
    assert r.json()["session"]["interval_minutes"] == 360 and r.json()["session"]["scope"] == ["news"]
    w = await check(api, inv)
    assert w["session"]["cycles"] == 1 and all(news for _, news, _ in world.searches[-1:])
    assert (await act("stop")).json()["session"]["status"] == "stopped"
    api.sched.current = None
    await api.sched.tick()
    assert api.sched.current is None and (await act("resume")).status_code == 409
    assert (await api.post(f"/api/investigations/{inv}/watch", json=ALL)).status_code == 201  # a new session, old history kept
    assert len((await api.get(f"/api/investigations/{inv}/watch")).json()["executions"]) == 1


async def test_pausing_during_a_check_keeps_its_result_and_stays_paused(api, world):
    inv = await monitored(api)
    world.pages.append(OFFICIAL)
    real = api.watch.commit

    async def pause_then_commit(*a, **k):
        await api.post(f"/api/investigations/{inv}/watch/action", json={"action": "pause"})
        return await real(*a, **k)
    api.watch.commit = pause_then_commit
    try:
        w = await check(api, inv)
    finally:
        del api.watch.commit
    assert w["session"]["status"] == "paused" and w["session"]["next_run_at"] is None and w["executions"][0]["status"] == "updated"


async def test_expired_period_ends_monitoring(api, world):
    inv = await monitored(api)
    await api.repo._exec("update monitoring_sessions set started_at=now()-interval '2 days', ends_at=now()-interval '1 minute' where investigation_id=%s", (inv,))
    w = await check(api, inv)
    assert w["session"]["status"] == "expired" and w["executions"] == [] and (await notes(api))["items"][0]["kind"] == "monitoring_ended"


# --- failure
async def test_failures_are_recorded_retried_and_reported_once(api, world):
    inv = await monitored(api)
    world.down = True
    for n in range(1, 5):
        w = await check(api, inv)
        assert w["session"]["consecutive_failures"] == n and w["executions"][0]["status"] == "failed"
    assert "503" in w["executions"][0]["error_message"] and w["session"]["cycles"] == 0 and w["session"]["last_success_at"] is None
    assert [x["kind"] for x in (await notes(api))["items"]] == ["monitoring_failing"]
    world.down = False
    w = await check(api, inv)
    assert w["session"]["consecutive_failures"] == 0 and w["executions"][0]["status"] == "no_change"


async def test_persistent_failure_pauses_with_a_reason(api, world):
    inv = await monitored(api)
    world.down = True
    for _ in range(10):
        w = await check(api, inv)
    assert w["session"]["status"] == "paused" and "10 failed checks" in w["session"]["status_reason"]


async def test_used_up_allowances_defer_the_check_honestly(api, world, monkeypatch):
    inv = await monitored(api)
    world.credits = 20
    w = await check(api, inv)
    assert w["executions"][0]["status"] == "deferred" and "20 search credits" in w["executions"][0]["error_message"]
    assert w["session"]["cycles"] == 0 and w["session"]["consecutive_failures"] == 0
    world.credits = 900
    world.pages.append(OFFICIAL)
    used = (await api.watch.spent_today())["ai_calls"]
    monkeypatch.setattr(get_settings(), "watch_daily_ai_calls", used)
    assert (await check(api, inv))["executions"][0]["status"] == "deferred"
    monkeypatch.undo()
    world.install(monkeypatch.setattr)
    assert (await check(api, inv))["executions"][0]["status"] == "updated"  # the new page was not lost


# --- scheduling guarantees
async def test_two_workers_never_run_the_same_check(api, world):
    inv = await monitored(api)
    workers = [make_scheduler(api) for _ in range(5)]
    got = await asyncio.gather(*(api.watch.claim_due(s.worker, 60) for s in workers))
    assert sum(g is not None for g in got) == 1
    assert (await api.repo._one("select count(*) n from monitoring_executions where investigation_id=%s", (inv,)))["n"] == 1


async def test_a_worker_that_lost_its_lease_cannot_write(api, world):
    inv = await monitored(api)
    s, e, _ = await api.watch.claim_due("old", 60)
    await api.repo._exec("update monitoring_sessions set lease_until=now()-interval '1 second' where investigation_id=%s", (inv,))
    s2, e2, resumed = await api.watch.claim_due("new", 60)
    assert resumed and e2["id"] == e["id"] and e2["attempts"] == 2
    assert not await api.watch.renew(s["id"], "old", 60)
    with pytest.raises(LeaseLost):
        await api.watch.finish(s, e, "old", "no_change")
    assert (await api.repo._one("select status from monitoring_executions where id=%s", (e["id"],)))["status"] == "running"


async def test_missed_checks_after_downtime_run_once_not_in_a_burst(api, world):
    inv = await monitored(api)
    await api.repo._exec("update monitoring_sessions set next_run_at=now()-interval '5 hours' where investigation_id=%s", (inv,))
    await api.sched.tick()
    await api.sched.current
    w = (await api.get(f"/api/investigations/{inv}/watch")).json()
    assert len(w["executions"]) == 1 and any("started late" in x["message"] for x in w["log"])
    row = await api.repo._one("select extract(epoch from next_run_at-now()) s from monitoring_sessions where investigation_id=%s", (inv,))
    assert 0 < row["s"] <= 3600


async def test_schedule_and_unfinished_check_survive_a_killed_server(api, world):
    """A real worker process is killed with SIGKILL in the middle of a check. A new process must finish that same check."""
    inv = await monitored(api)
    env = {**os.environ, "SEARCH_API_KEY": "test", "WATCH_TICK_S": "0.3", "WATCH_LEASE_S": "2", "PYTHONUNBUFFERED": "1"}

    def start(*args):
        return subprocess.Popen([sys.executable, "-m", "tests.crash_worker", *args], cwd=Path(__file__).parent.parent, env=env,
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)

    async def lines(p, until):
        out = []
        while line := await asyncio.wait_for(asyncio.to_thread(p.stdout.readline), 30):
            out.append(line.strip())
            if out[-1] == until:
                break
        return out

    async def execs():
        return await api.repo._all("select * from monitoring_executions where investigation_id=%s", (inv,))

    first = start("hang")
    before = await lines(first, "CALL WatchOutput")
    os.kill(first.pid, signal.SIGKILL)
    first.wait()
    assert "CALL SourceMappingOutput" in before
    [e] = await execs()
    assert e["status"] == "running"

    second = start()
    try:
        for _ in range(150):
            if (await execs())[0]["status"] != "running":
                break
            await asyncio.sleep(0.2)
    finally:
        second.terminate()
        after = second.communicate(timeout=20)[0]
    [done] = await execs()
    assert done["id"] == e["id"] and done["status"] == "updated" and done["attempts"] == 2
    assert "SourceMappingOutput" not in after and "WatchOutput" in after  # finished steps were not paid for twice
    d = await detail(api, inv)
    assert d["investigation"]["current_version"] == 2
    keys = [s["source_key"] for s in d["sources"]]
    assert len(keys) == len(set(keys)) == 2
    w = (await api.get(f"/api/investigations/{inv}/watch")).json()
    assert w["session"]["status"] == "active" and w["session"]["next_run_at"] and any("Picked up again" in x["message"] for x in w["log"])


async def test_scheduler_status_is_measured_not_assumed(api, world):
    await api.repo._exec("delete from langgraph.scheduler_workers")
    assert (await api.get("/api/watch")).json()["scheduler"]["alive"] is False
    await api.sched.tick()
    assert (await api.get("/api/watch")).json()["scheduler"]["alive"] is True


# --- map, and the two modules together
async def test_new_place_updates_the_map_and_keeps_the_old_one(api, world):
    inv = await monitored(api)
    m = (await api.get("/api/map")).json()
    [here] = [x for x in m["locations"] if x["is_primary"]]
    assert here["original_text"] == "Riverside Depot" and here["precision_level"] == "EXACT_LOCATION" and here["source_keys"] == ["S1"]
    world.pages.append(ELSEWHERE)
    w = await check(api, inv)
    f = next(f for f in w["findings"] if f["category"] == "LOCATION_UPDATE")
    assert f["material"] and "Northgate Yard" in f["statement"]
    m = (await api.get("/api/map")).json()
    now = {x["original_text"]: x for x in m["locations"] if x["last_version"] is None}
    assert set(now) == {"Riverside Depot", "Northgate Yard"} and all(x["conflicts"] for x in now.values())
    assert now["Northgate Yard"]["first_version"] == 2 and now["Northgate Yard"]["source_keys"] == ["S2"]
    past = [x for x in m["locations"] if x["last_version"] == 1]
    assert past and past[0]["original_text"] == "Riverside Depot" and past[0]["conflicts"] is False
    assert any(n["kind"] == "location_update" for n in (await notes(api))["items"])
    i = m["incidents"][0]
    assert i["monitoring"] == "active" and i["contradicting_sources"] == 1 and i["supporting_sources"] == 1 and "material finding" in i["last_check"]["summary"]
    assert {s["url"] for s in m["sources"]} == {world.pages[0]["url"], ELSEWHERE["url"]}


async def test_later_time_is_a_timeline_update(api, world):
    world.pages[0] = {**world.pages[0], "times": [("Monday morning", "2026-12-21")]}
    inv = await monitored(api)
    world.pages.append(page("clock", "Clock News", "The alarm was raised at 06:40 on Monday 21 December, the depot's operator told Clock News in a statement.",
                            times=[("06:40 on Monday 21 December", "2026-12-21T06:40:00")]))
    w = await check(api, inv)
    f = next(f for f in w["findings"] if f["category"] == "TIMELINE_UPDATE")
    assert f["material"] and f["after"]["time"] == "2026-12-21 06:40" and f["before"]["time"] == "2026-12-21"
    m = (await api.get("/api/map")).json()["incidents"][0]
    assert m["event_at_local"].startswith("2026-12-21T06:40") and m["event_basis"] == "sources"


async def test_nearby_report_is_flagged_but_never_joined(api, world):
    world.pages[0] = {**world.pages[0], "times": [("Monday", "2026-12-21")]}
    a = await monitored(api)
    b = await investigated(api, title="Smoke near the depot")
    w = await check(api, a)
    assert w["executions"][0]["status"] == "no_change"  # a nearby report is not evidence
    [link] = (await api.get("/api/map")).json()["links"]
    assert {link["investigation_a"], link["investigation_b"]} == {a, b} and link["status"] == "possible" and link["factors"]
    bob = {"X-Dev-User": "bob@example.com"}
    assert (await api.post(f"/api/incident-links/{link['id']}", json={"status": "confirmed"}, headers=bob)).status_code == 404
    await api.post(f"/api/incident-links/{link['id']}", json={"status": "dismissed"})
    await check(api, a)
    assert (await api.get("/api/map")).json()["links"][0]["status"] == "dismissed"  # the user's decision stands


async def test_new_nearby_report_is_announced_once(api, world):
    world.pages[0] = {**world.pages[0], "times": [("Monday", "2026-12-21")]}
    a = await monitored(api)
    await check(api, a)
    await investigated(api, title="Smoke near the depot")
    await check(api, a)
    await check(api, a)
    kinds = [n["kind"] for n in (await notes(api))["items"]]
    assert kinds == ["nearby_report"]


async def test_nearby_flag_disappears_when_new_evidence_moves_the_place(api, world):
    world.pages[0] = {**world.pages[0], "times": [("Monday", "2026-12-21")]}
    a = await monitored(api)
    await investigated(api, title="Smoke near the depot")
    assert len((await api.get("/api/map")).json()["links"]) == 1
    world.pages.append(page("clock", "Clock News", "The operator's own log shows that the alarm was raised on 2 December, long before the first reports.",
                            times=[("2 December", "2026-12-02")]))
    world.pages.append(page("log", "Harbour Post", "Harbour Post has seen a fire service record that also dates the call to 2 December this year.",
                            times=[("2 December", "2026-12-02")]))
    w = await check(api, a)
    assert any(f["category"] == "TIMELINE_UPDATE" for f in w["findings"])
    assert (await api.get("/api/map")).json()["links"] == []


async def test_demo_places_never_reach_the_real_map(api, world):
    inv = (await api.post("/api/demo")).json()["id"]
    await finish(api, inv)
    m = (await api.get("/api/map")).json()
    assert m["incidents"] == [] and m["locations"] == [] and m["synthetic"] == 1


async def test_database_rejects_invalid_coordinates(api, world):
    inv = await investigated(api)
    for lat, lon in ((91, 0), (0, 181), (0, 0)):
        with pytest.raises(psycopg.errors.CheckViolation):
            await api.repo._exec("update investigation_locations set latitude=%s, longitude=%s where investigation_id=%s", (lat, lon, inv))
    for lat, lon in ((91, 0), (10, 181), (0, 0), (10, None)):
        r = await api.post("/api/investigations", json={**REPORT, "reported_latitude": lat, "reported_longitude": lon})
        assert r.status_code == 422, (lat, lon)


# --- access
async def test_other_users_see_nothing(api, world):
    inv = await monitored(api)
    world.pages.append(OFFICIAL)
    await check(api, inv)
    bob = {"X-Dev-User": "bob@example.com"}
    for path in (f"/investigations/{inv}/watch", f"/investigations/{inv}/versions/1"):
        assert (await api.get(f"/api{path}", headers=bob)).status_code == 404
    assert (await api.post(f"/api/investigations/{inv}/watch/action", json={"action": "stop"}, headers=bob)).status_code == 404
    m = (await api.get("/api/map", headers=bob)).json()
    assert m["incidents"] == m["locations"] == m["sources"] == []
    assert (await api.get("/api/notifications", headers=bob)).json()["items"] == [] and (await api.get("/api/watch", headers=bob)).json()["sessions"] == []

    owner = (await api.repo._one("select user_id from investigations where id=%s", (inv,)))["user_id"]
    tables = ("investigation_versions", "monitoring_sessions", "monitoring_executions", "monitoring_log", "monitoring_findings", "monitoring_seen",
              "investigation_locations", "notifications")
    for uid, expected in ((owner, True), ("00000000-0000-0000-0000-000000000001", False)):
        async with api.repo.pool.connection() as c, c.transaction():
            await c.execute("select set_config('request.jwt.claim.sub', %s, true)", (str(uid),))
            await c.execute("set local role authenticated")
            for t in tables:
                n = (await (await c.execute(f"select count(*) n from {t}")).fetchone())["n"]
                assert (n > 0) is expected, t
    async with api.repo.pool.connection() as c:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            async with c.transaction():
                await c.execute("set local role authenticated")
                await c.execute("update monitoring_sessions set status='stopped'")
