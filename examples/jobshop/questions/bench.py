"""Reconstruct each query path. No solver or raw benchmark needed for replay."""
from __future__ import annotations

from collections import Counter
from hashlib import sha256
from functools import reduce
from operator import or_
from pathlib import Path
import json

from planner import Frontier, plan, walk
from workshop import RANGES, WORLDS

ROOT = Path(__file__).resolve().parent
POLICIES = ("identify", "balanced", "balanced_best", "decision")


def variants():
    for tool, questions in (("single", None), ("range", RANGES)):
        for policy in POLICIES:
            yield f"{tool}/{policy}", dict(policy=policy, questions=questions)
        for cap in (1, 2, 3):
            yield f"{tool}/limit{cap}", dict(questions=questions, budget=cap)
        yield f"{tool}/balanced3", dict(policy="balanced_best", questions=questions, budget=3)
    yield "range/perSlot", dict(questions=RANGES, charge="slot")
    yield "range/perSlot3", dict(questions=RANGES, charge="slot", budget=3)


def paths(tree, frontier, budget=None):
    """Enumerate the possible answers and check stopping conditions afresh."""
    paths = []
    for world in WORLDS:
        action, left, trace = walk(tree, lambda q: bool(q & world))
        if world not in left or (budget is not None and len(trace) > budget):
            raise ValueError("lost the true world or exceeded the answer budget")
        possible = reduce(or_, left)
        if action == "commit":
            if frontier.witness(possible) is None:
                raise ValueError("no common schedule")
        elif action == "escalate":
            if any(frontier.witness(w) is not None for w in left):
                raise ValueError("a viable world would be escalated")
        elif action != "defer" or budget != len(trace) or frontier.stop(left) is not None:
            raise ValueError("unnecessary deferral")
        paths.append((action, len(trace), sum(q.bit_count() for q, _ in trace)))
    return paths


def compare(a, b):
    """Do not hide cases that got longer or newly exceeded the limit."""
    counts = Counter()
    for (first, n, _), (second, m, _) in zip(a, b, strict=True):
        if first != second:
            if first != "defer" and second != "defer":
                raise ValueError("inconsistent final decision")
            counts["gained" if first == "defer" else "lost"] += 1
        else:
            counts["shorter" if m < n else "longer" if m > n else "tie"] += 1
    return dict(counts)


def tally(rows):
    counts = Counter(action for action, _, _ in rows)
    return {"commit": counts["commit"], "escalate": counts["escalate"],
            "defer": counts["defer"], "calls": sum(n for _, n, _ in rows),
            "slots": sum(n for _, _, n in rows), "maxCalls": max(n for _, n, _ in rows)}


def replay(data):
    stats = {"shops": len(data), "worldsPerDeadline": len(WORLDS),
             "positive": 0, "negative": 0, "cpCallsAfterFreezing": 0}
    all_rows = {key: [] for key, _ in variants()}
    per_shop = {}
    for name, record in data.items():
        per_shop[name] = []
        for trial in record["trials"]:
            frontier = Frontier(10, trial)
            stats["positive"] += len(frontier.accepted)
            stats["negative"] += len(frontier.rejected)
            stats["cpCallsAfterFreezing"] += trial["cpCalls"]
            calls = {}
            for label, options in variants():
                tree = plan(WORLDS, frontier.stop, **options)
                rows = paths(tree, frontier, options.get("budget"))
                all_rows[label].extend(rows)
                if label.rsplit("/", 1)[1] in POLICIES:
                    calls[label] = sum(n for _, n, _ in rows)
            per_shop[name].append({"due": trial["due"], "calls": calls})
    stats["totals"] = {key: tally(items) for key, items in all_rows.items()}
    pairs = [("single/decision", "range/decision"), ("single/limit3", "range/limit3")]
    for tool in ("single", "range"):
        pairs.extend((f"{tool}/{policy}", f"{tool}/decision") for policy in POLICIES[:-1])
        pairs.append((f"{tool}/balanced3", f"{tool}/limit3"))
    stats["paired"] = {f"{a} -> {b}": compare(all_rows[a], all_rows[b]) for a, b in pairs}
    stats["byShop"] = per_shop
    return stats


def load(folder=ROOT):
    """Check input identity independently of changes in the replay code."""
    sources = [folder / "frontiers.json", ROOT / "protocol.json"]
    report = json.loads((folder / "summary.json").read_bytes())
    for path in sources:
        if sha256(path.read_bytes()).hexdigest() != report["sha256"][path.name]:
            raise ValueError(f"digest mismatch: {path.name}")
    data, spec = [json.loads(path.read_bytes()) for path in sources]
    if list(data) != list(spec["shops"]) or any(len(row["trials"]) != 3 for row in data.values()):
        raise ValueError("missing or reordered shops or trials")
    return data, report


def source_specs(directory):
    protocol = json.loads((ROOT / "protocol.json").read_bytes())
    index = (directory / "instances.json").read_bytes()
    if sha256(index).hexdigest() != protocol["indexSha256"]:
        raise ValueError("JSPLIB metadata digest mismatch")
    specs = protocol["shops"]
    rows = {r["name"]: r for r in json.loads(index)}
    for name, spec in specs.items():
        meta = rows[name]
        if (spec["static"], spec["jobs"], spec["machines"]) != (
                meta["optimum"], meta["jobs"], meta["machines"]):
            raise ValueError(f"JSPLIB metadata mismatch: {name}")
    return specs
