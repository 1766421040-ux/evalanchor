"""Offline regression tests. Run with python selftest.py."""
from copy import deepcopy
from itertools import product
import json
import unittest

from ablation import VARIANTS, replay_variant
from benchmark import timing_stats
from cases import ROOT, generate_group
from checked import checked_scenario, evaluate_checked
from harness import POLICIES, Snapshot, Store, replay, tightens
from jobshop import Shop, feasible, lower_bound, makespan, read_plan, solve
import oracle


def example():
    return json.loads((ROOT / "example.json").read_bytes())


class ReferenceTests(unittest.TestCase):
    def test_hand_proof_and_denominators(self):
        group = example()
        self.assertEqual(oracle.optimum(group, (), static=True), (11, 44, 72))
        for event, expected in (("unchanged", 13), ("shift_start", 13), ("early_end", 12), ("extension", 14)):
            task = checked_scenario(group, event)
            calendar = (task.updates or [task.original.calendar])[-1]
            self.assertEqual(oracle.optimum(group, calendar), (expected, 9, 12))
            self.assertEqual(lower_bound(task.shop, calendar), expected)
            result = solve(task.shop, calendar, task.draft)
            self.assertEqual(makespan(task.shop, result.plan), expected)

    def test_exhaustive_small_release_and_downtime_grid(self):
        count = 0
        for routes in product(((0, 1), (1, 0)), repeat=2):
            for durations in product((1, 2), repeat=4):
                jobs = [[(m, durations[2*j+i]) for i, m in enumerate(route)] for j, route in enumerate(routes)]
                full = Shop.static(jobs)
                history = solve(full).plan
                for now in range(4):
                    g = dict(jobs=jobs, history=history, now=now)
                    shop = full.freeze_at(history, now)
                    for m in (0, 1):
                        b = shop.release()[1][m]
                        for cal in ((), ((m, b, b+1),), ((m, b+1, b+2), (m, b+3, b+5))):
                            best = oracle.optimum(g, cal)[0]
                            self.assertLessEqual(lower_bound(shop, cal), best)
                            for hint in (None, history):
                                result = solve(shop, cal, hint)
                                self.assertEqual(oracle.inspect(g, cal, result.plan), best)
                            count += 1
        self.assertEqual(count, 1536)

    def test_frozen_and_boundary_rules(self):
        task = checked_scenario(example(), "early_end")
        self.assertEqual(task.shop.frozen, ((0,), (3,), (0,)))
        task.shop.check_calendar(((0, 5, 6), (1, 4, 6)))
        for invalid in (((0, 4, 6),), ((1, 4, 4),), ((1, 5, 7), (1, 6, 9)), ((3, 8, 9),)):
            with self.assertRaises(ValueError):
                task.shop.check_calendar(invalid)

    def test_feasible_draft_is_not_a_proof(self):
        g = example()
        g["draft"][1][2] += 1
        self.assertEqual(oracle.inspect(g, g["calendar"], g["draft"]), 14)
        with self.assertRaisesRegex(ValueError, "draft lacks"):
            evaluate_checked(g, "refresh", "certificate")

    def test_feasible_slow_static_history_rejected(self):
        g = example()
        g["history"][1][2] += 1
        self.assertEqual(oracle.inspect(g, (), g["history"], static=True), 12)
        with self.assertRaisesRegex(ValueError, "History lacks"):
            evaluate_checked(g, "refresh", "certificate")

    def test_tampering_numeric_values_rejected(self):
        for i, k, wrong in ((0, 0, False), (0, 0, 1), (1, 0, 4), (2, 1, 3), (0, 1, 6), (0, 2, 9.0)):
            g = example()
            task = checked_scenario(g, "unchanged")
            plan = deepcopy(g["draft"])
            plan[i][k] = wrong
            self.assertFalse(feasible(task.shop, task.original.calendar, plan))
            self.assertIsNone(oracle.inspect(g, g["calendar"], plan))

    def test_loose_bound_need_not_mean_slow(self):
        group = generate_group(2616, "evaluation")
        task = checked_scenario(group, "early_end")
        self.assertEqual(lower_bound(task.shop, task.updates[0]), 23)
        self.assertEqual(oracle.optimum(group, task.updates[0])[0], 25)
        self.assertEqual(oracle.inspect(group, task.updates[0], task.draft), 25)
        self.assertEqual(evaluate_checked(group, "early_end", "certificate")["avoidable_solves"], 1)


class CommitTests(unittest.TestCase):
    def test_stale_token_and_single_commit(self):
        task = checked_scenario(example(), "refresh")
        store = Store(task.shop, task.original)
        forged = Snapshot(store.current.version, store.current.calendar)
        self.assertEqual(store.commit(forged, task.draft), "stale")
        store.revise(task.updates[0])
        self.assertEqual(store.commit(task.original, task.draft), "stale")
        self.assertIsNone(store.saved)
        self.assertEqual(store.commit(store.current, task.draft), "committed")
        with self.assertRaises(RuntimeError):
            store.commit(store.current, task.draft)

    def test_guard_blocks_bad_proposal(self):
        outcome = evaluate_checked(example(), "extension", "submit")
        self.assertEqual(outcome["status"], "rejected")
        self.assertIsNone(outcome["plan"])
        self.assertEqual(outcome["attempts"][0]["result"], "illegal")

    def test_waiting_for_latest_revision(self):
        for policy in POLICIES:
            r = evaluate_checked(example(), "churn", policy)
            self.assertEqual(r["status"], "exhausted")
            self.assertFalse(r["optimal"])
            self.assertIsNone(r["plan"])
            self.assertEqual([(v["version"], v["result"]) for v in r["attempts"]], [(1, "stale"), (2, "stale")])

    def test_feasibility_is_insufficient(self):
        for event in ("shift_start", "early_end"):
            result = evaluate_checked(example(), event, "feasibility")
            self.assertTrue(result["feasible"])
            self.assertEqual(result["gap"], int(event == "early_end"))

    def test_containment_direction(self):
        base = ((1, 4, 7),)
        self.assertTrue(tightens(base, ((1, 4, 8),)))
        self.assertTrue(tightens((), base))
        self.assertFalse(tightens(base, ((1, 5, 7),)))
        self.assertFalse(tightens(base, ((0, 4, 7),)))

    def test_retry_can_lose_an_earlier_optimum(self):
        g = generate_group(2609, "evaluation")
        partial = evaluate_checked(g, "long_then_short", "feasibility")
        self.assertEqual(partial["gap"], 1)
        self.assertEqual(partial["makespan"], 21)
        result = evaluate_checked(g, "long_then_short", "certificate")
        self.assertTrue(result["optimal"])
        self.assertEqual(result["makespan"], 20)

    def test_ablation_preserves_control_plans(self):
        g = example()
        for event in g["scenarios"]:
            task = checked_scenario(g, event)
            for policy in VARIANTS:
                result, _ = replay_variant(task, policy)
                if policy in ("resolve", "certificate"):
                    self.assertEqual(replay(task, policy)[0], result)
                self.assertEqual(result["plan"], replay(task, "resolve")[0]["plan"])

    def test_reject_corrupt_time_or_hidden_workers(self):
        sample = [{"group": "g", "split": "evaluation"}]
        with self.assertRaisesRegex(ValueError, "seven rounds"):
            timing_stats(sample, [])
        with self.assertRaisesRegex(ValueError, "Bad timing"):
            timing_stats(sample, [{"g": {p: {"solver_ns": 5, "commit_ns": 2, "total_ns": 1}
                                         for p in POLICIES}}] * 7)


if __name__ == "__main__":
    unittest.main()
