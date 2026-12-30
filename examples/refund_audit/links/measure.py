"""Score fields and whole replies. Unknown references are separate from wrong readings."""
from __future__ import annotations

from collections import Counter
import re

from links.methods import decision
from links.choices import CHOICES, select
from collect import require
from batch.score import amounts
from evalanchor.refund_links import adjacent
from evalanchor.refund_review import Cues, check


def digest_ok(value):
    return type(value) is str and re.fullmatch("[0-9a-f]{64}", value)


def decode_menu(info, output):
    n = len(info["prices"])
    if not 1 <= n <= len(CHOICES):
        require(output is None, "Unexpected menu call")
        return select(info, [])
    columns = ("inputTokens", "promptSha256", "scores", "topInMenu")
    require(type(output) is dict and set(output) == {*columns, "shared", "inferenceMs"},
            "Incomplete multiple-choice receipt")
    size = 1 + len(info["slots"])
    require(all(type(output[k]) is list and len(output[k]) == size for k in columns)
            and all(digest_ok(x) for x in output["promptSha256"])
            and all(type(x) is bool for x in output["topInMenu"])
            and type(output["shared"]) is int and output["shared"] >= 0
            and all(type(x) is int and x > output["shared"] for x in output["inputTokens"])
            and all(isinstance(x, list) and len(x) == n+1 for x in output["scores"])
            and type(output["inferenceMs"]) is int and output["inferenceMs"] > 0,
            "Invalid multiple-choice receipt")
    return select(info, output["scores"])


def validate(sheet, *, dev):
    """Validate the public fields before decoding numeric receipts."""
    require(type(sheet) is dict and set(sheet) == {"input", "models"}, "Unexpected receipt fields")
    info, models = sheet["input"], sheet["models"]
    fields = {"key", "size", "prices", "oldPrices", "slots", "events", "rule", "clues", "requests"}
    require(type(info) is dict and set(info) == fields and type(models) is dict
            and type(info["size"]) is int and 2 <= info["size"] <= 99
            and re.fullmatch(r"[a-e][0-9]{2,4}[ab]?", info["key"]), "Unexpected input record")
    require(all(type(info[k]) is list for k in ("prices", "oldPrices", "slots", "events"))
            and all(type(x) is int and 0 < x < 2**53 for x in info["oldPrices"])
            and info["oldPrices"] == sorted(set(info["oldPrices"]))
            and all(type(x) is int and 1 <= x <= info["size"] for x in info["slots"])
            and len(info["prices"]) <= 99, "Bad inventory")
    require(type(info["clues"]) is dict and set(info["clues"]) == {"totals", "shared", "grouped"}
            and type(info["clues"]["grouped"]) is list
            and type(info["clues"]["totals"]) is list and type(info["clues"]["shared"]) is list
            and all(type(g) is list for g in info["clues"]["shared"]), "Bad scope cues")
    active = {"K": True, "Q": 1 <= len(info["prices"]) <= len(CHOICES)}
    if dev:
        active.update(T=True, L=bool(info["prices"]))
    require(type(info["requests"]) is dict and set(info["requests"]) == set(models) == set(active),
            "Changed arms")
    for mode, needed in active.items():
        out = models[mode]
        address = info["requests"][mode]
        if not needed:
            require(out is None and address is None, "Expected skipped call")
            continue
        require(digest_ok(address) and type(out) is dict, "Expected model receipt")
        if mode == "L":
            require(set(out) == {"roles", "inputTokens", "outputTokens", "finish", "promptSha256",
                                 "outputSha256", "inferenceMs"}
                    and out["finish"] in {"length", "stop"}
                    and (out["roles"] is None or (out["finish"] == "stop"
                         and type(out["roles"]) is list and all(type(g) is list for g in out["roles"])))
                    and all(type(out[k]) is int and out[k] > 0
                            for k in ("inputTokens", "outputTokens", "inferenceMs"))
                    and out["outputTokens"] <= 160 and digest_ok(out["outputSha256"])
                    and digest_ok(out["promptSha256"]), "Invalid role frame")
        elif mode != "Q":
            require("inputSha256" not in out, "Duplicate request field")
    return readers(info, models, dev=dev)


def scoped(info, keyed):
    tags = info["clues"]
    labels = Cues(tuple(tags["totals"]), tuple(tuple(s) for s in tags["shared"]), tuple(tags["grouped"]))
    return check(info["prices"], info["events"], labels, keyed)


def readers(info, models, *, dev):
    n = info["size"]
    checked = {}
    if dev:
        require(set(models) == {"K", "T", "L", "Q"}, "Missing development controls")
        for mode in ("T", "L"):
            checked[mode] = decision(info, mode, models[mode])[0]
    else:
        require(set(models) == {"K", "Q"}, "Missing comparison")
    keyed = decision(info, "K", models["K"])[0]
    pointed = decode_menu(info, models["Q"])
    seen = [x for x in info["events"] if x > 0]
    require(list(dict.fromkeys(seen)) == info["slots"] and 2 <= n <= 99, "Invalid ID inventory")
    answers = {
        "rule": amounts(info["rule"], n), "K": keyed,
        "K+near": list(adjacent(info["prices"], info["events"], keyed)), **checked,
        "K+scope": list(scoped(info, keyed).values),
        "Q": pointed, "Q+near": list(adjacent(info["prices"], info["events"], pointed)),
        "agree": [x if x == y else None for x, y in zip(keyed, pointed, strict=True)],
    }
    for output in answers.values():
        amounts(output, n)
    return answers


def stats(records, method, *, pairs=False):
    """Score each case once. Pair credit requires both complete vectors correct."""
    counters = {k: Counter(reference=0, correct=0, missing=0, wrong=0, extra=0, blank=0)
                for k in ("items", "total")}
    outputs, complete = [], []
    for r in records:
        ref = r["target"]
        values = r["answers"][method]
        for j, (expected, pred) in enumerate(zip(ref, values, strict=True)):
            counts = counters["items" if j else "total"]
            if expected is None:
                counts["blank" if pred is None else "extra"] += 1
            else:
                counts["reference"] += 1
                counts["correct" if expected == pred else "missing" if pred is None else "wrong"] += 1
        complete.append(values == ref)
        outputs.append(values)
    out = {"groups": len(records), "complete": sum(complete), **{k: dict(v) for k, v in counters.items()}}
    if pairs:
        out["pairs"] = sum(a and b for a, b in zip(complete[::2], complete[1::2], strict=True))
        out["unchanged"] = sum(a == b for a, b in zip(outputs[::2], outputs[1::2], strict=True))
    return out


def compare(rows, first, second):
    change = Counter(gained=0, lost=0, both=0, neither=0)
    gains, losses = [], []
    for rec in rows:
        a = rec["answers"][first] == rec["target"]
        b = rec["answers"][second] == rec["target"]
        change["both" if a and b else "lost" if a else "gained" if b else "neither"] += 1
        if a != b:
            (gains if b else losses).append(rec["key"])
    return {**change, "gains": gains, "losses": losses}


def costs(sheets):
    counts = {}
    for sheet in sheets:
        for mode, result in sheet["models"].items():
            counter = counts.setdefault(mode, Counter(requests=0, prompt=0, generated=0,
                                                       reused=0, outOfMenu=0, ms=0))
            if result is None:
                continue
            counter["ms"] += result["inferenceMs"]
            if mode == "Q":
                n = len(result["scores"])
                counter.update(requests=n, prompt=sum(result["inputTokens"]),
                               reused=(n-1)*result["shared"], outOfMenu=result["topInMenu"].count(False))
            else:
                counter.update(requests=1, prompt=result["inputTokens"], generated=result["outputTokens"])
    return {k: dict(v) for k, v in counts.items()}
