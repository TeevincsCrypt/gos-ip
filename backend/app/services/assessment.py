"""Deterministic evidence rules.

The model proposes a status; these rules decide what the recorded evidence permits. Confidence is an
internal heuristic computed here, never by the model, and is not a probability.
"""
from datetime import datetime

WEIGHTS = {"official": 1.5, "news": 1.0, "community": 0.5, "social": 0.5, "other": 0.5}
LOPSIDED = 4  # one side is this many times heavier
RANK = {"INSUFFICIENT": 0, "LOW": 1, "MODERATE": 2, "HIGH": 3}
CERTAINTY = {"CORROBORATED": 3, "CONTRADICTED": 3, "PARTIALLY_CORROBORATED": 2, "CONFLICTING": 1,
             "UNVERIFIED": 0, "INSUFFICIENT_EVIDENCE": 0}


def _predates(source: dict, reported_at: str | None) -> bool:
    if not reported_at or not source.get("published_at"):
        return False
    try:
        pub = datetime.fromisoformat(source["published_at"].replace("Z", "+00:00"))
        rep = datetime.fromisoformat(reported_at.replace("Z", "+00:00"))
        return (rep.date() - pub.date()).days > 1
    except ValueError:
        return False


def tally(claim_key: str, evidence: list[dict], sources: list[dict], reported_at: str | None = None) -> dict:
    """Best weight per independent group, for and against. Uploaded media never counts as corroboration."""
    by_key = {s["key"]: s for s in sources}
    out: dict[str, dict[str, float]] = {"supports": {}, "contradicts": {}}
    for e in evidence:
        s = by_key.get(e.get("source_key") or "")
        if e.get("accepted") is False or e["claim_key"] != claim_key or e["relationship"] not in out or not s:
            continue
        if s.get("same_incident") == "no" or _predates(s, reported_at):
            continue
        w = WEIGHTS.get(s.get("source_type", "other"), 0.5)
        if s.get("same_incident") != "yes":
            w *= 0.5
        if not s.get("page_retrieved"):
            w *= 0.5
        side = out[e["relationship"]]
        g = s.get("independence_group") or s["key"]
        side[g] = max(side.get(g, 0), w)
    return out


def permitted_status(proposed: str, t: dict) -> tuple[str, str | None]:
    """Clamp the proposed status to what the evidence permits. Returns (status, reason if changed)."""
    s, c = len(t["supports"]), len(t["contradicts"])
    ws, wc = sum(t["supports"].values()), sum(t["contradicts"].values())
    if not s and not c:
        if proposed in ("UNVERIFIED", "INSUFFICIENT_EVIDENCE"):
            return proposed, None
        return "UNVERIFIED", "no independent evidence was recorded for or against this claim"
    if s and c:
        # One side may only prevail when it clearly outweighs the other.
        if proposed == "CONTRADICTED" and wc >= 2 * ws:
            return proposed, None
        if proposed == "PARTIALLY_CORROBORATED" and ws >= 2 * wc:
            return proposed, None
        # A weak dissenting source stays on record, but does not cancel out much stronger evidence.
        if wc >= LOPSIDED * ws and wc >= 1.5:
            return "CONTRADICTED", "the evidence against this claim far outweighs the evidence for it"
        if ws >= LOPSIDED * wc and ws >= 1.5:
            return "PARTIALLY_CORROBORATED", "the evidence for this claim far outweighs the evidence against it"
        return "CONFLICTING", None if proposed == "CONFLICTING" else "sources both support and contradict this claim"
    if c:
        if proposed in ("UNVERIFIED", "INSUFFICIENT_EVIDENCE") and wc >= 1.5:
            return "CONTRADICTED", "an official source or several independent sources contradict this claim"
        if proposed in ("CONTRADICTED", "UNVERIFIED", "INSUFFICIENT_EVIDENCE"):
            return proposed, None
        return "CONTRADICTED", "the only recorded evidence contradicts this claim"
    if proposed == "CORROBORATED" and (s < 2 or ws < 1.5):
        return "PARTIALLY_CORROBORATED", "corroboration needs at least two independent source groups of adequate quality"
    if proposed in ("CONTRADICTED", "CONFLICTING"):
        return "PARTIALLY_CORROBORATED", "no contradicting evidence was recorded"
    if proposed in ("UNVERIFIED", "INSUFFICIENT_EVIDENCE") and ws >= 1:
        return "PARTIALLY_CORROBORATED", "supporting evidence of adequate quality is on record"
    return proposed, None


def after_objection(status: str, recommended: str | None, t: dict) -> str:
    """The reviewer may lower certainty, but an objection alone cannot erase evidence that is on record."""
    if not recommended or CERTAINTY[recommended] >= CERTAINTY[status]:
        return status
    if status == "CORROBORATED":
        return "PARTIALLY_CORROBORATED"
    if max(sum(t["supports"].values()), sum(t["contradicts"].values())) >= 1:
        return status  # stands, and the open objection costs confidence instead
    return recommended


def confidence(claim: dict, status: str, t: dict, *, open_challenge: bool, geo_conflict: bool,
               time_conflict: bool) -> tuple[str, list[str]]:
    ws, wc = sum(t["supports"].values()), sum(t["contradicts"].values())
    factors = [f"Supporting weight {ws:g} from {len(t['supports'])} independent group(s)",
               f"Contradicting weight {wc:g} from {len(t['contradicts'])} independent group(s)"]
    if status in ("UNVERIFIED", "INSUFFICIENT_EVIDENCE"):
        return "INSUFFICIENT", factors + ["Evidence does not settle this claim either way"]
    score = abs(ws - wc)
    if open_challenge:
        score -= 0.5
        factors.append("-0.5: unresolved objection from the Adversarial Reviewer")
    if geo_conflict and claim["claim_type"] == "location":
        score -= 0.5
        factors.append("-0.5: sources place the incident in conflicting locations")
    if time_conflict and claim["claim_type"] == "time":
        score -= 0.5
        factors.append("-0.5: reported times conflict")
    level = "HIGH" if score >= 2.5 else "MODERATE" if score >= 1.5 else "LOW" if score >= 0.5 else "INSUFFICIENT"
    if status == "CONFLICTING" and RANK[level] > 1:
        level = "LOW"
        factors.append("Capped at LOW: evidence is conflicting")
    if status == "PARTIALLY_CORROBORATED" and level == "HIGH":
        level = "MODERATE"
        factors.append("Capped at MODERATE: the claim is only partly supported")
    factors.append(f"Heuristic score {score:g} (HIGH >= 2.5, MODERATE >= 1.5, LOW >= 0.5)")
    return level, factors


def overall(levels: list[str]) -> str:
    """Floor of the average claim level, so weak claims pull the investigation down."""
    if not levels:
        return "INSUFFICIENT"
    return {v: k for k, v in RANK.items()}[sum(RANK[x] for x in levels) // len(levels)]
