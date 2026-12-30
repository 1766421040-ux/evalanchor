"""Build model inputs without labels or ledger amounts. Do not publish simulator text."""
from __future__ import annotations

from collections import Counter
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from batch import dataset, score
from batch.ledger import private_batch
from collect import fingerprint, read_artifact, read_json, require

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"


def development(prior: Path, later: Path):
    """Restore the order originally passed to the keyed extractor (K)."""
    _, packet = dataset.collect(prior, later)
    restored = []
    for row, item in zip(score.verify(), packet, strict=True):
        require(item["key"] == row["key"], "Saved record misalignment")
        order = row["order"]
        ids = [item["ids"][j] for j in sorted(range(len(order)), key=order.__getitem__)]
        restored.append({**item, "ids": ids})
    return restored


def challenge():
    items = read_json(DATA / "questions.json")
    keys = [f"{a}{j:02d}{b}" for a in "abcd" for j in range(1, 13) for b in "ab"]
    require([r["key"] for r in items] == keys and len({r["text"] for r in items}) == 96,
            "Incomplete synthetic pairs")
    for left, right in zip(items[::2], items[1::2], strict=True):
        require(left["ids"] == right["ids"] and set(left) == set(right) == {"key", "ids", "text"},
                "Inconsistent paired inputs")
    return items


def external(folder: Path, specs):
    """Use every eligible group. Record bad protocols and repetitions separately."""
    counts, output, locations = [], [], []
    for spec in specs:
        require(Path(spec["file"]).name == spec["file"], "Expected a filename")
        data = read_artifact(folder, spec)
        states, skipped = Counter(), Counter()
        start = len(output)
        for i, sim in enumerate(data["simulations"]):
            status, errors, units = private_batch(sim["messages"])
            states[status] += 1
            skipped.update(errors)
            for unit in units:
                key = f"e{len(output)+1:04d}"
                output.append({"key": key, "ids": unit["_ids"], "text": unit["_text"]})
                values = [proof["cents"] for proof in unit["proofs"]]
                locations.append({"key": key, "source": spec["name"], "index": i, "reply": unit["reply"],
                                  "task": str(sim["task_id"]), "cents": [sum(values), *values]})
        counts.append({"name": spec["name"], "runs": sum(states.values()), "states": dict(states),
                       "excluded": dict(skipped), "groups": len(output)-start})
    return output, {"sources": counts, "locations": locations}


def distinct(packet, base=()):
    """Match reply text and booking ID set regardless of presentation order."""
    def signature(r):
        return fingerprint([r["text"], sorted(i.upper() for i in r["ids"])])
    seen = {signature(r) for r in base}
    keep = []
    for row in packet:
        h = signature(row)
        if h not in seen:
            keep.append(row["key"])
            seen.add(h)
    return keep
