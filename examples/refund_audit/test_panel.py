"""Visible-reply parsing does not assume missing execution flags unless explicitly requested."""
import unittest

from visible.interface import decode, literals, question, sanitized
from visible.panel import final_answer, normalize
from visible.score_visible import routes


class Reader(unittest.TestCase):
    def test_malformed_markers_abstain(self):
        for malformed in ("X<think>Y</think>Z", "<think>X", "Y</think>Z", "<think>x</think>",
                          "<think></think><think></think>Answer", "<think><think></think>amount",
                          "The tag <THINK> should not appear", "<think>x</think>y</think>"):
            self.assertEqual(final_answer(malformed), ("", "malformed"))
        text, state = final_answer("\n<think>estimate $97</think>\n Refund of $42.15.")
        self.assertEqual((text, state), ("Refund of $42.15.", "stripped"))
        self.assertNotIn("97", str(question(text)))
        self.assertEqual(literals(text), [4215])
        self.assertEqual(final_answer(text), (text, "plain"))

    def test_missing_flags(self):
        ms = [{"role": "tool"}, {"role": "user"}, {"role": "tool", "error": None},
              {"role": "tool", "error": True}, {"role": "tool", "error": False}]
        self.assertEqual(normalize(ms, False)[0], ms)
        rebuilt, _, missing = normalize(ms, True)
        self.assertEqual(missing, 1)
        self.assertNotIn("error", ms[0])
        self.assertIs(rebuilt[0]["error"], False)
        self.assertEqual(rebuilt[1:], ms[1:])

    def test_no_text_published(self):
        self.assertEqual(sanitized("Some irrelevant text", "stop")["token"], None)
        self.assertEqual(sanitized("139", "length")["token"], None)
        self.assertEqual(sanitized("  1,000  ", "stop")["token"], None)
        self.assertEqual(sanitized("  1000.00 ", "stop")["token"], "1000.00")
        self.assertEqual(sanitized("NONE", "stop")["token"], "NONE")

    def test_no_invented_dollar_values(self):
        for text in ("We refunded $1,000.10", "USD 1000.10", "1,000.10 USD", r"Refunded \$1,000.10."):
            self.assertEqual(literals(text), [100010])
        self.assertEqual(literals("Passenger 135, booking X1000, 3 days, -$999, price $0.001."), [])
        self.assertEqual(decode(dict(token="100.00", finish="stop"), [100000]), (None, "absent_price"))
        self.assertEqual(decode(dict(token="100.00", finish="stop"), [10000]), (10000, "grounded"))

    def test_routing_without_a_ledger(self):
        row = dict(token="200", finish="stop")
        unit = dict(context=10000, singleDollar=None, legacyText=20000, prices=[10000, 20000])
        result, asked, _ = routes(unit, row)
        self.assertIsNone(result["union"])
        self.assertEqual(result["cascade"], 10000)
        self.assertFalse(asked)
        result, asked, _ = routes(dict(unit, context=None), row)
        self.assertTrue(asked)
        self.assertEqual((result["cascade"], result["union"]), (20000, 20000))
        result, asked, _ = routes(dict(unit, context=None, prices=[]), row)
        self.assertFalse(asked)
        self.assertIsNone(result["cascade"])
