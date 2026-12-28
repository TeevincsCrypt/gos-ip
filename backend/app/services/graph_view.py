"""Builds the evidence graph from stored records."""


def build(inv: dict, f: dict) -> dict:
    nodes, edges = [], []

    def node(id_, kind, label, **data):
        nodes.append({"id": id_, "kind": kind, "label": label, "data": data})

    def edge(a, b, rel, label=""):
        edges.append({"id": f"{a}>{b}>{rel}>{len(edges)}", "source": a, "target": b, "relation": rel, "label": label})

    node("incident", "incident", inv["title"], status=inv["status"], confidence=inv["overall_confidence"])
    node("report", "report", "Submitted report", text=inv["description"], agent="User submission (unverified)")
    edge("report", "incident", "reports")
    f = {**f, "evidence": [e for e in f["evidence"] if e["accepted"]]}
    src = {s["id"]: s for s in f["sources"]}
    media = {m["id"]: m for m in f["media"]}
    claim_key = {c["id"]: c["claim_key"] for c in f["claims"]}

    for c in f["claims"]:
        k = c["claim_key"]
        node(k, "claim", c["claim_text"], status=c["status"], confidence=c["confidence"], explanation=c["explanation"],
             missing=c["missing_evidence"], factors=c["confidence_factors"], sensitive=c["sensitive"],
             claim_type=c["claim_type"], agent="Evidence Agent, assessed by Verification Agent")
        edge("incident", k, "claim")
        if not any(e["claim_id"] == c["id"] and e["relationship"] != "context" for e in f["evidence"]):
            node(f"missing-{k}", "missing", "No independent evidence found", missing=c["missing_evidence"], agent="Verification Agent")
            edge(k, f"missing-{k}", "missing")
    for s in f["sources"]:
        node(s["source_key"], "source", s["title"], url=s["url"], publisher=s["publisher"] or s["domain"],
             source_type=s["source_type"], retrieved_at=s["retrieved_at"], published_at=s["published_at"],
             group=s["independence_group"], dependency=s["dependency_reason"], page_retrieved=s["page_retrieved"],
             synthetic=s["synthetic"], agent="Source Agent")
        if s["dependency_reason"]:
            edge(s["source_key"], s["dependency_reason"].split()[-1], "duplicates", "not independent")
    for m in f["media"]:
        node(f"media-{m['id']}", "media", m["original_filename"], description=m["uploader_description"],
             content=m["extracted"].get("visual_description") or (m["extracted"].get("text") or "")[:400],
             provenance="Unverified upload", agent="Evidence Agent")
    for c in f.get("contributions", []):
        node(f"community-{c['id']}", "media", f"Community report {c['number']}", description=c["summary"],
             provenance="Anonymous, unverified, never counted as proof", agent="Community Agent")
    for e in f["evidence"]:
        if e.get("contribution_id"):
            edge(claim_key[e["claim_id"]], f"community-{e['contribution_id']}", e["relationship"], e["quote"] or e["description"])
            continue
        target = src[e["source_id"]]["source_key"] if e["source_id"] in src else f"media-{e['media_id']}"
        if e["media_id"] and e["media_id"] not in media:
            continue
        edge(claim_key[e["claim_id"]], target, e["relationship"], e["quote"] or e["description"])
    last = max((c["iteration"] for c in f["challenges"]), default=0)
    for i, ch in enumerate(c for c in f["challenges"] if c["iteration"] == last):
        node(f"challenge-{i}", "challenge", ch["challenge"], reasoning=ch["supporting_reasoning"], round=ch["iteration"] + 1,
             missing=[ch["missing_evidence"]] if ch["missing_evidence"] else [], recommendation=ch["recommendation"],
             agent="Adversarial Reviewer")
        edge(claim_key.get(ch["claim_id"], "incident"), f"challenge-{i}", "challenge")
    geo = ((f["report"] or {}).get("report_json") or {}).get("geographic") or {}
    loc = next((c["claim_key"] for c in f["claims"] if c["claim_type"] == "location"), "incident")
    for i, p in enumerate(geo.get("points", [])):
        node(f"place-{i}", "place", p["name"], detail=p["status"], precision=p["precision"], provider=p["provider"],
             agent="Geo-Temporal Agent")
        edge(loc, f"place-{i}", "place")
    return {"nodes": nodes, "edges": edges}
