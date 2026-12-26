"""Build a portable HTML replay of the test split. No model, CDN or server required."""
import argparse
from itertools import combinations
from pathlib import Path

from run import HERE, read, verify
from engine import MODES, WINDOWS, decide, joint, validate
from experiment import canonical, require, score

SLOT = "__NOTICE_DATA__"


def solutions():
    table = {}
    for size in range(1, len(WINDOWS)+1):
        for ids in combinations(range(len(WINDOWS)), size):
            finish, plan = joint(ids)
            actions = {}
            for mode in MODES:
                selected = decide(ids, mode)
                require(validate(ids, mode, selected), "Unverifiable action")
                if selected["action"] == "commit":
                    require(plan == selected["plan"], "Wrong witness schedule")
                actions[mode] = selected["action"]
            table[",".join(map(str, ids))] = {"minimum": finish, "plan": plan, **actions}
    return table


def payload():
    dataset, receipts, summary = verify()
    items = {n["id"]: {**n, "calls": []} for n in dataset["test"]}
    checked = score(dataset, receipts)
    for row in checked:
        if row["split"] == "test":
            call = {k: row[k] for k in ("view", "order", "menu", "raw", "pred", "inputTokens", "outputTokens")}
            call["valid"] = {m: row["results"]["common"][m]["valid"] for m in MODES}
            items[row["id"]]["calls"].append(call)
    require(len(items) == 48 and all(len(item["calls"]) == 4 for item in items.values()),
            "Expected four model receipts per test message")
    for view in ("intervals", "derived"):
        count = sum(sum(call["valid"].values()) for item in items.values()
                    for call in item["calls"] if call["view"] == view)
        require(count == summary["test"][view]["policies"]["common"]["passed"], "Wrong replay count")
    return {"model": "Qwen3-14B · MLX 4-bit", "example": read(HERE.parent / "example.json"),
            "windows": WINDOWS, "solutions": solutions(), "items": list(items.values())}


def render(data):
    template = (HERE / "template.html").read_text(encoding="utf-8")
    require(template.count(SLOT) == 1, "Expected one replay data slot")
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
