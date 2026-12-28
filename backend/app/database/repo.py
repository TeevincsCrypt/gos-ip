"""All relational reads and writes. Ownership is enforced here; RLS covers direct client access."""
from contextlib import asynccontextmanager
from uuid import UUID, uuid5

from psycopg.types.json import Jsonb
from psycopg_pool import AsyncConnectionPool

from ..services import geography

NEARBY_KM, NEARBY_HOURS = 10, 72

def row_id(investigation_id: str, key: str) -> UUID:
    """Stable ids make agent writes idempotent when a stage is replayed."""
    return uuid5(UUID(investigation_id), key)


class Repo:
    def __init__(self, pool: AsyncConnectionPool):
        self.pool = pool

    async def _all(self, sql: str, args=()) -> list[dict]:
        async with self.pool.connection() as c:
            return await (await c.execute(sql, args)).fetchall()

    async def _one(self, sql: str, args=()) -> dict | None:
        async with self.pool.connection() as c:
            return await (await c.execute(sql, args)).fetchone()

    async def _exec(self, sql: str, args=()) -> int:
        async with self.pool.connection() as c:
            return (await c.execute(sql, args)).rowcount

    @asynccontextmanager
    async def tx(self, conn=None):
        """One transaction. Pass an open one to make several writes succeed or fail together."""
        if conn is not None:
            yield conn
            return
        async with self.pool.connection() as c, c.transaction():
            yield c

    # --- investigations
    async def create_investigation(self, user_id: str, d: dict) -> dict:
        cols = ["title", "description", "category", "reported_location", "reported_latitude",
                "reported_longitude", "reported_at", "data_mode"]
        return await self._one(
            f"insert into investigations (user_id,{','.join(cols)}) values (%s{',%s' * len(cols)}) returning *",
            [user_id, *(d.get(c) for c in cols)])

    async def get_investigation(self, inv: str, user_id: str | None = None) -> dict | None:
        return await self._one("select investigations.*, (select s.status from monitoring_sessions s where s.investigation_id=investigations.id "
                               "and s.status in ('active','paused')) monitoring, (select v.review_decision is null and v.version > 1 from inv"
                               "estigation_versions v where v.investigation_id=investigations.id and v.version=investigations.current_version) update_pending from investigations where id=%s and (%s::uuid is null or user_id=%s)",
                               (inv, user_id, user_id))

    async def list_investigations(self, user_id: str) -> list[dict]:
        return await self._all("select id,title,category,reported_location,data_mode,status,current_stage,"
                               "overall_confidence,created_at,updated_at,completed_at,current_version,"
                               "(select v.review_decision is null and v.version > 1 from investigation_versions v where "
                               "v.investigation_id=investigations.id and v.version=current_version) update_pending,"
                               "(select s.status from monitoring_sessions s where s.investigation_id=investigations.id "
                               "and s.status in ('active','paused')) monitoring from investigations "
                               "where user_id=%s order by created_at desc limit 200", (user_id,))

    async def count_recent(self, user_id: str) -> int:
        return (await self._one("select count(*) n from investigations where user_id=%s "
                                "and created_at > now() - interval '1 day'", (user_id,)))["n"]

    async def dashboard(self, user_id: str) -> dict:
        m = await self._one(
            "select count(*) total, count(*) filter (where status in ('queued','running')) active, "
            "count(*) filter (where status='completed') completed, "
            "count(*) filter (where status='awaiting_review') awaiting_review, "
            "count(*) filter (where status='failed') failed from investigations where user_id=%s", (user_id,))
        activity = await self._all(
            "select e.id,e.investigation_id,i.title,e.event_type,e.message,e.created_at from investigation_events e "
            "join investigations i on i.id=e.investigation_id where i.user_id=%s order by e.id desc limit 12", (user_id,))
        return {"metrics": m, "recent": (await self.list_investigations(user_id))[:6], "activity": activity}

    async def update_investigation(self, inv: str, **f) -> None:
        sets = ",".join(f"{k}=%s" for k in f)
        await self._exec(f"update investigations set {sets}, updated_at=now() where id=%s", [*f.values(), inv])

    async def claim_run(self, inv: str, worker: str, stale_s: int) -> bool:
        """Atomically take ownership of a run, so two workers never execute the same investigation."""
        return await self._exec(
            "update investigations set status='running', worker_id=%s, heartbeat_at=now(), error_message=null, "
            "updated_at=now() where id=%s and (status='queued' or (status='running' "
            "and (heartbeat_at is null or heartbeat_at < now() - make_interval(secs => %s))))",
            (worker, inv, stale_s)) == 1

    async def queue(self, inv: str) -> bool:
        return await self._exec("update investigations set status='queued', updated_at=now() "
                                "where id=%s and status in ('draft','failed')", (inv,)) == 1

    async def heartbeat(self, inv: str, worker: str) -> None:
        await self._exec("update investigations set heartbeat_at=now() where id=%s and worker_id=%s", (inv, worker))

    async def abandoned(self, stale_s: int) -> list[str]:
        rows = await self._all("select id from investigations where status='queued' or (status='running' and "
                               "heartbeat_at < now() - make_interval(secs => %s)) order by created_at limit 20", (stale_s,))
        return [str(r["id"]) for r in rows]

    # --- events and agent runs
    async def add_event(self, inv: str, event_type: str, message: str, **metadata) -> None:
        await self._exec("insert into investigation_events (investigation_id,event_type,message,metadata) "
                         "values (%s,%s,%s,%s)", (inv, event_type, message, Jsonb(metadata)))

    async def start_run(self, inv: str, agent: str, stage: str, iteration: int, input_summary: str) -> UUID:
        return (await self._one("insert into agent_runs (investigation_id,agent_name,stage,iteration,status,input_summary)"
                                " values (%s,%s,%s,%s,'running',%s) returning id",
                                (inv, agent, stage, iteration, input_summary)))["id"]

    async def finish_run(self, run_id: UUID, status: str, *, output_summary=None, output=None, models=(), tool_calls=(),
                         prompt_tokens=0, completion_tokens=0, retry_count=0, error=None) -> None:
        await self._exec(
            "update agent_runs set status=%s,output_summary=%s,output_json=%s,model_name=%s,tool_calls=%s,"
            "prompt_tokens=%s,completion_tokens=%s,retry_count=%s,error_message=%s,completed_at=clock_timestamp(),"
            "duration_ms=(extract(epoch from clock_timestamp()-started_at)*1000)::int where id=%s",
            (status, output_summary, Jsonb(output) if output is not None else None, ", ".join(models) or None,
             Jsonb(list(tool_calls)), prompt_tokens, completion_tokens, retry_count, error, run_id))

    async def interrupt_open_runs(self, inv: str) -> None:
        await self._exec("update agent_runs set status='interrupted',completed_at=now(),"
                         "error_message='Worker stopped before this step finished' "
                         "where investigation_id=%s and status='running'", (inv,))

    # --- findings
    async def replace_claims(self, inv: str, claims: list[dict]) -> None:
        async with self.tx() as c:
            await c.execute("delete from claims where investigation_id=%s", (inv,))
            await self.add_claims(inv, claims, c)

    async def add_claims(self, inv: str, claims: list[dict], conn) -> None:
        for x in claims:
            await conn.execute("insert into claims (id,investigation_id,claim_key,claim_text,claim_type,basis,sensitive,"
                               "explanation) values (%s,%s,%s,%s,%s,%s,%s,%s)",
                               (row_id(inv, x["key"]), inv, x["key"], x["text"], x["claim_type"], x["basis"],
                                x["sensitive"], x["initial_uncertainty"]))

    async def save_sources(self, inv: str, sources: list[dict], conn=None) -> None:
        async with self.tx(conn) as c:
            for s in sources:
                await c.execute(
                    "insert into sources (id,investigation_id,source_key,title,publisher,url,domain,published_at,"
                    "retrieved_at,content_excerpt,content_hash,source_type,page_retrieved,same_incident,"
                    "independence_group,dependency_reason,synthetic) "
                    "values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) on conflict (id) do update set "
                    "source_type=excluded.source_type,same_incident=excluded.same_incident,"
                    "independence_group=excluded.independence_group,dependency_reason=excluded.dependency_reason",
                    (row_id(inv, s["key"]), inv, s["key"], s["title"], s.get("publisher"), s["url"], s.get("domain"),
                     s.get("published_at"), s["retrieved_at"], s["text"][:1200], s["content_hash"], s["source_type"],
                     s["page_retrieved"], s["same_incident"], s["independence_group"], s["dependency_reason"],
                     s["synthetic"]))

    async def save_evidence(self, inv: str, evidence: list[dict], conn=None) -> None:
        async with self.tx(conn) as c:
            for e in evidence:
                await c.execute(
                    "insert into evidence (id,investigation_id,claim_id,source_id,media_id,contribution_id,evidence_key,evidence_type,"
                    "relationship,description,quote,provenance,created_by_agent) "
                    "values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) on conflict (id) do nothing",
                    (row_id(inv, e["key"]), inv, row_id(inv, e["claim_key"]),
                     row_id(inv, e["source_key"]) if e.get("source_key") else None, e.get("media_id"), e.get("contribution_id"), e["key"],
                     e["evidence_type"], e["relationship"], e["description"], e.get("quote"),
                     Jsonb(e["provenance"]), e["created_by"]))

    async def set_evidence_accepted(self, inv: str, evidence: list[dict]) -> None:
        rejected = [e["key"] for e in evidence if not e["accepted"]]
        await self._exec("update evidence set accepted = not (evidence_key = any(%s)) where investigation_id=%s", (rejected, inv))

    async def save_verdicts(self, inv: str, verdicts: dict[str, dict], conn=None) -> None:
        async with self.tx(conn) as c:
            for key, v in verdicts.items():
                await c.execute("update claims set status=%s,explanation=%s,missing_evidence=%s,confidence=%s,"
                                "confidence_factors=%s where id=%s",
                                (v["status"], v["explanation"], Jsonb(v["missing_evidence"]), v["confidence"],
                                 Jsonb(v["confidence_factors"]), row_id(inv, key)))

    async def save_challenges(self, inv: str, iteration: int, challenges: list[dict]) -> None:
        async with self.pool.connection() as c, c.transaction():
            await c.execute("delete from adversarial_reviews where investigation_id=%s and iteration=%s", (inv, iteration))
            for x in challenges:
                await c.execute("insert into adversarial_reviews (investigation_id,claim_id,iteration,challenge,"
                                "supporting_reasoning,evidence_keys,missing_evidence,recommendation,should_revise) "
                                "values (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                                (inv, row_id(inv, x["claim_key"]), iteration, x["challenge"], x["reasoning"],
                                 Jsonb(x["evidence_keys"]), x["missing_evidence"], x["recommendation"], x["should_revise"]))

    async def save_report(self, inv: str, report: dict, markdown: str, conn=None, *, version: int = 1,
                          reason: str = "Original investigation", changes: list[dict] = (), execution_id=None) -> None:
        """The current report, plus a permanent copy as a version. Versions are never rewritten."""
        async with self.tx(conn) as c:
            await c.execute("insert into investigation_reports (investigation_id,report_json,report_markdown) "
                            "values (%s,%s,%s) on conflict (investigation_id) do update set report_json=excluded.report_json,"
                            "report_markdown=excluded.report_markdown,created_at=now()", (inv, Jsonb(report), markdown))
            await c.execute("insert into investigation_versions (investigation_id,version,reason,changes,report_json,"
                            "report_markdown,overall_confidence,execution_id) values (%s,%s,%s,%s,%s,%s,%s,%s) "
                            "on conflict (investigation_id,version) do nothing",
                            (inv, version, reason, Jsonb(list(changes)), Jsonb(report), markdown,
                             report["overall_confidence"], execution_id))
            await self.sync_geography(inv, report, version, c)

    async def sync_geography(self, inv: str, report: dict, version: int, c) -> None:
        """Record this version's places. A place that changed is closed at the previous version, never deleted."""
        geo, supplied = report.get("geographic") or {}, report["original_report"].get("latitude") is not None
        points, _ = geography.mark_conflicts([p for p in geo.get("points") or [] if geography.valid(p)])
        best = geography.primary(points)
        await c.execute("delete from investigation_locations where investigation_id=%s and first_version=%s", (inv, version))
        rows = await (await c.execute("select * from investigation_locations where investigation_id=%s "
                                      "and last_version is null", (inv,))).fetchall()
        for p in points:
            groups, keys = p.get("independent_groups", 0), sorted(p.get("source_keys") or [])
            manual = p.get("precision") == "user_supplied" and supplied
            new = {"original_text": p["name"], "normalized_name": p.get("display_name"), "latitude": p["latitude"],
                   "longitude": p["longitude"], "precision_level": "AMBIGUOUS" if p.get("ambiguous") else p["level"],
                   "radius_km": p["radius_km"], "place_type": p.get("precision"),
                   "origin": "supplied" if manual else "extracted",
                   "stated_by_report": bool(p.get("by_report", p.get("basis") != "source")), "source_keys": keys,
                   "independent_groups": groups, "conflicts": p["conflicts"], "is_primary": p is best,
                   "verification": "stated_by_several" if groups > 1 else "stated_by_one" if groups else "report_only",
                   "geocoder": p.get("provider") or "unknown"}
            old = next((r for r in rows if geography.distance_km(r, p) < 0.05), None)
            if old:
                rows.remove(old)
                if all(old[k] == v for k, v in new.items()):
                    continue
                await c.execute("update investigation_locations set last_version=%s where id=%s", (version - 1, old["id"]))
            await c.execute(f"insert into investigation_locations (investigation_id,first_version,geocoded_at,{','.join(new)}) "
                            f"values (%s,%s,%s{',%s' * len(new)})", (inv, version, p.get("geocoded_at"), *new.values()))
        for r in rows:
            await c.execute("update investigation_locations set last_version=%s where id=%s", (version - 1, r["id"]))
        at, basis, hour = geography.event_time(report.get("temporal"), report["original_report"].get("reported_at"))
        await c.execute("update investigations set event_at_local=%s, event_basis=%s, event_has_hour=%s, current_version=%s "
                        "where id=%s", (at, basis, hour, version, inv))
        await self._link_nearby(inv, c)

    async def _link_nearby(self, inv: str, c) -> None:
        """Flag the owner's other incidents close in both place and time. A flag is a question, never a conclusion."""
        rows = await (await c.execute(
            "select i.id, i.user_id, i.event_at_local, i.event_has_hour, l.latitude, l.longitude, l.precision_level from investigations i "
            "join investigation_locations l on l.investigation_id=i.id and l.is_primary and l.last_version is null "
            "where i.data_mode='live' and i.event_at_local is not null "
            "and i.user_id=(select user_id from investigations where id=%s)", (inv,))).fetchall()
        me = next((r for r in rows if str(r["id"]) == str(inv)), None)
        for o in rows if me else ():
            km = geography.distance_km(me, o)
            hours = abs((me["event_at_local"] - o["event_at_local"]).total_seconds()) / 3600
            if o is me:
                continue
            a, b = sorted((me["id"], o["id"]))
            if km > NEARBY_KM or hours > NEARBY_HOURS:  # no longer close; a person's own decision is kept
                await c.execute("delete from incident_links where investigation_a=%s and investigation_b=%s and status='possible'", (a, b))
                continue
            factors = [f"{km:.1f} km apart", f"stated times {hours:.0f} hours apart" if me["event_has_hour"] and o["event_has_hour"]
                       else "stated dates " + (f"{round(hours / 24)} day(s) apart" if hours >= 24 else "the same or adjacent")]
            if {me["precision_level"], o["precision_level"]} & {"CITY_LEVEL", "REGION_LEVEL", "AMBIGUOUS"}:
                factors.append("at least one place is only known roughly, so the real distance may differ")
            await c.execute("insert into incident_links (user_id,investigation_a,investigation_b,distance_km,hours_apart,factors) "
                            "values (%s,%s,%s,%s,%s,%s) on conflict (investigation_a,investigation_b) do update set "
                            "distance_km=excluded.distance_km,hours_apart=excluded.hours_apart,factors=excluded.factors "
                            "where incident_links.status='possible'", (me["user_id"], a, b, km, hours, Jsonb(factors)))

    async def backfill_versions(self) -> int:
        """Give investigations finished before version history existed their version 1 and their places."""
        rows = await self._all("select r.*, i.review_decision, i.review_notes, i.reviewed_at from investigation_reports r "
                               "join investigations i on i.id=r.investigation_id where not exists "
                               "(select 1 from investigation_versions v where v.investigation_id=r.investigation_id)")
        for r in rows:
            rep = r["report_json"]
            async with self.tx() as c:
                await c.execute("insert into investigation_versions (investigation_id,version,reason,report_json,report_markdown,"
                                "overall_confidence,review_decision,review_notes,reviewed_at,created_at) "
                                "values (%s,1,'Original investigation',%s,%s,%s,%s,%s,%s,%s) on conflict do nothing",
                                (r["investigation_id"], Jsonb(rep), r["report_markdown"], rep["overall_confidence"],
                                 r["review_decision"], r["review_notes"], r["reviewed_at"], r["created_at"]))
                await self.sync_geography(str(r["investigation_id"]), rep, 1, c)
        return len(rows)

    async def basis(self, inv: str, conn=None) -> str:
        """Fingerprint of the current record. A writer compares it before saving, so two updates never overwrite each other."""
        async with self.tx(conn) as c:
            r = await (await c.execute(
                "select i.current_version v, w.updated_at t from investigations i left join langgraph.watch_state w on w.investigation_id=i.id "
                "where i.id=%s" + (" for update of i" if conn else ""), (inv,))).fetchone()
        return f"{r['v']}:{r['t'].isoformat() if r['t'] else ''}"

    async def save_state(self, inv: str, state: dict, version: int, conn) -> None:
        await conn.execute("insert into langgraph.watch_state (investigation_id,version,state) values (%s,%s,%s) on conflict (investigation_id) "
                           "do update set version=excluded.version, state=excluded.state, updated_at=clock_timestamp()", (inv, version, Jsonb(state)))

    async def versions(self, inv: str) -> list[dict]:
        return await self._all("select version,reason,changes,overall_confidence,execution_id,review_decision,review_notes,"
                               "reviewed_at,created_at from investigation_versions where investigation_id=%s "
                               "order by version desc", (inv,))

    async def version(self, inv: str, n: int) -> dict | None:
        return await self._one("select * from investigation_versions where investigation_id=%s and version=%s", (inv, n))

    async def review_version(self, inv: str, n: int, decision: str, notes: str | None) -> bool:
        return await self._exec("update investigation_versions set review_decision=%s,review_notes=%s,reviewed_at=now() "
                                "where investigation_id=%s and version=%s and review_decision is null",
                                (decision, notes, inv, n)) == 1

    # --- media
    async def add_media(self, inv: str, path: str, media_type: str, filename: str, description: str | None,
                        extracted: dict) -> dict:
        return await self._one("insert into investigation_media (investigation_id,storage_path,media_type,"
                               "original_filename,uploader_description,extracted) values (%s,%s,%s,%s,%s,%s) returning *",
                               (inv, path, media_type, filename, description, Jsonb(extracted)))

    async def set_media_extracted(self, media_id: str, extracted: dict) -> None:
        await self._exec("update investigation_media set extracted=%s where id=%s", (Jsonb(extracted), media_id))

    async def list_media(self, inv: str) -> list[dict]:
        return await self._all("select * from investigation_media where investigation_id=%s order by uploaded_at", (inv,))

    # --- views
    async def live(self, inv: str, after: int) -> dict:
        return {
            "runs": await self._all("select id,agent_name,stage,iteration,status,input_summary,output_summary,model_name,"
                                    "tool_calls,prompt_tokens,completion_tokens,started_at,completed_at,duration_ms,"
                                    "retry_count,error_message from agent_runs where investigation_id=%s order by started_at",
                                    (inv,)),
            "events": await self._all("select * from investigation_events where investigation_id=%s and id>%s order by id "
                                      "limit 300", (inv, after)),
            "sources": await self._all("select source_key,title,url,domain,source_type,retrieved_at,dependency_reason "
                                       "from sources where investigation_id=%s order by length(source_key),source_key", (inv,))}

    async def findings(self, inv: str) -> dict:
        async def t(name: str, order: str) -> list[dict]:
            return await self._all(f"select * from {name} where investigation_id=%s order by {order}", (inv,))
        rep = await self._one("select report_json,report_markdown,created_at from investigation_reports "
                              "where investigation_id=%s", (inv,))
        return {"claims": await t("claims", "length(claim_key),claim_key"),
                "sources": await t("sources", "length(source_key),source_key"),
                "evidence": await t("evidence", "length(evidence_key),evidence_key"),
                "challenges": await t("adversarial_reviews", "iteration,created_at"),
                "media": await self.list_media(inv),
                "contributions": await self._all("select id,number,basis,analysis->>'summary' summary,place_text from contributions "
                                                 "where investigation_id=%s and status='added' order by number", (inv,)), "report": rep, "versions": await self.versions(inv)}
