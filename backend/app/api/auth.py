"""Verifies callers with Supabase Auth. Dev mode trusts a header and must never be deployed."""
import time
from uuid import NAMESPACE_DNS, uuid5

import httpx
from fastapi import HTTPException, Request

from ..config import get_settings

_cache: dict[str, tuple[float, str]] = {}


async def current_user(request: Request) -> str:
    s = get_settings()
    if s.auth_mode == "dev":
        name = request.headers.get("x-dev-user")
        if not name:
            raise HTTPException(401, "Sign in required")
        uid = str(uuid5(NAMESPACE_DNS, name))
        async with request.app.state.pool.connection() as c:
            await c.execute("insert into auth.users (id,email) values (%s,%s) on conflict do nothing", (uid, name))
        return uid
    token = request.headers.get("authorization", "").removeprefix("Bearer ").strip()
    if not token:
        raise HTTPException(401, "Sign in required")
    hit = _cache.get(token)
    if hit and hit[0] > time.monotonic():
        return hit[1]
    try:
        async with httpx.AsyncClient(timeout=10) as c:
            r = await c.get(f"{s.supabase_url}/auth/v1/user",
                            headers={"Authorization": f"Bearer {token}", "apikey": s.supabase_anon_key})
    except httpx.HTTPError as e:
        raise HTTPException(503, "Sign-in service is unreachable") from e
    if r.status_code != 200:
        raise HTTPException(401, "Your session has expired. Sign in again.")
    if len(_cache) > 1000:
        _cache.clear()
    uid = r.json()["id"]
    _cache[token] = (time.monotonic() + 60, uid)
    return uid
