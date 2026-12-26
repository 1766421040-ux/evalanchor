"""Post hoc: inspect task definitions and support denominators without changing any score."""
from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from collect import fingerprint, loads, new, read_artifact, read_json, require
from transfer.check import EVIDENCE, HERE, ROOT, recompute, review_files, sources
from transfer.measure import evaluate, reconstruct
from visible.panel import all_sources

ARCHIVE = EVIDENCE / "versions.json"


def task_index(doc):
    tasks = {str(t["id"]): t for t in doc["tasks"]}
    require(len(tasks) == len(doc["tasks"]) == 50, "Unexpected number of task definitions")
    return tasks


def compare_tasks(left, right):
    require(set(left) == set(right), "Cannot compare unmatched tasks")
    fields = ("user_scenario", "description", "evaluation_criteria")
    return {**{k: sum(fingerprint(left[i][k]) != fingerprint(right[i][k]) for i in left) for k in fields},
            "identicalFullTask": sum(fingerprint(left[i]) == fingerprint(right[i]) for i in left)}


def inspect(originals, prior):
    indices, grouped, versions, examples = {}, {}, {}, []
    for spec in sources():
        doc = read_artifact(originals, spec)
        tasks = task_index(doc)
        digest = fingerprint(tasks)
        indices.setdefault(digest, tasks)
        grouped[spec["name"]] = digest
        sims = doc["simulations"]
        pairs = Counter((str(s["task_id"]), s["trial"]) for s in sims)
        require(pairs == Counter((i, j) for i in tasks for j in range(4)), "Incomplete trial grid")
        require(doc["info"]["user_info"]["llm"] == "gpt-5.2", "Unexpected simulated user")
        # Report only selected task coordinates and non-identifying monetary fields.
        if spec["name"].startswith("gemini-3-pro_"):
            sim = sims[25]
            require(str(sim["task_id"]) == "19", "Unexpected cancellation task")
            record = sim["messages"]
            payment = lambda p: [x["amount"] for x in p["payment_history"]]
            old, cancelled = [loads(record[i]["content"]) for i in (7, 15)]
            score = sim["reward_info"]
            require(score["reward_basis"] == ["DB", "COMMUNICATE"]
                    and score["reward_breakdown"] == {"DB": 1, "COMMUNICATE": 1}
                    and tasks["19"]["evaluation_criteria"]["communicate_info"] == [], "Changed original checks")
            require(cancelled["status"] == "cancelled" and old["insurance"] == "yes", "Unexpected reservation")
            examples.append({"source": spec["name"], "index": 25, "task": 19, "reward": score["reward"],
                             "read": 7, "write": 15, "reply": 16, "beforeDollars": payment(old),
                             "afterDollars": payment(cancelled), "insured": True,
                             "flightPricesDollars": [x["price"] for x in old["flights"]],
                             "passengerCount": len(old["passengers"]), "requiredStrings": 0})
    for spec in all_sources():
        tasks = task_index(read_artifact(prior, spec))
        digest = fingerprint(tasks)
        indices.setdefault(digest, tasks)
        versions[spec["name"]] = digest
    common = Counter(grouped.values()).most_common(1)[0][0]
    return {"current": grouped, "previous": versions, "modalDigest": common,
            "comparedWithModal": {k: compare_tasks(indices[common], t) for k, t in indices.items()},
            "example": examples}


def by_version(meta):
    data = read_json(EVIDENCE / "data.json")
    output = read_json(EVIDENCE / "generations.json")
    rows, calls = reconstruct(data, output, review_files(EVIDENCE))
    summary = read_json(EVIDENCE / "summary.json")
    require(fingerprint(summary) == fingerprint(recompute(EVIDENCE)), "Changed results")
    split = meta["current"]
    require(set(split) == set(data["files"]), "Missing version groups")
    scores = {}
    for digest in sorted(set(split.values())):
        group = [e for e in rows if split[e["source"]] == digest]
        scores[digest] = {"runs": sum(data["files"][k]["runs"] for k, v in split.items() if v == digest),
                          **evaluate(group, calls)}
    require(sum(r["linked"] for r in scores.values()) == summary["all"]["linked"], "Missing events")
    return scores


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--originals", type=Path)
    parser.add_argument("--previous", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.output or args.originals or args.previous:
        require(args.originals and args.previous, "Supply both sets of artifacts")
        identity = inspect(args.originals, args.previous)
    else:
        identity = read_json(ARCHIVE)["metadata"]
    result = {"metadata": identity, "scores": by_version(identity)}
    if args.output:
        new(args.output, result)
    else:
        require(fingerprint(read_json(ARCHIVE)) == fingerprint(result), "Version breakdown changed")
    print("Current files per task digest:", dict(Counter(identity["current"].values())))
