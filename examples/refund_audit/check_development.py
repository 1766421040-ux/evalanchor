"""Optional check for only the three 2025 airline development logs.

Run python check_development.py PATH_TO_ORIGINALS after fetching the inputs.
No task metadata, grade, raw message, identifier, or amount is reported.
"""
from collections import Counter
import json
from pathlib import Path
import sys

from alignment import align

FILES = (
    "claude-3-7-sonnet-20250219_airline_default_gpt-4.1-2025-04-14_4trials.json",
    "gpt-4.1-2025-04-14_airline_default_gpt-4.1-2025-04-14_4trials.json",
    "o4-mini-2025-04-16_airline_default_gpt-4.1-2025-04-14_4trials.json",
)
FIELDS = {"call_index", "call_slot", "read_index", "write_index", "reply_index",
          "reason", "tool_cents"}
READS = {"get_reservation_details", "get_user_details", "get_flight_status", "calculate",
         "list_all_airports", "search_direct_flight", "search_onestop_flight"}
EXEMPT = READS | {"transfer_to_human_agents", "update_reservation_passengers"}


def _v1_receipt(messages, i, call):
    if len(messages[i]["tool_calls"]) != 1 or i + 1 >= len(messages):
        return None
    m = messages[i + 1]
    if m["role"] != "tool" or m["error"] is not False or call["id"] != m["id"]:
        return None
    data = json.loads(m["content"])
    if data["reservation_id"] == call["arguments"]["reservation_id"]:
        return data["payment_history"]


def _v1_positions(messages, calls):
    """Reproduce v1's structural eligibility only. Do not parse reply amounts."""
    writes = [(i, c) for i, _, c in calls if c["name"] not in READS]
    if len(writes) != 1 or any(c["requestor"] != "assistant" for _, _, c in calls):
        return None
    i, c = writes[0]
    if c["name"] not in {"cancel_reservation", "update_reservation_flights"} or i + 2 >= len(messages):
        return None
    updated = _v1_receipt(messages, i, c)
    if not updated or updated[-1]["amount"] >= 0:
        return None
    if messages[i + 2]["role"] != "assistant" or messages[i + 2].get("tool_calls"):
        return None
    for j, _, read in reversed(calls):
        if (j < i and read["name"] == "get_reservation_details"
                and read["arguments"]["reservation_id"] == c["arguments"]["reservation_id"]):
            if _v1_receipt(messages, j, read) == updated[:-1]:
                return j + 1, i + 1, i + 2, -100 * updated[-1]["amount"]
            return None


def check(messages):
    calls = [(i, slot, call) for i, m in enumerate(messages)
             for slot, call in enumerate(m.get("tool_calls") or [])]
    expected = [(i, slot) for i, slot, c in calls if c["name"] not in EXEMPT]
    rows = align(messages)
    assert [(r["call_index"], r["call_slot"]) for r in rows] == expected
    observed = []
    for row in rows:
        assert set(row) == FIELDS
        if row["reason"] == "ready":
            r, w, a = row["read_index"], row["write_index"], row["reply_index"]
            assert r < row["call_index"] < w < a
            assert type(row["tool_cents"]) is int and row["tool_cents"] > 0
            assert messages[a]["role"] == "assistant" and not messages[a].get("tool_calls")
            observed.append((r, w, a, row["tool_cents"]))
        else:
            assert row["tool_cents"] is None and row["reply_index"] is None
    prev = _v1_positions(messages, calls)
    assert prev is None or prev in observed
    return rows, prev is not None


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 2:
        raise SystemExit("Use python check_development.py PATH_TO_ORIGINALS without optimization")
    total = Counter()
    for name in FILES:
        counts = Counter()
        sims = json.loads((Path(sys.argv[1]) / name).read_text(encoding="utf-8"))["simulations"]
        assert len(sims) == 200
        for s in sims:
            rows, old = check(s["messages"])
            counts.update(r["reason"] for r in rows)
            counts.update(trajectories=1, financial_calls=len(rows), affected_trajectories=int(bool(rows)),
                          v1_structural=int(old), ready_trajectories=int(any(r["reason"] == "ready" for r in rows)))
        print(json.dumps(counts, sort_keys=True))
        total.update(counts)
    print("Total", json.dumps(total, sort_keys=True))
    assert total == Counter(trajectories=600, financial_calls=660, affected_trajectories=366,
                            v1_structural=85, ready_trajectories=151, ready=151, multiple_writes=293,
                            unsupported_write=120, write_error=53, nonnegative_append=18,
                            stale_read=14, not_one_append=7, missing_read=4)
