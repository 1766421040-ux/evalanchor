"""Replay rejected requests against the original digests. No reply text leaves the worker's host."""
from __future__ import annotations

import argparse
import re
from collections import Counter
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from batch.inference import EVIDENCE, build, mlx, provenance, weights_match
from batch.interface import ANSWER, PAIR, decode, sanitize
from batch.score import verify
from collect import fingerprint, new, read_json, require


# Verification without free text can detect changes in the released metadata,
# not a mistaken initial classification. Use replay to independently regenerate it.
RELEASE = "09d122cb7f134ccf3a4cd491e3445839eabc221a189ada752c52b77028789853"


def diagnose(raw, finish, keyed, ids):
    """Record only fixed categories, counts and whether the other *strict* parser would accept."""
    text = raw.strip()
    fields = [x.strip() for x in text.split("|")]
    plain = all(x == "NONE" or ANSWER.fullmatch(x) for x in fields)
    pairs = all(PAIR.fullmatch(x) for x in fields)
    other = sanitize(raw, finish, not keyed, ids)["frame"]
    if finish == "length":
        kind = "length"
    elif len(text.splitlines()) != 1:
        kind = "lines"
    elif len(fields) != len(ids) + 1:
        kind = "short" if len(fields) < len(ids) + 1 else "long"
    elif other is not None:
        kind = "otherParser"
    elif keyed:
        kind = "invalidPairs"
    else:
        kind = "invalidValue"
    form = "none" if all(x == "NONE" for x in fields) else "values" if plain else "pairs" if pairs else "other"
    return {"kind": kind, "form": form, "columns": len(fields), "lines": len(text.splitlines()),
            "dollar": "$" in text, "comma": "," in text, "otherFrame": other}


def schedule(folder):
    verified = verify(folder)
    data = read_json(folder / "data.json")
    calls = {r["inputSha256"]: r for r in read_json(folder / "generations.json")}
    todo = {}
    for row, unit in zip(verified, data["units"], strict=True):
        for method in ("P", "R", "K", "KR"):
            if "format" not in row["errors"][method]:
                continue
            addr = unit["calls"][method]
            receipt = calls[addr]
            require(addr not in todo and receipt["frame"] is None, "Unexpected rejected request")
            todo[addr] = (row, method, receipt)
    return todo


def replay(folder, prior, later, model, python):
    todo = schedule(folder)
    data, requests, _ = build(prior, later)
    require(data == read_json(folder / "data.json"), "Mismatched inputs")
    require(weights_match(model), "Different model or tokenizer")
    results = []
    with mlx.worker(python, model) as (packages, infer):
        require(packages == provenance()["model"]["inference"], "Unexpected runtime")
        for addr, req, keyed, ids in requests:
            if addr not in todo:
                continue
            row, method, source = todo[addr]
            require(addr == fingerprint(req) and keyed == method.startswith("K"), "Changed request")
            output = infer(req)
            raw = output.pop("raw")
            rec = sanitize(raw, output["finish"], keyed, ids)
            require(output["promptSha256"] == source["promptSha256"]
                    and output["inputTokens"] == source["inputTokens"], "Changed prompt")
            match = (rec["outputSha256"] == source["outputSha256"]
                     and output["finish"] == source["finish"] and output["outputTokens"] == source["outputTokens"])
            results.append({"key": row["key"], "method": method, "inputSha256": addr,
                            "outputSha256": rec["outputSha256"], "finish": output["finish"],
                            "outputTokens": output["outputTokens"],
                            "diagnostic": diagnose(raw, output["finish"], keyed, ids) if match else None})
            if len(results) % 10 == 0:
                print(len(results), "/", len(todo), flush=True)
    require(weights_match(model) and len(results) == len(todo), "Schedule or model changed")
    return results


def report(folder, results, *, released=False):
    if released:
        require(fingerprint(results) == RELEASE, "Changed rejection diagnostics")
    todo = schedule(folder)
    require([r["inputSha256"] for r in results] == sorted(todo), "Mismatched schedule")
    stats = {m: Counter() for m in ("P", "R", "K", "KR")}
    tokens = [0, 0]
    for rec in results:
        row, method, source = todo[rec["inputSha256"]]
        require(rec["method"] == method and rec["key"] == row["key"], "Mismatched group")
        require(set(rec) == {"key","method","inputSha256","outputSha256","finish","outputTokens","diagnostic"}
                and rec["finish"] in ("stop","length") and type(rec["outputTokens"]) is int
                and 0 < rec["outputTokens"] <= 160 and re.fullmatch("[a-f0-9]{64}", rec["outputSha256"]),
                "Invalid replay receipt")
        d = rec["diagnostic"]
        tokens[0] += source["inputTokens"]
        tokens[1] += rec["outputTokens"]
        match = all(rec[field] == source[field] for field in ("outputSha256", "finish", "outputTokens"))
        require(match == (d is not None), "Only classify identical outputs")
        if not match:
            stats[method]["changedOnReplay"] += 1
            continue
        n = len(row["proofs"]) + 1
        require(type(d) is dict and set(d) == {"kind","form","columns","lines","dollar","comma","otherFrame"}
                and type(d["columns"]) is int and d["columns"] >= 1
                and type(d["lines"]) is int and d["lines"] >= 0
                and d["form"] in ("none","values","pairs","other")
                and type(d["comma"]) is type(d["dollar"]) is bool, "Invalid rejection metadata")
        expected = ("length" if rec["finish"] == "length" else "lines" if d["lines"] != 1 else
                    "short" if d["columns"] < n else "long" if d["columns"] > n else
                    "otherParser" if d["otherFrame"] is not None else
                    "invalidPairs" if method.startswith("K") else "invalidValue")
        require(d["kind"] == expected and (d["otherFrame"] is not None) == (expected == "otherParser"),
                "Unexpected syntax class")
        if d["otherFrame"] is not None:
            keyed = not method.startswith("K")
            require(d["form"] == "pairs" if keyed else d["form"] in ("none","values"),
                    "Wrong form for alternate parser")
            # Verify the alternate parser's slot types without inferring any reference amounts.
            decode({**source, "frame": d["otherFrame"]}, {"first":[0]*(n-1), "prices":[]},
                   list(range(n-1)), keyed)
        stats[method][d["kind"]] += 1
    print(len(results), "repeat calls, input/output tokens", *tokens)
    for m, counts in stats.items():
        print(m, dict(counts))
    return stats


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, default=EVIDENCE)
    modes = parser.add_subparsers(dest="mode", required=True)
    run = modes.add_parser("replay")
    for name in ("prior","later","model","python","output"):
        run.add_argument("--"+name, type=Path, required=True)
    modes.add_parser("verify").add_argument("--file", type=Path)
    args = parser.parse_args()
    if args.mode == "replay":
        results = replay(args.folder, args.prior, args.later, args.model, args.python)
        report(args.folder, results)
        new(args.output, results)
    else:
        report(args.folder, read_json(args.file or args.folder / "rejections.json"),
               released=args.file is None)
