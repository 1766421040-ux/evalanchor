"""Versioned commit simulator. Only the host issues snapshots and writes plans."""
from __future__ import annotations

from dataclasses import dataclass
from time import perf_counter_ns as clock

from jobshop import Calendar, Plan, Shop, feasible, lower_bound, makespan, read_calendar, read_plan, solve

POLICIES = ("submit", "resolve", "feasibility", "bound", "certificate")


@dataclass(frozen=True)
class Snapshot:
    version: int
    calendar: Calendar


@dataclass(frozen=True)
class Proposal:
    plan: Plan
    proof: bool
    mechanism: str
    lower: int | None = None
    nodes: int = 0


@dataclass(frozen=True)
class Scenario:
    shop: Shop
    draft: Plan
    original: Snapshot
    updates: tuple[Calendar, ...]

    @classmethod
    def load(cls, group, event):
        shop = Shop.static(group["jobs"]).freeze_at(read_plan(group["history"]), group["now"])
        draft = read_plan(group["draft"])
        original = Snapshot(0, read_calendar(group["calendar"]))
        updates = tuple(read_calendar(cal) for cal in group["scenarios"][event])
        for cal in (original.calendar, *updates):
            shop.check_calendar(cal)
        if not feasible(shop, original.calendar, draft):
            raise ValueError("Invalid original plan")
        if len(updates) > 3:
            raise ValueError("Protocol allows at most three updates")
        return cls(shop, draft, original, updates)


class Store:
    """Single-thread simulation of a compare-and-swap linearization point.

    The simulator injects a competing calendar write immediately before commit.
    No interleaving is allowed inside commit. This is not a database adapter.
    """

    def __init__(self, shop, initial):
        self.shop = shop
        self.current = initial
        self.saved = None

    def revise(self, calendar):
        self.shop.check_calendar(calendar)
        if self.saved is not None:
            raise RuntimeError("This episode already committed")
        self.current = Snapshot(self.current.version + 1, calendar)

    def commit(self, token, plan):
        if self.saved is not None:
            raise RuntimeError("Duplicate commit")
        if token is not self.current:
            return "stale"
        if not feasible(self.shop, self.current.calendar, plan):
            return "illegal"
        self.saved = read_plan(plan)
        return "committed"


def tightens(old, new):
    """Sufficient condition: every old outage is contained in a new one."""
    return all(any(m == n and x <= a and b <= y for n, x, y in new) for m, a, b in old)


def decide(policy, shop, prior, previous, current, timing):
    """Receives only two runtime snapshots and the previous result, never later events."""
    if current is previous:
        return Proposal(prior.plan, prior.proof, "unchanged", makespan(shop, prior.plan))
    if policy == "submit":
        return Proposal(prior.plan, False, "submit")
    cal = current.calendar
    if policy in ("feasibility", "bound", "certificate") and feasible(shop, cal, prior.plan):
        if policy == "feasibility":
            return Proposal(prior.plan, False, "feasible")
        value = makespan(shop, prior.plan)
        if policy == "certificate" and prior.proof and tightens(previous.calendar, cal):
            return Proposal(prior.plan, True, "subset", value)
        bound = lower_bound(shop, cal)
        if bound == value:
            return Proposal(prior.plan, True, "bound", bound)
    # Same exact solver and warm hint in all strategies. Its own root cut
    # intentionally includes the same fresh lower bound as the reuse check.
    start = clock()
    result = solve(shop, cal, prior.plan)
    timing["solver_ns"] += clock() - start
    return Proposal(result.plan, True, "solve", result.lower, result.nodes)


def replay(scenario, policy):
    if policy not in POLICIES:
        raise ValueError("Unknown policy")
    timing = {"solver_ns": 0, "commit_ns": 0}
    start = clock()
    shop = scenario.shop
    previous = scenario.original
    store = Store(shop, previous)
    proposal = Proposal(scenario.draft, True, "original")
    updates = iter(scenario.updates)
    attempts = []
    status = "exhausted"
    event = next(updates, None)
    if event is not None:
        store.revise(event)
    for _ in range(2):
        token = store.current
        proposal = decide(policy, shop, proposal, previous, token, timing)
        previous = token
        event = next(updates, None)
        if event is not None:
            store.revise(event)
        before_commit = clock()
        result = store.commit(token, proposal.plan)
        timing["commit_ns"] += clock() - before_commit
        attempts.append(dict(version=token.version, mechanism=proposal.mechanism,
                             plan=proposal.plan, lower_bound=proposal.lower,
                             result=result, nodes=proposal.nodes))
        if result != "stale":
            status = "committed" if result == "committed" else "rejected"
            break
    timing["total_ns"] = clock() - start
    return dict(status=status, plan=store.saved, attempts=attempts,
                solves=sum(a["mechanism"] == "solve" for a in attempts),
                proof_at_commit=store.saved is not None and proposal.proof), timing
