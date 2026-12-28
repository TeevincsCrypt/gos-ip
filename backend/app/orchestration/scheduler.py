"""Runs monitoring checks when they are due. All schedule state is in Postgres, so any worker can stop at any time."""
import asyncio
import logging
import os
from uuid import uuid4

from ..config import Settings
from ..database.watch_repo import LeaseLost, StaleRecord, WatchRepo
from ..tools.search import SearchNotConfigured
from .watch_graph import Deferred, result

log = logging.getLogger(__name__)
NOTIFY_AFTER, PAUSE_AFTER = 3, 10


class Scheduler:
    def __init__(self, graph, repo: WatchRepo, settings: Settings, intake=None):
        self.intake = intake  # accepted community reports, handled between checks
        self.graph, self.repo, self.settings = graph, repo, settings
        self.worker = f"{os.getpid()}-{uuid4().hex[:8]}"
        self.current: asyncio.Task | None = None  # one check at a time: they share a per-minute AI limit

    async def loop(self) -> None:
        while True:
            try:
                await self.tick()
            except Exception:
                log.exception("scheduler tick failed")
            await asyncio.sleep(self.settings.watch_tick_s)

    async def tick(self) -> None:
        await self.repo.beat(self.worker)
        if self.current and not self.current.done():
            return
        if self.intake and (c := await self.intake.repo.claim(self.worker, self.settings.watch_lease_s)):
            self.current = asyncio.create_task(self.intake.run(c, self.worker))
            return
        await self.repo.expire()
        claimed = await self.repo.claim_due(self.worker, self.settings.watch_lease_s)
        if claimed:
            self.current = asyncio.create_task(self._run(*claimed))

    async def _renew(self, session_id, check: asyncio.Task) -> None:
        while True:
            await asyncio.sleep(self.settings.watch_lease_s / 4)
            try:
                held = await self.repo.renew(session_id, self.worker, self.settings.watch_lease_s)
            except Exception:
                log.exception("lease renewal failed")
                continue
            if not held:
                check.cancel()  # someone else took over; stop spending
                return

    async def _run(self, session: dict, execution: dict, resumed: bool) -> None:
        thread = {"configurable": {"thread_id": f"watch-{execution['id']}"}, "recursion_limit": 25}
        lease = asyncio.create_task(self._renew(session["id"], asyncio.current_task()))
        try:
            if resumed and session["status"] in ("stopped", "expired"):
                await self.repo.finish(session, execution, self.worker, "failed", error=f"Monitoring was {session['status']} before this check finished")
                return
            if execution["attempts"] > self.settings.watch_max_attempts:
                raise RuntimeError(f"The server stopped {execution['attempts'] - 1} times during this check, so it was given up")
            async with asyncio.timeout(self.settings.watch_cycle_timeout_s):
                snap = await self.graph.aget_state(thread) if resumed else None
                start = None if snap and snap.next else {
                    "investigation_id": str(session["investigation_id"]), "session_id": str(session["id"]), "execution_id": str(execution["id"]),
                    "session": {k: session[k] for k in ("interval_minutes", "scope", "queries", "query_cursor", "cycles")}}
                if resumed and snap and snap.next:
                    await self.repo.log({"session_id": session["id"], "investigation_id": session["investigation_id"], "execution_id": execution["id"]},
                                        f"Continuing from the saved step \"{snap.next[0]}\"")
                state = snap.values if snap and snap.values and not snap.next else await self.graph.ainvoke(start, thread)
            await self.repo.commit(session, execution, self.worker, **result(state))
            await self._forget(thread)
        except asyncio.CancelledError:
            await asyncio.shield(self.repo.release(session["id"], self.worker))
            raise
        except LeaseLost:
            log.warning("check %s was taken over by another worker", execution["id"])
        except StaleRecord:
            await self._close(session, execution, "deferred", "Community evidence was added during this check. It will be repeated at the next scheduled time.")
            await self._forget(thread)
        except (Deferred, SearchNotConfigured) as e:
            await self._close(session, execution, "deferred", str(e))
            await self._forget(thread)
        except Exception as e:
            log.exception("check %s failed", execution["id"])
            error = "The check took too long and was stopped" if isinstance(e, TimeoutError) else (str(e) or type(e).__name__)[:400]
            await self._close(session, execution, "failed", error)
            await self._forget(thread)
        finally:
            lease.cancel()

    async def _forget(self, thread: dict) -> None:
        try:
            await self.graph.checkpointer.adelete_thread(thread["configurable"]["thread_id"])
        except Exception:
            log.exception("could not remove the checkpoints of a finished check")

    async def _close(self, session: dict, execution: dict, status: str, error: str) -> None:
        try:
            retry = 120 * 2 ** min(session["consecutive_failures"], 5) if status == "failed" else None
            n = await self.repo.finish(session, execution, self.worker, status, error=error, retry_in_s=retry)
        except LeaseLost:
            return
        if status == "failed" and n >= NOTIFY_AFTER:
            await self.repo.notify_failing(session, n, error)
        if status == "failed" and n >= PAUSE_AFTER:
            await self.repo.change_session(session, f"Paused after {n} failed checks in a row", level="error", status="paused",
                                           reason=f"Paused automatically after {n} failed checks. Last error: {error}")

    async def stop(self) -> None:
        if self.current and not self.current.done():
            self.current.cancel()
            await asyncio.gather(self.current, return_exceptions=True)
        await self.repo.retire(self.worker)
