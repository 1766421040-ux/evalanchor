"""Compare exact stated amounts on linked replies. Preserve uncertainty and unsupported rows."""
from __future__ import annotations

from collections import Counter
import re

from collect import METHODS, OPERATIONS, PLAN, LOOKUP, fingerprint, require, sources

STATES = {"explicit", "none", "unclear"}


def cents(x):
    return type(x) is int and 0 < x <= 10**17


def index_reviews(rows, count):
    answers = {}
    require(type(rows) is list and len(rows) == count, "Wrong review count")
    for r in rows:
        require(type(r) is dict and set(r) == {"key", "label", "cents"} and r["label"] in STATES
                and isinstance(r["key"], str) and r["key"] not in answers, "Invalid or repeated review")
        require(cents(r["cents"]) if r["label"] == "explicit" else r["cents"] is None,
                "Invalid review amount")
        answers[r["key"]] = r
    require(set(answers) == {f"a{i:04d}" for i in range(1, count + 1)}, "Unexpected review keys")
    return answers


def reference(a, b):
    if a["label"] == b["label"] == "explicit" and a["cents"] == b["cents"]:
        return "supported", a["cents"]
    if a["label"] != "explicit" and b["label"] != "explicit":
        return "neither", None
    return "disputed", None


def validate(data):
    require(set(data) == {"files", "uniqueReplies", "packetSha256"}
            and re.fullmatch("[a-f0-9]{64}", data["packetSha256"])
            and type(data["uniqueReplies"]) is int and data["uniqueReplies"] > 0, "Invalid packet")
    used = set()
    for spec, file in zip(sources(), data["files"], strict=True):
        require(set(file) == {"source", "runs"} and file["source"] == spec["name"] and file["runs"],
                "Source order mismatch")
        for i, run in enumerate(file["runs"]):
            require(set(run) == {"index", "reward", "sameMessagesAs", "original", "originalState",
                                 "alignmentState", "rejected", "comparisons"}
                    and type(run["index"]) is int and run["index"] == i, "Invalid simulation row")
            require(run["reward"] is None or type(run["reward"]) is int and run["reward"] in (0, 1),
                    "Invalid stored reward")
            require({run["originalState"], run["alignmentState"]} <= {"evaluated", "unsupported"},
                    "Unknown protocol status")
            require(all(k != "ready" and re.fullmatch("[a-z_]+", k) and type(v) is int and v > 0
                        for k, v in run["rejected"].items()), "Invalid exclusion counts")
            original = run["original"]
            if original is not None:
                require(set(original) == set(LOOKUP) | {"reply_cents", "linked"}
                        and type(original["linked"]) is bool and type(original["reply_cents"]) is int
                        and original["reply_cents"] >= 0 and cents(original["tool_cents"]), "Bad original")
            seen = set()
            for c in run["comparisons"]:
                require(set(c) == set(METHODS) | set(LOOKUP) | {"originalMatch", "reason", "start", "end", "key", "operation"}
                        and c["operation"] in OPERATIONS and all(type(c[k]) is int for k in LOOKUP)
                        and 0 <= c["read_index"] < c["write_index"] < c["reply_index"]
                        and c["reply_index"] not in seen and cents(c["tool_cents"]), "Invalid ledger anchor")
                seen.add(c["reply_index"])
                require(all(c[k] is None or cents(c[k]) or (k == "legacyText" and type(c[k]) is int and c[k] == 0)
                            for k in METHODS), "Invalid price")
                require(c["originalMatch"] is (original is not None and all(c[k] == original[k] for k in LOOKUP)),
                        "Original lookup reference changed")
                require(not c["originalMatch"] or c["legacyText"] == original["reply_cents"], "Original text changed")
                require(re.fullmatch("[a-z_]+", c["reason"]) and (c["reason"] == "ready") == (c["context"] is not None),
                        "Invalid context reason")
                if c["context"] is not None:
                    require(type(c["start"]) is type(c["end"]) is int and 0 <= c["start"] < c["end"] <= 8192,
                            "Missing price location")
                else:
                    require(c["start"] is None and c["end"] is None, "Invalid price location")
                used.add(c["key"])
            require(original is None or original["linked"] == any(c["originalMatch"] for c in run["comparisons"]),
                    "Original alignment mismatch")
    require(used == {f"a{i:04d}" for i in range(1, data["uniqueReplies"]+1)}, "Missing review anchors")


def matched(row, method):
    return row["status"] == "supported" and row[method] == row["amount"]


def summarize(files, a, b):
    runs = [(f["source"], r) for f in files for r in f["runs"]]
    rejects = Counter()
    old, rows = [], []
    for source, run in runs:
        rejects.update(run["rejected"])
        location = {"source": source, "index": run["index"], "reward": run["reward"]}
        if run["original"] is not None:
            old.append({**location, **run["original"]})
        for c in run["comparisons"]:
            status, amount = reference(a[c["key"]], b[c["key"]])
            rows.append({**location, **c, "status": status, "amount": amount})
    original = {"runs": len(old), "different": sum(r["reply_cents"] != r["tool_cents"] for r in old),
                "outsideAlignment": sum(not r["linked"] for r in old),
                "unsupported": sum(r["originalState"] != "evaluated" for _, r in runs)}
    stats = {}
    for method in METHODS:
        hits = [r for r in rows if r[method] is not None]
        diff = [r for r in hits if r[method] != r["tool_cents"]]
        stats[method] = {
            "runs": len({(r["source"], r["index"]) for r in hits}), "extracted": len(hits),
            "exact": sum(matched(r, method) for r in hits),
            "differentFromReaders": sum(r["status"] == "supported" and r[method] != r["amount"] for r in hits),
            "withoutJointSupport": sum(r["status"] != "supported" for r in hits),
            "neitherReaderFoundTotal": sum(r["status"] == "neither" for r in hits),
            "ledgerDifference": len(diff), "supportedDifference": sum(matched(r, method) for r in diff),
            "supportedDifferenceRewardOne": sum(matched(r, method) and r["reward"] == 1 for r in diff)}
        require(len(hits) == sum(stats[method][field] for field in
                                 ("exact", "differentFromReaders", "withoutJointSupport")), "Count mismatch")
    changes = {}
    for method in ("legacyText", "singleDollar"):
        plus = sum(matched(r, "context") and not matched(r, method) for r in rows)
        minus = sum(not matched(r, "context") and matched(r, method) for r in rows)
        require(stats[method]["exact"] + plus - minus == stats["context"]["exact"], "Unpaired gain/loss")
        changes[method + "ToContext"] = {"gained": plus, "lost": minus}
    return {"runs": len(runs), "withCandidate": sum(bool(r["rejected"] or r["comparisons"]) for _, r in runs),
            "candidateCalls": len(rows) + sum(rejects.values()), "linkedReplies": len(rows),
            "withLink": sum(bool(r["comparisons"]) for _, r in runs),
            "unsupported": sum(r["alignmentState"] != "evaluated" for _, r in runs),
            "duplicateMessages": sum(r["sameMessagesAs"] is not None for _, r in runs),
            "rejected": dict(sorted(rejects.items())), "original": original,
            "textStatus": {k: sum(r["status"] == k for r in rows) for k in ("supported", "neither", "disputed")},
            "operations": dict(sorted(Counter(r["operation"] for r in rows).items())),
            "textReasons": dict(sorted(Counter(r["reason"] for r in rows).items())),
            "readerLedgerDifferences": sum(r["status"] == "supported" and r["amount"] != r["tool_cents"]
                                           for r in rows),
            "methods": stats, "paired": changes}


def report(data, review_a, review_b):
    validate(data)
    n = data["uniqueReplies"]
    a, b = [index_reviews(x, n) for x in (review_a, review_b)]
    files = data["files"]
    return {"auditSha256": fingerprint(data), "aSha256": fingerprint(review_a), "bSha256": fingerprint(review_b),
            "uniqueReplies": n, "readerAgreement": sum(a[k] == b[k] for k in a),
            "disagreements": sorted(k for k in a if a[k] != b[k]),
            "byFile": {f["source"]: summarize([f], a, b) for f in files},
            "panels": {p: summarize([f for f in files if f["source"] in PLAN[p]], a, b)
                       for p in ("development", "previous", "external")}}
