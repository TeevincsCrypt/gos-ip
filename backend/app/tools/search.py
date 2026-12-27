"""Search adapters. Agents depend on SearchProvider only, so providers can be swapped by configuration."""
import json
import math
import re
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Protocol

import httpx

from ..config import get_settings

DEMO_DIR = Path(__file__).resolve().parent.parent / "demo"


class SearchError(Exception):
    pass


class SearchNotConfigured(SearchError):
    pass


class SearchProvider(Protocol):
    name: str
    async def search(self, query: str, limit: int, *, news: bool = False, within: str | None = None) -> list[dict]:
        """`within` limits results to pages published in the last "week" or "month"."""
        ...


def _result(title, url, snippet, published=None, text=None) -> dict:
    """`text` is the page content, when the provider retrieves pages itself."""
    return {"text": text, "title": title or url, "url": url, "snippet": snippet or "", "published_at": _iso(published)}


def _iso(published: str | None) -> str | None:
    """News results carry e-mail style dates ("Tue, 23 Dec 2025 12:00:00 GMT"); everything downstream reads ISO."""
    try:
        return parsedate_to_datetime(published).isoformat() if published and "," in published[:5] else published
    except ValueError:
        return published


async def _request(method: str, url: str, **kw) -> dict:
    try:
        async with httpx.AsyncClient(timeout=20) as c:
            r = await c.request(method, url, **kw)
    except httpx.HTTPError as e:
        raise SearchError(f"search request failed: {type(e).__name__}") from e
    if r.status_code != 200:
        raise SearchError(f"search provider returned HTTP {r.status_code}")
    return r.json()


class TavilySearch:
    name = "tavily"

    def __init__(self, key: str):
        self.key = key

    async def search(self, query: str, limit: int, *, news: bool = False, within: str | None = None) -> list[dict]:
        d = await _request("POST", "https://api.tavily.com/search", headers={"Authorization": f"Bearer {self.key}"},
                           json={"query": query, "max_results": limit, "search_depth": "basic",
                                 "include_raw_content": "text", **({"topic": "news"} if news else {}),
                                 **({"time_range": within} if within else {})})
        return [_result(r.get("title"), r["url"], r.get("content"), r.get("published_date"),
                        r.get("raw_content"))
                for r in d.get("results", [])]

    async def remaining(self) -> int | None:
        """Search credits left on the plan this month, or None if the provider does not say."""
        a = (await _request("GET", "https://api.tavily.com/usage", headers={"Authorization": f"Bearer {self.key}"})).get("account") or {}
        limit, used = a.get("plan_limit"), a.get("plan_usage")
        return limit - used if isinstance(limit, int) and isinstance(used, int) else None


class BraveSearch:
    name = "brave"

    def __init__(self, key: str):
        self.key = key

    async def search(self, query: str, limit: int, *, news: bool = False, within: str | None = None) -> list[dict]:
        d = await _request("GET", "https://api.search.brave.com/res/v1/web/search",
                           headers={"X-Subscription-Token": self.key, "Accept": "application/json"},
                           params={"q": query, "count": limit,
                                   **({"freshness": {"week": "pw", "month": "pm"}[within]} if within else {})})
        return [_result(r.get("title"), r["url"], re.sub(r"<[^>]+>", "", r.get("description", "")), r.get("page_age"))
                for r in d.get("web", {}).get("results", [])]


class FixtureSearch:
    """Keyword search over the labelled synthetic corpus. Used only by synthetic_demo investigations."""
    name = "synthetic-fixtures"

    async def search(self, query: str, limit: int, *, news: bool = False, within: str | None = None) -> list[dict]:
        terms = {w for w in re.findall(r"\w+", query.lower()) if len(w) > 3}
        docs = [(d, set(re.findall(r"\w+", f"{d['title']} {d['text']} {d.get('keywords', '')}".lower())))
                for d in load_corpus()]
        # Rare terms weigh more, as in a real index, so a specific query finds the specific page.
        weight = {t: math.log(1 + len(docs) / n) for t in terms if (n := sum(t in w for _, w in docs))}
        scored = [(sum(weight[t] for t in hits), d) for d, w in docs if len(hits := weight.keys() & w) >= 2]
        scored.sort(key=lambda x: -x[0])
        return [_result(d["title"], d["url"], d["text"][:200], d["published_at"]) for _, d in scored[:min(limit, 4)]]


def load_corpus() -> list[dict]:
    return json.loads((DEMO_DIR / "corpus.json").read_text())


def get_search_provider(data_mode: str) -> SearchProvider:
    if data_mode == "synthetic_demo":
        return FixtureSearch()
    s = get_settings()
    if not s.search_api_key:
        raise SearchNotConfigured("No search provider is configured (SEARCH_API_KEY is missing). "
                                  "Live source retrieval was not performed.")
    try:
        return {"tavily": TavilySearch, "brave": BraveSearch}[s.search_provider](s.search_api_key)
    except KeyError:
        raise SearchNotConfigured(f"Unknown SEARCH_PROVIDER '{s.search_provider}'") from None
