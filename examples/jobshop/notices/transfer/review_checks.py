"""Rebuild the pre-review lock and report a sensitivity check without changing labels."""
from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from engine import MODES, decide
from experiment import fingerprint, outcome, policy, require
from transfer.reproduce import EVIDENCE, HERE, SEAL, SOURCE, digest, read, verify
from transfer.study import compare, scored, summarize, trials


def check_review(fresh, original):
    review = read(HERE / "review.json")
    new = read(SOURCE)
    before = review["firstSource"]
    reviewed = review["oldFile"]
    require(reviewed == "study.py", "Unexpected source under review")
    old_text = (HERE / reviewed).read_text(encoding="utf-8")
    for old, final in review["edits"]:
        require(old_text.count(final) == 1, "Failed to reverse the correction")
        old_text = old_text.replace(final, old)
    restored = {**new["sha256"], reviewed: sha256(old_text.encode()).hexdigest()}
    require(before["sha256"] == restored and before["parentLock"] == new["parentLock"],
            "The correction must not touch other files")
    first = review["firstData"]
    serialized = json.dumps(before, ensure_ascii=False, indent=2) + "\n"
    require(first["sourceLock"] == sha256(serialized.encode()).hexdigest()
            and first["sha256"] == read(SEAL)["sha256"], "Unexpected change to test material")
    requests = [(r, fingerprint(i)) for r, i in trials(fresh, original)]
    require(len(requests) == 208 and fingerprint(requests) == review["orderedTrialHash"],
            "Predictions were not requested in the original order")
    times = [before["created"], first["created"], review["reviewed"], new["created"], read(SEAL)["created"],
             read(EVIDENCE / "manifest.json")["created"]]
    require(times == sorted(times), "Inconsistent local timestamps")


def selected(rows, key, order=0):
    return [row for row in rows if row["split"] == "fresh" and row["arm"] == key and row["order"] == order]


def alternate(rows):
    """Accepting reservations need not mean immediately available at hour 5.

    This reading breaks the equivalence in pair q06. Do not compute a paired
    paraphrase score or a novel-set count under this interpretation.
    """
    possible = [2, 3, 4, 5, 6, 7]
    require(all(decide(possible, m)["action"] == "clarify" for m in MODES), "Unexpected reference")
    changed = []
    for row in rows:
        if row["id"] == "t07":
            actions = {m: outcome(possible, m, policy(row["pred"], m, "common", row["menu"])) for m in MODES}
            row = {**row, "actions": actions, "exact": row["pred"] == possible}
        changed.append(row)
    return changed


def compact(rows):
    s = summarize(rows)
    return {"exact": s["exact"], "passed": s["passed"], "incorrect": s["incorrect"],
            "alwaysClarify": s["byAction"]["clarify"]["total"]}


def diagnostics():
    fresh, old, receipts, stats = verify()
    check_review(fresh, old)
    require(next(r for r in fresh if r["id"] == "t07")["worlds"] == [6], "Unexpected reference")
    rows = scored(fresh, old, receipts)
    alt = alternate(rows)
    results = {}
    for order, key in enumerate(("ordinary", "reversed")):
        result = {}
        for arm in ("A", "B", "B_prime", "C"):
            if order and arm == "C":
                continue
            subset = selected(rows, arm, order)
            require(summarize(subset) == stats[key][arm], "Summary changed")
            result[arm] = {"published": compact(subset), "allowReservation": compact(selected(alt, arm, order)),
                           "allGoalsRightWithWrongSet": sum(not r["exact"] and all(
                               d["valid"] for d in r["actions"].values()) for r in subset),
                           "silentErrors": [r["id"] for r in subset if not r["exact"] and all(
                               d["valid"] for d in r["actions"].values())],
                           "wrongCommit": [[r["id"], m] for r in subset for m, d in r["actions"].items()
                                           if d["action"] == "commit" and not d["valid"]]}
        for a, b in [("B", "B_prime")] + ([] if order else [("A", "C")]):
            result[a + "_to_" + b] = compare(selected(alt, a, order), selected(alt, b, order))
        results[key] = result
    return results


if __name__ == "__main__":
    print(json.dumps(diagnostics(), ensure_ascii=False, indent=2))
