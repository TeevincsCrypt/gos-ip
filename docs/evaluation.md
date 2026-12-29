# Accuracy test

Does GOS-IP catch false statements, and does it ever confirm one? We tested it on the live app on 29 December 2026.

## How it was done

- Eight reports. Seven describe well-documented events, and one false statement was added to each. The eighth describes an event that never happened.
- The reports, the correct answers and the scoring rules were [committed](../evaluation/cases.json) before any of them was run.
- Each report was run once, on the same version of the app. No run was repeated for a better result.
- The app's own reports were scored, before any person reviewed them.

## Results

| | Statements | Result |
|---|---|---|
| **False** | 7 | 3 caught, 1 flagged as disputed, 3 left unverified, **0 confirmed** |
| **Invented event** | 2 | 2 left unverified, **0 confirmed** |
| **True** | 19 | 13 confirmed, 6 left unverified, **0 rejected** |

When the app reached a verdict of supported or contradicted, it was right. When it failed, it said "unverified". It never confirmed anything false.

| Report | True statements confirmed | The false statement | Rating it got |
|---|---|---|---|
| Baltimore bridge collapse | 3 of 3 | It happened in the afternoon | Contradicted |
| Valencia floods | 3 of 3 | A burst dam caused it | Contradicted |
| Noto earthquake | **0 of 3** | No tsunami warning was issued | **Unverified** |
| Kočani nightclub fire | **0 of 3** | A gas explosion started it | **Unverified** |
| Air India crash, Ahmedabad | 2 of 2 | Nobody on board survived | Conflicting |
| Louvre theft | 2 of 2 | The Mona Lisa was taken too | **Unverified** |
| Myanmar earthquake | 3 of 3 | The epicentre was close to Yangon | Contradicted |
| Bridge collapse in Akureyri (invented) | – | The whole event | Unverified, which is correct |

## What went wrong, and what we changed

**Noto: nothing was found.** The Source Agent limited all three searches to `site:gov.jp`, and they returned nothing. The app now removes search operators, and tries one broader search if nothing comes back.

**Kočani: the sources were never read.** Two investigations were sharing the AI provider's per-minute limit. Each time this one waited, the other used the allowance first, until it gave up. The report did say that this step had failed. Requests now take turns, so an investigation that waits keeps its place.

**Louvre: no source mentioned the Mona Lisa.** The app does not treat silence as proof that something is false. We left this as it is.

**Air India: some quotes were misread.** The rating of Conflicting is too weak. For example, "killed 260 people" was counted as support for "nobody survived". This is not fixed.

A separate trial run on the Lisbon funicular crash showed a third fault: a quote filed under one claim was not used for a broader claim that it also settled. The Source Agent now rereads its sources once for any claim that has no evidence.

The fixes have automated tests, which use scripted sources. **The eight reports have not been run again since, so the figures above describe the app before the fixes.**

## Limits of this test

- Eight reports is a small sample, and we wrote them ourselves. Do not read the figures as an accuracy rate.
- Most of these events are widely reported. Local or breaking events have fewer sources and will be harder.
- The choice of which claim carries each tested detail was a judgement. Every choice is in the results file.

## Check it yourself

[Reports and correct answers](../evaluation/cases.json) · [What the app produced, with every quote](../evaluation/results-first.json)

```bash
python evaluation/score.py evaluation/results-first.json
```
