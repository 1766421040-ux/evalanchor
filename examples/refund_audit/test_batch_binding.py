"""Regression tests for changing two names in a local copy of the reply."""
from copy import deepcopy
import unittest

from batch.binding import EVIDENCE, rename
from batch.binding_score import attach, group_counts, verify
from batch.context_scores import verify as parent
from collect import read_json


class SwapTests(unittest.TestCase):
    def test_rename(self):
        a, b = "XY002A","XY001B"
        s = "XY002A $10, XY001B $25. XY002A again. aXY001B0 and 0XY002A."
        new, counts = rename(s, a, b)
        self.assertEqual(new,"XY001B $10, XY002A $25. XY001B again. aXY001B0 and 0XY002A.")
        self.assertEqual(counts,[2,1])
        self.assertEqual(rename(new,a,b)[0],s)
        for text, first, second in ((s,a,a),("XY002A $5",a,b),(s,a,"a.b123"),("only xXY001B and XY002A",a,b)):
            with self.assertRaises(ValueError):
                rename(text, first, second)

    def test_same_set_can_have_the_wrong_assignment(self):
        initial = [44,10,10,24]
        def score(values):
            return group_counts(initial,values,initial,{0,2},False,False)
        correct = score([44,24,10,10])
        self.assertTrue(correct["bothExact"] and correct["caughtOnlyPair"])
        stale = score(initial)
        self.assertTrue(stale["keptOldWhenExact"] and stale["bothItemsStale"])
        self.assertFalse(stale["caughtOnlyPair"] or stale["exactAfter"])
        partial = score([None,24,None,10])
        self.assertTrue(partial["caughtOnlyPair"] and partial["bothItemsFollow"] and partial["totalChanged"])
        self.assertFalse(partial["exactAfter"])
        self.assertEqual(partial["otherFieldsChanged"],1)
        with self.assertRaises(ValueError):
            group_counts(initial,initial,initial,{0,1},False,False)

    def test_accounting(self):
        result = verify()
        self.assertEqual(result["sources"], {"bookings":26, "pairs":26, "laterWithReference":188,
                         "laterReferenceSeen":179, "refundMultisets":20, "largest":44, "distinctReferencedAmounts":24})
        self.assertEqual((result["calls"],result["nameOccurrences"]), (160,176))
        self.assertEqual(len(result["byTask"]),6)
        for m, n in (("P", 63), ("K", 79)):
            row = result["all"][m]
            self.assertEqual((row["exactBefore"],row["groups"],row["items"]), (n,80,272))
            self.assertEqual(row["exactAfter"], row["bothExact"]+row["gained"])
            self.assertEqual(row["exactBefore"], row["bothExact"]+row["lost"])
            self.assertEqual(row["lost"], row["keptOldWhenExact"]+row["otherWhenExact"])
            self.assertLessEqual(row["bothExact"], row["caughtOnlyPair"])
            self.assertLessEqual(row["exactAfter"], row["bothItemsFollow"])
            for totals in (result["byTask"],result["byPeriod"]):
                for key,val in row.items():
                    self.assertEqual(sum(group[m][key] for group in totals.values()),val)

    def test_changed_pair_or_record_is_rejected(self):
        src = EVIDENCE / "binding"
        data = read_json(EVIDENCE / "data.json")
        rows = parent()
        index = read_json(src / "inputs.json")
        records = read_json(src / "generations.json")
        for variant in ("pair","reuse","lost","type","repeat"):
            copy, calls, old = deepcopy(index), deepcopy(records), set()
            if variant == "pair":
                copy["choices"][0]["pair"].reverse()
            elif variant == "reuse":
                old.add(calls[0]["inputSha256"])
            elif variant == "lost":
                calls.pop()
            elif variant == "type":
                calls[0]["outputTokens"] = False
            else:
                calls[0] = calls[1]
            with self.subTest(change=variant), self.assertRaises(ValueError):
                attach(rows,copy,calls,data,old)
