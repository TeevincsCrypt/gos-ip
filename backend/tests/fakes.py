"""A scripted outside world for monitoring tests: web pages, a geocoder and a model that reads those pages.

Everything else in the tests (workflow, rules, scheduler, database) is the real thing.
"""
from datetime import datetime, timedelta, timezone

from app.schemas import agents as A
from app.services.geography import with_precision
from app.tools.source_fetcher import FetchError
from tests.conftest import FakeLLM

PLACES = {"riverside depot": (51.50, -0.10, "building"), "northgate yard": (51.56, -0.10, "building"),
          "testford": (51.52, -0.11, "city")}


def ago(**k) -> str:
    return (datetime.now(timezone.utc) - timedelta(**k)).isoformat()


def page(slug, publisher, text, *, kind="news", same="yes", links=(), places=(), times=(), items=(), published=None):
    return {"url": f"https://{slug}.example/story", "title": f"{publisher} report", "publisher": publisher, "text": text, "kind": kind,
            "same": same, "links": links, "places": places, "times": times, "items": items, "published_at": published or ago(minutes=5)}


FIRST = page("first", "First News", "A fire broke out at the Riverside Depot in Testford on Monday morning. Crews attended the scene quickly.",
             links=[("C1", "supports", "A fire broke out at the Riverside Depot in Testford")], places=["Riverside Depot"])


class World:
    name = "tavily"

    def __init__(self):
        self.pages, self.searches, self.credits = [FIRST], [], 900
        self.down = False

    async def search(self, query, limit, *, news=False, within=None):
        from app.tools.search import SearchError
        self.searches.append((query, news, within))
        if self.down:
            raise SearchError("search provider returned HTTP 503")
        return [{"title": p["title"], "url": p["url"], "snippet": p["text"][:80], "published_at": p["published_at"], "text": None}
                for p in self.pages]

    async def remaining(self):
        return self.credits

    async def fetch(self, url, mode="live"):
        p = next((p for p in self.pages if p["url"] == url), None)
        if not p:
            raise FetchError("HTTP 404")
        return {k: p[k] for k in ("text", "title", "publisher", "published_at")} | {"links": []}

    async def geocode(self, query, mode="live"):
        for name, (lat, lon, kind) in PLACES.items():
            if name in query.lower():
                return with_precision({"latitude": lat, "longitude": lon, "display_name": name.title(), "precision": kind, "provider": "test", "ambiguous": False})
        return None

    def install(self, patch):
        for m in ("app.agents.source_agent", "app.orchestration.watch_graph"):
            patch(f"{m}.get_search_provider", lambda mode: self)
            patch(f"{m}.fetch_page", self.fetch)
        patch("app.agents.geo_temporal_agent.geocode", self.geocode)


class WorldLLM(FakeLLM):
    def __init__(self, world: World):
        super().__init__()
        self.world, self.always_followup, self.significance = world, False, "major"

    async def structured(self, output, system, user, usage, **k):
        usage.calls += 1
        return await super().structured(output, system, user, usage, **k)

    def _read(self, user):
        for block in user.split("\nSOURCE ")[1:]:
            p = next((p for p in self.world.pages if p["text"][:60] in block), None)
            if p:
                yield block.split()[0], p

    def EvidenceOutput(self, _):
        def c(text, kind):
            return A.ExtractedClaim(text=text, claim_type=kind, basis="unclear", sensitive=False, initial_uncertainty="Unchecked")
        return A.EvidenceOutput(claims=[c("A fire broke out at the Riverside Depot.", "event"), c("Nobody was injured.", "casualties")],
                                entities=[], time_expressions=[], location_expressions=[], questions=[])

    def SourceMappingOutput(self, user):
        read = list(self._read(user))
        return A.SourceMappingOutput(
            sources=[A.SourceAssessment(source_key=k, source_type=p["kind"], same_incident=p["same"], attributed_origin=None) for k, p in read],
            links=[A.EvidenceLink(source_key=k, claim_key=c, relationship=r, quote=q, explanation="x") for k, p in read for c, r, q in p["links"]])

    def GeoTemporalOutput(self, user):
        read = list(self._read(user))
        return A.GeoTemporalOutput(
            places=[A.PlaceReference(name=n, geocoding_query=f"{n}, Testford", source_key=k, stance="happened_here") for k, p in read for n in p["places"]],
            times=[A.TimeReference(expression=e, normalized_local_time=t, source_key=k, note="") for k, p in read for e, t in p["times"]],
            timezone=None, concerns=[])

    def VerificationOutput(self, _):
        return A.VerificationOutput(verdicts=[A.ClaimVerdict(claim_key=f"C{i}", status="CORROBORATED", explanation="Reads as supported.", evidence_keys=[],
                                                             misread_evidence_keys=[], missing_evidence=[]) for i in range(1, 6)])

    def AdversarialOutput(self, _):
        return A.AdversarialOutput(challenges=[], alternative_explanations=[], summary="")

    def WatchPlan(self, _):
        return A.WatchPlan(queries=[A.WatchQuery(query=f"Riverside Depot fire {k}", kind=k) for k in ("news", "official", "web")])

    def WatchOutput(self, user):
        return A.WatchOutput(items=[A.WatchItem(category=c, statement=s, source_key=k, quote=q, claim_key=None, significance=self.significance, sensitive=False)
                                    for k, p in self._read(user) for c, s, q in p["items"]])
