"""Watch Agent. Decides what to search for while an incident is followed, and reads what is new in the results.

It proposes findings. services/materiality.py decides their category, whether they matter and whether they are kept.
"""
from ..schemas.agents import WatchOutput, WatchPlan
from .base import AgentContext, claims_block, relevant_passages, report_block, untrusted

PLAN = """You are the Watch Agent of an incident investigation system. The incident below was already investigated.
Write 6 short web search queries that would surface later developments: 2 of kind "news" (follow-up reporting),
2 of kind "official" (statements, findings or figures from the responsible authorities, naming the authority when known)
and 2 of kind "web" (anything that could correct the place, time, cause or casualty figures).
Name the place and event in every query. Use neutral wording. Do not search for private individuals."""

DETECT = """You are the Watch Agent of an incident investigation system. An incident was investigated earlier; new pages were found.
List what the new pages add that the known claims and earlier findings do not already say. An empty list is a good answer.
- category: DEVELOPMENT for something that happened after the incident (an inquiry opened, a site reopened, a new figure).
  CORRECTION when a page says that earlier published information was wrong. NEW_INFORMATION for any other new fact about the incident.
- statement: one self-contained sentence, worded as what the source reports. No names of private individuals, and nobody, person or company, as suspected, accused, charged or to blame.
  Keep a relative date in the source's own words ("this December") unless the page itself gives the year. Never use today's year to fill it in.
- quote: copied character for character from that page, one sentence or less, and enough to back the statement by itself.
- claim_key: the claim it bears on, else null.
- significance: "major" only if it changes what a reader would conclude about what happened, where, when, why or how badly,
  or marks a clear new stage. Background, reactions, tributes and repeated facts are "minor".
- sensitive: true for casualties, cause, blame or accusations.
At most 5 items. Do not list a fact twice, or a fact that a known claim already covers with the same meaning."""


async def plan(state: dict, ctx: AgentContext) -> list[dict]:
    places = "; ".join(p["name"] for p in (state.get("geographic") or {}).get("points", []))
    out = await ctx.llm.structured(
        WatchPlan, PLAN, f"{report_block(state['report'])}\n\nCLAIMS\n{claims_block(state['claims'])}\n\n"
                         f"STATED PLACES\n{untrusted(places or 'none')}", ctx.usage, fast=True, max_tokens=1500)
    return [q.model_dump() for q in out.queries if len(q.query.strip()) > 5][:8]


async def detect(state: dict, new: list[dict], earlier: list[str], ctx: AgentContext) -> list[dict]:
    pages = "\n\n".join(
        f"SOURCE {s['key']} | {s['publisher'] or s['domain']} | {s['source_type']} | published {s['published_at'] or 'unknown'}\n"
        + untrusted(f"{s['title']}\n{relevant_passages(s['text'], state['claims'], 1500)}") for s in new)
    known = "\n".join(f"- {x}" for x in earlier[:15]) or "none"
    out = await ctx.llm.structured(
        WatchOutput, DETECT, f"REPORT\n{report_block(state['report'])}\n\nKNOWN CLAIMS\n{claims_block(state['claims'])}\n\n"
                             f"EARLIER FINDINGS\n{untrusted(known)}\n\nNEW PAGES\n{pages}", ctx.usage, max_tokens=2400)
    return [x.model_dump() for x in out.items]
