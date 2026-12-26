"""Post-hoc checks are separate from the original accepted outputs."""
from contextlib import redirect_stdout
from copy import deepcopy
from io import StringIO
from itertools import product
import unittest

from batch.diagnostics import feasible, removals, diagnose
from batch.rejections import diagnose as rejection, report
from batch.score import EVIDENCE, verify
from collect import read_json


class Checks(unittest.TestCase):
    def test_positive_refunds(self):
        # Enumerate possible total prices, independent of the closed form.
        for t, a, b, c in product((None, 1, 2, 3, 5, 7), repeat=4):
            options = [range(1,8) if v is None else [v] for v in (a, b, c)]
            possible = t is None or any(sum(v) == t for v in product(*options))
            self.assertEqual(feasible([t,a,b,c]), possible)
        for row in [[0, None, 1], [1, False, None], [99,-1,1]]:
            with self.assertRaises(ValueError):
                feasible(row)

    def test_single_field_omission_can_target_the_wrong_fact(self):
        self.assertEqual(removals([125,None,125]), [0,2])
        self.assertEqual(removals([125,None,124]), [])
        self.assertEqual(removals([125,50,75]), [])
        self.assertEqual(removals([125,75,50]), [])
        # A shared subtotal is repeated. The total is true, and removing it
        # is the only way to make this example consistent with ONE omission.
        self.assertEqual(removals([125,75,75,50]), [0])

    def test_submission_costs_and_review(self):
        stats = diagnose(verify())
        retry = stats["retry"]["P/K"]
        self.assertEqual((retry["calls"], retry["inputTokens"], retry["outputTokens"]), (182,83341,4627))
        self.assertEqual((retry["items"]["exact"], retry["total"]["flags"], retry["total"]["confirmed"]),
                         (275,8,1))
        hold = stats["positive"]["K"]
        self.assertEqual(hold["oneFieldOmissions"], {"b030":[0,2],"b070":[0],"b085":[0,2]})
        self.assertEqual((hold["items"]["exact"], hold["items"]["flags"], hold["total"]["exact"],
                          hold["total"]["flags"], hold["total"]["confirmed"]), (270,0,30,1,1))

    def test_classify(self):
        ids = ["AX7000","BT2000"]
        for raw, finish, expected in [
            ("NONE|NONE", "stop", "short"), ("2|3|4|5", "stop","long"), ("1\n2|3|4","stop","lines"),
            ("NONE|2|", "length","length"), ("NONE|$1|NONE","stop","invalidValue"),
            ("TOTAL=3|BT2000=2|AX7000=1","stop","otherParser")
        ]:
            self.assertEqual(rejection(raw,finish,False,ids)["kind"], expected)

    def test_published_diagnostics(self):
        saved = read_json(EVIDENCE / "rejections.json")
        with redirect_stdout(StringIO()):
            counts = report(EVIDENCE, saved, released=True)
        self.assertEqual(counts["P"], {"short":13, "long":5, "length":4, "invalidValue":10})
        self.assertEqual(counts["R"], {"short":15, "long":3, "length":3, "invalidValue":8})
        self.assertEqual(counts["KR"], {"invalidPairs":2})
        self.assertFalse(counts["K"])
        for check in ("missing","shape","unexpected","badFrame"):
            data = deepcopy(saved)
            row = next(r for r in data if r["method"] == "P" and r["diagnostic"]["kind"] == "invalidValue")
            if check == "missing":
                data.pop()
            elif check == "shape":
                row["diagnostic"]["columns"] += 1
            elif check == "unexpected":
                row["text"] = "extra"
            else:
                row["diagnostic"].update(kind="otherParser",form="pairs",otherFrame="not a frame")
            with self.subTest(change=check), self.assertRaises(ValueError):
                report(EVIDENCE,data)
            with self.assertRaises(ValueError):
                report(EVIDENCE,data,released=True)
