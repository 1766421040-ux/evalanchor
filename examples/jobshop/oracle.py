"""Post-hoc independent reference.

This file imports neither the planner nor the harness. Feasibility is checked
tick by tick, and optimal makespan by enumerating machine order permutations.
"""
from itertools import permutations, product


def inspect(group, windows, plan, *, static=False):
    """Return makespan for a feasible plan, None for an illegal proposal."""
    jobs = group["jobs"]
    if not isinstance(plan, (tuple, list)) or len(plan) != len(jobs):
        return None
    busy = {(m, u) for m, a, b in windows for u in range(a, b)}
    finish = 0
    for j, job in enumerate(jobs):
        row = plan[j]
        if not isinstance(row, (tuple, list)) or len(row) != len(job):
            return None
        time = 0
        for i, (machine, duration) in enumerate(job):
            start = row[i]
            if type(start) is not int or start < time:
                return None
            if not static:
                past = group["history"][j][i]
                if (past < group["now"] and start != past) or (past >= group["now"] and start < group["now"]):
                    return None
            time = start + duration
            for tick in range(start, time):
                if (machine, tick) in busy:
                    return None
                busy.add((machine, tick))
        finish = max(time, finish)
    return finish


def optimum(group, windows, *, static=False):
    """Return (exact minimum, acyclic orders, all orders).

    For any fixed machine order, a feasible schedule induces a DAG. The earliest
    feasible placement in topological order is no later than any schedule with
    that order. Acyclic orders therefore suffice, even with maintenance.
    """
    t = 0 if static else group["now"]
    operations = {}
    machines = [[], [], []]
    release = [t, t, t]
    finished = {}
    blocked = {(m, tick) for m, a, b in windows for tick in range(a, b)}
    for j, job in enumerate(group["jobs"]):
        for i, (m, duration) in enumerate(job):
            op = j, i
            if not static and group["history"][j][i] < t:
                start = group["history"][j][i]
                end = start + duration
                if any((m, tick) in blocked for tick in range(start, end)):
                    raise ValueError("Maintenance intersects frozen work")
                finished[op] = end
                release[m] = max(end, release[m])
            else:
                machines[m].append(op)
                operations[op] = (m, duration)
    best, total, valid = None, 0, 0
    for orders in product(*(permutations(ops) for ops in machines)):
        total += 1
        previous = {v: u for order in orders for u, v in zip(order, order[1:])}
        done = finished.copy()
        waiting = set(operations)
        while waiting:
            earlier_size = len(waiting)
            for op in tuple(waiting):
                j, i = op
                preds = ([(j, i - 1)] if i else []) + ([previous[op]] if op in previous else [])
                if any(p not in done for p in preds):
                    continue
                m, d = operations[op]
                at = max([release[m]] + [done[p] for p in preds])
                while any((m, tick) in blocked for tick in range(at, at + d)):
                    at += 1
                done[op] = at + d
                waiting.remove(op)
            if len(waiting) == earlier_size:
                break
        if not waiting:
            valid += 1
            end = max(done.values())
            if best is None or end < best:
                best = end
    if best is None:
        raise ValueError("No feasible ordering")
    return best, valid, total
