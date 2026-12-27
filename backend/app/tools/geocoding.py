"""Geocoding through OpenStreetMap Nominatim (no key; at most one request per second)."""
import asyncio
import json
import time
from datetime import datetime, timezone

import httpx

from ..services.geography import disagree, valid, with_precision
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
                return with_precision({"latitude": g["latitude"], "longitude": g["longitude"],
                                       "display_name": g["display_name"], "precision": g["precision"],
                                       "provider": "synthetic-gazetteer", "ambiguous": False})
        return None
    global _last
    async with _lock:
        await asyncio.sleep(max(0.0, 1.1 - (time.monotonic() - _last)))
        try:
            async with httpx.AsyncClient(timeout=15, headers={"User-Agent": "gos-ip/1.0"}) as c:
                r = await c.get("https://nominatim.openstreetmap.org/search",
                                params={"q": query, "format": "jsonv2", "limit": 3})
        except httpx.HTTPError as e:
            raise GeocodingError(f"geocoder unreachable: {type(e).__name__}") from e
        finally:
            _last = time.monotonic()
    if r.status_code != 200:
        raise GeocodingError(f"geocoder returned HTTP {r.status_code}")
    hits = [h for h in map(_place, r.json()) if valid(h)]
    if not hits:
        return None
    best = hits[0]
    # The same words can name places far apart. Say so, instead of silently trusting the first match.
    rivals = [h for h in hits[1:] if disagree(best, h) and h["importance"] >= 0.8 * best["importance"]
              and h["display_name"].split(",")[0].lower() == best["display_name"].split(",")[0].lower()]
    return {**best, "ambiguous": bool(rivals), "alternatives": [h["display_name"] for h in rivals]}


def _place(d: dict) -> dict:
    box = d.get("boundingbox")
    return with_precision({
        "latitude": float(d["lat"]), "longitude": float(d["lon"]), "display_name": d["display_name"],
        "precision": d.get("addresstype") or d.get("type") or "unknown", "provider": "nominatim",
        "importance": float(d.get("importance") or 0), "geocoded_at": datetime.now(timezone.utc).isoformat(),
        "bbox": [float(x) for x in box] if box else None})
