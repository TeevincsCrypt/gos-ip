"""Tests use a real Postgres (TEST_DATABASE_URL). Only the model is replaced, by a scripted stand-in."""
import os

os.environ.update(DATABASE_URL=os.environ.get("TEST_DATABASE_URL", "postgresql://gosip:gosip@localhost:5432/gosip_test"),
                  AUTH_MODE="dev", GROQ_API_KEY="test", SEARCH_API_KEY="", RETRY_BACKOFF_S="0",
                  UPLOAD_DIR="/tmp/gosip-test-uploads", RUN_SCHEDULER="false")

import httpx
import pytest

from app.main import app
from app.schemas import agents as A
from app.services.llm import LLMError


class FakeLLM:
    """Schema-valid scripted outputs. `fail[name]` makes the next n calls for that schema fail."""

    def __init__(self):
        self.fail: dict[str, int] = {}
        self.calls: list[str] = []
        self.always_followup = True

    async def describe_image(self, data_url, usage, *, stills=False):
        self.calls.append("describe_stills" if stills else "describe_image")
        return "A row of buildings with smoke."

    async def transcribe(self, flac, usage):
        self.calls.append("transcribe")
        assert flac.startswith(b"fLaC")
        return {"text": "Three people were carried out of the depot.", "language": "english"}

    async def structured(self, output, system, user, usage, *, fast=False, max_tokens=0, effort="low"):
        name = output.__name__
        self.calls.append(name)
        if self.fail.get(name, 0) > 0:
            self.fail[name] -= 1
            raise LLMError(f"scripted failure in {name}")
        return getattr(self, name)(user)

    def EvidenceOutput(self, _):
        def c(text, kind, sensitive=False):
            return A.ExtractedClaim(text=text, claim_type=kind, basis="unclear", sensitive=sensitive, initial_uncertainty="Unchecked")
        return A.EvidenceOutput(
            claims=[c("An explosion occurred near Central Market in Port Halden.", "event"),
                    c("At least five people were killed.", "casualties", True),
                    c("The mayor visited the scene.", "other")],
            entities=[], time_expressions=["this afternoon"], location_expressions=["Central Market"], questions=[])

    def SearchPlan(self, _):
        return A.SearchPlan(queries=["explosion Central Market Port Halden", "Port Halden fire rescue statement Tannery"])

    def SourceMappingOutput(self, user):
        quotes = {
            "halden-courier": ("C1", "supports", "A loud explosion was heard near Central Market in Port Halden"),
            "regional-mirror": ("C1", "supports", "A loud explosion was heard near Central Market in Port Halden"),
            "halden-fire-rescue": ("C2", "contradicts", "No deaths have been reported to the Service."),
            "harbour-daily": ("C3", "supports", "The mayor was seen arriving at the scene"),  # invented quote
        }
        pubs = {"Halden Courier": "halden-courier", "Regional Mirror": "regional-mirror",
                "Port Halden Fire and Rescue Service": "halden-fire-rescue", "Harbour Daily": "harbour-daily"}
        sources, links = [], []
        for line in user.splitlines():
            if line.startswith("SOURCE "):
                key, pub = line[7:].split(" | ")[:2]
                slug = pubs.get(pub)
                sources.append(A.SourceAssessment(source_key=key, source_type="official" if "Service" in pub else "news",
                                                  same_incident="yes", attributed_origin=None))
                if slug:
                    c, rel, q = quotes[slug]
                    links.append(A.EvidenceLink(source_key=key, claim_key=c, relationship=rel, quote=q, explanation="x"))
        return A.SourceMappingOutput(sources=sources, links=links)

    def GeoTemporalOutput(self, _):
        return A.GeoTemporalOutput(
            places=[A.PlaceReference(name="Central Market", geocoding_query="Central Market, Port Halden", source_key=None, stance="happened_here"),
                    A.PlaceReference(name="Ferry Terminal", geocoding_query="North Ferry Terminal, Port Halden", source_key="S1", stance="happened_here")],
            times=[A.TimeReference(expression="14:20", normalized_local_time="2026-11-14T14:20:00", source_key="S1", note=""),
                   A.TimeReference(expression="16:05", normalized_local_time="2026-11-14T16:05:00", source_key="S2", note="")],
            timezone=None, concerns=[])

    def VerificationOutput(self, _):
        return A.VerificationOutput(verdicts=[  # deliberately overconfident
            A.ClaimVerdict(claim_key=k, status="CORROBORATED", explanation="Supported.", evidence_keys=["E3", "E99"], misread_evidence_keys=[],
                           missing_evidence=[]) for k in ("C1", "C2", "C3")])

    def AdversarialOutput(self, _):
        return A.AdversarialOutput(challenges=[A.Challenge(
            claim_key="C1", challenge="Two reports share one text.", reasoning="Same wording.", evidence_keys=["E3"],
            missing_evidence="Independent report", recommendation="Search again", should_revise=True,
            recommended_status="UNVERIFIED",
            followup_query=f"ferry terminal notice {len(self.calls)}" if self.always_followup else None)],
            alternative_explanations=[], summary="Weak sourcing.")

    def SynthesisOutput(self, _):
        return A.SynthesisOutput(overview="o", geographic_assessment="g", timeline_assessment="t",
                                 source_reliability_assessment="s", interpretations=[], unresolved_questions=[], next_steps=[])


@pytest.fixture
async def api():
    async with app.router.lifespan_context(app):
        async with app.state.pool.connection() as c:
            await c.execute("truncate auth.users cascade")
        llm = FakeLLM()
        app.state.runner.graph = _graph_with(llm)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://t",
                                     headers={"X-Dev-User": "alice@example.com"}) as client:
            client.llm, client.runner, client.repo = llm, app.state.runner, app.state.repo
            yield client


def _graph_with(llm):
    from app.config import get_settings
    from app.orchestration.graph import build_graph
    from app.orchestration.nodes import Nodes
    return build_graph(Nodes(app.state.repo, llm, get_settings()), app.state.runner.graph.checkpointer)


async def finish(client, inv: str):
    task = client.runner.tasks.get(inv)
    if task:
        await task
    return (await client.get(f"/api/investigations/{inv}")).json()
