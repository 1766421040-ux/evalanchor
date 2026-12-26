"""Follow-up after the failed multi-select trial. Compute matched, order-specific counts."""
from __future__ import annotations

from collections import Counter
import re

from engine import MODES, WINDOWS
from experiment import (ACTIONS, canonical, fingerprint, outcome, permutation, policy, require)
from transfer.contracts import ARMS, ask, decode


def check_data(fresh, original):
    require(type(fresh) is list and len(fresh) == 32, "Expected 16 pairs")
    original_text = {r["message"] for rs in original.values() for r in rs}
    original_sets = {tuple(r["worlds"]) for rs in original.values() for r in rs}
    groups = {}
    for i, row in enumerate(fresh, 1):
        require(set(row) == {"id", "pair", "message", "worlds"} and row["id"] == f"t{i:02d}"
                and re.fullmatch(r"q(?:0[1-9]|1[0-6])", row["pair"]), "Malformed fresh item")
        worlds = row["worlds"]
        require(type(worlds) is list and worlds and all(type(w) is int and w in range(len(WINDOWS)) for w in worlds)
                and worlds == sorted(set(worlds)) and (len(worlds) == 1 or tuple(worlds) not in original_sets),
                "Invalid or recycled multi-calendar label")
        require(groups.setdefault(row["pair"], tuple(worlds)) == tuple(worlds), "Mismatched paired labels")
        require(type(row["message"]) is str and row["message"].strip() and row["message"] not in original_text,
                "Duplicate or missing message")
        original_text.add(row["message"])
    require(len(groups) == len(set(groups.values())) == 16 and sum(len(v) == 1 for v in groups.values()) == 8
            and set(Counter(r["pair"] for r in fresh).values()) == {2}, "Unexpected group counts")


def trials(fresh, original):
    check_data(fresh, original)
    grid = [("A", 0), ("B", 0), ("C", 0), ("A", 1), ("B", 1)]
    for split, items in (("fresh", fresh), ("seen", original["test"])):
        for i, item in enumerate(items):
            offset = i % len(grid)
            for arm, order in (grid[offset:] + grid[:offset] if split == "fresh" else [("C", 0)]):
                menu = [] if arm == "C" else permutation("transfer/" + item["pair"], order)
                request = ask(arm, item["message"], menu)
                yield {"id": item["id"], "arm": arm, "split": split, "order": order,
                       "menu": menu, "inputSha256": fingerprint(request)}, request


def validate_row(row, ident, request):
    require(set(row) == set(ident) | {"finish", "raw", "inputTokens", "outputTokens", "promptSha256", "inferenceMs"}
            and all(canonical(row[k]) == canonical(v) for k, v in ident.items()), "Unexpected trial")
    require(type(row["raw"]) is str and row["finish"] in ("stop", "length")
            and re.fullmatch("[0-9a-f]{64}", row["promptSha256"]), "Malformed model receipt")
    require(all(type(row[k]) is int and row[k] > 0 for k in ("inputTokens", "outputTokens", "inferenceMs"))
            and row["outputTokens"] <= request["generation"]["max_tokens"], "Invalid token count")


def scored(fresh, original, records):
    by_id = {r["id"]: r for r in [*fresh, *original["test"]]}
    rows = []
    for (ident, request), row in zip(trials(fresh, original), records, strict=True):
        validate_row(row, ident, request)
        item = by_id[row["id"]]
        worlds = item["worlds"]
        for arm in (("B", "B_prime") if row["arm"] == "B" else (row["arm"],)):
            pred, program = decode(row, arm)
            decisions = {m: outcome(worlds, m, policy(pred, m, "common", row["menu"])) for m in MODES}
            require(worlds != pred or all(d["valid"] for d in decisions.values()), "Exact interpretation failed")
            rows.append({**row, "arm": arm, "program": program, "pred": pred, "exact": pred == worlds,
                         "pair": item["pair"], "novel": row["split"] == "fresh" and len(worlds) > 1, "actions": decisions})
    return rows


def summarize(rows):
    groups = {key for key, count in Counter(r["pair"] for r in rows).items() if count == 2}
    decisions = [r["actions"][m] for r in rows for m in MODES]
    bad = Counter(d["action"] for d in decisions if not d["valid"])
    return {
        "n": len(rows), "pairs": len(groups), "exact": sum(r["exact"] for r in rows),
        "bothForms": sum(all(r["exact"] for r in rows if r["pair"] == p) for p in groups),
        "invalid": sum(not r["pred"] for r in rows),
        "novelExact": sum(r["novel"] and r["exact"] for r in rows),
        "novelMessages": sum(r["novel"] for r in rows),
        "passed": sum(d["valid"] for d in decisions), "decisions": len(decisions),
        "byAction": {k: {"passed": sum(d["target"] == k and d["valid"] for d in decisions),
                         "total": sum(d["target"] == k for d in decisions)} for k in ACTIONS},
        "byGoal": {m: sum(r["actions"][m]["valid"] for r in rows) for m in MODES},
        "incorrect": {k: bad[k] for k in (*ACTIONS, "invalid")},
        "labelRightPlanWrong": sum(d["target"] == d["action"] and not d["valid"] for d in decisions),
        "failed": sorted(r["id"] for r in rows if not r["exact"]),
        "calls": sum(r["arm"] != "B_prime" for r in rows),
        **{k: sum(r[k] for r in rows if r["arm"] != "B_prime")
           for k in ("inputTokens", "outputTokens", "inferenceMs")},
    }


def compare(a, b):
    require([r["id"] for r in a] == [r["id"] for r in b], "Unpaired comparison")
    left, right = [{r["id"] for r in rs if r["exact"]} for rs in (a, b)]
    old, new = [{(r["id"], m) for r in rs for m in MODES if r["actions"][m]["valid"]} for rs in (a, b)]
    return {"gainedSets": sorted(right - left), "lostSets": sorted(left - right),
            "gainedDecisions": len(new - old), "lostDecisions": len(old - new)}


def report(fresh, original, records):
    all_rows = scored(fresh, original, records)
    rows = [r for r in all_rows if r["split"] == "fresh"]
    results = {"seenC": summarize([r for r in all_rows if r["split"] == "seen"])}
    subsets = {}
    for order in (0, 1):
        selected = {k: [r for r in rows if r["order"] == order and r["arm"] == k]
                    for k in ARMS if order == 0 or k != "C"}
        require(all(len(group) == 32 for group in selected.values()), "Dropped calls")
        subsets[order] = selected
        summary = {k: summarize(rs) for k, rs in selected.items()}
        paired = [(x, y) for x, y in zip(selected["B"], selected["B_prime"], strict=True)
                  if x["pred"] and y["pred"]]
        summary["B_to_B_prime"] = compare(selected["B"], selected["B_prime"])
        summary["bothFieldsUsable"] = {k: summarize([r[i] for r in paired]) for i, k in enumerate(("B", "B_prime"))}
        summary["alwaysClarify"] = summary["A"]["byAction"]["clarify"]["total"]
        if order == 0:
            summary["A_to_C"] = compare(selected["A"], selected["C"])
            summary["B_prime_to_C"] = compare(selected["B_prime"], selected["C"])
        results["ordinary" if order == 0 else "reversed"] = summary
    results["bothOrders"] = {}
    for arm in ("A", "B", "B_prime"):
        items = list(zip(subsets[0][arm], subsets[1][arm], strict=True))
        require(all(x["id"] == y["id"] for x, y in items), "Wrong reversal")
        results["bothOrders"][arm] = {
            "exact": sum(a["exact"] and b["exact"] for a, b in items),
            "differentPrediction": sum(a["pred"] != b["pred"] for a, b in items),
            "bothForms": sum(all(a["exact"] and b["exact"] for a, b in items if a["pair"] == p)
                             for p in {a["pair"] for a, _ in items}),
            "passed": sum(a["actions"][m]["valid"] and b["actions"][m]["valid"] for a, b in items for m in MODES)}
    return results
