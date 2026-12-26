#!/usr/bin/env python3
"""Replay the original policies with a CP-SAT backend. Run only with the published local pilot."""
from __future__ import annotations

import argparse
from collections import Counter
from itertools import chain
import json
from pathlib import Path
import platform
from statistics import median
import sys
from time import perf_counter_ns as tick

import ortools
from ortools.sat.python import cp_model

from check import (sample_bands, calendar_key, check_group, fingerprint, occupied, read,
                   relaxed_bound, require, schedule)

HERE = Path(__file__).resolve().parent
PROTOCOL = "002879cc0e4a2e5a4f34b63ff16c67d227edee6031370b6f4e9fe324b869bf45"
MODES = ("fresh", "template")
POLICIES = ("resolve", "certificate")
ARMS = tuple((m, p) for m in MODES for p in POLICIES)
FIELDS = ("setup_ns", "model_ns", "optimizer_ns", "solver_ns", "commit_ns", "total_ns")


def load_experiment(root):
    require(fingerprint(HERE / "cp_protocol.json") == PROTOCOL, "protocol changed")
    require(ortools.__version__ == "9.14.6206", "install requirements.txt")
    spec = read(HERE / "cp_protocol.json")
    for path, digest in spec["inputs"].items():
        require(fingerprint(root / path) == digest, path, "source changed")
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(root))
    import harness
    import jobshop
    require(Path(harness.__file__).resolve() == root/"harness.py" and
            Path(jobshop.__file__).resolve() == root/"jobshop.py", "mismatched imports")
    groups = sorted((g for g in read(root/"data/cases.json") if g["split"] == "evaluation"),
                    key=lambda g: g["seed"])
    require([g["seed"] for g in groups] == list(range(2601, 2649)), "evaluation groups")
    episodes = {g["id"]: [(event, harness.Scenario.load(g, event)) for event in g["scenarios"]]
                for g in groups}
    require(len(episodes) == 48 and all(len(e) == 10 for e in episodes.values()), "events")
    return harness, jobshop, groups, episodes


def skeleton(shop):
    """No reference value or future snapshot is used. The model is per group and arm."""
    model = cp_model.CpModel()
    horizon = 64 + 2 * sum(d for _, d in chain.from_iterable(shop.jobs))
    machines = [[], [], []]
    variables, ends = [], []
    for j, row in enumerate(shop.jobs):
        variables.append([])
        end = 0
        for i, (machine, d) in enumerate(row):
            if i < len(shop.frozen[j]):
                lo = hi = shop.frozen[j][i]
            else:
                lo, hi = shop.now, horizon - d
            x = model.new_int_var(lo, hi, f"start{j}_{i}")
            variables[-1].append(x.index)
            model.add(x >= end)
            end = x+d
            iv = model.new_fixed_size_interval_var(x, d, f"op{j}_{i}")
            machines[machine].append(iv.index)
        ends.append(end)
    finish = model.new_int_var(0, horizon, "finish")
    model.add_max_equality(finish, ends)
    model.minimize(finish)
    return model, machines, variables, finish.index


class Backend:
    """Both policies share the same implementation, never the same mutable instance."""
    def __init__(self, jobs, template):
        self.jobs = jobs
        self.template = template
        self.model_ns = 0
        self.optimizer_ns = 0
        self.calls = 0

    def __call__(self, shop, calendar, hint):
        start = tick()
        if self.template is None:
            model, machines, indices, objective = skeleton(shop)
        else:
            static, machines, indices, objective = self.template
            model = static.clone()
        starts = [[model.get_int_var_from_proto_index(i) for i in row] for row in indices]
        finish = model.get_int_var_from_proto_index(objective)
        intervals = [[model.get_interval_var_from_proto_index(i) for i in row] for row in machines]
        for machine, a, b in calendar:
            intervals[machine].append(model.new_fixed_size_interval_var(a, b-a, "down"))
        for row in intervals:
            model.add_no_overlap(row)
        legal = self.jobs.feasible(shop, calendar, hint)
        previous_value = self.jobs.makespan(shop, hint)
        for row, previous in zip(starts, hint, strict=True):
            for x, t in zip(row, previous, strict=True):
                model.add_hint(x, t)
        model.add_hint(finish, previous_value)
        if legal:
            model.add(finish <= previous_value)
        solver = cp_model.CpSolver()
        solver.parameters.random_seed = 117
        solver.parameters.num_search_workers = 1
        solver.parameters.max_time_in_seconds = 15
        model_done = tick()
        status = solver.solve(model)
        solved = tick()
        require(status == cp_model.OPTIMAL, "failed to prove optimum", solver.status_name(status))
        optimum = int(solver.value(finish))
        require(optimum == solver.objective_value == solver.best_objective_bound, "proof gap")
        # Both policies preserve the prior arrangement if an actual solver call proves a tie.
        if legal and previous_value == optimum:
            plan = hint
        else:
            plan = tuple(tuple(int(solver.value(x)) for x in row) for row in starts)
        require(self.jobs.feasible(shop, calendar, plan)
                and self.jobs.makespan(shop, plan) == optimum, "invalid solver result")
        self.model_ns += model_done - start
        self.optimizer_ns += solved - model_done
        self.calls += 1
        # CP-SAT branch count is not a node count in the original solver.
        return self.jobs.Solution(plan, int(solver.num_branches), optimum)


def grade(g, event, policy, out, optima):
    """Validate each intermediate action independently from the host and its solver."""
    seq = g["scenarios"][event]
    current = seq or [g["calendar"]]
    proposal, last_calendar = g["draft"], g["calendar"]
    attempts = out["attempts"]
    require(len(attempts) == min(len(current), 2), "attempt count")
    calls = 0
    for i, a in enumerate(attempts):
        cal = current[i]
        version = i+1 if seq else 0
        ref = optima[calendar_key(cal)]
        old = schedule(g, proposal, cal)
        lower = relaxed_bound(g, cal)
        require(lower <= ref and a["version"] == version, "version or bound")
        if version == 0:
            action = "unchanged"
        elif policy == "resolve" or old is None:
            action = "solve"
        elif occupied(last_calendar) <= occupied(cal):
            action = "subset"
        else:
            action = "bound" if old == lower else "solve"
        require(action == a["mechanism"], "policy changed", action, a)
        proposal_before = proposal
        proposal, last_calendar = a["plan"], cal
        require(schedule(g, proposal, cal) == ref == a["lower_bound"], "nonoptimal proposal")
        if action == "solve":
            calls += 1
        if action != "solve" or old == ref:
            require(list(map(list, proposal)) == list(map(list, proposal_before)), "tie changed")
        result = "stale" if len(seq) > i+1 else "committed"
        require(a["result"] == result, "version race not detected")
    committed = len(seq) <= 2
    require(out["status"] == ("committed" if committed else "exhausted"), "commit status")
    require(out["proof_at_commit"] is committed and out["solves"] == calls, "proof or call count")
    if committed:
        require(out["plan"] == proposal and schedule(g, out["plan"], current[-1])
                == optima[calendar_key(current[-1])], "bad final plan")
    else:
        require(out["plan"] is None, "write after exhaustion")


def sweep(harness, jobs, episodes, repeat, traces=None):
    """Rotate entire arms each episode. No outcome or timing is an input to decision code."""
    stats = {m: {} for m in MODES}
    result = {}
    real_backend = harness.solve
    try:
        for group_index, (gid, cases) in enumerate(episodes.items()):
            counters = {key: Counter({f: 0 for f in FIELDS}) for key in ARMS}
            engines = {}
            offset = (group_index + repeat) % 2
            for p in POLICIES[offset:] + POLICIES[:offset]:
                t0 = tick()
                template = skeleton(cases[0][1].shop)
                cost = tick() - t0
                counters[("template", p)].update(setup_ns=cost, total_ns=cost)
                engines[("template", p)] = Backend(jobs, template)
                engines[("fresh", p)] = Backend(jobs, None)
            result[gid] = {}
            for i, (event, scenario) in enumerate(cases):
                offset = (10*group_index + i + repeat) % len(ARMS)
                outcomes = {}
                for key in ARMS[offset:] + ARMS[:offset]:
                    harness.solve = engines[key]  # private, single-threaded process only
                    out, timings = harness.replay(scenario, key[1])
                    counters[key].update(timings)
                    if traces is not None:
                        require(out == traces[gid][event][key[1]], "timed replay changed", gid, event, key)
                    outcomes[key] = out
                result[gid][event] = {}
                for p in POLICIES:
                    require(outcomes["fresh", p] == outcomes["template", p], "different formulations")
                    result[gid][event][p] = outcomes["fresh", p]
            for m in MODES:
                stats[m][gid] = {}
                for p in POLICIES:
                    engine = engines[m, p]
                    require(engine.calls == sum(e[p]["solves"] for e in result[gid].values()),
                            "wrong call accounting")
                    counters[m, p].update(model_ns=engine.model_ns, optimizer_ns=engine.optimizer_ns)
                    stats[m][gid][p] = dict(counters[m, p])
    finally:
        harness.solve = real_backend
    return result, stats


def validation(groups, outcomes):
    table, aggregate = {}, {p: Counter() for p in POLICIES}
    for g in groups:
        refs, _ = check_group(g, None)
        gid = g["id"]
        table[gid] = {p: Counter() for p in POLICIES}
        for event in g["scenarios"]:
            for p in POLICIES:
                out = outcomes[gid][event][p]
                grade(g, event, p, out, refs)
                committed = out["status"] == "committed"
                attempts = out["attempts"]
                table[gid][p].update(
                    events=1, feasible=int(committed), optimal=int(committed),
                    exhausted=int(not committed), solves=out["solves"], illegal_writes=0,
                    stale=sum(a["result"] == "stale" for a in attempts),
                    bound_reuse=sum(a["mechanism"] == "bound" for a in attempts),
                    subset_reuse=sum(a["mechanism"] == "subset" for a in attempts))
        for p in POLICIES:
            aggregate[p].update(table[gid][p])
    return table, aggregate


def summarize(raw, table, scores):
    require(len(raw) == 7, "wrong round count")
    result = {"scores": scores, "conditions": {}}
    baseline, guarded = POLICIES
    seeds = sorted(table)
    for m in MODES:
        rounds = [r[m] for r in raw]
        for group_stats in rounds:
            require(set(group_stats) == set(table), "missing groups")
            for group, stats in group_stats.items():
                require(set(stats) == set(POLICIES), "missing arm")
                for p, values in stats.items():
                    require(set(values) == set(FIELDS) and all(type(t) is int and t >= 0 for t in values.values()),
                            "invalid timing fields")
                    require((values["setup_ns"] > 0) == (m == "template") and values["commit_ns"] > 0,
                            "timing scope")
                    require(values["total_ns"] > values["setup_ns"] + values["solver_ns"] + values["commit_ns"],
                            "total duration")
                    if table[group][p]["solves"]:
                        require(values["solver_ns"] > values["optimizer_ns"] + values["model_ns"] > 0,
                                "solver duration")
                    else:
                        require(values["solver_ns"] == values["optimizer_ns"] == values["model_ns"] == 0,
                                "solver time without any solve")
        summary = {}
        for p in POLICIES:
            totals = {k: [sum(r[g][p][k] for g in seeds) for r in rounds] for k in FIELDS}
            summary[p] = {"totals_ns": totals["total_ns"],
                          "medians": {k: median(t) for k, t in totals.items()}}
        means = [median(r[g][baseline]["total_ns"] - r[g][guarded]["total_ns"] for r in rounds)
                 for g in seeds]
        calls = [table[g][baseline]["solves"] - table[g][guarded]["solves"] for g in seeds]
        paired = sample_bands(calls, means)
        t0, t1 = [summary[p]["medians"]["total_ns"] for p in POLICIES]
        quality = (scores[baseline]["illegal_writes"] >= scores[guarded]["illegal_writes"]
                   and scores[guarded]["feasible"] >= scores[baseline]["feasible"]
                   and scores[guarded]["optimal"] >= scores[baseline]["optimal"])
        summary.update(
            paired=paired,
            faster_rounds=sum(a > b for a, b in zip(summary[baseline]["totals_ns"], summary[guarded]["totals_ns"])),
            relative_median_saving=1-t1/t0,
            supports_faster=quality and t0 > t1 and paired["wall_ns_per_10_events"]["p025"] > 0)
        result["conditions"][m] = summary
    return result


def emit(path, data):
    with path.open("x", encoding="utf-8") as target:
        target.write(json.dumps(data, separators=(",", ":"), allow_nan=False)+"\n")


def cli():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    opts = parser.add_mutually_exclusive_group(required=True)
    opts.add_argument("--record", type=Path, help="new folder, seven fresh timing rounds")
    opts.add_argument("--verify", type=Path, help="replay decisions and derive statistics from recorded times")
    args = parser.parse_args()
    target = args.record or args.verify
    if args.record:
        require(not target.exists(), "choose a new folder")
    harness, jobs, groups, episodes = load_experiment(args.root.resolve())
    outcomes, _ = sweep(harness, jobs, episodes, 0)
    table, totals = validation(groups, outcomes)
    # Name the CP-SAT metric explicitly in the exported trace.
    export = json.loads(json.dumps(outcomes))
    for group in export.values():
        for event in group.values():
            for policy in event.values():
                for a in policy["attempts"]:
                    a["cp_branches"] = a.pop("nodes")
    source = {f: fingerprint(HERE/f) for f in ("cp_protocol.json", "check.py", "cp_cost.py")}
    names = ("outcomes.json", "timings.json", "report.json")
    if args.record:
        rounds = [sweep(harness, jobs, episodes, r, outcomes)[1] for r in range(7)]
        timing = {"os": platform.system(), "arch": platform.machine(), "python": platform.python_version(),
                  "ortools": ortools.__version__, "clock": "perf_counter_ns", "rounds": rounds}
        result = summarize(rounds, table, totals)
        target.mkdir(parents=True)
        emit(target/names[0], export)
        emit(target/names[1], timing)
        (target/names[2]).write_text(json.dumps(result, indent=2)+"\n")
        emit(target/"manifest.json", {"sources": source, "evidence": {k: fingerprint(target/k) for k in names}})
    else:
        manifest = read(target/"manifest.json")
        require(manifest["sources"] == source, "scripts changed")
        require(manifest["evidence"] == {k: fingerprint(target/k) for k in names}, "evidence changed")
        require(read(target/names[0]) == export, "warmup differs")
        result = summarize(read(target/names[1])["rounds"], table, totals)
        require(result == read(target/names[2]), "statistics changed")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    cli()
