"""Optional OR-Tools backend. Keep solving separate from question selection."""
from __future__ import annotations

from collections import defaultdict
from functools import lru_cache

from ortools.sat.python import cp_model


def schedule(jobs, due, shop=None, mask=0):
    """One schedule meeting a deadline, or None only for proven infeasibility."""
    model = cp_model.CpModel()
    busy = defaultdict(list)
    starts = []
    for j, row in enumerate(jobs):
        times = []
        for i, (m, d) in enumerate(row):
            key = f"j{j}-{i}"
            old = shop.history[j][i] if shop else None
            if shop and old < shop.now:
                if old + d > due:
                    return None
                t = model.new_constant(old)
            else:
                lo = shop.now if shop else 0
                if lo + d > due:
                    return None
                t = model.new_int_var(lo, due-d, key)
            if i:
                model.add(t >= previous_end)
            previous_end = t + d
            busy[m].append(model.new_fixed_size_interval_var(t, d, key))
            times.append(t)
        starts.append(times)
    if shop:
        for i, (m, a, b) in enumerate(shop.slots):
            if mask & (1 << i):
                busy[m].append(model.new_fixed_size_interval_var(a, b-a, f"out{i}"))
    for intervals in busy.values():
        model.add_no_overlap(intervals)
    solver = cp_model.CpSolver()
    solver.parameters.num_search_workers = 1
    solver.parameters.random_seed = 0
    solver.parameters.max_time_in_seconds = 30
    status = solver.solve(model)
    if status == cp_model.INFEASIBLE:
        return None
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        raise RuntimeError(f"no certified answer: {solver.status_name(status)}")
    return [[solver.value(t) for t in row] for row in starts]


def _capacity(shop, due):
    """Available time after all mandatory work, ignoring precedence and new outages."""
    slack = {m: due - shop.now for row in shop.jobs for m, _ in row}
    for row, times in zip(shop.jobs, shop.history, strict=True):
        for (m, d), t in zip(row, times, strict=True):
            slack[m] -= max(0, t + d - max(t, shop.now))
    return slack


def _overloaded(slack, slots, mask, due):
    room = slack.copy()
    for i, (m, a, b) in enumerate(slots):
        if mask & (1 << i):
            room[m] -= max(0, min(b, due)-a)
    return min(room.values()) < 0


@lru_cache(maxsize=4)
def _closures(bits):
    """Masks below/above each mask, represented as two families of bitsets."""
    n = 1 << bits
    lower, upper = [0]*n, [0]*n
    for i in range(n):
        sub = i
        while True:
            lower[i] |= 1 << sub
            upper[sub] |= 1 << i
            if sub == 0:
                break
            sub = (sub-1) & i
    return lower, upper


def _indices(flags):
    while flags:
        one = flags & -flags
        yield one.bit_length()-1
        flags ^= one


def certify(shop, due):
    """Find each maximal feasible outage set and each minimal infeasible one.

    A feasible witness also works with fewer outages. Infeasibility persists
    with additional outages. Every CP-SAT call resolves a still-unknown set.
    """
    if type(due) is not int or due < shop.now:
        raise ValueError("deadline cannot precede the current clock")
    lower, upper = _closures(len(shop.slots))
    todo = (1 << len(lower)) - 1
    slack = _capacity(shop, due)
    yes, no = {}, set()
    for i in range(len(lower)):
        if todo & (1 << i) and _overloaded(slack, shop.slots, i, due):
            no.add(i)
            todo &= ~upper[i]
    capacity = len(no)
    solves = 0
    while todo:
        # Prefer a split that also removes many sets in the less lucky branch.
        def priority(i):
            a = (todo & lower[i]).bit_count()
            b = (todo & upper[i]).bit_count()
            return min(a, b), max(a, b), i
        mask = max(_indices(todo), key=priority)
        plan = schedule(shop.jobs, due, shop, mask)
        solves += 1
        if plan is None:
            no.add(mask)
            todo &= ~upper[mask]
            continue
        if not shop.valid(plan, mask, due):
            raise RuntimeError("solver returned an invalid schedule")
        covering = sum(1 << i for i in range(len(shop.slots))
                       if shop.valid(plan, 1 << i, due))
        yes[covering] = plan
        todo &= ~lower[covering]
    accepted = {str(m): yes[m] for m in sorted(yes) if not any(m != n and m & n == m for n in yes)}
    rejected = [m for m in sorted(no) if not any(m != n and m & n == n for n in no)]
    return {"due": due, "accepted": accepted, "rejected": rejected, "cpCalls": solves,
            "capacityCuts": capacity}
