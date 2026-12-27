"""Agent 1. Turns the report and uploads into separately checkable claims."""
from ..schemas.agents import EvidenceOutput
from ..services import storage
from ..services.llm import LLMError
from ..tools.media_analysis import to_data_url
from .base import AgentContext, AgentResult, report_block, untrusted

SYSTEM = """You are the Evidence Agent of an incident investigation system.
Break the submitted report into atomic factual claims that can each be checked on their own.
- Do not assume the report is true. Do not merge separate facts or add facts that are not stated.
- Return 3 to 7 claims about the incident, most important first, each a self-contained sentence.
- State the underlying assertion so it can be tested: "The explosion was caused by a bomb", not "People say it was a bomb".
  Record how the reporter knows it in basis instead.
- Make what happened, where, when, damage, casualties and cause separate claims whenever the report gives them.
  Keep the report's own qualifiers: "near X" stays "near X", "at least five" stays "at least five".
- Leave out statements about the reporter, such as where they stood or what they could see.
- basis: what the wording shows about how the reporter knows it. Rumour ("people say") is hearsay.
- sensitive is true for deaths or injuries, criminal cause or intent, or blame placed on a person or group.
- entities: never list private individuals.
- questions: at most 5 concrete questions outside sources could answer.
Uploads are supplementary; their origin and authenticity are unknown."""


async def run(state: dict, ctx: AgentContext) -> AgentResult:
    media = []
    for m in state.get("media", []):
        m = {**m, "extracted": dict(m["extracted"])}
        if m["kind"] == "image" and "visual_description" not in m["extracted"]:
            try:
                data = await storage.load(m["storage_path"])
                m["extracted"]["visual_description"] = await ctx.llm.describe_image(to_data_url(data), ctx.usage)
                ctx.record("image_description", m["filename"], True, m["extracted"]["visual_description"])
            except (LLMError, storage.StorageError, OSError) as e:
                m["extracted"]["analysis_error"] = str(e)[:200]
                ctx.record("image_description", m["filename"], False, str(e))
        media.append(m)

    parts = [report_block(state["report"])]
    for m in media:
        x = m["extracted"]
        body = x.get("text") or x.get("visual_description") or "content could not be analysed"
        parts.append(f"Upload {m['filename']} ({m['kind']}):\n" + untrusted(
            f"Uploader's description: {m.get('description') or 'none'}\nContent: {body[:1500]}"))
    out = await ctx.llm.structured(EvidenceOutput, SYSTEM, "\n\n".join(parts), ctx.usage, fast=True)
    if not out.claims:
        raise LLMError("no checkable claims were extracted")

    claims = [{"key": f"C{i}", **c.model_dump()} for i, c in enumerate(out.claims[:7], 1)]
    return AgentResult(
        update={"claims": claims, "media": media, "entities": [e.model_dump() for e in out.entities],
                "questions": out.questions[:5], "time_expressions": out.time_expressions,
                "location_expressions": out.location_expressions},
        summary=f"Extracted {len(claims)} claims, {sum(c['sensitive'] for c in claims)} sensitive; "
                f"inspected {len(media)} upload(s)",
        output=out.model_dump())
