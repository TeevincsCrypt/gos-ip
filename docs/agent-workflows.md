# Agents

All agents return JSON validated against the schemas in `backend/app/schemas/agents.py`, using Groq's strict structured outputs. Tools are called by the agent's code with arguments the model produced, because Groq does not combine tool calling with strict output.

| Agent | Receives | Tools | Returns | If it fails |
|---|---|---|---|---|
| Evidence | Report, uploads | Image description, PDF and text extraction | Claims, entities, open questions | Run stops, resumable |
| Source | Claims, or the reviewer's queries | Search, page fetch, quote check, copy detection | Sources, evidence links | Continues, noted in the report |
| Geo-Temporal | Report, sources | Geocoder, distance and time comparison | Places, times, conflicts | Continues, noted |
| Verification | Claims, evidence, places and times, earlier objections | Evidence rules | Status, explanation, gaps, misread evidence | Run stops, resumable |
| Adversarial Reviewer | Findings, evidence, source dependencies | Requests up to 3 searches | Objections, alternatives | Continues, noted |
| Synthesis | Everything | None | Narrative sections | Run stops, resumable |
| Community (accepted reports only) | Account, image descriptions, transcript, claims | Image description, speech transcription, geocoder | Neutral summary, claims it speaks to with quotes, searches to run | Shown as failed, can be retried |
| Watch (monitoring only) | Approved record, new pages | Search | Search plan, proposed new facts with quotes | Check fails and is retried |

## The review loop

Search queries are plain words: operators such as `site:` are removed. If the first searches find nothing, the Source Agent makes one broader attempt. Claims left without evidence get one second look at the sources already read.

The reviewer can request more searches once by default (`MAX_REVIEW_ITERATIONS`). New sources go back through the Geo-Temporal and Verification agents, then to a final review. After that, only fixed rules can change a status.

## What the model does not decide

- Whether a quote is genuine: the text is matched against the source.
- Whether sources are independent: text overlap, links and credited origins are compared.
- Distances and time gaps: calculated.
- Confidence: calculated.
- During monitoring, whether a change matters, its category, and whether anyone is notified: decided by rules.
- What a community report proves: nothing. It is always stored as context.
- Citations in the report: copied from stored records.
