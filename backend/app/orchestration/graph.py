from langgraph.graph import END, START, StateGraph

from .nodes import Nodes
from .state import InvestigationState


def route_after_review(state: InvestigationState, max_iterations: int) -> str:
    """Another round only if the reviewer asked for one and the limit is not reached."""
    if state.get("followup_queries") and state.get("iteration", 0) < max_iterations:
        return "additional_investigation"
    return "final_verification"


def build_graph(nodes: Nodes, checkpointer):
    g = StateGraph(InvestigationState)
    for name in ("intake", "evidence_extraction", "source_retrieval", "geo_temporal_analysis", "verification",
                 "adversarial_review", "additional_investigation", "final_verification", "synthesis",
                 "report_ready", "human_review"):
        g.add_node(name, getattr(nodes, name))
    g.add_edge(START, "intake")
    g.add_edge("intake", "evidence_extraction")
    g.add_edge("evidence_extraction", "source_retrieval")
    g.add_edge("source_retrieval", "geo_temporal_analysis")
    g.add_edge("geo_temporal_analysis", "verification")
    g.add_edge("verification", "adversarial_review")
    g.add_conditional_edges("adversarial_review",
                            lambda s: route_after_review(s, nodes.settings.max_review_iterations),
                            ["additional_investigation", "final_verification"])
    g.add_edge("additional_investigation", "geo_temporal_analysis")  # new sources may move the place or time
    g.add_edge("final_verification", "synthesis")
    g.add_edge("synthesis", "report_ready")
    g.add_edge("report_ready", "human_review")
    g.add_edge("human_review", END)
    return g.compile(checkpointer=checkpointer)
