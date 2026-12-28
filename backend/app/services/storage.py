"""Private media storage: Supabase Storage when configured, local disk in dev mode."""
import asyncio
from pathlib import Path

import httpx

from ..config import get_settings

BUCKET = "investigation-media"


class StorageError(Exception):
    pass


async def save(path: str, data: bytes, mime: str) -> None:
    s = get_settings()
    if s.auth_mode == "dev":
        p = Path(s.upload_dir) / path
        p.parent.mkdir(parents=True, exist_ok=True)
        await asyncio.to_thread(p.write_bytes, data)
        return
    await _call("POST", f"object/{BUCKET}/{path}", content=data, headers={"Content-Type": mime})


async def load(path: str) -> bytes:
    s = get_settings()
    if s.auth_mode == "dev":
        return await asyncio.to_thread((Path(s.upload_dir) / path).read_bytes)
    return (await _call("GET", f"object/{BUCKET}/{path}")).content


async def remove(paths: list[str]) -> None:
    s = get_settings()
    if s.auth_mode == "dev":
        for p in paths:
            await asyncio.to_thread((Path(s.upload_dir) / p).unlink, True)
        return
    await _call("DELETE", f"object/{BUCKET}", json={"prefixes": paths})


async def _call(method: str, path: str, headers: dict | None = None, **kw) -> httpx.Response:
    s = get_settings()
    key = s.supabase_service_role_key
    try:
        async with httpx.AsyncClient(timeout=90) as c:
            r = await c.request(method, f"{s.supabase_url}/storage/v1/{path}",
                                headers={"Authorization": f"Bearer {key}", "apikey": key, **(headers or {})}, **kw)
    except httpx.HTTPError as e:
        raise StorageError("storage unreachable") from e
    if r.status_code >= 300:
        raise StorageError(f"storage returned HTTP {r.status_code}")
    return r
