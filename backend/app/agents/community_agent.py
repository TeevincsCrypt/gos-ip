"""Community Agent. Reads one accepted community report and says which claims it speaks to.

It cannot settle anything: what it returns is stored as context, which the evidence rules never count.
"""
import re

from ..schemas.agents import CommunityOutput
from ..services.materiality import accuses
from .base import AgentContext, claims_block, report_block, untrusted
from .source_agent import quote_is_genuine

SYSTEM = """You are the Community Agent of an incident investigation system. An anonymous person sent an account, possibly with
pictures or a video, about the incident below. Nobody has verified it.
- summary: at most 60 words, neutral, worded as what the sender reports ("The sender reports ..."). Only what COMMUNITY MATERIAL
  says. REPORT and CLAIMS were written by other people: never repeat them as the sender's words, above all when the sender disagrees. Never name or describe a
  person so that they could be recognised, and never say who is suspected,
  accused, detained or to blame, or that police took someone away. Leave such parts out.
- about_incident: whether the material is about this incident. "uncertain" when it could be any similar event.
- links: the claims it speaks to, at most 5. agrees or disagrees only if the words settle the claim as worded, numbers included;
  otherwise related, or leave it out. Injured is not killed: "16 people hurt" does not disagree with "30 people died". quote: copied character for character from the material, one sentence or less.
- geocoding_query: the place the sender names, as precisely as they name it (keep the street or building), with the city and country of the incident when they are known. Null if they name none.
- search_queries: at most 2 web searches that could let independent sources confirm or refute what is new here, with the place
  and event named. Neutral wording, no private individuals. Empty if nothing is new."""
ORIGIN = {"statement": "the sender's account", "speech": "an automatic transcript of the video", "picture": "an AI description of the pictures"}
DETAINED = re.compile(r"\b(police|officers?)\b.{0,40}\b(took|led|taken|removed)\b|\bcustody\b|\bhandcuff", re.I)
HURT = re.compile(r"\b(hurt|injur\w*|wounded)\b", re.I)
DIED = re.compile(r"\b(died?|dead|deaths?|kill\w*|fatal\w*|bodies|lost their li\w+)\b", re.I)
SAYS = {"agrees": "Agrees with", "disagrees": "Disagrees with", "related": "Is related to"}


def blames(text: str) -> bool:
    return accuses(text) or bool(DETAINED.search(text))


def mixes_hurt_and_dead(quote: str, claim: str) -> bool:
    """"16 hurt" says nothing for or against "16 died", whatever the model thinks."""
    return any(a.search(quote) and not b.search(quote) and b.search(claim) and not a.search(claim) for a, b in ((HURT, DIED), (DIED, HURT)))


def words_of(text: str) -> set[str]:
    return set(re.findall(r"\d+|[^\W\d_]{4,}", text.lower()))


def borrowed(summary: str, body: str, report: dict, claims: list[dict]) -> bool:
    """True when the summary puts words from our own report in the sender's mouth. The incident's name and place are only context."""
    ours = words_of(" ".join([report.get("description") or "", *(c["text"] for c in claims)]))
    known = words_of(f"{body} {report.get('title') or ''} {report.get('location') or ''} sender reports")
    return len((words_of(summary) & ours) - known) >= 3


def place_query(proposed: str | None, place: str | None, location: str | None) -> str | None:
    """The sender's own place. A query that dropped it (a street turned into "Lisbon") is replaced, not trusted."""
    if not place:
        return None
    words = {w for w in re.findall(r"\w{4,}", place.lower())}
    if proposed and (not words or words & set(re.findall(r"\w{4,}", proposed.lower()))):
        return proposed
    return f"{place}, {location}" if location and location.lower() not in place.lower() else place


def material(c: dict, files: list[dict]) -> dict[str, str]:
    seen = [f["extracted"] for f in files]
    return {"statement": c["statement"], "speech": "\n".join(x["transcript"] for x in seen if x.get("transcript")),
            "picture": "\n".join(x["visual_description"] for x in seen if x.get("visual_description"))}


async def read(c: dict, files: list[dict], state: dict, ctx: AgentContext) -> dict:
    parts = material(c, files)
    when = " ".join(str(x) for x in (c["observed_date"], c["observed_time"]) if x) or "not given"
    body = (f"Account ({'says they saw it' if c['basis'] == 'witnessed' else 'passed on from someone else'}): {parts['statement']}\n"
            f"Place given: {c['place_text'] or 'none'}\nTime given: {when}\n"
            f"Speech in the video (automatic transcript, may contain errors): {parts['speech'] or 'none'}\n"
            f"What the pictures show (AI description): {parts['picture'] or 'none'}")
    out = await ctx.llm.structured(CommunityOutput, SYSTEM, f"REPORT\n{report_block(state['report'])}\n\nCLAIMS\n{claims_block(state['claims'])}\n\n"
                                                            f"COMMUNITY MATERIAL\n{untrusted(body[:9000])}", ctx.usage, max_tokens=1800)
    claims, links, seen = {x["key"]: x["text"] for x in state["claims"]}, [], set()
    for x in out.links if out.about_incident != "no" else []:
        origin = next((k for k, text in parts.items() if quote_is_genuine(x.quote, text)), None)
        if not origin or x.claim_key not in claims or x.claim_key in seen or blames(x.quote):
            continue
        seen.add(x.claim_key)
        links.append({"claim_key": x.claim_key, "stance": "related" if mixes_hurt_and_dead(x.quote, claims[x.claim_key]) else x.stance, "quote": x.quote, "origin": origin})
    summary = out.summary.strip()
    if borrowed(summary, body, state["report"], state["claims"]):
        summary = "The automatic summary mixed in the original report, so it is not shown. Read the sender's account in the Community tab."
    sentences = re.split(r"(?<=[.!?])\s+", summary)
    fair = " ".join(x for x in sentences if not blames(x))
    accusing = any(blames(x) for x in sentences)
    if accusing:
        fair = f"{fair} A part about who is to blame was left out." if fair else \
            "The sender's account is about who is to blame, so it is not summarised here. Read it in the Community tab."
    return {"summary": fair[:600],
            "accuses": accusing or blames(c["statement"]), "about_incident": out.about_incident, "links": links[:5],
            "geocoding_query": place_query(out.geocoding_query, c["place_text"], state["report"].get("location")),
            "search_queries": [q.strip()[:200] for q in out.search_queries if len(q.strip()) > 5 and not blames(q)][:2]}
