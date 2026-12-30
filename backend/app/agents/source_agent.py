"""Agent 2. Plans searches, retrieves pages, and maps verified quotes to claims."""
import asyncio
import re
from datetime import datetime, timezone

from ..schemas.agents import SearchPlan, SourceMappingOutput
from ..services.independence import assign_groups, content_hash, domain_of, normalize_url, publication_date
from ..services.llm import LLMError
from ..tools.search import SearchError, get_search_provider
from ..tools.source_fetcher import FetchError, fetch_page
from .base import AgentContext, AgentResult, claims_block, relevant_passages, report_block, untrusted

PLAN = """You are the Source Agent of an incident investigation system. Write 3 web search queries that would find
independent reporting and official statements about this incident. Use place names, the event type and the date when known.
Include one query aimed at official bodies (emergency services, authorities). Include one query that tests the
most serious or least certain claim. Do not search for private individuals.
Use neutral wording, so that contradicting reports are found as readily as supporting ones.
Write plain words only: no quotation marks and no operators such as site: or OR."""

MAP = """You are the Source Agent of an incident investigation system. For each retrieved source, decide whether it is
about the same incident, and link its statements to the claims.
- same_incident: "yes" if it covers this event. An account of the same event type in the same town on the same day that
  disagrees about the exact place, hour, cause or casualties is a conflicting account of this incident ("yes" or
  "uncertain"), and its disagreements are contradictions. "no" is for another town, another date or an unrelated event.
- source_type: "official" is only for a page published by the responsible authority itself. A news outlet quoting
  officials is "news".
- attributed_origin: if the text credits another outlet, agency or press release for its content, name it; else null.
- links: only statements that directly support or contradict a claim. quote must be copied character for character from
  that source, one sentence or less. A source that gives a different place, time, number or cause contradicts that claim.
  Silence is not contradiction, and neither is saying that something could not be confirmed. An adjoining or more precise
  place is not a contradiction. Check every source against every claim, and return one link
  for each claim it addresses, including each claim it disputes.
- Test the claim as worded, numbers included. "16 people were killed" contradicts "more than thirty people died";
  it does not support it. A quote on the same topic that does not settle the claim is not a link: leave it out.
- explanation: at most 20 words."""

MAX_LINKS = 5  # per claim and direction, so the Verification Agent sees every link that counts


def _flat(s: str) -> str:
    s = s.translate(str.maketrans({"’": "'", "‘": "'", "“": '"', "”": '"', "–": "-", "—": "-", "\u00a0": " "}))
    return re.sub(r"\s+", " ", s).strip(" .\"'").lower()


def plain(query: str) -> str:
    """Models like to add search operators, and one site: filter is enough to hide every source."""
    q = re.sub(r"(?<!\w)-?(?:site|inurl|intitle|intext|filetype|before|after):\S+|\b(?:OR|AND)\b", " ", query)
    return re.sub(r"\s+", " ", re.sub(r'["“”()]', " ", q)).strip()


def quote_is_genuine(quote: str, text: str) -> bool:
    q = _flat(quote)
    return len(q) >= 12 and q in _flat(text)


def next_number(items: list[dict]) -> int:
    """Keys such as S12 are never reused, even after a record was dropped."""
    return max((int(x["key"][1:]) for x in items), default=0) + 1


async def retrieve(queries: list[str], state: dict, ctx: AgentContext, *, options: list[dict] | None = None,
                   seen: set[str] = frozenset(), stats: dict | None = None) -> list[dict]:
    """Search, drop URLs already held or `seen`, then fetch each underlying page."""
    queries = [plain(q) or q for q in queries]
    mode = state["report"]["data_mode"]
    provider = get_search_provider(mode)
    known = {normalize_url(s["url"]) for s in state.get("sources", [])} | seen
    held = set(known)
    ranked, errors = [], []
    for q, opts in zip(queries, options or [{}] * len(queries)):
        try:
            results = await provider.search(q, 5, **opts)
            ctx.record(f"search:{provider.name}", q, True, f"{len(results)} result(s)")
            ranked.append(results)
        except SearchError as e:
            errors.append(e)
            ctx.record(f"search:{provider.name}", q, False, str(e))
    if errors and not ranked:
        raise errors[0]

    if stats is not None:
        found = {normalize_url(r["url"]) for results in ranked for r in results}
        stats.update(searches=len(queries), results=len(found), known=len(found & held))

    # Interleave, so every query contributes before any query contributes twice.
    picked = []
    for i in range(5):
        for results in ranked:
            if i < len(results) and (k := normalize_url(results[i]["url"])) not in known:
                known.add(k)
                picked.append(results[i])
    picked = picked[:ctx.settings.max_sources_per_round]
    first = next_number(state.get("sources", []))

    async def load(i: int, r: dict) -> dict:
        page = {}
        try:
            page = await fetch_page(r["url"], mode)
            ctx.record("fetch_page", r["url"], True, f"{len(page['text'])} characters extracted")
        except FetchError as e:
            if r.get("text"):
                page = {"text": r["text"]}
                ctx.record("fetch_page", r["url"], True, f"Direct fetch failed ({e}); page text supplied by {provider.name}")
            else:
                ctx.record("fetch_page", r["url"], False, f"{e}; only the search snippet is available")
        text = (page.get("text") or r["snippet"])[:8000]
        return {"key": f"S{first + i}", "title": page.get("title") or r["title"], "url": r["url"],
                "domain": domain_of(r["url"]), "publisher": page.get("publisher"),
                "published_at": publication_date(r["url"], page.get("published_at") or r["published_at"]),
                "retrieved_at": datetime.now(timezone.utc).isoformat(), "text": text,
                "content_hash": content_hash(text), "links": page.get("links", [])[:200],
                "page_retrieved": bool(page), "synthetic": mode == "synthetic_demo",
                "source_type": "other", "same_incident": "uncertain", "attributed_origin": None}
    return [s for s in await asyncio.gather(*(load(i, r) for i, r in enumerate(picked))) if s["text"]]


async def map_sources(new: list[dict], state: dict, ctx: AgentContext, *, claims: list[dict] | None = None,
                      read: list[dict] | None = None) -> tuple[list[dict], list[dict], int]:
    """Returns (all sources, new evidence, rejected quote count). `claims` and `read` narrow what the model is asked about."""
    if not new:
        return state.get("sources", []), [], 0
    claims = claims or state["claims"]
    blocks = "\n\n".join(
        f"SOURCE {s['key']} | {s['publisher'] or s['domain']} | published {s['published_at'] or 'unknown'}\n"
        + untrusted(f"{s['title']}\n{relevant_passages(s['text'], claims)}") for s in read or new)
    out = await ctx.llm.structured(
        SourceMappingOutput, MAP,
        f"REPORT\n{report_block(state['report'])}\n\nCLAIMS\n{claims_block(claims)}\n\n{blocks}", ctx.usage,
        max_tokens=3600)

    by_key, claim_keys = {s["key"]: s for s in new}, {c["key"] for c in claims}
    for a in out.sources:
        if a.source_key in by_key and not read:  # a second look does not re-judge the sources
            by_key[a.source_key].update(source_type=a.source_type, same_incident=a.same_incident,
                                        attributed_origin=a.attributed_origin)
    sources = assign_groups([*state.get("sources", []), *new])

    held: dict[tuple, int] = {}
    for e in state.get("evidence", []):
        slot = (e["claim_key"], e["relationship"])
        held[slot] = held.get(slot, 0) + 1
    evidence, rejected, n = [], 0, next_number(state.get("evidence", [])) - 1
    for link in out.links:
        s = by_key.get(link.source_key)
        if not s or link.claim_key not in claim_keys or not quote_is_genuine(link.quote, f"{s['title']}\n{s['text']}"):
            rejected += 1
            continue
        if s["same_incident"] == "no":
            continue
        slot = (link.claim_key, link.relationship)
        held[slot] = held.get(slot, 0) + 1
        if held[slot] > MAX_LINKS:
            continue
        n += 1
        evidence.append({
            "key": f"E{n}", "claim_key": link.claim_key, "source_key": s["key"],
            "evidence_type": "web_page" if s["page_retrieved"] else "search_snippet",
            "relationship": link.relationship, "quote": link.quote, "description": link.explanation,
            "created_by": "Source Agent",
            "provenance": {"url": s["url"], "retrieved_at": s["retrieved_at"], "quote_found_in_source": True,
                           "synthetic": s["synthetic"]}})
    return sources, evidence, rejected


def media_evidence(state: dict) -> list[dict]:
    """Uploads are recorded as context on the lead claim. They never count toward corroboration."""
    return [{"key": f"E{i}", "claim_key": state["claims"][0]["key"], "source_key": None, "media_id": m["id"],
             "evidence_type": f"uploaded_{m['kind']}", "relationship": "context", "quote": None,
             "description": (m["extracted"].get("visual_description") or m["extracted"].get("text")
                             or "Content could not be analysed")[:400],
             "created_by": "Evidence Agent",
             "provenance": {"filename": m["filename"], "uploader_description": m.get("description"),
                            "metadata_verified": False, "origin": "user upload"}}
            for i, m in enumerate(state.get("media", []), 1)]


async def run(state: dict, ctx: AgentContext) -> AgentResult:
    followup = state.get("followup_queries") or []
    base = dict(state)
    if followup:
        queries = followup[:3]
    else:
        base["sources"], base["evidence"] = [], media_evidence(state)
        plan = await ctx.llm.structured(
            SearchPlan, PLAN, f"{report_block(state['report'])}\n\nCLAIMS\n{claims_block(state['claims'])}\n\n"
                              f"QUESTIONS\n" + "\n".join(state.get("questions", [])), ctx.usage, fast=True, max_tokens=1200)
        queries = plan.queries[:3]
    new = await retrieve(queries, base, ctx)
    if not new and not followup:  # nothing at all: try once more in the report's own words, so a poor query is not taken for silence
        event = next((c["text"] for c in state["claims"] if c.get("claim_type") == "event"), None)
        queries = [*queries, (event or f"{state['report']['category']} {state['report'].get('location') or ''}")[:200]]
        new = await retrieve(queries[-1:], base, ctx)
    sources, evidence, rejected = await map_sources(new, base, ctx)
    # A quote is often filed under one claim although it settles others too, so claims left empty get one more look.
    held = {e["claim_key"] for e in [*base["evidence"], *evidence] if e.get("source_key")}
    empty = [c for c in state["claims"] if c["key"] not in held]
    related = [s for s in new if s["same_incident"] == "yes"]
    if empty and related:
        try:
            sources, more, bad = await map_sources(new, {**base, "evidence": [*base["evidence"], *evidence]}, ctx, claims=empty, read=related)
            evidence, rejected = [*evidence, *more], rejected + bad
        except LLMError as e:
            ctx.record("second_look", ", ".join(c["key"] for c in empty), False, str(e))
        else:
            ctx.record("second_look", ", ".join(c["key"] for c in empty), True, f"{len(more)} more evidence link(s)")
    groups = len({s["independence_group"] for s in sources})
    note = f"; rejected {rejected} link(s) whose quote was not found in the source" if rejected else ""
    return AgentResult(
        update={"sources": sources, "evidence": [*base["evidence"], *evidence], "followup_queries": [],
                "searched_queries": [*state.get("searched_queries", []), *queries]},
        summary=f"{len(new)} new source(s), {len(sources)} in total from {groups} independent group(s); "
                f"{len(evidence)} new evidence link(s){note}",
        output={"queries": queries, "new_sources": [s["key"] for s in new], "evidence": evidence,
                "rejected_links": rejected})
