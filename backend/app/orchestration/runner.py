"""Runs investigations in the background and resumes them from their last checkpoint."""
import asyncio
import logging
import os
from uuid import uuid4

from langgraph.types import Command

from ..config import Settings
from ..database.repo import Repo

log = logging.getLogger(__name__)


class Runner:
    def __init__(self, graph, repo: Repo, settings: Settings):
        self.graph, self.repo, self.settings = graph, repo, settings
        self.worker = f"{os.getpid()}-{uuid4().hex[:8]}"
        self.slots = asyncio.Semaphore(settings.max_concurrent_investigations)
        self.tasks: dict[str, asyncio.Task] = {}

    def submit(self, inv: str) -> None:
        if inv not in self.tasks:
            t = asyncio.create_task(self._run(inv))
            self.tasks[inv] = t
            t.add_done_callback(lambda _: self.tasks.pop(inv, None))

    @staticmethod
    def _config(inv: str) -> dict:
        return {"configurable": {"thread_id": inv}, "recursion_limit": 40}

    async def _beat(self, inv: str) -> None:
        while True:
            await asyncio.sleep(self.settings.heartbeat_stale_s / 4)
            try:
                await self.repo.heartbeat(inv, self.worker)
            except Exception:
                log.exception("heartbeat failed for %s", inv)

    async def _run(self, inv: str) -> None:
        async with self.slots:
            if not await self.repo.claim_run(inv, self.worker, self.settings.heartbeat_stale_s):
                return
            beat = asyncio.create_task(self._beat(inv))
            try:
                snap = await self.graph.aget_state(self._config(inv))
                if snap.next:  # unfinished work is checkpointed
                    await self.repo.interrupt_open_runs(inv)
                    await self.repo.add_event(inv, "resumed", f"Resumed from checkpoint at {snap.next[0]}")
                    graph_input = None
                else:
                    graph_input = await self._initial(inv)
                await self.graph.ainvoke(graph_input, self._config(inv))
                await self.repo.update_investigation(inv, status="awaiting_review", current_stage="HUMAN_REVIEW")
                await self.repo.add_event(inv, "report_ready", "Report ready for human review")
            except asyncio.CancelledError:
                raise  # shutdown: stays 'running' and is picked up once the heartbeat goes stale
            except Exception as e:
                log.exception("investigation %s stopped", inv)
                await self.repo.update_investigation(inv, status="failed", error_message=str(e)[:500])
                await self.repo.add_event(inv, "failed", "Investigation stopped. Completed stages are saved and it can be resumed.")
            finally:
                beat.cancel()

    async def _initial(self, inv: str) -> dict:
        r = await self.repo.get_investigation(inv)
        return {"investigation_id": inv, "user_id": str(r["user_id"]), "report": {
            "title": r["title"], "description": r["description"], "category": r["category"],
            "location": r["reported_location"], "latitude": r["reported_latitude"], "longitude": r["reported_longitude"],
            "reported_at": r["reported_at"].isoformat() if r["reported_at"] else None, "data_mode": r["data_mode"]}}

    async def review(self, inv: str, decision: str, notes: str) -> None:
        """Deliver the human decision to the paused graph."""
        if (await self.graph.aget_state(self._config(inv))).next:  # already delivered if a previous attempt got this far
            await self.graph.ainvoke(Command(resume={"decision": decision, "notes": notes}), self._config(inv))

    async def recover_loop(self) -> None:
        """Pick up queued runs and runs whose worker disappeared."""
        while True:
            try:
                for inv in await self.repo.abandoned(self.settings.heartbeat_stale_s):
                    self.submit(inv)
            except Exception:
                log.exception("recovery sweep failed")
            await asyncio.sleep(30)

    async def stop(self) -> None:
        tasks = list(self.tasks.values())
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
