"""Storage for community evidence. Queued work is held through a lease, as for monitoring checks."""
from psycopg.types.json import Jsonb

from .repo import Repo
from .watch_repo import LeaseLost, StaleRecord

MINE = "from contributions where id=%s and lease_owner=%s"


class CommunityRepo:
    def __init__(self, repo: Repo):
        self.repo = repo
        self._all, self._one, self._exec, self.tx = repo._all, repo._one, repo._exec, repo.tx

    # --- links
    async def open_link(self, inv: str, token: str, title: str, note: str) -> None:
        """A new link always replaces the old one, so a link that leaked can be cut off."""
        async with self.tx() as c:
            await c.execute("select 1 from investigations where id=%s for update", (inv,))
            await c.execute("update contribution_links set closed_at=now() where investigation_id=%s and closed_at is null", (inv,))
            await c.execute("insert into contribution_links (investigation_id,token,title,note) values (%s,%s,%s,%s)", (inv, token, title, note))

    async def close_link(self, inv: str) -> None:
        await self._exec("update contribution_links set closed_at=now() where investigation_id=%s and closed_at is null", (inv,))

    async def link(self, token: str) -> dict | None:
        return await self._one("select l.*, i.user_id, i.title investigation_title from contribution_links l join investigations i on i.id=l.investigation_id "
                               "where l.token=%s and l.closed_at is null", (token,))

    # --- submissions
    async def refusal(self, link: dict, sender: str, per_sender: int, waiting: int) -> str | None:
        r = await self._one("select (select count(*) from langgraph.contribution_senders where sender=%s and link_id=%s and sent_at > now() - interval '1 day') mine, "
                            "(select count(*) from contributions where link_id=%s and status='pending') waiting", (sender, link["id"], link["id"]))
        if r["mine"] >= per_sender:
            return "You have sent the most reports allowed in one day. Thank you. Please try again tomorrow."
        if r["waiting"] >= waiting:
            return "Many reports are already waiting to be read. Please try again later."
        return None

    async def submit(self, link: dict, sender: str, d: dict, files: list[dict]) -> int:
        inv = link["investigation_id"]
        async with self.tx() as c:
            await c.execute("select 1 from investigations where id=%s for update", (inv,))  # numbers are given out one at a time
            row = await (await c.execute(
                "insert into contributions (id,investigation_id,link_id,number,basis,statement,place_text,observed_date,observed_time) values "
                "(%s,%s,%s,(select coalesce(max(number),0)+1 from contributions where investigation_id=%s),%s,%s,%s,%s,%s) returning number",
                (d["id"], inv, link["id"], inv, d["basis"], d["statement"], d["place"], d["date"], d["time"]))).fetchone()
            for i, f in enumerate(files, 1):
                await c.execute(
                    "insert into contribution_files (contribution_id,investigation_id,position,kind,media_type,storage_path,stills_path,duration_s,embedded_date,content_hash) "
                    "values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)", (d["id"], inv, i, f["kind"], f["media_type"], f["storage_path"], f.get("stills_path"),
                                                               f.get("duration_s"), f.get("embedded_date"), f["content_hash"]))
            await c.execute("delete from langgraph.contribution_senders where sent_at < now() - interval '1 day'")
            await c.execute("insert into langgraph.contribution_senders (sender,link_id) values (%s,%s)", (sender, link["id"]))
            # At most one notification an hour, so a busy link does not bury everything else.
            await c.execute("insert into notifications (user_id,investigation_id,kind,title,body,dedupe_key) values (%s,%s,'community_report',%s,%s,"
                            "%s || to_char(now(),'YYYYMMDDHH24')) on conflict (user_id,dedupe_key) do nothing",
                            (link["user_id"], inv, f"Community evidence: {link['investigation_title']}"[:300],
                             "Someone sent evidence through your link. It waits for your decision and changes nothing until you accept it.", f"community:{inv}:"))
            return row["number"]

    # --- the owner's side
    async def overview(self, inv: str) -> dict:
        return {
            "link": await self._one("select token,title,note,created_at from contribution_links where investigation_id=%s and closed_at is null", (inv,)),
            "items": await self._all(
                "select c.id,c.number,c.status,c.basis,c.statement,c.place_text,c.place_name,c.precision_level,c.observed_date,c.observed_time::text observed_time,"
                "c.error_message,c.analysis,c.version,c.created_at,c.decided_at,(select coalesce(json_agg(json_build_object('id',f.id,'kind',f.kind,"
                "'media_type',f.media_type,'duration_s',f.duration_s,'embedded_date',f.embedded_date,'extracted',f.extracted,"
                "'also_in',(select min(o.number) from contribution_files x join contributions o on o.id=x.contribution_id where x.investigation_id=f.investigation_id "
                " and x.content_hash=f.content_hash and o.number < c.number)) order by f.position),'[]') from contribution_files f where f.contribution_id=c.id) files "
                "from contributions c where c.investigation_id=%s order by c.number desc limit 200", (inv,))}

    async def files(self, contribution) -> list[dict]:
        return await self._all("select * from contribution_files where contribution_id=%s order by position", (contribution,))

    async def accept(self, inv: str, cid: str) -> bool:
        return await self._exec("update contributions set status='queued', decided_at=now(), error_message=null, attempts=0 "
                                "where id=%s and investigation_id=%s and status in ('pending','failed')", (cid, inv)) == 1

    async def decline(self, inv: str, cid: str) -> list[str] | None:
        """Returns the stored files to delete, or None when it cannot be declined any more."""
        async with self.tx() as c:
            n = await c.execute("update contributions set status='declined', decided_at=now() where id=%s and investigation_id=%s and status in ('pending','failed')", (cid, inv))
            if not n.rowcount:
                return None
            rows = await (await c.execute("delete from contribution_files where contribution_id=%s returning storage_path, stills_path", (cid,))).fetchall()
            return [p for r in rows for p in r.values() if p]

    # --- processing
    async def claim(self, worker: str, lease_s: int) -> dict | None:
        return await self._one(
            "update contributions set status='processing', lease_owner=%s, lease_until=now() + make_interval(secs => %s), attempts=attempts+1 where id = "
            "(select id from contributions where status='queued' or (status='processing' and lease_until < now()) order by decided_at limit 1 "
            "for update skip locked) returning *", (worker, lease_s))

    async def renew(self, cid, worker: str, lease_s: int) -> bool:
        return await self._exec("update contributions set lease_until=now() + make_interval(secs => %s) where id=%s and lease_owner=%s and status='processing'",
                                (lease_s, cid, worker)) == 1

    async def release(self, cid, worker: str) -> None:
        await self._exec("update contributions set lease_until=now() where id=%s and lease_owner=%s", (cid, worker))

    async def fail(self, cid, worker: str, error: str) -> None:
        await self._exec("update contributions set status='failed', error_message=%s, lease_owner=null, lease_until=null where id=%s and lease_owner=%s",
                         (error[:400], cid, worker))

    async def save_extracted(self, file_id, extracted: dict) -> None:
        await self._exec("update contribution_files set extracted=%s where id=%s", (Jsonb(extracted), file_id))

    async def save_analysis(self, cid, worker: str, analysis: dict, place: dict | None) -> None:
        p = place or {}
        await self._exec("update contributions set analysis=%s,place_name=%s,latitude=%s,longitude=%s,precision_level=%s,radius_km=%s,geocoder=%s,geocoded_at=%s "
                         "where id=%s and lease_owner=%s",
                         (Jsonb(analysis), p.get("display_name"), p.get("latitude"), p.get("longitude"), p and ("AMBIGUOUS" if p.get("ambiguous") else p["level"]) or None,
                          p.get("radius_km"), p.get("provider"), p.get("geocoded_at"), cid, worker))

    async def commit(self, item: dict, worker: str, *, basis: str, state: dict, markdown: str, evidence: list[dict], change: dict, queries: list[str]) -> int:
        """A new version that differs from the last one only by this report. Every claim keeps its rating."""
        inv = str(item["investigation_id"])
        async with self.tx() as c:
            if not await (await c.execute(f"select 1 {MINE} for update", (item["id"], worker))).fetchone():
                raise LeaseLost
            if basis != await self.repo.basis(inv, c):
                raise StaleRecord
            last = await (await c.execute("select v.version, v.review_decision, v.review_notes from investigation_versions v join investigations i "
                                          "on i.id=v.investigation_id and i.current_version=v.version where i.id=%s", (inv,))).fetchone()
            version = last["version"] + 1
            await self.repo.save_evidence(inv, evidence, c)
            await self.repo.save_report(inv, state["final_report"], markdown, c, version=version, changes=[change],
                                        reason=f"Community report {item['number']} was accepted")
            # The conclusions are the ones already reviewed, and a person accepted the addition, so the review carries over.
            await c.execute("update investigation_versions set review_decision=%s, review_notes=%s, reviewed_at=now() "
                            "where investigation_id=%s and version=%s and %s::text is not null",
                            (last["review_decision"], f"Carried over from version {last['version']}: only an accepted community report was added", inv, version,
                             last["review_decision"]))
            await self.repo.save_state(inv, state, version, c)
            await c.execute("update investigations set updated_at=now() where id=%s", (inv,))
            await c.execute("update contributions set status='added', version=%s, completed_at=now(), lease_owner=null, lease_until=null where id=%s", (version, item["id"]))
            if queries:  # the next check searches for this first; without a plan yet, the plan picks these up itself
                await c.execute("update monitoring_sessions set queries = %s || queries, query_cursor = 0 where investigation_id=%s "
                                "and status in ('active','paused') and 'web' = any(scope) and jsonb_array_length(queries) between 1 and 12",
                                (Jsonb([{"query": q, "kind": "web"} for q in queries]), inv))
            return version
