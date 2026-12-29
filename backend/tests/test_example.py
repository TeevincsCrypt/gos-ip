"""One investigation can be read by anyone, as last approved. Nothing newer or private may leak with it."""
import pytest

from app.config import get_settings
from tests.test_watchtower import ALL, DISPUTE, ELSEWHERE, OFFICIAL, check, detail, investigated, world  # noqa: F401

NOBODY = {"X-Dev-User": ""}
PARTS = ("", "/live", "/graph", "/map", "/versions/1")


async def public(api, part=""):
    return await api.get(f"/api/example{part}", headers=NOBODY)


@pytest.fixture
async def shown(api, world, monkeypatch):  # noqa: F811
    inv, other = await investigated(api), await investigated(api)
    monkeypatch.setattr(get_settings(), "example_investigation_id", inv)
    return inv, other


async def test_example_is_readable_without_an_account_and_hides_its_owner(api, shown):
    inv, other = shown
    owner = str((await api.repo.get_investigation(inv))["user_id"])
    for part in PARTS:
        r = await public(api, part)
        assert r.status_code == 200, part
        assert owner not in r.text and other not in r.text and "storage_path" not in r.text, part
    m = (await public(api, "/map")).json()
    assert [i["id"] for i in m["incidents"]] == [inv] and m["locations"] and m["links"] == []


async def test_everything_else_still_needs_its_owner(api, shown):
    for inv in shown:
        for x in ("", "/live", "/graph", "/versions/1", "/watch", "/community"):
            assert (await api.get(f"/api/investigations/{inv}{x}", headers=NOBODY)).status_code == 401
    for part in PARTS:
        for method in ("POST", "PATCH", "DELETE"):
            assert (await api.request(method, f"/api/example{part}", headers=NOBODY, json={})).status_code == 405


async def test_an_update_stays_private_until_it_is_approved(api, world, shown):  # noqa: F811
    inv, _ = shown
    before = {p: (await public(api, p)).json() for p in PARTS}
    assert (await api.post(f"/api/investigations/{inv}/watch", json=ALL)).status_code == 201
    world.pages += [OFFICIAL, DISPUTE, ELSEWHERE]
    await check(api, inv)
    mine = await detail(api, inv)
    assert mine["investigation"]["current_version"] == 2 and "opened an inquiry" in str(mine)
    for p in PARTS:
        after = await public(api, p)
        assert after.json() == before[p], p
    assert (await public(api, "/versions/2")).status_code == 404

    assert (await api.post(f"/api/investigations/{inv}/versions/2/review", json={"decision": "approved"})).status_code == 200
    assert "opened an inquiry" in (await public(api)).text and (await public(api, "/versions/2")).status_code == 200


async def test_no_example_unless_the_operator_chose_an_approved_one(api, world, monkeypatch):  # noqa: F811
    assert (await public(api)).status_code == 404
    monkeypatch.setattr(get_settings(), "example_investigation_id", await investigated(api, approve=False))
    for part in PARTS:
        assert (await public(api, part)).status_code == 404
