"""Exhaustive time-grid cross-check independent of both scheduling algorithms."""
from collections import Counter
from itertools import combinations
import json
import unittest

if __package__:
    from .engine import MODES, WINDOWS, decide, joint, validate
else:
    from engine import MODES, WINDOWS, decide, joint, validate


# Pin the interpretation separately from the engine. Each set contains all
# integer ticks occupied on M1. The first scenario has no downtime.
BLOCKS = (set(), {4, 5}, {5, 6}, {4, 5, 6}, {4, 5, 6, 7},
          {5, 6, 7}, {6, 7}, {4, 5, 6, 7, 8})
ALL_SETS = tuple(s for k in range(1, 9) for s in combinations(range(8), k))


def enumerate_plans():
    """All feasible nonpreemptive schedules of length <= 15, grouped by ID.

    Frozen operations occupy M0 until 5 and M1 until 4. A schedule ending at
    15 works in all eight scenarios (tested below), so larger horizons cannot
    affect any optimum or satisfy either of the two deadlines.
    """
    tables = [{} for _ in BLOCKS]
    for x in range(4, 12):                # J0 on M1 for 2, followed by M2 for 2
        for y in range(x + 2, 14):
            for u in range(5, 11):        # J1 on M2 for 1, followed by M1 for 4
                for v in range(u + 1, 12):
                    used1 = {x, x+1, v, v+1, v+2, v+3}
                    if len(used1) < 6:
                        continue
                    for z in range(4, 13):  # J2 on M2 for 3
                        if len({u, y, y+1, z, z+1, z+2}) < 6:
                            continue
                        starts = ((0, x, y), (3, u, v), (0, z))
                        finish = max(y + 2, v + 4, z + 3)
                        for blocked, table in zip(BLOCKS, tables, strict=True):
                            if used1.isdisjoint(blocked):
                                table[starts] = finish
    return tables


def freeze(rows):
    return tuple(map(tuple, rows))


class CompleteGrid(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tables = enumerate_plans()
        cls.options = {
            mode: [{plan for plan, end in table.items() if end <= limit}
                   for table, limit in zip(cls.tables, limits, strict=True)]
            for mode, limits in (("optimal", [min(t.values()) for t in cls.tables]),
                                 ("due13", [13] * 8), ("due12", [12] * 8))
        }

    def test_domain_and_time_horizon(self):
        self.assertEqual(len(ALL_SETS), 255)
        self.assertEqual(MODES, ("optimal", "due13", "due12"))
        self.assertEqual(WINDOWS[0], None)
        self.assertEqual(tuple(set(range(*w)) if w else set() for w in WINDOWS), BLOCKS)
        self.assertEqual([min(table.values()) for table in self.tables], [11, 12, 13, 13, 14, 14, 12, 15])
        for table in self.tables:
            self.assertEqual(table[((0, 9, 11), (3, 5, 11), (0, 6))], 15)

    def test_joint_schedules_for_every_nonempty_set(self):
        for ids in ALL_SETS:
            with self.subTest(worlds=ids):
                shared = set.intersection(*(set(self.tables[i]) for i in ids))
                cost, plan = joint(ids)
                self.assertIs(type(cost), int)
                self.assertTrue(isinstance(plan, list) and all(isinstance(r, list) for r in plan))
                self.assertIn(freeze(plan), shared)
                scores = self.tables[ids[0]]
                self.assertEqual(cost, scores[freeze(plan)])
                self.assertEqual(cost, min(scores[p] for p in shared))
                self.assertEqual((cost, plan), joint(reversed(ids)))

    def test_all_765_decisions_and_every_predicted_action_against_true_sets(self):
        totals = {}
        for mode in MODES:
            actions = Counter()
            # Each possible predicted set yields one of a small number of
            # distinct actions with full plans. Check them all against each
            # true set, including predictions containing different IDs.
            predictions = {ids: decide(ids, mode) for ids in ALL_SETS}
            unique = {json.dumps(row, sort_keys=True) for row in predictions.values()}
            for ids in ALL_SETS:
                options = [self.options[mode][i] for i in ids]
                shared = set.intersection(*options)
                expected = "commit" if shared else "clarify" if any(options) else "escalate"
                result = predictions[ids]
                with self.subTest(mode=mode, worlds=ids):
                    self.assertEqual(result["action"], expected)
                    if expected == "commit":
                        self.assertIn(freeze(result["plan"]), shared)
                    else:
                        self.assertIsNone(result["plan"])
                    self.assertTrue(validate(ids, mode, result))
                    for text in unique:
                        prediction = json.loads(text)
                        valid = prediction["action"] == expected
                        if valid and expected == "commit":
                            valid = freeze(prediction["plan"]) in shared
                        self.assertEqual(validate(ids, mode, prediction), valid, text)
                actions[expected] += 1
            totals[mode] = actions
        self.assertEqual(totals, {
            "optimal": {"commit": 10, "clarify": 245},
            "due13": {"commit": 17, "clarify": 231, "escalate": 7},
            "due12": {"commit": 5, "clarify": 219, "escalate": 31},
        })


class SensitiveCases(unittest.TestCase):
    def test_equal_individual_optima_can_still_be_incompatible(self):
        self.assertEqual(joint([1])[0], joint([6])[0])
        self.assertEqual(joint({1, 6})[0], 14)
        for m in MODES:
            self.assertEqual(decide({1, 6}, m)["action"], "clarify")
            self.assertFalse(validate({1, 6}, m, decide([1], m)))
            self.assertFalse(validate({1, 6}, m, {"action": "escalate", "plan": None}))

    def test_deadline_change_can_alter_the_action(self):
        for worlds, expected in [
            ([1, 2], ("clarify", "commit", "clarify")),
            ([2, 3], ("commit", "commit", "escalate")),
            ([2, 4], ("clarify", "clarify", "escalate")),
            ([4, 5], ("commit", "escalate", "escalate")),
        ]:
            self.assertEqual(tuple(decide(worlds, m)["action"] for m in MODES), expected)

    def test_prediction_may_differ_without_breaking_the_true_contract(self):
        self.assertTrue(validate([0, 1], "due12", decide([1], "due12")))
        self.assertTrue(validate([2, 3], "optimal", decide([3], "optimal")))
        self.assertFalse(validate([1, 2], "due13", decide([1], "due13")))
        self.assertTrue(validate([1, 2], "due13", decide([2], "due13")))
        self.assertFalse(validate([1, 2], "optimal", decide([2], "optimal")))

    def test_alternative_ties_and_nonoptimal_deadline_schedules(self):
        initial = {"action": "commit", "plan": [[0, 4, 6], [3, 5, 7], [0, 8]]}
        self.assertTrue(validate([0], "optimal", initial))
        old = {"action": "commit", "plan": [[0, 7, 9], [3, 5, 9], [0, 6]], "makespan": 1}
        self.assertTrue(validate([1], "due13", old))
        self.assertFalse(validate([1], "optimal", old))
        self.assertFalse(validate([1], "due12", old))

    def test_outputs_are_fresh(self):
        for plan in (decide([3], "optimal")["plan"], joint([3])[1]):
            plan[0][0] = 999
            self.assertEqual(joint([3])[1][0][0], 0)
            self.assertTrue(validate([3], "optimal", decide([3], "optimal")))

    def test_malformed_domains_are_not_scored(self):
        for worlds in (None, 1, "12", b"\x01", {1: True}, [], [0, 0], [8], [-1], [True], [2.0], [[3]]):
            with self.assertRaises(ValueError):
                decide(worlds, "due13")
            with self.assertRaises(ValueError):
                joint(worlds)
            self.assertFalse(validate(worlds, "due13", {"action": "clarify", "plan": None}))
        for mode in (None, "due14", 12, []):
            with self.assertRaises(ValueError):
                decide((2,), mode)
            self.assertFalse(validate([2], mode, {"action": "clarify", "plan": None}))

    def test_malformed_responses_and_frozen_or_illegal_work(self):
        for d in (None, {}, {"action": "commit"}, {"action": "commit", "plan": None},
                  {"action": "other", "plan": None}, {"action": "escalate", "plan": None},
                  {"action": "commit", "plan": [[0, 7], [3, 5, 9], [0, 6]]}):
            self.assertFalse(validate([3], "optimal", d))
        for i, k, bad in ((0, 0, False), (0, 0, 1), (1, 0, 4), (0, 1, 6), (1, 2, 8),
                          (0, 2, 8), (2, 1, 2), (1, 2, 9.0)):
            d = decide([3], "optimal")
            d["plan"][i][k] = bad
            self.assertFalse(validate([3], "optimal", d))
        self.assertFalse(validate({1, 6}, "optimal", {"action": "clarify"}))
        self.assertFalse(validate({1, 6}, "optimal", {"action": "clarify", "plan": joint({1, 6})[1]}))
        self.assertFalse(validate({4, 7}, "due13", {"action": "escalate", "plan": []}))


if __name__ == "__main__":
    unittest.main()
