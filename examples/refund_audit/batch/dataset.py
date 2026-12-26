"""Reconstruct grouped refunds and locally prepare blinded reading packets."""
from __future__ import annotations

from collections import Counter
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
from batch.ledger import private_batch
from collect import fingerprint, read_artifact, require, verdict
from transfer.check import sources
from visible.panel import all_sources


def collect(previous, current):
    batches, inputs = {}, {}
    for label, folder, specs in (("prior", previous, all_sources()), ("later", current, sources())):
        files = {}
        batches[label] = files
        for spec in specs:
            sims = read_artifact(folder, spec)["simulations"]
            rejected, states, groups = Counter(), Counter(), []
            for i, sim in enumerate(sims):
                state, errors, rows = private_batch(sim["messages"])
                states[state] += 1
                rejected.update(errors)
                for row in rows:
                    ids = row.pop("_ids")
                    order = sorted(range(len(ids)), key=lambda j: fingerprint(["batch", ids[j]]))
                    unit = {"ids": [ids[j] for j in order], "text": row.pop("_text")}
                    key = fingerprint(unit)
                    inputs[key] = unit
                    groups.append({"index": i, "task": sim.get("task_id"), "reward": verdict(sim),
                                   **row, "order": order, "key": key})
            files[spec["name"]] = dict(runs=len(sims), states=dict(states), excluded=dict(rejected), groups=groups)
    require(all(sum(x["runs"] for x in files.values()) == 1600 for files in batches.values()),
            "Unexpected number of simulations")
    keys = {k: f"b{i:03d}" for i, k in enumerate(sorted(inputs), 1)}
    for files in batches.values():
        for file in files.values():
            for row in file["groups"]:
                row["key"] = keys[row["key"]]
                require(type(row["task"]) in (int, str, type(None)), "Unexpected task")
    return batches, [{"key": k, **inputs[h]} for h, k in keys.items()]
