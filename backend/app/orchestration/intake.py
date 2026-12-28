"""Turns an accepted community report into a new version of the investigation.

Runs in the scheduler's worker. Each paid step is saved as it finishes, so after a restart the work goes on instead of starting over.
"""
import asyncio
import logging
import tempfile
from pathlib import Path

from ..agents import community_agent, synthesis_agent
from ..agents.base import AgentContext
from ..agents.source_agent import next_number
from ..config import Settings
from ..database.community_repo import CommunityRepo
from ..database.watch_repo import LeaseLost, StaleRecord, WatchRepo
from ..services import storage
from ..services.llm import LLMError
from ..tools import video
from ..tools.geocoding import GeocodingError, geocode
from ..tools.media_analysis import to_data_url
from .watch_graph import load_record

log = logging.getLogger(__name__)


def apply(state: dict, item: dict, files: list[dict], a: dict) -> tuple[dict, str, list[dict], dict]:
    """(new state, report text, new evidence, what changed). No verdict, place or time in the record is touched."""
    name = f"Community report {item['number']}"
    n = next_number(state["evidence"])
    links = a["links"] or [{"claim_key": state["claims"][0]["key"], "stance": "related", "quote": None, "origin": "statement"}]
    evidence = [{
        "key": f"E{n + i}", "claim_key": x["claim_key"], "source_key": None, "contribution_id": str(item["id"]), "evidence_type": "community_report",
        "relationship": "context", "quote": x["quote"], "created_by": "Community Agent", "accepted": True,
        "description": f"{community_agent.SAYS[x['stance']]} this claim, according to {community_agent.ORIGIN[x['origin']]}" if x["quote"] else a["summary"],
        "provenance": {"filename": name, "origin": "community", "stance": x["stance"], "quoted_from": x["origin"], "metadata_verified": False}}
        for i, x in enumerate(links)]
    entry = {"number": item["number"], "contribution_id": str(item["id"]), "summary": a["summary"], "basis": item["basis"], "about_incident": a["about_incident"],
             "place": item["place_text"], "observed": " ".join(str(x)[:10 if i == 0 else 5] for i, x in enumerate((item["observed_date"], item["observed_time"])) if x) or None,
             "photos": sum(f["kind"] == "image" for f in files), "videos": sum(f["kind"] == "video" for f in files),
             "links": [{k: x[k] for k in ("claim_key", "stance", "quote", "origin")} for x in a["links"]]}
    state = {**state, "evidence": [*state["evidence"], *evidence], "community": [*state.get("community", []), entry]}
    old = state["final_report"]
    claims = [{**c, "context": [*c["context"], *({"evidence_key": e["key"], "source_key": None, "quote": e["quote"], "description": e["description"], "title": name, "url": None}
                                                 for e in evidence if e["claim_key"] == c["key"])]} for c in old["claims"]]
    state["final_report"] = {**old, "claims": claims, "community": state["community"]}
    change = {"category": "COMMUNITY_REPORT", "statement": f"{name}: {a['summary']}", "claim_key": a["links"][0]["claim_key"] if a["links"] else None, "source_keys": [],
              "quote": None, "before": None, "after": None,
              "factors": ["sent anonymously and accepted by the investigation's owner", "not verified, and not counted for or against any claim",
                          *([] if a["about_incident"] == "yes" else ["it may not be about this incident"])]}
    return state, synthesis_agent.to_markdown(state["final_report"]), evidence, change


class Intake:
    def __init__(self, repo: CommunityRepo, watch: WatchRepo, llm, settings: Settings, main_graph):
        self.repo, self.watch, self.llm, self.settings, self.main_graph = repo, watch, llm, settings, main_graph

    async def _renew(self, cid, worker: str, task: asyncio.Task) -> None:
        while True:
            await asyncio.sleep(self.settings.watch_lease_s / 4)
            try:
                held = await self.repo.renew(cid, worker, self.settings.watch_lease_s)
            except Exception:
                log.exception("lease renewal failed")
                continue
            if not held:
                task.cancel()
                return

    async def run(self, item: dict, worker: str) -> None:
        lease = asyncio.create_task(self._renew(item["id"], worker, asyncio.current_task()))
        try:
            if item["attempts"] > self.settings.watch_max_attempts:
                raise RuntimeError("The server stopped several times while reading this report. Try again")
            async with asyncio.timeout(self.settings.watch_cycle_timeout_s):
                await self._process(item, worker)
        except asyncio.CancelledError:
            await asyncio.shield(self.repo.release(item["id"], worker))
            raise
        except LeaseLost:
            log.warning("community report %s was taken over by another worker", item["id"])
        except Exception as e:
            log.exception("community report %s failed", item["id"])
            await self.repo.fail(item["id"], worker, "Reading it took too long and was stopped" if isinstance(e, TimeoutError) else str(e) or type(e).__name__)
        finally:
            lease.cancel()

    async def _process(self, item: dict, worker: str) -> None:
        inv, ctx = str(item["investigation_id"]), AgentContext(self.llm, self.settings)
        files = await self.repo.files(item["id"])
        for f in files:
            await self._look(f, ctx)
        if not item["analysis"]:
            state, _ = await load_record(self.watch, self.main_graph, inv)
            a = await community_agent.read(item, files, state, ctx)
            place = None
            if a["geocoding_query"]:
                try:
                    place = await geocode(a["geocoding_query"], "live")
                    a["place_note"] = None if place else "The place could not be found on the map"
                except GeocodingError as e:
                    a["place_note"] = f"The place could not be looked up: {e}"
            await self.repo.save_analysis(item["id"], worker, a, place)
            item = {**item, "analysis": a}
        for _ in range(3):
            state, basis = await load_record(self.watch, self.main_graph, inv)
            new, markdown, evidence, change = apply(state, item, files, item["analysis"])
            try:
                await self.repo.commit(item, worker, basis=basis, state=new, markdown=markdown, evidence=evidence, change=change, queries=item["analysis"]["search_queries"])
                return
            except StaleRecord:
                continue  # a monitoring check finished in between: add this report to its result instead
        raise RuntimeError("The investigation kept changing while this report was added. Try again")

    async def _look(self, f: dict, ctx: AgentContext) -> None:
        """Describe the pictures and write down the speech. What cannot be read is recorded, not hidden."""
        x = f["extracted"]
        if "visual_description" not in x:
            try:
                picture = await storage.load(f["stills_path"] or f["storage_path"])
                x["visual_description"] = await self.llm.describe_image(to_data_url(picture), ctx.usage, stills=f["kind"] == "video")
                x.pop("picture_error", None)
            except (LLMError, storage.StorageError, OSError) as e:
                x["picture_error"] = str(e)[:200]
            await self.repo.save_extracted(f["id"], x)
        if f["kind"] == "video" and "transcript" not in x:
            try:
                with tempfile.TemporaryDirectory() as d:
                    path = Path(d) / "video"
                    path.write_bytes(await storage.load(f["storage_path"]))
                    flac = await video.sound(path, f["media_type"], Path(d))
                heard = await self.llm.transcribe(flac, ctx.usage) if flac else {"text": "", "language": None}
                x.update(transcript=heard["text"], language=heard["language"], has_sound=bool(flac))
                x.pop("sound_error", None)
            except (LLMError, storage.StorageError, video.VideoError, TimeoutError, OSError) as e:
                x["sound_error"] = str(e)[:200] or "the sound could not be read"
            await self.repo.save_extracted(f["id"], x)
