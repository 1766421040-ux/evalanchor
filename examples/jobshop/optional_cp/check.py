#!/usr/bin/env python3
"""Independent, offline check for schedule-pilot JSON. Requires OR-Tools, no runner imports."""
import argparse
import hashlib
import json
import random
from collections import Counter
from itertools import chain
from pathlib import Path
from statistics import median

import ortools
from ortools.sat.python import cp_model


PROTOCOL = "000e53e9191fa2c48b107666ac2e75253d74c3121675b42261602f312d524234"
EXAMPLE = "f3b20f5d1256157c19f073326123afa0d42de06a782527bb9e146a0e7767d16e"
POLICIES = {"submit", "resolve", "bound", "certificate", "feasibility"}
SPLITS = {"development": range(1701, 1717), "evaluation": range(2601, 2649)}


def require(value, *reason):
    if not value:
        raise ValueError(reason)


def unique(items):
    require(len(items) == len(dict(items)), "duplicate key")
    return dict(items)


def read(path):
    return json.loads(path.read_bytes(), object_pairs_hook=unique)


def fingerprint(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def is_int(value):
    return type(value) is int


def occupied(calendar):
    return {(m, t) for m, a, b in calendar for t in range(a, b)}


def schedule(g, plan, calendar, freeze=True):
    """Integer occupancy is equivalent to half-open nonoverlap on this protocol's grid."""
    slots = occupied(calendar)
    horizon, finish = 2 * sum(d for _, d in chain.from_iterable(g["jobs"])) + 64, 0
    for route, hist, row in zip(g["jobs"], g["history"], plan, strict=True):
        end = 0
        for (machine, duration), actual, proposed in zip(route, hist, row, strict=True):
            require(is_int(proposed) and 0 <= proposed <= horizon, "time type/domain", proposed)
            if freeze and (proposed != actual if actual < 4 else proposed < 4):
                return None
            if end > proposed:
                return None
            end = proposed + duration
            for t in range(proposed, end):
                if (machine, t) in slots:
                    return None
                slots.add((machine, t))
        finish = max(finish, end)
    return finish


def exact(g, calendar, freeze=True):
    """Fixed history, disjunctive machine constraints and precedence. Require proof of optimality."""
    model = cp_model.CpModel()
    # A serial schedule of unfinished operations after all downtime is feasible.
    workload = sum(d for _, d in chain.from_iterable(g["jobs"]))
    limit = workload + max([workload + 4] + [b for _, _, b in calendar])
    machines = [[], [], []]
    for m, start, end in calendar:
        machines[m].append(model.new_fixed_size_interval_var(start, end - start, "down"))
    finishes, variables = [], []
    for j, ops in enumerate(g["jobs"]):
        end = 0
        variables.append([])
        for i, (m, dur) in enumerate(ops):
            start = model.new_int_var(0, limit - dur, f"j{j}_{i}")
            variables[-1].append(start)
            if freeze:
                history = g["history"][j][i]
                model.add(start == history if history < 4 else start >= 4)
            model.add(start >= end)
            machines[m].append(model.new_fixed_size_interval_var(start, dur, f"i{j}_{i}"))
            end = start + dur
        finishes.append(end)
    for intervals in machines:
        model.add_no_overlap(intervals)
    obj = model.new_int_var(0, limit, "makespan")
    model.add_max_equality(obj, finishes)
    model.minimize(obj)
    solver = cp_model.CpSolver()
    solver.parameters.num_search_workers = 1
    solver.parameters.random_seed = 117
    solver.parameters.max_time_in_seconds = 15
    status = solver.solve(model)
    require(status == cp_model.OPTIMAL, g["id"], "solver status", solver.status_name(status))
    witness = [[solver.value(t) for t in row] for row in variables]
    value = solver.value(obj)
    require(value == solver.best_objective_bound == schedule(g, witness, calendar, freeze),
            g["id"], "solver witness or bound differs")
    return value


def expected(seed):
    rng = random.Random(seed)
    routes = []
    for _ in range(3):
        order = list(range(3))
        rng.shuffle(order)
        routes.append([[m, rng.randint(low, 6)] for m, low in zip(order, [1, 1, 3])])
    return routes


def calendar_key(c):
    return tuple(sorted(map(tuple, c)))


def check_group(g, example):
    name = g["id"]
    require(g["now"] == 4 and is_int(g["now"]), name, "clock")
    if g["split"] == "example":
        require(g == example, "mutated example")
    else:
        require(g["seed"] in SPLITS[g["split"]], name, "wrong split")
        require(expected(g["seed"]) == g["jobs"], name, "jobs disagree with seed")
    history_opt = exact(g, [], False)
    require(schedule(g, g["history"], [], False) == history_opt, name, "nonoptimal history")

    ready, remaining = [4] * 3, [0] * 3
    for route, row in zip(g["jobs"], g["history"], strict=True):
        for (m, d), start in zip(route, row, strict=True):
            if start < 4:
                ready[m] = max(ready[m], start+d)
            else:
                remaining[m] += d
    m = 1 if g["split"] == "example" else remaining.index(max(remaining))
    require(m == g["target"], name, "target")
    t = ready[m]
    h = 20 + sum(d for _, d in chain.from_iterable(g["jobs"]))
    base = [[m, t, t+3]]
    start = [[m, t+1, t+3]]
    early = [[m, t, t+2]]
    late = [[m, t, t+4]]
    scenarios = {
        "unchanged": [], "refresh": [base], "late": [sorted(base + [[(m+1)%3, h, h+2]])],
        "shift_start": [start], "early_end": [early], "extension": [late], "cancel": [[]],
        "short_then_long": [early, late], "long_then_short": [late, early], "churn": [early, late, start],
    }
    require(g["calendar"] == base, name, "base calendar")
    require(g["scenarios"] == scenarios, name, "event mismatch")
    opt = {c: exact(g, c) for c in {calendar_key(base), *(calendar_key(s) for seq in scenarios.values() for s in seq)}}
    require(schedule(g, g["draft"], base) == opt[calendar_key(base)], name, "invalid or nonoptimal draft")
    if g["split"] == "example":
        values = [history_opt] + [opt[calendar_key(c)] for c in [base, start, early, late]]
        require(values == [11, 13, 13, 12, 14], "hand example mismatch", values)
    return {c: v for c, v in opt.items()}, history_opt


def relaxed_bound(g, calendar):
    """Re-derive the runner's bound with unit grid sets instead of interval scans."""
    blocked = occupied(calendar)
    for row, history in zip(g["jobs"], g["history"], strict=True):
        for (m, d), s in zip(row, history, strict=True):
            if s < 4:
                blocked.update((m, u) for u in range(s, s+d))
    workloads = [[], [], []]
    estimate = 0
    for row, hist in zip(g["jobs"], g["history"], strict=True):
        time = 0
        for i, ((machine, duration), when) in enumerate(zip(row, hist, strict=True)):
            if when < 4:
                time = when + duration
                continue
            time = max(time, 4)
            while any((machine, s) in blocked for s in range(time, time+duration)):
                time += 1
            workloads[machine].append((time, duration, sum(d for _, d in row[i+1:])))
            time += duration
        estimate = max(estimate, time)
    for machine, rows in enumerate(workloads):
        if not rows:
            continue
        first, length, tail = zip(*rows)
        rem, shortest, slot = sum(length), min(length), min(first)
        while rem:
            if (machine, slot) not in blocked:
                # Unit capacity counts only if AN operation could span this time.
                if any(all((machine, u) not in blocked for u in range(left, left + shortest))
                       for left in range(max(min(first), slot+1-shortest), slot+1)):
                    rem -= 1
            slot += 1
        estimate = max(estimate, slot+min(tail))
    return estimate


def check_attempts(g, name, seq, reference, policy, record):
    at = (g["id"], name, policy)
    attempts = record["attempts"]
    require(len(attempts) == min(max(len(seq), 1), 2), at, "attempt count")
    previous, old = g["draft"], g["calendar"]
    final = (seq or [old])[-1]
    solved = 0
    for i, attempt in enumerate(attempts):
        calendar = seq[i] if seq else old
        optimum = reference[calendar_key(calendar)]
        before = schedule(g, previous, calendar)
        plan = attempt["plan"]
        finish = schedule(g, plan, calendar)
        expected_version = i+1 if seq else 0
        require(is_int(attempt["version"]) and attempt["version"] == expected_version, at, i, "version")
        lb = relaxed_bound(g, calendar)
        require(lb <= optimum, at, i, "invalid relaxation", lb, optimum)
        if not seq:
            mechanism = "unchanged"
        elif policy == "submit":
            mechanism = "submit"
        elif policy == "resolve" or before is None:
            mechanism = "solve"
        elif policy == "feasibility":
            mechanism = "feasible"
        elif policy == "certificate" and occupied(old) <= occupied(calendar):
            mechanism = "subset"
        else:
            mechanism = "bound" if lb == before else "solve"
        require(attempt["mechanism"] == mechanism, at, i, "mechanism", mechanism, attempt["mechanism"])
        claimed = attempt["lower_bound"]
        expected_bound = {"unchanged": optimum, "subset": optimum, "bound": lb, "solve": lb}.get(mechanism)
        require(claimed == expected_bound and (claimed is None or is_int(claimed)),
                at, i, "wrong lower bound", expected_bound, claimed)
        require(is_int(attempt["nodes"]) and (attempt["nodes"] > 0 if mechanism == "solve" else not attempt["nodes"]),
                at, i, "unexpected node count")
        if mechanism == "solve":
            solved += 1
            require(finish == optimum, at, i, "solver plan incorrect", finish, optimum)
            require(before != optimum or plan == previous, at, i, "did not honor warm hint")
        else:
            require(plan == previous, at, i, "reuse changed plan")
        if policy in ("resolve", "certificate", "bound"):
            require(finish == optimum, at, i, "unproven optimality", finish, optimum)
        verdict = "stale" if len(seq) > i+1 else "illegal" if finish is None else "committed"
        require(verdict == attempt["result"], at, i, "CAS", verdict, attempt["result"])
        previous, old = plan, calendar

    require(is_int(record["solves"]) and record["solves"] == solved, at, "solves")
    status = {"stale": "exhausted", "illegal": "rejected", "committed": "committed"}[verdict]
    require(record["status"] == status, at, "status")
    committed = status == "committed"
    require(record["feasible"] is committed, at, "feasibility")
    require(record["plan"] == (previous if committed else None), at, "commit mismatch")
    cost = schedule(g, previous, final) if committed else None
    ref = reference[calendar_key(final)]
    require(not committed or cost is not None, at, "illegal commit")
    require(record["makespan"] == cost and record["optimal"] is (cost == ref), at, "result")
    require(record["gap"] == (cost - ref if committed else None), at, "gap")
    proof = committed and attempts[-1]["mechanism"] in {"unchanged", "solve", "bound", "subset"}
    unnecessary = sum(a["mechanism"] == "solve"
                      and schedule(g, (attempts[i-1]["plan"] if i else g["draft"]), seq[i])
                      == reference[calendar_key(seq[i])] for i, a in enumerate(attempts))
    invalid_stale = sum(a["result"] == "stale" and schedule(g, a["plan"], seq[i+1]) is None
                        for i, a in enumerate(attempts))
    require(record["proof_at_commit"] is proof, at, "proof flag")
    require(record["avoidable_solves"] == unnecessary and record["illegal_at_stale_attempt"] == invalid_stale,
            at, "audit counters")
    return Counter(episodes=1, committed=int(committed), feasible=int(committed), optimal=int(cost == ref),
                   certified_at_commit=int(proof), suboptimal=int(committed and cost != ref),
                   gap_sum=cost-ref if committed else 0, stale=sum(a["result"] == "stale" for a in attempts),
                   rejected=int(status == "rejected"), exhausted=int(status == "exhausted"), solves=solved,
                   attempts=len(attempts), stale_infeasible=invalid_stale, illegal_rejected=int(status == "rejected"),
                   avoidable_solves=unnecessary, root_only=sum(a["nodes"] == 1 for a in attempts),
                   expanded=sum(a["nodes"] > 1 for a in attempts), nodes=sum(a["nodes"] for a in attempts),
                   bound_reuse=sum(a["mechanism"] == "bound" for a in attempts),
                   subset_reuse=sum(a["mechanism"] == "subset" for a in attempts), illegal_writes=0)



def audit_results(groups, refs, static_values, cases):
    by_id = {g["id"]: g for g in groups}
    expected = {(g["id"], event) for g in groups for event in g["scenarios"]}
    table = {g["id"]: {p: Counter() for p in sorted(POLICIES)} for g in groups}
    for row in cases:
        pair = row["group"], row["event"]
        require(pair in expected, pair, "duplicate or unexpected result")
        expected.remove(pair)
        group, event = pair
        g = by_id[group]
        seq = g["scenarios"][event]
        end = (seq or [g["calendar"]])[-1]
        optimum = refs[group][calendar_key(end)]
        require(row["optimum"] == optimum, pair, "wrong reference value")
        require(row["static_optimum"] == static_values[group], pair, "static optimum")
        require(row["lower_bound"] == relaxed_bound(g, end) and row["split"] == g["split"],
                pair, "reported relaxation or split")
        feasible = schedule(g, g["draft"], end) is not None
        require(row["draft_feasible"] is feasible, pair, "draft eligibility")
        initial = schedule(g, g["draft"], g["calendar"])
        require(row["draft_makespan"] == initial, pair, "draft makespan")
        require(set(row["policies"]) == POLICIES, pair, "missing or extra policies")
        for policy, record in row["policies"].items():
            table[group][policy].update(check_attempts(g, event, seq, refs[group], policy, record))
    require(not expected, "missing results", len(expected))
    return table


def sample_bands(calls, latency):
    # Recompute published paired resampling of groups, nearest ranks, no new timing run.
    rng = random.Random(41071)
    n = len(calls)
    sampled = [rng.choices(range(n), k=n) for _ in range(2000)]
    bands = {}
    for metric, vector in [("calls_per_10_events", calls), ("wall_ns_per_10_events", latency)]:
        samples = sorted(sum(vector[i] for i in selection) / n for selection in sampled)
        bands[metric] = {"observed_mean": sum(vector)/n, "p025": samples[49], "p975": samples[1949]}
    return bands


def audit_time(raw, table, evaluation):
    rounds = raw["rounds"]
    require(len(rounds) == 7, "expected seven timing rounds")
    duration = {policy: [] for policy in sorted(POLICIES)}
    for i, samples in enumerate(rounds):
        require(set(samples) == set(table), i, "missing timing group")
        for gid, values in samples.items():
            require(set(values) == POLICIES, gid, i, "missing policies")
            for policy, obs in values.items():
                total, solver, commit = obs["total_ns"], obs["solver_ns"], obs.get("commit_ns", 0)
                require(all(is_int(t) and t >= 0 for t in (total, solver, commit)), gid, i, policy, "timer type")
                require(total > solver + commit, gid, i, policy, "time budget")
                require((solver > 0) is bool(table[gid][policy]["solves"]), gid, i, policy, "missing solver time")
        for policy in duration:
            duration[policy].append(sum(samples[g][policy]["total_ns"] for g in evaluation))
    metrics = {p: {"median_ns": median(t), "rounds_ns": t} for p, t in duration.items()}
    resolve = metrics["resolve"]["median_ns"]
    for policy, values in metrics.items():
        base, test = "resolve", policy
        calls, latency = [], []
        for g in evaluation:
            calls.append(table[g][base]["solves"] - table[g][test]["solves"])
            latency.append(median(r[g][base]["total_ns"] - r[g][test]["total_ns"] for r in rounds))
        values["rounds_faster_than_resolve"] = sum(t < b for t,b in zip(duration[policy], duration[base]))
        values["median_relative_saving"] = 1 - values["median_ns"] / resolve
        values["paired_saving"] = sample_bands(calls, latency)
    return metrics


def run(root, mode):
    require(fingerprint(root / "protocol.json") == PROTOCOL, "protocol changed")
    require(fingerprint(root / "example.json") == EXAMPLE, "example changed")
    example = read(root / "example.json")
    files = ["protocol.json", "example.json"]
    if mode == "example":
        groups = [example]
    else:
        groups = read(root / "data/cases.json")
        files.append("data/cases.json")
        require(len(groups) == len({g["id"] for g in groups}) == 65, "group count")
        require([g for g in groups if g["split"] == "example"] == [example], "example group")
        for split, seeds in SPLITS.items():
            actual = sorted(g["seed"] for g in groups if g["split"] == split)
            require(actual == list(seeds), split, "missing or extra seeds")
    refs, tight, manual, static_values = {}, {}, {}, {}
    for g in groups:
        reference, static = check_group(g, example)
        refs[g["id"]] = reference
        static_values[g["id"]] = static
        bounds = tight.setdefault(g["split"], Counter())
        for cal, opt in reference.items():
            fresh = relaxed_bound(g, cal)
            require(fresh <= opt, g["id"], cal, "bound exceeds optimum")
            bounds[opt-fresh] += 1
        if g["split"] == "example":
            manual["static"] = static
            for event, updates in g["scenarios"].items():
                manual[event] = reference[calendar_key((updates or [g["calendar"]])[-1])]
    result = {
        "solver": "OR-Tools CP-SAT " + ortools.__version__,
        "groups": len(groups), "proven_optima": sum(len(v)+1 for v in refs.values()),
        "optimum_minus_bound_histogram": tight, "example": manual,
    }
    if mode in {"results", "all"}:
        files.append("data/results.json")
        rows = read(root / files[-1])["cases"]
        table = audit_results(groups, refs, static_values, rows)
        scores = {s: {p: Counter() for p in sorted(POLICIES)} for s in ["example", *SPLITS]}
        for g in groups:
            for p in POLICIES:
                scores[g["split"]][p].update(table[g["id"]][p])
        files.append("data/summary.json")
        summary = read(root / files[-1])
        for split, observations in scores.items():
            for policy, values in observations.items():
                compare = summary[split]["policies"][policy]
                values["max_gap"] = max((r["policies"][policy]["gap"] or 0) for r in rows if r["split"] == split)
                require(dict(values) == compare, split, policy, "summary mismatch", values, compare)
        result.update(events=len(rows), policy_checks=len(rows)*len(POLICIES), scores=scores)
        if mode == "all":
            files.append("data/timings.json")
            eval_ids = [g["id"] for g in groups if g["split"] == "evaluation"]
            timed = audit_time(read(root / files[-1]), table, sorted(eval_ids))
            files.append("data/timing_summary.json")
            summary = read(root / files[-1])
            for policy in POLICIES:
                require(timed[policy]["median_ns"] == summary["evaluation"][policy]["median_total_ns"],
                        policy, "median mismatch")
            for our, their in [("calls_per_10_events", "solves_saved_per_group"),
                               ("wall_ns_per_10_events", "wall_ns_saved_per_group")]:
                measured = timed["certificate"]["paired_saving"][our]
                reported = summary["paired_evaluation"][their]
                require(measured["observed_mean"] == reported["observed"], our, "mean mismatch")
                for p in ["p025", "p975"]:
                    require(measured[p] == reported["bootstrap"][p], our, p, "bootstrap mismatch")
            result["timing_evaluation"] = timed
    result["input_sha256"] = {key: fingerprint(root/key) for key in files}
    return result


def cli():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, help="path to schedule pilot; no project code is imported")
    parser.add_argument("--mode", choices=["example", "groups", "results", "all"], default="all")
    parser.add_argument("--output", type=Path, help="new report, defaults to stdout")
    args = parser.parse_args()
    result = json.dumps(run(args.root, args.mode), indent=2) + "\n"
    if args.output:
        with args.output.open("x", encoding="utf-8") as f:
            f.write(result)
    else:
        print(result, end="")


if __name__ == "__main__":
    cli()
