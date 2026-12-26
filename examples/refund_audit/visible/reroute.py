"""Re-run only the fallbacks, then compare the independent calls with the full-model replay."""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from visible.run_visible import EVIDENCE, HERE, locked, mlx, panel, provenance, verify, weights_match
from visible.interface import decode, sanitized
from visible.score_visible import validate
from collect import digest, fingerprint, new, read_json, require


def eligible(unit):
    """The choice must be made before inference, with no payment or reviewer labels."""
    return unit["context"] is None and bool(unit["prices"])


def execute(units, requests, infer):
    calls = []
    for u, request in zip(units, requests, strict=True):
        require(fingerprint(request) == u["inputSha256"], "Unexpected reply or order")
        if not eligible(u):
            continue
        out = infer(request)
        clean = sanitized(out.pop("raw"), out["finish"])
        row = {"key": u["key"], "inputSha256": u["inputSha256"], **out, **clean}
        validate(row, u)
        calls.append(row)
    return calls


def spec(data):
    return {"source": digest(HERE / "reroute.py"), "protocol": locked(), "data": fingerprint(data)}


def generate(args):
    before = locked()
    data, requests, _ = panel.build(args.originals)
    identity = spec(data)
    require(weights_match(args.model) and not args.output.exists(), "Supply matching weights and a new file")
    created = mlx.timestamp()
    # No previous generations are loaded until the entire new run is complete.
    with mlx.worker(args.python, args.model) as (packages, infer):
        require(packages == provenance()["model"]["inference"], "Different inference environment")
        calls = execute(data["units"], requests, infer)
    require(before == locked() and identity == spec(data) and weights_match(args.model),
            "Protocol changed during execution")
    new(args.output, {"created": created, **identity, "calls": calls})
    print("New calls:", len(calls))


def compare(units, calls, prior):
    by_key = {r["key"]: r for r in prior}
    comparable = [u for u in units if eligible(u)]
    changed = {"raw": [], "decoded": []}
    for u, r in zip(comparable, calls, strict=True):
        validate(r, u)
        baseline = by_key[u["key"]]
        require(all(baseline[k] == r[k] for k in ("inputTokens", "inputSha256", "promptSha256")),
                "Repeated call has a different input")
        if (baseline["outputSha256"], baseline["finish"]) != (r["outputSha256"], r["finish"]):
            changed["raw"].append(r["key"])
        if decode(r, u["prices"]) != decode(baseline, u["prices"]):
            changed["decoded"].append(r["key"])
    return {"calls": len(calls), "answeredByRule": sum(u["context"] is not None for u in units),
            "noPrice": sum(u["context"] is None and not u["prices"] for u in units),
            "changed": changed, **{k: sum(r[k] for r in calls) for k in
                                    ("inputTokens", "outputTokens", "inferenceMs")}}


def audit(path):
    verify()
    data = read_json(EVIDENCE / "data.json")
    receipt = read_json(path)
    calls = receipt.pop("calls")
    require(isinstance(receipt.pop("created"), str) and receipt == spec(data), "Changed rerun protocol")
    return compare(data["units"], calls, read_json(EVIDENCE / "generations.json"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(required=True, dest="command")
    cmd = commands.add_parser("generate")
    for name in ("python", "model", "originals", "output"):
        cmd.add_argument("--" + name, type=Path, required=True)
    commands.add_parser("verify").add_argument("--file", type=Path, default=EVIDENCE / "routed.json")
    arguments = parser.parse_args()
    if arguments.command == "generate":
        generate(arguments)
    else:
        print(audit(arguments.file))
