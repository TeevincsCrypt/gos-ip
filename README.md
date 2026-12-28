# GOS-IP: Global Open-Source Situational Intelligence Platform

*From fragmented reports to evidence-backed intelligence.*

GOS-IP takes a public incident report and investigates it. Six AI agents split it into claims, search for independent sources, compare places and times, weigh the evidence, attack their own conclusions, and write an assessment. Every claim keeps its evidence trail, and a person approves or rejects the result.

Three capabilities build on the approved report. **Watchtower** keeps following the incident from the server and reports what changes. **Geospatial intelligence** maps where sources say it happened, how precisely, and where they disagree. When Watchtower finds a new place, the map shows it and the earlier one stays in the history. **Community evidence** lets anyone with a link send an account, photos or a short video, which its owner accepts or declines.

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

## Watchtower and the map

![The Lisbon investigation on the map: the city as a wide circle, and the panel with the narrower place that Watchtower found](docs/screenshots/map.png)

- **It runs on the server.** Schedules, leases and progress are in Postgres. If the server dies in the middle of a check, the next one finishes that same check from its last saved step. The app shows when the scheduler last reported, and says so if it has stopped.
- **Rules decide what matters.** A check compares the record before and after. Known pages, copies and unrelated pages are dropped early, so a check that finds nothing new uses no AI.
- **Nothing is overwritten.** Each important change makes a new version with its cause and sources, marked as not reviewed until a person decides. The database refuses edits to old versions.
- **Precision is shown honestly.** A place known only as a street, area or city is drawn as an area. Conflicting places are all shown, with their sources.
- **Accusations are left out.** A new statement about who is suspected or prosecuted is not added. The activity log points to the source, for a person to read.
- **Closeness is not a connection.** Nearby incidents are flagged with the reason. Only you can confirm that they are related.

## Community evidence

- **A link, no account.** The owner of an approved investigation shares a link. The form shows only the title and note the owner wrote, never the report.
- **Nothing happens without the owner.** A submission waits in a list, uses no AI and changes nothing. Declining deletes its files.
- **Video is read too.** Three still frames are described, and the speech is transcribed with Whisper on Groq. The Community Agent then says which claims the material speaks to, with quotes checked against it.
- **It never counts as proof.** Community evidence is stored as context, and a database constraint refuses anything else. Any number of identical reports leaves every rating where it was. What it can do is give Watchtower something to search for in independent sources.
- **Senders are protected.** Files are re-encoded or rewritten without their hidden place, time and device details before they are stored. No address is stored, only a keyed hash that limits how much one sender can send in a day.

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
| Models | Groq: `openai/gpt-oss-120b` (source mapping, verification, review, synthesis), `openai/gpt-oss-20b` (claims, search planning, places and times), `qwen/qwen3.8-27b` (image and video still description), `whisper-large-v3-turbo` (speech in videos) |
| Data | Supabase Postgres, Auth and Storage |
| Search and geocoding | Tavily or Brave; OpenStreetMap Nominatim |

## Run it locally

Needs Python 3.13, Node 22, Postgres 16 and a Groq API key.

```bash
createdb gosip
psql gosip -f backend/scripts/local_auth_shim.sql -f supabase/migrations/20261227000001_init.sql -f supabase/migrations/20261227000002_watchtower_geospatial.sql -f supabase/migrations/20261228000001_community_evidence.sql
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

The backend tests use a real Postgres database, prepared like the one above. The model is replaced by a scripted stand-in, and the monitoring tests also script the web pages and the geocoder. One test kills a real worker process with `SIGKILL` during a check and verifies that a new process finishes it.

## Limitations

- Confidence is an internal rating with a published formula. It is not a probability.
- Copy detection compares text, publishers, credited origins and links. A rewritten story that credits nobody can still look independent.
- Uploads are described, never authenticated, and never count as corroboration. The report form takes no video; the community form takes one of up to 60 seconds, of which three frames and the speech are read. Transcripts can contain errors, mostly in names of places.
- Nobody can tell from a submission whether a photo, video or account is genuine, and GOS-IP does not try. It does not detect AI-generated media, and it does not blur faces.
- One sender on several networks can get around the daily limit. That wastes the owner's time, but cannot move a rating.
- Paywalled pages and pages built with JavaScript may yield only a search excerpt, which counts for half.
- Watchtower follows real investigations that were approved, not the demo. It shares a daily allowance of 120 searches and 60 AI calls, and postpones checks when it is used up. Notifications appear only in the app.
- Watchtower finds what the search provider has indexed. A 15-minute interval is how often it looks, not how fast news appears.
- Map patterns count reports made to GOS-IP. They do not measure how often incidents happen.
- Groq's free tier allows about 14 investigations a day. A run waits when it reaches the per-minute limit.

## Origin

GOS-IP existed as a concept before the hackathon. This repository held only a title when work began, and all the code here was written during the event with AI assistance (Claude Code). Libraries are listed in `backend/requirements.txt` and `frontend/package.json`.
