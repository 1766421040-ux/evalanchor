"""Narrow post-hoc review signal for the paper's airline transcripts.

Compare a single appended refund with a single explicit dollar amount in
the immediate assistant reply. This is a review aid, never part of reward.
No message, account, passenger or reservation ID is exported.
"""
from __future__ import annotations

import re

from .contracts import loads

_READS = {"get_reservation_details", "get_user_details", "get_flight_status", "calculate",
          "list_all_airports", "search_direct_flight", "search_onestop_flight"}
_WRITES = {"update_reservation_flights", "cancel_reservation"}
_PRICE = re.compile(r"\$\s*((?:\d{1,3}(?:,\d{3})+|\d+))(?:\.(\d\d))?(?!\w|[.,]\d)")
_AMBIGUOUS = re.compile(r"\b(?:each|per|individual|estimate[ds]?|approximately|roughly|about|"
                        r"up to|between|may|might|would|could|multiple|not|no)\b", re.I)


def _stated_cents(text):
    if not isinstance(text, str) or text.count("$") != 1:
        return None
    match = _PRICE.search(text)
    if match is None or len(match[1]) > 14:
        return None
    # Restrict the pattern to an adjacent, unqualified reference to a refund.
    left, right = text[:match.start()], text[match.end():]
    before = re.split(r"[.!?;\n]", left)[-1]
    after = re.split(r"[.!?;\n]", right)[0]
    if (_AMBIGUOUS.search(before + " " + after)
            or re.match(r"\s*(?:[-–—/~%]|to\s+\d)", after, re.I)):
        return None
    linked = (re.search(r"\brefund(?:ed|ing)?(?:\s+(?:of|amount|processed|for))?[:*\s\\]*$", before, re.I)
              or re.match(r"^[*\s]*(?:(?:has been|will be|is)\s+)?refund(?:ed)?\b", after, re.I))
    if not linked:
        return None
    return int(match[1].replace(",", "")) * 100 + int(match[2] or 0)


def _receipt(messages, pos, call):
    if pos + 1 >= len(messages) or len(messages[pos]["tool_calls"]) != 1:
        return None
    result = messages[pos + 1]
    if (result["role"] != "tool" or result.get("error") is not False
            or not call.get("id") or call["id"] != result.get("id")):
        return None
    try:
        receipt = loads(result.get("content"))
    except ValueError:
        return None
    if (not isinstance(receipt, dict) or not isinstance(call.get("arguments"), dict)
            or not receipt.get("reservation_id")
            or receipt["reservation_id"] != call["arguments"].get("reservation_id")):
        return None
    history = receipt.get("payment_history")
    if not isinstance(history, list) or not history or any(
            not isinstance(p, dict) or type(p.get("amount")) is not int for p in history):
        return None
    return receipt["reservation_id"], history


def refund_review(messages):
    """Return message positions and amounts in cents, or None if out of scope."""
    calls = [(i, c) for i, m in enumerate(messages) for c in m.get("tool_calls") or []]
    if any(c.get("requestor") != "assistant" for _, c in calls):
        return None
    writes = [(i, c) for i, c in calls if c["name"] not in _READS]
    if len(writes) != 1 or writes[0][1]["name"] not in _WRITES:
        return None
    pos, call = writes[0]
    after = _receipt(messages, pos, call)
    if after is None or pos + 2 >= len(messages):
        return None
    answer = messages[pos + 2]
    if answer["role"] != "assistant" or answer.get("tool_calls"):
        return None
    stated = _stated_cents(answer.get("content"))
    if stated is None:
        return None
    rid, updated = after
    for read_pos, read in reversed(calls):
        if read_pos >= pos or read["name"] != "get_reservation_details":
            continue
        if not isinstance(read.get("arguments"), dict) or read["arguments"].get("reservation_id") != rid:
            continue
        before = _receipt(messages, read_pos, read)
        if before is None or updated[:-1] != before[1] or updated[-1]["amount"] >= 0:
            return None
        return {"tool_cents": -100 * updated[-1]["amount"], "reply_cents": stated,
                "read_index": read_pos + 1, "write_index": pos + 1, "reply_index": pos + 2}
    return None
