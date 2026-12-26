"""Export the two-order comparison of the four decision paths, with all 160 raw calls."""
import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from engine import MODES, WINDOWS, decide
from experiment import canonical, require
from transfer.contracts import ARMS
from transfer.reproduce import HERE, verify
from transfer.study import scored

SLOT = "__TRANSFER_DATA__"


def payload():
    fresh, original, receipts, stats = verify()
    items = {r["id"]: {**r, "target": {m: decide(r["worlds"], m)["action"] for m in MODES},
                       "calls": []} for r in fresh}
    for row in scored(fresh, original, receipts):
        if row["split"] != "fresh":
            continue
        call = {k: row[k] for k in ("arm", "order", "menu", "raw", "program", "pred",
                                    "actions", "inputTokens", "outputTokens", "finish")}
        items[row["id"]]["calls"].append(call)
    require(len(items) == 32 and all(len(item["calls"]) == 7 for item in items.values()),
            "Expected five calls plus two second readings")
    for order, key in enumerate(("ordinary", "reversed")):
        for arm in ARMS:
            if arm == "C" and order:
                continue
            calls = [(item, c) for item in items.values() for c in item["calls"]
                     if c["arm"] == arm and c["order"] == order]
            require(len(calls) == 32
                    and sum(c["pred"] == item["worlds"] for item, c in calls) == stats[key][arm]["exact"]
                    and sum(c["actions"][m]["valid"] for _, c in calls for m in MODES) == stats[key][arm]["passed"],
                    "Wrong table count")
    return {"model": "Qwen3-14B · MLX 4-bit", "windows": WINDOWS, "items": list(items.values())}


def render(data):
    template = (HERE / "template.html").read_text(encoding="utf-8")
    require(template.count(SLOT) == 1, "Expected one data slot")
    return template.replace(SLOT, canonical(data).replace("<", "\\u003c"))


def export(path):
    page = render(payload())
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as stream:
        stream.write(page)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    export(parser.parse_args().output)
