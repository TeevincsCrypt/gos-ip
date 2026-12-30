# GOS-IP

**Global Open-Source Situational Intelligence Platform.** From fragmented reports to evidence-backed intelligence.

When something happens, the first reports are partial, copied from each other and often wrong. GOS-IP takes one of those reports and checks it. AI agents split it into separate claims, look for independent sources, and show which claims hold up, which don't, and why. A person makes the final decision.

**[Open the live app](https://gos-ip.vercel.app)** · **[Watch the demo video](https://youtu.be/tDJK3jnkLlg)** · [Architecture](docs/architecture.md) · [The agents](docs/agent-workflows.md) · [Demo scenario](docs/demo-scenario.md) · [Deployment](docs/deployment.md)

![The GOS-IP home page](docs/screenshots/landing.png)

## Try it

**To look around without an account**, read a [finished investigation](https://gos-ip.vercel.app/example) with its evidence graph, map and history.

**To see the agents work:**

1. Open [gos-ip.vercel.app](https://gos-ip.vercel.app) and choose **Continue as guest**.
2. Choose **Run the demo investigation**. The demo incident and its sources are fictional, but the agents really run.
3. Watch the agents work, then read the report and approve or reject it.

To check a real incident, choose **New investigation**. Watchtower, the map and community evidence work with real investigations only.

All visitors share a daily AI allowance of about 14 investigations. If it runs out, the app says so, and you can resume your run later.

## An example

We gave GOS-IP a report about the Lisbon funicular crash of 3 September 2025, with one false statement in it: that more than thirty people had died. The agents confirmed the crash from independent news coverage, and marked the death toll as **contradicted**, because the sources reported 15 or 16 deaths. [Read a full report on this crash](https://gos-ip.vercel.app/example).

![Report on the Lisbon crash: four claims supported, and the claim of more than thirty deaths contradicted](docs/screenshots/report.png)

Every step can be inspected. The activity view shows what each agent did. The evidence graph links each claim to the sources for and against it.

| Agent activity | Evidence graph |
|---|---|
| ![What each agent did, beside the sources it found](docs/screenshots/activity.png) | ![Claims linked to the sources that support or contradict them](docs/screenshots/evidence-graph.png) |

## What it does

| Feature | In short |
|---|---|
| **Investigation** | Six AI agents check a report, claim by claim, and write an assessment with quoted sources. |
| **Watchtower** | Keeps looking for new information on a schedule, on the server, even when nobody has the app open. |
| **Geospatial intelligence** | Maps where sources say it happened, how precise that is, and where they disagree. |
| **Community evidence** | Lets witnesses send an account, photos or a short video through a link, without an account. |

The last three build on a report that a person has approved.

## How an investigation works

```mermaid
flowchart TD
  R[Report submitted] --> E[Evidence Agent<br/>splits it into claims]
  E --> S[Source Agent<br/>finds and reads sources]
  S --> G[Geo-Temporal Agent<br/>compares places and times]
  G --> V[Verification Agent<br/>weighs the evidence]
  V --> A[Adversarial Reviewer<br/>looks for mistakes]
  A -- needs more evidence, once --> S
  A -- satisfied, or limit reached --> F[Fixed rules<br/>set the final ratings]
  F --> Y[Synthesis Agent<br/>writes the report]
  Y --> H{{A person approves or rejects}}
```

## Why you can trust the process

- **The AI proposes, fixed rules decide.** An agent suggests a rating for each claim. [Published rules](docs/architecture.md#evidence-rules) check it against the recorded evidence and can overrule it.
- **Quotes must be real.** A quote counts only if its text is found in the source. All others are thrown out.
- **Copies count once.** Ten sites repeating one story are one source, not ten.
- **One agent argues the other side.** It can raise objections, lower certainty and ask for more searches. It can't raise certainty.
- **Failures don't lose work.** Progress is saved after every step, so a stopped run continues where it left off.

## How accurate is it?

We gave the live app eight reports: seven real events with one false statement added to each, and one event that never happened. The correct answers were fixed before the test.

| | Statements | Result |
|---|---|---|
| **False or invented** | 9 | **0 confirmed.** 3 contradicted, 1 marked as disputed, 5 left unverified |
| **True** | 19 | 13 confirmed, 6 left unverified, **0 rejected** |

Two of the eight reports found no evidence at all. We fixed both causes afterwards, but have not repeated the test. Eight reports is a small sample, so this is not an accuracy rate. [Read the method, every result and what failed](docs/evaluation.md).

## Watchtower and the map

Watchtower searches on the schedule you choose. It ignores pages it already knows, copies, and anything unrelated. When something important changes, it saves a new version of the report and notifies you in the app. Earlier versions are kept and can't be edited.

It doesn't add new statements about who is suspected or prosecuted. The activity log points you to the source instead.

![The Lisbon investigation on the map, with the place, its precision and the number of sources](docs/screenshots/map.png)

*Real sources. The one community report counted here is our own test submission.*

The map never pretends to know more than the sources do. A place known only as a city is drawn as a wide circle, not a pin. If sources disagree about the place, all of their places are shown. Nearby incidents are pointed out, but only you can confirm that they are connected.

## Community evidence

1. The owner of an approved investigation creates a link and shares it.
2. A witness opens it, with no account, and sends what they know.
3. The owner reads it, then accepts or declines it. Until then it changes nothing. Declining deletes its files.
4. Once accepted, the agents describe the pictures, transcribe the speech, and note which claims it agrees or disagrees with.

![The form a witness sees](docs/screenshots/community-form.png)

**It never counts as proof.** Nobody can verify an anonymous submission, so it can't change a rating, no matter how many people send the same thing. It can only tell Watchtower what to look for in independent sources.

**Witnesses are protected.** The location and device details hidden inside photos and videos are removed before anything is stored. Names are not asked for, and network addresses are not stored, only a scrambled code that limits how much one sender can send in a day. Faces and voices are not blurred, and the form says so.

## Technology

| Part | Built with |
|---|---|
| Frontend | Next.js, TypeScript, Tailwind CSS, React Flow, MapLibre |
| Backend | FastAPI, LangGraph, Pydantic |
| Data | Supabase: Postgres, Auth and Storage |
| Search and geocoding | Tavily or Brave, and OpenStreetMap Nominatim |
| Hosting | Vercel and Railway |

The AI models all run on Groq:

| Model | Used for |
|---|---|
| `openai/gpt-oss-120b` | Reading sources, verification, adversarial review, writing |
| `openai/gpt-oss-20b` | Finding claims, planning searches, places and times |
| `qwen/qwen3.8-27b` | Describing photos and video frames |
| `whisper-large-v3-turbo` | Transcribing speech in videos |

## Run it on your computer

You need Python 3.13, Node 22, Postgres 16 and a [Groq](https://console.groq.com) API key.

**1. Create the database**

```bash
createdb gosip
```

```bash
for f in backend/scripts/local_auth_shim.sql supabase/migrations/*.sql; do psql gosip -v ON_ERROR_STOP=1 -f "$f"; done
```

**2. Add your settings**

```bash
cp .env.example .env
```

In `.env`, set `GROQ_API_KEY`, `DATABASE_URL` and `AUTH_MODE=dev`. Then create `frontend/.env.local` with this line:

```
NEXT_PUBLIC_DEV_AUTH=1
```

These two settings skip sign-in. Never use them on a public server.

**3. Start the backend**

```bash
cd backend && python -m venv .venv && .venv/bin/pip install -r requirements.txt && .venv/bin/uvicorn app.main:app
```

**4. Start the frontend, in a second terminal**

```bash
cd frontend && npm install && npm run dev
```

Open http://localhost:3000. The demo needs no search key. To check real incidents, also set `SEARCH_API_KEY`. Without it, no search is done and claims stay unverified.

## Run the tests

The backend tests need their own database:

```bash
createdb gosip_test
```

```bash
for f in backend/scripts/local_auth_shim.sql supabase/migrations/*.sql; do psql gosip_test -v ON_ERROR_STOP=1 -f "$f"; done
```

```bash
cd backend && TEST_DATABASE_URL=postgresql://localhost/gosip_test .venv/bin/pytest
```

```bash
cd frontend && npm test && npm run lint && npm run build
```

The backend tests use a real database, with scripted stand-ins for the AI. One test kills the server process in the middle of a Watchtower check and confirms that a new one finishes it.

## Limitations

**Evidence**
- Confidence is an internal rating, not a probability.
- A rewritten story that credits nobody can still look like an independent source.
- Some pages can't be read in full, because of paywalls or how they are built. Their search excerpt counts for half.
- Photos, videos and accounts are described, not authenticated. AI-generated media is not detected.
- Video transcripts can contain errors, mostly in place names. Only three frames of a video are looked at.

**Watchtower and the map**
- Watchtower finds only what the search provider has indexed, so news can appear with a delay.
- All users share 120 searches and 60 AI calls a day for monitoring. When they run out, checks are postponed.
- Map patterns count reports made to GOS-IP, not how often incidents happen.

**What it is not**
- GOS-IP is not an emergency service, and it never contacts authorities.

## Origin

Built for the Zyrelyx Global AI Hackathon 2026. GOS-IP existed as a concept before the event. This repository held only a title when work began, and all the code was written during the event with AI assistance (Claude Code). Libraries are listed in `backend/requirements.txt` and `frontend/package.json`.
