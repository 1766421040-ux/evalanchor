"""Check the archive against original jobs, without using the CP-SAT model."""
from __future__ import annotations

from collections import defaultdict
from functools import reduce
from operator import or_

from ortools.constraint_solver import pywrapcp

from planner import Frontier, plan, walk
from workshop import RANGES, WORLDS, read_jobs, scenario


def check_ticks(shop, due, mask, starts):
    """Check raw half-open occupancy rather than relying on the solver intervals."""
    busy = set()
    for i, (machine, a, b) in enumerate(shop.slots):
        if mask & (1 << i):
            busy.update((machine, t) for t in range(a, b))
    for row, jobs, history in zip(starts, shop.jobs, shop.history, strict=True):
        finish = 0
        for start, (machine, duration), old in zip(row, jobs, history, strict=True):
            if type(start) is not int or start < finish or start + duration > due:
                raise ValueError("job timing or deadline violation")
            if min(start, old) < shop.now and start != old:
                raise ValueError("changed frozen operation or backfilled history")
            finish = start + duration
            for t in range(start, finish):
                slot = machine, t
                if slot in busy:
                    raise ValueError("operation overlap or maintenance collision")
                busy.add(slot)


def possible(shop, due, mask):
    """Independently solve with OR-Tools' classic CP sequence search.

    First branch on which tasks finish before each outage. The remaining
    capacity on either side bounds their total duration. Then rank tasks on
    each machine. A timeout is never a certificate.
    """
    s = pywrapcp.Solver("check-closures")
    machines = defaultdict(list)
    processed = defaultdict(int)
    operations = []
    for j, row in enumerate(shop.jobs):
        for i, (m, d) in enumerate(row):
            old = shop.history[j][i]
            if old < shop.now:
                earliest = latest = old
                processed[m] += min(shop.now-old, d)
            else:
                earliest, latest = shop.now, due-d
            if latest < earliest or earliest+d > due:
                return False
            op = s.FixedDurationIntervalVar(earliest, latest, d, False, f"op{j}-{i}")
            if i:
                s.Add(op.StartsAfterEnd(previous))
            previous = op
            machines[m].append(op)
            operations.append(op)
    blocks = [(m, a, min(b, due)) for i, (m, a, b) in enumerate(shop.slots)
              if mask & (1 << i) and a < due]
    before, orders = [], []
    for m, tasks in machines.items():
        spans = [(a, b) for k, a, b in blocks if k == m]
        durations = [op.DurationMin() for op in tasks]
        intervals = list(tasks)
        for a, b in spans:
            intervals.append(s.FixedInterval(a, b-a, "maintenance"))
            flags = [s.IsLessOrEqualCstVar(op.EndExpr(), a) for op in tasks]
            used = s.ScalProd(flags, durations)
            earlier = sum(y-x for x, y in spans if y <= a)
            later = sum(y-x for x, y in spans if x >= b)
            s.Add(used <= processed[m] + a - shop.now - earlier)
            s.Add(used >= sum(durations) - (due - b - later))
            before.extend(flags)
        occupancy = s.DisjunctiveConstraint(intervals, f"M{m}")
        s.Add(occupancy)
        orders.append(occupancy.SequenceVar())
    search = s.Compose([
        s.Phase(before, s.CHOOSE_FIRST_UNBOUND, s.ASSIGN_MIN_VALUE),
        s.Phase(orders, s.SEQUENCE_DEFAULT),
        s.Phase(operations, s.INTERVAL_DEFAULT),
    ])
    limit = s.TimeLimit(30000)
    feasible = s.Solve(search, [limit])
    if s.WallTime() >= 30000:
        raise TimeoutError("classic CP audit timed out")
    return feasible


def audit(archive, specs, directory):
    positives = negatives = commits = escalations = 0
    for name, spec in specs.items():
        record = archive[name]
        jobs = read_jobs(directory, name, spec)
        shop = scenario(jobs, record["history"], spec["static"])
        if shop.now != record["now"] or list(map(list, shop.slots)) != record["slots"]:
            raise ValueError(f"wrong frozen clock or outage menu for {name}")
        check_ticks(shop, spec["static"], 0, shop.history)
        block = shop.slots[0][2] - shop.slots[0][1]
        for extra, trial in zip(range(3), record["trials"], strict=True):
            due = spec["static"] + extra * block
            if trial["due"] != due:
                raise ValueError("deadline mismatch")
            frontier = Frontier(10, trial)
            for mask, starts in frontier.accepted.items():
                check_ticks(shop, due, mask, starts)
                positives += 1
            for mask in frontier.rejected:
                if possible(shop, due, mask):
                    raise ValueError(f"unjustified rejection: {name} {due} {mask}")
                negatives += 1
            for policy, extra_args in (
                ("identify", {}), ("balanced", {}), ("balanced_best", {}), ("decision", {}),
                ("decision", {"questions": RANGES}),
                ("decision", {"questions": RANGES, "charge": "slot"}),
            ):
                tree = plan(WORLDS, frontier.stop, policy=policy, **extra_args)
                for actual in WORLDS:
                    action, left, _ = walk(tree, lambda q: bool(actual & q))
                    if action == "commit":
                        starts = frontier.witness(reduce(or_, left))
                        check_ticks(shop, due, actual, starts)
                        commits += 1
                    elif action == "escalate" and any(
                            actual & m == m for m in frontier.rejected):
                        escalations += 1
                    else:
                        raise ValueError("wrong escalation or incomplete action")
    return {"verifiedPlans": positives, "independentInfeasibilityChecks": negatives,
            "acrossSixPolicies": {"commit": commits, "escalate": escalations}}
