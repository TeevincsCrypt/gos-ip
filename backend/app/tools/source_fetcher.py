"""Fetch and extract the underlying page. Blocks non-public addresses, including through redirects."""
import asyncio
import ipaddress
import json
import re
import socket
from urllib.parse import urljoin, urlsplit

import httpx
import trafilatura

from ..services.independence import normalize_url
from .search import load_corpus

MAX_BYTES = 2_000_000
UA = "Mozilla/5.0 (compatible; gos-ip/1.0)"


class FetchError(Exception):
    pass


async def assert_public(url: str) -> None:
    p = urlsplit(url)
    if p.scheme not in ("http", "https") or not p.hostname or p.port not in (None, 80, 443):
        raise FetchError("unsupported URL")
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(p.hostname, None, type=socket.SOCK_STREAM)
    except socket.gaierror as e:
        raise FetchError("host not found") from e
    if any(not ipaddress.ip_address(i[4][0]).is_global for i in infos):
        raise FetchError("address is not public")


async def fetch_page(url: str, data_mode: str = "live") -> dict:
    """Returns {text, title, publisher, published_at, links}."""
    if data_mode == "synthetic_demo":
        for d in load_corpus():
            if d["url"] == url:
                return {"text": d["text"], "title": d["title"], "publisher": d["publisher"],
                        "published_at": d["published_at"], "links": [normalize_url(x) for x in d.get("links", [])]}
        raise FetchError("not in the synthetic corpus")
    try:
        async with httpx.AsyncClient(timeout=15, headers={"User-Agent": UA}) as c:
            for _ in range(5):
                await assert_public(url)
                async with c.stream("GET", url) as r:
                    if r.is_redirect:
                        url = urljoin(url, r.headers.get("location", ""))
                        continue
                    if r.status_code != 200:
                        raise FetchError(f"HTTP {r.status_code}")
                    if "html" not in r.headers.get("content-type", ""):
                        raise FetchError("not an HTML page")
                    body = b""
                    async for chunk in r.aiter_bytes():
                        body += chunk
                        if len(body) > MAX_BYTES:
                            break
                    html = body.decode(r.encoding or "utf-8", "replace")
                    return await asyncio.to_thread(_extract, html, url)
            raise FetchError("too many redirects")
    except httpx.HTTPError as e:
        raise FetchError(type(e).__name__) from e


def _extract(html: str, url: str) -> dict:
    raw = trafilatura.extract(html, url=url, output_format="json", with_metadata=True)
    if not raw:
        raise FetchError("no readable article text")
    d = json.loads(raw)
    links = {normalize_url(urljoin(url, h)) for h in re.findall(r'href="([^"#]+)"', html)[:800]
             if not h.startswith(("mailto:", "javascript:"))}
    return {"text": d.get("text") or "", "title": d.get("title"), "publisher": d.get("sitename"),
            "published_at": d.get("date"), "links": sorted(links)}
