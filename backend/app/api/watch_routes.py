"""Watchtower, map, version history and notifications."""
from typing import Literal
from uuid import UUID

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from ..config import get_settings
from ..orchestration.watch_graph import searches_per_check
from .auth import current_user
from .routes import Review, owned, readable

router = APIRouter(prefix="/api")
INTERVALS = (15, 30, 60, 360, 720, 1440)
UNTIL_STOPPED_HOURS = 90 * 24
Scope = Literal["news", "official", "web", "reports"]


class WatchConfig(BaseModel):
    interval_minutes: Literal[15, 30, 60, 360, 720, 1440]
    duration_hours: Literal[24, 72, 168, 720] | None = None  # None: until stopped, for at most 90 days
    scope: list[Scope] = Field(min_length=1, max_length=4)


class WatchAction(BaseModel):
    action: Literal["pause", "resume", "stop", "check_now"]


class LinkDecision(BaseModel):
    status: Literal["confirmed", "dismissed"]


class MarkRead(BaseModel):
    ids: list[UUID] | None = None  # None marks everything


def per_day(minutes: int, scope: list[str]) -> int:
    return 1440 // minutes * searches_per_check(minutes, scope)


async def _capacity(request: Request, exclude: str | None = None) -> int:
    """Searches a day not yet promised to other active sessions."""
    planned = await request.app.state.watch.planned(exclude)
    return get_settings().watch_daily_searches - sum(per_day(p["interval_minutes"], p["scope"]) for p in planned)


async def _require_capacity(request: Request, inv: str, minutes: int, scope: list[str]) -> None:
    need, free = per_day(minutes, scope), await _capacity(request, inv)
    if need > free:
        raise HTTPException(409, f"This frequency needs {need} searches a day and only {max(0, free)} are free. Choose a longer interval.")


def _eligible(inv: dict) -> str | None:
    """Why this investigation cannot be monitored, or None."""
    if inv["data_mode"] != "live":
        return "The demo uses a fixed set of fictional sources, so there is nothing new to find. Monitor a real investigation instead."
    if inv["status"] != "completed":
        return "Approve the report first. Watchtower compares new information with an approved report."
    return None


@router.get("/watch")
async def overview(request: Request, user: str = Depends(current_user)) -> dict:
    s, repo = get_settings(), request.app.state.watch
    beat, spent = await repo.last_beat(), await repo.spent_today()
    return {"sessions": await repo.overview(user), "scheduler": beat,
            "usage": {"searches": spent["searches"], "search_limit": s.watch_daily_searches,
                      "ai_calls": spent["ai_calls"], "ai_limit": s.watch_daily_ai_calls}}


@router.get("/investigations/{investigation_id}/watch")
async def watch(request: Request, inv: dict = Depends(owned)) -> dict:
    repo, key = request.app.state.watch, str(inv["id"])
    free = await _capacity(request, key)
    return {**await repo.watch(key), "scheduler": await repo.last_beat(), "ineligible": _eligible(inv),
            "search_configured": bool(get_settings().search_api_key),
            "intervals": [{"minutes": m, "searches_per_day": per_day(m, ["web"]), "available": per_day(m, ["web"]) <= free} for m in INTERVALS]}


@router.post("/investigations/{investigation_id}/watch", status_code=201)
async def activate(body: WatchConfig, request: Request, inv: dict = Depends(owned), user: str = Depends(current_user)) -> dict:
    repo, key = request.app.state.watch, str(inv["id"])
    if why := _eligible(inv):
        raise HTTPException(409, why)
    if set(body.scope) - {"reports"} and not get_settings().search_api_key:
        raise HTTPException(409, "Web search is not configured on this server, so only new GOS-IP reports can be monitored.")
    limit = get_settings().watch_max_sessions_per_user
    if await repo.user_open_sessions(user) >= limit:
        raise HTTPException(409, f"You can monitor up to {limit} investigations at a time. Stop one first.")
    await _require_capacity(request, key, body.interval_minutes, body.scope)
    try:
        await repo.create_session(key, user, body.interval_minutes, body.duration_hours or UNTIL_STOPPED_HOURS, sorted(set(body.scope)))
    except psycopg.errors.UniqueViolation as e:
        raise HTTPException(409, "This investigation is already being monitored") from e
    return await watch(request, inv)


async def _open(request: Request, inv: dict) -> dict:
    s = await request.app.state.watch.open_session(str(inv["id"]))
    if not s:
        raise HTTPException(409, "This investigation is not being monitored")
    return s


@router.patch("/investigations/{investigation_id}/watch")
async def modify(body: WatchConfig, request: Request, inv: dict = Depends(owned)) -> dict:
    s = await _open(request, inv)
    await _require_capacity(request, str(inv["id"]), body.interval_minutes, body.scope)
    async with request.app.state.watch.tx() as c:
        # The period counts from the original start, and the next check follows the new interval.
        await c.execute("update monitoring_sessions set ends_at=greatest(now(), started_at + make_interval(hours => %s)), next_run_at = case when status='active' "
                        "then greatest(now(), coalesce(last_success_at, now()) + make_interval(mins => %s)) else next_run_at end where id=%s",
                        (body.duration_hours or UNTIL_STOPPED_HOURS, body.interval_minutes, s["id"]))
    scope = sorted(set(body.scope))
    await request.app.state.watch.change_session(s, "Monitoring settings changed", interval_minutes=body.interval_minutes, scope=scope)
    return await watch(request, inv)


@router.post("/investigations/{investigation_id}/watch/action")
async def act(body: WatchAction, request: Request, inv: dict = Depends(owned)) -> dict:
    repo, s = request.app.state.watch, await _open(request, inv)
    if body.action == "check_now":
        if not await repo.check_now(s):
            raise HTTPException(409, "A check ran in the last 10 minutes, or monitoring is paused. Wait for the next one.")
    elif body.action == "pause" and s["status"] == "active":
        await repo.change_session(s, "Paused by the user", status="paused", next_run_at=None)
    elif body.action == "resume" and s["status"] == "paused":
        await _require_capacity(request, str(inv["id"]), s["interval_minutes"], s["scope"])
        async with repo.tx() as c:
            await c.execute("update monitoring_sessions set next_run_at=now(), consecutive_failures=0 where id=%s", (s["id"],))
        await repo.change_session(s, "Resumed by the user", status="active")
    elif body.action == "stop":
        await repo.change_session(s, "Stopped by the user", status="stopped", next_run_at=None)
    else:
        raise HTTPException(409, f"Monitoring is already {s['status']}")
    return await watch(request, inv)


@router.get("/investigations/{investigation_id}/versions/{version}")
async def version(version: int, request: Request, inv: dict = Depends(readable)) -> dict:
    v = await request.app.state.repo.version(str(inv["id"]), version)
    if not v:
        raise HTTPException(404, "Version not found")
    return v


@router.post("/investigations/{investigation_id}/versions/{version}/review")
async def review_version(version: int, body: Review, request: Request, inv: dict = Depends(owned)) -> dict:
    if inv["status"] != "completed" or version < 2:
        raise HTTPException(409, "Only updates made by Watchtower are reviewed here")
    if not await request.app.state.repo.review_version(str(inv["id"]), version, body.decision, body.notes or None):
        raise HTTPException(409, "This version does not exist or was already reviewed")
    return {"ok": True}


@router.get("/map")
async def intelligence_map(request: Request, user: str = Depends(current_user)) -> dict:
    return await request.app.state.watch.map(user)


@router.post("/incident-links/{link_id}")
async def decide_link(link_id: UUID, body: LinkDecision, request: Request, user: str = Depends(current_user)) -> dict:
    if not await request.app.state.watch.decide_link(user, str(link_id), body.status):
        raise HTTPException(404, "Not found")
    return {"ok": True}


@router.get("/notifications")
async def notifications(request: Request, user: str = Depends(current_user)) -> dict:
    return await request.app.state.watch.notifications(user)


@router.post("/notifications/read")
async def mark_read(body: MarkRead, request: Request, user: str = Depends(current_user)) -> dict:
    await request.app.state.watch.mark_read(user, [str(i) for i in body.ids] if body.ids is not None else None)
    return {"ok": True}
