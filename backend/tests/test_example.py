"""One investigation can be read by anyone. Nothing else may leak with it, and nobody may change it."""
import pytest

from app.config import get_settings
from tests.test_community import crowd, decide, places, received, work  # noqa: F401
from tests.test_watchtower import detail, investigated, world  # noqa: F401

NOBODY = {"X-Dev-User": ""}


@pytest.fixture
async def shown(api, world, monkeypatch):  # noqa: F811
    inv, other = await investigated(api), await investigated(api)
    monkeypatch.setattr(get_settings(), "example_investigation_id", inv)
    return inv, other


async def test_example_is_readable_without_an_account_and_hides_its_owner(api, shown):
    inv, other = shown
    owner = str((await api.repo.get_investigation(inv))["user_id"])
    assert (await api.get("/api/example", headers=NOBODY)).json()["id"] == inv
    for path in ("/api/example", "/api/example/map", *(f"/api/investigations/{inv}{x}" for x in ("", "/live", "/graph", "/versions/1"))):
        r = await api.get(path, headers=NOBODY)
        assert r.status_code == 200, path
        assert owner not in r.text and other not in r.text, path
    m = (await api.get("/api/example/map", headers=NOBODY)).json()
    assert [i["id"] for i in m["incidents"]] == [inv] and m["locations"] and m["links"] == []


async def test_nothing_else_is_public_and_nothing_can_be_changed(api, shown):
    inv, other = shown
    for x in ("", "/live", "/graph", "/versions/1"):
        assert (await api.get(f"/api/investigations/{other}{x}", headers=NOBODY)).status_code == 401
    for x in ("/watch", "/community"):
        assert (await api.get(f"/api/investigations/{inv}{x}", headers=NOBODY)).status_code == 401
    mallory = {"X-Dev-User": "mallory@example.com"}
    for headers, code in ((NOBODY, 401), (mallory, 404)):
        for path, body in (("start", None), ("review", {"decision": "rejected"}), ("versions/1/review", {"decision": "rejected"}), ("community/link", {"title": "Mine now"}),
                           ("watch", {"interval_minutes": 60, "duration_hours": 24, "scope": ["news"]})):
            assert (await api.post(f"/api/investigations/{inv}/{path}", json=body, headers=headers)).status_code == code, path
    assert (await detail(api, inv))["investigation"]["status"] == "completed"


async def test_no_example_unless_the_operator_chose_an_approved_one(api, world, monkeypatch):  # noqa: F811
    assert (await api.get("/api/example", headers=NOBODY)).status_code == 404
    draft = await investigated(api, approve=False)
    monkeypatch.setattr(get_settings(), "example_investigation_id", draft)
    assert (await api.get("/api/example", headers=NOBODY)).status_code == 404
    assert (await api.get(f"/api/investigations/{draft}", headers=NOBODY)).status_code == 401
