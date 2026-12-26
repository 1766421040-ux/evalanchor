"""Expand the frozen seed list into paired cases, with no performance filtering."""
import json
from pathlib import Path
from random import Random

from jobshop import Shop, read_plan, solve

ROOT = Path(__file__).resolve().parent
PROTOCOL = json.loads((ROOT / "protocol.json").read_text())


def generate_group(seed, split):
    rng = Random(seed)
    jobs = []
    for _ in range(3):
        machines = [0, 1, 2]
        rng.shuffle(machines)
        durations = [rng.randint(1, 6), rng.randint(1, 6), rng.randint(3, 6)]
        jobs.append([list(pair) for pair in zip(machines, durations, strict=True)])
    initial = Shop.static(jobs)
    history = solve(initial).plan
    shop = initial.freeze_at(history, PROTOCOL["state"]["clock"])
    loads = [0] * 3
    for job, row in zip(shop.jobs, shop.frozen, strict=True):
        for m, d in job[len(row):]:
            loads[m] += d
    target = loads.index(max(loads))
    base, scenarios = windows(shop, target)
    draft = solve(shop, base).plan
    return dict(id=f"seed-{seed}", split=split, seed=seed, jobs=jobs, now=shop.now,
                history=history, target=target, draft=draft, calendar=base, scenarios=scenarios)


def windows(shop, target):
    b = shop.release()[1][target]
    calendars = {name: ((target, b + lo, b + hi),)
                 for name, (lo, hi) in PROTOCOL["window_offsets"].items()}
    calendars["empty"] = ()
    h = 20 + sum(d for row in shop.jobs for _, d in row)
    calendars["base_plus_late"] = tuple(sorted((*calendars["base"], ((target + 1) % 3, h, h + 2))))
    scenarios = {name: [calendars[label] for label in events] for name, events in PROTOCOL["events"].items()}
    return calendars["base"], scenarios


def generate():
    example = json.loads((ROOT / "example.json").read_text())
    shop = Shop.static(example["jobs"]).freeze_at(read_plan(example["history"]), example["now"])
    if json.loads(json.dumps(windows(shop, example["target"]))) != [example["calendar"], example["scenarios"]]:
        raise AssertionError("Hand case no longer matches the protocol")
    groups = [example]
    for split in ("development", "evaluation"):
        a, b = PROTOCOL["groups"][f"{split}_seeds_inclusive"]
        groups.extend(generate_group(seed, split) for seed in range(a, b + 1))
    return json.loads(json.dumps(groups))
