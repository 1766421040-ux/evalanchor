"""Readers of a final reply. None of the interfaces accept the tool's amounts."""
from __future__ import annotations

from hashlib import sha256
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
from collect import canonical, fingerprint, require
from batch import interface as legacy
from batch.scan_batch import scan_fields
from evalanchor.refund_links import POLICY, Reply, annotate, resolve
from evalanchor.refund_review import cues

_FORMAT = """
For TOTAL and every requested booking ID, give its refund in plain dollars with optional two decimal places. Use NONE if absent, ambiguous or excluded. No currency signs or thousands separators.""" + legacy.KEYED


def prepare(unit):
    """K reproduces the published keyed request, T clarifies scope, L selects spans."""
    ids, text = unit["ids"], unit["text"]
    reply = annotate(text, ids)
    keyed = legacy.question(unit, list(range(len(ids))), True)
    precise = {**keyed, "messages": [
        {"role": "system", "content": POLICY + _FORMAT}, keyed["messages"][1]]}
    prompts = {"K": keyed, "T": precise, "L": reply.request()}
    _, _, rule = scan_fields(text, ids)
    public = {
        "key": unit["key"], "size": len(ids), "slots": list(reply.slots), "events": list(reply.events),
        "clues": cues(reply).record(),
        "prices": [p.cents for p in reply.prices], "oldPrices": legacy.literals(text),
        "rule": [rule["total"], *rule["items"]],
        "requests": {m: fingerprint(req) if req else None for m, req in prompts.items()},
    }
    return reply, public, prompts


def record(mode, reply: Reply, ids, result):
    """Only the numeric label frame, counts and digests may leave the private process."""
    raw = result["raw"]
    row = {k: result[k] for k in ("finish", "promptSha256", "inputTokens", "outputTokens", "inferenceMs")}
    if mode == "L":
        try:
            labels = [list(group) for group in reply.labels(raw, row["finish"])]
        except ValueError:
            labels = None
        return {**row, "outputSha256": sha256(raw.encode()).hexdigest(), "roles": labels}
    return {**row, **legacy.sanitize(raw, row["finish"], True, ids)}


def decision(row, mode, result):
    """Replay from redacted receipts. Invalid frames abstain on every slot."""
    n = row["size"]
    if mode == "L":
        if result is None:
            require(not row["prices"], "Missing price labels")
            return [None] * (n + 1), "skip"
        roles = result["roles"]
        if roles is None:
            return [None] * (n + 1), "format"
        answer = resolve(row["prices"], row["slots"], n, roles)
        return list(answer.values), "conflict" if answer.conflicts else "ok"
    known = {"first": [0 if j in row["slots"] else None for j in range(1, n+1)],
             "prices": row["oldPrices"]}
    _, after, errors = legacy.decode({**result, "inputSha256": row["requests"][mode]},
                                      known, list(range(n)), True)
    return after, "format" if "format" in errors else "ok"
