"""One monitoring check, as a LangGraph workflow. Checkpointed after every step, so a check survives a restart.

Pages already known, copies and unrelated pages are dropped as early as possible. Most checks end after `search`
without using any AI at all.
"""
import asyncio
from typing import Any

from langgraph.graph import END, START, StateGraph
from psycopg.types.json import Jsonb

from ..agents import geo_temporal_agent, source_agent, synthesis_agent, verification_agent, watch_agent
from ..agents.base import AgentContext
from ..agents.verification_agent import assess
from ..config import Settings
from ..database.watch_repo import WatchRepo
from ..services import geography, materiality
from ..services.independence import COPY_THRESHOLD, assign_groups, content_hash, similarity
from ..services.llm import LLMError
from ..tools.search import SearchError, get_search_provider
from ..tools.source_fetcher import FetchError, fetch_page
from .state import InvestigationState

QUERIES_PER_CHECK = {15: 1, 30: 1, 60: 1, 360: 2, 720: 3, 1440: 3}
RECHECKED_PAGES = 3
ALLOWED_TYPES = {"official": {"official"}, "news": {"news", "official"}, "web": {"news", "official", "community", "social", "other"}}


class Deferred(Exception):
    """The check cannot run now for a reason that is not a fault, such as a used-up allowance."""


class WatchState(InvestigationState, total=False):
    session_id: str
    execution_id: str
    session: dict[str, Any]
    before: dict[str, Any]          # the record as it stood when the check began
    found: list[dict]               # new, distinct pages
    seen_now: list[dict]
    new_keys: list[str]
    new_claims: list[dict]
    findings: list[dict]
    cursor: int
    narrative: dict[str, Any] | None
    outcome: dict[str, Any]
    basis: str                      # fingerprint of that record, checked again before saving


KEEP = ("user_id", "report", "claims", "questions", "sources", "evidence", "community", "geographic", "temporal", "verdicts", "challenges",
        "alternatives", "review_summary", "iteration", "final_report")


async def load_record(repo: WatchRepo, main_graph, inv: str) -> tuple[dict, str]:
    """(everything the investigation knows, its fingerprint). The fingerprint is read first, so a change in between is noticed."""
    basis = await repo.repo.basis(inv)
    base = await repo.load_state(inv)
    if not base:
        base = dict((await main_graph.aget_state({"configurable": {"thread_id": inv}})).values)
    if not base.get("final_report"):
        raise RuntimeError("The original investigation's working record is missing, so there is nothing to compare with")
    return {k: base[k] for k in KEEP if k in base} | {"degraded": []}, basis


def searches_per_check(minutes: int, scope: list[str]) -> int:
    return QUERIES_PER_CHECK[minutes] if set(scope) - {"reports"} else 0


class WatchNodes:
    def __init__(self, repo: WatchRepo, llm, settings: Settings, main_graph):
        self.repo, self.llm, self.settings, self.main_graph = repo, llm, settings, main_graph

    async def _agent(self, state: WatchState, call):
        """Run one agent step and record what it cost, whether or not it succeeds."""
        if (await self.repo.spent_today())["ai_calls"] >= self.settings.watch_daily_ai_calls:
            raise Deferred("The monitoring share of the daily AI allowance is used up. The check will be repeated later.")
        ctx = AgentContext(self.llm, self.settings)
        try:
            return await call(ctx)
        except LLMError as e:
            if "daily AI limit" in str(e):
                raise Deferred(str(e)) from e
            raise
        finally:
            await self.repo.count(state["execution_id"], ai_calls=ctx.usage.calls)

    async def load(self, state: WatchState) -> dict:
        base, basis = await load_record(self.repo, self.main_graph, state["investigation_id"])
        return {**base, "before": base, "basis": basis, "found": [], "seen_now": [], "new_keys": [], "new_claims": [], "findings": [], "narrative": None}

    async def search(self, state: WatchState) -> dict:
        s = state["session"]
        web = set(s["scope"]) - {"reports"}
        out: dict = {"cursor": s["query_cursor"]}
        if not web:
            return out
        queries = [q for q in s["queries"] if q["kind"] in web or "web" in web]
        if not queries:
            planned = await self._agent(state, lambda ctx: watch_agent.plan(state, ctx))
            queries = [q for q in planned if q["kind"] in web or "web" in web]
            queries += [q for q in await self.repo.community_queries(state["investigation_id"]) if "web" in web]
            await self.repo.set_queries(state["session_id"], queries)
            await self.repo.log(state, f"Planned {len(queries)} searches to rotate through")
        await self._check_search_allowance()
        n = min(searches_per_check(s["interval_minutes"], s["scope"]), len(queries))
        chosen = [queries[(s["query_cursor"] + i) % len(queries)] for i in range(n)]
        within = "week" if s["cycles"] else "month"
        seen, stats, ctx = await self.repo.seen_urls(state["investigation_id"]), {}, AgentContext(self.llm, self.settings)
        try:
            pages = await source_agent.retrieve([q["query"] for q in chosen], state, ctx, seen=seen, stats=stats,
                                                options=[{"news": q["kind"] == "news", "within": within} for q in chosen])
        finally:
            await self.repo.count(state["execution_id"], searches=n)
        await self.repo._exec("update monitoring_executions set queries=%s where id=%s",
                              (Jsonb([q["query"] for q in chosen]), state["execution_id"]))

        changed = await self._recheck(state)
        found, seen_now = [], []
        for p in pages:
            text = p["text"]
            twin = next((k for k in [*state["sources"], *found] if k.get("content_hash") == p["content_hash"]
                         or similarity(k.get("text", ""), text) >= COPY_THRESHOLD), None)
            if twin:
                seen_now.append({"url": p["url"], "title": p["title"], "outcome": "copy", "reason": f"Substantially the same text as {twin['key']}"})
            else:
                found.append(p)
        found += changed
        first = source_agent.next_number(state["sources"])
        found = [{**p, "key": f"S{first + i}"} for i, p in enumerate(found)]
        dup = stats.get("known", 0) + len(seen_now)
        await self.repo.count(state["execution_id"], results_found=stats.get("results", 0), duplicates=dup)
        await self.repo.log(state, f"{stats.get('results', 0)} search results; {dup} already known or copies; {len(found)} new page(s) to read"
                            + (f", including {len(changed)} known page(s) whose text changed" if changed else ""))
        return {"cursor": (s["query_cursor"] + n) % max(1, len(queries)), "found": found, "seen_now": seen_now}

    async def _check_search_allowance(self) -> None:
        if (await self.repo.spent_today())["searches"] >= self.settings.watch_daily_searches:
            raise Deferred("The monitoring share of today's searches is used up. The check will be repeated later.")
        provider = get_search_provider("live")
        if hasattr(provider, "remaining"):
            try:
                left = await provider.remaining()
            except SearchError:
                left = None  # the provider did not answer; the app's own daily limit still applies
            if left is not None and left < self.settings.watch_reserved_search_credits:
                raise Deferred(f"Only {left} search credits are left this month. They are kept for new investigations.")

    async def _recheck(self, state: WatchState) -> list[dict]:
        """Corrections are often made on the original page. Re-read a few known pages and keep only what was added."""
        known = [s for s in state["sources"] if s.get("page_retrieved") and not s.get("updates")]
        if not known:
            return []
        start = state["session"]["cycles"] * RECHECKED_PAGES
        picked = {(start + i) % len(known) for i in range(RECHECKED_PAGES)}

        async def read(s: dict) -> dict | None:
            try:
                page = await fetch_page(s["url"], "live")
            except FetchError:
                return None
            revisions = [x["text"] for x in state["sources"] if x.get("updates") == s["key"]]
            old = "\n".join([s["text"], *revisions])
            added = "\n".join(p for p in page["text"][:8000].split("\n") if len(p.split()) > 7 and similarity(p, old) < 0.5)
            if len(added.split()) < 30:
                return None
            return {**s, "title": f"{s['title']} (page updated)", "text": added, "content_hash": content_hash(added), "updates": s["key"],
                    "published_at": page.get("published_at") or s["published_at"], "attributed_origin": None}
        return [p for p in await asyncio.gather(*(read(known[i]) for i in sorted(picked))) if p]

    async def map(self, state: WatchState) -> dict:
        async def call(ctx):
            return await source_agent.map_sources(state["found"], state, ctx)
        sources, evidence, rejected = await self._agent(state, call)
        allowed = set().union(*(ALLOWED_TYPES.get(k, set()) for k in state["session"]["scope"]))
        fresh_keys, seen_now, fresh = {p["key"] for p in state["found"]}, list(state["seen_now"]), []
        for s in [s for s in sources if s["key"] in fresh_keys]:
            why = "Not about this incident" if s["same_incident"] == "no" else \
                  "Outside the chosen monitoring scope" if s["source_type"] not in allowed else None
            if not s.get("updates"):
                seen_now.append({"url": s["url"], "title": s["title"], "outcome": "irrelevant" if why else "added", "reason": why or f"Added as {s['key']}"})
            if not why:
                fresh.append(s)
        keys = {s["key"] for s in fresh}
        kept = assign_groups([*state["sources"], *fresh])
        evidence = [e for e in evidence if e["source_key"] in keys]
        await self.repo.count(state["execution_id"], irrelevant=len(fresh_keys) - len(keys))
        await self.repo.log(state, f"{len(keys)} of {len(fresh_keys)} new page(s) concern this incident; {len(evidence)} checked quote(s) bear on its claims"
                            + (f"; {rejected} quote(s) not found in their page were discarded" if rejected else ""))
        return {"sources": kept, "evidence": [*state["evidence"], *evidence], "new_keys": sorted(keys), "seen_now": seen_now}

    async def geo_time(self, state: WatchState) -> dict:
        """Read places and times from the new pages only, then settle them together with everything already on record."""
        new = [s for s in state["sources"] if s["key"] in state["new_keys"]]
        try:
            r = await self._agent(state, lambda ctx: geo_temporal_agent.run({**state, "sources": new}, ctx))
        except LLMError as e:
            await self.repo.log(state, f"Places and times in the new pages could not be read: {e}", "warning")
            return {"degraded": [*state["degraded"], f"Places and times in {', '.join(state['new_keys'])} were not read"]}
        old_g, old_t = state["before"].get("geographic") or {}, state["before"].get("temporal") or {}
        fresh_g, fresh_t = r.update["geographic"], r.update["temporal"]
        points = [{**p, "source_keys": list(p["source_keys"])} for p in old_g.get("points", [])]
        for p in fresh_g["points"]:
            keys = [k for k in p["source_keys"] if k in state["new_keys"]]
            same = next((x for x in points if geography.distance_km(x, p) < 0.05), None)
            if same:
                same["source_keys"] += [k for k in keys if k not in same["source_keys"]]
            elif keys:
                points.append({**p, "source_keys": keys})
        ruled = {k: list(v) for k, v in (old_g.get("ruled_out") or {}).items()}
        for name, keys in fresh_g["ruled_out"].items():
            ruled.setdefault(name, []).extend(keys)
        by_key = {s["key"]: s for s in state["sources"]}
        times = [*old_t.get("times", []), *(t for t in fresh_t["times"] if t["source_key"])]
        return {"geographic": geo_temporal_agent.settle_places(points, by_key, [*old_g.get("unresolved", []), *fresh_g["unresolved"]], ruled),
                "temporal": geo_temporal_agent.settle_times(times, old_t.get("timezone") or fresh_t["timezone"],
                                                            (fresh_t["concerns"] + old_t.get("concerns", []))[:4])}

    async def detect(self, state: WatchState) -> dict:
        """New facts, proposed by the Watch Agent and kept only if the rules accept them. Major ones become claims to follow."""
        new = [s for s in state["sources"] if s["key"] in state["new_keys"]]
        earlier = await self.repo.earlier_statements(state["investigation_id"])
        items = await self._agent(state, lambda ctx: watch_agent.detect(state, new, earlier, ctx))
        findings, dropped, withheld = materiality.proposed_findings(items, state["before"], state, set(state["new_keys"]), earlier, source_agent.quote_is_genuine)
        if items:
            await self.repo.log(state, f"{len(findings)} new statement(s) kept, {dropped} discarded as repeated, unrelated or without a genuine quote")
        if withheld:
            await self.repo.log(state, f"Statements about who is accused or responsible were not added. Read them at the source: {', '.join(withheld)}", "warning")
        claims, evidence, added = list(state["claims"]), list(state["evidence"]), []
        for f in findings:
            if not f["material"] or len(claims) >= materiality.MAX_CLAIMS:
                continue
            key, s = f"C{source_agent.next_number(claims)}", next(x for x in new if x["key"] == f["source_keys"][0])
            f["claim_key"] = f["claim_key"] or key
            added.append({"key": key, "text": f["statement"], "claim_type": "other", "basis": "unclear", "sensitive": f["sensitive"],
                          "initial_uncertainty": "Found by monitoring"})
            claims.append(added[-1])
            evidence.append({"key": f"E{source_agent.next_number(evidence)}", "claim_key": key, "source_key": s["key"],
                             "evidence_type": "web_page" if s["page_retrieved"] else "search_snippet", "relationship": "supports", "quote": f["quote"],
                             "description": f["statement"], "created_by": "Watch Agent",
                             "provenance": {"url": s["url"], "retrieved_at": s["retrieved_at"], "quote_found_in_source": True, "synthetic": False}})
        return {"claims": claims, "evidence": evidence, "new_claims": added, "findings": findings}

    async def verify(self, state: WatchState) -> dict:
        """The existing Verification Agent and evidence rules, applied to what is new."""
        old_evidence = {e["key"]: e for e in state["before"]["evidence"]}
        verdicts, evidence, before = dict(state["before"]["verdicts"]), state["evidence"], state["before"]
        if any(e["key"] not in old_evidence for e in evidence):
            r = await self._agent(state, lambda ctx: verification_agent.run(state, ctx))
            # Earlier judgements about earlier evidence stand; only new links are judged here.
            evidence = [old_evidence.get(e["key"], e) for e in r.update["evidence"]]
            checked = assess({**state, "evidence": evidence}, {
                k: {**v, "status": v["proposed_status"], "explanation": v["explanation"].split(" Status set by the evidence rules:")[0]}
                for k, v in r.update["verdicts"].items()})
            verdicts = materiality.settle_verdicts(before, {**state, "evidence": evidence}, checked)
        misread = {e["claim_key"] for e in evidence if e.get("accepted") is False} & {c["key"] for c in state["new_claims"]}
        proposals = [{**f, "material": False, "claim_key": None, "factors": [*f["factors"], "the Verification Agent found that the quote does not back it"]}
                     if f["claim_key"] in misread else f for f in state["findings"]]
        claims, evidence = ([x for x in rows if x[k] not in misread] for rows, k in ((state["claims"], "key"), (evidence, "claim_key")))
        verdicts = {k: v for k, v in verdicts.items() if k not in misread}
        after = {**state, "claims": claims, "evidence": evidence, "verdicts": verdicts}
        keys = set(state["new_keys"])
        findings = [*materiality.claim_findings(before, after, keys), *materiality.location_findings(before, after, keys),
                    *materiality.timeline_findings(before, after, keys), *proposals]
        return {"claims": claims, "new_claims": [c for c in state["new_claims"] if c["key"] not in misread], "evidence": evidence, "verdicts": verdicts, "findings": findings}

    async def synthesis(self, state: WatchState) -> dict:
        """Rewrite the narrative for the new version. If that fails, the old text is kept and the report says so."""
        fresh = {e["key"] for e in state["evidence"]} - {e["key"] for e in state["before"]["evidence"]}
        ordered = sorted(state["evidence"], key=lambda e: e["key"] not in fresh)  # new evidence first in the prompt
        try:
            r = await self._agent(state, lambda ctx: synthesis_agent.run({**state, "evidence": ordered}, ctx))
            return {"narrative": r.output}
        except (LLMError, Deferred) as e:
            await self.repo.log(state, f"The report's narrative could not be rewritten: {e}", "warning")
            old = state["before"]["final_report"]
            keep = ("overview", "geographic_assessment", "timeline_assessment", "source_reliability_assessment", "interpretations",
                    "unresolved_questions", "next_steps")
            return {"narrative": {k: old[k] for k in keep},
                    "degraded": [*state["degraded"], "The written summaries are from the previous version and do not cover the latest changes. "
                                                     "The claims, places and sources are up to date"]}


def material(state: WatchState) -> bool:
    return any(f["material"] for f in state["findings"])


def build_watch_graph(nodes: WatchNodes, checkpointer):
    g = StateGraph(WatchState)
    for name in ("load", "search", "map", "geo_time", "detect", "verify", "synthesis"):
        g.add_node(name, getattr(nodes, name))
    g.add_edge(START, "load")
    g.add_edge("load", "search")
    g.add_conditional_edges("search", lambda s: "map" if s["found"] else END, ["map", END])
    g.add_conditional_edges("map", lambda s: "geo_time" if s["new_keys"] else END, ["geo_time", END])
    g.add_edge("geo_time", "detect")
    g.add_edge("detect", "verify")
    g.add_conditional_edges("verify", lambda s: "synthesis" if material(s) else END, ["synthesis", END])
    g.add_edge("synthesis", END)
    return g.compile(checkpointer=checkpointer)


def result(state: dict) -> dict:
    """What a finished check should save. Without a material change the earlier conclusions are left exactly as they were."""
    before, keys = state["before"], set(state["new_keys"])
    changed = material(state)
    keep = {k: state[k] for k in before if k in state}
    if not changed:
        keep.update(claims=before["claims"], verdicts=before["verdicts"], final_report=before["final_report"])
    keep["degraded"] = []
    known = {e["key"] for e in before["evidence"]}
    claims = {c["key"] for c in keep["claims"]}
    keep["evidence"] = [e for e in keep["evidence"] if e["claim_key"] in claims]
    report = None
    if changed:
        rep = synthesis_agent.assemble({**state, "evidence": keep["evidence"]}, state["narrative"])
        report = (rep, synthesis_agent.to_markdown(rep))
        keep["final_report"] = rep
    n, m = len(state["findings"]), sum(f["material"] for f in state["findings"])
    count = lambda k, what: f"{k} {what}{'' if k == 1 else 's'}"  # noqa: E731
    if changed:
        summary = f"{count(m, 'material finding')} from {count(len(keys), 'new source')}"
    elif keys:
        summary = f"No material change. {count(len(keys), 'new source')} added to the record" + (f", {count(n, 'minor finding')}" if n else "")
    else:
        summary = "No material change. Nothing new was found"
    return {"state": keep, "new_sources": [s for s in keep["sources"] if s["key"] in keys],
            "new_evidence": [e for e in keep["evidence"] if e["key"] not in known],
            "new_claims": state["new_claims"] if changed else [], "findings": state["findings"], "seen": state["seen_now"],
            "report": report, "summary": summary, "cursor": state["cursor"],
            "basis": state.get("basis")}

