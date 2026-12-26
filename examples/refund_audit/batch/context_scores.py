"""Rejoin the separately frozen contexts with the original measurements, offline."""
from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from batch.context_inputs import MODES, check_lock, lookup
from batch.interface import decode
from batch.score import EVIDENCE, HERE, compare, item_sets, paired, restore, verify as parent
from collect import digest, fingerprint, new, read_json, require


def attach(rows, data, index, old, fresh):
    items = index["choices"]
    require(index["parentData"] == fingerprint(data) and index["permutations"] == 36148,
            "Different data or permutations")
    records = {row["inputSha256"]: row for row in old}
    extra = {h for item in items for h in item["calls"].values()} - records.keys()
    require(len(extra) == 37 and [r["inputSha256"] for r in fresh] == sorted(extra), "Incomplete supplement")
    records.update((r["inputSha256"], r) for r in fresh)

    for r, item, unit in zip(rows, items, data["units"], strict=True):
        n = len(r["order"])
        ids = list(range(n))
        require(r["key"] == item["key"] == unit["key"] and set(item["calls"]) == set(MODES)
                and item["lookup"] == lookup(r) and sorted(item["canonical"]) == ids, "Unexpected assignment")
        # The text ranks are recorded in the release. Only missing IDs need a spelling tiebreak
        # that can be checked only with originals, using context_inputs.py.
        named = [i for i in ids if unit["first"][i] is not None]
        require(item["canonical"][:len(named)] == sorted(named, key=unit["first"].__getitem__),
                "First mentions out of order")
        for field in ("lookup", "canonical"):
            r[field] = [r["order"][i]+1 for i in item[field]]
        for m in MODES:
            perm = item["canonical" if m == "C" else "lookup"]
            addr = item["calls"][m]
            rec = records[addr]
            before, after, errors = decode(rec, unit, perm, m == "QK")
            r["answers"][m] = restore(after, r["order"])
            r["raw"][m] = restore(before, r["order"])
            r["errors"][m] = errors
            r["tokens"][m] = [rec["inputTokens"], rec["outputTokens"]]
            forward = list(range(1, n+1))
            for mode, order in (("P", forward), ("R", forward[::-1]), ("K", forward), ("KR", forward[::-1]),
                                ("M", r["mention"])):
                same_order = [r["order"][i]+1 for i in perm] == order
                same_input = same_order and mode.startswith("K") == (m == "QK")
                require((addr == unit["calls"][mode]) == same_input, "Unexpected reuse")
                if same_input:
                    require(r["answers"][m] == r["answers"][mode], "Incorrect restoration")
    return rows


def method(rows, m):
    def fields(field):
        return {key: compare(rows, m, key == "total", field=field) for key in ("total", "items")}
    return {**fields("answers"), "beforeGuards": fields("raw"), "sets": item_sets(rows, m),
            "errors": dict(Counter(k for r in rows for k in r["errors"][m])),
            "calls": len(rows), "inputTokens": sum(r["tokens"][m][0] for r in rows),
            "outputTokens": sum(r["tokens"][m][1] for r in rows)}


def changed(r):
    return r["lookup"] != list(range(1, len(r["lookup"])+1))


def summary(rows):
    pairs = (("P", "Q"), ("K", "QK"), ("Q", "QK"), ("Q", "C"), ("M", "C"), ("P", "C"))
    return {"groups": len(rows), "lookupChanged": sum(changed(r) for r in rows),
            "methods": {m: method(rows, m) for m in ("P", "K", "M", *MODES)},
            "paired": {a + "/" + b: {k: paired(rows, a, b, k == "total") for k in ("items", "total")}
                       for a, b in pairs}}


def evaluate(base):
    s = base / "contexts"
    meta = read_json(s / "manifest.json")
    index = read_json(s / "inputs.json")
    require(isinstance(meta.pop("created"), str)
            and meta == {"protocol": check_lock(), "inputs": fingerprint(index)}, "Invalid manifest")
    new_rows = read_json(s / "generations.json")
    rows = attach(parent(base), read_json(base / "data.json"), index, read_json(base / "generations.json"), new_rows)
    selected = [r for r in rows if changed(r)]
    require(len(selected) == 58, "Expected exactly 58 differing orders")
    result = {"manifest": digest(s / "manifest.json"), "parent": digest(base / "summary.json"),
              "code": digest(HERE / "context_scores.py"), "additional": fingerprint(new_rows),
              "newCalls": len(new_rows), "reused": 3 * len(rows) - len(new_rows),
              "newInputTokens": sum(r["inputTokens"] for r in new_rows),
              "newOutputTokens": sum(r["outputTokens"] for r in new_rows),
              "all": summary(rows), "changed": summary(selected)}
    for split in ("prior", "later"):
        result[split] = summary([r for r in rows if r["period"] == split])
    return result, rows


def verify(folder=EVIDENCE):
    expected, rows = evaluate(folder)
    require(fingerprint(read_json(folder / "contexts/summary.json")) == fingerprint(expected), "Summary mismatch")
    return rows


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=["score", "verify"])
    p.add_argument("--folder", type=Path, default=EVIDENCE, help="Base evidence folder with contexts/ inside")
    args = p.parse_args()
    if args.mode == "score":
        new(args.folder / "contexts/summary.json", evaluate(args.folder)[0])
    result = verify(args.folder)
    print(len(result), "groups,", sum(map(changed, result)), "with different lookup and write order")
