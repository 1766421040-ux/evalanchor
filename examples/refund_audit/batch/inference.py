"""Construct the fixed schedule or run it offline. Never publish the local reading packet."""
from __future__ import annotations

import argparse
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
from batch.dataset import collect
from batch.interface import requests_for, sanitize
from collect import canonical, digest, fingerprint, new, read_json, require
from transfer.check import seal as previous_seal
from visible.run_visible import mlx, provenance, weights_match

LOCK = HERE / "lock.json"
EVIDENCE = HERE / "evidence"


def protocol():
    return {"base": previous_seal(), "sources": digest(ROOT / "transfer/sources.json"),
            "files": {s: digest(HERE / s) for s in ("design.md", "rubric.md", "ledger.py", "dataset.py",
                                                     "inference.py", "interface.py")}}


def seal():
    saved = read_json(LOCK)
    require(isinstance(saved.pop("created"), str) and saved == protocol(), "Different batch protocol")
    return digest(LOCK)


def build(prior, later):
    batches, packet = collect(prior, later)
    units, calls = requests_for(packet, batches)
    require(len(units) == 150 and len(calls) == 602, "Different assignment of requests")
    return {"files": batches, "units": units, "readingSha256": fingerprint(packet)}, calls, packet


def token_check(python, model, schedule, rows):
    require(weights_match(model), "Different weights or tokenizer")
    checks = []
    for row, (key, req, _, _) in zip(rows, schedule, strict=True):
        require(key == row["inputSha256"] == fingerprint(req), "Different request")
        checks.append({"inputs": req, "sha256": row["promptSha256"], "tokens": row["inputTokens"]})
    with tempfile.TemporaryDirectory(prefix="order-prompts-") as home:
        subprocess.run([str(python.absolute()), "-B", str(mlx.HERE / "run.py"), "check-inputs",
                        "--model", str(model.resolve(strict=True))], input=canonical(checks), encoding="utf-8",
                       env=mlx.isolated(home), check=True)


def generate(output, model, python, data, schedule):
    before = seal()
    require(weights_match(model), "Use the archived model and tokenizer")
    output.mkdir(parents=True, exist_ok=False)
    new(output / "data.json", data)
    new(output / "manifest.json", {"created": mlx.timestamp(), "protocol": before, "data": fingerprint(data)})
    rows = []
    with mlx.worker(python, model) as (packages, infer):
        require(packages == provenance()["model"]["inference"], "Unexpected environment")
        with (output / "partial.txt").open("x", encoding="utf-8") as stream:
            for addr, req, keyed, ids in schedule:
                require(addr == fingerprint(req), "Different request")
                result = infer(req)
                frame = sanitize(result.pop("raw"), result["finish"], keyed, ids)
                record = {"inputSha256": addr, **result, **frame}
                rows.append(record)
                print(canonical(record), file=stream, flush=True)
                if len(rows) % 30 == 0:
                    print(len(rows), "/", len(schedule), flush=True)
    require(before == seal() and weights_match(model), "Protocol changed")
    new(output / "generations.json", rows)
    print("Saved", len(rows), "model results.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    cmd = parser.add_subparsers(dest="mode", required=True)
    cmd.add_parser("freeze").add_argument("--output", type=Path, required=True)
    for mode in ("prepare", "generate", "check"):
        sub = cmd.add_parser(mode)
        for key in ("prior", "later"):
            sub.add_argument("--" + key, type=Path, required=True)
        if mode != "check":
            sub.add_argument("--output", type=Path, required=True)
        else:
            sub.add_argument("--folder", type=Path, default=EVIDENCE)
        if mode != "prepare":
            sub.add_argument("--model", type=Path, required=mode == "generate")
            sub.add_argument("--python", type=Path, required=mode == "generate")
    args = parser.parse_args()
    if args.mode == "freeze":
        new(args.output, {"created": mlx.timestamp(), **protocol()})
        return
    seal()
    data, schedule, packet = build(args.prior, args.later)
    if args.mode == "prepare":
        args.output.mkdir(parents=True, exist_ok=False)
        new(args.output / "data.json", data)
        with (args.output / "private.jsonl").open("x", encoding="utf-8") as dest:
            for x in packet:
                print(canonical(x), file=dest)
        print("Reading packet for local use only:", len(packet), "replies.")
    elif args.mode == "generate":
        generate(args.output, args.model, args.python, data, schedule)
    else:
        require(fingerprint(data) == fingerprint(read_json(args.folder / "data.json")), "Different inputs")
        from batch.score import rules
        require(fingerprint(rules(packet)) == fingerprint(read_json(args.folder / "rules.json")),
                "Different text baseline")
        if args.model or args.python:
            require(args.model and args.python, "Specify the model and Python together")
            token_check(args.python, args.model, schedule, read_json(args.folder / "generations.json"))
            print("Verified all rendered prompt hashes and token counts.")
        print("Reconstructed", len(packet), "replies and", len(schedule), "inputs.")


if __name__ == "__main__":
    main()
