"""Build the portable demonstration from the verified trees, without raw jobs."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from bench import ROOT, load, paths, tally, variants
from planner import Frontier, plan
from workshop import WORLDS


def encode(node):
    if node.action == "ask":
        return [node.question, encode(node.yes), encode(node.no)]
    return node.action


def render():
    data, expected = load()
    options = dict(variants())
    keys = [k for k in options if k.split("/")[-1] in (
        "decision", "limit3", "perSlot", "perSlot3", "balanced3", "balanced_best")]
    totals = {k: [] for k in keys}
    shops = {}
    for name, row in data.items():
        trials = []
        for entry in row["trials"]:
            proof = Frontier(10, entry)
            trees = {}
            for key in keys:
                tree = plan(WORLDS, proof.stop, **options[key])
                totals[key].extend(paths(tree, proof, options[key].get("budget")))
                trees[key] = encode(tree.root)
            trials.append({"deadline": entry["due"], "covers": sorted(proof.accepted),
                           "trees": trees})
        shops[name] = {"now": row["now"], "slots": row["slots"], "trials": trials}
    summary = {k: tally(v) for k, v in totals.items()}
    if any(v != expected["public"]["totals"][k] for k, v in summary.items()):
        raise ValueError("tree totals disagree with saved replay")
    raw = json.dumps({"worlds": WORLDS, "shops": shops, "summary": summary},
                     separators=(",", ":")).replace("<", "\\u003c")
    template = (ROOT / "template.html").read_text(encoding="utf-8")
    if template.count("__TREES__") != 1:
        raise ValueError("missing replay data placeholder")
    return template.replace("__TREES__", raw)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--output", type=Path, required=True)
    dest = cli.parse_args().output
    page = render()
    dest.parent.mkdir(parents=True, exist_ok=True)
    with dest.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(page)
    print(dest)
