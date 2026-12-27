# GOS-IP: Global Open-Source Situational Intelligence Platform

*From fragmented reports to evidence-backed intelligence.*

GOS-IP takes a public incident report and investigates it. Six AI agents split it into claims, search for independent sources, compare places and times, weigh the evidence, attack their own conclusions, and write an assessment. Every claim keeps its evidence trail, and a person approves or rejects the result.

Built for the Zyrelyx Global AI Hackathon 2026.

**Live app: [gos-ip.vercel.app](https://gos-ip.vercel.app).** Choose **Continue as guest**, then **Run the demo investigation**. The app shares a daily AI allowance of about 14 investigations; if it is used up, the app says so and you can resume the run later.

![The GOS-IP home page: a misty harbour town under the headline](docs/screenshots/landing.png)

![Report on the 2025 Lisbon funicular crash, with corroborated claims and their quoted sources](docs/screenshots/report.png)

| Agent activity | Evidence graph |
|---|---|
| ![Each agent's result, time, model and token use, beside the sources found](docs/screenshots/activity.png) | ![Claims linked to the sources that support or contradict them](docs/screenshots/evidence-graph.png) |

The report, activity and graph screenshots show a real investigation on the live app. The report wrongly said that more than thirty people died, and the agents contradicted it from news coverage.

## What is different

- **The model proposes, rules decide.** An agent suggests a status for each claim. Fixed rules in [`assessment.py`](backend/app/services/assessment.py) check it against the recorded evidence, and can overrule it in either direction.
- **Quotes are verified.** A quote counts only if its text is found in the retrieved source. Others are discarded and counted.
- **Copies count once.** Syndicated text, shared origins, links and same-publisher pages are grouped before anything is called corroborated.
- **An agent argues the other side.** The Adversarial Reviewer can object, lower certainty and order more searches. It cannot raise certainty, or erase evidence that is on record.
- **Runs survive failure.** LangGraph checkpoints to Postgres after every stage. A stopped run resumes without repeating finished stages.

## How it works

```mermaid
flowchart TD
  R[Report submitted] --> E[Evidence Agent] --> S[Source Agent] --> G[Geo-Temporal Agent] --> V[Verification Agent] --> A[Adversarial Reviewer]
  A -- asks for more, within the limit --> X[Source Agent: targeted search] --> G
  A -- otherwise --> F[Final rules check] --> Y[Synthesis Agent] --> H{{Human review}}
```

More detail: [architecture](docs/architecture.md), [agents](docs/agent-workflows.md), [demo scenario and video script](docs/demo-scenario.md), [deployment](docs/deployment.md).

| Part | Technology |
|---|---|
| Frontend | Next.js, TypeScript, Tailwind CSS, React Flow, MapLibre |
| Backend | FastAPI, LangGraph, Pydantic |
| Models | Groq: `openai/gpt-oss-120b` (source mapping, verification, review, synthesis), `openai/gpt-oss-20b` (claims, search planning, places and times), `qwen/qwen3.8-27b` (image description) |
| Data | Supabase Postgres, Auth and Storage |
| Search and geocoding | Tavily or Brave; OpenStreetMap Nominatim |

## Run it locally

Needs Python 3.13, Node 22, Postgres 16 and a Groq API key.

```bash
createdb gosip
psql gosip -f backend/scripts/local_auth_shim.sql -f supabase/migrations/20261227000001_init.sql
cp .env.example .env
```

In `.env`, set `GROQ_API_KEY`, `DATABASE_URL` and `AUTH_MODE=dev`. In `frontend/.env.local`, set `NEXT_PUBLIC_DEV_AUTH=1`.

```bash
cd backend && python -m venv .venv && .venv/bin/pip install -r requirements.txt && .venv/bin/uvicorn app.main:app
```

```bash
cd frontend && npm install && npm run dev
```

Open http://localhost:3000 and choose **Run the demo investigation**. The demo uses fictional sources and needs no search key. Without `SEARCH_API_KEY`, live investigations still run, but they say that no search was done and leave claims unverified.

## Tests

```bash
cd backend && TEST_DATABASE_URL=postgresql://localhost/gosip_test .venv/bin/pytest
```

```bash
cd frontend && npm test && npm run lint && npm run build
```

The backend tests use a real Postgres database, prepared like the one above. Only the model is replaced, by a scripted stand-in.

## Limitations

- Confidence is an internal rating with a published formula. It is not a probability.
- Copy detection compares text, publishers, credited origins and links. A rewritten story that credits nobody can still look independent.
- Uploads are described, never authenticated, and never count as corroboration. Video is not supported.
- Paywalled pages and pages built with JavaScript may yield only a search excerpt, which counts for half.
- Groq's free tier allows about 14 investigations a day. A run waits when it reaches the per-minute limit.

## Origin

GOS-IP existed as a concept before the hackathon. This repository held only a title when work began, and all the code here was written during the event with AI assistance (Claude Code). Libraries are listed in `backend/requirements.txt` and `frontend/package.json`.
