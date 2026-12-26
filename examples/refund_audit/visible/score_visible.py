"""Same linked replies and reader consensus for every extraction path."""
from __future__ import annotations

from collections import Counter
import re

from collect import METHODS, PLAN, canonical, fingerprint, require
from metrics import cents, index_reviews, reference
from visible.interface import ANSWER, decode
from visible.panel import all_sources


def routes(unit, row):
    model, status = decode(row, unit["prices"])
    union = {v for v in (unit["context"], unit["legacyText"]) if v is not None}
    ask = unit["context"] is None and bool(unit["prices"])
    return {**{m: unit[m] for m in METHODS},
            "union": next(iter(union)) if len(union) == 1 else None,
            "model": model, "cascade": model if ask else unit["context"]}, ask, status


def validate(row, unit):
    require(set(row) == {"key", "inputSha256", "finish", "token", "outputSha256", "promptSha256",
                         "inputTokens", "outputTokens", "inferenceMs"}
            and row["key"] == unit["key"] and row["inputSha256"] == unit["inputSha256"],
            "Receipt identity changed")
    require(all(type(row[k]) is int and row[k] > 0 for k in ("inputTokens", "outputTokens", "inferenceMs"))
            and row["outputTokens"] <= 20 and row["finish"] in ("stop", "length")
            and all(re.fullmatch("[0-9a-f]{64}", row[s]) for s in
                    ("promptSha256", "outputSha256", "inputSha256")), "Invalid model receipt")
    token = row["token"]
    require(token is None or row["finish"] == "stop" and (token == "NONE" or ANSWER.fullmatch(token)),
            "Only the permitted numeric format or explicit abstentions can be published")
    require(unit["prices"] == sorted(set(unit["prices"])) and all(cents(p) for p in unit["prices"]),
            "Invalid dollar values")


def segment(cases, calls):
    methods = {}
    supported = [c for c in cases if c["consensus"] is not None]

    def correct(c, m):
        return c["consensus"] is not None and c["answers"][m] == c["consensus"]

    for m in (*METHODS, "union", "model", "cascade"):
        selected = [c for c in cases if c["answers"][m] is not None]
        diffs = [c for c in selected if c["tool_cents"] != c["answers"][m]]
        exact = sum(correct(c, m) for c in selected)
        methods[m] = {
            "selected": len(selected), "exact": exact, "missed": len(supported) - exact,
            "differentAmount": sum(c["consensus"] is not None and not correct(c, m) for c in selected),
            "withoutSupport": sum(c["consensus"] is None for c in selected),
            "flags": len(diffs), "supportedFlags": sum(correct(c, m) for c in diffs),
            "supportedFlagsRewardOne": sum(correct(c, m) and c["reward"] == 1 for c in diffs),
            "gainVsContext": sum(correct(c, m) and not correct(c, "context") for c in cases),
            "lossVsContext": sum(not correct(c, m) and correct(c, "context") for c in cases)}
    usage = {}
    for m in ("model", "cascade"):
        ids = {c["key"] for c in cases if m == "model" or c["routed"]}
        usage[m] = {"calls": len(ids), **{k: sum(calls[i][k] for i in ids)
                                         for k in ("inputTokens", "outputTokens", "inferenceMs")}}
    return {"linked": len(cases), "supported": len(supported),
            "supportedDifferences": sum(c["tool_cents"] != c["consensus"] for c in supported),
            "methods": methods, "usage": usage,
            "modelStatus": dict(sorted(Counter(c["status"] for c in cases).items()))}


def summarize(data, rows, old_pair, new_pair):
    old = [index_reviews(v, len(old_pair[0])) for v in old_pair]
    new = [index_reviews(v, len(new_pair[0])) for v in new_pair]
    calls, by_key, used = {}, {}, set()
    for i, (u, r) in enumerate(zip(data["units"], rows, strict=True), 1):
        require(u["key"] == f"v{i:04d}" and type(u["reuse"]) is bool, "Invalid final-answer key")
        validate(r, u)
        a, b = old if u["reuse"] else new
        lookup = (u["reuse"], u["review"])
        require(lookup not in used, "Duplicated text rating")
        used.add(lookup)
        _, value = reference(a[u["review"]], b[u["review"]])
        answers, routed, status = routes(u, r)
        by_key[u["key"]] = {"consensus": value, "answers": answers, "routed": routed, "status": status}
        calls[u["key"]] = r
    require({k for reused, k in used if not reused} == set(new[0]), "Unused new reviews")
    files = {s["name"] for s in all_sources()}
    events = [{**e, **by_key[e["key"]]} for e in data["events"]]
    require({e["key"] for e in events} == set(calls)
            and {e["source"] for e in events} <= files == set(data["files"])
            and len({(e["source"], e["index"], e["reply_index"]) for e in events}) == len(events),
            "Inconsistent application rows")
    for name, meta in data["files"].items():
        subset = [e for e in events if e["source"] == name]
        require(len(subset) == meta.get("linked", 0)
                and meta.get("strictLinks", 0) == sum(e["strict"] for e in subset)
                and meta.get("assumedOnly", 0) == sum(not e["strict"] for e in subset),
                "Format counts disagree")
    late = files - set(PLAN["external"] + PLAN["development"] + PLAN["previous"])
    primary = [e for e in events if e["format"] != "suffix_only"]
    sections = {"all": events, "strictOnly": [e for e in events if e["strict"]],
                "primary": primary, "primaryLater": [e for e in primary if e["source"] in late],
                "suffixOnly": [e for e in events if e["format"] == "suffix_only"],
                "assumedOnly": [e for e in events if not e["strict"]],
                "stripped": [e for e in events if e["format"] == "stripped"],
                "later": [e for e in events if e["source"] in late],
                "laterStrict": [e for e in events if e["source"] in late and e["strict"]]}
    return {"dataSha256": fingerprint(data), "generationsSha256": fingerprint(rows),
            "reviewHashes": [fingerprint(r) for r in (*old_pair, *new_pair)],
            "newUnique": len(new[0]), "readerDisagreement": sorted(k for k in new[0] if new[0][k] != new[1][k]),
            "sections": {key: segment(part, calls) for key, part in sections.items()},
            "byFile": {key: segment([e for e in events if e["source"] == key], calls) for key in sorted(files)}}
