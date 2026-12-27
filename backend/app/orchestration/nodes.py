"""Graph nodes. `execute` gives every agent the same limits, retries, recording and failure policy."""
import asyncio

from langgraph.types import interrupt

from ..agents import (adversarial_agent, evidence_agent, geo_temporal_agent, source_agent, synthesis_agent,
                      verification_agent)
from ..agents.base import AgentContext
from ..agents.verification_agent import assess
from ..config import Settings
from ..database.repo import Repo
from ..services.assessment import after_objection, overall, tally
from ..services.llm import GroqLLM, LLMError
from ..tools.search import SearchNotConfigured
from .state import InvestigationState


class StageFailed(Exception):
    """A required stage failed. State up to the previous stage stays checkpointed, so the run can resume."""


class Nodes:
    def __init__(self, repo: Repo, llm: GroqLLM, settings: Settings):
        self.repo, self.llm, self.settings = repo, llm, settings

    async def _stage(self, state: InvestigationState, stage: str) -> str:
        inv = state["investigation_id"]
        await self.repo.update_investigation(inv, current_stage=stage)
        await self.repo.add_event(inv, "stage", stage.replace("_", " ").capitalize(), stage=stage)
        return inv

    async def execute(self, state: InvestigationState, stage: str, name: str, agent, input_summary: str, *,
                      required: bool, fallback: dict | None = None) -> dict:
        inv = await self._stage(state, stage)
        run_id = await self.repo.start_run(inv, name, stage, state.get("iteration", 0), input_summary)
        ctx = AgentContext(self.llm, self.settings)

        async def on_wait(text: str) -> None:
            await self.repo.add_event(inv, "rate_limit_wait", f"{name}: {text}", agent=name)
        ctx.usage.on_wait = on_wait
        error, attempts = "", 0

        def stats() -> dict:
            return {"models": ctx.usage.models, "tool_calls": ctx.tool_calls, "prompt_tokens": ctx.usage.prompt_tokens,
                    "completion_tokens": ctx.usage.completion_tokens, "retry_count": attempts - 1}

        for attempts in range(1, self.settings.agent_max_attempts + 1):
            try:
                result = await asyncio.wait_for(agent(state, ctx), self.settings.agent_timeout_s)
                await self.repo.finish_run(run_id, "succeeded", output_summary=result.summary, output=result.output, **stats())
                await self.repo.add_event(inv, "agent_completed", f"{name}: {result.summary}", agent=name)
                counts = {**state.get("retry_counts", {})}
                counts[stage] = counts.get(stage, 0) + attempts - 1
                return {**result.update, "retry_counts": counts}
            except asyncio.TimeoutError:
                error = f"timed out after {self.settings.agent_timeout_s}s"
            except SearchNotConfigured as e:
                error = str(e)
                break
            except LLMError as e:
                error = str(e)
                if "not configured" in error or "API key" in error or "retry in about" in error:
                    break
            except Exception as e:  # any tool or data fault must be recorded, not lost
                error = f"{type(e).__name__}: {e}"[:500]
            if attempts < self.settings.agent_max_attempts:
                await self.repo.add_event(inv, "agent_retry", f"{name} attempt {attempts} failed: {error}", agent=name)
                await asyncio.sleep(self.settings.retry_backoff_s * 2 ** (attempts - 1))

        await self.repo.finish_run(run_id, "failed", error=error, **stats())
        await self.repo.add_event(inv, "agent_failed", f"{name} failed: {error}", agent=name, required=required)
        if required:
            raise StageFailed(f"{name}: {error}")
        return {**(fallback or {}), "degraded": [*state.get("degraded", []), f"{name} ({stage.lower()}) did not complete: {error}"]}

    # --- stages
    async def intake(self, state: InvestigationState) -> dict:
        inv = await self._stage(state, "INTAKE")
        media = [{"id": str(m["id"]), "kind": m["media_type"].split("/")[0].replace("application", "document").replace("text", "document"),
                  "filename": m["original_filename"], "storage_path": m["storage_path"],
                  "description": m["uploader_description"], "extracted": m["extracted"]}
                 for m in await self.repo.list_media(inv)]
        return {"media": media, "sources": [], "evidence": [], "challenges": [], "degraded": [], "iteration": 0,
                "followup_queries": [], "searched_queries": [], "retry_counts": {}}

    async def evidence_extraction(self, state: InvestigationState) -> dict:
        up = await self.execute(state, "EVIDENCE_EXTRACTION", "Evidence Agent", evidence_agent.run,
                                f"Report and {len(state['media'])} upload(s)", required=True)
        inv = state["investigation_id"]
        await self.repo.replace_claims(inv, up["claims"])
        for m in up["media"]:
            await self.repo.set_media_extracted(m["id"], m["extracted"])
        return up

    async def _sources(self, state: InvestigationState, stage: str, summary: str, fallback: dict) -> dict:
        up = await self.execute(state, stage, "Source Agent", source_agent.run, summary, required=False, fallback=fallback)
        inv = state["investigation_id"]
        if up.get("sources"):
            await self.repo.save_sources(inv, up["sources"])
        if up.get("evidence"):
            await self.repo.save_evidence(inv, up["evidence"])
        return up

    async def source_retrieval(self, state: InvestigationState) -> dict:
        return await self._sources(state, "SOURCE_RETRIEVAL", f"{len(state['claims'])} claims",
                                   {"sources": [], "evidence": source_agent.media_evidence(state)})

    async def additional_investigation(self, state: InvestigationState) -> dict:
        nxt = {**state, "iteration": state.get("iteration", 0) + 1}
        up = await self._sources(nxt, "ADDITIONAL_INVESTIGATION", "Reviewer queries: " + "; ".join(state["followup_queries"]),
                                 {"followup_queries": []})
        return {**up, "iteration": nxt["iteration"]}

    async def geo_temporal_analysis(self, state: InvestigationState) -> dict:
        return await self.execute(state, "GEO_TEMPORAL_ANALYSIS", "Geo-Temporal Agent", geo_temporal_agent.run,
                                  f"Report and {len(state['sources'])} source(s)", required=False,
                                  fallback={"geographic": state.get("geographic", {}), "temporal": state.get("temporal", {})})

    async def verification(self, state: InvestigationState) -> dict:
        up = await self.execute(state, "VERIFICATION", "Verification Agent", verification_agent.run,
                                f"{len(state['claims'])} claims, {len(state['evidence'])} evidence records", required=True)
        await self.repo.save_verdicts(state["investigation_id"], up["verdicts"])
        await self.repo.set_evidence_accepted(state["investigation_id"], up["evidence"])
        return up

    async def adversarial_review(self, state: InvestigationState) -> dict:
        up = await self.execute(state, "ADVERSARIAL_REVIEW", "Adversarial Reviewer", adversarial_agent.run,
                                f"{len(state['verdicts'])} preliminary findings", required=False,
                                fallback={"followup_queries": [], "challenges": [], "alternatives": [],
                                          "review_summary": "The adversarial review did not complete for this pass."})
        await self.repo.save_challenges(state["investigation_id"], state.get("iteration", 0), up["challenges"])
        return up

    async def final_verification(self, state: InvestigationState) -> dict:
        """Rule-based. The reviewer's last objections may lower certainty, never raise it or erase evidence."""
        inv = await self._stage(state, "FINAL_VERIFICATION")
        proposals = {k: dict(v) for k, v in state["verdicts"].items()}
        changed = []
        for c in state["challenges"]:
            rec, cur = c["recommended_status"], proposals[c["claim_key"]]
            t = tally(c["claim_key"], state["evidence"], state["sources"], state["report"].get("reported_at"))
            revised = after_objection(cur["status"], rec, t) if c["should_revise"] else cur["status"]
            if revised != cur["status"]:
                cur["status"] = revised
                cur["explanation"] += f" Lowered after adversarial review: {c['challenge']}"
                changed.append(c["claim_key"])
        verdicts = assess(state, proposals)
        await self.repo.save_verdicts(inv, verdicts)
        level = overall([v["confidence"] for v in verdicts.values()])
        await self.repo.update_investigation(inv, overall_confidence=level)
        await self.repo.add_event(inv, "rules", "Evidence rules applied"
                                  + (f"; {', '.join(changed)} lowered after review" if changed else "; no status lowered"))
        return {"verdicts": verdicts}

    async def synthesis(self, state: InvestigationState) -> dict:
        up = await self.execute(state, "SYNTHESIS", "Synthesis Agent", synthesis_agent.run,
                                "Complete investigation state", required=True)
        await self.repo.save_report(state["investigation_id"], up["final_report"],
                                    synthesis_agent.to_markdown(up["final_report"]))
        return up

    async def report_ready(self, state: InvestigationState) -> dict:
        await self._stage(state, "REPORT_READY")
        return {}

    async def human_review(self, state: InvestigationState) -> dict:
        """Pauses the graph until an authorized person decides."""
        decision = interrupt({"reason": "Report requires human review"})
        inv = await self._stage(state, "HUMAN_REVIEW")
        await self.repo.add_event(inv, "human_review", f"Report {decision['decision']} by the reviewer")
        return {"review_decision": decision}
