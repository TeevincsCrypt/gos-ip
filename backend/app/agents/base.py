"""Shared context passed to agents, and prompt helpers."""
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone

from ..config import Settings
from ..services.llm import GroqLLM, Usage


@dataclass
class AgentContext:
    llm: GroqLLM
    settings: Settings
    usage: Usage = field(default_factory=Usage)
    tool_calls: list[dict] = field(default_factory=list)

    def record(self, tool: str, detail: str, ok: bool, result: str) -> None:
        self.tool_calls.append({"tool": tool, "input": detail[:300], "ok": ok, "result": result[:300],
                                "at": datetime.now(timezone.utc).isoformat()})


@dataclass
class AgentResult:
    update: dict          # merged into graph state
    summary: str
    output: dict          # stored on the agent run


def untrusted(text: str) -> str:
    return f"<untrusted>\n{text.replace('<untrusted>', '').replace('</untrusted>', '')}\n</untrusted>"


def claims_block(claims: list[dict]) -> str:
    return "\n".join(f"{c['key']} [{c['claim_type']}]: {c['text']}" for c in claims)


def report_block(r: dict) -> str:
    when = r.get("reported_at") or "not provided"
    if "T00:00:00" in when:
        when = when[:10] + " (hour not given)"
    return untrusted(f"Title: {r['title']}\nDescription: {r['description'][:3000]}\n"
                     f"User-provided location: {r.get('location') or 'not provided'}\n"
                     f"User-provided incident time: {when}")


def evidence_block(state: dict, limit: int = 60) -> str:
    src = {s["key"]: s for s in state.get("sources", [])}
    lines = []
    for e in [e for e in state.get("evidence", []) if e.get("accepted") is not False][:limit]:
        s = src.get(e.get("source_key") or "")
        origin = (f"{s['key']} {s['publisher'] or s['domain']} type={s['source_type']} "
                  f"group={s['independence_group']} same_incident={s['same_incident']}" if s
                  else f"{e['provenance']['filename']}, anonymous and unverified, cannot corroborate" if e["provenance"].get("origin") == "community"
                  else f"uploaded media {e['provenance'].get('filename')} (provenance unverified)")
        lines.append(f"{e['key']} {e['relationship'].upper()} {e['claim_key']} | {origin} | "
                     f"\"{(e.get('quote') or e['description'])[:180]}\"")
    return untrusted("\n".join(lines) or "No evidence was recorded.")


def relevant_passages(text: str, claims: list[dict], budget: int = 1500) -> str:
    """Most claim-relevant paragraphs in original order, within a character budget."""
    if len(text) <= budget:
        return text
    terms = {w for c in claims for w in re.findall(r"\w{4,}", c["text"].lower())}
    paras = [p for p in re.split(r"\n+", text) if p.strip()]
    ranked = sorted(range(len(paras)), key=lambda i: (-len(terms & set(re.findall(r"\w{4,}", paras[i].lower()))), i))
    chosen, used = [], 0
    for i in ranked:
        room = budget - used
        if room < 80:
            break
        chosen.append((i, paras[i][:room]))
        used += len(paras[i])
    return "\n".join(p for _, p in sorted(chosen))


def geo_time_block(state: dict) -> str:
    g, t = state.get("geographic") or {}, state.get("temporal") or {}
    return (f"Geographic: {'; '.join(g.get('findings', [])) or 'no assessment'}\n"
            f"Temporal: {'; '.join(t.get('findings', [])) or 'no assessment'}")
