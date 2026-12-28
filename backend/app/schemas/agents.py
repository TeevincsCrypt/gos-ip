"""Structured outputs for every agent.

These models are sent to Groq as strict JSON schemas, so every field is required and
"optional" values are expressed as `| None`.
"""
from typing import Literal

from pydantic import BaseModel, ConfigDict

ClaimStatus = Literal["CORROBORATED", "PARTIALLY_CORROBORATED", "CONFLICTING", "UNVERIFIED",
                      "CONTRADICTED", "INSUFFICIENT_EVIDENCE"]
Confidence = Literal["HIGH", "MODERATE", "LOW", "INSUFFICIENT"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# --- Evidence Agent
class ExtractedClaim(Strict):
    text: str
    claim_type: Literal["event", "location", "time", "damage", "casualties", "cause", "actor", "other"]
    basis: Literal["direct_observation", "hearsay", "assumption", "unclear"]
    sensitive: bool
    initial_uncertainty: str


class Entity(Strict):
    name: str
    kind: Literal["place", "organization", "public_figure", "other"]


class EvidenceOutput(Strict):
    claims: list[ExtractedClaim]
    entities: list[Entity]
    time_expressions: list[str]
    location_expressions: list[str]
    questions: list[str]


# --- Source Agent
class SearchPlan(Strict):
    queries: list[str]


class SourceAssessment(Strict):
    source_key: str
    source_type: Literal["official", "news", "community", "social", "other"]
    same_incident: Literal["yes", "uncertain", "no"]
    attributed_origin: str | None


class EvidenceLink(Strict):
    source_key: str
    claim_key: str
    relationship: Literal["supports", "contradicts"]
    quote: str
    explanation: str


class SourceMappingOutput(Strict):
    sources: list[SourceAssessment]
    links: list[EvidenceLink]


# --- Geo-Temporal Agent
class PlaceReference(Strict):
    name: str
    geocoding_query: str
    source_key: str | None
    stance: Literal["happened_here", "ruled_out", "only_mentioned"]


class TimeReference(Strict):
    expression: str
    normalized_local_time: str | None
    source_key: str | None
    note: str


class GeoTemporalOutput(Strict):
    places: list[PlaceReference]
    times: list[TimeReference]
    timezone: str | None
    concerns: list[str]


# --- Verification Agent
class ClaimVerdict(Strict):
    claim_key: str
    status: ClaimStatus
    explanation: str
    evidence_keys: list[str]
    misread_evidence_keys: list[str]
    missing_evidence: list[str]


class VerificationOutput(Strict):
    verdicts: list[ClaimVerdict]


# --- Adversarial Reviewer
class Challenge(Strict):
    claim_key: str
    challenge: str
    reasoning: str
    evidence_keys: list[str]
    missing_evidence: str
    recommendation: str
    should_revise: bool
    recommended_status: ClaimStatus | None
    followup_query: str | None


class AdversarialOutput(Strict):
    challenges: list[Challenge]
    alternative_explanations: list[str]
    summary: str


# --- Synthesis Agent
class SynthesisOutput(Strict):
    overview: str
    geographic_assessment: str
    timeline_assessment: str
    source_reliability_assessment: str
    interpretations: list[str]
    unresolved_questions: list[str]
    next_steps: list[str]


# --- Watch Agent
class WatchQuery(Strict):
    query: str
    kind: Literal["news", "official", "web"]


class WatchPlan(Strict):
    queries: list[WatchQuery]


class WatchItem(Strict):
    category: Literal["NEW_INFORMATION", "DEVELOPMENT", "CORRECTION"]
    statement: str
    source_key: str
    quote: str
    claim_key: str | None
    significance: Literal["major", "minor"]
    sensitive: bool


class WatchOutput(Strict):
    items: list[WatchItem]


# --- Community Agent
class CommunityLink(Strict):
    claim_key: str
    stance: Literal["agrees", "disagrees", "related"]
    quote: str
    explanation: str


class CommunityOutput(Strict):
    summary: str
    about_incident: Literal["yes", "uncertain", "no"]
    links: list[CommunityLink]
    geocoding_query: str | None
    search_queries: list[str]


def strict_schema(model: type[BaseModel]) -> dict:
    """Pydantic JSON schema reduced to what Groq strict mode accepts."""
    def walk(node):
        if isinstance(node, dict):
            node = {k: walk(v) for k, v in node.items() if k not in ("title", "default", "description")
                    or not isinstance(v, str)}
            if node.get("type") == "object":
                node["additionalProperties"] = False
                node["required"] = list(node.get("properties", {}))
            return node
        return [walk(n) for n in node] if isinstance(node, list) else node
    return walk(model.model_json_schema())
