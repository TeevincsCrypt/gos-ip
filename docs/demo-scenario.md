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

## Demo video (4 minutes 29 seconds)

**[Watch it on YouTube](https://youtu.be/tDJK3jnkLlg)**

The walkthrough was recorded with Playwright on the live app on 30 December 2026. It uses a real event, the Notre-Dame fire of 2019, with one false statement added on purpose. It does not use the fictional case above.

| Time | What it shows |
|---|---|
| 0:00 | The problem, and what each of the six agents does. The messages in this opening are invented, and labelled so |
| 0:30 | Guest sign-in and a new report, which wrongly says that both bell towers collapsed |
| 0:57 | The agents at work, their searches, and the reviewer sending the Source Agent back |
| 1:32 | The report: three claims corroborated, the false one contradicted by four independent sources |
| 1:57 | Evidence graph, then approval by a person |
| 2:11 | A community evidence link, the form, and the owner's decision |
| 2:40 | Watchtower: the first check finds nothing important |
| 3:05 | Version history, map and filters |
| 3:28 | Dashboard, search, and the public example |
| 3:46 | Accuracy test results, with their limits |
| 4:11 | Close |

A shorter cut (2 minutes 54 seconds) leaves out the scenes from 2:11 to 3:46.

What was edited: waits are shortened, and long ones are labelled on screen. The scenes from 2:11 to 3:28 come from a second run of the same report, in an account that holds more investigations. The community report is our own demo entry and says so. The voice is synthetic (Sarvam AI). The music and sounds were made for this video.

## A real case to show as well

The public record of the Lisbon funicular crash of 3 September 2025 makes a good live example. Submit a report that says "more than thirty people died". In a test run on 27 December 2026, the agents found real coverage, corroborated the crash, and marked the death toll as contradicted by sources reporting 15 to 17 deaths. Live results change with what the search returns.
