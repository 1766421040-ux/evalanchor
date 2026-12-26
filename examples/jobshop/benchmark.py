"""Offline scoring and paired timing. No reference information enters replay."""
from __future__ import annotations

from itertools import chain
from random import Random
from statistics import mean, median

import oracle
from harness import POLICIES, Scenario, replay
from jobshop import lower_bound


def require(condition, message):
    if not condition:
        raise ValueError(message)


def grade_policy(group, calendars, optimums, outcome):
    """Post-hoc independent checks, including every obsolete proposal."""
    saved = outcome["plan"]
    value = oracle.inspect(group, calendars[-1], saved)
    committed = outcome["status"] == "committed"
    optimum = optimums[-1]
    require(committed == (saved is not None), "Commit and stored state disagree")
    require(not committed or value is not None and value >= optimum, "Invalid committed plan")
    require(not outcome["proof_at_commit"] or value == optimum, "Unsound proof at commit")
    previous = tuple(map(tuple, group["draft"]))
    avoidable, stale_illegal = 0, 0
    for a in outcome["attempts"]:
        v = a["version"]
        plan = a["plan"]
        current = oracle.inspect(group, calendars[v], plan)
        if a["lower_bound"] is not None:
            require(a["lower_bound"] <= optimums[v], "Invalid lower bound")
        if a["mechanism"] in ("solve", "bound", "subset", "unchanged"):
            require(current == optimums[v], "Wrong proof for a decision")
        if a["mechanism"] == "solve":
            avoidable += oracle.inspect(group, calendars[v], previous) == optimums[v]
        else:
            require(plan == previous, "Plan changed without a solver call")
        if a["result"] == "stale":
            require(v + 1 < len(calendars), "Spurious version conflict")
            stale_illegal += oracle.inspect(group, calendars[v + 1], plan) is None
        else:
            expected = "illegal" if current is None else "committed"
            require(v == len(calendars) - 1 and a["result"] == expected, "Wrong result for current version")
        previous = plan
    return {**outcome, "makespan": value, "optimal": value == optimum, "feasible": value is not None,
            "gap": value - optimum if value is not None else None, "avoidable_solves": avoidable,
            "illegal_at_stale_attempt": stale_illegal}


def verify_groups(groups):
    """One untimed sweep. Solve each distinct reference calendar independently."""
    rows, tasks = [], []
    for group in groups:
        static = oracle.optimum(group, (), static=True)
        require(oracle.inspect(group, (), group["history"], static=True) == static[0], "Nonoptimal history")
        references = {}
        for event in group["scenarios"]:
            scenario = Scenario.load(group, event)
            calendars = [scenario.original.calendar, *scenario.updates]
            for cal in calendars:
                if cal not in references:
                    refs = oracle.optimum(group, cal)
                    require(lower_bound(scenario.shop, cal) <= refs[0], "Overoptimistic lower bound")
                    references[cal] = refs
            values = [references[c][0] for c in calendars]
            require(oracle.inspect(group, calendars[0], group["draft"]) == values[0], "Invalid original draft")
            policies = {}
            for policy in POLICIES:
                outcome, _ = replay(scenario, policy)
                policies[policy] = grade_policy(group, calendars, values, outcome)
            best, acyclic, orders = references[calendars[-1]]
            row = dict(group=group["id"], split=group["split"], event=event, optimum=best,
                       draft_feasible=oracle.inspect(group, calendars[-1], group["draft"]) is not None,
                       draft_makespan=values[0], static_optimum=static[0],
                       lower_bound=lower_bound(scenario.shop, calendars[-1]),
                       acyclic_orders=acyclic, orders=orders, policies=policies)
            tasks.append((group["id"], scenario, policies))
            rows.append(row)
    return rows, tasks


def aggregate(rows, key):
    cases = [r["policies"][key] for r in rows]
    attempts = list(chain.from_iterable(c["attempts"] for c in cases))
    misses = [c["gap"] for c in cases if c["feasible"] and not c["optimal"]]
    return dict(episodes=len(cases), committed=sum(c["status"] == "committed" for c in cases),
                feasible=sum(c["feasible"] for c in cases), optimal=sum(c["optimal"] for c in cases),
                certified_at_commit=sum(c["proof_at_commit"] for c in cases),
                suboptimal=len(misses), gap_sum=sum(misses), max_gap=max(misses, default=0),
                illegal_writes=sum(c["status"] == "committed" and not c["feasible"] for c in cases),
                rejected=sum(c["status"] == "rejected" for c in cases),
                exhausted=sum(c["status"] == "exhausted" for c in cases),
                attempts=len(attempts), stale=sum(a["result"] == "stale" for a in attempts),
                stale_infeasible=sum(c["illegal_at_stale_attempt"] for c in cases),
                illegal_rejected=sum(a["result"] == "illegal" for a in attempts),
                solves=sum(c["solves"] for c in cases),
                avoidable_solves=sum(c["avoidable_solves"] for c in cases),
                root_only=sum(a["nodes"] == 1 for a in attempts),
                expanded=sum(a["nodes"] > 1 for a in attempts),
                nodes=sum(a["nodes"] for a in attempts),
                bound_reuse=sum(a["mechanism"] == "bound" for a in attempts),
                subset_reuse=sum(a["mechanism"] == "subset" for a in attempts))


def summarize(rows):
    result = {}
    for split in ("example", "development", "evaluation", "all"):
        subset = [row for row in rows if split == "all" or row["split"] == split]
        counts = {
            "infeasible": sum(not r["draft_feasible"] for r in subset),
            "optimal": sum(r["draft_feasible"] and r["draft_makespan"] == r["optimum"] for r in subset),
            "feasible_slow": sum(r["draft_feasible"] and r["draft_makespan"] > r["optimum"] for r in subset),
            "optimal_but_bound_loose": sum(r["draft_feasible"] and r["draft_makespan"] == r["optimum"]
                                           and r["lower_bound"] < r["optimum"] for r in subset),
        }
        result[split] = {"original_draft_on_final_calendar": counts,
                         "policies": {p: aggregate(subset, p) for p in POLICIES}}
    return result


def measure(tasks):
    """Rotate the order of the policies. Verify that timing did not alter decisions."""
    rounds = []
    for repeat in range(7):
        elapsed = {}
        for i, (group_id, scenario, policies) in enumerate(tasks):
            offset = (i + repeat) % len(POLICIES)
            for p in POLICIES[offset:] + POLICIES[:offset]:
                observed, times = replay(scenario, p)
                require(all(v == policies[p][k] for k, v in observed.items()), "Timed replay changed")
                dest = elapsed.setdefault(group_id, {}).setdefault(p, {})
                for k, v in times.items():
                    dest[k] = dest.get(k, 0) + v
        rounds.append(elapsed)
    return rounds


def timing_stats(rows, rounds):
    groups = sorted({r["group"] for r in rows})
    require(len(rounds) == 7, "Expected seven rounds")
    for run in rounds:
        require(sorted(run) == groups, "Incomplete timing groups")
        for strategies in run.values():
            require(set(strategies) == set(POLICIES), "Incomplete timing policies")
            for value in strategies.values():
                require(set(value) == {"solver_ns", "commit_ns", "total_ns"}
                        and all(type(v) is int and v >= 0 for v in value.values())
                        and value["total_ns"] >= value["solver_ns"] + value["commit_ns"], "Bad timing")
    stats = {}
    for split in ("example", "development", "evaluation", "all"):
        selected = sorted({r["group"] for r in rows if split == "all" or r["split"] == split})
        def by_round(p, key):
            return [sum(run[g][p][key] for g in selected) for run in rounds]
        stats[split] = {p: {f"median_{k}": median(by_round(p, k))
                            for k in ("total_ns", "solver_ns", "commit_ns")} for p in POLICIES}
        stats[split]["rounds_faster"] = sum(
            a < b for a, b in zip(by_round("certificate", "total_ns"), by_round("resolve", "total_ns")))
    picked = sorted({r["group"] for r in rows if r["split"] == "evaluation"})
    calls, saved = [], []
    for g in picked:
        calls.append(sum(r["policies"]["resolve"]["solves"] - r["policies"]["certificate"]["solves"]
                         for r in rows if r["group"] == g))
        saved.append(median(run[g]["resolve"]["total_ns"] - run[g]["certificate"]["total_ns"] for run in rounds))
    rng = Random(41071)
    def distribution(values):
        return {"mean": mean(values), "p025": sorted(values)[49], "p975": sorted(values)[1949]}
    sample_calls, sample_ns = [], []
    for _ in range(2000):
        chosen = rng.choices(range(len(picked)), k=len(picked))
        sample_calls.append(mean(calls[i] for i in chosen))
        sample_ns.append(mean(saved[i] for i in chosen))
    stats["paired_evaluation"] = {
        "groups": len(picked),
        "solves_saved_per_group": {"observed": mean(calls), "bootstrap": distribution(sample_calls)},
        "wall_ns_saved_per_group": {"observed": mean(saved), "bootstrap": distribution(sample_ns)},
    }
    return stats
