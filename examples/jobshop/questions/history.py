"""What if the old notices had a truthful follow-up status API?

The archived model output changes only the prior on the eight possible
calendars. A simulated API knows the actual status, not the text label.
"""
from __future__ import annotations

from collections import Counter
from fractions import Fraction
from pathlib import Path
import sys

from planner import plan, walk

NOTICES = Path(__file__).resolve().parents[1] / "notices"
sys.path.insert(1, str(NOTICES))
from engine import MODES, WINDOWS, decide, validate
from experiment import load_json, outcome, policy
from transfer.contracts import decode

MASKS = tuple(sum(1 << (t-4) for t in range(*window)) if window else 0 for window in WINDOWS)


def follow(mode, hint):
    def terminal(left):
        selected = [MASKS.index(mask) for mask in left]
        decision = decide(selected, mode)
        return None if decision["action"] == "clarify" else decision["action"]

    # Half of the prior mass stays uniform even for a confident prediction.
    weights = None
    if hint:
        weights = {w: len(hint) + len(MASKS) * (i in hint) for i, w in enumerate(MASKS)}
    return plan(MASKS, terminal, weights=weights)


def check(tree, mode, actual):
    action, left, trace = walk(tree, lambda q: bool(q & MASKS[actual]))
    selected = [MASKS.index(mask) for mask in left]
    decision = decide(selected, mode)
    if (actual not in selected or decision["action"] != action
            or not validate(selected, mode, decision) or not validate([actual], mode, decision)):
        raise ValueError("invalid follow-up result")
    return {"slots": [q.bit_length()+3 for q, _ in trace], "action": action}


def replay():
    source = NOTICES / "transfer"
    items = load_json((source / "fresh.json").read_bytes())
    raw = load_json((source / "evidence/generations.json").read_bytes())
    answers = {x["id"]: decode(x, "B_prime")[0] for x in raw
               if x["split"] == "fresh" and x["order"] == 0 and x["arm"] == "B"}
    if len(items) != len(answers) or len(items) != 32:
        raise ValueError("incomplete notice archive")
    no_hint = {mode: follow(mode, []) for mode in MODES}
    output = {}
    earlier_error = Counter()
    weighted = [Fraction(), Fraction()]
    pairs = Counter()
    verified = 0
    for item in items:
        ref, idx = item["worlds"], item["id"]
        hint = answers[idx]
        rows = {}
        for mode in MODES:
            direct = outcome(ref, mode, policy(hint, mode, "common", []))
            if not direct["valid"]:
                earlier_error[direct["action"]] += 1
            guided = follow(mode, hint)
            for actual in ref:
                unweighted = check(no_hint[mode], mode, actual)
                result = check(guided, mode, actual)
                verified += 1
                n, m = len(unweighted["slots"]), len(result["slots"])
                weighted[0] += Fraction(n, len(ref))
                weighted[1] += Fraction(m, len(ref))
                pairs["shorter" if m < n else "longer" if m > n else "tie"] += 1
                if not direct["valid"] and direct["action"] == "commit":
                    rows[f"{mode}/{actual}"] = {"uniform": unweighted, "hint": result}
        if rows:
            output[idx] = rows
    return {"oldErrors": dict(earlier_error), "resolvedPathsPerMethod": verified,
            "meanCallsUniform": str(weighted[0]/(len(items)*len(MODES))),
            "meanCallsHint": str(weighted[1]/(len(items)*len(MODES))),
            "unweightedPairs": dict(pairs), "formerWrongCommits": output}
