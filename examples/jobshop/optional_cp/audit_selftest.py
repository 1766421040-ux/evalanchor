"""Examples of tampering the independent audit detects. Run with a pilot root argument."""
import copy
from pathlib import Path
import sys
import unittest

from check import (calendar_key, check_attempts, check_group, read, relaxed_bound, schedule)
from cp_cost import grade, load_experiment, sweep


ROOT = Path(__file__).resolve().parents[1]


class Audit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.g = read(ROOT / "example.json")
        cls.reference, cls.initial = check_group(cls.g, cls.g)
        cls.rows = {x["event"]: x for x in read(ROOT / "data/results.json")["cases"] if x["group"] == "google"}

    def test_counterexamples(self):
        self.assertEqual(self.initial, 11)
        for event, expected, accepted in [("shift_start", 13, 13), ("early_end", 12, 13), ("extension", 14, None)]:
            calendar = self.g["scenarios"][event][0]
            self.assertEqual(self.reference[calendar_key(calendar)], expected)
            self.assertEqual(relaxed_bound(self.g, calendar), expected)
            self.assertEqual(schedule(self.g, self.g["draft"], calendar), accepted)

    def test_started_is_immutable(self):
        plan = copy.deepcopy(self.g["draft"])
        plan[0][0] = 1
        self.assertIsNone(schedule(self.g, plan, self.g["calendar"]))

    def test_missing_stale_rejected(self):
        event = "long_then_short"
        changed = copy.deepcopy(self.rows[event]["policies"]["resolve"])
        changed["attempts"][0]["result"] = "committed"
        with self.assertRaises(ValueError):
            check_attempts(self.g, event, self.g["scenarios"][event], self.reference, "resolve", changed)

    def test_exhausted_never_writes(self):
        event = "churn"
        changed = copy.deepcopy(self.rows[event]["policies"]["certificate"])
        changed["plan"] = changed["attempts"][-1]["plan"]
        with self.assertRaises(ValueError):
            check_attempts(self.g, event, self.g["scenarios"][event], self.reference, "certificate", changed)

    def test_altered_data_refused(self):
        h, jobs, groups, episodes = load_experiment(ROOT)
        sample = groups[0]
        gid = sample["id"]
        real_solver = h.solve
        test, _ = sweep(h, jobs, {gid: episodes[gid]}, 0)
        self.assertIs(h.solve, real_solver)
        references, _ = check_group(sample, self.g)
        case = test[gid]["refresh"]["resolve"]
        grade(sample, "refresh", "resolve", case, references)
        case["solves"] = 0
        with self.assertRaises(ValueError):
            grade(sample, "refresh", "resolve", case, references)


if __name__ == "__main__":
    ROOT = Path(sys.argv.pop(1)).resolve()
    unittest.main()
