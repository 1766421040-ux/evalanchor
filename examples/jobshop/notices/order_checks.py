"""Account for two orderings of the same letter menu. Never mix different notices."""
from collections import Counter

from experiment import MODES, outcome, policy, require


def choose(left, right, rule, mode):
    if rule in ("ordinary", "reversed"):
        row = left if rule == "ordinary" else right
        return policy(row["pred"], mode, "common", row["menu"])
    require(rule in ("union", "ask_if_different"), "Unknown aggregation")
    if not left["pred"] or not right["pred"]:
        return {"action": "invalid", "plan": None}
    if rule == "ask_if_different" and left["pred"] != right["pred"]:
        return {"action": "clarify", "plan": None}
    union = sorted(set(left["pred"]) | set(right["pred"]))
    return policy(union, mode, "common", left["menu"])


def sensitivity(sample, notices):
    pairs = {(r["id"], r["order"]): r for r in sample}
    require(len(pairs) == len(sample) == 2 * len(notices), "Incomplete sensitivity table")
    results = {}
    for method in ("ordinary", "reversed", "union", "ask_if_different"):
        need_both = method in ("union", "ask_if_different")
        passed, failed, cost = [], Counter(), 0
        for item in notices:
            left, right = (pairs[item["id"], k] for k in (0, 1))
            cost += 2 if need_both else 1
            for mode in MODES:
                decision = choose(left, right, method, mode)
                result = outcome(item["worlds"], mode, decision)
                if result["valid"]:
                    passed.append([item["id"], mode])
                else:
                    failed[result["action"]] += 1
        results[method] = {
            "calls": cost,
            "scored": len(passed) + sum(failed.values()),
            "passed": len(passed),
            "incorrectByAction": {k: failed[k] for k in ("commit", "clarify", "escalate", "invalid")},
            "passKeys": passed,
        }
    for summary in results.values():
        require(summary["scored"] == 3 * len(notices), "Dropped objective")
        gains = [p for p in summary["passKeys"] if p not in results["ordinary"]["passKeys"]]
        losses = [p for p in results["ordinary"]["passKeys"] if p not in summary["passKeys"]]
        summary.update(gainedVsOrdinary=gains, lostVsOrdinary=losses)
    for summary in results.values():
        del summary["passKeys"]
    return results
