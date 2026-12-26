"""Descriptive checks on verified results. Task IDs can span different task versions."""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from batch.score import EVIDENCE, METHODS, compare, item_sets, paired, verify


def describe(rows):
    summary = {}
    for m in METHODS:
        count = compare(rows, m, False)
        sets = item_sets(rows, m)
        summary[m] = {"exact": count["exact"], "unsupported": count["unsupported"],
                      "missing": count["missing"], "wrong": count["wrong"],
                      "exactSets": sets["exactSet"], "permuted": sets["rightAmountsWrongBookings"]}
    return {
        "groups": len(rows),
        "items": sum(len(r["proofs"]) for r in rows),
        "supported": sum(x is not None for r in rows for x in r["reference"][1:]),
        "completeGroups": sum(None not in r["reference"][1:] for r in rows),
        "methods": summary,
        "positions": paired(rows, "P", "R", False),
        "keys": paired(rows, "K", "KR", False),
    }


def slices(rows):
    ids = sorted({r["task"] for r in rows}, key=str)
    # IDs denote nominal task numbers. They are not an assertion of identical task text.
    return {"all": describe(rows),
            "task": {i: describe([r for r in rows if r["task"] == i]) for i in ids},
            "excluding": {i: describe([r for r in rows if r["task"] != i]) for i in ids}}


def changed_cases(rows, left, right):
    """Find when the same set of amounts, including multiplicities, hides wrong pairings."""
    for r in rows:
        ref = r["reference"][1:]
        a = r["answers"][left][1:]
        b = r["answers"][right][1:]
        if None not in ref and a == ref and a != b and Counter(ref) == Counter(b):
            yield {"key": r["key"], "task": r["task"], "left": a, "right": b, "reference": ref,
                   "toolCents": r["ledger"][1:]}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("--period", choices=["prior", "later", "all"], default="all")
    p.add_argument("--folder", type=Path, default=EVIDENCE)
    p.add_argument("--json", action="store_true", help="Print all per-task and leave-one-ID-out counts")
    a = p.parse_args()
    records = [r for r in verify(a.folder) if a.period == "all" or r["period"] == a.period]
    report = slices(records)
    cases = list(changed_cases(records, "P", "R"))
    if a.json:
        print(json.dumps({**report, "permutedAfterReversal": cases}, indent=2, allow_nan=False))
    else:
        print("Subset        Groups  Supported     P     R     K    KR    P/R changes   K/KR changes")
        def show(name, group):
            nums = [group["methods"][k]["exact"] for k in ("P", "R", "K", "KR")]
            print(f"{name:<14}{group['groups']:>6}{group['supported']:>11}" +
                  "".join(f"{n:>6}" for n in nums) +
                  f"{group['positions']['changed']:>15}{group['keys']['changed']:>15}")
        show(a.period, report["all"])
        for task, subset in report["excluding"].items():
            show(f"without {task}", subset)
        print("P/R/K/KR count exact item amounts. Changes include blanks and unsupported items.")
        print("Correct P, same values assigned to different bookings in R:", len(cases))
        if cases:
            print("First such group, cents in original call order:", cases[0])
