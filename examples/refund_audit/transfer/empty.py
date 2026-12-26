"""Preserve exact empty message arrays in the run denominator. Do not turn them into fake messages."""
from __future__ import annotations

from collect import require, verdict
from scan import scan


def preserving_empty(document):
    sims = document["simulations"]
    require(isinstance(sims, list) and sims, "Expected simulations")
    positions = [i for i, sim in enumerate(sims) if isinstance(sim, dict) and sim.get("messages") == []]
    if not positions:
        return scan(document)
    missing = set(positions)
    nonempty = [sim for i, sim in enumerate(sims) if i not in missing]
    require(nonempty, "Entire file has no messages")
    result = scan({**document, "simulations": nonempty})
    original = iter(result["runs"])
    restored = []
    for i, sim in enumerate(sims):
        if i in missing:
            restored.append({"index": i, "reward": verdict(sim), "state": "emptyMessages", "missingFlags": 0,
                             "formats": {}, "rejected": {}, "comparisons": []})
        else:
            restored.append({**next(original), "index": i})
    require(next(original, None) is None, "Unexpected number of nonempty runs")
    result["runs"] = restored
    result["summary"].update(runs=len(sims), emptyPositions=positions)
    result["summary"]["states"]["emptyMessages"] = len(positions)
    return result
