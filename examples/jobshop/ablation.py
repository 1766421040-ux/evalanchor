"""Fresh-seed post-hoc timing diagnostic. Original phase-one files remain untouched."""
import argparse
from collections import Counter
from itertools import permutations
import json
from pathlib import Path
import platform
from random import Random
from statistics import mean, median
from time import perf_counter_ns as clock

import oracle
from benchmark import grade_policy, require
from cases import generate_group, ROOT
from checked import checked_scenario
from harness import decide, Proposal, replay, Store, tightens
from jobshop import feasible, makespan
from run import array, compact, digest, dump, emit

CONFIG = json.loads((ROOT / "protocol2.json").read_bytes())
VARIANTS = tuple(CONFIG["variants"])
ORDERS = tuple(permutations(VARIANTS))


def choose(policy, shop, prior, prev, token, times):
    if policy in ("resolve", "certificate") or prev is token:
        return decide(policy, shop, prior, prev, token, times)
    if policy == "subset_only":
        reuse = feasible(shop, token.calendar, prior.plan) and prior.proof and tightens(prev.calendar, token.calendar)
    elif policy == "subset_first":
        reuse = prior.proof and tightens(prev.calendar, token.calendar) and feasible(shop, token.calendar, prior.plan)
    else:
        raise ValueError("Unknown policy")
    if reuse:
        return Proposal(prior.plan, True, "subset", makespan(shop, prior.plan))
    return decide("resolve", shop, prior, prev, token, times)


def replay_variant(task, variant):
    """Mirror the frozen handshake with a new dispatch, verified against both controls."""
    timing = {"solver_ns": 0, "commit_ns": 0}
    start = clock()
    previous = task.original
    store = Store(task.shop, previous)
    proposal = Proposal(task.draft, True, "original")
    attempts = []
    status = "exhausted"
    if task.updates:
        store.revise(task.updates[0])
    for k in (1, 2):
        token = store.current
        proposal = choose(variant, task.shop, proposal, previous, token, timing)
        previous = token
        if k < len(task.updates):
            store.revise(task.updates[k])
        before_commit = clock()
        result = store.commit(token, proposal.plan)
        timing["commit_ns"] += clock() - before_commit
        attempts.append(dict(version=token.version, mechanism=proposal.mechanism, plan=proposal.plan,
                             lower_bound=proposal.lower, result=result, nodes=proposal.nodes))
        if result != "stale":
            status = "committed" if result == "committed" else "rejected"
            break
    elapsed = clock() - start
    return dict(status=status, plan=store.saved, attempts=attempts,
                solves=sum(a["mechanism"] == "solve" for a in attempts),
                proof_at_commit=store.saved is not None and proposal.proof), elapsed


def prepare():
    a, b = CONFIG["group_seeds_inclusive"]
    groups = [generate_group(seed, "followup") for seed in range(a, b + 1)]
    tasks = []
    summary = {p: Counter() for p in VARIANTS}
    for g in groups:
        for event in g["scenarios"]:
            task = checked_scenario(g, event)
            cals = [task.original.calendar, *task.updates]
            optima = [oracle.optimum(g, c)[0] for c in cals]
            results, control = {}, None
            for p in VARIANTS:
                raw, _ = replay_variant(task, p)
                if p in ("resolve", "certificate"):
                    require(raw == replay(task, p)[0], "Control deviates from the original implementation")
                signature = [(a["version"], a["plan"], a["result"]) for a in raw["attempts"]]
                if control is not None:
                    require(signature == control, "Ablation changed the proposals or commits")
                control = signature
                results[p] = raw
                graded = grade_policy(g, cals, optima, raw)
                summary[p].update(episodes=1, feasible=int(graded["feasible"]), optimal=int(graded["optimal"]),
                                  exhausted=int(raw["status"] == "exhausted"), solves=raw["solves"],
                                  illegal_writes=int(raw["plan"] is not None and not graded["feasible"]),
                                  root_only=sum(a["nodes"] == 1 for a in raw["attempts"]),
                                  expanded=sum(a["nodes"] > 1 for a in raw["attempts"]))
            tasks.append((g["id"], task, results))
    return groups, tasks, summary


def measure(tasks):
    rounds = []
    for index in range(len(ORDERS)):
        times = {}
        for i, (name, task, reference) in enumerate(tasks):
            counts = times.setdefault(name, dict.fromkeys(VARIANTS, 0))
            for p in ORDERS[(index + i) % len(ORDERS)]:
                result, elapsed = replay_variant(task, p)
                require(result == reference[p], "Timing run changed a decision")
                counts[p] += elapsed
        rounds.append(times)
    return {"python": platform.python_version(), "os": platform.system(), "arch": platform.machine(),
            "columns": list(VARIANTS), "groups": list(rounds[0]),
            "ns": [[list(row.values()) for row in t.values()] for t in rounds]}


def timing_stats(groups, times):
    rows = times["ns"]
    require(times["columns"] == list(VARIANTS) and times["groups"] == [g["id"] for g in groups]
            and len(rows) == len(ORDERS) and all(len(run) == len(groups) for run in rows)
            and all(len(x) == len(VARIANTS) and all(type(t) is int and t > 0 for t in x)
                    for run in rows for x in run), "Invalid timings")
    result = {"median_round_ns": {p: median(sum(g[i] for g in run) for run in rows)
                                  for i, p in enumerate(VARIANTS)}}
    for first, second in [("resolve", "certificate"), ("resolve", "subset_only"), ("resolve", "subset_first"),
                          ("certificate", "subset_only"), ("subset_only", "subset_first")]:
        a, b = VARIANTS.index(first), VARIANTS.index(second)
        paired = [median(run[k][a] - run[k][b] for run in rows) for k in range(len(groups))]
        rng = Random(41072)
        samples = sorted(mean(rng.choices(paired, k=len(paired))) for _ in range(4000))
        faster = sum(sum(g[a] - g[b] for g in run) > 0 for run in rows)
        result[f"{first}_minus_{second}"] = dict(mean_saved_ns=mean(paired),
                                                 p025=samples[99], p975=samples[3899], faster=faster)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    region = parser.add_mutually_exclusive_group()
    region.add_argument("--record", type=Path, help="Collect fresh timings in a new directory")
    region.add_argument("--data", type=Path, help="Recheck previously recorded data")
    args = parser.parse_args()
    folder = args.record or args.data or ROOT / "followup"
    record = args.record is not None
    if record:
        folder.mkdir(parents=True, exist_ok=True)
        require(not any(folder.iterdir()), "Use a new or empty directory")
    groups, tasks, scores = prepare()
    times = measure(tasks) if record else json.loads((folder / "timings.json").read_bytes())
    stats = timing_stats(groups, times)
    trace_digest = digest(array([r for _, _, r in tasks]).encode())
    report = dict(policies=scores, timing=stats, trace_sha256=trace_digest)
    manifest = {name: digest((ROOT / name).read_bytes()) for name in
                ("protocol2.json", "checked.py", "ablation.py", "data/manifest.json")}
    for filename, value in (("cases.json", array(groups)), ("summary.json", dump(report)),
                            ("timings.json", compact(times))):
        manifest[filename] = emit(folder, filename, value, record)
    emit(folder, "manifest.json", dump(manifest), record)
    print(dump(report))


if __name__ == "__main__":
    main()
