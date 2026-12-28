"""Agent 6. Writes the narrative sections. Claims, evidence and citations are assembled from records, not generated."""
from datetime import datetime, timezone

from ..schemas.agents import SynthesisOutput
from ..services.assessment import overall
from .base import AgentContext, AgentResult, claims_block, evidence_block, geo_time_block, report_block

SYSTEM = """You are the Synthesis Agent of an incident investigation system. Write the narrative parts of an intelligence
assessment in a plain, neutral, professional register, for a reader who has not seen the investigation.
- State what is reported, what is corroborated, what conflicts and what is unknown. Keep these apart.
- Do not introduce facts beyond the material, and do not strengthen any status. Cite source keys such as S2,
  and credit a source only with what its own quoted evidence says.
- Give times as the sources state them. Do not add a time zone.
- overview: at most 110 words. Other assessments: at most 80 words each.
- Community reports are anonymous and unverified. If one matters, call it that; never use it to settle a claim.
- interpretations: at most 3 inferences, each worded as an inference. unresolved_questions and next_steps: at most 5 each.
- next_steps are actions for a human analyst. Never claim that anyone was notified or dispatched."""


def assemble(state: dict, narrative: dict) -> dict:
    src = {s["key"]: s for s in state.get("sources", [])}

    def ev(key: str, rel: str) -> list[dict]:
        return [{"evidence_key": e["key"], "source_key": e.get("source_key"), "quote": e.get("quote"),
                 "description": e["description"], "title": src.get(e.get("source_key"), {}).get("title")
                 or e["provenance"].get("filename"), "url": src.get(e.get("source_key"), {}).get("url")}
                for e in state.get("evidence", []) if e["claim_key"] == key and e["relationship"] == rel
                and e.get("accepted") is not False]

    claims = [{"key": c["key"], "text": c["text"], "claim_type": c["claim_type"], "basis": c["basis"],
               "sensitive": c["sensitive"], **state["verdicts"][c["key"]], "supporting": ev(c["key"], "supports"),
               "contradicting": ev(c["key"], "contradicts"), "context": ev(c["key"], "context")} for c in state["claims"]]

    def having(*st: str) -> list[str]:
        return [c["key"] for c in claims if c["status"] in st]

    r = state["report"]
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "synthetic": r["data_mode"] == "synthetic_demo",
        "original_report": r, "overall_confidence": overall([c["confidence"] for c in claims]),
        "claims": claims,
        "groups": {"corroborated": having("CORROBORATED", "PARTIALLY_CORROBORATED"),
                   "contradictory": having("CONFLICTING", "CONTRADICTED"),
                   "unverified": having("UNVERIFIED", "INSUFFICIENT_EVIDENCE")},
        "geographic": state.get("geographic") or {}, "temporal": state.get("temporal") or {},
        "sources": [{k: s.get(k) for k in ("key", "title", "publisher", "domain", "url", "published_at", "retrieved_at",
                                           "source_type", "same_incident", "page_retrieved", "independence_group",
                                           "dependency_reason", "synthetic")} for s in src.values()],
        "adversarial": {"summary": state.get("review_summary", ""), "challenges": state.get("challenges", []),
                        "alternatives": state.get("alternatives", []), "additional_rounds": state.get("iteration", 0)},
        "community": state.get("community", []),
        "limitations": state.get("degraded", []), **narrative}


def to_markdown(rep: dict) -> str:
    r, o = rep["original_report"], []
    o += [f"# Intelligence assessment: {r['title']}", ""]
    if rep["synthetic"]:
        o += ["> **Synthetic demonstration data. The incident, places and sources are fictional.**", ""]
    o += ["> Status: draft pending human review.", "", "## Incident overview", rep["overview"], "",
          f"**Overall confidence:** {rep['overall_confidence']} (internal heuristic, not a probability)", "",
          "## Original report (unverified, as submitted)", "> " + r["description"].replace("\n", "\n> "), "", "## Claims"]
    for c in rep["claims"]:
        o += [f"### {c['key']}: {c['text']}", f"**{c['status']}**, confidence {c['confidence']}", "", c["explanation"], ""]
        for label, items in (("Supports", c["supporting"]), ("Contradicts", c["contradicting"]), ("Context", c["context"])):
            o += [f"- {label}: {e['title']}" + (f" ({e['url']})" if e["url"] else "")
                  + (f": \"{e['quote']}\"" if e["quote"] else "") for e in items]
        o += [f"- Missing: {m}" for m in c["missing_evidence"]] + [""]
    o += ["## Geographic assessment", rep["geographic_assessment"], "", "## Timeline assessment", rep["timeline_assessment"],
          "", "## Source reliability", rep["source_reliability_assessment"], ""]
    o += [f"- {s['key']} [{s['title']}]({s['url']}), {s['source_type']}, retrieved {s['retrieved_at']}"
          + (f". {s['dependency_reason']}" if s["dependency_reason"] else "") for s in rep["sources"]]
    if rep.get("community"):
        o += ["", "## Community reports (anonymous, unverified, not counted as proof)"]
        o += [f"- Community report {c['number']}: {c['summary']}" for c in rep["community"]]
    o += ["", "## Adversarial review", rep["adversarial"]["summary"]]
    o += [f"- {c['claim_key']}: {c['challenge']}" for c in rep["adversarial"]["challenges"]]
    for title, key in (("AI-generated interpretations", "interpretations"), ("Unresolved questions", "unresolved_questions"),
                       ("Recommended next steps", "next_steps"), ("Limitations of this run", "limitations")):
        if rep[key]:
            o += ["", f"## {title}", *(f"- {x}" for x in rep[key])]
    return "\n".join(o) + "\n"


async def run(state: dict, ctx: AgentContext) -> AgentResult:
    verdicts = "\n".join(f"{k}: {v['status']}, confidence {v['confidence']}. {v['explanation'][:300]}"
                         for k, v in state["verdicts"].items())
    out = await ctx.llm.structured(
        SynthesisOutput, SYSTEM,
        f"REPORT\n{report_block(state['report'])}\n\nCLAIMS\n{claims_block(state['claims'])}\n\nFINAL STATUSES\n{verdicts}"
        f"\n\nEVIDENCE\n{evidence_block(state, 18)}\n\nGEO-TEMPORAL FINDINGS\n{geo_time_block(state)}\n\n"
        f"ADVERSARIAL REVIEW\n{state.get('review_summary') or 'not available'}\n\n"
        f"LIMITATIONS\n{'; '.join(state.get('degraded', [])) or 'none'}", ctx.usage)
    report = assemble(state, out.model_dump())
    return AgentResult(update={"final_report": report},
                       summary=f"Report drafted; overall confidence {report['overall_confidence']}", output=out.model_dump())
