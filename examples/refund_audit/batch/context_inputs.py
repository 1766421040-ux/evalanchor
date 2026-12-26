"""Supplement only. Reconstruct the alternative contexts and run just the unseen inputs."""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from batch.canonical_ids import canonical_positions, check_permutations
from batch.inference import EVIDENCE, HERE, build, mlx, provenance, seal, token_check, weights_match
from batch.interface import question, sanitize
from collect import digest, fingerprint, new, read_json, require

CONTEXTS = EVIDENCE / "contexts"
MODES = ("Q", "QK", "C")
LOCK = HERE / "context-lock.json"


def protocol():
    return {"parent": seal(), "sha256": {f: digest(HERE / f) for f in
                                         ("contexts.md", "canonical_ids.py", "context_inputs.py")}}


def check_lock():
    frozen = read_json(LOCK)
    require(isinstance(frozen.pop("created"), str) and frozen == protocol(), "Different context protocol")
    return digest(LOCK)


def lookup(group):
    """Indices into the blind reading, sorted by the lookup receipt position."""
    pos = group["order"]
    reads = [group["proofs"][j]["read"] for j in pos]
    require(len(set(reads)) == len(pos), "Repeated lookup")
    return sorted(range(len(pos)), key=reads.__getitem__)


def prepare(prior, later):
    data, old_schedule, packet = build(prior, later)
    require(data == read_json(EVIDENCE / "data.json"), "Not the original input")
    old = {s[0] for s in old_schedule}
    groups = {row["key"]: row for files in data["files"].values()
              for file in files.values() for row in file["groups"]}
    calls, choices = {}, []
    for src, unit in zip(packet, data["units"], strict=True):
        key = unit["key"]
        require(key == src["key"], "Wrong reading order")
        q = lookup(groups[key])
        c = canonical_positions(src["text"], src["ids"])
        hashes = {}
        for mode in MODES:
            order = c if mode == "C" else q
            req = question(src, order, mode == "QK")
            addr = fingerprint(req)
            hashes[mode] = addr
            if addr not in old:
                calls.setdefault(addr, (req, mode == "QK", [src["ids"][i] for i in order]))
        choices.append({"key": key, "lookup": q, "canonical": c, "calls": hashes})
    checked = check_permutations(packet)
    require(checked == 36148 and len(calls) == 37, "Different permutation test or input inventory")
    index = {"parentData": fingerprint(data), "permutations": checked, "choices": choices}
    return index, [(h, *calls[h]) for h in sorted(calls)]


def generate(output, model, python, context, schedule):
    before = check_lock()
    require(weights_match(model), "Unexpected weights or tokenizer")
    output.mkdir(parents=True, exist_ok=False)
    new(output / "inputs.json", context)
    new(output / "manifest.json", {"created": mlx.timestamp(), "protocol": before, "inputs": fingerprint(context)})
    rows = []
    with mlx.worker(python, model) as (packages, infer):
        require(packages == provenance()["model"]["inference"], "Unexpected runtime")
        for addr, req, keyed, ids in schedule:
            require(addr == fingerprint(req), "Mismatched input")
            result = infer(req)
            frame = sanitize(result.pop("raw"), result["finish"], keyed, ids)
            rows.append({"inputSha256": addr, **result, **frame})
            if len(rows) % 10 == 0:
                print(len(rows), "/", len(schedule), flush=True)
    require(before == check_lock() and weights_match(model), "Protocol changed")
    new(output / "generations.json", rows)
    print("Saved", len(rows), "additional records.")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    cmds = p.add_subparsers(dest="mode", required=True)
    cmds.add_parser("freeze").add_argument("--output", type=Path, required=True)
    for mode in ("generate", "check"):
        sub = cmds.add_parser(mode)
        for key in ("prior", "later"):
            sub.add_argument("--" + key, type=Path, required=True)
        for key in ("model", "python"):
            sub.add_argument("--" + key, type=Path, required=mode == "generate")
        if mode == "generate":
            sub.add_argument("--output", type=Path, required=True)
        else:
            sub.add_argument("--folder", type=Path, default=CONTEXTS)
    args = p.parse_args()
    if args.mode == "freeze":
        new(args.output, {"created": mlx.timestamp(), **protocol()})
    else:
        check_lock()
        index, schedule = prepare(args.prior, args.later)
        if args.mode == "generate":
            generate(args.output, args.model, args.python, index, schedule)
        else:
            require(index == read_json(args.folder / "inputs.json"), "Context inputs changed")
            if args.model or args.python:
                require(args.model and args.python, "Supply a model and Python together")
                token_check(args.python, args.model, schedule, read_json(args.folder / "generations.json"))
                print("Verified rendered prompts and token counts.")
            print("Checked", index["permutations"], "list permutations and", len(schedule), "additional inputs.")
