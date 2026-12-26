"""Run or replay the locked cross-release check. Raw logs and private review packets stay local."""
from __future__ import annotations

import argparse
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from audit import review_files
from collect import METHODS, canonical, digest, fingerprint, new, read_artifact, read_json, require
from transfer.empty import preserving_empty as scan
from transfer.measure import report, validate
from visible.interface import literals, question, sanitized
from visible.panel import normalize
from visible.run_visible import EVIDENCE as PRIOR, locked, mlx, provenance, weights_match

HERE = ROOT / "transfer"
EVIDENCE = HERE / "evidence"
LOCK = HERE / "lock.json"


def sources():
    rows = read_json(HERE / "sources.json")
    chosen = read_json(HERE / "selection.json")
    require([{k: v for k, v in spec.items() if k != "sha256"} for spec in rows] == chosen
            and len({spec["sha256"] for spec in rows}) == len(chosen) == 8
            and all(Path(spec["file"]).name == spec["file"] for spec in rows),
            "The full eight-file selection is required")
    return rows


def identity():
    return {"previous": locked(), "previousInputs": digest(PRIOR / "data.json"),
            "scanner": digest(ROOT / "scan.py"),
            "files": {name: digest(HERE / name) for name in
                      ("check.py", "design.md", "measure.py", "selection.json", "empty.py", "amendment.json")}}


def seal():
    saved = read_json(LOCK)
    require(isinstance(saved.pop("created"), str) and saved == identity(), "Changed transfer protocol")
    return digest(LOCK)


def build(directory):
    files, events, units, requests = {}, [], {}, []
    known = {u["inputSha256"] for u in read_json(PRIOR / "data.json")["units"]}
    for spec in sources():
        doc = read_artifact(directory, spec)
        result = scan(doc)
        source = spec["name"]
        files[source] = {"scanSha256": fingerprint(result), **result["summary"]}
        for record, sim in zip(result["runs"], doc["simulations"], strict=True):
            messages, _, _ = normalize(sim["messages"], False)
            task = sim.get("task_id")
            task = int(task) if type(task) in (int, str) and str(task).isascii() and str(task).isdigit() and len(str(task)) <= 4 else None
            for candidate in record["comparisons"]:
                text = messages[candidate["reply_index"]]["content"]
                require(isinstance(text, str) and bool(text.strip()), "Missing final reply")
                selected = {k: candidate[k] for k in METHODS}
                require(units.setdefault(text, selected) == selected, "Inconsistent text rule")
                events.append({"source": source, "index": record["index"], "task": task, "reward": record["reward"],
                               **{k: candidate[k] for k in ("operation", "read_index", "write_index",
                                                           "reply_index", "format", "tool_cents")}, "_text": text})
    ordered = sorted(units, key=lambda t: fingerprint(["revised-airline-replies", t]))
    by_text = {t: f"a{i:04d}" for i, t in enumerate(ordered, 1)}
    packet = [{"key": by_text[t], "reply": t} for t in ordered]
    indexed = []
    for text in ordered:
        req = question(text)
        h = fingerprint(req)
        requests.append(req)
        indexed.append({"key": by_text[text], "inputSha256": h, "prices": literals(text),
                        "seen": h in known, **units[text]})
    for e in events:
        e["key"] = by_text[e.pop("_text")]
    return {"sources": digest(HERE / "sources.json"), "files": files, "events": events, "units": indexed,
            "packetSha256": fingerprint(packet)}, requests, packet


def prepare(args):
    before = seal()
    data, _, packet = build(args.originals)
    require(before == seal() and not args.output.exists(), "Changed protocol or existing output")
    args.output.mkdir(parents=True, exist_ok=False)
    new(args.output / "data.json", data)
    with (args.output / "private.jsonl").open("x", encoding="utf-8") as out:
        for record in packet:
            print(canonical(record), file=out)
    print("Files:", len(data["files"]), "runs:", sum(f["runs"] for f in data["files"].values()),
          "linked:", len(data["events"]), "unique:", len(packet), "seen:", sum(u["seen"] for u in data["units"]))


def generate(args):
    before = seal()
    data, requests, _ = build(args.originals)
    require(weights_match(args.model), "Use the previous model and tokenizer")
    args.output.mkdir(parents=True, exist_ok=False)
    new(args.output / "data.json", data)
    new(args.output / "manifest.json", {"created": mlx.timestamp(), "protocol": before, "inputs": fingerprint(data)})
    rows = []
    with mlx.worker(args.python, args.model) as (packages, infer):
        require(packages == provenance()["model"]["inference"], "Different packages")
        with (args.output / "partial.txt").open("x", encoding="utf-8") as stream:
            for i, (unit, req) in enumerate(zip(data["units"], requests, strict=True), 1):
                require(unit["inputSha256"] == fingerprint(req), "Changed request")
                out = infer(req)
                clean = sanitized(out.pop("raw"), out["finish"])
                row = {"key": unit["key"], "inputSha256": unit["inputSha256"], **out, **clean}
                validate(row, unit)
                rows.append(row)
                print(canonical(row), file=stream, flush=True)
                if i % 24 == 0:
                    print(i, "/", len(requests), flush=True)
    require(before == seal() and weights_match(args.model), "Protocol changed")
    new(args.output / "generations.json", rows)
    print("Saved", len(rows), "model decisions.")


def recompute(folder):
    sources()
    data = read_json(folder / "data.json")
    meta = read_json(folder / "manifest.json")
    require(isinstance(meta.pop("created"), str) and meta == {"protocol": seal(), "inputs": fingerprint(data)}
            and data["sources"] == digest(HERE / "sources.json"), "Different source or inputs")
    reviews = review_files(folder)
    for reader in reviews:
        require(reader == sorted(reader, key=lambda x: x["key"]), "Publish ratings in key order")
    return {"manifest": digest(folder / "manifest.json"),
            **report(data, read_json(folder / "generations.json"), reviews)}


def verify(args):
    expected = read_json(args.folder / "summary.json")
    require(fingerprint(expected) == fingerprint(recompute(args.folder)), "Changed report")
    if args.originals:
        data, requests, _ = build(args.originals)
        require(fingerprint(data) == expected["inputs"], "Different source reconstruction")
    if args.python or args.model:
        require(args.python and args.model and args.originals and weights_match(args.model),
                "Include matching model, Python environment and original files")
        rows = read_json(args.folder / "generations.json")
        items = [{"inputs": req, "sha256": row["promptSha256"], "tokens": row["inputTokens"]}
                 for req, row in zip(requests, rows, strict=True)]
        with tempfile.TemporaryDirectory(prefix="airline-transfer-") as home:
            subprocess.run([str(args.python.absolute()), "-B", str(mlx.HERE / "run.py"), "check-inputs",
                            "--model", str(args.model.resolve(strict=True))], input=canonical(items),
                           encoding="utf-8", env=mlx.isolated(home), check=True)
        print("Verified model and all rendered prompt hashes and lengths.")
    for panel in ("all", "withoutPriorText"):
        result = expected[panel]
        print(panel, "distinct", result["distinctInputs"], "links", result["linked"],
              "supported", result["supported"], "changed",
              result["linked"] - result["paired"]["model/cascade"]["identical"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="mode", required=True)
    commands.add_parser("freeze").add_argument("--output", type=Path, required=True)
    commands.add_parser("score").add_argument("--folder", type=Path, required=True)
    for name in ("prepare", "generate", "verify"):
        cmd = commands.add_parser(name)
        cmd.add_argument("--originals", type=Path, required=name != "verify")
        if name != "prepare":
            cmd.add_argument("--python", type=Path, required=name == "generate")
            cmd.add_argument("--model", type=Path, required=name == "generate")
        if name == "verify":
            cmd.add_argument("--folder", type=Path, default=EVIDENCE)
        else:
            cmd.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.mode == "freeze":
        new(args.output, {"created": mlx.timestamp(), **identity()})
    elif args.mode == "prepare":
        prepare(args)
    elif args.mode == "generate":
        generate(args)
    elif args.mode == "score":
        new(args.folder / "summary.json", recompute(args.folder))
    else:
        verify(args)


if __name__ == "__main__":
    main()
