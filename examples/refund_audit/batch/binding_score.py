"""Offline check for ID renaming inside the reply, with ID list and ledger held fixed."""
from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from batch.binding import MODES, seal
from batch.context_inputs import check_lock
from batch.context_scores import verify as parent
from batch.interface import decode
from batch.score import EVIDENCE, swapped
from collect import digest, fingerprint, new, read_json, require


def group_counts(before, after, reference, changed, failed_before, failed_after):
    """Only the supplied text targets move. Every position is in original write order."""
    truth = reference[1:]
    edited, pair = swapped(truth)
    require(None not in truth and pair == changed and len(before) == len(after) == len(reference),
            "Incorrect pair")
    old, found = before[1:], after[1:]
    original_exact = old == truth
    revised_exact = found == edited
    alerts = lambda items: {j for j,v in enumerate(items) if v is not None and v != truth[j]}
    return {
        "groups": 1, "items": len(truth), "exactItemsBefore": sum(a == b for a,b in zip(old,truth)),
        "exactItemsAfter": sum(a == b for a,b in zip(found,edited)),
        "exactBefore": original_exact, "exactAfter": revised_exact, "bothExact": original_exact and revised_exact,
        "gained": revised_exact and not original_exact, "lost": original_exact and not revised_exact,
        "keptOldWhenExact": original_exact and old == found,
        "otherWhenExact": original_exact and old != found and not revised_exact,
        "bothFormatValid": not (failed_before or failed_after),
        "rejectedBefore": failed_before, "rejectedAfter": failed_after,
        "bothItemsFollow": all(found[j] == edited[j] for j in pair),
        "bothItemsStale": all(found[j] == truth[j] for j in pair),
        "otherFieldsChanged": sum(a != b for j,(a,b) in enumerate(zip(old,found)) if j not in pair),
        "totalChanged": before[0] != after[0],
        "noAlertBefore": not alerts(old), "caughtOnlyPair": not alerts(old) and alerts(found) == pair,
    }


def attach(rows, index, calls, data, old_addresses):
    fully_read = [r for r in rows if None not in r["reference"][1:]]
    scheduled = [s["calls"][m] for s in index["choices"] for m in MODES]
    require(len(fully_read) == 80 and len(set(scheduled)) == len(scheduled) == 160
            and [r["inputSha256"] for r in calls] == sorted(scheduled)
            and not set(scheduled) & old_addresses, "Mismatched request IDs")
    generations = {r["inputSha256"]: r for r in calls}
    originals = {u["key"]: u for u in data["units"]}
    comparison = []
    for r, step in zip(fully_read, index["choices"], strict=True):
        ref = r["reference"]
        i, j = step["pair"]
        n = len(ref) - 1
        require(r["key"] == step["key"] and set(step["calls"]) == set(MODES)
                and r["ledger"][1:] == ref[1:] and type(i) is type(j) is int and 0 <= i < j < n
                and len(step["mentions"]) == 2 and all(type(k) is int and k > 0 for k in step["mentions"]),
                "Unexpected editing plan")
        unit = originals[r["key"]]
        require(None not in unit["first"], "Cannot rename an absent booking")
        result = {"key": r["key"], "period": r["period"], "task": r["task"],
                  "pair": [i,j], "reference": [ref[0], *swapped(ref[1:])[0]], "methods": {}}
        for method in MODES:
            rec = generations[step["calls"][method]]
            # All IDs are still present, and the literal prices are unchanged.
            # Unlike the original reading packet, these frames are already in tool order.
            _, found, errors = decode(rec, unit, list(range(n)), method == "K")
            counts = group_counts(r["answers"][method], found, ref, {i,j},
                                  "format" in r["errors"][method], "format" in errors)
            result["methods"][method] = {"values": found, "errors": errors,
                                         "counts": counts, "tokens": [rec["inputTokens"], rec["outputTokens"]]}
        comparison.append(result)
    return comparison


def tally(rows):
    results = {}
    for m in MODES:
        counts = Counter()
        for row in rows:
            report = row["methods"][m]
            counts.update({k: int(v) for k,v in report["counts"].items()})
            counts["inputTokens"] += report["tokens"][0]
            counts["outputTokens"] += report["tokens"][1]
        results[m] = dict(counts)
    return results


def evaluate(folder):
    base = folder / "binding"
    parent_rows = parent(folder)
    index = read_json(base / "inputs.json")
    study = read_json(base / "study.json")
    meta = read_json(base / "manifest.json")
    require(study == {"before": seal(), "inputs": fingerprint(index)}
            and isinstance(meta.pop("created"), str)
            and meta == {"protocol": check_lock(), "inputs": fingerprint(index)}, "Input digest changed")
    calls = read_json(base / "generations.json")
    old = {r["inputSha256"] for d in (folder, folder / "contexts") for r in read_json(d / "generations.json")}
    rows = attach(parent_rows, index, calls, read_json(folder / "data.json"), old)
    shapes = Counter(tuple(sorted(r["ledger"][1:])) for r in parent_rows)
    result = {
        "files": {n: digest(base/n) for n in ("inputs.json","study.json","generations.json","manifest.json")},
        "parent": digest(folder / "contexts/summary.json"), "calls": len(calls),
        "sources": {**index["sources"], "refundMultisets": len(shapes), "largest": max(shapes.values()),
                    "distinctReferencedAmounts": len({x for r in parent_rows for x in r["reference"][1:] if x})},
        "nameOccurrences": sum(sum(s["mentions"]) for s in index["choices"]),
        "inputTokens": sum(r["inputTokens"] for r in calls), "outputTokens": sum(r["outputTokens"] for r in calls),
        "all": tally(rows),
        "byPeriod": {s: tally([r for r in rows if r["period"] == s]) for s in ("prior", "later")},
        "byTask": {t: tally([r for r in rows if r["task"] == t]) for t in sorted({r["task"] for r in rows})},
        "records": rows,
    }
    return result


def verify(folder=EVIDENCE):
    report = evaluate(folder)
    require(fingerprint(read_json(folder / "binding/summary.json")) == fingerprint(report), "Binding result changed")
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=["verify", "score"])
    p.add_argument("--folder", type=Path, default=EVIDENCE)
    args = p.parse_args()
    if args.mode == "score":
        new(args.folder / "binding/summary.json", evaluate(args.folder))
    result = verify(args.folder)
    print("Source recurrence", result["sources"])
    for m, counts in result["all"].items():
        print(m, counts)
