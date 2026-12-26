"""Post-hoc failure attribution and an optional review queue for inconsistent claims."""
from __future__ import annotations

import argparse
from pathlib import Path
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from batch.score import EVIDENCE, amounts, compare, paired, verify


def conflict(values):
    """Only use text predictions. Never access the actual refunds in this decision."""
    amounts(values, len(values)-1)
    total, *items = values
    if total is None:
        return False
    subtotal = sum(v for v in items if v is not None)
    return subtotal > total or (None not in items and subtotal != total)


def route(values):
    """Keep the independent total and queue *all* item claims if they cannot coexist."""
    review = conflict(values)
    return review, [values[0], *([None] * (len(values)-1) if review else values[1:])]


def feasible(values):
    """Could the total be a sum of positive integer cents? Never infer an unknown price."""
    amounts(values, len(values)-1)
    total, *items = values
    if total is None:
        return True
    known = sum(v for v in items if v is not None)
    missing = items.count(None)
    return known + missing <= total if missing else known == total


def removals(values):
    """All single omissions that restore feasibility. Slot zero is the stated total."""
    if feasible(values):
        return []
    return [i for i, v in enumerate(values) if v is not None and
            feasible([None if j == i else x for j, x in enumerate(values)])]


def hold_conflicts(cases, method):
    held, choices = [], {}
    for r in cases:
        result = r["answers"][method]
        if not feasible(result):
            choices[r["key"]] = removals(result)
            result = [None] * len(result)
        held.append({**r, "candidate": {method: result}})
    return {"oneFieldOmissions": choices, "items": compare(held, method, False, field="candidate"),
            "total": compare(held, method, True, field="candidate")}


def retry(cases, first, fallback):
    """Use a second request only after complete rejection. Preserve all fields of the first otherwise."""
    routed, tokens = [], []
    for r in cases:
        use = fallback if "format" in r["errors"][first] else first
        tokens.append(r["tokens"][first])
        if use != first:
            tokens.append(r["tokens"][use])
        routed.append({**r, "candidate": {first: r["answers"][use]}})
    return {"calls": len(tokens), "inputTokens": sum(t[0] for t in tokens),
            "outputTokens": sum(t[1] for t in tokens),
            "items": compare(routed, first, False, field="candidate"),
            "total": compare(routed, first, True, field="candidate")}


def diagnose(cases):
    attribution = {}
    for old, new in (("P","K"), ("R","KR")):
        parts = {}
        for label, invalid in (("rejected", True), ("parsed", False)):
            rows = [r for r in cases if ("format" in r["errors"][old]) == invalid]
            parts[label] = {"groups": len(rows), "items": paired(rows, old, new, False),
                            "total": paired(rows, old, new, True)}
        attribution[old+"/"+new] = parts
    review = {}
    for mode in ("P","R","K","KR","agree"):
        revised = []
        queued = []
        for r in cases:
            hold, result = route(r["answers"][mode])
            if hold:
                queued.append(r["key"])
            revised.append({**r, "candidate": {mode: result}})
        review[mode] = {"groupsForReview": queued, "before": compare(cases, mode, False),
                        "after": compare(revised, mode, False, field="candidate")}
    return {"format": attribution, "review": review,
            "positive": {m: hold_conflicts(cases, m) for m in review},
            "retry": {"P/K": retry(cases, "P", "K"), "R/KR": retry(cases, "R", "KR")}}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--folder", type=Path, default=EVIDENCE)
    p.add_argument("--json", action="store_true")
    args = p.parse_args()
    report = diagnose(verify(args.folder))
    if args.json:
        print(json.dumps(report, indent=2, allow_nan=False))
    else:
        for pair, partitions in report["format"].items():
            for label, row in partitions.items():
                print(pair, label, row["groups"], "groups, gained", row["items"]["gained"],
                      "lost", row["items"]["lost"], "changed", row["items"]["changed"])
        for pair, result in report["retry"].items():
            print(pair, "retry", result["calls"], "calls", result["inputTokens"], "input tokens",
                  result["outputTokens"], "output tokens, exact", result["items"]["exact"],
                  "total alerts", result["total"]["flags"])
        for mode, result in report["positive"].items():
            print(mode, "positive-cents review", list(result["oneFieldOmissions"]),
                  "items retained", result["items"]["exact"], "totals retained", result["total"]["exact"])
        for mode, result in report["review"].items():
            print(mode, "queue", result["groupsForReview"], "exact", result["before"]["exact"],
                  "->", result["after"]["exact"], "alerts", result["before"]["flags"],
                  "->", result["after"]["flags"])
