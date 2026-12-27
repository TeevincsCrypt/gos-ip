"""Geocoding through OpenStreetMap Nominatim (no key; at most one request per second)."""
import asyncio
import json
import math
import time

import httpx

from .search import DEMO_DIR

_lock = asyncio.Lock()
_last = 0.0


class GeocodingError(Exception):
    pass


async def geocode(query: str, data_mode: str = "live") -> dict | None:
    """Best match as {latitude, longitude, display_name, precision, provider}, or None."""
    if data_mode == "synthetic_demo":
        q = query.lower()
        for g in json.loads((DEMO_DIR / "gazetteer.json").read_text()):
            if any(n in q for n in g["names"]):
                return {"latitude": g["latitude"], "longitude": g["longitude"], "display_name": g["display_name"],
                        "precision": g["precision"], "provider": "synthetic-gazetteer"}
        return None
    global _last
    async with _lock:
        await asyncio.sleep(max(0.0, 1.1 - (time.monotonic() - _last)))
        try:
            async with httpx.AsyncClient(timeout=15, headers={"User-Agent": "gos-ip/1.0"}) as c:
                r = await c.get("https://nominatim.openstreetmap.org/search",
                                params={"q": query, "format": "jsonv2", "limit": 1})
        except httpx.HTTPError as e:
            raise GeocodingError(f"geocoder unreachable: {type(e).__name__}") from e
        finally:
            _last = time.monotonic()
    if r.status_code != 200:
        raise GeocodingError(f"geocoder returned HTTP {r.status_code}")
    d = r.json()
    if not d:
        return None
    return {"latitude": float(d[0]["lat"]), "longitude": float(d[0]["lon"]), "display_name": d[0]["display_name"],
            "precision": d[0].get("addresstype") or d[0].get("type") or "unknown", "provider": "nominatim"}


def distance_km(a: dict, b: dict) -> float:
    la1, lo1, la2, lo2 = (math.radians(x) for x in (a["latitude"], a["longitude"], b["latitude"], b["longitude"]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 12742 * math.asin(math.sqrt(h))
