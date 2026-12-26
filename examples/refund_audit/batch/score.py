"""Audit the booking referenced by each amount. Labels are never matched by price."""
from __future__ import annotations

import argparse
from collections import Counter
from itertools import combinations
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from batch.inference import HERE, EVIDENCE, seal
from batch.interface import MODES, orders, decode
from batch.scope import extract
from collect import digest, fingerprint, new, read_json, require, single_dollar

METHODS = ("rule", "single", *MODES, "agree")


def rules(packet):
    records = []
    for x in packet:
        fields = extract(x["text"], x["ids"])
        records.append({"key": x["key"], "scope": [fields["total"], *fields["items"]],
                        "dollar": single_dollar(x["text"])})
    return records


def amounts(values, n):
    require(type(values) is list and len(values) == n + 1
            and all(x is None or (type(x) is int and 0 < x < 2 ** 53) for x in values),
            "Expected a separate total and one slot per booking")
    return values


def common(a, b):
    return [x if x == y else None for x, y in zip(a, b, strict=True)]


def restore(values, order):
    """The total stays first. Undo the shuffled reading order, never reorder values by amount."""
    amounts(values, len(order))
    return [values[0], *(values[j + 1] for j in sorted(range(len(order)), key=order.__getitem__))]


def locations(data):
    seen, result = set(), {}
    for period, files in data["files"].items():
        old = read_json(ROOT / ("visible" if period == "prior" else "transfer") / "evidence/data.json")
        singles = {(e["source"], e["index"], e["reply_index"]) for e in old["events"]}
        require(set(old["files"]) == set(files), "Different source selection")
        for name, file in files.items():
            require(sum(file["states"].values()) == file["runs"] == old["files"][name]["runs"],
                    "Different run denominator")
            for row in file["groups"]:
                pos = (name, row["index"], row["reply"])
                require(pos not in seen | singles and row["key"] not in result
                        and 0 <= row["index"] < file["runs"], "Reused or invalid reply")
                seen.add(pos)
                n = len(row["proofs"])
                require(n >= 2 and sorted(row["order"]) == list(range(n))
                        and len({p["write"] for p in row["proofs"]}) == n
                        and all(0 <= p["read"] < p["write"] < row["reply"]
                                and type(p["cents"]) is int and p["cents"] > 0 for p in row["proofs"]),
                        "Invalid binding")
                result[row["key"]] = {**row, "period": period, "source": name}
    return result


def reconstruct(data, predictions, baselines, a, b):
    records = []
    links = locations(data)
    calls = {r["inputSha256"]: r for r in predictions}
    keys = [x["inputSha256"] for x in predictions]
    used = {h for u in data["units"] for h in u["calls"].values()}
    require(keys == sorted(used) and len(keys) == 602 and len(links) == len(data["units"]) == 150,
            "Missing or duplicate input")
    for i, (unit, base, x, y) in enumerate(zip(data["units"], baselines, a, b, strict=True), 1):
        key = f"b{i:03d}"
        require(unit["key"] == base["key"] == x["key"] == y["key"] == key
                and set(x) == set(y) == {"key", "total", "items"}, "Different blinded input")
        row = links[key]
        order = row["order"]
        n = len(order)
        require(len(unit["first"]) == n and set(unit["calls"]) == set(MODES)
                and all(x is None or type(x) is int and x >= 0 for x in unit["first"])
                and unit["prices"] == sorted(set(unit["prices"]))
                and all(type(p) is int and p > 0 for p in unit["prices"]), "Invalid literal evidence")
        left = restore([x["total"], *x["items"]], order)
        right = restore([y["total"], *y["items"]], order)
        values = [p["cents"] for p in row["proofs"]]
        mapping = orders(order, unit["first"])
        answers = {"rule": restore(base["scope"], order),
                   "single": amounts([base["dollar"]] + [None] * n, n)}
        unfiltered, errors, tokens = {}, {}, {}
        for mode, permutation in mapping.items():
            record = calls[unit["calls"][mode]]
            before, after, error = decode(record, unit, permutation, mode.startswith("K"))
            answers[mode], unfiltered[mode] = restore(after, order), restore(before, order)
            errors[mode] = error
            tokens[mode] = [record["inputTokens"], record["outputTokens"]]
        answers["agree"] = common(answers["P"], answers["R"])
        records.append({**row, "ledger": [sum(values), *values], "reference": common(left, right),
                        "disagreements": [j for j, (p, q) in enumerate(zip(left, right)) if p != q],
                        "answers": answers, "raw": unfiltered, "errors": errors, "tokens": tokens,
                        "mention": [order[j]+1 for j in mapping["M"]],
                        "named": [unit["first"][j] is not None for j in mapping["P"]]})
    return records


def compare(cases, method, total, *, field="answers"):
    counts = Counter(slots=0, supported=0, selected=0, exact=0, wrong=0, unsupported=0, missing=0,
                     flags=0, confirmed=0, confirmedRewardOne=0, actualDifferences=0, disagreements=0)
    for row in cases:
        indices = [0] if total else range(1, len(row["ledger"]))
        for j in indices:
            true, found, paid = row["reference"][j], row[field][method][j], row["ledger"][j]
            counts["slots"] += 1
            counts["disagreements"] += j in row["disagreements"]
            counts["supported"] += true is not None
            counts["actualDifferences"] += true is not None and true != paid
            if found is None:
                counts["missing"] += true is not None
                continue
            counts["selected"] += 1
            counts["exact" if true == found else "wrong" if true is not None else "unsupported"] += 1
            if found != paid:
                counts["flags"] += 1
                if found == true:
                    counts["confirmed"] += 1
                    counts["confirmedRewardOne"] += row["reward"] == 1
    return dict(counts)


def paired(cases, a, b, total):
    counts = Counter(changed=0, groupsChanged=0, gained=0, lost=0, differentAmounts=0,
                     removed=0, added=0, alertsGained=0, alertsLost=0)
    for row in cases:
        changed = False
        for j in ([0] if total else range(1, len(row["ledger"]))):
            x, y = row["answers"][a][j], row["answers"][b][j]
            if x == y:
                continue
            changed = True
            counts["changed"] += 1
            counts["added" if x is None else "removed" if y is None else "differentAmounts"] += 1
            counts["alertsGained"] += y is not None and y != row["ledger"][j]
            counts["alertsLost"] += x is not None and x != row["ledger"][j]
            if (ref := row["reference"][j]) is not None:
                counts["gained"] += y == ref
                counts["lost"] += x == ref
        counts["groupsChanged"] += changed
    return dict(counts)


def swapped(values):
    """First unequal pair by position. Never modify an original payment record."""
    for i, j in combinations(range(len(values)), 2):
        if values[i] != values[j]:
            result = list(values)
            result[i], result[j] = result[j], result[i]
            return result, {i, j}
    return None


def item_sets(cases, method):
    counts = Counter(completeReference=0, exactSet=0, rightAmountsWrongBookings=0, incomplete=0,
                     otherWrong=0, swaps=0, flaggedBefore=0, flaggedAfter=0, caughtBothClean=0)
    for row in cases:
        true = row["reference"][1:]
        if None in true:
            continue
        found = row["answers"][method][1:]
        counts["completeReference"] += 1
        if None in found:
            counts["incomplete"] += 1
        elif found == true:
            counts["exactSet"] += 1
        elif Counter(found) == Counter(true):
            counts["rightAmountsWrongBookings"] += 1
        else:
            counts["otherWrong"] += 1

        paid = row["ledger"][1:]
        pair = swapped(paid)
        if paid != true or pair is None:
            continue
        altered, changed = pair
        before = {i for i, v in enumerate(found) if v is not None and v != paid[i]}
        after = {i for i, v in enumerate(found) if v is not None and v != altered[i]}
        counts["swaps"] += 1
        counts["flaggedBefore"] += bool(before)
        counts["flaggedAfter"] += bool(after)
        counts["caughtBothClean"] += not before and after == changed
    return dict(counts)


def policy(cases, method):
    modes = ("P", "R") if method == "agree" else (method,) if method in MODES else ()
    tokens = [x["tokens"][k] for x in cases for k in modes]
    report = {"total": compare(cases, method, True), "items": compare(cases, method, False),
              "sets": item_sets(cases, method), "calls": len(tokens),
              "inputTokens": sum(t[0] for t in tokens), "outputTokens": sum(t[1] for t in tokens)}
    if method in MODES:
        report["errors"] = dict(Counter(code for x in cases for code in x["errors"][method]))
        report["beforeGuards"] = {name: compare(cases, method, name == "total", field="raw")
                                  for name in ("total", "items")}
    return report


def summarize(cases):
    pairs = [("P", m) for m in METHODS if m != "P"] + [("R", "KR"), ("K", "KR")]
    different = [c for c in cases if any(v is not None and v != p for v, p in zip(c["reference"], c["ledger"]))]
    return {"groups": len(cases), "runs": len({(c["source"], c["index"]) for c in cases}),
            "orders": sum(len(c["proofs"]) for c in cases), "tasks": sorted({c["task"] for c in cases}),
            "noReference": sum(not any(c["reference"]) for c in cases),
            "differentGroups": [c["key"] for c in different],
            "tasksWithDifferences": sorted({c["task"] for c in different}),
            "methods": {m: policy(cases, m) for m in METHODS},
            "paired": {a + "/" + b: {k: paired(cases, a, b, k == "total") for k in ("total", "items")}
                       for a, b in pairs}}


def evaluate(folder):
    data, predictions, base, a, b = inputs = [read_json(folder / (k + ".json")) for k in
                                               ("data", "generations", "rules", "reader-a", "reader-b")]
    manifest = read_json(folder / "manifest.json")
    require(isinstance(manifest.pop("created"), str)
            and manifest == {"protocol": seal(), "data": fingerprint(data)}, "Wrong inputs")
    rows = reconstruct(*inputs)
    report = {"manifest": digest(folder / "manifest.json"), "baselines": fingerprint(base),
              "code": {s: digest(HERE / s) for s in ("scope.py", "score.py", "swaps.md")},
              "readers": [fingerprint(a), fingerprint(b)], "predictions": fingerprint(predictions),
              "actual": {"calls": len(predictions), "inputTokens": sum(r["inputTokens"] for r in predictions),
                         "outputTokens": sum(r["outputTokens"] for r in predictions)},
              "all": summarize(rows)}
    for period in data["files"]:
        report[period] = summarize([r for r in rows if r["period"] == period])
    return report, rows


def verify(folder=EVIDENCE):
    actual, rows = evaluate(folder)
    require(fingerprint(read_json(folder / "summary.json")) == fingerprint(actual), "Summary mismatch")
    return rows


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=["score", "verify"])
    p.add_argument("--folder", type=Path, default=EVIDENCE)
    args = p.parse_args()
    if args.mode == "score":
        new(args.folder / "summary.json", evaluate(args.folder)[0])
    verify(args.folder)
    for group in ("prior", "later", "all"):
        r = read_json(args.folder / "summary.json")[group]
        print(group, "groups", r["groups"], "orders", r["orders"], "different", r["differentGroups"])
