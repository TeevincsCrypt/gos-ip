"""The public example: exactly what a person last approved, and nothing newer.

Watchtower keeps adding to an investigation. Until its owner approves an update, the public must not see any of it, so the
view is rebuilt from the last approved version, which holds a complete report.
"""

from . import geography

HIDDEN = ("user_id", "worker_id", "heartbeat_at")


def approved(versions: list[dict]) -> dict | None:
    return max((v for v in versions if v["review_decision"] == "approved"), key=lambda v: v["version"], default=None)


def event_time(r: dict) -> dict:
    return dict(zip(("event_at_local", "event_basis", "event_has_hour"),
                    geography.event_time(r.get("temporal"), r["original_report"].get("reported_at")), strict=True))


def investigation(row: dict, v: dict) -> dict:
    return {**{k: x for k, x in row.items() if k not in (*HIDDEN, "updated_at")}, **event_time(v["report_json"]), "current_version": v["version"], "monitoring": None,
            "update_pending": False, "overall_confidence": v["report_json"]["overall_confidence"], "review_notes": v["review_notes"]}


def findings(f: dict, v: dict) -> dict:
    r = v["report_json"]
    said = {c["key"]: c for c in r["claims"]}
    used = {e["evidence_key"] for c in r["claims"] for side in ("supporting", "contradicting", "context") for e in c[side]}
    held = {s["key"] for s in r["sources"]}
    heard = {c["number"] for c in r.get("community") or []}
    return {
        "claims": [{**c, **{k: said[c["claim_key"]][k] for k in ("status", "confidence", "explanation", "missing_evidence", "confidence_factors")}}
                   for c in f["claims"] if c["claim_key"] in said],
        "sources": [s for s in f["sources"] if s["source_key"] in held],
        "evidence": [{**e, "accepted": True} for e in f["evidence"] if e["evidence_key"] in used],
        "challenges": [c for c in f["challenges"] if c["created_at"] <= v["created_at"]],
        "media": [{k: x for k, x in m.items() if k != "storage_path"} for m in f["media"]],
        "contributions": [c for c in f["contributions"] if c["number"] in heard],
        "report": {"report_json": r, "report_markdown": v["report_markdown"], "created_at": v["created_at"]},
        "versions": [x for x in f["versions"] if x["version"] <= v["version"] and x["review_decision"] == "approved"]}


def live(data: dict, v: dict) -> dict:
    held = {s["key"] for s in v["report_json"]["sources"]}
    return {"runs": [r for r in data["runs"] if r["started_at"] <= v["created_at"]],
            "events": [e for e in data["events"] if e["created_at"] <= v["reviewed_at"]],
            "sources": [s for s in data["sources"] if s["source_key"] in held]}


def on_map(m: dict, inv: dict, v: dict) -> dict:
    r, n = v["report_json"], v["version"]
    group = {s["key"]: s["independence_group"] for s in r["sources"]}

    def groups(side: str) -> int:
        return len({group[e["source_key"]] for c in r["claims"] for e in c[side] if e["source_key"] in group})
    incident = {**event_time(r), "updated_at": v["reviewed_at"], "summary": r["overview"], "overall_confidence": r["overall_confidence"], "current_version": n, "update_pending": False, "monitoring": None,
                "last_check": None, "supporting_sources": groups("supporting"), "contradicting_sources": groups("contradicting"),
                "community_reports": len(r.get("community") or [])}
    places = [{**x, "last_version": None if x["last_version"] is None or x["last_version"] >= n else x["last_version"]}
              for x in m["locations"] if x["investigation_id"] == inv["id"] and x["first_version"] is not None and x["first_version"] <= n]
    return {"incidents": [{**i, **incident} for i in m["incidents"] if i["id"] == inv["id"]], "locations": places,
            "sources": [s for s in m["sources"] if s["investigation_id"] == inv["id"] and s["source_key"] in group], "links": [], "synthetic": 0}
