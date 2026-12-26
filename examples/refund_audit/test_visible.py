"""Tests for the answer-only sensitivity check and the separate fallback process."""
from copy import deepcopy
import unittest

from collect import fingerprint, read_json
from visible import panel, review, reroute, run_visible


class Formats(unittest.TestCase):
    def test_suffix_is_separate_and_requires_two_nonempty_parts(self):
        text = "Calculation $3</think>\nI refunded $45."
        self.assertEqual(panel.final_answer(text), ("", "malformed"))
        self.assertEqual(panel.final_answer(text, prefixed=True), ("I refunded $45.", "suffix_only"))
        for value in ("</think>$5", "$1</think> ", "$1</think>x</think>$5", "<THINK>X</think>result"):
            self.assertEqual(panel.final_answer(value, prefixed=True), ("", "malformed"))
        messages = [{"role": "assistant", "content": text}, {"role": "user", "content": text},
                    {"role": "assistant", "content": text, "tool_calls": [{"id": "test"}]}]
        copy = deepcopy(messages)
        fixed, labels, _ = panel.normalize(messages, False, prefixed=True)
        self.assertEqual(messages, copy)
        self.assertEqual(labels, {0: "suffix_only"})
        self.assertEqual(fixed[1:], messages[1:])
        self.assertNotIn("$3", fixed[0]["content"])

    def test_first_protocol_and_both_compatibility_switches(self):
        self.assertEqual(review.initial(), 302)
        data = read_json(run_visible.EVIDENCE / "data.json")
        events = data["events"]
        self.assertEqual(sum(s["runs"] for s in data["files"].values()), 1600)
        self.assertEqual(len({(e["source"], e["index"]) for e in events}), 325)
        self.assertEqual({e["source"] for e in events if not e["strict"]}, {"toolorchestra"})
        self.assertEqual({e["source"] for e in events if e["format"] == "suffix_only"}, {"qwenMaxJan"})
        self.assertEqual({e["source"] for e in events if e["format"] == "stripped"}, {"qwen3max"})
        for flags, suffix, expected in ((False, False, 296), (True, False, 302),
                                        (False, True, 327), (True, True, 333)):
            n = sum((flags or e["strict"]) and (suffix or e["format"] != "suffix_only") for e in events)
            self.assertEqual(n, expected)

    def test_text_scope_changes_the_reference(self):
        packet = review.payload()
        events = list(zip(packet["data"]["events"], packet["rows"], strict=True))
        self.assertEqual(sum(r["hadRaw"] for _, r in events), 288)
        changes = [(e["source"], e["index"], e["reply_index"], r["rawConsensus"], r["consensus"])
                   for e, r in events if r["hadRaw"] and r["rawConsensus"] != r["consensus"]]
        self.assertEqual(changes, [("qwen3max", 78, 22, 49000, None)])
        self.assertEqual(len({u["inputSha256"] for u in packet["data"]["units"]}), 333)
        self.assertEqual(sum(u["reuse"] for u in packet["data"]["units"]), 243)
        prices = {u["key"]: u["prices"] for u in packet["data"]["units"]}
        missing = sorted((e["source"], e["index"]) for e, r in events
                         if r["consensus"] is not None and r["consensus"] not in prices[r["key"]])
        self.assertEqual(missing, [("gpt5", 18), ("gpt5", 71), ("gpt5", 86)])


class Routing(unittest.TestCase):
    def test_never_ask_about_resolved_or_unpriced_text(self):
        requests = [{"text": "answer " + x} for x in "abc"]
        units = [{"key": "v000" + str(i), "inputSha256": fingerprint(req),
                  "context": 500 if i == 1 else None, "prices": [] if i == 2 else [500]}
                 for i, req in enumerate(requests, 1)]
        calls = []

        def infer(query):
            calls.append(query)
            return {"raw": "5.00", "finish": "stop", "inputTokens": 8,
                    "outputTokens": 4, "inferenceMs": 1, "promptSha256": "f" * 64}

        output = reroute.execute(units, requests, infer)
        self.assertEqual(calls, [requests[2]])
        self.assertEqual(output[0]["token"], "5.00")
        self.assertNotIn("raw", output[0])
        self.assertEqual(reroute.compare(units, output, output)["calls"], 1)
        with self.assertRaises(ValueError):
            reroute.execute(units, requests[::-1], infer)
        with self.assertRaises(ValueError):
            reroute.compare(units, [], output)
        changed = dict(output[0], promptSha256="a" * 64)
        with self.assertRaises(ValueError):
            reroute.compare(units, [changed], output)
        changed = dict(output[0], token="NONE", outputSha256="b" * 64)
        self.assertEqual(reroute.compare(units, [changed], output)["changed"],
                         {"raw": ["v0003"], "decoded": ["v0003"]})

    def test_routed_model_calls(self):
        stats = reroute.audit(run_visible.EVIDENCE / "routed.json")
        self.assertEqual((stats["answeredByRule"], stats["noPrice"], stats["calls"]), (138, 91, 104))
        self.assertEqual(stats["changed"], {"raw": [], "decoded": []})
