"""Adversarial inputs, paired comparisons and receipts. No inference in CI."""
from copy import deepcopy
from itertools import combinations
import unittest

from run import HERE, read
from transfer.contracts import ask, decode, interpret
from transfer.study import check_data, report, trials, validate_row


class Language(unittest.TestCase):
    def test_half_open_and_cancel(self):
        self.assertEqual(interpret("CANCEL"), [0])
        self.assertEqual(interpret("MUST"), list(range(1, 8)))
        self.assertEqual(interpret("MAYBE"), list(range(8)))
        self.assertEqual(interpret("MAYBE UP=6"), [0, 1])
        self.assertEqual(interpret("MUST UP=6"), [1])
        self.assertEqual(interpret("MUST DOWN=6"), list(range(2, 8)))
        self.assertEqual(interpret("MUST D=2"), [1, 2, 6])
        self.assertEqual(interpret("MUST K=2"), [3])
        self.assertEqual(interpret("MUST K=1 S>4"), [2])
        self.assertEqual(interpret("MUST S!=5 E>=7 D<5 K<=1"), [4, 6])
        self.assertEqual(interpret("MAYBE S>9"), [0])

    def test_bad_programs_and_empty_sets(self):
        for value in ("", "\n", "   ", "CANCEL UP=7", "PASS", "MUST E=6 S=5", "MUST D==3",
                      "MUST D=03", "MUST D=2.0", "MUST K>2", "MUST DOWN>4", "MUST S>=４",
                      "MUST E=7\nKEEP A", "MUST " + " S=4" * 9, "MUST" + " " * 157,
                      "MUST E=100", "MUST S=4+1", "MUST __import__('sys')", None, True):
            with self.subTest(value=value):
                self.assertEqual(interpret(value), [])

    def test_shared_envelope_independent_fields(self):
        b = dict(arm="B", finish="stop", menu=list(range(8)))
        raw = "MUST E=7\nKEEP A"
        self.assertEqual(decode(dict(b, raw=raw), "B")[0], [0])
        self.assertEqual(decode(dict(b, raw=raw), "B_prime")[0], [2, 3])
        for value, sets in [("!!\nKEEP A", ([0], [])), ("MUST E=7\nKEEP BB", ([], [2, 3])),
                            ("MUST E=7", ([], [])), (raw + "\nmore", ([], []))]:
            for arm, expected in zip(("B", "B_prime"), sets):
                self.assertEqual(decode(dict(b, raw=value), arm)[0], expected)
                self.assertEqual(decode(dict(b, raw=raw, finish="length"), arm), ([], ""))
        with self.assertRaises(ValueError):
            ask("B_prime", "test", list(range(8)))
        with self.assertRaises(ValueError):
            ask("C", "test", list(range(8)))


class Protocol(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.old = read(HERE / "notices.json")
        used = {tuple(r["worlds"]) for rs in cls.old.values() for r in rs}
        sets = [[i] for i in range(8)] + [list(w) for w in combinations(range(8), 2) if w not in used][:8]
        cls.fresh = [{"id": f"t{i+1:02d}", "pair": f"q{1+i%16:02d}", "message": f"test-{i}",
                      "worlds": sets[i%16]} for i in range(32)]
        cls.inputs = list(trials(cls.fresh, cls.old))
        cls.rows = [dict(meta, finish="stop", promptSha256="a"*64, inputTokens=5,
                         outputTokens=5, inferenceMs=5,
                         raw={"A": "B", "B": "CANCEL\nKEEP A", "C": "CANCEL"}[meta["arm"]])
                    for meta, _ in cls.inputs]

    def test_budget_and_blinding(self):
        self.assertEqual(len(self.inputs), 208)
        for k in range(32):
            chunk = self.inputs[5*k:5*k+5]
            blocks = {(r["arm"], r["order"]): (r, req) for r, req in chunk}
            self.assertEqual(len(blocks), 5)
            for order in (0, 1):
                self.assertEqual(blocks["A", order][1]["messages"][1], blocks["B", order][1]["messages"][1])
            self.assertEqual(blocks["A", 0][0]["menu"], blocks["B", 1][0]["menu"][::-1])
            self.assertEqual(blocks["C", 0][0]["menu"], [])
            self.assertEqual(blocks["C", 0][1]["messages"][1]["content"], f"本次通知\ntest-{k}")
        stats = report(self.fresh, self.old, self.rows)
        self.assertEqual(stats["ordinary"]["B_prime"]["calls"], 0)
        self.assertEqual(stats["ordinary"]["B_prime"]["inputTokens"], 0)
        self.assertEqual(stats["ordinary"]["C"]["exact"], 2)
        self.assertEqual(stats["ordinary"]["C"]["bothForms"], 1)
        self.assertNotIn("C", stats["reversed"])
        self.assertEqual(stats["seenC"]["calls"], 48)

    def test_incomplete_or_malformed(self):
        replace = deepcopy(self.fresh)
        replace[0]["worlds"] = [False]
        with self.assertRaises(ValueError):
            check_data(replace, self.old)
        with self.assertRaises(ValueError):
            report(self.fresh, self.old, self.rows[:-1])
        with self.assertRaises(ValueError):
            report(self.fresh, self.old, self.rows[::-1])
        for patch in ({"order": False}, {"arm": "B_prime"}, {"outputTokens": 33},
                      {"inputSha256": "f"*64}, {"inputTokens": True}, {"extra": 0}):
            with self.assertRaises(ValueError):
                validate_row({**self.rows[0], **patch}, *self.inputs[0])


if __name__ == "__main__":
    unittest.main()
