"""Decompose parsing errors, sensitivity to order and application-level decision errors."""
from collections import Counter

from order_checks import sensitivity
from experiment import ACTIONS, MODES, VIEWS, decide, require, score


def correct_under_both(records):
    return {row["id"] for row in records if row["exact"]
            and all(o["exact"] for o in records if o["id"] == row["id"])}


def condition(rows, strategy):
    events = [r["results"][strategy][m] for r in rows for m in MODES]
    return {
        "decisions": len(events),
        "passed": sum(o["valid"] for o in events),
        "actionMatches": sum(o["target"] == o["action"] for o in events),
        "wrongPlanWithRightAction": sum(o["target"] == o["action"] and not o["valid"] for o in events),
        "invalidOutputs": sum(o["action"] == "invalid" for o in events),
        "badCommits": sum(o["action"] == "commit" and not o["valid"] for o in events),
        "overClarified": sum(o["action"] == "clarify" and not o["valid"] for o in events),
        "wrongEscalations": sum(o["action"] == "escalate" and not o["valid"] for o in events),
        "byTarget": {
            label: {
                "total": sum(o["target"] == label for o in events),
                "passed": sum(o["target"] == label and o["valid"] for o in events),
            } for label in ACTIONS},
        "byGoal": {m: sum(r["results"][strategy][m]["valid"] for r in rows) for m in MODES},
    }


def analyze(rows, view):
    selected = [r for r in rows if r["view"] == view]
    pairs = {r["pair"] for r in selected}
    ids = sorted({r["id"] for r in selected})
    passed = correct_under_both(selected)
    by_id = {i: [r for r in selected if r["id"] == i] for i in ids}
    require(all(len(items) == 2 and {e["order"] for e in items} == {0, 1}
                for items in by_id.values()), "Incomplete reversal")
    def all_valid(r):
        return all(o["valid"] for o in r["results"]["common"].values())
    return {
        "n": len(ids), "meanings": len(pairs), "bothOrdersExact": len(passed),
        "notExactInBothOrders": sorted(set(ids) - passed),
        "bothFormsBothOrders": sum(all(r["exact"] for r in selected if r["pair"] == p) for p in pairs),
        "allGoalsBothOrders": sum(all(all_valid(r) for r in items) for items in by_id.values()),
        "sensitiveToOrder": [i for i, (a, b) in by_id.items() if a["pred"] != b["pred"]],
        "byOrderExact": [sum(r["exact"] for r in selected if r["order"] == order) for order in (0, 1)],
        "calls": len(selected), "exact": sum(r["exact"] for r in selected),
        "invalid": sum(not r["pred"] for r in selected),
        "missOnly": sum(bool(r["pred"]) and bool(r["missingWorlds"]) and not r["addedWorlds"] for r in selected),
        "addedOnly": sum(bool(r["addedWorlds"]) and not r["missingWorlds"] for r in selected),
        "mixed": sum(bool(r["addedWorlds"] and r["missingWorlds"]) for r in selected),
        "wrongSetAllGoalsPassed": sum(not r["exact"] and all_valid(r) for r in selected),
        "wrongSetValidDecisions": sum(o["valid"] for r in selected if not r["exact"]
                                     for o in r["results"]["common"].values()),
        "usage": {k: sum(r[k] for r in selected) for k in ("inferenceMs", "inputTokens", "outputTokens")},
        "policies": {k: condition(selected, k) for k in ("common", "ask_multi", "first")},
    }


def summarize(dataset, records):
    scored = score(dataset, records)
    report = {}
    for split in ("dev", "test"):
        sample = [r for r in scored if r["split"] == split]
        a, b = [correct_under_both([r for r in sample if r["view"] == v]) for v in VIEWS]
        distribution = Counter(decide(row["worlds"], m)["action"] for row in dataset[split] for m in MODES)
        views = {v: analyze(sample, v) for v in VIEWS}
        for key, view in views.items():
            view["reversalChecks"] = sensitivity([r for r in sample if r["view"] == key], dataset[split])
            require(view["calls"] == sum(view[k] for k in ("invalid", "missOnly", "addedOnly", "mixed", "exact")),
                    "Missing extraction category")
            common = view["policies"]["common"]
            require(view["wrongSetValidDecisions"] + 3 * view["exact"] == common["passed"],
                    "Exact interpretation did not produce an accepted decision")
            for item in view["policies"].values():
                require(sum(item[k] for k in ("passed", "invalidOutputs", "badCommits", "overClarified",
                                              "wrongEscalations")) == item["decisions"], "Missing outcome")
        report[split] = {
            **views,
            "bothOrdersExactDelta": {"gain": sorted(b-a), "loss": sorted(a-b)},
            "referenceOneOrder": {k: distribution[k] for k in ACTIONS},
            "alwaysAskTwoOrders": 2 * distribution["clarify"],
            "referenceAllGoalsTwoOrders": 2 * sum(distribution.values()),
        }
    return report
