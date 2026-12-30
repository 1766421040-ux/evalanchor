"""Count allocation mistakes that a correctly extracted refund could reveal.

The text, label and output are fixed before considering any ledger change.
An unsupported prediction that happens to equal a receipt is not evidence.
"""
from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import asdict
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from links import verify
from links.generate import DEV, PUBLIC
from collect import canonical, fingerprint, new, read_json, require
from evalanchor.refund_coverage import coverage

SUMMARY = Path(__file__).resolve().with_name("data") / "visibility.json"
METHODS = ("reference", "K", "K+scope", "agree")
FAULTS = ("swap", "transfer")


def conflicts(values, ledger):
    # Index zero denotes the group total. Bookings start at one.
    return [i for i, (x, paid) in enumerate(zip(values, ledger, strict=True)) if x is not None and x != paid]


def inspected(row, method):
    ledger, target = row["ledger"], row["target"]
    values = target if method == "reference" else row["answers"][method]
    flags = [x == y == paid for x, y, paid in zip(values[1:], target[1:], ledger[1:], strict=True)]
    return {"alarms": conflicts(values, ledger), "verified": flags, "read": values,
            **{kind: asdict(coverage(ledger[1:], flags, kind)) for kind in FAULTS}}


def analyze(split):
    rows = verify.BUILD[split](verify.sheets_for(split))
    totals = {m: {f: Counter() for f in FAULTS} for m in METHODS}
    examples, excluded = {}, {}
    for row in rows:
        key, ledger = row["key"], row["ledger"]
        require(key not in examples and sum(ledger[1:]) == ledger[0], "Invalid or duplicate ledger")
        bad = conflicts(row["target"], ledger)
        examples[key] = {"paid": ledger, "stated": row["target"], "referenceConflicts": bad}
        if bad:
            excluded[key] = bad
            continue
        for method in METHODS:
            item = inspected(row, method)
            examples[key][method] = item
            for fault in FAULTS:
                plan = item[fault]
                totals[method][fault].update(
                    faults=plan["faults"], visible=plan["visible"], blind=plan["blind"],
                    both=plan["both_endpoints"], extra=len(plan["supplement"]),
                    incomplete=int(plan["blind"] > 0), alarmGroups=int(bool(item["alarms"])),
                    visibleWithoutPriorAlarm=plan["visible"] if not item["alarms"] else 0,
                )
    return {"groups": len(rows), "excluded": excluded, "methods": totals,
            "examplesSha256": fingerprint(examples)}, examples


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--case", help="Show one group's reviewed slots and a minimal supplement")
    p.add_argument("--output", type=Path, help="Export to a fresh file instead of checking the published counts")
    args = p.parse_args()
    summary, found = {}, None
    for split in (DEV, PUBLIC):
        summary[split], examples = analyze(split)
        if args.case in examples:
            found = examples[args.case]
    if args.output:
        new(args.output, summary)
    else:
        require(fingerprint(summary) == fingerprint(read_json(SUMMARY)), "Coverage changed")
    if args.case:
        if found is None:
            p.error("No such booking group")
        print("paid/stated/read: total followed by bookings. example and supplement: zero-based booking indices.")
        print(canonical(found))
        return
    for split, totals in summary.items():
        print(split, "groups", totals["groups"], "excluded", totals["excluded"])
        print("method / fault / visible / both / blind / extra checks / affected groups / original alarms")
        for name, results in totals["methods"].items():
            for fault, t in results.items():
                print(name, fault, f'{t["visible"]}/{t["faults"]}', t["both"], t["blind"], t["extra"],
                      t["incomplete"], t["alarmGroups"])


if __name__ == "__main__":
    main()
