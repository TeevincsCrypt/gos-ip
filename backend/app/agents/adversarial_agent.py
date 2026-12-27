"""Agent 5. Challenges the verification findings and can request a bounded follow-up search."""
from ..schemas.agents import AdversarialOutput
from .base import AgentContext, AgentResult, claims_block, evidence_block, geo_time_block, untrusted

SYSTEM = """You are the Adversarial Reviewer of an incident investigation system: a skeptical, independent investigator.
Test the preliminary findings. Look for unsupported assumptions, sources that depend on each other, other explanations,
overlooked contradictions, weak place or time conclusions, and statuses more certain than the evidence allows.
- Raise only objections grounded in the listed evidence or in a specific gap. Do not disagree for its own sake.
  Return an empty list if the findings hold. At most 4 challenges.
- A status describes the recorded evidence. Wanting more evidence belongs in missing_evidence and is not a reason to revise.
  UNVERIFIED means that no direct evidence exists, so never recommend it when evidence is listed for the claim.
- should_revise is true only if the current status misreads the listed evidence. Then give recommended_status.
- followup_query: one neutral web search query that could settle the objection, or null. Never repeat a listed query.
- challenge and reasoning: at most two sentences each. alternative_explanations: at most 3, each marked as a possibility."""


async def run(state: dict, ctx: AgentContext) -> AgentResult:
    it = state.get("iteration", 0)
    final = it >= ctx.settings.max_review_iterations
    verdicts = "\n".join(f"{k}: {v['status']} ({v['confidence']}) - {v['explanation'][:350]}"
                         for k, v in state["verdicts"].items())
    deps = "\n".join(f"{s['key']} group={s['independence_group']}: {s['dependency_reason'] or 'no dependency detected'}"
                     for s in state.get("sources", []))
    out = await ctx.llm.structured(
        AdversarialOutput, SYSTEM,
        f"CLAIMS\n{claims_block(state['claims'])}\n\nPRELIMINARY FINDINGS\n{verdicts}\n\nEVIDENCE\n{evidence_block(state)}"
        f"\n\nSOURCE DEPENDENCIES\n{deps or 'no sources'}\n\nGEO-TEMPORAL FINDINGS\n{geo_time_block(state)}"
        f"\n\nQUERIES ALREADY RUN\n{untrusted(chr(10).join(state.get('searched_queries', [])))}"
        + ("\n\nThis is the final review. No further search is possible, so set followup_query to null." if final else ""),
        ctx.usage)
    keys = {c["key"] for c in state["claims"]}
    ev = {e["key"] for e in state.get("evidence", [])}
    challenges = [{**c.model_dump(), "evidence_keys": [k for k in c.evidence_keys if k in ev]}
                  for c in out.challenges if c.claim_key in keys][:4]
    done = {q.lower() for q in state.get("searched_queries", [])}
    followups = [] if final else list(dict.fromkeys(
        c["followup_query"] for c in challenges if c["followup_query"] and c["followup_query"].lower() not in done))[:3]
    return AgentResult(
        update={"challenges": challenges, "alternatives": out.alternative_explanations[:3],
                "review_summary": out.summary, "followup_queries": followups},
        summary=f"{len(challenges)} objection(s), {sum(c['should_revise'] for c in challenges)} asking for revision"
                + (f"; requested {len(followups)} further search(es)" if followups else ""),
        output=out.model_dump())
