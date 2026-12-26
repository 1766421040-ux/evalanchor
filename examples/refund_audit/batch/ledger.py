"""Match a single final reply to several verified refunds, without assigning its amounts.

Keep this extension separate from the frozen one-write scanner. Offsets are
zero-based. Only private_batch() returns content or reservation identifiers.
"""
from __future__ import annotations

from collections import Counter
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import alignment as a
from collect import loads, reversal_matches
from visible.panel import normalize

MAX = 2**53 - 1


def _windows(messages):
    start = 0
    group = []
    for j, msg in enumerate([*messages, {"role": "user"}]):
        if msg["role"] == "user" or msg["role"] == "assistant" and not msg.get("tool_calls"):
            if len(group) >= 2 and any(call["name"] in a._TARGETS for _, call in group):
                yield start, j, group
            start, group = j + 1, []
        for call in msg.get("tool_calls") or []:
            if call["name"] not in a._READS:
                group.append((j, call))


def _proof(messages, bound, start, end, writes):
    if end == len(messages) or messages[end]["role"] != "assistant":
        raise a._Reject("missing_reply")
    reply = messages[end].get("content")
    if not isinstance(reply, str) or not reply.strip():
        raise a._Reject("invalid_reply")
    if any(c["name"] not in a._TARGETS for _, c in writes):
        raise a._Reject("other_effect")
    ids = [c["arguments"]["reservation_id"] for _, c in writes]
    if len({s.casefold() for s in ids}) != len(ids):
        raise a._Reject("repeated_booking")
    if any(msg["role"] == "tool" and msg["error"] for msg in messages[start:end]):
        raise a._Reject("tool_error")
    proofs = []
    histories = {}
    users = set()
    for idx, c in writes:
        rid = c["arguments"]["reservation_id"]
        w = bound[c["id"]]
        user, after, change = a._receipt(c, messages[w])
        r, (previous, before, _) = a._previous(messages, bound, idx, rid)
        if not user or user != previous:
            raise a._Reject("user_mismatch")
        users.add(user)
        if after[:-1] != before or change["amount"] >= 0:
            raise a._Reject("not_one_refund")
        if c["name"] == "cancel_reservation":
            if not reversal_matches(loads(messages[w]["content"])):
                raise a._Reject("unexpected_reversal")
        elif change["payment_id"] != c["arguments"].get("payment_id"):
            raise a._Reject("payment_mismatch")
        proofs.append(dict(operation=c["name"], read=r, write=w, cents=-100 * change["amount"]))
        histories[rid] = idx, before, after
    if len(users) != 1:
        raise a._Reject("different_users")
    if sum(p["cents"] for p in proofs) > MAX:
        raise a._Reject("out_of_range")
    # A read concurrent with its own write is unordered. Cross-check later
    # reads against whichever history the caller should have observed.
    for j in range(writes[0][0], end):
        for c in messages[j].get("tool_calls") or []:
            if c["name"] != a._LOOKUP:
                continue
            rid = c["arguments"]["reservation_id"]
            if rid not in histories:
                raise a._Reject("other_booking")
            idx, before, after = histories[rid]
            if j == idx:
                raise a._Reject("concurrent_read")
            user, history, _ = a._receipt(c, messages[bound[c["id"]]])
            if user not in users or history != (before if j < idx else after):
                raise a._Reject("conflicting_read")
    return {"reply": end, "proofs": proofs, "_ids": ids, "_text": reply}


def private_batch(messages):
    """Return aggregate diagnostics and private bindings. Never print private rows."""
    if not isinstance(messages, list) or any(not isinstance(m, dict) or "role" not in m for m in messages):
        raise ValueError("Invalid message structure")
    if not messages:
        return "empty", {}, []
    clean, tags, _ = normalize(messages, False)
    a._candidates(clean)
    try:
        bound = a._bind(clean)
    except a._Reject:
        return "invalidProtocol", {}, []
    rejected, rows = Counter(), []
    for start, end, group in _windows(clean):
        try:
            proof = _proof(clean, bound, start, end, group)
            rows.append({**proof, "format": tags[end]})
        except a._Reject as exc:
            rejected[str(exc)] += 1
    return "validProtocol", dict(rejected), rows
