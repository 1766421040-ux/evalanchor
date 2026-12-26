"""Supported boundary for external tiny episodes. Never infer proof from feasibility."""
from __future__ import annotations

import oracle
from benchmark import grade_policy, require
from harness import Scenario, replay


def checked_scenario(group, event):
    """Validate the original proof before trusting the frozen internal runner.

    Reference answers for future calendars are not evaluated here. The small
    size limit keeps the independent proof check tractable for this demo.
    """
    jobs = group["jobs"]
    require(1 <= len(jobs) <= 3 and all(1 <= len(job) <= 3 for job in jobs), "Use at most 3 by 3")
    require(all(len({m for m, _ in job}) == len(job) for job in jobs), "Visit a machine at most once per job")
    require(all(type(d) is int and 1 <= d <= 100 for job in jobs for _, d in job), "Invalid duration")
    task = Scenario.load(group, event)
    for calendar in [task.original.calendar, *task.updates]:
        require(len(calendar) <= 3 and all(end - start <= 100 for _, start, end in calendar), "Oversize window")
    require(oracle.inspect(group, (), group["history"], static=True) == oracle.optimum(group, (), static=True)[0],
            "History lacks an optimality certificate")
    base = task.original.calendar
    require(oracle.inspect(group, base, task.draft) == oracle.optimum(group, base)[0],
            "Original draft lacks an optimality certificate")
    return task


def evaluate_checked(group, event, policy):
    """Execute and grade a user-supplied structured episode, without a model."""
    task = checked_scenario(group, event)
    result, _ = replay(task, policy)
    calendars = [task.original.calendar, *task.updates]
    optima = [oracle.optimum(group, c)[0] for c in calendars]
    return grade_policy(group, calendars, optima, result)
