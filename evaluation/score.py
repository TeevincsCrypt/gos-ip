"""Scores saved runs against cases.json: python evaluation/score.py evaluation/results-first.json

A results file holds, per case, the claims the app produced and `carries`: for each tested statement, in order, the key of
the claim that carries its tested detail (or null). That matching is done by a person and can be checked by reading both.
"""
import json
import sys
from collections import Counter
from pathlib import Path

spec = json.loads(Path(__file__).with_name("cases.json").read_text())
results = json.loads(Path(sys.argv[1]).read_text())


def outcome(kind: str, status: str | None) -> str:
    return next((k for k, v in spec["rules"][kind].items() if status in v), "not examined")


totals = {k: Counter() for k in ("true", "false", "invented")}
for case in spec["cases"]:
    run = results["runs"].get(case["id"])
    if not run:
        continue
    status = {c["key"]: c["status"] for c in run["claims"]}
    print(f"\n{case['title']}")
    for (text, kind, *_), key in zip(case["statements"], run["carries"], strict=True):
        result = outcome(kind, status.get(key))
        totals[kind][result] += 1
        print(f"  {kind:8} {result:24} {status.get(key) or '-':24} {text}")
print()
for kind, c in totals.items():
    print(f"{kind}: {sum(c.values())} statements; " + ", ".join(f"{n} {k}" for k, n in c.most_common()))
