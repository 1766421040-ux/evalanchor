"""Post-hoc message boundary and history checks. Do not replace the original baseline."""
from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from batch.dataset import collect
from batch.scan_batch import scan_fields
from batch.score import EVIDENCE, HERE, paired, policy, restore, verify as parent
from collect import digest, fingerprint, new, read_json, require


def read_messages(prior, later, data):
    files, packet = collect(prior, later)
    require(files == data["files"] and fingerprint(packet) == data["readingSha256"], "Wrong reading packet")
    selected = []
    for row in packet:
        kind, supported, fields = scan_fields(row["text"], row["ids"])
        require(supported, "Unsupported ID")
        selected.append({"key": row["key"], "kind": kind, "values": [fields["total"], *fields["items"]]})
    return selected


def attach(rows, selected):
    for r, rec in zip(rows, selected, strict=True):
        require(rec["key"] == r["key"] and set(rec) == {"key", "kind", "values"}
                and rec["kind"] in {"message","plain","unsupported","history"}, "Invalid repair row")
        r["body"] = rec["kind"]
        r["answers"]["scanner"] = v = restore(rec["values"], r["order"])
        if rec["kind"] == "plain":
            require(v == r["answers"]["rule"], "Plain-text rules changed")
        elif rec["kind"] in {"unsupported","history"}:
            require(not any(v), "Unsupported envelope produced text amounts")
    return rows


def summary(rows):
    return {"envelopes": dict(Counter(r["body"] for r in rows)),
            "changedGroups": [r["key"] for r in rows if r["answers"]["scanner"] != r["answers"]["rule"]],
            "rule": policy(rows, "rule"), "scanner": policy(rows, "scanner"),
            "paired": {k: paired(rows, "rule", "scanner", k == "total") for k in ("total", "items")}}


def report(base):
    records = read_json(base / "messages.json")
    rows = attach(parent(base), records)
    stats = {"code": {k: digest(HERE / k) for k in ("scan_batch.py", "message_review.py")},
             "parent": digest(base / "summary.json"), "readings": fingerprint(records), "all": summary(rows)}
    for period in ("prior", "later"):
        stats[period] = summary([r for r in rows if r["period"] == period])
    return stats, rows


def verify(base=EVIDENCE):
    stats, rows = report(base)
    require(fingerprint(stats) == fingerprint(read_json(base / "message-summary.json")), "Message report changed")
    return rows


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("score", "verify"))
    p.add_argument("--folder", default=EVIDENCE, type=Path)
    p.add_argument("--prior", type=Path)
    p.add_argument("--later", type=Path)
    a = p.parse_args()
    if a.prior or a.later or a.mode == "score":
        if not (a.prior and a.later):
            p.error("Supply both sets of originals")
        values = read_messages(a.prior, a.later, read_json(a.folder / "data.json"))
        if a.mode == "score":
            new(a.folder / "messages.json", values)
            new(a.folder / "message-summary.json", report(a.folder)[0])
        require(values == read_json(a.folder / "messages.json"), "Message extraction changed")
    verified = verify(a.folder)
    print("Checked", len(verified), "groups, changed:", summary(verified)["changedGroups"])
