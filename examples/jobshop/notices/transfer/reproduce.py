"""Lock the intervention, run one local worker, or replay its 208 outputs without a model."""
from __future__ import annotations

import argparse
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
sys.path.insert(0, str(BASE))
from experiment import PLAN, canonical, fingerprint, require
from run import digest, isolated, locked, new, read, timestamp, weights, worker
from transfer.study import report, trials, validate_row


SOURCE = HERE / "lock.json"
SEAL = HERE / "dataset-lock.json"
EVIDENCE = HERE / "evidence"


def identities():
    return {"parentLock": locked(BASE / "lock.json"),
            "sha256": {name: digest(HERE / name) for name in
                       ("contracts.py", "design.json", "study.py", "reproduce.py")}}


def source_lock(path=SOURCE):
    lock = read(path)
    require(isinstance(lock.pop("created"), str) and lock == identities(), "Changed study implementation")
    return digest(path)


def dataset_ids():
    return {"sourceLock": source_lock(), "sha256": {name: digest(HERE / name) for name in
                                                   ("fresh.json", "verify_fresh.py", "dataset.md")}}


def data():
    return read(HERE / "fresh.json"), read(BASE / "notices.json")


def provenance():
    stamp = read(SEAL)
    require(isinstance(stamp.pop("created"), str) and stamp == dataset_ids(), "Wrong transfer data")
    reference = read(BASE / "evidence/manifest.json")
    require(reference["lock"] == locked(BASE / "lock.json") and reference["model"] == PLAN["model"],
            "Wrong first-study manifest")
    return {"sourceLock": source_lock(), "datasetLock": digest(SEAL), "model": PLAN["model"],
            "firstManifest": digest(BASE / "evidence/manifest.json"),
            "weightsAndTokenizer": reference["weightsAndTokenizer"], "inference": reference["inference"]}


def summary(folder, rows):
    result = report(*data(), rows)
    return {"manifestSha256": digest(folder / "manifest.json"),
            "generationsSha256": digest(folder / "generations.json"), **result}


def generate(args):
    identity = provenance()
    require(weights(args.model) == identity["weightsAndTokenizer"], "Expected first-study weights")
    iterator = list(trials(*data()))
    require(len(iterator) == 208, "Unexpected call count")
    args.output.mkdir(parents=True, exist_ok=False)
    rows = []
    with worker(args.python, args.model) as (packages, infer):
        require(packages == identity["inference"], "Expected first-study environment")
        new(args.output / "manifest.json", {"created": timestamp(), **identity})
        with (args.output / "partial.txt").open("x", encoding="utf-8") as trace:
            for ident, request in iterator:
                result = infer(request)
                require(set(ident).isdisjoint(result), "Worker overwrote trial identity")
                row = {**ident, **result}
                validate_row(row, ident, request)
                print(canonical(row), file=trace, flush=True)
                rows.append(row)
                if len(rows) % 16 == 0:
                    print("Completed", len(rows), "of", len(iterator), flush=True)
    require(provenance() == identity and weights(args.model) == identity["weightsAndTokenizer"],
            "Inputs or model changed during generation")
    new(args.output / "generations.json", rows)
    new(args.output / "summary.json", summary(args.output, rows))


def verify(folder=EVIDENCE):
    manifest = read(folder / "manifest.json")
    require(isinstance(manifest.pop("created"), str) and manifest == provenance(), "Wrong study provenance")
    rows = read(folder / "generations.json")
    require(type(rows) is list and len(rows) == 208, "Wrong number of calls")
    stats = read(folder / "summary.json")
    require(fingerprint(stats) == fingerprint(summary(folder, rows)), "Transfer scores differ")
    return *data(), rows, stats


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for mode in ("freeze", "seal"):
        cmd = commands.add_parser(mode)
        cmd.add_argument("--output", required=True, type=Path)
    for mode in ("verify", "generate"):
        cmd = commands.add_parser(mode)
        cmd.add_argument("--model", type=Path, required=mode == "generate")
        cmd.add_argument("--python", type=Path, required=mode == "generate")
        if mode == "generate":
            cmd.add_argument("--output", type=Path, required=True)
        else:
            cmd.add_argument("--folder", type=Path, default=EVIDENCE)
    args = parser.parse_args()
    if args.command == "freeze":
        new(args.output, {"created": timestamp(), **identities()})
        print(source_lock(args.output))
    elif args.command == "seal":
        identity = dataset_ids()
        require(len(list(trials(*data()))) == 208, "Unexpected trial count")
        new(args.output, {"created": timestamp(), **identity})
        print(digest(args.output))
    elif args.command == "generate":
        generate(args)
    else:
        fresh, original, rows, stats = verify(args.folder)
        if args.model:
            require(weights(args.model) == provenance()["weightsAndTokenizer"], "Model mismatch")
        if args.python:
            require(args.model, "Need a local tokenizer directory")
            checks = [{"inputs": request, "sha256": row["promptSha256"], "tokens": row["inputTokens"]}
                      for (_, request), row in zip(trials(fresh, original), rows, strict=True)]
            with tempfile.TemporaryDirectory(prefix="transfer-tokenizer-") as home:
                subprocess.run([str(args.python.absolute()), "-B", str(BASE / "run.py"), "check-inputs",
                                "--model", str(args.model.resolve(strict=True))],
                               input=canonical(checks), encoding="utf-8", env=isolated(home), check=True)
            print("Local weights, prompt hashes and token counts match.")
        print(f"Verified {len(rows)} calls, including 160 on new messages.")
        for arm in ("A", "B", "B_prime", "C"):
            part = stats["ordinary"][arm]
            print(arm, "exact", part["exact"], "/ 32, valid actions", part["passed"], "/ 96")


if __name__ == "__main__":
    main()
