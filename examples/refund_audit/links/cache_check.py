"""Compare next-token menus with and without sharing a reply's prompt prefix."""
from __future__ import annotations

import argparse
from collections import Counter
from itertools import islice
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from links.generate import PAIRS, check_lock, preview
from links.inputs import DATA, challenge
from links.choices import winner
from links.measure import decode_menu
from links.worker import local
from collect import digest, fingerprint, new, read_json, require

LIMIT = 16
SAVED = DATA / "cache.json"


def examples():
    check_lock()
    rows, pending = preview(challenge(), PAIRS)
    stored = read_json(DATA / "pairs.json")
    for info, (_, _, calls), entry in zip(rows, pending, stored, strict=True):
        require(info == entry["input"], "Different source or prompt")
        message = calls["Q"]
        # Include the first four eligible messages from each of four authors.
        if message and len(message["targets"]) > 1:
            yield info, message, entry["models"]["Q"]


def sample():
    items = list(examples())
    chosen = [entry for group in "abcd" for entry in
              islice((t for t in items if t[0]["key"].startswith(group)), LIMIT // 4)]
    require(len(chosen) == LIMIT, "Missing eligible messages")
    return chosen


def compare(archive):
    counts = Counter(messages=0, prompts=0, promptTokens=0, sharedTokens=0,
                     scoreVectorChanged=0, menuChoiceChanged=0, topInMenuChanged=0,
                     repeatScoreVectorChanged=0, repeatMenuChoiceChanged=0)
    disagreements = []
    for (info, message, original), entry in zip(sample(), archive, strict=True):
        require(entry["key"] == info["key"] and fingerprint(message) == info["requests"]["Q"],
                "Mismatched menu")
        shared, full = entry["shared"], entry["full"]
        for output in (original, shared, full):
            decode_menu(info, output)
            for field in ("promptSha256", "inputTokens"):
                require(output[field] == original[field], "Different rendered prompts")
        require(shared["shared"] == original["shared"] > 0 and full["shared"] == 0,
                "Different prefix policy")
        size = len(info["prices"])
        counts.update(messages=1, prompts=len(full["scores"]), promptTokens=sum(full["inputTokens"]),
                      sharedTokens=shared["shared"]*(len(full["scores"])-1))
        for j, scores in enumerate(full["scores"]):
            cached, prior = shared["scores"][j], original["scores"][j]
            choice = winner(cached, size)
            if choice != winner(scores, size):
                disagreements.append({"key": info["key"], "question": j,
                                      "cached": choice, "whole": winner(scores, size)})
            counts.update(scoreVectorChanged=int(cached != scores),
                          menuChoiceChanged=int(choice != winner(scores, size)),
                          topInMenuChanged=int(shared["topInMenu"][j] != full["topInMenu"][j]),
                          repeatScoreVectorChanged=int(cached != prior),
                          repeatMenuChoiceChanged=int(choice != winner(prior, size)))
    return {**counts, "examples": disagreements}


def run(model, python):
    batch = sample()
    with local(model, python, menu=True) as infer:
        log = []
        for i, (info, message, _) in enumerate(batch):
            # Alternate order so that warm-up does not always favour the same mode.
            entry = {"key": info["key"]}
            for share in ((True, False) if i % 2 == 0 else (False, True)):
                entry["shared" if share else "full"] = infer(message, shared=share)
            log.append(entry)
            print(i+1, "/", LIMIT, flush=True)
    return {"pairs": digest(DATA / "pairs.json"), "receipts": log, "summary": compare(log)}


def verify(path=SAVED):
    archive = read_json(path)
    report = compare(archive["receipts"])
    require(archive["pairs"] == digest(DATA / "pairs.json")
            and fingerprint(report) == fingerprint(archive["summary"]), "Changed cache comparison")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("model", "python", "output"):
        parser.add_argument("--" + name, type=Path)
    args = parser.parse_args()
    if any(vars(args).values()):
        if not all(vars(args).values()):
            parser.error("Supply --model, --python and --output together")
        new(args.output, run(args.model, args.python))
    print(verify(args.output or SAVED))
