"""Test sensitivity to a change of booking names inside replies. Originals stay local."""
from __future__ import annotations

import argparse
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from batch.context_inputs import check_lock, generate
from batch.context_scores import verify as parent
from batch.inference import HERE, EVIDENCE, build, mlx, token_check
from batch.interface import literals, mentions, question
from batch.score import swapped
from collect import digest, fingerprint, new, read_json, require

FOLDER = EVIDENCE / "binding"
LOCK = HERE / "binding-lock.json"
MODES = ("P", "K")


def protocol():
    return {"parent": check_lock(), "files": {n: digest(HERE / n) for n in
            ("binding.md", "binding.py", "binding_score.py", "score.py", "context_scores.py")}}


def seal():
    saved = read_json(LOCK)
    require(isinstance(saved.pop("created"), str) and saved == protocol(), "Binding experiment changed")
    return digest(LOCK)


def rename(text, a, b):
    """Exchange only complete names in one pass. Do not sequentially substitute a then b."""
    require(a != b and all(isinstance(x, str) and re.fullmatch("[A-Za-z0-9]{6}", x) for x in (a,b)),
            "Expected two distinct six-character IDs")
    sub = {a: b, b: a}
    pattern = re.compile(r"(?<![A-Za-z0-9])(" + a + "|" + b + r")(?![A-Za-z0-9])")
    seen = [m[0] for m in pattern.finditer(text)]
    require(set(seen) == set(sub), "Both IDs must be explicit")
    changed = pattern.sub(lambda m: sub[m[0]], text)
    require(pattern.sub(lambda m: sub[m[0]], changed) == text and literals(changed) == literals(text),
            "Inexact name swap")
    return changed, [seen.count(a), seen.count(b)]


def in_order(item, r):
    return [item["ids"][j] for j in sorted(range(len(r["order"])), key=r["order"].__getitem__)]


def recurrence(pairs):
    all_pairs = set(pairs["prior"]) | set(pairs["later"])
    return {"bookings": len({k for k, _ in all_pairs}), "pairs": len(all_pairs),
            "laterWithReference": sum(v is not None for _, v in pairs["laterText"]),
            "laterReferenceSeen": sum((k,v) in pairs["prior"] for k,v in pairs["laterText"] if v is not None)}


def prepare(prior, later):
    data, old, packet = build(prior, later)
    rows = parent()
    require(data == read_json(EVIDENCE / "data.json"), "Different original inputs")
    previous = {h for h, *_ in old}
    previous.update(r["inputSha256"] for r in read_json(EVIDENCE / "contexts/generations.json"))
    pairs = {"prior": set(), "later": set(), "laterText": []}
    choices, inputs = [], {}
    for row, item in zip(rows, packet, strict=True):
        require(row["key"] == item["key"], "Misaligned booking")
        ids = in_order(item, row)
        reference = row["reference"][1:]
        pairs[row["period"]].update(zip(ids, row["ledger"][1:], strict=True))
        if row["period"] == "later":
            pairs["laterText"].extend(zip(ids, reference, strict=True))
        if None in reference:
            continue
        require(reference == row["ledger"][1:] and None not in mentions(item),
                "Unexpected incomplete group or existing error")
        _, changed = swapped(reference)
        a,b = sorted(changed)
        text, replacements = rename(item["text"], ids[a], ids[b])
        u = {"ids": ids, "text": text}
        require(None not in mentions(u), "Missing name after edit")
        calls = {}
        for m in MODES:
            request = question(u, list(range(len(ids))), m == "K")
            address = calls[m] = fingerprint(request)
            require(address not in inputs and address not in previous, "Duplicate request")
            inputs[address] = (request, m == "K", ids)
        choices.append({"key": row["key"], "pair": [a,b], "mentions": replacements, "calls": calls})
    require(len(choices) == 80 and len(inputs) == 160 and len(previous) == 639, "Different request set")
    index = {"sources": recurrence(pairs), "choices": choices}
    return index, [(h, *inputs[h]) for h in sorted(inputs)]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    cmd = parser.add_subparsers(dest="mode", required=True)
    cmd.add_parser("freeze").add_argument("--output", type=Path, required=True)
    for mode in ("generate", "check"):
        p = cmd.add_parser(mode)
        for name in ("prior", "later"):
            p.add_argument("--" + name, type=Path, required=True)
        for name in ("model","python"):
            p.add_argument("--" + name, type=Path, required=mode == "generate")
        if mode == "generate":
            p.add_argument("--output", type=Path, required=True)
        else:
            p.add_argument("--folder", type=Path, default=FOLDER)
    args = parser.parse_args()
    if args.mode == "freeze":
        new(args.output, {"created": mlx.timestamp(), **protocol()})
    else:
        before = seal()
        index, requests = prepare(args.prior, args.later)
        if args.mode == "check":
            require(index == read_json(args.folder / "inputs.json"), "Names or prompts changed")
            if args.model or args.python:
                require(args.model and args.python, "Provide both Python and model")
                token_check(args.python, args.model, requests, read_json(args.folder / "generations.json"))
            print("Checked", len(requests), "name swaps and requests.", index["sources"])
        else:
            # Reuse the original context worker. Its manifest checks the parent protocol.
            # Bind this separate study to the combined lock before any calls.
            study = {"before": before, "inputs": fingerprint(index)}
            generate(args.output, args.model, args.python, index, requests)
            require(before == seal(), "Changed binding procedure")
            new(args.output / "study.json", study)
