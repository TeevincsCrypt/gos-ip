# Devpost submission text

Draft to paste into the form. Check it against the current official rules and the form's own headings first.

**Name:** GOS-IP: Global Open-Source Situational Intelligence Platform

**Tagline:** From fragmented reports to evidence-backed intelligence.

**See a finished investigation, no sign-in needed:** https://gos-ip.vercel.app/example

**Try it:** https://gos-ip.vercel.app (choose Continue as guest, then Run the demo investigation)

The live app has a shared daily AI allowance of about 14 investigations. If it is used up, the app says so, keeps the finished stages and lets you resume later. The video shows a full run.

**Video:** https://youtu.be/tDJK3jnkLlg

**Code:** https://github.com/TeevincsCrypt/gos-ip

## Inspiration

After an incident, the first reports are often fragments: a forwarded message, a forum post, one article copied by five sites. Asking a chatbot whether a report is true gives a fluent answer with no way to check it. I wanted the opposite: a system that shows its evidence, argues with itself, and says when it does not know.

## What it does

You submit a report, with optional photos or documents. Six agents then:

1. **Evidence Agent:** splits the report into separate claims.
2. **Source Agent:** searches the web, reads the pages and quotes them.
3. **Geo-Temporal Agent:** compares the places and times that sources state.
4. **Verification Agent:** weighs the evidence for and against each claim.
5. **Adversarial Reviewer:** attacks those conclusions and can order more searches.
6. **Synthesis Agent:** writes the assessment.

A person then approves or rejects the report. An evidence graph links every claim to the sources behind it.

After approval, **Watchtower** can keep following the incident. The server searches on a schedule, ignores copies and pages it already knows, and creates a new version only when something important changes. Old versions cannot be edited. The **geospatial intelligence** map shows where sources place each incident, how precise that is, and where they disagree. A new place found by Watchtower appears on the map, and the old one stays in the history.

**Community evidence** opens an investigation to witnesses. The owner shares a link, and anyone can send an account, photos or a video of up to a minute without an account. The owner reads each submission first. Once accepted, the agents describe the pictures, transcribe the speech and say which claims it speaks to. It is always shown as unverified and can never make a claim corroborated, but Watchtower can search independent sources for what it says.

In one live run, I submitted a report on the 2025 Lisbon funicular crash that wrongly said more than thirty people died. GOS-IP corroborated the crash and contradicted the death toll, citing coverage that reported 15 or 16 deaths.

## Does it work?

I tested it on the live app with eight reports: seven real events with one false statement added to each, and one event that never happened. I fixed the correct answers before running anything, and ran each report once.

- **False or invented statements (9):** none was confirmed. Three were contradicted, one was marked as disputed and five were left unverified.
- **True statements (19):** 13 were confirmed, six were left unverified and none was rejected.

All six missed true statements came from two reports that found no evidence at all. In one, the agent had restricted its own searches too far. In the other, it kept losing the shared AI allowance to another investigation. I fixed both causes and added automated tests, but have not repeated the eight reports. It is a small sample, not an accuracy rate. The method, every quote and the failures are published in the repository: https://github.com/TeevincsCrypt/gos-ip/blob/main/docs/evaluation.md

## How I built it

- **Agents:** Groq-hosted `openai/gpt-oss-120b` and `openai/gpt-oss-20b` with strict structured output, and `qwen/qwen3.8-27b` for images.
- **Orchestration:** LangGraph, with a checkpoint in Postgres after each stage, a limited review loop, and a pause for human review.
- **Backend:** FastAPI on Railway. Tavily for search and Nominatim for places.
- **Data:** Supabase Postgres, Auth and Storage, with row-level security.
- **Frontend:** Next.js on Vercel, with React Flow and MapLibre.

The central idea is that **the model proposes and rules decide**. Fixed code checks each proposed status against the recorded evidence. A quote counts only if it appears in the source. Copied articles count once. Confidence comes from rules, is never invented by the model, and is not presented as a probability.

## Challenges

- Models misread evidence. One counted "16 killed" as support for "more than thirty died". Claims are now tested as worded, and I let the verifier reject misread quotes.
- A single forum rumour could cancel out an official statement. The rules now weigh both sides and keep the dissenting source visible.
- Rate limits can pause a run. The app shows the wait, and investigations take turns so that none is starved.

## Accomplishments

- A server was stopped during an investigation, and the run resumed from its last finished stage.
- Monitoring survives a killed server. An automated test kills the worker during a check, and a new process finishes the same check without repeating finished steps.
- The reviewer agent can lower certainty but cannot erase evidence.

## What I learned

Agreement between agents is not evidence. Most of the reliability came from ordinary code around the models: checking quotes, grouping copies and limiting loops.

## Limits

- The models can still misread a source, which is why a person reviews every report.
- Search does not reach everything, especially closed groups and local-language sources.
- The demo scenario is fictional and labelled as synthetic. GOS-IP does not contact authorities or accuse individuals.

## What's next

More languages, e-mail alerts, and shared review for teams.

## Built with

groq, langgraph, fastapi, python, next.js, typescript, tailwindcss, supabase, postgresql, react-flow, maplibre, tavily, railway, vercel
