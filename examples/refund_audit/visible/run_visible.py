"""Compare the frozen ledger audit with a final-answer reader and rule-first routing."""
from __future__ import annotations

import argparse
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(1, str(ROOT.parent / "jobshop/notices"))
from audit import EVIDENCE as OLD, review_files, verify as verify_old
from collect import canonical, digest, fingerprint, locked as base_lock, new, read_json, require
from visible import panel
from visible.interface import sanitized
from visible.score_visible import summarize, validate
import run as mlx

HERE = ROOT / "visible"
LOCK = HERE / "lock.json"
EVIDENCE = HERE / "evidence"


def provenance():
    old = read_json(mlx.EVIDENCE / "manifest.json")
    require(old["lock"] == mlx.locked(mlx.LOCK), "Unexpected runner")
    return {"parent": base_lock(), "parentResults": digest(OLD / "summary.json"),
            "later": digest(ROOT / "later.json"), "model": old,
            "sha256": {k: digest(HERE / k) for k in
                       ("design.json", "interface.py", "panel.py", "score_visible.py", "run_visible.py")}}


def locked():
    spec = read_json(LOCK)
    require(isinstance(spec.pop("created"), str) and spec == provenance(), "Changed visible-answer protocol")
    return digest(LOCK)


def prepare(args):
    seal = locked()
    require(not args.output.exists() and not args.packet.exists(), "Use new destinations")
    data, _, packet = panel.build(args.originals)
    require(locked() == seal, "Protocol changed")
    args.output.mkdir(parents=True, exist_ok=False)
    new(args.output / "data.json", data)
    args.packet.parent.mkdir(parents=True, exist_ok=True)
    with args.packet.open("x", encoding="utf-8") as stream:
        for row in packet:
            print(canonical(row), file=stream)
    print("Before inference:", len(data["events"]), "replies;", len(data["units"]),
          "distinct texts;", len(packet), "new blinded items.")


def generate(args):
    seal = locked()
    spec = provenance()["model"]
    data, requests, _ = panel.build(args.originals)
    require(weights_match(args.model) and data["units"], "Missing model or data")
    args.output.mkdir(parents=True, exist_ok=False)
    new(args.output / "data.json", data)
    rows = []
    with mlx.worker(args.python, args.model) as (packages, infer):
        require(packages == spec["inference"], "Different environment")
        new(args.output / "manifest.json", {"created": mlx.timestamp(), "lock": seal,
                                           "data": fingerprint(data), "runner": digest(mlx.EVIDENCE / "manifest.json")})
        with (args.output / "partial.txt").open("x", encoding="utf-8") as trace:
            for i, (u, req) in enumerate(zip(data["units"], requests, strict=True), 1):
                require(fingerprint(req) == u["inputSha256"], "Misaligned text")
                out = infer(req)
                clean = sanitized(out.pop("raw"), out["finish"])
                row = {"key": u["key"], "inputSha256": u["inputSha256"], **out, **clean}
                validate(row, u)
                print(canonical(row), file=trace, flush=True)
                rows.append(row)
                if i % 24 == 0:
                    print(i, "/", len(requests), flush=True)
    require(weights_match(args.model) and seal == locked(), "Inputs changed")
    new(args.output / "generations.json", rows)
    print("Completed", len(rows), "independent model calls.")


def weights_match(directory):
    return mlx.weights(directory) == provenance()["model"]["weightsAndTokenizer"]


def report(folder):
    verify_old()
    spec = read_json(folder / "manifest.json")
    data = read_json(folder / "data.json")
    require(isinstance(spec.pop("created"), str) and spec == {
        "lock": locked(), "data": fingerprint(data), "runner": digest(mlx.EVIDENCE / "manifest.json")},
        "Wrong runner or data")
    return {"manifestSha256": digest(folder / "manifest.json"),
            **summarize(data, read_json(folder / "generations.json"), review_files(OLD), review_files(folder))}


def verify(folder=EVIDENCE, originals=None):
    expected = read_json(folder / "summary.json")
    require(fingerprint(report(folder)) == fingerprint(expected), "Stored results differ")
    if originals:
        rebuilt, _, _ = panel.build(originals)
        require(fingerprint(rebuilt) == expected["dataSha256"], "Rebuilt text or alignment changed")
    return expected


def check_tokens(args):
    require(args.originals and args.model, "Pass --originals and --model")
    rows = read_json(args.folder / "generations.json")
    _, requests, _ = panel.build(args.originals)
    items = [{"inputs": x, "sha256": r["promptSha256"], "tokens": r["inputTokens"]}
             for x, r in zip(requests, rows, strict=True)]
    with tempfile.TemporaryDirectory(prefix="answer-checks-") as home:
        subprocess.run([str(args.python.absolute()), "-B", str(mlx.HERE / "run.py"), "check-inputs",
                        "--model", str(args.model.resolve(strict=True))], input=canonical(items),
                       encoding="utf-8", env=mlx.isolated(home), check=True)
    print("All prompt hashes and input lengths match.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    modes.add_parser("freeze").add_argument("--output", type=Path, required=True)
    modes.add_parser("score").add_argument("--folder", type=Path, required=True)
    for mode in ("prepare", "generate", "verify"):
        cmd = modes.add_parser(mode)
        cmd.add_argument("--originals", type=Path, required=mode != "verify")
        if mode != "prepare":
            cmd.add_argument("--python", type=Path, required=mode == "generate")
            cmd.add_argument("--model", type=Path, required=mode == "generate")
        else:
            cmd.add_argument("--packet", type=Path, required=True)
        if mode == "verify":
            cmd.add_argument("--folder", type=Path, default=EVIDENCE)
        else:
            cmd.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.mode == "freeze":
        new(args.output, {"created": mlx.timestamp(), **provenance()})
    elif args.mode == "prepare":
        prepare(args)
    elif args.mode == "generate":
        generate(args)
    elif args.mode == "score":
        new(args.folder / "summary.json", report(args.folder))
    else:
        stats = verify(args.folder, args.originals)
        if args.model:
            require(weights_match(args.model), "Different model")
        if args.python:
            check_tokens(args)
        for key in ("all", "strictOnly", "later", "laterStrict"):
            result = stats["sections"][key]
            print(key, "linked", result["linked"], "supported totals", result["supported"],
                  "model requests", result["usage"]["model"]["calls"],
                  "rule-first requests", result["usage"]["cascade"]["calls"])


if __name__ == "__main__":
    main()
