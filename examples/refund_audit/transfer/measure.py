"""Compare the same final-answer policies on new simulator files. No model training or tuning."""
from __future__ import annotations

from collections import Counter
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from collect import fingerprint, read_json, require
from metrics import index_reviews, reference
from visible.score_visible import routes, segment, validate

HERE = ROOT / "transfer"


def evaluate(group, calls):
    stats = segment(group, calls)
    # Reuse exactly the frozen cascade scorer with a narrower fallback policy.
    restricted = [{**g, "routed": g["narrow"],
                   "answers": {**g["answers"], "cascade": g["answers"]["onePrice"]}} for g in group]
    smaller = segment(restricted, calls)
    stats["methods"]["onePrice"] = smaller["methods"]["cascade"]
    stats["usage"]["onePrice"] = smaller["usage"]["cascade"]
    known = [g for g in group if g["consensus"] is not None and g["consensus"] != g["tool_cents"]]
    stats["distinctTaskIdsWithDifference"] = len({g["task"] for g in known if g["task"] is not None})
    stats["unknownTaskWithDifference"] = sum(g["task"] is None for g in known)
    stats["distinctInputs"] = len({g["key"] for g in group})
    stats["runsWithLink"] = len({(g["source"], g["index"]) for g in group})
    stats["paired"] = {}
    for left, right in (("model", "cascade"), ("cascade", "onePrice")):
        counts = Counter(identical=0, newAmount=0, lostAmount=0, replacedAmount=0,
                         exactGained=0, exactLost=0, supportedAlertGained=0, supportedAlertLost=0,
                         otherAlertGained=0, otherAlertLost=0)
        for g in group:
            x, y = g["answers"][left], g["answers"][right]
            if x == y:
                counts["identical"] += 1
                continue
            counts["newAmount" if x is None else "lostAmount" if y is None else "replacedAmount"] += 1
            truth, ledger = g["consensus"], g["tool_cents"]
            for a, b, direction in ((x, y, "Lost"), (y, x, "Gained")):
                if a is not None:
                    if a == truth:
                        counts["exact" + direction] += 1
                    if a != ledger:
                        counts[("supportedAlert" if a == truth else "otherAlert") + direction] += 1
        stats["paired"][left + "/" + right] = dict(counts)
    return stats


def reconstruct(data, outputs, readers):
    specs = read_json(HERE / "selection.json")
    names = [s["name"] for s in specs]
    require(sorted(data["files"]) == sorted(names) and len(names) == len(set(names)) == 8,
            "Unexpected source set")
    units = data["units"]
    a, b = [index_reviews(x, len(units)) for x in readers]
    calls, results = {}, {}
    prior = {u["inputSha256"] for u in read_json(ROOT / "visible/evidence/data.json")["units"]}
    for i, (u, r) in enumerate(zip(units, outputs, strict=True), 1):
        key = u["key"]
        require(key == f"a{i:04d}" and u["seen"] is (u["inputSha256"] in prior), "Wrong unit")
        validate(r, u)
        calls[key] = r
        answers, routed, status = routes(u, r)
        narrow = routed and len(u["prices"]) == 1
        answers["onePrice"] = answers["model"] if narrow else u["context"]
        results[key] = {"status": status, "routed": routed, "narrow": narrow, "answers": answers,
                        "consensus": reference(a[key], b[key])[1], "seen": u["seen"]}
    require(len({r["inputSha256"] for r in outputs}) == len(units), "Duplicate input")
    events = data["events"]
    require(set(results) == {e["key"] for e in events}, "Unmatched event")
    require(len({(e["source"], e["index"], e["reply_index"]) for e in events}) == len(events),
            "Duplicate assistant reply")
    for e in events:
        require(e["source"] in names and e["operation"] in
                {"cancel_reservation", "update_reservation_flights", "update_reservation_baggages"}
                and all(type(e[k]) is int for k in ("index", "read_index", "write_index", "reply_index", "tool_cents"))
                and 0 <= e["index"] < data["files"][e["source"]]["runs"]
                and 0 <= e["read_index"] < e["write_index"] < e["reply_index"] and e["tool_cents"] > 0
                and e["format"] in ("plain", "stripped")
                and (e["reward"] is None or type(e["reward"]) is int and e["reward"] in (0, 1)),
                "Invalid event coordinates")
    for k, f in data["files"].items():
        require(f["linked"] == sum(e["source"] == k for e in events)
                and f["runs"] == sum(f["states"].values()), "Coverage denominator changed")
    return [{**e, **results[e["key"]]} for e in events], calls


def report(data, outputs, readers):
    rows, calls = reconstruct(data, outputs, readers)
    return {"inputs": fingerprint(data), "predictions": fingerprint(outputs),
            "reviewers": [fingerprint(x) for x in readers],
            "disagreements": sorted(x["key"] for x, y in zip(*readers, strict=True) if x != y),
            "all": evaluate(rows, calls),
            "withoutPriorText": evaluate([g for g in rows if not g["seen"]], calls),
            "byFile": {k: evaluate([g for g in rows if g["source"] == k], calls) for k in data["files"]}}
