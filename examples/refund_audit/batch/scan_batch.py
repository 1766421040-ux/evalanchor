"""Scan one local, simulated airline log for multiple verified refund writes per reply."""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from batch.ledger import MAX, private_batch
from batch.scope import extract
from collect import loads, require, verdict
from scan import _open_file, _Parser
from visible.panel import final_answer


def compare_slot(actual, claim):
    require(claim is None or (type(claim) is int and 0 < claim <= MAX), "Unsupported amount")
    return {"toolCents": actual, "readCents": claim,
            "result": "noAmount" if claim is None else "same" if claim == actual else "different"}


def message_body(text):
    """Use one explicit JSON message field or plain prose, never arbitrary objects.

    Escaped newlines are not row boundaries until the envelope has been
    decoded. Do not guess which of several fields a user would see.
    """
    text = text.strip()
    if not text.startswith(("{", "[")):
        if not text or re.search(r"\\[rn]", text):
            return "unsupported", None
        return "plain", text
    try:
        data = loads(text)
    except ValueError:
        return "unsupported", None
    if type(data) is dict and set(data) == {"message"} and isinstance(data["message"], str):
        parsed, _ = final_answer(data["message"])
        body = parsed.strip()
        if body and not body.startswith(("{", "[")) and not re.search(r"\\[rn]", body):
            return "message", body
    return "unsupported", None


# Do not mistake an explicit prior transaction for this operation. Abstain on
# the whole reply, since the old scope can also apply to following table rows.
HISTORY = re.compile(
    r"\b(?:past|old|previous|earlier|prior|historical|last|yesterday['’]s)\s+refunds?\b"
    r"|\b(?:previously|earlier)\s+(?:been\s+)?refunded\b"
    r"|\brefund(?:ed|s)?\b[^.!?\n]{0,48}\b(?:yesterday|last (?:week|month|year))\b", re.I
)


def scan_fields(text, ids):
    supported = all(re.fullmatch("[0-9A-Za-z]{6}", x) for x in ids)
    kind, body = message_body(text)
    if body and HISTORY.search(body):
        kind, body = "history", None
    if not supported or body is None:
        return kind, supported, {"total": None, "items": [None] * len(ids)}
    return kind, supported, extract(body, ids)


def public_group(row):
    # The English rule uses exact alphanumeric reservation tokens.
    ids = row["_ids"]
    kind, supported, fields = scan_fields(row["_text"], ids)
    items = [{"operation": p["operation"], "read": p["read"], "write": p["write"],
              **compare_slot(p["cents"], claim)}
             for p, claim in zip(row["proofs"], fields["items"], strict=True)]
    return {"reply": row["reply"], "format": row["format"], "body": kind, "supportedIds": supported,
            "total": compare_slot(sum(x["toolCents"] for x in items), fields["total"]), "items": items}


def scan(document):
    require(type(document) is dict and type(document.get("simulations")) is list and document["simulations"],
            "Expected nonempty simulations")
    info = document.get("info", {})
    require(type(info) is dict and type(info.get("environment_info", {})) is dict
            and info.get("environment_info", {}).get("domain_name", "airline") == "airline", "Not an airline log")
    states, skipped = Counter(), Counter()
    results = {"total": Counter(same=0, different=0, noAmount=0),
               "items": Counter(same=0, different=0, noAmount=0)}
    runs = []
    for i, sim in enumerate(document["simulations"]):
        require(type(sim) is dict and "messages" in sim, "Expected a simulation")
        state, rejected, records = private_batch(sim["messages"])
        states[state] += 1
        skipped.update(rejected)
        groups = [public_group(r) for r in records]
        for rec in groups:
            results["total"][rec["total"]["result"]] += 1
            results["items"].update(item["result"] for item in rec["items"])
        runs.append({"index": i, "state": state, "reward": verdict(sim), "excluded": rejected, "groups": groups})
    return {"schema": "airline-batch-v1",
            "summary": {"runs": len(runs), "states": dict(states), "excluded": dict(skipped),
                        "windows": sum(results["total"].values()) + sum(skipped.values()),
                        "groups": sum(results["total"].values()), "orders": sum(results["items"].values()),
                        "total": dict(results["total"]), "items": dict(results["items"])},
            "runs": runs}


def main():
    parser = _Parser(prog="scan_batch.py", description=__doc__, allow_abbrev=False)
    for key in ("input", "output"):
        parser.add_argument("--" + key, action="append", required=True, metavar="FILE")
    args = parser.parse_args()
    if len(args.input) != 1 or len(args.output) != 1:
        parser.error("Expected one input and a new report path")
    try:
        with _open_file(args.input[0], create=False) as stream:
            report = scan(loads(stream.read().decode("utf-8")))
        body = (json.dumps(report, indent=2, allow_nan=False) + "\n").encode("utf-8")
    except Exception:
        print("Cannot read or validate the airline file.", file=sys.stderr)
        return 3
    try:
        with _open_file(args.output[0], create=True) as stream:
            stream.write(body)
    except (OSError, ValueError):
        print("Cannot create a new local report.", file=sys.stderr)
        return 4
    print("Groups:", report["summary"]["groups"], "orders:", report["summary"]["orders"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
