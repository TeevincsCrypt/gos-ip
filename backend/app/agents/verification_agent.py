"""Agent 4. Proposes a status per claim; deterministic rules decide what the evidence permits."""
from ..schemas.agents import VerificationOutput
from ..services import assessment
from .base import AgentContext, AgentResult, claims_block, evidence_block, geo_time_block, report_block

SYSTEM = """You are the Verification Agent of an incident investigation system. Assign one status to every claim,
using only the listed evidence.
- CORROBORATED: at least two different independence groups support it and nothing credible contradicts it.
- PARTIALLY_CORROBORATED: supported by one group, or only part of the claim is supported.
- CONFLICTING: credible evidence on both sides.
- CONTRADICTED: credible evidence contradicts it and support is absent or far weaker.
  A single official statement is enough to contradict a rumour.
- UNVERIFIED: looked for, but no direct evidence either way.
- INSUFFICIENT_EVIDENCE: too little evidence was available to assess it.
Sources with the same group value are one source. Missing evidence never makes a claim false; repetition never makes it true.
Uploaded media has unverified provenance and cannot corroborate.
First check each evidence line against the claim as worded, numbers included ("16 died" does not support "more than 30 died"): list in misread_evidence_keys those whose quote is about something other than the claim,
or does not support or contradict it as labelled. "No evidence was found for a rumour" does not contradict the rumour,
and an adjoining or more precise place does not contradict "near" a place.
Those lines are discarded. Describe what each source says exactly; do not extend it. explanation: two or three plain sentences citing evidence keys such as E3. missing_evidence: at most 3 short items."""


def assess(state: dict, proposals: dict[str, dict]) -> dict[str, dict]:
    """Apply the evidence rules to proposed statuses and compute confidence."""
    geo, tmp = state.get("geographic") or {}, state.get("temporal") or {}
    open_for = {c["claim_key"] for c in state.get("challenges", []) if c["should_revise"]}
    valid = {e["key"]: e["claim_key"] for e in state.get("evidence", [])}
    out = {}
    for c in state["claims"]:
        p = proposals.get(c["key"]) or {"status": "INSUFFICIENT_EVIDENCE", "evidence_keys": [], "missing_evidence": [],
                                        "explanation": "The Verification Agent returned no assessment for this claim."}
        t = assessment.tally(c["key"], state.get("evidence", []), state.get("sources", []), state["report"].get("reported_at"))
        status, why = assessment.permitted_status(p["status"], t)
        level, factors = assessment.confidence(c, status, t, open_challenge=c["key"] in open_for,
                                               geo_conflict=bool(geo.get("conflict")), time_conflict=bool(tmp.get("conflict")))
        out[c["key"]] = {"status": status, "proposed_status": p["status"], "rule_adjustment": why,
                         "explanation": p["explanation"] + (f" Status set by the evidence rules: {why}." if why else ""),
                         "missing_evidence": p["missing_evidence"][:3],
                         "evidence_keys": [k for k in p["evidence_keys"] if k in valid],
                         "confidence": level, "confidence_factors": factors}
    return out


async def run(state: dict, ctx: AgentContext) -> AgentResult:
    prior = ""
    if state.get("challenges"):
        prior = "\n\nOBJECTIONS FROM THE ADVERSARIAL REVIEWER (accept those the evidence supports)\n" + "\n".join(
            f"{c['claim_key']}: {c['challenge']} {c['reasoning'][:300]}" for c in state["challenges"])
    out = await ctx.llm.structured(
        VerificationOutput, SYSTEM,
        f"REPORT\n{report_block(state['report'])}\n\nCLAIMS\n{claims_block(state['claims'])}\n\n"
        f"EVIDENCE\n{evidence_block(state)}\n\nGEO-TEMPORAL FINDINGS\n{geo_time_block(state)}{prior}", ctx.usage)
    misread = {k for v in out.verdicts for k in v.misread_evidence_keys}
    evidence = [{**e, "accepted": e["key"] not in misread or e["relationship"] == "context"} for e in state["evidence"]]
    # Earlier objections were considered in this pass, so they no longer count as open.
    verdicts = assess({**state, "challenges": [], "evidence": evidence}, {v.claim_key: v.model_dump() for v in out.verdicts})
    adjusted = [k for k, v in verdicts.items() if v["rule_adjustment"]]
    counts: dict[str, int] = {}
    for v in verdicts.values():
        counts[v["status"]] = counts.get(v["status"], 0) + 1
    return AgentResult(
        update={"verdicts": verdicts, "evidence": evidence},
        summary=", ".join(f"{n} {s.lower().replace('_', ' ')}" for s, n in counts.items())
                + (f"; discarded {n_bad} misread evidence link(s)" if (n_bad := sum(not e["accepted"] for e in evidence)) else "")
                + (f"; evidence rules changed {', '.join(adjusted)}" if adjusted else ""),
        output={"verdicts": verdicts})
