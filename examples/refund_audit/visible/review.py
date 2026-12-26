"""Reconstruct the first delimiter protocol and compare the two readings by event position."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from visible.run_visible import EVIDENCE, HERE, OLD, locked, panel, review_files, verify
from visible.score_visible import routes, segment
from collect import read_json, require
from metrics import index_reviews, reference


def initial(originals=None):
    locked()
    history = read_json(HERE / "amendment.json")
    before = history["initial"]
    encoded = (json.dumps(before, ensure_ascii=False, indent=2) + "\n").encode()
    require(sha256(encoded).hexdigest() == history["initialSha256"], "Original lock mismatch")
    now = read_json(HERE / "lock.json")
    require(set(history["edits"]) == {"design.json", "panel.py", "score_visible.py"}, "Unexpected edits")
    for name, edits in history["edits"].items():
        source = (HERE / name).read_text(encoding="utf-8")
        for old, new in reversed(edits):
            require(source.count(new) == 1, "Cannot undo recorded edit")
            source = source.replace(new, old)
        now["sha256"][name] = sha256(source.encode()).hexdigest()
    now["created"] = before["created"]
    require(now == before, "Could not reconstruct the original protocol")
    if originals is not None:
        data, _, _ = panel.build(originals, suffix_compat=False)
        require(len(data["events"]) == history["beforeCount"]
                and data["packetSha256"] == history["rawPacketSha256"], "First review packet changed")
    return history["beforeCount"]


def position(source, index, event):
    return (source, index, event["read_index"], event["write_index"], event["reply_index"],
            event["operation"], event["tool_cents"])


def comparisons(data, calls):
    """Join old and new reviews only at exactly matching ledger positions."""
    prior = read_json(OLD / "audit.json")
    a, b = [index_reviews(r, prior["uniqueReplies"]) for r in review_files(OLD)]
    count = sum(not u["reuse"] for u in data["units"])
    c, d = [index_reviews(r, count) for r in review_files(EVIDENCE)]
    old = {}
    for group in prior["files"]:
        for run in group["runs"]:
            for item in run["comparisons"]:
                address = position(group["source"], run["index"], item)
                require(address not in old, "Duplicate original event")
                old[address] = item["key"]
    labels = {}
    for u, call in zip(data["units"], calls, strict=True):
        x, y = (a, b) if u["reuse"] else (c, d)
        k = u["review"]
        require(u["key"] == call["key"], "Prediction order mismatch")
        answers, routed, status = routes(u, call)
        labels[u["key"]] = {"key": u["key"], "answers": answers, "routed": routed, "status": status,
                            "consensus": reference(x[k], y[k])[1]}
    rows = []
    for event in data["events"]:
        address = position(event["source"], event["index"], event)
        key = old.pop(address, None)
        rows.append({**labels[event["key"]], "hadRaw": key is not None,
                     "rawConsensus": reference(a[key], b[key])[1] if key else None})
    require(not old, "Unmatched prior positions")
    return rows


def payload():
    summary = verify()
    data = read_json(EVIDENCE / "data.json")
    calls = read_json(EVIDENCE / "generations.json")
    rows = comparisons(data, calls)
    # Supplement the frozen summary in memory to expose the scan.py defaults.
    strict = [{**e, **r} for e, r in zip(data["events"], rows, strict=True)
              if e["strict"] and e["format"] != "suffix_only"]
    summary["sections"]["strictBoth"] = segment(strict, {c["key"]: c for c in calls})
    require(summary["sections"]["primary"]["linked"] == initial(), "Denominator drift")
    return {"summary": summary, "data": data, "rows": rows}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--originals", type=Path)
    args = parser.parse_args()
    if args.originals:
        initial(args.originals)
    packet = payload()
    print("Linked under the initial format:", packet["summary"]["sections"]["primary"]["linked"])
    amounts = {u["key"]: u["prices"] for u in packet["data"]["units"]}
    for event, result in zip(packet["data"]["events"], packet["rows"], strict=True):
        if result["hadRaw"] and result["rawConsensus"] != result["consensus"]:
            print("Changed text consensus:", event["source"], event["index"], event["reply_index"])
        if result["consensus"] is not None and result["consensus"] not in amounts[event["key"]]:
            print("Not a literal USD match:", event["source"], event["index"], event["reply_index"])
