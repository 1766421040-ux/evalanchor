"""Regression tests for the three prompt controls. Keep the primary study untouched."""
from collections import Counter
import unittest

from transfer import probe
from transfer.contracts import ask


class Controls(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows, cls.stats = probe.verify()
        cls.fresh, _, cls.prior, _ = probe.first()

    def test_only_the_designated_example_changes(self):
        menu = list(range(8))
        for variant, text in (("omit", ""), ("swap", probe.OTHER)):
            expected = ask("B", "Notice.", menu)
            system = expected["messages"][0]
            self.assertEqual(system["content"].count(probe.EXAMPLE), 1)
            system["content"] = system["content"].replace(probe.EXAMPLE, text)
            self.assertEqual(probe.question(variant, "Notice.", menu), expected)
        with self.assertRaises(ValueError):
            probe.question("one", "Notice.", menu)

    def test_walkthrough(self):
        from engine import WINDOWS
        row = next(r for r in self.prior if r["id"] == "t01" and r["arm"] == "B" and r["order"] == 0)
        lookup = dict(zip("ABCDEFGH", (WINDOWS[x] for x in row["menu"]), strict=True))
        self.assertEqual([lookup[x] for x in "BDHC"], [(4, 7), (5, 7), (4, 6), (5, 8)])
        self.assertEqual([x.strip() for x in row["raw"].splitlines()], ["MUST S>=5 D>2", "KEEP BDH"])
        self.assertEqual(probe.decode(row, "B_prime")[0], [5])

    def test_complete_and_ordered_receipts(self):
        self.assertEqual(Counter(r["arm"] for r in self.rows), {"omit": 64, "swap": 64, "one": 256})
        self.assertEqual(len({r["promptSha256"] for r in self.rows}), 384)
        single = [r for r in self.rows if r["arm"] == "one"]
        for item in self.fresh:
            ids = sorted(r["menu"][0] for r in single if r["id"] == item["id"])
            self.assertEqual(ids, list(range(8)))
        for edit in ({"order": False}, {"inputSha256": "0" * 64}, {"menu": []}):
            rows = [dict(self.rows[0], **edit), *self.rows[1:]]
            with self.assertRaises(ValueError):
                probe.results(rows)

    def test_exact_copies_and_new_frequent_line(self):
        def tails(rows, arm):
            return {(r["id"], r["order"]): r["raw"].strip().splitlines()[-1].strip()
                    for r in rows if r["arm"] == arm}
        original = tails(self.prior, "B")
        swap = tails(self.rows, "swap")
        omit = tails(self.rows, "omit")
        self.assertEqual(set(original), set(swap))
        self.assertEqual(set(original), set(omit))
        self.assertEqual(sum(v == "KEEP BDH" for v in original.values()), 32)
        for output in (swap, omit):
            self.assertFalse({"KEEP ACG", "KEEP BDH"}.intersection(output.values()))
        count = [sum(v == "KEEP ACGH" for v in d.values()) for d in [original, omit, swap]]
        self.assertEqual(count, [0, 0, 39])
        self.assertEqual(sum(original[k] == "KEEP BDH" and swap[k] == "KEEP ACGH" for k in swap), 20)

    def test_binary_accuracy_and_abstentions(self):
        one = self.stats["one"]
        self.assertEqual(one["truth:prediction"], {"0:0": 153, "0:1": 31, "1:0": 34, "1:1": 38})
        self.assertEqual((one["correct"], one["alwaysExclude"], one["alwaysInclude"]), (191, 184, 72))
        self.assertEqual((one["counts"]["exact"], one["counts"]["invalid"]), (3, 6))
        # Invalidate just one of the eight replies for a previously exact item.
        idx = next(i for i, r in enumerate(self.rows) if r["arm"] == "one" and r["id"] == "t06")
        for edit in ({"raw": "0 or 1"}, {"finish": "length"}):
            broken = self.rows.copy()
            broken[idx] = dict(broken[idx], **edit)
            result = probe.results(broken)["one"]["counts"]
            self.assertEqual((result["exact"], result["invalid"]), (2, 7))

    def test_correct_action_is_not_a_certificate(self):
        row = next(r for r in self.rows if r["id"] == "t07" and r["arm"] == "omit" and r["order"] == 0)
        pred, _ = probe.decode(dict(row, arm="B"), "B_prime")
        truth = next(r["worlds"] for r in self.fresh if r["id"] == "t07")
        self.assertEqual(truth, [6])
        self.assertNotIn(6, pred)
        for mode in probe.MODES:
            result = probe.outcome(truth, mode, probe.policy(pred, mode, "common", []))
            self.assertEqual(result, {"action": "commit", "target": "commit", "valid": False})
