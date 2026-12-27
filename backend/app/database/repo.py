"""All relational reads and writes. Ownership is enforced here; RLS covers direct client access."""
from uuid import UUID, uuid5

from psycopg.types.json import Jsonb
from psycopg_pool import AsyncConnectionPool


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

    # --- investigations
    async def create_investigation(self, user_id: str, d: dict) -> dict:
        cols = ["title", "description", "category", "reported_location", "reported_latitude",
                "reported_longitude", "reported_at", "data_mode"]
        return await self._one(
            f"insert into investigations (user_id,{','.join(cols)}) values (%s{',%s' * len(cols)}) returning *",
            [user_id, *(d.get(c) for c in cols)])

    async def get_investigation(self, inv: str, user_id: str | None = None) -> dict | None:
        return await self._one("select * from investigations where id=%s and (%s::uuid is null or user_id=%s)",
                               (inv, user_id, user_id))

    async def list_investigations(self, user_id: str) -> list[dict]:
        return await self._all("select id,title,category,reported_location,data_mode,status,current_stage,"
                               "overall_confidence,created_at,updated_at,completed_at from investigations "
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
        async with self.pool.connection() as c, c.transaction():
            await c.execute("delete from claims where investigation_id=%s", (inv,))
            for x in claims:
                await c.execute("insert into claims (id,investigation_id,claim_key,claim_text,claim_type,basis,sensitive,"
                                "explanation) values (%s,%s,%s,%s,%s,%s,%s,%s)",
                                (row_id(inv, x["key"]), inv, x["key"], x["text"], x["claim_type"], x["basis"],
                                 x["sensitive"], x["initial_uncertainty"]))

    async def save_sources(self, inv: str, sources: list[dict]) -> None:
        async with self.pool.connection() as c, c.transaction():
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

    async def save_evidence(self, inv: str, evidence: list[dict]) -> None:
        async with self.pool.connection() as c, c.transaction():
            for e in evidence:
                await c.execute(
                    "insert into evidence (id,investigation_id,claim_id,source_id,media_id,evidence_key,evidence_type,"
                    "relationship,description,quote,provenance,created_by_agent) "
                    "values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) on conflict (id) do nothing",
                    (row_id(inv, e["key"]), inv, row_id(inv, e["claim_key"]),
                     row_id(inv, e["source_key"]) if e.get("source_key") else None, e.get("media_id"), e["key"],
                     e["evidence_type"], e["relationship"], e["description"], e.get("quote"),
                     Jsonb(e["provenance"]), e["created_by"]))

    async def set_evidence_accepted(self, inv: str, evidence: list[dict]) -> None:
        rejected = [e["key"] for e in evidence if not e["accepted"]]
        await self._exec("update evidence set accepted = not (evidence_key = any(%s)) where investigation_id=%s", (rejected, inv))

    async def save_verdicts(self, inv: str, verdicts: dict[str, dict]) -> None:
        async with self.pool.connection() as c, c.transaction():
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

    async def save_report(self, inv: str, report: dict, markdown: str) -> None:
        await self._exec("insert into investigation_reports (investigation_id,report_json,report_markdown) "
                         "values (%s,%s,%s) on conflict (investigation_id) do update set report_json=excluded.report_json,"
                         "report_markdown=excluded.report_markdown,created_at=now()", (inv, Jsonb(report), markdown))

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
                "media": await self.list_media(inv), "report": rep}
