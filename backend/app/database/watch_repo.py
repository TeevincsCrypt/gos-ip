"""Storage for WATCHTOWER: sessions, leases, executions, findings, notifications and the map.

The schedule lives here, not in memory. A worker holds a session only through a lease that it must keep renewing.
"""
from psycopg.types.json import Jsonb

from ..services.independence import normalize_url
from .repo import Repo, row_id

FREE = "(s.lease_until is null or s.lease_until < now())"


class LeaseLost(Exception):
    """Another worker took this session over. Nothing may be written."""


class StaleRecord(Exception):
    """The investigation changed while this work was under way."""


class WatchRepo:
    def __init__(self, repo: Repo):
        self.repo = repo
        self._all, self._one, self._exec, self.tx = repo._all, repo._one, repo._exec, repo.tx

    # --- sessions
    async def open_session(self, inv: str) -> dict | None:
        return await self._one("select * from monitoring_sessions where investigation_id=%s and status in ('active','paused')", (inv,))

    async def latest_session(self, inv: str) -> dict | None:
        return await self._one("select * from monitoring_sessions where investigation_id=%s order by created_at desc limit 1", (inv,))

    async def create_session(self, inv: str, user: str, minutes: int, hours: int, scope: list[str]) -> dict:
        async with self.tx() as c:
            s = await (await c.execute(
                "insert into monitoring_sessions (investigation_id,user_id,interval_minutes,scope,ends_at,next_run_at) "
                "values (%s,%s,%s,%s,now() + make_interval(hours => %s),now()) returning *",
                (inv, user, minutes, scope, hours))).fetchone()
            await self._log(c, s["id"], inv, None, "info", "Monitoring activated. The first check is due now.")
            return s

    async def change_session(self, session: dict, message: str, *, reason: str | None = None, level: str = "info", **f) -> None:
        sets = "".join(f",{k}=%s" for k in f)
        async with self.tx() as c:
            await c.execute(f"update monitoring_sessions set updated_at=now(), status_reason=%s{sets} where id=%s",
                            [reason, *f.values(), session["id"]])
            await self._log(c, session["id"], session["investigation_id"], None, level, message)

    async def check_now(self, session: dict) -> bool:
        async with self.tx() as c:
            n = await c.execute(
                "update monitoring_sessions s set next_run_at=now() where id=%s and status='active' and next_run_at > now() and not exists "
                "(select 1 from monitoring_executions e where e.session_id=s.id and e.started_at > now() - interval '10 minutes')",
                (session["id"],))
            if n.rowcount:
                await self._log(c, session["id"], session["investigation_id"], None, "info", "Check requested by the user")
            return n.rowcount == 1

    # --- scheduling
    async def beat(self, worker: str) -> None:
        async with self.tx() as c:
            await c.execute("insert into langgraph.scheduler_workers (worker_id) values (%s) on conflict (worker_id) "
                            "do update set last_seen=now()", (worker,))
            await c.execute("delete from langgraph.scheduler_workers where last_seen < now() - interval '1 day'")

    async def retire(self, worker: str) -> None:
        await self._exec("delete from langgraph.scheduler_workers where worker_id=%s", (worker,))

    async def last_beat(self) -> dict:
        return await self._one("select max(last_seen) last_seen, coalesce(max(last_seen) > now() - interval '90 seconds', false) alive "
                               "from langgraph.scheduler_workers")

    async def claim_due(self, worker: str, lease_s: int) -> tuple[dict, dict, bool] | None:
        """Atomically take one session whose check is due, or whose worker disappeared mid-check.

        Returns (session, execution, resumed). `for update skip locked` plus the lease means two workers can never
        hold the same session. New investigations go first, but can hold a check back for ten minutes at most.
        """
        async with self.tx() as c:
            s = await (await c.execute(
                f"select s.* from monitoring_sessions s where {FREE} and (exists (select 1 from monitoring_executions e "
                "where e.session_id=s.id and e.status='running') or (s.status='active' and s.next_run_at <= now() and s.ends_at > now() "
                "and (s.next_run_at < now() - interval '10 minutes' or not exists (select 1 from investigations i "
                "where i.status in ('queued','running') and i.updated_at > now() - interval '15 minutes')))) "
                "order by s.next_run_at limit 1 for update of s skip locked")).fetchone()
            if not s:
                return None
            await c.execute("update monitoring_sessions set lease_owner=%s, lease_until=now() + make_interval(secs => %s) where id=%s",
                            (worker, lease_s, s["id"]))
            e = await (await c.execute("update monitoring_executions set attempts=attempts+1, worker_id=%s "
                                       "where session_id=%s and status='running' returning *", (worker, s["id"]))).fetchone()
            if e:
                await self._log(c, s["id"], s["investigation_id"], e["id"], "warning",
                                f"The server stopped during this check. Picked up again (attempt {e['attempts']}).")
                return s, e, True
            e = await (await c.execute("insert into monitoring_executions (session_id,investigation_id,scheduled_for,worker_id) "
                                       "values (%s,%s,%s,%s) returning *, now() - scheduled_for > interval '5 minutes' as late",
                                       (s["id"], s["investigation_id"], s["next_run_at"], worker))).fetchone()
            await self._log(c, s["id"], s["investigation_id"], e["id"], "warning" if e["late"] else "info",
                            f"Check started late: it was due at {s['next_run_at']:%d %b %H:%M} UTC" if e["late"] else "Check started")
            return s, e, False

    async def renew(self, session_id, worker: str, lease_s: int) -> bool:
        return await self._exec("update monitoring_sessions set lease_until=now() + make_interval(secs => %s) "
                                "where id=%s and lease_owner=%s", (lease_s, session_id, worker)) == 1

    async def release(self, session_id, worker: str) -> None:
        """Clean shutdown: hand the unfinished check to the next worker at once."""
        await self._exec("update monitoring_sessions set lease_until=now() where id=%s and lease_owner=%s", (session_id, worker))

    async def expire(self) -> None:
        async with self.tx() as c:
            rows = await (await c.execute(
                f"update monitoring_sessions s set status='expired', status_reason='The chosen monitoring period ended', "
                f"next_run_at=null, updated_at=now() where s.status in ('active','paused') and s.ends_at <= now() and {FREE} "
                "and not exists (select 1 from monitoring_executions e where e.session_id=s.id and e.status='running') "
                "returning s.*")).fetchall()
            for s in rows:
                await self._log(c, s["id"], s["investigation_id"], None, "info", "The monitoring period ended")
                await self.notify(c, s, "monitoring_ended", "Monitoring period ended",
                                  f"{s['cycles']} check(s) were completed. You can activate monitoring again.", f"ended:{s['id']}")

    async def finish(self, session: dict, execution: dict, worker: str, status: str, *, summary: str | None = None,
                     error: str | None = None, retry_in_s: float | None = None, conn=None) -> int:
        """Close an execution and set the next check. Returns the number of failures in a row."""
        async with self.tx(conn) as c:
            await self._fence(c, session["id"], worker)
            ok = status in ("updated", "no_change")
            await c.execute("update monitoring_executions set status=%s, summary=%s, error_message=%s, completed_at=now() where id=%s",
                            (status, summary, error, execution["id"]))
            # The grid is kept (10:00, 10:15, ...). Checks missed while offline are not run in a burst.
            s = await (await c.execute(
                "update monitoring_sessions set lease_owner=null, lease_until=null, updated_at=now(), "
                "cycles = cycles + %s, last_success_at = case when %s then now() else last_success_at end, "
                "consecutive_failures = case when %s then 0 when %s then consecutive_failures + 1 else consecutive_failures end, "
                "next_run_at = case when status='active' then least("
                "  %s::timestamptz + make_interval(mins => interval_minutes) * greatest(1, ceil(extract(epoch from now() - %s::timestamptz) / (interval_minutes*60.0))::int),"
                "  coalesce(now() + make_interval(secs => %s::float8), 'infinity')) else next_run_at end "
                "where id=%s returning *", (int(ok), ok, ok, status == "failed", execution["scheduled_for"], execution["scheduled_for"],
                                            retry_in_s, session["id"]))).fetchone()
            await self._log(c, session["id"], session["investigation_id"], execution["id"],
                            {"updated": "change", "no_change": "info", "deferred": "warning"}.get(status, "error"),
                            summary or error or status)
            return s["consecutive_failures"]

    async def _fence(self, c, session_id, worker: str) -> None:
        r = await (await c.execute("select 1 from monitoring_sessions where id=%s and lease_owner=%s for update",
                                   (session_id, worker))).fetchone()
        if not r:
            raise LeaseLost("this session is held by another worker")

    # --- execution records
    async def _log(self, c, session_id, inv, execution_id, level: str, message: str) -> None:
        await c.execute("insert into monitoring_log (session_id,investigation_id,execution_id,level,message) values (%s,%s,%s,%s,%s)",
                        (session_id, inv, execution_id, level, message[:600]))

    async def log(self, state: dict, message: str, level: str = "info") -> None:
        async with self.tx() as c:
            await self._log(c, state["session_id"], state["investigation_id"], state["execution_id"], level, message)

    async def count(self, execution_id: str, **n) -> None:
        """Add to an execution's counters as work happens, so a crash does not hide what was spent."""
        await self._exec(f"update monitoring_executions set {','.join(f'{k}={k}+%s' for k in n)} where id=%s", [*n.values(), execution_id])

    async def spent_today(self) -> dict:
        return await self._one("select coalesce(sum(searches),0)::int searches, coalesce(sum(ai_calls),0)::int ai_calls "
                               "from monitoring_executions where started_at > now() - interval '1 day'")

    async def planned(self, exclude: str | None = None) -> list[dict]:
        return await self._all("select interval_minutes, scope from monitoring_sessions where status='active' "
                               "and (%s::uuid is null or investigation_id<>%s)", (exclude, exclude))

    async def user_open_sessions(self, user: str) -> int:
        return (await self._one("select count(*) n from monitoring_sessions where user_id=%s and status in ('active','paused')", (user,)))["n"]

    async def set_queries(self, session_id: str, queries: list[dict]) -> None:
        await self._exec("update monitoring_sessions set queries=%s where id=%s", (Jsonb(queries), session_id))

    async def community_queries(self, inv: str) -> list[dict]:
        """Searches suggested by accepted community reports, so that independent sources can confirm or refute them."""
        rows = await self._all("select analysis->'search_queries' q from contributions where investigation_id=%s and status='added' order by number", (inv,))
        return [{"query": q, "kind": "web"} for r in rows for q in r["q"] or []][-4:]

    async def seen_urls(self, inv: str) -> set[str]:
        return {r["url_key"] for r in await self._all("select url_key from monitoring_seen where investigation_id=%s", (inv,))}

    async def earlier_statements(self, inv: str) -> list[str]:
        return [r["statement"] for r in await self._all("select statement from monitoring_findings where investigation_id=%s "
                                                        "order by created_at desc limit 60", (inv,))]

    async def load_state(self, inv: str) -> dict | None:
        r = await self._one("select state from langgraph.watch_state where investigation_id=%s", (inv,))
        return r and r["state"]

    # --- the commit
    async def commit(self, session: dict, execution: dict, worker: str, *, state: dict, new_sources: list[dict], new_evidence: list[dict],
                     new_claims: list[dict], findings: list[dict], seen: list[dict], report: tuple[dict, str] | None, summary: str,
                     cursor: int, basis: str | None = None) -> int | None:
        """Everything one check learned, in a single transaction: all of it is saved, or none of it.

        Returns the new version number when the conclusions changed.
        """
        inv = str(session["investigation_id"])
        async with self.tx() as c:
            await self._fence(c, session["id"], worker)
            if basis and basis != await self.repo.basis(inv, c):
                raise StaleRecord
            row = await (await c.execute("select current_version, title from investigations where id=%s for update", (inv,))).fetchone()
            version = row["current_version"] + 1 if report else None
            await self.repo.save_sources(inv, state["sources"] if new_sources else [], c)
            if new_claims:
                await self.repo.add_claims(inv, new_claims, c)
            await self.repo.save_evidence(inv, new_evidence, c)
            await c.execute("update evidence set accepted=false where investigation_id=%s and evidence_key = any(%s)",
                            (inv, [e["key"] for e in new_evidence if e.get("accepted") is False]))
            for x in seen:
                await c.execute("insert into monitoring_seen (investigation_id,url_key,title,url,outcome,reason,execution_id) "
                                "values (%s,%s,%s,%s,%s,%s,%s) on conflict do nothing",
                                (inv, normalize_url(x["url"]), x["title"], x["url"], x["outcome"], x["reason"], execution["id"]))
            if report:
                material = [f for f in findings if f["material"]]
                await self.repo.save_verdicts(inv, state["verdicts"], c)
                await self.repo.save_report(inv, *report, c, version=version, execution_id=execution["id"],
                                            reason="; ".join(f["statement"] for f in material)[:600],
                                            changes=[{k: f.get(k) for k in ("category", "statement", "claim_key", "source_keys", "quote",
                                                                            "before", "after", "factors")} for f in material])
                await c.execute("update investigations set overall_confidence=%s, updated_at=now() where id=%s",
                                (report[0]["overall_confidence"], inv))
            else:
                await self.repo._link_nearby(inv, c)
            for i, f in enumerate(findings, 1):
                fid = row_id(str(execution["id"]), f"F{i}")
                lead = next(iter(f["source_keys"]), None)
                await c.execute(
                    "insert into monitoring_findings (id,investigation_id,session_id,execution_id,finding_key,version,category,statement,"
                    "material,factors,claim_key,source_id,source_keys,quote,before,after) "
                    "values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                    (fid, inv, session["id"], execution["id"], f"F{i}", version if f["material"] else None, f["category"], f["statement"],
                     f["material"], Jsonb(f["factors"]), f["claim_key"], row_id(inv, lead) if lead else None, f["source_keys"], f["quote"],
                     Jsonb(f["before"]) if f["before"] else None, Jsonb(f["after"]) if f["after"] else None))
                if f["material"]:
                    label = f["category"].replace("_", " ").capitalize()
                    outcome = (f["after"] or {}).get("status") or (f["after"] or {}).get("name") or (f["after"] or {}).get("time") or f["statement"]
                    await self.notify(c, session, f["category"].lower(), f"{label}: {row['title']}", f["statement"],
                                      f"{inv}:{f['category']}:{f['claim_key']}:{outcome}"[:400], finding=fid)
            links = await (await c.execute(
                "select l.*, i.title from incident_links l join investigations i on i.id = case when l.investigation_a=%s "
                "then l.investigation_b else l.investigation_a end where %s in (l.investigation_a, l.investigation_b) and l.status='possible' "
                "and i.created_at > %s", (inv, inv, session["started_at"]))).fetchall()
            for x in links:
                text = f"\"{x['title']}\" is close in place and time ({', '.join(x['factors'])}). This does not show that they are connected."
                if "reports" in session["scope"] and await self.notify(c, session, "nearby_report", f"Nearby report: {row['title']}", text, f"link:{x['id']}"):
                    await self._log(c, session["id"], inv, execution["id"], "change", f"Nearby report flagged for your review: {text}")
            await self.repo.save_state(inv, state, version or row["current_version"], c)
            await c.execute("update monitoring_sessions set query_cursor=%s where id=%s", (cursor, session["id"]))
            await c.execute("update monitoring_executions set new_sources=%s, findings=%s where id=%s", (len(new_sources), len(findings), execution["id"]))
            await self.finish(session, execution, worker, "updated" if version else "no_change", summary=summary, conn=c)
            return version

    # --- notifications
    async def notify(self, c, session: dict, kind: str, title: str, body: str, key: str, finding=None) -> bool:
        """In-app delivery. Returns False when this was already announced. Another channel would read this same table, so nothing is sent from here that did not commit."""
        r = await c.execute("insert into notifications (user_id,investigation_id,finding_id,kind,title,body,dedupe_key) "
                        "values (%s,%s,%s,%s,%s,%s,%s) on conflict (user_id,dedupe_key) do nothing",
                        (session["user_id"], session["investigation_id"], finding, kind, title[:300], body[:800], key))
        return r.rowcount == 1

    async def notify_failing(self, session: dict, failures: int, error: str) -> None:
        async with self.tx() as c:
            await self.notify(c, session, "monitoring_failing", "Monitoring is failing",
                              f"{failures} checks in a row did not complete. Last error: {error}",
                              f"failing:{session['id']}:{session['last_success_at'] or 'never'}")

    async def notifications(self, user: str) -> dict:
        rows = await self._all(
            "select n.*, i.title investigation_title, f.source_keys, f.category, f.version, "
            "(select coalesce(json_agg(json_build_object('key',s.source_key,'title',s.title,'url',s.url) order by s.source_key),'[]') from sources s "
            " where s.investigation_id=n.investigation_id and s.source_key = any(f.source_keys)) sources "
            "from notifications n left join investigations i on i.id=n.investigation_id left join monitoring_findings f on f.id=n.finding_id "
            "where n.user_id=%s order by n.created_at desc limit 100", (user,))
        return {"items": rows, "unread": sum(r["read_at"] is None for r in rows)}

    async def mark_read(self, user: str, ids: list[str] | None) -> None:
        await self._exec("update notifications set read_at=now() where user_id=%s and read_at is null and (%s::uuid[] is null or id = any(%s::uuid[]))",
                         (user, ids, ids))

    # --- views
    async def overview(self, user: str) -> list[dict]:
        return await self._all(
            "select distinct on (s.investigation_id) s.id,s.investigation_id,s.status,s.status_reason,s.interval_minutes,s.scope,s.started_at,s.ends_at,"
            "s.next_run_at,s.last_success_at,s.cycles,s.consecutive_failures,i.title,i.reported_location,i.current_version,"
            "(s.lease_until > now()) running,"
            "(select count(*) from monitoring_findings f where f.investigation_id=i.id and f.material)::int developments,"
            "(select coalesce(sum(e.new_sources),0) from monitoring_executions e where e.investigation_id=i.id)::int new_sources,"
            "(select e.summary from monitoring_executions e where e.session_id=s.id and e.status in ('updated','no_change') order by e.started_at desc limit 1) last_summary "
            "from monitoring_sessions s join investigations i on i.id=s.investigation_id where s.user_id=%s "
            "order by s.investigation_id, s.created_at desc", (user,))

    async def watch(self, inv: str) -> dict:
        s = await self.latest_session(inv)
        return {
            "session": s and {k: v for k, v in s.items() if k not in ("lease_owner", "user_id")},
            "log": await self._all("select id,execution_id,level,message,created_at from monitoring_log where investigation_id=%s order by id desc limit 200", (inv,)),
            "executions": await self._all("select id,scheduled_for,status,attempts,queries,results_found,duplicates,irrelevant,new_sources,findings,searches,ai_calls,"
                                          "summary,error_message,started_at,completed_at from monitoring_executions where investigation_id=%s "
                                          "order by started_at desc limit 50", (inv,)),
            "findings": await self._all("select * from monitoring_findings where investigation_id=%s order by created_at desc, finding_key limit 100", (inv,)),
            "totals": await self._one("select coalesce(sum(new_sources),0)::int new_sources, coalesce(sum(duplicates),0)::int duplicates, "
                                      "count(*)::int checks, count(*) filter (where status='failed')::int errors "
                                      "from monitoring_executions where investigation_id=%s", (inv,)),
            "sources": await self._all("select source_key,title,url,domain,publisher,published_at,source_type from sources where investigation_id=%s", (inv,)),
            "unresolved": await self._all("select claim_key,claim_text,status from claims where investigation_id=%s and status='CONFLICTING' order by claim_key", (inv,))}

    async def map(self, user: str) -> dict:
        incidents = await self._all(
            "select i.id,i.title,i.category,i.status,i.overall_confidence,i.reported_location,i.event_at_local,i.event_basis,i.event_has_hour,"
            "i.created_at,i.updated_at,i.current_version,r.report_json->>'overview' summary,"
            "(select count(*) from investigation_media m where m.investigation_id=i.id)::int uploads,"
            "(select count(*) from contributions m where m.investigation_id=i.id and m.status='added')::int community_reports,"
            "(select count(distinct s.independence_group) from evidence e join sources s on s.id=e.source_id where e.investigation_id=i.id and e.accepted and e.relationship='supports')::int supporting_sources,"
            "(select count(distinct s.independence_group) from evidence e join sources s on s.id=e.source_id where e.investigation_id=i.id and e.accepted and e.relationship='contradicts')::int contradicting_sources,"
            "(select v.review_decision is null and v.version > 1 from investigation_versions v where v.investigation_id=i.id and v.version=i.current_version) update_pending,"
            "(select w.status from monitoring_sessions w where w.investigation_id=i.id and w.status in ('active','paused')) monitoring,"
            "(select json_build_object('at',e.completed_at,'summary',e.summary) from monitoring_executions e where e.investigation_id=i.id "
            " and e.status in ('updated','no_change') order by e.started_at desc limit 1) last_check "
            "from investigations i join investigation_reports r on r.investigation_id=i.id "
            "where i.user_id=%s and i.data_mode='live' order by i.created_at desc limit 500", (user,))
        locations = await self._all(
            "select l.* from investigation_locations l join investigations i on i.id=l.investigation_id "
            "where i.user_id=%s and i.data_mode='live' order by l.first_version, l.created_at", (user,))
        # Community places are a layer of their own: they never compete with, or conflict with, places that sources state.
        locations += await self._all(
            "select c.id,c.investigation_id,'Community report '||c.number||': '||c.place_text original_text,c.place_name normalized_name,c.latitude,c.longitude,"
            "c.precision_level,c.radius_km,null place_type,'community' origin,false stated_by_report,'{}'::text[] source_keys,0 independent_groups,"
            "'community' verification,false conflicts,false is_primary,c.geocoder,c.geocoded_at,c.version first_version,null::int last_version "
            "from contributions c join investigations i on i.id=c.investigation_id "
            "where i.user_id=%s and i.data_mode='live' and c.status='added' and c.latitude is not null order by c.number", (user,))
        return {"incidents": incidents, "locations": locations,
                "sources": await self._all(
                    "select s.investigation_id,s.source_key,s.title,s.url,s.publisher,s.domain,s.published_at from sources s "
                    "join investigations i on i.id=s.investigation_id where i.user_id=%s and i.data_mode='live' and exists "
                    "(select 1 from investigation_locations l where l.investigation_id=i.id and s.source_key = any(l.source_keys))", (user,)),
                "links": await self._all("select id,investigation_a,investigation_b,status,distance_km,hours_apart,factors from incident_links where user_id=%s", (user,)),
                "synthetic": (await self._one("select count(*)::int n from investigations where user_id=%s and data_mode<>'live'", (user,)))["n"]}

    async def decide_link(self, user: str, link: str, status: str) -> bool:
        return await self._exec("update incident_links set status=%s, decided_at=now() where id=%s and user_id=%s", (status, link, user)) == 1
