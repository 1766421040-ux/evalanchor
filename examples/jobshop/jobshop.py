"""A tiny exact job-shop planner and runtime feasibility checks.

The solver branches on interleavings of job chains. The reference grader in
oracle.py uses a separate algorithm and never supplies hints or scores here.
"""
from __future__ import annotations

from dataclasses import dataclass
from itertools import combinations
from typing import Iterable

Plan = tuple[tuple[int, ...], ...]
Jobs = tuple[tuple[tuple[int, int], ...], ...]
Calendar = tuple[tuple[int, int, int], ...]


def read_plan(rows: Iterable[Iterable[int]]) -> Plan:
    return tuple(tuple(row) for row in rows)


def read_calendar(records: Iterable[Iterable[int]]) -> Calendar:
    return tuple((m, a, b) for m, a, b in records)


@dataclass(frozen=True)
class Shop:
    jobs: Jobs
    now: int
    frozen: Plan

    def __post_init__(self):
        if type(self.now) is not int or self.now < 0 or not self.jobs or len(self.jobs) != len(self.frozen):
            raise ValueError("Invalid clock or job count")
        used = []
        for job, starts in zip(self.jobs, self.frozen, strict=True):
            if not job or len(starts) > len(job):
                raise ValueError("Bad operation count")
            lead = 0
            for k, (m, d) in enumerate(job):
                if type(m) is not int or not 0 <= m < 3 or type(d) is not int or d < 1:
                    raise ValueError("Invalid machine or duration")
                if k < len(starts):
                    t = starts[k]
                    if type(t) is not int or not lead <= t < self.now:
                        raise ValueError("Invalid frozen prefix")
                    lead = t + d
                    used.append((m, t, lead))
        if any(m == n and a < y and x < b for (m, a, b), (n, x, y) in combinations(used, 2)):
            raise ValueError("Conflicting frozen work")

    @classmethod
    def static(cls, jobs):
        ops = tuple(tuple((m, d) for m, d in job) for job in jobs)
        return cls(ops, 0, ((),) * len(ops))

    def freeze_at(self, history: Plan, now: int) -> Shop:
        if self.now != 0 or not feasible(self, (), history):
            raise ValueError("An original, feasible static plan is required")
        return Shop(self.jobs, now, tuple(tuple(t for t in row if t < now) for row in history))

    def release(self):
        """Job and machine ready times after accounting for all in-flight work."""
        jobs = [self.now] * len(self.jobs)
        machines = [self.now] * 3
        for i, frozen in enumerate(self.frozen):
            for t, (m, d) in zip(frozen, self.jobs[i]):
                jobs[i] = max(jobs[i], t + d)
                machines[m] = max(machines[m], t + d)
        return jobs, machines

    def check_calendar(self, calendar: Calendar):
        ready = self.release()[1]
        for m, a, b in calendar:
            if not (type(m) is type(a) is type(b) is int and 0 <= m < 3 and ready[m] <= a < b):
                raise ValueError("Window must follow all frozen work on a known machine")
        if tuple(sorted(calendar)) != calendar:
            raise ValueError("Sort the windows by machine and start time")
        if any(m == n and b > x for (m, _, b), (n, x, _) in zip(calendar, calendar[1:])):
            raise ValueError("Overlapping windows")


def feasible(shop: Shop, calendar: Calendar, plan: Plan) -> bool:
    """Check the entire numeric proposal, independent of its declared objective."""
    if not isinstance(plan, (tuple, list)) or len(plan) != len(shop.jobs):
        return False
    slots = [[] for _ in range(3)]
    for m, a, b in calendar:
        slots[m].append((a, b))
    for job, fixed, row in zip(shop.jobs, shop.frozen, plan, strict=True):
        if not isinstance(row, (tuple, list)) or len(row) != len(job):
            return False
        lead = 0
        for k, ((m, d), t) in enumerate(zip(job, row, strict=True)):
            if type(t) is not int or t < lead or (t != fixed[k] if k < len(fixed) else t < shop.now):
                return False
            slots[m].append((t, t + d))
            lead = t + d
    for machine in slots:
        machine.sort()
        if any(b > x for (_, b), (x, _) in zip(machine, machine[1:])):
            return False
    return True


def makespan(shop: Shop, plan: Plan) -> int:
    return max(row[-1] + job[-1][1] for row, job in zip(plan, shop.jobs, strict=True))


def first_slot(machine: int, start: int, duration: int, calendar: Calendar) -> int:
    for m, a, b in calendar:
        if m == machine and start < b and start + duration > a:
            start = b
    return start


def lower_bound(shop: Shop, calendar: Calendar) -> int:
    """Relax jobs and machines separately and take the largest valid lower bound.

    Each job may ignore other unfinished jobs. For each machine, use its
    earliest possible release, exclude gaps too short for ANY remaining
    operation, allow fluid processing elsewhere, and add the shortest tail.
    """
    jr, mr = shop.release()
    load = [[] for _ in range(3)]
    bound = 0
    for i, job in enumerate(shop.jobs):
        fixed = shop.frozen[i]
        if len(fixed) == len(job):
            bound = max(bound, fixed[-1] + job[-1][1])
            continue
        cursor = jr[i]
        tail = sum(d for _, d in job[len(fixed):])
        for m, d in job[len(fixed):]:
            tail -= d
            start = first_slot(m, max(cursor, mr[m]), d, calendar)
            load[m].append((start, d, tail))
            cursor = start + d
        bound = max(bound, cursor)
    for machine, rows in enumerate(load):
        if not rows:
            continue
        start, durations, tails = zip(*rows)
        cursor = min(start)
        work, shortest = sum(durations), min(durations)
        for m, a, b in calendar:
            if m != machine or b <= cursor:
                continue
            gap = max(0, a - cursor)
            if gap >= shortest:
                if work <= gap:
                    break
                work -= gap
            cursor = b
        bound = max(bound, cursor + work + min(tails))
    return bound


@dataclass(frozen=True)
class Solution:
    plan: Plan
    nodes: int
    lower: int


def solve(shop: Shop, calendar: Calendar = (), hint: Plan | None = None) -> Solution:
    """Exact warm-started branch and bound for these small cases.

    Every feasible schedule defines an acyclic order of operations by job
    and by machine. At least one interleaving respects both. Appending each
    operation at the earliest available slot cannot increase its completion.
    Thus it is enough to search these interleavings and prune dominated ones.
    """
    shop.check_calendar(calendar)
    bound = lower_bound(shop, calendar)
    incumbent = hint if hint is not None and feasible(shop, calendar, hint) else None
    best = makespan(shop, incumbent) if incumbent is not None else float("inf")
    if best == bound:
        return Solution(incumbent, 1, bound)
    jr, mr = shop.release()
    starts = [list(row) for row in shop.frozen]
    jobs = shop.jobs
    machine_work = [0, 0, 0]
    job_work = []
    for job, row in zip(jobs, starts, strict=True):
        rest = job[len(row):]
        job_work.append(sum(d for _, d in rest))
        for m, d in rest:
            machine_work[m] += d
    seen = set()
    nodes = 0

    def visit():
        nonlocal incumbent, best, nodes
        nodes += 1
        if best == bound or any(x + y >= best for x, y in zip(mr, machine_work)):
            return
        key = tuple(map(len, starts)), tuple(jr), tuple(mr)
        if key in seen:
            return
        seen.add(key)
        options = []
        for i, row in enumerate(starts):
            k = len(row)
            if k == len(jobs[i]):
                continue
            m, d = jobs[i][k]
            start = first_slot(m, max(jr[i], mr[m]), d, calendar)
            if start + job_work[i] >= best:
                return
            # If the hint was invalid on the new calendar we cannot use its
            # objective, but may still prefer its order when scheduling.
            preferred = hint[i][k] if hint is not None else start
            options.append((preferred, start + d, i, m, d, start))
        if not options:
            plan = read_plan(starts)
            value = makespan(shop, plan)
            if value < best:
                best, incumbent = value, plan
            return
        for _, finish, i, m, d, start in sorted(options):
            before = jr[i], mr[m]
            starts[i].append(start)
            jr[i] = mr[m] = finish
            machine_work[m] -= d
            job_work[i] -= d
            visit()
            job_work[i] += d
            machine_work[m] += d
            jr[i], mr[m] = before
            starts[i].pop()

    visit()
    if incumbent is None or not feasible(shop, calendar, incumbent) or best < bound:
        raise AssertionError("Solver or lower bound failed")
    return Solution(incumbent, nodes, bound)
