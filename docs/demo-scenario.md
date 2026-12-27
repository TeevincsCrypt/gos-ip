# Demo scenario

**Everything here is fictional**: Port Halden, its organisations and all sources. The interface and the exported report say so.

The report says that a large explosion near Central Market damaged several buildings, that at least five people were killed, and that it was a bomb. The hour is missing.

| Input | Purpose |
|---|---|
| Halden Courier, Harbour Daily | Two independent news reports |
| Regional Mirror | A copy of the Courier story, to be counted once |
| Veld Community Board | Hearsay that names another place and hour, and repeats the rumours |
| Fire and Rescue Service | Official fixture: a gas cylinder, three minor injuries, no deaths reported |
| Transit Authority | Official fixture: nothing happened at the ferry terminal |
| Undated notice | Supporting document |
| Photo | Unknown origin |

The files are in `backend/app/demo`. They hold inputs only. Search runs over this small set instead of the web, and the agents produce every finding when you start a run, so wording and some statuses vary.

## Video script (about 3 minutes)

1. **0:00 Landing page.** The problem: reports are partial, copied and contradictory.
2. **0:20 Start the demo.** Read the report aloud. Point out the synthetic data label.
3. **0:40 Activity.** Show agents finishing. Open the Source Agent's tool calls. Point to the copied story marked "Not independent".
4. **1:15 The reviewer.** Show its objections and the second search round.
5. **1:40 Report.** Compare the corroborated explosion with the contradicted deaths and bomb claims. Open "How this was rated".
6. **2:15 Evidence graph.** Click a contradicted claim, then its source.
7. **2:40 Human review.** Approve the report.
8. **2:50 Close.** LangGraph checkpoints, Groq models, and what the system does not claim.

## A real case to show as well

The public record of the Lisbon funicular crash of 3 September 2025 makes a good live example. Submit a report that says "more than thirty people died". In a test run on 27 December 2026, the agents found real coverage, corroborated the crash, and marked the death toll as contradicted by sources reporting 15 to 17 deaths. Live results change with what the search returns.
