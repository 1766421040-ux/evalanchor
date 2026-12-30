"""Verify, inspect, or rebuild the public-shop clarification experiment."""
from __future__ import annotations

import argparse
from functools import reduce
from hashlib import sha256
import json
from operator import or_
from pathlib import Path

import bench
from planner import Frontier, plan, walk
from workshop import WORLDS, read_jobs, scenario


def report(data, folder):
    import history
    return {
        "sha256": {p.name: sha256(p.read_bytes()).hexdigest()
                   for p in (bench.ROOT/"protocol.json", folder/"frontiers.json")},
        "public": bench.replay(data),
        "noticeReplay": history.replay(),
    }


def record(directory, folder):
    """Use only original files from the pinned JSPLIB revision."""
    import ortools
    from audit import audit
    from solve import certify, schedule

    if ortools.__version__ != "9.14.6206":
        raise RuntimeError("use the pinned OR-Tools version for reconstruction")
    specs = bench.source_specs(directory)
    folder.mkdir(parents=True, exist_ok=False)
    data = {}
    for name, spec in specs.items():
        jobs = read_jobs(directory, name, spec)
        static = spec["static"]
        history = schedule(jobs, static)
        if history is None:
            raise ValueError(f"no static witness for {name}")
        shop = scenario(jobs, history, static)
        unit = shop.slots[0][2] - shop.slots[0][1]
        proofs = [certify(shop, static+i*unit) for i in range(3)]
        data[name] = {"history": history, "slots": list(map(list, shop.slots)),
                      "now": shop.now, "trials": proofs}
        print(name, "CP-SAT calls excluding history:", sum(p["cpCalls"] for p in proofs), flush=True)
    print(audit(data, specs, directory))
    # One shop per line avoids reformatting all unrelated witnesses.
    rows = [json.dumps(name) + ":" + json.dumps(entry, separators=(",", ":"))
            for name, entry in data.items()]
    (folder/"frontiers.json").write_bytes(("{\n" + ",\n".join(rows) + "\n}\n").encode())
    results = report(data, folder)
    (folder/"summary.json").write_bytes((json.dumps(results, indent=2)+"\n").encode())


def trace(data, args):
    shop = data[args.shop]
    trial = shop["trials"][args.extra]
    frontier = Frontier(10, trial)
    options = dict(bench.variants())[args.policy]
    tree = plan(WORLDS, frontier.stop, **options)
    actual = WORLDS[args.world]
    action, left, questions = walk(tree, lambda q: bool(actual & q))
    print(args.shop, "clock", shop["now"], "deadline", trial["due"], args.policy)
    for mask, answer in questions:
        span = [slot for i, slot in enumerate(shop["slots"]) if mask & (1 << i)]
        print(f"M{span[0][0]} down anywhere in [{span[0][1]}, {span[-1][2]})?",
              "yes" if answer else "no")
    print("remaining calendar IDs:", sorted(WORLDS.index(w) for w in left))
    print(action, "calls", len(questions), "slots", sum(q.bit_count() for q, _ in questions))
    if action == "commit":
        print("starts:", json.dumps(frontier.witness(reduce(or_, left))))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("command", choices=("verify", "show", "audit", "record"), nargs="?", default="verify")
    cli.add_argument("--source", type=Path, help="local JSPLIB checkout")
    cli.add_argument("--folder", type=Path, help="archive or new output folder for record")
    cli.add_argument("--shop", default="ft06")
    cli.add_argument("--extra", type=int, choices=(0, 1, 2), default=1)
    cli.add_argument("--world", type=int, choices=range(len(WORLDS)), default=0)
    cli.add_argument("--policy", choices=dict(bench.variants()), default="range/limit3")
    args = cli.parse_args()
    if args.command in ("record", "audit") and not args.source:
        cli.error("provide the JSPLIB repository via --source")
    if args.command == "record":
        if not args.folder:
            cli.error("provide a new output folder via --folder")
        record(args.source, args.folder)
        return
    folder = args.folder or bench.ROOT
    data, expected = bench.load(folder)
    if args.command == "show":
        if args.shop not in data:
            cli.error("unknown shop")
        trace(data, args)
        return
    if report(data, folder) != expected:
        raise ValueError("archive and recomputed results disagree")
    if args.command == "audit":
        from audit import audit
        print(audit(data, bench.source_specs(args.source), args.source))
    print("Verified", len(data), "shops,", len(WORLDS), "worlds, 3 deadlines")
    for label, stats in expected["public"]["totals"].items():
        print(label, stats)
    print("old notices with follow-up queries:", expected["noticeReplay"])


if __name__ == "__main__":
    main()
