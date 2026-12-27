# Architecture

```mermaid
flowchart LR
  B[Browser: Next.js on Vercel] -- Supabase token --> API[FastAPI on Railway]
  B -- sign in --> SA[Supabase Auth]
  API --> PG[(Supabase Postgres)]
  API --> ST[Supabase Storage]
  API --> Q[Groq]
  API --> SE[Tavily or Brave]
  API --> N[Nominatim]
```

## Execution

`orchestration/graph.py` defines the state machine and `orchestration/nodes.py` runs each stage. Every agent goes through one function, `execute`, which applies the time limit, up to three attempts with backoff, and records the run.

Agents never call each other. Each reads the shared state and returns a validated update.

**When something fails**

| Failure | What happens |
|---|---|
| Invalid model output | The error is sent back for correction, up to 4 calls. It is never accepted as is. |
| Per-minute rate limit | Waits for the time Groq gives. |
| Daily rate limit | Switches to the other text model and records which one was used. |
| Source, Geo-Temporal or Adversarial agent fails | The run continues, and the report lists what is missing. |
| Evidence, Verification or Synthesis agent fails | The run stops with its finished stages saved, and can be resumed. |
| Server stops mid-run | Runs send a heartbeat. A sweep resumes any run silent for 90 seconds from its last checkpoint. |

A run is claimed with one atomic update, so two servers cannot execute the same investigation. Row ids are derived from the investigation and record key, so replaying a stage does not duplicate records.

**Human review** is a LangGraph `interrupt`. The graph stays paused in the database until someone decides.

## Evidence rules

Each independent group of sources counts once, at its strongest weight: official 1.5, news 1.0, others 0.5. The weight is halved if the match to the incident is uncertain, and halved again if only a search excerpt was available. Pages published before the incident do not count.

| Status | Requires |
|---|---|
| Corroborated | 2 or more independent groups in support, total weight at least 1.5, none against |
| Partially corroborated | Support that falls short of the above, or outweighs opposition 2 to 1 |
| Conflicting | Evidence on both sides, unless one side has a weight of at least 1.5 and is 4 times heavier. That side then decides the status, and the dissenting source stays in the report |
| Contradicted | Evidence against and none in support, or outweighing it 2 to 1 |
| Unverified or insufficient | No adequate evidence either way |

**Confidence** starts from the difference between supporting and contradicting weight. It loses 0.5 for an open objection, 0.5 for a location claim whose stated places conflict, and 0.5 for a time claim whose stated times conflict. High is 2.5 or more, Moderate 1.5, Low 0.5. Conflicting claims are capped at Low and partial ones at Moderate. Overall confidence is the average level, rounded down.

## Security

- The API checks the Supabase token and ownership on every request. Row-level security also limits direct reads to the owner.
- Checkpoints live in a separate `langgraph` schema that Supabase's API does not expose.
- Retrieved text and reports are marked as untrusted in prompts. Agents have no tools that write outside the investigation.
- The page fetcher refuses private and internal addresses, including after redirects. It checks the address before connecting, so a hostile DNS server that changes its answer in between remains a residual risk.
- Upload types are detected from content. Files are private.
- `AUTH_MODE=dev` trusts a request header. Never deploy it.
