"""Reproduce the full release, collect fresh timings, or inspect one paired case."""
import argparse
import hashlib
import json
from pathlib import Path
import platform
import sys

from benchmark import measure, require, summarize, timing_stats, verify_groups
from cases import generate, PROTOCOL, ROOT
from harness import POLICIES


def compact(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def array(rows):
    return "[\n" + ",\n".join(compact(row) for row in rows) + "\n]"


def dump(value):
    return json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def emit(folder, filename, value, record):
    path = folder / filename
    payload = (value + "\n").encode("utf-8")
    if record:
        with path.open("xb") as stream:
            stream.write(payload)
    elif path.read_bytes() != payload:
        raise ValueError(f"Unexpected evidence in {filename}")
    return digest(payload)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--record", type=Path, help="Fresh benchmark in a new or empty directory")
    parser.add_argument("--data", type=Path, help="Verify a previously recorded directory")
    parser.add_argument("--group", help="Show a group ID, e.g. google")
    parser.add_argument("--event", help="Show an event, e.g. early_end")
    args = parser.parse_args()
    if args.record and args.data or bool(args.event) != bool(args.group):
        parser.error("Choose --record or --data. Provide both --group and --event if inspecting a case.")
    record = args.record is not None
    folder = args.record or args.data or ROOT / "data"
    if record:
        folder.mkdir(parents=True, exist_ok=True)
        require(not any(folder.iterdir()), "Record into a new or empty folder")
    require(tuple(PROTOCOL["policies"]) == POLICIES, "Protocol and policies differ")
    groups = generate()
    rows, tasks = verify_groups(groups)
    summary = summarize(rows)
    if record:
        timing = {"python": platform.python_version(), "os": platform.system(), "arch": platform.machine(),
                  "clock": "perf_counter_ns", "rounds": measure(tasks)}
    else:
        timing = json.loads((folder / "timings.json").read_bytes())
    stats = timing_stats(rows, timing["rounds"])
    manifest = {f: digest((ROOT / f).read_bytes()) for f in
                ("protocol.json", "example.json", "cases.py", "jobshop.py", "harness.py",
                 "oracle.py", "benchmark.py", "run.py")}
    for filename, value in (
        ("cases.json", array(groups)),
        ("results.json", '{"cases":' + array(rows) + '}'),
        ("summary.json", dump(summary)),
        ("timings.json", compact(timing)),
        ("timing_summary.json", dump(stats)),
    ):
        manifest["data/" + filename] = emit(folder, filename, value, record)
    emit(folder, "manifest.json", dump(manifest), record)
    if args.group:
        filtered = [r for r in rows if r["group"] == args.group and r["event"] == args.event]
        require(len(filtered) == 1, "No such group and event")
        print(dump({"input": next(g for g in groups if g["id"] == args.group), "result": filtered[0]}))
        return
    print(f"{'Recorded' if record else 'Verified'} {len(groups)} groups, {len(rows)} events and "
          f"{len(rows)*len(POLICIES)} paired policy executions. No model calls.")
    print("Evaluation groups only, denominator includes retries exhausted")
    print(f"{'policy':14s} feasible optimal rejected exhausted solves expanded median_ms")
    for p, s in summary["evaluation"]["policies"].items():
        ms = stats["evaluation"][p]["median_total_ns"] / 1_000_000
        print(f"{p:14s} {s['feasible']:8d} {s['optimal']:7d} {s['rejected']:8d} {s['exhausted']:9d}"
              f" {s['solves']:6d} {s['expanded']:8d} {ms:9.3f}")
    print(dump(stats["paired_evaluation"]))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError) as exc:
        sys.exit(f"Benchmark failed: {exc}")
