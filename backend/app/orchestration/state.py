from typing import Any, TypedDict


class InvestigationState(TypedDict, total=False):
    """Everything an investigation knows. Checkpointed to Postgres after every stage."""
    investigation_id: str
    user_id: str
    report: dict[str, Any]
    media: list[dict]
    claims: list[dict]
    entities: list[dict]
    questions: list[str]
    time_expressions: list[str]
    location_expressions: list[str]
    searched_queries: list[str]
    sources: list[dict]
    evidence: list[dict]
    community: list[dict]           # accepted community reports, never counted as proof
    geographic: dict[str, Any]
    temporal: dict[str, Any]
    verdicts: dict[str, dict]
    challenges: list[dict]
    alternatives: list[str]
    review_summary: str
    followup_queries: list[str]
    iteration: int
    degraded: list[str]
    retry_counts: dict[str, int]
    final_report: dict[str, Any]
    review_decision: dict[str, Any]
