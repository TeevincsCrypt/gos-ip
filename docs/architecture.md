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

## Watchtower

```mermaid
flowchart LR
  T[Scheduler tick, every 10 s] --> C{Session due, or a check left unfinished?}
  C -- claim with a lease --> L[Load record] --> S[Search and re-read known pages]
  S -- nothing new --> X[Commit]
  S --> M[Source Agent] -- none about this incident --> X
  M --> G[Geo-Temporal Agent] --> D[Watch Agent] --> V[Verification Agent and rules]
  V -- no material change --> X
  V --> Y[Synthesis Agent] --> X
```

**Scheduling.** `orchestration/scheduler.py` reads what is due from `monitoring_sessions`. Railway runs one replica that never sleeps, so the loop runs inside the API and needs no second service. `python -m app.worker` runs the same loop on its own, and several can run together.

| Requirement | How |
|---|---|
| Survives restarts | No schedule is held in memory. An execution whose lease ran out is claimed again and continues from its LangGraph checkpoint, at most 3 times |
| No duplicate runs | `for update skip locked` and a 2-minute lease, renewed while working. The lease is checked again inside the commit, and one execution can exist per scheduled time |
| All or nothing | Sources, claims, places, version, findings, notifications and the next run are written in one transaction |
| Failures | Recorded, retried after 2, 4, 8... minutes, announced after 3 in a row, paused after 10 |
| Downtime | Missed checks become one late check, recorded as late |
| Limits | An interval is offered only if its searches fit in the daily allowance. When an allowance runs out, the check is recorded as postponed |

**Materiality** is decided in `services/materiality.py`. A claim changes only when a new independent group of sources bears on it. A proposed fact needs a genuine quote, a page about this incident, and words or numbers not already on record. It is material if an official or news source states it and it is major. A fact published before the last version is new information, not a development.

**Versions.** `investigation_versions` holds every report. A trigger blocks edits to everything except the review.

## Community evidence

```mermaid
flowchart LR
  P[Anyone with the link] --> C[Check and clean files] --> W[(Waiting)]
  W -- owner declines --> D[Files deleted]
  W -- owner accepts --> R[Describe pictures, transcribe speech] --> A[Community Agent] --> V[New version, map place]
  A -. searches to run .-> T[Watchtower]
```

- **The public form** is behind a 256-bit random link that the owner can close or replace. It is the only part of the API that works without signing in, and it returns only the title and note.
- **Files** are recognised by content, not by name. Photos are redrawn from their pixels. Videos are copied without metadata or extra tracks by `ffmpeg`, in a separate process with a time limit and a forced input format, so a playlist disguised as a video cannot make it open other files. Only the cleaned copy is stored.
- **Accepted reports** are read by the scheduler's worker, one at a time, under a lease. Each AI result is saved when it arrives, so a restart does not repeat it.
- **The new version** differs from the last only by the added report. Ratings, places and times stay as reviewed, so the earlier review carries over, and the history says so. An unreviewed Watchtower update must be reviewed first.
- **Two writers** cannot overwrite each other. Both compare a fingerprint of the record before saving. A community report is then added to the newer record, and a monitoring check is postponed and repeated.
- **On the map**, community places are a separate layer. They cannot become an investigation's main place or put it in conflict.

## Geography

Coordinates come only from the person reporting or from Nominatim, never from a model. Each place stores its wording, normalized name, precision, radius, geocoder, time, sources and the versions in which it was current. Two places conflict when the gap between their areas is over 1.5 km, so a bridge does not conflict with its own city. The best supported place is marked, and the others stay visible.

PostGIS is available on Supabase but not enabled. A user has at most a few hundred places, all loaded at once, so plain columns with range checks are enough.

Event time, publication time and submission time are separate filters. Event time comes from the sources, else from the report, and is never replaced by a publication date.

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
- The operator can make one approved investigation readable without an account, by setting `EXAMPLE_INVESTIGATION_ID`. The public sees only the last version that a person approved, so a new Watchtower update stays private until it is reviewed. The owner, community link and Watchtower settings are never shown.
- Checkpoints live in a separate `langgraph` schema that Supabase's API does not expose.
- Retrieved text and reports are marked as untrusted in prompts. Agents have no tools that write outside the investigation.
- The page fetcher refuses private and internal addresses, including after redirects. It checks the address before connecting, so a hostile DNS server that changes its answer in between remains a residual risk.
- Community submissions are limited to 40 MB, 10 a day per sender and 50 waiting per link. The text is treated as untrusted in prompts, like web pages.
- Upload types are detected from content. Files are private.
- `AUTH_MODE=dev` trusts a request header. Never deploy it.
