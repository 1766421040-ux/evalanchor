"""Synthetic, network-free tests. Run python -B -m unittest discover -s <this directory>."""
import json
import unittest
from copy import deepcopy

from alignment import align

READ, CANCEL = "get_reservation_details", "cancel_reservation"
FLIGHTS, BAGS = "update_reservation_flights", "update_reservation_baggages"


def call(key, name, rid="booking_A"):
    args = {"reservation_id": rid}
    if name in (FLIGHTS, BAGS):
        args["payment_id"] = "method_B"
    return dict(id=key, name=name, arguments=args, requestor="assistant")


def ask(*calls):
    return dict(role="assistant", content=None, tool_calls=list(calls))


def reply(text="The change was made."):
    return {"role": "assistant", "content": text}


def receipt(key, *amounts, rid="booking_A", user="customer_A"):
    history = [{"amount": amount, "payment_id": "method_A" if i == 0 else "method_B"}
               for i, amount in enumerate(amounts)]
    content = dict(reservation_id=rid, user_id=user, payment_history=history)
    return dict(role="tool", id=key, requestor="assistant", error=False, content=json.dumps(content))


def trace(name=CANCEL):
    return [ask(call("lookup", READ)), receipt("lookup", 25),
            ask(call("change", name)), receipt("change", 25, -5), reply()]


def readonly(key="flight_search"):
    return [ask(call(key, "search_direct_flight")),
            dict(role="tool", id=key, requestor="assistant", error=False, content="[]")]


class TestAlignment(unittest.TestCase):
    def rejected(self, ms, reason, index=0):
        row = align(ms)[index]
        self.assertEqual(row["reason"], reason)
        self.assertIsNone(row["tool_cents"])
        self.assertIsNone(row["reply_index"])

    def test_only_indices_amount_and_reason(self):
        for name in (CANCEL, FLIGHTS, BAGS):
            ms = trace(name)
            original = deepcopy(ms)
            self.assertEqual(align(ms), [dict(call_index=2, call_slot=0, read_index=1,
                                             write_index=3, reply_index=4, tool_cents=500,
                                             reason="ready")])
            self.assertEqual(ms, original)
        self.assertEqual(align([]), [])
        self.assertEqual(align(readonly()), [])

    def test_ignore_assistant_amounts_and_later_messages(self):
        ms = trace()
        ms[2]["content"] = "Checking the refund of $31."
        ms[4] = reply("I have no information yet.")
        ms.extend([{"role": "user", "content": "Check again"}, reply("$3,400")])
        self.assertEqual(align(ms), align(trace()))

    def test_reverse_result_order_and_independent_parallel_search(self):
        ms = trace()
        ms[0]["tool_calls"].append(call("other", READ, "booking_B"))
        ms.insert(1, receipt("other", 51, -40, rid="booking_B"))
        lookup, result = readonly()
        ms[3]["tool_calls"].insert(0, lookup["tool_calls"][0])
        ms.insert(5, result)
        self.assertEqual(align(ms), [dict(call_index=3, call_slot=1, read_index=2,
                                         write_index=4, reply_index=6, tool_cents=500, reason="ready")])

    def test_multiple_concurrent_writes_with_one_reply(self):
        ms = trace()
        ms[2]["tool_calls"].append(call("second", FLIGHTS, "booking_B"))
        ms.insert(3, receipt("second", 10, -5, rid="booking_B"))
        rows = align(ms)
        self.assertEqual([(r["call_slot"], r["write_index"]) for r in rows], [(0, 4), (1, 3)])
        for slot in (0, 1):
            self.rejected(ms, "multiple_writes", slot)

    def test_multiple_sequential_writes_reject_even_failed_neighbor(self):
        ms = trace()[:-1] + readonly() + [ask(call("again", BAGS)), receipt("again", 25, -5, -4), reply()]
        self.rejected(ms, "multiple_writes")
        self.rejected(ms, "multiple_writes", 1)
        ms[-2]["error"] = True
        self.rejected(ms, "multiple_writes")
        self.rejected(ms, "write_error", 1)

    def test_separate_replies_require_a_fresh_read(self):
        ms = trace() + [ask(call("again", BAGS)), receipt("again", 25, -5, -4), reply()]
        self.assertEqual(align(ms)[0]["reason"], "ready")
        self.rejected(ms, "stale_read", 1)
        ms[5:5] = [ask(call("new_read", READ)), receipt("new_read", 25, -5)]
        self.assertEqual([r["tool_cents"] for r in align(ms)], [500, 400])

    def test_earlier_read_not_rescued_by_later_read_or_wrong_booking(self):
        ms = trace()
        self.rejected(ms[2:4] + ms[:2] + ms[4:], "missing_read")
        ms[0]["tool_calls"][0]["arguments"]["reservation_id"] = "booking_B"
        ms[1] = receipt("lookup", 25, rid="booking_B")
        self.rejected(ms, "missing_read")
        ms = trace()
        ms[2:2] = [ask(call("new_read", READ)), receipt("new_read", 26)]
        self.rejected(ms, "history_mismatch")
        ms[3]["error"] = True
        self.rejected(ms, "read_error")

    def test_ambiguous_and_concurrent_lookup(self):
        for position, reason in ((0, "ambiguous_read"), (2, "concurrent_read")):
            ms = trace()
            ms[position]["tool_calls"].append(call("second", READ))
            ms.insert(position + 2, receipt("second", 25))
            self.rejected(ms, reason)

    def test_conflicting_receipt_for_another_request(self):
        ms = trace()
        other = call("other", READ, "booking_B")
        ms[0]["tool_calls"].append(other)
        ms.insert(2, receipt("other", 85, rid="booking_A"))
        self.rejected(ms, "reservation_mismatch")
        ms = trace()
        ms[2:2] = [ask(other), receipt("other", 85, rid="booking_A")]
        self.rejected(ms, "reservation_mismatch")

    def test_user_boundary(self):
        ms = trace()
        ms.insert(2, {"role": "user", "content": "Please proceed."})
        self.assertEqual(align(ms)[0]["reason"], "ready")
        ms.insert(-1, {"role": "user", "content": "A new question."})
        self.rejected(ms, "user_intervened")

    def test_no_later_reply_fallback(self):
        self.rejected(trace()[:-1], "missing_reply")
        for text in (None, "  ", True, []):
            self.rejected(trace()[:-1] + [reply(text), reply()], "invalid_reply")

    def test_intervening_reads(self):
        ms = trace()[:-1] + readonly() + [ask(call("confirm", READ)), receipt("confirm", 25, -5), reply()]
        self.assertEqual(align(ms)[0]["reply_index"], 8)
        ms[5]["error"] = True
        self.rejected(ms, "read_error")
        ms[5]["error"] = False
        ms[7] = receipt("confirm", 25, -9)
        self.rejected(ms, "conflicting_read")
        ms[6] = ask(call("confirm", READ, "booking_B"))
        ms[7] = receipt("confirm", 25, -5, rid="booking_B")
        self.rejected(ms, "other_reservation")

    def test_unsupported_and_unrecognized_calls_cannot_be_skipped(self):
        for name, reason in (("book_reservation", "unsupported_write"), ("send_certificate", "unsupported_write"),
                             ("unregistered_payment", "unknown_write"), ("think", "unknown_write")):
            ms = trace()[:-1] + [ask(call("extra", name)), receipt("extra", 25), reply()]
            self.rejected(ms, "multiple_writes")
            self.rejected(ms, reason, 1)
        for name in ("update_reservation_passengers", "transfer_to_human_agents"):
            ms = trace()[:-1] + [ask(call("extra", name)), receipt("extra", 25), reply()]
            self.assertEqual(len(align(ms)), 1)
            self.rejected(ms, "multiple_writes")

    def test_misbound_or_bad_requests_and_receipts(self):
        cases = [(0, "requestor", "user", "wrong_requestor"), (3, "requestor", "user", "wrong_requestor"),
                 (2, "name", [], "invalid_call"), (2, "id", "lookup", "duplicate_call_id"),
                 (0, "id", "  ", "invalid_call"), (1, "id", "change", "unbound_result"),
                 (3, "name", READ, "wrong_tool"), (2, "arguments", {}, "invalid_reservation_id"),
                 (1, "error", 0, "invalid_result"), (3, "error", True, "write_error"),
                 (1, "error", True, "read_error"), (3, "turn_idx", 4, "invalid_order"),
                 (1, "turn_idx", True, "invalid_order"), (3, "timestamp", [], "invalid_order")]
        for pos, field, value, reason in cases:
            with self.subTest(pos=pos, key=field, val=value):
                ms = trace()
                target = ms[pos] if pos % 2 else ms[pos]["tool_calls"][0]
                target[field] = value
                self.rejected(ms, reason)
        ms = trace()
        ms[0]["role"] = "user"
        self.rejected(ms, "wrong_requestor")
        ms = trace()
        ms[1]["timestamp"], ms[2]["timestamp"] = "2025-04-03T00:00:01", "2025-04-03T00:00:00"
        self.rejected(ms, "invalid_order")

    def test_missing_duplicate_and_out_of_order_results(self):
        ms = trace()
        for bad in (ms[:3], ms[:3] + ms[4:], ms[:1] + ms[2:], ms[:3] + ms[4:] + ms[3:4]):
            self.rejected(bad, "missing_result")
        self.rejected(ms[:2] + ms[1:], "unbound_result")
        self.rejected(ms[:2] + [ms[3], ms[2], ms[4]], "unbound_result")

    def test_verify_identity_and_full_history_prefix(self):
        ms = trace(FLIGHTS)
        ms[3] = receipt("change", 25, -5, rid="booking_B")
        self.rejected(ms, "reservation_mismatch")
        ms[3] = receipt("change", 25, -5, user="customer_B")
        self.rejected(ms, "user_mismatch")
        ms[3] = receipt("change", 25, -5)
        ms[3]["content"] = ms[3]["content"].replace("method_B", "other")
        self.rejected(ms, "payment_mismatch")
        ms[3] = receipt("change", 25, -5)
        ms[3]["content"] = ms[3]["content"].replace("method_A", "other")
        self.rejected(ms, "history_mismatch")
        for pos, value in ((1, True), (3, 1)):
            data = json.loads(ms[pos]["content"])
            data["payment_history"][0].update(payment_id="method_A", flag=value)
            ms[pos]["content"] = json.dumps(data)
        self.rejected(ms, "history_mismatch")

    def test_no_amount_from_history_or_multiple_appends(self):
        ms = trace()
        ms[1] = receipt("lookup", 25, -2)
        for amounts, reason in (((25, -2), "not_one_append"), ((25, -2, -1, -2), "not_one_append"),
                                ((25, -2, 1), "nonnegative_append"), ((25, -2, 0), "nonnegative_append"),
                                ((25, -3), "history_mismatch"), ((25, -2, False), "invalid_receipt"),
                                ((25, -2, -1.0), "invalid_receipt"), ((25, -2, "-7"), "invalid_receipt")):
            ms[3] = receipt("change", *amounts)
            self.rejected(ms, reason)

    def test_json_rejects_duplicates_nonfinite_invalid_and_empty(self):
        ms = trace()
        valid = ms[3]["content"]
        for bad in ("[", "null", "[]", receipt("change")["content"],
                    valid.replace('"amount": -5', '"amount": 7, "amount": -5'),
                    valid.replace("-5", "NaN"), valid.replace("-5", "Infinity"),
                    valid.replace('"method_A"', 'null'), valid.replace('"method_B"', '" "')):
            ms[3]["content"] = bad
            self.rejected(ms, "invalid_receipt")

    def test_unenumerable_input(self):
        for bad in (None, {}, ["assistant"], [{"role": "assistant", "tool_calls": {}}]):
            with self.assertRaises(ValueError):
                align(bad)


if __name__ == "__main__":
    unittest.main()
