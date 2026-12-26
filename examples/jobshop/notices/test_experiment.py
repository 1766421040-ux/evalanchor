"""Unit tests use injected strings, never saved as model receipts."""
import copy
from itertools import combinations
import unittest

from run import HERE, read
from analysis import summarize
from experiment import (LETTERS, MODES, VIEWS, decide, load_json, make_input, option, outcome,
                        parse, permutation, policy, schedule, score)
from order_checks import choose


class Interpretation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = read(HERE / "notices.json")
        cls.trials = list(schedule(cls.data))
        labels = {n["id"]: n["worlds"] for part in cls.data.values() for n in part}
        cls.perfect = []
        for ident, inputs in cls.trials:
            letters = "".join(ch for ch, i in zip(LETTERS, ident["menu"], strict=True)
                              if i in labels[ident["id"]])
            cls.perfect.append(dict(ident, raw=letters, finish="stop", promptSha256="f"*64,
                                    inputTokens=1, outputTokens=2, inferenceMs=1))

    def test_permutations_and_payload(self):
        self.assertEqual(len(self.trials), 208)
        self.assertEqual(len({r["inputSha256"] for r, _ in self.trials}), 208)
        for row in self.data["test"]:
            ordinary = permutation(row["pair"], 0)
            self.assertEqual(permutation(row["pair"], 1), ordinary[::-1])
            for view in VIEWS:
                request = make_input(row["message"], ordinary, view)
                self.assertEqual(request["tools"], [])
                self.assertFalse(request["generation"]["enable_thinking"])
                system, user = request["messages"]
                self.assertEqual(user["content"].split("\n")[-1], row["message"])
                for hidden in (row["id"], row["pair"], "worlds", "due13", "clarify", "commit", "escalate"):
                    self.assertNotIn(hidden, system["content"] + user["content"])
        for menu in ([0]*8, list(range(7)), [False, *range(1, 8)]):
            with self.assertRaises(ValueError):
                make_input("unknown", menu, "intervals")
        self.assertEqual(option(6, "intervals"), "[6,8)")
        self.assertIn("停机时刻6、7", option(6, "derived"))
        self.assertIn("起止变化不适用", option(0, "derived"))

    def test_strict_parse(self):
        menu = list(reversed(range(8)))
        self.assertEqual(parse("\n HA ", "stop", menu), [0, 7])
        for value in ("", "AA", "a", "I", "AB.", "BC\nD", "A B", "answer: A", 4, "Ａ"):
            self.assertEqual(parse(value, "stop", menu), [])
        self.assertEqual(parse("ABC", "length", menu), [])
        for raw in ('{"label": 0, "label": 1}', '[NaN]', '[Infinity]'):
            with self.assertRaises(ValueError):
                load_json(raw)
        for name in ("first", "ask_multi", "common"):
            self.assertEqual(policy([], "due13", name, menu), {"action": "invalid", "plan": None})

    def test_record_identity_and_schema(self):
        for records in (self.perfect[:-1], self.perfect + self.perfect[:1],
                        [self.perfect[1], *self.perfect[1:]]):
            with self.assertRaises(ValueError):
                score(self.data, records)
        for key, value in (("order", False), ("finish", "error"), ("promptSha256", "none"),
                           ("inputTokens", 0), ("outputTokens", 33), ("reference", 2)):
            with self.assertRaises(ValueError):
                score(self.data, [dict(self.perfect[0], **{key: value}), *self.perfect[1:]])
        changed = copy.deepcopy(self.data)
        changed["test"][0]["worlds"] = [2, 2]
        with self.assertRaises(ValueError):
            list(schedule(changed))

    def test_oracle_counts(self):
        report = summarize(self.data, self.perfect)["test"]
        self.assertEqual(report["referenceOneOrder"], {"commit": 42, "clarify": 82, "escalate": 20})
        self.assertEqual(report["alwaysAskTwoOrders"], 164)
        for view in VIEWS:
            result = report[view]
            self.assertEqual((result["bothOrdersExact"], result["bothFormsBothOrders"]), (48, 24))
            self.assertEqual(result["sensitiveToOrder"], [])
            self.assertEqual(result["policies"]["common"]["passed"], 288)
            self.assertLess(result["policies"]["ask_multi"]["passed"], 288)
            self.assertLess(result["policies"]["first"]["passed"], 288)
            for key, item in result["reversalChecks"].items():
                self.assertEqual(item["calls"], 48 if key in ("ordinary", "reversed") else 96)
                self.assertEqual((item["scored"], item["passed"]), (144, 144))
                self.assertFalse(item["lostVsOrdinary"] or item["gainedVsOrdinary"])

    def test_incomplete_is_not_repaired(self):
        changed = list(self.perfect)
        index = next(i for i, row in enumerate(changed) if row["id"] == "n01" and
                     row["view"] == "intervals" and row["order"] == 1)
        changed[index] = dict(changed[index], finish="length")
        stats = summarize(self.data, changed)["test"]["intervals"]
        self.assertEqual((stats["bothOrdersExact"], stats["bothFormsBothOrders"]), (47, 23))
        self.assertEqual(stats["policies"]["common"]["invalidOutputs"], 3)
        for key in ("union", "ask_if_different"):
            self.assertEqual(stats["reversalChecks"][key]["incorrectByAction"]["invalid"], 3)

    def test_order_policy_and_plan_validity(self):
        left = {"pred": [1], "menu": list(range(8))}
        right = {"pred": [6], "menu": list(reversed(range(8)))}
        self.assertEqual(choose(left, right, "union", "optimal")["action"], "clarify")
        right["pred"] = [2]
        self.assertEqual(choose(left, right, "union", "due13")["action"], "commit")
        self.assertEqual(choose(left, right, "ask_if_different", "due13")["action"], "clarify")
        self.assertEqual(policy([1, 2], "optimal", "first", right["menu"]), decide([2], "optimal"))
        for a, b in combinations(range(8), 2):
            for mode in MODES:
                candidate = outcome([a], mode, decide([b], mode))
                if candidate == {"action": "commit", "target": "commit", "valid": False}:
                    return
        self.fail("A valid label alone must not establish plan feasibility")


if __name__ == "__main__":
    unittest.main()
