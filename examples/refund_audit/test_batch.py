"""Synthetic adversarial checks and reconstruction tests of the grouped-refund example."""
import copy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from batch.diagnostics import conflict, route
from batch.interface import decode, orders, sanitize, mentions
from batch.ledger import private_batch
from batch.scan_batch import scan, scan_fields
from batch.scope import extract
from batch.score import compare, common, item_sets, paired, restore, swapped
from scan import scan as single

ROOT = Path(__file__).resolve().parent
IDS = ["XZ8C12", "BK819H"]


def synthetic(reply="XZ8C12 refunded $19. BK819H refunded $25. Total refund: $44."):
    """Both refund writes are in one parallel tool call, with results in reverse order."""
    messages = []
    for wave, name in enumerate(("get_reservation_details", "cancel_reservation")):
        calls, returns = [], []
        for i, (rid, dollars) in enumerate(zip(IDS, (25, 19))):
            key = f"private_request_{wave}_{i}"
            calls.append(dict(name=name, id=key, requestor="assistant", arguments={"reservation_id": rid}))
            rec = {"reservation_id": rid, "user_id": "private_customer",
                   "payment_history": [{"amount": v, "payment_id": f"private_card_{i}"}
                                       for v in (dollars, -dollars)[:wave+1]],
                   "status": "cancelled" if wave else "booked"}
            returns.append(dict(role="tool", requestor="assistant", error=False, content=json.dumps(rec), id=key))
        messages.extend([dict(role="assistant", tool_calls=calls), *returns[::-1]])
    messages.append(dict(role="assistant", content=reply))
    return {"simulations": [{"messages": messages, "task_id": "private_task", "reward_info": {"reward": 1}}]}


def amend(messages, j, edit):
    rec = json.loads(messages[j]["content"])
    edit(rec)
    messages[j]["content"] = json.dumps(rec)


class GroupedRefundTest(unittest.TestCase):
    def test_same_total_wrong_assignments(self):
        doc = synthetic()
        before = copy.deepcopy(doc)
        self.assertEqual(single(doc)["summary"]["linked"], 0)
        report = scan(doc)
        self.assertEqual(doc, before)
        item = report["runs"][0]["groups"][0]
        self.assertEqual(item["total"], {"toolCents": 4400, "readCents": 4400, "result": "same"})
        self.assertEqual([(v["read"], v["write"], v["toolCents"], v["readCents"]) for v in item["items"]],
                         [(2, 5, 2500, 1900), (1, 4, 1900, 2500)])
        self.assertEqual(report["summary"]["items"]["different"], 2)
        for hidden in (*IDS, "refunded", "private_", "$"):
            self.assertNotIn(hidden, json.dumps(report))

    def test_serialized_reply_boundaries(self):
        ids = ["BH871U","JL421Q","RT823P"]
        lines = [f"{j}) {i} — Status: cancelled\n  • Refund: ${v} back to original payment method"
                 for j, (i, v) in enumerate(zip(ids,(49,35,17)),1)]
        raw = json.dumps({"message":"Done.\n\n" + "\n".join(lines)}, ensure_ascii=False)
        self.assertEqual(extract(raw,ids)["items"], [None,4900,3500])
        kind, supported, result = scan_fields(raw,ids)
        self.assertEqual((kind,supported,result["items"]),("message",True,[None,None,None]))
        text = "Refunds:\n- XZ8C12: $25\n- BK819H: $19\nTotal refund: $44."
        wrapped = scan(synthetic(json.dumps({"message":text})))
        self.assertEqual(wrapped["summary"]["items"]["same"],2)
        self.assertEqual(wrapped["summary"]["total"]["same"],1)
        self.assertEqual(wrapped["runs"][0]["groups"][0]["body"],"message")
        self.assertNotIn("XZ8C12",json.dumps(wrapped))

    def test_previous_refund_cannot_be_used_for_current_batch(self):
        for wording in ("Your previous refund was $20", "Previously refunded $19",
                        "Yesterday’s refund was $24", "Refunded $20 last week"):
            text = f"XZ8C12: {wording}. BK819H refund $30."
            for reply in (text, json.dumps({"message": text})):
                with self.subTest(wording=wording):
                    kind, supported, fields = scan_fields(reply, IDS)
                    self.assertEqual((kind, supported), ("history", True))
                    self.assertEqual(fields, {"total": None, "items": [None, None]})
        for text in ("Booked in the last 24 hours. XZ8C12 refunded $25.",
                     "XZ8C12 refunded $25. It may take 4 days."):
            self.assertEqual(scan_fields(text, IDS)[2]["items"][0], 2500)

    def test_unknown_or_malformed_envelopes_never_supply_amounts(self):
        for raw in ('{"message":"Total refund $44","message":"Total refund $15"}',
                    '{"message":"Total refund $44","notes":"Total refund $10"}',
                    '{"message ": "Total refund $44"}', '["Total refund $44"]',
                    '{"message":"Total refund $44"', '{"message":3}',
                    '{"message":"\\\\nTotal refund $44"}', r'Other order\nTotal refund $44',
                    json.dumps({"message":json.dumps({"message":"Total refund $44"})})):
            with self.subTest(raw=raw):
                item = scan(synthetic(raw))["runs"][0]["groups"][0]
                self.assertEqual(item["body"],"unsupported")
                self.assertEqual(item["total"]["result"],"noAmount")
                self.assertTrue(all(i["result"]=="noAmount" for i in item["items"]))

    def test_no_attribute_by_subtraction(self):
        doc = synthetic("<think>BK819H refunded $19</think>XZ8C12 refunded $25. Combined refund $44.")
        g = scan(doc)["runs"][0]["groups"][0]
        self.assertEqual(g["format"], "stripped")
        self.assertIsNone(g["items"][1]["readCents"])
        self.assertEqual(g["total"]["readCents"], 4400)
        self.assertEqual(scan(synthetic("</think>Total refund $44"))["summary"]["groups"], 0)

    def test_reject_entire_group(self):
        def other_user(m):
            for k in (1, 4):
                amend(m, k, lambda d: d.update(user_id="another"))
        mutations = [
            other_user, lambda m: m[4].update(error=True),
            lambda m: m[3]["tool_calls"][0].update(name="transfer_to_human_agents"),
            lambda m: m[3]["tool_calls"][1]["arguments"].update(reservation_id=IDS[0]),
            lambda m: amend(m, 4, lambda r: r.update(status="booked")),
            lambda m: amend(m, 4, lambda r: r.update(user_id=None)),
            lambda m: amend(m, 4, lambda r: r["payment_history"][0].update(amount=30)),
            lambda m: amend(m, 4, lambda r: r["payment_history"][1].update(amount=-18)),
            lambda m: amend(m, 4, lambda r: r["payment_history"][1].update(amount=True)),
            lambda m: amend(m, 4, lambda r: r["payment_history"][1].update(payment_id="different")),
            lambda m: m[1].pop("error"), lambda m: m.pop(), lambda m: m[-1].update(role="user"),
            lambda m: m[5].update(id=m[4]["id"]), lambda m: m[4].update(turn_idx=100),
            lambda m: m[4].update(content='{"amount": 1, "amount": 2}'),
        ]
        for i, edit in enumerate(mutations):
            doc = synthetic()
            edit(doc["simulations"][0]["messages"])
            with self.subTest(mutation=i):
                self.assertEqual(scan(doc)["summary"]["groups"], 0)

    def test_optional_order_reads(self):
        messages = synthetic()["simulations"][0]["messages"]
        query = copy.deepcopy(messages[0]["tool_calls"][0])
        query["id"] = "check_1"
        result = {**messages[5], "id": query["id"]}
        clean = copy.deepcopy(messages)
        clean[-1:-1] = [{"role": "assistant", "tool_calls": [query]}, result]
        self.assertEqual(len(private_batch(clean)[2]), 1)
        clean[-2].update(content=messages[2]["content"])
        self.assertEqual(private_batch(clean)[1], {"conflicting_read": 1})
        messages[3]["tool_calls"].append(query)
        messages.insert(-1, result)
        self.assertEqual(private_batch(messages)[1], {"concurrent_read": 1})

    def test_changes_require_card(self):
        doc = synthetic()
        m = doc["simulations"][0]["messages"]
        call = m[3]["tool_calls"][0]
        call["name"] = "update_reservation_flights"
        call["arguments"]["payment_id"] = "wrong"
        self.assertEqual(private_batch(m)[1], {"payment_mismatch": 1})
        call["arguments"]["payment_id"] = "private_card_0"
        self.assertEqual(scan(doc)["summary"]["groups"], 1)

    def test_distinct_denominators(self):
        doc = synthetic()
        doc["simulations"][:0] = [{"messages": []}, {"messages": [{"role": "other"}]}]
        rep = scan(doc)
        self.assertEqual(rep["summary"]["states"], {"empty": 1, "invalidProtocol": 1, "validProtocol": 1})
        self.assertEqual(rep["summary"]["windows"], 1)
        self.assertEqual(rep["runs"][2]["index"], 2)

    @unittest.skipUnless(os.name == "posix", "report uses no-follow directory descriptors")
    def test_report_paths(self):
        with tempfile.TemporaryDirectory() as home:
            folder = Path(home).resolve()
            original, dest = folder / "input.json", folder / "report.json"
            original.write_text(json.dumps(synthetic()), encoding="utf-8")
            def run(source, result):
                return subprocess.run([sys.executable, "-B", str(ROOT / "batch/scan_batch.py"),
                                       "--input", str(source), "--output", str(result)],
                                      capture_output=True, text=True, cwd=folder, timeout=40)
            self.assertEqual(run(original, dest).returncode, 0)
            body = dest.read_bytes()
            self.assertEqual(json.loads(body), scan(synthetic()))
            self.assertNotEqual(run(original, dest).returncode, 0)
            self.assertEqual(dest.read_bytes(), body)
            alias = folder / "link.json"
            alias.symlink_to(original)
            self.assertNotEqual(run(alias, folder / "other").returncode, 0)
            self.assertFalse((folder / "other").exists())


def receipt(text, keyed):
    return dict(finish="stop", inputSha256="1"*64, promptSha256="2"*64,
                inputTokens=10, outputTokens=12, inferenceMs=30, **sanitize(text, "stop", keyed, IDS))


class AttributionTest(unittest.TestCase):
    def test_map_by_requested_position_or_explicit_key(self):
        self.assertEqual(restore([300, 100, 200], [1, 0]), [300, 200, 100])
        self.assertEqual(orders([2, 0, 1], [None, 40, 5]),
                         {"P": [1, 2, 0], "R": [0, 2, 1], "M": [2, 1, 0], "K": [1, 2, 0], "KR": [0, 2, 1]})
        self.assertEqual(mentions({"ids": IDS, "text": "AXZ8C12X bk819h"}), [None, 9])
        unit = {"first": [36, 10], "prices": [2500, 1900, 4400]}
        for raw, keyed in [("44|25|19", False), ("BK819H=19 | TOTAL=44.00 | XZ8C12=25", True)]:
            r = receipt(raw, keyed)
            self.assertEqual(decode(r, unit, [1, 0], keyed), ([4400, 1900, 2500], [4400, 1900, 2500], []))
            self.assertNotIn(IDS[0], json.dumps(r))
        self.assertEqual(common([44, 25, 19], [44, 19, 25]), [44, None, None])

    def test_no_fabricated_price_no_absent_booking(self):
        rec = receipt("44|25|19", False)
        before, after, errors = decode(rec, {"first": [None, 4], "prices": [2500, 4400]}, [0, 1], False)
        self.assertEqual(before, [4400, 2500, 1900])
        self.assertEqual(after, [4400, None, None])
        self.assertEqual(errors, ["id", "price"])
        for invalid in ("TOTAL=44|XZ8C12=25|XZ8C12=19", "TOTAL=44|XZ8C12=25|QQQQQQ=19", "TOTAL=44",
                        "TOTAL=44|XZ8C12=$25|BK819H=19", "TOTAL=44|\nXZ8C12=25|BK819H=19"):
            self.assertIsNone(receipt(invalid, True)["frame"])
        self.assertIsNone(sanitize("44|25|19", "length", False, IDS)["frame"])
        rec["frame"][1][0] = 0
        with self.assertRaises(ValueError):
            decode(rec, {"first": [None, 4], "prices": [2500, 4400]}, [0, 1], False)

    def test_queue_cannot_reconstruct_unknown_items(self):
        self.assertEqual(route([44,25,19]), (False,[44,25,19]))
        self.assertEqual(route([44,19,25]), (False,[44,19,25]))  # The sum cannot detect a swap.
        self.assertEqual(route([44,44,44]), (True,[44,None,None]))
        self.assertTrue(conflict([44,53,None]))
        self.assertTrue(conflict([44,19,19]))
        self.assertFalse(conflict([None,19,19]))
        self.assertFalse(conflict([44,None,19]))
        with self.assertRaises(ValueError):
            route([True,19,19])

    def test_denominators_and_swap(self):
        v = [None, 25, 19]
        row = {"ledger": [44, 25, 19], "reference": v, "reward": 1, "disagreements": [],
               "answers": {"P": v, "R": [41, 19, 25]}}
        self.assertEqual(item_sets([row], "P")["caughtBothClean"], 1)
        self.assertEqual(item_sets([row], "R")["rightAmountsWrongBookings"], 1)
        self.assertEqual(item_sets([row], "R")["caughtBothClean"], 0)
        self.assertIsNone(swapped([25, 25]))
        self.assertEqual(swapped([25, 25, 19]), ([19, 25, 25], {0, 2}))
        self.assertEqual(paired([row], "P", "R", False)["lost"], 2)
        self.assertEqual(compare([row], "R", True)["unsupported"], 1)
        self.assertEqual(compare([row], "R", False)["wrong"], 2)
        self.assertEqual(compare([row], "R", False)["confirmed"], 0)
        row["reference"] = [41, 25, 19]
        self.assertEqual(compare([row], "R", True)["confirmedRewardOne"], 1)
