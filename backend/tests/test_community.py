"""Community evidence, end to end on a real database, with real image and video files."""
import io
import subprocess

import imageio_ffmpeg
import psycopg
import pytest
from PIL import ExifTags, Image

from app.agents.community_agent import blames, mixes_hurt_and_dead, place_query, read, borrowed
from app.config import get_settings
from app.main import app
from app.orchestration.intake import Intake
from app.schemas import agents as A
from app.services import storage
from app.services.assessment import tally
from app.services.llm import LLMError
from app.tools.media_analysis import clean_image, sniff
from tests.test_watchtower import ELSEWHERE, OFFICIAL, check, detail, investigated, make_scheduler, monitored, notes, world  # noqa: F401

STORY = {"statement": "I was at the bus stop. A fire broke out at the depot and three people were hurt.", "basis": "witnessed", "place": "Northgate Yard",
         "date": "2026-12-20", "time": "08:15"}


def photo(colour="red") -> bytes:
    img, buf = Image.new("RGB", (400, 300), colour), io.BytesIO()
    exif = Image.Exif()
    exif[ExifTags.Base.Make] = "SecretPhone"
    exif.get_ifd(ExifTags.IFD.Exif)[ExifTags.Base.DateTimeOriginal] = "2026:12:20 08:15:00"
    exif.get_ifd(ExifTags.IFD.GPSInfo)[ExifTags.GPS.GPSLatitude] = (51.0, 30.0, 0.0)
    img.save(buf, "JPEG", exif=exif)
    return buf.getvalue()


@pytest.fixture(scope="module")
def clip(tmp_path_factory):
    def make(seconds=2, name="a.mov", sound=True):
        out = tmp_path_factory.mktemp("v") / name
        subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc=s=160x120:r=5:d={seconds}",
                        *(["-f", "lavfi", "-i", f"sine=d={seconds}"] if sound else []), "-metadata", "location=+51.5000-000.1000/",
                        "-metadata", "make=SecretPhone", "-metadata", "creation_time=2026-12-20T08:15:00Z", "-movflags", "use_metadata_tags",
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", str(out)], check=True)
        return out.read_bytes()
    return make


@pytest.fixture
async def crowd(api, world):  # noqa: F811
    def community(user):
        links = [A.CommunityLink(claim_key="C1", stance="agrees", quote="A fire broke out at the depot", explanation="x"),
                 A.CommunityLink(claim_key="C2", stance="disagrees", quote="three people were hurt", explanation="x"),
                 A.CommunityLink(claim_key="C1", stance="agrees", quote="words the sender never wrote", explanation="x")]
        return A.CommunityOutput(summary="The sender reports a fire and three people hurt.", about_incident="yes", links=links,
                                 geocoding_query="Northgate Yard, Testford", search_queries=["Riverside Depot fire injured"])
    api.llm.CommunityOutput = community
    world.install(lambda t, v: None)  # already installed; the geocoder below is the same one
    api.intake = Intake(app.state.community, app.state.watch, api.llm, get_settings(), api.runner.graph)
    api.sched.intake = api.intake
    return world


@pytest.fixture(autouse=True)
def places(monkeypatch):
    from tests.fakes import World
    monkeypatch.setattr("app.orchestration.intake.geocode", World().geocode)


async def opened(api, inv, **k) -> str:
    r = await api.post(f"/api/investigations/{inv}/community/link", json={"title": "Fire at the depot", "note": "Did you see it?", **k})
    assert r.status_code == 201, r.text
    return r.json()["link"]["token"]


async def send(api, token, files=(), headers=None, **k):
    data = {k: v for k, v in {**STORY, **k}.items() if v is not None}
    parts = [("files", (f"f{i}", f)) for i, f in enumerate(files)] or [("files", ("", b""))]
    return await api.post(f"/api/contribute/{token}", data=data, files=parts, headers={"X-Dev-User": "", **(headers or {})})


async def community(api, inv):
    return (await api.get(f"/api/investigations/{inv}/community")).json()


async def decide(api, inv, item, decision="accept"):
    return await api.post(f"/api/investigations/{inv}/community/{item['id']}/decision", json={"decision": decision})


async def work(api, sched=None):
    sched = sched or api.sched
    await sched.tick()
    if sched.current:
        await sched.current


async def received(api, files=(), inv=None, **k):
    inv = inv or await investigated(api)
    r = await send(api, await opened(api, inv), files, **k)
    assert r.status_code == 201, r.text
    return inv, (await community(api, inv))["items"][0]


# --- the public form
async def test_link_is_for_approved_real_investigations_and_reveals_only_its_own_text(api, crowd):
    inv = await investigated(api, approve=False)
    url = f"/api/investigations/{inv}/community/link"
    assert (await api.post(url, json={"title": "Fire"})).status_code == 409
    await api.post(f"/api/investigations/{inv}/review", json={"decision": "approved"})
    token = await opened(api, inv)
    shown = await api.get(f"/api/contribute/{token}", headers={"X-Dev-User": ""})
    assert set(shown.json()) == {"title", "note", "max_mb", "max_photos", "max_seconds"} and "Smoke was seen" not in shown.text
    newer = await opened(api, inv)
    assert (await api.get(f"/api/contribute/{token}")).status_code == 404 and (await send(api, token)).status_code == 404
    await api.post(f"{url}/close")
    assert (await send(api, newer)).status_code == 404 and (await community(api, inv))["link"] is None


async def test_submission_waits_uses_no_ai_and_changes_nothing(api, crowd, clip):
    inv = await investigated(api)
    before, calls = await detail(api, inv), len(api.llm.calls)
    token = await opened(api, inv)
    assert (await send(api, token, [photo(), clip()])).json() == {"ok": True}
    await work(api)
    item = (await community(api, inv))["items"][0]
    assert item["status"] == "pending" and [f["kind"] for f in item["files"]] == ["image", "video"] and len(api.llm.calls) == calls
    after = await detail(api, inv)
    assert after["claims"] == before["claims"] and after["evidence"] == before["evidence"] and after["investigation"]["current_version"] == 1
    n = await notes(api)
    assert [x["kind"] for x in n["items"]] == ["community_report"]
    await send(api, token)
    assert len((await notes(api))["items"]) == 1  # not one per submission


async def test_private_details_in_files_are_removed_before_storage(api, crowd, clip):
    inv, item = await received(api, [photo(), clip()])
    for f in item["files"]:
        raw = (await api.get(f"/api/investigations/{inv}/community/{item['id']}/files/{f['id']}")).content
        assert b"SecretPhone" not in raw and b"+51.5000" not in raw and len(raw) > 500
        assert f["embedded_date"].startswith("2026")
        if f["kind"] == "image":
            assert not Image.open(io.BytesIO(raw)).getexif()
        else:
            still = await api.get(f"/api/investigations/{inv}/community/{item['id']}/files/{f['id']}?stills=true")
            assert Image.open(io.BytesIO(still.content)).width == 3 * 640 + 16
    assert b"SecretPhone" in photo() and b"SecretPhone" in clip()  # the check itself can fail


@pytest.mark.parametrize("bad,code", [({"statement": "short"}, 422), ({"date": "2999-01-01"}, 422), ({"basis": "expert"}, 422), ({"website": "spam"}, 422)])
async def test_invalid_reports_are_refused(api, crowd, bad, code):
    inv = await investigated(api)
    assert (await send(api, await opened(api, inv), **bad)).status_code == code
    assert not (await community(api, inv))["items"]


async def test_bad_files_are_refused_and_nothing_is_kept(api, crowd, clip, monkeypatch):
    inv = await investigated(api)
    token = await opened(api, inv)
    playlist = b"#EXTM3U\n#EXTINF:1,\nfile:///etc/passwd\n"
    for files, code in (([playlist], 415), ([b"%PDF-1.4"], 415), ([b"\x00\x00\x00\x18ftypisom" + playlist * 9], 422), ([b"\xff\xd8\xff broken"], 422),
                        ([clip(63, "long.mp4", False)], 422), ([clip(), clip()], 422), ([photo()] * 4, 422)):
        r = await send(api, token, files)
        assert r.status_code == code, (code, r.text)
    monkeypatch.setattr(get_settings(), "community_max_bytes", 1000)
    assert (await send(api, token, [b"x" * 200_000])).status_code == 413
    assert not (await community(api, inv))["items"]


async def test_limits_per_sender_and_per_link(api, crowd, monkeypatch):
    monkeypatch.setattr(get_settings(), "community_per_sender_per_day", 2)
    monkeypatch.setattr(get_settings(), "community_waiting_per_link", 3)
    token = await opened(api, await investigated(api))
    a, b = {"X-Real-IP": "203.0.113.1"}, {"X-Real-IP": "203.0.113.2"}
    assert [(await send(api, token, headers=h)).status_code for h in (a, a, a, b, b)] == [201, 201, 429, 201, 429]
    stored = str(await api.repo._all("select * from langgraph.contribution_senders"))
    assert "203.0.113" not in stored


async def test_heic_is_not_taken_for_video():
    assert sniff(b"\x00\x00\x00\x18ftypheic") is None and sniff(b"\x00\x00\x00\x18ftypqt  ") == "video/quicktime"
    assert clean_image(photo())[1] == "2026:12:20 08:15:00"


# --- accepting
async def test_accepted_report_makes_a_version_but_never_moves_a_rating(api, crowd, clip):
    inv, item = await received(api, [photo(), clip()])
    before = await detail(api, inv)
    assert (await decide(api, inv, item)).status_code == 200
    assert (await decide(api, inv, item)).status_code == 409
    await work(api)
    item = (await community(api, inv))["items"][0]
    assert item["status"] == "added" and item["version"] == 2, item
    assert item["files"][1]["extracted"]["transcript"].startswith("Three people") and "describe_stills" in api.llm.calls
    assert [x["stance"] for x in item["analysis"]["links"]] == ["agrees", "disagrees"]  # the invented quote is gone

    after = await detail(api, inv)
    keep = ("claim_key", "status", "confidence", "confidence_factors")
    assert [[c[k] for k in keep] for c in after["claims"]] == [[c[k] for k in keep] for c in before["claims"]]
    mine = [e for e in after["evidence"] if e["contribution_id"]]
    assert len(mine) == 2 and {e["relationship"] for e in mine} == {"context"}
    rep = after["report"]["report_json"]
    assert rep["community"][0]["summary"].startswith("The sender reports") and rep["overall_confidence"] == before["report"]["report_json"]["overall_confidence"]
    assert rep["geographic"] == before["report"]["report_json"]["geographic"]
    assert "Community report 1" in after["report"]["report_markdown"]
    v = after["versions"]
    assert v[0]["changes"][0]["category"] == "COMMUNITY_REPORT" and v[0]["review_decision"] == "approved" and not after["investigation"]["update_pending"]
    old = (await api.get(f"/api/investigations/{inv}/versions/1")).json()
    assert not old["report_json"].get("community")

    m = (await api.get("/api/map")).json()
    place = next(x for x in m["locations"] if x["origin"] == "community")
    assert not place["is_primary"] and not place["conflicts"] and m["incidents"][0]["community_reports"] == 1
    assert sum(x["is_primary"] for x in m["locations"] if x["last_version"] is None) == 1
    g = (await api.get(f"/api/investigations/{inv}/graph")).json()
    assert any(n["label"] == "Community report 1" for n in g["nodes"])


async def test_many_identical_reports_prove_nothing(api, crowd):
    inv = await investigated(api)
    token = await opened(api, inv)
    before = {c["claim_key"]: (c["status"], c["confidence"]) for c in (await detail(api, inv))["claims"]}
    for _ in range(5):
        await send(api, token, [photo()])
    items = (await community(api, inv))["items"]
    assert [i["files"][0]["also_in"] for i in items] == [1, 1, 1, 1, None]  # the same photo is pointed out
    for i in items:
        await decide(api, inv, i)
        await work(api)
    d = await detail(api, inv)
    assert d["investigation"]["current_version"] == 6 and {c["claim_key"]: (c["status"], c["confidence"]) for c in d["claims"]} == before
    assert tally("C1", [{"claim_key": "C1", "relationship": "supports", "source_key": None, "contribution_id": "x"}], []) == {"supports": {}, "contradicts": {}}


async def test_database_refuses_community_proof(api, crowd):
    inv, item = await received(api)
    await decide(api, inv, item)
    await work(api)
    with pytest.raises(psycopg.errors.CheckViolation):
        await api.repo._exec("update evidence set relationship='supports' where contribution_id is not null")


async def test_declining_deletes_the_files(api, crowd, clip):
    inv, item = await received(api, [photo(), clip()])
    paths = [p for f in await app.state.community.files(item["id"]) for p in (f["storage_path"], f["stills_path"]) if p]
    assert len(paths) == 3 and await storage.load(paths[0])
    assert (await decide(api, inv, item, "decline")).json()["items"][0]["status"] == "declined"
    for p in paths:
        with pytest.raises(OSError):
            await storage.load(p)
    assert (await decide(api, inv, item)).status_code == 409


async def test_failure_is_shown_and_can_be_retried_without_repeating_paid_steps(api, crowd, clip):
    inv, item = await received(api, [clip()])
    api.llm.fail["CommunityOutput"] = 1
    await decide(api, inv, item)
    await work(api)
    item = (await community(api, inv))["items"][0]
    assert item["status"] == "failed" and "scripted failure" in item["error_message"]
    await decide(api, inv, item)
    await work(api)
    assert (await community(api, inv))["items"][0]["status"] == "added" and api.llm.calls.count("transcribe") == 1


async def test_a_stopped_server_leaves_the_work_for_the_next_one(api, crowd, clip):
    inv, item = await received(api, [clip()])
    await decide(api, inv, item)
    taken = await app.state.community.claim("dead-worker", 120)
    assert taken and await app.state.community.claim("other", 120) is None  # held
    await api.repo._exec("update contributions set lease_until=now() - interval '1 second'")
    await work(api, make_with_intake(api))
    assert (await community(api, inv))["items"][0]["status"] == "added"
    await api.intake.run(taken, "dead-worker")  # the first worker wakes up again: it may not write
    assert (await detail(api, inv))["investigation"]["current_version"] == 2


def make_with_intake(api):
    s = make_scheduler(api)
    s.intake = api.intake
    return s


async def test_unreadable_media_is_reported_not_hidden(api, crowd, clip, monkeypatch):
    async def broken(*a, **k):
        raise LLMError("image description unavailable: test")
    monkeypatch.setattr(api.llm, "describe_image", broken)
    inv, item = await received(api, [photo()])
    await decide(api, inv, item)
    await work(api)
    f = (await community(api, inv))["items"][0]["files"][0]
    assert "unavailable" in f["extracted"]["picture_error"]


async def test_accusations_are_not_repeated(api, crowd):
    state = {"report": {"title": "t", "description": "d"}, "claims": [{"key": "C1", "claim_type": "event", "text": "A fire broke out."}]}
    api.llm.CommunityOutput = lambda _: A.CommunityOutput(summary="The sender says the owner is to be blamed.", about_incident="yes", geocoding_query=None,
                                                          search_queries=["owner arrested fire"], links=[])
    from app.agents.base import AgentContext
    c = {**STORY, "place_text": None, "observed_date": None, "observed_time": None}
    a = await read(c, [], state, AgentContext(api.llm, get_settings()))
    assert a["accuses"] and "blamed" not in a["summary"] and a["search_queries"] == []
    api.llm.CommunityOutput = lambda _: A.CommunityOutput(summary="The sender saw smoke. They say the owner is to be blamed.", about_incident="yes",
                                                          geocoding_query=None, search_queries=[], links=[])
    assert (await read(c, [], state, AgentContext(api.llm, get_settings())))["summary"] == "The sender saw smoke. A part about who is to blame was left out."


def test_our_report_is_not_put_in_the_senders_mouth():
    """Seen live: the sender said the towers stood, and the summary said they reported the towers had collapsed."""
    report = {"title": "Fire at Notre-Dame cathedral", "location": "Notre-Dame, Paris, France",
              "description": "A large fire broke out at Notre-Dame cathedral in Paris on the evening of 15 April 2019, and the spire collapsed. "
                             "A forwarded message says that both bell towers collapsed too."}
    claims = [{"text": "Both bell towers collapsed, according to a forwarded message."}]
    body = "Account (passed on from someone else): The two bell towers were still standing after the fire.\nPlace given: Notre-Dame, Paris"
    bad = ("The sender reports a large fire at Notre-Dame cathedral in Paris, stating it occurred on the evening of 15 April 2019, that the spire "
           "collapsed, and that both bell towers collapsed according to a forwarded message.")
    assert borrowed(bad, body, report, claims)
    assert not borrowed("The sender reports that the two bell towers were still standing after the fire at Notre-Dame cathedral in Paris.", body, report, claims)


def test_hurt_is_not_dead():
    """The real model marked "sixteen people were hurt" as disagreeing with "16 fatalities"."""
    assert mixes_hurt_and_dead("About sixteen people were hurt.", "The crash resulted in 16 fatalities.")
    assert mixes_hurt_and_dead("Two people died.", "Two people were injured.")
    assert not mixes_hurt_and_dead("three people were hurt", "Nobody was injured.")
    assert not mixes_hurt_and_dead("two died, nine were hurt", "Two people died.")


def test_detention_and_vague_places_are_caught():
    """Both came from a run with the real model."""
    assert blames("Police took the driver away.") and blames("He is in custody") and not blames("The police closed the road.")
    assert place_query("Lisbon, Portugal", "Rua da Gloria", "Lisbon") == "Rua da Gloria, Lisbon"
    assert place_query("Rua da Gloria, Lisbon, Portugal", "Rua da Gloria", "Lisbon") == "Rua da Gloria, Lisbon, Portugal"
    assert place_query("Lisbon", None, "Lisbon") is None


# --- together with Watchtower
async def test_watchtower_follows_the_lead_and_keeps_the_report(api, crowd):
    inv = await monitored(api)
    await check(api, inv)
    _, item = await received(api, inv=inv)
    await decide(api, inv, item)
    await work(api)
    crowd.pages.append(OFFICIAL)
    crowd.searches.clear()
    w = await check(api, inv)
    assert crowd.searches[0][0] == "Riverside Depot fire injured"  # an independent search for what the sender said
    assert w["executions"][0]["status"] == "updated"
    d = await detail(api, inv)
    assert d["investigation"]["current_version"] == 3 and d["report"]["report_json"]["community"][0]["number"] == 1
    assert any(c["context"] and c["context"][-1]["title"] == "Community report 1" for c in d["report"]["report_json"]["claims"])
    # The new version was written by Watchtower, so it must be read before more is added on top.
    _, item = await received(api, inv=inv)
    assert (await decide(api, inv, item)).status_code == 409


async def test_report_added_during_a_check_is_not_lost(api, crowd, monkeypatch):
    inv = await monitored(api)
    _, item = await received(api, inv=inv)
    await decide(api, inv, item)
    crowd.pages.append(ELSEWHERE)
    original, done = crowd.search, []

    async def search(*a, **k):
        if not done:
            done.append(1)
            await api.intake.run(await app.state.community.claim("second-worker", 120), "second-worker")
        return await original(*a, **k)
    monkeypatch.setattr(crowd, "search", search)
    api.sched.intake = None
    w = await check(api, inv)
    assert w["executions"][0]["status"] == "deferred" and "repeated" in w["executions"][0]["error_message"]
    w = await check(api, inv)
    d = await detail(api, inv)
    assert w["executions"][0]["status"] == "updated" and d["investigation"]["current_version"] == 3 and d["report"]["report_json"]["community"]


async def test_other_users_and_the_database_api_see_nothing(api, crowd):
    inv, item = await received(api, [photo()])
    other = {"X-Dev-User": "mallory@example.com"}
    f = item["files"][0]["id"]
    for path in ("", f"/{item['id']}/files/{f}"):
        assert (await api.get(f"/api/investigations/{inv}/community{path}", headers=other)).status_code == 404
    assert (await api.post(f"/api/investigations/{inv}/community/{item['id']}/decision", json={"decision": "accept"}, headers=other)).status_code == 404
    async with app.state.pool.connection() as c, c.transaction():
        uid = (await (await c.execute("select id from auth.users where email='alice@example.com'")).fetchone())["id"]
        await c.execute("set local role authenticated")
        for who, n in ((uid, 1), ("00000000-0000-0000-0000-000000000001", 0)):
            await c.execute("select set_config('request.jwt.claim.sub', %s, true)", (str(who),))
            for table in ("contributions", "contribution_links", "contribution_files"):
                assert (await (await c.execute(f"select count(*) n from {table}")).fetchone())["n"] == n, (table, who)
