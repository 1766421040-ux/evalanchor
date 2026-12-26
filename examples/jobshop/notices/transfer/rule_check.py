"""Extra, non-primary grammar baseline. Neither the rule nor the controller reads a label."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from engine import MODES, WINDOWS
from experiment import canonical, outcome, policy, require
from transfer import rules
from transfer.reproduce import HERE, data, digest
from transfer.study import check_data, summarize

FROZEN = "ebbd10754f6f42febf2db589fd9daccb4d29326db0a035c6eab7b859f5cc71fc"


def evaluate(items, is_new):
    predictions = [rules.predict(item["message"]) for item in items]
    rows = []
    for item, pred in zip(items, predictions, strict=True):
        require(sorted(set(pred)) == pred and all(type(v) is int and 0 <= v < len(WINDOWS) for v in pred),
                "Bad prediction")
        truth = item["worlds"]
        decisions = {m: outcome(truth, m, policy(pred, m, "common", [])) for m in MODES}
        rows.append({"id": item["id"], "pair": item["pair"], "exact": pred == truth, "pred": pred,
                     "actions": decisions, "novel": is_new and len(truth) > 1,
                     "arm": "rule", "inputTokens": 0, "outputTokens": 0, "inferenceMs": 0})
    summary = summarize(rows)
    for field in ("calls", "inputTokens", "outputTokens", "inferenceMs"):
        del summary[field]
        for row in rows:
            row.pop(field, None)
    return {"summary": summary, "predictions": rows}


def results():
    require(digest(HERE / "rules.py") == FROZEN and rules.WINDOWS == WINDOWS, "Wrong grammar")
    fresh, old = data()
    check_data(fresh, old)
    return {"grammarSha256": FROZEN, "new": evaluate(fresh, True), "development": evaluate(old["test"], False)}


if __name__ == "__main__":
    print(canonical(results()))
