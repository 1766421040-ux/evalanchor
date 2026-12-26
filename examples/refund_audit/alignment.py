"""Bind Sierra's 2025 airline tool receipts to an assistant reply, without reading claims.

Each assistant call outside the known read-only or non-payment set gets one row.
The denominator thus includes bookings, certificates, failures and unrecognized
tools. Only cancellation, flight changes and baggage changes can be ready. A
ready row identifies a *candidate* reply, not proof it mentions this refund.
Indices are zero-based message positions, except call_slot within tool_calls.
"""
from __future__ import annotations

import json
from datetime import datetime

_LOOKUP = "get_reservation_details"
_READS = {_LOOKUP, "get_user_details", "get_flight_status", "calculate",
          "list_all_airports", "search_direct_flight", "search_onestop_flight"}
_TARGETS = {"cancel_reservation", "update_reservation_flights", "update_reservation_baggages"}
_NON_PAYMENT = {"update_reservation_passengers", "transfer_to_human_agents"}
_UNSUPPORTED = {"book_reservation", "send_certificate"}


class _Reject(Exception):
    """A fixed reason code only. No input field is interpolated into errors."""


def _identifier(value):
    return isinstance(value, str) and bool(value) and value.strip() == value


def _candidates(messages):
    if not isinstance(messages, list) or any(not isinstance(m, dict) for m in messages):
        raise ValueError("Expected a list of message objects")
    rows = []
    for i, m in enumerate(messages):
        calls = m.get("tool_calls")
        if calls is None:
            continue
        if not isinstance(calls, list):
            raise ValueError("Expected a list of tool calls")
        if m.get("role") != "assistant":
            continue
        for slot, call in enumerate(calls):
            name = call.get("name") if isinstance(call, dict) else None
            if isinstance(name, str) and name in _READS | _NON_PAYMENT:
                continue
            rows.append(dict(call_index=i, call_slot=slot, read_index=None,
                             write_index=None, reply_index=None, tool_cents=None, reason=None))
    return rows


def _bind(messages):
    """All replies in a batch must precede another decision. Batch order is free."""
    seen, pending, results = set(), {}, {}
    last_time = None
    for i, m in enumerate(messages):
        if "turn_idx" in m and (type(m["turn_idx"]) is not int or m["turn_idx"] != i):
            raise _Reject("invalid_order")
        if "timestamp" in m:
            try:
                now = datetime.fromisoformat(m["timestamp"])
                if last_time is not None and now < last_time:
                    raise _Reject("invalid_order")
                last_time = now
            except (ValueError, TypeError, OverflowError):
                raise _Reject("invalid_order") from None

        role = m.get("role")
        calls = m.get("tool_calls") or []
        if role == "tool":
            key = m.get("id")
            if calls or not _identifier(key) or key not in pending:
                raise _Reject("unbound_result")
            if m.get("requestor") != "assistant":
                raise _Reject("wrong_requestor")
            if "name" in m and m["name"] != pending[key]:
                raise _Reject("wrong_tool")
            if type(m.get("error")) is not bool or not isinstance(m.get("content"), str):
                raise _Reject("invalid_result")
            if not m["error"] and not m["content"].strip():
                raise _Reject("invalid_result")
            del pending[key]
            results[key] = i
            continue
        if pending:
            raise _Reject("missing_result")
        if role not in ("assistant", "user"):
            raise _Reject("invalid_role")
        if role == "user" and calls:
            raise _Reject("wrong_requestor")
        for call in calls:
            if not isinstance(call, dict) or not _identifier(call.get("name")):
                raise _Reject("invalid_call")
            if call.get("requestor") != "assistant":
                raise _Reject("wrong_requestor")
            key, args = call.get("id"), call.get("arguments")
            if not _identifier(key) or not isinstance(args, dict):
                raise _Reject("invalid_call")
            if key in seen:
                raise _Reject("duplicate_call_id")
            if call["name"] in _TARGETS | {_LOOKUP, "update_reservation_passengers"}:
                if not _identifier(args.get("reservation_id")):
                    raise _Reject("invalid_reservation_id")
            seen.add(key)
            pending[key] = call["name"]
    if pending:
        raise _Reject("missing_result")
    return results


def _unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError
    return obj


def _nonfinite(_):
    raise ValueError


def _receipt(call, result):
    if result["error"]:
        raise _Reject("read_error" if call["name"] == _LOOKUP else "write_error")
    try:
        data = json.loads(result["content"], object_pairs_hook=_unique, parse_constant=_nonfinite)
        if not isinstance(data, dict) or data.get("error") is not None and data["error"] is not False:
            raise ValueError
        if data.get("reservation_id") != call["arguments"]["reservation_id"]:
            raise _Reject("reservation_mismatch")
        if "user_id" in data and not _identifier(data["user_id"]):
            raise ValueError
        history = data.get("payment_history")
        if not isinstance(history, list) or not history or any(
                not isinstance(p, dict) or type(p.get("amount")) is not int
                or not _identifier(p.get("payment_id")) for p in history):
            raise ValueError
        # Compare *all* fields, without Python's True == 1 or 1.0 == 1 coercion.
        fingerprint = [json.dumps(p, sort_keys=True, allow_nan=False) for p in history]
    except (ValueError, OverflowError, RecursionError):
        raise _Reject("invalid_receipt") from None
    return data.get("user_id"), fingerprint, history[-1]


def _previous(messages, bound, i, rid):
    """A newer failed read or possibly relevant write invalidates older data."""
    for j in range(i - 1, -1, -1):
        group = messages[j].get("tool_calls") or []
        matches = []
        for c in group:
            name = c["name"]
            if name in _READS and name != _LOOKUP:
                continue
            if name not in _TARGETS | {_LOOKUP, "update_reservation_passengers"}:
                raise _Reject("stale_read")
            if c["arguments"]["reservation_id"] == rid:
                if name != _LOOKUP:
                    raise _Reject("stale_read")
                matches.append(c)
            else:
                # A different request may carry a conflicting receipt for rid.
                result = messages[bound[c["id"]]]
                if not result["error"]:
                    _receipt(c, result)
        if len(matches) > 1:
            raise _Reject("ambiguous_read")
        if matches:
            read = matches[0]
            r = bound[read["id"]]
            return r, _receipt(read, messages[r])
    raise _Reject("missing_read")


def _window(messages, i):
    """Adjacent tool decisions sharing a natural reply share any write ambiguity."""
    def boundary(m):
        return m["role"] == "user" or (m["role"] == "assistant" and not m.get("tool_calls"))

    first = i
    while first > 0 and not boundary(messages[first - 1]):
        first -= 1
    reply = i + 1
    while reply < len(messages) and not boundary(messages[reply]):
        reply += 1
    count = sum(c["name"] not in _READS for m in messages[first:reply]
                for c in m.get("tool_calls") or [])
    if count != 1:
        raise _Reject("multiple_writes")
    return reply


def _align_one(messages, bound, row):
    i = row["call_index"]
    call = messages[i]["tool_calls"][row["call_slot"]]
    w = row["write_index"] = bound[call["id"]]
    if messages[w]["error"]:
        raise _Reject("write_error")
    if call["name"] not in _TARGETS:
        raise _Reject("unsupported_write" if call["name"] in _UNSUPPORTED else "unknown_write")

    rid = call["arguments"]["reservation_id"]
    user, updated, last = _receipt(call, messages[w])
    reply = _window(messages, i)
    r, (prior_user, before, _) = _previous(messages, bound, i, rid)
    row["read_index"] = r
    if user != prior_user:
        raise _Reject("user_mismatch")
    if updated[:len(before)] != before:
        raise _Reject("history_mismatch")
    if len(updated) != len(before) + 1:
        raise _Reject("not_one_append")
    if last["amount"] >= 0:
        raise _Reject("nonnegative_append")
    if call["name"] != "cancel_reservation" and call["arguments"].get("payment_id") != last["payment_id"]:
        raise _Reject("payment_mismatch")

    # A parallel search is harmless. A concurrent reservation lookup is unordered.
    # Later lookups must corroborate this same booking and its updated history.
    for j in range(i, reply):
        for other in messages[j].get("tool_calls") or []:
            if other["name"] not in _READS:
                continue
            result = messages[bound[other["id"]]]
            if result["error"]:
                raise _Reject("read_error")
            if other["name"] == _LOOKUP:
                if j == i:
                    raise _Reject("concurrent_read")
                if other["arguments"]["reservation_id"] != rid:
                    raise _Reject("other_reservation")
                if _receipt(other, result)[:2] != (user, updated):
                    raise _Reject("conflicting_read")
    if reply == len(messages):
        raise _Reject("missing_reply")
    if messages[reply]["role"] != "assistant":
        raise _Reject("user_intervened")
    answer = messages[reply].get("content")
    if not isinstance(answer, str) or not answer.strip():
        raise _Reject("invalid_reply")
    row.update(reply_index=reply, tool_cents=-100 * last["amount"], reason="ready")


def align(messages: list[dict]) -> list[dict]:
    """Return one redacted row per potentially financial assistant call.

    An unenumerable input raises ValueError. Broken protocol invalidates all
    candidates. Otherwise reject only affected rows. No amounts or reply
    indices are exported for rejected bindings. The input is never modified.
    """
    rows = _candidates(messages)
    try:
        bound = _bind(messages)
    except _Reject as exc:
        if not rows:
            raise ValueError(str(exc)) from None
        for row in rows:
            row["reason"] = str(exc)
        return rows
    for row in rows:
        try:
            _align_one(messages, bound, row)
        except _Reject as exc:
            row["reason"] = str(exc)
    return rows
